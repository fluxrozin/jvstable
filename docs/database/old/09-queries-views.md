# クエリパターンとVIEW

本章では、頻出のクエリパターン、分析用VIEW定義、およびグラフ構造分析用VIEWについて記述する。

---

## 1. 基本クエリパターン

### 1.1 出馬表の取得（事前情報）

**標準的な出馬表取得クエリ**。出馬表表示時に必要な全フィールドを含む。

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
    re.horse_sign_cd,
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
    -- マイニング情報
    re.dm_type,
    re.dm_time,
    re.tm_score,
    re.dm_error_plus,
    re.dm_error_minus,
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
    r.race_name_bracket,
    r.distance,
    r.track_cd,
    r.course_cd,
    r.weather_cd,
    r.track_condition_cd,
    r.start_time,
    r.grade_cd,
    r.race_class_cd,
    r.weight_class_cd
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE re.race_id = :race_id
  AND re.is_cancelled = FALSE  -- 取消・除外馬を除外
ORDER BY re.horse_number;
```

**設計のポイント**:

- `race_entries`に冗長化されたフィールド（`jockey_name`, `trainer_name`, `owner_name`等）を使用することで、JOINを最小化
- `is_cancelled = FALSE`条件により、出走取消・除外馬を除外
- レース情報は`races`テーブルから取得（冗長化されていない情報のみ）

### 1.2 出馬表と血統データの結合例

出馬表取得時に各馬の血統情報も同時に取得するクエリパターン。
血統データは`horses`テーブルに非正規化されているため、JOINは必要だが、血統情報の取得は1回のJOINで完結する。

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
    -- 血統情報（horsesテーブルから直接取得、JOIN不要で血統情報のみ取得可能）
    h.sire_cd,
    h.sire_name,           -- 父馬名
    h.dam_cd,
    h.dam_name,            -- 母馬名
    h.dam_sire_cd,
    h.dam_sire_name,       -- 母父（BMS: ブルードメアサイアー）
    h.sire_sire_name,      -- 父父
    h.sire_dam_name,       -- 父母
    h.dam_dam_name,        -- 母母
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

**設計のポイント**:

- 血統データは`horses`テーブルに非正規化されているため、`race_entries`と`horses`を1回JOINするだけで、3代血統まで取得可能
- 馬名（`sire_name`, `dam_name`等）も非正規化されているため、追加のJOINは不要
- 出馬表取得時に血統情報も同時に取得することで、アプリケーション側での追加クエリを回避

### 1.2.1 出馬表+全頭の血統データを一括取得（標準クエリパターン）

アプリケーションで最も頻繁に使用されるクエリパターン。出馬表と全頭の血統データを1回のクエリで取得する。

```sql
-- 出馬表+全頭の血統データを一括取得（N+1問題を回避）
SELECT
    re.race_id,
    re.horse_number,
    re.bracket_number,
    re.horse_cd,
    re.horse_name,
    re.jockey_cd,
    re.jockey_name,
    re.trainer_cd,
    re.trainer_name,
    re.impost_weight,
    re.body_weight,
    re.odds,
    re.popularity,
    -- 血統データ（horsesテーブルから直接取得）
    h.sire_cd, h.sire_name,           -- 父馬
    h.dam_cd, h.dam_name,             -- 母馬
    h.dam_sire_cd, h.dam_sire_name,   -- 母父（BMS: ブルードメアサイアー）
    h.sire_sire_name,                 -- 父父
    h.sire_dam_name,                  -- 父母
    h.dam_dam_name,                   -- 母母
    -- 3代血統（曾祖父母）
    h.sire_sire_sire_name, h.sire_sire_dam_name,
    h.sire_dam_sire_name, h.sire_dam_dam_name,
    h.dam_sire_sire_name, h.dam_sire_dam_name,
    h.dam_dam_sire_name, h.dam_dam_dam_name,
    -- レース情報
    r.race_name,
    r.distance,
    r.track_cd,
    r.weather_cd,
    r.track_condition_cd,
    r.start_time
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
JOIN horses h ON re.horse_cd = h.horse_cd
WHERE re.race_id = '202606010812'
ORDER BY re.horse_number;
```

**パフォーマンス特性**:

- JOINは2回のみ（`races`と`horses`）
- 血統データは非正規化されているため、追加のJOINは不要
- インデックス`idx_race_entries_race_id`により、`race_entries`の取得が高速
- インデックス`idx_horses_name`により、`horses`の取得が高速

### 1.3 出馬表と全頭の過去5走を一括取得（N+1問題対策）

通常の出馬表取得後に各馬の過去走を取得するとN+1問題が発生するため、`LATERAL JOIN`を使用して1クエリで取得する。
JSONB配列として集約することで、アプリケーション側での扱いも容易になる。

**重要**: このクエリパターンは、出馬表表示時に各馬の前走データを同時に表示するアプリケーションで必須である。

```sql
-- 出馬表と全頭の過去5走（JSON形式）を1クエリで取得
SELECT
    re.horse_number,
    h.horse_name,
    re.jockey_name,
    re.trainer_name,
    -- 過去5走データをJSON配列として取得
    h_history.history_data
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
JOIN horses h ON re.horse_cd = h.horse_cd
-- LATERAL JOINで各馬の過去走を取得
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
      AND hist.race_date < re.race_date -- 当該レース以前
      -- 標準的なフィルタリング条件: 正常完走のみ
      AND hist.post_final_position IS NOT NULL
      AND hist.exception_cd = '0'  -- 0:正常
    ORDER BY hist.race_date DESC
    LIMIT 5
) h_history
WHERE r.race_id = '202606010812'
ORDER BY re.horse_number;
```

**パフォーマンス特性**:

- `LATERAL JOIN`により、各馬の前走データを1回のクエリで取得
- インデックス`idx_race_entries_horse_date`により、前走データの取得が高速
- JSONB配列として集約することで、アプリケーション側での処理が容易

**注意事項**:

- `post_final_position IS NOT NULL`条件により、出走取消・除外などの異常データを除外
- 前走データは`race_date`の降順で取得されるため、最新の前走が配列の先頭に来る

### 1.4 馬の前走データ取得

**標準的な前走データ取得クエリ**。正常完走のみを対象とする。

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
    -- 事前情報（プレフィックスなし）
    re.jockey_name,
    re.impost_weight,
    re.body_weight,
    re.odds,
    re.popularity
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE re.horse_cd = :horse_cd
  AND re.race_date < :target_race_date  -- 指定レースより前
  -- 標準的なフィルタリング条件: 正常完走のみ
  AND re.post_final_position IS NOT NULL
  AND re.exception_cd = '0'  -- 0:正常
ORDER BY re.race_date DESC
LIMIT 5;
```

**フィルタリング条件の選択肢**:

```sql
-- パターン1: 正常完走のみ（推奨、標準）
WHERE re.post_final_position IS NOT NULL
  AND re.exception_cd = '0'

-- パターン2: 競走中止・失格も含める（v_horse_previous_racesの基準）
WHERE re.post_final_position IS NOT NULL
  AND re.exception_cd IN ('0', '4', '5', '6')
  -- '0': 正常, '4': 競走中止, '5': 失格, '6': 落馬再騎乗

-- パターン3: 出走取消・除外を除外（最も厳格）
WHERE re.post_final_position IS NOT NULL
  AND re.is_cancelled = FALSE
  AND re.exception_cd = '0'
```

**ベストプラクティス**:

- 通常の前走データ取得では**パターン1（正常完走のみ）**を使用する
- 機械学習の学習データ作成時は、用途に応じて適切なパターンを選択する

### 1.5 騎手の前走データ取得

**標準的な騎手の前走データ取得クエリ**。正常完走のみを対象とする。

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
    -- 馬情報（race_entriesから直接取得、JOIN回避）
    re.horse_cd,
    re.horse_name,
    re.horse_number,
    -- 事後情報（post_プレフィックス）
    re.post_final_position,
    re.post_time,
    re.post_time_sec,
    re.post_margin_length,
    re.post_last_3f_time,
    -- 事前情報（プレフィックスなし）
    re.impost_weight,
    re.odds,
    re.popularity
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE re.jockey_cd = :jockey_cd
  AND re.race_date < :target_race_date  -- 指定レースより前
  -- 標準的なフィルタリング条件: 正常完走のみ
  AND re.post_final_position IS NOT NULL
  AND re.exception_cd = '0'  -- 0:正常
ORDER BY re.race_date DESC
LIMIT 5;
```

### 1.6 調教師の前走データ取得

**標準的な調教師の前走データ取得クエリ**。正常完走のみを対象とする。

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
    -- 馬情報（race_entriesから直接取得、JOIN回避）
    re.horse_cd,
    re.horse_name,
    re.horse_number,
    re.jockey_name,
    -- 事後情報（post_プレフィックス）
    re.post_final_position,
    re.post_time,
    re.post_time_sec,
    re.post_margin_length,
    re.post_last_3f_time,
    -- 事前情報（プレフィックスなし）
    re.impost_weight,
    re.odds,
    re.popularity
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE re.trainer_cd = :trainer_cd
  AND re.race_date < :target_race_date  -- 指定レースより前
  -- 標準的なフィルタリング条件: 正常完走のみ
  AND re.post_final_position IS NOT NULL
  AND re.exception_cd = '0'  -- 0:正常
ORDER BY re.race_date DESC
LIMIT 5;
```

### 1.7 馬主の前走データ取得

**標準的な馬主の前走データ取得クエリ**。正常完走のみを対象とする。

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
    -- 馬情報（race_entriesから直接取得、JOIN回避）
    re.horse_cd,
    re.horse_name,
    re.horse_number,
    re.jockey_name,
    re.trainer_name,
    -- 事後情報（post_プレフィックス）
    re.post_final_position,
    re.post_time,
    re.post_time_sec,
    re.post_margin_length,
    re.post_prize_money,
    re.post_added_money,
    -- 事前情報（プレフィックスなし）
    re.odds,
    re.popularity
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE re.owner_cd = :owner_cd
  AND re.race_date < :target_race_date  -- 指定レースより前
  -- 標準的なフィルタリング条件: 正常完走のみ
  AND re.post_final_position IS NOT NULL
  AND re.exception_cd = '0'  -- 0:正常
ORDER BY re.race_date DESC
LIMIT 5;
```

---

## 2. 血統データの取得

### 2.1 3代血統の取得（JOINなし・高速）

```sql
-- 指定馬の3代血統情報（非正規化により直接取得）
SELECT
    horse_cd,
    horse_name,
    birth_date,
    gender_cd,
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

### 2.2 特定種牡馬の産駒検索

```sql
-- ディープインパクト産駒の一覧（sire_cdで直接検索）
SELECT
    horse_cd,
    horse_name,
    birth_date,
    gender_cd,
    dam_name,
    dam_sire_name
FROM horses
WHERE sire_cd = '2002100816'  -- ディープインパクトの血統登録番号
ORDER BY birth_date DESC;
```

### 2.3 血統閉包テーブルを使用したクロス判定

```sql
-- 指定馬の5代以内のクロス（インブリード）を抽出
SELECT
    pc.ancestor_name,
    pc.generation,
    (1.0 / power(2, pc.generation)) * 100 AS blood_percentage  -- 血量（%）
FROM pedigree_closure pc
WHERE pc.descendant_cd = '1234567890'
  AND pc.generation <= 5
  -- 複数回出現する祖先のみ抽出（クロス判定）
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

## 3. オッズ・払戻・調教記録の取得

### 3.1 単勝オッズの時系列データ取得

```sql
-- 指定レースの最新単勝オッズ（DISTINCT ONを使用）
SELECT DISTINCT ON (horse_numbers)
    race_id,
    horse_numbers,
    odds_value,
    popularity,
    happyo_timestamp
FROM odds_tansyo_timeseries
WHERE race_id = '202606010812'
ORDER BY horse_numbers, happyo_timestamp DESC;

-- 指定馬番の単勝オッズ推移
SELECT
    happyo_timestamp,
    odds_value,
    popularity
FROM odds_tansyo_timeseries
WHERE race_id = '202606010812'
  AND horse_numbers @> '[1]'::jsonb  -- 1番馬を含む
ORDER BY happyo_timestamp ASC;
```

### 3.2 調教記録の取得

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
    tr.lap_times,        -- JSONB配列
    tr.course_type,
    tr.track_direction,
    tr.baba_condition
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

### 3.3 レース結果の取得

```sql
-- 指定レースのレース結果（事後情報のみ、post_プレフィックス付きフィールド）
SELECT
    re.horse_number,
    h.horse_name,
    re.post_final_position,
    re.post_time,
    re.post_margin_cd,
    re.post_prize_money,
    re.post_added_money,
    r.post_lap_time,
    r.post_corner_info
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
JOIN horses h ON re.horse_cd = h.horse_cd
WHERE r.race_id = 202606010812
  AND re.post_final_position IS NOT NULL  -- レース結果が確定している
ORDER BY re.post_final_position;
```

---

## 4. 分析用VIEW定義

### 4.1 正常な出走のみをフィルタリングするVIEW（v_race_entries_valid）

機械学習の学習データ作成時、出走取消・除外などの異常データを含めるとノイズになるため、正常な出走のみをフィルタリングするVIEWを提供する。
常にこのVIEWを使用することで、WHERE句の指定漏れによる事故を防ぐ。

```sql
CREATE VIEW v_race_entries_valid AS
SELECT
    *
FROM race_entries
WHERE exception_cd = '0';  -- 0:正常 のみ抽出
```

### 4.2 前走データフィルタリングVIEW（v_horse_previous_races）

**ビジネスルール（前走の定義）**:

| 異常区分 (exception_cd) | 状態 | 前走扱い | 理由 |
|---|---|---|---|
| `0` (なし) | 正常 | **対象** | 当然、前走となる。 |
| `1` (出走取消) | レース前離脱 | 対象外 | 走っていないため。 |
| `2` (発走除外) | レース前離脱 | 対象外 | 同上。 |
| `3` (競走除外) | レース前離脱 | 対象外 | 競走不成立。 |
| `4` (競走中止) | レース中離脱 | **対象** | スタートしており、馬体に負荷がかかっている。 |
| `5` (失格) | レース後処分 | **対象** | 物理的には完走している。 |

```sql
CREATE VIEW v_horse_previous_races AS
SELECT
    re.horse_cd,
    r.date AS race_date,
    re.race_id,
    re.horse_number,
    r.race_name,
    r.course_cd,
    r.distance,
    r.track_cd,
    r.grade_cd,
    r.weather_cd,
    r.track_condition_cd,
    re.jockey_cd,
    re.impost_weight,
    re.body_weight,
    re.weight_diff,
    re.odds,
    re.popularity,
    re.post_final_position,
    re.post_time_sec,
    re.post_margin_length,
    re.post_position_3c,
    re.post_position_4c,
    re.post_last_3f_time,
    re.exception_cd
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE (re.exception_cd IS NULL OR re.exception_cd IN ('0', '4', '5', '6'))
ORDER BY r.date DESC;
```

### 4.3 出馬表+血統データ取得用VIEW（v_race_entries_with_pedigree）

出馬表取得時に血統データも同時に取得するためのVIEW。N+1問題を回避し、1回のクエリで全頭の血統データを取得可能。

```sql
CREATE VIEW v_race_entries_with_pedigree AS
SELECT
    re.*,
    -- 血統データ（horsesテーブルから直接取得）
    h.sire_cd,
    h.sire_name,           -- 父馬名
    h.dam_cd,
    h.dam_name,            -- 母馬名
    h.dam_sire_cd,
    h.dam_sire_name,       -- 母父（BMS: ブルードメアサイアー）
    -- 2代血統（祖父母）
    h.sire_sire_cd,
    h.sire_sire_name,      -- 父父
    h.sire_dam_cd,
    h.sire_dam_name,       -- 父母
    h.dam_dam_cd,
    h.dam_dam_name,        -- 母母
    -- 3代血統（曾祖父母）
    h.sire_sire_sire_cd,
    h.sire_sire_sire_name,
    h.sire_sire_dam_cd,
    h.sire_sire_dam_name,
    h.sire_dam_sire_cd,
    h.sire_dam_sire_name,
    h.sire_dam_dam_cd,
    h.sire_dam_dam_name,
    h.dam_sire_sire_cd,
    h.dam_sire_sire_name,
    h.dam_sire_dam_cd,
    h.dam_sire_dam_name,
    h.dam_dam_sire_cd,
    h.dam_dam_sire_name,
    h.dam_dam_dam_cd,
    h.dam_dam_dam_name
FROM race_entries re
JOIN horses h ON re.horse_cd = h.horse_cd;
```

**使用例**:

```sql
-- 出馬表+血統データを一括取得
SELECT *
FROM v_race_entries_with_pedigree
WHERE race_id = :race_id
  AND is_cancelled = FALSE
ORDER BY horse_number;
```

**設計のポイント**:

- `horses`テーブルに3代血統まで非正規化されているため、1回のJOINで全血統情報を取得可能
- VIEWを使用することで、アプリケーション側でのクエリを簡素化
- インデックス`idx_race_entries_race_id`と`idx_horses_name`により、高速な取得が可能

### 4.4 Deep Learning用シーケンスVIEW（v_horse_race_sequence）

TransformerやRNN（LSTM/GRU）などのモデル学習用に、各馬の全レース履歴を時系列順のJSON配列として集約したVIEWである。

```sql
CREATE VIEW v_horse_race_sequence AS
SELECT
    horse_cd,
    -- 全レース履歴を時系列順にJSON配列化
    jsonb_agg(
        jsonb_build_object(
            'race_date', race_date,
            'race_id', race_id,
            'course_cd', course_cd,
            'distance', distance,
            'track_cd', track_cd,
            'grade_cd', grade_cd,
            'weather_cd', weather_cd,
            'track_condition_cd', track_condition_cd,
            'jockey_cd', jockey_cd,
            'impost_weight', impost_weight,
            'body_weight', body_weight,
            'weight_diff', weight_diff,
            'odds', odds,
            'popularity', popularity,
            'post_final_position', post_final_position,
            'post_time_sec', post_time_sec,
            'post_margin_length', post_margin_length,
            'post_position_3c', post_position_3c,
            'post_position_4c', post_position_4c,
            'post_last_3f_time', post_last_3f_time
        ) ORDER BY race_date ASC
    ) AS race_history
FROM v_horse_previous_races
GROUP BY horse_cd;
```

---

## 5. グラフ構造分析用VIEW（GNN準備）

Graph Neural Networks (GNN) やEmbedding（Node2Vec等）の学習データ生成を支援するための、エッジリスト形式のVIEW定義。

### 5.1 血統グラフエッジ（v_graph_pedigree_edges）

馬の親子関係をエッジリストとして抽出する。

```sql
CREATE VIEW v_graph_pedigree_edges AS
-- 父馬との関係
SELECT
    horse_cd AS source_cd,
    sire_cd AS target_cd,
    'sire' AS relation_type,
    1.0 AS weight
FROM horses
WHERE sire_cd IS NOT NULL

UNION ALL

-- 母馬との関係
SELECT
    horse_cd AS source_cd,
    dam_cd AS target_cd,
    'dam' AS relation_type,
    1.0 AS weight
FROM horses
WHERE dam_cd IS NOT NULL;
```

### 5.2 人脈・関係グラフエッジ（v_graph_human_edges）

騎手、調教師、馬主の間の関係性をエッジリストとして抽出する。

```sql
CREATE VIEW v_graph_human_edges AS
-- 騎手の所属関係（Jockey -> Trainer）
SELECT
    jockey_cd AS source_cd,
    'jockey' AS source_type,
    trainer_cd AS target_cd,
    'trainer' AS target_type,
    'affiliation' AS relation_type,
    1.0 AS weight
FROM jockeys
WHERE trainer_cd IS NOT NULL

UNION ALL

-- 騎手と調教師の共演関係（Collaboration: レースでの騎乗回数を重みとする）
SELECT
    jockey_cd AS source_cd,
    'jockey' AS source_type,
    trainer_cd AS target_cd,
    'trainer' AS target_type,
    'collaboration' AS relation_type,
    COUNT(*)::numeric AS weight
FROM race_entries
WHERE jockey_cd IS NOT NULL AND trainer_cd IS NOT NULL
GROUP BY jockey_cd, trainer_cd;
```

### 5.3 異質グラフエッジ（v_graph_hetero_edges）

馬、騎手、調教師、コース（環境）を含む異質グラフ（Heterogeneous Graph）のエッジリスト。

```sql
CREATE VIEW v_graph_hetero_edges AS
-- 1. Horse --[ridden_by]--> Jockey
SELECT
    horse_cd AS source_cd,
    'horse' AS source_type,
    jockey_cd AS target_cd,
    'jockey' AS target_type,
    'ridden_by' AS relation_type,
    COUNT(*)::numeric AS weight,
    NULL AS edge_attr
FROM race_entries
WHERE jockey_cd IS NOT NULL
GROUP BY horse_cd, jockey_cd

UNION ALL

-- 2. Horse --[trained_by]--> Trainer
SELECT
    horse_cd AS source_cd,
    'horse' AS source_type,
    trainer_cd AS target_cd,
    'trainer' AS target_type,
    'trained_by' AS relation_type,
    COUNT(*)::numeric AS weight,
    NULL AS edge_attr
FROM race_entries
WHERE trainer_cd IS NOT NULL
GROUP BY horse_cd, trainer_cd

UNION ALL

-- 3. Horse --[raced_at]--> Course
SELECT
    re.horse_cd AS source_cd,
    'horse' AS source_type,
    r.course_cd || '-' || r.track_cd || '-' || r.distance AS target_cd,
    'course' AS target_type,
    'raced_at' AS relation_type,
    COUNT(*)::numeric AS weight,
    jsonb_build_object(
        'best_pos', MIN(re.post_final_position),
        'avg_pos', AVG(re.post_final_position)
    ) AS edge_attr
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE re.post_final_position IS NOT NULL
GROUP BY re.horse_cd, r.course_cd, r.track_cd, r.distance;
```

### 5.4 競走関係グラフエッジ（v_graph_competition_edges）

「誰が誰に勝ったか」という対戦関係（Competition Graph）のエッジリスト。
※データ量が膨大になるため、使用時はレース日付やグレードでフィルタリングすることを推奨。

```sql
CREATE VIEW v_graph_competition_edges AS
SELECT
    winner.horse_cd AS source_cd,      -- 勝った馬（または先着した馬）
    loser.horse_cd AS target_cd,       -- 負けた馬
    'beat' AS relation_type,
    (loser.post_final_position - winner.post_final_position)::numeric AS weight,
    jsonb_build_object(
        'race_id', winner.race_id,
        'grade_cd', r.grade_cd,
        'track_condition_cd', r.track_condition_cd,
        'margin', winner.post_margin_length,
        'winner_weight', winner.impost_weight,
        'loser_weight', loser.impost_weight
    ) AS edge_attr
FROM race_entries winner
JOIN race_entries loser ON winner.race_id = loser.race_id
    AND winner.post_final_position < loser.post_final_position
JOIN races r ON winner.race_id = r.race_id
WHERE winner.post_final_position IS NOT NULL
  AND loser.post_final_position IS NOT NULL;
```

---

## 6. データ品質モニタリング

### 6.1 残留ゴースト検知

```sql
-- 残留ゴースト検知クエリ
-- 3日以上経過したスタブレコードを全マスタから抽出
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

### 6.2 race_entries.race_dateとraces.dateの整合性チェック

パーティションプルーニングの効率化のため、`race_entries`テーブルには`races`テーブルの`date`フィールドを冗長化して保持している（`race_date`）。
このフィールドはパーティションキーとして使用されるため、`races.date`と完全に一致している必要がある。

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
