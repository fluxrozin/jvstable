# 運用ドキュメント

JVStable の導入・運用に必要な手順とリファレンスを集約したディレクトリである。

---

## ドキュメント一覧

| ファイル                           | 内容                                                                     |
| ---------------------------------- | ------------------------------------------------------------------------ |
| [setup.md](setup.md)               | 初回セットアップ（前提条件・依存・.env・Docker・init-db・C# ブリッジ）   |
| [commands.md](commands.md)         | CLI コマンドリファレンス（全 16 コマンド・オプション・実行例）           |
| [scenarios.md](scenarios.md)       | 運用シナリオ（初回構築・日次更新・障害対応）                             |
| [automation.md](automation.md)     | Windows 自動化（NSSM サービス・タスクスケジューラ・installer）           |
| [docker.md](docker.md)             | Docker 構成（db・backups・pgadmin・scraper）                             |
| [migration.md](migration.md)       | Alembic マイグレーション運用                                             |
| [backup.md](backup.md)             | バックアップ・リカバリ                                                   |
| [data-quality.md](data-quality.md) | データ品質チェック・監視（check-integrity・check-stubs・ログ・監視項目） |
| [realtime.md](realtime.md)         | リアルタイム速報データ取得の設計・運用                                   |

---

## 推奨する読み順

1. **導入時**: [setup.md](setup.md) → [docker.md](docker.md) → [commands.md](commands.md) → [scenarios.md](scenarios.md)
2. **日次運用の自動化**: [automation.md](automation.md)
3. **レース当日**: [realtime.md](realtime.md) → [scenarios.md](scenarios.md#2-日次更新)
4. **品質管理**: [data-quality.md](data-quality.md) → [backup.md](backup.md)
5. **スキーマ変更時**: [migration.md](migration.md)

---

## 関連ドキュメント

- プロジェクト概要: [../overview/](../overview/)
- データベース設計: [../database/](../database/)
- ETL パイプライン: [../etl/](../etl/)
