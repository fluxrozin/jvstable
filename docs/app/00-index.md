# 競馬データ取得〜PostgreSQL保存アプリケーション 設計書 目次

本設計書は、`docs/database` のデータベース設計に基づき、競馬データの取得から PostgreSQL 保存までの一連の実施アプリケーションを、プロダクトマネージャー・テックリーダー・QAエンジニア・DevOpsエンジニアの各視点から定義したものである。

---

## 設計書一覧

| 文書 | 担当視点 | 内容 |
|------|----------|------|
| [01-product-requirements.md](01-product-requirements.md) | プロダクトマネージャー | ビジョン、スコープ、機能要件、非機能要件、受け入れ条件、リリース方針、検討事項 |
| [02-architecture.md](02-architecture.md) | テックリーダー | アーキテクチャ、モジュール構成、データフロー、技術選定、ETL設計 |
| [03-quality-testing.md](03-quality-testing.md) | QAエンジニア | テスト戦略、品質基準、検証項目、自動化方針、リグレッション |
| [04-devops-operations.md](04-devops-operations.md) | DevOpsエンジニア | 環境、CI/CD、デプロイ、監視、バックアップ、運用手順 |
| [05-considerations.md](05-considerations.md) | 全員 | 検討事項・オープン論点・トレードオフ・決定待ち一覧 |
| [06-roadmap.md](06-roadmap.md) | - | 実装ロードマップ（Phase 1/2/3 のマイルストーン・タスク一覧） |
| [operations-guide.md](operations-guide.md) | 運用 | PostgreSQL 初期化・一通りの操作手順・コマンド一覧（連番外） |

---

## 前提とする設計

- **データベース設計**: [docs/database/00-index.md](../database/00-index.md) および [01-design-principles.md](../database/01-design-principles.md) を正本とする。出馬表（`race_entries`）中心、事前・事後情報の分離、ゴーストレコードパターン、冗長化によるパフォーマンス最適化を採用する。
- **ETL方針**: [docs/database/40-etl-overview.md](../database/40-etl-overview.md) に従い、JV-Data を正本、外部データを副本とする。レース単位のトランザクション、冗長フィールドの同期、Fail-Soft を原則とする。
- **実装パッケージ**: `src/jvstable` 配下の Python パッケージを拡張・改修し、上記設計を満たすアプリケーションを実装する。

---

## 関連ドキュメント

- データベース設計: [docs/database/00-index.md](../database/00-index.md)
- 設計原則・キー設計: [docs/database/01-design-principles.md](../database/01-design-principles.md)
- ETL概要: [docs/database/40-etl-overview.md](../database/40-etl-overview.md)
- 容量・運用: [docs/database/60-capacity-operations.md](../database/60-capacity-operations.md)
- API・JV-Data参照: `.cursor/rules/api-reference.mdc`（`docs/database/materials`）
