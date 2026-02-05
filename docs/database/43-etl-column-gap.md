# ETL カラム取得ギャップ分析

データベース設計書（`10-tables-master.md`, `11-tables-races.md`, `12-tables-odds.md`, `13-tables-auxiliary.md`）および `schemas/init.sql` で定義されているテーブルのうち、**現行の data_loader / jv_data_parser で JV-Data から取得・投入する対象**について、スキーマの全カラムのうち**取得・投入されていないカラム**を一覧する。  
「取得できるような実装になっているか」の確認用である。カラムの型は `schemas/init.sql` に準拠する。

**対象範囲**: 本ドキュメントは JV-Data の data_loader / jv_data_parser で投入するテーブルに限定する。以下は ETL 対象外のため本表では省略する。  

- **code_masters**: シード（`schemas/seeds/code_masters.sql`）で投入  
- **pedigree_closure**: プロシージャ `refresh_pedigree_closure()` で再構築  
- **jockey_transfers**, **race_entries_extra**, **race_events**, **race_entry_snapshots**, **ticket_sales_history**, **error_logs**, **audit_logs**: 現行 ETL では投入しない（設計上の将来拡張・手動投入用）

---

## 凡例

| 記号 | 意味 |
|------|------|
| ✅ | ローダーで投入している（パーサで取得し DB に書いている） |
| ⚠️ 未投入 | スキーマに存在するがローダーで設定していない（常に null または DEFAULT のみ） |
| 📐 派生 | 設計書で ETL 計算・派生計算と定義。**データロード時**（日次または手動）に Python の data_loader で一括更新する。実装済みなら投入される（例: interval_days, post_speed_figure）。未実装の場合は備考に「未実装」と記載する |
| 📐 GENERATED | スキーマで GENERATED ALWAYS AS により DB が計算。ETL は投入しないが、結果としてカラムには値が入る |
| 📄 設計のみ | 設計書・外部ソースで補完と定義（例: courses の straight_distance） |

### カラムの種類（型）の扱い

- **スキーマ上の型**: VARCHAR(n), INTEGER, SMALLINT, DECIMAL, DATE, TIMESTAMP WITH TIME ZONE, BOOLEAN, JSONB, NUMERIC[] 等は `init.sql` の定義に従う。
- **事後情報**: `post_` プレフィックス付きカラムはレース確定後の値。SE 事後部分や RA 事後部分から投入する。
- **GENERATED**: `year`, `month_day` はストアド生成列のため ETL では指定しない。`start_time_value` は ETL で `start_time`（HHMM）から変換して投入する。
- **JSONB**: `graded_race_info`, `post_prize_money`, `post_corner_info`, `post_winner_info` 等はパーサで構造化し JSON 文字列で投入する。

---

## 1. races

| カラム | 状態 | 備考 |
|--------|------|------|
| race_id, date, course_cd, round_number, day_number, race_number | ✅ | _upsert_race で投入 |
| record_type, weekday_cd, race_name, race_name_sub, race_name_bracket, race_name_eng, race_name_sub_eng, race_name_bracket_eng, race_name_short_10, race_name_short_6, race_name_short_3, race_type | ✅ | race_info 等から投入 |
| year, month_day | 📐 GENERATED | スキーマで GENERATED ALWAYS AS（VARCHAR(4)） |
| qualification_cd, weight_class_cd, eligibility_codes (JSONB), graded_race_info (JSONB), grade_cd, grade_cd_before, race_type_cd | ✅ | RA から parse_race_record で取得し _upsert_race で投入 |
| distance (SMALLINT), track_cd, course_type_cd, eligibility_name | ✅ | 同上 |
| distance_before, track_cd_before, course_type_cd_before, start_time (VARCHAR(4)), start_time_before | ✅ | 同上 |
| entry_count, starter_count, weather_cd, track_condition_cd, track_moisture | ✅ | 同上 |
| weather_cd_before, track_condition_cd_before, track_moisture_before | ⚠️ 未投入 | WE（天候馬場状態変更）で取得可能。**方針: 現状未対応**（WE は速報時のみ・セットアップでは取得不可）。必要に応じて WE 取得フローを追加し _upsert_race で投入する拡張が可能。詳細は [TROUBLESHOOTING.md](../../TROUBLESHOOTING.md) の「races の天候・馬場」を参照 |
| post_finisher_count, post_lap_time (NUMERIC[]), post_steeplechase_mile_time, post_first_3f_time, post_first_4f_time, post_last_3f_time, post_last_4f_time | ✅ | RA 事後部分をパースし _upsert_race で投入 |
| post_prize_money (JSONB), post_prize_money_before, post_prize_money_additional, post_prize_money_additional_before | ✅ | 同上 |
| post_corner_info (JSONB) | ✅ | RA 事後部分をパースし _upsert_race で投入（parse_race_record で corner 4 要素を取得） |
| post_record_update_type, post_record_type, post_record_time | ✅ | post_record_update_type は RA から投入。post_record_type/time は race フェーズで course_records を (course_cd, track_cd, distance, record_type='2') で参照して投入（全レースでそのコースの現在のコースレコードを参照用に投入） |
| start_time_value (TIME) | ✅ | ETL で start_time（HHMM）から変換して_upsert_race で投入 |
| created_at, updated_at | ✅ | DEFAULT / ON CONFLICT で更新 |

---

## 2. race_entries

**突合**: `loaders/races.py` の `_RACE_ENTRY_BULK_COLUMNS` および `_build_race_entry_params` と突合済み。一括投入カラムはすべて投入され、track_cd / distance / track_condition_cd は `_sync_race_entries_redundant` で races から同期、interval_days / post_speed_figure / post_pace_position_4c_ratio はデータロード完了後の一括計算で投入される。

| カラム | 状態 | 備考 |
|--------|------|------|
| race_id, horse_cd, race_date, course_cd, record_type, bracket_number, horse_number | ✅ | _flush_race_and_entries / upsert_race_entries_batch で投入 |
| horse_name, horse_sex_cd, horse_age, breed_cd, coat_color_cd, horse_symbol_cd, belonging_cd | ✅ | SE から _build_race_entry_params で投入 |
| jockey_cd, jockey_name, jockey_short_name, apprentice_cd, apprentice_cd_before, jockey_cd_before, jockey_name_before | ✅ | 同上。jockey_name は jockeys から参照 |
| trainer_cd, trainer_name, trainer_short_name, owner_cd, owner_name | ✅ | 同上 |
| clothing_info, blinker, impost_weight (DECIMAL), impost_weight_before | ✅ | 同上 |
| body_weight (INTEGER), weight_diff_sign, weight_diff | ✅ | SE から取得し _RACE_ENTRY_BULK_COLUMNS で投入。DB 制約 300〜700 で正規化 |
| is_cancelled (BOOLEAN) | ✅ | exception_cd IN ('1','2','3') のとき TRUE。_build_race_entry_params で導出し投入 |
| dm_type, dm_time, dm_rank, dm_error_plus, dm_error_minus, running_style_type | ✅ | SE から取得し _RACE_ENTRY_BULK_COLUMNS で投入 |
| odds (DECIMAL), popularity, exception_cd | ✅ | SE から投入 |
| interval_days (INTEGER) | ✅ | データロード完了後に _update_interval_days で一括計算 |
| track_cd, distance, track_condition_cd | ✅ | _sync_race_entries_redundant で races から同期 |
| post_finish_order, post_final_position, post_is_dead_heat, post_dead_heat_type, post_dead_heat_count | ✅ | SE から投入 |
| post_time (VARCHAR(4)), post_margin_cd, post_margin_plus_cd, post_margin_plus_plus_cd | ✅ | 同上 |
| post_position_1c〜4c, post_last_3f_time (DECIMAL), post_last_4f_time | ✅ | 同上 |
| post_prize_money (DECIMAL), post_prize_money_additional | ✅ | 同上（JV 百円を ETL で ×100） |
| post_winner_horse_cd, post_winner_info (JSONB), post_time_diff_sec, post_record_update_type | ✅ | SE パーサで取得し _RACE_ENTRY_BULK_COLUMNS で投入 |
| post_time_sec (DECIMAL) | ✅ | post_time（9分99秒9形式・4桁）から_post_time_to_sec で導出し投入 |
| post_margin_length (DECIMAL) | ✅ | post_margin_cd（JV 2102・3桁）から _post_margin_cd_to_length で馬身に変換し投入 |
| post_speed_figure, post_pace_position_4c_ratio | ✅ | データロード完了後に _update_post_speed_figure / _update_post_pace_position_4c_ratio で一括計算（50-ml-features 定義） |
| created_at, updated_at | ✅ | DEFAULT / ON CONFLICT |

---

## 2.5 course_records（コースレコードマスタ）

| カラム | 状態 | 備考 |
|--------|------|------|
| course_cd (VARCHAR(2)), track_cd (VARCHAR(2)), distance (INTEGER), record_type (VARCHAR(1))（複合 PK） | ✅ | RC から parse_rc で取得し masters フェーズで upsert_course_records_batch で投入。JV_RC_RECORD |
| record_time (VARCHAR(4)), record_time_sec (NUMERIC(5,2)), set_race_id (VARCHAR(12)), set_date (DATE) | ✅ | 同上。record_time（分・秒・1/10秒 4桁）を Python で秒数に変換して投入 |
| created_at, updated_at | ✅ | DEFAULT / ON CONFLICT で更新 |

**ETL**: データ種別 DIFF/DIFN（phase=masters）に含まれる RC（レコードマスタ）をパースし、`course_records` にバッチ UPSERT する。races の `post_record_type` / `post_record_time` は race フェーズで `course_records` を (course_cd, track_cd, distance, record_type='2') で参照して投入する（全レースでそのコースの現在のコースレコードを参照用に投入）。

---

## 3. breeders

| カラム | 状態 | 備考 |
|--------|------|------|
| breeder_cd (VARCHAR(5) PK), breeder_name, breeder_name_co, breeder_name_phonetic, breeder_name_eng, address | ✅ | _upsert_breeder / upsert_breeders_batch で投入。JV_BR_BREEDER フル仕様対応 |
| current_season_record (JSONB), career_record (JSONB) | ✅ | 同上。SEI_RUIKEI_INFO 由来 |
| is_stub, created_at, updated_at | ✅ | DEFAULT / ON CONFLICT で更新 |

---

## 4. owners

| カラム | 状態 | 備考 |
|--------|------|------|
| owner_cd (VARCHAR(6) PK), owner_name, owner_name_co, owner_name_phonetic, owner_name_eng, racing_colors | ✅ | _upsert_owner / upsert_owners_batch で投入。JV_BN_BANUSI 馬主マスタ477バイトフル対応 |
| current_season_record (JSONB), career_record (JSONB) | ✅ | 同上 |
| is_stub, created_at, updated_at | ✅ | DEFAULT / ON CONFLICT で更新 |

---

## 5. jockeys

| カラム | 状態 | 備考 |
|--------|------|------|
| jockey_cd (VARCHAR(5) PK), jockey_name, jockey_name_phonetic, jockey_name_eng, jockey_short_name | ✅ | _upsert_jockey / upsert_jockeys_batch で投入。JV_KS_KISYU 騎手マスタ4173バイトフル対応 |
| birth_date (DATE), gender_cd, license_cd, apprentice_cd, region_cd, belonging_cd | ✅ | 同上 |
| invitation_area, trainer_cd, trainer_short_name, issue_date, deletion_date, deletion_type, record_type | ✅ | 同上 |
| license_history (JSONB), race_debut_history, recent_results, current_season_record, prior_season_record, career_record | ✅ | 同上 |
| is_stub, created_at, updated_at | ✅ | DEFAULT / ON CONFLICT |

---

## 6. trainers

| カラム | 状態 | 備考 |
|--------|------|------|
| trainer_cd (VARCHAR(5) PK), trainer_name, trainer_name_phonetic, trainer_name_eng, trainer_short_name | ✅ | _upsert_trainer / upsert_trainers_batch で投入。JV_CH_CHOKYOSI 調教師マスタ3862バイトフル対応 |
| birth_date (DATE), gender_cd, region_cd, belonging_cd, invitation_area, issue_date, deletion_date, deletion_type, record_type | ✅ | 同上 |
| recent_results (JSONB), current_season_record, prior_season_record, career_record | ✅ | 同上 |
| is_stub, created_at, updated_at | ✅ | DEFAULT / ON CONFLICT |

---

## 7. horses

| カラム | 状態 | 備考 |
|--------|------|------|
| horse_cd (VARCHAR(10) PK), horse_name, horse_name_phonetic, horse_name_eng, birth_date (DATE), horse_sex_cd, breed_cd, coat_color_cd, horse_symbol_cd, belonging_cd | ✅ | _upsert_horse / upsert_horses_batch で投入。JV_UM_UMA 競走馬マスタ1609バイトフル対応 |
| status (VARCHAR(10)) | ✅ | deletion_type が '1' のとき "retired"、それ以外 "active" で投入。CHECK: active/retired/deceased/deleted |
| record_type, registration_date, deletion_date, jra_facility_flag, trainer_cd, trainer_short_name, invitation_area | ✅ | 同上 |
| breeder_cd, breeder_name, birthplace_name, owner_cd, owner_name | ✅ | 同上 |
| total_flat_prize, total_steeple_prize, total_flat_added_prize, total_steeple_added_prize, total_flat_obtained_prize, total_steeple_obtained_prize (BIGINT) | ✅ | 同上 |
| finish_total, finish_jra, finish_count_by_track, finish_count_by_condition, finish_count_by_distance (JSONB) | ✅ | 同上 |
| running_style_*_count (INTEGER), race_count, breeding_num, broodmare_type, import_year | ✅ | 同上 |
| sire_*dam_* （3代血統: sire_cd, sire_name, dam_cd, dam_name 等） | ✅ | 同上 |
| is_stub, created_at, updated_at | ✅ | DEFAULT / ON CONFLICT |

---

## 8. courses

| カラム | 状態 | 備考 |
|--------|------|------|
| course_cd, track_cd, distance (PK 複合), modification_date (DATE), course_description (TEXT) | ✅ | _upsert_course で投入（CS から）。JV_CS_COURSE |
| course_name, straight_distance (INTEGER), slope_max (DECIMAL), rotation_direction, full_gate (INTEGER) | ⚠️ 未投入 | 📄 設計では外部データで補完。etl-strategy の Phase 2 で UPDATE 想定 |
| created_at, updated_at | ✅ | DEFAULT / ON CONFLICT |

---

## 9. odds

| カラム | 状態 | 備考 |
|--------|------|------|
| race_id (VARCHAR(12) FK), odds_type (VARCHAR(20)), horse_number_1〜3 (INTEGER), horse_numbers (JSONB) | ✅ | _upsert_odds で投入（単勝・複勝・枠連・馬連・ワイド・馬単の確定値（事後情報）。O1 単複枠＋O2〜O4。O5/O6 は投入しない） |
| odds_value, odds_low, odds_high (DECIMAL(12,2)), popularity (INTEGER), announcement_time (VARCHAR(8)), created_at, updated_at | ✅ | 同上。announcement_time は発表月日時分（MMDDHHMM形式） |

---

## 10. odds_win_history

| カラム | 状態 | 備考 |
|--------|------|------|
| race_id, horse_numbers (JSONB), odds_value (DECIMAL(12,2)), popularity, announcement_time (VARCHAR(8)), announcement_timestamp (TIMESTAMP WITH TIME ZONE), race_date (DATE) | ✅ | upsert_odds_win_history_batch で投入（O1 単勝のみ）。年単位パーティション |
| created_at, updated_at | ✅ | DEFAULT / ON CONFLICT |

---

## 11. payouts

| カラム | 状態 | 備考 |
|--------|------|------|
| race_id (VARCHAR(12) FK), payout_type (VARCHAR(20)), horse_numbers (JSONB), payout_amount (BIGINT), popularity (INTEGER) | ✅ | _upsert_payout で投入。JV_HR_PAY（払戻金は億円級のため BIGINT） |
| created_at, updated_at | ✅ | DEFAULT / ON CONFLICT |

---

## 12. ticket_counts

| カラム | 状態 | 備考 |
|--------|------|------|
| race_id (VARCHAR(12) FK), ticket_type (VARCHAR(10)), horse_numbers (JSONB), ticket_count (BIGINT) | ✅ | _upsert_ticket_count で投入（H1 のみ。H6 は投入しない）。JV_H1_HYOSU |
| created_at, updated_at | ✅ | DEFAULT / ON CONFLICT |

---

## 13. training_records

| カラム | 状態 | 備考 |
|--------|------|------|
| horse_cd (VARCHAR(10) FK), training_date (DATE), training_time (VARCHAR(4)), training_timestamp (TIMESTAMP WITH TIME ZONE), training_center_type, course_type (VARCHAR(10)), training_course_cd (VARCHAR(1)), track_direction | ✅ | upsert_training_records_batch で投入（HC: course_type=HANRO, training_course_cd=NULL / WC: course_type=WOOD, training_course_cd=0～4）。JV_WC_WOOD の Course をそのまま 0～4 で格納。JV_HC_HANRO / JV_WC_WOOD |
| lap_times (JSONB), furlong_4_time (VARCHAR(4)), lap_1_time (VARCHAR(3)), source_type | ✅ | 同上。loaders/training.py の INSERT に含まれる |
| track_condition (VARCHAR(1)) | ✅ | WC の BabaAround（馬場周り、1-based 36）をパースし loaders/training.py で投入。HC は JV 仕様に該当フィールドなしのため NULL |
| evaluation_rank (VARCHAR(2)), training_comment (TEXT), race_id (VARCHAR(12)) | ⚠️ 未投入 | **JVData_Struct.cs で確認済み**: JV_HC_HANRO / JV_WC_WOOD 構造体に該当フィールドなし。現状未投入のままとする。必要に応じ他レコード種別で取得する拡張が可能 |
| created_at, updated_at | ✅ | DEFAULT / ON CONFLICT |

---

## 14. dm_mining_predictions / tm_mining_predictions（データマイニング予想）

| テーブル | カラム | 状態 | 備考 |
|----------|--------|------|------|
| dm_mining_predictions | race_id, horse_number (SMALLINT), record_type, dm_time, dm_error_plus, dm_error_minus, made_date, made_hm | ✅ | loaders/mining.py の upsert_dm_mining_predictions_batch で投入。JV_DM_INFO 由来。存在しない race_id はスキップ（Fail-Soft） |
| tm_mining_predictions | race_id, horse_number, record_type, tm_score, made_date, made_hm | ✅ | upsert_tm_mining_predictions_batch で投入。JV_TM_INFO 由来 |

---

## まとめ：未投入の主な要因と対応方針

1. **races**  
   - 未投入は **weather_cd_before, track_condition_cd_before, track_moisture_before** のみ。WE（天候馬場状態変更）で取得可能だが速報時のみ。セットアップでは取得不可のため現状未対応。  
   - その他（post_corner_info, eligibility_codes, post_prize_money_* 等）はパーサ・_upsert_race で投入済み。

2. **race_entries**  
   - **is_cancelled** は exception_cd から、**post_time_sec** は post_time から、**post_margin_length** は post_margin_cd から導出して投入済み。  
   - 派生: post_speed_figure, post_pace_position_4c_ratio はデータロード完了後に _update_post_speed_figure / _update_post_pace_position_4c_ratio で一括計算済み（50-ml-features 定義）。  
   - body_weight, dm_*, post_winner_*, post_time_diff_sec, post_record_update_type 等は _RACE_ENTRY_BULK_COLUMNS で投入済み。track_cd, distance, track_condition_cd は_sync_race_entries_redundant で races から同期済み。

3. **courses**  
   - course_name, straight_distance, slope_max, rotation_direction, full_gate は設計上「外部データで補完」。現行 ETL では未実装でよい。

4. **horses**  
   - status は deletion_type から "retired"/"active" を導出して投入済み。UM 以外（HS 等）のレコード種別は必要に応じて拡張する。

5. **training_records**  
   - track_condition は WC の BabaAround から投入済み。evaluation_rank, training_comment, race_id は JVData_Struct.cs で JV_HC_HANRO / JV_WC_WOOD に該当フィールドがないことを確認済みのため未投入。

6. **派生フィールド**  
   - interval_days, post_speed_figure, post_pace_position_4c_ratio はデータロード時（日次または手動）に Python の data_loader で一括更新する。実装済み（_update_interval_days /_update_post_speed_figure /_update_post_pace_position_4c_ratio）。DB 側のプロシージャは使用しない。

7. **データマイニング**  
   - dm_mining_predictions / tm_mining_predictions は loaders/mining.py で投入済み。race_entries の dm_* / running_style_type は SE から投入済み。tm_score は tm_mining_predictions で管理（race_entries には持たない）。

**残タスク**: (1) races の weather_cd_before 等は WE 取得フロー追加で投入可能（方針: 現状未対応）。(2) training_records の evaluation_rank / training_comment / race_id は JV HC/WC 構造体に該当フィールドがないため未投入（track_condition は WC から投入済み）。

---

## 関連ドキュメント

- [40-etl-overview.md](40-etl-overview.md): ETL概要
- [41-etl-records.md](41-etl-records.md): JV-Dataレコード種別と処理方法
- [10-tables-master.md](10-tables-master.md): マスタテーブル定義
- [11-tables-races.md](11-tables-races.md): レース系テーブル定義
- [12-tables-odds.md](12-tables-odds.md): オッズ・払戻・票数テーブル定義
- [13-tables-auxiliary.md](13-tables-auxiliary.md): 補助テーブル定義
