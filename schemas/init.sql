-- jvstable Phase 1 スキーマ初期化
-- 設計書: docs/database/10-tables-master.md, 11-tables-races.md, 12-tables-odds.md, 13-tables-auxiliary.md
-- 実行順: マスタ(breeders, owners, trainers, jockeys, horses) → races → race_entries
--
-- 日時型: すべて TIMESTAMP WITH TIME ZONE（timestamptz）を使用する。JST として扱う場合は
-- 接続文字列に timezone=Asia/Tokyo を指定するか、セッションで SET timezone = 'Asia/Tokyo' を実行する。
--
-- 書き方の注意:
-- - 型名: 「TIMESTAMP WITH TIME ZONE」または省略形「timestamptz」が正しい（CREATE TABLE 等で使用）。
-- - 現在時刻の式: 関数は「CURRENT_TIMESTAMP」のみ。CURRENT_TIMESTAMP は戻り値が timestamptz のため、
--   「CURRENT_TIMESTAMP WITH TIME ZONE」と書くと WITH が CTE 開始と解釈され syntax error になる。

-- =============================================================================
-- 0. 拡張（Extensions）
-- =============================================================================
-- pg_partman: パーティション自動管理（Dockerfile.postgres で別途インストール済み）
-- 注: pg_jobmon（メンテナンス監視）は使用しない。dblink 経由で postgres ロールに
-- 再接続する仕様のため POSTGRES_USER が postgres 以外の環境で動作しない。
-- pg_partman は pg_jobmon なしで正常に動作し、メンテナンスの成否は PostgreSQL の
-- サーバーログで確認できる。
CREATE SCHEMA IF NOT EXISTS partman;
CREATE EXTENSION IF NOT EXISTS pg_partman SCHEMA partman;

-- pg_stat_statements: クエリ実行統計（shared_preload_libraries で読み込み済み）
CREATE EXTENSION IF NOT EXISTS pg_stat_statements;

-- pg_trgm: トライグラム類似度検索（馬名・騎手名の部分一致・あいまい検索用）
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- btree_gin: 標準型（integer, date 等）への GIN インデックス対応
CREATE EXTENSION IF NOT EXISTS btree_gin;

-- pgstattuple: テーブル・インデックスの膨張率確認（メンテナンス用）
CREATE EXTENSION IF NOT EXISTS pgstattuple;

-- pg_cron: DB 内ジョブスケジューラ（shared_preload_libraries で読み込み済み）
-- pg_cron は cron.database_name で設定された DB でのみ CREATE 可能。
-- テスト用 DB など別 DB で実行する場合はスキップする。
DO $$
BEGIN
    IF current_database() = current_setting('cron.database_name', TRUE) THEN
        CREATE EXTENSION IF NOT EXISTS pg_cron;
    ELSE
        RAISE NOTICE 'pg_cron: skipped (current_database=% != cron.database_name=%)',
            current_database(), current_setting('cron.database_name', TRUE);
    END IF;
END $$;

-- pgvector: ベクトル類似度検索（ML 埋め込みの格納・検索用）
CREATE EXTENSION IF NOT EXISTS vector;

-- =============================================================================
-- 1. マスタテーブル（FK 依存順: breeders, owners, trainers, jockeys, horses）
-- =============================================================================

-- 1.1 breeders（生産者情報）JV_BR_BREEDER（フル仕様）1段ネストなし
CREATE TABLE IF NOT EXISTS breeders (
    breeder_cd VARCHAR(8) PRIMARY KEY,
    breeder_name_co VARCHAR(72),
    breeder_name VARCHAR(72) NOT NULL,
    breeder_name_phonetic VARCHAR(72),
    breeder_name_eng VARCHAR(168),
    address VARCHAR(20),
    current_season_record JSONB,   -- 本年成績 SEI_RUIKEI_INFO 1件目（JV: 424, 60B）
    career_record JSONB,           -- 累計成績 SEI_RUIKEI_INFO 2件目（JV: 484, 60B）
    is_stub BOOLEAN DEFAULT FALSE,
    jv_created_date DATE,          -- JV-Dataデータ作成年月日（yyyymmdd形式）
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 1.2 owners（馬主情報）JV_BN_BANUSI 馬主マスタ477バイトフル対応
CREATE TABLE IF NOT EXISTS owners (
    owner_cd VARCHAR(6) PRIMARY KEY,
    owner_name VARCHAR(64) NOT NULL,
    owner_name_co VARCHAR(64),
    owner_name_phonetic VARCHAR(50),
    owner_name_eng VARCHAR(100),
    racing_colors VARCHAR(60),
    current_season_record JSONB,
    career_record JSONB,
    is_stub BOOLEAN DEFAULT FALSE,
    jv_created_date DATE,          -- JV-Dataデータ作成年月日（yyyymmdd形式）
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 1.3 trainers（調教師情報）JV_CH_CHOKYOSI 調教師マスタ3862バイトフル対応
CREATE TABLE IF NOT EXISTS trainers (
    trainer_cd VARCHAR(5) PRIMARY KEY,
    trainer_name VARCHAR(34) NOT NULL,
    trainer_name_phonetic VARCHAR(30),
    trainer_name_eng VARCHAR(80),
    trainer_short_name VARCHAR(8),
    birth_date DATE,
    gender_cd VARCHAR(1),
    region_cd VARCHAR(1),
    invitation_area VARCHAR(20),
    issue_date DATE,
    deletion_date DATE,
    deletion_type VARCHAR(1),
    data_division VARCHAR(1),
    recent_results JSONB,
    current_season_record JSONB,
    prior_season_record JSONB,
    career_record JSONB,
    is_stub BOOLEAN DEFAULT FALSE,
    jv_created_date DATE,          -- JV-Dataデータ作成年月日（yyyymmdd形式）
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 1.4 jockeys（騎手情報）JV_KS_KISYU 騎手マスタ4173バイトフル対応
CREATE TABLE IF NOT EXISTS jockeys (
    jockey_cd VARCHAR(5) PRIMARY KEY,
    jockey_name VARCHAR(34) NOT NULL,
    jockey_name_phonetic VARCHAR(30),
    jockey_name_eng VARCHAR(80),
    jockey_short_name VARCHAR(8),
    birth_date DATE,
    gender_cd VARCHAR(1),
    license_cd VARCHAR(1),
    apprentice_cd VARCHAR(1),
    region_cd VARCHAR(1),
    invitation_area VARCHAR(20),
    trainer_cd VARCHAR(5),            -- 所属調教師コード（ChokyosiCode）
    trainer_short_name VARCHAR(8),    -- 所属調教師略称
    issue_date DATE,
    deletion_date DATE,
    deletion_type VARCHAR(1),
    data_division VARCHAR(1),
    license_history JSONB,
    race_debut_history JSONB,
    recent_results JSONB,
    current_season_record JSONB,
    prior_season_record JSONB,
    career_record JSONB,
    is_stub BOOLEAN DEFAULT FALSE,
    jv_created_date DATE,          -- JV-Dataデータ作成年月日（yyyymmdd形式）
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_jockeys_trainer_cd FOREIGN KEY (trainer_cd) REFERENCES trainers(trainer_cd)
);

-- 1.5 horses（馬情報）JV_UM_UMA 競走馬マスタ1609バイトフル対応
CREATE TABLE IF NOT EXISTS horses (
    horse_cd VARCHAR(10) PRIMARY KEY,
    horse_name VARCHAR(100) NOT NULL,
    horse_name_phonetic VARCHAR(80),
    horse_name_eng VARCHAR(160),
    birth_date DATE,
    horse_sex_cd VARCHAR(1),
    breed_cd VARCHAR(1),
    coat_color_cd VARCHAR(2),
    horse_symbol_cd VARCHAR(2),
    region_cd VARCHAR(1),
    status VARCHAR(10),
    data_division VARCHAR(1),
    registration_date DATE,
    deletion_date DATE,
    jra_facility_flag VARCHAR(1),
    trainer_cd VARCHAR(5),
    trainer_short_name VARCHAR(8),
    invitation_area VARCHAR(20),
    breeder_cd VARCHAR(8),
    breeder_name VARCHAR(72),
    birthplace_name VARCHAR(20),
    owner_cd VARCHAR(6),
    owner_name VARCHAR(64),
    total_flat_prize BIGINT,
    total_steeple_prize BIGINT,
    total_flat_added_prize BIGINT,
    total_steeple_added_prize BIGINT,
    total_flat_obtained_prize BIGINT,
    total_steeple_obtained_prize BIGINT,
    finish_total JSONB,
    finish_jra JSONB,
    finish_count_by_track JSONB,
    finish_count_by_condition JSONB,
    finish_count_by_distance JSONB,
    running_style_front_count INTEGER,
    running_style_stalker_count INTEGER,
    running_style_closer_count INTEGER,
    running_style_finisher_count INTEGER,
    race_count INTEGER,
    breeding_num VARCHAR(10),
    sire_cd VARCHAR(10),
    sire_name VARCHAR(100),
    dam_cd VARCHAR(10),
    dam_name VARCHAR(100),
    sire_sire_cd VARCHAR(10),
    sire_sire_name VARCHAR(100),
    sire_dam_cd VARCHAR(10),
    sire_dam_name VARCHAR(100),
    dam_sire_cd VARCHAR(10),
    dam_sire_name VARCHAR(100),
    dam_dam_cd VARCHAR(10),
    dam_dam_name VARCHAR(100),
    sire_sire_sire_cd VARCHAR(10),
    sire_sire_sire_name VARCHAR(100),
    sire_sire_dam_cd VARCHAR(10),
    sire_sire_dam_name VARCHAR(100),
    sire_dam_sire_cd VARCHAR(10),
    sire_dam_sire_name VARCHAR(100),
    sire_dam_dam_cd VARCHAR(10),
    sire_dam_dam_name VARCHAR(100),
    dam_sire_sire_cd VARCHAR(10),
    dam_sire_sire_name VARCHAR(100),
    dam_sire_dam_cd VARCHAR(10),
    dam_sire_dam_name VARCHAR(100),
    dam_dam_sire_cd VARCHAR(10),
    dam_dam_sire_name VARCHAR(100),
    dam_dam_dam_cd VARCHAR(10),
    dam_dam_dam_name VARCHAR(100),
    is_stub BOOLEAN DEFAULT FALSE,
    jv_created_date DATE,          -- JV-Dataデータ作成年月日（yyyymmdd形式）
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_horses_status CHECK (status IS NULL OR status IN ('active', 'retired', 'deceased', 'deleted')),
    CONSTRAINT fk_horses_trainer_cd FOREIGN KEY (trainer_cd) REFERENCES trainers(trainer_cd),
    CONSTRAINT fk_horses_breeder_cd FOREIGN KEY (breeder_cd) REFERENCES breeders(breeder_cd),
    CONSTRAINT fk_horses_owner_cd FOREIGN KEY (owner_cd) REFERENCES owners(owner_cd)
);

-- =============================================================================
-- 2. races（レース情報）JV_RA_RACE（レース詳細フォーマット仕様フル対応）
-- =============================================================================
CREATE TABLE IF NOT EXISTS races (
    race_id VARCHAR(12) PRIMARY KEY,
    race_date DATE NOT NULL,
    year VARCHAR(4) GENERATED ALWAYS AS (LPAD((EXTRACT(YEAR FROM race_date)::INTEGER)::TEXT, 4, '0')) STORED,
    month_day VARCHAR(4) GENERATED ALWAYS AS (LPAD((EXTRACT(MONTH FROM race_date)::INTEGER)::TEXT, 2, '0') || LPAD((EXTRACT(DAY FROM race_date)::INTEGER)::TEXT, 2, '0')) STORED,
    course_cd VARCHAR(2) NOT NULL,
    round_number VARCHAR(2) NOT NULL,
    day_number VARCHAR(2) NOT NULL,
    race_number INTEGER NOT NULL,
    data_division VARCHAR(1),
    status VARCHAR(10) DEFAULT 'SCHEDULED',  -- SCHEDULED, COMPLETED, CANCELLED
    postponed_to_date DATE,                  -- 順延先の日付（中止レコードにのみ設定）
    original_date DATE,                      -- 元の日付（順延先レコードにのみ設定）
    weekday_cd VARCHAR(1),
    qualification_cd VARCHAR(3),
    weight_class_cd VARCHAR(1),
    eligibility_codes JSONB,
    graded_race_info JSONB,
    race_name VARCHAR(200),
    race_name_sub VARCHAR(200),
    race_name_bracket VARCHAR(200),
    race_name_eng VARCHAR(120),
    race_name_sub_eng VARCHAR(120),
    race_name_bracket_eng VARCHAR(120),
    race_name_short_10 VARCHAR(20),
    race_name_short_6 VARCHAR(12),
    race_name_short_3 VARCHAR(6),
    race_name_netkeiba VARCHAR(24),
    race_type VARCHAR(1),
    grade_cd VARCHAR(1),
    grade_cd_before VARCHAR(1),
    race_type_cd VARCHAR(2),
    distance SMALLINT,
    track_cd VARCHAR(2),
    course_type_cd VARCHAR(2),
    eligibility_name VARCHAR(60),
    distance_before INTEGER,
    track_cd_before VARCHAR(2),
    course_type_cd_before VARCHAR(2),
    start_time VARCHAR(4),
    start_time_value TIME,
    start_time_before VARCHAR(4),
    entry_count INTEGER,
    starter_count INTEGER,
    weather_cd VARCHAR(1),
    track_condition_cd VARCHAR(1),
    track_moisture VARCHAR(1),
    weather_cd_before VARCHAR(1),
    track_condition_cd_before VARCHAR(1),
    track_moisture_before VARCHAR(1),
    post_finisher_count INTEGER,
    post_lap_time NUMERIC[],
    post_steeplechase_mile_time VARCHAR(4),
    post_first_3f_time VARCHAR(3),
    post_first_4f_time VARCHAR(3),
    post_last_3f_time VARCHAR(3),
    post_last_4f_time VARCHAR(3),
    post_prize_money JSONB,
    post_prize_money_before JSONB,
    post_prize_money_additional JSONB,
    post_prize_money_additional_before JSONB,
    post_corner_info JSONB,
    post_record_update_type VARCHAR(1),
    post_record_type VARCHAR(1),
    post_record_time VARCHAR(4),
    post_ticket_pools JSONB,       -- 券種別プール・返還票数（H1/H6 の HyoTotal、単位: 円）
    jv_created_date DATE,          -- JV-Dataデータ作成年月日（yyyymmdd形式）
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_race_status CHECK (status IN ('SCHEDULED', 'COMPLETED', 'CANCELLED')),
    CONSTRAINT chk_race_number CHECK (race_number >= 0 AND race_number <= 99),
    CONSTRAINT chk_grade_cd CHECK (grade_cd IS NULL OR grade_cd IN ('A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'L', ' ')),
    CONSTRAINT chk_grade_cd_before CHECK (grade_cd_before IS NULL OR grade_cd_before IN ('A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'L', ' '))
);

-- =============================================================================
-- 3. race_entries（出走馬情報）JV_SE_RACE_UMA（馬毎レース情報555バイトフル対応、年単位パーティション）
-- =============================================================================
CREATE TABLE IF NOT EXISTS race_entries (
    id BIGSERIAL,
    race_id VARCHAR(12) NOT NULL,
    horse_cd VARCHAR(10) NOT NULL,
    race_date DATE NOT NULL,
    interval_days INTEGER,
    data_division VARCHAR(1),
    course_cd VARCHAR(2),
    track_cd VARCHAR(2),
    distance INTEGER,
    track_condition_cd VARCHAR(1),
    bracket_number INTEGER,
    horse_number INTEGER,  -- NULL=枠番・馬番未定（仮登録）。確定後に上書き
    horse_name VARCHAR(36),
    horse_sex_cd VARCHAR(1),
    horse_age INTEGER,
    breed_cd VARCHAR(1),
    coat_color_cd VARCHAR(2),
    horse_symbol_cd VARCHAR(2),
    region_cd VARCHAR(1),
    jockey_cd VARCHAR(5),
    jockey_name VARCHAR(34),
    jockey_short_name VARCHAR(8),
    apprentice_cd VARCHAR(1),
    apprentice_cd_before VARCHAR(1),
    jockey_cd_before VARCHAR(5),
    jockey_name_before VARCHAR(34),
    trainer_cd VARCHAR(5),
    trainer_name VARCHAR(34),
    trainer_short_name VARCHAR(8),
    owner_cd VARCHAR(6),
    owner_name VARCHAR(64),
    clothing_info VARCHAR(60),
    blinker VARCHAR(1),
    impost_weight DECIMAL(4, 1),
    impost_weight_before DECIMAL(4, 1),
    body_weight INTEGER,
    weight_diff_sign VARCHAR(1),
    weight_diff INTEGER,
    is_cancelled BOOLEAN DEFAULT FALSE,
    exception_cd VARCHAR(1) DEFAULT '0',
    post_dm_type VARCHAR(1),
    post_dm_time VARCHAR(5),
    post_dm_rank INTEGER,
    post_dm_error_plus VARCHAR(4),
    post_dm_error_minus VARCHAR(4),
    running_style_type VARCHAR(1),
    odds DECIMAL(10, 2),                 -- 単勝オッズ（倍率）。JV-Data は10倍の値を ETL で ÷10
    popularity INTEGER,
    odds_anomaly JSONB,                  -- オッズ異常検知結果（JSONB: type, change_rate_60_30, acceleration 等）
    post_finish_order INTEGER,
    post_final_position INTEGER,
    post_is_dead_heat BOOLEAN DEFAULT FALSE,
    post_dead_heat_type VARCHAR(1),
    post_dead_heat_count INTEGER,
    post_time VARCHAR(4),
    post_time_sec DECIMAL(5, 1),
    post_margin_cd VARCHAR(3),
    post_margin_plus_cd VARCHAR(3),
    post_margin_plus_plus_cd VARCHAR(3),
    post_margin_length DECIMAL(4, 2),
    post_position_1c INTEGER,
    post_position_2c INTEGER,
    post_position_3c INTEGER,
    post_position_4c INTEGER,
    post_prize_money DECIMAL(12, 0),       -- 獲得本賞金（単位: 円。JV-Data 百円を ETL で ×100）
    post_prize_money_additional DECIMAL(12, 0), -- 獲得付加賞金（単位: 円。JV-Data 百円を ETL で ×100）
    post_last_3f_time DECIMAL(4, 1),
    post_last_4f_time DECIMAL(4, 1),
    post_winner_horse_cd VARCHAR(10),
    post_winner_info JSONB,
    post_time_diff_sec DECIMAL(4, 1),
    post_record_update_type VARCHAR(1),
    post_speed_figure DECIMAL(5, 1),
    post_speed_figure_nishida DECIMAL(6, 2), -- 西田式スピード指数（外部スクレイピング）
    post_pace_position_4c_ratio DECIMAL(4, 3),
    jv_created_date DATE,          -- JV-Dataデータ作成年月日（yyyymmdd形式）
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id, race_date),
    CONSTRAINT uk_race_entries_unique UNIQUE (race_id, horse_number, race_date),
    CONSTRAINT fk_race_entries_race_id FOREIGN KEY (race_id) REFERENCES races(race_id),
    CONSTRAINT fk_race_entries_horse_cd FOREIGN KEY (horse_cd) REFERENCES horses(horse_cd),
    CONSTRAINT fk_race_entries_jockey_cd FOREIGN KEY (jockey_cd) REFERENCES jockeys(jockey_cd),
    CONSTRAINT fk_race_entries_trainer_cd FOREIGN KEY (trainer_cd) REFERENCES trainers(trainer_cd),
    CONSTRAINT fk_race_entries_owner_cd FOREIGN KEY (owner_cd) REFERENCES owners(owner_cd),
    CONSTRAINT chk_post_final_position CHECK (post_final_position IS NULL OR (post_final_position >= 1 AND post_final_position <= 18)),
    CONSTRAINT chk_horse_number CHECK (horse_number IS NULL OR (horse_number >= 1 AND horse_number <= 18)),
    CONSTRAINT chk_bracket_number CHECK (bracket_number IS NULL OR (bracket_number >= 1 AND bracket_number <= 8)),
    CONSTRAINT chk_impost_weight CHECK (impost_weight IS NULL OR (impost_weight >= 40.0 AND impost_weight <= 80.0)),
    CONSTRAINT chk_body_weight CHECK (body_weight IS NULL OR (body_weight >= 300 AND body_weight <= 700)),
    CONSTRAINT chk_post_dead_heat_type CHECK (post_dead_heat_type IS NULL OR post_dead_heat_type IN ('0', '1')),
    CONSTRAINT chk_post_dead_heat_count CHECK (post_dead_heat_count IS NULL OR (post_dead_heat_count >= 0 AND post_dead_heat_count <= 2)),
    CONSTRAINT chk_post_record_update_type CHECK (post_record_update_type IS NULL OR post_record_update_type IN ('0', '1', '2')),
    CONSTRAINT chk_distance CHECK (distance IS NULL OR (distance >= 400 AND distance <= 8000))  -- 国内障害〜海外長距離（例: グランドナショナル約7242m）を許容
) PARTITION BY RANGE (race_date);

-- パーティション（pg_partman による自動管理）
-- JV-Dataセットアップデータは1986年以降を提供するため、1986年からパーティションを作成する。
-- 以降は pg_cron（毎月1日 02:00）で run_maintenance_proc() を実行し、
-- 新年度パーティションが自動追加される。
SELECT partman.create_parent(
    p_parent_table => 'public.race_entries',
    p_control => 'race_date',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '1986-01-01',
    p_default_table => true,
    p_jobmon => false
);

-- 検索用インデックスは schemas/indexes.sql をロード完了後に実行（大量ロード高速化）
-- 既存DB: horse_number を NULL 許容にし chk_horse_number を緩和（仮登録対応）
-- 親のみ ALTER するとパーティションに伝播しない場合があるため、各パーティションも明示的に ALTER
DO $$
DECLARE
    r RECORD;
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema = 'public' AND table_name = 'race_entries') THEN
        ALTER TABLE race_entries ALTER COLUMN horse_number DROP NOT NULL;
        ALTER TABLE race_entries DROP CONSTRAINT IF EXISTS chk_horse_number;
        ALTER TABLE race_entries ADD CONSTRAINT chk_horse_number CHECK (horse_number IS NULL OR (horse_number >= 1 AND horse_number <= 18));
        FOR r IN
            SELECT child.relname AS partition_name
            FROM pg_inherits
            JOIN pg_class parent ON pg_inherits.inhparent = parent.oid
            JOIN pg_class child ON pg_inherits.inhrelid = child.oid
            WHERE parent.relname = 'race_entries'
        LOOP
            EXECUTE format('ALTER TABLE public.%I ALTER COLUMN horse_number DROP NOT NULL', r.partition_name);
        END LOOP;
    END IF;
    -- chk_distance 緩和: 国内障害〜海外長距離（例: グランドナショナル約7242m）を許容（400-8000m）
    IF EXISTS (SELECT 1 FROM information_schema.table_constraints WHERE table_schema = 'public' AND table_name = 'race_entries' AND constraint_name = 'chk_distance') THEN
        ALTER TABLE race_entries DROP CONSTRAINT chk_distance;
        ALTER TABLE race_entries ADD CONSTRAINT chk_distance CHECK (distance IS NULL OR (distance >= 400 AND distance <= 8000));
    END IF;
END $$;

-- =============================================================================
-- Phase 2: courses, odds, payouts, training_records
-- 設計書: tables-master.md (courses), tables-odds.md, tables-auxiliary.md
-- =============================================================================

-- 3.1 courses（コース情報）JV_CS_COURSE
CREATE TABLE IF NOT EXISTS courses (
    course_cd VARCHAR(2) NOT NULL,
    track_cd VARCHAR(2) NOT NULL,
    distance INTEGER NOT NULL,
    modification_date DATE,
    course_description TEXT,
    course_name VARCHAR(50),
    straight_distance DECIMAL(5, 1),
    elevation_diff DECIMAL(3, 1),
    rotation_direction VARCHAR(10),
    full_gate INTEGER,
    jv_created_date DATE,          -- JV-Dataデータ作成年月日（yyyymmdd形式）
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (course_cd, track_cd, distance)
);

-- 3.2 course_records（コースレコードマスタ）JV_RC_RECORD / races.post_record_* から集約
CREATE TABLE IF NOT EXISTS course_records (
    course_cd VARCHAR(2) NOT NULL,
    track_cd VARCHAR(2) NOT NULL,
    distance INTEGER NOT NULL,
    record_category VARCHAR(1) NOT NULL,
    record_time VARCHAR(4),
    record_time_sec NUMERIC(5, 2),
    set_race_id VARCHAR(12),
    set_date DATE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (course_cd, track_cd, distance, record_category),
    CONSTRAINT chk_course_records_record_category CHECK (record_category IN ('1', '2'))
);

-- 3.3 odds（オッズ情報）単勝・複勝・枠連・馬連・ワイド・馬単の確定値（事後情報）を格納。JV_OD_ODDS / O1〜O4 のみ投入（O5/O6 はローダーで投入しない）（年単位パーティション）
CREATE TABLE IF NOT EXISTS odds (
    id SERIAL,
    race_id VARCHAR(12) NOT NULL REFERENCES races(race_id),
    race_date DATE NOT NULL,       -- パーティションキー（races.race_date から冗長化）
    odds_type VARCHAR(20) NOT NULL,
    horse_number_1 INTEGER,
    horse_number_2 INTEGER,
    horse_number_3 INTEGER,
    horse_numbers JSONB,
    odds_value DECIMAL(12, 2),
    odds_low DECIMAL(12, 2),
    odds_high DECIMAL(12, 2),
    popularity INTEGER,
    announcement_time VARCHAR(8),  -- 発表月日時分 MMDDHHMM
    jv_created_date DATE,          -- JV-Dataデータ作成年月日（yyyymmdd形式）
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id, race_date),
    UNIQUE(race_id, odds_type, horse_numbers, race_date)
) PARTITION BY RANGE (race_date);
-- パーティション（pg_partman による自動管理）
SELECT partman.create_parent(
    p_parent_table => 'public.odds',
    p_control => 'race_date',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '1986-01-01',
    p_default_table => true,
    p_jobmon => false
);

-- 3.4 odds_win_history（単勝オッズ履歴）
CREATE TABLE IF NOT EXISTS odds_win_history (
    id SERIAL,
    race_id VARCHAR(12) NOT NULL REFERENCES races(race_id),
    horse_number INTEGER NOT NULL,           -- 馬番（単勝のみなので常に1要素）
    odds_value DECIMAL(12, 2) NOT NULL,
    popularity INTEGER,
    data_kbn VARCHAR(1),                     -- データ区分（1:中間 2:前日売最終 3:最終 4:確定 5:確定(月曜) 9:中止 0:削除）
    announcement_timestamp TIMESTAMP WITH TIME ZONE NOT NULL,
    race_date DATE NOT NULL,
    jv_created_date DATE,                    -- JV-Dataデータ作成年月日（yyyymmdd形式）
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id, race_date),
    UNIQUE(race_id, horse_number, announcement_timestamp, race_date)
) PARTITION BY RANGE (race_date);
-- パーティション（pg_partman による自動管理）
SELECT partman.create_parent(
    p_parent_table => 'public.odds_win_history',
    p_control => 'race_date',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '1986-01-01',
    p_default_table => true,
    p_jobmon => false
);

-- 3.5 payouts（払戻金情報）JV_HR_PAY（払戻金は億円級になるため BIGINT）（年単位パーティション）
CREATE TABLE IF NOT EXISTS payouts (
    id SERIAL,
    race_id VARCHAR(12) NOT NULL REFERENCES races(race_id),
    race_date DATE NOT NULL,               -- パーティションキー（races.race_date から冗長化）
    payout_type VARCHAR(20) NOT NULL,
    horse_numbers JSONB NOT NULL,
    payout_amount BIGINT,
    popularity INTEGER,
    jv_created_date DATE,          -- JV-Dataデータ作成年月日（yyyymmdd形式）
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id, race_date),
    UNIQUE(race_id, payout_type, horse_numbers, race_date)
) PARTITION BY RANGE (race_date);
-- パーティション（pg_partman による自動管理）
SELECT partman.create_parent(
    p_parent_table => 'public.payouts',
    p_control => 'race_date',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '1986-01-01',
    p_default_table => true,
    p_jobmon => false
);

-- 3.6 training_records（調教記録）JV_HC_HANRO / JV_WC_WOOD（年単位パーティション）
CREATE TABLE IF NOT EXISTS training_records (
    id SERIAL,
    horse_cd VARCHAR(10) NOT NULL REFERENCES horses(horse_cd),
    training_date DATE NOT NULL,
    training_time VARCHAR(4),
    training_timestamp TIMESTAMP WITH TIME ZONE,
    training_center_type VARCHAR(1),
    training_course_cd VARCHAR(1),   -- 調教コース（0～4、JV-Data Course そのまま）
    course_type VARCHAR(10) NOT NULL,
    track_direction VARCHAR(1),
    track_condition VARCHAR(1),
    lap_times JSONB,
    furlong_4_time VARCHAR(4),
    lap_1_time VARCHAR(3),
    evaluation_rank VARCHAR(2),
    training_comment TEXT,
    race_id VARCHAR(12),
    source_type VARCHAR(10),
    jv_created_date DATE,          -- JV-Dataデータ作成年月日（yyyymmdd形式）
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id, training_date),
    UNIQUE(horse_cd, training_date, training_time, course_type, training_course_cd)
) PARTITION BY RANGE (training_date);
-- パーティション（pg_partman による自動管理）
SELECT partman.create_parent(
    p_parent_table => 'public.training_records',
    p_control => 'training_date',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '1986-01-01',
    p_default_table => true,
    p_jobmon => false
);

-- =============================================================================
-- 4. 追加マスタ・補助・監査テーブル
-- 設計書: tables-master.md (code_masters), tables-auxiliary.md,
--        tables-races.md, tables-odds.md
-- =============================================================================

-- 4.1 code_masters（コードマスター）
CREATE TABLE IF NOT EXISTS code_masters (
    code_type VARCHAR(30) NOT NULL,
    code_value VARCHAR(10) NOT NULL,
    code_name VARCHAR(100) NOT NULL,
    code_name_eng VARCHAR(100),
    display_order INTEGER,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (code_type, code_value)
);

-- 4.2 pedigree_closure（血統閉包テーブル）
CREATE TABLE IF NOT EXISTS pedigree_closure (
    ancestor_cd VARCHAR(10) NOT NULL,
    descendant_cd VARCHAR(10) NOT NULL,
    generation INTEGER NOT NULL,
    ancestor_name VARCHAR(100),
    descendant_name VARCHAR(100),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (ancestor_cd, descendant_cd, generation)
);

-- 4.3 breeding_horses（繁殖馬マスタ・HN）
-- BLDN ストリームで取得。pedigree_closure の 4・5 代拡張に使用する。
CREATE TABLE IF NOT EXISTS breeding_horses (
    breeding_reg_no VARCHAR(10) NOT NULL,
    horse_cd VARCHAR(10),
    horse_name VARCHAR(100),
    horse_name_kana VARCHAR(40),   -- 馬名半角カナ（HN BameiKana）
    horse_name_eng VARCHAR(80),    -- 馬名欧字（HN BameiEng）
    birth_year VARCHAR(4),         -- 生年（HN BirthYear）
    sex_cd VARCHAR(1),             -- 性別コード（HN SexCD）
    coat_color_cd VARCHAR(2),      -- 毛色コード（HN KeiroCD）
    broodmare_type VARCHAR(1),     -- 繁殖馬持込区分（HN HansyokuMochiKubun）
    import_year VARCHAR(4),        -- 輸入年（HN ImportYear）
    birthplace_name VARCHAR(20),   -- 産地名（HN SanchiName）
    sire_breeding_reg_no VARCHAR(10),
    dam_breeding_reg_no VARCHAR(10),
    jv_created_date DATE,          -- JV-Dataデータ作成年月日（yyyymmdd形式）
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (breeding_reg_no)
);
-- 検索用インデックスは schemas/indexes.sql を参照（README: init.sql にはインデックス定義を含めない）

-- 4.4 race_entries_extra（出走馬追加情報）
-- race_entries と 1:1 対応。race_date で同一パーティション戦略を共有する
CREATE TABLE IF NOT EXISTS race_entries_extra (
    id SERIAL,
    race_id VARCHAR(12) NOT NULL,
    horse_number INTEGER NOT NULL,
    race_date DATE NOT NULL,                 -- パーティションキー（races.race_date から冗長化。race_entries と同一）
    -- 競馬ブック スクレイピング情報
    kb_stable_comment TEXT,
    kb_stable_comment_extracted TEXT,     -- 抽出厩舎コメント（kb_stable_comment からノイズを除去した抽出コメント）
    kb_stable_comment_source VARCHAR(20),
    kb_discourse_evaluation VARCHAR(20),
    kb_training_brief TEXT,
    kb_training_analysis TEXT,
    -- netkeiba スクレイピング情報
    nk_stable_comment TEXT,
    nk_stable_comment_extracted TEXT,     -- 抽出厩舎コメント（nk_stable_comment からノイズを除去した抽出コメント）
    nk_stable_evaluation VARCHAR(20),
    nk_training_brief TEXT,
    nk_training_evaluation VARCHAR(20),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id, race_date),
    CONSTRAINT uk_race_entries_extra_unique UNIQUE (race_id, horse_number, race_date),
    CONSTRAINT fk_race_entries_extra_race_id FOREIGN KEY (race_id) REFERENCES races(race_id)
) PARTITION BY RANGE (race_date);
-- パーティション（pg_partman による自動管理）
SELECT partman.create_parent(
    p_parent_table => 'public.race_entries_extra',
    p_control => 'race_date',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '1986-01-01',
    p_default_table => true,
    p_jobmon => false
);

-- 4.5 race_events（レース変更イベントログ）
CREATE TABLE IF NOT EXISTS race_events (
    id SERIAL,
    race_id VARCHAR(12) NOT NULL,
    event_type VARCHAR(20) NOT NULL,
    happened_at TIMESTAMP WITH TIME ZONE NOT NULL,
    payload JSONB NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id, happened_at)
) PARTITION BY RANGE (happened_at);
-- パーティション（pg_partman による自動管理）
SELECT partman.create_parent(
    p_parent_table => 'public.race_events',
    p_control => 'happened_at',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '1986-01-01',
    p_default_table => true,
    p_jobmon => false
);

-- 4.6 race_entry_snapshots（出走馬スナップショット履歴）
CREATE TABLE IF NOT EXISTS race_entry_snapshots (
    id BIGSERIAL,
    race_id VARCHAR(12) NOT NULL,
    horse_number INTEGER NOT NULL,
    snapshot_timing VARCHAR(12) NOT NULL,
    snapshot_time TIMESTAMP WITH TIME ZONE NOT NULL,
    payload JSONB NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uk_race_entry_snapshots UNIQUE (race_id, horse_number, snapshot_timing, snapshot_time),
    PRIMARY KEY (id, snapshot_time)
) PARTITION BY RANGE (snapshot_time);
-- パーティション（pg_partman による自動管理）
SELECT partman.create_parent(
    p_parent_table => 'public.race_entry_snapshots',
    p_control => 'snapshot_time',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '1986-01-01',
    p_default_table => true,
    p_jobmon => false
);

-- 4.7 error_logs（エラーログ）
CREATE TABLE IF NOT EXISTS error_logs (
    id BIGSERIAL PRIMARY KEY,
    process_name VARCHAR(50) NOT NULL,
    error_type VARCHAR(50) NOT NULL,
    severity_level VARCHAR(10) DEFAULT 'ERROR',
    error_message TEXT NOT NULL,
    stack_trace TEXT,
    source_table VARCHAR(50),
    source_record_id VARCHAR(100),
    error_data JSONB,
    occurred_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    resolved_at TIMESTAMP WITH TIME ZONE,
    resolution_note TEXT
);

-- 4.7.1 v_error_log_issue_summary（error_logs 集約ビュー）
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

-- 4.7.2 prune_error_logs（保持期間ポリシー）
-- retention_days より古い行を削除する。既定では unresolved は保持する。
CREATE OR REPLACE FUNCTION prune_error_logs(
    retention_days INTEGER DEFAULT 90,
    include_unresolved BOOLEAN DEFAULT FALSE
)
RETURNS INTEGER
LANGUAGE plpgsql
AS $$
DECLARE
    deleted_count INTEGER;
BEGIN
    IF retention_days < 1 THEN
        RAISE EXCEPTION 'retention_days must be >= 1';
    END IF;

    DELETE FROM error_logs
    WHERE occurred_at < CURRENT_TIMESTAMP - make_interval(days => retention_days)
      AND (include_unresolved OR resolved_at IS NOT NULL);

    GET DIAGNOSTICS deleted_count = ROW_COUNT;
    RETURN deleted_count;
END;
$$;

-- 4.8 audit_logs（データ監査ログ）
CREATE TABLE IF NOT EXISTS audit_logs (
    id BIGSERIAL PRIMARY KEY,
    table_name VARCHAR(50) NOT NULL,
    record_id VARCHAR(100) NOT NULL,
    operation VARCHAR(10) NOT NULL,
    old_values JSONB,
    new_values JSONB,
    changed_by VARCHAR(50),
    changed_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 4.9 dm_mining_predictions（タイム型データマイニング予想）JV_DM_INFO
CREATE TABLE IF NOT EXISTS dm_mining_predictions (
    race_id VARCHAR(12) NOT NULL REFERENCES races(race_id),
    horse_number SMALLINT NOT NULL,
    prediction_phase VARCHAR(1) NOT NULL,
    dm_time VARCHAR(5),
    dm_error_plus VARCHAR(4),
    dm_error_minus VARCHAR(4),
    made_date DATE,
    made_hm VARCHAR(4),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (race_id, horse_number, prediction_phase)
);
-- 検索用インデックスは schemas/indexes.sql を参照

-- 4.10 tm_mining_predictions（対戦型データマイニング予想）JV_TM_INFO
CREATE TABLE IF NOT EXISTS tm_mining_predictions (
    race_id VARCHAR(12) NOT NULL REFERENCES races(race_id),
    horse_number SMALLINT NOT NULL,
    prediction_phase VARCHAR(1) NOT NULL,
    tm_score VARCHAR(5),
    made_date DATE,
    made_hm VARCHAR(4),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (race_id, horse_number, prediction_phase)
);
-- 検索用インデックスは schemas/indexes.sql を参照

-- 4.11 race_entry_stats（出走別着度数スナップショット）JV_CK_CHAKU
CREATE TABLE IF NOT EXISTS race_entry_stats (
    -- キーカラム
    id BIGSERIAL,
    race_id VARCHAR(12) NOT NULL,
    horse_cd VARCHAR(10) NOT NULL,
    race_date DATE NOT NULL,

    -- 馬セクション - 賞金（BIGINT、単位: 百円）
    horse_prize_flat BIGINT,
    horse_prize_steeple BIGINT,
    horse_prize_flat_added BIGINT,
    horse_prize_steeple_added BIGINT,
    horse_prize_flat_obtained BIGINT,
    horse_prize_steeple_obtained BIGINT,

    -- 馬セクション - 着回数（JSONB: [1着,2着,3着,4着,5着,着外]）
    horse_finish_total JSONB,              -- 総合（中央+地方+海外）
    horse_finish_jra JSONB,                -- 中央のみ

    -- 馬セクション - 馬場別着回数（7カラム）
    horse_finish_turf_straight JSONB,      -- 芝・直線
    horse_finish_turf_right JSONB,         -- 芝・右回り
    horse_finish_turf_left JSONB,          -- 芝・左回り
    horse_finish_dirt_straight JSONB,      -- ダート・直線
    horse_finish_dirt_right JSONB,         -- ダート・右回り
    horse_finish_dirt_left JSONB,          -- ダート・左回り
    horse_finish_steeple JSONB,            -- 障害

    -- 馬セクション - 馬場状態別着回数（12カラム）
    horse_finish_turf_good JSONB,
    horse_finish_turf_yielding JSONB,
    horse_finish_turf_heavy JSONB,
    horse_finish_turf_soft JSONB,
    horse_finish_dirt_good JSONB,
    horse_finish_dirt_yielding JSONB,
    horse_finish_dirt_heavy JSONB,
    horse_finish_dirt_soft JSONB,
    horse_finish_steeple_good JSONB,
    horse_finish_steeple_yielding JSONB,
    horse_finish_steeple_heavy JSONB,
    horse_finish_steeple_soft JSONB,

    -- 馬セクション - 距離別着回数（18カラム: 芝9 + ダート9）
    horse_finish_turf_d1200 JSONB,
    horse_finish_turf_d1400 JSONB,
    horse_finish_turf_d1600 JSONB,
    horse_finish_turf_d1800 JSONB,
    horse_finish_turf_d2000 JSONB,
    horse_finish_turf_d2200 JSONB,
    horse_finish_turf_d2400 JSONB,
    horse_finish_turf_d2800 JSONB,
    horse_finish_turf_d2801 JSONB,
    horse_finish_dirt_d1200 JSONB,
    horse_finish_dirt_d1400 JSONB,
    horse_finish_dirt_d1600 JSONB,
    horse_finish_dirt_d1800 JSONB,
    horse_finish_dirt_d2000 JSONB,
    horse_finish_dirt_d2200 JSONB,
    horse_finish_dirt_d2400 JSONB,
    horse_finish_dirt_d2800 JSONB,
    horse_finish_dirt_d2801 JSONB,

    -- 馬セクション - 競馬場別着回数（30カラム: 10場×芝/ダ/障）
    horse_finish_sapporo_turf JSONB,
    horse_finish_sapporo_dirt JSONB,
    horse_finish_sapporo_steeple JSONB,
    horse_finish_hakodate_turf JSONB,
    horse_finish_hakodate_dirt JSONB,
    horse_finish_hakodate_steeple JSONB,
    horse_finish_fukushima_turf JSONB,
    horse_finish_fukushima_dirt JSONB,
    horse_finish_fukushima_steeple JSONB,
    horse_finish_niigata_turf JSONB,
    horse_finish_niigata_dirt JSONB,
    horse_finish_niigata_steeple JSONB,
    horse_finish_tokyo_turf JSONB,
    horse_finish_tokyo_dirt JSONB,
    horse_finish_tokyo_steeple JSONB,
    horse_finish_nakayama_turf JSONB,
    horse_finish_nakayama_dirt JSONB,
    horse_finish_nakayama_steeple JSONB,
    horse_finish_chukyo_turf JSONB,
    horse_finish_chukyo_dirt JSONB,
    horse_finish_chukyo_steeple JSONB,
    horse_finish_kyoto_turf JSONB,
    horse_finish_kyoto_dirt JSONB,
    horse_finish_kyoto_steeple JSONB,
    horse_finish_hanshin_turf JSONB,
    horse_finish_hanshin_dirt JSONB,
    horse_finish_hanshin_steeple JSONB,
    horse_finish_kokura_turf JSONB,
    horse_finish_kokura_dirt JSONB,
    horse_finish_kokura_steeple JSONB,

    -- 馬セクション - 脚質傾向
    horse_running_style_front INTEGER,
    horse_running_style_stalker INTEGER,
    horse_running_style_closer INTEGER,
    horse_running_style_finisher INTEGER,

    -- 馬セクション - 登録レース数
    horse_race_count INTEGER,

    -- 騎手セクション
    jockey_cd VARCHAR(5),
    -- 騎手本年成績
    jockey_year_set_year INTEGER,
    jockey_year_prize_flat BIGINT,
    jockey_year_prize_steeple BIGINT,
    jockey_year_prize_flat_added BIGINT,
    jockey_year_prize_steeple_added BIGINT,
    jockey_year_finish_turf JSONB,
    jockey_year_finish_dirt JSONB,
    jockey_year_finish_steeple JSONB,
    jockey_year_finish_turf_d1200 JSONB,
    jockey_year_finish_turf_d1400 JSONB,
    jockey_year_finish_turf_d1600 JSONB,
    jockey_year_finish_turf_d1800 JSONB,
    jockey_year_finish_turf_d2000 JSONB,
    jockey_year_finish_turf_d2200 JSONB,
    jockey_year_finish_turf_d2400 JSONB,
    jockey_year_finish_turf_d2800 JSONB,
    jockey_year_finish_turf_d2801 JSONB,
    jockey_year_finish_dirt_d1200 JSONB,
    jockey_year_finish_dirt_d1400 JSONB,
    jockey_year_finish_dirt_d1600 JSONB,
    jockey_year_finish_dirt_d1800 JSONB,
    jockey_year_finish_dirt_d2000 JSONB,
    jockey_year_finish_dirt_d2200 JSONB,
    jockey_year_finish_dirt_d2400 JSONB,
    jockey_year_finish_dirt_d2800 JSONB,
    jockey_year_finish_dirt_d2801 JSONB,
    jockey_year_finish_sapporo_turf JSONB,
    jockey_year_finish_sapporo_dirt JSONB,
    jockey_year_finish_sapporo_steeple JSONB,
    jockey_year_finish_hakodate_turf JSONB,
    jockey_year_finish_hakodate_dirt JSONB,
    jockey_year_finish_hakodate_steeple JSONB,
    jockey_year_finish_fukushima_turf JSONB,
    jockey_year_finish_fukushima_dirt JSONB,
    jockey_year_finish_fukushima_steeple JSONB,
    jockey_year_finish_niigata_turf JSONB,
    jockey_year_finish_niigata_dirt JSONB,
    jockey_year_finish_niigata_steeple JSONB,
    jockey_year_finish_tokyo_turf JSONB,
    jockey_year_finish_tokyo_dirt JSONB,
    jockey_year_finish_tokyo_steeple JSONB,
    jockey_year_finish_nakayama_turf JSONB,
    jockey_year_finish_nakayama_dirt JSONB,
    jockey_year_finish_nakayama_steeple JSONB,
    jockey_year_finish_chukyo_turf JSONB,
    jockey_year_finish_chukyo_dirt JSONB,
    jockey_year_finish_chukyo_steeple JSONB,
    jockey_year_finish_kyoto_turf JSONB,
    jockey_year_finish_kyoto_dirt JSONB,
    jockey_year_finish_kyoto_steeple JSONB,
    jockey_year_finish_hanshin_turf JSONB,
    jockey_year_finish_hanshin_dirt JSONB,
    jockey_year_finish_hanshin_steeple JSONB,
    jockey_year_finish_kokura_turf JSONB,
    jockey_year_finish_kokura_dirt JSONB,
    jockey_year_finish_kokura_steeple JSONB,
    -- 騎手累計成績
    jockey_career_set_year INTEGER,
    jockey_career_prize_flat BIGINT,
    jockey_career_prize_steeple BIGINT,
    jockey_career_prize_flat_added BIGINT,
    jockey_career_prize_steeple_added BIGINT,
    jockey_career_finish_turf JSONB,
    jockey_career_finish_dirt JSONB,
    jockey_career_finish_steeple JSONB,
    jockey_career_finish_turf_d1200 JSONB,
    jockey_career_finish_turf_d1400 JSONB,
    jockey_career_finish_turf_d1600 JSONB,
    jockey_career_finish_turf_d1800 JSONB,
    jockey_career_finish_turf_d2000 JSONB,
    jockey_career_finish_turf_d2200 JSONB,
    jockey_career_finish_turf_d2400 JSONB,
    jockey_career_finish_turf_d2800 JSONB,
    jockey_career_finish_turf_d2801 JSONB,
    jockey_career_finish_dirt_d1200 JSONB,
    jockey_career_finish_dirt_d1400 JSONB,
    jockey_career_finish_dirt_d1600 JSONB,
    jockey_career_finish_dirt_d1800 JSONB,
    jockey_career_finish_dirt_d2000 JSONB,
    jockey_career_finish_dirt_d2200 JSONB,
    jockey_career_finish_dirt_d2400 JSONB,
    jockey_career_finish_dirt_d2800 JSONB,
    jockey_career_finish_dirt_d2801 JSONB,
    jockey_career_finish_sapporo_turf JSONB,
    jockey_career_finish_sapporo_dirt JSONB,
    jockey_career_finish_sapporo_steeple JSONB,
    jockey_career_finish_hakodate_turf JSONB,
    jockey_career_finish_hakodate_dirt JSONB,
    jockey_career_finish_hakodate_steeple JSONB,
    jockey_career_finish_fukushima_turf JSONB,
    jockey_career_finish_fukushima_dirt JSONB,
    jockey_career_finish_fukushima_steeple JSONB,
    jockey_career_finish_niigata_turf JSONB,
    jockey_career_finish_niigata_dirt JSONB,
    jockey_career_finish_niigata_steeple JSONB,
    jockey_career_finish_tokyo_turf JSONB,
    jockey_career_finish_tokyo_dirt JSONB,
    jockey_career_finish_tokyo_steeple JSONB,
    jockey_career_finish_nakayama_turf JSONB,
    jockey_career_finish_nakayama_dirt JSONB,
    jockey_career_finish_nakayama_steeple JSONB,
    jockey_career_finish_chukyo_turf JSONB,
    jockey_career_finish_chukyo_dirt JSONB,
    jockey_career_finish_chukyo_steeple JSONB,
    jockey_career_finish_kyoto_turf JSONB,
    jockey_career_finish_kyoto_dirt JSONB,
    jockey_career_finish_kyoto_steeple JSONB,
    jockey_career_finish_hanshin_turf JSONB,
    jockey_career_finish_hanshin_dirt JSONB,
    jockey_career_finish_hanshin_steeple JSONB,
    jockey_career_finish_kokura_turf JSONB,
    jockey_career_finish_kokura_dirt JSONB,
    jockey_career_finish_kokura_steeple JSONB,

    -- 調教師セクション
    trainer_cd VARCHAR(5),
    -- 調教師本年成績
    trainer_year_set_year INTEGER,
    trainer_year_prize_flat BIGINT,
    trainer_year_prize_steeple BIGINT,
    trainer_year_prize_flat_added BIGINT,
    trainer_year_prize_steeple_added BIGINT,
    trainer_year_finish_turf JSONB,
    trainer_year_finish_dirt JSONB,
    trainer_year_finish_steeple JSONB,
    trainer_year_finish_turf_d1200 JSONB,
    trainer_year_finish_turf_d1400 JSONB,
    trainer_year_finish_turf_d1600 JSONB,
    trainer_year_finish_turf_d1800 JSONB,
    trainer_year_finish_turf_d2000 JSONB,
    trainer_year_finish_turf_d2200 JSONB,
    trainer_year_finish_turf_d2400 JSONB,
    trainer_year_finish_turf_d2800 JSONB,
    trainer_year_finish_turf_d2801 JSONB,
    trainer_year_finish_dirt_d1200 JSONB,
    trainer_year_finish_dirt_d1400 JSONB,
    trainer_year_finish_dirt_d1600 JSONB,
    trainer_year_finish_dirt_d1800 JSONB,
    trainer_year_finish_dirt_d2000 JSONB,
    trainer_year_finish_dirt_d2200 JSONB,
    trainer_year_finish_dirt_d2400 JSONB,
    trainer_year_finish_dirt_d2800 JSONB,
    trainer_year_finish_dirt_d2801 JSONB,
    trainer_year_finish_sapporo_turf JSONB,
    trainer_year_finish_sapporo_dirt JSONB,
    trainer_year_finish_sapporo_steeple JSONB,
    trainer_year_finish_hakodate_turf JSONB,
    trainer_year_finish_hakodate_dirt JSONB,
    trainer_year_finish_hakodate_steeple JSONB,
    trainer_year_finish_fukushima_turf JSONB,
    trainer_year_finish_fukushima_dirt JSONB,
    trainer_year_finish_fukushima_steeple JSONB,
    trainer_year_finish_niigata_turf JSONB,
    trainer_year_finish_niigata_dirt JSONB,
    trainer_year_finish_niigata_steeple JSONB,
    trainer_year_finish_tokyo_turf JSONB,
    trainer_year_finish_tokyo_dirt JSONB,
    trainer_year_finish_tokyo_steeple JSONB,
    trainer_year_finish_nakayama_turf JSONB,
    trainer_year_finish_nakayama_dirt JSONB,
    trainer_year_finish_nakayama_steeple JSONB,
    trainer_year_finish_chukyo_turf JSONB,
    trainer_year_finish_chukyo_dirt JSONB,
    trainer_year_finish_chukyo_steeple JSONB,
    trainer_year_finish_kyoto_turf JSONB,
    trainer_year_finish_kyoto_dirt JSONB,
    trainer_year_finish_kyoto_steeple JSONB,
    trainer_year_finish_hanshin_turf JSONB,
    trainer_year_finish_hanshin_dirt JSONB,
    trainer_year_finish_hanshin_steeple JSONB,
    trainer_year_finish_kokura_turf JSONB,
    trainer_year_finish_kokura_dirt JSONB,
    trainer_year_finish_kokura_steeple JSONB,
    -- 調教師累計成績
    trainer_career_set_year INTEGER,
    trainer_career_prize_flat BIGINT,
    trainer_career_prize_steeple BIGINT,
    trainer_career_prize_flat_added BIGINT,
    trainer_career_prize_steeple_added BIGINT,
    trainer_career_finish_turf JSONB,
    trainer_career_finish_dirt JSONB,
    trainer_career_finish_steeple JSONB,
    trainer_career_finish_turf_d1200 JSONB,
    trainer_career_finish_turf_d1400 JSONB,
    trainer_career_finish_turf_d1600 JSONB,
    trainer_career_finish_turf_d1800 JSONB,
    trainer_career_finish_turf_d2000 JSONB,
    trainer_career_finish_turf_d2200 JSONB,
    trainer_career_finish_turf_d2400 JSONB,
    trainer_career_finish_turf_d2800 JSONB,
    trainer_career_finish_turf_d2801 JSONB,
    trainer_career_finish_dirt_d1200 JSONB,
    trainer_career_finish_dirt_d1400 JSONB,
    trainer_career_finish_dirt_d1600 JSONB,
    trainer_career_finish_dirt_d1800 JSONB,
    trainer_career_finish_dirt_d2000 JSONB,
    trainer_career_finish_dirt_d2200 JSONB,
    trainer_career_finish_dirt_d2400 JSONB,
    trainer_career_finish_dirt_d2800 JSONB,
    trainer_career_finish_dirt_d2801 JSONB,
    trainer_career_finish_sapporo_turf JSONB,
    trainer_career_finish_sapporo_dirt JSONB,
    trainer_career_finish_sapporo_steeple JSONB,
    trainer_career_finish_hakodate_turf JSONB,
    trainer_career_finish_hakodate_dirt JSONB,
    trainer_career_finish_hakodate_steeple JSONB,
    trainer_career_finish_fukushima_turf JSONB,
    trainer_career_finish_fukushima_dirt JSONB,
    trainer_career_finish_fukushima_steeple JSONB,
    trainer_career_finish_niigata_turf JSONB,
    trainer_career_finish_niigata_dirt JSONB,
    trainer_career_finish_niigata_steeple JSONB,
    trainer_career_finish_tokyo_turf JSONB,
    trainer_career_finish_tokyo_dirt JSONB,
    trainer_career_finish_tokyo_steeple JSONB,
    trainer_career_finish_nakayama_turf JSONB,
    trainer_career_finish_nakayama_dirt JSONB,
    trainer_career_finish_nakayama_steeple JSONB,
    trainer_career_finish_chukyo_turf JSONB,
    trainer_career_finish_chukyo_dirt JSONB,
    trainer_career_finish_chukyo_steeple JSONB,
    trainer_career_finish_kyoto_turf JSONB,
    trainer_career_finish_kyoto_dirt JSONB,
    trainer_career_finish_kyoto_steeple JSONB,
    trainer_career_finish_hanshin_turf JSONB,
    trainer_career_finish_hanshin_dirt JSONB,
    trainer_career_finish_hanshin_steeple JSONB,
    trainer_career_finish_kokura_turf JSONB,
    trainer_career_finish_kokura_dirt JSONB,
    trainer_career_finish_kokura_steeple JSONB,

    -- 馬主セクション
    owner_cd VARCHAR(6),
    owner_year_set_year INTEGER,
    owner_year_prize_main BIGINT,
    owner_year_prize_added BIGINT,
    owner_year_finish JSONB,
    owner_career_set_year INTEGER,
    owner_career_prize_main BIGINT,
    owner_career_prize_added BIGINT,
    owner_career_finish JSONB,

    -- 生産者セクション
    breeder_cd VARCHAR(8),
    breeder_year_set_year INTEGER,
    breeder_year_prize_main BIGINT,
    breeder_year_prize_added BIGINT,
    breeder_year_finish JSONB,
    breeder_career_set_year INTEGER,
    breeder_career_prize_main BIGINT,
    breeder_career_prize_added BIGINT,
    breeder_career_finish JSONB,

    -- メタデータ
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,

    PRIMARY KEY (id, race_date),
    CONSTRAINT uk_race_entry_stats UNIQUE (race_id, horse_cd, race_date),
    CONSTRAINT fk_race_entry_stats_race FOREIGN KEY (race_id) REFERENCES races(race_id)
) PARTITION BY RANGE (race_date);
-- パーティション（pg_partman による自動管理。CKデータは2004年以降）
SELECT partman.create_parent(
    p_parent_table => 'public.race_entry_stats',
    p_control => 'race_date',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '2004-01-01',
    p_default_table => true,
    p_jobmon => false
);

-- 4.12 etl_watermarks（増分取得用水準）Phase 3 M3-2 用。設計書: 13-tables-auxiliary.md §8
CREATE TABLE IF NOT EXISTS etl_watermarks (
    phase VARCHAR(20) NOT NULL PRIMARY KEY,
    last_fetched_at TIMESTAMP WITH TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 4.13 race_comments_features（コメント構造化特徴量）
-- race_entries_extra のテキストカラムを LLM で分析し、構造化特徴量を JSONB に格納する。
-- 予測モデル（LightGBM 等）への入力用。
CREATE TABLE IF NOT EXISTS race_comments_features (
    id SERIAL,
    race_id VARCHAR(12) NOT NULL,
    horse_number INTEGER NOT NULL,
    race_date DATE NOT NULL,
    target_column VARCHAR(50) NOT NULL,
    llm_model VARCHAR(50) NOT NULL,
    prompt_version VARCHAR(20) NOT NULL DEFAULT 'v1.1',
    analysis_result JSONB NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id, race_date),
    CONSTRAINT uk_race_comments_features UNIQUE (
        race_id, horse_number, target_column, llm_model, prompt_version, race_date
    ),
    CONSTRAINT fk_race_comments_features_race_id FOREIGN KEY (race_id) REFERENCES races(race_id)
) PARTITION BY RANGE (race_date);
-- パーティション（pg_partman による自動管理）
SELECT partman.create_parent(
    p_parent_table => 'public.race_comments_features',
    p_control => 'race_date',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '1986-01-01',
    p_default_table => true,
    p_jobmon => false
);

-- 4.14 race_comments_embeddings（コメントベクトル埋め込み）
-- race_entries_extra のテキストカラムをベクトル化し pgvector で格納する。
-- RAG・類似コメント検索用。パーティションなし（HNSW インデックス効率優先）。
CREATE TABLE IF NOT EXISTS race_comments_embeddings (
    id BIGSERIAL PRIMARY KEY,
    race_id VARCHAR(12) NOT NULL,
    horse_number INTEGER NOT NULL,
    race_date DATE NOT NULL,
    target_column VARCHAR(50) NOT NULL,
    embedding_model VARCHAR(50) NOT NULL,
    vector_data vector(384),
    source_text TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uk_race_comments_embeddings UNIQUE (
        race_id, horse_number, target_column, embedding_model
    ),
    CONSTRAINT fk_race_comments_embeddings_race_id FOREIGN KEY (race_id) REFERENCES races(race_id)
);

-- 4.15 training_records.race_id 推定更新（調教日以降のその馬の最初の出走を対応付け）
-- バッチ処理 + DISTINCT ON で大量データでも高速・低負荷に更新
-- training_date をサブクエリから返し、UPDATE の WHERE 条件に含めることで
-- パーティションプルーニングを有効にしている。
CREATE OR REPLACE PROCEDURE refresh_training_record_race_ids()
LANGUAGE plpgsql AS $$
DECLARE
    batch_size INTEGER := 100000;
    updated_count INTEGER;
    total_count INTEGER := 0;
BEGIN
    -- 作業メモリを一時的に増加（ソート・ハッシュ結合の高速化）
    SET LOCAL work_mem = '256MB';

    LOOP
        UPDATE training_records tr
        SET
            race_id = match.race_id,
            updated_at = CURRENT_TIMESTAMP
        FROM (
            SELECT DISTINCT ON (t.id, t.training_date)
                   t.id AS tr_id, t.training_date AS tr_date, re.race_id
            FROM training_records t
            JOIN race_entries re ON re.horse_cd = t.horse_cd
                                AND re.race_date > t.training_date
            WHERE t.race_id IS NULL
            ORDER BY t.id, t.training_date, re.race_date
            LIMIT batch_size
        ) match
        WHERE tr.id = match.tr_id AND tr.training_date = match.tr_date;

        GET DIAGNOSTICS updated_count = ROW_COUNT;
        total_count := total_count + updated_count;

        -- 進捗ログ
        IF updated_count > 0 THEN
            RAISE NOTICE 'refresh_training_record_race_ids: バッチ更新 % 件（累計 % 件）', updated_count, total_count;
        END IF;

        -- バッチサイズ未満なら完了
        EXIT WHEN updated_count < batch_size;

        -- 次のバッチ前に COMMIT（ロック解放・WAL 肥大化防止）
        COMMIT;
    END LOOP;

    RAISE NOTICE 'refresh_training_record_race_ids: 完了（合計 % 件更新）', total_count;
END;
$$;

-- 4.13 pedigree_closure 再構築プロシージャ（世代別 INSERT で再帰 CTE を廃止し高速化）
CREATE OR REPLACE PROCEDURE refresh_pedigree_closure(p_max_generation INTEGER DEFAULT 4)
LANGUAGE plpgsql AS $$
DECLARE
    start_time TIMESTAMP WITH TIME ZONE;
    end_time TIMESTAMP WITH TIME ZONE;
    row_count INTEGER;
BEGIN
    IF p_max_generation NOT IN (3, 4, 5) THEN
        RAISE EXCEPTION 'p_max_generation must be 3, 4, or 5, got %', p_max_generation;
    END IF;
    start_time := NOW();
    RAISE NOTICE 'pedigree_closure: インデックス削除・TRUNCATE を実行します...';
    DROP INDEX IF EXISTS idx_pedigree_closure_ancestor;
    DROP INDEX IF EXISTS idx_pedigree_closure_descendant;
    TRUNCATE TABLE pedigree_closure;
    SET LOCAL work_mem = '512MB';
    -- 1〜3 代: horses の非正規化カラムから直接 INSERT（再帰なし、インデックス不要）
    RAISE NOTICE 'pedigree_closure: 1 代を投入します...';
    INSERT INTO pedigree_closure (ancestor_cd, descendant_cd, generation, ancestor_name, descendant_name)
    SELECT h.sire_cd, h.horse_cd, 1, h.sire_name, h.horse_name FROM horses h WHERE h.sire_cd IS NOT NULL
    UNION ALL
    SELECT h.dam_cd, h.horse_cd, 1, h.dam_name, h.horse_name FROM horses h WHERE h.dam_cd IS NOT NULL
    ON CONFLICT (ancestor_cd, descendant_cd, generation) DO NOTHING;
    RAISE NOTICE 'pedigree_closure: 2 代を投入します...';
    INSERT INTO pedigree_closure (ancestor_cd, descendant_cd, generation, ancestor_name, descendant_name)
    SELECT h.sire_sire_cd, h.horse_cd, 2, h.sire_sire_name, h.horse_name FROM horses h WHERE h.sire_sire_cd IS NOT NULL
    UNION ALL
    SELECT h.sire_dam_cd, h.horse_cd, 2, h.sire_dam_name, h.horse_name FROM horses h WHERE h.sire_dam_cd IS NOT NULL
    UNION ALL
    SELECT h.dam_sire_cd, h.horse_cd, 2, h.dam_sire_name, h.horse_name FROM horses h WHERE h.dam_sire_cd IS NOT NULL
    UNION ALL
    SELECT h.dam_dam_cd, h.horse_cd, 2, h.dam_dam_name, h.horse_name FROM horses h WHERE h.dam_dam_cd IS NOT NULL
    ON CONFLICT (ancestor_cd, descendant_cd, generation) DO NOTHING;
    RAISE NOTICE 'pedigree_closure: 3 代を投入します...';
    INSERT INTO pedigree_closure (ancestor_cd, descendant_cd, generation, ancestor_name, descendant_name)
    SELECT h.sire_sire_sire_cd, h.horse_cd, 3, h.sire_sire_sire_name, h.horse_name FROM horses h WHERE h.sire_sire_sire_cd IS NOT NULL
    UNION ALL
    SELECT h.sire_sire_dam_cd, h.horse_cd, 3, h.sire_sire_dam_name, h.horse_name FROM horses h WHERE h.sire_sire_dam_cd IS NOT NULL
    UNION ALL
    SELECT h.sire_dam_sire_cd, h.horse_cd, 3, h.sire_dam_sire_name, h.horse_name FROM horses h WHERE h.sire_dam_sire_cd IS NOT NULL
    UNION ALL
    SELECT h.sire_dam_dam_cd, h.horse_cd, 3, h.sire_dam_dam_name, h.horse_name FROM horses h WHERE h.sire_dam_dam_cd IS NOT NULL
    UNION ALL
    SELECT h.dam_sire_sire_cd, h.horse_cd, 3, h.dam_sire_sire_name, h.horse_name FROM horses h WHERE h.dam_sire_sire_cd IS NOT NULL
    UNION ALL
    SELECT h.dam_sire_dam_cd, h.horse_cd, 3, h.dam_sire_dam_name, h.horse_name FROM horses h WHERE h.dam_sire_dam_cd IS NOT NULL
    UNION ALL
    SELECT h.dam_dam_sire_cd, h.horse_cd, 3, h.dam_dam_sire_name, h.horse_name FROM horses h WHERE h.dam_dam_sire_cd IS NOT NULL
    UNION ALL
    SELECT h.dam_dam_dam_cd, h.horse_cd, 3, h.dam_dam_dam_name, h.horse_name FROM horses h WHERE h.dam_dam_dam_cd IS NOT NULL
    ON CONFLICT (ancestor_cd, descendant_cd, generation) DO NOTHING;
    -- =========================================================================
    -- 4・5 代: breeding_horses テーブルのみで構築
    -- =========================================================================
    -- 設計原則:
    --   1. ancestor_cd は全世代で「繁殖登録番号」に統一する（クロス判定の一貫性）
    --   2. breeding_horses.breeding_reg_no（PK、ユニーク）で JOIN する → 爆発しない
    --   3. '0000000000'（未登録馬）はフィルタする → クロスプロダクト回避
    --
    -- 使わないもの:
    --   - horses テーブル（breeding_num が非ユニーク。種牡馬は数千頭の産駒が
    --     同じ breeding_num を持ち、JOIN が爆発する）
    --   - breeding_horses.horse_cd（血統登録番号形式で ancestor_cd と形式不一致、
    --     かつ非ユニーク。'0000000000' が 86,000 件以上ありクロスプロダクト発生）
    -- =========================================================================
    IF p_max_generation >= 4 THEN
        RAISE NOTICE 'pedigree_closure: 4 代を投入します（breeding_horses）...';
        -- sire側: 3代目祖先の父（繁殖登録番号）を取得
        INSERT INTO pedigree_closure (ancestor_cd, descendant_cd, generation, ancestor_name, descendant_name)
        SELECT bh_one.sire_breeding_reg_no, t.descendant_cd, 4,
               bh_sire.horse_name, t.descendant_name
        FROM pedigree_closure t
        JOIN breeding_horses bh_one
            ON bh_one.breeding_reg_no = t.ancestor_cd
            AND bh_one.sire_breeding_reg_no IS NOT NULL
            AND bh_one.sire_breeding_reg_no != '0000000000'
        LEFT JOIN breeding_horses bh_sire
            ON bh_sire.breeding_reg_no = bh_one.sire_breeding_reg_no
        WHERE t.generation = 3
            AND t.ancestor_cd != '0000000000'
        ON CONFLICT (ancestor_cd, descendant_cd, generation) DO NOTHING;
        -- dam側: 3代目祖先の母（繁殖登録番号）を取得
        INSERT INTO pedigree_closure (ancestor_cd, descendant_cd, generation, ancestor_name, descendant_name)
        SELECT bh_one.dam_breeding_reg_no, t.descendant_cd, 4,
               bh_dam.horse_name, t.descendant_name
        FROM pedigree_closure t
        JOIN breeding_horses bh_one
            ON bh_one.breeding_reg_no = t.ancestor_cd
            AND bh_one.dam_breeding_reg_no IS NOT NULL
            AND bh_one.dam_breeding_reg_no != '0000000000'
        LEFT JOIN breeding_horses bh_dam
            ON bh_dam.breeding_reg_no = bh_one.dam_breeding_reg_no
        WHERE t.generation = 3
            AND t.ancestor_cd != '0000000000'
        ON CONFLICT (ancestor_cd, descendant_cd, generation) DO NOTHING;

        IF p_max_generation >= 5 THEN
            RAISE NOTICE 'pedigree_closure: 5 代を投入します（breeding_horses）...';
            -- 4代目の ancestor_cd も繁殖登録番号なので、同じ方法で 5 代目を取得
            -- sire側
            INSERT INTO pedigree_closure (ancestor_cd, descendant_cd, generation, ancestor_name, descendant_name)
            SELECT bh_one.sire_breeding_reg_no, t.descendant_cd, 5,
                   bh_sire.horse_name, t.descendant_name
            FROM pedigree_closure t
            JOIN breeding_horses bh_one
                ON bh_one.breeding_reg_no = t.ancestor_cd
                AND bh_one.sire_breeding_reg_no IS NOT NULL
                AND bh_one.sire_breeding_reg_no != '0000000000'
            LEFT JOIN breeding_horses bh_sire
                ON bh_sire.breeding_reg_no = bh_one.sire_breeding_reg_no
            WHERE t.generation = 4
                AND t.ancestor_cd != '0000000000'
            ON CONFLICT (ancestor_cd, descendant_cd, generation) DO NOTHING;
            -- dam側
            INSERT INTO pedigree_closure (ancestor_cd, descendant_cd, generation, ancestor_name, descendant_name)
            SELECT bh_one.dam_breeding_reg_no, t.descendant_cd, 5,
                   bh_dam.horse_name, t.descendant_name
            FROM pedigree_closure t
            JOIN breeding_horses bh_one
                ON bh_one.breeding_reg_no = t.ancestor_cd
                AND bh_one.dam_breeding_reg_no IS NOT NULL
                AND bh_one.dam_breeding_reg_no != '0000000000'
            LEFT JOIN breeding_horses bh_dam
                ON bh_dam.breeding_reg_no = bh_one.dam_breeding_reg_no
            WHERE t.generation = 4
                AND t.ancestor_cd != '0000000000'
            ON CONFLICT (ancestor_cd, descendant_cd, generation) DO NOTHING;
        END IF;
    END IF;
    SELECT COUNT(*) INTO row_count FROM pedigree_closure;
    RAISE NOTICE 'pedigree_closure: 全世代 INSERT 完了（合計 % 行）。インデックス idx_pedigree_closure_ancestor を作成しています...', row_count;
    -- 副次インデックスを再作成（検索用）。
    CREATE INDEX idx_pedigree_closure_ancestor ON pedigree_closure(ancestor_cd, generation);
    RAISE NOTICE 'pedigree_closure: idx_pedigree_closure_ancestor 作成完了。idx_pedigree_closure_descendant を作成しています...';
    CREATE INDEX idx_pedigree_closure_descendant ON pedigree_closure(descendant_cd, generation);
    RAISE NOTICE 'pedigree_closure: インデックス作成完了。ANALYZE を実行しています...';
    ANALYZE pedigree_closure;
    end_time := NOW();
    RAISE NOTICE 'pedigree_closure refreshed: % rows inserted in %', row_count, end_time - start_time;
    RAISE NOTICE 'by generation: %', COALESCE(
        (SELECT string_agg(g::text || ':' || c::text, ', ' ORDER BY g) FROM (SELECT generation AS g, COUNT(*) AS c FROM pedigree_closure GROUP BY generation) t),
        'none'
    );
END;
$$;

-- =============================================================================
-- 5. トリガー
-- =============================================================================

-- updated_at 自動更新
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- updated_at トリガーを全テーブルにアタッチ
-- パーティションテーブルの場合、親テーブルのトリガーは全パーティションに自動伝播する
DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'breeders', 'owners', 'jockeys', 'trainers', 'horses',
        'races', 'race_entries', 'courses', 'course_records',
        'odds', 'odds_win_history', 'payouts', 'training_records',
        'code_masters', 'breeding_horses', 'race_entries_extra',
        'dm_mining_predictions', 'tm_mining_predictions', 'race_entry_stats',
        'etl_watermarks', 'race_comments_features'
    ]
    LOOP
        EXECUTE format(
            'DROP TRIGGER IF EXISTS trg_updated_at_%I ON %I', tbl, tbl
        );
        EXECUTE format(
            'CREATE TRIGGER trg_updated_at_%I '
            'BEFORE UPDATE ON %I '
            'FOR EACH ROW EXECUTE FUNCTION update_updated_at_column()',
            tbl, tbl
        );
    END LOOP;
END $$;

-- 注: sync_race_date トリガーは廃止。
-- race_id に開催日（YYYYMMDDJJRR）が含まれるため、同一 race_id で
-- race_date が変更されることはない。順延レースは別 race_id として管理する。

-- 血統名称更新伝播（horses.horse_name 更新時に子孫馬の血統名称を自動更新）
CREATE OR REPLACE FUNCTION update_descendant_pedigree()
RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND (OLD.horse_name IS DISTINCT FROM NEW.horse_name) THEN
        -- 1代目（直接の子）
        UPDATE horses SET sire_name = NEW.horse_name WHERE sire_cd = NEW.horse_cd;
        UPDATE horses SET dam_name = NEW.horse_name WHERE dam_cd = NEW.horse_cd;
        
        -- 2代目（孫）
        UPDATE horses SET sire_sire_name = NEW.horse_name WHERE sire_sire_cd = NEW.horse_cd;
        UPDATE horses SET sire_dam_name = NEW.horse_name WHERE sire_dam_cd = NEW.horse_cd;
        UPDATE horses SET dam_sire_name = NEW.horse_name WHERE dam_sire_cd = NEW.horse_cd;
        UPDATE horses SET dam_dam_name = NEW.horse_name WHERE dam_dam_cd = NEW.horse_cd;
        
        -- 3代目（曾孫）
        UPDATE horses SET sire_sire_sire_name = NEW.horse_name WHERE sire_sire_sire_cd = NEW.horse_cd;
        UPDATE horses SET sire_sire_dam_name = NEW.horse_name WHERE sire_sire_dam_cd = NEW.horse_cd;
        UPDATE horses SET sire_dam_sire_name = NEW.horse_name WHERE sire_dam_sire_cd = NEW.horse_cd;
        UPDATE horses SET sire_dam_dam_name = NEW.horse_name WHERE sire_dam_dam_cd = NEW.horse_cd;
        UPDATE horses SET dam_sire_sire_name = NEW.horse_name WHERE dam_sire_sire_cd = NEW.horse_cd;
        UPDATE horses SET dam_sire_dam_name = NEW.horse_name WHERE dam_sire_dam_cd = NEW.horse_cd;
        UPDATE horses SET dam_dam_sire_name = NEW.horse_name WHERE dam_dam_sire_cd = NEW.horse_cd;
        UPDATE horses SET dam_dam_dam_name = NEW.horse_name WHERE dam_dam_dam_cd = NEW.horse_cd;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_update_descendant_pedigree ON horses;
CREATE TRIGGER trg_update_descendant_pedigree
    AFTER UPDATE ON horses
    FOR EACH ROW
    WHEN (OLD.horse_name IS DISTINCT FROM NEW.horse_name)
    EXECUTE FUNCTION update_descendant_pedigree();

-- ゴーストレコード作成トリガー（race_entries への挿入・更新時に参照先マスタが存在しない場合に自動作成）
CREATE OR REPLACE FUNCTION ensure_jockey_exists() RETURNS TRIGGER AS $$
BEGIN
    IF NEW.jockey_cd IS NOT NULL THEN
        INSERT INTO jockeys (jockey_cd, jockey_name, is_stub, created_at, updated_at)
        VALUES (NEW.jockey_cd, COALESCE(NEW.jockey_name, '未登録騎手'), TRUE, NOW(), NOW())
        ON CONFLICT (jockey_cd) DO NOTHING;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION ensure_trainer_exists() RETURNS TRIGGER AS $$
DECLARE
    v_name VARCHAR;
BEGIN
    IF NEW.trainer_cd IS NOT NULL THEN
        -- race_entries には trainer_name、jockeys には trainer_short_name があるため
        -- テーブルごとに参照するカラムを切り替える
        IF TG_TABLE_NAME = 'race_entries' THEN
            v_name := NEW.trainer_name;
        ELSIF TG_TABLE_NAME = 'jockeys' THEN
            v_name := NEW.trainer_short_name;
        END IF;
        INSERT INTO trainers (trainer_cd, trainer_name, is_stub, created_at, updated_at)
        VALUES (NEW.trainer_cd, COALESCE(v_name, '未登録調教師'), TRUE, NOW(), NOW())
        ON CONFLICT (trainer_cd) DO NOTHING;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION ensure_owner_exists() RETURNS TRIGGER AS $$
BEGIN
    IF NEW.owner_cd IS NOT NULL THEN
        INSERT INTO owners (owner_cd, owner_name, is_stub, created_at, updated_at)
        VALUES (NEW.owner_cd, COALESCE(NEW.owner_name, '未登録馬主'), TRUE, NOW(), NOW())
        ON CONFLICT (owner_cd) DO NOTHING;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION ensure_horse_exists() RETURNS TRIGGER AS $$
BEGIN
    IF NEW.horse_cd IS NOT NULL THEN
        INSERT INTO horses (horse_cd, horse_name, is_stub, created_at, updated_at)
        VALUES (NEW.horse_cd, COALESCE(NEW.horse_name, '未登録馬'), TRUE, NOW(), NOW())
        ON CONFLICT (horse_cd) DO NOTHING;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ゴーストレコード作成トリガー（horses への挿入・更新時に参照先マスタが存在しない場合に自動作成）
CREATE OR REPLACE FUNCTION ensure_horse_master_refs() RETURNS TRIGGER AS $$
BEGIN
    IF NEW.trainer_cd IS NOT NULL THEN
        INSERT INTO trainers (trainer_cd, trainer_name, is_stub, created_at, updated_at)
        VALUES (NEW.trainer_cd, COALESCE(NEW.trainer_short_name, '未登録調教師'), TRUE, NOW(), NOW())
        ON CONFLICT (trainer_cd) DO NOTHING;
    END IF;
    IF NEW.breeder_cd IS NOT NULL THEN
        INSERT INTO breeders (breeder_cd, breeder_name, is_stub, created_at, updated_at)
        VALUES (NEW.breeder_cd, COALESCE(NEW.breeder_name, '未登録生産者'), TRUE, NOW(), NOW())
        ON CONFLICT (breeder_cd) DO NOTHING;
    END IF;
    IF NEW.owner_cd IS NOT NULL THEN
        INSERT INTO owners (owner_cd, owner_name, is_stub, created_at, updated_at)
        VALUES (NEW.owner_cd, COALESCE(NEW.owner_name, '未登録馬主'), TRUE, NOW(), NOW())
        ON CONFLICT (owner_cd) DO NOTHING;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_ensure_horse_master_refs ON horses;
CREATE TRIGGER trg_ensure_horse_master_refs
    BEFORE INSERT OR UPDATE ON horses
    FOR EACH ROW EXECUTE FUNCTION ensure_horse_master_refs();

-- ゴーストレコード作成トリガー（jockeys への挿入・更新時に所属調教師マスタが存在しない場合に自動作成）
DROP TRIGGER IF EXISTS trg_ensure_trainer_exists_on_jockeys ON jockeys;
CREATE TRIGGER trg_ensure_trainer_exists_on_jockeys
    BEFORE INSERT OR UPDATE ON jockeys
    FOR EACH ROW EXECUTE FUNCTION ensure_trainer_exists();

DROP TRIGGER IF EXISTS trg_ensure_jockey_exists_before_insert ON race_entries;
CREATE TRIGGER trg_ensure_jockey_exists_before_insert
    BEFORE INSERT OR UPDATE ON race_entries
    FOR EACH ROW EXECUTE FUNCTION ensure_jockey_exists();

DROP TRIGGER IF EXISTS trg_ensure_trainer_exists_before_insert ON race_entries;
CREATE TRIGGER trg_ensure_trainer_exists_before_insert
    BEFORE INSERT OR UPDATE ON race_entries
    FOR EACH ROW EXECUTE FUNCTION ensure_trainer_exists();

DROP TRIGGER IF EXISTS trg_ensure_owner_exists_before_insert ON race_entries;
CREATE TRIGGER trg_ensure_owner_exists_before_insert
    BEFORE INSERT OR UPDATE ON race_entries
    FOR EACH ROW EXECUTE FUNCTION ensure_owner_exists();

DROP TRIGGER IF EXISTS trg_ensure_horse_exists_before_insert ON race_entries;
CREATE TRIGGER trg_ensure_horse_exists_before_insert
    BEFORE INSERT OR UPDATE ON race_entries
    FOR EACH ROW EXECUTE FUNCTION ensure_horse_exists();

-- =============================================================================
-- 6. pg_cron: パーティション自動メンテナンスのスケジュール
-- pg_cron のみでメンテナンスを実行する（pg_partman_bgw は使用しない）。
-- 毎月1日 02:00 に run_maintenance_proc() を実行し、新年度パーティションを自動追加する。
-- pg_cron は cron.database_name の DB でのみ利用可能。テスト用 DB ではスキップする。
-- =============================================================================
DO $$
BEGIN
    IF current_database() = current_setting('cron.database_name', TRUE)
       AND EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_cron') THEN
        -- 既存ジョブがあれば削除（冪等性）
        BEGIN
            PERFORM cron.unschedule('partman-maintenance');
        EXCEPTION WHEN OTHERS THEN
            NULL;
        END;
        PERFORM cron.schedule(
            'partman-maintenance',
            '0 2 1 * *',
            'CALL partman.run_maintenance_proc()'
        );
    ELSE
        RAISE NOTICE 'pg_cron schedule: skipped (not cron.database_name or pg_cron not installed)';
    END IF;
END $$;

-- =============================================================================
-- 7. code_masters 初期データ
-- 正本: docs/database/code-reference.md, references/JVData_Specifications_code.csv
-- 投入する場合: psql -f schemas/seeds/code_masters.sql または README の手順を参照
-- （\ir は psql 専用のため、init-db では実行しない）
-- =============================================================================
