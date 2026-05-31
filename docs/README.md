# JVStable ドキュメント

JRA-VAN JV-Data を PostgreSQL に格納する ETL アプリケーションのドキュメントである。競馬データの分析・機械学習を目的とした基盤システムの設計・運用・拡張を網羅する。

---

## ドキュメント構成

```text
docs/
├── overview/        プロダクト概要・アーキテクチャ・データソース
├── database/        DB 設計（テーブル・ビュー・インデックス・パーティション）
├── etl/             ETL パイプライン（レコード処理・JV-Link ブリッジ）
├── operations/      運用（セットアップ・コマンド・バックアップ・Docker）
├── scraping/        Web スクレイピング（netkeiba・keibabook・nishida）
├── admin-ui/        管理 UI（FastAPI + HTMX + DaisyUI）
├── development/     開発（テスト戦略・ML 特徴量・コメント構造化パイプライン）
└── reference/       リファレンス（コード値一覧・用語集）
```

| ディレクトリ                 | 内容                                                                                | 入り口                               |
| ---------------------------- | ----------------------------------------------------------------------------------- | ------------------------------------ |
| [overview/](overview/)       | プロダクト仕様、システムアーキテクチャ、データソース定義                            | [product.md](overview/product.md)    |
| [database/](database/)       | PostgreSQL スキーマ設計の正本（テーブル・リレーション・ビュー・パーティション等）   | [README.md](database/README.md)      |
| [etl/](etl/)                 | ETL パイプライン設計（レコード処理・カラムギャップ・エンコーディング・C# ブリッジ） | [README.md](etl/README.md)           |
| [operations/](operations/)   | セットアップ・CLI コマンド・運用シナリオ・バックアップ・Docker・マイグレーション    | [README.md](operations/README.md)    |
| [scraping/](scraping/)       | Playwright ベースの Web スクレイピング（3 サイト対応・VPN 連携・Docker 実行）       | [README.md](scraping/README.md)      |
| [admin-ui/](admin-ui/)       | ブラウザベースの管理画面（DB 監視・コマンド実行・出馬表・ログ閲覧）                 | [README.md](admin-ui/README.md)      |
| [development/](development/) | テスト戦略・品質基準・ML 特徴量定義・コメント構造化パイプライン                     | [testing.md](development/testing.md) |
| [reference/](reference/)     | コード値リファレンス（29 種別）・データ辞書                                         | [codes.md](reference/codes.md)       |

---

## 読み方ガイド

### 初めての方

1. [overview/product.md](overview/product.md) — プロダクト概要と機能一覧
2. [overview/architecture.md](overview/architecture.md) — システム構成と技術スタック
3. [operations/setup.md](operations/setup.md) — 環境構築手順

### DB 設計を知りたい方

1. [database/README.md](database/README.md) — DB 設計の全体像
2. [database/tables-master.md](database/tables-master.md) — マスタテーブル（馬・騎手・調教師等）
3. [database/tables-races.md](database/tables-races.md) — レース系テーブル（出馬表中心設計）
4. [database/relationships.md](database/relationships.md) — リレーションとゴーストレコード

### ETL 実装を理解したい方

1. [etl/README.md](etl/README.md) — ETL パイプラインの全体像
2. [etl/records.md](etl/records.md) — レコード種別ごとの処理
3. [etl/jvlink-bridge.md](etl/jvlink-bridge.md) — C# ブリッジの仕組み
4. [overview/data-sources.md](overview/data-sources.md) — JV-Link の option/phase

### 運用したい方

1. [operations/commands.md](operations/commands.md) — CLI コマンド一覧
2. [operations/scenarios.md](operations/scenarios.md) — 日常・初回・障害時の運用シナリオ
3. [operations/automation.md](operations/automation.md) — 自動化（NSSM サービス・タスクスケジューラ）
4. [admin-ui/README.md](admin-ui/README.md) — 出馬表（取消馬の表示切替）・データ運用画面

### ML・分析に使いたい方

1. [development/ml-features.md](development/ml-features.md) — 特徴量定義と派生カラム
2. [development/comment-analysis.md](development/comment-analysis.md) — コメント構造化・ベクトル化パイプライン
3. [database/views.md](database/views.md) — 分析用 VIEW・MV 定義
4. [database/views-graph.md](database/views-graph.md) — GNN 用グラフ構造 VIEW

---

## 正本の序列

情報が矛盾する場合、以下の優先順位に従う。

1. **実装コード**（`src/jvstable/`, `schemas/init.sql`） — 最優先
2. **docs/**（本ドキュメント群） — 設計意図と運用手順の正本
3. **.cursor/rules/** — AI アシスタント向けのガイドライン（実装・docs から派生）
4. **references/**（`JVData_Struct.cs`, CSV 等） — JV-Data 仕様の一次情報

---

## 関連リソース

- プロジェクト README: [../README.md](../README.md)
- JV-Data 仕様書: [../references/](../references/)
- スキーマ定義: [../schemas/init.sql](../schemas/init.sql)
