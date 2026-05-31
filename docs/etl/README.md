# ETL 概要

JV-Data を正本（Primary Source）とし、C# ブリッジ経由でデータを取得・パース・変換して PostgreSQL に格納する ETL パイプラインの全体像を定義する。

---

## 1. データフロー

```mermaid
graph LR
    subgraph "C# ブリッジ"
        A[JV-Link COM<br/>32bit] -->|JVRead| B[jvlink-bridge.exe]
    end
    B -->|JSONL| C[DumpFileIterator<br/>infra/dump_reader.py]
    C -->|bytes / str| D[parse_record<br/>parsers/__init__.py]
    D -->|dict| E[Buffer<br/>orchestration/buffers/]
    E -->|batch| F[Loader<br/>loaders/]
    F -->|SQL| G[(PostgreSQL)]
```

### 処理の流れ

1. **ダンプ**: `JRAVanAPI.dump_data()` が C# ブリッジにリクエストを送り、JSONL ファイルを生成する
2. **読み取り**: `DumpFileIterator` が JSONL を逐次読み取り、Base64 → cp932 デコードする
3. **パース**: `parse_record()` がレコード種別（先頭2バイト）を判別し、適切なパーサーを呼び出す
4. **バッファリング**: レコード種別ごとのバッファに蓄積し、閾値到達時にバッチ処理する
5. **ロード**: SQLAlchemy Core の UPSERT でデータベースに投入する

C# ブリッジの詳細は [jvlink-bridge.md](jvlink-bridge.md) を参照すること。

---

## 2. 6フェーズ構成

データロードは以下の6フェーズで実行される。各フェーズの実装は `orchestration/phase_loaders/` にある。

| #   | フェーズ     | データ種別      | レコード                             | 対象テーブル                                                            | 実装                    |
| --- | ------------ | --------------- | ------------------------------------ | ----------------------------------------------------------------------- | ----------------------- |
| 1   | **masters**  | DIFF → DIFN     | UM, KS, CH, BN, BR, RC               | `horses`, `jockeys`, `trainers`, `owners`, `breeders`, `course_records` | `load_masters_phase()`  |
| 2   | **pedigree** | BLOD → BLDN     | HN                                   | `breeding_horses`                                                       | `load_pedigree_phase()` |
| 3   | **races**    | RACE            | RA, SE, CS, DM, TM, JG, YS           | `races`, `race_entries`, `courses`, `dm/tm_mining_predictions`          | `load_races_phase()`    |
| 4   | **stats**    | SNAP → SNPN     | CK                                   | `race_entry_stats`                                                      | `load_stats_phase()`    |
| 5   | **odds**     | RACE (option=2) | O1-O4, HR, H1, H6, WH/WE/AV/JC/TC/CC | `odds`, `odds_win_history`, `payouts`, `races`, `race_entries`          | `load_odds_phase()`     |
| 6   | **mining**   | MING            | DM, TM                               | `dm_mining_predictions`, `tm_mining_predictions`                        | `load_mining_phase()`   |

### フェーズの実行順序

masters → pedigree → races → stats → odds → mining の順に実行する。この順序は依存関係に基づく。

- **masters が先**: レースデータ（SE）ロード時にマスタ参照（騎手名、調教師名）が必要である。未着の場合はゴーストレコードで代替するが、先にマスタをロードすることで最小化する
- **pedigree が2番目**: `breeding_horses` は `pedigree_closure` の構築に使用する。races より前に取得する
- **races が3番目**: オッズ・マイニングは `race_id` の存在を前提とするため、先にレースをロードする
- **stats が4番目**: CK データは `race_id` の存在チェックを SQL レベルで行うため、races の後に実行する
- **odds が5番目**: オッズは対応するレースが存在する必要がある
- **mining が最後**: マイニング予想は `race_id` 存在チェックを行うため、races の後に実行する

### 2段階取得方式

masters, pedigree, stats の3フェーズは **旧フォーマット→新フォーマット** の2段階取得を行う。

| フェーズ | 第1段階（旧） | 第2段階（新） | 差分                        |
| -------- | ------------- | ------------- | --------------------------- |
| masters  | DIFF          | DIFN          | 生産者コード 6→8 バイト     |
| pedigree | BLOD          | BLDN          | 同上（HN レイアウトは同一） |
| stats    | SNAP          | SNPN          | 生産者セクション −6 バイト  |

第2段階の UPSERT で旧フォーマットのデータを上書きするため、最終的には新フォーマットのデータが残る。

### ウォーターマーク

masters, pedigree, stats フェーズはウォーターマーク（`etl_watermarks` テーブル）による増分取得をサポートする。前回取得時のタイムスタンプを記録し、次回は差分のみを取得する。

---

## 3. データ更新ルール

**原則: 最新の情報で上書き更新（Overwrite）する。ただし確定値を速報値で上書きしてはならない。**

JV-Data は同一レースに対して時間経過とともに複数のレコード（速報系、確定系）を提供する。さらに、**翌週向けバッチ等で当日確定済みレースが `data_division=2`（出馬表）として再配信される**ことがある（土曜確定→土曜夜の再送など）。

- **上書きしてよい**: 速報→速報、速報→確定、未登録→速報、未登録→確定、同 rank の訂正（例: `7→7`）
- **上書きしてはならない**: 確定→速報（区分のダウングレード）、確定成績列の低区分による上書き

### 3.1 行単位の data_kbn（オッズ・マイニング）

`odds`, `odds_win_history`, `dm_mining_predictions`, `tm_mining_predictions` では行ごとに `data_kbn` を投入し、DO UPDATE で「既存が確定かつ今回が速報のときは更新しない」条件を付ければ上書き禁止を保証できる。

### 3.2 複合体テーブル（races, race_entries）の monotonic merge

1 行が複数の JV レコード種別の複合体であるため、行単位の 1 個の `data_division` だけでは「どの列が速報か確定か」を区別できない。ETL ローダー（`loaders/data_division.py`）で以下を UPSERT SQL に組み込んでいる。

**区分ランク（JRA 中央）**: `1 < 2 < 3 < 4 < 5 < 6 < 7`（地方 `A`・海外 `B` は別系列）

**`data_division` の merge**:

```text
effective_division = max(既存, 新規)   // 7 > 6 > … > 2 > 1
```

- 新規 rank ≥ 既存 rank のときのみ `data_division` を更新する
- **`0`（削除）・`9`（中止）** はランク外で常に反映する（YS スケジュール更新と同様）
- **`status`** は従来どおり `COMPLETED` / `CANCELLED` を維持する（区分だけが `2` に戻っても完了状態は保持）

**列グループ別の更新**:

| 列グループ                                 | 更新条件                                            |
| ------------------------------------------ | --------------------------------------------------- |
| 事前情報（騎手・斤量・馬体重・レース名等） | 常に更新可                                          |
| `post_*`（着順・タイム・賞金等）           | 新規 `data_division` の rank ≥ 既存 rank のときのみ |
| `data_division`                            | monotonic max（上記）                               |

**適用箇所**: `loaders/races/core.py`（`upsert_race` / `upsert_races_batch`）、`loaders/races/entries.py`（単体 UPSERT・一括 UPSERT・暫定→確定 UPDATE）

**背景**: 分析用 VIEW（`v_race_entries_valid` 等）は `data_division IN ('7','6')` でフィルタする。区分だけが `2` に戻ると成績列が残っていても VIEW から除外されるため、DB 層での monotonic 保護が必須である。

### 3.3 運用上の補足

過去日付への速報系 UPSERT を避ける運用（option=2 の適用範囲限定）も有効であるが、**当日レースの土曜夜再送**には効かない。上記 monotonic merge が根本対策である。

詳細なレコード別フローは [records.md](records.md) の RA/SE 節を参照する。

---

## 4. トランザクション管理

- **バッチトランザクション**: バッファがレコードを蓄積し、閾値到達時にバッチコミットする
- **ロールバック**: エラー発生時はロールバックして新規トランザクションを開始する
- **アトミック性**: レース単位（`race_id`）で `races` と `race_entries` の更新が「全成功」か「全失敗」のいずれかになること
- **デッドロック回避**: 複数レースを同時更新する場合は `race_id` 順にソートする
- **パーティションキー**: `race_entries` の UPSERT 時に `race_date`（パーティションキー）を必ず含める

---

## 5. 冗長フィールドの同期ルール

パフォーマンス最適化のため、`race_entries` テーブルには `races` テーブルからの冗長フィールドが含まれる。

| テーブル       | 冗長フィールド       | 元フィールド               | 用途                                           |
| -------------- | -------------------- | -------------------------- | ---------------------------------------------- |
| `race_entries` | `race_date`          | `races.race_date`          | 前走データ取得の JOIN 回避、パーティションキー |
| `race_entries` | `jockey_name`        | `jockeys.jockey_name`      | 出馬表取得の JOIN 回避（スナップショット）     |
| `race_entries` | `trainer_name`       | `trainers.trainer_name`    | 同上                                           |
| `race_entries` | `course_cd`          | `races.course_cd`          | 条件付き過去走検索の高速化                     |
| `race_entries` | `track_cd`           | `races.track_cd`           | 同上                                           |
| `race_entries` | `distance`           | `races.distance`           | 同上                                           |
| `race_entries` | `track_condition_cd` | `races.track_condition_cd` | 同上                                           |
| `race_entries` | `breed_cd`           | `horses.breed_cd`          | 出馬表取得の JOIN 回避                         |

### 同期ルール

- **`race_date`**: ETL 時に `races.race_date` から設定（必須）
- **`jockey_name`, `trainer_name`**: レース時点のスナップショット。マスタ更新後も過去の `race_entries` は更新しない。`fetch_jockey_trainer_names_with_cache()` でバッチ取得しキャッシュで DB アクセスを削減する
- **`track_cd`, `distance`, `track_condition_cd`**: `_sync_race_entries_redundant_batch()` で `races` から一括同期する

### 整合性チェック

```sql
SELECT re.race_id, re.race_date AS entries_date, r.race_date AS races_date
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE re.race_date != r.race_date;
```

実行タイミング: 日次バッチ（ETL 完了後）

---

## 6. テーブル別・提供タイミングとカラム投入

| テーブル                    | 投入元レコード | 提供タイミング | null になりうる主なカラムと理由                                                          |
| --------------------------- | -------------- | -------------- | ---------------------------------------------------------------------------------------- |
| **races**                   | RA             | 木曜〜         | `post_*`（事後情報）はレース終了後の RA まで null                                        |
| **race_entries**            | SE             | 木曜〜         | `post_*`（事後情報）はレース終了後の SE まで null。冗長化フィールドはマスタ未着時に null |
| **horses**                  | UM             | 随時           | UM 受信時に投入                                                                          |
| **jockeys**                 | KS             | 随時           | KS 受信時に投入                                                                          |
| **trainers**                | CH             | 随時           | CH 受信時に投入                                                                          |
| **owners**                  | BN             | 随時           | BN 受信時に投入                                                                          |
| **breeders**                | BR             | 随時           | BR 受信時に投入                                                                          |
| **courses**                 | CS             | 随時           | CS 受信時に投入                                                                          |
| **odds**                    | O1-O4          | 発売中         | 確定値（単勝〜馬単）                                                                     |
| **payouts**                 | HR             | レース後       | レース確定後に投入                                                                       |
| **races.post_ticket_pools** | H1, H6         | 確定後         | 券種別プール合計は確定後                                                                 |
| **race_entry_stats**        | CK             | レース後       | 2004 年以降のデータのみ                                                                  |
| **training_records**        | HC, WC         | 毎日           | 現状スキップ（将来有効化予定）                                                           |

### 運用上のポイント

- **事後情報（`post_*`）が null**: レース終了後の RA/SE がまだ来ていない。レース日以降の日付で再取得する
- **マスタ連携で null**: KS, CH, BN, UM 等を SE より先にロードする（6フェーズの順序で解決）
- **O5/O6**: パーサーは実装済みだが、ローダーでは投入しない設計である
- **派生フィールド**（`interval_days`, `post_speed_figure` 等）: データロード完了後に `refresh-derived` CLI で一括計算する

---

## 7. SQL パターン（UPSERT / UPDATE）

ETL で実際に使用している主要な SQL パターンを示す。

### 7.1 races（unnest バッチ UPSERT）

`loaders/races/core.py` で使用。

```sql
INSERT INTO races ({cols})
SELECT {select_list}
FROM (SELECT * FROM unnest({unnest_args}) AS t({unnest_cols})) t
ON CONFLICT (race_id) DO UPDATE SET
    race_name = COALESCE(EXCLUDED.race_name, races.race_name),
    distance = COALESCE(EXCLUDED.distance, races.distance),
    ...
    updated_at = CURRENT_TIMESTAMP;
```

### 7.2 race_entries（unnest バッチ UPSERT）

`loaders/races/entries.py` で使用。ユニーク制約 `(race_id, horse_number, race_date)` に基づく。

```sql
INSERT INTO race_entries ({cols})
SELECT {select_list}
FROM (SELECT * FROM unnest({unnest_args}) AS t({unnest_cols})) t
ON CONFLICT (race_id, horse_number, race_date) DO UPDATE SET
    horse_cd = EXCLUDED.horse_cd,
    jockey_cd = EXCLUDED.jockey_cd,
    ...
    updated_at = CURRENT_TIMESTAMP;
```

### 7.3 マスタデータ（SQLAlchemy insertmanyvalues）

`loaders/masters/` で使用。

```python
stmt = pg_insert(table).values(rows)
stmt = stmt.on_conflict_do_update(
    index_elements=[primary_key_column],
    set_={col: stmt.excluded[col] for col in update_columns},
)
conn.execute(stmt)
```

### 7.4 odds（insertmanyvalues / COPY 切替）

`loaders/odds.py` で使用。`ODDS_USE_COPY_STRATEGY` 設定に応じて2つの戦略を切り替える。

**COPY 戦略**（高速・大量データ向け）:

```sql
CREATE TEMP TABLE _odds_staging (...) ON COMMIT DROP;
COPY _odds_staging FROM STDIN WITH (FORMAT text, NULL '\N');
INSERT INTO odds SELECT * FROM _odds_staging
ON CONFLICT (race_id, odds_type, horse_numbers, race_date) DO UPDATE SET ...;
```

### 7.5 速報系 UPDATE（WH/WE/AV/JC/TC/CC）

`loaders/speed_report.py` で使用。パーティションプルーニングのため `race_date` を WHERE に含める。AV（取消・除外）は `apply_av_exception()` に集約し、`cli/realtime.py` から呼び出す（[records.md](records.md) §13、[../operations/realtime.md](../operations/realtime.md) §4.3）。管理 UI 出馬表の表示方針は [../admin-ui/README.md](../admin-ui/README.md) §4.2。

```sql
-- 馬体重（WH）
UPDATE race_entries SET body_weight = :body_weight, ...
WHERE race_id = :race_id AND horse_number = :horse_number
  AND race_date = CAST(:race_date AS date);

-- 騎手変更（JC）: 変更後を現行値、変更前を _before に保存
UPDATE race_entries SET
    jockey_cd = COALESCE(:jockey_cd, jockey_cd),
    jockey_cd_before = COALESCE(:jockey_cd_before, jockey_cd_before), ...
WHERE race_id = :race_id AND horse_number = :horse_number
  AND race_date = CAST(:race_date AS date);

-- 出走取消・競走除外（AV）: is_cancelled は常に TRUE（apply_av_exception）
UPDATE race_entries SET exception_cd = :exception_cd, is_cancelled = TRUE
WHERE race_id = :race_id AND horse_number = :horse_number
  AND race_date = CAST(:race_date AS date);
```

### 7.6 ゴーストレコード（スタブ）

`loaders/masters/stubs.py` で使用。マスタ未着時に暫定レコードを冪等に作成する。

```sql
INSERT INTO horses (horse_cd, horse_name, is_stub)
VALUES (:horse_cd, 'STUB', TRUE)
ON CONFLICT (horse_cd) DO NOTHING;
```

### 7.7 票数プール合計（H1/H6）

`loaders/odds.py` で使用。JSONB マージ更新。

```sql
UPDATE races
SET post_ticket_pools = COALESCE(post_ticket_pools, '{}'::jsonb) || :pools,
    updated_at = CURRENT_TIMESTAMP
WHERE race_id = :race_id;
```

### 7.8 パターンまとめ

| パターン                              | 実装箇所                              | 説明                                 |
| ------------------------------------- | ------------------------------------- | ------------------------------------ |
| `unnest()` バッチ INSERT              | `loaders/races/`                      | 配列を展開して1クエリで複数行を投入  |
| `pg_insert().on_conflict_do_update()` | `loaders/masters/`, `loaders/odds.py` | SQLAlchemy の PostgreSQL 方言 UPSERT |
| `ANY()` バッチルックアップ            | `loaders/races/entries.py`            | 配列パラメータで IN 句相当           |
| `COALESCE(:new, col)`                 | `loaders/speed_report.py`             | NULL でない場合のみ更新              |
| `_before` カラム                      | `loaders/speed_report.py`             | 変更前の値を保持                     |
| JSONB マージ (`\|\|`)                 | `loaders/odds.py`                     | 既存 JSONB に追加・更新              |
| `INSERT ... ON CONFLICT DO NOTHING`   | `loaders/masters/stubs.py`            | ゴーストレコードの冪等作成           |
| パーティションキー付き WHERE          | `loaders/speed_report.py`             | `race_date` でプルーニング有効化     |
| COPY FROM STDIN                       | `loaders/odds.py`, `loaders/stats.py` | 大量データの高速投入                 |

---

## 8. バッチサイズ定数

`orchestration/constants.py` に定義されているバッチサイズ定数。

| 定数名                       | 値     | 定義場所                     | 用途                                     |
| ---------------------------- | ------ | ---------------------------- | ---------------------------------------- |
| `MASTER_BATCH_UPSERT_SIZE`   | 1000   | `orchestration/constants.py` | マスタ系バッチ UPSERT の1回あたり件数    |
| `MASTER_BATCH_COMMIT_SIZE`   | 3000   | `orchestration/constants.py` | マスタ系コミット間隔                     |
| `RACES_BATCH_COMMIT_SIZE`    | 20     | `orchestration/constants.py` | レースフェーズのコミット間隔（レース数） |
| `ODDS_BATCH_SIZE`            | 10000  | `orchestration/constants.py` | オッズ一括投入のバッチサイズ             |
| `ODDS_COMMIT_EVERY_BATCHES`  | 10     | `orchestration/constants.py` | オッズコミット間隔（バッチ回数）         |
| `ODDS_USE_COPY_STRATEGY`     | True   | `loaders/odds.py`            | COPY 戦略の有効化フラグ                  |
| `MINING_BATCH_UPSERT_SIZE`   | 2000   | `orchestration/constants.py` | マイニングバッチ UPSERT の1回あたり件数  |
| `MINING_BATCH_COMMIT_SIZE`   | 5000   | `orchestration/constants.py` | マイニングコミット間隔                   |
| `BREEDING_BATCH_UPSERT_SIZE` | 1000   | `orchestration/constants.py` | 血統バッチ UPSERT の1回あたり件数        |
| `BREEDING_BATCH_COMMIT_SIZE` | 5000   | `orchestration/constants.py` | 血統コミット間隔                         |
| `STATS_BATCH_UPSERT_SIZE`    | 10000  | `orchestration/constants.py` | CK バッチ UPSERT（COPY 戦略）            |
| `STATS_BATCH_COMMIT_SIZE`    | 50000  | `orchestration/constants.py` | CK コミット間隔                          |
| `JV_READ_BUFFER_SIZE`        | 110000 | `orchestration/constants.py` | JVRead バッファサイズ（H6 対応）         |

---

## 関連ドキュメント

- [jvlink-bridge.md](jvlink-bridge.md): C# ブリッジの仕様
- [records.md](records.md): レコード種別ごとの処理詳細
- [encoding.md](encoding.md): 文字コード変換・データ型変換
- [column-gap.md](column-gap.md): カラム取得ギャップ分析
- [テーブル定義（マスタ）](../database/tables-master.md)
- [テーブル定義（レース）](../database/tables-races.md)
- [テーブル定義（オッズ）](../database/tables-odds.md)
- [テーブル定義（補助）](../database/tables-auxiliary.md)
- [リレーション](../database/relationships.md)
- [クエリパターン](../database/query-patterns.md)
- `references/JVData_IF_Specifications.pdf`: JV-Link API 仕様書
- `references/JVData_Struct.cs`: JV-Data 構造体定義
