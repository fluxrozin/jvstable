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
-- is_cancelled は SELECT に含めない（WHERE で false のみのため常に定数となり学習特徴として無意味）

DROP VIEW IF EXISTS v_horse_previous_races CASCADE;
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
    re.post_speed_figure_nishida,      -- 再設計書 §2.4.2 で追加
    NULLIF(re.post_time_diff_sec, 999.9) AS post_time_diff_sec,
    -- 上: テーブルは JV 生値のまま（999.9=未設定等）。ビューでは学習・分析用に NULL へ正規化
    CASE
        WHEN re.post_final_position = 1 THEN 0::numeric(4, 1)
        ELSE NULLIF(re.post_time_diff_sec, 999.9)
    END AS post_time_behind_winner_sec, -- 勝ち馬からの遅れ（秒）。1着は0で統一
    CASE
        WHEN re.post_final_position = 1 THEN NULLIF(re.post_time_diff_sec, 999.9)
        ELSE NULL
    END AS margin_over_runner_up_sec,   -- 1着のみ: 2着とのタイム差（秒）。学習用の勝ち切り幅
    re.post_pace_position_4c_ratio,
    re.exception_cd,
    ree.kb_discourse_evaluation,      -- race_entries_extra（スクレイピング）
    ree.nk_stable_evaluation,
    ree.nk_training_evaluation,
    cfs_kb.kb_stable_comment_features,  -- race_comments_features.analysis_result（LLM）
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
    MAX(h.dam_sire_name) AS broodmare_sire_name,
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
GROUP BY h.dam_sire_cd;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_broodmare_sire_statistics_pk ON mv_broodmare_sire_statistics(broodmare_sire_cd);
CREATE INDEX IF NOT EXISTS idx_mv_broodmare_sire_statistics_wins ON mv_broodmare_sire_statistics(total_wins DESC);

-- 6-9. mv_sire_statistics（種牡馬統計情報）
-- 父馬（Sire）の産駒成績統計。mv_broodmare_sire_statistics（BMS）と対になる。
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_sire_statistics AS
SELECT
    h.sire_cd,
    MAX(h.sire_name) AS sire_name,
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
GROUP BY h.sire_cd;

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
    ex.kb_stable_comment_extracted,
    ex.kb_training_brief,
    ex.kb_training_analysis,
    -- ===== テキスト特徴量（netkeiba）=====
    ex.nk_stable_comment,
    ex.nk_stable_comment_extracted,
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

-- 7-3. v_ml_entry_all_features_legacy: 廃止（2026-02-17）
-- 後方互換用として残されていたが、Python コードからの参照がなく移行完了と判断し廃止する。
-- 新規コードでは v_ml_features（推論時）または v_ml_train_dataset（学習時）を使用すること。
-- バックテスト用途では v_backtest_base / mv_backtest_feature_vector を使用すること。
DROP VIEW IF EXISTS v_ml_entry_all_features_legacy CASCADE;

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

-- =============================================================================
-- 9. JSONB パース用 SQL 関数（db-views-proposal.md §2.3）
-- =============================================================================
-- race_entry_stats の JSONB 配列 [1着,2着,3着,4着,5着,着外] を解析するための
-- 共通関数群。全ビュー/MV の基盤として使用する。

-- 合計出走数: 6 要素の合計
CREATE OR REPLACE FUNCTION jsonb_finish_total_starts(arr JSONB)
RETURNS INT AS $$
    SELECT COALESCE((arr->>0)::int, 0) + COALESCE((arr->>1)::int, 0)
         + COALESCE((arr->>2)::int, 0) + COALESCE((arr->>3)::int, 0)
         + COALESCE((arr->>4)::int, 0) + COALESCE((arr->>5)::int, 0)
$$ LANGUAGE SQL IMMUTABLE STRICT;

-- 勝利数: 1着の回数
CREATE OR REPLACE FUNCTION jsonb_finish_wins(arr JSONB)
RETURNS INT AS $$
    SELECT COALESCE((arr->>0)::int, 0)
$$ LANGUAGE SQL IMMUTABLE STRICT;

-- 複勝圏内数: 1着+2着+3着の合計
CREATE OR REPLACE FUNCTION jsonb_finish_show(arr JSONB)
RETURNS INT AS $$
    SELECT COALESCE((arr->>0)::int, 0) + COALESCE((arr->>1)::int, 0)
         + COALESCE((arr->>2)::int, 0)
$$ LANGUAGE SQL IMMUTABLE STRICT;

-- 安全な比率計算: ゼロ除算を回避する
CREATE OR REPLACE FUNCTION safe_rate(numerator INT, denominator INT)
RETURNS FLOAT AS $$
    SELECT CASE WHEN denominator > 0
                THEN numerator::float / denominator
                ELSE 0.0 END
$$ LANGUAGE SQL IMMUTABLE;

-- =============================================================================
-- 10. バックテスト・推論用 VIEW（db-views-proposal.md §3）
-- =============================================================================
-- race_entry_stats（CK レコード = 出走時点スナップショット）をデータソースとし、
-- Look-ahead Bias が発生しない設計。バックテスト・リアルタイム推論の両方で使用可能。
--
-- トラックコード判定の基準（JV-Data コード表 2009 より）:
--   芝:   track_cd::int BETWEEN 10 AND 22
--   ダート: track_cd::int BETWEEN 23 AND 29
--   障害:  track_cd::int >= 51
-- 障害レースは年間約 100 レースと少数であり、予測対象から除外する。

-- 10-1. v_entry_stats_decoded — JSONB 解析済み出走時点統計
-- race_entry_stats の JSONB カラムをスカラー値に展開する。
DROP VIEW IF EXISTS v_entry_stats_decoded CASCADE;

CREATE VIEW v_entry_stats_decoded AS
WITH base AS (
    SELECT
        res.race_id,
        res.horse_cd,
        -- 馬通算
        jsonb_finish_total_starts(res.horse_finish_total) AS horse_total_starts,
        jsonb_finish_wins(res.horse_finish_total)         AS horse_total_wins,
        jsonb_finish_show(res.horse_finish_total)         AS horse_total_show,
        -- 馬脚質
        COALESCE(res.horse_race_count, 0)              AS horse_race_count,
        COALESCE(res.horse_running_style_front, 0)     AS horse_running_style_front,
        COALESCE(res.horse_running_style_stalker, 0)   AS horse_running_style_stalker,
        COALESCE(res.horse_running_style_closer, 0)    AS horse_running_style_closer,
        COALESCE(res.horse_running_style_finisher, 0)  AS horse_running_style_finisher,
        -- 騎手通算（芝+ダ）
        jsonb_finish_total_starts(res.jockey_career_finish_turf)
          + jsonb_finish_total_starts(res.jockey_career_finish_dirt) AS jockey_career_starts,
        jsonb_finish_wins(res.jockey_career_finish_turf)
          + jsonb_finish_wins(res.jockey_career_finish_dirt)         AS jockey_career_wins,
        -- 騎手年間
        jsonb_finish_total_starts(res.jockey_year_finish_turf)
          + jsonb_finish_total_starts(res.jockey_year_finish_dirt) AS jockey_year_starts,
        jsonb_finish_wins(res.jockey_year_finish_turf)
          + jsonb_finish_wins(res.jockey_year_finish_dirt)         AS jockey_year_wins,
        -- 調教師通算
        jsonb_finish_total_starts(res.trainer_career_finish_turf)
          + jsonb_finish_total_starts(res.trainer_career_finish_dirt) AS trainer_career_starts,
        jsonb_finish_wins(res.trainer_career_finish_turf)
          + jsonb_finish_wins(res.trainer_career_finish_dirt)         AS trainer_career_wins
    FROM race_entry_stats res
)
SELECT
    race_id,
    horse_cd,
    horse_total_starts,
    horse_total_wins,
    horse_total_show,
    safe_rate(horse_total_wins, horse_total_starts)  AS horse_win_rate,
    safe_rate(horse_total_show, horse_total_starts)  AS horse_show_rate,
    horse_race_count,
    horse_running_style_front,
    horse_running_style_stalker,
    horse_running_style_closer,
    horse_running_style_finisher,
    safe_rate(horse_running_style_front, GREATEST(horse_race_count, 1))
        AS horse_front_runner_prob,
    safe_rate(horse_running_style_stalker, GREATEST(horse_race_count, 1))
        AS horse_stalker_prob,
    safe_rate(horse_running_style_closer, GREATEST(horse_race_count, 1))
        AS horse_closer_prob,
    jockey_career_starts,
    jockey_career_wins,
    safe_rate(jockey_career_wins, jockey_career_starts)  AS jockey_career_win_rate,
    jockey_year_starts,
    jockey_year_wins,
    safe_rate(jockey_year_wins, jockey_year_starts)      AS jockey_year_win_rate,
    trainer_career_starts,
    trainer_career_wins,
    safe_rate(trainer_career_wins, trainer_career_starts) AS trainer_career_win_rate
FROM base;

-- 10-2. v_entry_course_stats — コース別成績の動的マッチ
-- race_entry_stats のコース別 JSONB をレース条件にマッチさせて展開する。
-- 競馬場コード: 01=札幌, 02=函館, 03=福島, 04=新潟, 05=東京,
--               06=中山, 07=中京, 08=京都, 09=阪神, 10=小倉
DROP VIEW IF EXISTS v_entry_course_stats CASCADE;

CREATE VIEW v_entry_course_stats AS
SELECT
    sub.race_id,
    sub.horse_cd,
    -- 馬 × コース
    jsonb_finish_total_starts(sub.horse_course_arr)  AS horse_course_starts,
    safe_rate(
        jsonb_finish_show(sub.horse_course_arr),
        jsonb_finish_total_starts(sub.horse_course_arr)
    ) AS horse_course_show_rate,
    safe_rate(
        jsonb_finish_wins(sub.horse_course_arr),
        jsonb_finish_total_starts(sub.horse_course_arr)
    ) AS horse_course_win_rate,
    -- 騎手 × コース
    jsonb_finish_total_starts(sub.jockey_course_arr) AS jockey_course_starts,
    safe_rate(
        jsonb_finish_wins(sub.jockey_course_arr),
        jsonb_finish_total_starts(sub.jockey_course_arr)
    ) AS jockey_course_win_rate
FROM (
    SELECT
        res.race_id,
        res.horse_cd,
        -- 馬コース別 JSONB（10場 × 芝/ダ = 20 パターン）
        -- 障害（track_cd >= 51）は対象外: CASE の ELSE = NULL となる
        CASE
            WHEN re.course_cd = '01' AND re.track_cd::int BETWEEN 10 AND 22 THEN res.horse_finish_sapporo_turf
            WHEN re.course_cd = '01' AND re.track_cd::int BETWEEN 23 AND 29 THEN res.horse_finish_sapporo_dirt
            WHEN re.course_cd = '02' AND re.track_cd::int BETWEEN 10 AND 22 THEN res.horse_finish_hakodate_turf
            WHEN re.course_cd = '02' AND re.track_cd::int BETWEEN 23 AND 29 THEN res.horse_finish_hakodate_dirt
            WHEN re.course_cd = '03' AND re.track_cd::int BETWEEN 10 AND 22 THEN res.horse_finish_fukushima_turf
            WHEN re.course_cd = '03' AND re.track_cd::int BETWEEN 23 AND 29 THEN res.horse_finish_fukushima_dirt
            WHEN re.course_cd = '04' AND re.track_cd::int BETWEEN 10 AND 22 THEN res.horse_finish_niigata_turf
            WHEN re.course_cd = '04' AND re.track_cd::int BETWEEN 23 AND 29 THEN res.horse_finish_niigata_dirt
            WHEN re.course_cd = '05' AND re.track_cd::int BETWEEN 10 AND 22 THEN res.horse_finish_tokyo_turf
            WHEN re.course_cd = '05' AND re.track_cd::int BETWEEN 23 AND 29 THEN res.horse_finish_tokyo_dirt
            WHEN re.course_cd = '06' AND re.track_cd::int BETWEEN 10 AND 22 THEN res.horse_finish_nakayama_turf
            WHEN re.course_cd = '06' AND re.track_cd::int BETWEEN 23 AND 29 THEN res.horse_finish_nakayama_dirt
            WHEN re.course_cd = '07' AND re.track_cd::int BETWEEN 10 AND 22 THEN res.horse_finish_chukyo_turf
            WHEN re.course_cd = '07' AND re.track_cd::int BETWEEN 23 AND 29 THEN res.horse_finish_chukyo_dirt
            WHEN re.course_cd = '08' AND re.track_cd::int BETWEEN 10 AND 22 THEN res.horse_finish_kyoto_turf
            WHEN re.course_cd = '08' AND re.track_cd::int BETWEEN 23 AND 29 THEN res.horse_finish_kyoto_dirt
            WHEN re.course_cd = '09' AND re.track_cd::int BETWEEN 10 AND 22 THEN res.horse_finish_hanshin_turf
            WHEN re.course_cd = '09' AND re.track_cd::int BETWEEN 23 AND 29 THEN res.horse_finish_hanshin_dirt
            WHEN re.course_cd = '10' AND re.track_cd::int BETWEEN 10 AND 22 THEN res.horse_finish_kokura_turf
            WHEN re.course_cd = '10' AND re.track_cd::int BETWEEN 23 AND 29 THEN res.horse_finish_kokura_dirt
        END AS horse_course_arr,
        -- 騎手コース別 JSONB（同 20 パターン）
        CASE
            WHEN re.course_cd = '01' AND re.track_cd::int BETWEEN 10 AND 22 THEN res.jockey_career_finish_sapporo_turf
            WHEN re.course_cd = '01' AND re.track_cd::int BETWEEN 23 AND 29 THEN res.jockey_career_finish_sapporo_dirt
            WHEN re.course_cd = '02' AND re.track_cd::int BETWEEN 10 AND 22 THEN res.jockey_career_finish_hakodate_turf
            WHEN re.course_cd = '02' AND re.track_cd::int BETWEEN 23 AND 29 THEN res.jockey_career_finish_hakodate_dirt
            WHEN re.course_cd = '03' AND re.track_cd::int BETWEEN 10 AND 22 THEN res.jockey_career_finish_fukushima_turf
            WHEN re.course_cd = '03' AND re.track_cd::int BETWEEN 23 AND 29 THEN res.jockey_career_finish_fukushima_dirt
            WHEN re.course_cd = '04' AND re.track_cd::int BETWEEN 10 AND 22 THEN res.jockey_career_finish_niigata_turf
            WHEN re.course_cd = '04' AND re.track_cd::int BETWEEN 23 AND 29 THEN res.jockey_career_finish_niigata_dirt
            WHEN re.course_cd = '05' AND re.track_cd::int BETWEEN 10 AND 22 THEN res.jockey_career_finish_tokyo_turf
            WHEN re.course_cd = '05' AND re.track_cd::int BETWEEN 23 AND 29 THEN res.jockey_career_finish_tokyo_dirt
            WHEN re.course_cd = '06' AND re.track_cd::int BETWEEN 10 AND 22 THEN res.jockey_career_finish_nakayama_turf
            WHEN re.course_cd = '06' AND re.track_cd::int BETWEEN 23 AND 29 THEN res.jockey_career_finish_nakayama_dirt
            WHEN re.course_cd = '07' AND re.track_cd::int BETWEEN 10 AND 22 THEN res.jockey_career_finish_chukyo_turf
            WHEN re.course_cd = '07' AND re.track_cd::int BETWEEN 23 AND 29 THEN res.jockey_career_finish_chukyo_dirt
            WHEN re.course_cd = '08' AND re.track_cd::int BETWEEN 10 AND 22 THEN res.jockey_career_finish_kyoto_turf
            WHEN re.course_cd = '08' AND re.track_cd::int BETWEEN 23 AND 29 THEN res.jockey_career_finish_kyoto_dirt
            WHEN re.course_cd = '09' AND re.track_cd::int BETWEEN 10 AND 22 THEN res.jockey_career_finish_hanshin_turf
            WHEN re.course_cd = '09' AND re.track_cd::int BETWEEN 23 AND 29 THEN res.jockey_career_finish_hanshin_dirt
            WHEN re.course_cd = '10' AND re.track_cd::int BETWEEN 10 AND 22 THEN res.jockey_career_finish_kokura_turf
            WHEN re.course_cd = '10' AND re.track_cd::int BETWEEN 23 AND 29 THEN res.jockey_career_finish_kokura_dirt
        END AS jockey_course_arr
    FROM race_entry_stats res
    JOIN race_entries re
        ON res.race_id = re.race_id
       AND res.horse_cd = re.horse_cd
       AND res.race_date = re.race_date  -- パーティションプルーニング用
    WHERE re.data_division = '7'
      AND re.is_cancelled = false
      AND re.exception_cd = '0'
) sub;

-- 10-3. v_condition_match_stats — レース条件マッチ成績
-- 馬場状態・距離帯・回り方向にマッチする成績をスカラー値で提供する。
-- スパースな条件マッチ特徴量のため、使用時は starts >= N のフィルタと組み合わせること。
--
-- 馬場状態コード（JV-Data コード表 2010）:
--   1=良, 2=稍重, 3=重, 4=不良
-- 距離帯（JV-Data CK レコード仕様）:
--   d1200: ≤1200m, d1400: 1201-1400m, d1600: 1401-1600m, d1800: 1601-1800m,
--   d2000: 1801-2000m, d2200: 2001-2200m, d2400: 2201-2400m,
--   d2800: 2401-2800m, d2801: ≥2801m
-- 回り方向（トラックコードから判定）:
--   芝直線: track_cd = '10'
--   芝左:   track_cd::int BETWEEN 11 AND 16
--   芝右:   track_cd::int BETWEEN 17 AND 22
--   ダ左:   track_cd IN ('23', '25', '27')
--   ダ右:   track_cd IN ('24', '26', '28')
--   ダ直線: track_cd = '29'
DROP VIEW IF EXISTS v_condition_match_stats CASCADE;

CREATE VIEW v_condition_match_stats AS
SELECT
    sub.race_id,
    sub.horse_cd,
    -- 馬場状態マッチ
    safe_rate(
        jsonb_finish_show(sub.condition_arr),
        jsonb_finish_total_starts(sub.condition_arr)
    ) AS horse_condition_show_rate,
    jsonb_finish_total_starts(sub.condition_arr) AS horse_condition_starts,
    -- 距離帯マッチ
    safe_rate(
        jsonb_finish_show(sub.distance_arr),
        jsonb_finish_total_starts(sub.distance_arr)
    ) AS horse_distance_show_rate,
    safe_rate(
        jsonb_finish_wins(sub.distance_arr),
        jsonb_finish_total_starts(sub.distance_arr)
    ) AS horse_distance_win_rate,
    jsonb_finish_total_starts(sub.distance_arr) AS horse_distance_starts,
    -- 回り方向マッチ
    safe_rate(
        jsonb_finish_show(sub.turn_arr),
        jsonb_finish_total_starts(sub.turn_arr)
    ) AS horse_turn_show_rate,
    jsonb_finish_total_starts(sub.turn_arr) AS horse_turn_starts,
    -- 賞金合計
    COALESCE(sub.horse_prize_flat, 0) + COALESCE(sub.horse_prize_steeple, 0)
        AS horse_total_prize
FROM (
    SELECT
        res.race_id,
        res.horse_cd,
        res.horse_prize_flat,
        res.horse_prize_steeple,
        -- 馬場状態マッチ JSONB
        CASE
            WHEN re.track_cd::int BETWEEN 10 AND 22 THEN
                CASE re.track_condition_cd
                    WHEN '1' THEN res.horse_finish_turf_good
                    WHEN '2' THEN res.horse_finish_turf_yielding
                    WHEN '3' THEN res.horse_finish_turf_heavy
                    WHEN '4' THEN res.horse_finish_turf_soft
                END
            WHEN re.track_cd::int BETWEEN 23 AND 29 THEN
                CASE re.track_condition_cd
                    WHEN '1' THEN res.horse_finish_dirt_good
                    WHEN '2' THEN res.horse_finish_dirt_yielding
                    WHEN '3' THEN res.horse_finish_dirt_heavy
                    WHEN '4' THEN res.horse_finish_dirt_soft
                END
        END AS condition_arr,
        -- 距離帯マッチ JSONB
        CASE
            WHEN re.track_cd::int BETWEEN 10 AND 22 THEN
                CASE
                    WHEN re.distance <= 1200 THEN res.horse_finish_turf_d1200
                    WHEN re.distance <= 1400 THEN res.horse_finish_turf_d1400
                    WHEN re.distance <= 1600 THEN res.horse_finish_turf_d1600
                    WHEN re.distance <= 1800 THEN res.horse_finish_turf_d1800
                    WHEN re.distance <= 2000 THEN res.horse_finish_turf_d2000
                    WHEN re.distance <= 2200 THEN res.horse_finish_turf_d2200
                    WHEN re.distance <= 2400 THEN res.horse_finish_turf_d2400
                    WHEN re.distance <= 2800 THEN res.horse_finish_turf_d2800
                    ELSE res.horse_finish_turf_d2801
                END
            WHEN re.track_cd::int BETWEEN 23 AND 29 THEN
                CASE
                    WHEN re.distance <= 1200 THEN res.horse_finish_dirt_d1200
                    WHEN re.distance <= 1400 THEN res.horse_finish_dirt_d1400
                    WHEN re.distance <= 1600 THEN res.horse_finish_dirt_d1600
                    WHEN re.distance <= 1800 THEN res.horse_finish_dirt_d1800
                    WHEN re.distance <= 2000 THEN res.horse_finish_dirt_d2000
                    WHEN re.distance <= 2200 THEN res.horse_finish_dirt_d2200
                    WHEN re.distance <= 2400 THEN res.horse_finish_dirt_d2400
                    WHEN re.distance <= 2800 THEN res.horse_finish_dirt_d2800
                    ELSE res.horse_finish_dirt_d2801
                END
        END AS distance_arr,
        -- 回り方向マッチ JSONB
        CASE
            WHEN re.track_cd = '10'                     THEN res.horse_finish_turf_straight
            WHEN re.track_cd::int BETWEEN 11 AND 16     THEN res.horse_finish_turf_left
            WHEN re.track_cd::int BETWEEN 17 AND 22     THEN res.horse_finish_turf_right
            WHEN re.track_cd IN ('23', '25', '27')      THEN res.horse_finish_dirt_left
            WHEN re.track_cd IN ('24', '26', '28')      THEN res.horse_finish_dirt_right
            WHEN re.track_cd = '29'                     THEN res.horse_finish_dirt_straight
        END AS turn_arr
    FROM race_entry_stats res
    JOIN race_entries re
        ON res.race_id = re.race_id
       AND res.horse_cd = re.horse_cd
       AND res.race_date = re.race_date  -- パーティションプルーニング用
    WHERE re.data_division = '7'
      AND re.is_cancelled = false
      AND re.exception_cd = '0'
) sub;

-- 10-4. v_previous_race_ranked — 前走データ（順位付き・正結合キー保証）
-- 前走データの結合ロジックを標準化し、バグ再発を防止する。
-- ⚠ パフォーマンス注意: 不等条件 JOIN のため、必ず
--   WHERE target_race_id = ? で絞り込むこと。フィルタなしの全件スキャンは禁止。
--   バッチ処理で全馬分が必要な場合は mv_multi_race_trends を使用すること。
DROP VIEW IF EXISTS v_previous_race_ranked CASCADE;

CREATE VIEW v_previous_race_ranked AS
SELECT
    vhp.horse_cd,
    target.race_id   AS target_race_id,
    target.race_date AS target_race_date,
    vhp.race_id      AS prev_race_id,
    vhp.race_date    AS prev_race_date,
    vhp.post_final_position  AS prev_position,
    vhp.post_time_sec        AS prev_time_sec,
    vhp.post_last_3f_time    AS prev_last_3f,
    vhp.post_speed_figure    AS prev_speed_figure,
    vhp.post_speed_figure_nishida AS prev_speed_nishida,
    vhp.post_time_diff_sec   AS prev_time_diff,
    vhp.distance     AS prev_distance,
    vhp.track_cd     AS prev_track_cd,
    vhp.track_condition_cd   AS prev_condition,
    vhp.odds         AS prev_odds,
    vhp.popularity   AS prev_popularity,
    vhp.grade_cd     AS prev_grade_cd,
    ROW_NUMBER() OVER (
        PARTITION BY vhp.horse_cd, target.race_id
        ORDER BY vhp.race_date DESC, vhp.race_id DESC
    ) AS prev_rank
FROM v_horse_previous_races vhp
JOIN race_entries target
    ON vhp.horse_cd = target.horse_cd
   AND vhp.race_date < target.race_date
WHERE target.data_division = '7'
  AND target.is_cancelled = false
  AND target.exception_cd = '0';

-- 10-5. v_odds_with_zone — オッズゾーン分類付きビュー
-- B ゾーン（5-20 倍）の識別を標準化する。
DROP VIEW IF EXISTS v_odds_with_zone CASCADE;

CREATE VIEW v_odds_with_zone AS
SELECT
    re.race_id,
    re.horse_number,
    re.horse_cd,
    re.odds,
    re.popularity,
    -- ゾーン分類
    CASE
        WHEN re.odds BETWEEN 1.0 AND 4.9  THEN 'A'
        WHEN re.odds BETWEEN 5.0 AND 19.9 THEN 'B'
        WHEN re.odds >= 20.0               THEN 'C'
    END AS odds_zone,
    -- 市場暗黙確率
    1.0 / GREATEST(re.odds, 1.0) AS implied_prob,
    -- 対数オッズ
    LN(1.0 + GREATEST(re.odds, 1.0)) AS log_odds,
    -- レース内オッズ百分位
    PERCENT_RANK() OVER (
        PARTITION BY re.race_id ORDER BY re.odds
    ) AS odds_rank_ratio,
    -- キャップ後オッズ（50倍上限）
    LEAST(re.odds, 50.0) AS capped_odds
FROM race_entries re
WHERE re.data_division = '7'
  AND re.is_cancelled = false
  AND re.odds > 0;

-- 10-6. v_race_field_summary — レース単位の集約統計
-- フィールド強度・ペース圧・脚質分布をレース単位で集約する。
DROP VIEW IF EXISTS v_race_field_summary CASCADE;

CREATE VIEW v_race_field_summary AS
SELECT
    es.race_id,
    r.starter_count,
    -- フィールド強度（出走馬の平均勝率）
    AVG(es.horse_win_rate)        AS field_strength,
    -- ペース圧（逃げ馬の頭数比率）
    SUM(es.horse_front_runner_prob) / GREATEST(r.starter_count, 1)
                                  AS pace_pressure,
    -- 脚質分布
    SUM(es.horse_front_runner_prob) AS n_front_runners,
    SUM(es.horse_stalker_prob)      AS n_stalkers,
    -- 平均オッズ・中央値オッズ
    AVG(re.odds)                  AS avg_odds,
    PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY re.odds) AS median_odds
FROM v_entry_stats_decoded es
JOIN race_entries re ON es.race_id = re.race_id AND es.horse_cd = re.horse_cd
JOIN races r ON es.race_id = r.race_id
WHERE re.data_division = '7'
  AND re.is_cancelled = false
  AND re.exception_cd = '0'
GROUP BY es.race_id, r.starter_count;

-- 10-7. v_backtest_base — バックテスト用統合ビュー
-- 出馬表 + 出走時点統計 + コース別 + オッズ + コース形態 + フィールド統計を統合する。
-- 前走・払戻・トレンドの結合は MV 側（mv_backtest_feature_vector）で行う。
DROP VIEW IF EXISTS v_backtest_base CASCADE;

CREATE VIEW v_backtest_base AS
SELECT
    re.race_id,
    re.horse_cd,
    re.race_date,
    re.course_cd,
    re.track_cd,
    re.distance,
    re.track_condition_cd,
    re.bracket_number,
    re.horse_number,
    re.horse_sex_cd,
    re.horse_age,
    re.jockey_cd,
    re.trainer_cd,
    re.impost_weight,
    re.body_weight,
    -- 符号付き体重差
    CASE
        WHEN re.weight_diff_sign = '-' THEN -1 * COALESCE(re.weight_diff, 0)
        ELSE COALESCE(re.weight_diff, 0)
    END AS signed_weight_diff,
    re.interval_days,
    re.odds,
    re.popularity,
    re.post_final_position,
    re.post_last_3f_time,
    re.post_speed_figure_nishida,
    re.post_dm_rank,
    r.starter_count,
    r.grade_cd,
    -- ゾーン・オッズ特徴量
    oz.odds_zone,
    oz.implied_prob,
    oz.log_odds,
    oz.odds_rank_ratio,
    oz.capped_odds,
    -- 出走時点統計（リーク防止済み）
    es.horse_win_rate,
    es.horse_show_rate,
    es.horse_total_starts,
    es.horse_front_runner_prob,
    es.horse_stalker_prob,
    es.horse_closer_prob,
    es.horse_race_count,
    es.jockey_career_win_rate,
    es.jockey_career_starts,
    es.jockey_year_win_rate,
    es.jockey_year_starts,
    es.trainer_career_win_rate,
    es.trainer_career_starts,
    -- コース別成績
    cs.horse_course_starts,
    cs.horse_course_show_rate,
    cs.jockey_course_starts,
    cs.jockey_course_win_rate,
    -- 談話評価（競馬ブック）
    rex.kb_discourse_evaluation,
    -- コース物理特性
    c.straight_distance,
    c.elevation_diff,
    c.rotation_direction,
    c.full_gate,
    -- フィールド統計
    fs.field_strength,
    fs.pace_pressure
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
LEFT JOIN v_entry_stats_decoded es
    ON re.race_id = es.race_id AND re.horse_cd = es.horse_cd
LEFT JOIN v_entry_course_stats cs
    ON re.race_id = cs.race_id AND re.horse_cd = cs.horse_cd
LEFT JOIN v_odds_with_zone oz
    ON re.race_id = oz.race_id AND re.horse_number = oz.horse_number
LEFT JOIN race_entries_extra rex
    ON re.race_id = rex.race_id
   AND re.horse_number = rex.horse_number
   AND re.race_date = rex.race_date  -- パーティションプルーニング用
LEFT JOIN courses c
    ON re.course_cd = c.course_cd AND re.track_cd = c.track_cd AND re.distance = c.distance
LEFT JOIN v_race_field_summary fs
    ON re.race_id = fs.race_id
WHERE re.data_division = '7'
  AND re.is_cancelled = false
  AND re.exception_cd = '0'
  AND re.odds > 0;

-- =============================================================================
-- 11. バックテスト・推論用 MATERIALIZED VIEW（db-views-proposal.md §4）
-- =============================================================================
-- リフレッシュ順序: mv_payout_normalized → mv_multi_race_trends
--   → mv_backtest_feature_vector → mv_price_drift（独立）
-- ⚠ Look-ahead Bias 防止: MV は「現在時点の最新データ」で算出する。
--   バックテストには race_entry_stats を正本とし、MV は使用禁止。
--   リアルタイム推論では VIEW/MV の両方を使用可能。

-- 11-1. mv_payout_normalized — 払戻データの正規化
-- 同着（dead heat）による行膨張を事前に解決する。
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_payout_normalized AS
-- 単勝
SELECT
    race_id,
    (horse_numbers->>0)::int AS horse_number,
    payout_amount,
    'win'::text AS payout_type
FROM payouts
WHERE payout_type = 'win'

UNION ALL

-- 複勝（同着時は同一馬番の合算）
SELECT
    race_id,
    horse_number,
    SUM(payout_amount) AS payout_amount,
    'place'::text AS payout_type
FROM (
    SELECT
        race_id,
        (horse_numbers->>0)::int AS horse_number,
        payout_amount
    FROM payouts
    WHERE payout_type = 'place'
) sub
GROUP BY race_id, horse_number
WITH DATA;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_payout_normalized_pk
    ON mv_payout_normalized (race_id, horse_number, payout_type);

-- 11-2. mv_multi_race_trends — 複数走トレンド特徴量
-- 直近 3-5 走のスピード指数トレンド・安定性・ベストを事前計算する。
-- REGR_SLOPE() で回帰係数を SQL 内で算出。
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_multi_race_trends AS
WITH ranked AS (
    SELECT
        vhp.horse_cd,
        target.race_id AS target_race_id,
        vhp.post_speed_figure_nishida,
        vhp.post_final_position,
        vhp.post_last_3f_time,
        ROW_NUMBER() OVER (
            PARTITION BY vhp.horse_cd, target.race_id
            ORDER BY vhp.race_date DESC
        ) AS rn
    FROM v_horse_previous_races vhp
    JOIN race_entries target
        ON vhp.horse_cd = target.horse_cd
       AND vhp.race_date < target.race_date
    WHERE target.data_division = '7'
      AND target.is_cancelled = false
      AND target.exception_cd = '0'
),
agg_r5 AS (
    SELECT
        horse_cd,
        target_race_id,
        -- 直近 3 走の平均スピード指数
        AVG(CASE WHEN rn <= 3 THEN post_speed_figure_nishida END) AS avg_speed_3r,
        -- 直近 3 走のスピード指数の標準偏差（安定性）
        STDDEV(CASE WHEN rn <= 3 THEN post_speed_figure_nishida END) AS consistency_3r,
        -- 直近 5 走のベスト
        MAX(post_speed_figure_nishida) AS best_speed_5r
    FROM ranked
    WHERE rn <= 5
    GROUP BY horse_cd, target_race_id
),
agg_r3 AS (
    SELECT
        horse_cd,
        target_race_id,
        -- トレンド（回帰係数）: rn を反転（1=最新→3=最古 → x=0,1,2 古い順に）
        REGR_SLOPE(post_speed_figure_nishida, 3 - rn) AS speed_trend_3r,
        REGR_SLOPE(post_final_position::float, 3 - rn) AS position_trend_3r,
        REGR_SLOPE(post_last_3f_time, 3 - rn) AS last3f_trend_3r
    FROM ranked
    WHERE rn <= 3
    GROUP BY horse_cd, target_race_id
)
SELECT
    r5.horse_cd,
    r5.target_race_id,
    r5.avg_speed_3r,
    r5.consistency_3r,
    r5.best_speed_5r,
    r3.speed_trend_3r,
    r3.position_trend_3r,
    r3.last3f_trend_3r
FROM agg_r5 r5
LEFT JOIN agg_r3 r3
    ON r5.horse_cd = r3.horse_cd
   AND r5.target_race_id = r3.target_race_id
WITH DATA;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_multi_race_trends_pk
    ON mv_multi_race_trends (target_race_id, horse_cd);

-- 11-3. mv_price_drift — オッズ変動分析
-- odds_anomaly.snapshots（t1〜t6）から発走前オッズと確定オッズの乖離を分析する。
-- ⚠ snapshots は realtime コマンド運用開始後のレースでのみ利用可能。
--   運用前のデータには snapshots が存在しないため、MV のレコード数は運用開始日以降に限定される。
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_price_drift AS
SELECT
    re.race_id,
    re.horse_number,
    re.horse_cd,
    -- 発走前オッズ（snapshots から抽出）
    (re.odds_anomaly->'snapshots'->>'t1')::float AS odds_t1,
    (re.odds_anomaly->'snapshots'->>'t2')::float AS odds_t2,
    (re.odds_anomaly->'snapshots'->>'t3')::float AS odds_t3,
    (re.odds_anomaly->'snapshots'->>'t4')::float AS odds_t4,
    (re.odds_anomaly->'snapshots'->>'t5')::float AS odds_t5,
    (re.odds_anomaly->'snapshots'->>'t6')::float AS odds_t6,
    -- 確定オッズ
    re.odds AS odds_final,
    -- 乖離比率: t6（発走30分前）vs 確定
    CASE WHEN re.odds > 0
         THEN (re.odds_anomaly->'snapshots'->>'t6')::float / re.odds
         ELSE NULL END AS drift_ratio_30m,
    -- 乖離比率: t5（発走60分前）vs 確定
    CASE WHEN re.odds > 0
         THEN (re.odds_anomaly->'snapshots'->>'t5')::float / re.odds
         ELSE NULL END AS drift_ratio_60m,
    -- 異常検知結果
    re.odds_anomaly->>'type' AS anomaly_type,
    (re.odds_anomaly->>'change_rate_60_30')::float AS change_rate_60_30,
    (re.odds_anomaly->>'overall_trend')::float AS overall_trend,
    (re.odds_anomaly->>'timing_ratio')::float AS timing_ratio,
    -- ゾーン分類（発走30分前オッズ基準）
    CASE
        WHEN (re.odds_anomaly->'snapshots'->>'t6')::float BETWEEN 1.0 AND 4.9  THEN 'A'
        WHEN (re.odds_anomaly->'snapshots'->>'t6')::float BETWEEN 5.0 AND 19.9 THEN 'B'
        WHEN (re.odds_anomaly->'snapshots'->>'t6')::float >= 20.0               THEN 'C'
    END AS pre_odds_zone
FROM race_entries re
WHERE re.data_division = '7'
  AND re.is_cancelled = false
  AND re.odds_anomaly IS NOT NULL
  AND re.odds_anomaly->'snapshots' IS NOT NULL
  AND re.odds > 0
WITH DATA;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_price_drift_pk
    ON mv_price_drift (race_id, horse_number);
CREATE INDEX IF NOT EXISTS idx_mv_price_drift_zone
    ON mv_price_drift (pre_odds_zone);

-- 11-4. mv_backtest_feature_vector — 完全な特徴量ベクトル
-- v_backtest_base + 前走 + トレンド + 払戻を統合し、モデル学習に即座に使用可能な
-- データセットを提供する。
-- ターゲット変数（target_win, target_show）は含めない。定義変更時の REFRESH を避けるため、
-- クエリ時に post_final_position から動的に算出すること:
--   CASE WHEN post_final_position = 1 THEN 1 ELSE 0 END AS target_win
--   CASE WHEN post_final_position <= 3 THEN 1 ELSE 0 END AS target_show
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_backtest_feature_vector AS
SELECT
    bb.race_id,
    bb.horse_cd,
    bb.race_date,
    bb.course_cd,
    bb.track_cd,
    bb.distance,
    bb.track_condition_cd,
    bb.bracket_number,
    bb.horse_number,
    bb.horse_sex_cd,
    bb.horse_age,
    bb.jockey_cd,
    bb.trainer_cd,
    bb.impost_weight,
    bb.body_weight,
    bb.signed_weight_diff,
    bb.interval_days,
    bb.odds,
    bb.popularity,
    bb.post_final_position,
    bb.post_last_3f_time,
    bb.post_speed_figure_nishida,
    bb.post_dm_rank,
    bb.starter_count,
    bb.grade_cd,
    bb.odds_zone,
    bb.implied_prob,
    bb.log_odds,
    bb.odds_rank_ratio,
    bb.capped_odds,
    bb.horse_win_rate,
    bb.horse_show_rate,
    bb.horse_total_starts,
    bb.horse_front_runner_prob,
    bb.horse_stalker_prob,
    bb.horse_closer_prob,
    bb.horse_race_count,
    bb.jockey_career_win_rate,
    bb.jockey_career_starts,
    bb.jockey_year_win_rate,
    bb.jockey_year_starts,
    bb.trainer_career_win_rate,
    bb.trainer_career_starts,
    bb.horse_course_starts,
    bb.horse_course_show_rate,
    bb.jockey_course_starts,
    bb.jockey_course_win_rate,
    bb.kb_discourse_evaluation,
    bb.straight_distance,
    bb.elevation_diff,
    bb.rotation_direction,
    bb.full_gate,
    bb.field_strength,
    bb.pace_pressure,
    -- 前走（直近1走）
    pr.prev_position,
    pr.prev_last_3f,
    pr.prev_speed_nishida,
    pr.prev_time_diff,
    pr.prev_odds,
    pr.prev_popularity,
    pr.prev_grade_cd,
    -- トレンド
    mt.speed_trend_3r,
    mt.position_trend_3r,
    mt.last3f_trend_3r,
    mt.avg_speed_3r,
    mt.best_speed_5r,
    mt.consistency_3r,
    -- 払戻
    COALESCE(pw.payout_amount, 0) AS win_payout,
    COALESCE(pp.payout_amount, 0) AS place_payout
FROM v_backtest_base bb
LEFT JOIN v_previous_race_ranked pr
    ON bb.race_id = pr.target_race_id
   AND bb.horse_cd = pr.horse_cd
   AND pr.prev_rank = 1
LEFT JOIN mv_multi_race_trends mt
    ON bb.race_id = mt.target_race_id
   AND bb.horse_cd = mt.horse_cd
LEFT JOIN mv_payout_normalized pw
    ON bb.race_id = pw.race_id
   AND bb.horse_number = pw.horse_number
   AND pw.payout_type = 'win'
LEFT JOIN mv_payout_normalized pp
    ON bb.race_id = pp.race_id
   AND bb.horse_number = pp.horse_number
   AND pp.payout_type = 'place'
WITH DATA;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_backtest_fv_pk
    ON mv_backtest_feature_vector (race_id, horse_number);
CREATE INDEX IF NOT EXISTS idx_mv_backtest_fv_date
    ON mv_backtest_feature_vector (race_date);
CREATE INDEX IF NOT EXISTS idx_mv_backtest_fv_zone
    ON mv_backtest_feature_vector (odds_zone);

-- =============================================================================
-- 12. バックテスト用 MV 一括更新プロシージャ（db-views-proposal.md §6）
-- =============================================================================
-- 依存関係を考慮した順序で MV をリフレッシュする。
-- レース確定データの取り込み後に呼び出すこと。

CREATE OR REPLACE PROCEDURE refresh_backtest_statistics()
LANGUAGE plpgsql AS $$
BEGIN
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_payout_normalized;
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_multi_race_trends;
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_backtest_feature_vector;
    -- mv_price_drift は独立（odds_anomaly 依存）
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_price_drift;
END;
$$;

-- =============================================================================
-- 13. error_logs 集約ビュー
-- =============================================================================
-- 同一の論理課題（process_name + error_type + source_table + source_record_id + severity_level）を集約し、
-- 発生回数・初回/最終発生時刻・最新メッセージを参照できるようにする。

CREATE OR REPLACE VIEW v_error_log_issue_summary AS
WITH grouped AS (
    SELECT
        process_name,
        error_type,
        severity_level,
        COALESCE(source_table, '') AS source_table_key,
        COALESCE(source_record_id, '') AS source_record_id_key,
        COUNT(*) AS occurrence_count,
        MIN(occurred_at) AS first_occurred_at,
        MAX(occurred_at) AS last_occurred_at,
        COUNT(*) FILTER (WHERE resolved_at IS NULL) AS unresolved_count
    FROM error_logs
    GROUP BY
        process_name,
        error_type,
        severity_level,
        COALESCE(source_table, ''),
        COALESCE(source_record_id, '')
),
latest AS (
    SELECT
        process_name,
        error_type,
        severity_level,
        COALESCE(source_table, '') AS source_table_key,
        COALESCE(source_record_id, '') AS source_record_id_key,
        error_message AS latest_error_message,
        error_data AS latest_error_data
    FROM (
        SELECT
            process_name,
            error_type,
            severity_level,
            source_table,
            source_record_id,
            error_message,
            error_data,
            ROW_NUMBER() OVER (
                PARTITION BY
                    process_name,
                    error_type,
                    severity_level,
                    COALESCE(source_table, ''),
                    COALESCE(source_record_id, '')
                ORDER BY occurred_at DESC, id DESC
            ) AS rn
        FROM error_logs
    ) ranked
    WHERE rn = 1
)
SELECT
    g.process_name,
    g.error_type,
    g.severity_level,
    NULLIF(g.source_table_key, '') AS source_table,
    NULLIF(g.source_record_id_key, '') AS source_record_id,
    g.occurrence_count,
    g.first_occurred_at,
    g.last_occurred_at,
    g.unresolved_count,
    l.latest_error_message,
    l.latest_error_data
FROM grouped g
JOIN latest l
  ON l.process_name = g.process_name
 AND l.error_type = g.error_type
 AND l.severity_level = g.severity_level
 AND l.source_table_key = g.source_table_key
 AND l.source_record_id_key = g.source_record_id_key;
