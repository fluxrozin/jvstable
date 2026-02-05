"""繁殖馬マスタ（HN）パーサー.

JV-Data １８．繁殖馬マスタ HN (251B) をパースする。
JVData_Struct.cs の JV_HN_HANSYOKU に基づく（1-based 位置 - 1 で 0-based）。
"""

from typing import Any, Dict, Optional

from jvstable.parsers._common import extract_string


def parse_hn(data: bytes) -> Optional[Dict[str, Any]]:
    """HN（繁殖馬マスタ）251バイトをパースする.

    Args:
        data: レコードバイト列（Shift-JIS）。先頭2バイトは "HN"。

    Returns:
        繁殖登録番号・血統登録番号・父馬/母馬繁殖登録番号などを含む辞書。失敗時は None。
    """
    if len(data) < 250:
        return None
    if extract_string(data, 0, 2) != "HN":
        return None
    # JV_HN_HANSYOKU: HansyokuNum 12/10, reserved 22/8, KettoNum 30/10, ...
    # 0-based: 11/10, 21/8, 29/10, 39/1, 40/36, 76/40, 116/80, 196/4, 200/1, 201/1, 202/2, 204/1, 205/4, 209/20, 229/10, 239/10
    breeding_reg_no = (extract_string(data, 11, 10) or "").strip() or None
    ketto_num = (extract_string(data, 29, 10) or "").strip() or None
    bamei = (extract_string(data, 40, 36) or "").strip() or None
    sire_breeding_reg_no = (extract_string(data, 229, 10) or "").strip() or None
    dam_breeding_reg_no = (extract_string(data, 239, 10) or "").strip() or None
    if not breeding_reg_no:
        return None
    return {
        "record_spec": "HN",
        "breeding_reg_no": breeding_reg_no,
        "horse_cd": ketto_num if ketto_num else None,
        "horse_name": bamei,
        "sire_breeding_reg_no": sire_breeding_reg_no,
        "dam_breeding_reg_no": dam_breeding_reg_no,
    }
