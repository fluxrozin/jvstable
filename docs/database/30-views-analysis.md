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
WHERE exception_cd = '0';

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
    re.post_pace_position_4c_ratio,
    re.exception_cd
FROM race_entries re
JOIN races r ON re.race_id = r.race_id  -- race_name, grade_cd, weather_cd のために必要
WHERE (re.exception_cd IS NULL OR re.exception_cd IN ('0', '4', '5', '6', '7'))
ORDER BY re.race_date DESC;
```

> **設計注記**: `race_date`, `course_cd`, `distance`, `track_cd`, `track_condition_cd` は `race_entries` の冗長化カラムから取得している。`races` テーブルとの JOIN は `race_name`, `grade_cd`, `weather_cd` の取得のためにのみ必要である。

---

## 3. 出馬表+血統データ取得用VIEW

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

## 5. 出走馬総合特徴量VIEW（LightGBM向け）

出走馬の基本情報・統計・血統・レースレベル特徴量・前走5走フラット展開を1クエリで取得可能にする統合VIEWである。LightGBM等の勾配ブースティングモデルに直接投入可能なフラットDataFrameを生成する。

**構成要素:**

| セクション | ソース | カラム数 | 説明 |
|-----------|--------|---------|------|
| 出走馬基本情報 | `race_entries` | 27 | 基本情報＋事後情報＋冗長カラム |
| レースレベル特徴量 | `mv_ml_features` | 6 | 天候・ラップタイム |
| 血統情報 | `horses` | 5 | 父・母・BMS・父父・品種 |
| 馬統計 | `mv_horse_statistics` | 4 | 出走数・勝率・連対率・複勝率 |
| 騎手統計 | `mv_jockey_statistics` | 3 | 出走数・勝率・連対率 |
| 調教師統計 | `mv_trainer_statistics` | 3 | 出走数・勝率・複勝率 |
| 騎手×調教師コンビ統計 | `mv_jockey_trainer_statistics` | 2 | 出走数・勝率 |
| 騎手コース統計 | `mv_jockey_course_statistics` | 2 | 出走数・勝率 |
| BMS統計 | `mv_broodmare_sire_statistics` | 4 | 出走数・勝率・複勝率・平均着順 |
| 前走1（最新） | `race_entries` LATERAL | 12 | 着順・タイム・上3F・指数・着差・オッズ・人気・距離・トラック・馬場・斤量・間隔 |
| 前走2 | `race_entries` LATERAL | 7 | 着順・タイム・上3F・指数・距離・トラック・間隔 |
| 前走3〜5 | `race_entries` LATERAL | 各3 | 着順・タイム・指数 |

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
WHERE is_cancelled = FALSE
```

**使用例:**

```sql
-- LightGBM用学習データ取得（特定期間）
SELECT *
FROM v_ml_entry_all_features
WHERE race_date BETWEEN '2020-01-01' AND '2025-12-31';

-- 特定レースの全出走馬の特徴量取得（推論時）
SELECT *
FROM v_ml_entry_all_features
WHERE race_id = :race_id;
```

**パフォーマンス特性:**

- **統計MV**: `REFRESH MATERIALIZED VIEW CONCURRENTLY` で事前計算済み。JOIN コストは最小
- **前走LATERAL JOIN**: `idx_race_entries_horse_date` インデックスを使用し、馬ごとに高速取得
- **注意**: 全データ取得時は前走 LATERAL JOIN が支配的なコストとなる。日付範囲でのフィルタリングを推奨

---

## ビュー一覧（views.sql との対応）

| # | ビュー名 | 種別 | 設計書 | 概要 |
|---|---------|------|--------|------|
| 1 | `v_race_entries_valid` | VIEW | 本ドキュメント §1 | 正常出走（`exception_cd = '0'`）のみ |
| 2 | `v_horse_previous_races` | VIEW | 本ドキュメント §2 | 前走データフィルタリング |
| 3 | `v_race_entries_with_pedigree` | VIEW | 本ドキュメント §3 | 出馬表 + 血統データ |
| 4 | `v_horse_race_sequence` | VIEW | 本ドキュメント §4 | Deep Learning 用シーケンス |
| 5 | `v_ml_entry_all_features` | VIEW | 本ドキュメント §5 | LightGBM 用出走馬総合特徴量 |
| 6 | `v_graph_pedigree_edges` | VIEW | [31-views-graph.md](31-views-graph.md) §1 | 血統グラフエッジ |
| 7 | `v_graph_human_edges` | VIEW | [31-views-graph.md](31-views-graph.md) §2 | 人脈グラフエッジ |
| 8 | `v_graph_hetero_edges` | VIEW | [31-views-graph.md](31-views-graph.md) §3 | 異質グラフエッジ |
| 9 | `v_graph_competition_edges` | VIEW | [31-views-graph.md](31-views-graph.md) §4 | 競走関係グラフエッジ |
| 10 | `v_race_external_ids` | VIEW | 本ドキュメント §6 | 外部サイト用レースID変換 |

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
- [32-query-patterns.md](32-query-patterns.md): 頻出クエリパターン
- [50-ml-features.md](50-ml-features.md): 機械学習向け特徴量・マテリアライズドビュー
