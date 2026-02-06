"""調教系パーサー（HC, WC）.

坂路調教（HC）とウッドチップ調教（WC）のパーサーを提供する。
"""

from typing import Any, Optional

from jvstable.parsers._common import (
    RECORD_ID,
    YMD,
    extract_string,
    ymd_to_date,
)

__all__ = ["parse_hc", "parse_wc"]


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


def parse_hc(data: bytes) -> Optional[dict[str, Any]]:
    """坂路調教（HC / JV_HC_HANRO）をパースし、training_records 用辞書を返す.

    JVData_Struct.cs: TresenKubun(12,1), ChokyoDate(13,8), ChokyoTime(21,4),
    KettoNum(25,10), HaronTime4(35,4), LapTime4(39,3)〜LapTime1(56,3).

    Args:
        data: バイト配列（Shift-JIS）

    Returns:
        training_records 用キー名の辞書。失敗時は None。
    """
    if len(data) < 59:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "HC":
        return None
    try:
        horse_cd = extract_string(data, 24, 10).strip()
        if not horse_cd:
            return None
        chokyo_ymd = extract_string(data, 12, 8)
        training_date = ymd_to_date(chokyo_ymd) if chokyo_ymd else None
        if not training_date:
            return None
        training_time = extract_string(data, 20, 4).strip() or None
        training_center_type = extract_string(data, 11, 1).strip() or None
        lap4 = extract_string(data, 38, 3).strip() or None
        lap3 = extract_string(data, 45, 3).strip() or None
        lap2 = extract_string(data, 52, 3).strip() or None
        lap1 = extract_string(data, 55, 3).strip() or None
        lap_times_list: list[Optional[str]] = [lap4, lap3, lap2, lap1]
        lap_times_json = [x for x in lap_times_list if x is not None]
        furlong_4_time = extract_string(data, 34, 4).strip() or None
        lap_1_time = lap1
        return {
            "horse_cd": horse_cd,
            "training_date": training_date,
            "training_time": training_time,
            "training_center_type": training_center_type,
            "course_type": "HANRO",
            "training_course_cd": None,
            "track_direction": None,
            "lap_times": lap_times_json if lap_times_json else None,
            "furlong_4_time": furlong_4_time,
            "lap_1_time": lap_1_time,
            "source_type": "HC",
            "track_condition": None,
            "evaluation_rank": None,
            "training_comment": None,
            "race_id": None,
            "jv_created_date": _make_date_to_iso(header.make_date),
        }
    except Exception:
        return None


def parse_wc(data: bytes) -> Optional[dict[str, Any]]:
    """ウッドチップ調教（WC / JV_WC_WOOD）をパースし、training_records 用辞書を返す.

    JVData_Struct.cs: TresenKubun(12,1), ChokyoDate(13,8), ChokyoTime(21,4),
    KettoNum(25,10), Course(35,1), BabaAround(36,1), LapTime10(42,3)〜LapTime1(101,3).

    Args:
        data: バイト配列（Shift-JIS）

    Returns:
        training_records 用キー名の辞書。失敗時は None。
    """
    if len(data) < 104:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "WC":
        return None
    try:
        horse_cd = extract_string(data, 24, 10).strip()
        if not horse_cd:
            return None
        chokyo_ymd = extract_string(data, 12, 8)
        training_date = ymd_to_date(chokyo_ymd) if chokyo_ymd else None
        if not training_date:
            return None
        training_time = extract_string(data, 20, 4).strip() or None
        training_center_type = extract_string(data, 11, 1).strip() or None
        course_raw = extract_string(data, 34, 1).strip()
        training_course_cd = (
            course_raw if course_raw in ("0", "1", "2", "3", "4") else None
        )
        course_type = "WOOD"
        track_direction = extract_string(data, 35, 1).strip() or None
        track_condition = extract_string(data, 35, 1).strip() or None
        lap_times_list: list[Optional[str]] = []
        for start in (41, 48, 55, 62, 69, 76, 83, 90, 97, 100):
            lap_times_list.append(extract_string(data, start, 3).strip() or None)
        lap_times_json = [x for x in lap_times_list if x is not None]
        furlong_4_time = extract_string(data, 79, 4).strip() or None
        lap_1_time = extract_string(data, 100, 3).strip() or None
        return {
            "horse_cd": horse_cd,
            "training_date": training_date,
            "training_time": training_time,
            "training_center_type": training_center_type,
            "course_type": course_type,
            "training_course_cd": training_course_cd,
            "track_direction": track_direction,
            "lap_times": lap_times_json if lap_times_json else None,
            "furlong_4_time": furlong_4_time,
            "lap_1_time": lap_1_time,
            "source_type": "WC",
            "track_condition": track_condition,
            "evaluation_rank": None,
            "training_comment": None,
            "race_id": None,
            "jv_created_date": _make_date_to_iso(header.make_date),
        }
    except Exception:
        return None
