"""開催スケジュールレコード（YS）のパーサー.

JV_YS_SCHEDULE 構造体（382バイト）をパースする。
JVData_Struct.cs の 1-based バイト位置を 0-based に変換して使用する。

YS レコードレイアウト（0-based）:
  0- 1: RecordSpec "YS"（2バイト）
  2   : DataKubun（1バイト）  1:予定(年末) 2:予定(直前) 3:終了 9:開催中止 0:削除
  3-10: MakeDate（8バイト, yyyymmdd）
 11-14: Year（4バイト）
 15-18: MonthDay（4バイト）
 19-20: JyoCD（2バイト）
 21-22: Kaiji（2バイト）
 23-24: Nichiji（2バイト）
 25   : YoubiCD（1バイト）
 26-379: JyusyoInfo[3]（各118バイト × 3）
 380-381: crlf（2バイト）
"""

from __future__ import annotations

from typing import Any, Optional

from jvstable.parsers._common import (
    extract_string,
    parse_int,
    ymd_to_date,
)

__all__ = [
    "parse_ys",
]


def _parse_jyusyo_info(data: bytes, offset: int) -> Optional[dict[str, Any]]:
    """JYUSYO_INFO（118バイト）をパースする.

    C# の SetDataB は 1-based なので、Python では相対 offset からの 0-based で読む。
    """
    toku_num = extract_string(data, offset, 4).strip()
    hondai = extract_string(data, offset + 4, 60).strip()
    ryakusyo10 = extract_string(data, offset + 64, 20).strip()
    ryakusyo6 = extract_string(data, offset + 84, 12).strip()
    ryakusyo3 = extract_string(data, offset + 96, 6).strip()
    nkai = extract_string(data, offset + 102, 3).strip()
    grade_cd = extract_string(data, offset + 105, 1).strip()
    race_type_cd = extract_string(data, offset + 106, 2).strip()
    qualification_cd = extract_string(data, offset + 108, 3).strip()
    weight_class_cd = extract_string(data, offset + 111, 1).strip()
    kyori = extract_string(data, offset + 112, 4).strip()
    track_cd = extract_string(data, offset + 116, 2).strip()

    # 全フィールドが空の場合は有効なエントリでない
    if not toku_num and not hondai and not grade_cd:
        return None

    return {
        "toku_num": toku_num or None,
        "hondai": hondai or None,
        "ryakusyo10": ryakusyo10 or None,
        "ryakusyo6": ryakusyo6 or None,
        "ryakusyo3": ryakusyo3 or None,
        "nkai": nkai or None,
        "grade_cd": grade_cd or None,
        "race_type_cd": race_type_cd or None,
        "qualification_cd": qualification_cd or None,
        "weight_class_cd": weight_class_cd or None,
        "distance": parse_int(kyori),
        "track_cd": track_cd or None,
    }


def parse_ys(data: bytes) -> Optional[dict[str, Any]]:
    """YS（開催スケジュール）をパースする.

    JV_YS_SCHEDULE: head(11), RACE_ID2(14), YoubiCD(1), JyusyoInfo[3](118*3).
    合計 382 バイト。

    Returns:
        パース結果の辞書。record_spec='YS' を含む。パース失敗時は None。
    """
    if len(data) < 380:
        return None
    if extract_string(data, 0, 2) != "YS":
        return None

    # RECORD_ID: head (11 bytes)
    data_division = extract_string(data, 2, 1).strip() or None

    # RACE_ID2: id (14 bytes, offset 11)
    year = extract_string(data, 11, 4)
    month_day = extract_string(data, 15, 4)
    jyo_cd = extract_string(data, 19, 2)
    kaiji = extract_string(data, 21, 2)
    nichiji = extract_string(data, 23, 2)

    if not year or not jyo_cd:
        return None

    race_id_prefix = f"{year}{jyo_cd}{kaiji}{nichiji}"
    race_date = ymd_to_date(year + month_day) if month_day else None

    # YoubiCD (1 byte, offset 25)
    weekday_cd = extract_string(data, 25, 1).strip() or None

    # JyusyoInfo[3] (118 bytes each, offset 26)
    graded_races: list[dict[str, Any]] = []
    for i in range(3):
        info = _parse_jyusyo_info(data, 26 + 118 * i)
        if info is not None:
            graded_races.append(info)

    return {
        "record_spec": "YS",
        "data_division": data_division,
        "race_id_prefix": race_id_prefix,
        "race_date": race_date,
        "course_cd": jyo_cd,
        "round_number": kaiji,
        "day_number": nichiji,
        "weekday_cd": weekday_cd,
        "graded_races": graded_races if graded_races else None,
    }
