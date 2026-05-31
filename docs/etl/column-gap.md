# ETL カラム取得ギャップ分析

データベーススキーマの全カラムのうち、現行の ETL（parsers / loaders）で取得・投入されていないカラムを一覧し、ギャップの原因と対応方針を示す。

データベース設計書（[tables-master.md](../database/tables-master.md), [tables-races.md](../database/tables-races.md), [tables-odds.md](../database/tables-odds.md), [tables-auxiliary.md](../database/tables-auxiliary.md)）および `schemas/init.sql` で定義されているテーブルのうち、**現行の loaders / parsers で JV-Data から取得・投入する対象**について、スキーマの全カラムのうち**取得・投入されていないカラム**を一覧する。
「取得できるような実装になっているか」の確認用である。カラムの型は `schemas/init.sql` に準拠する。

**対象範囲**: 本ドキュメントは JV-Data の loaders / parsers で投入するテーブルに限定する。以下は ETL 対象外のため本表では省略する。

- **code_masters**: シード（`schemas/seeds/code_masters.sql`）で投入
- **pedigree_closure**: プロシージャ `refresh_pedigree_closure()` で再構築
- **race_entries_extra**: スクレイピング（`scrape --source keibabook`）で投入。JV-Data ETL 対象外
- **race_events**, **race_entry_snapshots**: JV-Data ETL（load-data）では投入しない。`realtime` コマンドで投入する（後述 §16）
- **error_logs**, **audit_logs**: アプリケーション実行時に投入（ETL ではなくインフラ層）
- **etl_watermarks**: フェーズローダーで内部管理用に更新

---

## 凡例

| 記号              | 意味                                                                                                                                        |
| ----------------- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| ✅                | ローダーで投入している（パーサで取得し DB に書いている）                                                                                    |
| ⚠️ 未投入         | スキーマに存在するがローダーで設定していない（常に NULL または DEFAULT のみ）                                                               |
| 📐 派生           | データロード完了後に Python で一括計算して投入する派生カラム。mining フェーズ完了後に自動実行される。`refresh-derived` CLI で個別実行も可能 |
| 📐 GENERATED      | スキーマで GENERATED ALWAYS AS により DB が計算。ETL は投入しないが値は入る                                                                 |
| 📐 プロシージャ   | DB プロシージャで更新する（`refresh_training_record_race_ids()` 等）                                                                        |
| 🌐 スクレイピング | JV-Data にフィールドがなく、スクレイピングまたは外部データで補完する                                                                        |
| 🔄 リアルタイム   | リアルタイムコマンド（`realtime`）でのみ投入される                                                                                          |
| ⏱ 速報時のみ      | WE 等の速報レコードで投入可能だが、セットアップ・過去データでは取得不可                                                                     |
| 📄 設計のみ       | 設計書・外部ソースで補完と定義（例: courses の straight_distance）                                                                          |

### カラムの種類（型）の扱い

- **スキーマ上の型**: VARCHAR(n), INTEGER, SMALLINT, DECIMAL, DATE, TIMESTAMP WITH TIME ZONE, BOOLEAN, JSONB, NUMERIC[] 等は `init.sql` の定義に従う
- **事後情報**: `post_` プレフィックス付きカラムはレース確定後の値。SE 事後部分や RA 事後部分から投入する
- **GENERATED**: `year`, `month_day` はストアド生成列のため ETL では指定しない
- **JSONB**: `graded_race_info`, `post_prize_money`, `post_corner_info`, `post_winner_info` 等はパーサで構造化し JSON 文字列で投入する
- **jv_created_date**: 全 ETL 対象テーブルに存在する JV-Data データ作成年月日（DATE 型）。パーサで取得しローダーで投入する

---

## 1. races

**突合**: `loaders/races/core.py` の `_RACE_BULK_COLUMNS`、`_upsert_race`、`upsert_races_batch` および `loaders/speed_report.py` の `apply_we_weather`、`apply_tc_start_time`、`apply_cc_course_change` と突合済み。

| カラム                                                                                                                                                         | 状態              | 備考                                                                                                                                                  |
| -------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| race_id, date, course_cd, round_number, day_number, race_number                                                                                                | ✅                | upsert_races_batch / \_upsert_race で投入                                                                                                             |
| data_division, weekday_cd                                                                                                                                      | ✅                | RA から投入。`data_division` は monotonic merge（[ETL README §3.2](../etl/README.md#32-複合体テーブルraces-race_entriesの-monotonic-merge)）          |
| race_name, race_name_sub, race_name_bracket, race_name_eng, race_name_sub_eng, race_name_bracket_eng, race_name_short_10, race_name_short_6, race_name_short_3 | ✅                | RA の race_info 等から投入                                                                                                                            |
| race_name_netkeiba (VARCHAR(24))                                                                                                                               | 🌐 スクレイピング | `scrape` CLI コマンドで netkeiba からスクレイピングして UPDATE。JV-Data に該当フィールドなし                                                          |
| race_type                                                                                                                                                      | ✅                | RA から投入                                                                                                                                           |
| year, month_day                                                                                                                                                | 📐 GENERATED      | スキーマで GENERATED ALWAYS AS（VARCHAR(4)）                                                                                                          |
| qualification_cd, weight_class_cd, eligibility_codes (JSONB), graded_race_info (JSONB), grade_cd, grade_cd_before, race_type_cd                                | ✅                | RA から parse_race_record で取得し投入                                                                                                                |
| distance (SMALLINT), track_cd, course_type_cd, eligibility_name                                                                                                | ✅                | 同上                                                                                                                                                  |
| distance_before, track_cd_before, course_type_cd_before                                                                                                        | ✅                | RA から投入。CC（コース変更）でも更新                                                                                                                 |
| start_time (VARCHAR(4)), start_time_before                                                                                                                     | ✅                | RA から投入。TC（発走時刻変更）でも更新                                                                                                               |
| start_time_value (TIME)                                                                                                                                        | ✅                | ETL で start_time（HHMM）から変換して投入                                                                                                             |
| entry_count, starter_count                                                                                                                                     | ✅                | RA から投入                                                                                                                                           |
| weather_cd, track_condition_cd, track_moisture                                                                                                                 | ✅                | RA から投入。WE（天候馬場状態変更）でも更新                                                                                                           |
| weather_cd_before                                                                                                                                              | ⏱ 速報時のみ      | WE で `apply_we_weather` → COALESCE で更新。速報時のみ WE が配信されるため、セットアップ・過去データでは NULL のまま                                  |
| track_condition_cd_before                                                                                                                                      | ⏱ 速報時のみ      | 同上。WE の SibaBabaCDBefore or DirtBabaCDBefore から投入                                                                                             |
| track_moisture_before                                                                                                                                          | ⏱ 速報時のみ      | WE の DirtBabaCDBefore から `apply_we_weather` → COALESCE で更新。速報時のみ WE が配信されるため、セットアップ・過去データでは NULL のまま            |
| post_finisher_count, post_lap_time (NUMERIC[]), post_steeplechase_mile_time                                                                                    | ✅                | RA 事後部分をパースし投入                                                                                                                             |
| post_first_3f_time, post_first_4f_time, post_last_3f_time, post_last_4f_time                                                                                   | ✅                | 同上                                                                                                                                                  |
| post_prize_money (JSONB), post_prize_money_before (JSONB)                                                                                                      | ✅                | RA 事後部分をパースし投入                                                                                                                             |
| post_prize_money_additional (JSONB), post_prize_money_additional_before (JSONB)                                                                                | ✅                | 同上                                                                                                                                                  |
| post_corner_info (JSONB)                                                                                                                                       | ✅                | RA 事後部分をパースし投入（corner 4 要素を JSONB 化）                                                                                                 |
| post_record_update_type                                                                                                                                        | ✅                | RA から投入                                                                                                                                           |
| post_record_type, post_record_time                                                                                                                             | ✅                | race フェーズで course_records を (course_cd, track_cd, distance, record_category='2') で参照して投入。そのコースの現在のコースレコードを参照用に保持 |
| post_ticket_pools (JSONB)                                                                                                                                      | ✅                | H1/H6 の HyoTotal から券種別合計売上・返還を円に変換して JSONB マージで投入                                                                           |
| jv_created_date (DATE)                                                                                                                                         | ✅                | パーサで JV-Data ヘッダから取得し投入                                                                                                                 |
| created_at, updated_at                                                                                                                                         | ✅                | DEFAULT / ON CONFLICT で更新                                                                                                                          |

---

## 2. race_entries

**突合**: `loaders/races/entries.py` の `_RACE_ENTRY_BULK_COLUMNS`、`_build_race_entry_params`、`upsert_race_entries_batch` および `loaders/races/core.py` の `_sync_race_entries_redundant_batch` と突合済み。速報系は `loaders/speed_report.py` の各 apply 関数と突合済み。

| カラム                                                                                                | 状態              | 備考                                                                                                                |
| ----------------------------------------------------------------------------------------------------- | ----------------- | ------------------------------------------------------------------------------------------------------------------- |
| id (BIGSERIAL)                                                                                        | ✅                | AUTO INCREMENT                                                                                                      |
| race_id, horse_cd, race_date, course_cd, data_division                                                | ✅                | SE から投入。`data_division` / `post_*` は monotonic merge（同上）                                                  |
| bracket_number, horse_number                                                                          | ✅                | SE から投入                                                                                                         |
| horse_name, horse_sex_cd, horse_age, breed_cd, coat_color_cd, horse_symbol_cd, region_cd              | ✅                | SE から \_build_race_entry_params で投入                                                                            |
| jockey_cd, jockey_name, jockey_short_name                                                             | ✅                | SE から投入。jockey_name は jockeys マスタから参照。JC（騎手変更）でも更新                                          |
| apprentice_cd, apprentice_cd_before, jockey_cd_before, jockey_name_before                             | ✅                | SE から投入。JC でも更新                                                                                            |
| trainer_cd, trainer_name, trainer_short_name                                                          | ✅                | SE から投入。trainer_name は trainers マスタから参照                                                                |
| owner_cd, owner_name                                                                                  | ✅                | SE から投入                                                                                                         |
| clothing_info, blinker                                                                                | ✅                | SE から投入                                                                                                         |
| impost_weight (DECIMAL), impost_weight_before                                                         | ✅                | SE から投入                                                                                                         |
| body_weight (INTEGER), weight_diff_sign, weight_diff                                                  | ✅                | SE から投入。WH（馬体重）でも更新。DB 制約 300〜700 で正規化                                                        |
| is_cancelled (BOOLEAN)                                                                                | ✅                | exception_cd IN ('1','2','3') のとき TRUE。\_build_race_entry_params で導出。AV でも更新                            |
| exception_cd                                                                                          | ✅                | SE から投入。AV でも更新                                                                                            |
| post_dm_type, post_dm_time, post_dm_rank, post_dm_error_plus, post_dm_error_minus, running_style_type | ✅                | SE から投入（確定値として post\_ プレフィックス付き）                                                               |
| odds (DECIMAL), popularity                                                                            | ✅                | SE から投入                                                                                                         |
| odds_anomaly (VARCHAR(10))                                                                            | 🔄 リアルタイム   | `realtime` コマンドの `_detect_and_save_anomalies` で odds_win_history から算出して UPDATE。通常 ETL では投入しない |
| interval_days (INTEGER)                                                                               | 📐 派生           | `refresh-derived` CLI → `update_interval_days()` で一括計算。前走からの日数                                         |
| track_cd, distance, track_condition_cd                                                                | ✅                | `_sync_race_entries_redundant_batch` で races から同期                                                              |
| post_finish_order, post_final_position                                                                | ✅                | SE から投入                                                                                                         |
| post_is_dead_heat, post_dead_heat_type, post_dead_heat_count                                          | ✅                | SE から投入                                                                                                         |
| post_time (VARCHAR(4)), post_time_sec (DECIMAL)                                                       | ✅                | post_time は SE から投入。post_time_sec は post_time（9分99秒9形式・4桁）から \_post_time_to_sec で導出し投入       |
| post_margin_cd, post_margin_plus_cd, post_margin_plus_plus_cd                                         | ✅                | SE から投入                                                                                                         |
| post_margin_length (DECIMAL)                                                                          | ✅                | post_margin_cd（JV 2102・3桁）から \_post_margin_cd_to_length で馬身に変換し投入                                    |
| post_position_1c, post_position_2c, post_position_3c, post_position_4c                                | ✅                | SE から投入                                                                                                         |
| post_prize_money (DECIMAL), post_prize_money_additional                                               | ✅                | SE から投入（JV 百円を ETL で ×100）                                                                                |
| post_last_3f_time (DECIMAL), post_last_4f_time                                                        | ✅                | SE から投入                                                                                                         |
| post_winner_horse_cd, post_winner_info (JSONB), post_time_diff_sec, post_record_update_type           | ✅                | SE パーサで取得し投入                                                                                               |
| post_speed_figure (DECIMAL)                                                                           | 📐 派生           | `refresh-derived` CLI → `update_post_speed_figure()` で一括計算（ML 特徴量定義）                                    |
| post_speed_figure_nishida (DECIMAL(6,2))                                                              | 🌐 スクレイピング | 西田式スピード指数。JV-Data に該当フィールドなし。外部サイトからスクレイピングで取得                                |
| post_pace_position_4c_ratio (DECIMAL)                                                                 | 📐 派生           | `refresh-derived` CLI → `update_post_pace_position_4c_ratio()` で一括計算（ML 特徴量定義）                          |
| jv_created_date (DATE)                                                                                | ✅                | パーサで JV-Data ヘッダから取得し投入                                                                               |
| created_at, updated_at                                                                                | ✅                | DEFAULT / ON CONFLICT                                                                                               |

---

## 3. course_records（コースレコードマスタ）

| カラム                                                                                                     | 状態 | 備考                                                                                          |
| ---------------------------------------------------------------------------------------------------------- | ---- | --------------------------------------------------------------------------------------------- |
| course_cd (VARCHAR(2)), track_cd (VARCHAR(2)), distance (INTEGER), record_category (VARCHAR(1))（複合 PK） | ✅   | RC から parse_rc で取得し masters フェーズで upsert_course_records_batch で投入。JV_RC_RECORD |
| record_time (VARCHAR(4)), record_time_sec (NUMERIC(5,2)), set_race_id (VARCHAR(12)), set_date (DATE)       | ✅   | 同上。record_time（分・秒・1/10秒 4桁）を Python で秒数に変換して投入                         |
| created_at, updated_at                                                                                     | ✅   | DEFAULT / ON CONFLICT で更新                                                                  |

**ETL**: データ種別 DIFF/DIFN（phase=masters）に含まれる RC（レコードマスタ）をパースし、`course_records` にバッチ UPSERT する。races の `post_record_type` / `post_record_time` は race フェーズで `course_records` を (course_cd, track_cd, distance, record_category='2') で参照して投入する。

---

## 4. breeders

| カラム                                                                                                      | 状態 | 備考                                        |
| ----------------------------------------------------------------------------------------------------------- | ---- | ------------------------------------------- |
| breeder_cd (VARCHAR(8) PK), breeder_name, breeder_name_co, breeder_name_phonetic, breeder_name_eng, address | ✅   | upsert_breeders_batch で投入。JV_BR_BREEDER |
| current_season_record (JSONB), career_record (JSONB)                                                        | ✅   | 同上。SEI_RUIKEI_INFO 由来                  |
| is_stub, jv_created_date, created_at, updated_at                                                            | ✅   | DEFAULT / ON CONFLICT で更新                |

---

## 5. owners

| カラム                                                                                                  | 状態 | 備考                                                                   |
| ------------------------------------------------------------------------------------------------------- | ---- | ---------------------------------------------------------------------- |
| owner_cd (VARCHAR(6) PK), owner_name, owner_name_co, owner_name_phonetic, owner_name_eng, racing_colors | ✅   | upsert_owners_batch で投入。JV_BN_BANUSI 馬主マスタ 477 バイトフル対応 |
| current_season_record (JSONB), career_record (JSONB)                                                    | ✅   | 同上                                                                   |
| is_stub, jv_created_date, created_at, updated_at                                                        | ✅   | DEFAULT / ON CONFLICT で更新                                           |

---

## 6. jockeys

| カラム                                                                                                                                                         | 状態 | 備考                                                                    |
| -------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---- | ----------------------------------------------------------------------- |
| jockey_cd (VARCHAR(5) PK), jockey_name, jockey_name_phonetic, jockey_name_eng, jockey_short_name                                                               | ✅   | upsert_jockeys_batch で投入。JV_KS_KISYU 騎手マスタ 4173 バイトフル対応 |
| birth_date (DATE), gender_cd, license_cd, apprentice_cd, region_cd                                                                                             | ✅   | 同上                                                                    |
| invitation_area, trainer_cd, trainer_short_name, issue_date, deletion_date, deletion_type, data_division                                                       | ✅   | 同上                                                                    |
| license_history (JSONB), race_debut_history (JSONB), recent_results (JSONB), current_season_record (JSONB), prior_season_record (JSONB), career_record (JSONB) | ✅   | 同上                                                                    |
| is_stub, jv_created_date, created_at, updated_at                                                                                                               | ✅   | DEFAULT / ON CONFLICT                                                   |

---

## 7. trainers

| カラム                                                                                                            | 状態 | 備考                                                                          |
| ----------------------------------------------------------------------------------------------------------------- | ---- | ----------------------------------------------------------------------------- |
| trainer_cd (VARCHAR(5) PK), trainer_name, trainer_name_phonetic, trainer_name_eng, trainer_short_name             | ✅   | upsert_trainers_batch で投入。JV_CH_CHOKYOSI 調教師マスタ 3862 バイトフル対応 |
| birth_date (DATE), gender_cd, region_cd, invitation_area, issue_date, deletion_date, deletion_type, data_division | ✅   | 同上                                                                          |
| recent_results (JSONB), current_season_record (JSONB), prior_season_record (JSONB), career_record (JSONB)         | ✅   | 同上                                                                          |
| is_stub, jv_created_date, created_at, updated_at                                                                  | ✅   | DEFAULT / ON CONFLICT                                                         |

---

## 8. horses

| カラム                                                                                                                                                     | 状態 | 備考                                                                                                                                                                                            |
| ---------------------------------------------------------------------------------------------------------------------------------------------------------- | ---- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| horse_cd (VARCHAR(10) PK), horse_name, horse_name_phonetic, horse_name_eng                                                                                 | ✅   | upsert_horses_batch で投入。JV_UM_UMA 競走馬マスタ 1609 バイトフル対応                                                                                                                          |
| birth_date (DATE), horse_sex_cd, breed_cd, coat_color_cd, horse_symbol_cd, region_cd                                                                       | ✅   | 同上                                                                                                                                                                                            |
| status (VARCHAR(10))                                                                                                                                       | ✅   | JV-Data `DelKubun` から変換: `'0'`→`'active'`、`'1'`→`'retired'`、空/NULL→`NULL`。他マスタの `deletion_type` に相当するが `horses` のみアプリ向けに変換。CHECK: active/retired/deceased/deleted |
| data_division, registration_date, deletion_date, jra_facility_flag, trainer_cd, trainer_short_name, invitation_area                                        | ✅   | 同上                                                                                                                                                                                            |
| breeder_cd, breeder_name, birthplace_name, owner_cd, owner_name                                                                                            | ✅   | 同上                                                                                                                                                                                            |
| total_flat_prize, total_steeple_prize, total_flat_added_prize, total_steeple_added_prize, total_flat_obtained_prize, total_steeple_obtained_prize (BIGINT) | ✅   | 同上                                                                                                                                                                                            |
| finish_total (JSONB), finish_jra (JSONB), finish_count_by_track (JSONB), finish_count_by_condition (JSONB), finish_count_by_distance (JSONB)               | ✅   | 同上                                                                                                                                                                                            |
| running_style_front_count, running_style_stalker_count, running_style_closer_count, running_style_finisher_count (INTEGER)                                 | ✅   | 同上                                                                                                                                                                                            |
| race_count, breeding_num                                                                                                                                   | ✅   | 同上                                                                                                                                                                                            |
| sire_cd, sire_name, dam_cd, dam_name, sire_sire_cd, sire_sire_name, sire_dam_cd, sire_dam_name, dam_sire_cd, dam_sire_name, dam_dam_cd, dam_dam_name       | ✅   | 3 代血統（2 代まで）。parse_um で取得し投入                                                                                                                                                     |
| sire_sire_sire_cd, sire_sire_sire_name, sire_sire_dam_cd, sire_sire_dam_name, sire_dam_sire_cd, sire_dam_sire_name, sire_dam_dam_cd, sire_dam_dam_name     | ✅   | 3 代血統（3 代目父系）。同上                                                                                                                                                                    |
| dam_sire_sire_cd, dam_sire_sire_name, dam_sire_dam_cd, dam_sire_dam_name, dam_dam_sire_cd, dam_dam_sire_name, dam_dam_dam_cd, dam_dam_dam_name             | ✅   | 3 代血統（3 代目母系）。同上                                                                                                                                                                    |
| is_stub, jv_created_date, created_at, updated_at                                                                                                           | ✅   | DEFAULT / ON CONFLICT                                                                                                                                                                           |

---

## 9. courses

| カラム                                                                                       | 状態        | 備考                                                               |
| -------------------------------------------------------------------------------------------- | ----------- | ------------------------------------------------------------------ |
| course_cd, track_cd, distance (PK 複合), modification_date (DATE), course_description (TEXT) | ✅          | upsert_courses_batch で投入（CS から）。JV_CS_COURSE               |
| course_name                                                                                  | 📄 設計のみ | JV_CS_COURSE にコース名フィールドなし。外部データで補完（Phase 2） |
| straight_distance (DECIMAL(5,1))                                                             | 📄 設計のみ | JV-Data にない物理定数。JRA 公式等の外部データで補完               |
| elevation_diff (DECIMAL(3,1))                                                                | 📄 設計のみ | 同上                                                               |
| rotation_direction                                                                           | 📄 設計のみ | 同上                                                               |
| full_gate (INTEGER)                                                                          | 📄 設計のみ | 同上                                                               |
| jv_created_date, created_at, updated_at                                                      | ✅          | DEFAULT / ON CONFLICT                                              |

---

## 10. odds

| カラム                                                                          | 状態 | 備考                                                   |
| ------------------------------------------------------------------------------- | ---- | ------------------------------------------------------ |
| id (SERIAL), race_id (VARCHAR(12) FK), race_date (DATE)                         | ✅   | upsert_odds_batch で投入                               |
| odds_type (VARCHAR(20))                                                         | ✅   | 単勝・複勝・枠連・馬連・ワイド・馬単（O1〜O4）の確定値 |
| horse_number_1, horse_number_2, horse_number_3 (INTEGER), horse_numbers (JSONB) | ✅   | 同上                                                   |
| odds_value, odds_low, odds_high (DECIMAL(12,2)), popularity (INTEGER)           | ✅   | 同上                                                   |
| announcement_time (VARCHAR(8))                                                  | ✅   | 発表月日時分（MMDDHHMM 形式）                          |
| jv_created_date, created_at, updated_at                                         | ✅   | DEFAULT / ON CONFLICT                                  |

**補足**: O5（三連複）/ O6（三連単）はパーサ（parse_o5 / parse_o6）で対応済みだが、ローダーでは投入しない設計である。

---

## 11. odds_win_history

| カラム                                                                                     | 状態 | 備考                                                                      |
| ------------------------------------------------------------------------------------------ | ---- | ------------------------------------------------------------------------- |
| id (SERIAL), race_id, horse_number (INTEGER), odds_value (DECIMAL(12,2)), popularity       | ✅   | upsert_odds_win_history_batch で投入（O1 単勝のみ）。年単位パーティション |
| data_kbn (VARCHAR(1)), announcement_timestamp (TIMESTAMP WITH TIME ZONE), race_date (DATE) | ✅   | 同上                                                                      |
| jv_created_date, created_at, updated_at                                                    | ✅   | DEFAULT / ON CONFLICT                                                     |

---

## 12. payouts

| カラム                                                                                         | 状態 | 備考                                                                                     |
| ---------------------------------------------------------------------------------------------- | ---- | ---------------------------------------------------------------------------------------- |
| id (SERIAL), race_id (VARCHAR(12) FK), race_date (DATE)                                        | ✅   | upsert_payout_batch で投入。race_date はパーティションキー（races.race_date から冗長化） |
| payout_type (VARCHAR(20)), horse_numbers (JSONB), payout_amount (BIGINT), popularity (INTEGER) | ✅   | JV_HR_PAY（払戻金は億円級のため BIGINT）                                                 |
| jv_created_date, created_at, updated_at                                                        | ✅   | DEFAULT / ON CONFLICT                                                                    |

---

## 13. training_records

> **将来活用予定**: 調教データはML特徴量として重要であり、パーサ・ローダーは実装済みである。現時点ではオーケストレーション（日常バッチ）での投入をスキップしているが、将来的に有効化して活用する方針である。

**突合**: `loaders/training.py` の `upsert_training_records_batch` および `parsers/training.py` の `parse_hc` / `parse_wc` と突合済み。

| カラム                                                                                            | 状態            | 備考                                                                                                                                                                                      |
| ------------------------------------------------------------------------------------------------- | --------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| id (SERIAL), horse_cd (VARCHAR(10) FK), training_date (DATE)                                      | ✅              | upsert_training_records_batch で投入。JV_HC_HANRO / JV_WC_WOOD                                                                                                                            |
| training_time (VARCHAR(4)), training_timestamp (TIMESTAMP WITH TIME ZONE)                         | ✅              | 同上                                                                                                                                                                                      |
| training_center_type, course_type (VARCHAR(10)), training_course_cd (VARCHAR(1)), track_direction | ✅              | HC: course_type=HANRO, training_course_cd=NULL / WC: course_type=WOOD, training_course_cd=0〜4                                                                                            |
| lap_times (JSONB), furlong_4_time (VARCHAR(4)), lap_1_time (VARCHAR(3)), source_type              | ✅              | 同上                                                                                                                                                                                      |
| track_condition (VARCHAR(1))                                                                      | ✅              | WC の BabaAround（馬場周り、1-based 36）をパースし投入。HC は JV 仕様に該当フィールドなしのため NULL                                                                                      |
| evaluation_rank (VARCHAR(2))                                                                      | ⚠️ 未投入       | ローダーの INSERT 文にカラムは含まれるが、パーサが常に None を返す。JV_HC_HANRO / JV_WC_WOOD 構造体に該当フィールドなし。外部データ（スクレイピング）で補完が必要                         |
| training_comment (TEXT)                                                                           | ⚠️ 未投入       | 同上。パーサが常に None を返す。外部データで補完が必要                                                                                                                                    |
| race_id (VARCHAR(12))                                                                             | 📐 プロシージャ | パーサが常に None を返すが、`refresh_training_record_race_ids()` プロシージャで推定更新する。調教日以降のその馬の最初の出走（race_entries）を対応付ける。CLI: `refresh-training-race-ids` |
| jv_created_date, created_at, updated_at                                                           | ✅              | DEFAULT / ON CONFLICT                                                                                                                                                                     |

---

## 14. breeding_horses（繁殖馬マスタ）

| カラム                                                                   | 状態 | 備考                                                  |
| ------------------------------------------------------------------------ | ---- | ----------------------------------------------------- |
| breeding_reg_no (VARCHAR(10) PK)                                         | ✅   | upsert_breeding_horses_batch で投入。JV_HN_HANSYOKU   |
| horse_cd (VARCHAR(10)), horse_name, horse_name_kana, horse_name_eng      | ✅   | 同上                                                  |
| birth_year (VARCHAR(4)), sex_cd (VARCHAR(1)), coat_color_cd (VARCHAR(2)) | ✅   | 同上                                                  |
| broodmare_type (VARCHAR(1))                                              | ✅   | HN の HansyokuMochiKubun（bSt=205, 1 バイト）から投入 |
| import_year (VARCHAR(4))                                                 | ✅   | HN の ImportYear（bSt=206, 4 バイト）から投入         |
| birthplace_name (VARCHAR(20))                                            | ✅   | 同上                                                  |
| sire_breeding_reg_no (VARCHAR(10)), dam_breeding_reg_no (VARCHAR(10))    | ✅   | 同上                                                  |
| jv_created_date, created_at, updated_at                                  | ✅   | DEFAULT / ON CONFLICT                                 |

**ETL**: データ種別 BLDN（phase=pedigree）に含まれる HN（繁殖馬マスタ）をパースし、バッチ UPSERT する。`pedigree_closure` の 4・5 代拡張に使用する。

---

## 15. race_events（レース変更イベントログ）

**投入元**: `realtime` コマンド（`cli/realtime.py` の `_insert_race_event()`）。JV-Data ETL（load-data）では投入しない。

| カラム                                                                                               | 状態            | 備考                                                                                                                       |
| ---------------------------------------------------------------------------------------------------- | --------------- | -------------------------------------------------------------------------------------------------------------------------- |
| id (SERIAL), race_id (VARCHAR(12)), event_type (VARCHAR(20)), happened_at (TIMESTAMP WITH TIME ZONE) | 🔄 リアルタイム | `realtime` コマンドで速報受信時に INSERT。event_type: WEATHER / CANCEL / JOCKEY_CHANGE / START_TIME_CHANGE / COURSE_CHANGE |
| payload (JSONB)                                                                                      | 🔄 リアルタイム | イベント内容を JSON で格納（変更前後の値等）                                                                               |
| created_at                                                                                           | 🔄 リアルタイム | DEFAULT CURRENT_TIMESTAMP                                                                                                  |

---

## 16. race_entry_snapshots（出走馬スナップショット履歴）

**投入元**: `realtime` コマンド（`cli/realtime.py` の `_save_snapshot()`）。JV-Data ETL（load-data）では投入しない。

| カラム                                                     | 状態            | 備考                                                                     |
| ---------------------------------------------------------- | --------------- | ------------------------------------------------------------------------ |
| id (SERIAL), race_id (VARCHAR(12)), horse_number (INTEGER) | 🔄 リアルタイム | `_save_snapshot()` で race_entries の全出走馬を一括 INSERT               |
| snapshot_timing (VARCHAR(20))                              | 🔄 リアルタイム | 'pre_race' または 'post_race'                                            |
| snapshot_time (TIMESTAMP WITH TIME ZONE)                   | 🔄 リアルタイム | CURRENT_TIMESTAMP                                                        |
| payload (JSONB)                                            | 🔄 リアルタイム | `row_to_json(re.*)::jsonb` で race_entries の全カラムを JSONB 化して格納 |
| created_at                                                 | 🔄 リアルタイム | DEFAULT CURRENT_TIMESTAMP                                                |

---

## 17. dm_mining_predictions / tm_mining_predictions（データマイニング予想）

| テーブル              | カラム                                                                                                         | 状態 | 備考                                                                                                   |
| --------------------- | -------------------------------------------------------------------------------------------------------------- | ---- | ------------------------------------------------------------------------------------------------------ |
| dm_mining_predictions | race_id, horse_number (SMALLINT), prediction_phase, dm_time, dm_error_plus, dm_error_minus, made_date, made_hm | ✅   | upsert_dm_mining_predictions_batch で投入。JV_DM_INFO 由来。存在しない race_id はスキップ（Fail-Soft） |
| dm_mining_predictions | created_at, updated_at                                                                                         | ✅   | DEFAULT / ON CONFLICT                                                                                  |
| tm_mining_predictions | race_id, horse_number, prediction_phase, tm_score, made_date, made_hm                                          | ✅   | upsert_tm_mining_predictions_batch で投入。JV_TM_INFO 由来                                             |
| tm_mining_predictions | created_at, updated_at                                                                                         | ✅   | DEFAULT / ON CONFLICT                                                                                  |

---

## まとめ：未投入の主な要因と対応方針

### 1. races

- **投入済み**: RA から取得可能な全カラム、H1/H6 の post_ticket_pools、RC 参照の post_record_type/post_record_time
- **速報時のみ**: `weather_cd_before`, `track_condition_cd_before`, `track_moisture_before` は WE で投入済み。いずれも WE はリアルタイム配信のみのため、セットアップ・過去データでは NULL のまま
- **スクレイピング**: `race_name_netkeiba` は `scrape` CLI で netkeiba から補完

### 2. race_entries

- **SE から投入済み**: 主要カラムすべて（`is_cancelled` は exception_cd から導出、`post_time_sec` は post_time から導出、`post_margin_length` は post_margin_cd から導出）
- **冗長化同期**: `track_cd`, `distance`, `track_condition_cd` は `_sync_race_entries_redundant_batch` で races から同期
- **速報更新**: `body_weight` 等は WH、`jockey_cd` 等は JC、`exception_cd`/`is_cancelled` は AV で更新（`apply_av_exception`、`realtime` §4.3）
- **管理 UI 出馬表**: 既定で `exception_cd IN ('1','2','3')` および `is_cancelled` を一覧から除外。`include_cancelled` で任意表示（[../admin-ui/README.md](../admin-ui/README.md)）
- **派生カラム**: `interval_days`, `post_speed_figure`, `post_pace_position_4c_ratio` は `refresh-derived` CLI で一括計算（`orchestration/derived_columns.py`）
- **リアルタイム**: `odds_anomaly` は `realtime` コマンドでのみ投入
- **スクレイピング**: `post_speed_figure_nishida` は外部サイトからスクレイピングで補完

### 3. courses

- `course_name`, `straight_distance`, `elevation_diff`, `rotation_direction`, `full_gate` は JV_CS_COURSE に該当フィールドがなく、設計上「外部データで補完」。現行 ETL では未実装で問題ない

### 4. horses

- UM の構造体から取得可能な全カラムを投入済み。未投入カラムなし
- `broodmare_type`, `import_year` は JV_UM_UMA に該当フィールドがないため horses テーブルから削除し、`breeding_horses` テーブルで管理する設計に変更済み

### 5. training_records（将来活用予定）

- HC / WC から取得可能な全カラムを投入済み（`track_condition` は WC の BabaAround から投入）
- `evaluation_rank`, `training_comment` は JV_HC_HANRO / JV_WC_WOOD 構造体に該当フィールドなし。外部データで補完が必要
- `race_id` はパーサでは NULL だが、`refresh_training_record_race_ids()` プロシージャで推定更新する
- 現時点ではオーケストレーションでの投入をスキップしているが、将来的に有効化する方針である

### 6. breeding_horses

- HN の全カラムを投入済み。`pedigree_closure` の 4・5 代拡張に使用する

### 7. データマイニング

- `dm_mining_predictions` / `tm_mining_predictions` は loaders/mining.py で投入済み
- `race_entries` の post*dm*\* / running*style_type は SE から投入済み（確定値として post*プレフィックス付き）。tm_score は tm_mining_predictions で管理（race_entries には持たない）

### 8. リアルタイム投入テーブル

- **race_events**: `realtime` コマンドで速報受信時に INSERT（WEATHER / CANCEL / JOCKEY_CHANGE / START_TIME_CHANGE / COURSE_CHANGE）。`_insert_race_event()` で投入
- **race_entry_snapshots**: `realtime` コマンドで `_save_snapshot()` により race_entries の全カラムを JSONB 化して INSERT（pre_race / post_race）

### 9. スクレイピング投入テーブル

- **race_entries_extra**: スクレイピング（`scrape --source keibabook`）で投入。kb_stable_comment / kb_discourse_evaluation 等は実装済み

---

## 残タスク一覧

以下はカラムギャップ分析の結果、現時点で未投入のカラムである。各タスクは本ドキュメントで一元管理し、状態を追跡する。実装済みのタスクはそのまま記録を残す。

**優先度の目安**:

- ⏱ 速報時のみ / 🔄 リアルタイム: 該当フローでのみ投入されるため、優先度は低い
- 🌐 スクレイピング: 外部データ依存。スクレイピング基盤の構築後に対応する
- 📄 設計のみ: Phase 2 以降で対応する
- ⚠️ 未投入: JV-Data にデータがないため外部データで補完が必要。優先度は中
- 📐 プロシージャ: 実装済み

| #   | テーブル         | カラム                                                                        | 状態              | 対応方針                                                      |
| --- | ---------------- | ----------------------------------------------------------------------------- | ----------------- | ------------------------------------------------------------- |
| 1   | races            | weather_cd_before, track_condition_cd_before, track_moisture_before           | ⏱ 速報時のみ      | WE 取得フローで投入済み。過去分はスクレイピングが必要         |
| 2   | races            | race_name_netkeiba                                                            | 🌐 スクレイピング | `scrape` CLI で投入。実装済み                                 |
| 3   | race_entries     | post_speed_figure_nishida                                                     | 🌐 スクレイピング | 西田式スピード指数。外部サイトからスクレイピング              |
| 4   | race_entries     | odds_anomaly                                                                  | 🔄 リアルタイム   | `realtime` コマンドでのみ投入                                 |
| 5   | courses          | course_name, straight_distance, elevation_diff, rotation_direction, full_gate | 📄 設計のみ       | Phase 2 で外部データから補完                                  |
| 6   | training_records | evaluation_rank, training_comment                                             | ⚠️ 未投入         | JV 構造体に該当なし。外部データ（スクレイピング）で補完が必要 |
| 7   | training_records | race_id                                                                       | 📐 プロシージャ   | `refresh_training_record_race_ids()` で推定更新。実装済み     |

---

## 関連ドキュメント

- [README.md](README.md): ETL データルール・SQL パターン
- [records.md](records.md): JV-Data レコード種別と処理方法
- [encoding.md](encoding.md): エンコーディング・オフセット変換ルール
- [tables-master.md](../database/tables-master.md): マスタテーブル定義
- [tables-races.md](../database/tables-races.md): レース系テーブル定義
- [tables-odds.md](../database/tables-odds.md): オッズ・払戻・票数テーブル定義
- [tables-auxiliary.md](../database/tables-auxiliary.md): 補助テーブル定義
