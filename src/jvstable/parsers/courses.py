"""コース系パーサー（CS, RC）.

コース情報（CS）とレコードマスタ（RC）のパーサーを提供する。
"""

from typing import Any, Optional

from jvstable.parsers._common import (
    RECORD_ID,
    YMD,
    extract_string,
    parse_int,
    race_date_from_data,
    race_id_from_data,
    ymd_to_date,
)

__all__ = ["parse_cs", "parse_rc"]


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


def parse_cs(data: bytes) -> Optional[dict[str, Any]]:
    """コース情報（CS / JV_CS_COURSE）をパースし、courses 用辞書を返す.

    JVData_Struct.cs: JyoCD(12,2), Kyori(14,4), TrackCD(18,2), KaishuDate(20,8), CourseEx(28,6800).

    Args:
        data: バイト配列（Shift-JIS）

    Returns:
        courses テーブル用キー名の辞書。失敗時は None。
    """
    if len(data) < 28:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "CS":
        return None
    try:
        course_cd = extract_string(data, 11, 2).strip()
        track_cd = extract_string(data, 17, 2).strip()
        kyori_str = extract_string(data, 13, 4).strip()
        if not course_cd or not track_cd:
            return None
        distance: Optional[int] = None
        if kyori_str and kyori_str.isdigit():
            distance = int(kyori_str)
        if distance is None or distance < 0:
            return None
        kaishu_ymd = extract_string(data, 19, 8)
        modification_date = ymd_to_date(kaishu_ymd) if kaishu_ymd else None
        course_description_raw = (
            extract_string(data, 27, 6800).strip() if len(data) >= 6827 else ""
        )
        course_description = (
            course_description_raw[:65535] if course_description_raw else None
        )
        return {
            "course_cd": course_cd,
            "track_cd": track_cd,
            "distance": distance,
            "modification_date": modification_date,
            "course_description": course_description or None,
            "jv_created_date": _make_date_to_iso(header.make_date),
        }
    except Exception:
        return None


def parse_rc(data: bytes) -> Optional[dict[str, Any]]:
    """レコードマスタ（RC / JV_RC_RECORD）をパースし、course_records 用辞書を返す。

    JVData_Struct.cs JV_RC_RECORD（501バイト）に準拠。1-based オフセットを 0-based に変換。
    データ区分が '0'（削除）または RecKubun が '3'/'4'（参考・備考）の場合は None を返す。

    Returns:
        course_records 用キー名の辞書。record_spec "RC" を含む。スキップ時は None。
    """
    if len(data) < 107:
        return None
    if extract_string(data, 0, 2) != "RC":
        return None
    data_kubun = extract_string(data, 2, 1).strip()
    if data_kubun == "0":
        return None
    course_cd = extract_string(data, 20, 2).strip()
    if not course_cd:
        return None
    set_race_id = race_id_from_data(data, 12)
    set_date_str = race_date_from_data(data, 12)
    set_date = set_date_str
    kyori_s = extract_string(data, 95, 4).strip()
    distance = parse_int(kyori_s) if kyori_s else None
    if distance is None:
        return None
    track_cd = extract_string(data, 99, 2).strip() or None
    rec_kubun = extract_string(data, 101, 1).strip()
    if rec_kubun not in ("1", "2"):
        return None
    record_category = rec_kubun
    rec_time = extract_string(data, 102, 4).strip() or None
    return {
        "record_spec": "RC",
        "course_cd": course_cd,
        "track_cd": track_cd or "",
        "distance": distance,
        "record_category": record_category,
        "record_time": rec_time,
        "set_race_id": set_race_id,
        "set_date": set_date,
    }
