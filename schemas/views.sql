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

CREATE OR REPLACE VIEW v_horse_previous_races AS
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
JOIN races r ON re.race_id = r.race_id
WHERE (re.exception_cd IS NULL OR re.exception_cd IN ('0', '4', '5', '6'))
ORDER BY r.date DESC;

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
-- データ量が膨大になるため、使用時はレース日付やグレードでフィルタリングすることを推奨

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
-- 6. 統計マテリアライズドビュー
-- =============================================================================
-- 統計データはrace_entriesテーブルから集計可能なため、マテリアライズドビューとして実装する。
-- 設計書: docs/database/13-tables-auxiliary.md, docs/database/50-ml-features.md

-- 6-0. mv_ml_features（機械学習用フラットビュー）
-- JSONB・配列を数値カラムに展開し、Pandas/LightGBM等で直接読み込み可能にする。設計書: 50-ml-features.md
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_ml_features AS
SELECT
    r.race_id,
    r.date,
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
CREATE INDEX IF NOT EXISTS idx_mv_ml_features_date ON mv_ml_features(date);
CREATE INDEX IF NOT EXISTS idx_mv_ml_features_course_date ON mv_ml_features(course_cd, date DESC);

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

-- 6-8. 一括更新プロシージャ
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
END;
$$;
