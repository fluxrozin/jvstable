"""レース・出走馬の UPSERT とフラッシュ."""

import json
import logging
from typing import Any, Dict, List, Optional

from sqlalchemy import text
from sqlalchemy.engine import Engine

from jvstable.loaders import _common as loaders_common
from jvstable.loaders import masters as loaders_masters

logger = logging.getLogger(__name__)

Conn = Any


def minimal_race_data_from_se(se: Dict[str, Any]) -> Dict[str, Any]:
    """SE の race_id 辞書から build_race_context で扱える最小の race_data を返す（RA が先に来ない場合用）。"""
    race_id_dict = se.get("race_id")
    if not race_id_dict:
        return {}
    return {"race_id": dict(race_id_dict), "race_info": {}}


def build_race_context(
    race_data: Dict[str, Any],
) -> Optional[
    tuple[
        str,
        str,
        str,
        int,
        Optional[str],
        Optional[str],
        Optional[str],
        Optional[str],
        Optional[str],
    ]
]:
    """
    RA パース結果から race_id, race_date, course_cd, race_number と race 用フィールドを組み立てる.

    Returns:
        (race_id, race_date, course_cd, race_number, weekday_cd, race_name, race_name_sub, race_name_short_10, race_name_short_6) または None
    """
    race_id_data = race_data.get("race_id", {})
    year = race_id_data.get("year", "")
    month_day = race_id_data.get("month_day", "")
    jyo_cd = race_id_data.get("jyo_cd", "")
    kaiji = race_id_data.get("kaiji", "").zfill(2)
    nichiji = race_id_data.get("nichiji", "").zfill(2)
    race_num = race_id_data.get("race_num", "").zfill(2)
    if not all([year, month_day, jyo_cd, kaiji, nichiji, race_num]):
        return None
    race_id = f"{year}{jyo_cd}{kaiji}{nichiji}{race_num}"
    if len(race_id) != 12:
        return None
    date_str = f"{year}{month_day}"
    if len(date_str) != 8:
        return None
    race_date = f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:8]}"
    try:
        race_number = int(race_num) if race_num.isdigit() else 0
    except (ValueError, TypeError):
        race_number = 0
    if race_number < 1 or race_number > 12:
        return None
    race_info_data = race_data.get("race_info", {})
    weekday_cd = race_info_data.get("youbi_cd") or None
    race_name = (race_info_data.get("hondai") or "").strip() or None
    race_name_sub = (race_info_data.get("fukudai") or "").strip() or None
    race_name_short_10 = (race_info_data.get("ryakusyo10") or "").strip() or None
    race_name_short_6 = (race_info_data.get("ryakusyo6") or "").strip() or None
    return (
        race_id,
        race_date,
        jyo_cd,
        race_number,
        weekday_cd,
        race_name,
        race_name_sub,
        race_name_short_10,
        race_name_short_6,
    )


def sync_race_entries_redundant(conn: Conn, race_id: str) -> None:
    """races の track_cd, distance, track_condition_cd を当該 race_entries に冗長同期する。"""
    conn.execute(
        text("""
            UPDATE race_entries e SET
                track_cd = r.track_cd,
                distance = r.distance,
                track_condition_cd = r.track_condition_cd,
                updated_at = CURRENT_TIMESTAMP
            FROM races r
            WHERE r.race_id = e.race_id AND e.race_id = :race_id
        """),
        {"race_id": race_id},
    )


def upsert_race(
    conn: Conn,
    *,
    race_id: str,
    date: str,
    course_cd: str,
    kai: str,
    nichi: str,
    race_number: int,
    data_kubun: Optional[str] = None,
    weekday_cd: Optional[str] = None,
    race_name: Optional[str] = None,
    race_name_sub: Optional[str] = None,
    race_name_bracket: Optional[str] = None,
    race_name_eng: Optional[str] = None,
    race_name_sub_eng: Optional[str] = None,
    race_name_bracket_eng: Optional[str] = None,
    race_name_short_10: Optional[str] = None,
    race_name_short_6: Optional[str] = None,
    race_name_short_3: Optional[str] = None,
    race_type: Optional[str] = None,
    qualification_cd: Optional[str] = None,
    weight_class_cd: Optional[str] = None,
    condition_codes: Optional[Any] = None,
    graded_race_info: Optional[Any] = None,
    grade_cd: Optional[str] = None,
    grade_cd_before: Optional[str] = None,
    race_class_cd: Optional[str] = None,
    distance: Optional[int] = None,
    track_cd: Optional[str] = None,
    course_type_cd: Optional[str] = None,
    condition_name: Optional[str] = None,
    distance_before: Optional[int] = None,
    track_cd_before: Optional[str] = None,
    course_type_cd_before: Optional[str] = None,
    start_time: Optional[str] = None,
    start_time_before: Optional[str] = None,
    entry_count: Optional[int] = None,
    starter_count: Optional[int] = None,
    weather_cd: Optional[str] = None,
    track_condition_cd: Optional[str] = None,
    track_moisture: Optional[str] = None,
    post_finisher_count: Optional[int] = None,
    post_lap_time: Optional[Any] = None,
    post_steeplechase_mile_time: Optional[str] = None,
    post_first_3f_time: Optional[str] = None,
    post_first_4f_time: Optional[str] = None,
    post_last_3f_time: Optional[str] = None,
    post_last_4f_time: Optional[str] = None,
    post_prize_money: Optional[Any] = None,
    post_prize_money_before: Optional[Any] = None,
    post_prize_money_additional: Optional[Any] = None,
    post_prize_money_additional_before: Optional[Any] = None,
    post_corner_info: Optional[Any] = None,
    post_record_update_type: Optional[str] = None,
) -> None:
    """races テーブルに UPSERT（設計書スキーマに準拠）。JV-Data RA から取得可能な全カラムを投入する。"""
    graded_json = json.dumps(graded_race_info) if graded_race_info is not None else None
    condition_codes_json = (
        json.dumps(condition_codes) if condition_codes is not None else None
    )
    prize_json = json.dumps(post_prize_money) if post_prize_money is not None else None
    prize_before_json = (
        json.dumps(post_prize_money_before)
        if post_prize_money_before is not None
        else None
    )
    prize_add_json = (
        json.dumps(post_prize_money_additional)
        if post_prize_money_additional is not None
        else None
    )
    prize_add_before_json = (
        json.dumps(post_prize_money_additional_before)
        if post_prize_money_additional_before is not None
        else None
    )
    corner_json = json.dumps(post_corner_info) if post_corner_info is not None else None
    post_lap_time_arr: Optional[str] = None
    if post_lap_time is not None and isinstance(post_lap_time, list):
        valid = [x for x in post_lap_time if x is not None]
        if valid:
            post_lap_time_arr = "{" + ",".join(str(x) for x in valid) + "}"
    conn.execute(
        text("""
            INSERT INTO races (
                race_id, date, course_cd, kai, nichi, race_number,
                data_kubun, weekday_cd, race_name, race_name_sub, race_name_bracket,
                race_name_eng, race_name_sub_eng, race_name_bracket_eng,
                race_name_short_10, race_name_short_6, race_name_short_3, race_type,
                qualification_cd, weight_class_cd, condition_codes, graded_race_info,
                grade_cd, grade_cd_before, race_class_cd,
                distance, track_cd, course_type_cd, condition_name,
                distance_before, track_cd_before, course_type_cd_before,
                start_time, start_time_before,
                entry_count, starter_count, weather_cd, track_condition_cd, track_moisture,
                post_finisher_count, post_lap_time, post_steeplechase_mile_time,
                post_first_3f_time, post_first_4f_time, post_last_3f_time, post_last_4f_time,
                post_prize_money, post_prize_money_before, post_prize_money_additional, post_prize_money_additional_before,
                post_corner_info, post_record_update_type
            ) VALUES (
                :race_id, :date, :course_cd, :kai, :nichi, :race_number,
                :data_kubun, :weekday_cd, :race_name, :race_name_sub, :race_name_bracket,
                :race_name_eng, :race_name_sub_eng, :race_name_bracket_eng,
                :race_name_short_10, :race_name_short_6, :race_name_short_3, :race_type,
                :qualification_cd, :weight_class_cd, CAST(:condition_codes AS jsonb), CAST(:graded_race_info AS jsonb),
                :grade_cd, :grade_cd_before, :race_class_cd,
                :distance, :track_cd, :course_type_cd, :condition_name,
                :distance_before, :track_cd_before, :course_type_cd_before,
                :start_time, :start_time_before,
                :entry_count, :starter_count, :weather_cd, :track_condition_cd, :track_moisture,
                :post_finisher_count, CAST(:post_lap_time AS numeric[]), :post_steeplechase_mile_time,
                :post_first_3f_time, :post_first_4f_time, :post_last_3f_time, :post_last_4f_time,
                CAST(:post_prize_money AS jsonb), CAST(:post_prize_money_before AS jsonb),
                CAST(:post_prize_money_additional AS jsonb), CAST(:post_prize_money_additional_before AS jsonb),
                CAST(:post_corner_info AS jsonb), :post_record_update_type
            )
            ON CONFLICT (race_id) DO UPDATE SET
                data_kubun = COALESCE(EXCLUDED.data_kubun, races.data_kubun),
                weekday_cd = COALESCE(EXCLUDED.weekday_cd, races.weekday_cd),
                race_name = COALESCE(EXCLUDED.race_name, races.race_name),
                race_name_sub = COALESCE(EXCLUDED.race_name_sub, races.race_name_sub),
                race_name_bracket = COALESCE(EXCLUDED.race_name_bracket, races.race_name_bracket),
                race_name_eng = COALESCE(EXCLUDED.race_name_eng, races.race_name_eng),
                race_name_sub_eng = COALESCE(EXCLUDED.race_name_sub_eng, races.race_name_sub_eng),
                race_name_bracket_eng = COALESCE(EXCLUDED.race_name_bracket_eng, races.race_name_bracket_eng),
                race_name_short_10 = COALESCE(EXCLUDED.race_name_short_10, races.race_name_short_10),
                race_name_short_6 = COALESCE(EXCLUDED.race_name_short_6, races.race_name_short_6),
                race_name_short_3 = COALESCE(EXCLUDED.race_name_short_3, races.race_name_short_3),
                race_type = COALESCE(EXCLUDED.race_type, races.race_type),
                qualification_cd = COALESCE(EXCLUDED.qualification_cd, races.qualification_cd),
                weight_class_cd = COALESCE(EXCLUDED.weight_class_cd, races.weight_class_cd),
                condition_codes = COALESCE(EXCLUDED.condition_codes, races.condition_codes),
                graded_race_info = COALESCE(EXCLUDED.graded_race_info, races.graded_race_info),
                grade_cd = COALESCE(EXCLUDED.grade_cd, races.grade_cd),
                grade_cd_before = COALESCE(EXCLUDED.grade_cd_before, races.grade_cd_before),
                race_class_cd = COALESCE(EXCLUDED.race_class_cd, races.race_class_cd),
                distance = COALESCE(EXCLUDED.distance, races.distance),
                track_cd = COALESCE(EXCLUDED.track_cd, races.track_cd),
                course_type_cd = COALESCE(EXCLUDED.course_type_cd, races.course_type_cd),
                condition_name = COALESCE(EXCLUDED.condition_name, races.condition_name),
                distance_before = COALESCE(EXCLUDED.distance_before, races.distance_before),
                track_cd_before = COALESCE(EXCLUDED.track_cd_before, races.track_cd_before),
                course_type_cd_before = COALESCE(EXCLUDED.course_type_cd_before, races.course_type_cd_before),
                start_time = COALESCE(EXCLUDED.start_time, races.start_time),
                start_time_before = COALESCE(EXCLUDED.start_time_before, races.start_time_before),
                entry_count = COALESCE(EXCLUDED.entry_count, races.entry_count),
                starter_count = COALESCE(EXCLUDED.starter_count, races.starter_count),
                weather_cd = COALESCE(EXCLUDED.weather_cd, races.weather_cd),
                track_condition_cd = COALESCE(EXCLUDED.track_condition_cd, races.track_condition_cd),
                track_moisture = COALESCE(EXCLUDED.track_moisture, races.track_moisture),
                post_finisher_count = COALESCE(EXCLUDED.post_finisher_count, races.post_finisher_count),
                post_lap_time = COALESCE(EXCLUDED.post_lap_time, races.post_lap_time),
                post_steeplechase_mile_time = COALESCE(EXCLUDED.post_steeplechase_mile_time, races.post_steeplechase_mile_time),
                post_first_3f_time = COALESCE(EXCLUDED.post_first_3f_time, races.post_first_3f_time),
                post_first_4f_time = COALESCE(EXCLUDED.post_first_4f_time, races.post_first_4f_time),
                post_last_3f_time = COALESCE(EXCLUDED.post_last_3f_time, races.post_last_3f_time),
                post_last_4f_time = COALESCE(EXCLUDED.post_last_4f_time, races.post_last_4f_time),
                post_prize_money = COALESCE(EXCLUDED.post_prize_money, races.post_prize_money),
                post_prize_money_before = COALESCE(EXCLUDED.post_prize_money_before, races.post_prize_money_before),
                post_prize_money_additional = COALESCE(EXCLUDED.post_prize_money_additional, races.post_prize_money_additional),
                post_prize_money_additional_before = COALESCE(EXCLUDED.post_prize_money_additional_before, races.post_prize_money_additional_before),
                post_corner_info = COALESCE(EXCLUDED.post_corner_info, races.post_corner_info),
                post_record_update_type = COALESCE(EXCLUDED.post_record_update_type, races.post_record_update_type),
                updated_at = CURRENT_TIMESTAMP
        """),
        {
            "race_id": race_id,
            "date": date,
            "course_cd": course_cd,
            "kai": kai,
            "nichi": nichi,
            "race_number": race_number,
            "data_kubun": data_kubun,
            "weekday_cd": weekday_cd,
            "race_name": race_name,
            "race_name_sub": race_name_sub,
            "race_name_bracket": race_name_bracket,
            "race_name_eng": race_name_eng,
            "race_name_sub_eng": race_name_sub_eng,
            "race_name_bracket_eng": race_name_bracket_eng,
            "race_name_short_10": race_name_short_10,
            "race_name_short_6": race_name_short_6,
            "race_name_short_3": race_name_short_3,
            "race_type": race_type,
            "qualification_cd": qualification_cd,
            "weight_class_cd": weight_class_cd,
            "condition_codes": condition_codes_json,
            "graded_race_info": graded_json,
            "grade_cd": grade_cd,
            "grade_cd_before": grade_cd_before,
            "race_class_cd": race_class_cd,
            "distance": distance,
            "track_cd": track_cd,
            "course_type_cd": course_type_cd,
            "condition_name": condition_name,
            "distance_before": distance_before,
            "track_cd_before": track_cd_before,
            "course_type_cd_before": course_type_cd_before,
            "start_time": start_time,
            "start_time_before": start_time_before,
            "entry_count": entry_count,
            "starter_count": starter_count,
            "weather_cd": weather_cd,
            "track_condition_cd": track_condition_cd,
            "track_moisture": track_moisture,
            "post_finisher_count": post_finisher_count,
            "post_lap_time": post_lap_time_arr,
            "post_steeplechase_mile_time": post_steeplechase_mile_time,
            "post_first_3f_time": post_first_3f_time,
            "post_first_4f_time": post_first_4f_time,
            "post_last_3f_time": post_last_3f_time,
            "post_last_4f_time": post_last_4f_time,
            "post_prize_money": prize_json,
            "post_prize_money_before": prize_before_json,
            "post_prize_money_additional": prize_add_json,
            "post_prize_money_additional_before": prize_add_before_json,
            "post_corner_info": corner_json,
            "post_record_update_type": post_record_update_type,
        },
    )


def upsert_race_entry(
    conn: Conn,
    race_id: str,
    race_date: str,
    course_cd: str,
    se: Dict[str, Any],
) -> None:
    """race_entries に UPSERT。馬番未定（0）は仮登録（horse_number=NULL）し、確定後に上書きする。"""
    horse_cd = se.get("horse_cd")
    if not horse_cd:
        logger.warning("race_entry: horse_cd が不足")
        return
    raw_horse_number = se.get("horse_number")
    try:
        hn = int(raw_horse_number) if raw_horse_number is not None else 0
    except (TypeError, ValueError):
        hn = 0
    is_tentative = hn < 1 or hn > 18
    horse_number_for_db: Optional[int] = None if is_tentative else hn
    jockey_cd = se.get("jockey_cd")
    trainer_cd = se.get("trainer_cd")
    jockey_name = None
    if jockey_cd:
        row = conn.execute(
            text("SELECT jockey_name FROM jockeys WHERE jockey_cd = :cd"),
            {"cd": jockey_cd},
        ).fetchone()
        if row:
            jockey_name = row[0]
    trainer_name = None
    if trainer_cd:
        row = conn.execute(
            text("SELECT trainer_name FROM trainers WHERE trainer_cd = :cd"),
            {"cd": trainer_cd},
        ).fetchone()
        if row:
            trainer_name = row[0]
    impost_weight = se.get("impost_weight")
    if impost_weight is not None and isinstance(impost_weight, str):
        try:
            impost_weight = float(impost_weight)
        except ValueError:
            impost_weight = None
    if impost_weight is not None:
        if impost_weight >= 1000:
            impost_weight = round(impost_weight / 100.0, 1)
        elif impost_weight >= 100:
            impost_weight = round(impost_weight / 10.0, 1)
        if impost_weight < 40.0 or impost_weight > 80.0:
            impost_weight = max(40.0, min(80.0, impost_weight))
    odds = loaders_common.odds_from_jv_data(se.get("odds"))
    post_prize = se.get("post_prize_money")
    if post_prize is not None and isinstance(post_prize, str):
        try:
            post_prize = int(post_prize) * 100
        except ValueError:
            post_prize = None
    elif post_prize is not None and isinstance(post_prize, int):
        post_prize = post_prize * 100
    post_final_position = se.get("post_final_position")
    if post_final_position is not None:
        try:
            p = int(post_final_position)
            if p < 1 or p > 18:
                post_final_position = None
            else:
                post_final_position = p
        except (TypeError, ValueError):
            post_final_position = None
    bracket_number = se.get("bracket_number")
    if bracket_number is not None:
        try:
            bn = int(bracket_number)
            if bn < 1 or bn > 8:
                bracket_number = None
            else:
                bracket_number = bn
        except (TypeError, ValueError):
            bracket_number = None
    impost_weight_before_raw = se.get("impost_weight_before")
    impost_weight_before_val: Optional[float] = None
    if impost_weight_before_raw is not None:
        try:
            v = (
                float(impost_weight_before_raw)
                if isinstance(impost_weight_before_raw, str)
                else float(impost_weight_before_raw)
            )
            if v >= 1000:
                v = round(v / 100.0, 1)
            elif v >= 100:
                v = round(v / 10.0, 1)
            if 40.0 <= v <= 80.0:
                impost_weight_before_val = v
        except (TypeError, ValueError):
            pass
    post_prize_add = se.get("post_prize_money_additional")
    if post_prize_add is not None and isinstance(post_prize_add, str):
        try:
            post_prize_add = int(post_prize_add) * 100
        except ValueError:
            post_prize_add = None
    elif post_prize_add is not None and isinstance(post_prize_add, int):
        post_prize_add = post_prize_add * 100
    post_last_3f = se.get("post_last_3f_time")
    if post_last_3f is not None and isinstance(post_last_3f, str):
        try:
            post_last_3f = round(float(post_last_3f), 1)
        except ValueError:
            post_last_3f = None
    post_last_4f = se.get("post_last_4f_time")
    if post_last_4f is not None and isinstance(post_last_4f, str):
        try:
            post_last_4f = round(float(post_last_4f), 1)
        except ValueError:
            post_last_4f = None
    post_dead_count = se.get("post_dead_heat_count")
    post_is_dead_heat = (
        post_dead_count is not None
        and isinstance(post_dead_count, int)
        and post_dead_count > 0
    )
    body_weight = se.get("body_weight")
    # DB制約 chk_body_weight: NULL または 300〜700。JV-Data の未発表(0等)は NULL に正規化する
    if body_weight is not None and (
        not isinstance(body_weight, int) or body_weight < 300 or body_weight > 700
    ):
        body_weight = None
    weight_diff_sign = se.get("weight_diff_sign")
    weight_diff = se.get("weight_diff")
    post_winner_info = se.get("post_winner_info")
    post_winner_info_json = (
        json.dumps(post_winner_info) if post_winner_info is not None else None
    )
    post_winner_horse_cd = se.get("post_winner_horse_cd")
    post_time_diff_sec = se.get("post_time_diff_sec")
    post_record_update_type = se.get("post_record_update_type")
    dm_type = se.get("dm_type")
    dm_time = se.get("dm_time")
    dm_rank = se.get("dm_rank")
    dm_error_plus = se.get("dm_error_plus")
    dm_error_minus = se.get("dm_error_minus")
    running_style_type = se.get("running_style_type")
    data_kubun = se.get("data_kubun")
    params = {
        "race_id": race_id,
        "horse_cd": horse_cd,
        "race_date": race_date,
        "course_cd": course_cd,
        "data_kubun": data_kubun,
        "bracket_number": bracket_number,
        "horse_number": horse_number_for_db,
        "horse_name": se.get("horse_name"),
        "horse_sex_cd": se.get("horse_sex_cd"),
        "horse_age": se.get("horse_age"),
        "breed_cd": se.get("breed_cd"),
        "coat_color_cd": se.get("coat_color_cd"),
        "horse_sign_cd": se.get("horse_sign_cd"),
        "belonging_cd": se.get("belonging_cd"),
        "jockey_cd": jockey_cd,
        "jockey_name": jockey_name,
        "jockey_short_name": se.get("jockey_short_name"),
        "apprentice_cd": se.get("apprentice_cd"),
        "apprentice_cd_before": se.get("apprentice_cd_before"),
        "jockey_cd_before": se.get("jockey_cd_before"),
        "jockey_name_before": se.get("jockey_name_before"),
        "trainer_cd": trainer_cd,
        "trainer_name": trainer_name,
        "trainer_short_name": se.get("trainer_short_name"),
        "owner_cd": se.get("owner_cd"),
        "owner_name": se.get("owner_name"),
        "clothing_info": se.get("clothing_info"),
        "blinker": se.get("blinker"),
        "impost_weight": impost_weight,
        "impost_weight_before": impost_weight_before_val,
        "body_weight": body_weight,
        "weight_diff_sign": weight_diff_sign,
        "weight_diff": weight_diff,
        "odds": odds,
        "popularity": se.get("popularity"),
        "exception_cd": se.get("exception_cd") or "0",
        "post_finish_order": se.get("post_finish_order"),
        "post_final_position": post_final_position,
        "post_is_dead_heat": post_is_dead_heat,
        "post_dead_heat_type": se.get("post_dead_heat_type"),
        "post_dead_heat_count": se.get("post_dead_heat_count"),
        "post_time": se.get("post_time"),
        "post_margin_cd": se.get("post_margin_cd"),
        "post_margin_plus_cd": se.get("post_margin_plus_cd"),
        "post_margin_plus_plus_cd": se.get("post_margin_plus_plus_cd"),
        "post_position_1c": se.get("post_position_1c"),
        "post_position_2c": se.get("post_position_2c"),
        "post_position_3c": se.get("post_position_3c"),
        "post_position_4c": se.get("post_position_4c"),
        "post_prize_money": post_prize,
        "post_prize_money_additional": post_prize_add,
        "post_last_3f_time": post_last_3f,
        "post_last_4f_time": post_last_4f,
        "post_winner_info": post_winner_info_json,
        "post_winner_horse_cd": post_winner_horse_cd,
        "post_time_diff_sec": post_time_diff_sec,
        "post_record_update_type": post_record_update_type,
        "dm_type": dm_type,
        "dm_time": dm_time,
        "dm_rank": dm_rank,
        "dm_error_plus": dm_error_plus,
        "dm_error_minus": dm_error_minus,
        "running_style_type": running_style_type,
    }
    if is_tentative:
        result = conn.execute(
            text("""
                UPDATE race_entries SET
                    data_kubun = :data_kubun,
                    bracket_number = :bracket_number,
                    horse_name = :horse_name,
                    horse_sex_cd = :horse_sex_cd,
                    horse_age = :horse_age,
                    breed_cd = :breed_cd,
                    coat_color_cd = :coat_color_cd,
                    horse_sign_cd = :horse_sign_cd,
                    belonging_cd = :belonging_cd,
                    jockey_cd = :jockey_cd,
                    jockey_name = :jockey_name,
                    jockey_short_name = :jockey_short_name,
                    apprentice_cd = :apprentice_cd,
                    apprentice_cd_before = :apprentice_cd_before,
                    jockey_cd_before = :jockey_cd_before,
                    jockey_name_before = :jockey_name_before,
                    trainer_cd = :trainer_cd,
                    trainer_name = :trainer_name,
                    trainer_short_name = :trainer_short_name,
                    owner_cd = :owner_cd,
                    owner_name = :owner_name,
                    clothing_info = :clothing_info,
                    blinker = :blinker,
                    impost_weight = :impost_weight,
                    impost_weight_before = :impost_weight_before,
                    body_weight = :body_weight,
                    weight_diff_sign = :weight_diff_sign,
                    weight_diff = :weight_diff,
                    odds = :odds,
                    popularity = :popularity,
                    exception_cd = :exception_cd,
                    post_finish_order = :post_finish_order,
                    post_final_position = :post_final_position,
                    post_is_dead_heat = :post_is_dead_heat,
                    post_dead_heat_type = :post_dead_heat_type,
                    post_dead_heat_count = :post_dead_heat_count,
                    post_time = :post_time,
                    post_margin_cd = :post_margin_cd,
                    post_margin_plus_cd = :post_margin_plus_cd,
                    post_margin_plus_plus_cd = :post_margin_plus_plus_cd,
                    post_position_1c = :post_position_1c,
                    post_position_2c = :post_position_2c,
                    post_position_3c = :post_position_3c,
                    post_position_4c = :post_position_4c,
                    post_prize_money = :post_prize_money,
                    post_prize_money_additional = :post_prize_money_additional,
                    post_last_3f_time = :post_last_3f_time,
                    post_last_4f_time = :post_last_4f_time,
                    post_winner_info = CAST(:post_winner_info AS jsonb),
                    post_winner_horse_cd = :post_winner_horse_cd,
                    post_time_diff_sec = :post_time_diff_sec,
                    post_record_update_type = :post_record_update_type,
                    dm_type = :dm_type,
                    dm_time = :dm_time,
                    dm_rank = :dm_rank,
                    dm_error_plus = :dm_error_plus,
                    dm_error_minus = :dm_error_minus,
                    running_style_type = :running_style_type,
                    updated_at = CURRENT_TIMESTAMP
                WHERE race_id = :race_id AND horse_cd = :horse_cd AND race_date = :race_date
                  AND horse_number IS NULL
            """),
            params,
        )
        if result.rowcount and result.rowcount > 0:
            return
        conn.execute(
            text("""
                INSERT INTO race_entries (
                    race_id, horse_cd, race_date, course_cd, data_kubun, bracket_number, horse_number,
                    horse_name, horse_sex_cd, horse_age, breed_cd, coat_color_cd, horse_sign_cd, belonging_cd,
                    jockey_cd, jockey_name, jockey_short_name,
                    apprentice_cd, apprentice_cd_before, jockey_cd_before, jockey_name_before,
                    trainer_cd, trainer_name, trainer_short_name, owner_cd, owner_name,
                    clothing_info, blinker, impost_weight, impost_weight_before,
                    body_weight, weight_diff_sign, weight_diff,
                    odds, popularity, exception_cd,
                    post_finish_order, post_final_position, post_is_dead_heat, post_dead_heat_type, post_dead_heat_count,
                    post_time, post_margin_cd, post_margin_plus_cd, post_margin_plus_plus_cd,
                    post_position_1c, post_position_2c, post_position_3c, post_position_4c,
                    post_prize_money, post_prize_money_additional, post_last_3f_time, post_last_4f_time,
                    post_winner_info, post_winner_horse_cd, post_time_diff_sec, post_record_update_type,
                    dm_type, dm_time, dm_rank, dm_error_plus, dm_error_minus, running_style_type
                ) VALUES (
                    :race_id, :horse_cd, :race_date, :course_cd, :data_kubun, :bracket_number, NULL,
                    :horse_name, :horse_sex_cd, :horse_age, :breed_cd, :coat_color_cd, :horse_sign_cd, :belonging_cd,
                    :jockey_cd, :jockey_name, :jockey_short_name,
                    :apprentice_cd, :apprentice_cd_before, :jockey_cd_before, :jockey_name_before,
                    :trainer_cd, :trainer_name, :trainer_short_name, :owner_cd, :owner_name,
                    :clothing_info, :blinker, :impost_weight, :impost_weight_before,
                    :body_weight, :weight_diff_sign, :weight_diff,
                    :odds, :popularity, :exception_cd,
                    :post_finish_order, :post_final_position, :post_is_dead_heat, :post_dead_heat_type, :post_dead_heat_count,
                    :post_time, :post_margin_cd, :post_margin_plus_cd, :post_margin_plus_plus_cd,
                    :post_position_1c, :post_position_2c, :post_position_3c, :post_position_4c,
                    :post_prize_money, :post_prize_money_additional, :post_last_3f_time, :post_last_4f_time,
                    CAST(:post_winner_info AS jsonb), :post_winner_horse_cd, :post_time_diff_sec, :post_record_update_type,
                    :dm_type, :dm_time, :dm_rank, :dm_error_plus, :dm_error_minus, :running_style_type
                )
            """),
            params,
        )
    else:
        result = conn.execute(
            text("""
                UPDATE race_entries SET
                    data_kubun = :data_kubun,
                    bracket_number = :bracket_number,
                    horse_number = :horse_number,
                    horse_name = :horse_name,
                    horse_sex_cd = :horse_sex_cd,
                    horse_age = :horse_age,
                    breed_cd = :breed_cd,
                    coat_color_cd = :coat_color_cd,
                    horse_sign_cd = :horse_sign_cd,
                    belonging_cd = :belonging_cd,
                    jockey_cd = :jockey_cd,
                    jockey_name = :jockey_name,
                    jockey_short_name = :jockey_short_name,
                    apprentice_cd = :apprentice_cd,
                    apprentice_cd_before = :apprentice_cd_before,
                    jockey_cd_before = :jockey_cd_before,
                    jockey_name_before = :jockey_name_before,
                    trainer_cd = :trainer_cd,
                    trainer_name = :trainer_name,
                    trainer_short_name = :trainer_short_name,
                    owner_cd = :owner_cd,
                    owner_name = :owner_name,
                    clothing_info = :clothing_info,
                    blinker = :blinker,
                    impost_weight = :impost_weight,
                    impost_weight_before = :impost_weight_before,
                    body_weight = :body_weight,
                    weight_diff_sign = :weight_diff_sign,
                    weight_diff = :weight_diff,
                    odds = :odds,
                    popularity = :popularity,
                    exception_cd = :exception_cd,
                    post_finish_order = :post_finish_order,
                    post_final_position = :post_final_position,
                    post_is_dead_heat = :post_is_dead_heat,
                    post_dead_heat_type = :post_dead_heat_type,
                    post_dead_heat_count = :post_dead_heat_count,
                    post_time = :post_time,
                    post_margin_cd = :post_margin_cd,
                    post_margin_plus_cd = :post_margin_plus_cd,
                    post_margin_plus_plus_cd = :post_margin_plus_plus_cd,
                    post_position_1c = :post_position_1c,
                    post_position_2c = :post_position_2c,
                    post_position_3c = :post_position_3c,
                    post_position_4c = :post_position_4c,
                    post_prize_money = :post_prize_money,
                    post_prize_money_additional = :post_prize_money_additional,
                    post_last_3f_time = :post_last_3f_time,
                    post_last_4f_time = :post_last_4f_time,
                    post_winner_info = CAST(:post_winner_info AS jsonb),
                    post_winner_horse_cd = :post_winner_horse_cd,
                    post_time_diff_sec = :post_time_diff_sec,
                    post_record_update_type = :post_record_update_type,
                    dm_type = :dm_type,
                    dm_time = :dm_time,
                    dm_rank = :dm_rank,
                    dm_error_plus = :dm_error_plus,
                    dm_error_minus = :dm_error_minus,
                    running_style_type = :running_style_type,
                    updated_at = CURRENT_TIMESTAMP
                WHERE race_id = :race_id AND horse_cd = :horse_cd AND race_date = :race_date
                  AND horse_number IS NULL
            """),
            params,
        )
        if result.rowcount and result.rowcount > 0:
            return
        conn.execute(
            text("""
                INSERT INTO race_entries (
                    race_id, horse_cd, race_date, course_cd, data_kubun, bracket_number, horse_number,
                    horse_name, horse_sex_cd, horse_age, breed_cd, coat_color_cd, horse_sign_cd, belonging_cd,
                    jockey_cd, jockey_name, jockey_short_name,
                    apprentice_cd, apprentice_cd_before, jockey_cd_before, jockey_name_before,
                    trainer_cd, trainer_name, trainer_short_name, owner_cd, owner_name,
                    clothing_info, blinker, impost_weight, impost_weight_before,
                    body_weight, weight_diff_sign, weight_diff,
                    odds, popularity, exception_cd,
                    post_finish_order, post_final_position, post_is_dead_heat, post_dead_heat_type, post_dead_heat_count,
                    post_time, post_margin_cd, post_margin_plus_cd, post_margin_plus_plus_cd,
                    post_position_1c, post_position_2c, post_position_3c, post_position_4c,
                    post_prize_money, post_prize_money_additional, post_last_3f_time, post_last_4f_time,
                    post_winner_info, post_winner_horse_cd, post_time_diff_sec, post_record_update_type,
                    dm_type, dm_time, dm_rank, dm_error_plus, dm_error_minus, running_style_type
                ) VALUES (
                    :race_id, :horse_cd, :race_date, :course_cd, :data_kubun, :bracket_number, :horse_number,
                    :horse_name, :horse_sex_cd, :horse_age, :breed_cd, :coat_color_cd, :horse_sign_cd, :belonging_cd,
                    :jockey_cd, :jockey_name, :jockey_short_name,
                    :apprentice_cd, :apprentice_cd_before, :jockey_cd_before, :jockey_name_before,
                    :trainer_cd, :trainer_name, :trainer_short_name, :owner_cd, :owner_name,
                    :clothing_info, :blinker, :impost_weight, :impost_weight_before,
                    :body_weight, :weight_diff_sign, :weight_diff,
                    :odds, :popularity, :exception_cd,
                    :post_finish_order, :post_final_position, :post_is_dead_heat, :post_dead_heat_type, :post_dead_heat_count,
                    :post_time, :post_margin_cd, :post_margin_plus_cd, :post_margin_plus_plus_cd,
                    :post_position_1c, :post_position_2c, :post_position_3c, :post_position_4c,
                    :post_prize_money, :post_prize_money_additional, :post_last_3f_time, :post_last_4f_time,
                    CAST(:post_winner_info AS jsonb), :post_winner_horse_cd, :post_time_diff_sec, :post_record_update_type,
                    :dm_type, :dm_time, :dm_rank, :dm_error_plus, :dm_error_minus, :running_style_type
                )
                ON CONFLICT (race_id, horse_number, race_date) DO UPDATE SET
                    data_kubun = EXCLUDED.data_kubun,
                    horse_name = EXCLUDED.horse_name,
                    horse_sex_cd = EXCLUDED.horse_sex_cd,
                    horse_age = EXCLUDED.horse_age,
                    breed_cd = EXCLUDED.breed_cd,
                    coat_color_cd = EXCLUDED.coat_color_cd,
                    horse_sign_cd = EXCLUDED.horse_sign_cd,
                    belonging_cd = EXCLUDED.belonging_cd,
                    jockey_cd = EXCLUDED.jockey_cd,
                    jockey_name = EXCLUDED.jockey_name,
                    jockey_short_name = EXCLUDED.jockey_short_name,
                    apprentice_cd = EXCLUDED.apprentice_cd,
                    apprentice_cd_before = EXCLUDED.apprentice_cd_before,
                    jockey_cd_before = EXCLUDED.jockey_cd_before,
                    jockey_name_before = EXCLUDED.jockey_name_before,
                    trainer_cd = EXCLUDED.trainer_cd,
                    trainer_name = EXCLUDED.trainer_name,
                    trainer_short_name = EXCLUDED.trainer_short_name,
                    owner_cd = EXCLUDED.owner_cd,
                    owner_name = EXCLUDED.owner_name,
                    clothing_info = EXCLUDED.clothing_info,
                    blinker = EXCLUDED.blinker,
                    impost_weight = EXCLUDED.impost_weight,
                    impost_weight_before = EXCLUDED.impost_weight_before,
                    body_weight = EXCLUDED.body_weight,
                    weight_diff_sign = EXCLUDED.weight_diff_sign,
                    weight_diff = EXCLUDED.weight_diff,
                    odds = EXCLUDED.odds,
                    popularity = EXCLUDED.popularity,
                    exception_cd = EXCLUDED.exception_cd,
                    post_finish_order = EXCLUDED.post_finish_order,
                    post_final_position = EXCLUDED.post_final_position,
                    post_is_dead_heat = EXCLUDED.post_is_dead_heat,
                    post_dead_heat_type = EXCLUDED.post_dead_heat_type,
                    post_dead_heat_count = EXCLUDED.post_dead_heat_count,
                    post_time = EXCLUDED.post_time,
                    post_margin_cd = EXCLUDED.post_margin_cd,
                    post_margin_plus_cd = EXCLUDED.post_margin_plus_cd,
                    post_margin_plus_plus_cd = EXCLUDED.post_margin_plus_plus_cd,
                    post_position_1c = EXCLUDED.post_position_1c,
                    post_position_2c = EXCLUDED.post_position_2c,
                    post_position_3c = EXCLUDED.post_position_3c,
                    post_position_4c = EXCLUDED.post_position_4c,
                    post_prize_money = EXCLUDED.post_prize_money,
                    post_prize_money_additional = EXCLUDED.post_prize_money_additional,
                    post_last_3f_time = EXCLUDED.post_last_3f_time,
                    post_last_4f_time = EXCLUDED.post_last_4f_time,
                    post_winner_info = EXCLUDED.post_winner_info,
                    post_winner_horse_cd = EXCLUDED.post_winner_horse_cd,
                    post_time_diff_sec = EXCLUDED.post_time_diff_sec,
                    post_record_update_type = EXCLUDED.post_record_update_type,
                    dm_type = EXCLUDED.dm_type,
                    dm_time = EXCLUDED.dm_time,
                    dm_rank = EXCLUDED.dm_rank,
                    dm_error_plus = EXCLUDED.dm_error_plus,
                    dm_error_minus = EXCLUDED.dm_error_minus,
                    running_style_type = EXCLUDED.running_style_type,
                    updated_at = CURRENT_TIMESTAMP
            """),
            params,
        )


def _race_info_strip(v: Any) -> Optional[str]:
    """race_info の文字列を strip して None 化。"""
    if v is None or not isinstance(v, str):
        return None
    s = v.strip()
    return s if s else None


def upsert_race_from_ra(engine: Engine, race_data: Dict[str, Any]) -> None:
    """RA パース結果で races を即時 UPSERT する。SE が先に来て minimal で races が作られた場合も、後から RA が来たときに full データに上書きされる。"""
    ctx = build_race_context(race_data)
    if ctx is None:
        return
    (
        race_id,
        race_date,
        course_cd,
        race_number,
        weekday_cd,
        race_name,
        race_name_sub,
        race_name_short_10,
        race_name_short_6,
    ) = ctx
    kai = race_data.get("race_id", {}).get("kaiji", "").zfill(2)
    nichi = race_data.get("race_id", {}).get("nichiji", "").zfill(2)
    ri = race_data.get("race_info", {})
    with engine.begin() as conn:
        upsert_race(
            conn,
            race_id=race_id,
            date=race_date,
            course_cd=course_cd,
            kai=kai,
            nichi=nichi,
            race_number=race_number,
            data_kubun=race_data.get("data_kubun") or None,
            weekday_cd=weekday_cd,
            race_name=race_name,
            race_name_sub=race_name_sub,
            race_name_bracket=_race_info_strip(ri.get("kakko")),
            race_name_eng=_race_info_strip(ri.get("hondai_eng")),
            race_name_sub_eng=_race_info_strip(ri.get("fukudai_eng")),
            race_name_bracket_eng=_race_info_strip(ri.get("kakko_eng")),
            race_name_short_10=race_name_short_10,
            race_name_short_6=race_name_short_6,
            race_name_short_3=_race_info_strip(ri.get("ryakusyo3")),
            race_type=_race_info_strip(ri.get("kubun")),
            qualification_cd=race_data.get("qualification_cd"),
            weight_class_cd=race_data.get("weight_class_cd"),
            condition_codes=race_data.get("condition_codes"),
            graded_race_info=race_data.get("graded_race_info"),
            grade_cd=loaders_common.normalize_grade_cd(race_data.get("grade_cd")),
            grade_cd_before=loaders_common.normalize_grade_cd(
                race_data.get("grade_cd_before")
            ),
            race_class_cd=race_data.get("race_class_cd"),
            distance=race_data.get("distance"),
            track_cd=race_data.get("track_cd"),
            course_type_cd=race_data.get("course_type_cd"),
            condition_name=race_data.get("condition_name"),
            distance_before=race_data.get("distance_before"),
            track_cd_before=race_data.get("track_cd_before"),
            course_type_cd_before=race_data.get("course_type_cd_before"),
            start_time=race_data.get("start_time"),
            start_time_before=race_data.get("start_time_before"),
            entry_count=race_data.get("entry_count"),
            starter_count=race_data.get("starter_count"),
            weather_cd=race_data.get("weather_cd"),
            track_condition_cd=race_data.get("track_condition_cd"),
            track_moisture=race_data.get("track_moisture"),
            post_finisher_count=race_data.get("post_finisher_count"),
            post_lap_time=race_data.get("post_lap_time"),
            post_steeplechase_mile_time=race_data.get("post_steeplechase_mile_time"),
            post_first_3f_time=race_data.get("post_first_3f_time"),
            post_first_4f_time=race_data.get("post_first_4f_time"),
            post_last_3f_time=race_data.get("post_last_3f_time"),
            post_last_4f_time=race_data.get("post_last_4f_time"),
            post_prize_money=race_data.get("post_prize_money"),
            post_prize_money_before=race_data.get("post_prize_money_before"),
            post_prize_money_additional=race_data.get("post_prize_money_additional"),
            post_prize_money_additional_before=race_data.get(
                "post_prize_money_additional_before"
            ),
            post_corner_info=race_data.get("post_corner_info"),
            post_record_update_type=race_data.get("post_record_update_type"),
        )


def flush_race_and_entries(
    engine: Engine,
    race_data: Dict[str, Any],
    se_list: List[Dict[str, Any]],
) -> None:
    """1 race_id につき 1 トランザクションで races と当該 race_entries をまとめてコミットする。"""
    ctx = build_race_context(race_data)
    if ctx is None:
        logger.warning("レースコンテキストが組み立てられませんでした（RA スキップ）")
        return
    (
        race_id,
        race_date,
        course_cd,
        race_number,
        weekday_cd,
        race_name,
        race_name_sub,
        race_name_short_10,
        race_name_short_6,
    ) = ctx
    try:
        kai = race_data.get("race_id", {}).get("kaiji", "").zfill(2)
        nichi = race_data.get("race_id", {}).get("nichiji", "").zfill(2)
        ri = race_data.get("race_info", {})
        with engine.begin() as conn:
            upsert_race(
                conn,
                race_id=race_id,
                date=race_date,
                course_cd=course_cd,
                kai=kai,
                nichi=nichi,
                race_number=race_number,
                data_kubun=race_data.get("data_kubun") or None,
                weekday_cd=weekday_cd,
                race_name=race_name,
                race_name_sub=race_name_sub,
                race_name_bracket=_race_info_strip(ri.get("kakko")),
                race_name_eng=_race_info_strip(ri.get("hondai_eng")),
                race_name_sub_eng=_race_info_strip(ri.get("fukudai_eng")),
                race_name_bracket_eng=_race_info_strip(ri.get("kakko_eng")),
                race_name_short_10=race_name_short_10,
                race_name_short_6=race_name_short_6,
                race_name_short_3=_race_info_strip(ri.get("ryakusyo3")),
                race_type=_race_info_strip(ri.get("kubun")),
                qualification_cd=race_data.get("qualification_cd"),
                weight_class_cd=race_data.get("weight_class_cd"),
                condition_codes=race_data.get("condition_codes"),
                graded_race_info=race_data.get("graded_race_info"),
                grade_cd=loaders_common.normalize_grade_cd(race_data.get("grade_cd")),
                grade_cd_before=loaders_common.normalize_grade_cd(
                    race_data.get("grade_cd_before")
                ),
                race_class_cd=race_data.get("race_class_cd"),
                distance=race_data.get("distance"),
                track_cd=race_data.get("track_cd"),
                course_type_cd=race_data.get("course_type_cd"),
                condition_name=race_data.get("condition_name"),
                distance_before=race_data.get("distance_before"),
                track_cd_before=race_data.get("track_cd_before"),
                course_type_cd_before=race_data.get("course_type_cd_before"),
                start_time=race_data.get("start_time"),
                start_time_before=race_data.get("start_time_before"),
                entry_count=race_data.get("entry_count"),
                starter_count=race_data.get("starter_count"),
                weather_cd=race_data.get("weather_cd"),
                track_condition_cd=race_data.get("track_condition_cd"),
                track_moisture=race_data.get("track_moisture"),
                post_finisher_count=race_data.get("post_finisher_count"),
                post_lap_time=race_data.get("post_lap_time"),
                post_steeplechase_mile_time=race_data.get(
                    "post_steeplechase_mile_time"
                ),
                post_first_3f_time=race_data.get("post_first_3f_time"),
                post_first_4f_time=race_data.get("post_first_4f_time"),
                post_last_3f_time=race_data.get("post_last_3f_time"),
                post_last_4f_time=race_data.get("post_last_4f_time"),
                post_prize_money=race_data.get("post_prize_money"),
                post_prize_money_before=race_data.get("post_prize_money_before"),
                post_prize_money_additional=race_data.get(
                    "post_prize_money_additional"
                ),
                post_prize_money_additional_before=race_data.get(
                    "post_prize_money_additional_before"
                ),
                post_corner_info=race_data.get("post_corner_info"),
                post_record_update_type=race_data.get("post_record_update_type"),
            )
            for se in se_list:
                loaders_masters.ensure_stub_masters(conn, se)
                upsert_race_entry(conn, race_id, race_date, course_cd, se)
            sync_race_entries_redundant(conn, race_id)
        logger.debug("レース+出走馬を保存: %s (%s 頭)", race_id, len(se_list))
    except Exception as e:
        logger.error("レース+出走馬の保存に失敗: %s - %s", race_id, e)
        raise
