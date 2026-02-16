-- jvstable 分析用VIEW定義（テーブル作成後に実行）
-- 設計書: docs/database/30-views-analysis.md, docs/database/34-materialized-views.md
-- 実行順: init-db → load-data（任意） → 本ファイル
--
-- 共通ベースライン条件（再設計書 §2.2）:
--   WHERE data_division IN ('7', '6')   -- JRA 確定＋速報のみ
--     AND is_cancelled = false
--     AND post_final_position > 0       -- 統計 MV 用（有効出走のみ）
--     AND horse_cd != '0000000000'      -- プレースホルダ除外

-- =============================================================================
-- 1. 正常な出走のみをフィルタリングするVIEW
-- =============================================================================
-- ⚠ 破壊的変更（再設計書 §2.4.1）:
--   旧定義は exception_cd = '0' のみでフィルタしており、地方・海外を含む全データソースを返していた。
--   新定義では data_division IN ('7','6') を追加し、JRA の確定＋速報データに限定する。
--   地方・海外の正常出走が必要な場合は race_entries テーブルを直接参照すること。

CREATE OR REPLACE VIEW v_race_entries_valid AS
SELECT *
FROM race_entries
WHERE data_division IN ('7', '6')
  AND is_cancelled = false
  AND exception_cd = '0';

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
--
-- ⚠ カラム追加のため DROP → CREATE が必要（CREATE OR REPLACE ではカラム変更不可）
-- CASCADE で v_horse_race_sequence も自動削除される（直後に再作成）

DROP VIEW IF EXISTS v_horse_previous_races CASCADE;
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
    re.post_speed_figure_nishida,      -- 再設計書 §2.4.2 で追加
    re.post_pace_position_4c_ratio,
    re.exception_cd
FROM race_entries re
JOIN races r ON re.race_id = r.race_id  -- race_name, grade_cd, weather_cd のために必要
WHERE re.data_division IN ('7', '6')    -- JRA 確定＋速報のみ
  AND re.is_cancelled = false
  AND (re.exception_cd IS NULL OR re.exception_cd IN ('0', '4', '5', '6', '7'))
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
  AND data_division IN ('7', '6')       -- JRA のみ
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
  AND data_division IN ('7', '6')       -- JRA のみ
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
  AND data_division IN ('7', '6')       -- JRA のみ
GROUP BY horse_cd, trainer_cd

UNION ALL

-- 3. Horse --[raced_at]--> Course
SELECT
    re.horse_cd AS source_cd,
    'horse' AS source_type,
    re.course_cd || '-' || re.track_cd || '-' || re.distance AS target_cd,
    'course' AS target_type,
    'raced_at' AS relation_type,
    COUNT(*)::numeric AS weight,
    jsonb_build_object(
        'best_pos', MIN(re.post_final_position),
        'avg_pos', AVG(re.post_final_position)
    ) AS edge_attr
FROM race_entries re
WHERE re.data_division IN ('7', '6')    -- JRA のみ
  AND re.post_final_position > 0
GROUP BY re.horse_cd, re.course_cd, re.track_cd, re.distance;

-- 5.4 競走関係グラフエッジ
-- 「誰が誰に勝ったか」という対戦関係（Competition Graph）のエッジリスト
-- ⚠ 性能警告:
--   - 1レースあたり最大 n*(n-1)/2 エッジ（18頭立て = 153エッジ）
--   - WHERE句なしの SELECT * は全年度の自己結合となり、極めて重い
--   - 必ず race_id / edge_attr->>'race_id' / edge_attr->>'grade_cd' 等でフィルタすること
--   - 大規模取得が必要な場合は MATERIALIZED VIEW化 または関数化を検討すること
--
-- 注意: edge_attr の track_condition_cd は races.track_condition_cd（芝馬場状態コード）を
-- 使用している。ダートレースでは races.track_moisture が該当するが、現行設計からの
-- 継承であり、将来的に track_cd に応じた分岐を検討すること。

CREATE OR REPLACE VIEW v_graph_competition_edges AS
SELECT
    winner.horse_cd AS source_cd,
    loser.horse_cd AS target_cd,
    'beat'::text AS relation_type,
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
WHERE winner.data_division IN ('7', '6')    -- JRA のみ
  AND loser.data_division IN ('7', '6')     -- JRA のみ
  AND winner.post_final_position > 0
  AND loser.post_final_position > 0;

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
-- 再設計書 §2.3 に基づき、全 MV にベースライン条件を適用する。
-- 設計書: docs/database/13-tables-auxiliary.md, docs/database/50-ml-features.md

-- 廃止 MV の DROP（CURRENT_DATE 依存、再設計書 §2.3.2）
-- 既存 DB に残っている場合に備えて apply-views 実行時にも安全に DROP する
DROP MATERIALIZED VIEW IF EXISTS mv_horse_statistics_recent CASCADE;
DROP MATERIALIZED VIEW IF EXISTS mv_jockey_statistics_period CASCADE;

-- 6-0. mv_ml_features（機械学習用レースレベル特徴量）
-- races テーブルの JSONB・配列・VARCHAR を数値カラムに展開し、
-- Pandas/LightGBM 等で直接読み込み可能にする。
-- 再設計書 §2.3.3: JRA 10 場限定、新カラム追加、corner_*_pos 削除
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_ml_features AS
SELECT
    r.race_id,
    r.race_date,
    r.course_cd,
    r.distance,
    r.track_cd,
    r.weather_cd,
    r.track_condition_cd,
    r.grade_cd,
    r.race_type,
    r.entry_count,
    r.starter_count,
    EXTRACT(HOUR FROM r.start_time_value) * 60
        + EXTRACT(MINUTE FROM r.start_time_value)  AS start_time_minutes,
    (r.post_first_3f_time)::numeric(4,1) / 10.0    AS post_first_3f_time,
    (r.post_last_3f_time)::numeric(4,1) / 10.0     AS race_last_3f_time,

    -- ラップタイムの展開（NUMERIC[]配列から個別カラムへ、10ハロン分）
    r.post_lap_time[1]  AS lap_time_01,
    r.post_lap_time[2]  AS lap_time_02,
    r.post_lap_time[3]  AS lap_time_03,
    r.post_lap_time[4]  AS lap_time_04,
    r.post_lap_time[5]  AS lap_time_05,
    r.post_lap_time[6]  AS lap_time_06,
    r.post_lap_time[7]  AS lap_time_07,
    r.post_lap_time[8]  AS lap_time_08,
    r.post_lap_time[9]  AS lap_time_09,
    r.post_lap_time[10] AS lap_time_10,

    -- 払い戻し情報の展開（JSONB配列から個別カラムへ、3着まで）
    (r.post_prize_money->>0)::DECIMAL(12, 0) AS prize_money_1st,
    (r.post_prize_money->>1)::DECIMAL(12, 0) AS prize_money_2nd,
    (r.post_prize_money->>2)::DECIMAL(12, 0) AS prize_money_3rd

FROM races r
WHERE r.course_cd IN ('01','02','03','04','05','06','07','08','09','10')  -- JRA 10場限定
  AND r.post_lap_time IS NOT NULL;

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
WHERE data_division IN ('7', '6')
  AND is_cancelled = false
  AND post_final_position > 0
  AND horse_cd != '0000000000'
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
WHERE data_division IN ('7', '6')
  AND is_cancelled = false
  AND post_final_position > 0
  AND horse_cd != '0000000000'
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
WHERE data_division IN ('7', '6')
  AND is_cancelled = false
  AND post_final_position > 0
  AND horse_cd != '0000000000'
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
WHERE data_division IN ('7', '6')
  AND is_cancelled = false
  AND post_final_position > 0
  AND horse_cd != '0000000000'
GROUP BY jockey_cd, trainer_cd;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_jockey_trainer_statistics_pk ON mv_jockey_trainer_statistics(jockey_cd, trainer_cd);

-- 6-5. mv_jockey_course_statistics（騎手別コース成績統計）
-- 再設計書 §2.3.1: race_entries の冗長化カラム re.course_cd, re.track_cd を直接使用し、
-- 不要な JOIN races を除去した（パフォーマンス改善）。JRA 10 場限定フィルタを追加。
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_jockey_course_statistics AS
SELECT
    re.jockey_cd,
    re.course_cd,
    re.track_cd,
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE re.post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE re.post_final_position <= 3) AS total_top3,
    ROUND(COUNT(*) FILTER (WHERE re.post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    MAX(re.race_date) AS last_race_date
FROM race_entries re
WHERE re.data_division IN ('7', '6')
  AND re.is_cancelled = false
  AND re.post_final_position > 0
  AND re.horse_cd != '0000000000'
  AND re.course_cd IN ('01','02','03','04','05','06','07','08','09','10')  -- JRA 10場限定
GROUP BY re.jockey_cd, re.course_cd, re.track_cd;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_jockey_course_statistics_pk ON mv_jockey_course_statistics(jockey_cd, course_cd, track_cd);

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
WHERE re.data_division IN ('7', '6')
  AND re.is_cancelled = false
  AND re.post_final_position > 0
  AND re.horse_cd != '0000000000'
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
WHERE re.data_division IN ('7', '6')
  AND re.is_cancelled = false
  AND re.post_final_position > 0
  AND re.horse_cd != '0000000000'
  AND h.sire_cd IS NOT NULL
  AND h.sire_cd <> '0000000000'
GROUP BY h.sire_cd, h.sire_name;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_sire_statistics_pk ON mv_sire_statistics(sire_cd);
CREATE INDEX IF NOT EXISTS idx_mv_sire_statistics_wins ON mv_sire_statistics(total_wins DESC);

-- 6-10. mv_horse_course_statistics（馬別コース成績統計）
-- 馬のコース・トラック・距離カテゴリ別成績。コース適性は予測精度に直結する特徴量。
-- JRA 10 場限定フィルタを追加。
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
WHERE re.data_division IN ('7', '6')
  AND re.is_cancelled = false
  AND re.post_final_position > 0
  AND re.horse_cd != '0000000000'
  AND re.course_cd IN ('01','02','03','04','05','06','07','08','09','10')  -- JRA 10場限定
GROUP BY re.horse_cd, re.course_cd, re.track_cd, re.distance;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_horse_course_statistics_pk ON mv_horse_course_statistics(horse_cd, course_cd, track_cd, distance);
CREATE INDEX IF NOT EXISTS idx_mv_horse_course_statistics_horse ON mv_horse_course_statistics(horse_cd);

-- 6-12. mv_trainer_course_statistics（調教師別コース成績統計）
-- 調教師のコース・トラック別成績。JRA 10 場限定フィルタを追加。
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
WHERE re.data_division IN ('7', '6')
  AND re.is_cancelled = false
  AND re.post_final_position > 0
  AND re.horse_cd != '0000000000'
  AND re.course_cd IN ('01','02','03','04','05','06','07','08','09','10')  -- JRA 10場限定
GROUP BY re.trainer_cd, re.course_cd, re.track_cd;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_trainer_course_statistics_pk ON mv_trainer_course_statistics(trainer_cd, course_cd, track_cd);

-- 6-13. mv_sire_course_statistics（種牡馬コース適性統計）
-- 種牡馬のコース・トラック・距離別産駒成績。JRA 10 場限定フィルタを追加。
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
WHERE re.data_division IN ('7', '6')
  AND re.is_cancelled = false
  AND re.post_final_position > 0
  AND re.horse_cd != '0000000000'
  AND h.sire_cd IS NOT NULL
  AND h.sire_cd <> '0000000000'
  AND re.course_cd IN ('01','02','03','04','05','06','07','08','09','10')  -- JRA 10場限定
GROUP BY h.sire_cd, re.course_cd, re.track_cd, re.distance;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_sire_course_statistics_pk ON mv_sire_course_statistics(sire_cd, course_cd, track_cd, distance);
CREATE INDEX IF NOT EXISTS idx_mv_sire_course_statistics_sire ON mv_sire_course_statistics(sire_cd);

-- =============================================================================
-- 6-F. CURRENT_DATE 依存 MV の代替: SQL 関数（再設計書 §2.3.2）
-- =============================================================================
-- mv_horse_statistics_recent と mv_jockey_statistics_period は CURRENT_DATE に依存しており、
-- MV リフレッシュ時点の統計しか返せない構造的欠陥がある。これらを廃止し、
-- 指定日を基準に直近 N 日の統計を計算する軽量 SQL 関数で代替する。
-- 学習時は Python パイプラインで時点ベースの統計を構築する。

CREATE OR REPLACE FUNCTION fn_horse_recent_stats(
    p_horse_cd varchar, p_base_date date, p_days int
) RETURNS TABLE (
    total_starts bigint, total_wins bigint, win_rate numeric,
    show_rate numeric, avg_position numeric
) AS $$
    SELECT
        count(*),
        count(*) FILTER (WHERE post_final_position = 1),
        round(count(*) FILTER (WHERE post_final_position = 1)::numeric
              / NULLIF(count(*), 0)::numeric, 3),
        round(count(*) FILTER (WHERE post_final_position <= 3)::numeric
              / NULLIF(count(*), 0)::numeric, 3),
        avg(post_final_position)
    FROM race_entries
    WHERE horse_cd = p_horse_cd
      AND data_division IN ('7', '6')
      AND is_cancelled = false
      AND post_final_position > 0
      AND horse_cd != '0000000000'
      AND race_date >= p_base_date - (p_days * INTERVAL '1 day')
      AND race_date < p_base_date
$$ LANGUAGE sql STABLE;

CREATE OR REPLACE FUNCTION fn_jockey_recent_stats(
    p_jockey_cd varchar, p_base_date date, p_days int
) RETURNS TABLE (
    total_starts bigint, total_wins bigint, win_rate numeric,
    show_rate numeric, avg_position numeric
) AS $$
    SELECT
        count(*),
        count(*) FILTER (WHERE post_final_position = 1),
        round(count(*) FILTER (WHERE post_final_position = 1)::numeric
              / NULLIF(count(*), 0)::numeric, 3),
        round(count(*) FILTER (WHERE post_final_position <= 3)::numeric
              / NULLIF(count(*), 0)::numeric, 3),
        avg(post_final_position)
    FROM race_entries
    WHERE jockey_cd = p_jockey_cd
      AND data_division IN ('7', '6')
      AND is_cancelled = false
      AND post_final_position > 0
      AND horse_cd != '0000000000'
      AND race_date >= p_base_date - (p_days * INTERVAL '1 day')
      AND race_date < p_base_date
$$ LANGUAGE sql STABLE;

-- =============================================================================
-- 7. ML用ビュー（3層構造、再設計書 §2.4.5）
-- =============================================================================
-- 旧 v_ml_entry_all_features（88カラム・5段LATERAL JOIN）を廃止し、
-- 責務ごとの 3 層構造に再編する:
--   層 1: v_ml_features       -- レース前特徴量（Features のみ、推論時にも使用可能）
--   層 2: v_ml_train_dataset  -- Features + Labels（学習用）
--   層 3: 過去走参照           -- Python パイプラインに移管（LATERAL JOIN 廃止）

-- 旧ビューが既存 DB に残っている場合に備えて DROP
DROP VIEW IF EXISTS v_ml_entry_all_features CASCADE;

-- 7-1. v_ml_features（層 1: レース前特徴量のみ）
CREATE OR REPLACE VIEW v_ml_features AS
SELECT
    -- ===== ID =====
    re.race_id,
    re.horse_number,
    re.bracket_number,
    re.horse_cd,
    re.data_division,

    -- ===== 馬 基本 =====
    re.horse_sex_cd,
    re.horse_age,
    h.breed_cd,

    -- ===== 人 =====
    re.jockey_cd,
    re.trainer_cd,
    re.owner_cd,
    re.apprentice_cd,
    CASE WHEN re.jockey_cd_before IS NOT NULL
          AND re.jockey_cd_before != ''
          AND re.jockey_cd_before != re.jockey_cd
         THEN true ELSE false
    END AS is_jockey_change,
    re.jockey_cd_before,

    -- ===== 出走条件 =====
    re.impost_weight,
    re.body_weight,
    re.weight_diff,
    re.interval_days,
    re.blinker,

    -- ===== 市場 =====
    re.odds,
    re.popularity,

    -- ===== DM/TM マイニング予想 =====
    -- 注意: post_dm_time / post_dm_rank は race_entries 上で post_ プレフィックスが付与されているが、
    -- これは「確定データバッチ（data_division='7'）で格納された値」を意味する。
    -- DM/TM 予測自体はレース前に行われた事前予測であり、Features として使用しても
    -- データリークには該当しない。
    re.post_dm_time   AS dm_time,
    re.post_dm_rank   AS dm_rank,
    tm.tm_score,

    -- ===== レース条件 =====
    re.race_date,
    re.course_cd,
    re.track_cd,
    re.distance,
    re.track_condition_cd,
    ml.weather_cd,
    ml.grade_cd,
    ml.race_type,
    ml.entry_count,
    ml.starter_count,
    ml.start_time_minutes,
    ml.prize_money_1st,

    -- ===== コース形態 =====
    c.straight_distance,
    c.elevation_diff,
    c.rotation_direction,
    c.full_gate,

    -- ===== 血統 =====
    h.sire_cd,
    h.dam_cd,
    h.dam_sire_cd,
    h.sire_sire_cd,
    h.dam_dam_cd,

    -- ===== 馬の脚質傾向 =====
    h.running_style_front_count,
    h.running_style_stalker_count,
    h.running_style_closer_count,
    h.running_style_finisher_count,

    -- ===== 統計 MV =====
    hs.total_starts   AS horse_total_starts,
    hs.win_rate       AS horse_win_rate,
    hs.place_rate     AS horse_place_rate,
    hs.show_rate      AS horse_show_rate,
    hcs.total_starts  AS horse_course_starts,
    hcs.win_rate      AS horse_course_win_rate,
    hcs.show_rate     AS horse_course_show_rate,
    hcs.avg_position  AS horse_course_avg_pos,
    js.total_starts   AS jockey_total_starts,
    js.win_rate       AS jockey_win_rate,
    js.place_rate     AS jockey_place_rate,
    jcs.total_starts  AS jockey_course_starts,
    jcs.win_rate      AS jockey_course_win_rate,
    ts.total_starts   AS trainer_total_starts,
    ts.win_rate       AS trainer_win_rate,
    ts.show_rate      AS trainer_show_rate,
    tcs.total_starts  AS trainer_course_starts,
    tcs.win_rate      AS trainer_course_win_rate,
    jts.total_starts  AS jt_total_starts,
    jts.win_rate      AS jt_win_rate,
    ss.total_starts   AS sire_total_starts,
    ss.win_rate       AS sire_win_rate,
    ss.show_rate      AS sire_show_rate,
    ss.avg_position   AS sire_avg_position,
    scs.total_starts  AS sire_course_starts,
    scs.win_rate      AS sire_course_win_rate,
    scs.show_rate     AS sire_course_show_rate,
    bms.total_starts  AS bms_total_starts,
    bms.win_rate      AS bms_win_rate,
    bms.show_rate     AS bms_show_rate,
    bms.avg_position  AS bms_avg_position,

    -- ===== テキスト特徴量（競馬ブック）=====
    ex.kb_discourse_evaluation,
    ex.kb_stable_comment,
    ex.kb_training_brief,
    ex.kb_training_analysis,
    -- ===== テキスト特徴量（netkeiba）=====
    ex.nk_stable_comment,
    ex.nk_stable_evaluation,
    ex.nk_training_brief,
    ex.nk_training_evaluation,

    -- ===== レースペース（mv_ml_features 由来、層 2 で Labels として使用）=====
    ml.post_first_3f_time  AS race_first_3f_time,
    ml.race_last_3f_time,
    ml.lap_time_01, ml.lap_time_02, ml.lap_time_03,
    ml.lap_time_04, ml.lap_time_05, ml.lap_time_06,
    ml.lap_time_07, ml.lap_time_08, ml.lap_time_09, ml.lap_time_10

FROM race_entries re
JOIN mv_ml_features ml  ON re.race_id = ml.race_id
JOIN horses h           ON re.horse_cd = h.horse_cd
LEFT JOIN courses c     ON re.course_cd = c.course_cd
                       AND re.track_cd = c.track_cd
                       AND re.distance = c.distance
LEFT JOIN mv_horse_statistics hs          ON re.horse_cd = hs.horse_cd
LEFT JOIN mv_horse_course_statistics hcs  ON re.horse_cd = hcs.horse_cd
                                          AND re.course_cd = hcs.course_cd
                                          AND re.track_cd = hcs.track_cd
                                          AND re.distance = hcs.distance
LEFT JOIN mv_jockey_statistics js         ON re.jockey_cd = js.jockey_cd
LEFT JOIN mv_jockey_course_statistics jcs ON re.jockey_cd = jcs.jockey_cd
                                          AND re.course_cd = jcs.course_cd
                                          AND re.track_cd = jcs.track_cd
LEFT JOIN mv_trainer_statistics ts        ON re.trainer_cd = ts.trainer_cd
LEFT JOIN mv_trainer_course_statistics tcs ON re.trainer_cd = tcs.trainer_cd
                                           AND re.course_cd = tcs.course_cd
                                           AND re.track_cd = tcs.track_cd
LEFT JOIN mv_jockey_trainer_statistics jts ON re.jockey_cd = jts.jockey_cd
                                           AND re.trainer_cd = jts.trainer_cd
LEFT JOIN mv_sire_statistics ss           ON h.sire_cd = ss.sire_cd
LEFT JOIN mv_sire_course_statistics scs   ON h.sire_cd = scs.sire_cd
                                          AND re.course_cd = scs.course_cd
                                          AND re.track_cd = scs.track_cd
                                          AND re.distance = scs.distance
LEFT JOIN mv_broodmare_sire_statistics bms ON h.dam_sire_cd = bms.broodmare_sire_cd
LEFT JOIN race_entries_extra ex           ON re.race_id = ex.race_id
                                          AND re.horse_number = ex.horse_number
                                          AND re.race_date = ex.race_date  -- パーティションプルーニング用
LEFT JOIN tm_mining_predictions tm        ON re.race_id = tm.race_id
                                          AND re.horse_number = tm.horse_number
                                          AND tm.prediction_phase = '7'
WHERE re.data_division IN ('7', '6')
  AND re.is_cancelled = false
  AND re.horse_cd != '0000000000';

-- 7-2. v_ml_train_dataset（層 2: Features + Labels）
CREATE OR REPLACE VIEW v_ml_train_dataset AS
SELECT
    f.*,

    -- ===== Labels（race_entries 由来）=====
    re.post_final_position,
    re.post_time_sec,
    re.post_last_3f_time,
    re.post_speed_figure,
    re.post_speed_figure_nishida,
    re.post_margin_length,
    re.post_position_3c,
    re.post_position_4c,
    re.post_pace_position_4c_ratio,
    re.running_style_type,
    re.post_prize_money

    -- レースペース（Labels）: race_first_3f_time, race_last_3f_time,
    -- lap_time_01〜10 は v_ml_features（層 1）の f.* に含まれているため
    -- mv_ml_features への再 JOIN は不要である。

FROM v_ml_features f
JOIN race_entries re ON f.race_id = re.race_id
                    AND f.horse_number = re.horse_number
                    AND f.race_date = re.race_date        -- パーティションプルーニング用
WHERE re.post_final_position > 0;

-- 7-3. v_ml_entry_all_features_legacy（後方互換用、移行期間のみ）
-- 旧 v_ml_entry_all_features の代替。新規コードでは v_ml_features / v_ml_train_dataset を使用すること。
-- LATERAL JOIN（過去走参照）は廃止されているため、prev1〜prev5 カラムは含まない。
CREATE OR REPLACE VIEW v_ml_entry_all_features_legacy AS
SELECT
    f.race_id,
    f.horse_number,
    f.bracket_number,
    f.horse_cd,
    f.horse_sex_cd,
    f.horse_age,
    f.jockey_cd,
    f.trainer_cd,
    f.owner_cd,
    f.impost_weight,
    f.body_weight,
    f.weight_diff,
    f.odds,
    f.popularity,
    f.interval_days,
    f.blinker,
    f.apprentice_cd,
    -- 事後情報（学習時のターゲット）
    re.post_final_position,
    re.post_time_sec,
    re.post_margin_length,
    re.post_position_4c,
    re.post_last_3f_time,
    re.post_speed_figure,
    re.post_speed_figure_nishida,
    re.post_pace_position_4c_ratio,
    f.dm_time  AS post_dm_time,
    f.dm_rank  AS post_dm_rank,
    re.running_style_type,
    -- 冗長カラム
    f.race_date,
    f.course_cd,
    f.track_cd,
    f.distance,
    f.track_condition_cd,
    -- レースレベル特徴量
    f.weather_cd,
    f.lap_time_01, f.lap_time_02, f.lap_time_03,
    f.lap_time_04, f.lap_time_05,
    -- 血統情報
    f.sire_cd,
    f.dam_cd,
    f.dam_sire_cd,
    f.sire_sire_cd,
    f.breed_cd,
    -- 馬統計
    f.horse_total_starts,
    f.horse_win_rate,
    f.horse_place_rate,
    f.horse_show_rate,
    -- 騎手統計
    f.jockey_total_starts,
    f.jockey_win_rate,
    f.jockey_place_rate,
    -- 調教師統計
    f.trainer_total_starts,
    f.trainer_win_rate,
    f.trainer_show_rate,
    -- 騎手×調教師コンビ統計
    f.jt_total_starts,
    f.jt_win_rate,
    -- 騎手コース統計
    f.jockey_course_starts AS jockey_course_total_starts,
    f.jockey_course_win_rate,
    -- BMS統計
    f.bms_total_starts,
    f.bms_win_rate,
    f.bms_show_rate,
    f.bms_avg_position
FROM v_ml_features f
JOIN race_entries re ON f.race_id = re.race_id
                    AND f.horse_number = re.horse_number
                    AND f.race_date = re.race_date
WHERE re.is_cancelled = FALSE;

-- =============================================================================
-- 8. 統計MV一括更新プロシージャ
-- =============================================================================
-- 再設計書 §2.3.2: mv_horse_statistics_recent, mv_jockey_statistics_period を廃止し、
-- 残り 11 MV のリフレッシュに変更した。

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
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_broodmare_sire_statistics;
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_sire_statistics;
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_horse_course_statistics;
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_trainer_course_statistics;
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_sire_course_statistics;
END;
$$;
