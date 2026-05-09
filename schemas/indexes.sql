-- jvstable 検索用インデックス（ロード完了後に実行）
-- 大量ロード時は init-db（テーブルのみ）→ load-data → 本ファイルの順で実行すると高速。
-- 設計書: docs/database/indexes.md, 05-considerations.md C04a

-- 1. マスタ
CREATE INDEX IF NOT EXISTS idx_breeders_name ON breeders(breeder_name);
CREATE INDEX IF NOT EXISTS idx_breeders_name_phonetic ON breeders(breeder_name_phonetic);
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
CREATE INDEX IF NOT EXISTS idx_horses_sire_sire_cd ON horses(sire_sire_cd);
CREATE INDEX IF NOT EXISTS idx_horses_sire_dam_cd ON horses(sire_dam_cd);
CREATE INDEX IF NOT EXISTS idx_horses_dam_dam_cd ON horses(dam_dam_cd);
-- 3代目血統コード（血統名称更新トリガー update_descendant_pedigree 用）
CREATE INDEX IF NOT EXISTS idx_horses_sire_sire_sire_cd ON horses(sire_sire_sire_cd);
CREATE INDEX IF NOT EXISTS idx_horses_sire_sire_dam_cd ON horses(sire_sire_dam_cd);
CREATE INDEX IF NOT EXISTS idx_horses_sire_dam_sire_cd ON horses(sire_dam_sire_cd);
CREATE INDEX IF NOT EXISTS idx_horses_sire_dam_dam_cd ON horses(sire_dam_dam_cd);
CREATE INDEX IF NOT EXISTS idx_horses_dam_sire_sire_cd ON horses(dam_sire_sire_cd);
CREATE INDEX IF NOT EXISTS idx_horses_dam_sire_dam_cd ON horses(dam_sire_dam_cd);
CREATE INDEX IF NOT EXISTS idx_horses_dam_dam_sire_cd ON horses(dam_dam_sire_cd);
CREATE INDEX IF NOT EXISTS idx_horses_dam_dam_dam_cd ON horses(dam_dam_dam_cd);
CREATE INDEX IF NOT EXISTS idx_horses_breeder_cd ON horses(breeder_cd);
CREATE INDEX IF NOT EXISTS idx_horses_trainer_cd ON horses(trainer_cd);
CREATE INDEX IF NOT EXISTS idx_horses_owner_cd ON horses(owner_cd);
CREATE INDEX IF NOT EXISTS idx_horses_breeding_num ON horses(breeding_num);
CREATE INDEX IF NOT EXISTS idx_horses_stub ON horses(is_stub) WHERE is_stub = TRUE;
-- pedigree_closure 再構築時の再帰 JOIN 用（正規化 horse_cd で検索）
CREATE INDEX IF NOT EXISTS idx_horses_horse_cd_norm ON horses ((LPAD(TRIM(LEADING '0' FROM COALESCE(horse_cd, '')), 10, '0')));

-- 2. races
CREATE INDEX IF NOT EXISTS idx_races_date ON races(race_date);
CREATE INDEX IF NOT EXISTS idx_races_date_course ON races(race_date, course_cd);
CREATE INDEX IF NOT EXISTS idx_races_grade ON races(grade_cd);
CREATE INDEX IF NOT EXISTS idx_races_grade_date ON races(grade_cd, race_date DESC);
CREATE INDEX IF NOT EXISTS idx_races_grade_course_date ON races(grade_cd, course_cd, race_date DESC);
CREATE INDEX IF NOT EXISTS idx_races_graded_race_info ON races USING GIN (graded_race_info);

-- 3. race_entries
CREATE INDEX IF NOT EXISTS idx_race_entries_race_id ON race_entries(race_id);
CREATE INDEX IF NOT EXISTS idx_race_entries_horse_cd ON race_entries(horse_cd);
CREATE INDEX IF NOT EXISTS idx_race_entries_jockey_cd ON race_entries(jockey_cd);
CREATE INDEX IF NOT EXISTS idx_race_entries_trainer_cd ON race_entries(trainer_cd);
CREATE INDEX IF NOT EXISTS idx_race_entries_horse_date ON race_entries(horse_cd, race_date DESC);
-- refresh_training_record_race_ids 用（調教日以降の最初の出走を昇順で検索）
CREATE INDEX IF NOT EXISTS idx_race_entries_horse_date_asc ON race_entries(horse_cd, race_date ASC);
CREATE INDEX IF NOT EXISTS idx_race_entries_jockey_date ON race_entries(jockey_cd, race_date DESC);
CREATE INDEX IF NOT EXISTS idx_race_entries_trainer_date ON race_entries(trainer_cd, race_date DESC);
CREATE INDEX IF NOT EXISTS idx_race_entries_history_course ON race_entries(horse_cd, course_cd, track_cd, distance, race_date DESC);
CREATE INDEX IF NOT EXISTS idx_race_entries_history_condition ON race_entries(horse_cd, track_condition_cd, race_date DESC);
CREATE INDEX IF NOT EXISTS idx_race_entries_owner_date ON race_entries(owner_cd, race_date DESC);
CREATE INDEX IF NOT EXISTS idx_race_entries_race_horse_number ON race_entries(race_id, horse_number);
CREATE INDEX IF NOT EXISTS idx_race_entries_race_popularity ON race_entries(race_id, popularity);
CREATE INDEX IF NOT EXISTS idx_race_entries_race_position ON race_entries(race_id, post_final_position);
CREATE INDEX IF NOT EXISTS idx_race_entries_date_horse ON race_entries(race_date, horse_cd);
CREATE INDEX IF NOT EXISTS idx_race_entries_horse_position ON race_entries(horse_cd, post_final_position);
CREATE INDEX IF NOT EXISTS idx_race_entries_winner_info ON race_entries USING GIN (post_winner_info);
-- race_entry_stats との JOIN 用（race_id, horse_cd, race_date の等値結合）
-- v_entry_course_stats / v_condition_match_stats / v_race_field_summary / mv_backtest_feature_vector で使用
CREATE INDEX IF NOT EXISTS idx_race_entries_race_horse_cd ON race_entries(race_id, horse_cd, race_date);
-- 暫定登録（horse_number IS NULL）の一意制約。horse_cd='0000000000'（スタブ）は重複許容のため除外
CREATE UNIQUE INDEX IF NOT EXISTS idx_race_entries_tentative ON race_entries (race_id, horse_cd, race_date)
    WHERE horse_number IS NULL AND horse_cd <> '0000000000';

-- 3.1 courses
CREATE INDEX IF NOT EXISTS idx_courses_attributes ON courses(straight_distance);

-- 3.1a course_records（主キーでコース・種別検索は充足。トレーサビリティ用に set_race_id を索引）
CREATE INDEX IF NOT EXISTS idx_course_records_set_race_id ON course_records(set_race_id) WHERE set_race_id IS NOT NULL;

-- 3.2 odds
CREATE INDEX IF NOT EXISTS idx_odds_race_id ON odds(race_id);
CREATE INDEX IF NOT EXISTS idx_odds_race_date ON odds(race_date);
CREATE INDEX IF NOT EXISTS idx_odds_type ON odds(odds_type);
CREATE INDEX IF NOT EXISTS idx_odds_race_type ON odds(race_id, odds_type);
CREATE INDEX IF NOT EXISTS idx_odds_horse_number_1 ON odds(horse_number_1);
CREATE INDEX IF NOT EXISTS idx_odds_horse_number_2 ON odds(horse_number_2);
CREATE INDEX IF NOT EXISTS idx_odds_horse_number_3 ON odds(horse_number_3);
CREATE INDEX IF NOT EXISTS idx_odds_horse_numbers ON odds USING GIN (horse_numbers);

-- 3.3 odds_win_history
CREATE INDEX IF NOT EXISTS idx_odds_win_race_id ON odds_win_history(race_id);
CREATE INDEX IF NOT EXISTS idx_odds_win_race_date ON odds_win_history(race_date);
CREATE INDEX IF NOT EXISTS idx_odds_win_race_timestamp ON odds_win_history(race_id, announcement_timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_odds_win_race_horse_timestamp ON odds_win_history(race_id, horse_number, announcement_timestamp DESC);

-- 3.4 payouts
CREATE INDEX IF NOT EXISTS idx_payouts_race_id ON payouts(race_id);
CREATE INDEX IF NOT EXISTS idx_payouts_type ON payouts(payout_type);
CREATE INDEX IF NOT EXISTS idx_payouts_race_type ON payouts(race_id, payout_type);
CREATE INDEX IF NOT EXISTS idx_payouts_horse_numbers ON payouts USING GIN (horse_numbers);

-- 3.5 training_records
CREATE INDEX IF NOT EXISTS idx_training_records_horse_cd ON training_records(horse_cd);
CREATE INDEX IF NOT EXISTS idx_training_records_race_id ON training_records(race_id);
CREATE INDEX IF NOT EXISTS idx_training_records_horse_date ON training_records(horse_cd, training_date DESC);
CREATE INDEX IF NOT EXISTS idx_training_records_horse_timestamp ON training_records(horse_cd, training_timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_training_records_lap_times ON training_records USING GIN (lap_times);
-- refresh_training_record_race_ids 用（race_id 未設定の行だけを高速に特定）
CREATE INDEX IF NOT EXISTS idx_training_records_race_id_null ON training_records(horse_cd, training_date) WHERE race_id IS NULL;

-- 3.6 race_entry_stats
-- UK (race_id, horse_cd, race_date) が等値 JOIN を充足するため、
-- 先頭列以外での単独検索用にインデックスを追加する
CREATE INDEX IF NOT EXISTS idx_race_entry_stats_horse_cd ON race_entry_stats(horse_cd);
CREATE INDEX IF NOT EXISTS idx_race_entry_stats_horse_date ON race_entry_stats(horse_cd, race_date DESC);

-- 3.7 race_entries_extra
CREATE INDEX IF NOT EXISTS idx_race_entries_extra_race_id ON race_entries_extra(race_id);

-- 4. 追加マスタ・補助
CREATE INDEX IF NOT EXISTS idx_breeding_horses_horse_cd ON breeding_horses(horse_cd) WHERE horse_cd IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_breeding_horses_sire_reg ON breeding_horses(sire_breeding_reg_no) WHERE sire_breeding_reg_no IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_breeding_horses_dam_reg ON breeding_horses(dam_breeding_reg_no) WHERE dam_breeding_reg_no IS NOT NULL;
-- pedigree_closure 4・5代拡張時の JOIN 用（正規化 horse_cd で検索）
CREATE INDEX IF NOT EXISTS idx_breeding_horses_horse_cd_norm ON breeding_horses ((LPAD(TRIM(LEADING '0' FROM COALESCE(horse_cd, '')), 10, '0')));

CREATE INDEX IF NOT EXISTS idx_code_masters_type ON code_masters(code_type);
CREATE INDEX IF NOT EXISTS idx_code_masters_order ON code_masters(code_type, display_order);

CREATE INDEX IF NOT EXISTS idx_pedigree_closure_ancestor ON pedigree_closure(ancestor_cd, generation);
CREATE INDEX IF NOT EXISTS idx_pedigree_closure_descendant ON pedigree_closure(descendant_cd, generation);

CREATE INDEX IF NOT EXISTS idx_race_events_search ON race_events(race_id, event_type, happened_at);

CREATE INDEX IF NOT EXISTS idx_race_entry_snapshots_key ON race_entry_snapshots(race_id, horse_number, snapshot_timing);

CREATE INDEX IF NOT EXISTS idx_error_logs_occurred_at ON error_logs(occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_error_logs_unresolved ON error_logs(occurred_at) WHERE resolved_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_error_logs_process ON error_logs(process_name);

CREATE INDEX IF NOT EXISTS idx_audit_logs_table_record ON audit_logs(table_name, record_id);
CREATE INDEX IF NOT EXISTS idx_audit_logs_changed_at ON audit_logs(changed_at DESC);

-- 4.x データマイニング予想（13-tables-auxiliary.md）
CREATE INDEX IF NOT EXISTS idx_dm_mining_predictions_race ON dm_mining_predictions(race_id);
CREATE INDEX IF NOT EXISTS idx_dm_mining_predictions_made ON dm_mining_predictions(made_date DESC, made_hm);
CREATE INDEX IF NOT EXISTS idx_tm_mining_predictions_race ON tm_mining_predictions(race_id);
CREATE INDEX IF NOT EXISTS idx_tm_mining_predictions_made ON tm_mining_predictions(made_date DESC, made_hm);

-- 4.13 race_comments_features（コメント構造化特徴量）
CREATE INDEX IF NOT EXISTS idx_race_comments_features_result ON race_comments_features USING GIN (analysis_result);
CREATE INDEX IF NOT EXISTS idx_race_comments_features_model ON race_comments_features (llm_model, prompt_version, race_date DESC);
CREATE INDEX IF NOT EXISTS idx_race_comments_features_lookup ON race_comments_features (race_id, horse_number, race_date, target_column);

-- 4.14 race_comments_embeddings（コメントベクトル埋め込み）
CREATE INDEX IF NOT EXISTS idx_race_comments_embeddings_hnsw ON race_comments_embeddings USING hnsw (vector_data vector_cosine_ops) WITH (m = 16, ef_construction = 64);
CREATE INDEX IF NOT EXISTS idx_race_comments_embeddings_race ON race_comments_embeddings (race_id, target_column);
CREATE INDEX IF NOT EXISTS idx_race_comments_embeddings_date ON race_comments_embeddings (race_date DESC);
