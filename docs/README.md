# ドキュメント一覧

## 概要

JRA-VAN Data Lab. SDKのJV-Data構造体を基にしたデータベース設計および関連ドキュメントの一覧である。

## ドキュメント構成

### データベース設計書

データベース設計書は、番号付きファイル名で整理されている。

| 番号 | ファイル | 内容 |
|:---:|---------|------|
| 00 | [`database/00-index.md`](database/00-index.md) | **目次・全体インデックス** |
| 01 | [`database/01-design-principles.md`](database/01-design-principles.md) | **設計原則** - コア設計方針、推奨構成 |
| 02 | [`database/02-naming-conventions.md`](database/02-naming-conventions.md) | **命名規則** - フィールド名・データ型・マッピング |

#### テーブル定義（10番台）

| 番号 | ファイル | 内容 |
|:---:|---------|------|
| 10 | [`database/10-tables-master.md`](database/10-tables-master.md) | **マスタテーブル** - horses, jockeys, trainers, owners, breeders, courses |
| 11 | [`database/11-tables-races.md`](database/11-tables-races.md) | **レース系テーブル** - races, race_entries（パーティショニング含む） |
| 12 | [`database/12-tables-odds.md`](database/12-tables-odds.md) | **オッズ・払戻テーブル** - odds, payouts, ticket_counts |
| 13 | [`database/13-tables-auxiliary.md`](database/13-tables-auxiliary.md) | **補助テーブル・MV** - training_records, error_logs, 統計MV |

#### リレーション・インデックス（20番台）

| 番号 | ファイル | 内容 |
|:---:|---------|------|
| 20 | [`database/20-relationships.md`](database/20-relationships.md) | **リレーション** - FK制約、ゴーストレコードパターン |
| 21 | [`database/21-indexes.md`](database/21-indexes.md) | **インデックス戦略** - 前走データ取得用、JSONB GIN |

#### ビュー・クエリ（30番台）

| 番号 | ファイル | 内容 |
|:---:|---------|------|
| 30 | [`database/30-views-analysis.md`](database/30-views-analysis.md) | **分析用VIEW** - 前走データ、シーケンス |
| 31 | [`database/31-views-graph.md`](database/31-views-graph.md) | **グラフ用VIEW** - GNN向けエッジリスト |
| 32 | [`database/32-query-patterns.md`](database/32-query-patterns.md) | **頻出クエリパターン** - 出馬表取得、血統検索 |

#### ETL・データ変換（40番台）

| 番号 | ファイル | 内容 |
|:---:|---------|------|
| 40 | [`database/40-etl-overview.md`](database/40-etl-overview.md) | **ETL概要** - JV-Dataレコード種別、2パス処理 |
| 41 | [`database/41-etl-records.md`](database/41-etl-records.md) | **レコード別ETL** - RA/SE/O1〜O6/HR/HC/WC |
| 42 | [`database/42-etl-encoding.md`](database/42-etl-encoding.md) | **文字コード変換** - Shift_JIS→UTF-8、NFKC正規化 |
| 43 | [`database/43-etl-column-gap.md`](database/43-etl-column-gap.md) | **カラムギャップ分析** - 未投入カラムの一覧 |
| 44 | [`database/44-odds-phase.md`](database/44-odds-phase.md) | **オッズフェーズ** - O5/O6/H6スキップ方針 |
| 45 | [`database/45-jv-data-mapping-guide.md`](database/45-jv-data-mapping-guide.md) | **マッピング更新ガイド** - jv_data_mapping.csv |

#### ML特徴量（50番台）

| 番号 | ファイル | 内容 |
|:---:|---------|------|
| 50 | [`database/50-ml-features.md`](database/50-ml-features.md) | **ML特徴量設計** - 数値変換、派生特徴量、MV |

#### 容量・運用（60番台）

| 番号 | ファイル | 内容 |
|:---:|---------|------|
| 60 | [`database/60-capacity-operations.md`](database/60-capacity-operations.md) | **容量計画・運用** - 非機能要件、バックアップ、マイグレーション |

#### リファレンス（90番台）

| 番号 | ファイル | 内容 |
|:---:|---------|------|
| 90 | [`database/90-code-reference.md`](database/90-code-reference.md) | **コードリファレンス** - 各種コード値の一元定義 |

### その他のドキュメント

| ファイル | 内容 |
|---------|------|
| [`postgresql-server.md`](postgresql-server.md) | PostgreSQLサーバー構築（Docker/NAS） |
| [`app/`](app/) | アプリケーション設計書 |

---

## ドキュメントの読み方

### 初めて読む場合

1. [`database/00-index.md`](database/00-index.md) - 全体像と目次
2. [`database/01-design-principles.md`](database/01-design-principles.md) - 設計原則

### テーブル定義を確認する場合

- [`database/10-tables-master.md`](database/10-tables-master.md) - マスタ系
- [`database/11-tables-races.md`](database/11-tables-races.md) - レース系
- [`database/12-tables-odds.md`](database/12-tables-odds.md) - オッズ系

### クエリ作成時

- [`database/32-query-patterns.md`](database/32-query-patterns.md) - 頻出パターン
- [`database/30-views-analysis.md`](database/30-views-analysis.md) - VIEW定義

### ETL実装時

1. [`database/40-etl-overview.md`](database/40-etl-overview.md) - 概要・2パス処理
2. [`database/41-etl-records.md`](database/41-etl-records.md) - レコード別処理
3. [`database/43-etl-column-gap.md`](database/43-etl-column-gap.md) - 未実装カラム確認

### パフォーマンス最適化

- [`database/21-indexes.md`](database/21-indexes.md) - インデックス戦略
- [`database/60-capacity-operations.md`](database/60-capacity-operations.md) - 容量計画

---

## 設計の要点

### 基本方針

- **出馬表中心**: `race_entries`テーブルを中心とした設計
- **最新マスタ正の方針**: 名称変更履歴を持たず、常に最新情報を正とする（YAGNI適用）
- **ゴーストレコード**: データロード順序依存を解消しつつFK制約を維持する（`is_stub`フラグ）
- **適度な正規化**: マスターデータは正規化、頻繁にアクセスするデータは冗長化
- **事前・事後情報の明確な区別**: フィールド名に`post_`プレフィックスを付けて事後情報を明確化

### テーブル構成

- **コアテーブル**: races, horses, jockeys, trainers, race_entries
- **オッズ・払戻金**: odds, odds_win_history, payouts, ticket_counts
- **マスタ**: breeders, owners, courses, code_masters
- **補助**: training_records, error_logs, audit_logs
- **統計MV**: mv_horse_statistics, mv_jockey_statistics, mv_trainer_statistics

### フィールド命名規則

- **事前情報**: プレフィックスなし
- **事後情報**: `post_`プレフィックス（例: `post_final_position`, `post_time`）
- **変更前**: `_before`サフィックス（例: `jockey_cd_before`）

---

## 関連ドキュメント

- **プロジェクトREADME**: ルートの `README.md`
- **PostgreSQL サーバー**: [postgresql-server.md](postgresql-server.md)
- **トラブルシューティング**: ルートの `TROUBLESHOOTING.md`
- **JV-Data仕様書**: [`database/materials/`](database/materials/)
