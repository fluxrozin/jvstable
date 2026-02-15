# コマンド一覧

JVStable の CLI コマンドと主なオプションを説明する。

---

## 1. init-db

スキーマを初期化する。

```bash
uv run python -m jvstable.cli init-db [オプション]
```

| オプション | 説明 |
|------------|------|
| `--no-recreate-database` | DB を再作成せず、既存 DB 内の MV/VIEW/TABLE を DROP してから init.sql を実行する（DROP DATABASE 権限が無い場合や他接続を切らずに済ませたい場合） |
| `--no-seed-code-masters` | code_masters シードを投入しない |
| `--log-file PATH` | ログ出力先ファイル（既定: `logs/jvstable.log`） |

**動作**:

- **デフォルト**: `DROP DATABASE` + `CREATE DATABASE` で DB を再作成してから `schemas/init.sql` を実行する（既存データは消え、所要時間はデータ量にほぼ依存しない）。
- **注意**: DROP/CREATE には DB 作成権限（CREATEDB またはスーパーユーザ）が必要。対象 DB に接続中の他セッション（pgAdmin 等）は `pg_terminate_backend` で切断される。
- **`--no-recreate-database`** 指定時: DB はそのままで、public 内の MV/VIEW/TABLE を DROP してから init.sql を実行する。データ量が多いと DROP に時間がかかることがある（従来の挙動）。
- 既定で `schemas/seeds/code_masters.sql` を投入する。

**クリーンアップ**: DB 再構築に合わせて、以下の関連ファイルも自動的にクリーンアップする。

| 対象 | 処理 |
|------|------|
| `logs/load_progress.json` | 進捗をリセット（全フェーズを未完了に戻す） |
| `data/dump/` | ダンプディレクトリごと削除 |
| `logs/test_*.log` | テスト生成物のため削除 |
| `logs/*.log`（上記以外） | `logs/archive/` にタイムスタンプ付きでアーカイブ |

**admin-ui サービスの自動停止・再開**: NSSM で `jvstable-admin-ui` サービスが実行中の場合、ログファイルのロックを解放するため自動的に停止し、処理完了後に再開する。管理者権限が必要な場合は `gsudo` または `sudo`（Windows 11 24H2+）経由で昇格を試みる。権限が取得できない場合はログのアーカイブがスキップされるが、init-db 自体は正常に進行する。

> **ヒント**: 完全なクリーンアップを行いたい場合は、事前に admin-ui サービスを手動停止しておくと確実である。
>
> ```powershell
> # gsudo がある場合
> gsudo nssm stop jvstable-admin-ui
> # または管理者 PowerShell で
> nssm stop jvstable-admin-ui
> ```

**所要時間**: デフォルト（DB 再作成）では数十秒で完了する。`--no-recreate-database` を使う場合は、既存データが多いと DROP に時間がかかることがある。

---

## 2. load-data

指定期間のデータを取得して保存する。

```bash
uv run python -m jvstable.cli load-data [オプション]
```

### 2.1 オプション

| オプション | 説明 |
|------------|------|
| `--start-date` | 取得開始日（YYYY-MM-DD）。省略時は実行日の3日前 |
| `--end-date` | 取得終了日（YYYY-MM-DD）。省略時は実行日の3日後 |
| `--phase` | 取得対象（masters / races / stats / odds / mining / **pedigree**）。省略時は一連実行（--setup でないときは masters → pedigree → races → stats → odds → mining。--setup 時は races → stats → odds → mining のみ）。**stats** は SNAP → SNPN ストリームで CK（出走別着度数）を取得し race_entry_stats に投入する（2004 年以降のデータのみ提供）。**pedigree** は BLDN ストリームで繁殖馬マスタ（HN）を取得し breeding_horses に投入する（4・5 代閉包用）。**注意**: 個別指定時は `masters → pedigree → races → stats → odds → mining` の順序を守ること。特に stats / odds / mining フェーズは races テーブルに存在する race_id を前提とするため、races フェーズの後に実行する必要がある。 |
| `--setup` | option=4（セットアップ）で取得。初回構築時に使用 |
| `--force` | 完了済みフェーズもスキップせず再実行する |
| `--courses` | 競馬場コードをカンマ区切りで指定（例: `01,05`） |
| `--log-file PATH` | ログ出力先ファイル（既定: `logs/load-data.log`） |

### 2.2 日付省略時の動作

`--start-date` を省略した場合は実行日の3日前、`--end-date` を省略した場合は実行日の3日後が使用される。日次更新では日付オプションを省略することで前後3日分（計7日間）を取得できる。

```bash
# 前後3日分を取得（日付オプション省略）
uv run python -m jvstable.cli load-data
```

**option について**: `--setup` を指定すると option=4（セットアップ）、省略時は option=1（通常データ）で取得する。詳細は [03-data-sources.md](../spec/03-data-sources.md) を参照。

**JVInit ダイアログについて**: C# ブリッジは multi-dump モードで動作し、JVInit は起動時に **1 回だけ** 呼ばれる。option=4 でも初回の 1 回のみダイアログが表示され、以降のフェーズ切り替え時には表示されない。

**start と end に同一日を指定した場合**: 有効である。その1日分を取得対象とする。内部では「開始日の前日 00:00:00 ～ 終了日 23:59:59」を JV-Link の fromtime 範囲として渡しており、同一日指定でもその日は含まれる。それでもレコードが 0 件になる主な要因は次のとおりである。

- **その日に開催・データがない**: 指定日にレースがなかった、または配信にまだ含まれていない。
- **ファイルが空**: 該当するファイルが存在しても中身が空の場合がある。

### 2.3 実行例

```bash
# 初回構築（マスタ）
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 1986-01-01 --phase masters --setup

# 初回構築（レース・出走別着度数・オッズ・マイニング）
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 2025-12-31 --setup

# 通常更新
uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-12-31

# 出走別着度数のみ（CK → race_entry_stats。2004 年以降のデータのみ提供）
uv run python -m jvstable.cli load-data --start-date 2004-01-01 --end-date 2025-12-31 --phase stats --setup

# 血統（BLDN/HN → breeding_horses）。4・5 代閉包を埋める前に実行する。
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 2099-12-31 --phase pedigree --setup
```

### 2.4 メトリクス出力

load-data 実行後、以下の形式でメトリクスがログに出力される。

```
METRICS {"event": "run_summary", "elapsed_sec": 123.45, "phases": ["races", "odds"], "record_count_by_spec": {"RA": 100, "SE": 1500, "O1": 200}}
```

### 2.5 mining フェーズ後の自動後処理

mining フェーズが実行された場合（一連実行・`--phase mining` いずれも対象）、メトリクス出力後に以下を自動実行する。

1. **apply-views**: `schemas/views.sql` を実行し、分析用ビュー・マテリアライズドビュー（MV）の定義を作成/更新する（DDL）
2. **refresh-statistics**: 統計マテリアライズドビュー（`mv_horse_statistics` 等）のデータを最新化する（`REFRESH MATERIALIZED VIEW CONCURRENTLY`）

手動で `apply-views` / `refresh-statistics` を実行する必要はない（mining フェーズを含む load-data の完了時に自動で行われるため）。ただし、ビュー定義のみを更新したい場合や、特定のタイミングで MV をリフレッシュしたい場合は、個別コマンドも引き続き使用可能である。

いずれかのステップが失敗してもパイプライン全体は正常終了する（警告ログを出力して続行する）。apply-views が失敗した場合は refresh-statistics もスキップされる（MV 定義が不完全な状態でのリフレッシュを防ぐため）。

---

## 3. seed-code-masters

code_masters シードを既存 DB に投入する（冪等）。

> **注**: `init-db` コマンド実行時に自動的に呼び出されるため、新規環境構築時は個別実行不要である。

```bash
uv run python -m jvstable.cli seed-code-masters [オプション]
```

| オプション | 説明 |
|------------|------|
| `--log-file PATH` | ログ出力先ファイル |

**用途**: `schemas/seeds/code_masters.sql` を更新した後、既存 DB にだけ反映したい場合。

---

## 4. seed-courses

CSV からコースの手入力データ（直線距離・高低差・回転方向・フルゲート）を `courses` テーブルに反映する（冪等）。

> **注**: `load-data` の races フェーズ実行時に自動的に呼び出されるため、通常は個別実行不要である。

```bash
uv run python -m jvstable.cli seed-courses [CSV_PATH] [オプション]
```

| 引数・オプション | 説明 |
|------------------|------|
| `CSV_PATH` | 手入力データの CSV ファイルパス。省略時は `schemas/seeds/courses_manual.csv` |
| `--log-file PATH` | ログ出力先ファイル |

**動作**:

- CSV の `(course_cd, track_cd, distance)` をキーとして `courses` テーブルの既存レコードを検索し、`straight_distance`, `elevation_diff`, `rotation_direction`, `full_gate` の 4 カラムを UPDATE する。
- `courses` テーブルに存在しないキー（JV-Data 未ロードのコース）はスキップされる（INSERT は行わない）。
- 冪等な操作であり、何度実行しても同じ結果になる。
- BOM 付き CSV（Excel 出力等）にも対応している。

**CSV フォーマット**:

```csv
course_cd,track_cd,distance,straight_distance,elevation_diff,rotation_direction,full_gate
01,17,1000,266.1,0.7,Right,14
01,17,1200,266.1,0.7,Right,16
```

**用途**: `courses` テーブルの JV-Data 由来データには `straight_distance` 等の手入力カラムが含まれないため、本コマンドで補完する。手入力データを更新した場合は `schemas/seeds/courses_manual.csv` を編集してから再実行する。

**実行例**:

```bash
# デフォルト（リポジトリ内の CSV を使用）
uv run python -m jvstable.cli seed-courses

# 外部 CSV を明示的に指定
uv run python -m jvstable.cli seed-courses "C:\path\to\custom_courses.csv"
```

---

## 5. apply-views

`schemas/views.sql` を実行し、分析用ビュー・マテリアライズドビューを作成または更新する。

```bash
uv run python -m jvstable.cli apply-views [オプション]
```

| オプション | 説明 |
|------------|------|
| `--file PATH` | 実行する SQL ファイルのパス（省略時は `schemas/views.sql`） |
| `--log-file PATH` | ログ出力先ファイル |

> **注**: load-data の mining フェーズ完了後に自動実行される（§2.5 参照）。ビュー定義のみを手動で更新したい場合は本コマンドを個別実行する。

---

## 6. apply-indexes

`schemas/indexes.sql` を実行し、検索用インデックスを作成する。load-data の後に実行すると大量ロードが高速になる。

```bash
uv run python -m jvstable.cli apply-indexes [オプション]
```

| オプション | 説明 |
|------------|------|
| `--file PATH` | 実行する SQL ファイルのパス（省略時は `schemas/indexes.sql`） |
| `--log-file PATH` | ログ出力先ファイル |

**運用の目安**: init-db でテーブルのみ作成 → load-data でデータ投入 → 本コマンドでインデックス作成、の順で行うと初回構築が効率的である。

---

## 7. refresh-pedigree

`pedigree_closure` テーブルを再構築する（horses の sire_cd / dam_cd から指定世代まで閉包を生成）。実行時に **schemas/init.sql の最新プロシージャ定義を DB に適用してから** 閉包を再構築するため、既存 DB でも generation 2〜指定世代および ancestor_name が正しく入る。マスタ投入後に閉包を更新したいときや、閉包だけ再構築したいときに手動で使用する。

再構築中は「経過 N 分」を 10 分ごとにログし、完了後に DB の NOTICE（インデックス削除・INSERT 開始・INSERT 完了・インデックス作成・ANALYZE など）をログに出す。一括 INSERT は再帰 CTE のため数十分〜数時間かかることがある。

**推奨**: 実行前に `apply-indexes` でインデックスを作成しておくこと。`horses` テーブルの `sire_cd` / `dam_cd` インデックスがあると再帰 CTE の探索が大幅に高速化され、処理時間が数分の一に短縮される。

```bash
uv run python -m jvstable.cli refresh-pedigree [GENERATIONS] [オプション]
```

| 引数・オプション | 説明 |
|------------------|------|
| `GENERATIONS` | 閉包を構築する最大世代（3, 4, 5 のいずれか）。省略時は 4。3 を指定すると horses テーブルの非正規化カラムのみを使用し高速に構築できる |
| `--log-file PATH` | ログ出力先ファイル |

**例**: 5 代まで閉包を構築する場合  
`uv run python -m jvstable.cli refresh-pedigree 5`

**例**: 3 代まで閉包を構築する場合（horses テーブルから直接 INSERT、高速）  
`uv run python -m jvstable.cli refresh-pedigree 3`

---

## 8. refresh-training-race-ids

`training_records.race_id` を推定で更新する。`race_id` が NULL の行について、調教日以降のその馬の最初の出走（race_entries）を対応付けして SET する。load-data の後に手動または日次バッチで実行する。

```bash
uv run python -m jvstable.cli refresh-training-race-ids [オプション]
```

| オプション | 説明 |
|------------|------|
| `--log-file PATH` | ログ出力先ファイル |

---

## 9. refresh-statistics

統計マテリアライズドビュー（mv_horse_statistics 等）を一括更新する。

```bash
uv run python -m jvstable.cli refresh-statistics [オプション]
```

| オプション | 説明 |
|------------|------|
| `--log-file PATH` | ログ出力先ファイル |

> **注**: load-data の mining フェーズ完了後に自動実行される（§2.5 参照）。特定のタイミングで MV をリフレッシュしたい場合は本コマンドを個別実行する。

---

## 10. refresh-derived

派生カラム（`interval_days`, `post_pace_position_4c_ratio`, `post_speed_figure`）を更新する。

```bash
uv run python -m jvstable.cli refresh-derived [オプション]
```

| オプション | 説明 |
|------------|------|
| `--target TARGET` | 更新対象（`interval_days` / `post_pace_position_4c_ratio` / `post_speed_figure` / `all`）。既定: `all` |
| `--force` | 既に値がある行も再計算する（IS NULL 条件を外す） |
| `--log-file PATH` | ログ出力先ファイル |

**派生カラムの説明**:

| カラム | 説明 |
|--------|------|
| `interval_days` | 前走からの日数（同一馬の直近有効出走との差） |
| `post_pace_position_4c_ratio` | 4コーナー順位率（0〜1 の比率） |
| `post_speed_figure` | 簡易スピード指数（距離・馬場補正済みのパフォーマンス値） |
| `post_speed_figure_nishida` | 西田式スピード指数（外部スクレイピングで取得、派生カラムではない） |

**用途**:

- **増分更新**: load-data 後に手動実行し、新規投入分の派生カラムを計算する（自動実行はされない）
- **再計算**: 元データが訂正された場合や、計算ロジック変更後に `--force` で全件再計算する

**例**:

```bash
# 全派生カラムを未計算分のみ更新（既定）
uv run python -m jvstable.cli refresh-derived

# interval_days のみ強制再計算
uv run python -m jvstable.cli refresh-derived --target interval_days --force

# post_speed_figure のみ更新
uv run python -m jvstable.cli refresh-derived --target post_speed_figure
```

---

## 11. check-stubs

残留ゴースト（7 日以上 is_stub=TRUE）を検知する。

```bash
uv run python -m jvstable.cli check-stubs [オプション]
```

| オプション | 説明 |
|------------|------|
| `--log-file PATH` | ログ出力先ファイル |

**出力例**:

```
=== 残留ゴースト検知結果 ===
horses: 5 件
jockeys: 2 件
trainers: 0 件
owners: 1 件
breeders: 0 件
合計: 8 件
```

---

## 12. check-integrity

DB 内部の整合性チェックを包括的に実行する。エラーレベルの不整合がある場合は終了コード 1 を返す。`--start-date` / `--end-date` を指定すると、期間別件数サマリ（日付ごとのレース数・出走馬数）も出力する。

```bash
uv run python -m jvstable.cli check-integrity [オプション]
```

| オプション | 説明 |
|------------|------|
| `--log-file PATH` | ログ出力先ファイル |
| `--start-date DATE` | 期間別件数サマリの開始日（YYYY-MM-DD）。`--end-date` と併用 |
| `--end-date DATE` | 期間別件数サマリの終了日（YYYY-MM-DD）。`--start-date` と併用 |

**チェック項目**:

| # | チェック内容 | レベル | 説明 |
|---|-------------|--------|------|
| 1 | race_entries.race_date 不一致 | エラー | race_entries.race_date と races.race_date の不一致 |
| 2 | race_entries の重複 | エラー | 同一 (race_id, horse_number, race_date) が複数行 |
| 3 | 冗長フィールド同期ずれ | エラー | race_entries の course_cd/track_cd/distance/track_condition_cd が races と不一致 |
| 4 | odds/payouts の race_date 不一致 | エラー | odds/payouts/odds_win_history の race_date が races.race_date と不一致 |
| 5 | 出走馬 0 頭のレース | 警告 | races に存在するが race_entries が 0 件 |
| 6 | 確定成績未登録 | 警告 | 過去レースで着順（post_final_position）が 1 件も未登録 |
| 7 | 状態遷移の矛盾 | 警告 | 取消/除外なのに着順あり、is_cancelled と exception_cd の不整合 |
| 8 | 孤立レコード | 警告 | race_events/race_entry_snapshots が存在しないレースを参照 |
| 9 | 順延リンク未設定 | 警告 | status='CANCELLED' で postponed_to_date が NULL のレース。`link-postponed` コマンドで一括補完可能 |

エラーレベルの不整合は `all_ok=False` となり終了コード 1 を返す。警告レベルは表示のみで終了コードに影響しない。検出された不整合は `error_logs` テーブルにも記録される。

**出力例**:

```
=== 整合性チェック結果 ===

--- エラー ---

1. race_entries.race_date と races.race_date の不一致: 0 件

2. race_entries の重複: 0 件

3. 冗長フィールドの同期ずれ（course_cd/track_cd/distance/track_condition_cd）: 0 件

4. odds/payouts/odds_win_history の race_date 不一致: 0 件

--- 警告 ---

5. 出走馬 0 頭のレース: 0 件

6. 確定成績が未登録の過去レース: 0 件

7. 状態遷移の矛盾（exception_cd と着順/is_cancelled）: 0 件

8. 孤立レコード（参照先なし）: 0 件

9. 順延リンク未設定の CANCELLED レース: 0 件

結果: OK（不整合なし）
```

---

## 13. link-postponed

順延レースの `postponed_to_date` / `original_date` を一括設定する。

```bash
uv run python -m jvstable.cli link-postponed [オプション]
```

| オプション | 説明 |
|------------|------|
| `--log-file PATH` | ログ出力先ファイル |

**動作**:

- `status='CANCELLED'` のレースと、同一「論理レース枠」（`course_cd + round_number + day_number + race_number`）を共有する `SCHEDULED` / `COMPLETED` のレースをペアとして検出する。
- 中止側の `postponed_to_date` に順延先の日付を、順延先の `original_date` に元の日付を設定する。
- データロード時にも自動でリンクを試みるが、本コマンドはロード後に未リンク分を一括補完する用途で使用する。
- 冪等な操作であり、何度実行しても同じ結果になる。

**出力例**:

```
順延リンクを 3 ペア設定した。
```

---

## 14. realtime（リアルタイム速報データ取得）

レース当日にオッズ・馬体重などの速報データをリアルタイムで取得し、レース後には確定値（着順・タイム・払戻等）も自動取得する。`JVOpen`（蓄積系）ではなく `JVRTOpen`（リアルタイム系）を使用する。

```bash
uv run python -m jvstable.cli realtime [オプション]
```

| オプション | 説明 |
|------------|------|
| `--target-date` | 取得対象日（YYYY-MM-DD）。省略時は当日 |
| `--race-id` | レースID（YYYYMMDDJJRR形式、カンマ区切りで複数指定可）でオンデマンド取得 |
| `--once` | 1回実行して終了（ポーリングしない） |
| `--log-file PATH` | ログ出力先ファイル（既定: `logs/real-time.log`） |

### 14.1 実行モード

| モード | コマンド例 | 説明 |
|--------|-----------|------|
| ポーリング | `uv run jvstable realtime` | 5分間隔で自動巡回。発走前2回＋発走後1回（確定値）を取得し、全レース完了または最終レース発走後60分で終了 |
| 1回実行 | `uv run jvstable realtime --once` | 当日の全レースに対して即時取得して終了。全 dataspec + 時系列オッズ（0B41）+ 異常検知を一括取得する |
| オンデマンド | `uv run jvstable realtime --race-id 202602141011` | 指定レースのみ即時取得。全 dataspec + 時系列オッズ（0B41）+ 異常検知を取得する。DB の `race_id`（YYYYMMDDJJRR形式）で指定する |

### 14.2 取得タイミング（ポーリングモード）

各レースに対して **3回** 取得する。

| タイミング | fetch_type | 取得内容 |
|-----------|------------|---------|
| 発走55〜65分前 | `first` | オッズ・票数・レース情報・マイニング予想 |
| 発走25〜35分前 | `second` | 上記 + 馬体重。pre_race スナップショット保存・異常検知実行 |
| 発走後35〜45分 | `result` | レース情報（着順・タイム・払戻）+ 確定オッズ・票数・馬体重 |

ポーリングの終了条件は「全レースの確定値（result）取得完了」または「最終レース発走後60分経過」である。

### 14.3 取得データ

| dataspec | 内容 | 反映先 |
|----------|------|--------|
| 0B15 | レース情報・出走馬・払戻 | races, race_entries, payouts |
| 0B31〜0B34 | オッズ（単複枠・馬連・ワイド・馬単） | odds |
| 0B20 | 票数 | races.post_ticket_pools |
| 0B11 | 馬体重 | race_entries.body_weight |
| 0B14 | 天候・取消・騎手変更・発走時刻変更・コース変更 | races, race_entries |
| 0B13, 0B17 | マイニング予想 | dm_mining_predictions, tm_mining_predictions |

詳細な設計は [../spec/10-realtime-command.md](../spec/10-realtime-command.md) を参照する。

### 14.4 夜間一括取得（realtime-once タスク）

日中のポーリングモードはタイミングウィンドウ（各10分幅）の制約があるため、取得漏れが発生し得る。また、以下のデータは蓄積系の `load-data` では取得できない。

| データ | 保存先 | 備考 |
|--------|--------|------|
| 時系列オッズ履歴 | `odds_win_history`（150+件/レース） | 0B41 由来。`load-data` は確定値1件/馬のみ |
| オッズ異常検知特徴量 | `race_entries.odds_anomaly` | 時系列から算出 |
| 変更イベントログ | `race_events` | リアルタイム専用 |
| スナップショット | `race_entry_snapshots` | リアルタイム専用 |
| 変更前の値 | `_before` カラム各種 | 0B14（JC/WE 等）由来 |

そのため、毎日 20:00 に `realtime --once` を実行し、20:25 の `load-data` の前にこれらを回収する運用とする。

```bash
# タスクスケジューラ JVStable-RealtimeOnce（毎日 20:00）
uv run jvstable realtime --once --log-file logs/realtime-once.log
```

スケジューリングの詳細は [07-startup-automation.md §6](07-startup-automation.md) を参照する。

---

## 15. scrape（スクレイピング）

Web サイトからデータをスクレイピングする。ローカル環境（VPN なし・ブラウザ表示）と Docker 環境（NordVPN 経由）の両方に対応する。

```bash
uv run jvstable scrape [オプション]
```

### 15.1 オプション

| オプション | 説明 |
|------------|------|
| `--source SOURCE` | 対象サイト（`all` / `netkeiba` / `keibabook` / `nishida`）。既定: `all` |
| `--start-date YYYY-MM-DD` | 開始日。省略時は実行日の3日前 |
| `--end-date YYYY-MM-DD` | 終了日。省略時は実行日の3日後 |
| `--no-force` | 未取得分のみ対象とする（既定は既取得分も含めて強制上書き） |
| `--no-headless` | ブラウザを表示する（ログイン挙動の目視確認用） |
| `--log-file PATH` | ログ出力先ファイル |

**デフォルト動作**: `load-data` と同様に ±3日間を対象とし、強制上書きで再取得する。`--start-date` / `--end-date` で範囲を変更でき、`--no-force` で未取得分のみに限定可能。

| モード | 対象範囲 | 用途 |
|--------|---------|------|
| デフォルト | ±3日間の全レース（上書き） | 日次更新（NAS タスクスケジューラ） |
| `--no-force` | ±3日間の未取得分のみ | リクエスト数を抑えたい場合 |
| `--start-date 1986-01-01` | 指定範囲の全レース（上書き） | バックフィル（手動実行） |

**定期フラッシュ**: 一定ラウンドごとに VPN 切断 → DB 中間書き込み → VPN 再接続のサイクルを行い、長時間実行時のデータロスリスクを低減する（`SCRAPE_VPN_ROTATE_INTERVAL` で間隔を設定、既定 20 ラウンド）。

**自動リカバリ**: 前回中断時の JSONL チェックポイントが残っている場合、起動時に自動で DB にフラッシュし `force=False` に切り替える。バックフィル中にクラッシュしても、同じコマンドをそのまま再実行するだけで未処理分から再開できる。

### 15.2 取得データ

| ソース | 取得内容 | 保存先 | 状態 |
|--------|---------|--------|------|
| netkeiba | レース名 | `races.race_name_netkeiba` | 実装済み |
| 競馬ブック | 厩舎の話（談話） | `race_entries_extra`（`discourse_evaluation`, `stable_comment_source`, `stable_comment`） | 実装済み |
| 競馬ブック | 調教短評・攻め解説 | `race_entries_extra`（`training_brief`, `training_analysis`） | 実装済み |
| 競馬新聞&SI | 西田式スピード指数 | `race_entries.post_speed_figure_nishida` | 実装済み |

**レースID変換**: 各外部サイトの race_id は JVStable の `race_id`（YYYYMMDDJJRR）と異なるため、`v_race_external_ids` ビューで変換する。ビューは JRA 中央競馬のみ・CANCELLED 除外済みのため、利用側での追加フィルタは不要である。詳細は [../../database/30-views-analysis.md §6](../../database/30-views-analysis.md) を参照。

### 15.3 実行例

```bash
# --- 日次更新（デフォルト: ±3日、強制上書き有効） ---
uv run jvstable scrape
docker-compose run --rm scraper

# --- 日付範囲を指定 ---
uv run jvstable scrape --start-date 2021-06-01 --end-date 2021-06-30

# --- ソースを指定（ブラウザ表示） ---
uv run jvstable scrape --source netkeiba --no-headless
uv run jvstable scrape --source keibabook --start-date 2021-02-13 --end-date 2021-02-13 --no-headless
uv run jvstable scrape --source nishida --start-date 2021-02-13 --end-date 2021-02-13 --no-headless

# --- 未取得分のみ（--no-force: リクエスト数を抑えたい場合） ---
uv run jvstable scrape --no-force

# --- バックフィル（広い範囲を指定） ---
uv run jvstable scrape --start-date 2020-01-01 --end-date 2024-12-31
uv run jvstable scrape --start-date 2020-01-01 --end-date 2024-12-31 --no-force
```

### 15.4 セッション永続化

環境変数 `BROWSER_STORAGE_STATE_DIR` でセッション保存先を指定すると、ログイン後の Cookie/LocalStorage を `session.json` に保存する。次回実行時にセッションが有効であればログインをスキップし、無効であれば再ログインして保存し直す。

セッション永続化が有効な場合、終了時にログアウトを行わない（ログアウトするとセッションが無効化されるため）。

### 15.5 前提条件

- **初回のみ**: Playwright の Chromium をインストールする。

```bash
uv run playwright install chromium
```

- **認証情報**: `.env` に `NETKEIBA_USERNAME`, `NETKEIBA_PASSWORD`, `KEIBABOOK_USERNAME`, `KEIBABOOK_PASSWORD` を設定する。

詳細な運用手順は [../extension/03-scraping-operations.md](../extension/03-scraping-operations.md) を参照する。

---

## 16. Alembic（マイグレーション）

既存 DB にスキーマ変更を適用する場合は Alembic を使用する。

```bash
# 未適用リビジョンを適用
uv run alembic upgrade head

# 現在のスキーマを「適用済み」としてマーク（初回のみ）
uv run alembic stamp head

# 現在のリビジョンを確認
uv run alembic current

# 履歴を確認
uv run alembic history
```

詳細は [04-migration.md](04-migration.md) を参照する。

---

## 17. jvlink-bridge のビルド

C# ブリッジ（`jvlink-bridge/`）のビルドコマンドである。JV-Link からデータを取得する場合に必要となる。

### 17.1 一括ビルド（推奨）

```powershell
dotnet build jvlink-bridge -c Debug && dotnet publish jvlink-bridge -c Release
```

Debug 版（開発用）と Release/publish 版（本番用・self-contained 単一ファイル）を順にビルドする。

### 17.2 個別ビルド

```powershell
# Debug 版のみ
dotnet build jvlink-bridge -c Debug

# Release/publish 版のみ
dotnet publish jvlink-bridge -c Release
```

### 17.3 出力先

| 構成 | 出力先 |
|------|--------|
| Debug | `jvlink-bridge/bin/Debug/net10.0-windows/win-x86/` |
| Release (publish) | `jvlink-bridge/bin/Release/net10.0-windows/win-x86/publish/` |

### 17.4 動作モード

jvlink-bridge.exe は 2 つのモードを使用する。

| モード | 起動方法 | 用途 |
|--------|---------|------|
| **multi-dump** | `jvlink-bridge.exe multi-dump <app_id>` | `load-data` が使用する。JVInit を **1 回だけ** 呼び、stdin/stdout で複数のダンプリクエストを逐次処理する。フェーズごとのプロセス再起動が不要のため高速かつダイアログ表示が最小（初回の 1 回のみ） |
| **bridge（対話）** | `jvlink-bridge.exe`（引数なし） | `realtime` コマンドが使用する。stdin/stdout の JSON Lines プロトコルで JVRTOpen 等を対話的に操作する |

いずれも `load-data` / `realtime` コマンドが内部的に起動するため、ユーザーが直接指定する必要はない。

### 17.5 注意事項

- `load-data` コマンドは **Release/publish 版を優先して使用する**。ソースを変更した場合は `dotnet publish jvlink-bridge -c Release` を必ず実行すること（`dotnet build -c Debug` だけでは本番実行に反映されない）
- ビルド時に `jvlink-bridge.exe` がロックされてエラーになる場合は、実行中の jvlink-bridge プロセスを終了してからリビルドする
- .NET SDK 10.0 以降では `--project` フラグは廃止されている。プロジェクトパスは引数として直接渡すこと
- 前提条件: .NET SDK 10.0 以上、JV-Link（JRA-VAN Data Lab. SDK）

---

## 18. 共通オプション

すべてのコマンドで使用できるオプション。

| オプション | 説明 |
|------------|------|
| `--log-file PATH` | ログ出力先ファイル（既定: `logs/jvstable.log`） |

### 18.1 ログレベル

環境変数 `LOG_LEVEL` でログレベルを切り替える。

```bash
LOG_LEVEL=DEBUG uv run python -m jvstable.cli load-data ...
```

| 値 | 説明 |
|----|------|
| DEBUG | 詳細なデバッグ情報 |
| INFO | 通常の情報（既定） |
| WARNING | 警告のみ |
| ERROR | エラーのみ |

---

## 19. 関連ドキュメント

- 初回セットアップ: [01-setup.md](01-setup.md)
- 運用シナリオ: [03-scenarios.md](03-scenarios.md)
- 起動方式・自動化: [07-startup-automation.md](07-startup-automation.md)
- マイグレーション: [04-migration.md](04-migration.md)
