# 機械学習用特徴量

本ドキュメントでは、機械学習に活用するための数値型フィールドへの変換、および派生特徴量の計算について定義する。

**運用方針**: 数値変換（post_time_sec, post_time_diff_sec, post_margin_length）および派生フィールド（interval_days, post_pace_position_4c_ratio, post_speed_figure）は、**データロード時**（日次更新または手動ロード）に Python の data_loader / loaders/races.py で計算・投入する。DB 側の関数（margin_to_length）やプロシージャ（update_ml_features）は使用しない。

---

## 目次

1. [機械学習向け数値型フィールド](#1-機械学習向け数値型フィールド)
2. [機械学習用派生フィールドの計算](#2-機械学習用派生フィールドの計算)
3. [派生フィールド更新のスケジュール](#3-派生フィールド更新のスケジュール)
4. [機械学習用フラットビュー](#4-機械学習用フラットビュー)
5. [設計改善ポイントまとめ](#5-設計改善ポイントまとめ)

---

## 1. 機械学習向け数値型フィールド

JV-Dataの文字列型データを数値型に変換して保持する。

### 走破タイム（post_time → post_time_sec）

| フィールド | 型 | 説明 | 例 |
|-----------|---|------|-----|
| `post_time` | VARCHAR(4) | JV-Data元データ（分秒、「1375」= 1分37秒5） | `'1375'` |
| `post_time_sec` | DECIMAL(5, 1) | 秒単位に変換（機械学習用） | `97.5` |

**運用**: ETL 時に Python（loaders/races.py の `_post_time_to_sec`）で変換して投入する。DB 側の UPDATE は使用しない。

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

**運用**: ETL 時に Python（jv_data_parser の SE パース結果を loaders/races.py で投入）で変換して投入する。DB 側の UPDATE は使用しない。

### 着差（post_margin_cd → post_margin_length）

| 着差コード | 表記 | 馬身 |
|-----------|------|------|
| `' '` | 同着・1着 | `0.00` |
| `'A'` | アタマ | `0.10` |
| `'B'` | ハナ | `0.05` |
| `'C'` | クビ | `0.25` |
| `'D'` | 1/2 | `0.50` |
| `'E'` | 3/4 | `0.75` |
| `'F'` | 1 | `1.00` |
| `'G'` | 1 1/4 | `1.25` |
| `'H'` | 1 1/2 | `1.50` |
| `'I'` | 1 3/4 | `1.75` |
| `'J'` | 2 | `2.00` |
| `'K'` | 2 1/2 | `2.50` |
| `'L'` | 3 | `3.00` |
| `'M'` | 3 1/2 | `3.50` |
| `'N'` | 4 | `4.00` |
| `'O'` | 5 | `5.00` |
| `'P'` | 6 | `6.00` |
| `'Q'` | 7 | `7.00` |
| `'R'` | 8 | `8.00` |
| `'S'` | 9 | `9.00` |
| `'T'` | 10 | `10.00` |
| `'U'` | 大差 | `20.00` |

**運用**: 着差→馬身は ETL 時に Python（loaders/races.py の `_post_margin_cd_to_length`）で変換して投入する。DB 関数 `margin_to_length` は作成しない。JV-Data の着差コードは 3 桁（コード表 2102）のため、実装は code_masters および loaders/races.py の `_POST_MARGIN_CD_TO_LENGTH` を参照すること。

---

## 2. 機械学習用派生フィールドの計算

**運用**: `interval_days`, `post_pace_position_4c_ratio`, `post_speed_figure` は、データロード完了後に Python の data_loader（`_update_interval_days`, `_update_post_pace_position_4c_ratio`, `_update_post_speed_figure`）で一括更新する。日次更新または手動ロードのたびに実行される。以下は計算ロジックの定義および参考（SQL）である。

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

3. **更新タイミング**: データロード完了後、data_loader の `_update_interval_days` で一括計算する。

```sql
-- 参考: 同等ロジック（data_loader ではウィンドウ関数で一括計算）
UPDATE race_entries re
SET interval_days = (
    SELECT re.race_date - MAX(re2.race_date)
    FROM race_entries re2
    WHERE re2.horse_cd = re.horse_cd
      AND re2.race_date < re.race_date
      AND (
          re2.post_final_position IS NOT NULL
          OR re2.exception_cd IN ('4', '5', '6')
      )
)
WHERE interval_days IS NULL;

-- 出走取消・除外の扱い
-- exception_cd IN ('1', '2', '3') のレースは前走としてカウントしない
-- 理由: レースに出走していないため、休養期間の計算に含めない
```

### post_pace_position_4c_ratio（4コーナー順位率）

データロード完了後、`_update_post_pace_position_4c_ratio` で一括計算する。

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

### post_speed_figure（スピード指数）

データロード完了後、`_update_post_speed_figure` で一括計算する。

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

---

## 3. 派生フィールド更新のスケジュール

派生フィールドは**データロード時**（日次更新または手動ロード）に、Python の data_loader で一括更新する。DB 側のプロシージャは使用しない。

| フィールド | テーブル | 更新タイミング | 実装 |
|-----------|---------|--------------|------|
| `post_time_sec`, `post_time_diff_sec`, `post_margin_length` | race_entries | ETL 投入時 | loaders/races.py で変換して投入 |
| `interval_days` | race_entries | データロード完了後 | data_loader._update_interval_days |
| `post_pace_position_4c_ratio` | race_entries | データロード完了後 | data_loader._update_post_pace_position_4c_ratio |
| `post_speed_figure` | race_entries | データロード完了後 | data_loader._update_post_speed_figure |
| `aptitude_*` | （廃止: horses_detail を廃止したため、必要時は horses にカラム追加または MV で集計） | — | — |

---

## 4. 機械学習用フラットビュー

一般的な機械学習ライブラリ（Pandas, LightGBMなど）はJSON形式のデータを直接扱うのが苦手であるため、JSONBフィールドを数値カラムに展開したビューを提供する。

```sql
CREATE MATERIALIZED VIEW mv_ml_features AS
SELECT
    r.race_id,
    r.date,
    r.course_cd,
    r.distance,
    r.track_cd,
    r.weather_cd,
    r.track_condition_cd,

    -- ラップタイムの展開（NUMERIC[]配列から個別カラムへ）
    r.post_lap_time[1] AS lap_time_01,
    r.post_lap_time[2] AS lap_time_02,
    r.post_lap_time[3] AS lap_time_03,
    r.post_lap_time[4] AS lap_time_04,
    r.post_lap_time[5] AS lap_time_05,
    r.post_lap_time[6] AS lap_time_06,
    r.post_lap_time[7] AS lap_time_07,
    r.post_lap_time[8] AS lap_time_08,
    r.post_lap_time[9] AS lap_time_09,
    r.post_lap_time[10] AS lap_time_10,

    -- コーナー通過順位の展開（JSONB: 実データはオブジェクト配列 {corner,syukaisu,jyuni}）
    (CASE WHEN jsonb_typeof(r.post_corner_info->0) = 'object'
          THEN (r.post_corner_info->0->>'corner')::INTEGER
          ELSE (r.post_corner_info->>0)::INTEGER END) AS corner_1_pos,
    (CASE WHEN jsonb_typeof(r.post_corner_info->1) = 'object'
          THEN (r.post_corner_info->1->>'corner')::INTEGER
          ELSE (r.post_corner_info->>1)::INTEGER END) AS corner_2_pos,
    (CASE WHEN jsonb_typeof(r.post_corner_info->2) = 'object'
          THEN (r.post_corner_info->2->>'corner')::INTEGER
          ELSE (r.post_corner_info->>2)::INTEGER END) AS corner_3_pos,
    (CASE WHEN jsonb_typeof(r.post_corner_info->3) = 'object'
          THEN (r.post_corner_info->3->>'corner')::INTEGER
          ELSE (r.post_corner_info->>3)::INTEGER END) AS corner_4_pos,

    -- 払い戻し情報の展開（JSONB配列から個別カラムへ）
    (r.post_prize_money->>0)::DECIMAL(12, 0) AS prize_money_1st,
    (r.post_prize_money->>1)::DECIMAL(12, 0) AS prize_money_2nd,
    (r.post_prize_money->>2)::DECIMAL(12, 0) AS prize_money_3rd,
    (r.post_prize_money->>3)::DECIMAL(12, 0) AS prize_money_4th,
    (r.post_prize_money->>4)::DECIMAL(12, 0) AS prize_money_5th

FROM races r
WHERE r.post_lap_time IS NOT NULL;

CREATE UNIQUE INDEX idx_mv_ml_features_race_id ON mv_ml_features(race_id);
CREATE INDEX idx_mv_ml_features_date ON mv_ml_features(date);
CREATE INDEX idx_mv_ml_features_course_date ON mv_ml_features(course_cd, date DESC);
```

**使用例**:

```sql
-- 機械学習ライブラリ（Pandas等）で直接読み込み可能
SELECT * FROM mv_ml_features
WHERE date >= '2026-01-01'
ORDER BY date DESC;
```

---

## 5. 設計改善ポイントまとめ

| 改善項目 | 効果 |
|---------|------|
| `post_time_sec` (DECIMAL) | 走破タイムを秒単位で保持、そのまま特徴量に |
| `post_time_diff_sec` (DECIMAL) | タイム差を秒単位で保持、そのまま特徴量に |
| `post_margin_length` (DECIMAL) | 着差を馬身単位で保持、数値比較可能 |
| `post_speed_figure` (DECIMAL) | スピード指数を事後情報として保持（データロード時に Python で一括計算） |
| `post_pace_position_4c_ratio` (DECIMAL) | 4コーナー順位率を事後情報として保持（データロード時に Python で一括計算） |
| `interval_days` (INTEGER) | 前走間隔を事前に計算して保持（データロード時に Python で一括計算） |
| 着差→馬身 | ETL 時に Python（_post_margin_cd_to_length）で変換して投入。DB 関数は不要 |

---

## 関連ドキュメント

- [30-views-analysis.md](30-views-analysis.md): 分析用VIEW
- [11-tables-races.md](11-tables-races.md): レース系テーブル定義
- [40-etl-overview.md](40-etl-overview.md): ETL概要
