# JVStable

JRA-VAN Data Lab. SDK（JV-Link）および Web スクレイピングで競馬データを取得し、PostgreSQL に保存するツール。出馬表中心設計のデータベースに過去数十年分の蓄積データとリアルタイムの速報データを格納し、分析・予測基盤として機能する。

## 前提条件

| 項目 | 要件 |
|------|------|
| Python | 3.10〜3.12（JV-Link でデータ取得する場合は **32bit Python** 必須） |
| uv | パッケージ管理・実行 |
| PostgreSQL | 18 推奨（Docker または直接インストール） |
| JV-Link | JV-Data 取得時のみ必要（Windows 専用・32bit COM） |
| Docker | スクレイピング実行時に必要（NordVPN + Playwright） |

## クイックスタート

```bash
# 1. リポジトリをクローン
git clone <repo-url> && cd jvstable

# 2. 環境変数を設定
cp .env.example .env
# .env を編集（DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD 等）

# 3. PostgreSQL を起動（Docker の場合）
docker compose up -d db

# 4. 依存関係をインストール
uv sync

# 5. スキーマ初期化（code_masters シード含む）
uv run jvstable init-db

# 6. データ取得（JV-Link 環境で実行）
uv run jvstable load-data --start-date 2025-01-01 --end-date 2025-12-31

# 7. インデックス作成（大量ロード後に実行すると高速）
uv run jvstable apply-indexes
```

> **初回フルロード（5 年分以上）**: 5 年を超える期間は **5 年 x N 回** の分割実行を推奨する。`--setup` フラグでセットアップデータとして一括取得する。所要時間の目安は [docs/database/60-capacity-operations.md](docs/database/60-capacity-operations.md) を参照。

## 主なコマンド

CLI は `uv run jvstable <command>` で実行する（`uv run python -m jvstable.cli <command>` も可）。

### データ取得・保存

| コマンド | 説明 |
|----------|------|
| `init-db` | スキーマ初期化 + code_masters シード投入。`--no-seed-code-masters` でシード省略、`--no-recreate-database` で DB 再作成を回避 |
| `load-data` | JV-Link 経由で指定期間のデータ取得。`--phase` で段階指定（masters / races / odds / mining / pedigree）、`--setup` で初回構築用 |
| `realtime` | 開催当日の速報データ取得（オッズ・馬体重等）。`--once` でポーリングせず 1 回実行 |
| `scrape` | Web サイトからスクレイピング（Docker コンテナ内で実行推奨）。`--source` で対象指定（netkeiba / keibabook / all） |

### メンテナンス

| コマンド | 説明 |
|----------|------|
| `seed-code-masters` | code_masters シードを投入（冪等） |
| `apply-views` | 分析用ビュー・マテリアライズドビューを作成・更新 |
| `apply-indexes` | 検索用インデックスを作成 |
| `refresh-pedigree [N]` | pedigree_closure を再構築（N=3〜5 世代、既定 4） |
| `refresh-training-race-ids` | 調教レコードのレース ID を推定更新 |
| `refresh-statistics` | 統計マテリアライズドビューを一括更新 |
| `refresh-derived` | 派生カラム（interval_days, post_speed_figure 等）を更新。`--force` で全件再計算 |

### 監査・診断

| コマンド | 説明 |
|----------|------|
| `check-stubs` | 残留ゴースト（7 日以上 is_stub=TRUE）を検知 |
| `check-integrity` | DB 整合性チェック（race_date 不一致・重複検知） |

すべてのコマンドで `--log-file` オプションが使用可能である。ログは既定で `logs/jvstable.log` に出力される。`LOG_LEVEL` 環境変数でログレベルを変更できる。

## Docker 構成

`docker-compose.yml` で以下のサービスを提供する。

| サービス | 説明 |
|----------|------|
| `db` | PostgreSQL 18（データは `./pgdata` にマウント） |
| `backups` | 定期バックアップ（既定: 週次、60 日保持） |
| `pgadmin` | pgAdmin 4（既定ポート: 5050） |
| `scraper` | スクレイピング用コンテナ（NordVPN + Playwright + Chromium） |

```bash
# DB のみ起動
docker compose up -d db

# 全サービス起動
docker compose up -d

# スクレイピング実行
docker compose run --rm scraper

# スクレイパーのシェルに入る（デバッグ用）
docker compose run --rm scraper bash
```

開発用の設定は `docker-compose.override.yml` で自動マージされる（ソースコードのマウント、VPN スキップ等）。

## マイグレーション

既存 DB にスキーマ変更を適用する場合は Alembic を使用する。

```bash
uv run alembic upgrade head    # 未適用リビジョンを適用
uv run alembic current         # 現在のリビジョンを確認
```

詳細は [docs/app/operations/04-migration.md](docs/app/operations/04-migration.md) を参照。

## プロジェクト構成

```
jvstable/
├── src/jvstable/
│   ├── cli/           # CLI コマンド
│   ├── core/          # ドメインモデル・共通型
│   ├── infra/         # DB 接続・JV-Link API ラッパー
│   ├── loaders/       # データ永続化（UPSERT・バッチ処理）
│   ├── orchestration/ # フェーズ制御・進捗管理・派生カラム
│   ├── parsers/       # JV-Data バイナリパーサー
│   ├── scraping/      # Web スクレイピング（Playwright）
│   └── admin_ui/      # 管理画面（Flask）
├── schemas/           # SQL（init.sql / indexes.sql / views.sql / seeds/）
├── alembic/           # マイグレーションリビジョン
├── docs/              # 設計・運用ドキュメント
├── tests/             # ユニットテスト・結合テスト
├── docker/            # Docker 関連（entrypoint.sh）
├── Dockerfile.scraper # スクレイピング用イメージ
├── Dockerfile.postgres # PostgreSQL 拡張追加イメージ
└── docker-compose.yml # サービス定義
```

## ドキュメント

| ドキュメント | 内容 |
|------------|------|
| [docs/app/operations/01-setup.md](docs/app/operations/01-setup.md) | 初回セットアップ |
| [docs/app/operations/02-commands.md](docs/app/operations/02-commands.md) | コマンド一覧・詳細オプション |
| [docs/app/operations/03-scenarios.md](docs/app/operations/03-scenarios.md) | 運用シナリオ |
| [docs/app/operations/07-startup-automation.md](docs/app/operations/07-startup-automation.md) | 起動方式・自動化 |
| [docs/app/spec/](docs/app/spec/) | プロダクト仕様・アーキテクチャ |
| [docs/database/](docs/database/) | データベース設計・テーブル定義 |
| [docs/app/operations/09-postgresql-server.md](docs/app/operations/09-postgresql-server.md) | PostgreSQL の構築 |
| [docs/app/extension/scraping/](docs/app/extension/scraping/) | スクレイピング設計 |
| [TROUBLESHOOTING.md](TROUBLESHOOTING.md) | トラブルシューティング |

## ライセンス

[MIT License](LICENSE)
