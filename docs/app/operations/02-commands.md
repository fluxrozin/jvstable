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
| `--phase` | 取得対象（masters / races / odds / mining / **pedigree**）。省略時は一連実行（--setup でないときは masters → pedigree → races → odds → mining。--setup 時は races → odds → mining のみ）。**pedigree** は BLDN ストリームで繁殖馬マスタ（HN）を取得し breeding_horses に投入する（4・5 代閉包用）。**注意**: 個別指定時は `masters → pedigree → races → odds → mining` の順序を守ること。特に odds フェーズは races テーブルに存在する race_id のみを対象とするため、races フェーズの後に実行する必要がある。 |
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

# 初回構築（レース・オッズ・マイニング）
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 2025-12-31 --setup

# 通常更新
uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-12-31

# 血統（BLDN/HN → breeding_horses）。4・5 代閉包を埋める前に実行する。
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 2099-12-31 --phase pedigree --setup
```

### 2.4 メトリクス出力

load-data 実行後、以下の形式でメトリクスがログに出力される。

```
METRICS {"event": "run_summary", "elapsed_sec": 123.45, "phases": ["races", "odds"], "record_count_by_spec": {"RA": 100, "SE": 1500, "O1": 200}}
```

---

## 3. seed-code-masters

code_masters シードを既存 DB に投入する（冪等）。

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

統計マテリアライズドビュー（mv_horse_statistics 等）を一括更新する。load-data や日次バッチ後に実行する（psql が使えない環境向け）。

```bash
uv run python -m jvstable.cli refresh-statistics [オプション]
```

| オプション | 説明 |
|------------|------|
| `--log-file PATH` | ログ出力先ファイル |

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

- **通常**: load-data（phase=races）完了時に自動実行されるため、手動実行は不要である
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

DB 内部の整合性チェックを実行する。race_entries.race_date と races.race_date の不一致、および race_entries の重複（同一 race_id, horse_number, race_date が複数行）を検知する。不整合がある場合は終了コード 1 を返す。`--start-date` / `--end-date` を指定すると、期間別件数サマリ（日付ごとのレース数・出走馬数）も出力する。

```bash
uv run python -m jvstable.cli check-integrity [オプション]
```

| オプション | 説明 |
|------------|------|
| `--log-file PATH` | ログ出力先ファイル |
| `--start-date DATE` | 期間別件数サマリの開始日（YYYY-MM-DD）。`--end-date` と併用 |
| `--end-date DATE` | 期間別件数サマリの終了日（YYYY-MM-DD）。`--start-date` と併用 |

**出力例**（期間指定あり）:

```
=== 整合性チェック結果 ===

1. race_entries.race_date と races.race_date の不一致: 0 件

2. race_entries の重複: 0 件

結果: OK（不整合なし）

=== 期間別件数サマリ（2025-01-05 ～ 2025-01-26）===
  2025-01-05  races=12  entries=168
  2025-01-06  races=12  entries=162
  2025-01-11  races=12  entries=180
  2025-01-12  races=12  entries=174
  2025-01-18  races=12  entries=172
  2025-01-19  races=12  entries=166
  2025-01-25  races=12  entries=170
  2025-01-26  races=12  entries=176
```

---

## 13. realtime（リアルタイム速報データ取得）

レース当日にオッズ・馬体重などの速報データをリアルタイムで取得する。`JVOpen`（蓄積系）ではなく `JVRTOpen`（リアルタイム系）を使用する。

```bash
uv run python -m jvstable.cli realtime [オプション]
```

| オプション | 説明 |
|------------|------|
| `--target-date` | 取得対象日（YYYY-MM-DD）。省略時は当日 |
| `--courses` | 競馬場コードをカンマ区切り（例: `05,06,09`） |
| `--races` | レース番号をカンマ区切り（例: `1,11,12`） |
| `--race-id` | netkeiba形式のレースID（YYYYJJKKDDRR）を指定してオンデマンド取得 |
| `--dataspec` | 取得する dataspec（カンマ区切り）。既定: 全対象 |
| `--once` | 1回実行して終了（ポーリングしない） |
| `--log-file PATH` | ログ出力先ファイル（既定: `logs/real-time.log`） |

ポーリング間隔は既定10分（`POLL_INTERVAL_MIN = 10`）である。

**取得データ**:

| dataspec | 内容 | 反映先 |
|----------|------|--------|
| 0B15 | レース情報・出走馬・払戻 | races, race_entries, payouts |
| 0B31〜0B34 | オッズ（単複枠・馬連・ワイド・馬単） | odds |
| 0B20 | 票数 | races.post_ticket_pools |
| 0B11 | 馬体重 | race_entries.body_weight |
| 0B14 | 天候・取消・騎手変更・発走時刻変更・コース変更 | races, race_entries |
| 0B13, 0B17 | マイニング予想 | dm_mining_predictions, tm_mining_predictions |


詳細な設計は [../spec/10-realtime-command.md](../spec/10-realtime-command.md) を参照する。

---

## 14. scrape（スクレイピング）

Web サイトからデータをスクレイピングする。ローカル環境（VPN なし・ブラウザ表示）と Docker 環境（NordVPN 経由）の両方に対応する。

```bash
uv run jvstable scrape [オプション]
```

### 14.1 オプション

| オプション | 説明 |
|------------|------|
| `--source SOURCE` | 対象サイト（`all` / `netkeiba` / `keibabook`）。既定: `all` |
| `--rate-limit SEC` | リクエスト間の待機秒数。既定: `2.0` |
| `--skip-vpn` | VPN 接続をスキップする（ローカル開発時に使用） |
| `--no-headless` | ブラウザを表示する（ログイン挙動の目視確認用） |
| `--session-dir DIR` | セッション保存先ディレクトリ。指定すると Cookie を保存し、次回はログインをスキップ。省略時は環境変数 `BROWSER_STORAGE_STATE_DIR` を参照 |
| `--date YYYY-MM-DD` | 指定日のデータを取得する。省略時は DB の未取得分を自動検出 |
| `--race-id RACE_ID` | 指定レース（12桁）の談話を取得する。`--source keibabook` と併用推奨 |
| `--setup` | DB 内の全未取得分を対象とする（初回バックフィル用）。省略時は直近 7 日間のみ対象 |
| `--log-file PATH` | ログ出力先ファイル |

**取得対象の優先順位**: `--race-id` > `--date` > 自動検出（`--setup` の有無で対象範囲が変わる）。

**モード**: `load-data` と同様に、初回バックフィル（`--setup`）と日次更新（デフォルト）を使い分ける。

| モード | 対象範囲 | 用途 |
|--------|---------|------|
| デフォルト | 直近 7 日間の未取得分 | 日次更新（NAS タスクスケジューラ） |
| `--setup` | 全期間の未取得分 | 初回バックフィル（手動実行） |

### 14.2 取得データ

| ソース | 取得内容 | 保存先 |
|--------|---------|--------|
| netkeiba | レース名 | `races.race_name_netkeiba` |
| 競馬ブック | 厩舎の話（談話） | `race_entries_extra`（`discourse_evaluation`, `stable_comment_source`, `stable_comment`） |

### 14.3 実行例

```bash
# --- 初回バックフィル（--setup: 全期間の未取得分） ---
uv run jvstable scrape --setup --skip-vpn --session-dir ./sessions
docker-compose run --rm -e SCRAPE_SETUP=1 scraper

# --- 日次更新（デフォルト: ±3日の未取得分） ---
uv run jvstable scrape --skip-vpn --session-dir ./sessions
docker-compose run --rm scraper

# --- 指定日・指定レース ---
# ローカル開発（ブラウザ表示、VPN なし）
uv run jvstable scrape --source netkeiba --date 2021-06-12 --skip-vpn --no-headless

# 競馬ブック：特定レースの談話を取得
uv run jvstable scrape --source keibabook --race-id 202101010101 --skip-vpn --no-headless --session-dir ./sessions

# 競馬ブック：指定日の全レースの談話を取得
uv run jvstable scrape --source keibabook --date 2021-02-13 --skip-vpn --no-headless --session-dir ./sessions
```

### 14.4 セッション永続化

`--session-dir` を指定すると、ログイン後の Cookie/LocalStorage を `session.json` に保存する。次回実行時にセッションが有効であればログインをスキップし、無効であれば再ログインして保存し直す。

セッション永続化が有効な場合、終了時にログアウトを行わない（ログアウトするとセッションが無効化されるため）。

### 14.5 前提条件

- **初回のみ**: Playwright の Chromium をインストールする。

```bash
uv run playwright install chromium
```

- **認証情報**: `.env` に `NETKEIBA_USERNAME`, `NETKEIBA_PASSWORD`, `KEIBABOOK_USERNAME`, `KEIBABOOK_PASSWORD` を設定する。

詳細な運用手順は [../extension/03-scraping-operations.md](../extension/03-scraping-operations.md) を参照する。

---

## 15. Alembic（マイグレーション）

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

## 16. jvlink-bridge のビルド

C# ブリッジ（`jvlink-bridge/`）のビルドコマンドである。JV-Link からデータを取得する場合に必要となる。

### 16.1 一括ビルド（推奨）

```powershell
dotnet build jvlink-bridge -c Debug && dotnet publish jvlink-bridge -c Release
```

Debug 版（開発用）と Release/publish 版（本番用・self-contained 単一ファイル）を順にビルドする。

### 16.2 個別ビルド

```powershell
# Debug 版のみ
dotnet build jvlink-bridge -c Debug

# Release/publish 版のみ
dotnet publish jvlink-bridge -c Release
```

### 16.3 出力先

| 構成 | 出力先 |
|------|--------|
| Debug | `jvlink-bridge/bin/Debug/net10.0-windows/win-x86/` |
| Release (publish) | `jvlink-bridge/bin/Release/net10.0-windows/win-x86/publish/` |

### 16.4 動作モード

jvlink-bridge.exe は 2 つのモードを使用する。

| モード | 起動方法 | 用途 |
|--------|---------|------|
| **multi-dump** | `jvlink-bridge.exe multi-dump <app_id>` | `load-data` が使用する。JVInit を **1 回だけ** 呼び、stdin/stdout で複数のダンプリクエストを逐次処理する。フェーズごとのプロセス再起動が不要のため高速かつダイアログ表示が最小（初回の 1 回のみ） |
| **bridge（対話）** | `jvlink-bridge.exe`（引数なし） | `realtime` コマンドが使用する。stdin/stdout の JSON Lines プロトコルで JVRTOpen 等を対話的に操作する |

いずれも `load-data` / `realtime` コマンドが内部的に起動するため、ユーザーが直接指定する必要はない。

### 16.5 注意事項

- `load-data` コマンドは **Release/publish 版を優先して使用する**。ソースを変更した場合は `dotnet publish jvlink-bridge -c Release` を必ず実行すること（`dotnet build -c Debug` だけでは本番実行に反映されない）
- ビルド時に `jvlink-bridge.exe` がロックされてエラーになる場合は、実行中の jvlink-bridge プロセスを終了してからリビルドする
- .NET SDK 10.0 以降では `--project` フラグは廃止されている。プロジェクトパスは引数として直接渡すこと
- 前提条件: .NET SDK 10.0 以上、JV-Link（JRA-VAN Data Lab. SDK）

---

## 17. 共通オプション

すべてのコマンドで使用できるオプション。

| オプション | 説明 |
|------------|------|
| `--log-file PATH` | ログ出力先ファイル（既定: `logs/jvstable.log`） |

### 17.1 ログレベル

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

## 18. 関連ドキュメント

- 初回セットアップ: [01-setup.md](01-setup.md)
- 運用シナリオ: [03-scenarios.md](03-scenarios.md)
- 起動方式・自動化: [07-startup-automation.md](07-startup-automation.md)
- マイグレーション: [04-migration.md](04-migration.md)
