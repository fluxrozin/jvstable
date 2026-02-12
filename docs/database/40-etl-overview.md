# ETL概要

JV-Dataを正本（Primary Source）とし、外部データで補完するETLのデータルール・SQLパターンを定義する。テーブルへの投入タイミング、冗長フィールドの同期、更新ルールなど、**DB 側から見た ETL 仕様**を記述する。

ETL パイプラインのアプリケーション側の設計（フェーズ構成、オーケストレーション、バッファ、進捗管理など）は [02-architecture.md](../app/spec/02-architecture.md) を参照すること。

---

## 目次

1. [概要](#1-概要)
2. [JV-Data提供データの全体像](#2-jv-data提供データの全体像)
3. [データ更新ルール](#3-データ更新ルール)
4. [トランザクション管理](#4-トランザクション管理)
5. [冗長フィールドの同期ルール](#5-冗長フィールドの同期ルール)
6. [テーブル別・提供タイミングとカラム投入](#6-テーブル別提供タイミングとカラム投入)
7. [SQL パターン（UPSERT/UPDATE）](#7-sql-パターンupsertupdate)

**カラム取得状況の確認**: 設計書の全テーブル・全カラムが現行 ETL で取得・投入されているかは [43-etl-column-gap.md](43-etl-column-gap.md)（ETL カラム取得ギャップ分析）を参照すること。コース情報（CS）の詳細 ETL は [41-etl-records.md#7-コース情報cs](41-etl-records.md#7-コース情報cs) を参照すること。

---

## 1. 概要

**設計方針**:

- **JV-Dataを正本（Primary Source）** とし、外部データはあくまで補完用の**副本（Secondary Source）** と位置付ける
- 外部サイトの仕様変更によるシステム停止リスクを最小化する（Fail-Soft設計）
- スクレイピングは利用規約を遵守し、サーバー負荷に配慮した設計とする

---

## 2. JV-Data提供データの全体像

### 2.1 レコード種別一覧（32種類）

| レコードID | 名称 | 構造体 | 提供タイミング | 用途 |
|:---:|--------|--------|--------------|------|
| TK | 特別登録馬 | JV_TK_TOKUUMA | 週初〜 | 出馬予定 |
| RA | レース詳細 | JV_RA_RACE | 木曜〜 | レース基本情報 |
| SE | 馬毎レース情報 | JV_SE_RACE_UMA | 木曜〜 | 出馬表・成績 |
| HR | 払戻 | JV_HR_PAY | レース後 | 払戻金 |
| H1 | 票数1 | JV_H1_HYOSU_ZENKAKE | 確定後 | 票数（単〜3連複） |
| H6 | 票数6 | JV_H6_HYOSU_SANRENTAN | 確定後 | 票数（3連単） |
| O1 | オッズ1 | JV_O1_ODDS_TANFUKUWAKU | 発売中 | 単複枠オッズ |
| O2 | オッズ2 | JV_O2_ODDS_UMAREN | 発売中 | 馬連オッズ |
| O3 | オッズ3 | JV_O3_ODDS_WIDE | 発売中 | ワイドオッズ |
| O4 | オッズ4 | JV_O4_ODDS_UMATAN | 発売中 | 馬単オッズ |
| O5 | オッズ5 | JV_O5_ODDS_SANREN | 発売中 | 3連複オッズ（**ローダーで投入しない**） |
| O6 | オッズ6 | JV_O6_ODDS_SANRENTAN | 発売中 | 3連単オッズ（**ローダーで投入しない**） |
| UM | 競走馬マスタ | JV_UM_UMA | 随時 | 馬基本情報・血統 |
| KS | 騎手マスタ | JV_KS_KISYU | 随時 | 騎手情報 |
| CH | 調教師マスタ | JV_CH_CHOKYOSI | 随時 | 調教師情報 |
| BR | 生産者マスタ | JV_BR_BREEDER | 随時 | 生産者情報 |
| BN | 馬主マスタ | JV_BN_BANUSI | 随時 | 馬主情報 |
| HN | 繁殖馬マスタ | JV_HN_HANSYOKU | 随時 | 繁殖馬情報 |
| SK | 産駒マスタ | JV_SK_SANKU | 随時 | 産駒情報 |
| CK | 出走別着度数 | JV_CK_UMA | レース後 | 馬別成績統計 |
| RC | レコードマスタ | JV_RC_RECORD | 随時 | コースレコード |
| HC | 坂路調教 | JV_HC_HANRO | 毎日 | 坂路調教タイム |
| WC | ウッドチップ調教 | JV_WC_WOOD | 毎日 | ウッド調教タイム |
| HS | 競走馬市場取引価格 | JV_HS_SALE | 随時 | セリ価格 |
| HY | 馬名の意味由来 | JV_HY_BAMEIORIGIN | 随時 | 馬名由来 |
| YS | 開催スケジュール | JV_YS_SCHEDULE | 年末・随時 | 開催予定 |
| BT | 系統情報 | JV_BT_KEITO | 随時 | 血統系統 |
| CS | コース情報 | JV_CS_COURSE | 随時 | コース説明 |
| DM | タイム型マイニング予想 | JV_DM_INFO | 前日〜当日 | AI予想（タイム） |
| TM | 対戦型マイニング予想 | JV_TM_INFO | 前日〜当日 | AI予想（スコア） |
| WF | 重勝式(WIN5) | JV_WF_INFO | WIN5確定時 | WIN5情報（**対象外**: 本プロジェクトでは取得しない） |
| JG | 競走馬除外情報 | JV_JG_JOGAIBA | 出馬確定時 | 除外馬情報 |

### 2.2 速報系レコード（当日情報）

| レコードID | 名称 | 構造体 | 提供タイミング | 用途 |
|:---:|--------|--------|--------------|------|
| WH | 馬体重 | JV_WH_BATAIJYU | 当日発表時 | 馬体重 |
| WE | 天候馬場状態 | JV_WE_WEATHER | 随時 | 天候・馬場 |
| AV | 出走取消・競走除外 | JV_AV_INFO | 発生時 | 取消・除外 |
| JC | 騎手変更 | JV_JC_INFO | 発生時 | 騎手変更 |
| TC | 発走時刻変更 | JV_TC_INFO | 発生時 | 時刻変更 |
| CC | コース変更 | JV_CC_INFO | 発生時 | コース変更 |

---

## 3. データ更新ルール

**原則: 最新の情報で上書き更新（Overwrite）する。ただし確定値を速報値で上書きしてはならない。**

JV-Dataは、同一のレースに対して時間の経過とともに複数のレコード（速報系、確定系）を提供する。更新方針は次のとおりとする。

- **上書きしてよい**: 速報→速報、速報→確定、未登録→速報、未登録→確定。
- **上書きしてはならない**: 確定→速報（既に確定値が入っている行を、後から届いた速報で上書きしない）。

対象テーブルは、速報と確定の両方を受け取り得るもの（odds, odds_win_history, dm_mining_predictions, tm_mining_predictions。races / race_entries の事後情報が速報成績・確定成績の両方で提供される場合も同様）である。

**行単位の data_kbn が有効なテーブル**: 1 件の JV レコードが 1 DB 行（または同一データ区分の複数行）に対応するテーブル（odds, odds_win_history, dm_mining_predictions, tm_mining_predictions）では、行ごとに data_kbn を投入し、DO UPDATE に「既存が確定かつ今回が速報のときは更新しない」条件を付ければ上書き禁止を保証できる。

**複合体テーブル（races, race_entries）**: 1 行が複数の JV レコード種別・複数回の更新の複合体であるテーブルでは、行単位の 1 個の data_kbn では「どの列が速報か確定か」を区別できず意味がない。上書き禁止を保証するには、列単位または論理グループ単位の制御（例: 事後情報列は「確定成績の SE のときだけ更新する」と ETL で制御する）が必要である。

**現状の ETL はデータ区分を投入しておらず、単純な ON CONFLICT DO UPDATE のため、実行順序によっては確定値が速報値で上書きされるリスクがある。** 区別の投入と条件付き更新の詳細は [12-tables-odds.md](12-tables-odds.md) の「確定値と速報値の区別」を参照する。

**現実的な運用（推奨）**: **過去の日付のデータに対して、速報データによる更新をかけない。** 過去日付（すでに確定値が option=1 で投入済みの日付）には速報による UPSERT を適用しない。これにより、データ区分を投入せずとも「確定を速報で上書きしない」を保証できる。詳細は [03-scenarios.md](../app/operations/03-scenarios.md) の日次更新を参照する。

---

## 4. トランザクション管理

データの整合性を保つため、以下の方針でトランザクションを管理する。

**方針**:

- **バッチトランザクション**: バッファがレコードを蓄積し、閾値到達時にバッチコミットする（アプリケーション側のバッファ設計は [02-architecture.md](../app/spec/02-architecture.md) を参照）
- **ロールバック**: エラー発生時はロールバックして新規トランザクションを開始する

**DB レベルの要件**:

- **アトミック性の保証**: レース単位（`race_id`）で `races` と `race_entries` の更新が「全成功」か「全失敗」のいずれかになること
- **デッドロック回避**: 複数のレースを同時に更新する場合、`race_id`順にソートしてから処理する
- **パーティションキーの一貫性**: `race_entries` の UPSERT 時に `race_date`（パーティションキー）を必ず含めること

---

## 5. 冗長フィールドの同期ルール

パフォーマンス最適化のため、`race_entries`テーブルには`races`テーブルから冗長化されたフィールドが含まれている。これらのフィールドは、データ整合性を保つため、ETL処理時に必ず同期する必要がある。

### 冗長化フィールド一覧

| テーブル | 冗長フィールド | 元フィールド | 用途 |
|---------|--------------|------------|------|
| `race_entries` | `race_date` | `races.race_date` | 前走データ取得時のJOIN回避、パーティションキー |
| `race_entries` | `jockey_name` | `jockeys.jockey_name` | 出馬表取得時のJOIN回避（スナップショット） |
| `race_entries` | `trainer_name` | `trainers.trainer_name` | 出馬表取得時のJOIN回避（スナップショット） |
| `race_entries` | `course_cd` | `races.course_cd` | 条件付き過去走検索の高速化 |
| `race_entries` | `track_cd` | `races.track_cd` | 条件付き過去走検索の高速化 |
| `race_entries` | `distance` | `races.distance` | 条件付き過去走検索の高速化 |
| `race_entries` | `track_condition_cd` | `races.track_condition_cd` | 条件付き過去走検索の高速化 |
| `race_entries` | `breed_cd` | `horses.breed_cd` | 出馬表取得時のJOIN回避（スナップショット） |

### 同期ルール

**基本原則**: 冗長フィールドは、元フィールドの値から**常に同期**する。

**race_entries.race_date の同期**:

`race_entries.race_date`は`races.race_date`から取得した冗長フィールドであり、パーティションキーとして使用されるため、**必須で同期**する必要がある。

```sql
-- race_entries挿入時の同期例
INSERT INTO race_entries (
    race_id,
    horse_cd,
    race_date,
    horse_number,
    ...
)
SELECT 
    :race_id,
    :horse_cd,
    (SELECT race_date FROM races WHERE race_id = :race_id) AS race_date,
    :horse_number,
    ...
FROM staging_table;
```

**順延レースの管理**:

新設計では `race_id` に開催日（YYYYMMDD）が埋め込まれているため、順延レースは別の `race_id` として管理される。同一 `race_id` で `race_date` が変わることはない。

- **中止レコード**: 元日程の `race_id`（例: `202003290603`）に `status='CANCELLED'`、`postponed_to_date` で順延先を記録
- **実施レコード**: 順延先の `race_id`（例: `202003310603`）に `status='COMPLETED'`、`original_date` で元日程を記録
- **status の優先度**: UPSERT 時に CANCELLED > COMPLETED > SCHEDULED の優先度で status を更新し、確定状態が下位に戻ることを防ぐ
- **順延リンク**: `link_postponed_races()` がロード時および `link-postponed` コマンドで両レコードを紐付ける

旧設計の `GREATEST()`・`data_division='7'` 優先 dedup・`race_date` 正規化ステップ・`sync_race_date` トリガーはすべて廃止した。

**race_entries.jockey_name, trainer_name の同期**:

`race_entries.jockey_name`と`race_entries.trainer_name`は、レース時点のスナップショットとして保持する。マスタデータ（`jockeys`, `trainers`）が更新されても、過去の`race_entries`レコードは更新しない。`fetch_jockey_trainer_names_with_cache()` でバッチ取得し、メモリキャッシュで DB アクセスを削減する。

### 整合性チェック

冗長フィールドの整合性を保つため、定期的に整合性チェックを実行する。

```sql
-- race_entries.race_dateとraces.race_dateの整合性チェック
SELECT
    re.race_id,
    re.race_date AS entries_date,
    r.race_date AS races_date,
    COUNT(*) AS mismatch_count
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE re.race_date != r.race_date
GROUP BY re.race_id, re.race_date, r.race_date;
```

**実行タイミング**: 日次バッチ（ETL完了後）

---

## 6. テーブル別・提供タイミングとカラム投入

各テーブルの「まだ入っていないカラム」は、**JV-Data の提供タイミング**および**参照元テーブルのロード順**で決まる。ソースがその時点で値を送っていない、または参照先マスタが未ロードのため、DB には null（または 0）のままになる。

| テーブル | 投入元レコード | 提供タイミング | null／未投入になりうる主なカラムと理由 |
|----------|---------------------------|----------------|----------------------------------------|
| **races** | RA | 木曜〜 | `post_finisher_count`, `post_lap_time`, `post_first_3f_time`, `post_last_3f_time` 等の **事後情報**（`post_`付き）はレース終了後の RA が来るまで null。 |
| **race_entries** | SE（RA と同時に必要） | 木曜〜 | **事後情報**（`post_final_position`, `post_time`, `post_prize_money` 等）はレース終了後の SE が来るまで null。**冗長化フィールド**（`jockey_name`, `trainer_name`, `owner_cd`, `breed_cd`）は、対応するマスタ（KS, CH, BN, UM）が先にロードされていないと null またはゴーストになる。 |
| **horses** | UM | 随時 | 血統・馬名等は UM 受信時に投入。 |
| **jockeys** | KS | 随時 | 騎手名等は KS 受信時に投入。 |
| **trainers** | CH | 随時 | 調教師名等は CH 受信時に投入。 |
| **owners** | BN | 随時 | 馬主名等は BN 受信時に投入。 |
| **breeders** | BR | 随時 | 生産者情報は BR 受信時に投入。 |
| **courses** | CS | 随時 | コース説明・改修日等は CS 受信時に投入。 |
| **odds** | O1（単複枠確定値）・O2〜O4 | 発売中 | 単勝・複勝・枠連・馬連・ワイド・馬単の**確定値（事後情報）**を格納。 |
| **payouts** | HR | レース後 | `payout_amount`, `popularity` はレース確定後でないと入らない。 |
| **races.post_ticket_pools** | H1, H6 | 確定後 | 券種別プール合計・返還は H1/H6 の HyoTotal から投入。 |
| **race_entry_stats** | CK | レース後 | 出走別着度数。SNAP（旧フォーマット）→ SNPN（新フォーマット）の 2 段階で取得。2004 年以降のデータのみ提供。races テーブルに存在しない race_id のレコードは SQL レベルで除外される。 |
| **training_records** | HC, WC | 毎日 | 調教日・タイム等は HC/WC 受信時に投入。 |

### 運用上のポイント（全テーブル共通）

- **事後情報（post_ 付き）が null**: レース終了後の RA/SE がまだ来ていない。→ レース日以降の日付で再取得する。
- **マスタ連携で null（jockey_name, trainer_name, owner_cd 等）**: KS, CH, BN, UM 等を **SE より先に** ロードするか、同一バッチ内でマスタを先に取り込む。
- **出走別着度数（CK）が null**: SNAP/SNPN ストリームがまだ実行されていない。→ `--phase stats` で取得する。CK データは 2004 年以降のデータのみ提供される。
- **オッズ・払戻・票数**: odds には単勝・複勝・枠連・馬連・ワイド・馬単の確定値（O1 単複枠＋O2〜O4）を投入。O1 時系列は odds_win_history。HR は payouts。H1/H6 の HyoTotal は races.post_ticket_pools に投入。O5/O6 はパースせず読み飛ばす。
- **派生フィールド（interval_days, post_speed_figure, post_pace_position_4c_ratio 等）**: データロード完了後に Python の `derived_columns.py` で一括計算・更新する。日次更新または手動ロードのたびに実行される。DB 側のプロシージャは使用しない。詳細は [50-ml-features.md](50-ml-features.md) および [02-architecture.md](../app/spec/02-architecture.md) を参照すること。

---

## 7. SQL パターン（UPSERT/UPDATE）

ETL で実際に使用されている主要な SQL パターンを示す。

### 7.1 races テーブル（unnest バッチ UPSERT）

`loaders/races/core.py` で使用。`unnest()` 配列を使ったバッチ UPSERT で、1回のクエリで複数レースを投入する。

```sql
INSERT INTO races ({cols})
SELECT {select_list}
FROM (SELECT * FROM unnest({unnest_args}) AS t({unnest_cols})) t
ON CONFLICT (race_id) DO UPDATE SET
    race_date = GREATEST(races.race_date, EXCLUDED.race_date),
    race_name = COALESCE(EXCLUDED.race_name, races.race_name),
    distance = COALESCE(EXCLUDED.distance, races.distance),
    track_cd = COALESCE(EXCLUDED.track_cd, races.track_cd),
    ...
    updated_at = CURRENT_TIMESTAMP;
```

**race_date の GREATEST ルール**: 順延（代替開催）により同一 `race_id` で `data_division` ごとに異なる `race_date` が提供されるケースがある（例: 番組 div='9' は元日程 3/29、確定 div='7' は実開催日 3/31）。`GREATEST` を使うことで常に最新（＝実際の開催日）の日付を保持する。順延レースは必ず後日に開催されるため、大きい方の日付が正しい。

### 7.2 race_entries テーブル（unnest バッチ UPSERT）

`loaders/races/entries.py` で使用。ユニーク制約 `(race_id, horse_number, race_date)` に基づく UPSERT である。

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

`loaders/masters/*.py` で使用。`pg_insert().on_conflict_do_update()` による UPSERT である。

```python
# horses, jockeys, trainers, owners, breeders 共通パターン
stmt = pg_insert(table).values(rows)
stmt = stmt.on_conflict_do_update(
    index_elements=[primary_key_column],
    set_={col: stmt.excluded[col] for col in update_columns},
)
conn.execute(stmt)
```

### 7.4 odds テーブル（insertmanyvalues / COPY 切替）

`loaders/odds.py` で使用。`ODDS_USE_COPY_STRATEGY` 設定に応じて2つの戦略を切り替える。

**insertmanyvalues 戦略**（デフォルト）:

```python
stmt = pg_insert(_odds_table).values(valid_rows)
stmt = stmt.on_conflict_do_update(
    index_elements=["race_id", "odds_type", "horse_numbers", "race_date"],
    set_={
        "horse_number_1": stmt.excluded.horse_number_1,
        "odds_value": stmt.excluded.odds_value,
        "odds_low": stmt.excluded.odds_low,
        "odds_high": stmt.excluded.odds_high,
        "popularity": stmt.excluded.popularity,
        "announcement_time": stmt.excluded.announcement_time,
        "jv_created_date": stmt.excluded.jv_created_date,
    },
)
conn.execute(stmt)
```

**COPY 戦略**（高速・大量データ向け）:

```sql
-- 一時テーブルに COPY → 本テーブルへ UPSERT
CREATE TEMP TABLE _odds_staging (...) ON COMMIT DROP;
COPY _odds_staging FROM STDIN WITH (FORMAT text, NULL '\N');
INSERT INTO odds SELECT * FROM _odds_staging
ON CONFLICT (race_id, odds_type, horse_numbers, race_date) DO UPDATE SET ...;
```

### 7.5 odds_win_history テーブル（insertmanyvalues）

`loaders/odds.py` で使用。単勝オッズの時系列データを投入する。

```python
stmt = pg_insert(_odds_win_history_table).values(valid_rows)
stmt = stmt.on_conflict_do_update(
    index_elements=["race_id", "horse_number", "announcement_timestamp", "race_date"],
    set_={
        "odds_value": stmt.excluded.odds_value,
        "popularity": stmt.excluded.popularity,
        "data_kbn": stmt.excluded.data_kbn,
        "jv_created_date": stmt.excluded.jv_created_date,
    },
)
```

### 7.6 payouts テーブル（insertmanyvalues）

`loaders/odds.py` で使用。払戻データを投入する。

```python
stmt = pg_insert(_payouts_table).values(valid_rows)
stmt = stmt.on_conflict_do_update(
    index_elements=["race_id", "payout_type", "horse_numbers"],
    set_={
        "payout_amount": stmt.excluded.payout_amount,
        "popularity": stmt.excluded.popularity,
        "jv_created_date": stmt.excluded.jv_created_date,
    },
)
```

### 7.7 マイニング予想（バッチ UPSERT）

`loaders/mining.py` で使用。DM / TM のマイニング予想を投入する。投入前に `race_id` の存在を事前チェックし、存在しないレースの予想はスキップする。

```sql
-- DM（タイム型）
INSERT INTO dm_mining_predictions (
    race_id, horse_number, prediction_phase,
    dm_time, dm_error_plus, dm_error_minus, made_date, made_hm
) VALUES (...)
ON CONFLICT (race_id, horse_number, prediction_phase) DO UPDATE SET
    dm_time = EXCLUDED.dm_time,
    dm_error_plus = EXCLUDED.dm_error_plus,
    dm_error_minus = EXCLUDED.dm_error_minus,
    made_date = EXCLUDED.made_date,
    made_hm = EXCLUDED.made_hm,
    updated_at = CURRENT_TIMESTAMP;

-- TM（対戦型）
INSERT INTO tm_mining_predictions (
    race_id, horse_number, prediction_phase, tm_score, made_date, made_hm
) VALUES (...)
ON CONFLICT (race_id, horse_number, prediction_phase) DO UPDATE SET
    tm_score = EXCLUDED.tm_score,
    made_date = EXCLUDED.made_date,
    made_hm = EXCLUDED.made_hm,
    updated_at = CURRENT_TIMESTAMP;
```

### 7.8 ゴーストレコード（スタブ）の自動作成

`loaders/masters/stubs.py` で使用。マスタデータが未着の場合、`INSERT ... ON CONFLICT DO NOTHING` で暫定レコードを作成する。`ensure_stub_masters_for_race_entries_batch()` でバッチ内の全 SE リストから必要なスタブ（horse_cd, jockey_cd, trainer_cd, owner_cd）を一括作成する。

```sql
INSERT INTO horses (horse_cd, horse_name, is_stub)
VALUES (:horse_cd, 'STUB', TRUE)
ON CONFLICT (horse_cd) DO NOTHING;
```

### 7.9 エラーログの記録（Fail-Soft）

`infra/error_logging.py` で使用。ETL 処理中のエラーを DB に記録する。この関数自体が例外を投げない設計（Fail-Soft の Fail-Soft）であり、DB 書き込みに失敗した場合はロガーにフォールバックする。

```sql
INSERT INTO error_logs
    (process_name, error_type, severity_level,
     error_message, stack_trace,
     source_table, source_record_id, error_data)
VALUES
    (:process_name, :error_type, :severity_level,
     :error_message, :stack_trace,
     :source_table, :source_record_id, :error_data);
```

### 7.10 冗長フィールドの同期（UPDATE）

`loaders/races/entries.py` で使用。`races` テーブルの `track_cd`, `distance`, `track_condition_cd` を `race_entries` に同期する。

```sql
-- 単一レース
UPDATE race_entries e SET
    track_cd = r.track_cd,
    distance = r.distance,
    track_condition_cd = r.track_condition_cd,
    updated_at = CURRENT_TIMESTAMP
FROM races r
WHERE r.race_id = e.race_id AND e.race_id = :race_id;

-- バッチ（複数レース一括）
UPDATE race_entries e SET
    track_cd = r.track_cd,
    distance = r.distance,
    track_condition_cd = r.track_condition_cd,
    updated_at = CURRENT_TIMESTAMP
FROM races r
WHERE r.race_id = e.race_id AND e.race_id = ANY(:race_ids);
```

### 7.11 速報系 UPDATE（WH/WE/AV/JC/TC/CC）

`loaders/speed_report.py` で使用。パーティションプルーニングを有効にするため `race_date` を WHERE 条件に含めている。

```sql
-- 馬体重（WH）
UPDATE race_entries SET
    body_weight = :body_weight, weight_diff_sign = :weight_diff_sign,
    weight_diff = :weight_diff, updated_at = CURRENT_TIMESTAMP
WHERE race_id = :race_id AND horse_number = :horse_number
  AND race_date = CAST(:race_date AS date);

-- 天候馬場（WE）: race_id_prefix で一括更新、_before カラムに変更前を保持
UPDATE races SET
    weather_cd = COALESCE(:weather_cd, weather_cd),
    track_condition_cd = COALESCE(:track_condition_cd, track_condition_cd),
    weather_cd_before = COALESCE(:weather_cd_before, weather_cd_before),
    track_condition_cd_before = COALESCE(:track_condition_cd_before, track_condition_cd_before),
    updated_at = CURRENT_TIMESTAMP
WHERE race_id LIKE :prefix_pattern;

-- 出走取消（AV）
UPDATE race_entries SET
    exception_cd = :exception_cd, is_cancelled = TRUE, updated_at = CURRENT_TIMESTAMP
WHERE race_id = :race_id AND horse_number = :horse_number
  AND race_date = CAST(:race_date AS date);

-- 騎手変更（JC）: 変更後を現行値、変更前を _before に保存
UPDATE race_entries SET
    jockey_cd = COALESCE(:jockey_cd, jockey_cd),
    jockey_name = COALESCE(:jockey_name, jockey_name),
    apprentice_cd = COALESCE(:apprentice_cd, apprentice_cd),
    jockey_cd_before = COALESCE(:jockey_cd_before, jockey_cd_before),
    jockey_name_before = COALESCE(:jockey_name_before, jockey_name_before),
    apprentice_cd_before = COALESCE(:apprentice_cd_before, apprentice_cd_before),
    updated_at = CURRENT_TIMESTAMP
WHERE race_id = :race_id AND horse_number = :horse_number
  AND race_date = CAST(:race_date AS date);

-- 発走時刻変更（TC）
UPDATE races SET
    start_time = COALESCE(:start_time, start_time),
    start_time_before = COALESCE(:start_time_before, start_time_before),
    updated_at = CURRENT_TIMESTAMP
WHERE race_id = :race_id;

-- コース変更（CC）
UPDATE races SET
    distance = COALESCE(:distance, distance), track_cd = COALESCE(:track_cd, track_cd),
    distance_before = COALESCE(:distance_before, distance_before),
    track_cd_before = COALESCE(:track_cd_before, track_cd_before),
    updated_at = CURRENT_TIMESTAMP
WHERE race_id = :race_id;
```

### 7.12 票数プール合計（H1/H6 → races.post_ticket_pools）

`loaders/odds.py` で使用。JSONB マージ更新パターンである。

```sql
UPDATE races
SET post_ticket_pools = COALESCE(post_ticket_pools, '{}'::jsonb) || :pools,
    updated_at = CURRENT_TIMESTAMP
WHERE race_id = :race_id;
```

### 7.13 共通パターンまとめ

| パターン | 実装箇所 | 説明 |
| --- | --- | --- |
| `unnest()` バッチ INSERT | `loaders/races/` | 配列を展開して1クエリで複数行を投入 |
| `pg_insert().on_conflict_do_update()` | `loaders/masters/`, `loaders/odds.py` | SQLAlchemy の PostgreSQL 方言による UPSERT |
| `ANY()` バッチルックアップ | `loaders/races/entries.py`, `loaders/odds.py` | 配列パラメータで IN 句相当の一括検索 |
| `COALESCE(:new, col)` | `loaders/speed_report.py`, `loaders/races/core.py` | NULL でない場合のみ更新 |
| `_before` カラム | `loaders/speed_report.py` | 変更前の値を保持 |
| JSONB マージ (`\|\|`) | `loaders/odds.py` | 既存 JSONB に追加・更新 |
| `INSERT ... ON CONFLICT DO NOTHING` | `loaders/masters/stubs.py` | ゴーストレコードの冪等作成 |
| パーティションキー付き WHERE | `loaders/speed_report.py` | `race_date` を WHERE に含めてプルーニングを有効化 |
| キャッシュ併用クエリ | `loaders/races/entries.py`, `loaders/races/core.py` | メモリキャッシュで DB アクセスを削減 |
| 並列フラッシュ | `orchestration/buffers/odds.py` | `ThreadPoolExecutor` で複数コネクション並列書き込み |
| race_id 存在チェック | `loaders/mining.py` | 投入前に `SELECT race_id FROM races WHERE race_id IN (...)` で存在確認 |

---

## 関連ドキュメント

- [41-etl-records.md](41-etl-records.md): JV-Dataレコード種別と処理方法
- [42-etl-encoding.md](42-etl-encoding.md): 文字コード変換・正規化
- [43-etl-column-gap.md](43-etl-column-gap.md): スキーマカラムギャップ分析
- [32-query-patterns.md](32-query-patterns.md): 参照クエリパターン
- [02-architecture.md](../app/spec/02-architecture.md): ETLアーキテクチャ・オーケストレーション（アプリケーション側）
