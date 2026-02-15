# 機械学習用特徴量

本ドキュメントでは、機械学習に活用するための数値型フィールドへの変換、派生特徴量の計算、統計マテリアライズドビュー、および分析用VIEWについて定義する。

**運用方針**: 数値変換（post_time_sec, post_time_diff_sec, post_margin_length）は **ETL 時**（パーサー / loaders/races/entries.py）で計算・投入する。派生フィールド（interval_days, post_pace_position_4c_ratio, post_speed_figure）は **データロード完了後** に `orchestration/derived_columns.py` で一括更新する。統計マテリアライズドビュー（mv_horse_statistics 等）は `refresh_all_statistics()` プロシージャで一括更新する。`post_speed_figure_nishida` はスクレイピングで外部取得する。

---

## 目次

1. [機械学習向け数値型フィールド](#1-機械学習向け数値型フィールド)
2. [機械学習用派生フィールドの計算](#2-機械学習用派生フィールドの計算)
3. [派生フィールド更新のスケジュール](#3-派生フィールド更新のスケジュール)
4. [統計マテリアライズドビュー](#4-統計マテリアライズドビュー)
5. [機械学習用フラットビュー](#5-機械学習用フラットビュー)
6. [分析用VIEW](#6-分析用view)
7. [CLI コマンド](#7-cli-コマンド)
8. [設計改善ポイントまとめ](#8-設計改善ポイントまとめ)

---

## 1. 機械学習向け数値型フィールド

JV-Dataの文字列型データを数値型に変換して保持する。

### 走破タイム（post_time → post_time_sec）

| フィールド | 型 | 説明 | 例 |
|-----------|---|------|-----|
| `post_time` | VARCHAR(4) | JV-Data元データ（分秒、「1375」= 1分37秒5） | `'1375'` |
| `post_time_sec` | DECIMAL(5, 1) | 秒単位に変換（機械学習用） | `97.5` |

**運用**: ETL 時に Python（`loaders/races/entries.py` の `_post_time_to_sec`）で変換して投入する。DB 側の UPDATE は使用しない。

```sql
-- 参考: 同等ロジックを SQL で行う場合
UPDATE race_entries
SET post_time_sec = 
    CASE 
        WHEN post_time IS NULL OR post_time = '' THEN NULL
        ELSE 
            CAST(SUBSTRING(post_time, 1, 1) AS DECIMAL) * 60 +
            CAST(SUBSTRING(post_time, 2, 2) AS DECIMAL) +
            CAST(SUBSTRING(post_time, 4, 1) AS DECIMAL) * 0.1
    END
WHERE post_time_sec IS NULL AND post_time IS NOT NULL;
```

### タイム差（post_time_diff → post_time_diff_sec）

| フィールド | 型 | 説明 | 例 |
|-----------|---|------|-----|
| `post_time_diff` | VARCHAR(4) | JV-Data元データ（秒差） | `'0003'` |
| `post_time_diff_sec` | DECIMAL(4, 1) | 秒単位に変換（機械学習用） | `0.3` |

**運用**: パーサー（`parsers/races.py`）で SE レコードのパース時に `float(raw) / 10.0` で変換し、`loaders/races/entries.py` 経由で投入する。DB 側の UPDATE は使用しない。

### 着差（post_margin_cd → post_margin_length）

JV-Data の着差コードは **3桁**（コード表 2102）である。実装は `loaders/races/entries.py` の `_POST_MARGIN_CD_TO_LENGTH` マッピングを参照すること。

| 着差コード（3桁） | 表記 | 馬身 |
|-----------|------|------|
| `'D__'` | 同着 | `0.00` |
| `'H__'` | ハナ | `0.05` |
| `'A__'` | アタマ | `0.10` |
| `'K__'` | クビ | `0.25` |
| `'_14'` | 1/4 | `0.25` |
| `'_12'` | 1/2 | `0.50` |
| `'_34'` | 3/4 | `0.75` |
| `'1__'` | 1 | `1.00` |
| `'114'` | 1 1/4 | `1.25` |
| `'112'` | 1 1/2 | `1.50` |
| `'134'` | 1 3/4 | `1.75` |
| `'2__'` | 2 | `2.00` |
| `'214'` | 2 1/4 | `2.25` |
| `'212'` | 2 1/2 | `2.50` |
| `'3__'` | 3 | `3.00` |
| `'312'` | 3 1/2 | `3.50` |
| `'4__'` | 4 | `4.00` |
| `'5__'` | 5 | `5.00` |
| `'6__'` | 6 | `6.00` |
| `'7__'` | 7 | `7.00` |
| `'734'` | 7 3/4 | `7.75` |
| `'8__'` | 8 | `8.00` |
| `'9__'` | 9 | `9.00` |
| `'Z__'` | 10 | `10.00` |
| `'T__'` | 大差 | `20.00` |

**運用**: 着差→馬身は ETL 時に Python（`loaders/races/entries.py` の `_post_margin_cd_to_length`）で変換して投入する。DB 関数は作成しない。

---

## 2. 機械学習用派生フィールドの計算

**運用**: `interval_days`, `post_pace_position_4c_ratio`, `post_speed_figure` は、データロード完了後に `orchestration/derived_columns.py`（`update_interval_days`, `update_post_pace_position_4c_ratio`, `update_post_speed_figure`）で一括更新する。CLI コマンド `refresh-derived` で実行可能。`post_speed_figure_nishida` はスクレイピングで外部取得するため、ここでは扱わない。以下は計算ロジックの定義および参考（SQL）である。

### interval_days（前走からの間隔）

**計算ロジックの詳細定義**:

`interval_days`は、前走からの休養期間（日数）を計算する。以下のルールに基づいて計算する。

1. **前走の定義**:
   - 同一馬（`horse_cd`）の、対象レース（`race_date`）より前のレースを対象とする
   - 前走としてカウントする条件:
     - `post_final_position IS NOT NULL`（完走している）
     - または `exception_cd IN ('4', '5', '6')`（競走中止・失格・落馬再騎乗）
   - 前走としてカウントしない条件:
     - `exception_cd IN ('1', '2', '3')`（出走取消・発走除外・競走除外）は前走として扱わない

2. **計算方法**:
   - 前走の`race_date`が存在する場合: `interval_days = 対象レースのrace_date - 前走のrace_date`
   - 前走が存在しない場合（デビュー戦等）: `interval_days = NULL`

3. **更新タイミング**: データロード完了後、`orchestration/derived_columns.py` の `update_interval_days` で一括計算する。

4. **実装詳細**: 相関サブクエリではなくウィンドウ関数（`MAX() FILTER(...) OVER(PARTITION BY horse_cd ORDER BY race_date ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING)`）を使用し、パフォーマンスを最適化している。`force=False`（既定）では `interval_days IS NULL` の行のみを対象とし、`force=True` で全行を再計算する。

```sql
-- 参考: 同等ロジック（derived_columns.py ではウィンドウ関数で一括計算）
WITH with_prev AS (
    SELECT horse_cd, race_date,
        MAX(race_date) FILTER (
            WHERE post_final_position IS NOT NULL
               OR exception_cd IN ('4', '5', '6')
        ) OVER (
            PARTITION BY horse_cd
            ORDER BY race_date
            ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
        ) AS prev_race_date
    FROM race_entries
)
UPDATE race_entries re
SET interval_days = (re.race_date - p.prev_race_date)::INTEGER
FROM with_prev p
WHERE re.horse_cd = p.horse_cd
  AND re.race_date = p.race_date
  AND re.interval_days IS NULL
  AND p.prev_race_date IS NOT NULL;
```

### post_pace_position_4c_ratio（4コーナー順位率）

データロード完了後、`update_post_pace_position_4c_ratio` で一括計算する。

```sql
-- 参考: 同等ロジック
UPDATE race_entries re
SET post_pace_position_4c_ratio = 
    CASE 
        WHEN post_position_4c IS NOT NULL AND r.starter_count > 1 
        THEN (post_position_4c - 1)::DECIMAL / (r.starter_count - 1)
        WHEN post_position_4c IS NOT NULL AND r.starter_count = 1
        THEN 0
        ELSE NULL
    END
FROM races r
WHERE re.race_id = r.race_id
  AND re.post_pace_position_4c_ratio IS NULL
  AND re.post_position_4c IS NOT NULL;
```

### post_speed_figure（簡易スピード指数）

データロード完了後、`update_post_speed_figure` で一括計算する。距離帯ごとの固定基準タイムと馬場状態の簡易補正で算出する簡易版である。

```sql
-- 参考: 同等ロジック
UPDATE race_entries re
SET post_speed_figure = (
    CASE 
        WHEN r.distance <= 1200 THEN 70.0
        WHEN r.distance <= 1600 THEN 95.0
        WHEN r.distance <= 2000 THEN 120.0
        WHEN r.distance <= 2400 THEN 145.0
        ELSE 170.0
    END
    - re.post_time_sec
    + (r.distance - 1600) * 0.06
    + CASE r.track_condition_cd
        WHEN '1' THEN 0
        WHEN '2' THEN -1
        WHEN '3' THEN -2
        WHEN '4' THEN -3
        ELSE 0
      END
) * -1 + 80
FROM races r
WHERE re.race_id = r.race_id
  AND re.post_speed_figure IS NULL
  AND re.post_time_sec IS NOT NULL;
```

### post_speed_figure_nishida（西田式スピード指数）

西田式スピード指数（基準タイム・馬場差・斤量補正を反映した精密版）を格納する。**内部計算ではなく、外部サイトからスクレイピングで取得する**。

**データソース**: [競馬新聞スピード指数（無料）](https://jiro8.sakura.ne.jp/)

- 過去10年以上の全レースのスピード指数を公開している
- 基準タイム・馬場差・斤量補正・距離補正が組み込まれた数値
- 詳細な計算式は [スピード指数の説明](https://jiro8.sakura.ne.jp/speed.html) を参照

**データ投入**: スクレイピングで取得し、`race_entries` に投入する。

**MLでの利用**: 前走以前の指数を特徴量として利用する。`horse_cd + race_date DESC` で前走データを取得する際に、JOINなしで直接参照できる。簡易スピード指数（`post_speed_figure`）と比較して、馬場差・斤量の補正が精密であるため、より正確な能力比較が可能である。

---

## 3. 派生フィールド更新のスケジュール

| フィールド | テーブル | 更新タイミング | 実装 |
|-----------|---------|--------------|------|
| `post_time_sec` | race_entries | ETL 投入時 | `loaders/races/entries.py` の `_post_time_to_sec` で変換して投入 |
| `post_time_diff_sec` | race_entries | ETL 投入時 | `parsers/races.py` でパース時に変換、`loaders/races/entries.py` 経由で投入 |
| `post_margin_length` | race_entries | ETL 投入時 | `loaders/races/entries.py` の `_post_margin_cd_to_length` で変換して投入 |
| `interval_days` | race_entries | データロード完了後 | `orchestration/derived_columns.py` の `update_interval_days` |
| `post_pace_position_4c_ratio` | race_entries | データロード完了後 | `orchestration/derived_columns.py` の `update_post_pace_position_4c_ratio` |
| `post_speed_figure` | race_entries | データロード完了後 | `orchestration/derived_columns.py` の `update_post_speed_figure` |
| `post_speed_figure_nishida` | race_entries | スクレイピング時 | https://jiro8.sakura.ne.jp/ から外部取得 |
| 統計マテリアライズドビュー | mv_* | 手動 / 定期実行 | `refresh_all_statistics()` プロシージャ（CLI: `refresh-statistics`） |

---

## 4. 統計マテリアライズドビュー

統計データは `race_entries` テーブルから集計し、マテリアライズドビューとして事前計算する。MV の詳細な定義（カラム一覧・ベースライン条件・SQL関数・更新プロシージャ等）は **[34-materialized-views.md](34-materialized-views.md)** を参照すること。

### MV 一覧

| MV名 | 用途 | 主要カラム |
|------|------|-----------|
| `mv_ml_features` | JSONB/配列→数値展開（レースレベル） | `race_id`, `lap_time_01`〜`10`, `grade_cd`, `start_time_minutes` |
| `mv_horse_statistics` | 馬のキャリア通算成績 | `horse_cd`, `win_rate`, `place_rate`, `show_rate` |
| `mv_jockey_statistics` | 騎手のキャリア通算成績 | `jockey_cd`, `win_rate`, `place_rate`, `show_rate` |
| `mv_trainer_statistics` | 調教師のキャリア通算成績 | `trainer_cd`, `win_rate`, `show_rate` |
| `mv_jockey_trainer_statistics` | 騎手×調教師コンビ成績 | `jockey_cd`, `trainer_cd`, `win_rate` |
| `mv_jockey_course_statistics` | 騎手別コース成績（JRA 10場） | `jockey_cd`, `course_cd`, `track_cd`, `win_rate` |
| `mv_horse_course_statistics` | 馬別コース成績（JRA 10場） | `horse_cd`, `course_cd`, `track_cd`, `distance`, `win_rate` |
| `mv_trainer_course_statistics` | 調教師別コース成績（JRA 10場） | `trainer_cd`, `course_cd`, `track_cd`, `win_rate` |
| `mv_sire_statistics` | 種牡馬の産駒成績 | `sire_cd`, `sire_name`, `win_rate`, `total_offspring` |
| `mv_sire_course_statistics` | 種牡馬コース適性（JRA 10場） | `sire_cd`, `course_cd`, `track_cd`, `distance`, `win_rate` |
| `mv_broodmare_sire_statistics` | 母父（BMS）成績 | `broodmare_sire_cd`, `broodmare_sire_name`, `win_rate` |

### SQL関数

旧 `mv_horse_statistics_recent` / `mv_jockey_statistics_period`（`CURRENT_DATE` 依存で廃止）の代替として、指定日基準の直近統計を返す SQL 関数を提供する。

| 関数名 | 用途 |
|-------|------|
| `fn_horse_recent_stats(horse_cd, base_date, days)` | 馬の指定日基準直近統計 |
| `fn_jockey_recent_stats(jockey_cd, base_date, days)` | 騎手の指定日基準直近統計 |

### 一括更新

`refresh_all_statistics()` プロシージャで全 11 MV を一括更新する。詳細は [34-materialized-views.md §5](34-materialized-views.md#5-一括更新プロシージャ) を参照。

---

## 5. 機械学習用フラットビュー

`mv_ml_features` は **レースレベル**（`races` テーブル）の JSONB / 配列カラムをフラットな数値カラムに展開する MV である。MV の詳細定義は [34-materialized-views.md §2](34-materialized-views.md#2-ml用mv-mv_ml_features) を参照。

**設計方針（スコープ）**: `race_entries`（馬単位）のデータは含まない。理由は以下のとおりである。

1. `race_entries` のカラムは大半が数値型であり、JSONB 展開の必要がない
2. レースレベルと馬レベルを 1 つの MV にまとめると、行数が `レース数 × 出走頭数` に膨大化し、リフレッシュコストが増大する
3. 馬単位の特徴量は `race_entries` から直接取得するか、`v_horse_previous_races` で前走データとして取得する設計である

**新カラム（再設計）**: `grade_cd`, `race_type`, `entry_count`, `starter_count`, `start_time_minutes`, `post_first_3f_time`, `race_last_3f_time`

**削除カラム**: `corner_1_pos`〜`corner_4_pos`（レースレベルではなく馬単位の情報であるため）、`prize_money_4th`, `prize_money_5th`（3着まで縮小）

馬単位の特徴量とレースレベルの展開を結合する場合は、以下のように JOIN する。

```sql
SELECT re.*, ml.lap_time_01, ml.lap_time_02, ml.grade_cd
FROM race_entries re
JOIN mv_ml_features ml ON re.race_id = ml.race_id
WHERE re.race_id = :race_id;
```

---

## 6. 分析用VIEW

機械学習の学習データ作成や分析に使用する標準VIEWを提供する。定義は `schemas/views.sql`、設計書は [30-views-analysis.md](30-views-analysis.md) および [31-views-graph.md](31-views-graph.md) を参照すること。

### 6-1. テーブル形式VIEW

| VIEW名 | 目的 | 主な用途 |
|--------|------|---------|
| `v_race_entries_valid` | JRA 正常出走のみフィルタ（`data_division` + `exception_cd = '0'`） | 学習データの基礎フィルタ |
| `v_horse_previous_races` | 前走データフィルタ（JRA + 取消・除外を除外、中止・失格・落馬再騎乗は含む） | 前走特徴量の生成 |
| `v_race_entries_with_pedigree` | 出馬表＋3代血統データ（JRA + プレースホルダ除外） | 血統特徴量の生成 |
| `v_horse_race_sequence` | 馬の全レース履歴をJSON配列で集約（時系列順） | Transformer / RNN 学習データ |

### 6-2. ML用ビュー（3層構造）

特徴量（レース前情報）とラベル（レース後情報）を分離した VIEW 構造である。設計書は [30-views-analysis.md §5](30-views-analysis.md#5-ml用ビュー3層構造) を参照。

| VIEW名 | 目的 | 主な用途 |
|--------|------|---------|
| `v_ml_features` | レース前情報のみ（特徴量） | 推論時の予測対象データ取得 |
| `v_ml_train_dataset` | 特徴量＋ラベル | 学習データセット |
| `v_ml_entry_all_features_legacy` | 旧 `v_ml_entry_all_features` 後方互換 | 移行期間中の互換性維持 |

### 6-3. グラフ構造VIEW（GNN準備）

Graph Neural Networks（GNN）や Embedding（Node2Vec等）の学習データ生成を支援するエッジリスト形式のVIEWである。設計書は [31-views-graph.md](31-views-graph.md) を参照すること。

| VIEW名 | エッジ種別 | 説明 |
|--------|----------|------|
| `v_graph_pedigree_edges` | 血統エッジ（sire / dam） | 馬の親子関係 |
| `v_graph_human_edges` | 人脈エッジ（affiliation / collaboration） | 騎手↔調教師の所属・共演関係 |
| `v_graph_hetero_edges` | 異質グラフエッジ（ridden_by / trained_by / raced_at） | 馬・騎手・調教師・コースの関係 |
| `v_graph_competition_edges` | 競走エッジ（beat） | 「誰が誰に勝ったか」の対戦関係 |

---

## 7. CLI コマンド

| コマンド | 説明 | 実装 |
|---------|------|------|
| `refresh-derived` | 派生カラムを一括更新 | `orchestration/derived_columns.py` の `update_derived_column` |
| `refresh-derived --target <name>` | 個別指定（`interval_days`, `post_pace_position_4c_ratio`, `post_speed_figure`, `all`） | 同上 |
| `refresh-derived --force` | 既に値がある行も再計算 | 同上 |
| `refresh-statistics` | 統計マテリアライズドビューを一括更新 | `infra/database.py` の `refresh_all_statistics` → `CALL refresh_all_statistics()` |

---

## 8. 設計改善ポイントまとめ

### race_entries の ML 向けカラム

| 改善項目 | 効果 |
|---------|------|
| `post_time_sec` (DECIMAL) | 走破タイムを秒単位で保持、そのまま特徴量に |
| `post_time_diff_sec` (DECIMAL) | タイム差を秒単位で保持、そのまま特徴量に |
| `post_margin_length` (DECIMAL) | 着差を馬身単位で保持、数値比較可能 |
| `post_speed_figure` (DECIMAL) | 簡易スピード指数を事後情報として保持（`orchestration/derived_columns.py` で一括計算） |
| `post_speed_figure_nishida` (DECIMAL) | 西田式スピード指数を事後情報として保持（外部スクレイピングで取得、https://jiro8.sakura.ne.jp/） |
| `post_pace_position_4c_ratio` (DECIMAL) | 4コーナー順位率を事後情報として保持（`orchestration/derived_columns.py` で一括計算） |
| `interval_days` (INTEGER) | 前走間隔を事前に計算して保持（`orchestration/derived_columns.py` で一括計算） |

### 統計マテリアライズドビュー

詳細は [34-materialized-views.md](34-materialized-views.md) を参照。

| 改善項目 | 効果 |
|---------|------|
| `mv_horse_statistics` | 馬のキャリア通算成績を事前集計、JOINで即時利用 |
| `mv_jockey_statistics` | 騎手の通算成績を事前集計 |
| `mv_trainer_statistics` | 調教師の通算成績を事前集計 |
| `mv_jockey_trainer_statistics` | 騎手×調教師コンビの成績を事前集計 |
| `mv_jockey_course_statistics` | 騎手のコース別成績を事前集計（JRA 10場） |
| `mv_horse_course_statistics` | 馬のコース別成績を事前集計（JRA 10場） |
| `mv_trainer_course_statistics` | 調教師のコース別成績を事前集計（JRA 10場） |
| `mv_sire_statistics` | 種牡馬の産駒成績を事前集計 |
| `mv_sire_course_statistics` | 種牡馬のコース適性を事前集計（JRA 10場） |
| `mv_broodmare_sire_statistics` | 母父（BMS）の産駒成績を事前集計 |
| `mv_ml_features` | JSONB/配列を数値カラムに展開、Pandas/LightGBM で直接読み込み可能 |
| `fn_horse_recent_stats()` | 馬の指定日基準直近統計（旧 `mv_horse_statistics_recent` の代替） |
| `fn_jockey_recent_stats()` | 騎手の指定日基準直近統計（旧 `mv_jockey_statistics_period` の代替） |

### 分析用VIEW

| 改善項目 | 効果 |
|---------|------|
| `v_race_entries_valid` | JRA データの異常データの一貫した除外 |
| `v_horse_previous_races` | 前走データ取得の標準化（JRA + `post_speed_figure_nishida` 追加） |
| `v_race_entries_with_pedigree` | 血統データの1回JOINでの取得（JRA + プレースホルダ除外） |
| `v_horse_race_sequence` | Transformer/RNN 向けの時系列JSON配列 |
| `v_ml_features` | 推論時用特徴量ビュー（レース前情報のみ） |
| `v_ml_train_dataset` | 学習データセット（特徴量＋ラベル） |
| グラフ構造VIEW（4種） | GNN / Node2Vec 向けエッジリスト（JRA フィルタ追加） |

---

## 関連ドキュメント

- [30-views-analysis.md](30-views-analysis.md): 分析用VIEW
- [31-views-graph.md](31-views-graph.md): グラフ構造VIEW（GNN準備）
- [34-materialized-views.md](34-materialized-views.md): マテリアライズドビュー・SQL関数定義
- [11-tables-races.md](11-tables-races.md): レース系テーブル定義
- [21-indexes.md](21-indexes.md): インデックス戦略（前走データ取得用インデックス等）
- [40-etl-overview.md](40-etl-overview.md): ETL データルール・SQL パターン
