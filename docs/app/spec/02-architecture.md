# アーキテクチャ・技術設計

競馬データ取得〜PostgreSQL保存アプリケーションのアーキテクチャ、モジュール構成、データフロー、ETL設計を定義する。

---

## 1. 全体アーキテクチャ

### 1.1 レイヤー構成

```text
┌─────────────────────────────────────────────────────────────────────────────┐
│  Entry (CLI)                                                                │
│  cli/load_data, cli/realtime, cli/seed, cli/audit … 引数検証、ログ設定       │
└─────────────────────────────────────────────────────────────────────────────┘
                                        │
                                        ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  DataLoader (data_loader.py)                                                │
│  JV-Link セッション管理、fromtime/watermark 計算、フェーズ実行の統括           │
└─────────────────────────────────────────────────────────────────────────────┘
                                        │
                                        ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  PhaseLoader (orchestration/phase_loaders/*.py)                              │
│  フェーズ固有のストリーム管理（DIFF/DIFN/RACE/SNAP/SNPN/MING/BLDN の open/close）│
└─────────────────────────────────────────────────────────────────────────────┘
                                        │
                                        ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  ReadLoop (orchestration/read_loop.py)                                       │
│  JV-Link ストリームからの逐次読み取り、レコード種別判定                        │
└─────────────────────────────────────────────────────────────────────────────┘
         │                    │                    │
         ▼                    ▼                    ▼
┌─────────────────┐  ┌─────────────────┐  ┌─────────────────────────────────┐
│  JV-Link 層     │  │  Parser 層      │  │  RecordRouter + PhaseHandler      │
│  jra_api        │  │  parsers/        │  │  orchestration/record_router      │
│  (C# ブリッジ)  │  │  JV-Data → 辞書  │  │  orchestration/phases/ + buffers/ │
└────────┬────────┘  └─────────────────┘  └─────────────────────────────────┘
         │ JSON Lines
┌────────▼────────┐
│  jvlink-bridge  │
│  (C# / 32bit)   │
│  COM → Base64    │
└─────────────────┘
                                                   │
                                                   ▼
                            ┌─────────────────────────────────────────────┐
                            │  Loaders（永続化責務）                        │
                            │  loaders/masters/ / races/ / odds / mining   │
                            │  UPSERT・冗長同期・バッチ                      │
                            └─────────────────────────────────────────────┘
                                                   │
                                                   ▼
                            ┌─────────────────────────────────────────────┐
                            │  infra/database                              │
                            │  接続・スキーマ初期化・シード・watermark 管理   │
                            └─────────────────────────────────────────────┘
                                                   │
                                                   ▼
                            ┌─────────────────────────────────────────────┐
                            │  PostgreSQL（schemas/init.sql）               │
                            └─────────────────────────────────────────────┘
```

---

## 2. モジュール構成

### 2.1 パッケージ構成（src/jvstable）

| モジュール | 責務 |
|------------|------|
| `cli/` | コマンド解析パッケージ。サブモジュール: `init_db`, `load_data`, `realtime`, `scrape`, `seed`, `audit`, `check_stubs`, `_common`（共通設定）。load-data / realtime は Windows 専用（JV-Link COM 依存）。サブコマンド一覧は [../operations/02-commands.md](../operations/02-commands.md) 参照 |
| `infra/` | 基盤モジュールパッケージ。`jra_api`（C# ブリッジ経由の JV-Link ラッパー、`BridgeProcessManager` 含む）、`database`（環境変数からの接続、エンジン作成、スキーマ初期化、watermark 管理）、`dump_manager`（ダンプファイル管理・リトライ付きダンプ実行）、`dump_reader`（JSONL ダンプファイル読み取り、`DumpFileIterator`）、`bridge_process`（`BridgeProcessManager` の再エクスポート）、`error_logging`（error_logs テーブルへのエラー記録） |
| `core/` | `retry`（リトライ付き実行）、`models`（データモデル `ReadAndSaveOptions`）、`types`（型定義 `PhaseLiteral`, `MastersFormatLiteral`） |
| `data_loader` | 期間・競馬場・phase に基づく取得オーケストレーション、fromtime/watermark 計算、レース存在キャッシュ |
| `parsers/` | JV-Data パーサパッケージ。`parse_record` ディスパッチャを提供。種別ごとにサブモジュール: `races`, `masters`, `training`, `courses`, `odds`, `mining`, `breeding`, `schedule`, `speed_report`, `stats`。共通ユーティリティは `_common` |
| `api` | FastAPI ベースのリアルタイムデータ取得 API サーバー。C# ブリッジ経由で JV-Link COM からリアルタイムデータを取得し HTTP API として提供。エンドポイント: `/health`, `/realtime/race`, `/realtime/kaisai`, `/realtime/dataspecs` |
| `exceptions` | カスタム例外（`DatabaseConnectionError`） |
| `admin_ui/` | FastAPI + HTMX + Alpine.js による管理 UI。サブモジュール: `routes/`（dashboard, operations, entries, logs, error_logs）、`services/`（command_runner, db_stats, entries, log_reader）。詳細は [../extension/05-admin-ui.md](../extension/05-admin-ui.md) 参照 |
| `scraping/` | Web スクレイピングモジュール。Playwright + BeautifulSoup による netkeiba / 競馬ブック / 西田式の取得。サブモジュール: `sites/`（netkeiba, keibabook, nishida）、`browser`（Playwright ブラウザ管理、ボット検知回避）、`profiles`（サイト別プロファイル・指紋選択）、`vpn`（NordVPN 接続管理）、`checkpoint`（JSONL チェックポイント）。詳細は [../extension/01-scraping-overview.md](../extension/01-scraping-overview.md) 参照 |

### 2.2 Orchestration（オーケストレーション層）

DataLoader から抽出された責務別モジュール群。

| モジュール | 責務 |
|------------|------|
| `orchestration.phase_loaders/` | フェーズ別ストリーム管理。サブモジュール: `_config`（`ExecutionContext`, `LoadConfig`）、`masters`（DIFF/DIFN）、`pedigree`（BLDN/HN）、`races`（RACE+補助ストリーム）、`stats`（SNAP/SNPN → CK）、`odds`（RACE再オープン）、`mining`（MING） |
| `orchestration.read_loop` | JV-Link ストリームの読み取りループ。リターンコード処理、レコードスキップ、レジューム |
| `orchestration.record_router` | レコード種別のルーティング・スキップ判定。`should_skip_raw()`（パース前の先頭2バイトでスキップ判定）、`should_skip_parsed()`（パース後のフォールバック判定）、`route_record()`（ハンドラーへのディスパッチ） |
| `orchestration.phases/` | `PhaseContext`（バッファ・統計管理）と `handle_*_record`（レコード種別ごとの処理）を提供。種別ごとのハンドラーモジュール（`*_handler.py`）で再エクスポート |
| `orchestration.buffers/` | バッファ管理パッケージ。一覧は 2.2.1 参照 |
| `orchestration.progress` | レジューム用進捗管理（`logs/load_progress.json` の読み書き） |
| `orchestration.metrics` | メトリクス収集・出力（処理件数、経過時間のログ出力、ボトルネック分析） |
| `orchestration.audit` | ロード結果の照合・監査（`race_entries.race_date` vs `races.race_date` の整合性チェック等） |
| `orchestration.check_stubs` | 残留ゴースト検知（7日以上 `is_stub=TRUE` のレコード） |
| `orchestration.derived_columns` | 派生カラムの一括計算・更新（`interval_days`, `post_speed_figure` 等） |
| `orchestration.constants` | 定数定義（バッチサイズ、コミット間隔、JV-Link バッファサイズなど） |

#### 2.2.1 バッファクラス一覧

`orchestration.buffers` で提供するバッファクラス。ReadLoop でパース結果を蓄積し、閾値またはストリーム終了時に Loaders へフラッシュする。

| クラス | 用途 | フラッシュ条件 |
|--------|------|--------------|
| RaceBuffer | レース・出走馬（RA/SE） | 20レースごとにバッチコミット |
| MasterBuffer | マスタ（BR/BN/KS/CH/UM/RC） | 種別ごと500件で UPSERT、1,000件でコミット |
| OddsBuffer | オッズ・払戻・票数（O1〜O6/HR/H1/H6） | 5,000件以上で並列フラッシュ、10バッチごとにコミット |
| MiningBuffer | マイニング予想（DM/TM） | 200件でバッチ UPSERT |
| StatsBuffer | 出走別着度数（CK） | 2,000件で COPY UPSERT、5,000件でコミット |
| BreedingBuffer | 繁殖馬（HN） | 200件で UPSERT、1,000件でコミット |
| TrainingBuffer | 調教記録（HC/WC） | バッチ処理 |
| CoursesBuffer | コース情報（CS） | バッチ処理 |

### 2.3 Loaders（永続化責務）

| モジュール | 責務 |
|------------|------|
| `loaders._common` | 共通ヘルパ（race_id 文字列化、オッズ値変換、発表日時変換、grade_cd 正規化） |
| `loaders.masters/` | マスタ UPSERT パッケージ。サブモジュール: `breeders`, `owners`, `jockeys`, `trainers`, `horses`, `stubs`（ゴースト確保）、`_common`（`dedupe_rows_by_key` 等） |
| `loaders.races/` | レース・出走馬 UPSERT パッケージ。サブモジュール: `core`（races テーブル、`link_postponed_races`）、`entries`（race_entries テーブル、冗長フィールド同期、`update_exception_status`） |
| `loaders.odds` | オッズ・単勝時系列・払戻・票数のバッチ UPSERT |
| `loaders.mining` | データマイニング予想（DM/TM）の UPSERT |
| `loaders.courses` | コース情報（CS）とコースレコード（RC）の UPSERT、手入力データ更新 |
| `loaders.stats` | 出走別着度数（CK）の COPY UPSERT（race_entry_stats） |
| `loaders.training` | 調教記録（HC/WC）の UPSERT |
| `loaders.breeding` | 繁殖馬（HN）の UPSERT |
| `loaders.schedule` | 開催スケジュール（YS）の反映（`apply_ys_schedule`, `_apply_graded_races`） |
| `loaders.speed_report` | 速報系レコード（WH/WE/AV/JC/TC/CC）の UPDATE |

---

## 3. C# ブリッジ（jvlink-bridge）

### 3.1 概要

JV-Link COM API の呼び出しは、C# で実装されたブリッジプロセス（`jvlink-bridge/`）を経由して行う。Python 側（`infra/jra_api.py`）は JSON Lines プロトコルで C# プロセスと通信する。

```text
┌──────────────────┐   JSON Lines (stdin/stdout)   ┌──────────────────────┐
│  Python           │ ◄────────────────────────────► │  jvlink-bridge.exe    │
│  infra/jra_api.py │                                │  (C# / 32bit WinForms)│
└──────────────────┘                                └──────────┬───────────┘
                                                                │ COM (IDispatch)
                                                    ┌──────────▼───────────┐
                                                    │  JV-Link ActiveX     │
                                                    │  (32bit COM)         │
                                                    └──────────────────────┘
```

### 3.2 C# ブリッジを導入した理由

Python の COM ライブラリ（win32com, comtypes）では以下の問題が発生するため、C# による外部プロセスに委譲する設計とした。

| 問題 | 詳細 |
|------|------|
| STA デッドロック | JV-Link は COM STA オブジェクトであり、Python の GIL と組み合わせるとメッセージポンプが正しく動作せず JVRead がハングする |
| BSTR マーシャリング | JVRead が返す BSTR の扱いが Python COM ライブラリでは不安定であり、メモリリークやクラッシュが発生する |
| メッセージループ | JV-Link は内部で PostMessage/SendMessage を使用するため、正規の Windows Forms メッセージループ（`Application.Run()`）が必要である |

### 3.3 アーキテクチャ

| 項目 | 詳細 |
|------|------|
| 実行ファイル | `jvlink-bridge.exe`（32bit Windows Forms アプリケーション） |
| ターゲット | .NET 10, `win-x86`（JV-Link が 32bit 専用 COM のため） |
| ホスティング | `AxHost` で JV-Link ActiveX コントロールを不可視フォームにホスト |
| メッセージループ | `Application.Run(new BridgeForm())` で正規のメッセージループを維持 |
| COM インターフェース | `InterfaceIsIDispatch` で IDispatch 経由の Late Binding |
| 通信プロトコル | stdin/stdout の JSON Lines（1 コマンド = 1 行） |
| ログ | stderr に出力（Python 側がバックグラウンドスレッドで読み取り） |

### 3.4 動作モード

jvlink-bridge.exe は 2 つのモードを使用する。

| モード | 起動方法 | 用途 |
|--------|---------|------|
| **multi-dump** | `jvlink-bridge.exe multi-dump <app_id>` | `load-data` が使用する。JVInit を **1 回だけ** 呼び、stdin/stdout で複数のダンプリクエストを逐次処理する。フェーズごとのプロセス再起動が不要のため高速かつダイアログ表示が最小（初回の 1 回のみ） |
| **bridge（対話）** | `jvlink-bridge.exe`（引数なし） | `realtime` コマンドが使用する。stdin/stdout の JSON Lines プロトコルで JVRTOpen 等を対話的に操作する |

いずれも `load-data` / `realtime` コマンドが内部的に起動するため、ユーザーが直接指定する必要はない。

**注**: C# 側には単発 dump モード（`jvlink-bridge.exe dump ...`）も残っているが、multi-dump に置き換わったため現在は使用していない。

### 3.5 JSON Lines プロトコル（bridge モード）

Python → C# のコマンド例:

```json
{"cmd": "init", "app_id": "MYAPP"}
{"cmd": "open", "dataspec": "RACE", "fromtime": "20250101000000", "option": 1}
{"cmd": "read", "buffer_size": 110000}
{"cmd": "close"}
{"cmd": "quit"}
```

C# → Python のレスポンス例:

```json
{"ok": true, "return_code": 0}
{"return_code": 1234, "data": "<Base64>", "filename": "RAXM2025...jvd"}
```

### 3.6 エンコーディング

JVRead が返す BSTR には、Shift-JIS のバイト列が 1 バイト = 1 文字（ゼロ拡張）として格納されている。C# ブリッジでは ISO 8859-1（Latin-1）エンコーディングでバイト列を復元し、Base64 エンコードして Python に転送する。

```text
JV-Link COM (BSTR)
  → 各文字の下位バイトが Shift-JIS のバイト値（U+0000〜U+00FF）
  → ISO 8859-1 で GetBytes(): 元の Shift-JIS バイト列を復元
  → Base64 エンコード → JSON Lines で転送
  → Python: Base64 デコード → cp932 デコード → str
```

**注意**: `Encoding.GetEncoding(932)`（CP932）で変換すると、U+0081 等の制御文字が `?` に置換され文字化けが発生する。必ず ISO 8859-1（コードページ 28591）を使用すること。

### 3.7 ソースファイル構成

| ファイル | 役割 |
|----------|------|
| `Program.cs` | エントリポイント、`BridgeForm`（不可視フォーム）、JSON Lines コマンドディスパッチ |
| `JVLinkWrapper.cs` | JV-Link COM ラッパー。Init/Open/Read/Close 等の COM 呼び出しとエンコーディング処理 |
| `AxJVLink.cs` | `AxHost` 派生クラス。JV-Link ActiveX コントロールのホスティング |
| `jvlink-bridge.csproj` | プロジェクト定義。`win-x86` ターゲット、WinForms 有効化、self-contained publish 設定 |

### 3.8 ビルド

```powershell
# ワークスペースルートから実行
dotnet build jvlink-bridge -c Debug && dotnet publish jvlink-bridge -c Release
```

**注意**: .NET SDK 10.0 以降では `--project` フラグは廃止されている。プロジェクトパスは引数として直接渡すこと。

| 構成 | 出力先 | 用途 |
|------|--------|------|
| Debug | `jvlink-bridge/bin/Debug/net10.0-windows/win-x86/` | 開発・デバッグ |
| Release (publish) | `jvlink-bridge/bin/Release/net10.0-windows/win-x86/publish/` | 本番実行（self-contained 単一ファイル） |

Python 側の `_find_bridge_exe()` は以下の優先順位で実行ファイルを探索する:

1. 環境変数 `JVLINK_BRIDGE_PATH`
2. `jvlink-bridge/bin/` 配下（逆順ソートのため Release が優先される）
3. `jvlink-bridge/publish/` 配下
4. PATH 上の `jvlink-bridge.exe`

**ソースを変更した場合は必ず Release/publish をリビルドすること**（`dotnet build -c Debug` だけでは本番実行に反映されない）。

### 3.9 前提条件

| 項目 | 要件 |
|------|------|
| .NET SDK | 10.0 以上（`win-x86` ワークロード含む） |
| JV-Link | JRA-VAN Data Lab. SDK に含まれる COM コンポーネント（32bit） |
| OS | Windows 10 以降（32bit COM をサポートする 64bit Windows でも動作） |

---

## 4. 技術選定

| 項目 | 選定 | 理由 |
|------|------|------|
| 言語 | Python 3.13（64bit） | JV-Link COM は C# ブリッジ（32bit）が処理するため、Python は 64bit で動作する |
| C# ブリッジ | .NET 10 / WinForms / win-x86 | JV-Link COM の STA メッセージループとBSTR マーシャリングを安定的に処理するため |
| DB ドライバ | psycopg2-binary | PostgreSQL 標準ドライバ。バイナリ版のため 32bit 環境でもビルド不要 |
| ORM / 実行 | SQLAlchemy（Core） | DDL 実行・パラメータバインド・トランザクションを明示的に制御 |
| 設定 | 環境変数 + python-dotenv | DB 接続情報を .env で管理 |
| JV-Data 参照 | docs/references | JVData_IF_Specifications.pdf, JVData_Struct.cs を正本とする |

---

## 5. ETL 設計

### 5.1 6フェーズ処理

ETL はデータ種別と依存関係に応じて **6 つのフェーズ**に分割し、順序どおりに実行する。

| 順序 | フェーズ | ストリーム | 対象レコード | 投入先テーブル |
|:---:|---------|-----------|-------------|--------------|
| 1 | **masters** | DIFF → DIFN | UM, KS, CH, BN, BR, RC | horses, jockeys, trainers, owners, breeders, race_records |
| 2 | **pedigree** | BLDN | HN | breeding_horses |
| 3 | **races** | RACE (+COMM/SLOP/WOOD) | RA, SE, CS, HC, WC, DM, TM, JG | races, race_entries, courses, training_records, dm/tm_mining_predictions |
| 4 | **stats** | SNAP → SNPN | CK | race_entry_stats |
| 5 | **odds** | RACE（再オープン） | O1〜O4, HR, H1, H6 | odds, odds_win_history, payouts, races.post_ticket_pools |
| 6 | **mining** | MING | DM, TM | dm_mining_predictions, tm_mining_predictions |

mining フェーズ完了後、自動的に **apply-views**（ビュー・MV 定義の作成/更新）→ **refresh-statistics**（統計 MV のデータ最新化）が順に実行される。

### 5.2 フェーズ依存関係

```text
masters ──→ races ──→ stats ──→ odds
  │                                │
  └──→ pedigree                    └──→ mining（独立）
```

- **masters → races**: マスタデータ（馬・騎手・調教師等）が先に存在しないと、races フェーズで FK 制約エラーが発生する。ゴーストレコード（スタブ）で暫定回避するが、マスタを先にロードすることで騎手名・調教師名の冗長フィールドが正しく同期される。
- **races → stats**: stats（出走別着度数）は `race_id` で races を参照するため、レース行が先に存在する必要がある。races テーブルに存在しない `race_id` の CK レコードは SQL レベルで除外される。
- **races → odds**: odds / payouts は `race_id` で races を参照するため、レース行が先に存在する必要がある。JV-Data のストリーム内で「RA が必ず O1 より先に来る」とは限らないため、フェーズを分割して順序を保証する。
- **pedigree**: masters と同じウォーターマークベースの増分取得だが、独立した BLDN ストリームを使用する。masters フェーズの後に実行する。
- **stats**: SNAP → SNPN の 2 段階取得方式で CK レコードを取得する。DIFF/DIFN と同じパターンである。CK データは 2004 年以降のデータのみ提供される。masters/pedigree と同様にウォーターマークベースの増分取得を行う。
- **mining**: MING ストリームを使用する独立フェーズ。`race_id` の存在を事前チェックし、存在しないレースのマイニング予想はスキップする。

### 5.3 ウォーターマークベースの増分取得

masters フェーズ、pedigree フェーズ、stats フェーズは、`etl_watermarks` テーブルで管理するウォーターマーク（最終取得タイムスタンプ）を使用して増分取得を行う。

- **初回取得**: `fromtime = "19860101000000"`（1986年1月1日、JRA-VAN データの最古日付）
- **増分取得**: 前回取得完了時の UTC タイムスタンプを `fromtime` として使用
- **ウォーターマーク更新**: フェーズ完了時に `set_etl_watermark()` で現在の UTC タイムスタンプを保存

```python
# ウォーターマーク取得・設定
fromtime = get_etl_watermark(engine, phase="masters")  # → "20250201123456" or None
set_etl_watermark(engine, phase="masters", watermark=now_utc_str)
```

### 5.4 セットアップモードと通常モード

| 項目 | セットアップモード (`--setup`) | 通常モード |
|------|------|------|
| JVOpen option | `4`（セットアップ） | `1`（通常） |
| 用途 | 初回データ投入・大量データ取得 | 日次増分更新 |
| masters/pedigree fromtime | `"19860101000000"` | ウォーターマーク値 |
| stats fromtime | `"20040101000000"`（CK は 2004 年以降のみ） | ウォーターマーク値 |
| races/odds | 指定日付範囲 | 指定日付範囲 |

### 5.5 トランザクション方針

バッファ単位でトランザクションを管理する。各バッファの閾値は `orchestration/constants.py` で定義する。

| バッファ | コミット戦略 | 特記事項 |
|---------|-------------|---------|
| RaceBuffer | 20レースごとにバッチコミット | スタブ作成→名前取得→UPSERT→冗長同期を一括処理 |
| MasterBuffer | 1,000件ごとにコミット | 種別ごとに独立バッファ。単一コネクション |
| OddsBuffer | 10バッチごとにコミット | 5,000件以上で `ThreadPoolExecutor` 並列フラッシュ。複数コネクション |
| StatsBuffer | 5,000件ごとにコミット | COPY → INSERT ON CONFLICT（WHERE EXISTS で FK 未存在行を除外）。単一コネクション |
| MiningBuffer | 200件でバッチ UPSERT | race_id の存在を事前チェック |
| BreedingBuffer | 1,000件ごとにコミット | 単一コネクション |

**DB レベルの要件**:

- **アトミック性の保証**: races と race_entries の更新が「全成功」か「全失敗」のいずれかになること
- **デッドロック回避**: 複数のレースを同時に更新する場合、race_id 順にソートしてから処理
- **ロールバック**: エラー発生時はロールバックして新規トランザクションを開始する

### 5.6 定数・設定値

`orchestration/constants.py` で定義される主要な制御パラメータ:

| 定数 | 値 | 説明 |
|------|-----|------|
| `MASTER_BATCH_COMMIT_SIZE` | 1,000 | マスタフェーズのコミット間隔（レコード数） |
| `MASTER_BATCH_UPSERT_SIZE` | 500 | マスタフェーズのバッチ UPSERT サイズ |
| `RACES_BATCH_COMMIT_SIZE` | 20 | レースフェーズのコミット間隔（レース数） |
| `ODDS_BATCH_SIZE` | 10,000 | オッズフェーズのバッチサイズ |
| `ODDS_COMMIT_EVERY_BATCHES` | 10 | オッズフェーズのコミット頻度（バッチ数） |
| `ODDS_PARALLEL_THRESHOLD` | 5,000 | オッズ並列フラッシュの閾値 |
| `ODDS_PARALLEL_MAX_WORKERS` | 1 | オッズ並列フラッシュの最大ワーカー数（デッドロック回避のため 1 に設定） |
| `ODDS_USE_COPY_STRATEGY` | True | COPY 戦略の有効化フラグ（COPY FROM STDIN → ステージングテーブル → INSERT ON CONFLICT 方式） |
| `MINING_BATCH_UPSERT_SIZE` | 200 | マイニングフェーズのバッチ UPSERT サイズ |
| `BREEDING_BATCH_COMMIT_SIZE` | 1,000 | 繁殖馬フェーズのコミット間隔 |
| `BREEDING_BATCH_UPSERT_SIZE` | 200 | 繁殖馬フェーズのバッチ UPSERT サイズ |
| `STATS_BATCH_COMMIT_SIZE` | 5,000 | 出走別着度数フェーズのコミット間隔 |
| `STATS_BATCH_UPSERT_SIZE` | 2,000 | 出走別着度数フェーズのバッチ UPSERT サイズ（COPY 戦略） |
| `JV_READ_BUFFER_SIZE` | 110,000 | JVRead バッファサイズ（H6 最大 102,890 バイト対応） |

### 5.7 リードループ

`run_read_loop()` が JV-Link ストリームからレコードを逐次読み取り、フェーズハンドラーに振り分ける。

- **リターンコード**: `> 0` はレコードデータ、`-1` はファイル境界、`0` は EOF
- **レコードスキップ**: フェーズに無関係なレコードは `JVSkip` API で高速スキップ
- **日付範囲フィルタ**: `_race_in_date_range()` で対象外の日付のレースをスキップ
- **メトリクス追跡**: JV-Link 読み取り時間・パース時間・DB 時間を個別に計測

### 5.8 フェーズハンドラー

レコード種別に応じたバッファ振り分けを行うハンドラー関数（すべて `bool` を返す）:

| ハンドラー | 対象レコード | 処理内容 |
|-----------|-------------|---------|
| `handle_master_record()` | BR, BN, KS, CH, UM, RC | MasterBuffer に追加 |
| `handle_race_record()` | RA, SE | RaceBuffer に追加（RA 受信時に前のバッチをフラッシュ） |
| `handle_odds_record()` | O1〜O6, HR, H1, H6 | OddsBuffer に追加 |
| `handle_mining_record()` | DM, TM | MiningBuffer に追加 |
| `handle_training_record()` | HC, WC | TrainingBuffer に追加 |
| `handle_courses_record()` | CS | CoursesBuffer に追加 |
| `handle_stats_record()` | CK | StatsBuffer に追加 |
| `handle_breeding_record()` | HN | BreedingBuffer に追加 |
| `handle_jg_record()` | JG | race_entries の `exception_cd` と `is_cancelled` を直接更新 |
| `handle_schedule_record()` | YS | races テーブルの開催スケジュール情報（重賞情報等）を更新 |
| `handle_speed_report_record()` | WH, WE, AV, JC, TC, CC | races / race_entries を直接更新（option=2 のみ） |

### 5.9 エラーハンドリング（Fail-Soft）

| ケース | 対応 |
|--------|------|
| 未知のレコード種別・不明フィールド | スキップし、`error_logs` に記録 |
| マスタ参照先不在 | ゴーストレコード（`is_stub=TRUE`）を作成し、処理を継続 |
| パース失敗 | 当該レコードをスキップし、`error_logs` に記録。全体は停止しない |
| JV-Link エラー | リトライ（3 回・指数バックオフ）。致命的な場合は例外を上げて終了 |
| DB 書き込み失敗 | ロールバックしてバッチを再開。エラーログ記録自体が失敗した場合はロガーにフォールバック |

### 5.10 パフォーマンス最適化

| 最適化 | 実装 |
|--------|------|
| バッチ UPSERT | `unnest()` 配列展開（races/race_entries）、`insertmanyvalues`（masters/odds） |
| 並列フラッシュ | OddsBuffer で `ThreadPoolExecutor` を使用し複数コネクションで並列書き込み |
| メモリキャッシュ | race_id 存在キャッシュ（スレッドセーフ）、コースレコードキャッシュ、騎手/調教師名キャッシュ |
| レコードスキップ | `JVSkip` API でフェーズに無関係なレコードを高速スキップ |
| コネクションプーリング | SQLAlchemy コネクションプール |

---

## 6. 進捗管理とレジューム

### 6.1 進捗ファイル

ETL の実行進捗は `logs/load_progress.json` に保存される。`ProgressManager` クラスがファイルの読み書きを管理する。

**進捗キーの形式**: `{phase}_{setup|normal}_{start_date}_{end_date}`

**保存される情報**:

| フィールド | 説明 |
|-----------|------|
| `last_file_index` | 最終処理ファイルのインデックス（ストリーム別） |
| `record_count_by_spec` | レコード種別ごとの処理件数 |
| `completed_at` | フェーズ完了タイムスタンプ |

### 6.2 レジューム機構

ETL が中断した場合、次回実行時に中断地点から再開できる。

1. **完了チェック**: `is_phase_completed()` で `completed_at` と `record_count_by_spec` の両方が存在するか確認
2. **ファイルレベルレジューム**: `get_resume_file_index(stream)` で中断ファイルインデックスを取得
3. **スキップ処理**: `skip_to_resume_point()` でレジュームポイントまで高速スキップ
4. **完了マーク**: `mark_completed()` でフェーズ完了を記録（中間フィールドをクリア）

### 6.3 ストリーム別レジューム

masters フェーズは DIFF → DIFN の 2 ストリームを順次処理するため、ストリーム別にファイルインデックスを管理する。

```python
# ストリーム別レジュームインデックスの取得
last_file_index_diff = progress.get_resume_file_index("DIFF")
last_file_index_difn = progress.get_resume_file_index("DIFN")
```

---

## 7. 派生カラム計算

`orchestration/derived_columns.py` で派生カラムを一括計算・更新する。DB 側のプロシージャは使用しない。load-data では自動実行されないため、`refresh-derived` コマンドで手動実行する。

### 7.1 計算対象カラム

| カラム | 計算ロジック | 前提条件 |
|--------|------------|---------|
| `interval_days` | 同一馬の前走からの日数（ウィンドウ関数で算出） | `post_final_position` が存在するか `exception_cd` が取消・除外系 |
| `post_pace_position_4c_ratio` | `(post_position_4c - 1) / (starter_count - 1)` | `post_position_4c` と `starter_count` が非 NULL |
| `post_speed_figure` | 距離別基準値 − `post_time_sec` + 距離補正 + 馬場補正 | `post_time` が非 NULL |

### 7.2 実行パターン

- **通常実行**: `force=False` の場合、NULL のカラムのみ計算（増分更新）
- **強制実行**: `force=True` の場合、全カラムを再計算
- **ディスパッチ**: `update_derived_column(engine, target)` で個別またはまとめて実行

```python
# 全派生カラムの更新
results = update_all_derived_columns(engine, force=False)
# → {"interval_days": 1234, "post_pace_position_4c_ratio": 567, "post_speed_figure": 890}
```

---

## 8. メトリクス

`MetricsCollector` クラスおよびユーティリティ関数で ETL パフォーマンスを計測・出力する。

- **`emit_phase_metrics()`**: フェーズ完了時に JSON メトリクスを出力
- **`log_bottleneck_summary()`**: JV-Link 読み取り vs パース+DB 時間のボトルネック分析
- **`log_processing_summary()`**: レコード種別→テーブルのマッピングで投入件数をログ
- **`format_elapsed()`**: 秒数を「N日 N時間 N分 N秒」形式にフォーマット

---

## 9. スキーマとの対応

- **正本**: `schemas/init.sql` と設計書（`docs/database/10〜13`）
- **race_id 形式**: YYYYMMDDJJRR（12 桁文字列、年+月日+場コード+レース番号）
- **シード**: `schemas/seeds/code_masters.sql`
- **マイグレーション**: 既存 DB には Alembic で ALTER TABLE 等を適用（`alembic/` 参照）

---

## 10. 関連ドキュメント

- プロダクト仕様: [01-product.md](01-product.md)
- データソース: [03-data-sources.md](03-data-sources.md)
- 品質・テスト: [04-quality-testing.md](04-quality-testing.md)
- ETL データルール・SQL パターン: [../../database/40-etl-overview.md](../../database/40-etl-overview.md)
- テーブル定義: [../../database/10-tables-master.md](../../database/10-tables-master.md)
- 運用コマンド: [../operations/02-commands.md](../operations/02-commands.md)
- 運用シナリオ: [../operations/03-scenarios.md](../operations/03-scenarios.md)
