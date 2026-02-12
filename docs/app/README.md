# アプリケーション設計ドキュメント

競馬データ取得から PostgreSQL 保存までの一連のアプリケーション（`src/jvstable`）の設計書を格納する。`docs/database` のデータベース設計に基づき、仕様・運用・拡張の 3 つの観点から整理している。

---

## ドキュメント構成

### spec/（仕様）

現在実装されている機能の仕様を定義する。

| ファイル | 内容 |
|----------|------|
| [spec/01-product.md](spec/01-product.md) | ビジョン・スコープ・機能一覧・非機能要件・受け入れ条件 |
| [spec/02-architecture.md](spec/02-architecture.md) | レイヤー・モジュール・ETL 設計（6フェーズ処理・オーケストレーション・進捗管理・派生カラム） |
| [spec/03-data-sources.md](spec/03-data-sources.md) | データソース（JV-Link 正本・option/phase・増分・スクレイピング） |
| [spec/04-quality-testing.md](spec/04-quality-testing.md) | 品質目標・テスト戦略・検証項目・ミニマムデータセット |
| [spec/10-realtime-command.md](spec/10-realtime-command.md) | リアルタイム速報データ取得コマンドの設計 |

### operations/（運用）

セットアップから日常運用までの手順を定義する。

| ファイル | 内容 |
|----------|------|
| [operations/01-setup.md](operations/01-setup.md) | 初回セットアップ（環境・依存・.env） |
| [operations/02-commands.md](operations/02-commands.md) | コマンド一覧（init-db, load-data, realtime, scrape, check-stubs, apply-views/indexes, refresh-* 等） |
| [operations/03-scenarios.md](operations/03-scenarios.md) | 運用シナリオ（初回構築・日次更新・障害時） |
| [operations/04-migration.md](operations/04-migration.md) | マイグレーション（Alembic・init.sql との役割分担） |
| [operations/05-backup-recovery.md](operations/05-backup-recovery.md) | バックアップ・リカバリ |
| [operations/06-devops.md](operations/06-devops.md) | CI/CD・監視・ログ・セキュリティ |
| [operations/07-startup-automation.md](operations/07-startup-automation.md) | 起動方式・自動化（Windowsサービス + タスクスケジューラ） |
| [operations/08-data-quality-audit.md](operations/08-data-quality-audit.md) | データ品質監査 |
| [operations/09-postgresql-server.md](operations/09-postgresql-server.md) | PostgreSQL サーバー構築（docker-compose / NAS） |

### extension/（拡張機能）

JV-Data ETL を補完する拡張機能の設計・実装を定義する。

| パス | 内容 |
|------|------|
| [extension/README.md](extension/README.md) | 拡張機能の概要 |
| [extension/01-scraping-overview.md](extension/01-scraping-overview.md) | スクレイピング概要・スコープ |
| [extension/02-scraping-architecture.md](extension/02-scraping-architecture.md) | スクレイピングアーキテクチャ |
| [extension/03-scraping-operations.md](extension/03-scraping-operations.md) | スクレイピング運用手順 |
| [extension/04-nordvpn-docker.md](extension/04-nordvpn-docker.md) | NordVPN Docker 統合ガイド |
| [extension/05-admin-ui.md](extension/05-admin-ui.md) | 管理 UI（FastAPI + HTMX + Alpine.js） |

### その他

| ファイル | 内容 |
|----------|------|
| [acceptance-checklist.md](acceptance-checklist.md) | 受け入れ条件チェックリスト |
| [decisions.md](decisions.md) | 重要決定の要約 |

---

## 読み方

### 初めて読む場合

1. [spec/01-product.md](spec/01-product.md) で全体像を把握
2. [operations/01-setup.md](operations/01-setup.md) でセットアップ手順を確認

### 実装する場合

1. [spec/02-architecture.md](spec/02-architecture.md) でモジュール構成を確認
2. [spec/03-data-sources.md](spec/03-data-sources.md) で JV-Link の仕様を確認

### 運用する場合

1. [operations/02-commands.md](operations/02-commands.md) でコマンドを確認
2. [operations/03-scenarios.md](operations/03-scenarios.md) で運用シナリオを確認
3. 自動化・常駐運用は [operations/07-startup-automation.md](operations/07-startup-automation.md) を参照

### 拡張を検討する場合

1. [extension/README.md](extension/README.md) で拡張候補を確認
2. 詳細設計を追加

---

## 関連ドキュメント

- データベース設計: [../database/00-index.md](../database/00-index.md)
- PostgreSQL 構築: [operations/09-postgresql-server.md](operations/09-postgresql-server.md)
- プロジェクト README: [../../README.md](../../README.md)
- トラブルシューティング: [../../TROUBLESHOOTING.md](../../TROUBLESHOOTING.md)
