# データベース設計書

## 概要

JRA-VAN Data Lab. SDK Ver4.9.0.2のJV-Data構造体仕様に基づいた、正規化されたデータベース設計である。

**設計の基本方針**: **出馬表（race_entries）を中心**とし、そこから**騎手の前走データ**、**馬の前走データ**、**血統データ**を簡単に取得できる設計とする。

**対象データベース**: PostgreSQL 18（`JSONB`型、パーティショニング、GINインデックスなどPostgreSQL固有機能を使用）

## 設計の特徴

- **JSONB型の採用**: 配列データの効率的な保存と高速検索
- **事前・事後情報の明確な分離**: `post_`プレフィックスによる命名規則
- **国際的な命名規則**: JV-Dataのローマ字読みを英語名に統一
- **冗長化によるパフォーマンス最適化**: `race_date`の冗長化、騎手名・調教師名のスナップショット保持
- **堅牢なデータ整合性**: 外部キー制約、チェック制約、ユニーク制約の適切な設定
- **最新マスタ正の方針 (Current Master Policy)**: 名称変更履歴を持たず、常に最新情報を正とするYAGNI適用
- **ゴーストレコードパターン (Stub Records)**: データロード順序依存を解消しつつFK制約を維持する仕組み
- **データ品質モニタリング**: 残留ゴースト検知など、システムの健全性を維持する仕組み
- **拡張性**: パーティショニング対応、将来のJV-Data構造体追加に対応

## ドキュメント構成

本設計書は以下のファイルで構成される。

| ファイル | 内容 |
|---------|------|
| [00-index.md](00-index.md) | 概要と目次（本ファイル） |
| [01-design-principles.md](01-design-principles.md) | 設計原則と推奨構成 |
| [02-tables-master.md](02-tables-master.md) | マスタテーブル定義 |
| [03-tables-races.md](03-tables-races.md) | レース系テーブル定義 |
| [04-tables-odds.md](04-tables-odds.md) | オッズ・払戻テーブル定義 |
| [05-tables-auxiliary.md](05-tables-auxiliary.md) | 補助テーブル定義 |
| [06-relationships.md](06-relationships.md) | リレーションシップとデータ整合性 |
| [07-indexes.md](07-indexes.md) | インデックス戦略 |
| [08-ml-features.md](08-ml-features.md) | 機械学習用特徴量 |
| [09-queries-views.md](09-queries-views.md) | クエリパターンとVIEW |
| [10-etl-strategy.md](10-etl-strategy.md) | ETL戦略 |
| [11-capacity-implementation.md](11-capacity-implementation.md) | 容量計画と実装ロードマップ |
| [12-jv-data-mapping.md](12-jv-data-mapping.md) | JV-Data仕様書との詳細対応 |
| jv_data_mapping.csv | JV-Data構造体とデータベースフィールドのマッピング |

## 目次

### 1. 設計原則と推奨構成（[01-design-principles.md](01-design-principles.md)）

- キー設計方針
- 最新マスタ正の方針 (Current Master Policy)
- 出馬表中心の設計
- 適度な正規化
- JV-Data構造体の統合方針
- JSONBと検索パフォーマンスの最適化
- グラフ構造への対応（GNN/Embedding準備）
- 推奨テーブル構成

### 2. マスタテーブル定義（[02-tables-master.md](02-tables-master.md)）

- courses (コース情報)
- horses (馬情報) - 2代血統の非正規化設計
- jockeys (騎手情報)
- jockey_transfers (騎手所属履歴)
- trainers (調教師情報)
- breeders (生産者情報)
- owners (馬主情報)
- code_masters (コードマスター)

### 3. レース系テーブル定義（[03-tables-races.md](03-tables-races.md)）

- races (レース情報) - パーティショニング対応
- race_entries (出走馬情報) - パーティショニング対応
- race_entries_extra (出走馬追加情報)
- race_events (レース変更イベントログ)

### 4. オッズ・払戻テーブル定義（[04-tables-odds.md](04-tables-odds.md)）

- odds (オッズ情報 - 最新値)
- odds_tansyo_timeseries (単勝オッズ時系列) - パーティショニング対応
- payouts (払戻金情報)
- ticket_counts_series (単複票数時系列)
- ticket_sales_series (券種別売上時系列)

### 5. 補助テーブル定義（[05-tables-auxiliary.md](05-tables-auxiliary.md)）

- pedigree_closure (血統閉包テーブル)
- horses_detail (馬詳細情報)
- training_records (調教記録)
- mv_horse_statistics (馬統計マテリアライズドビュー)
- mv_jockey_statistics (騎手統計マテリアライズドビュー)
- mv_trainer_statistics (調教師統計マテリアライズドビュー)
- mv_jockey_trainer_statistics (騎手×調教師コンビ統計)
- mv_jockey_course_statistics (騎手別コース成績統計)

### 6. リレーションシップとデータ整合性（[06-relationships.md](06-relationships.md)）

- リレーションシップ図
- 外部キー制約
- ゴーストレコード（スタブ）パターン
- トリガー関数定義
- データ変更管理の方針（事前情報・事後情報）
- レース出走状態の遷移とデータ定義
- データ品質モニタリング
- チェック制約・ユニーク制約

### 7. インデックス戦略（[07-indexes.md](07-indexes.md)）

- 必須インデックス（前走データ取得用、時系列データ取得用、血統データ取得用）
- 推奨インデックス
- パフォーマンス最適化（冗長化、複合インデックス）
- JSONB型の活用
- JSONBフィールドの使用一覧
- 時系列データの管理

### 8. 機械学習用特徴量（[08-ml-features.md](08-ml-features.md)）

- 機械学習向け数値型フィールド（走破タイム、タイム差、着差）
- 機械学習用派生フィールドの計算（interval_days、4コーナー順位率、スピード指数）
- 厩舎コメントのNLP処理
- 派生フィールド更新のスケジュール
- 機械学習用フラットビュー（mv_ml_features）

### 9. クエリパターンとVIEW（[09-queries-views.md](09-queries-views.md)）

- 基本クエリパターン（出馬表、前走データ）
- 血統データの取得（JOINなし高速取得、3代血統）
- オッズ・払戻・調教記録の取得
- 分析用VIEW定義（v_horse_previous_races、v_horse_race_sequence）
- グラフ構造分析用VIEW（GNN準備）

### 10. ETL戦略（[10-etl-strategy.md](10-etl-strategy.md)）

- JV-Data提供データの全体像（32レコード種別）
- コース情報（courses）ETL設計
- テーブル別ギャップ分析
- 外部データソース（netkeiba、競馬ブック）
- race_entries_extra ETL設計
- リスク管理

### 11. 容量計画と実装ロードマップ（[11-capacity-implementation.md](11-capacity-implementation.md)）

- 非機能要件
- 容量計画
- パーティショニング戦略
- 実装の優先順位
- データ型の推奨
- 移行計画
- 設計の要点まとめ

### 12. JV-Data仕様書との詳細対応（[12-jv-data-mapping.md](12-jv-data-mapping.md)）

- マッピングファイル（jv_data_mapping.csv）の拡張
- JV-Data仕様書との照合方法
- データ型の対応関係
- マッピングファイルの更新手順
- ベストプラクティス

---

## 命名規則

### フィールド名の統一ルール

| 規則 | 例 | 説明 |
|-----|-----|------|
| スネークケース | `horse_name`, `race_date` | 全フィールドで統一 |
| 事後情報プレフィックス | `post_time`, `post_final_position` | レース後確定情報 |
| 変更前サフィックス | `jockey_cd_before`, `track_cd_before` | 変更前の値を保持 |
| 英語名 | `jockey_cd`, `trainer_cd` | 国際的に理解しやすい名称 |

### テーブル名プレフィックスの使用方針

**基本方針**: テーブル内のコンテキストが明確な場合は、テーブル名プレフィックスを省略する。

**現状の命名規則**:

- **コンテキストが明確な場合**: テーブル名プレフィックスを省略
  - `races.year`, `races.month_day`: `races`テーブル内で`date`から自動生成されるため、コンテキストが明確
  - `race_entries.interval_days`: `race_entries`テーブル内で前走からの日数を表すため、コンテキストが明確

- **コンテキストが不明確な場合**: テーブル名プレフィックスを付与
  - `race_entries.race_date`: `races.date`から冗長化されたフィールドのため、`race_`プレフィックスを付与
  - `race_entries.race_id`: `races.race_id`を参照するため、`race_`プレフィックスを付与

**将来の改善案**:

一貫性の観点から、以下の命名規則を検討する（ただし、既存のテーブル定義を変更する場合は、マイグレーションコストを考慮する必要がある）：

```sql
-- 改善案（将来の検討事項）
-- racesテーブル
race_year VARCHAR(4) GENERATED ALWAYS AS (TO_CHAR(date, 'YYYY')) STORED,
race_month_day VARCHAR(4) GENERATED ALWAYS AS (TO_CHAR(date, 'MMDD')) STORED,

-- race_entriesテーブル
race_interval_days INTEGER,  -- 前走からの日数
```

**推奨**: 現状の命名規則は、テーブル内のコンテキストが明確であるため、実用上の問題はない。ただし、将来的にテーブル間のJOINが増える場合や、VIEWで複数テーブルを結合する場合は、テーブル名プレフィックスを付与することで一貫性が向上する。

### レースID形式（netkeiba互換）

`race_id`は**netkeiba互換の12桁形式**を採用する。

**形式**: `YYYYKKJJRRNN` (VARCHAR(12))

| 位置 | 桁数 | 内容 | JV-Data対応 | 例 |
|-----|-----|------|------------|-----|
| 1-4 | 4 | 年 | `Year` | `2026` |
| 5-6 | 2 | 競馬場コード | `JyoCd` | `06`（中山） |
| 7-8 | 2 | 回次 | `Kaiji` | `01` |
| 9-10 | 2 | 日次 | `Nichiji` | `08` |
| 11-12 | 2 | レース番号 | `RaceNum` | `01` |

**例**: `202606010801` = 2026年 中山(06) 1回(01) 8日(08) 1R(01)

**採用理由**:

- netkeibaとの互換性（外部データソースとの連携が容易）
- JV-Dataの識別子と完全対応（変換が容易）
- 視認性が高く、デバッグやログ確認が容易
- 競馬ファンにとって馴染みのある形式

### JV-Data → データベース フィールド名マッピング

**基本方針**: すべてのフィールド名を国際的に理解しやすい英語名に統一する。

#### レース情報（races）

| JV-Data（ローマ字） | データベース（英語） | 説明 |
|-------------------|-------------------|------|
| `JyoCd` | `course_cd` | 競馬場コード |
| `Kaiji` | `kai` | 回次 |
| `Nichiji` | `nichi` | 日次 |
| `RaceNum` | `race_number` | レース番号 |
| `YoubiCd` | `weekday_cd` | 曜日コード |
| `KigoCd` | `qualification_cd` | 競走記号コード |
| `JyuryoCd` | `weight_class_cd` | 重量種別コード |
| `JyusyoInfo` | `graded_race_info` | 重賞情報 |
| `Kyori` | `distance` | 距離 |
| `TrackCd` | `track_cd` | トラックコード |
| `CourseKubunCd` | `course_type_cd` | コース区分コード |
| `TenkoCd` | `weather_cd` | 天候コード |
| `BabaCd` | `track_condition_cd` | 馬場コード |
| `BabaSyuku` | `track_moisture` | 馬場状態 |
| `HassoTime` | `start_time` | 発走時刻 |
| `TorokuTosu` | `entry_count` | 登録頭数 |
| `SyussoTosu` | `starter_count` | 出走頭数 |
| `NyusenTosu` | `post_finisher_count` | 入線頭数（事後情報） |
| `LapTime` | `post_lap_time` | ラップタイム（事後情報） |
| `HaronTimeS3` | `post_first_3f_time` | 前3ハロンタイム（事後情報） |
| `HaronTimeL3` | `post_last_3f_time` | 後3ハロンタイム（事後情報） |
| `CornerInfo` | `post_corner_info` | コーナー通過順位（事後情報） |
| `RecKubun` | `post_record_type` | レコード区分（事後情報） |
| `RecTime` | `post_record_time` | レコードタイム（事後情報） |

#### 出走馬情報（race_entries）

| JV-Data（ローマ字） | データベース（英語） | 説明 |
|-------------------|-------------------|------|
| `Wakuban` | `bracket_number` | 枠番 |
| `Umaban` | `horse_number` | 馬番 |
| `UmaKigoCd` | `horse_sign_cd` | 馬記号コード |
| `KisyuCode` | `jockey_cd` | 騎手コード |
| `KisyuName` | `jockey_name` | 騎手名 |
| `MinaraiCd` | `apprentice_cd` | 見習コード |
| `ChokyosiCode` | `trainer_cd` | 調教師コード |
| `ChokyosiName` | `trainer_name` | 調教師名 |
| `BanusiCode` | `owner_cd` | 馬主コード |
| `Blinker` | `blinker` | ブリンカー使用区分 |
| `Futan` | `impost_weight` | 負担重量 |
| `Bataijyu` | `body_weight` | 馬体重 |
| `ZogenFugo` | `weight_diff_sign` | 馬体重増減符号 |
| `ZogenSa` | `weight_diff` | 馬体重増減差 |
| `IjyoCd` | `exception_cd` | 異常区分コード |
| `Odds` | `odds` | 単勝オッズ |
| `Ninki` | `popularity` | 人気順 |
| `NyusenJyuni` | `post_finish_order` | 入線順位（事後情報） |
| `KakuteiJyuni` | `post_final_position` | 確定着順（事後情報） |
| `Time` | `post_time` | 走破タイム（事後情報） |
| `ChakusaCd` | `post_margin_cd` | 着差コード（事後情報） |
| `Jyuni4c` | `post_position_4c` | 4コーナー順位（事後情報） |
| `HaronTimeL3` | `post_last_3f_time` | 後3ハロンタイム（事後情報） |

#### 馬情報（horses）

| JV-Data（ローマ字） | データベース（英語） | 説明 |
|-------------------|-------------------|------|
| `KettoNum` | `horse_cd` | 血統登録番号 |
| `Bamei` | `horse_name` | 馬名 |
| `BirthDate` | `birth_date` | 生年月日 |
| `SexCd` | `gender_cd` | 性別コード |
| `HinsyuCd` | `breed_cd` | 品種コード |
| `KeiroCd` | `coat_color_cd` | 毛色コード |
| `HansyokuNum` | `breeding_num` | 繁殖登録番号 |

#### 騎手情報（jockeys）

| JV-Data（ローマ字） | データベース（英語） | 説明 |
|-------------------|-------------------|------|
| `KisyuCode` | `jockey_cd` | 騎手コード |
| `KisyuName` | `jockey_name` | 騎手名 |
| `SikakuCd` | `license_cd` | 騎乗資格コード |
| `MinaraiCd` | `apprentice_cd` | 見習コード |
| `TozaiCd` | `region_cd` | 東西所属コード |

#### 調教師情報（trainers）

| JV-Data（ローマ字） | データベース（英語） | 説明 |
|-------------------|-------------------|------|
| `ChokyosiCode` | `trainer_cd` | 調教師コード |
| `ChokyosiName` | `trainer_name` | 調教師名 |
| `TozaiCd` | `region_cd` | 東西所属コード |

**設計方針**: JV-Dataとの対応関係を明確にしつつ、国際的に理解しやすい英語名を採用する。データ取り込み時にマッピング処理を行う。
