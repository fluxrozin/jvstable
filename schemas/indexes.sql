-- jvstable 検索用インデックス（ロード完了後に実行）
-- 大量ロード時は init-db（テーブルのみ）→ load-data → 本ファイルの順で実行すると高速。
-- 設計書: docs/database/indexes.md, 05-considerations.md C04a

-- 1. マスタ
CREATE INDEX IF NOT EXISTS idx_breeders_name ON breeders(breeder_name);
CREATE INDEX IF NOT EXISTS idx_breeders_name_kana ON breeders(breeder_name_kana);
CREATE INDEX IF NOT EXISTS idx_breeders_stub ON breeders(is_stub) WHERE is_stub = TRUE;

CREATE INDEX IF NOT EXISTS idx_owners_name ON owners(owner_name);
CREATE INDEX IF NOT EXISTS idx_owners_stub ON owners(is_stub) WHERE is_stub = TRUE;

CREATE INDEX IF NOT EXISTS idx_jockeys_name ON jockeys(jockey_name);
CREATE INDEX IF NOT EXISTS idx_jockeys_trainer_cd ON jockeys(trainer_cd);
CREATE INDEX IF NOT EXISTS idx_jockeys_birth_date ON jockeys(birth_date);
CREATE INDEX IF NOT EXISTS idx_jockeys_stub ON jockeys(is_stub) WHERE is_stub = TRUE;

CREATE INDEX IF NOT EXISTS idx_trainers_name ON trainers(trainer_name);
CREATE INDEX IF NOT EXISTS idx_trainers_region_cd ON trainers(region_cd);
CREATE INDEX IF NOT EXISTS idx_trainers_stub ON trainers(is_stub) WHERE is_stub = TRUE;

CREATE INDEX IF NOT EXISTS idx_horses_name ON horses(horse_name);
CREATE INDEX IF NOT EXISTS idx_horses_birth_date ON horses(birth_date);
CREATE INDEX IF NOT EXISTS idx_horses_sire_cd ON horses(sire_cd);
CREATE INDEX IF NOT EXISTS idx_horses_dam_cd ON horses(dam_cd);
CREATE INDEX IF NOT EXISTS idx_horses_dam_sire_cd ON horses(dam_sire_cd);
CREATE INDEX IF NOT EXISTS idx_horses_breeder_cd ON horses(breeder_cd);
CREATE INDEX IF NOT EXISTS idx_horses_breeding_num ON horses(breeding_num);
CREATE INDEX IF NOT EXISTS idx_horses_stub ON horses(is_stub) WHERE is_stub = TRUE;

-- 2. races
CREATE INDEX IF NOT EXISTS idx_races_date ON races(date);
CREATE INDEX IF NOT EXISTS idx_races_date_course ON races(date, course_cd);
CREATE INDEX IF NOT EXISTS idx_races_grade ON races(grade_cd);
CREATE INDEX IF NOT EXISTS idx_races_grade_date ON races(grade_cd, date DESC);
CREATE INDEX IF NOT EXISTS idx_races_graded_race_info ON races USING GIN (graded_race_info);

-- 3. race_entries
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
CREATE UNIQUE INDEX IF NOT EXISTS idx_race_entries_tentative ON race_entries (race_id, horse_cd, race_date) WHERE horse_number IS NULL;

-- 3.1 courses
CREATE INDEX IF NOT EXISTS idx_courses_attributes ON courses(straight_distance);

-- 3.2 odds
CREATE INDEX IF NOT EXISTS idx_odds_race_id ON odds(race_id);
CREATE INDEX IF NOT EXISTS idx_odds_type ON odds(odds_type);
CREATE INDEX IF NOT EXISTS idx_odds_race_type ON odds(race_id, odds_type);
CREATE INDEX IF NOT EXISTS idx_odds_horse_number_1 ON odds(horse_number_1);

-- 3.3 odds_tansyo_series
CREATE INDEX IF NOT EXISTS idx_odds_tansyo_race_id ON odds_tansyo_series(race_id);
CREATE INDEX IF NOT EXISTS idx_odds_tansyo_race_date ON odds_tansyo_series(race_date);
CREATE INDEX IF NOT EXISTS idx_odds_tansyo_race_timestamp ON odds_tansyo_series(race_id, announcement_timestamp DESC);

-- 3.4 payouts
CREATE INDEX IF NOT EXISTS idx_payouts_race_id ON payouts(race_id);
CREATE INDEX IF NOT EXISTS idx_payouts_type ON payouts(payout_type);
CREATE INDEX IF NOT EXISTS idx_payouts_race_type ON payouts(race_id, payout_type);

-- 3.5 ticket_counts
CREATE INDEX IF NOT EXISTS idx_ticket_counts_race_type ON ticket_counts(race_id, ticket_type);

-- 3.6 training_records
CREATE INDEX IF NOT EXISTS idx_training_records_horse_cd ON training_records(horse_cd);
CREATE INDEX IF NOT EXISTS idx_training_records_race_id ON training_records(race_id);
CREATE INDEX IF NOT EXISTS idx_training_records_horse_date ON training_records(horse_cd, training_date DESC);
CREATE INDEX IF NOT EXISTS idx_training_records_horse_timestamp ON training_records(horse_cd, training_timestamp DESC);

-- 4. 追加マスタ・補助
CREATE INDEX IF NOT EXISTS idx_jockey_transfers_jockey_cd ON jockey_transfers(jockey_cd, start_date);
CREATE INDEX IF NOT EXISTS idx_jockey_transfers_trainer_cd ON jockey_transfers(trainer_cd);
CREATE INDEX IF NOT EXISTS idx_jockey_transfers_belonging_cd ON jockey_transfers(belonging_cd);
CREATE INDEX IF NOT EXISTS idx_jockey_transfers_is_free ON jockey_transfers(is_free) WHERE is_free = TRUE;

CREATE INDEX IF NOT EXISTS idx_code_masters_type ON code_masters(code_type);
CREATE INDEX IF NOT EXISTS idx_code_masters_order ON code_masters(code_type, display_order);

CREATE INDEX IF NOT EXISTS idx_pedigree_closure_ancestor ON pedigree_closure(ancestor_cd, generation);
CREATE INDEX IF NOT EXISTS idx_pedigree_closure_descendant ON pedigree_closure(descendant_cd, generation);

CREATE INDEX IF NOT EXISTS idx_race_entries_extra_race_id ON race_entries_extra(race_id);

CREATE INDEX IF NOT EXISTS idx_race_events_search ON race_events(race_id, event_type, happened_at);

CREATE INDEX IF NOT EXISTS idx_race_entry_snapshots_key ON race_entry_snapshots(race_id, horse_number, snapshot_timing);

CREATE INDEX IF NOT EXISTS idx_ticket_counts_series_search ON ticket_counts_series(race_id, ticket_type, announcement_time);
CREATE INDEX IF NOT EXISTS idx_ticket_counts_series_horse ON ticket_counts_series USING GIN (horse_numbers);

CREATE INDEX IF NOT EXISTS idx_ticket_sales_series_search ON ticket_sales_series(race_id, announcement_time);

CREATE INDEX IF NOT EXISTS idx_error_logs_occurred_at ON error_logs(occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_error_logs_unresolved ON error_logs(occurred_at) WHERE resolved_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_error_logs_process ON error_logs(process_name);

CREATE INDEX IF NOT EXISTS idx_audit_logs_table_record ON audit_logs(table_name, record_id);
CREATE INDEX IF NOT EXISTS idx_audit_logs_changed_at ON audit_logs(changed_at DESC);
