# アプリケーション設計ドキュメント

競馬データ取得から PostgreSQL 保存までの一連の実施アプリケーション（`src/jvstable`）の設計書を格納する。`docs/database` のデータベース設計に基づき、PM・テックリーダー・QA・DevOps の各視点からゼロベースで定義したものである。

## 入り口

- **[00-index.md](00-index.md)** … 設計書の目次と前提。ここから各文書へ遷移する。

## ドキュメント一覧

| ファイル | 担当視点 | 内容 |
|----------|----------|------|
| [00-index.md](00-index.md) | - | 目次、前提とする設計、関連ドキュメント |
| [01-product-requirements.md](01-product-requirements.md) | プロダクトマネージャー | ビジョン、スコープ、機能要件、非機能要件、受け入れ条件、リリース方針 |
| [02-architecture.md](02-architecture.md) | テックリーダー | アーキテクチャ、モジュール構成、データフロー、技術選定、ETL設計 |
| [03-quality-testing.md](03-quality-testing.md) | QAエンジニア | テスト戦略、品質基準、検証項目、自動化方針 |
| [04-devops-operations.md](04-devops-operations.md) | DevOpsエンジニア | 環境、CI/CD、デプロイ、監視、バックアップ、運用手順 |
| [05-considerations.md](05-considerations.md) | 全員 | 検討事項・オープン論点・トレードオフ・決定待ち一覧 |
| [06-roadmap.md](06-roadmap.md) | - | 実装ロードマップ（Phase 1/2/3 のマイルストーン・タスク一覧） |
| [07-phase1-implementation-plan.md](07-phase1-implementation-plan.md) | - | Phase 1 実装計画（実行順序・ステップ別成果物・検証・スケジュール例） |
| [08-phase2-implementation-plan.md](08-phase2-implementation-plan.md) | - | Phase 2 実装計画（コース・オッズ・払戻・票数・調教・check-stubs・ログ標準化） |
| [operations-guide.md](operations-guide.md) | 運用 | 操作手順・コマンド一覧（連番外） |

## 関連

- データベース設計: [../database/overview.md](../database/overview.md)
- ETL戦略: [../database/etl-strategy.md](../database/etl-strategy.md)
- API・JV-Data 参照: `.cursor/rules/api-reference.mdc`
