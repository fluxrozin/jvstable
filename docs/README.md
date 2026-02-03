# JVStable ドキュメント

JVStable（競馬データ取得・PostgreSQL 保存アプリケーション）のドキュメント一覧である。

---

## ドキュメント構成

### database/（データベース設計）

PostgreSQL スキーマ・ETL・容量計画の正本。

| 番号 | 内容 |
|:---:|------|
| [00-index](database/00-index.md) | 目次・全体インデックス |
| 01-02 | 設計原則・命名規則 |
| 10-15 | テーブル定義（マスタ・レース・オッズ・補助・パーティション） |
| 20-21 | リレーション・インデックス |
| 30-32 | ビュー・クエリパターン |
| 40-45 | ETL・データ変換 |
| 50 | ML 特徴量 |
| 60 | 容量計画・運用 |
| 90 | コードリファレンス |

### app/（アプリケーション設計）

アプリケーションの仕様・運用・拡張。

| パス | 内容 |
|------|------|
| [app/README](app/README.md) | 入り口・目次 |
| [app/spec/](app/spec/) | 仕様（プロダクト・アーキテクチャ・データソース・品質） |
| [app/operations/](app/operations/) | 運用（セットアップ・コマンド・シナリオ・マイグレーション・バックアップ・DevOps） |
| [app/extension/](app/extension/) | 拡張設計（スクレイピング・バックアップ高度化・監視・管理 UI） |

### infrastructure/（インフラストラクチャ）

実行環境・サーバー構築。

| ファイル | 内容 |
|----------|------|
| [infrastructure/README](infrastructure/README.md) | 入り口 |
| [infrastructure/postgresql-server](infrastructure/postgresql-server.md) | PostgreSQL サーバー構築（docker-compose / NAS） |

---

## 読み方

### 初めて読む場合

1. [app/spec/01-product.md](app/spec/01-product.md) で全体像を把握
2. [infrastructure/postgresql-server.md](infrastructure/postgresql-server.md) で DB 構築
3. [app/operations/01-setup.md](app/operations/01-setup.md) でセットアップ

### テーブル定義を確認する場合

- [database/10-tables-master.md](database/10-tables-master.md) — マスタ系
- [database/11-tables-races.md](database/11-tables-races.md) — レース系
- [database/12-tables-odds.md](database/12-tables-odds.md) — オッズ系

### ETL 実装時

1. [database/40-etl-overview.md](database/40-etl-overview.md) — 概要・2パス処理
2. [database/41-etl-records.md](database/41-etl-records.md) — レコード別処理
3. [app/spec/03-data-sources.md](app/spec/03-data-sources.md) — JV-Link の option/phase

### 運用する場合

1. [app/operations/02-commands.md](app/operations/02-commands.md) — コマンド一覧
2. [app/operations/03-scenarios.md](app/operations/03-scenarios.md) — 運用シナリオ

### 拡張を検討する場合

1. [app/extension/README.md](app/extension/README.md) — 拡張設計の入り口
2. [app/extension/scraping/](app/extension/scraping/) — スクレイピング設計

---

## 設計の要点

### 基本方針

| 方針 | 説明 |
|------|------|
| **出馬表中心** | `race_entries` テーブルを中心とした設計 |
| **最新マスタ正** | 名称変更履歴を持たず、常に最新情報を正とする |
| **ゴーストレコード** | データロード順序依存を解消しつつ FK 制約を維持 |
| **JV-Data 正本** | JV-Link を正本とし、外部データは副本 |
| **Fail-Soft** | 個別のエラーで全体を止めない |

### テーブル構成

- **コア**: races, horses, jockeys, trainers, race_entries
- **オッズ**: odds, odds_win_history, payouts, ticket_counts
- **マスタ**: breeders, owners, courses, code_masters
- **補助**: training_records, error_logs, audit_logs

---

## 関連ドキュメント

- プロジェクト README: [../README.md](../README.md)
- トラブルシューティング: [../TROUBLESHOOTING.md](../TROUBLESHOOTING.md)
- JV-Data 仕様書: [database/materials/](database/materials/)
