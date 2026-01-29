-- jvstable Phase 1 スキーマ初期化
-- 設計書: docs/database/tables-master.md, docs/database/tables-races.md
-- 実行順: マスタ(horses, jockeys, trainers, breeders, owners) → races → race_entries

-- =============================================================================
-- 1. マスタテーブル（FK 依存順: breeders, owners, jockeys, trainers, horses）
-- =============================================================================

-- 1.1 breeders（生産者情報）JV_BR_BREEDER
CREATE TABLE IF NOT EXISTS breeders (
    breeder_cd VARCHAR(5) PRIMARY KEY,
    breeder_name VARCHAR(100) NOT NULL,
    is_stub BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_breeders_name ON breeders(breeder_name);
CREATE INDEX IF NOT EXISTS idx_breeders_stub ON breeders(is_stub) WHERE is_stub = TRUE;

-- 1.2 owners（馬主情報）JV_BN_BANUSI
CREATE TABLE IF NOT EXISTS owners (
    owner_cd VARCHAR(6) PRIMARY KEY,
    owner_name VARCHAR(64) NOT NULL,
    is_stub BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_owners_name ON owners(owner_name);
CREATE INDEX IF NOT EXISTS idx_owners_stub ON owners(is_stub) WHERE is_stub = TRUE;

-- 1.3 jockeys（騎手情報）JV_KS_KISYU
CREATE TABLE IF NOT EXISTS jockeys (
    jockey_cd VARCHAR(5) PRIMARY KEY,
    jockey_name VARCHAR(34) NOT NULL,
    jockey_name_kana VARCHAR(30),
    jockey_name_eng VARCHAR(80),
    jockey_short_name VARCHAR(8),
    birth_date DATE,
    gender_cd VARCHAR(1),
    license_cd VARCHAR(1),
    apprentice_cd VARCHAR(1),
    region_cd VARCHAR(1),
    belonging_cd VARCHAR(1),
    invitation_area VARCHAR(20),
    trainer_cd VARCHAR(5),
    trainer_short_name VARCHAR(8),
    issue_date DATE,
    deletion_date DATE,
    deletion_type VARCHAR(1),
    is_stub BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_jockeys_name ON jockeys(jockey_name);
CREATE INDEX IF NOT EXISTS idx_jockeys_trainer_cd ON jockeys(trainer_cd);
CREATE INDEX IF NOT EXISTS idx_jockeys_birth_date ON jockeys(birth_date);
CREATE INDEX IF NOT EXISTS idx_jockeys_stub ON jockeys(is_stub) WHERE is_stub = TRUE;

-- 1.4 trainers（調教師情報）JV_CH_CHOKYOSI
CREATE TABLE IF NOT EXISTS trainers (
    trainer_cd VARCHAR(5) PRIMARY KEY,
    trainer_name VARCHAR(34) NOT NULL,
    trainer_name_kana VARCHAR(30),
    trainer_name_eng VARCHAR(80),
    trainer_short_name VARCHAR(8),
    birth_date DATE,
    region_cd VARCHAR(1),
    belonging_cd VARCHAR(1),
    issue_date DATE,
    deletion_date DATE,
    deletion_type VARCHAR(1),
    is_stub BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_trainers_name ON trainers(trainer_name);
CREATE INDEX IF NOT EXISTS idx_trainers_region_cd ON trainers(region_cd);
CREATE INDEX IF NOT EXISTS idx_trainers_stub ON trainers(is_stub) WHERE is_stub = TRUE;

-- 1.5 horses（馬情報）JV_HN_HANSYOKU / UM
CREATE TABLE IF NOT EXISTS horses (
    horse_cd VARCHAR(10) PRIMARY KEY,
    horse_name VARCHAR(100) NOT NULL,
    horse_name_kana VARCHAR(80),
    horse_name_eng VARCHAR(160),
    birth_date DATE,
    horse_sex_cd VARCHAR(1),
    breed_cd VARCHAR(1),
    coat_color_cd VARCHAR(2),
    belonging_cd VARCHAR(1),
    status VARCHAR(10),
    sale_price BIGINT,
    sale_name VARCHAR(200),
    sale_cd VARCHAR(10),
    sale_date DATE,
    breeding_num VARCHAR(10),
    broodmare_type VARCHAR(1),
    import_year VARCHAR(4),
    birthplace_name VARCHAR(20),
    breeder_cd VARCHAR(5),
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
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_horses_status CHECK (status IS NULL OR status IN ('active', 'retired', 'deceased', 'deleted'))
);
CREATE INDEX IF NOT EXISTS idx_horses_name ON horses(horse_name);
CREATE INDEX IF NOT EXISTS idx_horses_birth_date ON horses(birth_date);
CREATE INDEX IF NOT EXISTS idx_horses_sire_cd ON horses(sire_cd);
CREATE INDEX IF NOT EXISTS idx_horses_dam_cd ON horses(dam_cd);
CREATE INDEX IF NOT EXISTS idx_horses_dam_sire_cd ON horses(dam_sire_cd);
CREATE INDEX IF NOT EXISTS idx_horses_breeder_cd ON horses(breeder_cd);
CREATE INDEX IF NOT EXISTS idx_horses_breeding_num ON horses(breeding_num);
CREATE INDEX IF NOT EXISTS idx_horses_stub ON horses(is_stub) WHERE is_stub = TRUE;

-- =============================================================================
-- 2. races（レース情報）JV_RA_RACE
-- =============================================================================
CREATE TABLE IF NOT EXISTS races (
    race_id VARCHAR(12) PRIMARY KEY,
    date DATE NOT NULL,
    year VARCHAR(4) GENERATED ALWAYS AS (LPAD((EXTRACT(YEAR FROM date)::INTEGER)::TEXT, 4, '0')) STORED,
    month_day VARCHAR(4) GENERATED ALWAYS AS (LPAD((EXTRACT(MONTH FROM date)::INTEGER)::TEXT, 2, '0') || LPAD((EXTRACT(DAY FROM date)::INTEGER)::TEXT, 2, '0')) STORED,
    course_cd VARCHAR(2) NOT NULL,
    kai VARCHAR(2) NOT NULL,
    nichi VARCHAR(2) NOT NULL,
    race_number INTEGER NOT NULL,
    weekday_cd VARCHAR(1),
    qualification_cd VARCHAR(3),
    weight_class_cd VARCHAR(1),
    graded_race_info JSONB,
    race_name VARCHAR(200),
    race_name_sub VARCHAR(200),
    race_name_short_10 VARCHAR(20),
    race_name_short_6 VARCHAR(12),
    grade_cd VARCHAR(1),
    race_class_cd VARCHAR(2),
    distance SMALLINT,
    track_cd VARCHAR(2),
    course_type_cd VARCHAR(2),
    condition_name VARCHAR(60),
    distance_before INTEGER,
    track_cd_before VARCHAR(2),
    course_type_cd_before VARCHAR(2),
    start_time VARCHAR(4),
    start_time_value TIME GENERATED ALWAYS AS (
        CASE WHEN start_time IS NOT NULL AND LENGTH(start_time) >= 4 THEN
            MAKE_TIME(
                (SUBSTRING(start_time FROM 1 FOR 2))::INTEGER,
                (SUBSTRING(start_time FROM 3 FOR 2))::INTEGER,
                0
            )
        ELSE NULL END
    ) STORED,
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
    post_first_3f_time VARCHAR(3),
    post_last_3f_time VARCHAR(3),
    post_prize_money JSONB,
    post_corner_info JSONB,
    post_record_type VARCHAR(1),
    post_record_time VARCHAR(4),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uk_races_unique UNIQUE (year, month_day, course_cd, kai, nichi, race_number),
    CONSTRAINT chk_race_number CHECK (race_number >= 1 AND race_number <= 12),
    CONSTRAINT chk_grade_cd CHECK (grade_cd IS NULL OR grade_cd IN ('A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'L', ' '))
);
CREATE INDEX IF NOT EXISTS idx_races_date ON races(date);
CREATE INDEX IF NOT EXISTS idx_races_date_course ON races(date, course_cd);
CREATE INDEX IF NOT EXISTS idx_races_grade ON races(grade_cd);
CREATE INDEX IF NOT EXISTS idx_races_grade_date ON races(grade_cd, date DESC);
CREATE INDEX IF NOT EXISTS idx_races_graded_race_info ON races USING GIN (graded_race_info);

-- =============================================================================
-- 3. race_entries（出走馬情報）JV_SE_RACE_UMA（年単位パーティション）
-- =============================================================================
CREATE TABLE IF NOT EXISTS race_entries (
    id BIGSERIAL,
    race_id VARCHAR(12) NOT NULL,
    horse_cd VARCHAR(10) NOT NULL,
    race_date DATE NOT NULL,
    interval_days INTEGER,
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
    horse_sign_cd VARCHAR(2),
    belonging_cd VARCHAR(1),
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
    weight_class_cd VARCHAR(1),
    body_weight INTEGER,
    weight_diff_sign VARCHAR(1),
    weight_diff INTEGER,
    is_cancelled BOOLEAN DEFAULT FALSE,
    exception_cd VARCHAR(1) DEFAULT '0',
    dm_type VARCHAR(1),
    dm_time VARCHAR(5),
    tm_score VARCHAR(5),
    dm_rank INTEGER,
    dm_error_plus VARCHAR(4),
    dm_error_minus VARCHAR(4),
    running_style_type VARCHAR(1),
    odds DECIMAL(10, 2),                 -- 単勝オッズ（倍率）。JV-Data は10倍の値を ETL で ÷10
    popularity INTEGER,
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
    post_pace_position_4c_ratio DECIMAL(4, 3),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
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
    CONSTRAINT chk_distance CHECK (distance IS NULL OR (distance >= 800 AND distance <= 3600))
) PARTITION BY RANGE (race_date);

-- パーティション（年単位、idempotent）
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_tables WHERE schemaname = 'public' AND tablename = 'race_entries_2023') THEN
        CREATE TABLE race_entries_2023 PARTITION OF race_entries FOR VALUES FROM ('2023-01-01') TO ('2024-01-01');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_tables WHERE schemaname = 'public' AND tablename = 'race_entries_2024') THEN
        CREATE TABLE race_entries_2024 PARTITION OF race_entries FOR VALUES FROM ('2024-01-01') TO ('2025-01-01');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_tables WHERE schemaname = 'public' AND tablename = 'race_entries_2025') THEN
        CREATE TABLE race_entries_2025 PARTITION OF race_entries FOR VALUES FROM ('2025-01-01') TO ('2026-01-01');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_tables WHERE schemaname = 'public' AND tablename = 'race_entries_2026') THEN
        CREATE TABLE race_entries_2026 PARTITION OF race_entries FOR VALUES FROM ('2026-01-01') TO ('2027-01-01');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_tables WHERE schemaname = 'public' AND tablename = 'race_entries_default') THEN
        CREATE TABLE race_entries_default PARTITION OF race_entries DEFAULT;
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_race_entries_race_id ON race_entries(race_id);
CREATE INDEX IF NOT EXISTS idx_race_entries_horse_cd ON race_entries(horse_cd);
CREATE INDEX IF NOT EXISTS idx_race_entries_jockey_cd ON race_entries(jockey_cd);
CREATE INDEX IF NOT EXISTS idx_race_entries_trainer_cd ON race_entries(trainer_cd);
CREATE INDEX IF NOT EXISTS idx_race_entries_horse_date ON race_entries(horse_cd, race_date DESC);
CREATE INDEX IF NOT EXISTS idx_race_entries_jockey_date ON race_entries(jockey_cd, race_date DESC);
CREATE INDEX IF NOT EXISTS idx_race_entries_trainer_date ON race_entries(trainer_cd, race_date DESC);
CREATE INDEX IF NOT EXISTS idx_race_entries_history_course ON race_entries(horse_cd, course_cd, track_cd, distance, race_date DESC);
CREATE INDEX IF NOT EXISTS idx_race_entries_owner_date ON race_entries(owner_cd, race_date DESC);
CREATE INDEX IF NOT EXISTS idx_race_entries_winner_info ON race_entries USING GIN (post_winner_info);
-- 仮登録（馬番未定）の一意性: 同一レース・同一馬は1行のみ
CREATE UNIQUE INDEX IF NOT EXISTS idx_race_entries_tentative ON race_entries (race_id, horse_cd, race_date) WHERE horse_number IS NULL;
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
END $$;

-- =============================================================================
-- Phase 2: courses, odds, payouts, ticket_counts, training_records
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
    straight_distance INTEGER,
    slope_max DECIMAL(3, 1),
    rotation_direction VARCHAR(10),
    full_gate INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (course_cd, track_cd, distance)
);
CREATE INDEX IF NOT EXISTS idx_courses_attributes ON courses(straight_distance);

-- 3.2 odds（オッズ情報）JV_OD_ODDS / O1〜O6
CREATE TABLE IF NOT EXISTS odds (
    id SERIAL PRIMARY KEY,
    race_id VARCHAR(12) NOT NULL REFERENCES races(race_id),
    odds_type VARCHAR(20) NOT NULL,
    horse_number_1 INTEGER,
    horse_number_2 INTEGER,
    horse_number_3 INTEGER,
    horse_numbers JSONB,
    odds_value DECIMAL(12, 2),
    odds_low DECIMAL(12, 2),
    odds_high DECIMAL(12, 2),
    popularity INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(race_id, odds_type, horse_numbers)
);
CREATE INDEX IF NOT EXISTS idx_odds_race_id ON odds(race_id);
CREATE INDEX IF NOT EXISTS idx_odds_type ON odds(odds_type);
CREATE INDEX IF NOT EXISTS idx_odds_race_type ON odds(race_id, odds_type);
CREATE INDEX IF NOT EXISTS idx_odds_horse_number_1 ON odds(horse_number_1);

-- 3.3 odds_tansyo_timeseries（単勝オッズ時系列）
CREATE TABLE IF NOT EXISTS odds_tansyo_timeseries (
    id SERIAL,
    race_id VARCHAR(12) NOT NULL,
    horse_numbers JSONB NOT NULL,
    odds_value DECIMAL(12, 2) NOT NULL,
    popularity INTEGER,
    announcement_time VARCHAR(8),
    announcement_timestamp TIMESTAMP NOT NULL,
    race_date DATE NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id, race_date),
    UNIQUE(race_id, horse_numbers, announcement_timestamp, race_date)
) PARTITION BY RANGE (race_date);
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_tables WHERE schemaname = 'public' AND tablename = 'odds_tansyo_timeseries_2023') THEN
        CREATE TABLE odds_tansyo_timeseries_2023 PARTITION OF odds_tansyo_timeseries FOR VALUES FROM ('2023-01-01') TO ('2024-01-01');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_tables WHERE schemaname = 'public' AND tablename = 'odds_tansyo_timeseries_2024') THEN
        CREATE TABLE odds_tansyo_timeseries_2024 PARTITION OF odds_tansyo_timeseries FOR VALUES FROM ('2024-01-01') TO ('2025-01-01');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_tables WHERE schemaname = 'public' AND tablename = 'odds_tansyo_timeseries_2025') THEN
        CREATE TABLE odds_tansyo_timeseries_2025 PARTITION OF odds_tansyo_timeseries FOR VALUES FROM ('2025-01-01') TO ('2026-01-01');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_tables WHERE schemaname = 'public' AND tablename = 'odds_tansyo_timeseries_2026') THEN
        CREATE TABLE odds_tansyo_timeseries_2026 PARTITION OF odds_tansyo_timeseries FOR VALUES FROM ('2026-01-01') TO ('2027-01-01');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_tables WHERE schemaname = 'public' AND tablename = 'odds_tansyo_timeseries_default') THEN
        CREATE TABLE odds_tansyo_timeseries_default PARTITION OF odds_tansyo_timeseries DEFAULT;
    END IF;
END $$;
CREATE INDEX IF NOT EXISTS idx_odds_tansyo_race_id ON odds_tansyo_timeseries(race_id);
CREATE INDEX IF NOT EXISTS idx_odds_tansyo_race_date ON odds_tansyo_timeseries(race_date);
CREATE INDEX IF NOT EXISTS idx_odds_tansyo_race_timestamp ON odds_tansyo_timeseries(race_id, announcement_timestamp DESC);

-- 3.4 payouts（払戻金情報）JV_HR_PAY（払戻金は億円級になるため BIGINT）
CREATE TABLE IF NOT EXISTS payouts (
    id SERIAL PRIMARY KEY,
    race_id VARCHAR(12) NOT NULL REFERENCES races(race_id),
    payout_type VARCHAR(20) NOT NULL,
    horse_numbers JSONB NOT NULL,
    payout_amount BIGINT,
    popularity INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(race_id, payout_type, horse_numbers)
);
CREATE INDEX IF NOT EXISTS idx_payouts_race_id ON payouts(race_id);
CREATE INDEX IF NOT EXISTS idx_payouts_type ON payouts(payout_type);
CREATE INDEX IF NOT EXISTS idx_payouts_race_type ON payouts(race_id, payout_type);
-- 既存の payouts が INTEGER で作られている場合は BIGINT に変更（Phase 2 以降）
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema = 'public' AND table_name = 'payouts') THEN
        IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'payouts' AND column_name = 'payout_amount' AND data_type = 'integer') THEN
            ALTER TABLE payouts ALTER COLUMN payout_amount TYPE BIGINT;
        END IF;
    END IF;
END $$;

-- 3.5 ticket_counts（票数情報）JV_H1_HYOSU
CREATE TABLE IF NOT EXISTS ticket_counts (
    id SERIAL PRIMARY KEY,
    race_id VARCHAR(12) NOT NULL REFERENCES races(race_id),
    ticket_type VARCHAR(10) NOT NULL,
    horse_numbers JSONB NOT NULL,
    ticket_count BIGINT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(race_id, ticket_type, horse_numbers)
);
CREATE INDEX IF NOT EXISTS idx_ticket_counts_race_type ON ticket_counts(race_id, ticket_type);

-- 3.6 training_records（調教記録）JV_HC_HANRO / JV_WC_WOOD
CREATE TABLE IF NOT EXISTS training_records (
    id SERIAL PRIMARY KEY,
    horse_cd VARCHAR(10) NOT NULL REFERENCES horses(horse_cd),
    training_date DATE NOT NULL,
    training_time VARCHAR(4),
    training_timestamp TIMESTAMP,
    training_center_type VARCHAR(1),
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
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(horse_cd, training_date, training_time, course_type)
);
CREATE INDEX IF NOT EXISTS idx_training_records_horse_cd ON training_records(horse_cd);
CREATE INDEX IF NOT EXISTS idx_training_records_race_id ON training_records(race_id);
CREATE INDEX IF NOT EXISTS idx_training_records_horse_date ON training_records(horse_cd, training_date DESC);
CREATE INDEX IF NOT EXISTS idx_training_records_horse_timestamp ON training_records(horse_cd, training_timestamp DESC);

-- =============================================================================
-- 4. トリガー
-- =============================================================================

-- updated_at 自動更新
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- race_entries.race_date 同期（races.date 更新時）
CREATE OR REPLACE FUNCTION sync_race_date()
RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND OLD.date IS DISTINCT FROM NEW.date THEN
        UPDATE race_entries SET race_date = NEW.date
        WHERE race_id = NEW.race_id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_sync_race_date ON races;
CREATE TRIGGER trg_sync_race_date
    AFTER UPDATE OF date ON races
    FOR EACH ROW EXECUTE FUNCTION sync_race_date();
