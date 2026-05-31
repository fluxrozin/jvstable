# 頻出クエリパターン

レース予測・分析において頻繁に使用される参照クエリパターンを定義する。出馬表取得、前走データ取得、血統データ取得、オッズ・調教記録の取得パターンを網羅する。

ETL（UPSERT/UPDATE）パターンは [../etl/README.md](../etl/README.md) §7、リアルタイム速報の実装 SQL は [../operations/realtime.md](../operations/realtime.md) §8.5、データ品質モニタリングは [../operations/data-quality.md](../operations/data-quality.md)、管理 UI 用クエリは [../admin-ui/README.md](../admin-ui/README.md) §11 を参照すること。

---

## 目次

1. [出馬表の取得](#1-出馬表の取得)
2. [前走データ取得](#2-前走データ取得)
3. [血統データの取得](#3-血統データの取得)
4. [オッズ・調教記録の取得](#4-オッズ調教記録の取得)
5. [VIEW・マテリアライズドビュー・ストアドプロシージャ](#5-viewマテリアライズドビューストアドプロシージャ)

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
    re.region_cd,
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
    -- マイニング情報（確定値）
    re.post_dm_type,
    re.post_dm_time,
    re.post_dm_rank,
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

> **管理 UI 出馬表**: `admin_ui/services/entries.py` の `get_race_entries()` は既定で `COALESCE(is_cancelled,false)=false` かつ `exception_cd NOT IN ('1','2','3')` を適用する（発走除外・競走除外を含むレース前離脱を除外）。取消行の確認は API クエリ `include_cancelled=1` または生テーブル参照。詳細は [../admin-ui/README.md](../admin-ui/README.md) §4.2。

**パフォーマンス特性**:

- **JOIN回数**: 1回のみ（`race_entries` → `races`）
- **インデックス使用**: `race_entries(race_id)` PK/ユニーク制約、`races(race_id)` PK
- **冗長化の効果**: `jockey_name`, `trainer_name`, `owner_name` 等が `race_entries` に冗長化されているため、マスタテーブルとの JOIN は不要

### 1.2 出馬表と血統データの結合

出馬表取得時に各馬の血統情報も同時に取得するクエリパターンである。血統データは `horses` テーブルに非正規化されているため、1回の JOIN で完結する。`v_race_entries_with_pedigree` VIEW としても定義済みである。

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
WHERE r.race_id = :race_id
ORDER BY re.horse_number;
```

**パフォーマンス特性**:

- **JOIN回数**: 2回のみ（`race_entries` → `races`, `race_entries` → `horses`）
- **非正規化の効果**: 血統データは3代まで `horses` テーブルに非正規化されているため、追加の JOIN は不要

### 1.3 出馬表と全頭の過去5走を一括取得（N+1問題対策）

`LATERAL JOIN` を使用して1クエリで全頭の前走データを取得する。JSONB 配列として集約することで、アプリケーション側での扱いも容易になる。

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
WHERE r.race_id = :race_id
ORDER BY re.horse_number;
```

**パフォーマンス特性**:

- **LATERAL JOIN の効果**: 各馬の前走データを1回のクエリで取得し、N+1問題を回避
- **インデックス使用**: `idx_race_entries_horse_date` (`horse_cd, race_date DESC`)

---

## 2. 前走データ取得

### 2.1 馬の前走データ取得

正常完走のみを対象とする標準的な前走データ取得クエリである。

```sql
-- 指定馬の前走データ（最新5走、正常完走のみ）
SELECT
    re.race_id,
    r.race_date,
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

-- パターン2: 競走中止・失格も含める（v_horse_previous_races VIEW と同等）
WHERE re.post_final_position IS NOT NULL
  AND (re.exception_cd IS NULL OR re.exception_cd IN ('0', '4', '5', '6'))

-- パターン3: 出走取消・除外を除外（最も厳格）
WHERE re.post_final_position IS NOT NULL
  AND re.is_cancelled = FALSE
  AND re.exception_cd = '0'
```

**パフォーマンス特性**:

- **インデックス使用**: `idx_race_entries_horse_date` (`horse_cd, race_date DESC`)

### 2.2 騎手の前走データ取得

```sql
-- 指定騎手の前走データ（最新5走、正常完走のみ）
SELECT
    re.race_id,
    r.race_date,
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
    r.race_date,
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
    r.race_date,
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
WHERE horse_cd = :horse_cd;
```

**パフォーマンス特性**:

- **JOIN回数**: 0回（JOIN不要）
- **実行時間**: 通常、10ms 以内で完了

### 3.2 特定種牡馬の産駒検索

```sql
-- 指定種牡馬の産駒一覧（sire_cdで直接検索）
SELECT
    horse_cd,
    horse_name,
    birth_date,
    horse_sex_cd,
    dam_name,
    dam_sire_name
FROM horses
WHERE sire_cd = :sire_cd
ORDER BY birth_date DESC;
```

**インデックス使用**: `idx_horses_sire_cd`

### 3.3 血統閉包テーブルを使用したクロス判定

```sql
-- 指定馬の5代以内のクロス（インブリード）を抽出
SELECT
    pc.ancestor_name,
    pc.generation,
    (1.0 / power(2, pc.generation)) * 100 AS blood_percentage
FROM pedigree_closure pc
WHERE pc.descendant_cd = :horse_cd
  AND pc.generation <= 5
  AND pc.ancestor_cd IN (
      SELECT ancestor_cd
      FROM pedigree_closure
      WHERE descendant_cd = :horse_cd
        AND generation <= 5
      GROUP BY ancestor_cd
      HAVING COUNT(*) >= 2
  )
ORDER BY pc.ancestor_name, pc.generation;
```

`pedigree_closure` テーブルは `CALL refresh_pedigree_closure(4)` で再構築する。世代別 INSERT で実装されている。

---

## 4. オッズ・調教記録の取得

### 4.1 単勝オッズの時系列データ取得

```sql
-- 指定レースの最新単勝オッズ（DISTINCT ONを使用）
SELECT DISTINCT ON (horse_number)
    race_id,
    horse_number,
    odds_value,
    popularity,
    data_kbn,
    announcement_timestamp
FROM odds_win_history
WHERE race_id = :race_id
ORDER BY horse_number, announcement_timestamp DESC;

-- 指定馬番の単勝オッズ推移
SELECT
    horse_number,
    odds_value,
    announcement_timestamp
FROM odds_win_history
WHERE race_id = :race_id
ORDER BY horse_number, announcement_timestamp;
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
WHERE r.race_id = :race_id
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
WHERE re.race_id = :race_id
  AND re.post_winner_info IS NOT NULL
ORDER BY re.post_final_position, winner_info->>'horse_cd';
```

---

## 5. VIEW・マテリアライズドビュー・ストアドプロシージャ

`schemas/views.sql` で定義している。

### 5.1 VIEW

| VIEW 名                              | 用途                                                                                       |
| ------------------------------------ | ------------------------------------------------------------------------------------------ |
| `v_race_entries_valid`               | JRA 正常出走のみ（`data_division` + `exception_cd = '0'`）                                 |
| `v_horse_previous_races`             | 前走として扱うべきレースのフィルタ（JRA + 取消・除外を除き、中止・失格・落馬再騎乗は含む） |
| `v_race_entries_with_pedigree`       | 出馬表 + 3代血統（JRA + プレースホルダ除外、`horses` JOIN 1回）                            |
| `v_horse_race_sequence`              | Transformer/RNN 学習用の JSONB 時系列配列                                                  |
| `v_ml_features`                      | ML 特徴量（レース前情報のみ、推論用）                                                      |
| `v_ml_train_dataset`                 | ML 学習データセット（特徴量 + ラベル）                                                     |
| ~~`v_ml_entry_all_features_legacy`~~ | 廃止済み（2026-02-17）                                                                     |
| `v_graph_pedigree_edges`             | 血統グラフエッジ（親子関係）                                                               |
| `v_graph_human_edges`                | 人脈グラフエッジ（騎手-調教師の所属・共演関係、JRA フィルタ）                              |
| `v_graph_hetero_edges`               | 異質グラフエッジ（馬-騎手-調教師-コース、JRA フィルタ）                                    |
| `v_graph_competition_edges`          | 対戦グラフエッジ（勝敗関係、JRA フィルタ）                                                 |
| `v_race_external_ids`                | 外部サイト用レースID変換（netkeiba / 競馬ブック / 西田式）                                 |

### 5.2 マテリアライズドビュー・SQL関数

詳細は [views.md](views.md) を参照。

| MV / 関数名                    | 用途                                                               |
| ------------------------------ | ------------------------------------------------------------------ |
| `mv_ml_features`               | 機械学習用フラットビュー（JSONB/配列を数値カラムに展開、JRA 10場） |
| `mv_horse_statistics`          | 馬の勝率・連対率・複勝率                                           |
| `mv_jockey_statistics`         | 騎手の勝率・連対率・複勝率                                         |
| `mv_trainer_statistics`        | 調教師の勝率・複勝率                                               |
| `mv_jockey_trainer_statistics` | 騎手×調教師コンビの勝率                                            |
| `mv_jockey_course_statistics`  | 騎手別コース成績（JRA 10場）                                       |
| `mv_horse_course_statistics`   | 馬別コース成績（JRA 10場）                                         |
| `mv_trainer_course_statistics` | 調教師別コース成績（JRA 10場）                                     |
| `mv_sire_statistics`           | 種牡馬の産駒成績                                                   |
| `mv_sire_course_statistics`    | 種牡馬コース適性（JRA 10場）                                       |
| `mv_broodmare_sire_statistics` | 母父（BMS）成績統計                                                |
| `fn_horse_recent_stats()`      | 馬の指定日基準直近統計（旧 `mv_horse_statistics_recent` 代替）     |
| `fn_jockey_recent_stats()`     | 騎手の指定日基準直近統計（旧 `mv_jockey_statistics_period` 代替）  |

### 5.3 ストアドプロシージャ

| プロシージャ                                 | 用途                                                         |
| -------------------------------------------- | ------------------------------------------------------------ |
| `refresh_all_statistics()`                   | 全 11 MV の `REFRESH MATERIALIZED VIEW CONCURRENTLY`         |
| `refresh_pedigree_closure(p_max_generation)` | 血統閉包テーブルの再構築（世代別 INSERT）                    |
| `refresh_training_record_race_ids()`         | 調教記録に `race_id` を紐付け（バッチ DISTINCT ON + UPDATE） |

---

## 関連ドキュメント

- [views.md](views.md): 分析用 VIEW（前走データ・ML用ビュー）
- [views-graph.md](views-graph.md): グラフ構造用 VIEW
- [views.md](views.md): マテリアライズドビュー・SQL関数定義
- [indexes.md](indexes.md): インデックス戦略
- [../etl/README.md](../etl/README.md): ETL データルール・SQL パターン（§7）
- [../operations/data-quality.md](../operations/data-quality.md): データ品質モニタリング SQL
- [../operations/realtime.md](../operations/realtime.md): リアルタイム速報 SQL（§8.5）
- [../admin-ui/README.md](../admin-ui/README.md): 管理 UI クエリ（§11）
