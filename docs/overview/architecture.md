# アーキテクチャ・技術設計

競馬データ取得〜PostgreSQL 保存アプリケーションのアーキテクチャ、モジュール構成、データフロー、技術選定を定義する。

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
│  ダンプファイル取得と read_loop 起動（ストリームの open/close は C# 側で完結）      │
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

### 2.1 パッケージ構成（src/jvstable/）

| モジュール       | 責務                                                                                                                                                                                                                                                                                                                                                                                                              |
| ---------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `cli/`           | コマンド解析パッケージ。サブモジュール: `init_db`, `load_data`, `realtime`, `scrape`, `seed`, `audit`, `check_stubs`, `_common`（共通設定）。`load-data` / `realtime` は Windows 専用（JV-Link COM 依存）。サブコマンド一覧は [コマンドリファレンス](../operations/commands.md) 参照                                                                                                                              |
| `core/`          | `retry`（リトライ付き実行）、`models`（データモデル `ReadAndSaveOptions`）、`types`（型定義 `PhaseLiteral`, `MastersFormatLiteral`）                                                                                                                                                                                                                                                                              |
| `infra/`         | 基盤モジュールパッケージ。`jra_api`（C# ブリッジ経由の JV-Link ラッパー `JRAVanAPI`）、`database`（接続・エンジン作成・スキーマ初期化・watermark 管理）、`dump_manager`（ダンプファイル管理・リトライ付きダンプ実行）、`dump_reader`（JSONL ダンプファイル読み取り `DumpFileIterator`, `PipelinedDumpReader`）、`bridge_process`（C# ブリッジプロセス管理）、`error_logging`（error_logs テーブルへのエラー記録） |
| `data_loader`    | 期間・競馬場・phase に基づく取得オーケストレーション、fromtime/watermark 計算、レース存在キャッシュ                                                                                                                                                                                                                                                                                                               |
| `parsers/`       | JV-Data パーサパッケージ。`parse_record` ディスパッチャを提供。サブモジュール: `races`, `masters`, `training`, `courses`, `odds`, `mining`, `breeding`, `schedule`, `speed_report`, `stats`, `_common`                                                                                                                                                                                                            |
| `loaders/`       | データ永続化パッケージ。サブモジュール: `masters/`（馬・騎手・調教師・馬主・生産者・スタブ）、`races/`（レース・出走馬・冗長フィールド同期）、`odds`、`mining`、`courses`、`stats`、`training`、`breeding`、`schedule`、`speed_report`、`_common`                                                                                                                                                                 |
| `orchestration/` | ETL オーケストレーション層。詳細は §2.2 参照                                                                                                                                                                                                                                                                                                                                                                      |
| `ml/`            | コメント構造化・ベクトル化パイプライン。`analyzer`（LLM 構造化 → race_comments_features）、`embedder`（ベクトル化 → race_comments_embeddings）、`extractor`（プレフィックス除去）、`prompts`（プロンプト定義・対象カラム）                                                                                                                                                                                        |
| `scraping/`      | Web スクレイピングモジュール。Playwright + BeautifulSoup。`sites/`（netkeiba, keibabook, nishida）、`browser`、`profiles`、`vpn`、`checkpoint`                                                                                                                                                                                                                                                                    |
| `admin_ui/`      | 管理 UI。FastAPI + HTMX + Alpine.js。`routes/`、`services/`、`templates/`                                                                                                                                                                                                                                                                                                                                         |
| `api`            | FastAPI ベースのリアルタイムデータ取得 API。`/health`, `/realtime/race`, `/realtime/kaisai`, `/realtime/dataspecs`                                                                                                                                                                                                                                                                                                |
| `exceptions`     | カスタム例外（`DatabaseConnectionError`）                                                                                                                                                                                                                                                                                                                                                                         |

### 2.2 Orchestration（オーケストレーション層）

DataLoader から抽出された責務別モジュール群。

| モジュール        | 責務                                                                                           |
| ----------------- | ---------------------------------------------------------------------------------------------- |
| `phase_loaders/`  | フェーズ別ストリーム管理。`_config`、`masters`、`pedigree`、`races`、`stats`、`odds`、`mining` |
| `read_loop`       | JV-Link ストリームの読み取りループ。リターンコード処理、レコードスキップ、レジューム           |
| `record_router`   | レコード種別のルーティング・スキップ判定。`should_skip_raw()`、`route_record()`                |
| `phases/`         | `PhaseContext`（バッファ・統計管理）と `handle_*_record`（レコード種別ごとの処理）             |
| `buffers/`        | バッファ管理パッケージ（§2.3 参照）                                                            |
| `progress`        | レジューム用進捗管理（`logs/load_progress.json`）                                              |
| `metrics`         | メトリクス収集・出力（処理件数、経過時間、ボトルネック分析）                                   |
| `audit`           | ロード結果の照合・監査                                                                         |
| `check_stubs`     | 残留ゴースト検知                                                                               |
| `derived_columns` | 派生カラムの一括計算・更新（`interval_days`, `post_speed_figure` 等）                          |
| `constants`       | 定数定義（バッチサイズ、コミット間隔等）                                                       |

### 2.3 バッファクラス一覧

`orchestration/buffers/` で提供するバッファクラス。ReadLoop でパース結果を蓄積し、閾値またはストリーム終了時に Loaders へフラッシュする。

| クラス         | 用途                                  | フラッシュ条件                                        |
| -------------- | ------------------------------------- | ----------------------------------------------------- |
| RaceBuffer     | レース・出走馬（RA/SE）               | 20 レースごとにバッチコミット                         |
| MasterBuffer   | マスタ（BR/BN/KS/CH/UM/RC）           | 種別ごと 1,000 件で UPSERT、3,000 件でコミット        |
| OddsBuffer     | オッズ・払戻・票数（O1〜O4/HR/H1/H6） | 10,000 件ごとにバッチ UPSERT、10 バッチごとにコミット |
| MiningBuffer   | マイニング予想（DM/TM）               | 2,000 件でバッチ UPSERT、5,000 件でコミット           |
| StatsBuffer    | 出走別着度数（CK）                    | 10,000 件で COPY UPSERT、50,000 件でコミット          |
| BreedingBuffer | 繁殖馬（HN）                          | 1,000 件で UPSERT、5,000 件でコミット                 |
| TrainingBuffer | 調教記録（HC/WC）                     | バッチ処理                                            |
| CoursesBuffer  | コース情報（CS）                      | バッチ処理                                            |

---

## 3. C# ブリッジ

JV-Link COM API の呼び出しは C# ブリッジプロセス（`jvlink-bridge.exe`）を経由して行う。Python 側（`infra/jra_api.py`）は JSON Lines プロトコルで通信する。

C# ブリッジの詳細（動作モード、JSONL フォーマット、技術的制約、ビルド方法）は [etl/jvlink-bridge.md](../etl/jvlink-bridge.md) を参照すること。

---

## 4. 技術選定

| 項目             | 選定                         | 理由                                                                                |
| ---------------- | ---------------------------- | ----------------------------------------------------------------------------------- |
| 言語             | Python 3.13（64bit）         | JV-Link COM は C# ブリッジ（32bit）が処理するため、Python は 64bit で動作する       |
| パッケージ管理   | uv                           | 高速な依存解決とロックファイル管理                                                  |
| C# ブリッジ      | .NET 10 / WinForms / win-x86 | JV-Link COM の STA メッセージループと BSTR マーシャリングを安定的に処理するため     |
| DB               | PostgreSQL 18（Docker）      | `docker-compose.yml` で管理。pg_partman, pg_cron, pg_stat_statements 等の拡張を使用 |
| DB ドライバ      | psycopg2-binary              | PostgreSQL 標準ドライバ                                                             |
| ORM / 実行       | SQLAlchemy 2.0+（Core）      | DDL 実行・パラメータバインド・トランザクションを明示的に制御。ORM モデルは不使用    |
| マイグレーション | Alembic                      | 既存 DB のスキーマ変更管理                                                          |
| API              | FastAPI + Uvicorn            | リアルタイムデータ取得 API                                                          |
| 管理 UI          | FastAPI + HTMX + Alpine.js   | 管理画面                                                                            |
| スクレイピング   | Playwright + BeautifulSoup   | ヘッドレスブラウザ + HTML パース                                                    |
| テスト           | pytest                       | ユニットテスト・結合テスト                                                          |
| Lint / Format    | ruff                         | 高速な静的解析・自動整形                                                            |
| 型検査           | ty                           | Python 型チェッカー                                                                 |
| 設定             | 環境変数 + python-dotenv     | DB 接続情報を .env で管理                                                           |

---

## 5. ETL 設計

ETL パイプラインの詳細は [etl/](../etl/README.md) を参照すること。ここでは概要のみ示す。

### 5.1 6フェーズ処理

| 順序 | フェーズ     | ストリーム       | 対象レコード               | 投入先テーブル                                              |
| :--: | ------------ | ---------------- | -------------------------- | ----------------------------------------------------------- |
|  1   | **masters**  | DIFF → DIFN      | UM, KS, CH, BN, BR, RC     | horses, jockeys, trainers, owners, breeders, course_records |
|  2   | **pedigree** | BLOD → BLDN      | HN                         | breeding_horses                                             |
|  3   | **races**    | RACE             | RA, SE, CS, DM, TM, JG, YS | races, race_entries, courses, dm/tm_mining_predictions      |
|  4   | **stats**    | SNAP → SNPN      | CK                         | race_entry_stats                                            |
|  5   | **odds**     | RACE（option=2） | O1〜O4, HR, H1, H6         | odds, odds_win_history, payouts, races.post_ticket_pools    |
|  6   | **mining**   | MING             | DM, TM                     | dm_mining_predictions, tm_mining_predictions                |

mining フェーズ完了後、自動的に **refresh-statistics** → **refresh-backtest-statistics** → **refresh-derived** が順に実行される（`--setup` 時は **apply-indexes** → **apply-views** も先に実行される）。

### 5.2 フェーズ依存関係

```text
masters ──→ races ──→ stats ──→ odds
  │                                │
  └──→ pedigree                    └──→ mining（独立）
```

- **masters → races**: マスタが先に存在しないと騎手名・調教師名の冗長フィールドが正しく同期されない
- **races → stats / odds / mining**: これらは `race_id` で races を参照するため、レース行が先に存在する必要がある

### 5.3 エラーハンドリング（Fail-Soft）

| ケース             | 対応                                                 |
| ------------------ | ---------------------------------------------------- |
| 未知のレコード種別 | スキップし `error_logs` に記録                       |
| マスタ参照先不在   | ゴーストレコード（`is_stub=TRUE`）を作成し処理を継続 |
| パース失敗         | 当該レコードをスキップし `error_logs` に記録         |
| JV-Link エラー     | リトライ（3 回・指数バックオフ）                     |
| DB 書き込み失敗    | ロールバックしてバッチを再開                         |

---

## 6. 進捗管理とレジューム

ETL の実行進捗は `logs/load_progress.json` に保存される。

- **進捗キー**: `{phase}_{setup|normal}_{start_date}_{end_date}`
- **レジューム**: 中断時は次回実行で中断地点から再開する
- **ストリーム別レジューム**: masters（DIFF → DIFN）等の2段階ストリームはストリーム別にファイルインデックスを管理する

---

## 7. 派生カラム計算

`orchestration/derived_columns.py` で派生カラムを一括計算・更新する。`load-data` の mining フェーズ完了後に自動実行される（未計算分のみ）。`refresh-derived` コマンドで個別に実行することも可能である。

| カラム                        | 計算ロジック                                         |
| ----------------------------- | ---------------------------------------------------- |
| `interval_days`               | 同一馬の前走からの日数                               |
| `post_pace_position_4c_ratio` | `(post_position_4c - 1) / (starter_count - 1)`       |
| `post_speed_figure`           | 距離別基準値 − `post_time_sec` + 距離補正 + 馬場補正 |

---

## 8. インフラ構成

### 8.1 Docker Compose

`docker-compose.yml` で以下のサービスを管理する。

| サービス      | イメージ                                   | 用途                                                          |
| ------------- | ------------------------------------------ | ------------------------------------------------------------- |
| `db`          | `jvstable-postgres:18.2`（カスタムビルド） | PostgreSQL 18。pg_partman, pg_cron, pg_stat_statements を含む |
| `backups`     | `prodrigestivill/postgres-backup-local:18` | 週次バックアップ（60 日保持）                                 |
| `pgadmin`     | `dpage/pgadmin4`                           | DB 管理 UI                                                    |
| `ml-pipeline` | カスタムビルド（`Dockerfile.ml-pipeline`） | ML パイプライン（コメント抽出・構造化・ベクトル化）           |
| `scraper`     | カスタムビルド（`Dockerfile.scraper`）     | スクレイピング実行環境（NordVPN 対応）                        |

### 8.2 ディレクトリ構成

```text
jvstable/
├── src/jvstable/          # Python ソースコード
│   ├── cli/               # CLI コマンド
│   ├── core/              # 共通ユーティリティ
│   ├── infra/             # 基盤（DB接続、JV-Link API、エラーログ）
│   ├── parsers/           # JV-Data パーサー
│   ├── loaders/           # DB ローダー（UPSERT）
│   │   ├── masters/       # マスタデータ
│   │   └── races/         # レース・出走馬
│   ├── orchestration/     # ETL オーケストレーション
│   │   ├── phase_loaders/ # フェーズ別ローダー
│   │   ├── phases/        # レコードハンドラー
│   │   └── buffers/       # バッファクラス
│   ├── ml/                # コメント構造化・ベクトル化
│   ├── scraping/          # Web スクレイピング
│   │   └── sites/         # サイト別実装
│   ├── admin_ui/          # 管理 UI
│   │   ├── routes/        # ルート定義
│   │   ├── services/      # サービス層
│   │   └── templates/     # Jinja2 テンプレート
│   ├── api.py             # リアルタイム API
│   ├── data_loader.py     # DataLoader（メインオーケストレーター）
│   └── exceptions.py      # カスタム例外
├── jvlink-bridge/         # C# ブリッジ（32bit WinForms）
├── schemas/               # SQL スキーマ定義（正本）
│   ├── init.sql           # テーブル・トリガー・関数
│   ├── indexes.sql        # インデックス
│   ├── views.sql          # ビュー・MV
│   └── seeds/             # シードデータ
├── references/            # JV-Data 仕様書
├── docs/                  # ドキュメント
├── tests/                 # テスト
│   ├── unit/
│   └── integration/
├── alembic/               # マイグレーション
├── docker-compose.yml     # Docker 構成
└── pyproject.toml         # プロジェクト定義
```

---

## 関連ドキュメント

- [プロダクト仕様](product.md)
- [データソース](data-sources.md)
- [ETL 概要](../etl/README.md): パイプライン詳細・SQL パターン・バッチサイズ
- [C# ブリッジ](../etl/jvlink-bridge.md): 動作モード・JSONL フォーマット・ビルド
- [レコード種別](../etl/records.md): レコード種別ごとの処理詳細
- [データベース設計](../database/README.md)
- [コマンドリファレンス](../operations/commands.md)
