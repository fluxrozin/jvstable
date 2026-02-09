"""レース系パーサー（RA, SE, JG）.

レース詳細（RA）、馬毎レース情報（SE）、競走馬除外情報（JG）のパーサーを提供する。
"""

from typing import Any, Optional

from jvstable.parsers._common import (
    RACE_ID,
    RACE_INFO,
    RECORD_ID,
    YMD,
    extract_string,
    parse_int,
    race_id_from_data,
)

__all__ = ["parse_race_record", "parse_se", "parse_jg"]


def _make_date_to_iso(ymd: Optional[YMD]) -> Optional[str]:
    """YMD構造体をISO日付文字列（YYYY-MM-DD）に変換."""
    if ymd is None:
        return None
    if not ymd.year or not ymd.month or not ymd.day:
        return None
    try:
        y = int(ymd.year)
        m = int(ymd.month)
        d = int(ymd.day)
        if m < 1 or m > 12 or d < 1 or d > 31:
            return None
        return f"{y:04d}-{m:02d}-{d:02d}"
    except (ValueError, TypeError):
        return None


def parse_race_record(data: bytes) -> Optional[dict[str, Any]]:
    """レース詳細レコード（RA）をパース.

    JV_RA_RACE の JVData_Struct.cs SetDataB に合わせ、RACE_JYOKEN / TENKO_BABA / LapTime 等を取得する。
    オフセットは 1-based のため 0-based では position - 1。

    Args:
        data: バイト配列（Shift-JISエンコーディング）

    Returns:
        パースされたレース情報の辞書、パース失敗時はNone
    """
    if len(data) < 11:
        return None

    try:
        header = RECORD_ID.from_bytes(data, 0)
        if header.record_spec != "RA":
            return None

        race_id = RACE_ID.from_bytes(data, 11)

        if len(data) < 27 + 587:
            return None
        race_info = RACE_INFO.from_bytes(data, 27)

        if len(data) < 985:
            return {
                "record_spec": header.record_spec,
                "data_division": header.record_type,
                "jv_created_date": _make_date_to_iso(header.make_date),
                "race_id": {
                    "year": race_id.year,
                    "month_day": race_id.month_day,
                    "jyo_cd": race_id.jyo_cd,
                    "kaiji": race_id.kaiji,
                    "nichiji": race_id.nichiji,
                    "race_num": race_id.race_num,
                },
                "race_info": {
                    "youbi_cd": race_info.youbi_cd,
                    "hondai": race_info.hondai,
                    "fukudai": race_info.fukudai,
                    "kakko": race_info.kakko,
                    "hondai_eng": race_info.hondai_eng,
                    "fukudai_eng": race_info.fukudai_eng,
                    "kakko_eng": race_info.kakko_eng,
                    "ryakusyo10": race_info.ryakusyo10,
                    "ryakusyo6": race_info.ryakusyo6,
                    "ryakusyo3": race_info.ryakusyo3,
                    "kubun": race_info.kubun,
                    "toku_num": race_info.toku_num,
                    "nkai": race_info.nkai,
                },
            }

        grade_cd = extract_string(data, 614, 1).strip() or None
        grade_cd_before = extract_string(data, 615, 1).strip() or None
        race_type_cd = extract_string(data, 616, 2).strip() or None
        qualification_cd = extract_string(data, 618, 3).strip() or None
        weight_class_cd = extract_string(data, 621, 1).strip() or None
        eligibility_codes_list: list[Optional[str]] = []
        for i in range(5):
            s = extract_string(data, 622 + 3 * i, 3).strip()
            eligibility_codes_list.append(s or None)
        eligibility_codes = (
            eligibility_codes_list
            if any(x is not None for x in eligibility_codes_list)
            else None
        )
        eligibility_name = extract_string(data, 637, 60).strip() or None
        kyori_s = extract_string(data, 697, 4).strip()
        distance = parse_int(kyori_s) if kyori_s else None
        kyori_before_s = extract_string(data, 701, 4).strip()
        distance_before = parse_int(kyori_before_s) if kyori_before_s else None
        track_cd = extract_string(data, 705, 2).strip() or None
        track_cd_before = extract_string(data, 707, 2).strip() or None
        course_type_cd = extract_string(data, 709, 2).strip() or None
        course_type_cd_before = extract_string(data, 711, 2).strip() or None
        start_time = extract_string(data, 873, 4).strip() or None
        start_time_before = extract_string(data, 877, 4).strip() or None
        entry_count = parse_int(extract_string(data, 881, 2))
        starter_count = parse_int(extract_string(data, 883, 2))
        post_finisher_count = parse_int(extract_string(data, 885, 2))
        weather_cd = extract_string(data, 887, 1).strip() or None
        track_condition_cd = extract_string(data, 888, 1).strip() or None
        track_moisture = extract_string(data, 889, 1).strip() or None
        post_lap_time_list: list[Optional[float]] = []
        for i in range(25):
            s = extract_string(data, 890 + 3 * i, 3).strip()
            if s:
                try:
                    post_lap_time_list.append(round(int(s) / 10.0, 1))
                except ValueError:
                    post_lap_time_list.append(None)
            else:
                post_lap_time_list.append(None)
        post_lap_time = (
            post_lap_time_list
            if any(x is not None for x in post_lap_time_list)
            else None
        )
        post_first_3f_time = extract_string(data, 969, 3).strip() or None
        post_first_4f_time = extract_string(data, 972, 3).strip() or None
        post_last_3f_time = extract_string(data, 975, 3).strip() or None
        post_last_4f_time = extract_string(data, 978, 3).strip() or None
        post_steeplechase_mile_time = extract_string(data, 965, 4).strip() or None
        post_prize_money_list: list[Optional[int]] = []
        for i in range(7):
            s = extract_string(data, 713 + 8 * i, 8).strip()
            v = parse_int(s)
            post_prize_money_list.append(v * 100 if v is not None and v > 0 else None)
        post_prize_money = (
            post_prize_money_list
            if any(x is not None for x in post_prize_money_list)
            else None
        )
        post_prize_money_before_list: list[Optional[int]] = []
        for i in range(5):
            s = extract_string(data, 769 + 8 * i, 8).strip()
            v = parse_int(s)
            post_prize_money_before_list.append(
                v * 100 if v is not None and v > 0 else None
            )
        post_prize_money_before = (
            post_prize_money_before_list
            if any(x is not None for x in post_prize_money_before_list)
            else None
        )
        post_prize_money_additional_list: list[Optional[int]] = []
        for i in range(5):
            s = extract_string(data, 809 + 8 * i, 8).strip()
            v = parse_int(s)
            post_prize_money_additional_list.append(
                v * 100 if v is not None and v > 0 else None
            )
        post_prize_money_additional = (
            post_prize_money_additional_list
            if any(x is not None for x in post_prize_money_additional_list)
            else None
        )
        post_prize_money_additional_before_list: list[Optional[int]] = []
        for i in range(3):
            s = extract_string(data, 849 + 8 * i, 8).strip()
            v = parse_int(s)
            post_prize_money_additional_before_list.append(
                v * 100 if v is not None and v > 0 else None
            )
        post_prize_money_additional_before = (
            post_prize_money_additional_before_list
            if any(x is not None for x in post_prize_money_additional_before_list)
            else None
        )
        graded_race_info = None
        if race_info.toku_num or race_info.nkai:
            graded_race_info = [race_info.toku_num.strip(), race_info.nkai.strip()]

        post_corner_info = None
        post_record_update_type = None
        if len(data) >= 1272:
            corner_list: list[dict[str, Any]] = []
            for i in range(4):
                base = 981 + 72 * i
                corner = extract_string(data, base, 1).strip() or None
                syukaisu = extract_string(data, base + 1, 1).strip() or None
                jyuni = extract_string(data, base + 2, 70).strip() or None
                corner_list.append(
                    {"corner": corner, "syukaisu": syukaisu, "jyuni": jyuni}
                )
            post_corner_info = corner_list
            post_record_update_type = extract_string(data, 1269, 1).strip() or None

        return {
            "record_spec": header.record_spec,
            "data_division": header.record_type,
            "jv_created_date": _make_date_to_iso(header.make_date),
            "race_id": {
                "year": race_id.year,
                "month_day": race_id.month_day,
                "jyo_cd": race_id.jyo_cd,
                "kaiji": race_id.kaiji,
                "nichiji": race_id.nichiji,
                "race_num": race_id.race_num,
            },
            "race_info": {
                "youbi_cd": race_info.youbi_cd,
                "hondai": race_info.hondai,
                "fukudai": race_info.fukudai,
                "kakko": race_info.kakko,
                "hondai_eng": race_info.hondai_eng,
                "fukudai_eng": race_info.fukudai_eng,
                "kakko_eng": race_info.kakko_eng,
                "ryakusyo10": race_info.ryakusyo10,
                "ryakusyo6": race_info.ryakusyo6,
                "ryakusyo3": race_info.ryakusyo3,
                "kubun": race_info.kubun,
                "toku_num": race_info.toku_num,
                "nkai": race_info.nkai,
            },
            "grade_cd": grade_cd,
            "grade_cd_before": grade_cd_before,
            "race_type_cd": race_type_cd,
            "qualification_cd": qualification_cd,
            "weight_class_cd": weight_class_cd,
            "eligibility_codes": eligibility_codes,
            "eligibility_name": eligibility_name,
            "distance": distance,
            "distance_before": distance_before,
            "track_cd": track_cd,
            "track_cd_before": track_cd_before,
            "course_type_cd": course_type_cd,
            "course_type_cd_before": course_type_cd_before,
            "start_time": start_time,
            "start_time_before": start_time_before,
            "entry_count": entry_count,
            "starter_count": starter_count,
            "post_finisher_count": post_finisher_count,
            "weather_cd": weather_cd,
            "track_condition_cd": track_condition_cd,
            "track_moisture": track_moisture,
            "post_lap_time": post_lap_time,
            "post_steeplechase_mile_time": post_steeplechase_mile_time,
            "post_first_3f_time": post_first_3f_time,
            "post_first_4f_time": post_first_4f_time,
            "post_last_3f_time": post_last_3f_time,
            "post_last_4f_time": post_last_4f_time,
            "post_prize_money": post_prize_money,
            "post_prize_money_before": post_prize_money_before,
            "post_prize_money_additional": post_prize_money_additional,
            "post_prize_money_additional_before": post_prize_money_additional_before,
            "post_corner_info": post_corner_info,
            "post_record_update_type": post_record_update_type,
            "graded_race_info": graded_race_info,
        }
    except Exception:
        return None


def parse_se(data: bytes) -> Optional[dict[str, Any]]:
    """馬毎レース情報（SE / JV_SE_RACE_UMA）をパースし、race_entries 用辞書を返す.

    JVData_Struct.cs に準拠。JV_Data_Byte_Position は 1 始まりのため 0-based に変換。

    Args:
        data: バイト配列（Shift-JIS）

    Returns:
        race_entries 用キー名の辞書。race_id は SE 内の RACE_ID から生成可能。失敗時は None。
    """
    if len(data) < 27:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "SE":
        return None
    if len(data) < 395:
        return None
    try:
        race_id = RACE_ID.from_bytes(data, 11)
        data_division = header.record_type.strip() or None
        year = race_id.year
        month_day = race_id.month_day
        jyo_cd = race_id.jyo_cd
        kaiji = race_id.kaiji
        nichiji = race_id.nichiji
        race_num = race_id.race_num

        bracket_number = extract_string(data, 27, 1)
        horse_number_str = extract_string(data, 28, 2)
        horse_cd = extract_string(data, 30, 10).strip()
        if not horse_cd:
            return None
        horse_name = extract_string(data, 40, 36).strip()
        horse_symbol_cd = extract_string(data, 76, 2).strip() or None
        horse_sex_cd = extract_string(data, 78, 1).strip() or None
        breed_cd = extract_string(data, 79, 1).strip() or None
        coat_color_cd = extract_string(data, 80, 2).strip() or None
        horse_age_str = extract_string(data, 82, 2)
        region_cd = extract_string(data, 84, 1).strip() or None
        trainer_cd = extract_string(data, 85, 5).strip() or None
        trainer_short_name = extract_string(data, 90, 8).strip() or None
        owner_cd = extract_string(data, 98, 6).strip() or None
        owner_name = extract_string(data, 104, 64).strip() or None
        clothing_info = extract_string(data, 168, 60).strip() or None
        impost_weight_str = extract_string(data, 288, 3).strip()
        impost_weight_before = extract_string(data, 291, 3).strip() or None
        blinker = extract_string(data, 294, 1).strip() or None
        jockey_cd = extract_string(data, 296, 5).strip() or None
        jockey_cd_before = extract_string(data, 301, 5).strip() or None
        jockey_short_name = extract_string(data, 306, 8).strip() or None
        jockey_name_before = extract_string(data, 314, 8).strip() or None
        apprentice_cd = extract_string(data, 322, 1).strip() or None
        apprentice_cd_before = extract_string(data, 323, 1).strip() or None
        body_weight_str = extract_string(data, 324, 3).strip() or None
        weight_diff_sign = extract_string(data, 327, 1).strip() or None
        weight_diff_str = extract_string(data, 328, 3).strip() or None
        exception_cd = extract_string(data, 331, 1).strip() or "0"
        post_finish_order_str = extract_string(data, 332, 2)
        post_final_position_str = extract_string(data, 334, 2)
        post_dead_heat_type = extract_string(data, 336, 1).strip() or None
        post_dead_heat_count_str = extract_string(data, 337, 1)
        post_time = extract_string(data, 338, 4).strip() or None
        post_margin_cd = extract_string(data, 342, 3).strip() or None
        post_margin_plus_cd = extract_string(data, 345, 3).strip() or None
        post_margin_plus_plus_cd = extract_string(data, 348, 3).strip() or None
        post_position_1c_str = extract_string(data, 351, 2)
        post_position_2c_str = extract_string(data, 353, 2)
        post_position_3c_str = extract_string(data, 355, 2)
        post_position_4c_str = extract_string(data, 357, 2)
        odds_str = extract_string(data, 359, 4).strip()
        popularity_str = extract_string(data, 363, 2)
        post_prize_money_str = extract_string(data, 365, 8).strip()
        post_prize_money_additional_str = extract_string(data, 373, 8).strip()
        post_last_4f_str = extract_string(data, 387, 3).strip()
        post_last_3f_str = extract_string(data, 390, 3).strip()

        def _int(s: str) -> Optional[int]:
            if not s or not s.strip().replace(" ", "").isdigit():
                return None
            try:
                return int(s.strip())
            except ValueError:
                return None

        def _decimal_str(s: str) -> Optional[str]:
            if not s or not s.strip():
                return None
            return s.strip()

        body_weight = _int(body_weight_str or "")
        weight_diff = _int(weight_diff_str or "")

        post_winner_info = None
        post_time_diff_sec = None
        post_record_update_type = None
        post_dm_type = None
        post_dm_time = None
        post_dm_error_plus = None
        post_dm_error_minus = None
        post_dm_rank = None
        running_style_type = None
        if len(data) >= 554:
            chakumuma_list: list[dict[str, Any]] = []
            for i in range(3):
                base = 393 + 46 * i
                ketto = extract_string(data, base, 10).strip() or None
                bamei = extract_string(data, base + 10, 36).strip() or None
                chakumuma_list.append({"horse_cd": ketto, "horse_name": bamei})
            post_winner_info = chakumuma_list
            post_time_diff_sec_str = extract_string(data, 531, 4).strip()
            post_record_update_type = extract_string(data, 535, 1).strip() or None
            post_dm_type = extract_string(data, 536, 1).strip() or None
            post_dm_time = extract_string(data, 537, 5).strip() or None
            post_dm_error_plus = extract_string(data, 542, 4).strip() or None
            post_dm_error_minus = extract_string(data, 546, 4).strip() or None
            post_dm_rank = _int(extract_string(data, 550, 2))
            running_style_type = extract_string(data, 552, 1).strip() or None
            if post_time_diff_sec_str:
                try:
                    v = float(post_time_diff_sec_str)
                    post_time_diff_sec = round(v / 10.0, 1)
                except ValueError:
                    pass

        return {
            "race_id": {
                "year": year,
                "month_day": month_day,
                "jyo_cd": jyo_cd,
                "kaiji": kaiji,
                "nichiji": nichiji,
                "race_num": race_num,
            },
            "data_division": data_division,
            "horse_cd": horse_cd,
            "bracket_number": _int(bracket_number),
            "horse_number": _int(horse_number_str),
            "horse_name": horse_name or None,
            "horse_sex_cd": horse_sex_cd,
            "horse_age": _int(horse_age_str),
            "breed_cd": breed_cd,
            "coat_color_cd": coat_color_cd,
            "horse_symbol_cd": horse_symbol_cd,
            "region_cd": region_cd,
            "jockey_cd": jockey_cd,
            "jockey_short_name": jockey_short_name,
            "jockey_cd_before": jockey_cd_before,
            "jockey_name_before": jockey_name_before,
            "apprentice_cd": apprentice_cd,
            "apprentice_cd_before": apprentice_cd_before,
            "trainer_cd": trainer_cd,
            "trainer_short_name": trainer_short_name,
            "owner_cd": owner_cd,
            "owner_name": owner_name,
            "clothing_info": clothing_info,
            "blinker": blinker,
            "impost_weight": _decimal_str(impost_weight_str),
            "impost_weight_before": _decimal_str(impost_weight_before or ""),
            "body_weight": body_weight,
            "weight_diff_sign": weight_diff_sign,
            "weight_diff": weight_diff,
            "exception_cd": exception_cd,
            "post_finish_order": _int(post_finish_order_str),
            "post_final_position": _int(post_final_position_str),
            "post_time": post_time,
            "post_dead_heat_type": post_dead_heat_type,
            "post_dead_heat_count": _int(post_dead_heat_count_str),
            "post_margin_cd": post_margin_cd,
            "post_margin_plus_cd": post_margin_plus_cd,
            "post_margin_plus_plus_cd": post_margin_plus_plus_cd,
            "post_position_1c": _int(post_position_1c_str),
            "post_position_2c": _int(post_position_2c_str),
            "post_position_3c": _int(post_position_3c_str),
            "post_position_4c": _int(post_position_4c_str),
            "odds": _decimal_str(odds_str),
            "popularity": _int(popularity_str),
            "post_prize_money": _decimal_str(post_prize_money_str),
            "post_prize_money_additional": _decimal_str(
                post_prize_money_additional_str
            ),
            "post_last_3f_time": _decimal_str(post_last_3f_str),
            "post_last_4f_time": _decimal_str(post_last_4f_str),
            "post_winner_info": post_winner_info,
            "post_winner_horse_cd": (
                post_winner_info[0]["horse_cd"]
                if post_winner_info and len(post_winner_info) > 0
                else None
            ),
            "post_time_diff_sec": post_time_diff_sec,
            "post_record_update_type": post_record_update_type,
            "post_dm_type": post_dm_type,
            "post_dm_time": post_dm_time,
            "post_dm_error_plus": post_dm_error_plus,
            "post_dm_error_minus": post_dm_error_minus,
            "post_dm_rank": post_dm_rank,
            "running_style_type": running_style_type,
            "jv_created_date": _make_date_to_iso(header.make_date),
        }
    except Exception:
        return None


def parse_jg(data: bytes) -> Optional[dict[str, Any]]:
    """競走馬除外情報（JG）をパースする.

    JV_JG_JOGAIBA: head(11), RACE_ID(16), KettoNum(10), Bamei(36),
    ShutsubaTohyoJun(3), ShussoKubun(1), JogaiJotaiKubun(1), crlf(2). 合計80バイト。
    オフセットは C# 1-based のため 0-based では position - 1。

    Args:
        data: バイト配列（Shift-JIS）

    Returns:
        パース結果の辞書。record_spec "JG", race_id, horse_cd, horse_name,
        entry_reception_order, entry_status, exclusion_status 等を含む。失敗時は None。
    """
    if len(data) < 80:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "JG":
        return None
    try:
        race_id = race_id_from_data(data, 11)
        horse_cd = extract_string(data, 27, 10).strip() or None
        horse_name = extract_string(data, 37, 36).strip() or None
        entry_reception_order = extract_string(data, 73, 3).strip() or None
        entry_status = extract_string(data, 76, 1).strip() or None  # 出走区分
        exclusion_status = extract_string(data, 77, 1).strip() or None  # 除外状態区分
        make_date = (
            f"{header.make_date.year}-{header.make_date.month}-{header.make_date.day}"
            if header.make_date
            else ""
        )
        return {
            "record_spec": "JG",
            "data_division": header.record_type.strip() or None,
            "make_date": make_date,
            "race_id": race_id,
            "horse_cd": horse_cd,
            "horse_name": horse_name,
            "entry_reception_order": entry_reception_order,
            "entry_status": entry_status,
            "exclusion_status": exclusion_status,
        }
    except Exception:
        return None
