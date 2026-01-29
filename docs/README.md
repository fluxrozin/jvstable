# データベース設計ドキュメント一覧

## 概要

JRA-VAN Data Lab. SDKのJV-Data構造体を基にしたデータベース設計のドキュメント一覧である。

## ドキュメント構成

データベース設計書は、論理的な構造に基づいて以下のファイルに分割されている。

### データベース設計書

| ファイル | 内容 |
|---------|------|
| [`database/00-index.md`](database/00-index.md) | **概要と目次** - 設計の特徴、命名規則、全体像 |
| [`database/01-design-principles.md`](database/01-design-principles.md) | **設計原則** - キー設計方針、統合方針、推奨テーブル構成 |
| [`database/02-entities.md`](database/02-entities.md) | **エンティティ設計** - 全テーブルのDDL定義と詳細 |
| [`database/03-relationships.md`](database/03-relationships.md) | **リレーションシップ** - テーブル間の関係、データ変更管理の方針、ゴーストレコード |
| [`database/04-indexes-performance.md`](database/04-indexes-performance.md) | **パフォーマンス** - インデックス戦略、最適化、特殊データ構造、機械学習向けフィールド |
| [`database/05-queries-views.md`](database/05-queries-views.md) | **クエリとVIEW** - クエリパターン例、データ品質モニタリング、前走データ取得VIEW、機械学習用VIEW |
| [`database/06-implementation.md`](database/06-implementation.md) | **実装とまとめ** - 実装優先順位、データ型推奨、整合性確保、拡張性、移行計画 |

## ドキュメントの読み方

### 初めて読む場合

1. [`database/00-index.md`](database/00-index.md) - 設計の全体像と命名規則を理解する
2. [`database/01-design-principles.md`](database/01-design-principles.md) - 設計原則と推奨構成を確認する

### テーブル定義を確認する場合

- [`database/02-entities.md`](database/02-entities.md) - 各テーブルのDDLと詳細設計を参照する

### クエリ作成時

- [`database/05-queries-views.md`](database/05-queries-views.md) - クエリパターン例とVIEW定義を参照する

### 実装時

1. [`database/06-implementation.md`](database/06-implementation.md) - 実装優先順位とデータ型推奨を確認する
2. [`database/03-relationships.md`](database/03-relationships.md) - データ変更管理の方針とUPDATE文の例を参照する

### パフォーマンス最適化

- [`database/04-indexes-performance.md`](database/04-indexes-performance.md) - インデックス戦略と機械学習向け数値型フィールドを確認する

## 設計の要点

### 基本方針

- **出馬表中心**: `race_entries`テーブルを中心とした設計
- **最新マスタ正の方針**: 名称変更履歴を持たず、常に最新情報を正とする（YAGNI適用）
- **ゴーストレコード**: データロード順序依存を解消しつつFK制約を維持する（`is_stub`フラグ）
- **適度な正規化**: マスターデータは正規化、頻繁にアクセスするデータは冗長化
- **統合方針**: 関連するJV-Data構造体を既存テーブルに統合
- **事前・事後情報の明確な区別**: フィールド名に`post_`プレフィックスを付けて事後情報を明確化
- **データ品質モニタリング**: 残留ゴースト検知などによる健全性維持

### 統合済みJV-Data構造体

- **racesテーブル**: 5構造体（レコード、天候変更、コース変更、発走時刻変更、スケジュール）
- **race_entriesテーブル**: 4構造体（騎手変更、馬体重、出走取消、データマイニング予想）

### 時系列データ

- **単勝オッズ**: `odds_tansyo_timeseries`テーブルで時系列データとして管理
- **その他のオッズ**: `odds`テーブルで最新値のみ保存
- **調教記録**: `training_records`テーブルで時系列データとして管理

### フィールド命名規則

- **事前情報**: プレフィックスなし（既存のフィールド名を維持）
- **事後情報**: `post_`プレフィックスを付与（例: `post_final_position`, `post_time`, `post_prize_money`）

### 推奨構成

- **コアテーブル**: 5テーブル（races, horses, jockeys, trainers, race_entries）
- **オッズ・払戻金テーブル**: 4テーブル（odds, odds_tansyo_timeseries, payouts, ticket_counts）
- **追加テーブル**: 4テーブル（breeders, owners, horses_detail, training_records）
- **統計マテリアライズドビュー**: 3ビュー（mv_horse_statistics, mv_jockey_statistics, mv_trainer_statistics）
- **前走データVIEW**: 4ビュー（v_horse_previous_races, v_jockey_previous_races, v_race_entries_with_history, mv_ml_features）
- **機械学習用VIEW**: 1ビュー（v_ml_race_entries）
- **合計**: 13テーブル + 8ビュー

## 関連ドキュメント

- **プロジェクトREADME**: ルートの `README.md`
- **PostgreSQL サーバー**: [postgresql-server.md](postgresql-server.md)（Docker・docker-compose・NAS での起動手順）
- **トラブルシューティング**: ルートの `TROUBLESHOOTING.md`
- **JV-Data構造体仕様**: `JRA-VAN Data Lab. SDK Ver4.9.0.2/ドキュメント/`
