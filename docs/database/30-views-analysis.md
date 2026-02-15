# 分析用VIEW定義

機械学習の学習データ作成や分析に使用する標準VIEWを定義する。レース予測・分析における基本的なフィルタリングやデータ取得パターンを提供する。

---

## 目次

1. [正常な出走のみをフィルタリングするVIEW](#1-正常な出走のみをフィルタリングするview)
2. [前走データフィルタリングVIEW](#2-前走データフィルタリングview)
3. [出馬表+血統データ取得用VIEW](#3-出馬表血統データ取得用view)
4. [Deep Learning用シーケンスVIEW](#4-deep-learning用シーケンスview)
5. [出走馬総合特徴量VIEW（LightGBM向け）](#5-出走馬総合特徴量viewlightgbm向け)
6. [外部サイト用レースID変換VIEW](#6-外部サイト用レースid変換view)

---

## 1. 正常な出走のみをフィルタリングするVIEW

機械学習の学習データ作成時、出走取消・除外などの異常データを除外するVIEWである。

> **⚠ 破壊的変更**: 旧定義は `exception_cd = '0'` のみでフィルタしており、地方・海外を含む全データソースを返していた。新定義では `data_division IN ('7','6')` を追加し、**JRA の確定＋速報データに限定**する。地方・海外の正常出走が必要な場合は `race_entries` テーブルを直接参照すること。

**フィルタ条件:**

| 条件 | 目的 |
|------|------|
| `data_division IN ('7', '6')` | JRA 確定＋速報データのみ（地方・海外除外） |
| `is_cancelled = false` | 出走取消を除外 |
| `exception_cd = '0'` | 異常なし（正常完走）のみ |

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
| `'7'` | 降着 | **対象** | 物理的には完走している（レース後の着順変更） |

```sql
CREATE VIEW v_race_entries_valid AS
SELECT *
FROM race_entries
WHERE data_division IN ('7', '6')
  AND is_cancelled = false
  AND exception_cd = '0';

-- 使用例: 正常完走のみを対象とした前走データ取得
SELECT *
FROM v_race_entries_valid
WHERE horse_cd = :horse_cd
  AND race_date < :target_race_date
ORDER BY race_date DESC
LIMIT 5;
```

---

## 2. 前走データフィルタリングVIEW

**ビジネスルール（前走の定義）**:

| 異常区分 (exception_cd) | 状態 | 前走扱い | 理由 |
|---|---|---|---|
| `0` (なし) | 正常 | **対象** | 当然、前走となる |
| `1` (出走取消) | レース前離脱 | 対象外 | 走っていないため |
| `2` (発走除外) | レース前離脱 | 対象外 | 同上 |
| `3` (競走除外) | レース前離脱 | 対象外 | 競走不成立 |
| `4` (競走中止) | レース中離脱 | **対象** | スタートしており、馬体に負荷がかかっている |
| `5` (失格) | レース後処分 | **対象** | 物理的には完走している |
| `6` (落馬再騎乗) | 完走 | **対象** | 落馬後に再騎乗し完走している |
| `7` (降着) | レース後の着順変更 | **対象** | 物理的には完走している |

**フィルタ条件:**

| 条件 | 目的 |
|------|------|
| `data_division IN ('7', '6')` | JRA 確定＋速報データのみ |
| `is_cancelled = false` | 出走取消を除外 |
| `exception_cd IN ('0','4','5','6','7')` | レース前離脱（取消・除外）を除き、完走・中止・失格・落馬再騎乗・降着は含む |

```sql
CREATE VIEW v_horse_previous_races AS
SELECT
    re.horse_cd,
    re.race_date,                      -- 冗長化カラム（races から同期済み）
    re.race_id,
    re.horse_number,
    r.race_name,                       -- races からのみ取得可能
    re.course_cd,                      -- 冗長化カラム
    re.distance,                       -- 冗長化カラム
    re.track_cd,                       -- 冗長化カラム
    r.grade_cd,                        -- races からのみ取得可能
    r.weather_cd,                      -- races からのみ取得可能
    re.track_condition_cd,             -- 冗長化カラム
    re.jockey_cd,
    re.impost_weight,
    re.body_weight,
    re.weight_diff,
    re.odds,
    re.popularity,
    re.interval_days,
    re.running_style_type,
    re.post_final_position,
    re.post_time_sec,
    re.post_margin_length,
    re.post_position_3c,
    re.post_position_4c,
    re.post_last_3f_time,
    re.post_speed_figure,
    re.post_speed_figure_nishida,      -- 西田式スピード指数
    re.post_pace_position_4c_ratio,
    re.exception_cd
FROM race_entries re
JOIN races r ON re.race_id = r.race_id  -- race_name, grade_cd, weather_cd のために必要
WHERE re.data_division IN ('7', '6')    -- JRA 確定＋速報のみ
  AND re.is_cancelled = false
  AND (re.exception_cd IS NULL OR re.exception_cd IN ('0', '4', '5', '6', '7'))
ORDER BY re.race_date DESC;
```

> **設計注記**: `race_date`, `course_cd`, `distance`, `track_cd`, `track_condition_cd` は `race_entries` の冗長化カラムから取得している。`races` テーブルとの JOIN は `race_name`, `grade_cd`, `weather_cd` の取得のためにのみ必要である。`post_speed_figure_nishida`（西田式スピード指数）はスクレイピングで取得した外部指数であり、`post_speed_figure` と合わせて前走分析に使用する。

---

## 3. 出馬表+血統データ取得用VIEW

出馬表取得時に血統データも同時に取得するためのVIEWである。

**フィルタ条件:**

| 条件 | 目的 |
|------|------|
| `data_division IN ('7', '6')` | JRA 確定＋速報データのみ |
| `horse_cd != '0000000000'` | プレースホルダ馬を除外 |

```sql
CREATE VIEW v_race_entries_with_pedigree AS
SELECT
    re.*,
    -- 1代目（親）
    h.sire_cd,
    h.sire_name,
    h.dam_cd,
    h.dam_name,
    h.dam_sire_cd,
    h.dam_sire_name,
    -- 2代目（祖父母）
    h.sire_sire_cd,
    h.sire_sire_name,
    h.sire_dam_cd,
    h.sire_dam_name,
    h.dam_dam_cd,
    h.dam_dam_name,
    -- 3代目（曾祖父母）: 8頭分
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
JOIN horses h ON re.horse_cd = h.horse_cd
WHERE re.data_division IN ('7', '6')    -- JRA 確定＋速報のみ
  AND re.horse_cd != '0000000000';      -- プレースホルダ除外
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

---

## 4. Deep Learning用シーケンスVIEW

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

**使用例**:

```sql
-- 特定の馬のレース履歴を取得
SELECT horse_cd, race_history
FROM v_horse_race_sequence
WHERE horse_cd = :horse_cd;

-- 全馬のレース履歴を取得（機械学習の学習データ生成時）
SELECT horse_cd, race_history
FROM v_horse_race_sequence;
```

**パフォーマンス特性**:

- **処理内容**: `v_horse_previous_races`ビューをベースに、`jsonb_agg`で各馬のレース履歴をJSON配列として集約
- **使用ケース**: Transformer、LSTM/GRU等のシーケンスモデルの学習データ生成
- **注意**: 全馬のデータを取得する場合、処理時間がかかる可能性があるため、必要に応じてフィルタリングを行う

---

## 5. ML用ビュー（3層構造）

機械学習モデルに投入する特徴量を段階的に構築する 3 層構造の VIEW である。**特徴量（レース前に利用可能な情報）とラベル（レース後に確定する情報）を明確に分離**する。

### 5-1. v_ml_features（特徴量ビュー）

レース前に利用可能な情報のみを含む。推論時（予測対象レース）に使用する。

**構成要素:**

| セクション | ソース | 説明 |
|-----------|--------|------|
| 出走馬基本情報 | `race_entries` | 馬番・枠番・斤量・馬体重・オッズ・人気・前走間隔等 |
| レースレベル特徴量 | `mv_ml_features` | ラップタイム・天候・馬場状態・グレード等 |
| 血統情報 | `horses` | 父・母・BMS・父父・品種 |
| 馬統計 | `mv_horse_statistics` | 出走数・勝率・連対率・複勝率 |
| 騎手統計 | `mv_jockey_statistics` | 出走数・勝率・連対率 |
| 調教師統計 | `mv_trainer_statistics` | 出走数・勝率・複勝率 |
| 騎手×調教師コンビ統計 | `mv_jockey_trainer_statistics` | 出走数・勝率 |
| 騎手コース統計 | `mv_jockey_course_statistics` | 出走数・勝率 |
| BMS統計 | `mv_broodmare_sire_statistics` | 出走数・勝率・複勝率・平均着順 |
| 前走1〜5 | `race_entries` LATERAL | 着順・タイム・上3F・指数・着差・距離等 |

```sql
-- 使用例: 特定レースの特徴量取得（推論時）
SELECT *
FROM v_ml_features
WHERE race_id = :race_id;
```

### 5-2. v_ml_train_dataset（学習データセットビュー）

`v_ml_features` に**ラベル**（`post_final_position`, `post_time_sec` 等の事後情報）を追加したもの。学習時に使用する。

```sql
-- 使用例: 学習データ取得（特定期間）
SELECT *
FROM v_ml_train_dataset
WHERE race_date BETWEEN '2020-01-01' AND '2025-12-31';
```

### 5-3. v_ml_entry_all_features_legacy（後方互換）

旧 `v_ml_entry_all_features` と互換性を保つビューである。`v_ml_train_dataset` のエイリアスとして定義されている。新規実装では `v_ml_features`（推論時）または `v_ml_train_dataset`（学習時）を使用すること。

**JOIN構造:**

```
race_entries re
├── JOIN mv_ml_features ml ON race_id
├── JOIN horses h ON horse_cd
├── LEFT JOIN mv_horse_statistics hs ON horse_cd
├── LEFT JOIN mv_jockey_statistics js ON jockey_cd
├── LEFT JOIN mv_trainer_statistics ts ON trainer_cd
├── LEFT JOIN mv_jockey_trainer_statistics jts ON jockey_cd + trainer_cd
├── LEFT JOIN mv_jockey_course_statistics jcs ON jockey_cd + course_cd + track_cd
├── LEFT JOIN mv_broodmare_sire_statistics bms ON dam_sire_cd
├── LEFT JOIN LATERAL p1 (前走1)
├── LEFT JOIN LATERAL p2 (前走2, p1依存)
├── LEFT JOIN LATERAL p3 (前走3, p2依存)
├── LEFT JOIN LATERAL p4 (前走4, p3依存)
└── LEFT JOIN LATERAL p5 (前走5, p4依存)
WHERE is_cancelled = FALSE AND data_division IN ('7', '6')
```

**パフォーマンス特性:**

- **統計MV**: `REFRESH MATERIALIZED VIEW CONCURRENTLY` で事前計算済み。JOIN コストは最小
- **前走LATERAL JOIN**: `idx_race_entries_horse_date` インデックスを使用し、馬ごとに高速取得
- **注意**: 全データ取得時は前走 LATERAL JOIN が支配的なコストとなる。日付範囲でのフィルタリングを推奨

---

## ビュー一覧（views.sql との対応）

| # | ビュー名 | 種別 | 設計書 | 概要 |
|---|---------|------|--------|------|
| 1 | `v_race_entries_valid` | VIEW | 本ドキュメント §1 | JRA 正常出走のみ（`data_division` + `exception_cd = '0'`） |
| 2 | `v_horse_previous_races` | VIEW | 本ドキュメント §2 | 前走データフィルタリング（JRA + 取消除外を除外） |
| 3 | `v_race_entries_with_pedigree` | VIEW | 本ドキュメント §3 | 出馬表 + 3代血統データ（JRA + プレースホルダ除外） |
| 4 | `v_horse_race_sequence` | VIEW | 本ドキュメント §4 | Deep Learning 用シーケンス |
| 5 | `v_ml_features` | VIEW | 本ドキュメント §5-1 | ML 特徴量（レース前情報のみ、推論用） |
| 6 | `v_ml_train_dataset` | VIEW | 本ドキュメント §5-2 | ML 学習データセット（特徴量 + ラベル） |
| 7 | `v_ml_entry_all_features_legacy` | VIEW | 本ドキュメント §5-3 | 旧 `v_ml_entry_all_features` の後方互換 |
| 8 | `v_graph_pedigree_edges` | VIEW | [31-views-graph.md](31-views-graph.md) §1 | 血統グラフエッジ |
| 9 | `v_graph_human_edges` | VIEW | [31-views-graph.md](31-views-graph.md) §2 | 人脈グラフエッジ |
| 10 | `v_graph_hetero_edges` | VIEW | [31-views-graph.md](31-views-graph.md) §3 | 異質グラフエッジ |
| 11 | `v_graph_competition_edges` | VIEW | [31-views-graph.md](31-views-graph.md) §4 | 競走関係グラフエッジ |
| 12 | `v_race_external_ids` | VIEW | 本ドキュメント §6 | 外部サイト用レースID変換 |

---

## 6. 外部サイト用レースID変換VIEW

各外部サイト（netkeiba、競馬ブック、競馬新聞&スピード指数）のレースID形式は JVStable の `race_id`（YYYYMMDDJJRR）とは異なるため、`races` テーブルの既存カラムから各サイトのIDを計算するビューである。スクレイピング時の正引き（`race_id` → 外部サイトID）を主な用途とする。

**対象**: JRA中央競馬のみ（`course_cd` '01'〜'10'）。地方競馬（A8, G0 等）は `round_number`/`day_number` が '00' であり外部サイトのID体系が異なるため対象外とする。

**各サイトのID形式:**

| サイト | 形式 | 桁数 | 構成 |
|---|---|---|---|
| JVStable (`race_id`) | YYYYMMDDJJRR | 12 | 年+月日+場コード+R番号 |
| netkeiba | YYYYJJKKDDRR | 12 | 年+場コード+回次+日次+R番号 |
| 競馬新聞&SI | YYJJKKDDRR | 10 | 年(下2桁)+場コード+回次+日次+R番号 |
| 競馬ブック | YYYYKKPPDDRR | 12 | 年+回次+KB場コード+日次+R番号 |

**競馬ブックの場コード対応表:**

| JV-Data course_cd | 競馬場 | 競馬ブック場コード |
|---|---|---|
| 01 | 札幌 | 08 |
| 02 | 函館 | 09 |
| 03 | 福島 | 06 |
| 04 | 新潟 | 07 |
| 05 | 東京 | 04 |
| 06 | 中山 | 05 |
| 07 | 中京 | 02 |
| 08 | 京都 | 00 |
| 09 | 阪神 | 01 |
| 10 | 小倉 | 03 |

```sql
DROP VIEW IF EXISTS v_race_external_ids;
CREATE VIEW v_race_external_ids AS
SELECT
    race_id,
    race_date,
    -- netkeiba形式: YYYY + 場コード + 回次 + 日次 + R番号（12桁）
    year || course_cd || round_number || day_number
        || LPAD(race_number::text, 2, '0')
        AS netkeiba_race_id,
    -- 競馬新聞&スピード指数形式: YY + 場コード + 回次 + 日次 + R番号（10桁）
    RIGHT(year, 2) || course_cd || round_number || day_number
        || LPAD(race_number::text, 2, '0')
        AS nishida_race_id,
    -- 競馬ブック形式: YYYY + 回次 + KB場コード + 日次 + R番号（12桁）
    year || round_number
        || CASE course_cd
            WHEN '01' THEN '08'  -- 札幌
            WHEN '02' THEN '09'  -- 函館
            WHEN '03' THEN '06'  -- 福島
            WHEN '04' THEN '07'  -- 新潟
            WHEN '05' THEN '04'  -- 東京
            WHEN '06' THEN '05'  -- 中山
            WHEN '07' THEN '02'  -- 中京
            WHEN '08' THEN '00'  -- 京都
            WHEN '09' THEN '01'  -- 阪神
            WHEN '10' THEN '03'  -- 小倉
            ELSE NULL
           END
        || day_number || LPAD(race_number::text, 2, '0')
        AS keibabook_race_id
FROM races
WHERE course_cd IN ('01','02','03','04','05','06','07','08','09','10')
  AND status <> 'CANCELLED';
```

**フィルタ済みの内容:**

- **JRA中央競馬のみ**: `course_cd` '01'〜'10'。地方競馬（A8, G0 等）は `round_number`/`day_number` が '00' で外部サイトのID体系が異なるため除外
- **CANCELLED 除外**: 順延元の中止レコードを除外し、1外部ID = 1レコードを保証。CANCELLED レコードの情報が必要な場合は `races` テーブルを直接参照すること

**使用例:**

```sql
-- 正引き: race_id → 各サイトID
SELECT * FROM v_race_external_ids WHERE race_id = '202602100512';

-- 逆引き: netkeiba形式 → race_id
SELECT race_id FROM v_race_external_ids
WHERE netkeiba_race_id = '202605010412';

-- 特定日の全レースの外部ID一覧
SELECT race_id, netkeiba_race_id, keibabook_race_id, nishida_race_id
FROM v_race_external_ids
WHERE race_date = '2026-02-10';
```

**利用箇所:**

| モジュール | 用途 | 使用カラム |
|---|---|---|
| `cli/scrape.py` | 談話対象レースの取得・競馬ブック URL 構築 | `keibabook_race_id` |
| `cli/scrape.py` | netkeiba レース名の逆引き保存 | `netkeiba_race_id` |
| `cli/realtime.py` | netkeiba 形式 → JVRTOpen key 変換 | `netkeiba_race_id` → `race_id` |
| `api.py` | オンデマンドリアルタイム取得の ID 変換 | `netkeiba_race_id` → `race_id` |

**パフォーマンス特性:**

- `races` テーブルのみを参照する軽量なビューである（JOIN なし）
- 正引きは `race_id` の主キーインデックスが使用される
- 逆引きは `uk_races_unique` ユニーク制約（`year`, `month_day`, `course_cd`, `round_number`, `day_number`, `race_number`）が利用可能であるが、ビューの計算列に対して直接インデックスは効かないため、頻繁な逆引きが必要な場合はカラム分解による直接検索を推奨する

---

## 関連ドキュメント

- [31-views-graph.md](31-views-graph.md): グラフ構造用VIEW（血統・人間関係・競争グラフ）
- [34-materialized-views.md](34-materialized-views.md): マテリアライズドビュー・SQL関数定義
- [32-query-patterns.md](32-query-patterns.md): 頻出クエリパターン
- [50-ml-features.md](50-ml-features.md): 機械学習向け特徴量
