# 頻出クエリパターン

レース予測・分析において頻繁に使用されるクエリパターンを定義する。出馬表取得、前走データ取得、血統データ取得、オッズ・調教記録の取得パターンを網羅する。

---

## 目次

1. [出馬表の取得](#1-出馬表の取得)
2. [前走データ取得](#2-前走データ取得)
3. [血統データの取得](#3-血統データの取得)
4. [オッズ・払戻・調教記録の取得](#4-オッズ払戻調教記録の取得)
5. [データ品質モニタリング](#5-データ品質モニタリング)

---

## 1. 出馬表の取得

### 1.1 出馬表の取得（事前情報）

出馬表表示時に必要な全フィールドを含む標準クエリパターンである。

```sql
-- 指定レースの出馬表（事前情報のみ、標準クエリパターン）
SELECT
    -- 出走馬基本情報
    re.race_id,
    re.horse_number,
    re.bracket_number,
    re.horse_cd,
    re.horse_name,
    re.horse_sex_cd,
    re.horse_age,
    re.breed_cd,
    re.coat_color_cd,
    re.horse_symbol_cd,
    re.belonging_cd,
    -- 騎手情報
    re.jockey_cd,
    re.jockey_name,
    re.jockey_short_name,
    re.apprentice_cd,
    -- 調教師情報
    re.trainer_cd,
    re.trainer_name,
    re.trainer_short_name,
    -- 馬主情報
    re.owner_cd,
    re.owner_name,
    -- 負担重量・馬体重
    re.impost_weight,
    re.body_weight,
    re.weight_diff_sign,
    re.weight_diff,
    -- オッズ・人気
    re.odds,
    re.popularity,
    -- マイニング情報（tm_score は tm_mining_predictions を JOIN して取得）
    re.dm_type,
    re.dm_time,
    re.dm_rank,
    re.running_style_type,
    -- 装具
    re.blinker,
    -- 異常区分
    re.exception_cd,
    re.is_cancelled,
    -- レース情報（racesテーブルから）
    r.race_name,
    r.race_name_sub,
    r.distance,
    r.track_cd,
    r.course_cd,
    r.weather_cd,
    r.track_condition_cd,
    r.start_time,
    r.grade_cd,
    r.race_type_cd,
    r.weight_class_cd
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE re.race_id = :race_id
  AND re.is_cancelled = FALSE
ORDER BY re.horse_number;
```

**パフォーマンス特性**:

- **JOIN回数**: 1回のみ（`race_entries` → `races`）
- **インデックス使用状況**:
  - `idx_race_entries_race_id`: `race_entries`テーブルの取得に使用
  - `races(race_id) PRIMARY KEY`: レース情報の取得に使用
- **冗長化の効果**: `jockey_name`, `trainer_name`, `owner_name`等が冗長化されているため、マスタテーブルとのJOINは不要
- **実行時間**: 通常、100ms以内で完了（出走頭数18頭の場合）

### 1.2 出馬表と血統データの結合

出馬表取得時に各馬の血統情報も同時に取得するクエリパターンである。血統データは`horses`テーブルに非正規化されているため、1回のJOINで完結する。

```sql
-- 出馬表と各馬の3代血統情報を同時に取得
SELECT
    re.horse_number,
    re.bracket_number,
    re.horse_name,
    re.jockey_name,
    re.trainer_name,
    re.impost_weight,
    re.body_weight,
    re.odds,
    re.popularity,
    -- 血統情報（horsesテーブルから直接取得）
    h.sire_cd,
    h.sire_name,
    h.dam_cd,
    h.dam_name,
    h.dam_sire_cd,
    h.dam_sire_name,
    h.sire_sire_name,
    h.sire_dam_name,
    h.dam_dam_name,
    -- 3代血統（曾祖父母）
    h.sire_sire_sire_name,
    h.sire_sire_dam_name,
    h.sire_dam_sire_name,
    h.sire_dam_dam_name,
    h.dam_sire_sire_name,
    h.dam_sire_dam_name,
    h.dam_dam_sire_name,
    h.dam_dam_dam_name,
    r.race_name,
    r.distance,
    r.track_cd,
    r.weather_cd,
    r.track_condition_cd,
    r.start_time
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
JOIN horses h ON re.horse_cd = h.horse_cd
WHERE r.race_id = '202606010812'
ORDER BY re.horse_number;
```

**パフォーマンス特性**:

- **JOIN回数**: 2回のみ（`race_entries` → `races`, `race_entries` → `horses`）
- **非正規化の効果**: 血統データは3代まで非正規化されているため、追加のJOINは不要
- **実行時間**: 通常、1秒以内で完了（出走頭数18頭の場合）

### 1.3 出馬表と全頭の過去5走を一括取得（N+1問題対策）

`LATERAL JOIN`を使用して1クエリで全頭の前走データを取得する。JSONB配列として集約することで、アプリケーション側での扱いも容易になる。

```sql
-- 出馬表と全頭の過去5走（JSON形式）を1クエリで取得
SELECT
    re.horse_number,
    h.horse_name,
    re.jockey_name,
    re.trainer_name,
    h_history.history_data
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
JOIN horses h ON re.horse_cd = h.horse_cd
CROSS JOIN LATERAL (
    SELECT jsonb_agg(
        jsonb_build_object(
            'race_date', hist.race_date,
            'race_name', hr.race_name,
            'course_cd', hr.course_cd,
            'distance', hr.distance,
            'track_cd', hr.track_cd,
            'post_final_position', hist.post_final_position,
            'post_time', hist.post_time,
            'jockey_name', hist.jockey_name,
            'impost_weight', hist.impost_weight,
            'odds', hist.odds,
            'popularity', hist.popularity
        ) ORDER BY hist.race_date DESC
    ) AS history_data
    FROM race_entries hist
    JOIN races hr ON hist.race_id = hr.race_id
    WHERE hist.horse_cd = re.horse_cd
      AND hist.race_date < re.race_date
      AND hist.post_final_position IS NOT NULL
      AND hist.exception_cd = '0'
    ORDER BY hist.race_date DESC
    LIMIT 5
) h_history
WHERE r.race_id = '202606010812'
ORDER BY re.horse_number;
```

**パフォーマンス特性**:

- **LATERAL JOINの効果**: 各馬の前走データを1回のクエリで取得し、N+1問題を回避
- **実行時間**: 通常、2-5秒で完了（出走頭数18頭、各馬5走分の場合）

---

## 2. 前走データ取得

### 2.1 馬の前走データ取得

正常完走のみを対象とする標準的な前走データ取得クエリである。

```sql
-- 指定馬の前走データ（最新5走、正常完走のみ）
SELECT
    re.race_id,
    r.date AS race_date,
    r.course_cd,
    r.race_number,
    r.race_name,
    r.distance,
    r.track_cd,
    r.grade_cd,
    r.weather_cd,
    r.track_condition_cd,
    -- 事後情報（post_プレフィックス）
    re.post_final_position,
    re.post_time,
    re.post_time_sec,
    re.post_margin_length,
    re.post_position_4c,
    re.post_last_3f_time,
    re.post_prize_money,
    -- 事前情報
    re.jockey_name,
    re.impost_weight,
    re.body_weight,
    re.odds,
    re.popularity
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE re.horse_cd = :horse_cd
  AND re.race_date < :target_race_date
  AND re.post_final_position IS NOT NULL
  AND re.exception_cd = '0'
ORDER BY re.race_date DESC
LIMIT 5;
```

**フィルタリング条件の選択肢**:

```sql
-- パターン1: 正常完走のみ（標準・推奨）
WHERE re.post_final_position IS NOT NULL
  AND re.exception_cd = '0'

-- パターン2: 競走中止・失格も含める
WHERE re.post_final_position IS NOT NULL
  AND re.exception_cd IN ('0', '4', '5', '6')

-- パターン3: 出走取消・除外を除外（最も厳格）
WHERE re.post_final_position IS NOT NULL
  AND re.is_cancelled = FALSE
  AND re.exception_cd = '0'
```

**パフォーマンス特性**:

- **インデックス使用**: `idx_race_entries_horse_date` (`horse_cd, race_date DESC`)
- **実行時間**: 通常、100-500msで完了

### 2.2 騎手の前走データ取得

```sql
-- 指定騎手の前走データ（最新5走、正常完走のみ）
SELECT
    re.race_id,
    r.date AS race_date,
    r.course_cd,
    r.race_number,
    r.race_name,
    r.distance,
    r.track_cd,
    r.grade_cd,
    re.horse_cd,
    re.horse_name,
    re.horse_number,
    re.post_final_position,
    re.post_time,
    re.post_time_sec,
    re.post_margin_length,
    re.post_last_3f_time,
    re.impost_weight,
    re.odds,
    re.popularity
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE re.jockey_cd = :jockey_cd
  AND re.race_date < :target_race_date
  AND re.post_final_position IS NOT NULL
  AND re.exception_cd = '0'
ORDER BY re.race_date DESC
LIMIT 5;
```

**インデックス使用**: `idx_race_entries_jockey_date` (`jockey_cd, race_date DESC`)

### 2.3 調教師の前走データ取得

```sql
-- 指定調教師の前走データ（最新5走、正常完走のみ）
SELECT
    re.race_id,
    r.date AS race_date,
    r.course_cd,
    r.race_number,
    r.race_name,
    r.distance,
    r.track_cd,
    r.grade_cd,
    re.horse_cd,
    re.horse_name,
    re.horse_number,
    re.jockey_name,
    re.post_final_position,
    re.post_time,
    re.post_time_sec,
    re.post_margin_length,
    re.post_last_3f_time,
    re.impost_weight,
    re.odds,
    re.popularity
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE re.trainer_cd = :trainer_cd
  AND re.race_date < :target_race_date
  AND re.post_final_position IS NOT NULL
  AND re.exception_cd = '0'
ORDER BY re.race_date DESC
LIMIT 5;
```

**インデックス使用**: `idx_race_entries_trainer_date` (`trainer_cd, race_date DESC`)

### 2.4 馬主の前走データ取得

```sql
-- 指定馬主の前走データ（最新5走、正常完走のみ）
SELECT
    re.race_id,
    r.date AS race_date,
    r.course_cd,
    r.race_number,
    r.race_name,
    r.distance,
    r.track_cd,
    r.grade_cd,
    re.horse_cd,
    re.horse_name,
    re.horse_number,
    re.jockey_name,
    re.trainer_name,
    re.post_final_position,
    re.post_time,
    re.post_time_sec,
    re.post_margin_length,
    re.post_prize_money,
    re.odds,
    re.popularity
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE re.owner_cd = :owner_cd
  AND re.race_date < :target_race_date
  AND re.post_final_position IS NOT NULL
  AND re.exception_cd = '0'
ORDER BY re.race_date DESC
LIMIT 5;
```

**インデックス使用**: `idx_race_entries_owner_date` (`owner_cd, race_date DESC`)

### 2.5 騎手乗り替わり検出クエリ

同一馬での騎手変更（乗り替わり）を検出するクエリパターンである。

```sql
-- 全出走馬の騎手変更状況を一括取得
SELECT 
    re.race_id,
    re.horse_number,
    re.horse_name,
    re.jockey_cd AS current_jockey_cd,
    re.jockey_name AS current_jockey_name,
    prev_re.jockey_cd AS prev_jockey_cd,
    prev_re.jockey_name AS prev_jockey_name,
    CASE 
        WHEN prev_re.jockey_cd IS NULL THEN 'デビュー戦'
        WHEN prev_re.jockey_cd != re.jockey_cd THEN '乗り替わり'
        ELSE '継続騎乗'
    END AS jockey_change_type
FROM race_entries re
LEFT JOIN LATERAL (
    SELECT jockey_cd, jockey_name
    FROM race_entries prev
    WHERE prev.horse_cd = re.horse_cd
      AND prev.race_date < re.race_date
      AND prev.post_final_position IS NOT NULL
      AND prev.exception_cd = '0'
    ORDER BY prev.race_date DESC
    LIMIT 1
) prev_re ON true
WHERE re.race_id = :race_id
  AND re.is_cancelled = FALSE
ORDER BY re.horse_number;
```

---

## 3. 血統データの取得

### 3.1 3代血統の取得（JOINなし・高速）

```sql
-- 指定馬の3代血統情報（非正規化により直接取得）
SELECT
    horse_cd,
    horse_name,
    birth_date,
    horse_sex_cd,
    -- 父馬
    sire_cd, sire_name,
    -- 母馬
    dam_cd, dam_name,
    -- 祖父母（2代）
    sire_sire_name, sire_dam_name,
    dam_sire_name, dam_dam_name,
    -- 曾祖父母（3代）
    sire_sire_sire_name, sire_sire_dam_name,
    sire_dam_sire_name, sire_dam_dam_name,
    dam_sire_sire_name, dam_sire_dam_name,
    dam_dam_sire_name, dam_dam_dam_name
FROM horses
WHERE horse_cd = '1234567890';
```

**パフォーマンス特性**:

- **JOIN回数**: 0回（JOIN不要）
- **実行時間**: 通常、10ms以内で完了

### 3.2 特定種牡馬の産駒検索

```sql
-- ディープインパクト産駒の一覧（sire_cdで直接検索）
SELECT
    horse_cd,
    horse_name,
    birth_date,
    horse_sex_cd,
    dam_name,
    dam_sire_name
FROM horses
WHERE sire_cd = '2002100816'
ORDER BY birth_date DESC;
```

### 3.3 血統閉包テーブルを使用したクロス判定

```sql
-- 指定馬の5代以内のクロス（インブリード）を抽出
SELECT
    pc.ancestor_name,
    pc.generation,
    (1.0 / power(2, pc.generation)) * 100 AS blood_percentage
FROM pedigree_closure pc
WHERE pc.descendant_cd = '1234567890'
  AND pc.generation <= 5
  AND pc.ancestor_cd IN (
      SELECT ancestor_cd
      FROM pedigree_closure
      WHERE descendant_cd = '1234567890'
        AND generation <= 5
      GROUP BY ancestor_cd
      HAVING COUNT(*) >= 2
  )
ORDER BY pc.ancestor_name, pc.generation;
```

---

## 4. オッズ・払戻・調教記録の取得

### 4.1 単勝オッズの時系列データ取得

```sql
-- 指定レースの最新単勝オッズ（DISTINCT ONを使用）
SELECT DISTINCT ON (horse_numbers)
    race_id,
    horse_numbers,
    odds_value,
    popularity,
    announcement_timestamp
FROM odds_win_history
WHERE race_id = '202606010812'
ORDER BY horse_numbers, announcement_timestamp DESC;

-- 指定馬番の単勝オッズ推移
SELECT
    announcement_timestamp,
    odds_value,
    popularity
FROM odds_win_history
WHERE race_id = '202606010812'
  AND horse_numbers @> '[1]'::jsonb
ORDER BY announcement_timestamp ASC;
```

### 4.2 調教記録の取得

```sql
-- 出馬表と最新の調教記録を結合（事前情報）
SELECT
    re.race_id,
    re.horse_number,
    h.horse_name,
    re.jockey_name,
    tr.training_date,
    tr.training_time,
    tr.furlong_4_time,
    tr.lap_1_time,
    tr.lap_times,
    tr.course_type,
    tr.track_direction,
    tr.track_condition
FROM race_entries re
JOIN horses h ON re.horse_cd = h.horse_cd
LEFT JOIN LATERAL (
    SELECT *
    FROM training_records
    WHERE horse_cd = re.horse_cd
      AND training_date < re.race_date
    ORDER BY training_timestamp DESC
    LIMIT 1
) tr ON true
WHERE re.race_id = :race_id
ORDER BY re.horse_number;
```

### 4.3 レース結果の取得

```sql
-- 指定レースのレース結果（事後情報のみ）
SELECT
    re.horse_number,
    h.horse_name,
    re.post_final_position,
    re.post_time,
    re.post_margin_cd,
    re.post_prize_money,
    r.post_lap_time,
    r.post_corner_info
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
JOIN horses h ON re.horse_cd = h.horse_cd
WHERE r.race_id = '202606010812'
  AND re.post_final_position IS NOT NULL
ORDER BY re.post_final_position;
```

### 4.4 1着馬(相手馬)情報の取得

`post_winner_info`（JSONB）から1着馬(相手馬)情報を取得するクエリパターンである。

```sql
-- 1着馬(相手馬)情報の詳細取得（JSONB展開）
SELECT
    re.horse_number,
    h.horse_name,
    re.post_final_position,
    winner_info->>'horse_cd' AS winner_horse_cd,
    winner_info->>'horse_name' AS winner_horse_name
FROM race_entries re
JOIN horses h ON re.horse_cd = h.horse_cd
CROSS JOIN LATERAL jsonb_array_elements(re.post_winner_info) AS winner_info
WHERE re.race_id = '202606010812'
  AND re.post_winner_info IS NOT NULL
ORDER BY re.post_final_position, winner_info->>'horse_cd';
```

---

## 5. データ品質モニタリング

### 5.1 残留ゴースト検知

```sql
-- 残留ゴースト検知クエリ
WITH stale_stubs AS (
    SELECT 'jockeys' AS table_name, jockey_cd AS code, created_at
    FROM jockeys WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '3 days'
    UNION ALL
    SELECT 'trainers', trainer_cd, created_at
    FROM trainers WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '3 days'
    UNION ALL
    SELECT 'owners', owner_cd, created_at
    FROM owners WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '3 days'
    UNION ALL
    SELECT 'breeders', breeder_cd, created_at
    FROM breeders WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '3 days'
    UNION ALL
    SELECT 'horses', horse_cd, created_at
    FROM horses WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '3 days'
)
SELECT
    table_name,
    code AS record_cd,
    created_at,
    NOW() - created_at AS duration
FROM stale_stubs
ORDER BY created_at ASC;
```

### 5.2 race_entries.race_dateとraces.dateの整合性チェック

パーティションプルーニングの効率化のため、`race_entries`テーブルには`races`テーブルの`date`フィールドを冗長化して保持している（`race_date`）。このフィールドはパーティションキーとして使用されるため、`races.date`と完全に一致している必要がある。

```sql
-- 不整合レコードの検出
SELECT
    re.race_id,
    re.race_date AS entries_date,
    r.date AS races_date,
    COUNT(*) AS mismatch_count
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE re.race_date != r.date
GROUP BY re.race_id, re.race_date, r.date;
```

---

## 関連ドキュメント

- [30-views-analysis.md](30-views-analysis.md): 分析用VIEW（前走データ・統計）
- [31-views-graph.md](31-views-graph.md): グラフ構造用VIEW
- [21-indexes.md](21-indexes.md): インデックス戦略
