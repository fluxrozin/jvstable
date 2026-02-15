# JVStable データベース設計ドキュメント

## 概要

本ドキュメント群は、JRA-VAN Data Lab. SDK（JV-Data）を活用した競馬データベースシステム「JVStable」のデータベース設計を定義する。PostgreSQL 18 を対象とし、出馬表中心設計・機械学習向け特徴量・グラフ構造など、競馬データ分析に最適化された設計を記述している。

## ドキュメント構成

### 概要・設計原則

| ファイル | 内容 |
|---------|------|
| [01-design-principles.md](01-design-principles.md) | 設計原則・キー設計・正規化方針 |
| [02-naming-conventions.md](02-naming-conventions.md) | 命名規則・データ型変換・文字コード |
| [03-glossary.md](03-glossary.md) | データ辞書（用語集）・略語定義 |
| [04-test-strategy.md](04-test-strategy.md) | テスト戦略・品質保証方針 |

### テーブル定義

| ファイル | 内容 |
|---------|------|
| [10-tables-master.md](10-tables-master.md) | マスタテーブル（コース・コースレコード・馬・騎手・調教師・馬主・生産者） |
| [11-tables-races.md](11-tables-races.md) | レース系テーブル（レース・出馬表・確定情報） |
| [12-tables-odds.md](12-tables-odds.md) | オッズ・払戻・票数テーブル |
| [13-tables-auxiliary.md](13-tables-auxiliary.md) | 補助テーブル（血統閉包・調教・エラーログ・監査ログ） |
| [14-partitions.md](14-partitions.md) | パーティション定義一覧（DDL は schemas/init.sql を正本とする） |

### リレーション・インデックス

| ファイル | 内容 |
|---------|------|
| [20-relationships.md](20-relationships.md) | テーブル間リレーション・外部キー制約・ゴーストレコードパターン |
| [21-indexes.md](21-indexes.md) | インデックス戦略・パーティションテーブル対応 |

### ビュー・クエリ

| ファイル | 内容 |
|---------|------|
| [30-views-analysis.md](30-views-analysis.md) | 分析用ビュー（前走データ・ML用ビュー） |
| [31-views-graph.md](31-views-graph.md) | グラフ構造用ビュー（血統・人間関係・競争グラフ） |
| [32-query-patterns.md](32-query-patterns.md) | 参照クエリパターン（出馬表・前走・血統・オッズ） |
| [34-materialized-views.md](34-materialized-views.md) | マテリアライズドビュー・SQL関数定義（統計MV・ML用MV・更新プロシージャ） |

### ETL・データ変換

| ファイル | 内容 |
|---------|------|
| [40-etl-overview.md](40-etl-overview.md) | ETL データルール・冗長フィールド同期・SQL パターン（アプリ側設計は [02-architecture.md](../app/spec/02-architecture.md)） |
| [41-etl-records.md](41-etl-records.md) | JV-Dataレコード種別と処理方法 |
| [42-etl-encoding.md](42-etl-encoding.md) | 文字コード変換・正規化 |
| [43-etl-column-gap.md](43-etl-column-gap.md) | スキーマカラムギャップ分析 |
### ML機能

| ファイル | 内容 |
|---------|------|
| [50-ml-features.md](50-ml-features.md) | 機械学習向け特徴量・マテリアライズドビュー |

### 運用・キャパシティ

| ファイル | 内容 |
|---------|------|
| [60-capacity-operations.md](60-capacity-operations.md) | キャパシティプラン・パーティション運用・リスク管理 |

### 参照資料

| ファイル | 内容 |
|---------|------|
| [90-code-reference.md](90-code-reference.md) | コード値リファレンス（コースコード・グレードコード等） |

## 関連資料

### JV-Data仕様書（`docs/references/` ディレクトリ）

| ファイル | 内容 |
|---------|------|
| `docs/references/JVData_IF_Specifications.pdf` | JV-Link インターフェース仕様書 |
| `docs/references/csv/JVData_Specifications_format.csv` | レコード形式仕様 |
| `docs/references/csv/JVData_Specifications_class.csv` | データクラス仕様 |
| `docs/references/csv/JVData_Specifications_code.csv` | コード値仕様 |
| `docs/references/JVData_Struct.cs` | C# 構造体定義 |

### スキーマファイル（`schemas/` ディレクトリ）

| ファイル | 内容 |
|---------|------|
| `init.sql` | データベース初期化スクリプト |
| `views.sql` | VIEW・MV・SQL関数・プロシージャ定義 |
| `indexes.sql` | インデックス定義 |
| `seeds/code_masters.sql` | コードマスタ初期データ |
| `jsonb/*.schema.json` | JSONB カラム用 JSON Schema |

## 設計の基本方針

1. **出馬表中心設計**: `race_entries` テーブルを中心とし、前走データ・血統データを効率的に取得
2. **適度な非正規化**: 3代血統の非正規化、冗長フィールドによる JOIN 削減
3. **PostgreSQL 機能活用**: JSONB、GIN インデックス、年単位パーティション、マテリアライズドビュー
4. **機械学習対応**: 数値型への変換、派生特徴量、フラットなマテリアライズドビュー
5. **グラフ構造対応**: GNN 向けエッジリスト生成ビュー

## 関連ドキュメント

| パス | 内容 |
|------|------|
| [../app/](../app/) | アプリケーション設計（仕様・運用・拡張） |
| [../app/operations/09-postgresql-server.md](../app/operations/09-postgresql-server.md) | PostgreSQL サーバー構築（docker-compose / NAS） |
| [../../README.md](../../README.md) | プロジェクト README |
| [../../TROUBLESHOOTING.md](../../TROUBLESHOOTING.md) | トラブルシューティング |

## 更新履歴

| 日付 | 内容 |
|------|------|
| 2026-02-09 | レビュー指摘対応: テーブル数修正(24)、参照パス修正(docs/references/)、パーティション開始年変更(1986)、ビュー一覧追加、record_type分離、dm_*→post_dm_*リネーム等 |
| 2026-02-03 | docs 全体再構成に伴うリンク更新 |
| 2026-01-31 | ドキュメント体系化・リファクタリング |
