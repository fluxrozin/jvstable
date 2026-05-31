# ビュー・マテリアライズドビュー

このドキュメントは分析用ビュー、マテリアライズドビュー、SQL関数の定義と設計判断をまとめたものである。正本は `schemas/views.sql` である。

---

## 目次

### ビュー

1. [正常な出走のみをフィルタリングするVIEW](#1-正常な出走のみをフィルタリングするview)
2. [前走データフィルタリングVIEW](#2-前走データフィルタリングview)
3. [出馬表+血統データ取得用VIEW](#3-出馬表血統データ取得用view)
4. [Deep Learning用シーケンスVIEW](#4-deep-learning用シーケンスview)
5. [ML用ビュー（3層構造）](#5-ml用ビュー3層構造)
6. [外部サイト用レースID変換VIEW](#6-外部サイト用レースid変換view)

### マテリアライズドビュー・SQL関数

1. [共通ベースライン条件](#7-共通ベースライン条件)
2. [ML用MV: mv_ml_features](#8-ml用mv-mv_ml_features)
3. [統計MV（10 MV）](#9-統計mv10-mv)
4. [SQL関数（指定日基準の期間統計）](#10-sql関数指定日基準の期間統計)
5. [一括更新プロシージャ](#11-一括更新プロシージャ)
6. [ビュー・MV一覧](#12-ビューmv一覧)

---

## 1. 正常な出走のみをフィルタリングするVIEW

機械学習の学習データ作成時、出走取消・除外などの異常データを除外するVIEWである。

> **⚠ 破壊的変更**: 旧定義は `exception_cd = '0'` のみでフィルタしており、地方・海外を含む全データソースを返していた。新定義では `data_division IN ('7','6')` を追加し、**JRA の確定＋速報データに限定**する。地方・海外の正常出走が必要な場合は `race_entries` テーブルを直接参照すること。

**フィルタ条件:**

| 条件                          | 目的                                       |
| ----------------------------- | ------------------------------------------ |
| `data_division IN ('7', '6')` | JRA 確定＋速報データのみ（地方・海外除外） |
| `is_cancelled = false`        | 出走取消を除外                             |
| `exception_cd = '0'`          | 異常なし（正常完走）のみ                   |

異常区分（exception_cd）の詳細な扱いは §2 を参照。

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

| 異常区分 (exception_cd) | 状態               | 前走扱い | 理由                                       |
| ----------------------- | ------------------ | -------- | ------------------------------------------ |
| `0` (なし)              | 正常               | **対象** | 当然、前走となる                           |
| `1` (出走取消)          | レース前離脱       | 対象外   | 走っていないため                           |
| `2` (発走除外)          | レース前離脱       | 対象外   | 同上                                       |
| `3` (競走除外)          | レース前離脱       | 対象外   | 競走不成立                                 |
| `4` (競走中止)          | レース中離脱       | **対象** | スタートしており、馬体に負荷がかかっている |
| `5` (失格)              | レース後処分       | **対象** | 物理的には完走している                     |
| `6` (落馬再騎乗)        | 完走               | **対象** | 落馬後に再騎乗し完走している               |
| `7` (降着)              | レース後の着順変更 | **対象** | 物理的には完走している                     |

**フィルタ条件:**

| 条件                                    | 目的                                                                       |
| --------------------------------------- | -------------------------------------------------------------------------- |
| `data_division IN ('7', '6')`           | JRA 確定＋速報データのみ                                                   |
| `is_cancelled = false`                  | 出走取消を除外                                                             |
| `exception_cd IN ('0','4','5','6','7')` | レース前離脱（取消・除外）を除き、完走・中止・失格・落馬再騎乗・降着は含む |

```sql
CREATE VIEW v_horse_previous_races AS
SELECT
    re.horse_cd,
    re.race_date,                      -- 冗長化カラム（races から同期済み）
    re.race_id,
    re.horse_number,
    re.bracket_number,
    re.horse_sex_cd,
    re.horse_age,
    re.breed_cd,
    re.coat_color_cd,
    re.region_cd,
    r.race_name,                       -- races からのみ取得可能
    re.course_cd,                      -- 冗長化カラム
    re.distance,                       -- 冗長化カラム
    re.track_cd,                       -- 冗長化カラム
    c.straight_distance,               -- courses（course_cd, track_cd, distance で結合）
    c.elevation_diff,
    c.rotation_direction,
    c.full_gate,
    r.grade_cd,                        -- races からのみ取得可能
    r.weather_cd,                      -- races からのみ取得可能
    re.track_condition_cd,             -- 冗長化カラム
    re.jockey_cd,
    re.trainer_cd,
    re.blinker,
    re.impost_weight,
    re.body_weight,
    re.weight_diff_sign,               -- JV 正本（+:増 -:減 等）
    re.weight_diff,                    -- JV 正本（kg 絶対値。999=計量不能）
    CASE
        WHEN re.weight_diff IS NULL OR re.weight_diff = 999 THEN NULL
        WHEN re.weight_diff_sign = '-' THEN -re.weight_diff
        ELSE re.weight_diff
    END AS weight_diff_signed_kg,      -- 増減の符号付き（kg）。学習用
    re.odds,
    re.popularity,
    re.odds_anomaly,
    re.interval_days,
    re.running_style_type,
    re.post_final_position,
    re.post_is_dead_heat,
    re.post_dead_heat_type,
    re.post_dead_heat_count,
    re.post_time_sec,
    re.post_margin_length,
    re.post_position_3c,
    re.post_position_4c,
    re.post_last_3f_time,
    re.post_speed_figure,
    re.post_speed_figure_nishida,      -- 西田式スピード指数
    NULLIF(re.post_time_diff_sec, 999.9) AS post_time_diff_sec,
    CASE
        WHEN re.post_final_position = 1 THEN 0::numeric(4, 1)
        ELSE NULLIF(re.post_time_diff_sec, 999.9)
    END AS post_time_behind_winner_sec, -- 勝ち馬からの遅れ（秒）。1着は0で統一
    CASE
        WHEN re.post_final_position = 1 THEN NULLIF(re.post_time_diff_sec, 999.9)
        ELSE NULL
    END AS margin_over_runner_up_sec,   -- 1着のみ: 2着とのタイム差（秒）
    re.post_pace_position_4c_ratio,
    re.exception_cd,
    ree.kb_discourse_evaluation,      -- race_entries_extra（スクレイピング）
    ree.nk_stable_evaluation,
    ree.nk_training_evaluation,
    cfs_kb.kb_stable_comment_features,  -- race_comments_features（LLM 構造化 JSONB）
    cfs_nk.nk_stable_comment_features,
    cfs_ka.kb_training_analysis_features
FROM race_entries re
JOIN races r ON re.race_id = r.race_id  -- race_name, grade_cd, weather_cd のために必要
LEFT JOIN courses c
    ON re.course_cd = c.course_cd
   AND re.track_cd = c.track_cd
   AND re.distance = c.distance
LEFT JOIN race_entries_extra ree
    ON re.race_id = ree.race_id
   AND re.horse_number = ree.horse_number
   AND re.race_date = ree.race_date
LEFT JOIN LATERAL (
    SELECT cf.analysis_result AS kb_stable_comment_features
    FROM race_comments_features cf
    WHERE cf.race_id = re.race_id
      AND cf.horse_number = re.horse_number
      AND cf.race_date = re.race_date
      AND cf.target_column = 'kb_stable_comment'
    ORDER BY cf.updated_at DESC NULLS LAST, cf.id DESC
    LIMIT 1
) cfs_kb ON true
LEFT JOIN LATERAL (
    SELECT cf.analysis_result AS nk_stable_comment_features
    FROM race_comments_features cf
    WHERE cf.race_id = re.race_id
      AND cf.horse_number = re.horse_number
      AND cf.race_date = re.race_date
      AND cf.target_column = 'nk_stable_comment'
    ORDER BY cf.updated_at DESC NULLS LAST, cf.id DESC
    LIMIT 1
) cfs_nk ON true
LEFT JOIN LATERAL (
    SELECT cf.analysis_result AS kb_training_analysis_features
    FROM race_comments_features cf
    WHERE cf.race_id = re.race_id
      AND cf.horse_number = re.horse_number
      AND cf.race_date = re.race_date
      AND cf.target_column = 'kb_training_analysis'
    ORDER BY cf.updated_at DESC NULLS LAST, cf.id DESC
    LIMIT 1
) cfs_ka ON true
WHERE re.data_division IN ('7', '6')    -- JRA 確定＋速報のみ
  AND re.is_cancelled = false
  AND (re.exception_cd IS NULL OR re.exception_cd IN ('0', '4', '5', '6', '7'))
ORDER BY re.race_date DESC;
```

> **設計注記**: `race_date`, `course_cd`, `distance`, `track_cd`, `track_condition_cd` は `race_entries` の冗長化カラムから取得している。`races` テーブルとの JOIN は `race_name`, `grade_cd`, `weather_cd` の取得のためにのみ必要である。`courses` は `LEFT JOIN` し、マスタ未登録時は直線距離などが NULL となる。`race_entries_extra` も `LEFT JOIN` し、スクレイピング未投入時は評価列が NULL となる。出走取消は WHERE の `is_cancelled = false` で除外するため、`is_cancelled` 列は出力しない（学習用ビューで常に定数となる冗長特徴を避ける）。取消を含めた分析が必要な場合は `race_entries` を直接参照する。
>
> **タイム差（`post_time_diff_sec` と派生列）**: JV の `post_time_diff_sec` は 1着のとき 2着との差、その他は 1着との差であり意味が切り替わる。生データでは `999.9`（元フィールド `9999`÷10）が未設定等のセンチネルとして現れるため、本 VIEW では `NULLIF(..., 999.9)` で `NULL` に正規化してから出力する（物理テーブル `race_entries` の生値は変えない）。学習・分析では `post_time_behind_winner_sec`（1着を 0、2着以下は勝ち馬からの遅れ秒）でスケールを統一し、勝ち切り幅が必要な場合は `margin_over_runner_up_sec`（1着のみ 2着との差、それ以外は NULL）を用いる。`post_speed_figure_nishida`（西田式スピード指数）はスクレイピングで取得した外部指数であり、`post_speed_figure` と合わせて前走分析に使用する。
>
> **馬体重増減**: `weight_diff_sign` と `weight_diff`（絶対値 kg、`999` は計量不能）は JV 正本として保持し、`weight_diff_signed_kg` で符号付き 1 列にまとめる（`weight_diff_sign = '-'` のとき負、それ以外は非負として `weight_diff` をそのまま使用。`cli/realtime.py` の正規化と同趣旨）。
>
> **コメント LLM 構造化（`race_comments_features`）**: `kb_stable_comment` / `nk_stable_comment` / `kb_training_analysis` それぞれについて、`target_column` が一致する行の `analysis_result`（JSONB）を `kb_stable_comment_features` 等として結合する。`llm_model`・`prompt_version` の組み合わせが複数ある場合は `updated_at` が最新の行を採用する。未分析の場合は NULL。`horse_number` が NULL の行は結合できない。

---

## 3. 出馬表+血統データ取得用VIEW

出馬表取得時に血統データも同時に取得するためのVIEWである。**取消・除外馬のフィルタは含まない**（`horse_cd` プレースホルダ除外のみ）。運用画面の出馬表で取消を隠す場合は [../admin-ui/README.md](../admin-ui/README.md) §4.2 を参照する。機械学習の予測対象から外す条件は §1 の `v_race_entries_valid` / `v_ml_features` を参照する。

**フィルタ条件:**

| 条件                          | 目的                     |
| ----------------------------- | ------------------------ |
| `data_division IN ('7', '6')` | JRA 確定＋速報データのみ |
| `horse_cd != '0000000000'`    | プレースホルダ馬を除外   |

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

**パフォーマンス特性**: JOIN 1回のみ（`race_entries` → `horses`）。血統データは `horses` テーブルに3代まで非正規化されているため追加 JOIN は不要。通常 1秒以内で完了する。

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

| セクション            | ソース                         | 説明                                               |
| --------------------- | ------------------------------ | -------------------------------------------------- |
| 出走馬基本情報        | `race_entries`                 | 馬番・枠番・斤量・馬体重・オッズ・人気・前走間隔等 |
| レースレベル特徴量    | `mv_ml_features`               | ラップタイム・天候・馬場状態・グレード等           |
| 血統情報              | `horses`                       | 父・母・BMS・父父・品種                            |
| 馬統計                | `mv_horse_statistics`          | 出走数・勝率・連対率・複勝率                       |
| 騎手統計              | `mv_jockey_statistics`         | 出走数・勝率・連対率                               |
| 調教師統計            | `mv_trainer_statistics`        | 出走数・勝率・複勝率                               |
| 騎手×調教師コンビ統計 | `mv_jockey_trainer_statistics` | 出走数・勝率                                       |
| 騎手コース統計        | `mv_jockey_course_statistics`  | 出走数・勝率                                       |
| BMS統計               | `mv_broodmare_sire_statistics` | 出走数・勝率・複勝率・平均着順                     |
| 前走1〜5              | `race_entries` LATERAL         | 着順・タイム・上3F・指数・着差・距離等             |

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

### 5-3. v_ml_entry_all_features_legacy（廃止済み）

> **廃止日**: 2026-02-17。Python コードからの参照がなく、移行完了と判断した。
> バックテスト用途では `v_backtest_base` / `mv_backtest_feature_vector` を使用すること。
> リアルタイム推論では `v_ml_features`（推論時）または `v_ml_train_dataset`（学習時）を使用すること。

---

## 6. 外部サイト用レースID変換VIEW

各外部サイト（netkeiba、競馬ブック、競馬新聞&スピード指数）のレースID形式は JVStable の `race_id`（YYYYMMDDJJRR）とは異なるため、`races` テーブルの既存カラムから各サイトのIDを計算するビューである。スクレイピング時の正引き（`race_id` → 外部サイトID）を主な用途とする。

**対象**: JRA中央競馬のみ（`course_cd` '01'〜'10'）。地方競馬（A8, G0 等）は `round_number`/`day_number` が '00' であり外部サイトのID体系が異なるため対象外とする。

**各サイトのID形式:**

| サイト               | 形式         | 桁数 | 構成                               |
| -------------------- | ------------ | ---- | ---------------------------------- |
| JVStable (`race_id`) | YYYYMMDDJJRR | 12   | 年+月日+場コード+R番号             |
| netkeiba             | YYYYJJKKDDRR | 12   | 年+場コード+回次+日次+R番号        |
| 競馬新聞&SI          | YYJJKKDDRR   | 10   | 年(下2桁)+場コード+回次+日次+R番号 |
| 競馬ブック           | YYYYKKPPDDRR | 12   | 年+回次+KB場コード+日次+R番号      |

**競馬ブックの場コード対応表:**

| JV-Data course_cd | 競馬場 | 競馬ブック場コード |
| ----------------- | ------ | ------------------ |
| 01                | 札幌   | 08                 |
| 02                | 函館   | 09                 |
| 03                | 福島   | 06                 |
| 04                | 新潟   | 07                 |
| 05                | 東京   | 04                 |
| 06                | 中山   | 05                 |
| 07                | 中京   | 02                 |
| 08                | 京都   | 00                 |
| 09                | 阪神   | 01                 |
| 10                | 小倉   | 03                 |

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

**利用箇所:**

| モジュール        | 用途                                      | 使用カラム                     |
| ----------------- | ----------------------------------------- | ------------------------------ |
| `cli/scrape.py`   | 談話対象レースの取得・競馬ブック URL 構築 | `keibabook_race_id`            |
| `cli/scrape.py`   | netkeiba レース名の逆引き保存             | `netkeiba_race_id`             |
| `cli/realtime.py` | netkeiba 形式 → JVRTOpen key 変換         | `netkeiba_race_id` → `race_id` |
| `api.py`          | オンデマンドリアルタイム取得の ID 変換    | `netkeiba_race_id` → `race_id` |

---

## 7. 共通ベースライン条件

全統計 MV の `WHERE` 句に適用するベースライン条件である。

```sql
WHERE data_division IN ('7', '6')   -- JRA 確定＋速報データのみ
  AND is_cancelled = false           -- 出走取消を除外
  AND post_final_position > 0        -- 有効出走のみ（取消・除外は自然に排除）
  AND horse_cd != '0000000000'       -- プレースホルダ馬を除外
```

**設計理由:**

- `data_division IN ('7','6')`: 地方（`'A'`、オッズ=0・上がり3F=0）と海外（`'B'`）を除外し、JRA 予測モデルのノイズを防止する
- `is_cancelled = false`: 明示的に取消レコードを除外する（`post_final_position IS NULL` で自然に除外されるが、意図を明確にする）
- `post_final_position > 0`: 旧条件の `IS NOT NULL` から変更。0 以下の異常値も除外する
- `horse_cd != '0000000000'`: プレースホルダ馬（199 戦 15 勝として存在）を除外する

コース系 MV（`mv_horse_course_statistics`, `mv_jockey_course_statistics`, `mv_trainer_course_statistics`, `mv_sire_course_statistics`）は追加で **JRA 10 場限定フィルタ** を適用する。

```sql
AND course_cd IN ('01','02','03','04','05','06','07','08','09','10')
```

---

## 8. ML用MV: mv_ml_features

`races` テーブルの JSONB・配列・VARCHAR をフラットな数値カラムに展開し、Pandas / LightGBM 等で直接読み込み可能にする。

**スコープ**: レースレベル（`races` テーブル）のデータのみ。馬単位データは `v_ml_features` ビューで結合する。

| カラム                                 | 型            | 説明                                     |
| -------------------------------------- | ------------- | ---------------------------------------- |
| `race_id`                              | VARCHAR(12)   | レースID（UNIQUE）                       |
| `race_date`                            | DATE          | レース日                                 |
| `course_cd`                            | VARCHAR(2)    | 競馬場コード                             |
| `distance`                             | INTEGER       | 距離                                     |
| `track_cd`                             | VARCHAR(2)    | トラックコード                           |
| `weather_cd`                           | VARCHAR(1)    | 天候コード                               |
| `track_condition_cd`                   | VARCHAR(1)    | 馬場状態コード                           |
| `grade_cd`                             | VARCHAR(1)    | グレードコード                           |
| `race_type`                            | VARCHAR(1)    | 競走種別                                 |
| `entry_count`                          | INTEGER       | 登録頭数                                 |
| `starter_count`                        | INTEGER       | 出走頭数                                 |
| `start_time_minutes`                   | NUMERIC       | 発走時刻（0:00 からの分数）              |
| `post_first_3f_time`                   | NUMERIC       | 前半3F タイム（秒、VARCHAR→NUMERIC変換） |
| `race_last_3f_time`                    | NUMERIC       | 後半3F タイム（秒、VARCHAR→NUMERIC変換） |
| `lap_time_01` 〜 `lap_time_10`         | NUMERIC       | ラップタイム（10ハロン分）               |
| `prize_money_1st` 〜 `prize_money_3rd` | DECIMAL(12,0) | 賞金（1着〜3着）                         |

**フィルタ**: JRA 10 場限定 + `post_lap_time IS NOT NULL`

**インデックス**:

| インデックス名                   | カラム                      |
| -------------------------------- | --------------------------- |
| `idx_mv_ml_features_race_id`     | `race_id`（UNIQUE）         |
| `idx_mv_ml_features_date`        | `race_date`                 |
| `idx_mv_ml_features_course_date` | `course_cd, race_date DESC` |

---

## 9. 統計MV（10 MV）

### 9-1. mv_horse_statistics（馬統計情報）

馬ごとのキャリア通算成績を集計する。

| カラム           | 型      | 説明               |
| ---------------- | ------- | ------------------ |
| `horse_cd`       | VARCHAR | 馬コード（主キー） |
| `total_starts`   | BIGINT  | 通算出走数         |
| `total_wins`     | BIGINT  | 通算1着数          |
| `total_seconds`  | BIGINT  | 通算2着数          |
| `total_thirds`   | BIGINT  | 通算3着数          |
| `win_rate`       | DECIMAL | 勝率               |
| `place_rate`     | DECIMAL | 連対率             |
| `show_rate`      | DECIMAL | 複勝率             |
| `last_race_date` | DATE    | 最終出走日         |

### 9-2. mv_jockey_statistics（騎手統計情報）

騎手ごとのキャリア通算成績を集計する。カラム構成は `mv_horse_statistics` と同一（キーが `jockey_cd`）。

### 9-3. mv_trainer_statistics（調教師統計情報）

| カラム           | 型      | 説明                   |
| ---------------- | ------- | ---------------------- |
| `trainer_cd`     | VARCHAR | 調教師コード（主キー） |
| `total_starts`   | BIGINT  | 通算出走数             |
| `total_wins`     | BIGINT  | 通算1着数              |
| `total_top3`     | BIGINT  | 通算3着以内数          |
| `win_rate`       | DECIMAL | 勝率                   |
| `show_rate`      | DECIMAL | 複勝率                 |
| `last_race_date` | DATE    | 最終出走日             |

### 9-4. mv_jockey_trainer_statistics（騎手×調教師コンビ統計）

| カラム           | 型      | 説明          |
| ---------------- | ------- | ------------- |
| `jockey_cd`      | VARCHAR | 騎手コード    |
| `trainer_cd`     | VARCHAR | 調教師コード  |
| `total_starts`   | BIGINT  | 通算出走数    |
| `total_wins`     | BIGINT  | 通算1着数     |
| `total_top3`     | BIGINT  | 通算3着以内数 |
| `win_rate`       | DECIMAL | 勝率          |
| `last_race_date` | DATE    | 最終出走日    |

**ユニークキー**: `(jockey_cd, trainer_cd)`

### 9-5. mv_jockey_course_statistics（騎手別コース成績統計）

騎手のコース・トラック別成績を集計する。`race_entries` の冗長化カラム `course_cd`, `track_cd` を直接使用し、`races` テーブルとの JOIN は不要である。JRA 10 場限定。

| カラム           | 型      | 説明           |
| ---------------- | ------- | -------------- |
| `jockey_cd`      | VARCHAR | 騎手コード     |
| `course_cd`      | VARCHAR | 競馬場コード   |
| `track_cd`       | VARCHAR | トラックコード |
| `total_starts`   | BIGINT  | 通算出走数     |
| `total_wins`     | BIGINT  | 通算1着数      |
| `total_top3`     | BIGINT  | 通算3着以内数  |
| `win_rate`       | DECIMAL | 勝率           |
| `last_race_date` | DATE    | 最終出走日     |

**ユニークキー**: `(jockey_cd, course_cd, track_cd)`

### 9-6. mv_horse_course_statistics（馬別コース成績統計）

馬のコース・トラック・距離別成績を集計する。コース適性は予測精度に直結する特徴量である。JRA 10 場限定。

| カラム           | 型      | 説明           |
| ---------------- | ------- | -------------- |
| `horse_cd`       | VARCHAR | 馬コード       |
| `course_cd`      | VARCHAR | 競馬場コード   |
| `track_cd`       | VARCHAR | トラックコード |
| `distance`       | INTEGER | 距離           |
| `total_starts`   | BIGINT  | 通算出走数     |
| `total_wins`     | BIGINT  | 通算1着数      |
| `total_top3`     | BIGINT  | 通算3着以内数  |
| `win_rate`       | DECIMAL | 勝率           |
| `show_rate`      | DECIMAL | 複勝率         |
| `avg_position`   | DECIMAL | 平均着順       |
| `last_race_date` | DATE    | 最終出走日     |

**ユニークキー**: `(horse_cd, course_cd, track_cd, distance)`

### 9-7. mv_trainer_course_statistics（調教師別コース成績統計）

調教師のコース・トラック別成績を集計する。JRA 10 場限定。

| カラム           | 型      | 説明           |
| ---------------- | ------- | -------------- |
| `trainer_cd`     | VARCHAR | 調教師コード   |
| `course_cd`      | VARCHAR | 競馬場コード   |
| `track_cd`       | VARCHAR | トラックコード |
| `total_starts`   | BIGINT  | 通算出走数     |
| `total_wins`     | BIGINT  | 通算1着数      |
| `total_top3`     | BIGINT  | 通算3着以内数  |
| `win_rate`       | DECIMAL | 勝率           |
| `last_race_date` | DATE    | 最終出走日     |

**ユニークキー**: `(trainer_cd, course_cd, track_cd)`

### 9-8. mv_sire_statistics（種牡馬統計情報）

父馬（Sire）の産駒成績統計。`sire_cd = '0000000000'` は除外する。

| カラム            | 型      | 説明                   |
| ----------------- | ------- | ---------------------- |
| `sire_cd`         | VARCHAR | 種牡馬コード（主キー） |
| `sire_name`       | VARCHAR | 種牡馬名               |
| `total_starts`    | BIGINT  | 通算出走数             |
| `total_wins`      | BIGINT  | 通算1着数              |
| `total_top3`      | BIGINT  | 通算3着以内数          |
| `win_rate`        | DECIMAL | 勝率                   |
| `show_rate`       | DECIMAL | 複勝率                 |
| `avg_position`    | DECIMAL | 平均着順               |
| `total_offspring` | BIGINT  | 産駒数（DISTINCT）     |
| `last_race_date`  | DATE    | 最終出走日             |

### 9-9. mv_sire_course_statistics（種牡馬コース適性統計）

種牡馬のコース・トラック・距離別産駒成績。JRA 10 場限定。

| カラム                             | 型      | 説明                          |
| ---------------------------------- | ------- | ----------------------------- |
| `sire_cd`                          | VARCHAR | 種牡馬コード                  |
| `course_cd`                        | VARCHAR | 競馬場コード                  |
| `track_cd`                         | VARCHAR | トラックコード                |
| `distance`                         | INTEGER | 距離                          |
| `total_starts` 〜 `last_race_date` |         | `mv_sire_statistics` と同構造 |

**ユニークキー**: `(sire_cd, course_cd, track_cd, distance)`

### 9-10. mv_broodmare_sire_statistics（母父（BMS）成績統計）

母父（Broodmare Sire）の産駒成績を集計する。`dam_sire_cd = '0000000000'` は除外する。

| カラム                | 型      | 説明                 |
| --------------------- | ------- | -------------------- |
| `broodmare_sire_cd`   | VARCHAR | 母父コード（主キー） |
| `broodmare_sire_name` | VARCHAR | 母父名               |
| `total_starts`        | BIGINT  | 通算出走数           |
| `total_wins`          | BIGINT  | 通算1着数            |
| `total_top3`          | BIGINT  | 通算3着以内数        |
| `win_rate`            | DECIMAL | 勝率                 |
| `show_rate`           | DECIMAL | 複勝率               |
| `avg_position`        | DECIMAL | 平均着順             |
| `last_race_date`      | DATE    | 最終出走日           |

---

## 10. SQL関数（指定日基準の期間統計）

指定日基準で直近 N 日の統計を計算する SQL 関数である。MV の累計統計と異なり、任意の基準日で期間統計を取得できる。

**学習時**（バッチ）は Python パイプラインで時点ベースの統計を構築する（データリーク防止のため）。

### fn_horse_recent_stats

馬の指定日基準の直近統計を返す。

```sql
SELECT * FROM fn_horse_recent_stats('1234567890', '2026-02-15', 365);
```

| パラメータ    | 型      | 説明                       |
| ------------- | ------- | -------------------------- |
| `p_horse_cd`  | VARCHAR | 馬コード                   |
| `p_base_date` | DATE    | 基準日                     |
| `p_days`      | INT     | 遡る日数（30, 90, 365 等） |

| 戻り値カラム   | 型      | 説明         |
| -------------- | ------- | ------------ |
| `total_starts` | BIGINT  | 期間内出走数 |
| `total_wins`   | BIGINT  | 期間内1着数  |
| `win_rate`     | NUMERIC | 勝率         |
| `show_rate`    | NUMERIC | 複勝率       |
| `avg_position` | NUMERIC | 平均着順     |

### fn_jockey_recent_stats

騎手の指定日基準の直近統計を返す。パラメータ・戻り値構成は `fn_horse_recent_stats` と同一（キーが `p_jockey_cd`）。

```sql
SELECT * FROM fn_jockey_recent_stats('01234', '2026-02-15', 90);
```

---

## 11. 一括更新プロシージャ

`refresh_all_statistics()` プロシージャで全 11 MV を `REFRESH MATERIALIZED VIEW CONCURRENTLY` で一括更新する。更新中も読み取りが可能である。

**対象 MV（11 個）:**

1. `mv_ml_features`
2. `mv_horse_statistics`
3. `mv_jockey_statistics`
4. `mv_trainer_statistics`
5. `mv_jockey_trainer_statistics`
6. `mv_jockey_course_statistics`
7. `mv_broodmare_sire_statistics`
8. `mv_sire_statistics`
9. `mv_horse_course_statistics`
10. `mv_trainer_course_statistics`
11. `mv_sire_course_statistics`

**実行方法:**

| 方法        | コマンド                         | 用途                            |
| ----------- | -------------------------------- | ------------------------------- |
| CLI（推奨） | `jvstable refresh-statistics`    | バッチスクリプトからの呼び出し  |
| SQL         | `CALL refresh_all_statistics();` | psql / PgAdmin 等からの手動実行 |

**更新タイミング**: `load-data` 完了後に自動実行される。日次バッチの最終ステップとして実行することを推奨する。

---

## 12. ビュー・MV一覧

### ビュー

| #     | ビュー名                             | 種別     | 概要                                                        |
| ----- | ------------------------------------ | -------- | ----------------------------------------------------------- |
| 1     | `v_race_entries_valid`               | VIEW     | JRA 正常出走のみ（`data_division` + `exception_cd = '0'`）  |
| 2     | `v_horse_previous_races`             | VIEW     | 前走データフィルタリング（JRA + 取消除外を除外）            |
| 3     | `v_race_entries_with_pedigree`       | VIEW     | 出馬表 + 3代血統データ（JRA + プレースホルダ除外）          |
| 4     | `v_horse_race_sequence`              | VIEW     | Deep Learning 用シーケンス                                  |
| 5     | `v_ml_features`                      | VIEW     | ML 特徴量（レース前情報のみ、推論用）                       |
| 6     | `v_ml_train_dataset`                 | VIEW     | ML 学習データセット（特徴量 + ラベル）                      |
| ~~7~~ | ~~`v_ml_entry_all_features_legacy`~~ | ~~VIEW~~ | 廃止済み（2026-02-17）                                      |
| 8     | `v_graph_pedigree_edges`             | VIEW     | 血統グラフエッジ（[views-graph.md](views-graph.md) §1）     |
| 9     | `v_graph_human_edges`                | VIEW     | 人脈グラフエッジ（[views-graph.md](views-graph.md) §2）     |
| 10    | `v_graph_hetero_edges`               | VIEW     | 異質グラフエッジ（[views-graph.md](views-graph.md) §3）     |
| 11    | `v_graph_competition_edges`          | VIEW     | 競走関係グラフエッジ（[views-graph.md](views-graph.md) §4） |
| 12    | `v_race_external_ids`                | VIEW     | 外部サイト用レースID変換                                    |

### マテリアライズドビュー・SQL関数

| #   | MV / 関数名                    | 種別 | キー                                      | 用途                                |
| --- | ------------------------------ | ---- | ----------------------------------------- | ----------------------------------- |
| 1   | `mv_ml_features`               | MV   | `race_id`                                 | JSONB/配列→数値展開（レースレベル） |
| 2   | `mv_horse_statistics`          | MV   | `horse_cd`                                | 馬の通算成績                        |
| 3   | `mv_jockey_statistics`         | MV   | `jockey_cd`                               | 騎手の通算成績                      |
| 4   | `mv_trainer_statistics`        | MV   | `trainer_cd`                              | 調教師の通算成績                    |
| 5   | `mv_jockey_trainer_statistics` | MV   | `jockey_cd, trainer_cd`                   | 騎手×調教師コンビ成績               |
| 6   | `mv_jockey_course_statistics`  | MV   | `jockey_cd, course_cd, track_cd`          | 騎手別コース成績（JRA 10場）        |
| 7   | `mv_horse_course_statistics`   | MV   | `horse_cd, course_cd, track_cd, distance` | 馬別コース成績（JRA 10場）          |
| 8   | `mv_trainer_course_statistics` | MV   | `trainer_cd, course_cd, track_cd`         | 調教師別コース成績（JRA 10場）      |
| 9   | `mv_sire_statistics`           | MV   | `sire_cd`                                 | 種牡馬の産駒成績                    |
| 10  | `mv_sire_course_statistics`    | MV   | `sire_cd, course_cd, track_cd, distance`  | 種牡馬コース適性（JRA 10場）        |
| 11  | `mv_broodmare_sire_statistics` | MV   | `broodmare_sire_cd`                       | 母父（BMS）成績                     |
| 12  | `fn_horse_recent_stats()`      | 関数 | `horse_cd, base_date, days`               | 馬の指定日基準直近統計              |
| 13  | `fn_jockey_recent_stats()`     | 関数 | `jockey_cd, base_date, days`              | 騎手の指定日基準直近統計            |

---

## 関連ドキュメント

- [views-graph.md](views-graph.md): グラフ構造用VIEW（血統・人間関係・競争グラフ）
- [query-patterns.md](query-patterns.md): 頻出クエリパターン
- [indexes.md](indexes.md): インデックス戦略（§9 MV インデックス）
- [ML特徴量](../development/ml-features.md): 機械学習用特徴量
- `schemas/views.sql`: SQL 定義の正本
