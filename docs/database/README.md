# JVStable データベース設計ドキュメント

## 概要

本ドキュメント群は、JRA-VAN Data Lab. SDK（JV-Data）を活用した競馬データベースシステム「JVStable」のデータベース設計を定義する。PostgreSQL 18 を対象とし、出馬表中心設計・機械学習向け特徴量・グラフ構造など、競馬データ分析に最適化された設計を記述している。

正本は `schemas/init.sql`（テーブル）、`schemas/indexes.sql`（インデックス）、`schemas/views.sql`（ビュー・MV）である。本ドキュメントはこれらの設計意図と運用方針を説明するものであり、DDL との乖離がある場合は DDL が正である。

## ドキュメント構成

### 設計原則・命名規則

| ファイル                                     | 内容                               |
| -------------------------------------------- | ---------------------------------- |
| [design-principles.md](design-principles.md) | 設計原則・キー設計・正規化方針     |
| [naming.md](naming.md)                       | 命名規則・データ型変換・文字コード |

### テーブル定義

| ファイル                                   | テーブル数 | 内容                                                                                                                                                                                                      |
| ------------------------------------------ | ---------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [tables-master.md](tables-master.md)       | 8          | マスタテーブル（courses, course_records, horses, jockeys, trainers, breeders, owners, code_masters）                                                                                                      |
| [tables-races.md](tables-races.md)         | 5          | レース系テーブル（races, race_entries, race_entries_extra, race_events, race_entry_snapshots）                                                                                                            |
| [tables-odds.md](tables-odds.md)           | 3          | オッズ・払戻テーブル（odds, odds_win_history, payouts）                                                                                                                                                   |
| [tables-auxiliary.md](tables-auxiliary.md) | 11         | 補助テーブル（race_entry_stats, training_records, breeding_horses, pedigree_closure, dm/tm_mining_predictions, error_logs, audit_logs, etl_watermarks, race_comments_features, race_comments_embeddings） |

### リレーション・インデックス・パーティション

| ファイル                             | 内容                                                                        |
| ------------------------------------ | --------------------------------------------------------------------------- |
| [relationships.md](relationships.md) | テーブル間リレーション・外部キー制約・ゴーストレコードパターン              |
| [indexes.md](indexes.md)             | インデックス戦略・パーティションテーブル対応（正本: `schemas/indexes.sql`） |
| [partitions.md](partitions.md)       | パーティション設定・容量計画（pg_partman、10テーブル）                      |

### ビュー・クエリ

| ファイル                               | 内容                                                                             |
| -------------------------------------- | -------------------------------------------------------------------------------- |
| [views.md](views.md)                   | 分析用ビュー・マテリアライズドビュー・SQL関数（正本: `schemas/views.sql`）       |
| [views-graph.md](views-graph.md)       | グラフ構造用ビュー（血統・人間関係・競争グラフ、GNN準備）                        |
| [query-patterns.md](query-patterns.md) | 参照クエリパターン（出馬表・前走・血統・オッズ。UI 出馬表の取消除外は admin-ui） |

### 運用

| ファイル                   | 内容                                                         |
| -------------------------- | ------------------------------------------------------------ |
| [capacity.md](capacity.md) | 運用監視・レコード数見積もり・ディスク使用量・パフォーマンス |

## テーブル一覧（全27テーブル）

| #   | テーブル名               | カテゴリ | パーティション          | 定義ファイル                               |
| --- | ------------------------ | -------- | ----------------------- | ------------------------------------------ |
| 1   | breeders                 | マスタ   | —                       | [tables-master.md](tables-master.md)       |
| 2   | owners                   | マスタ   | —                       | [tables-master.md](tables-master.md)       |
| 3   | trainers                 | マスタ   | —                       | [tables-master.md](tables-master.md)       |
| 4   | jockeys                  | マスタ   | —                       | [tables-master.md](tables-master.md)       |
| 5   | horses                   | マスタ   | —                       | [tables-master.md](tables-master.md)       |
| 6   | courses                  | マスタ   | —                       | [tables-master.md](tables-master.md)       |
| 7   | course_records           | マスタ   | —                       | [tables-master.md](tables-master.md)       |
| 8   | code_masters             | マスタ   | —                       | [tables-master.md](tables-master.md)       |
| 9   | races                    | レース   | —                       | [tables-races.md](tables-races.md)         |
| 10  | race_entries             | レース   | 年単位（race_date）     | [tables-races.md](tables-races.md)         |
| 11  | race_entries_extra       | レース   | 年単位（race_date）     | [tables-races.md](tables-races.md)         |
| 12  | race_events              | レース   | 年単位（happened_at）   | [tables-races.md](tables-races.md)         |
| 13  | race_entry_snapshots     | レース   | 年単位（snapshot_time） | [tables-races.md](tables-races.md)         |
| 14  | odds                     | オッズ   | 年単位（race_date）     | [tables-odds.md](tables-odds.md)           |
| 15  | odds_win_history         | オッズ   | 年単位（race_date）     | [tables-odds.md](tables-odds.md)           |
| 16  | payouts                  | オッズ   | 年単位（race_date）     | [tables-odds.md](tables-odds.md)           |
| 17  | race_entry_stats         | 補助     | 年単位（race_date）     | [tables-auxiliary.md](tables-auxiliary.md) |
| 18  | training_records         | 補助     | 年単位（training_date） | [tables-auxiliary.md](tables-auxiliary.md) |
| 19  | breeding_horses          | 補助     | —                       | [tables-auxiliary.md](tables-auxiliary.md) |
| 20  | pedigree_closure         | 補助     | —                       | [tables-auxiliary.md](tables-auxiliary.md) |
| 21  | dm_mining_predictions    | 補助     | —                       | [tables-auxiliary.md](tables-auxiliary.md) |
| 22  | tm_mining_predictions    | 補助     | —                       | [tables-auxiliary.md](tables-auxiliary.md) |
| 23  | error_logs               | 補助     | —                       | [tables-auxiliary.md](tables-auxiliary.md) |
| 24  | audit_logs               | 補助     | —                       | [tables-auxiliary.md](tables-auxiliary.md) |
| 25  | etl_watermarks           | 補助     | —                       | [tables-auxiliary.md](tables-auxiliary.md) |
| 26  | race_comments_features   | 補助     | 年単位（race_date）     | [tables-auxiliary.md](tables-auxiliary.md) |
| 27  | race_comments_embeddings | 補助     | —                       | [tables-auxiliary.md](tables-auxiliary.md) |

## 設計の基本方針

1. **出馬表中心設計**: `race_entries` テーブルを中心とし、前走データ・血統データを効率的に取得
2. **適度な非正規化**: 3代血統の非正規化、冗長フィールドによる JOIN 削減
3. **PostgreSQL 機能活用**: JSONB、GIN インデックス、年単位パーティション、マテリアライズドビュー
4. **機械学習対応**: 数値型への変換、派生特徴量、フラットなマテリアライズドビュー
5. **グラフ構造対応**: GNN 向けエッジリスト生成ビュー

## スキーマファイル（正本）

| ファイル                         | 内容                                           |
| -------------------------------- | ---------------------------------------------- |
| `schemas/init.sql`               | テーブル・制約・トリガー・関数・パーティション |
| `schemas/indexes.sql`            | インデックス定義（ロード完了後に実行）         |
| `schemas/views.sql`              | VIEW・MV・SQL関数・プロシージャ定義            |
| `schemas/seeds/code_masters.sql` | コードマスタ初期データ                         |

## 関連ドキュメント

| パス                                                           | 内容                                                         |
| -------------------------------------------------------------- | ------------------------------------------------------------ |
| [../overview/](../overview/)                                   | プロジェクト概要（アーキテクチャ・データソース）             |
| [../etl/](../etl/)                                             | ETL パイプライン（パーサー・ローダー・オーケストレーション） |
| [../operations/](../operations/)                               | 運用（セットアップ・コマンド・Docker）                       |
| [../reference/codes.md](../reference/codes.md)                 | コード値リファレンス                                         |
| [../reference/glossary.md](../reference/glossary.md)           | 用語集                                                       |
| [../development/testing.md](../development/testing.md)         | テスト戦略                                                   |
| [../development/ml-features.md](../development/ml-features.md) | ML 特徴量                                                    |
| `references/JVData_IF_Specifications.pdf`                      | JV-Link インターフェース仕様書                               |
| `references/JVData_Struct.cs`                                  | C# 構造体定義                                                |
