# JVStable

JRA-VAN Data Lab. SDK（JV-Link）および Web スクレイピングで競馬データを取得し、PostgreSQL に保存する ETL ツール。出馬表中心設計のデータベースに過去数十年分の蓄積データとリアルタイムの速報データを格納し、分析・予測基盤として機能する。

## 前提条件

| 項目       | 要件                                                                         |
| ---------- | ---------------------------------------------------------------------------- |
| Python     | 3.13                                                                         |
| uv         | パッケージ管理・実行                                                         |
| PostgreSQL | 18（Docker 推奨）                                                            |
| JV-Link    | JV-Data 取得時のみ必要（Windows 専用・32bit COM）。C# ブリッジ経由で呼び出す |
| Docker     | PostgreSQL・スクレイピング・ML パイプライン実行時に使用                      |

## クイックスタート

```powershell
# 1. リポジトリをクローン
git clone <repo-url>; cd jvstable

# 2. 環境変数を設定
Copy-Item .env.example .env
# .env を編集（DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD 等）

# 3. PostgreSQL を起動（Docker の場合）
docker compose up -d db

# 4. 依存関係をインストール
uv sync

# 5. スキーマ初期化（code_masters シード含む）
uv run jvstable init-db

# 6. データ取得（JV-Link 環境で実行）
uv run jvstable load-data --start-date 2026-01-01 --end-date 2026-12-31

# 7. インデックス作成（大量ロード後に実行すると高速）
uv run jvstable apply-indexes
```

> **初回フルロード**: 10 年を超える期間は **10 年ずつ** の分割実行を推奨する。`--setup` フラグでセットアップデータとして一括取得する。詳細は [docs/operations/scenarios.md](docs/operations/scenarios.md) を参照。

## 主なコマンド

CLI は `uv run jvstable <command>` で実行する（`uv run python -m jvstable.cli <command>` も可）。

### データ取得・保存

| コマンド               | 説明                                                                                                                                                                                         |
| ---------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `init-db`              | スキーマ初期化 + code_masters シード投入。`--no-seed-code-masters` でシード省略、`--no-recreate-database` で DB 再作成を回避、`-y` で確認スキップ                                            |
| `load-data`            | JV-Link 経由で指定期間のデータ取得（Windows 専用）。`--phase` で段階指定（masters / pedigree / races / stats / odds / mining）、`--setup` で初回構築用、`--force` で完了済みフェーズを再実行 |
| `load-timeseries-odds` | 過去の時系列オッズ（0B41）を日付範囲で一括取得し odds_win_history に保存（Windows 専用）。`--with-anomaly` で異常検知も同時算出、`--force` で再取得、`--interval` で取得間隔指定             |
| `compute-anomaly`      | DB 上の odds_win_history から異常検知特徴量（8 特徴量）を再算出（JV-Link 不要）。`--race-id` で特定レース指定                                                                                |
| `realtime`             | 開催当日の速報データ取得（Windows 専用）。`--once` でポーリングせず 1 回実行、`--race-id` で特定レースを指定                                                                                 |
| `scrape`               | Web スクレイピング（Docker コンテナ内で実行推奨）。`--source` で対象指定（netkeiba / keibabook / nishida / all）、`--skip-vpn` / `--no-headless` でローカル開発用                            |

### ML パイプライン

| コマンド           | 説明                                                                                                                                                              |
| ------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `extract-comments` | `kb_stable_comment` からプレフィックスを正規表現で除去し `kb_stable_comment_extracted` に格納する                                                                 |
| `analyze-comments` | コメントテキストを LLM（OpenAI gpt-5-nano）で構造化し `race_comments_features` に格納する。`--batch` で Batch API（コスト 50% OFF）、`--dry-run` でプロンプト確認 |
| `embed-comments`   | コメントテキストを Ruri v3-70m でベクトル化し `race_comments_embeddings` に格納する（ローカル CPU 推論、API コスト不要）                                          |

### メンテナンス

| コマンド                      | 説明                                                                                                                             |
| ----------------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| `seed-code-masters`           | code_masters シードを投入（冪等）                                                                                                |
| `seed-courses`                | CSV から courses テーブルに手入力データ（直線距離・高低差等）を投入                                                              |
| `apply-views`                 | 分析用ビュー・マテリアライズドビューを作成・更新                                                                                 |
| `apply-indexes`               | 検索用インデックスを作成                                                                                                         |
| `refresh-pedigree [N]`        | pedigree_closure を再構築（N=3〜5 世代、既定 4）                                                                                 |
| `refresh-training-race-ids`   | 調教レコードのレース ID を推定更新                                                                                               |
| `refresh-statistics`          | 統計マテリアライズドビューを一括更新                                                                                             |
| `refresh-backtest-statistics` | バックテスト用 MV（mv_payout_normalized, mv_multi_race_trends, mv_backtest_feature_vector, mv_price_drift）を一括更新            |
| `refresh-derived`             | 派生カラム（interval_days, post_pace_position_4c_ratio, post_speed_figure）を更新。`--target` で個別指定、`--force` で全件再計算 |
| `link-postponed`              | 順延レースの postponed_to_date / original_date を一括設定                                                                        |

### 監査・診断

| コマンド          | 説明                                                                                              |
| ----------------- | ------------------------------------------------------------------------------------------------- |
| `check-stubs`     | 残留ゴースト（7 日以上 is_stub=TRUE）を検知                                                       |
| `check-integrity` | DB 整合性チェック（race_date 不一致・重複検知）。`--start-date` / `--end-date` で期間別サマリ出力 |

すべてのコマンドで `--log-file` オプションが使用可能である。ログは既定で `logs/` 配下に出力される。`LOG_LEVEL` 環境変数でログレベルを変更できる。

コマンドの詳細オプションは [docs/operations/commands.md](docs/operations/commands.md) を参照。

## 管理 UI

FastAPI + Jinja2 + HTMX で構築された Web 管理画面を提供する。

```powershell
uv run jvstable admin-ui   # 既定ポート: 8080（ADMIN_UI_PORT で変更可）
```

| 画面                       | 機能                                                                      |
| -------------------------- | ------------------------------------------------------------------------- |
| ダッシュボード (`/`)       | テーブル統計・ゴースト件数・ロード進捗・DB ヘルス                         |
| 出馬表 (`/entries`)        | 日付指定でレース一覧 → 出走馬一覧（取消馬は既定非表示、チェックで表示可） |
| データ運用 (`/operations`) | load-data・check-stubs・refresh-statistics 等の実行                       |
| エラーログ (`/error-logs`) | エラーログ一覧・解決                                                      |
| ログ (`/logs`)             | ログファイル閲覧・進捗 JSON                                               |

## スクレイピング

Playwright + BeautifulSoup で以下のサイトからデータを取得する。Docker コンテナ（NordVPN + Playwright）での実行を推奨する。

| サイト     | 取得データ                           | 格納先                                                             |
| ---------- | ------------------------------------ | ------------------------------------------------------------------ |
| netkeiba   | レース名・厩舎コメント               | `races.race_name_netkeiba`、`race_entries_extra.nk_stable_comment` |
| 競馬ブック | 厩舎の話（談話）・調教短評・攻め解説 | `race_entries_extra`                                               |
| 西田式     | スピード指数                         | `race_entries.post_speed_figure_nishida`                           |

チェックポイント機能（JSONL）により、中断時は自動的に再開位置から継続する。VPN ローテーションとレート制限で安定的に巡回する。

## ML パイプライン

スクレイピングで取得したコメントテキストを構造化・ベクトル化し、予測モデルの特徴量として活用する。`ml-pipeline` コンテナ（NAS 上 Docker）での実行を推奨する。

| パイプライン            | 入力                | 出力                   | 用途            |
| ----------------------- | ------------------- | ---------------------- | --------------- |
| 抽出（正規表現）        | `kb_stable_comment` | ノイズ除去済みテキスト | 前処理          |
| 構造化（LLM）           | コメントテキスト    | JSON（スコア・分類）   | LightGBM 特徴量 |
| ベクトル化（Embedding） | コメントテキスト    | 384 次元ベクトル       | 類似検索・RAG   |

```powershell
# 日次パイプライン（抽出 → 構造化 → ベクトル化）
uv run jvstable extract-comments
uv run jvstable analyze-comments
uv run jvstable embed-comments
```

前提条件: `.env` に `OPENAI_API_KEY` を設定し、`uv sync --group ml` で ML 依存をインストールすること。詳細は [docs/development/comment-analysis.md](docs/development/comment-analysis.md) を参照。

## Docker 構成

`docker-compose.yml` で以下のサービスを提供する。

| サービス      | 説明                                                                                                 |
| ------------- | ---------------------------------------------------------------------------------------------------- |
| `db`          | PostgreSQL 18（pg_partman, pg_cron, pg_stat_statements）。`./pgdata` にマウント                      |
| `backups`     | 定期バックアップ（既定: 週次、60 日保持）。`./pgdumps` に保存                                        |
| `pgadmin`     | pgAdmin 4（既定ポート: 5050）                                                                        |
| `ml-pipeline` | ML パイプライン用コンテナ（OpenAI API + Ruri v3-70m ローカル推論）。コメント構造化・ベクトル化を実行 |
| `scraper`     | スクレイピング用コンテナ（NordVPN + Playwright + Chromium）                                          |

```powershell
# DB のみ起動
docker compose up -d db

# 全サービス起動
docker compose up -d

# ML パイプライン実行（コメント構造化）
docker compose run --rm ml-pipeline analyze-comments

# ML パイプライン実行（ベクトル化）
docker compose run --rm ml-pipeline embed-comments

# スクレイピング実行
docker compose run --rm scraper

# スクレイパーのシェルに入る（デバッグ用）
docker compose run --rm scraper bash
```

開発用に追加設定が必要な場合は、`docker compose -f docker-compose.yml -f <任意の override ファイル> ...` で明示的に上書きする。

## 起動自動化

`installer/` に NSSM（Windows サービス）とタスクスケジューラを一括セットアップするスクリプトを用意している。

| スクリプト                | 機能                               |
| ------------------------- | ---------------------------------- |
| `installer/install.ps1`   | サービス・タスクの一括セットアップ |
| `installer/uninstall.ps1` | 一括削除                           |
| `installer/status.ps1`    | 状態確認                           |

### Windows タスク

| タスク                       | 方式               | スケジュール                            |
| ---------------------------- | ------------------ | --------------------------------------- |
| admin-ui                     | NSSM サービス      | OS 起動時（常駐）                       |
| JVStable-RealtimeOncePrevDay | タスクスケジューラ | 毎日 1:00（前日対象）                   |
| JVStable-RealtimeOnce        | タスクスケジューラ | 毎日 3:00, 19:30                        |
| JVStable-Morning             | タスクスケジューラ | 毎日 7:00                               |
| JVStable-Realtime            | タスクスケジューラ | 毎日 8:00（16:45 JST でポーリング終了） |
| JVStable-RealtimeOnceNextDay | タスクスケジューラ | 毎日 17:00, 20:00, 23:20（翌日対象）    |
| JVStable-Night               | タスクスケジューラ | 毎日 20:30                              |
| JVStable-Audit               | タスクスケジューラ | 毎日 21:30                              |

### NAS タスク（Synology DSM タスクスケジューラ）

| タスク           | スケジュール | コンテナ    |
| ---------------- | ------------ | ----------- |
| scraper（日次）  | 毎日 21:50   | scraper     |
| extract-comments | 毎日 22:20   | ml-pipeline |
| analyze-comments | 毎日 22:40   | ml-pipeline |
| embed-comments   | 毎日 23:00   | ml-pipeline |

詳細は [docs/operations/automation.md](docs/operations/automation.md) を参照。

## マイグレーション

既存 DB にスキーマ変更を適用する場合は Alembic を使用する。

```powershell
uv run alembic upgrade head    # 未適用リビジョンを適用
uv run alembic current         # 現在のリビジョンを確認
```

詳細は [docs/operations/migration.md](docs/operations/migration.md) を参照。

## プロジェクト構成

```
jvstable/
├── src/jvstable/
│   ├── cli/           # CLI コマンド
│   ├── core/          # ドメインモデル・共通型
│   ├── infra/         # DB 接続・JV-Link API ラッパー・ダンプリーダー
│   ├── loaders/       # データ永続化（UPSERT・バッチ処理）
│   ├── ml/            # ML パイプライン（LLM 構造化・Embedding）
│   ├── orchestration/ # フェーズ制御・進捗管理・派生カラム・監査
│   ├── parsers/       # JV-Data バイナリパーサー
│   ├── scraping/      # Web スクレイピング（Playwright + VPN）
│   ├── admin_ui/      # 管理画面（FastAPI + Jinja2 + HTMX）
│   ├── api.py         # リアルタイム API（FastAPI）
│   └── data_loader.py # load-data オーケストレーション
├── jvlink-bridge/     # JV-Link COM 呼び出し用 C# ブリッジ（32bit）
├── schemas/           # SQL（init.sql / indexes.sql / views.sql / seeds/）
├── alembic/           # マイグレーションリビジョン
├── installer/         # Windows 自動化スクリプト（NSSM・タスクスケジューラ）
├── references/        # JV-Data 仕様書（PDF・CSV・C# 構造体）
├── docs/              # 設計・運用ドキュメント
├── tests/             # ユニットテスト・結合テスト
├── docker/            # Docker 関連（entrypoint.sh）
├── Dockerfile.postgres    # PostgreSQL 拡張追加イメージ（pg_partman, pg_cron）
├── Dockerfile.ml-pipeline # ML パイプライン用イメージ
├── Dockerfile.scraper     # スクレイピング用イメージ
└── docker-compose.yml     # サービス定義
```

## ドキュメント

### 運用

| ドキュメント                                                       | 内容                                         |
| ------------------------------------------------------------------ | -------------------------------------------- |
| [docs/operations/setup.md](docs/operations/setup.md)               | 初回セットアップ                             |
| [docs/operations/commands.md](docs/operations/commands.md)         | コマンド一覧・詳細オプション                 |
| [docs/operations/scenarios.md](docs/operations/scenarios.md)       | 運用シナリオ（初回構築・日次更新・障害対応） |
| [docs/operations/automation.md](docs/operations/automation.md)     | 起動方式・自動化（NSSM・タスクスケジューラ） |
| [docs/operations/docker.md](docs/operations/docker.md)             | Docker・PostgreSQL 構築                      |
| [docs/operations/backup.md](docs/operations/backup.md)             | バックアップ・リカバリ                       |
| [docs/operations/migration.md](docs/operations/migration.md)       | Alembic マイグレーション                     |
| [docs/operations/realtime.md](docs/operations/realtime.md)         | リアルタイムコマンド設計                     |
| [docs/operations/data-quality.md](docs/operations/data-quality.md) | データ品質監査                               |

### 設計

| ドキュメント                     | 内容                                                 |
| -------------------------------- | ---------------------------------------------------- |
| [docs/overview/](docs/overview/) | プロダクト概要・アーキテクチャ・データソース         |
| [docs/database/](docs/database/) | データベース設計・テーブル定義・インデックス・ビュー |
| [docs/etl/](docs/etl/)           | ETL パイプライン・JV-Link ブリッジ                   |
| [docs/scraping/](docs/scraping/) | スクレイピング設計・運用                             |
| [docs/admin-ui/](docs/admin-ui/) | 管理 UI 設計                                         |

### 開発

| ドキュメント                                                                 | 内容                                   |
| ---------------------------------------------------------------------------- | -------------------------------------- |
| [docs/development/comment-analysis.md](docs/development/comment-analysis.md) | コメント構造化・ベクトル化パイプライン |
| [docs/development/ml-features.md](docs/development/ml-features.md)           | ML 特徴量設計                          |
| [docs/development/testing.md](docs/development/testing.md)                   | テスト方針・実行方法                   |
| [docs/reference/](docs/reference/)                                           | コード表・用語集                       |
| [TROUBLESHOOTING.md](TROUBLESHOOTING.md)                                     | トラブルシューティング                 |

## ライセンス

[MIT License](LICENSE)
