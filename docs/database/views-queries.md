# クエリパターンとVIEW

頻出のクエリパターン、分析用VIEW定義、およびグラフ構造分析用VIEWを定義する。レース予測・分析において必要となるデータ取得パターンを網羅する。

---

## 目次

1. [基本クエリパターン](#1-基本クエリパターン)
2. [血統データの取得](#2-血統データの取得)
3. [オッズ・払戻・調教記録の取得](#3-オッズ払戻調教記録の取得)
4. [分析用VIEW定義](#4-分析用view定義)
5. [グラフ構造分析用VIEW](#5-グラフ構造分析用viewgnn準備)
6. [データ品質モニタリング](#6-データ品質モニタリング)

---

## 1. 基本クエリパターン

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
    r.race_class_cd,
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
- **パフォーマンス最適化のポイント**:
  - `race_entries`テーブルの冗長化フィールドを活用することでJOINを最小化
  - `is_cancelled = FALSE`条件により、不要なレコードを早期に除外

**使用ケース**:

- 出馬表表示（レース前の情報表示）
- 出走馬一覧の取得
- レース分析の前準備

**設計のポイント**:

- `race_entries`に冗長化されたフィールド（`jockey_name`, `trainer_name`, `owner_name`等）を使用することでJOINを最小化する
- `is_cancelled = FALSE`条件により、出走取消・除外馬を除外する
- レース情報は`races`テーブルから取得する（冗長化されていない情報のみ）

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
- **インデックス使用状況**:
  - `idx_race_entries_race_id`: `race_entries`テーブルの取得に使用
  - `horses(horse_cd) PRIMARY KEY`: 血統データの取得に使用
- **非正規化の効果**: 血統データは3代まで非正規化されているため、追加のJOINは不要
- **実行時間**: 通常、1秒以内で完了（出走頭数18頭の場合）

**使用ケース**:

- 出馬表表示時に血統情報も同時に表示する場合
- 血統分析を行う前のデータ取得
- 機械学習の特徴量生成時のデータ取得
- 血統パターンに基づく予測モデルの構築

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

- **JOIN回数**: 2回（`race_entries` → `races`, `race_entries` → `horses`）+ LATERAL JOIN（各馬の前走データ取得）
- **インデックス使用状況**:
  - `idx_race_entries_race_id`: 出馬表の取得に使用
  - `idx_race_entries_horse_date`: 各馬の前走データ取得に使用（LATERAL JOIN内）
  - `horses(horse_cd) PRIMARY KEY`: 血統データの取得に使用
- **LATERAL JOINの効果**: 各馬の前走データを1回のクエリで取得し、N+1問題を回避
- **実行時間**: 通常、2-5秒で完了（出走頭数18頭、各馬5走分の場合）
- **パフォーマンス最適化のポイント**:
  - `idx_race_entries_horse_date`インデックスにより、前走データの取得が高速化
  - JSONB配列として集約することで、アプリケーション側での処理が容易になる
  - パーティションプルーニングにより、対象パーティションのみをスキャン

**使用ケース**:

- 出馬表表示時に全頭の前走データも同時に表示する場合
- レース分析の前準備（全頭の前走データを一括取得）
- 機械学習の特徴量生成時のデータ取得

### 1.4 馬の前走データ取得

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

前走データ取得時のフィルタリング条件は、用途に応じて以下の3つのパターンから選択する。

```sql
-- パターン1: 正常完走のみ（標準・推奨）
WHERE re.post_final_position IS NOT NULL
  AND re.exception_cd = '0'
```

**使用ケース**:

- 一般的な前走データ取得（最も頻繁に使用）
- 成績分析、予測モデルの学習データ作成
- ユーザー向けの前走成績表示

**理由**: 正常に完走したレースのみを対象とすることで、馬の能力を正確に評価できる。

```sql
-- パターン2: 競走中止・失格も含める
WHERE re.post_final_position IS NOT NULL
  AND re.exception_cd IN ('0', '4', '5', '6')
```

**使用ケース**:

- 馬体への負荷を考慮した分析
- 競走中止・失格の傾向分析
- リスク評価のためのデータ取得

**理由**: スタートしており、馬体に負荷がかかっているため、前走として考慮する必要がある場合に使用。

```sql
-- パターン3: 出走取消・除外を除外（最も厳格）
WHERE re.post_final_position IS NOT NULL
  AND re.is_cancelled = FALSE
  AND re.exception_cd = '0'
```

**使用ケース**:

- 厳密な成績分析
- 出走取消・除外の影響を完全に排除したい場合
- データ品質が最重要な分析

**理由**: 出走取消・除外を完全に排除することで、最も厳格な前走データを取得できる。

**推奨**: 通常の前走データ取得では**パターン1（正常完走のみ）**を使用する。これが標準パターンであり、ほとんどの用途で適切である。

**パフォーマンス特性**:

- **JOIN回数**: 1回のみ（`race_entries` → `races`）
- **インデックス使用状況**:
  - `idx_race_entries_horse_date`: 前走データの取得に使用（`horse_cd, race_date DESC`）
  - `races(race_id) PRIMARY KEY`: レース情報の取得に使用
- **パーティションプルーニング**: `race_date`によるパーティションキー検索により、対象パーティションのみをスキャン
- **実行時間**: 通常、100-500msで完了（前走5走分の場合）
- **パフォーマンス最適化のポイント**:
  - `idx_race_entries_horse_date`インデックスにより、前走データの取得が高速化
  - `race_date DESC`による降順ソートにより、最新の前走データを優先的に取得
  - パターン1（正常完走のみ）を使用することで、不要なレコードを早期に除外

**使用ケース**:

- 馬の前走成績の表示
- 成績分析、予測モデルの学習データ作成
- ユーザー向けの前走成績表示

### 1.5 騎手の前走データ取得

正常完走のみを対象とする標準的な前走データ取得クエリである。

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

**フィルタリング条件の選択肢**:

前走データ取得時のフィルタリング条件は、用途に応じて以下の3つのパターンから選択する。

```sql
-- パターン1: 正常完走のみ（標準・推奨）
WHERE re.post_final_position IS NOT NULL
  AND re.exception_cd = '0'
```

**使用ケース**:

- 一般的な前走データ取得（最も頻繁に使用）
- 成績分析、予測モデルの学習データ作成
- ユーザー向けの前走成績表示

**理由**: 正常に完走したレースのみを対象とすることで、騎手の能力を正確に評価できる。

```sql
-- パターン2: 競走中止・失格も含める
WHERE re.post_final_position IS NOT NULL
  AND re.exception_cd IN ('0', '4', '5', '6')
```

**使用ケース**:

- 馬体への負荷を考慮した分析
- 競走中止・失格の傾向分析
- リスク評価のためのデータ取得

**理由**: スタートしており、馬体に負荷がかかっているため、前走として考慮する必要がある場合に使用。

```sql
-- パターン3: 出走取消・除外を除外（最も厳格）
WHERE re.post_final_position IS NOT NULL
  AND re.is_cancelled = FALSE
  AND re.exception_cd = '0'
```

**使用ケース**:

- 厳密な成績分析
- 出走取消・除外の影響を完全に排除したい場合
- データ品質が最重要な分析

**理由**: 出走取消・除外を完全に排除することで、最も厳格な前走データを取得できる。

**推奨**: 通常の前走データ取得では**パターン1（正常完走のみ）**を使用する。これが標準パターンであり、ほとんどの用途で適切である。

**パフォーマンス特性**:

- **JOIN回数**: 1回のみ（`race_entries` → `races`）
- **インデックス使用状況**:
  - `idx_race_entries_jockey_date`: 前走データの取得に使用（`jockey_cd, race_date DESC`）
  - `races(race_id) PRIMARY KEY`: レース情報の取得に使用
- **パーティションプルーニング**: `race_date`によるパーティションキー検索により、対象パーティションのみをスキャン
- **実行時間**: 通常、100-500msで完了（前走5走分の場合）
- **パフォーマンス最適化のポイント**:
  - `idx_race_entries_jockey_date`インデックスにより、前走データの取得が高速化
  - `race_date DESC`による降順ソートにより、最新の前走データを優先的に取得
  - パターン1（正常完走のみ）を使用することで、不要なレコードを早期に除外

**使用ケース**:

- 騎手の前走成績の表示
- 成績分析、予測モデルの学習データ作成
- ユーザー向けの前走成績表示

### 1.6 調教師の前走データ取得

正常完走のみを対象とする標準的な前走データ取得クエリである。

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

**フィルタリング条件の選択肢**:

前走データ取得時のフィルタリング条件は、用途に応じて以下の3つのパターンから選択する。

```sql
-- パターン1: 正常完走のみ（標準・推奨）
WHERE re.post_final_position IS NOT NULL
  AND re.exception_cd = '0'
```

**使用ケース**:

- 一般的な前走データ取得（最も頻繁に使用）
- 成績分析、予測モデルの学習データ作成
- ユーザー向けの前走成績表示

**理由**: 正常に完走したレースのみを対象とすることで、調教師の能力を正確に評価できる。

```sql
-- パターン2: 競走中止・失格も含める
WHERE re.post_final_position IS NOT NULL
  AND re.exception_cd IN ('0', '4', '5', '6')
```

**使用ケース**:

- 馬体への負荷を考慮した分析
- 競走中止・失格の傾向分析
- リスク評価のためのデータ取得

**理由**: スタートしており、馬体に負荷がかかっているため、前走として考慮する必要がある場合に使用。

```sql
-- パターン3: 出走取消・除外を除外（最も厳格）
WHERE re.post_final_position IS NOT NULL
  AND re.is_cancelled = FALSE
  AND re.exception_cd = '0'
```

**使用ケース**:

- 厳密な成績分析
- 出走取消・除外の影響を完全に排除したい場合
- データ品質が最重要な分析

**理由**: 出走取消・除外を完全に排除することで、最も厳格な前走データを取得できる。

**推奨**: 通常の前走データ取得では**パターン1（正常完走のみ）**を使用する。これが標準パターンであり、ほとんどの用途で適切である。

**パフォーマンス特性**:

- **JOIN回数**: 1回のみ（`race_entries` → `races`）
- **インデックス使用状況**:
  - `idx_race_entries_trainer_date`: 前走データの取得に使用（`trainer_cd, race_date DESC`）
  - `races(race_id) PRIMARY KEY`: レース情報の取得に使用
- **パーティションプルーニング**: `race_date`によるパーティションキー検索により、対象パーティションのみをスキャン
- **実行時間**: 通常、100-500msで完了（前走5走分の場合）
- **パフォーマンス最適化のポイント**:
  - `idx_race_entries_trainer_date`インデックスにより、前走データの取得が高速化
  - `race_date DESC`による降順ソートにより、最新の前走データを優先的に取得
  - パターン1（正常完走のみ）を使用することで、不要なレコードを早期に除外

**使用ケース**:

- 調教師の前走成績の表示
- 成績分析、予測モデルの学習データ作成
- ユーザー向けの前走成績表示

### 1.7 馬主の前走データ取得

正常完走のみを対象とする標準的な前走データ取得クエリである。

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

**フィルタリング条件の選択肢**:

前走データ取得時のフィルタリング条件は、用途に応じて以下の3つのパターンから選択する。

```sql
-- パターン1: 正常完走のみ（標準・推奨）
WHERE re.post_final_position IS NOT NULL
  AND re.exception_cd = '0'
```

**使用ケース**:

- 一般的な前走データ取得（最も頻繁に使用）
- 成績分析、予測モデルの学習データ作成
- ユーザー向けの前走成績表示

**理由**: 正常に完走したレースのみを対象とすることで、馬主の所有馬の能力を正確に評価できる。

```sql
-- パターン2: 競走中止・失格も含める
WHERE re.post_final_position IS NOT NULL
  AND re.exception_cd IN ('0', '4', '5', '6')
```

**使用ケース**:

- 馬体への負荷を考慮した分析
- 競走中止・失格の傾向分析
- リスク評価のためのデータ取得

**理由**: スタートしており、馬体に負荷がかかっているため、前走として考慮する必要がある場合に使用。

```sql
-- パターン3: 出走取消・除外を除外（最も厳格）
WHERE re.post_final_position IS NOT NULL
  AND re.is_cancelled = FALSE
  AND re.exception_cd = '0'
```

**使用ケース**:

- 厳密な成績分析
- 出走取消・除外の影響を完全に排除したい場合
- データ品質が最重要な分析

**理由**: 出走取消・除外を完全に排除することで、最も厳格な前走データを取得できる。

**推奨**: 通常の前走データ取得では**パターン1（正常完走のみ）**を使用する。これが標準パターンであり、ほとんどの用途で適切である。

**パフォーマンス特性**:

- **JOIN回数**: 1回のみ（`race_entries` → `races`）
- **インデックス使用状況**:
  - `idx_race_entries_owner_date`: 前走データの取得に使用（`owner_cd, race_date DESC`）
  - `races(race_id) PRIMARY KEY`: レース情報の取得に使用
- **パーティションプルーニング**: `race_date`によるパーティションキー検索により、対象パーティションのみをスキャン
- **実行時間**: 通常、100-500msで完了（前走5走分の場合）
- **パフォーマンス最適化のポイント**:
  - `idx_race_entries_owner_date`インデックスにより、前走データの取得が高速化
  - `race_date DESC`による降順ソートにより、最新の前走データを優先的に取得
  - パターン1（正常完走のみ）を使用することで、不要なレコードを早期に除外

**使用ケース**:

- 馬主の所有馬の前走成績の表示
- 成績分析、予測モデルの学習データ作成
- ユーザー向けの前走成績表示

### 1.8 騎手乗り替わり検出クエリ

同一馬での騎手変更（乗り替わり）を検出するクエリパターンである。

```sql
-- 指定馬の騎手変更履歴を検出
WITH horse_race_history AS (
    SELECT 
        re.race_id,
        re.race_date,
        re.jockey_cd,
        re.jockey_name,
        LAG(re.jockey_cd) OVER (PARTITION BY re.horse_cd ORDER BY re.race_date) AS prev_jockey_cd,
        LAG(re.jockey_name) OVER (PARTITION BY re.horse_cd ORDER BY re.race_date) AS prev_jockey_name
    FROM race_entries re
    WHERE re.horse_cd = :horse_cd
      AND re.post_final_position IS NOT NULL
      AND re.exception_cd = '0'
    ORDER BY re.race_date DESC
)
SELECT 
    race_id,
    race_date,
    jockey_cd AS current_jockey_cd,
    jockey_name AS current_jockey_name,
    prev_jockey_cd,
    prev_jockey_name,
    CASE 
        WHEN prev_jockey_cd IS NULL THEN 'デビュー戦'
        WHEN prev_jockey_cd != jockey_cd THEN '乗り替わり'
        ELSE '継続騎乗'
    END AS jockey_change_type
FROM horse_race_history
WHERE prev_jockey_cd IS NOT NULL
ORDER BY race_date DESC;

-- 使用例: 全出走馬の騎手変更状況を一括取得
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

**パフォーマンス特性**:

- **JOIN回数**: 1回（`race_entries`）+ LATERAL JOIN（前走の騎手情報取得）
- **インデックス使用状況**:
  - `idx_race_entries_horse_date`: 前走データの取得に使用（LATERAL JOIN内）
  - `idx_race_entries_race_id`: 出馬表の取得に使用
- **実行時間**: 通常、200-500msで完了（出走頭数18頭の場合）

**使用ケース**:

- 騎手変更の影響分析
- 乗り替わりパターンの分析
- 予測モデルの特徴量生成

---

## 2. 血統データの取得

### 2.1 3代血統の取得（JOINなし・高速）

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
- **インデックス使用状況**:
  - `horses(horse_cd) PRIMARY KEY`: 血統データの取得に使用
- **非正規化の効果**: 血統データは3代まで非正規化されているため、追加のJOINは不要
- **実行時間**: 通常、10ms以内で完了
- **パフォーマンス最適化のポイント**:
  - 非正規化により、JOINなしで血統データを取得可能
  - 主キーによる直接検索により、高速なデータ取得を実現

**使用ケース**:

- 血統情報の表示
- 血統分析の前準備
- 機械学習の特徴量生成時のデータ取得

### 2.2 特定種牡馬の産駒検索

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

**パフォーマンス特性**:

- **JOIN回数**: 0回（JOIN不要）
- **インデックス使用状況**:
  - `idx_horses_sire_cd`: 種牡馬による産駒検索に使用（推奨インデックス）
  - `idx_horses_birth_date`: 生年月日によるソートに使用（推奨インデックス）
- **非正規化の効果**: `sire_cd`が非正規化されているため、JOINなしで産駒を検索可能
- **実行時間**: 通常、100-500msで完了（産駒数に応じて変動）
- **パフォーマンス最適化のポイント**:
  - `sire_cd`による直接検索により、高速な産駒検索を実現
  - 非正規化により、JOINなしで産駒データを取得可能

**使用ケース**:

- 特定種牡馬の産駒一覧の表示
- 種牡馬別の成績分析
- 血統分析の前準備

### 2.3 血統閉包テーブルを使用したクロス判定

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

**パフォーマンス特性**:

- **JOIN回数**: 0回（JOIN不要、サブクエリを使用）
- **インデックス使用状況**:
  - `idx_pedigree_closure_descendant`: `descendant_cd`による検索に使用（推奨インデックス）
  - `idx_pedigree_closure_ancestor`: `ancestor_cd`による検索に使用（推奨インデックス）
- **血統閉包テーブルの効果**: 事前計算された血統関係により、再帰クエリ不要で高速なクロス判定が可能
- **実行時間**: 通常、100-300msで完了（5代以内のクロス検索の場合）
- **パフォーマンス最適化のポイント**:
  - 血統閉包テーブルにより、再帰クエリ不要で高速なクロス判定を実現
  - インデックスにより、`descendant_cd`と`ancestor_cd`による検索が高速化

**使用ケース**:

- インブリード（近親交配）の判定
- 血統パターンの分析
- クロス率の計算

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
    announcement_timestamp
FROM odds_tansyo_timeseries
WHERE race_id = '202606010812'
ORDER BY horse_numbers, announcement_timestamp DESC;

-- 指定馬番の単勝オッズ推移
SELECT
    announcement_timestamp,
    odds_value,
    popularity
FROM odds_tansyo_timeseries
WHERE race_id = '202606010812'
  AND horse_numbers @> '[1]'::jsonb
ORDER BY announcement_timestamp ASC;
```

**パフォーマンス特性**:

- **JOIN回数**: 0回（JOIN不要）
- **インデックス使用状況**:
  - `idx_odds_tansyo_timeseries_race_id`: `race_id`による検索に使用
  - `idx_odds_tansyo_timeseries_horse_numbers`: JSONB GINインデックスによる`horse_numbers`検索に使用
- **DISTINCT ONの効果**: 最新のオッズデータを効率的に取得
- **実行時間**: 通常、50-200msで完了（出走頭数18頭の場合）
- **パフォーマンス最適化のポイント**:
  - GINインデックスにより、JSONB配列（`horse_numbers`）による検索が高速化
  - `DISTINCT ON`により、最新のオッズデータを効率的に取得

**使用ケース**:

- レース前のオッズ表示
- オッズ推移の分析
- 人気度の分析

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

**パフォーマンス特性**:

- **JOIN回数**: 2回（`race_entries` → `horses`）+ LATERAL JOIN（各馬の最新調教記録取得）
- **インデックス使用状況**:
  - `idx_race_entries_race_id`: 出馬表の取得に使用
  - `idx_training_records_horse_date`: 各馬の最新調教記録取得に使用（LATERAL JOIN内）
  - `horses(horse_cd) PRIMARY KEY`: 血統データの取得に使用
- **LATERAL JOINの効果**: 各馬の最新調教記録を1回のクエリで取得し、N+1問題を回避
- **実行時間**: 通常、200-500msで完了（出走頭数18頭の場合）
- **パフォーマンス最適化のポイント**:
  - `idx_training_records_horse_date`インデックスにより、最新調教記録の取得が高速化
  - LATERAL JOINにより、各馬の最新調教記録を効率的に取得

**使用ケース**:

- 出馬表表示時に最新の調教記録も同時に表示する場合
- 調教記録に基づく予測モデルの構築
- 調教パターンの分析

### 3.3 レース結果の取得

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

**パフォーマンス特性**:

- **JOIN回数**: 2回（`race_entries` → `races`, `race_entries` → `horses`）
- **インデックス使用状況**:
  - `idx_race_entries_race_id`: 出馬表の取得に使用
  - `races(race_id) PRIMARY KEY`: レース情報の取得に使用
  - `horses(horse_cd) PRIMARY KEY`: 血統データの取得に使用
- **実行時間**: 通常、100-200msで完了（出走頭数18頭の場合）
- **パフォーマンス最適化のポイント**:
  - `post_final_position IS NOT NULL`条件により、完走馬のみを対象として効率的に取得
  - `ORDER BY post_final_position`により、着順順にソート

**使用ケース**:

- レース結果の表示
- レース分析
- 成績集計

### 3.4 1着馬(相手馬)情報の取得

`post_winner_info`（JSONB）から1着馬(相手馬)情報を取得するクエリパターンである。

```sql
-- 指定レースの1着馬(相手馬)情報を取得
SELECT
    re.horse_number,
    h.horse_name,
    re.post_final_position,
    re.post_winner_horse_cd,
    re.post_winner_info,
    -- JSONBから個別の要素を取得
    jsonb_array_elements(re.post_winner_info) AS winner_info
FROM race_entries re
JOIN horses h ON re.horse_cd = h.horse_cd
WHERE re.race_id = '202606010812'
  AND re.post_winner_info IS NOT NULL
ORDER BY re.post_final_position;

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

**パフォーマンス特性**:

- **JOIN回数**: 1回（`race_entries` → `horses`）+ LATERAL JOIN（JSONB展開）
- **インデックス使用状況**:
  - `idx_race_entries_race_id`: 出馬表の取得に使用
  - `idx_race_entries_winner_info`: GINインデックスによる`post_winner_info`検索に使用
  - `horses(horse_cd) PRIMARY KEY`: 血統データの取得に使用
- **JSONB展開の効果**: `jsonb_array_elements`により、配列要素を個別の行として取得
- **実行時間**: 通常、100-200msで完了（出走頭数18頭の場合）
- **パフォーマンス最適化のポイント**:
  - GINインデックスにより、JSONB検索が高速化
  - `post_winner_horse_cd`（冗長化フィールド）により、1着馬の検索が高速化

**使用ケース**:

- 1着馬(相手馬)情報の表示
- 同着レースの分析
- レース結果の詳細分析

---

## 4. 分析用VIEW定義

### 4.1 正常な出走のみをフィルタリングするVIEW

機械学習の学習データ作成時、出走取消・除外などの異常データを除外するVIEWである。

**異常区分（exception_cd）の扱い**:

| exception_cd | 状態 | 前走扱い | 理由 |
|---|---|---|---|
| `'0'` | 異常なし | **対象** | 正常に完走している |
| `'1'` | 出走取消 | 対象外 | レースに出走していない |
| `'2'` | 発走除外 | 対象外 | レース前に除外された |
| `'3'` | 競走除外 | 対象外 | レース前に除外された |
| `'4'` | 競走中止 | **対象** | スタートしており、馬体に負荷がかかっている |
| `'5'` | 失格 | **対象** | 物理的には完走している |
| `'6'` | 落馬再騎乗 | **対象** | 完走している |

```sql
CREATE VIEW v_race_entries_valid AS
SELECT *
FROM race_entries
WHERE exception_cd = '0';

-- 使用例: 正常完走のみを対象とした前走データ取得
SELECT *
FROM v_race_entries_valid
WHERE horse_cd = :horse_cd
  AND race_date < :target_race_date
ORDER BY race_date DESC
LIMIT 5;
```

### 4.2 前走データフィルタリングVIEW

**ビジネスルール（前走の定義）**:

| 異常区分 (exception_cd) | 状態 | 前走扱い | 理由 |
|---|---|---|---|
| `0` (なし) | 正常 | **対象** | 当然、前走となる |
| `1` (出走取消) | レース前離脱 | 対象外 | 走っていないため |
| `2` (発走除外) | レース前離脱 | 対象外 | 同上 |
| `3` (競走除外) | レース前離脱 | 対象外 | 競走不成立 |
| `4` (競走中止) | レース中離脱 | **対象** | スタートしており、馬体に負荷がかかっている |
| `5` (失格) | レース後処分 | **対象** | 物理的には完走している |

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

### 4.3 出馬表+血統データ取得用VIEW

出馬表取得時に血統データも同時に取得するためのVIEWである。

```sql
CREATE VIEW v_race_entries_with_pedigree AS
SELECT
    re.*,
    h.sire_cd,
    h.sire_name,
    h.dam_cd,
    h.dam_name,
    h.dam_sire_cd,
    h.dam_sire_name,
    h.sire_sire_cd,
    h.sire_sire_name,
    h.sire_dam_cd,
    h.sire_dam_name,
    h.dam_dam_cd,
    h.dam_dam_name,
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

**パフォーマンス特性**:

- **JOIN回数**: 1回のみ（`race_entries` → `horses`）
- **インデックス使用**:
  - `idx_race_entries_race_id`: `race_id`による出馬表取得
  - `horses`テーブルの主キー（`horse_cd`）による血統データ取得
- **非正規化の効果**: 血統データは`horses`テーブルに3代まで非正規化されているため、追加のJOINは不要
- **実行時間**: 通常、1秒以内で完了（出走頭数14頭程度の場合）

**使用ケース**:

- 出馬表表示時に血統情報も同時に表示する場合
- 血統分析を行う前のデータ取得
- 機械学習の特徴量生成時のデータ取得

### 4.4 Deep Learning用シーケンスVIEW

TransformerやRNN（LSTM/GRU）などのモデル学習用に、各馬の全レース履歴を時系列順のJSON配列として集約したVIEWである。

```sql
CREATE VIEW v_horse_race_sequence AS
SELECT
    horse_cd,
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

Graph Neural Networks (GNN) やEmbedding（Node2Vec等）の学習データ生成を支援するための、エッジリスト形式のVIEW定義である。

### 5.1 血統グラフエッジ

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

### 5.2 人脈・関係グラフエッジ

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

### 5.3 異質グラフエッジ

馬、騎手、調教師、コース（環境）を含む異質グラフ（Heterogeneous Graph）のエッジリストである。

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

### 5.4 競走関係グラフエッジ

「誰が誰に勝ったか」という対戦関係（Competition Graph）のエッジリストである。データ量が膨大になるため、使用時はレース日付やグレードでフィルタリングすることを推奨する。

**想定ユースケース**:

- 対戦成績の相対評価
- 推移律による強さの推定
- グラフニューラルネットワーク（GNN）の学習データ生成

**出力サンプル**:

| source_cd | target_cd | relation_type | weight | edge_attr |
|-----------|----------|---------------|--------|-----------|
| `1234567890` | `0987654321` | `beat` | `1.0` | `{"race_id": "202606010801", "grade_cd": "A", ...}` |

```sql
CREATE VIEW v_graph_competition_edges AS
SELECT
    winner.horse_cd AS source_cd,
    loser.horse_cd AS target_cd,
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

-- 使用例: 特定期間の対戦関係を取得
SELECT * FROM v_graph_competition_edges
WHERE edge_attr->>'race_id' IN (
    SELECT race_id FROM races 
    WHERE date >= '2026-01-01' AND date < '2026-02-01'
);
```

---

## 6. データ品質モニタリング

### 6.1 残留ゴースト検知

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

### 6.2 race_entries.race_dateとraces.dateの整合性チェック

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
