-- jvstable 分析用VIEW定義（テーブル作成後に実行）
-- 設計書: docs/database/30-views-analysis.md
-- 実行順: init-db → load-data（任意） → 本ファイル

-- =============================================================================
-- 1. 正常な出走のみをフィルタリングするVIEW
-- =============================================================================
-- 機械学習の学習データ作成時、出走取消・除外などの異常データを除外するVIEW
-- 異常区分（exception_cd）: '0'（異常なし）のみを対象とする

CREATE OR REPLACE VIEW v_race_entries_valid AS
SELECT *
FROM race_entries
WHERE exception_cd = '0';

-- =============================================================================
-- 2. 前走データフィルタリングVIEW
-- =============================================================================
-- 前走として扱うべきレースのみをフィルタリングするVIEW
-- 異常区分（exception_cd）の扱い:
--   - '0'（なし）: 正常 → 対象
--   - '1'（出走取消）: レース前離脱 → 対象外
--   - '2'（発走除外）: レース前離脱 → 対象外
--   - '3'（競走除外）: レース前離脱 → 対象外
--   - '4'（競走中止）: レース中離脱 → 対象（スタートしており、馬体に負荷がかかっている）
--   - '5'（失格）: レース後処分 → 対象（物理的には完走している）
--   - '6'（落馬再騎乗）: 完走 → 対象
--   - '7'（降着）: レース後の着順変更 → 対象（物理的には完走している）

CREATE OR REPLACE VIEW v_horse_previous_races AS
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

-- =============================================================================
-- 3. 出馬表+血統データ取得用VIEW
-- =============================================================================
-- 出馬表取得時に血統データも同時に取得するためのVIEW
-- 血統データはhorsesテーブルに3代まで非正規化されているため、JOINは1回のみ

CREATE OR REPLACE VIEW v_race_entries_with_pedigree AS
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

-- =============================================================================
-- 4. Deep Learning用シーケンスVIEW
-- =============================================================================
-- TransformerやRNN（LSTM/GRU）などのモデル学習用に、
-- 各馬の全レース履歴を時系列順のJSON配列として集約したVIEW
-- v_horse_previous_racesに依存しているため、上記の定義後に作成する

CREATE OR REPLACE VIEW v_horse_race_sequence AS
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
            'interval_days', interval_days,
            'running_style_type', running_style_type,
            'post_final_position', post_final_position,
            'post_time_sec', post_time_sec,
            'post_margin_length', post_margin_length,
            'post_position_3c', post_position_3c,
            'post_position_4c', post_position_4c,
            'post_last_3f_time', post_last_3f_time,
            'post_speed_figure', post_speed_figure,
            'post_pace_position_4c_ratio', post_pace_position_4c_ratio
        ) ORDER BY race_date ASC
    ) AS race_history
FROM v_horse_previous_races
GROUP BY horse_cd;

-- =============================================================================
-- 5. グラフ構造分析用VIEW（GNN準備）
-- =============================================================================
-- Graph Neural Networks (GNN) やEmbedding（Node2Vec等）の学習データ生成を支援する
-- エッジリスト形式のVIEW定義
-- 設計書: docs/database/31-views-graph.md

-- 5.1 血統グラフエッジ
-- 馬の親子関係をエッジリストとして抽出する

CREATE OR REPLACE VIEW v_graph_pedigree_edges AS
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

-- 5.2 人脈・関係グラフエッジ
-- 騎手、調教師、馬主の間の関係性をエッジリストとして抽出する

CREATE OR REPLACE VIEW v_graph_human_edges AS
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

-- 5.3 異質グラフエッジ
-- 馬、騎手、調教師、コース（環境）を含む異質グラフ（Heterogeneous Graph）のエッジリスト

CREATE OR REPLACE VIEW v_graph_hetero_edges AS
-- 1. Horse --[ridden_by]--> Jockey
SELECT
    horse_cd AS source_cd,
    'horse' AS source_type,
    jockey_cd AS target_cd,
    'jockey' AS target_type,
    'ridden_by' AS relation_type,
    COUNT(*)::numeric AS weight,
    NULL::jsonb AS edge_attr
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
    NULL::jsonb AS edge_attr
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

-- 5.4 競走関係グラフエッジ
-- 「誰が誰に勝ったか」という対戦関係（Competition Graph）のエッジリスト
-- ⚠ 性能警告:
--   - 1レースあたり最大 n*(n-1)/2 エッジ（18頭立て = 153エッジ）
--   - WHERE句なしの SELECT * は全年度の自己結合となり、極めて重い
--   - 必ず race_id / edge_attr->>'race_id' / edge_attr->>'grade_cd' 等でフィルタすること
--   - 大規模取得が必要な場合は MATERIALIZED VIEW化 または関数化を検討すること

CREATE OR REPLACE VIEW v_graph_competition_edges AS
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

-- =============================================================================
-- 5.5 外部サイト用レースID変換VIEW
-- =============================================================================
-- races テーブルの既存カラム（year, course_cd, round_number, day_number, race_number）
-- から各外部サイトのレースIDを計算する。
-- スクレイピング時の正引き（race_id → 外部サイトID）を主な用途とする。
--
-- 対象: JRA中央競馬のみ（course_cd '01'〜'10'）。
--   地方競馬（A8, G0 等）は round_number/day_number が '00' であり、
--   外部サイトのID体系が異なるため対象外とする。
--
-- 各サイトのID形式:
--   netkeiba:      YYYY + 場コード + 回次 + 日次 + R番号（12桁）
--   競馬新聞&SI:   YY + 場コード + 回次 + 日次 + R番号（10桁）= netkeiba の下10桁
--   競馬ブック:    YYYY + 回次 + KB場コード + 日次 + R番号（12桁）※独自の場コード体系
--
-- フィルタ:
--   1. JRA中央競馬のみ（course_cd '01'〜'10'）
--   2. CANCELLED（順延元の中止レコード）を除外
--   順延が発生した場合、順延元と順延先で同じ外部IDが生成されるため、
--   中止レコードをビューレベルで除外し、1外部ID=1レコードを保証する。
--   CANCELLED レコードの情報が必要な場合は races テーブルを直接参照すること。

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

-- =============================================================================
-- 6. 統計マテリアライズドビュー
-- =============================================================================
-- 統計データはrace_entriesテーブルから集計可能なため、マテリアライズドビューとして実装する。
-- 設計書: docs/database/13-tables-auxiliary.md, docs/database/50-ml-features.md

-- 6-0. mv_ml_features（機械学習用フラットビュー）
-- JSONB・配列を数値カラムに展開し、Pandas/LightGBM等で直接読み込み可能にする。設計書: 50-ml-features.md
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_ml_features AS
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

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_ml_features_race_id ON mv_ml_features(race_id);
CREATE INDEX IF NOT EXISTS idx_mv_ml_features_date ON mv_ml_features(race_date);
CREATE INDEX IF NOT EXISTS idx_mv_ml_features_course_date ON mv_ml_features(course_cd, race_date DESC);

-- 6-1. mv_horse_statistics（馬統計情報）
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_horse_statistics AS
SELECT 
    horse_cd,
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE post_final_position = 2) AS total_seconds,
    COUNT(*) FILTER (WHERE post_final_position = 3) AS total_thirds,
    ROUND(COUNT(*) FILTER (WHERE post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    ROUND(COUNT(*) FILTER (WHERE post_final_position <= 2)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS place_rate,
    ROUND(COUNT(*) FILTER (WHERE post_final_position <= 3)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS show_rate,
    MAX(race_date) AS last_race_date
FROM race_entries
WHERE post_final_position IS NOT NULL
GROUP BY horse_cd;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_horse_statistics_pk ON mv_horse_statistics(horse_cd);
CREATE INDEX IF NOT EXISTS idx_mv_horse_statistics_wins ON mv_horse_statistics(total_wins DESC);

-- 6-2. mv_jockey_statistics（騎手統計情報）
-- race_entries の非正規化カラム（race_date 等）のみ使用するため races との JOIN は不要
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_jockey_statistics AS
SELECT 
    jockey_cd,
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE post_final_position = 2) AS total_seconds,
    COUNT(*) FILTER (WHERE post_final_position = 3) AS total_thirds,
    ROUND(COUNT(*) FILTER (WHERE post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    ROUND(COUNT(*) FILTER (WHERE post_final_position <= 2)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS place_rate,
    ROUND(COUNT(*) FILTER (WHERE post_final_position <= 3)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS show_rate,
    MAX(race_date) AS last_race_date
FROM race_entries
WHERE post_final_position IS NOT NULL
GROUP BY jockey_cd;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_jockey_statistics_pk ON mv_jockey_statistics(jockey_cd);
CREATE INDEX IF NOT EXISTS idx_mv_jockey_statistics_wins ON mv_jockey_statistics(total_wins DESC);

-- 6-3. mv_trainer_statistics（調教師統計情報）
-- race_entries の非正規化カラムのみ使用するため races との JOIN は不要
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_trainer_statistics AS
SELECT 
    trainer_cd,
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE post_final_position <= 3) AS total_top3,
    ROUND(COUNT(*) FILTER (WHERE post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    ROUND(COUNT(*) FILTER (WHERE post_final_position <= 3)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS show_rate,
    MAX(race_date) AS last_race_date
FROM race_entries
WHERE post_final_position IS NOT NULL
GROUP BY trainer_cd;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_trainer_statistics_pk ON mv_trainer_statistics(trainer_cd);

-- 6-4. mv_jockey_trainer_statistics（騎手×調教師コンビ統計）
-- race_entries の非正規化カラムのみ使用するため races との JOIN は不要
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_jockey_trainer_statistics AS
SELECT 
    jockey_cd,
    trainer_cd,
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE post_final_position <= 3) AS total_top3,
    ROUND(COUNT(*) FILTER (WHERE post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    MAX(race_date) AS last_race_date
FROM race_entries
WHERE post_final_position IS NOT NULL
GROUP BY jockey_cd, trainer_cd;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_jockey_trainer_statistics_pk ON mv_jockey_trainer_statistics(jockey_cd, trainer_cd);

-- 6-5. mv_jockey_course_statistics（騎手別コース成績統計）
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_jockey_course_statistics AS
SELECT
    re.jockey_cd,
    r.course_cd,
    r.track_cd,
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE re.post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE re.post_final_position <= 3) AS total_top3,
    ROUND(COUNT(*) FILTER (WHERE re.post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    MAX(re.race_date) AS last_race_date
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE re.post_final_position IS NOT NULL
GROUP BY re.jockey_cd, r.course_cd, r.track_cd;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_jockey_course_statistics_pk ON mv_jockey_course_statistics(jockey_cd, course_cd, track_cd);

-- 6-6. mv_jockey_statistics_period（騎手期間別統計）
-- 騎手の直近30日/90日/365日の期間別統計を提供する。
-- race_entries の非正規化カラム（race_date）のみ使用するため races との JOIN は不要。
-- race_date はパーティションキーでもあり、期間フィルタでパーティションプルーニングが効く。
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_jockey_statistics_period AS
SELECT 
    jockey_cd,
    '30days' AS period_type,
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE post_final_position <= 3) AS total_top3,
    ROUND(COUNT(*) FILTER (WHERE post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    ROUND(COUNT(*) FILTER (WHERE post_final_position <= 3)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS show_rate,
    MAX(race_date) AS last_race_date
FROM race_entries
WHERE post_final_position IS NOT NULL
  AND race_date >= CURRENT_DATE - INTERVAL '30 days'
GROUP BY jockey_cd

UNION ALL

SELECT 
    jockey_cd,
    '90days' AS period_type,
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE post_final_position <= 3) AS total_top3,
    ROUND(COUNT(*) FILTER (WHERE post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    ROUND(COUNT(*) FILTER (WHERE post_final_position <= 3)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS show_rate,
    MAX(race_date) AS last_race_date
FROM race_entries
WHERE post_final_position IS NOT NULL
  AND race_date >= CURRENT_DATE - INTERVAL '90 days'
GROUP BY jockey_cd

UNION ALL

SELECT 
    jockey_cd,
    '365days' AS period_type,
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE post_final_position <= 3) AS total_top3,
    ROUND(COUNT(*) FILTER (WHERE post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    ROUND(COUNT(*) FILTER (WHERE post_final_position <= 3)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS show_rate,
    MAX(race_date) AS last_race_date
FROM race_entries
WHERE post_final_position IS NOT NULL
  AND race_date >= CURRENT_DATE - INTERVAL '365 days'
GROUP BY jockey_cd;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_jockey_statistics_period_pk ON mv_jockey_statistics_period(jockey_cd, period_type);
CREATE INDEX IF NOT EXISTS idx_mv_jockey_statistics_period_wins ON mv_jockey_statistics_period(period_type, total_wins DESC);

-- 6-7. mv_broodmare_sire_statistics（母父（BMS）成績統計）
-- 母父（Broodmare Sire、BMS）の成績統計を提供する。
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_broodmare_sire_statistics AS
SELECT 
    h.dam_sire_cd AS broodmare_sire_cd,
    h.dam_sire_name AS broodmare_sire_name,
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE re.post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE re.post_final_position <= 3) AS total_top3,
    ROUND(COUNT(*) FILTER (WHERE re.post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    ROUND(COUNT(*) FILTER (WHERE re.post_final_position <= 3)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS show_rate,
    AVG(re.post_final_position) AS avg_position,
    MAX(re.race_date) AS last_race_date
FROM race_entries re
JOIN horses h ON re.horse_cd = h.horse_cd
WHERE re.post_final_position IS NOT NULL
  AND h.dam_sire_cd IS NOT NULL
  AND h.dam_sire_cd <> '0000000000'
GROUP BY h.dam_sire_cd, h.dam_sire_name;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_broodmare_sire_statistics_pk ON mv_broodmare_sire_statistics(broodmare_sire_cd);
CREATE INDEX IF NOT EXISTS idx_mv_broodmare_sire_statistics_wins ON mv_broodmare_sire_statistics(total_wins DESC);

-- 6-9. mv_sire_statistics（種牡馬統計情報）
-- 父馬（Sire）の産駒成績統計。mv_broodmare_sire_statistics（BMS）と対になる。
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_sire_statistics AS
SELECT 
    h.sire_cd,
    h.sire_name,
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE re.post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE re.post_final_position <= 3) AS total_top3,
    ROUND(COUNT(*) FILTER (WHERE re.post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    ROUND(COUNT(*) FILTER (WHERE re.post_final_position <= 3)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS show_rate,
    AVG(re.post_final_position) AS avg_position,
    COUNT(DISTINCT re.horse_cd) AS total_offspring,
    MAX(re.race_date) AS last_race_date
FROM race_entries re
JOIN horses h ON re.horse_cd = h.horse_cd
WHERE re.post_final_position IS NOT NULL
  AND h.sire_cd IS NOT NULL
  AND h.sire_cd <> '0000000000'
GROUP BY h.sire_cd, h.sire_name;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_sire_statistics_pk ON mv_sire_statistics(sire_cd);
CREATE INDEX IF NOT EXISTS idx_mv_sire_statistics_wins ON mv_sire_statistics(total_wins DESC);

-- 6-10. mv_horse_course_statistics（馬別コース成績統計）
-- 馬のコース・トラック・距離カテゴリ別成績。コース適性は予測精度に直結する特徴量。
-- distance は 200m 刻みでカテゴリ化（1000-1200 → 1200, 1400 → 1400, ...）
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_horse_course_statistics AS
SELECT
    re.horse_cd,
    re.course_cd,
    re.track_cd,
    re.distance,
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE re.post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE re.post_final_position <= 3) AS total_top3,
    ROUND(COUNT(*) FILTER (WHERE re.post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    ROUND(COUNT(*) FILTER (WHERE re.post_final_position <= 3)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS show_rate,
    AVG(re.post_final_position) AS avg_position,
    MAX(re.race_date) AS last_race_date
FROM race_entries re
WHERE re.post_final_position IS NOT NULL
  AND re.course_cd IS NOT NULL
GROUP BY re.horse_cd, re.course_cd, re.track_cd, re.distance;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_horse_course_statistics_pk ON mv_horse_course_statistics(horse_cd, course_cd, track_cd, distance);
CREATE INDEX IF NOT EXISTS idx_mv_horse_course_statistics_horse ON mv_horse_course_statistics(horse_cd);

-- 6-11. mv_horse_statistics_recent（馬直近成績統計）
-- 馬の直近30日/90日/365日の期間別統計。好調・不調の判定に利用。
-- mv_jockey_statistics_period と同一パターン。
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_horse_statistics_recent AS
SELECT 
    horse_cd,
    '30days' AS period_type,
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE post_final_position <= 3) AS total_top3,
    ROUND(COUNT(*) FILTER (WHERE post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    ROUND(COUNT(*) FILTER (WHERE post_final_position <= 3)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS show_rate,
    AVG(post_final_position) AS avg_position,
    MAX(race_date) AS last_race_date
FROM race_entries
WHERE post_final_position IS NOT NULL
  AND race_date >= CURRENT_DATE - INTERVAL '30 days'
GROUP BY horse_cd

UNION ALL

SELECT 
    horse_cd,
    '90days' AS period_type,
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE post_final_position <= 3) AS total_top3,
    ROUND(COUNT(*) FILTER (WHERE post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    ROUND(COUNT(*) FILTER (WHERE post_final_position <= 3)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS show_rate,
    AVG(post_final_position) AS avg_position,
    MAX(race_date) AS last_race_date
FROM race_entries
WHERE post_final_position IS NOT NULL
  AND race_date >= CURRENT_DATE - INTERVAL '90 days'
GROUP BY horse_cd

UNION ALL

SELECT 
    horse_cd,
    '365days' AS period_type,
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE post_final_position <= 3) AS total_top3,
    ROUND(COUNT(*) FILTER (WHERE post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    ROUND(COUNT(*) FILTER (WHERE post_final_position <= 3)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS show_rate,
    AVG(post_final_position) AS avg_position,
    MAX(race_date) AS last_race_date
FROM race_entries
WHERE post_final_position IS NOT NULL
  AND race_date >= CURRENT_DATE - INTERVAL '365 days'
GROUP BY horse_cd;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_horse_statistics_recent_pk ON mv_horse_statistics_recent(horse_cd, period_type);
CREATE INDEX IF NOT EXISTS idx_mv_horse_statistics_recent_wins ON mv_horse_statistics_recent(period_type, total_wins DESC);

-- 6-12. mv_trainer_course_statistics（調教師別コース成績統計）
-- 調教師のコース・トラック別成績。mv_jockey_course_statistics と同一パターン。
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_trainer_course_statistics AS
SELECT
    re.trainer_cd,
    re.course_cd,
    re.track_cd,
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE re.post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE re.post_final_position <= 3) AS total_top3,
    ROUND(COUNT(*) FILTER (WHERE re.post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    MAX(re.race_date) AS last_race_date
FROM race_entries re
WHERE re.post_final_position IS NOT NULL
  AND re.course_cd IS NOT NULL
GROUP BY re.trainer_cd, re.course_cd, re.track_cd;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_trainer_course_statistics_pk ON mv_trainer_course_statistics(trainer_cd, course_cd, track_cd);

-- 6-13. mv_sire_course_statistics（種牡馬コース適性統計）
-- 種牡馬のコース・トラック・距離別産駒成績。
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_sire_course_statistics AS
SELECT 
    h.sire_cd,
    re.course_cd,
    re.track_cd,
    re.distance,
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE re.post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE re.post_final_position <= 3) AS total_top3,
    ROUND(COUNT(*) FILTER (WHERE re.post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    ROUND(COUNT(*) FILTER (WHERE re.post_final_position <= 3)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS show_rate,
    AVG(re.post_final_position) AS avg_position,
    MAX(re.race_date) AS last_race_date
FROM race_entries re
JOIN horses h ON re.horse_cd = h.horse_cd
WHERE re.post_final_position IS NOT NULL
  AND h.sire_cd IS NOT NULL
  AND h.sire_cd <> '0000000000'
  AND re.course_cd IS NOT NULL
GROUP BY h.sire_cd, re.course_cd, re.track_cd, re.distance;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_sire_course_statistics_pk ON mv_sire_course_statistics(sire_cd, course_cd, track_cd, distance);
CREATE INDEX IF NOT EXISTS idx_mv_sire_course_statistics_sire ON mv_sire_course_statistics(sire_cd);

-- =============================================================================
-- 7. LightGBM用 出走馬総合特徴量VIEW
-- =============================================================================
-- 出走馬の基本情報 + 統計 + 血統 + レースレベル特徴量 + 前走5走フラット展開を
-- 1クエリで取得可能にする統合VIEW。
-- LightGBM等の勾配ブースティングモデルに直接投入可能なフラットDataFrameを生成する。
-- 設計書: docs/database/30-views-analysis.md §5

CREATE OR REPLACE VIEW v_ml_entry_all_features AS
SELECT
    -- ========================================
    -- 出走馬基本情報（race_entries）
    -- ========================================
    re.race_id,
    re.horse_number,
    re.bracket_number,
    re.horse_cd,
    re.horse_sex_cd,
    re.horse_age,
    re.jockey_cd,
    re.trainer_cd,
    re.owner_cd,
    re.impost_weight,
    re.body_weight,
    re.weight_diff,
    re.odds,
    re.popularity,
    re.interval_days,
    re.blinker,
    re.apprentice_cd,
    re.running_style_type,
    -- 事後情報（学習時のターゲット / 事後特徴量）
    re.post_final_position,
    re.post_time_sec,
    re.post_margin_length,
    re.post_position_4c,
    re.post_last_3f_time,
    re.post_speed_figure,
    re.post_speed_figure_nishida,
    re.post_pace_position_4c_ratio,
    re.post_dm_time,
    re.post_dm_rank,
    -- 冗長カラム（race_entries 自体に保持）
    re.race_date,
    re.course_cd,
    re.track_cd,
    re.distance,
    re.track_condition_cd,

    -- ========================================
    -- レースレベル特徴量（mv_ml_features）
    -- ========================================
    ml.weather_cd,
    ml.lap_time_01, ml.lap_time_02, ml.lap_time_03,
    ml.lap_time_04, ml.lap_time_05,

    -- ========================================
    -- 血統情報（horses）
    -- ========================================
    h.sire_cd,
    h.dam_cd,
    h.dam_sire_cd,
    h.sire_sire_cd,
    h.breed_cd,

    -- ========================================
    -- 馬統計（mv_horse_statistics）
    -- ========================================
    hs.total_starts  AS horse_total_starts,
    hs.win_rate      AS horse_win_rate,
    hs.place_rate    AS horse_place_rate,
    hs.show_rate     AS horse_show_rate,

    -- ========================================
    -- 騎手統計（mv_jockey_statistics）
    -- ========================================
    js.total_starts  AS jockey_total_starts,
    js.win_rate      AS jockey_win_rate,
    js.place_rate    AS jockey_place_rate,

    -- ========================================
    -- 調教師統計（mv_trainer_statistics）
    -- ========================================
    ts.total_starts  AS trainer_total_starts,
    ts.win_rate      AS trainer_win_rate,
    ts.show_rate     AS trainer_show_rate,

    -- ========================================
    -- 騎手×調教師コンビ統計（mv_jockey_trainer_statistics）
    -- ========================================
    jts.total_starts AS jt_total_starts,
    jts.win_rate     AS jt_win_rate,

    -- ========================================
    -- 騎手コース統計（mv_jockey_course_statistics）
    -- ========================================
    jcs.total_starts AS jockey_course_total_starts,
    jcs.win_rate     AS jockey_course_win_rate,

    -- ========================================
    -- BMS統計（mv_broodmare_sire_statistics）
    -- ========================================
    bms.total_starts AS bms_total_starts,
    bms.win_rate     AS bms_win_rate,
    bms.show_rate    AS bms_show_rate,
    bms.avg_position AS bms_avg_position,

    -- ========================================
    -- 前走1（最新）
    -- ========================================
    p1.post_final_position AS prev1_position,
    p1.post_time_sec       AS prev1_time_sec,
    p1.post_last_3f_time   AS prev1_last_3f,
    p1.post_speed_figure   AS prev1_speed_figure,
    p1.post_margin_length  AS prev1_margin,
    p1.odds                AS prev1_odds,
    p1.popularity          AS prev1_popularity,
    p1.distance            AS prev1_distance,
    p1.track_cd            AS prev1_track_cd,
    p1.track_condition_cd  AS prev1_condition,
    p1.impost_weight       AS prev1_impost,
    (re.race_date - p1.race_date) AS prev1_interval,

    -- ========================================
    -- 前走2
    -- ========================================
    p2.post_final_position AS prev2_position,
    p2.post_time_sec       AS prev2_time_sec,
    p2.post_last_3f_time   AS prev2_last_3f,
    p2.post_speed_figure   AS prev2_speed_figure,
    p2.distance            AS prev2_distance,
    p2.track_cd            AS prev2_track_cd,
    (re.race_date - p2.race_date) AS prev2_interval,

    -- ========================================
    -- 前走3
    -- ========================================
    p3.post_final_position AS prev3_position,
    p3.post_time_sec       AS prev3_time_sec,
    p3.post_speed_figure   AS prev3_speed_figure,

    -- ========================================
    -- 前走4
    -- ========================================
    p4.post_final_position AS prev4_position,
    p4.post_time_sec       AS prev4_time_sec,
    p4.post_speed_figure   AS prev4_speed_figure,

    -- ========================================
    -- 前走5
    -- ========================================
    p5.post_final_position AS prev5_position,
    p5.post_time_sec       AS prev5_time_sec,
    p5.post_speed_figure   AS prev5_speed_figure

FROM race_entries re
JOIN mv_ml_features ml ON re.race_id = ml.race_id
JOIN horses h ON re.horse_cd = h.horse_cd
LEFT JOIN mv_horse_statistics hs ON re.horse_cd = hs.horse_cd
LEFT JOIN mv_jockey_statistics js ON re.jockey_cd = js.jockey_cd
LEFT JOIN mv_trainer_statistics ts ON re.trainer_cd = ts.trainer_cd
LEFT JOIN mv_jockey_trainer_statistics jts
    ON re.jockey_cd = jts.jockey_cd AND re.trainer_cd = jts.trainer_cd
LEFT JOIN mv_jockey_course_statistics jcs
    ON re.jockey_cd = jcs.jockey_cd AND re.course_cd = jcs.course_cd AND re.track_cd = jcs.track_cd
LEFT JOIN mv_broodmare_sire_statistics bms
    ON h.dam_sire_cd = bms.broodmare_sire_cd
-- 前走1（最新）
LEFT JOIN LATERAL (
    SELECT race_date, post_final_position, post_time_sec, post_last_3f_time,
           post_speed_figure, post_margin_length, odds, popularity,
           distance, track_cd, track_condition_cd, impost_weight
    FROM race_entries prev
    WHERE prev.horse_cd = re.horse_cd
      AND prev.race_date < re.race_date
      AND (prev.exception_cd IS NULL OR prev.exception_cd IN ('0', '4', '5', '6', '7'))
    ORDER BY prev.race_date DESC
    LIMIT 1
) p1 ON TRUE
-- 前走2
LEFT JOIN LATERAL (
    SELECT race_date, post_final_position, post_time_sec, post_last_3f_time,
           post_speed_figure, distance, track_cd
    FROM race_entries prev
    WHERE prev.horse_cd = re.horse_cd
      AND prev.race_date < p1.race_date
      AND (prev.exception_cd IS NULL OR prev.exception_cd IN ('0', '4', '5', '6', '7'))
    ORDER BY prev.race_date DESC
    LIMIT 1
) p2 ON p1.race_date IS NOT NULL
-- 前走3
LEFT JOIN LATERAL (
    SELECT race_date, post_final_position, post_time_sec, post_speed_figure
    FROM race_entries prev
    WHERE prev.horse_cd = re.horse_cd
      AND prev.race_date < p2.race_date
      AND (prev.exception_cd IS NULL OR prev.exception_cd IN ('0', '4', '5', '6', '7'))
    ORDER BY prev.race_date DESC
    LIMIT 1
) p3 ON p2.race_date IS NOT NULL
-- 前走4
LEFT JOIN LATERAL (
    SELECT race_date, post_final_position, post_time_sec, post_speed_figure
    FROM race_entries prev
    WHERE prev.horse_cd = re.horse_cd
      AND prev.race_date < p3.race_date
      AND (prev.exception_cd IS NULL OR prev.exception_cd IN ('0', '4', '5', '6', '7'))
    ORDER BY prev.race_date DESC
    LIMIT 1
) p4 ON p3.race_date IS NOT NULL
-- 前走5
LEFT JOIN LATERAL (
    SELECT race_date, post_final_position, post_time_sec, post_speed_figure
    FROM race_entries prev
    WHERE prev.horse_cd = re.horse_cd
      AND prev.race_date < p4.race_date
      AND (prev.exception_cd IS NULL OR prev.exception_cd IN ('0', '4', '5', '6', '7'))
    ORDER BY prev.race_date DESC
    LIMIT 1
) p5 ON p4.race_date IS NOT NULL
WHERE re.is_cancelled = FALSE;

-- =============================================================================
-- 8. 統計MV一括更新プロシージャ
-- =============================================================================

-- 6-8. 一括更新プロシージャ
-- 実行方法:
--   (A) CLI: jvstable refresh-statistics
--   (B) SQL: CALL refresh_all_statistics();
-- スケジュール:
--   pg_cron を使用する場合は init.sql の pg_cron セクションにジョブを追加する。
--   本プロジェクトでは CLI (A) をバッチスクリプトから呼び出す運用を推奨する。
CREATE OR REPLACE PROCEDURE refresh_all_statistics()
LANGUAGE plpgsql AS $$
BEGIN
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_ml_features;
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_horse_statistics;
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_jockey_statistics;
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_trainer_statistics;
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_jockey_trainer_statistics;
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_jockey_course_statistics;
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_jockey_statistics_period;
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_broodmare_sire_statistics;
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_sire_statistics;
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_horse_course_statistics;
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_horse_statistics_recent;
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_trainer_course_statistics;
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_sire_course_statistics;
END;
$$;
