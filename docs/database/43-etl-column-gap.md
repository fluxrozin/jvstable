# ETL カラム取得ギャップ分析

データベース設計書（`11-tables-races.md`, `10-tables-master.md`, `12-tables-odds.md`, `13-tables-auxiliary.md`）および `schemas/init.sql` で定義されている全テーブル・全カラムのうち、**現行の data_loader / jv_data_parser で取得・投入されていないカラム**を一覧する。  
「取得できるような実装になっているか」の確認用である。

---

## 凡例

| 記号 | 意味 |
|------|------|
| ✅ | ローダーで投入している（パーサで取得し DB に書いている） |
| ⚠️ 未投入 | スキーマに存在するがローダーで設定していない（常に null または DEFAULT のみ） |
| 📐 派生 | 設計書で ETL 計算・バッチ計算と定義（例: interval_days） |
| 📄 設計のみ | 設計書・外部ソースで補完と定義（例: courses の straight_distance） |

---

## 1. races

| カラム | 状態 | 備考 |
|--------|------|------|
| race_id, date, course_cd, round_number, day_number, race_number | ✅ | _upsert_race で投入 |
| weekday_cd, race_name, race_name_sub, race_name_short_10, race_name_short_6 | ✅ | race_info から投入 |
| year, month_day | 📐 GENERATED | スキーマで GENERATED ALWAYS AS |
| qualification_cd, weight_class_cd, graded_race_info, grade_cd, race_type_cd | ✅ | RA から parse_race_record で取得し _upsert_race で投入 |
| distance, track_cd, course_type_cd, eligibility_name | ✅ | 同上 |
| distance_before, track_cd_before, course_type_cd_before, start_time, start_time_before | ✅ | 同上 |
| entry_count, starter_count, weather_cd, track_condition_cd, track_moisture | ✅ | 同上 |
| weather_cd_before, track_condition_cd_before, track_moisture_before | ⚠️ 未投入 | RA または WE で取得可能。現状未対応 |
| post_finisher_count, post_lap_time, post_first_3f_time, post_last_3f_time | ✅ | RA 事後部分をパースし _upsert_race で投入 |
| post_prize_money | ✅ | 同上 |
| post_corner_info, post_record_type, post_record_time | ⚠️ 未投入 | RA の事後部分。仕様・オフセット確認後に投入可能 |
| start_time_value | 📐 GENERATED | スキーマで GENERATED |
| created_at, updated_at | ✅ | DEFAULT / ON CONFLICT で更新 |

---

## 2. race_entries

| カラム | 状態 | 備考 |
|--------|------|------|
| race_id, horse_cd, race_date, course_cd, bracket_number, horse_number | ✅ | _flush_race_and_entries で投入 |
| horse_name, horse_sex_cd, jockey_cd, jockey_name, jockey_short_name | ✅ | SE から。jockey_name は jockeys から参照 |
| trainer_cd, trainer_name, trainer_short_name, owner_cd, owner_name | ✅ | 同上 |
| impost_weight, odds, popularity, exception_cd | ✅ | 同上 |
| post_final_position, post_time, post_prize_money | ✅ | 同上 |
| interval_days | ✅ | _update_interval_days で一括計算（前回対応で追加済み） |
| track_cd, distance, track_condition_cd | ✅ | _sync_race_entries_redundant で races から同期 |
| horse_age, breed_cd, coat_color_cd, horse_symbol_cd, belonging_cd | ✅ | SE から _upsert_race_entry で投入 |
| apprentice_cd, apprentice_cd_before, jockey_cd_before, jockey_name_before | ✅ | 同上 |
| clothing_info, blinker, impost_weight_before | ✅ | 同上。weight_class_cd は SE に無く未投入 |
| body_weight, weight_diff_sign, weight_diff | ⚠️ 未投入 | WH（馬体重）等の別レコードで提供。現状未取得 |
| is_cancelled | ⚠️ 未投入 | exception_cd から導出可能。未実装 |
| dm_type, dm_time, tm_score, dm_rank, dm_error_plus, dm_error_minus, running_style_type | ⚠️ 未投入 | DM/TM 等の別レコード。現状未取得 |
| post_finish_order, post_is_dead_heat, post_dead_heat_type, post_dead_heat_count | ✅ | SE から _upsert_race_entry で投入 |
| post_margin_cd, post_margin_plus_cd, post_margin_plus_plus_cd | ✅ | 同上 |
| post_position_1c〜4c, post_last_3f_time, post_last_4f_time | ✅ | 同上 |
| post_prize_money_additional | ✅ | 同上 |
| post_time_sec | ⚠️ 未投入 | SE に無し。事後計算または別レコードで投入可能 |
| post_winner_horse_cd, post_winner_info | ⚠️ 未投入 | SE パーサ未取得。仕様確認後に投入可能 |
| post_time_diff_sec, post_record_update_type | ⚠️ 未投入 | SE パーサ未取得。仕様確認後に投入可能 |
| post_speed_figure, post_pace_position_4c_ratio | 📐 派生 | ml-features でバッチ計算と定義。ローダーでは未実装 |
| post_margin_length | ⚠️ 未投入 | 設計書にあり。パーサ・ローダー未対応 |
| created_at, updated_at | ✅ | DEFAULT / ON CONFLICT |

---

## 3. breeders

| カラム | 状態 | 備考 |
|--------|------|------|
| breeder_cd, breeder_name, is_stub, created_at, updated_at | ✅ | _upsert_breeder で全件投入 |
| breeder_name_co, breeder_name_kana, breeder_name_eng, address, hon_ruikei | ⚠️ ETL要拡張 | JV_BR_BREEDER フル仕様。BR 受信時に上記をパースして投入すること |

---

## 4. owners

| カラム | 状態 | 備考 |
|--------|------|------|
| owner_cd, owner_name, is_stub, created_at, updated_at | ✅ | _upsert_owner で全件投入 |

---

## 5. jockeys

| カラム | 状態 | 備考 |
|--------|------|------|
| jockey_cd, jockey_name, jockey_name_phonetic, jockey_name_eng, jockey_short_name | ✅ | _upsert_jockey で投入 |
| birth_date, gender_cd, license_cd, apprentice_cd, region_cd, belonging_cd | ✅ | 同上 |
| invitation_area, trainer_cd, trainer_short_name, issue_date, deletion_date, deletion_type, is_stub | ✅ | 同上 |
| created_at, updated_at | ✅ | DEFAULT / ON CONFLICT |

---

## 6. trainers

| カラム | 状態 | 備考 |
|--------|------|------|
| trainer_cd, trainer_name, trainer_name_kana, trainer_name_eng, trainer_short_name | ✅ | _upsert_trainer で投入 |
| birth_date, region_cd, belonging_cd, issue_date, deletion_date, deletion_type, is_stub | ✅ | 同上 |
| created_at, updated_at | ✅ | DEFAULT / ON CONFLICT |

---

## 7. horses

| カラム | 状態 | 備考 |
|--------|------|------|
| horse_cd, horse_name, horse_name_kana, horse_name_eng, birth_date, horse_sex_cd, breed_cd, coat_color_cd, belonging_cd | ✅ | _upsert_horse で投入 |
| breeder_cd, breeding_num, birthplace_name | ✅ | 同上 |
| sire_*dam_* （3代血統） | ✅ | 同上 |
| is_stub, created_at, updated_at | ✅ | 同上 |
| status | ⚠️ 未投入 | UM 以外（HS 等）または別仕様。設計書・init.sql にあり。現状未取得 |

---

## 8. courses

| カラム | 状態 | 備考 |
|--------|------|------|
| course_cd, track_cd, distance, modification_date, course_description | ✅ | _upsert_course で投入（CS から） |
| course_name, straight_distance, slope_max, rotation_direction, full_gate | ⚠️ 未投入 | 📄 設計では外部データで補完。etl-strategy の Phase 2 で UPDATE 想定 |

---

## 9. odds

| カラム | 状態 | 備考 |
|--------|------|------|
| race_id, odds_type, horse_number_1, horse_number_2, horse_number_3, horse_numbers | ✅ | _upsert_odds で投入（単勝・複勝・枠連・馬連・ワイド・馬単の確定値（事後情報）。O1 単複枠＋O2〜O4。O5/O6 は投入しない） |
| odds_value, odds_low, odds_high, popularity, created_at, updated_at | ✅ | 同上 |

---

## 10. odds_win_history

| カラム | 状態 | 備考 |
|--------|------|------|
| race_id, horse_numbers, odds_value, popularity, announcement_time, announcement_timestamp, race_date | ✅ | upsert_odds_win_history_batch で投入（O1 単勝のみ） |
| created_at, updated_at | ✅ | DEFAULT / ON CONFLICT |

---

## 11. payouts

| カラム | 状態 | 備考 |
|--------|------|------|
| race_id, payout_type, horse_numbers, payout_amount, popularity | ✅ | _upsert_payout で投入 |
| created_at, updated_at | ✅ | DEFAULT / ON CONFLICT |

---

## 12. ticket_counts

| カラム | 状態 | 備考 |
|--------|------|------|
| race_id, ticket_type, horse_numbers, ticket_count | ✅ | _upsert_ticket_count で投入（H1 のみ。H6 は投入しない） |
| created_at, updated_at | ✅ | DEFAULT / ON CONFLICT |

---

## 13. training_records

| カラム | 状態 | 備考 |
|--------|------|------|
| horse_cd, training_date, training_time, training_timestamp, training_center_type, course_type, track_direction | ✅ | _upsert_training_record で投入（HC, WC） |
| lap_times, furlong_4_time, lap_1_time, source_type | ✅ | 同上 |
| track_condition, evaluation_rank, training_comment, race_id | ⚠️ 未投入 | 設計・init にあり。パーサが返していればローダーに追加可能。現状未対応 |

---

## まとめ：未投入の主な要因と対応方針

1. **races**  
   - 事前・事後とも多くのカラムが未投入。**parse_race_record が RACE_INFO の一部のみ**返しているため。  
   - 対応: RA 構造体（RACE_JYOKEN, TENKO_BABA_INFO 等）をパーサで拡張し、_upsert_race の引数と INSERT/UPDATE に追加する。

2. **race_entries**  
   - **SE パーサは多くの項目を返しているが、ローダーが params と INSERT/UPDATE に含めていない**（horse_age, breed_cd, coat_color_cd, clothing_info, blinker, 事後情報の多く）。  
   - 対応: parse_se の戻り値をそのまま使う形で、params と INSERT/UPDATE に不足カラムを追加する。  
   - track_cd, distance, track_condition_cd は races 投入後に race_entries へ同期する処理を追加する。

3. **courses**  
   - course_name, straight_distance 等は設計上「外部データで補完」。現行 ETL では未実装でよい。

4. **horses**  
   - status, sale_* は UM 以外（HS 等）または別仕様。必要なら別レコードのパース・投入を追加する。

5. **training_records**  
   - track_condition, evaluation_rank, training_comment, race_id はパーサで取れていればローダーに追加可能。

6. **派生フィールド**  
   - interval_days は実装済み。post_speed_figure, post_pace_position_4c_ratio は ml-features のバッチ計算として別途実装する想定でよい。

上記を踏まえ、**「設計書の全カラムを取得できる実装」にするには、少なくとも (1) races のパーサ・ローダー拡張、(2) race_entries の SE 由来カラムの全量投入、(3) 必要に応じた冗長フィールド同期** の実装が必要である。

---

## 関連ドキュメント

- [40-etl-overview.md](40-etl-overview.md): ETL概要
- [41-etl-records.md](41-etl-records.md): JV-Dataレコード種別と処理方法
- [11-tables-races.md](11-tables-races.md): レース系テーブル定義
- [10-tables-master.md](10-tables-master.md): マスタテーブル定義
