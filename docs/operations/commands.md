# CLI コマンドリファレンス

JVStable の全 CLI コマンドとオプションを説明する。正本は `src/jvstable/cli/__init__.py` である。

すべてのコマンドは `uv run jvstable <command>` 形式で実行する。

---

## コマンド一覧

| #   | コマンド                                                       | 概要                         | OS 制限 |
| --- | -------------------------------------------------------------- | ---------------------------- | ------- |
| 1   | [init-db](#1-init-db)                                          | スキーマ初期化               | —       |
| 2   | [load-data](#2-load-data)                                      | JV-Link データ取得・投入     | Windows |
| 3   | [seed-code-masters](#3-seed-code-masters)                      | code_masters シード投入      | —       |
| 4   | [seed-courses](#4-seed-courses)                                | courses の手入力データ反映   | —       |
| 5   | [apply-views](#5-apply-views)                                  | ビュー・MV の作成/更新       | —       |
| 6   | [apply-indexes](#6-apply-indexes)                              | インデックス作成             | —       |
| 7   | [refresh-pedigree](#7-refresh-pedigree)                        | 血統閉包の再構築             | —       |
| 8   | [refresh-training-race-ids](#8-refresh-training-race-ids)      | 調教レコードの race_id 推定  | —       |
| 9   | [refresh-statistics](#9-refresh-statistics)                    | 統計 MV の一括更新           | —       |
| 9b  | [refresh-backtest-statistics](#9b-refresh-backtest-statistics) | バックテスト用 MV の一括更新 | —       |
| 10  | [refresh-derived](#10-refresh-derived)                         | 派生カラムの更新             | —       |
| 11  | [check-stubs](#11-check-stubs)                                 | 残留ゴースト検知             | —       |
| 12  | [check-integrity](#12-check-integrity)                         | DB 整合性チェック            | —       |
| 13  | [link-postponed](#13-link-postponed)                           | 順延レースのリンク設定       | —       |
| 14  | [realtime](#14-realtime)                                       | リアルタイム速報データ取得   | Windows |
| 15  | [load-timeseries-odds](#15-load-timeseries-odds)               | 時系列オッズ一括取得         | Windows |
| 15b | [compute-anomaly](#15b-compute-anomaly)                        | 異常検知特徴量の再算出       | —       |
| 16  | [scrape](#16-scrape)                                           | Web スクレイピング           | —       |
| 17  | [extract-comments](#17-extract-comments)                       | コメントプレフィックス除去   | —       |
| 18  | [analyze-comments](#18-analyze-comments)                       | コメント構造化（LLM）        | —       |
| 19  | [embed-comments](#19-embed-comments)                           | コメントベクトル化           | —       |
| 20  | [admin-ui](#20-admin-ui)                                       | 管理 UI サーバー起動         | —       |

**Windows 制限**: JV-Link COM が Windows 専用のため、C# ブリッジ経由でデータを取得するコマンドは Windows 環境でのみ使用可能である。

---

## 共通オプション

すべてのコマンドで `--log-file PATH` を指定できる。省略時のデフォルトはコマンドにより異なる。

**タスクスケジューラ（`installer/install.ps1`）**: 実行時の月（`01`〜`12`）を付けた `logs/{stem}-month{MM}.log` に出力する。例: `logs/load-data-month10.log`、`logs/realtime-month12.log`、`logs/realtime-once-month05.log`、`logs/check-integrity-month01.log`、`logs/check-stubs-month09.log`。Morning / Night の `load-data` は同一 stem を共有する。一覧は [automation.md §5.1](automation.md#51-ログファイル) を参照する。

環境変数 `LOG_LEVEL`（`DEBUG` / `INFO` / `WARNING` / `ERROR`）でコンソール出力のログレベルを切り替える。`LOG_FILE_LEVEL` でファイル出力のログレベルを個別に設定できる。

---

## 1. init-db

スキーマを初期化する。`schemas/init.sql` を実行し、テーブル・関数・トリガーを作成する。

```powershell
uv run jvstable init-db [オプション]
```

| オプション               | 説明                                                                                                                   |
| ------------------------ | ---------------------------------------------------------------------------------------------------------------------- |
| `--no-recreate-database` | DB を再作成せず、既存 DB 内の MV/VIEW/TABLE を DROP してから `init.sql` を実行する（DROP DATABASE 権限が無い場合など） |
| `--no-seed-code-masters` | `code_masters` シード投入をスキップする                                                                                |
| `-y` / `--yes`           | 確認プロンプトをスキップして即座に実行する                                                                             |
| `--log-file PATH`        | ログ出力先ファイルパス                                                                                                 |

**動作**:

- **デフォルト**: `DROP DATABASE` + `CREATE DATABASE` で DB を再作成してから `schemas/init.sql` を実行する。既存データは消え、所要時間はデータ量にほぼ依存しない。
- **`--no-recreate-database`** 指定時: DB はそのままで、public 内の MV/VIEW/TABLE を DROP してから `init.sql` を実行する。データ量が多いと DROP に時間がかかることがある。
- 既定で `schemas/seeds/code_masters.sql` を投入する。

**クリーンアップ**: DB 再構築に合わせて以下を自動クリーンアップする。

| 対象                      | 処理                                             |
| ------------------------- | ------------------------------------------------ |
| `logs/load_progress.json` | 進捗をリセット（全フェーズを未完了に戻す）       |
| `data/dump/`              | ダンプディレクトリごと削除                       |
| `logs/test_*.log`         | テスト生成物のため削除                           |
| `logs/*.log`（上記以外）  | `logs/archive/` にタイムスタンプ付きでアーカイブ |

**admin-ui サービスの自動停止・再開**: NSSM で `jvstable-admin-ui` サービスが実行中の場合、ログファイルのロックを解放するため自動的に停止し、処理完了後に再開する。管理者権限が必要な場合は `gsudo` または `sudo`（Windows 11 24H2+）経由で昇格を試みる。

```powershell
# シードを投入しない場合
uv run jvstable init-db --no-seed-code-masters

# DB再作成ではなく既存DBのテーブルを再構築する場合
uv run jvstable init-db --no-recreate-database

# 確認プロンプトをスキップ（自動化向け）
uv run jvstable init-db -y
```

---

## 2. load-data

指定期間のデータを JV-Link から取得して DB に投入する。**Windows 専用**（JV-Link COM 依存）。

```powershell
uv run jvstable load-data [オプション]
```

| オプション                 | 説明                                                                                             |
| -------------------------- | ------------------------------------------------------------------------------------------------ |
| `--start-date YYYY-MM-DD`  | 取得開始日。省略時は実行日の 3 日前                                                              |
| `--end-date YYYY-MM-DD`    | 取得終了日。省略時は実行日の 3 日後                                                              |
| `--phase PHASE`            | 実行フェーズ（`masters` / `pedigree` / `races` / `stats` / `odds` / `mining`）。省略時は一連実行 |
| `--setup`                  | option=4（セットアップ）で取得。初回構築時に使用                                                 |
| `--force`                  | 完了済みフェーズもスキップせず再実行する                                                         |
| `--skip-post-mining-tasks` | mining フェーズ後の自動後処理（インデックス/ビュー適用、MV更新、派生カラム更新）を省略する       |
| `--courses CODES`          | 競馬場コードをカンマ区切りで指定（例: `01,05`）                                                  |
| `--log-file PATH`          | ログ出力先ファイル（既定: `logs/load-data.log`）                                                 |

### フェーズの実行順序

`--phase` を省略した場合の一連実行順序は以下のとおりである。

- **`--setup` なし**（日次更新）: masters → pedigree → races → stats → odds → mining
- **`--setup` あり**（初回構築）: races → stats → odds → mining

個別指定時は `masters → pedigree → races → stats → odds → mining` の順序を守ること。stats / odds / mining は races テーブルの race_id を前提とする。

### mining フェーズ後の自動後処理

`--skip-post-mining-tasks` を指定した場合は、以下の自動後処理をすべて省略する。

mining フェーズ完了後、`--setup` の有無で自動実行される内容が異なる。

#### `--setup` 時（初回構築）

全データ投入完了後にインデックス・ビュー定義を作成し、MV を実体化する。

1. **apply-indexes**: `schemas/indexes.sql` を実行し、検索用インデックスを作成する（`IF NOT EXISTS` により冪等）。bulk insert 完了後にインデックスを作成するため、投入速度と MV 作成速度の両方を最適化する
2. **apply-views**: `schemas/views.sql` を実行し、ビュー・MV 定義を作成/更新する（MV は `IF NOT EXISTS` で初回のみ実体化）
3. **refresh-statistics**: 統計 MV のデータを最新化する
4. **refresh-backtest-statistics**: バックテスト用 MV（`mv_payout_normalized`, `mv_multi_race_trends`, `mv_backtest_feature_vector`, `mv_price_drift`）のデータを最新化する
5. **refresh-derived**: 派生カラム（`interval_days`, `post_pace_position_4c_ratio`, `post_speed_figure`）を未計算分のみ更新する

#### `--setup` なし（日次更新）

インデックス・ビュー定義は既に存在するため、MV のリフレッシュと派生カラムの更新のみ実行する。

1. **refresh-statistics**: 統計 MV のデータを最新化する
2. **refresh-backtest-statistics**: バックテスト用 MV のデータを最新化する
3. **refresh-derived**: 派生カラムを未計算分のみ更新する

### 実行例

```powershell
# 日付省略で前後3日分を取得（日次更新向け）
uv run jvstable load-data

# 初回構築（マスタ）
uv run jvstable load-data --start-date 1986-01-01 --end-date 1986-01-01 --phase masters --setup

# 初回構築（レース・オッズ・マイニング一連）
uv run jvstable load-data --start-date 1986-01-01 --end-date 2025-12-31 --setup

# 血統（BLDN/HN → breeding_horses）
uv run jvstable load-data --start-date 1986-01-01 --end-date 2099-12-31 --phase pedigree --setup

# 出走別着度数のみ（CK → race_entry_stats。2004年以降）
uv run jvstable load-data --start-date 2004-01-01 --end-date 2025-12-31 --phase stats --setup

# mining のみ実行し、後処理は手動運用のため省略
uv run jvstable load-data --start-date 2025-01-01 --end-date 2025-01-31 --phase mining --skip-post-mining-tasks
```

### stats フェーズの運用（`race_entry_stats`）

stats フェーズは JV-Data **CK** レコード（出走別着度数）を `race_entry_stats` に UPSERT する。CK の提供開始は **2004 年**であるため、パーティションも 2004 年以降が対象となる。

#### 初回投入・過去期間バックフィルは `--setup` 必須

| 取得モード         | JVOpen option                     | 用途                                     |
| ------------------ | --------------------------------- | ---------------------------------------- |
| **`--setup` あり** | **4**（SNPN セットアップ · 全件） | **初回構築** · **過去年のバックフィル**  |
| `--setup` なし     | 1（差分）                         | **日次更新**（watermark 以降の差分のみ） |

**重要**: 日次差分（option=1）だけでは **過去年（例: 2019 年）の CK は JV-Link から返らない**ことがある。`--force` を付けても同様である。stats の初回投入および欠落解消のバックフィルは、必ず **`--phase stats --setup`** で実行すること。

```powershell
# 初回 · 2004 年以降の stats 一括（推奨パターン）
uv run jvstable load-data `
  --start-date 2004-01-01 `
  --end-date 2025-12-31 `
  --phase stats `
  --setup `
  --force
```

`--setup` 時は **SNAP は意図的にスキップ**される（SNPN option=4 が全期間をカバーする設計）。ログに `setupモードのためSNAPスキップ` と出るのは正常である。

#### `etl_watermarks`（phase=stats）と再取得

stats フェーズは **`etl_watermarks` に `phase='stats'` 行がある場合、常に watermark 起点の差分 fromtime を優先**する。`--start-date` / `--end-date` は CK の UPSERT 範囲を切らず、主に fromtime 計算（watermark 無し時）と進捗キーに使われる。

過去期間を再取得する前に、stats の watermark を確認し、必要なら **削除**する。

```sql
-- 確認
SELECT phase, last_fetched_at, updated_at
FROM etl_watermarks
WHERE phase = 'stats';

-- バックフィル前に削除（正常完了後に自動で再設定される）
DELETE FROM etl_watermarks WHERE phase = 'stats';
```

watermark を削除しないまま `--start-date 2019-01-01` 等を指定しても、**2019 年 CK は取得されない**（直近差分のみになる）。

#### 投入後の欠落確認（2004 年以降）

JRA 確定出走（`data_division='7'` · 取消・除外除外）に対し `race_entry_stats` 行が存在するかを確認する。

```sql
SELECT
    COUNT(*) FILTER (WHERE re.race_date >= '2004-01-01') AS entries_2004_plus,
    COUNT(*) FILTER (
        WHERE re.race_date >= '2004-01-01' AND res.race_id IS NULL
    ) AS missing_2004_plus
FROM race_entries re
LEFT JOIN race_entry_stats res
  ON re.race_id = res.race_id AND re.horse_cd = res.horse_cd
WHERE re.data_division = '7'
  AND re.is_cancelled = false
  AND re.exception_cd = '0';
```

**期待**: `missing_2004_plus = 0`。2004 年以前の欠落は CK 未提供のため仕様上妥当である。

#### データ品質監査（PiT · 外部連携）

下流（Vanguard 等）との定例 PiT 監査では、中央累計 **`horse_finish_jra`** を PASS 正本とし、監査対象行は `exception_cd IN ('0','4','5','6','7')`（競走中止・失格等を出走として含む）を用いる。旧条件 `exception_cd = '0'` のみでは、CK 原データと一致していても **偽陽性**が発生する。監査 SQL の正本は双方の合意書を参照すること。ETL 再取込だけでは解消しないケースがある。

詳細な運用手順は [scenarios.md](scenarios.md) を参照する。

---

## 3. seed-code-masters

`code_masters` シードを既存 DB に投入する（冪等）。

```powershell
uv run jvstable seed-code-masters [--log-file PATH]
```

| オプション        | 説明               |
| ----------------- | ------------------ |
| `--log-file PATH` | ログ出力先ファイル |

**用途**: `schemas/seeds/code_masters.sql` を更新した後、既存 DB にだけ反映したい場合に使用する。`init-db` 実行時に自動投入されるため、新規環境では個別実行不要である。

---

## 4. seed-courses

CSV からコースの手入力データ（直線距離・高低差・回転方向・フルゲート）を `courses` テーブルに反映する（冪等）。

```powershell
uv run jvstable seed-courses [CSV_PATH] [--log-file PATH]
```

| 引数・オプション  | 説明                                                                         |
| ----------------- | ---------------------------------------------------------------------------- |
| `CSV_PATH`        | 手入力データの CSV ファイルパス。省略時は `schemas/seeds/courses_manual.csv` |
| `--log-file PATH` | ログ出力先ファイル                                                           |

**動作**: CSV の `(course_cd, track_cd, distance)` をキーとして `courses` テーブルを検索し、`straight_distance`, `elevation_diff`, `rotation_direction`, `full_gate` を UPDATE する。`courses` テーブルに存在しないキーはスキップされる。

```powershell
# デフォルト（リポジトリ内の CSV を使用）
uv run jvstable seed-courses

# 外部 CSV を明示的に指定
uv run jvstable seed-courses "C:\path\to\custom_courses.csv"
```

---

## 5. apply-views

`schemas/views.sql` を実行し、分析用ビュー・マテリアライズドビューを作成または更新する。

```powershell
uv run jvstable apply-views [オプション]
```

| オプション        | 説明                                                        |
| ----------------- | ----------------------------------------------------------- |
| `--file PATH`     | 実行する SQL ファイルのパス（省略時は `schemas/views.sql`） |
| `--log-file PATH` | ログ出力先ファイル                                          |

> **注**: `load-data --setup` の mining フェーズ完了後に自動実行される。日次更新時は MV 定義が既に存在するため自動実行されない。ビュー定義のみを手動で更新したい場合は本コマンドを個別実行する。

---

## 6. apply-indexes

`schemas/indexes.sql` を実行し、検索用インデックスを作成する。

```powershell
uv run jvstable apply-indexes [オプション]
```

| オプション        | 説明                                                          |
| ----------------- | ------------------------------------------------------------- |
| `--file PATH`     | 実行する SQL ファイルのパス（省略時は `schemas/indexes.sql`） |
| `--log-file PATH` | ログ出力先ファイル                                            |

**運用の目安**: `load-data --setup` の mining フェーズ完了後に自動実行される（bulk insert 完了後にインデックスを作成するため、投入速度が最適化される）。日次更新時はインデックスが既に存在するため自動実行されない。手動でインデックスを追加・再作成したい場合は本コマンドを個別実行する。

---

## 7. refresh-pedigree

`pedigree_closure` テーブルを再構築する。`horses` の `sire_cd` / `dam_cd` から指定世代まで閉包を生成する。

```powershell
uv run jvstable refresh-pedigree [GENERATIONS] [--log-file PATH]
```

| 引数・オプション  | 説明                                                    |
| ----------------- | ------------------------------------------------------- |
| `GENERATIONS`     | 閉包を構築する最大世代（`3` / `4` / `5`）。省略時は `4` |
| `--log-file PATH` | ログ出力先ファイル                                      |

**注意事項**:

- 実行前に `apply-indexes` でインデックスを作成しておくと処理が大幅に高速化される
- `GENERATIONS=3` は `horses` テーブルの非正規化カラムのみを使用し高速に構築できる
- `GENERATIONS=5` は全馬の 5 代血統を再構築するため十数時間かかる
- 再構築中は「経過 N 分」を 10 分ごとにログし、完了後に DB の NOTICE をログに出力する

```powershell
# 4代まで閉包を構築（デフォルト）
uv run jvstable refresh-pedigree

# 5代まで閉包を構築
uv run jvstable refresh-pedigree 5

# 3代まで（高速版）
uv run jvstable refresh-pedigree 3
```

---

## 8. refresh-training-race-ids

`training_records.race_id` を推定で更新する。`race_id` が NULL の行について、調教日以降のその馬の最初の出走を対応付けする。

```powershell
uv run jvstable refresh-training-race-ids [--log-file PATH]
```

| オプション        | 説明               |
| ----------------- | ------------------ |
| `--log-file PATH` | ログ出力先ファイル |

**用途**: load-data の後に手動または日次バッチで実行する。

---

## 9. refresh-statistics

統計マテリアライズドビュー（`mv_horse_statistics` 等）を一括更新する。

```powershell
uv run jvstable refresh-statistics [--log-file PATH]
```

| オプション        | 説明               |
| ----------------- | ------------------ |
| `--log-file PATH` | ログ出力先ファイル |

> **注**: load-data の mining フェーズ完了後に自動実行される。特定のタイミングで MV をリフレッシュしたい場合は本コマンドを個別実行する。

---

## 9b. refresh-backtest-statistics

バックテスト用マテリアライズドビューを一括更新する。依存順序を考慮して以下の順で REFRESH する。

1. `mv_payout_normalized`（払戻データの正規化）
2. `mv_multi_race_trends`（複数走トレンド特徴量）
3. `mv_backtest_feature_vector`（完全な特徴量ベクトル、1 と 2 に依存）
4. `mv_price_drift`（オッズ変動分析、独立）

```powershell
uv run jvstable refresh-backtest-statistics [--log-file PATH]
```

| オプション        | 説明               |
| ----------------- | ------------------ |
| `--log-file PATH` | ログ出力先ファイル |

> **注**: load-data の mining フェーズ完了後に自動実行される。バックテスト実行前に最新化したい場合は本コマンドを個別実行する。設計の詳細は [../db-views-proposal.md](../db-views-proposal.md) を参照する。

---

## 10. refresh-derived

派生カラム（`interval_days`, `post_pace_position_4c_ratio`, `post_speed_figure`）を更新する。

```powershell
uv run jvstable refresh-derived [オプション]
```

| オプション        | 説明                                                                                                   |
| ----------------- | ------------------------------------------------------------------------------------------------------ |
| `--target TARGET` | 更新対象（`interval_days` / `post_pace_position_4c_ratio` / `post_speed_figure` / `all`）。既定: `all` |
| `--force`         | 既に値がある行も再計算する（IS NULL 条件を外す）                                                       |
| `--log-file PATH` | ログ出力先ファイル                                                                                     |

**派生カラムの説明**:

| カラム                        | 説明                                         |
| ----------------------------- | -------------------------------------------- |
| `interval_days`               | 前走からの日数（同一馬の直近有効出走との差） |
| `post_pace_position_4c_ratio` | 4 コーナー順位率（0〜1 の比率）              |
| `post_speed_figure`           | 簡易スピード指数（距離・馬場補正済み）       |

**用途**: load-data の mining フェーズ完了後に自動実行される（未計算分のみ）。計算ロジック変更後は `--force` で全件再計算する。個別に実行したい場合は本コマンドを使用する。

```powershell
# 全派生カラムを未計算分のみ更新（既定）
uv run jvstable refresh-derived

# interval_days のみ強制再計算
uv run jvstable refresh-derived --target interval_days --force

# post_speed_figure のみ更新
uv run jvstable refresh-derived --target post_speed_figure
```

---

## 11. check-stubs

残留ゴースト（7 日以上 `is_stub=TRUE`）を検知して表示する。

```powershell
uv run jvstable check-stubs [--log-file PATH]
```

| オプション        | 説明               |
| ----------------- | ------------------ |
| `--log-file PATH` | ログ出力先ファイル |

**対象テーブル**: `horses`, `jockeys`, `trainers`, `owners`, `breeders`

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

DB 内部の整合性チェックを包括的に実行する。エラーレベルの不整合がある場合は終了コード 1 を返す。

```powershell
uv run jvstable check-integrity [オプション]
```

| オプション                | 説明                                            |
| ------------------------- | ----------------------------------------------- |
| `--start-date YYYY-MM-DD` | 期間別件数サマリの開始日。`--end-date` と併用   |
| `--end-date YYYY-MM-DD`   | 期間別件数サマリの終了日。`--start-date` と併用 |
| `--log-file PATH`         | ログ出力先ファイル                              |

### チェック項目

**エラー（終了コード 1 に影響）**:

| #   | チェック内容                                                                           |
| --- | -------------------------------------------------------------------------------------- |
| 1   | `race_entries.race_date` と `races.race_date` の不一致                                 |
| 2   | `race_entries` の重複（同一 `race_id, horse_number, race_date`）                       |
| 3   | 冗長フィールド同期ずれ（`course_cd` / `track_cd` / `distance` / `track_condition_cd`） |
| 4   | `odds` / `payouts` / `odds_win_history` の `race_date` 不一致                          |
| 5   | `race_entry_stats` 行欠落（2004 年以降 · JRA 確定出走）                                |
| 6   | `race_entry_stats` PiT 違反（`horse_finish_jra` · 1000 頭 · 合意 v1.1 監査式）         |

**警告（表示のみ）**:

| #   | チェック内容                                                        |
| --- | ------------------------------------------------------------------- |
| 5   | 出走馬 0 頭のレース                                                 |
| 6   | 確定成績が未登録の過去レース                                        |
| 7   | 成績確定 `7` に到達していない過去レース（`data_division=2` 等）     |
| 8   | 状態遷移の矛盾（`exception_cd` と着順 / `is_cancelled` の不整合）   |
| 9   | 孤立レコード（`race_events` / `race_entry_snapshots` の参照先なし） |
| 10  | 順延リンク未設定の CANCELLED レース（`link-postponed` で解消可能）  |

PiT / stats 欠落チェックの監査式詳細は [data-quality.md §2.4](data-quality.md#24-race_entry_stats-欠落pit-監査vanguard-合意-v11) を参照する。

検出された不整合は `error_logs` テーブルに **追記（INSERT）** で自動記録される。

`error_logs` は監査証跡として履歴を保持するため、同じ不整合が継続して発生すると行数は増加する。現在の未解決状況は集約ビュー `v_error_log_issue_summary` で確認できる。

```sql
SELECT *
FROM v_error_log_issue_summary
ORDER BY unresolved_count DESC, last_occurred_at DESC;
```

保持期間ポリシーを適用して古いログを削除する場合は、`prune-error-logs` を実行する。

既存 DB で `v_error_log_issue_summary` が未作成の場合は、`uv run jvstable apply-views` を 1 回実行して作成する。

```powershell
# 既定: 90日より古い「解決済み」ログを削除
uv run jvstable prune-error-logs

# 180日保持、未解決ログも削除対象に含める
uv run jvstable prune-error-logs --retention-days 180 --include-unresolved
```

詳細は [data-quality.md](data-quality.md) を参照する。

---

## 13. link-postponed

順延レースの `postponed_to_date` / `original_date` を一括設定する。

```powershell
uv run jvstable link-postponed [--log-file PATH]
```

| オプション        | 説明               |
| ----------------- | ------------------ |
| `--log-file PATH` | ログ出力先ファイル |

**動作**: `status='CANCELLED'` のレースと、同一「論理レース枠」（`course_cd + round_number + day_number + race_number`）を共有する `SCHEDULED` / `COMPLETED` のレースをペアとして検出し、双方に日付を設定する。冪等な操作である。

---

## 14. realtime

リアルタイム速報データを取得する（オッズ・馬体重・騎手変更等）。**Windows 専用**（JV-Link COM 依存）。

```powershell
uv run jvstable realtime [オプション]
```

| オプション                 | 説明                                                                                            |
| -------------------------- | ----------------------------------------------------------------------------------------------- |
| `--target-date YYYY-MM-DD` | 取得対象日。省略時は当日                                                                        |
| `--race-id ID`             | レース ID（YYYYMMDDJJRR 形式、カンマ区切りで複数指定可）でオンデマンド取得                      |
| `--once`                   | ポーリングせず 1 回だけ実行して終了                                                             |
| `--poll-end-time HH:MM`    | ポーリングの壁時計終了（JST）。既定 `16:45`。`--once` 時は無視                                  |
| `--log-file PATH`          | ログ出力先ファイル（CLI 既定: `logs/real-time.log`。タスクは `logs/realtime-month{MM}.log` 等） |

### 実行モード

| モード       | コマンド例                                        | 説明                                                                                    |
| ------------ | ------------------------------------------------- | --------------------------------------------------------------------------------------- |
| ポーリング   | `uv run jvstable realtime`                        | 5 分間隔で自動巡回。16:45 JST で終了（待機前チェック）。発走前 2 回 + 発走後 1 回を取得 |
| 1 回実行     | `uv run jvstable realtime --once`                 | 全レースの速報を即時取得して終了                                                        |
| オンデマンド | `uv run jvstable realtime --race-id 202602141011` | 指定レースのみ即時取得                                                                  |

### 取得タイミング（ポーリングモード）

| タイミング       | fetch_type | 取得内容                                          |
| ---------------- | ---------- | ------------------------------------------------- |
| 発走 55〜65 分前 | `first`    | オッズ・票数・レース情報・マイニング予想          |
| 発走 25〜35 分前 | `second`   | 上記 + 馬体重。スナップショット保存・異常検知実行 |
| 発走後 35〜45 分 | `result`   | 着順・タイム・払戻・確定オッズ・票数・馬体重      |

詳細な設計は [realtime.md](realtime.md) を参照する。

---

## 15. load-timeseries-odds

過去の時系列オッズ（0B41）を日付範囲指定で一括取得し、`odds_win_history` テーブルに保存する。**Windows 専用**（JV-Link COM 依存）。

データフローは `realtime` コマンドの 0B41 取得パス（`_fetch_and_save_timeseries_odds`）と同一であるが、`load-data` のように日付範囲を指定して過去レースをまとめて処理できる。

```powershell
uv run jvstable load-timeseries-odds [オプション]
```

| オプション                | 説明                                                                 |
| ------------------------- | -------------------------------------------------------------------- |
| `--start-date YYYY-MM-DD` | 取得開始日。省略時は実行日の 3 日前                                  |
| `--end-date YYYY-MM-DD`   | 取得終了日。省略時は実行日の 3 日後                                  |
| `--with-anomaly`          | 取得後にオッズ異常検知（8 特徴量）も算出する                         |
| `--force`                 | 既に `odds_win_history` にデータがあるレースもスキップせず再取得する |
| `--interval SECONDS`      | レース間のスリープ秒数（既定: `1.0`）。JV-Link への負荷を抑制する    |
| `--log-file PATH`         | ログ出力先ファイル（既定: `logs/load-timeseries-odds.log`）          |

### 動作

1. `races` テーブルから指定日付範囲内のレース一覧を取得する
2. 各レースに対し JVRTOpen で 0B41（時系列オッズ）を取得し、`odds_win_history` に UPSERT する
3. `--with-anomaly` 指定時は取得後にオッズ異常検知（8 特徴量）を算出し `race_entries.odds_anomaly` に保存する

### レジューム

既に `odds_win_history` にデータがあるレースは自動的にスキップする。`--force` を指定するとスキップせず再取得する。処理途中で中断しても、再実行すれば未処理のレースから再開される。

### レート制限

| 制御                   | 既定値 | 説明                                          |
| ---------------------- | ------ | --------------------------------------------- |
| レース間スリープ       | 1.0 秒 | `--interval` で変更可。JV-Link への負荷を抑制 |
| 日付切り替え時スリープ | 3.0 秒 | 日付が変わるタイミングで追加の休止を入れる    |

### 前提条件

- `races` テーブルにレースが投入済みであること（`load-data --phase races` を先に実行する）

### 実行例

```powershell
# 直近3日分の時系列オッズを取得（日付省略）
uv run jvstable load-timeseries-odds

# 2024年1月の時系列オッズを一括取得
uv run jvstable load-timeseries-odds --start-date 2024-01-01 --end-date 2024-01-31

# 異常検知特徴量も同時に算出
uv run jvstable load-timeseries-odds --start-date 2024-01-01 --end-date 2024-03-31 --with-anomaly

# 既存データがあっても再取得する
uv run jvstable load-timeseries-odds --start-date 2024-01-01 --end-date 2024-01-31 --force

# レート制限を緩和（2秒間隔）
uv run jvstable load-timeseries-odds --start-date 2024-01-01 --end-date 2024-12-31 --interval 2.0
```

### 所要時間の目安

| 期間   | レース数（目安）  | 所要時間（interval=1.0s） |
| ------ | ----------------- | ------------------------- |
| 1 か月 | 約 300 レース     | 約 10 分                  |
| 1 年   | 約 3,500 レース   | 約 2 時間                 |
| 全期間 | 約 140,000 レース | 約 3〜4 日                |

---

## 15b. compute-anomaly

DB 上の `odds_win_history` のデータから異常検知特徴量（8特徴量）を再算出し、`race_entries.odds_anomaly`（JSONB）に上書き保存する。JV-Link への通信は一切行わない。

`load-timeseries-odds --with-anomaly` とは異なり、オッズデータの再取得を伴わずに異常検知の再計算だけを実行できる。アルゴリズム修正後のバックフィルや、特定レースの再算出に使用する。

```powershell
uv run jvstable compute-anomaly [オプション]
```

| オプション                | 説明                                                   |
| ------------------------- | ------------------------------------------------------ |
| `--start-date YYYY-MM-DD` | 開始日。省略時は実行日の 3 日前                        |
| `--end-date YYYY-MM-DD`   | 終了日。省略時は実行日の 3 日後                        |
| `--race-id YYYYMMDDJJRR`  | 特定レースのみ処理（日付範囲と併用可）                 |
| `--log-file PATH`         | ログ出力先ファイル（既定: `logs/compute-anomaly.log`） |

### 動作

1. `odds_win_history` にデータが存在するレースを日付範囲（または `--race-id`）で絞り込む
2. 各レースに対し `_detect_and_save_anomalies_v2()` を実行し、T1〜T6 の6時点から8特徴量を算出する
3. `race_entries.odds_anomaly` を上書き更新する

### 前提条件

- `odds_win_history` にデータが投入済みであること（`load-timeseries-odds` または `realtime` で取得済み）
- `races` テーブルに発走時刻（`start_time_value`）が設定されていること

### 実行例

```powershell
# 直近3日分を再算出（日付省略）
uv run jvstable compute-anomaly

# 2024年1月分を再算出
uv run jvstable compute-anomaly --start-date 2024-01-01 --end-date 2024-01-31

# 特定レースのみ再算出
uv run jvstable compute-anomaly --race-id 202402180510
```

---

## 16. scrape

Web サイトからデータをスクレイピングする。

```powershell
uv run jvstable scrape [オプション]
```

| オプション                | 説明                                                                                                                   |
| ------------------------- | ---------------------------------------------------------------------------------------------------------------------- |
| `--source SOURCE`         | 対象サイト（`all` / `netkeiba` / `keibabook` / `nishida`）。既定: 環境変数 `SCRAPE_SOURCE` or `all`                    |
| `--start-date YYYY-MM-DD` | 開始日。省略時は実行日の 3 日前                                                                                        |
| `--end-date YYYY-MM-DD`   | 終了日。省略時は実行日の 3 日後                                                                                        |
| `--no-force`              | 未取得分のみ対象とする（既定は強制上書き。詳細は運用ドキュメント参照）                                                 |
| `--skip-vpn`              | VPN 接続をスキップする（ローカル開発時向け。環境変数 `SCRAPE_SKIP_VPN=1` と同等）                                      |
| `--no-resume`             | 起動時の自動リカバリを無効化し、`data/scrape` の既存チェックポイントを削除して新規開始する（未反映データは破棄される） |
| `--no-headless`           | ブラウザを表示する（目視確認用）                                                                                       |
| `--log-file PATH`         | ログ出力先ファイル（既定: 環境変数 `SCRAPE_LOG_FILE` or `logs/scrape.log`）                                            |

`--no-resume` は環境変数 `SCRAPE_NO_RESUME=1` でも有効化できる。
既定ログ（`logs/scrape.log`）を使用する場合、実行開始時に既存ファイルは `logs/archive/` へタイムスタンプ付き（`scrape_YYYYMMDD_HHMMSS_PID.log`）で自動退避される。

`--no-force` の未取得判定とデータ未提供（リダイレクト）判定の詳細は `docs/scraping/operations.md` を参照すること。

### 取得データ

| ソース      | 取得内容                             | 保存先                                   |
| ----------- | ------------------------------------ | ---------------------------------------- |
| netkeiba    | レース名                             | `races.race_name_netkeiba`               |
| 競馬ブック  | 厩舎の話（談話）・調教短評・攻め解説 | `race_entries_extra`                     |
| 競馬新聞&SI | 西田式スピード指数                   | `race_entries.post_speed_figure_nishida` |

### 実行例

```powershell
# 日次更新（デフォルト: ±3日、強制上書き）
uv run jvstable scrape

# ローカル開発（VPN スキップ + ブラウザ表示）
uv run jvstable scrape --skip-vpn --no-headless

# ソースを指定
uv run jvstable scrape --source netkeiba --skip-vpn --no-headless

# 未取得分のみ（リクエスト数を抑えたい場合）
uv run jvstable scrape --no-force

# 既存チェックポイントを破棄して新規開始（バッチ運用向け）
uv run jvstable scrape --no-resume

# バックフィル
uv run jvstable scrape --start-date 2020-01-01 --end-date 2024-12-31
```

### 前提条件

- `v_race_external_ids` ビューが DB に作成済みであること。未作成の場合は起動に失敗する。`uv run jvstable apply-views` で作成できる
- Playwright の Chromium をインストールする: `uv run playwright install chromium`
- `.env` に認証情報（`NETKEIBA_USERNAME`, `NETKEIBA_PASSWORD`, `KEIBABOOK_USERNAME`, `KEIBABOOK_PASSWORD`）を設定する

---

## 17. extract-comments

`race_entries_extra` の `kb_stable_comment` から馬名・評価記号・出典等のプレフィックスを正規表現で除去し、ピュアなコメント本文を `kb_stable_comment_extracted` に格納する。

```powershell
uv run jvstable extract-comments [オプション]
```

| オプション                | 説明                                                           |
| ------------------------- | -------------------------------------------------------------- |
| `--race-id ID`            | 特定レースのみ処理（YYYYMMDDJJRR 形式）                        |
| `--start-date YYYY-MM-DD` | 開始日（`--end-date` と対で指定。両方省略時は実行日の3日前）   |
| `--end-date YYYY-MM-DD`   | 終了日（`--start-date` と対で指定。両方省略時は実行日の3日後） |
| `--force`                 | 処理済みレースも含めて強制再処理する（既存結果を上書き）       |
| `--log-file PATH`         | ログ出力先ファイル（既定: `logs/extract-comments.log`）        |

既定ログ（`logs/extract-comments.log`）を使用する場合、実行開始時に既存ファイルは `logs/archive/` へタイムスタンプ付き（`extract-comments_YYYYMMDD_HHMMSS_PID.log`）で自動退避される。

### 動作

`kb_stable_comment` に含まれる馬名・評価記号（◎○▲△×）・出典情報等のプレフィックスを正規表現で除去し、コメント本文のみを `kb_stable_comment_extracted` に保存する。`analyze-comments` / `embed-comments` の前処理ステップとして使用する。

### 実行例

```powershell
# 日次更新（実行日 ± 3日の未処理分を抽出）
uv run jvstable extract-comments

# 特定レースのみ
uv run jvstable extract-comments --race-id 202602151012

# 期間指定で未処理分を抽出
uv run jvstable extract-comments --start-date 2016-01-01 --end-date 2016-12-31

# 処理済みも含めて強制再抽出
uv run jvstable extract-comments --force --start-date 2024-01-01 --end-date 2024-12-31
```

### Docker 実行（ml-pipeline コンテナ）

```bash
docker compose run --rm ml-pipeline extract-comments
docker compose run --rm ml-pipeline extract-comments --start-date 2016-01-01 --end-date 2026-02-17
```

### 前提条件

- `race_entries_extra` に `kb_stable_comment` が格納済みであること（`scrape` コマンドで取得する）
- `ml` 依存グループのインストール: `uv sync --group ml`

詳細な設計は [../development/comment-analysis.md](../development/comment-analysis.md) を参照する。

---

## 18. analyze-comments

`race_entries_extra` のコメントテキストを LLM（OpenAI gpt-5-nano API）で構造化し、`race_comments_features` に格納する。

```powershell
uv run jvstable analyze-comments [オプション]
```

| オプション                | 説明                                                                                                       |
| ------------------------- | ---------------------------------------------------------------------------------------------------------- |
| `--batch`                 | Batch API で処理する（初回バックフィル / 再生成用、コスト 50% OFF）。`--race-id` とは併用不可              |
| `--race-id ID`            | 特定レースのみ処理（YYYYMMDDJJRR 形式）。通常 API で即時処理する                                           |
| `--target-column COL`     | 特定カラムのみ処理（`kb_stable_comment` / `nk_stable_comment` / `kb_training_analysis`）。省略時は全カラム |
| `--start-date YYYY-MM-DD` | 開始日（`--end-date` と対で指定。両方省略時は実行日の3日前）                                               |
| `--end-date YYYY-MM-DD`   | 終了日（`--start-date` と対で指定。両方省略時は実行日の3日後）                                             |
| `--force`                 | 処理済みレースも含めて強制再処理する（既存結果を上書き）                                                   |
| `--prompt-version VER`    | プロンプトバージョン（省略時はデフォルト）                                                                 |
| `--dry-run`               | API を呼ばずにプロンプトを確認する                                                                         |
| `--log-file PATH`         | ログ出力先ファイル（既定: `logs/analyze-comments.log`）                                                    |

既定ログ（`logs/analyze-comments.log`）を使用する場合、実行開始時に既存ファイルは `logs/archive/` へタイムスタンプ付き（`analyze-comments_YYYYMMDD_HHMMSS_PID.log`）で自動退避される。

### API モード

| モード             | フラグ    | 用途                      | コスト      | レスポンス   |
| ------------------ | --------- | ------------------------- | ----------- | ------------ |
| 通常（デフォルト） | なし      | 日次更新                  | 通常料金    | 即時         |
| バッチ             | `--batch` | 初回バックフィル / 再生成 | **50% OFF** | 最大 24 時間 |

**注意**:

- OpenAI Batch API の入力ファイル（JSONL）にはモデルごとのサイズ上限（例: `gpt-5-nano-2025-08-07` は 200MB）がある
- 長期間バックフィルは年単位で分割して実行すること（必要に応じて半年単位・カラム単位に分割する）

### 処理単位

1 レース × 1 カラム = 1 API コール。同一レースの全馬を並べてスコアリングすることで、レース内の相対的なバランスを取る。

### 実行例

```powershell
# 日次更新（通常 API で未処理分を即時構造化）
uv run jvstable analyze-comments

# 特定レースのみ（通常 API）
uv run jvstable analyze-comments --race-id 202602151012

# 特定カラムのみ
uv run jvstable analyze-comments --target-column kb_stable_comment

# バックフィル（Batch API、年単位で分割実行）
uv run jvstable analyze-comments --batch --start-date 2016-01-01 --end-date 2016-12-31

# ドライラン（API を呼ばずにプロンプトを確認）
uv run jvstable analyze-comments --dry-run
```

### Docker 実行（ml-pipeline コンテナ）

```bash
# 日次更新（通常 API）
docker compose run --rm ml-pipeline analyze-comments

# バックフィル（Batch API、年単位で分割実行）
docker compose run --rm ml-pipeline analyze-comments --batch --start-date 2016-01-01 --end-date 2016-12-31
```

### 前提条件

- `.env` に `OPENAI_API_KEY` を設定する
- `ml` 依存グループのインストール: `uv sync --group ml`

詳細な設計は [../development/comment-analysis.md](../development/comment-analysis.md) を参照する。

---

## 19. embed-comments

`race_entries_extra` のコメントテキストを Embedding モデル（Ruri v3-70m）でベクトル化し、`race_comments_embeddings` に格納する。

```powershell
uv run jvstable embed-comments [オプション]
```

| オプション                | 説明                                                                                                                                                                          |
| ------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `--race-id ID`            | 特定レースのみ処理（YYYYMMDDJJRR 形式）                                                                                                                                       |
| `--target-column COL`     | 特定カラムのみ処理（`kb_stable_comment_extracted` / `nk_stable_comment_extracted` / `kb_training_analysis` / `kb_training_brief` / `nk_training_brief`）。省略時は全 5 カラム |
| `--start-date YYYY-MM-DD` | 開始日（`--end-date` と対で指定。両方省略時は実行日の3日前）                                                                                                                  |
| `--end-date YYYY-MM-DD`   | 終了日（`--start-date` と対で指定。両方省略時は実行日の3日後）                                                                                                                |
| `--force`                 | 処理済みレースも含めて強制再処理する（既存結果を上書き）                                                                                                                      |
| `--log-file PATH`         | ログ出力先ファイル（既定: `logs/embed-comments.log`）                                                                                                                         |

既定ログ（`logs/embed-comments.log`）を使用する場合、実行開始時に既存ファイルは `logs/archive/` へタイムスタンプ付き（`embed-comments_YYYYMMDD_HHMMSS_PID.log`）で自動退避される。

### 処理方式

Ruri v3-70m（384 次元）を NAS 上でローカル CPU 推論する。API コスト不要。1 レース分をバッチでエンコードする。

### 実行例

```powershell
# 未処理分を一括ベクトル化
uv run jvstable embed-comments

# バックフィル（10年分、約 7 時間）
uv run jvstable embed-comments --start-date 2016-01-01 --end-date 2025-12-31

# 特定カラムのみ
uv run jvstable embed-comments --target-column kb_stable_comment_extracted
```

### Docker 実行（ml-pipeline コンテナ）

```bash
docker compose run --rm ml-pipeline embed-comments
docker compose run --rm ml-pipeline embed-comments --start-date 2016-01-01 --end-date 2025-12-31
```

### 前提条件

- `ml` 依存グループのインストール: `uv sync --group ml`
- 初回実行時にモデルが Hugging Face Hub から自動ダウンロードされる

詳細な設計は [../development/comment-analysis.md](../development/comment-analysis.md) を参照する。

---

## 20. admin-ui

管理 UI サーバー（FastAPI + HTMX + DaisyUI）を起動する。

```powershell
# 既定ポート 8080 で起動
uv run jvstable admin-ui

# ポート指定 + ホットリロード（開発用）
uv run jvstable admin-ui --port 3000 --reload
```

### オプション

| オプション | 既定値                             | 説明                     |
| ---------- | ---------------------------------- | ------------------------ |
| `--port`   | 環境変数 `ADMIN_UI_PORT` or `8080` | ポート番号               |
| `--reload` | `false`                            | ホットリロード（開発用） |

環境変数 `ADMIN_UI_PORT`, `ADMIN_UI_RELOAD`, `ADMIN_UI_LOG_LEVEL` でも制御可能である。

本番環境では NSSM サービスとして常駐させる。詳細は [automation.md](automation.md) §2 を参照する。

管理 UI の画面構成・API エンドポイントは [../admin-ui/README.md](../admin-ui/README.md) を参照する。出馬表 API `/api/race-entries/{race_id}` はクエリ `include_cancelled=1` で取消・除外馬を含められる（既定は除外）。

---

## 関連ドキュメント

- 初回セットアップ: [setup.md](setup.md)
- 運用シナリオ: [scenarios.md](scenarios.md)
- 自動化: [automation.md](automation.md)
- リアルタイムコマンド設計: [realtime.md](realtime.md)
- データ品質チェック: [data-quality.md](data-quality.md)
- 管理 UI: [../admin-ui/README.md](../admin-ui/README.md)
- コメント構造化・ベクトル化: [../development/comment-analysis.md](../development/comment-analysis.md)
