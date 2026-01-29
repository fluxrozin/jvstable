# データベース設計書

JRA-VAN Data Lab. SDK Ver4.9.0.2のJV-Data構造体仕様に基づく、PostgreSQL 18向けの競馬データベース設計である。出馬表（race_entries）を中心とし、騎手・馬の前走データおよび血統データを高速に取得できる構造とする。

---

## 目次

1. [概要](#概要)
2. [設計の特徴](#設計の特徴)
3. [対象データベース](#対象データベース)
4. [ドキュメント構成](#ドキュメント構成)

---

## 概要

本設計の基本方針は、**出馬表（race_entries）を中心**とし、そこから**騎手の前走データ**、**馬の前走データ**、**血統データ**を効率的に取得できる構造とすることである。

## 設計の特徴

| 特徴 | 説明 |
|------|------|
| JSONB型の採用 | 配列データの効率的な保存と高速検索を実現する |
| 事前・事後情報の明確な分離 | `post_`プレフィックスによる命名規則で区別する |
| 国際的な命名規則 | JV-Dataのローマ字読みを英語名に統一する |
| 冗長化によるパフォーマンス最適化 | `race_date`の冗長化、騎手名・調教師名のスナップショット保持を行う |
| 堅牢なデータ整合性 | 外部キー制約、チェック制約、ユニーク制約を適切に設定する |
| 最新マスタ正の方針 | 名称変更履歴を持たず、常に最新情報を正とする（YAGNI適用） |
| ゴーストレコードパターン | データロード順序依存を解消しつつFK制約を維持する |
| データ品質モニタリング | 残留ゴースト検知など、システムの健全性を維持する |
| 拡張性 | パーティショニング対応、JV-Data構造体追加に対応する |

## 対象データベース

**PostgreSQL 18**を採用する。以下のPostgreSQL固有機能を使用するためである。

- `JSONB`型による柔軟なデータ構造
- 宣言的レンジパーティショニング
- GINインデックスによるJSONB検索最適化
- `pg_partman`による自動パーティション管理
- `pg_cron`によるデータベースタスクスケジューリング

## ドキュメント構成

本設計書は以下のファイルで構成される。

| ファイル | 内容 |
|---------|------|
| [overview.md](overview.md) | 概要と目次（本ファイル） |
| [naming-conventions.md](naming-conventions.md) | 命名規則 |
| [key-design.md](key-design.md) | キー設計方針 |
| [code-reference.md](code-reference.md) | コードリファレンス（コードの意味・使用箇所・値の一元参照） |
| [tables-master.md](tables-master.md) | マスタテーブル定義 |
| [tables-races.md](tables-races.md) | レース系テーブル定義 |
| [tables-odds.md](tables-odds.md) | オッズ・払戻テーブル定義 |
| [tables-auxiliary.md](tables-auxiliary.md) | 補助テーブル定義 |
| [relationships.md](relationships.md) | リレーションシップとデータ整合性 |
| [indexes.md](indexes.md) | インデックス戦略 |
| [ml-features.md](ml-features.md) | 機械学習用特徴量 |
| [views-queries.md](views-queries.md) | クエリパターンとVIEW |
| [etl-strategy.md](etl-strategy.md) | ETL戦略 |
| [etl-column-gap.md](etl-column-gap.md) | ETLカラム取得ギャップ分析（設計書の全カラムが取得・投入されているかの一覧） |
| [capacity-operations.md](capacity-operations.md) | 容量計画と運用 |
| jv_data_mapping.csv | JV-Data構造体とデータベースフィールドのマッピング |

### 各ドキュメントの概要

#### 命名規則（naming-conventions.md）

フィールド名・テーブル名の命名規則、レースID形式、JV-Dataからのフィールドマッピングを定義する。

→ 参照: [naming-conventions.md](naming-conventions.md)

#### キー設計方針（key-design.md）

ナチュラルキーとサロゲートキーの使い分け、最新マスタ正の方針、出馬表中心設計、適度な正規化、JSONB最適化、グラフ構造対応を定義する。

→ 参照: [key-design.md](key-design.md)

#### コードリファレンス（code-reference.md）

各種コード値の意味・使用箇所（テーブル・カラム）・値の一覧を一元的に定義する。JV-Data仕様書（`materials/JVData_Specifications_code.csv`）との対応および `code_masters` の参照先として用いる。

→ 参照: [code-reference.md](code-reference.md)

#### マスタテーブル定義（tables-master.md）

コース、馬、騎手、調教師、生産者、馬主、コードマスターのテーブル定義を記述する。血統データの非正規化設計とトリガーによる自動更新を含む。コードの意味・値の詳細は [code-reference.md](code-reference.md) を参照。

→ 参照: [tables-master.md](tables-master.md)

#### レース系テーブル定義（tables-races.md）

レース、出走馬、追加情報、イベントログのテーブル定義を記述する。パーティショニング対応と事前・事後情報の分離を含む。

→ 参照: [tables-races.md](tables-races.md)

#### オッズ・払戻テーブル定義（tables-odds.md）

オッズ、オッズ時系列、払戻金、票数情報のテーブル定義を記述する。

→ 参照: [tables-odds.md](tables-odds.md)

#### 補助テーブル定義（tables-auxiliary.md）

血統閉包、馬詳細情報、調教記録、統計マテリアライズドビューのテーブル定義を記述する。

→ 参照: [tables-auxiliary.md](tables-auxiliary.md)

#### リレーションシップとデータ整合性（relationships.md）

ER図、外部キー制約、ゴーストレコードパターン、トリガー関数、データ品質モニタリングを定義する。

→ 参照: [relationships.md](relationships.md)

#### インデックス戦略（indexes.md）

必須インデックス、パーティションテーブル考慮、JSONB GINインデックス、時系列データ最適化を定義する。

→ 参照: [indexes.md](indexes.md)

#### 機械学習用特徴量（ml-features.md）

数値型変換、派生フィールド計算、フラットビュー（mv_ml_features）、厩舎コメントNLP処理を定義する。

→ 参照: [ml-features.md](ml-features.md)

#### クエリパターンとVIEW（views-queries.md）

基本クエリパターン、分析用VIEW、グラフ構造分析用VIEWを定義する。

→ 参照: [views-queries.md](views-queries.md)

#### ETL戦略（etl-strategy.md）

JV-Dataレコード種別、更新ルール、文字コード変換、外部データ統合、エラーハンドリングを定義する。

→ 参照: [etl-strategy.md](etl-strategy.md)

#### 容量計画と運用（capacity-operations.md）

容量見積、パーティショニング戦略、pg_partman設定、バックアップ・リカバリ、JV-Dataマッピング仕様を定義する。

→ 参照: [capacity-operations.md](capacity-operations.md)
