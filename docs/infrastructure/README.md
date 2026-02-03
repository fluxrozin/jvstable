# 実行環境・インフラストラクチャ

JVStable を実行するための環境構築に関するドキュメントを格納する。

## ドキュメント一覧

| ファイル | 内容 |
|----------|------|
| [postgresql-server.md](postgresql-server.md) | PostgreSQL サーバーの構築（docker-compose / NAS） |

## 概要

JVStable の実行には以下の環境が必要である。

| 項目 | 要件 |
|------|------|
| **Python** | 3.10 以上（JV-Link でデータ取得する場合は **32bit Python** 必須） |
| **PostgreSQL** | 18 推奨（Docker またはローカル） |
| **JV-Link** | データ取得時のみ必要（JRA-VAN Data Lab. SDK に含まれる、Windows 32bit 専用） |

## 関連ドキュメント

- プロジェクト README: [../../README.md](../../README.md)
- トラブルシューティング: [../../TROUBLESHOOTING.md](../../TROUBLESHOOTING.md)
- アプリケーション運用: [../app/operations/](../app/operations/)
