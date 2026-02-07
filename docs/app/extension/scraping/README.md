# スクレイピング設計

JV-Data に存在しない項目を補完するためのスクレイピング設計ドキュメントを格納する。

---

## ドキュメント一覧

| ファイル | 内容 |
|----------|------|
| [01-policy-scope.md](01-policy-scope.md) | 目的・スコープ・正本/副本の関係・Fail-Soft |
| [02-sources-fields.md](02-sources-fields.md) | 対象サイト・URL パターン・取得項目 |
| [03-rate-errors.md](03-rate-errors.md) | レート制限・リトライ・エラー時の扱い |
| [04-storage-schema.md](04-storage-schema.md) | 保存先・スキーマ拡張 |
| [05-operations.md](05-operations.md) | 実行タイミング・ログ・監視 |
| [06-testing.md](06-testing.md) | モック・fixture・CI 方針 |
| [07-architecture.md](07-architecture.md) | Dockerコンテナ分離・アーキテクチャ設計 |
| [08-nordvpn-docker.md](08-nordvpn-docker.md) | NordVPN Docker統合ガイド・トラブルシューティング |

---

## 概要

### 目的

JV-Data に存在しない項目を Web スクレイピングで補完する。

### 対象候補

| 項目 | 説明 | 優先度 |
|------|------|--------|
| 馬場指数・他社指数 | JV-Data にない独自指数 | 中 |
| コース物理特性 | 直線距離・高低差等 | 中 |
| 厩舎コメント詳細 | race_entries_extra の補完 | 低 |

### 設計原則

- JV-Data を正本、スクレイピングは副本
- 取得失敗時もメイン処理を止めない（Fail-Soft）
- レート制限を実装し、サーバー負荷に配慮

---

## 関連ドキュメント

- データソース: [../../spec/03-data-sources.md](../../spec/03-data-sources.md)
- ETL 概要: [../../../database/40-etl-overview.md](../../../database/40-etl-overview.md)
