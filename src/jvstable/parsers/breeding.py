"""繁殖馬マスタ（HN）パーサー.

JV-Data １８．繁殖馬マスタ HN (251B) をパースする。
JVData_Struct.cs の JV_HN_HANSYOKU に基づく（1-based 位置 - 1 で 0-based）。
"""

from typing import Any, Dict, Optional

from jvstable.parsers._common import RECORD_ID, YMD, extract_string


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


def parse_hn(data: bytes) -> Optional[Dict[str, Any]]:
    """HN（繁殖馬マスタ）251バイトをパースする.

    Args:
        data: レコードバイト列（Shift-JIS）。先頭2バイトは "HN"。

    Returns:
        繁殖登録番号・血統登録番号・父馬/母馬繁殖登録番号などを含む辞書。失敗時は None。
    """
    if len(data) < 250:
        return None
    # RECORD_ID: 位置1-11（11バイト）
    # RecordSpec(1,2), DataKubun(3,1), MakeDate(4,8)
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "HN":
        return None
    # jv_created_date: RECORD_ID.MakeDate (位置4から8バイト、YMD構造体)
    jv_created_date = _make_date_to_iso(header.make_date)
    # JV_HN_HANSYOKU 構造体（1-based → 0-based）:
    # HansyokuNum 12/10 → 11, KettoNum 30/10 → 29, Bamei 41/36 → 40,
    # BameiKana 77/40 → 76, BameiEng 117/80 → 116, BirthYear 197/4 → 196,
    # SexCD 201/1 → 200, HinsyuCD 202/1 → 201, KeiroCD 203/2 → 202,
    # HansyokuMochiKubun 205/1 → 204, ImportYear 206/4 → 205,
    # SanchiName 210/20 → 209,
    # HansyokuFNum 230/10 → 229, HansyokuMNum 240/10 → 239
    breeding_reg_no = (extract_string(data, 11, 10) or "").strip() or None
    ketto_num = (extract_string(data, 29, 10) or "").strip() or None
    bamei = (extract_string(data, 40, 36) or "").strip() or None
    bamei_kana = (extract_string(data, 76, 40) or "").strip() or None
    bamei_eng = (extract_string(data, 116, 80) or "").strip() or None
    birth_year = (extract_string(data, 196, 4) or "").strip() or None
    sex_cd = (extract_string(data, 200, 1) or "").strip() or None
    keiro_cd = (extract_string(data, 202, 2) or "").strip() or None
    broodmare_type = (extract_string(data, 204, 1) or "").strip() or None
    import_year = (extract_string(data, 205, 4) or "").strip() or None
    sanchi_name = (extract_string(data, 209, 20) or "").strip() or None
    sire_breeding_reg_no = (extract_string(data, 229, 10) or "").strip() or None
    dam_breeding_reg_no = (extract_string(data, 239, 10) or "").strip() or None
    if not breeding_reg_no:
        return None
    return {
        "record_spec": "HN",
        "breeding_reg_no": breeding_reg_no,
        "horse_cd": ketto_num if ketto_num else None,
        "horse_name": bamei,
        "horse_name_kana": bamei_kana,
        "horse_name_eng": bamei_eng,
        "birth_year": birth_year,
        "sex_cd": sex_cd,
        "coat_color_cd": keiro_cd,
        "broodmare_type": broodmare_type,
        "import_year": import_year,
        "birthplace_name": sanchi_name,
        "sire_breeding_reg_no": sire_breeding_reg_no,
        "dam_breeding_reg_no": dam_breeding_reg_no,
        "jv_created_date": jv_created_date,
    }
