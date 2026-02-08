"""速報系レコードのパーサー（0B11/0B14/0B20 用）.

WH（馬体重）、WE（天候馬場）、AV（出走取消・競走除外）、JC（騎手変更）、
TC（発走時刻変更）、CC（コース変更）をパースする。
JVData_Struct.cs の 1-based バイト位置を 0-based に変換して使用する。
"""

from __future__ import annotations

from typing import Any, Optional

from jvstable.parsers._common import (
    extract_string,
    parse_int,
    race_date_from_data,
    race_id_from_data,
)

__all__ = [
    "parse_wh",
    "parse_we",
    "parse_av",
    "parse_jc",
    "parse_tc",
    "parse_cc",
]


def parse_wh(data: bytes) -> Optional[dict[str, Any]]:
    """WH（馬体重）をパースする. JV_WH_BATAIJYU: head(11), RACE_ID(16), HappyoTime(28,8), BataijyuInfo[18](45*i)."""
    if len(data) < 36 + 45 * 18:  # 846+
        return None
    if extract_string(data, 0, 2) != "WH":
        return None
    race_id = race_id_from_data(data, 11)
    race_date = race_date_from_data(data, 11)
    happyo = extract_string(data, 27, 8)
    if not race_id:
        return None
    rows: list[dict[str, Any]] = []
    for i in range(18):
        base = 35 + 45 * i
        umaban_s = extract_string(data, base, 2).strip()
        bataijyu_s = extract_string(data, base + 38, 3).strip()
        zogen_fugo = extract_string(data, base + 41, 1).strip() or None
        zogen_sa_s = extract_string(data, base + 42, 3).strip()
        if not umaban_s:
            continue
        horse_number = parse_int(umaban_s)
        if horse_number is None:
            continue
        body_weight = parse_int(bataijyu_s) if bataijyu_s else None
        weight_diff = parse_int(zogen_sa_s) if zogen_sa_s else None
        if body_weight is not None and (body_weight < 300 or body_weight > 700):
            if body_weight not in (0, 999):
                body_weight = None
        rows.append(
            {
                "race_id": race_id,
                "race_date": race_date,
                "horse_number": horse_number,
                "body_weight": body_weight,
                "weight_diff_sign": zogen_fugo,
                "weight_diff": weight_diff,
            }
        )
    return {
        "record_spec": "WH",
        "race_id": race_id,
        "race_date": race_date,
        "announcement_time": happyo or None,
        "rows": rows,
    }


def _race_id2_from_data(data: bytes, offset: int) -> Optional[str]:
    """RACE_ID2（14バイト: Year, MonthDay, JyoCD, Kaiji, Nichiji）から race_id プレフィックスを返す. レース番号なしなので YYYYKKJJRR の10文字."""
    if offset + 14 > len(data):
        return None
    year = extract_string(data, offset, 4)
    month_day = extract_string(data, offset + 4, 4)
    jyo_cd = extract_string(data, offset + 8, 2)
    kaiji = extract_string(data, offset + 10, 2)
    nichiji = extract_string(data, offset + 12, 2)
    if not year or not month_day or not jyo_cd:
        return None
    return f"{year}{jyo_cd}{kaiji}{nichiji}"


def parse_we(data: bytes) -> Optional[dict[str, Any]]:
    """WE（天候馬場状態）をパースする. JV_WE_WEATHER: head(11), RACE_ID2(14), HappyoTime(26,8), HenkoID(1), TenkoBaba(3), TenkoBabaBefore(3)."""
    if len(data) < 41:
        return None
    if extract_string(data, 0, 2) != "WE":
        return None
    race_id_prefix = _race_id2_from_data(data, 11)
    happyo = extract_string(data, 25, 8)
    tenko_cd = extract_string(data, 34, 1).strip() or None
    siba_baba_cd = extract_string(data, 35, 1).strip() or None
    dirt_baba_cd = extract_string(data, 36, 1).strip() or None
    tenko_cd_before = extract_string(data, 37, 1).strip() or None
    siba_baba_cd_before = extract_string(data, 38, 1).strip() or None
    dirt_baba_cd_before = extract_string(data, 39, 1).strip() or None
    if not race_id_prefix:
        return None
    return {
        "record_spec": "WE",
        "race_id_prefix": race_id_prefix,
        "announcement_time": happyo or None,
        "weather_cd": tenko_cd,
        "track_condition_cd": siba_baba_cd or dirt_baba_cd,
        "track_moisture": dirt_baba_cd,
        "weather_cd_before": tenko_cd_before,
        "track_condition_cd_before": siba_baba_cd_before or dirt_baba_cd_before,
        "track_moisture_before": dirt_baba_cd_before,
        "siba_baba_cd": siba_baba_cd,
        "dirt_baba_cd": dirt_baba_cd,
        "siba_baba_cd_before": siba_baba_cd_before,
        "dirt_baba_cd_before": dirt_baba_cd_before,
    }


def parse_av(data: bytes) -> Optional[dict[str, Any]]:
    """AV（出走取消・競走除外）をパースする. JV_AV_INFO: head(11), RACE_ID(16), HappyoTime(28,8), Umaban(2), Bamei(36), JiyuKubun(3)."""
    if len(data) < 76:
        return None
    if extract_string(data, 0, 2) != "AV":
        return None
    race_id = race_id_from_data(data, 11)
    race_date = race_date_from_data(data, 11)
    umaban_s = extract_string(data, 35, 2).strip()
    jiyu_kubun = extract_string(data, 73, 3).strip() or None
    if not race_id or not umaban_s:
        return None
    horse_number = parse_int(umaban_s)
    if horse_number is None:
        return None
    return {
        "record_spec": "AV",
        "race_id": race_id,
        "race_date": race_date,
        "horse_number": horse_number,
        "exception_cd": (jiyu_kubun[0] if jiyu_kubun else None),
        "jiyu_kubun": jiyu_kubun,
    }


def parse_jc(data: bytes) -> Optional[dict[str, Any]]:
    """JC（騎手変更）をパースする. JV_JC_INFO: head(11), RACE_ID(16), HappyoTime(28,8), Umaban(2), Bamei(36), JCInfoAfter(43), JCInfoBefore(43)."""
    if len(data) < 161:
        return None
    if extract_string(data, 0, 2) != "JC":
        return None
    race_id = race_id_from_data(data, 11)
    race_date = race_date_from_data(data, 11)
    umaban_s = extract_string(data, 35, 2).strip()
    # JCInfoAfter at 74 (1-based 74), 43 bytes: Futan(3), KisyuCode(5), KisyuName(34), MinaraiCD(1)
    jockey_cd = extract_string(data, 76, 5).strip() or None
    jockey_name = extract_string(data, 81, 34).strip() or None
    apprentice_cd = extract_string(data, 115, 1).strip() or None
    # JCInfoBefore at 117 (1-based), 43 bytes
    jockey_cd_before = extract_string(data, 119, 5).strip() or None
    jockey_name_before = extract_string(data, 124, 34).strip() or None
    apprentice_cd_before = extract_string(data, 158, 1).strip() or None
    if not race_id or not umaban_s:
        return None
    horse_number = parse_int(umaban_s)
    if horse_number is None:
        return None
    return {
        "record_spec": "JC",
        "race_id": race_id,
        "race_date": race_date,
        "horse_number": horse_number,
        "jockey_cd": jockey_cd,
        "jockey_name": jockey_name,
        "apprentice_cd": apprentice_cd,
        "jockey_cd_before": jockey_cd_before,
        "jockey_name_before": jockey_name_before,
        "apprentice_cd_before": apprentice_cd_before,
    }


def parse_tc(data: bytes) -> Optional[dict[str, Any]]:
    """TC（発走時刻変更）をパースする. JV_TC_INFO: head(11), RACE_ID(16), HappyoTime(28,8), TCInfoAfter(4), TCInfoBefore(4)."""
    if len(data) < 44:
        return None
    if extract_string(data, 0, 2) != "TC":
        return None
    race_id = race_id_from_data(data, 11)
    ji_after = extract_string(data, 35, 2)
    fun_after = extract_string(data, 37, 2)
    ji_before = extract_string(data, 39, 2)
    fun_before = extract_string(data, 41, 2)
    start_time = f"{ji_after}{fun_after}".strip() if (ji_after or fun_after) else None
    start_time_before = (
        f"{ji_before}{fun_before}".strip() if (ji_before or fun_before) else None
    )
    if not race_id:
        return None
    return {
        "record_spec": "TC",
        "race_id": race_id,
        "start_time": start_time,
        "start_time_before": start_time_before,
    }


def parse_cc(data: bytes) -> Optional[dict[str, Any]]:
    """CC（コース変更）をパースする. JV_CC_INFO: head(11), RACE_ID(16), HappyoTime(28,8), CCInfoAfter(6), CCInfoBefore(6), JiyuCd(1)."""
    if len(data) < 49:
        return None
    if extract_string(data, 0, 2) != "CC":
        return None
    race_id = race_id_from_data(data, 11)
    kyori_after = extract_string(data, 35, 4).strip()
    truck_cd_after = extract_string(data, 39, 2).strip() or None
    kyori_before = extract_string(data, 41, 4).strip()
    truck_cd_before = extract_string(data, 45, 2).strip() or None
    distance = parse_int(kyori_after) if kyori_after else None
    distance_before = parse_int(kyori_before) if kyori_before else None
    if not race_id:
        return None
    return {
        "record_spec": "CC",
        "race_id": race_id,
        "distance": distance,
        "track_cd": truck_cd_after,
        "distance_before": distance_before,
        "track_cd_before": truck_cd_before,
    }
