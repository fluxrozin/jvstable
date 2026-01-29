# 機械学習用特徴量

本章では、機械学習に活用するための数値型フィールドへの変換、および派生特徴量の計算について記述する。

---

## 1. 機械学習向け数値型フィールド

競馬データを機械学習に活用するため、JV-Dataの文字列型データを数値型に変換して保持する。

### 1.1 走破タイム（post_time → post_time_sec）

| フィールド | 型 | 説明 | 例 |
|-----------|---|------|-----|
| `post_time` | VARCHAR(4) | JV-Data元データ（分秒、「1375」= 1分37秒5） | `'1375'` |
| `post_time_sec` | DECIMAL(5, 1) | 秒単位に変換（機械学習用） | `97.5` |

**変換ロジック**:

```sql
-- データ取り込み時の変換クエリ
UPDATE race_entries
SET post_time_sec = 
    CASE 
        WHEN post_time IS NULL OR post_time = '' THEN NULL
        ELSE 
            CAST(SUBSTRING(post_time, 1, 1) AS DECIMAL) * 60 +  -- 分 → 秒
            CAST(SUBSTRING(post_time, 2, 2) AS DECIMAL) +       -- 秒
            CAST(SUBSTRING(post_time, 4, 1) AS DECIMAL) * 0.1   -- 1/10秒
    END
WHERE post_time_sec IS NULL AND post_time IS NOT NULL;

-- 例: '1375' → 1*60 + 37 + 5*0.1 = 97.5秒
```

### 1.2 タイム差（post_time_diff → post_time_diff_sec）

| フィールド | 型 | 説明 | 例 |
|-----------|---|------|-----|
| `post_time_diff` | VARCHAR(4) | JV-Data元データ（秒差） | `'0003'` |
| `post_time_diff_sec` | DECIMAL(4, 1) | 秒単位に変換（機械学習用） | `0.3` |

**変換ロジック**:

```sql
-- データ取り込み時の変換クエリ
UPDATE race_entries
SET post_time_diff_sec = 
    CASE 
        WHEN post_time_diff IS NULL OR post_time_diff = '' THEN NULL
        ELSE 
            CAST(SUBSTRING(post_time_diff, 1, 3) AS DECIMAL) +
            CAST(SUBSTRING(post_time_diff, 4, 1) AS DECIMAL) * 0.1
    END
WHERE post_time_diff_sec IS NULL AND post_time_diff IS NOT NULL;

-- 例: '0003' → 0 + 3*0.1 = 0.3秒
```

### 1.3 着差（post_margin_cd → post_margin_length）

JV-Dataの着差コードを馬身単位の数値に変換する。

| 着差コード | 表記 | 馬身（post_margin_length） |
|-----------|------|---------------------------|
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

**変換ロジック**:

```sql
-- 着差コードから馬身への変換関数
CREATE OR REPLACE FUNCTION margin_to_length(chakusa_cd VARCHAR(3))
RETURNS DECIMAL(4, 2) AS $$
BEGIN
    RETURN CASE SUBSTRING(chakusa_cd, 1, 1)
        WHEN ' ' THEN 0.00
        WHEN 'A' THEN 0.10  -- アタマ
        WHEN 'B' THEN 0.05  -- ハナ
        WHEN 'C' THEN 0.25  -- クビ
        WHEN 'D' THEN 0.50  -- 1/2
        WHEN 'E' THEN 0.75  -- 3/4
        WHEN 'F' THEN 1.00  -- 1
        WHEN 'G' THEN 1.25  -- 1 1/4
        WHEN 'H' THEN 1.50  -- 1 1/2
        WHEN 'I' THEN 1.75  -- 1 3/4
        WHEN 'J' THEN 2.00  -- 2
        WHEN 'K' THEN 2.50  -- 2 1/2
        WHEN 'L' THEN 3.00  -- 3
        WHEN 'M' THEN 3.50  -- 3 1/2
        WHEN 'N' THEN 4.00  -- 4
        WHEN 'O' THEN 5.00  -- 5
        WHEN 'P' THEN 6.00  -- 6
        WHEN 'Q' THEN 7.00  -- 7
        WHEN 'R' THEN 8.00  -- 8
        WHEN 'S' THEN 9.00  -- 9
        WHEN 'T' THEN 10.00 -- 10
        WHEN 'U' THEN 20.00 -- 大差
        ELSE NULL
    END;
END;
$$ LANGUAGE plpgsql IMMUTABLE;

-- データ取り込み時の変換クエリ
UPDATE race_entries
SET post_margin_length = margin_to_length(post_margin_cd)
WHERE post_margin_length IS NULL AND post_margin_cd IS NOT NULL;
```

### 1.4 設計上の注意点

| 方式 | メリット | デメリット |
|-----|---------|-----------|
| **別フィールド保持** | 変換ロジックの柔軟性、インデックス可能 | ストレージ増加 |
| **Generated Column** | 自動計算、データ整合性保証 | 複雑な変換に制限あり |
| **VIEW/関数で動的変換** | ストレージ節約 | クエリ毎に計算コスト |

**推奨**: 機械学習での頻繁なアクセスを想定し、**別フィールドとして保持**を採用する。データ取り込み時にバッチで変換処理を実行する。

---

## 2. 機械学習用派生フィールドの計算

### 2.1 interval_days（前走からの間隔）

```sql
-- race_entriesにinterval_daysを計算して更新
-- 注意: 「出走した」レースのみを前走としてカウント
-- - post_final_position IS NOT NULL: 完走したレース
-- - exception_cd IN ('4', '5', '6'): 競走中止、失格、落馬再騎乗（ゲートを出た）
UPDATE race_entries re
SET interval_days = (
    SELECT re.race_date - MAX(re2.race_date)
    FROM race_entries re2
    WHERE re2.horse_cd = re.horse_cd
      AND re2.race_date < re.race_date
      AND (
          re2.post_final_position IS NOT NULL  -- 完走したレース
          OR re2.exception_cd IN ('4', '5', '6')  -- 競走中止、失格、落馬再騎乗
      )
)
WHERE interval_days IS NULL;

-- 補足: exception_cdの意味
-- '0': 異常なし（完走）
-- '1': 出走取消（前走としてカウントしない）
-- '2': 発走除外（前走としてカウントしない）
-- '3': 競走除外（前走としてカウントしない）
-- '4': 競走中止（ゲートを出たので前走としてカウント）
-- '5': 失格（ゲートを出たので前走としてカウント）
-- '6': 落馬再騎乗（ゲートを出たので前走としてカウント）
```

### 2.2 post_pace_position_4c_ratio（4コーナー順位率）

```sql
-- 4コーナー順位を出走頭数で正規化（0-1の範囲）
-- 注意: starter_count = 1（1頭立て）の場合はゼロ除算を回避
UPDATE race_entries re
SET post_pace_position_4c_ratio = 
    CASE 
        WHEN post_position_4c IS NOT NULL AND r.starter_count > 1 
        THEN (post_position_4c - 1)::DECIMAL / (r.starter_count - 1)
        WHEN post_position_4c IS NOT NULL AND r.starter_count = 1
        THEN 0  -- 1頭立ての場合は0（先頭）
        ELSE NULL
    END
FROM races r
WHERE re.race_id = r.race_id
  AND re.post_pace_position_4c_ratio IS NULL
  AND re.post_position_4c IS NOT NULL;

-- 結果: 0.0 = 先頭, 1.0 = 最後尾
```

### 2.3 post_speed_figure（スピード指数）

スピード指数は様々な計算方法があるが、基本的な計算例を示す。

```sql
-- 基本スピード指数の計算（距離と走破タイムから算出）
-- 計算式: 基準タイム - 走破タイム + 距離補正 + 馬場補正
UPDATE race_entries re
SET post_speed_figure = (
    -- 基準タイム（距離別の平均的なタイム）
    CASE 
        WHEN r.distance <= 1200 THEN 70.0  -- 短距離基準
        WHEN r.distance <= 1600 THEN 95.0  -- マイル基準
        WHEN r.distance <= 2000 THEN 120.0 -- 中距離基準
        WHEN r.distance <= 2400 THEN 145.0 -- クラシック基準
        ELSE 170.0                       -- 長距離基準
    END
    - re.post_time_sec
    + (r.distance - 1600) * 0.06  -- 距離補正
    + CASE r.track_condition_cd           -- 馬場補正
        WHEN '1' THEN 0        -- 良
        WHEN '2' THEN -1       -- 稍重
        WHEN '3' THEN -2       -- 重
        WHEN '4' THEN -3       -- 不良
        ELSE 0
      END
) * -1 + 80  -- 正規化（高いほど速い）
FROM races r
WHERE re.race_id = r.race_id
  AND re.post_speed_figure IS NULL
  AND re.post_time_sec IS NOT NULL;
```

---

## 3. (削除済み)

厩舎コメントのNLP処理は、システム設計の見直しにより除外されました。

---

## 4. 派生フィールド更新のスケジュール

| フィールド | テーブル | 更新タイミング | 更新頻度 |
|-----------|---------|--------------|---------|
| `interval_days` | race_entries | データ取り込み時 | レース登録時 |
| `post_pace_position_4c_ratio` | race_entries | 結果確定時 | レース後 |
| `post_speed_figure` | race_entries | 結果確定時 | レース後 |
| `aptitude_*` | horses_detail | 定期バッチ | 週次 |
| `stable_comment` | race_entries_extra | データ取り込み時 | レース登録時 |
| `dm_*` | race_entries | データ取り込み時 | レース登録時 |

```sql
-- 全派生フィールドを更新するストアドプロシージャ
CREATE OR REPLACE PROCEDURE update_ml_features()
LANGUAGE plpgsql AS $$
BEGIN
    -- interval_daysの更新
    -- ... (上記のUPDATE文を実行)
    
    -- post_pace_position_4c_ratioの更新
    -- ...
    
    -- post_speed_figureの更新
    -- ...
    
    -- 適性スコアの更新
    -- ...
    
    RAISE NOTICE 'ML features updated at %', NOW();
END;
$$;

-- 定期実行（週次）
-- CALL update_ml_features();
```

---

## 5. 機械学習用フラットビュー（mv_ml_features）

一般的な機械学習ライブラリ（Pandas, LightGBMなど）はJSON形式のデータを直接扱うのが苦手であるため、JSONBフィールドを数値カラムに展開（Flatten）した分析用ビューを提供する。
パフォーマンス向上のため、`MATERIALIZED VIEW`としての実装を推奨する。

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

    -- ============================================
    -- ラップタイムの展開（post_lap_time NUMERIC[]配列 -> 数値カラム）
    -- ============================================
    -- 最大18ハロン（3600m）まで対応。存在しないハロンはNULLとなる。
    -- これにより、配列処理なしで特徴量として入力可能になる。
    -- 注意: post_lap_timeはNUMERIC[]型として定義されているため、配列インデックスでアクセス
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
    r.post_lap_time[11] AS lap_time_11,
    r.post_lap_time[12] AS lap_time_12,
    r.post_lap_time[13] AS lap_time_13,
    r.post_lap_time[14] AS lap_time_14,
    r.post_lap_time[15] AS lap_time_15,
    r.post_lap_time[16] AS lap_time_16,
    r.post_lap_time[17] AS lap_time_17,
    r.post_lap_time[18] AS lap_time_18,

    -- ============================================
    -- コーナー通過順位の展開（post_corner_info JSONB配列 -> テキストカラム）
    -- ============================================
    -- 各コーナーの通過順位（例: "1-2-3"）をカラムとして保持
    r.post_corner_info->>0 AS corner_1_pos,
    r.post_corner_info->>1 AS corner_2_pos,
    r.post_corner_info->>2 AS corner_3_pos,
    r.post_corner_info->>3 AS corner_4_pos,

    -- ============================================
    -- 払い戻し情報の展開（簡易版）
    -- ============================================
    -- 1着賞金などの主要な情報を数値として切り出し
    (r.post_prize_money->>0)::bigint AS prize_money_1st,
    (r.post_prize_money->>1)::bigint AS prize_money_2nd

FROM races r
WHERE r.post_lap_time IS NOT NULL; -- データが存在するレースのみ

-- インデックス作成
CREATE UNIQUE INDEX idx_mv_ml_features_race_id ON mv_ml_features(race_id);
CREATE INDEX idx_mv_ml_features_date ON mv_ml_features(date);
```

---

## 6. 設計の改善ポイントまとめ

### 機械学習向け設計の改善ポイント

| 改善項目 | 効果 |
|---------|------|
| `post_time_sec` (DECIMAL) | 走破タイムを秒単位で保持、そのまま特徴量に |
| `post_time_diff_sec` (DECIMAL) | タイム差を秒単位で保持、そのまま特徴量に |
| `post_margin_length` (DECIMAL) | 着差を馬身単位で保持、数値比較可能 |
| `post_speed_figure` (DECIMAL) | スピード指数を事後情報として保持 |
| `post_pace_position_4c_ratio` (DECIMAL) | 4コーナー順位率を事後情報として保持 |
| `interval_days` (INTEGER) | 前走間隔を事前に計算して保持 |
| 変換関数 `margin_to_length()` | 着差コードから馬身への一貫した変換 |
