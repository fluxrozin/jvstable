# 機械学習用特徴量

本ドキュメントでは、機械学習に活用するための数値型フィールドへの変換、派生特徴量の計算、統計マテリアライズドビュー、および分析用VIEWについて定義する。

**運用方針**: 数値変換（post_time_sec, post_time_diff_sec, post_margin_length）は **ETL 時**（パーサー / loaders/races/entries.py）で計算・投入する。派生フィールド（interval_days, post_pace_position_4c_ratio, post_speed_figure）は **データロード完了後** に `orchestration/derived_columns.py` で一括更新する。統計マテリアライズドビュー（mv_horse_statistics 等）は `refresh_all_statistics()` プロシージャで一括更新する。`post_speed_figure_nishida`・`post_rating_keiba_book` はスクレイピングで外部取得する。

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

**運用**: `interval_days`, `post_pace_position_4c_ratio`, `post_speed_figure` は、データロード完了後に `orchestration/derived_columns.py`（`update_interval_days`, `update_post_pace_position_4c_ratio`, `update_post_speed_figure`）で一括更新する。CLI コマンド `refresh-derived` で実行可能。`post_speed_figure_nishida`・`post_rating_keiba_book` はスクレイピングで外部取得するため、ここでは扱わない。以下は計算ロジックの定義および参考（SQL）である。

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

### post_rating_keiba_book（競馬ブックレイティング）

競馬ブックが発行するレイティング（0.0～100.0）を格納する。レースごとの馬のパフォーマンスを数値化した外部指数であり、JV-Data には含まれない。

**データ投入**: 競馬ブックからのスクレイピングで取得する。`scrape --source keibabook` で投入する。

**MLでの利用**: 前走以前のレイティングを特徴量として利用する。`horse_cd + race_date DESC` で前走データを取得する際に、JOINなしで直接参照できる。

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
| `post_rating_keiba_book` | race_entries | スクレイピング時 | `scrape --source keibabook` で外部投入 |
| 統計マテリアライズドビュー | mv_* | 手動 / 定期実行 | `refresh_all_statistics()` プロシージャ（CLI: `refresh-statistics`） |

---

## 4. 統計マテリアライズドビュー

統計データは `race_entries` テーブルから集計し、マテリアライズドビューとして事前計算する。定義は `schemas/views.sql` に記載されている。

### 4-1. mv_horse_statistics（馬統計情報）

馬ごとのキャリア通算成績を集計する。

| カラム | 型 | 説明 |
|-------|---|------|
| `horse_cd` | VARCHAR | 馬コード（主キー） |
| `total_starts` | BIGINT | 通算出走数 |
| `total_wins` | BIGINT | 通算1着数 |
| `total_seconds` | BIGINT | 通算2着数 |
| `total_thirds` | BIGINT | 通算3着数 |
| `win_rate` | DECIMAL | 勝率 |
| `place_rate` | DECIMAL | 連対率 |
| `show_rate` | DECIMAL | 複勝率 |
| `last_race_date` | DATE | 最終出走日 |

### 4-2. mv_jockey_statistics（騎手統計情報）

騎手ごとのキャリア通算成績を集計する。

| カラム | 型 | 説明 |
|-------|---|------|
| `jockey_cd` | VARCHAR | 騎手コード（主キー） |
| `total_starts` | BIGINT | 通算騎乗数 |
| `total_wins` | BIGINT | 通算1着数 |
| `total_seconds` | BIGINT | 通算2着数 |
| `total_thirds` | BIGINT | 通算3着数 |
| `win_rate` | DECIMAL | 勝率 |
| `place_rate` | DECIMAL | 連対率 |
| `show_rate` | DECIMAL | 複勝率 |
| `last_race_date` | DATE | 最終騎乗日 |

### 4-3. mv_trainer_statistics（調教師統計情報）

調教師ごとのキャリア通算成績を集計する。

| カラム | 型 | 説明 |
|-------|---|------|
| `trainer_cd` | VARCHAR | 調教師コード（主キー） |
| `total_starts` | BIGINT | 通算出走数 |
| `total_wins` | BIGINT | 通算1着数 |
| `total_top3` | BIGINT | 通算3着以内数 |
| `win_rate` | DECIMAL | 勝率 |
| `show_rate` | DECIMAL | 複勝率 |
| `last_race_date` | DATE | 最終出走日 |

### 4-4. mv_jockey_trainer_statistics（騎手×調教師コンビ統計）

騎手と調教師の組み合わせ別の成績を集計する。

| カラム | 型 | 説明 |
|-------|---|------|
| `jockey_cd` | VARCHAR | 騎手コード |
| `trainer_cd` | VARCHAR | 調教師コード |
| `total_starts` | BIGINT | 通算出走数 |
| `total_wins` | BIGINT | 通算1着数 |
| `total_top3` | BIGINT | 通算3着以内数 |
| `win_rate` | DECIMAL | 勝率 |
| `last_race_date` | DATE | 最終出走日 |

**ユニークキー**: `(jockey_cd, trainer_cd)`

### 4-5. mv_jockey_course_statistics（騎手別コース成績統計）

騎手のコース・トラック別成績を集計する。

| カラム | 型 | 説明 |
|-------|---|------|
| `jockey_cd` | VARCHAR | 騎手コード |
| `course_cd` | VARCHAR | 競馬場コード |
| `track_cd` | VARCHAR | トラックコード |
| `total_starts` | BIGINT | 通算出走数 |
| `total_wins` | BIGINT | 通算1着数 |
| `total_top3` | BIGINT | 通算3着以内数 |
| `win_rate` | DECIMAL | 勝率 |
| `last_race_date` | DATE | 最終出走日 |

**ユニークキー**: `(jockey_cd, course_cd, track_cd)`

### 4-6. mv_jockey_statistics_period（騎手期間別統計）

騎手の直近30日 / 90日 / 365日の期間別統計を提供する。好調・不調の判定に利用する。

| カラム | 型 | 説明 |
|-------|---|------|
| `jockey_cd` | VARCHAR | 騎手コード |
| `period_type` | VARCHAR | 期間種別（`'30days'`, `'90days'`, `'365days'`） |
| `total_starts` | BIGINT | 期間内出走数 |
| `total_wins` | BIGINT | 期間内1着数 |
| `total_top3` | BIGINT | 期間内3着以内数 |
| `win_rate` | DECIMAL | 勝率 |
| `show_rate` | DECIMAL | 複勝率 |
| `last_race_date` | DATE | 期間内最終騎乗日 |

**ユニークキー**: `(jockey_cd, period_type)`

### 4-7. mv_broodmare_sire_statistics（母父（BMS）成績統計）

母父（Broodmare Sire）の産駒成績を集計する。血統分析に利用する。

| カラム | 型 | 説明 |
|-------|---|------|
| `broodmare_sire_cd` | VARCHAR | 母父コード（主キー） |
| `broodmare_sire_name` | VARCHAR | 母父名 |
| `total_starts` | BIGINT | 通算出走数 |
| `total_wins` | BIGINT | 通算1着数 |
| `total_top3` | BIGINT | 通算3着以内数 |
| `win_rate` | DECIMAL | 勝率 |
| `show_rate` | DECIMAL | 複勝率 |
| `avg_position` | DECIMAL | 平均着順 |
| `last_race_date` | DATE | 最終出走日 |

### 一括更新

すべての統計マテリアライズドビューは `refresh_all_statistics()` プロシージャで一括更新する。`REFRESH MATERIALIZED VIEW CONCURRENTLY` を使用するため、更新中も読み取りが可能である。

```sql
-- 一括更新（CLI: refresh-statistics コマンドでも実行可能）
CALL refresh_all_statistics();
```

**更新タイミング**: `load-data` や日次バッチの完了後に実行する。

**実行方法**:

| 方法 | コマンド | 用途 |
|------|---------|------|
| CLI | `jvstable refresh-statistics` | バッチスクリプトからの呼び出し（推奨） |
| SQL | `CALL refresh_all_statistics();` | psql / PgAdmin 等からの手動実行 |

**スケジュール**: pg_cron による定期実行は現時点では設定していない。日次バッチの最終ステップとして CLI コマンドを実行する運用を推奨する。pg_cron ジョブとして自動化する場合は `init.sql` の pg_cron セクションにジョブを追加すること。

---

## 5. 機械学習用フラットビュー

一般的な機械学習ライブラリ（Pandas, LightGBMなど）はJSON形式のデータを直接扱うのが苦手であるため、JSONBフィールドを数値カラムに展開したマテリアライズドビューを提供する。

**設計方針（スコープ）**: `mv_ml_features` は **レースレベル**（`races` テーブル）の JSONB / 配列カラムをフラットな数値カラムに展開することを目的とする。`race_entries`（馬単位）のデータは含まない。理由は以下のとおりである。

1. `race_entries` のカラムは大半が数値型であり、JSONB 展開の必要がない
2. レースレベルと馬レベルを 1 つの MV にまとめると、行数が `レース数 × 出走頭数` に膨大化し、リフレッシュコストが増大する
3. 馬単位の特徴量は `race_entries` から直接取得するか、`v_horse_previous_races` で前走データとして取得する設計である

馬単位の特徴量とレースレベルの JSONB 展開を結合する場合は、以下のように JOIN する。

```sql
SELECT re.*, ml.lap_time_01, ml.lap_time_02, ml.corner_1_pos
FROM race_entries re
JOIN mv_ml_features ml ON re.race_id = ml.race_id
WHERE re.race_id = :race_id;
```

```sql
CREATE MATERIALIZED VIEW mv_ml_features AS
SELECT
    r.race_id,
    r.race_date,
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
CREATE INDEX idx_mv_ml_features_date ON mv_ml_features(race_date);
CREATE INDEX idx_mv_ml_features_course_date ON mv_ml_features(course_cd, race_date DESC);
```

**使用例**:

```sql
-- 機械学習ライブラリ（Pandas等）で直接読み込み可能
SELECT * FROM mv_ml_features
WHERE race_date >= '2026-01-01'
ORDER BY race_date DESC;
```

---

## 6. 分析用VIEW

機械学習の学習データ作成や分析に使用する標準VIEWを提供する。定義は `schemas/views.sql`、設計書は [30-views-analysis.md](30-views-analysis.md) および [31-views-graph.md](31-views-graph.md) を参照すること。

### 6-1. テーブル形式VIEW

| VIEW名 | 目的 | 主な用途 |
|--------|------|---------|
| `v_race_entries_valid` | 正常出走のみフィルタ（`exception_cd = '0'`） | 学習データの基礎フィルタ |
| `v_horse_previous_races` | 前走データフィルタ（取消・除外を除外、中止・失格・落馬再騎乗は含む） | 前走特徴量の生成 |
| `v_race_entries_with_pedigree` | 出馬表＋3代血統データ（`horses` と1回のJOIN） | 血統特徴量の生成 |
| `v_horse_race_sequence` | 馬の全レース履歴をJSON配列で集約（時系列順） | Transformer / RNN 学習データ |

### 6-2. グラフ構造VIEW（GNN準備）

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
| `post_rating_keiba_book` (DECIMAL) | 競馬ブックレイティングを事後情報として保持（外部スクレイピングで取得、0.0～100.0） |
| `post_pace_position_4c_ratio` (DECIMAL) | 4コーナー順位率を事後情報として保持（`orchestration/derived_columns.py` で一括計算） |
| `interval_days` (INTEGER) | 前走間隔を事前に計算して保持（`orchestration/derived_columns.py` で一括計算） |

### 統計マテリアライズドビュー

| 改善項目 | 効果 |
|---------|------|
| `mv_horse_statistics` | 馬のキャリア通算成績を事前集計、JOINで即時利用 |
| `mv_jockey_statistics` | 騎手の通算成績を事前集計 |
| `mv_trainer_statistics` | 調教師の通算成績を事前集計 |
| `mv_jockey_trainer_statistics` | 騎手×調教師コンビの成績を事前集計 |
| `mv_jockey_course_statistics` | 騎手のコース別成績を事前集計 |
| `mv_jockey_statistics_period` | 騎手の直近30/90/365日の期間別成績を事前集計 |
| `mv_broodmare_sire_statistics` | 母父（BMS）の産駒成績を事前集計 |
| `mv_ml_features` | JSONB/配列を数値カラムに展開、Pandas/LightGBM で直接読み込み可能 |

### 分析用VIEW

| 改善項目 | 効果 |
|---------|------|
| `v_race_entries_valid` | 異常データの一貫した除外 |
| `v_horse_previous_races` | 前走データ取得の標準化 |
| `v_race_entries_with_pedigree` | 血統データの1回JOINでの取得 |
| `v_horse_race_sequence` | Transformer/RNN 向けの時系列JSON配列 |
| グラフ構造VIEW（4種） | GNN / Node2Vec 向けエッジリスト |

---

## 関連ドキュメント

- [30-views-analysis.md](30-views-analysis.md): 分析用VIEW
- [31-views-graph.md](31-views-graph.md): グラフ構造VIEW（GNN準備）
- [11-tables-races.md](11-tables-races.md): レース系テーブル定義
- [21-indexes.md](21-indexes.md): インデックス戦略（前走データ取得用インデックス等）
- [40-etl-overview.md](40-etl-overview.md): ETL データルール・SQL パターン
