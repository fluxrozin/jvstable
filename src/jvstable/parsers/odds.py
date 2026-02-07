"""オッズ系パーサー（O1-O6, HR, H1, H6）.

各種オッズ（O1-O6）、払戻金（HR）、票数（H1, H6）のパーサーを提供する。
"""

from typing import Any, Optional

from jvstable.parsers._common import (
    RECORD_ID,
    YMD,
    extract_string,
    odds_jv_to_float,
    parse_int,
    race_date_from_data,
    race_id_from_data,
)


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


__all__ = [
    "parse_o1",
    "parse_o2",
    "parse_o3",
    "parse_o4",
    "parse_o5",
    "parse_o6",
    "parse_hr",
    "parse_h1",
    "parse_h6",
]


def parse_o1(data: bytes) -> Optional[dict[str, Any]]:
    """O1（単複枠オッズ）をパースし、単勝・複勝・枠連の確定値（事後情報）用の行リストとメタ情報を返す.

    JV_O1_ODDS_TANFUKUWAKU: RACE_ID(12,16), HappyoTime(28,8),
    OddsTansyoInfo[28] at 44+8*i, OddsFukusyoInfo[28] at 268+12*i, OddsWakurenInfo[36] at 604+9*i.
    """
    if len(data) < 962:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "O1":
        return None
    race_id = race_id_from_data(data, 11)
    race_date = race_date_from_data(data, 11)
    if not race_id:
        return None
    happyo = extract_string(data, 27, 8)
    # jv_created_date: RECORD_ID.MakeDate (位置4から8バイト、YMD構造体)
    jv_created_date = _make_date_to_iso(header.make_date)
    rows: list[dict[str, Any]] = []
    for i in range(28):
        base = 43 + 8 * i
        umaban = extract_string(data, base, 2).strip()
        odds_s = extract_string(data, base + 2, 4).strip()
        if not umaban:
            continue
        n = parse_int(umaban)
        if n is None:
            continue
        rows.append(
            {
                "race_id": race_id,
                "odds_type": "win",
                "horse_numbers": [n],
                "odds_value": odds_jv_to_float(odds_s) if odds_s else None,
                "odds_low": None,
                "odds_high": None,
                "popularity": parse_int(extract_string(data, base + 6, 2)),
                "announcement_time": happyo or None,
                "race_date": race_date,
                "jv_created_date": jv_created_date,
            }
        )
    for i in range(28):
        base = 267 + 12 * i
        umaban = extract_string(data, base, 2).strip()
        odds_lo = extract_string(data, base + 2, 4).strip()
        odds_hi = extract_string(data, base + 6, 4).strip()
        if not umaban:
            continue
        n = parse_int(umaban)
        if n is None:
            continue
        rows.append(
            {
                "race_id": race_id,
                "odds_type": "place",
                "horse_numbers": [n],
                "odds_value": None,
                "odds_low": odds_jv_to_float(odds_lo) if odds_lo else None,
                "odds_high": odds_jv_to_float(odds_hi) if odds_hi else None,
                "popularity": parse_int(extract_string(data, base + 10, 2)),
                "announcement_time": happyo or None,
                "race_date": race_date,
                "jv_created_date": jv_created_date,
            }
        )
    for i in range(36):
        base = 603 + 9 * i
        kumi = extract_string(data, base, 2).strip()
        odds_s = extract_string(data, base + 2, 5).strip()
        if not kumi or len(kumi) < 2:
            continue
        n1, n2 = parse_int(kumi[0:1]), parse_int(kumi[1:2])
        if n1 is None or n2 is None:
            continue
        rows.append(
            {
                "race_id": race_id,
                "odds_type": "quinella_bracket",
                "horse_numbers": [n1, n2],
                "odds_value": odds_jv_to_float(odds_s) if odds_s else None,
                "odds_low": None,
                "odds_high": None,
                "popularity": parse_int(extract_string(data, base + 7, 2)),
                "announcement_time": happyo or None,
                "race_date": race_date,
                "jv_created_date": jv_created_date,
            }
        )
    return {
        "record_spec": "O1",
        "race_id": race_id,
        "race_date": race_date,
        "announcement_time": happyo,
        "jv_created_date": jv_created_date,
        "rows": rows,
    }


def parse_o2(data: bytes) -> Optional[dict[str, Any]]:
    """O2（馬連オッズ）をパース。OddsUmarenInfo[153] at 41+13*i."""
    if len(data) < 2042:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "O2":
        return None
    race_id = race_id_from_data(data, 11)
    race_date = race_date_from_data(data, 11)
    if not race_id:
        return None
    # HappyoTime: 位置28から8バイト (MDHM形式)
    happyo = extract_string(data, 27, 8)
    jv_created_date = _make_date_to_iso(header.make_date)
    rows = []
    for i in range(153):
        base = 40 + 13 * i
        kumi = extract_string(data, base, 4).strip()
        odds_s = extract_string(data, base + 4, 6).strip()
        if not kumi:
            continue
        if len(kumi) >= 4:
            n1, n2 = parse_int(kumi[:2]), parse_int(kumi[2:4])
        else:
            n1, n2 = parse_int(kumi), None
        if n1 is None:
            continue
        horse_nums = [n1] if n2 is None else [n1, n2]
        rows.append(
            {
                "race_id": race_id,
                "odds_type": "quinella",
                "horse_numbers": horse_nums,
                "odds_value": odds_jv_to_float(odds_s) if odds_s else None,
                "odds_low": None,
                "odds_high": None,
                "popularity": parse_int(extract_string(data, base + 10, 3)),
                "announcement_time": happyo or None,
                "race_date": race_date,
                "jv_created_date": jv_created_date,
            }
        )
    return {
        "record_spec": "O2",
        "race_id": race_id,
        "race_date": race_date,
        "announcement_time": happyo,
        "jv_created_date": jv_created_date,
        "rows": rows,
    }


def parse_o3(data: bytes) -> Optional[dict[str, Any]]:
    """O3（ワイドオッズ）をパース。OddsWideInfo[153] at 41+17*i."""
    if len(data) < 2654:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "O3":
        return None
    race_id = race_id_from_data(data, 11)
    race_date = race_date_from_data(data, 11)
    if not race_id:
        return None
    # HappyoTime: 位置28から8バイト (MDHM形式)
    happyo = extract_string(data, 27, 8)
    jv_created_date = _make_date_to_iso(header.make_date)
    rows = []
    for i in range(153):
        base = 40 + 17 * i
        kumi = extract_string(data, base, 4).strip()
        if not kumi:
            continue
        n1, n2 = parse_int(kumi[:2]), parse_int(kumi[2:4])
        if n1 is None:
            continue
        horse_nums = [n1, n2] if n2 is not None else [n1]
        odds_lo_s = extract_string(data, base + 4, 5).strip()
        odds_hi_s = extract_string(data, base + 9, 5).strip()
        rows.append(
            {
                "race_id": race_id,
                "odds_type": "wide",
                "horse_numbers": horse_nums,
                "odds_value": None,
                "odds_low": odds_jv_to_float(odds_lo_s) if odds_lo_s else None,
                "odds_high": odds_jv_to_float(odds_hi_s) if odds_hi_s else None,
                "popularity": parse_int(extract_string(data, base + 14, 3)),
                "announcement_time": happyo or None,
                "race_date": race_date,
                "jv_created_date": jv_created_date,
            }
        )
    return {
        "record_spec": "O3",
        "race_id": race_id,
        "race_date": race_date,
        "announcement_time": happyo,
        "jv_created_date": jv_created_date,
        "rows": rows,
    }


def parse_o4(data: bytes) -> Optional[dict[str, Any]]:
    """O4（馬単オッズ）をパース。OddsUmatanInfo[306] at 41+13*i."""
    if len(data) < 4031:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "O4":
        return None
    race_id = race_id_from_data(data, 11)
    race_date = race_date_from_data(data, 11)
    if not race_id:
        return None
    # HappyoTime: 位置28から8バイト (MDHM形式)
    happyo = extract_string(data, 27, 8)
    jv_created_date = _make_date_to_iso(header.make_date)
    rows = []
    for i in range(306):
        base = 40 + 13 * i
        kumi = extract_string(data, base, 4).strip()
        odds_s = extract_string(data, base + 4, 6).strip()
        if not kumi:
            continue
        n1, n2 = parse_int(kumi[:2]), parse_int(kumi[2:4])
        if n1 is None:
            continue
        horse_nums = [n1, n2] if n2 is not None else [n1]
        rows.append(
            {
                "race_id": race_id,
                "odds_type": "exacta",
                "horse_numbers": horse_nums,
                "odds_value": odds_jv_to_float(odds_s) if odds_s else None,
                "odds_low": None,
                "odds_high": None,
                "popularity": parse_int(extract_string(data, base + 10, 3)),
                "announcement_time": happyo or None,
                "race_date": race_date,
                "jv_created_date": jv_created_date,
            }
        )
    return {
        "record_spec": "O4",
        "race_id": race_id,
        "race_date": race_date,
        "announcement_time": happyo,
        "jv_created_date": jv_created_date,
        "rows": rows,
    }


def parse_o5(data: bytes) -> Optional[dict[str, Any]]:
    """O5（3連複オッズ）をパース。OddsSanrenInfo[816] at 41+15*i."""
    if len(data) < 12293:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "O5":
        return None
    race_id = race_id_from_data(data, 11)
    race_date = race_date_from_data(data, 11)
    if not race_id:
        return None
    # HappyoTime: 位置28から8バイト (MDHM形式)
    happyo = extract_string(data, 27, 8)
    jv_created_date = _make_date_to_iso(header.make_date)
    rows = []
    for i in range(816):
        base = 40 + 15 * i
        kumi = extract_string(data, base, 6).strip()
        odds_s = extract_string(data, base + 6, 6).strip()
        if not kumi:
            continue
        nums = [parse_int(kumi[j : j + 2]) for j in (0, 2, 4)]
        if any(x is None for x in nums):
            continue
        rows.append(
            {
                "race_id": race_id,
                "odds_type": "trio",
                "horse_numbers": [x for x in nums if x is not None],
                "odds_value": odds_jv_to_float(odds_s) if odds_s else None,
                "odds_low": None,
                "odds_high": None,
                "popularity": parse_int(extract_string(data, base + 12, 3)),
                "announcement_time": happyo or None,
                "race_date": race_date,
                "jv_created_date": jv_created_date,
            }
        )
    return {
        "record_spec": "O5",
        "race_id": race_id,
        "race_date": race_date,
        "announcement_time": happyo,
        "jv_created_date": jv_created_date,
        "rows": rows,
    }


def parse_o6(data: bytes) -> Optional[dict[str, Any]]:
    """O6（3連単オッズ）をパース。OddsSanrentanInfo[4896] at 41+17*i."""
    if len(data) < 83285:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "O6":
        return None
    race_id = race_id_from_data(data, 11)
    race_date = race_date_from_data(data, 11)
    if not race_id:
        return None
    # HappyoTime: 位置28から8バイト (MDHM形式)
    happyo = extract_string(data, 27, 8)
    jv_created_date = _make_date_to_iso(header.make_date)
    rows = []
    for i in range(4896):
        base = 40 + 17 * i
        kumi = extract_string(data, base, 6).strip()
        odds_s = extract_string(data, base + 6, 7).strip()
        if not kumi:
            continue
        nums = [parse_int(kumi[j : j + 2]) for j in (0, 2, 4)]
        if any(x is None for x in nums):
            continue
        rows.append(
            {
                "race_id": race_id,
                "odds_type": "trifecta",
                "horse_numbers": [x for x in nums if x is not None],
                "odds_value": odds_jv_to_float(odds_s) if odds_s else None,
                "odds_low": None,
                "odds_high": None,
                "popularity": parse_int(extract_string(data, base + 13, 4)),
                "announcement_time": happyo or None,
                "race_date": race_date,
                "jv_created_date": jv_created_date,
            }
        )
    return {
        "record_spec": "O6",
        "race_id": race_id,
        "race_date": race_date,
        "announcement_time": happyo,
        "jv_created_date": jv_created_date,
        "rows": rows,
    }


def parse_hr(data: bytes) -> Optional[dict[str, Any]]:
    """HR（払戻金）をパースし、payouts 用の行リストを返す.

    JV_HR_PAY: PayTansyo[3] at 103+13*i, PayFukusyo[5] at 142+13*i, etc.
    """
    if len(data) < 720:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "HR":
        return None
    race_id = race_id_from_data(data, 11)
    if not race_id:
        return None
    jv_created_date = _make_date_to_iso(header.make_date)
    rows: list[dict[str, Any]] = []
    types_and_ranges: list[tuple[str, int, int, int]] = [
        ("win", 3, 102, 13),
        ("place", 5, 141, 13),
        ("quinella_bracket", 3, 206, 13),
        ("quinella", 3, 245, 16),
        ("wide", 7, 293, 16),
        ("exacta", 6, 453, 16),
        ("trio", 3, 549, 18),
        ("trifecta", 6, 603, 19),
    ]
    for payout_type, count, start, size in types_and_ranges:
        for i in range(count):
            base = start + size * i
            if base + size > len(data):
                break
            if size == 13:
                umaban = extract_string(data, base, 2).strip()
                pay = extract_string(data, base + 2, 9).strip()
                if payout_type == "quinella_bracket" and len(umaban) >= 2:
                    horse_nums = [parse_int(umaban[0:1]), parse_int(umaban[1:2])]
                else:
                    horse_nums = [parse_int(umaban)] if umaban else []
            else:
                kumi = extract_string(data, base, 4 if size <= 16 else 6).strip()
                pay = extract_string(data, base + (4 if size <= 16 else 6), 9).strip()
                if len(kumi) >= 6:
                    horse_nums = [parse_int(kumi[j : j + 2]) for j in (0, 2, 4)]
                elif len(kumi) >= 4:
                    horse_nums = [parse_int(kumi[:2]), parse_int(kumi[2:4])]
                else:
                    horse_nums = [parse_int(kumi)] if kumi else []
            horse_nums = [x for x in horse_nums if x is not None]
            if not horse_nums:
                continue
            payout_amt = parse_int(pay) if pay else None
            if size == 13:
                pop_offset, pop_len = 11, 2
            elif size == 16:
                pop_offset, pop_len = 13, 3
            elif size == 18:
                pop_offset, pop_len = 15, 3
            else:
                pop_offset, pop_len = 15, 4
            rows.append(
                {
                    "race_id": race_id,
                    "payout_type": payout_type,
                    "horse_numbers": horse_nums,
                    "payout_amount": payout_amt,
                    "popularity": parse_int(
                        extract_string(data, base + pop_offset, pop_len)
                    ),
                    "jv_created_date": jv_created_date,
                }
            )
    return {
        "record_spec": "HR",
        "race_id": race_id,
        "jv_created_date": jv_created_date,
        "rows": rows,
    }


def parse_h1(data: bytes) -> Optional[dict[str, Any]]:
    """H1（票数・全賭式）をパースし、ticket_counts 用の行リストを返す.

    JV_H1_HYOSU_ZENKAKE: HyoTansyo[28] at 84+15*i, HyoFukusyo[28] at 504+15*i.
    HyoTotal[14] at 28800+11*i (1-based) → 0-based 28799:
      [0-6] 票数合計（単勝, 複勝, 枠連, 馬連, ワイド, 馬単, 3連複）
      [7-13] 返還票数合計（同順）
    """
    if len(data) < 924:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "H1":
        return None
    race_id = race_id_from_data(data, 11)
    if not race_id:
        return None
    jv_created_date = _make_date_to_iso(header.make_date)
    rows: list[dict[str, Any]] = []
    for ticket_type, start in [("win", 83), ("place", 503)]:
        for i in range(28):
            base = start + 15 * i
            umaban = extract_string(data, base, 2).strip()
            hyo = extract_string(data, base + 2, 11).strip()
            if not umaban:
                continue
            n = parse_int(umaban)
            if n is None:
                continue
            cnt = parse_int(hyo) if hyo else None
            rows.append(
                {
                    "race_id": race_id,
                    "ticket_type": ticket_type,
                    "horse_numbers": [n],
                    "ticket_count": cnt if cnt is not None else 0,
                    "jv_created_date": jv_created_date,
                }
            )

    # HyoTotal[14]: 券種別の票数合計・返還票数合計（1-based 28800 → 0-based 28799）
    totals: dict[str, int] = {}
    refunds: dict[str, int] = {}
    _h1_ticket_types = [
        "win",
        "place",
        "quinella_bracket",
        "quinella",
        "wide",
        "exacta",
        "trio",
    ]
    hyo_total_offset = 28799  # 1-based 28800 → 0-based
    if len(data) >= hyo_total_offset + 14 * 11:
        for i, tt in enumerate(_h1_ticket_types):
            raw_total = extract_string(data, hyo_total_offset + i * 11, 11).strip()
            raw_refund = extract_string(
                data, hyo_total_offset + (i + 7) * 11, 11
            ).strip()
            totals[tt] = parse_int(raw_total) or 0
            refunds[tt] = parse_int(raw_refund) or 0

    return {
        "record_spec": "H1",
        "race_id": race_id,
        "jv_created_date": jv_created_date,
        "rows": rows,
        "totals": totals,
        "refunds": refunds,
    }


def parse_h6(data: bytes) -> Optional[dict[str, Any]]:
    """H6（3連単票数）をパースし、ticket_counts 用の行リストを返す.

    JV_H6_HYOSU_SANRENTAN: HyoSanrentan[4896] at 51+21*i.
    HyoTotal[2] at 102867+11*i (1-based) → 0-based 102866:
      [0] 3連単票数合計, [1] 3連単返還票数合計
    """
    if len(data) < 71:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "H6":
        return None
    race_id = race_id_from_data(data, 11)
    if not race_id:
        return None
    jv_created_date = _make_date_to_iso(header.make_date)
    rows: list[dict[str, Any]] = []
    for i in range(4896):
        base = 50 + 21 * i
        if base + 21 > len(data):
            break
        kumi = extract_string(data, base, 6).strip()
        hyo = extract_string(data, base + 6, 11).strip()
        if not kumi:
            continue
        nums = [parse_int(kumi[j : j + 2]) for j in (0, 2, 4)]
        if any(x is None for x in nums):
            continue
        horse_nums = [x for x in nums if x is not None]
        cnt = parse_int(hyo) if hyo else None
        rows.append(
            {
                "race_id": race_id,
                "ticket_type": "trifecta",
                "horse_numbers": horse_nums,
                "ticket_count": cnt if cnt is not None else 0,
                "jv_created_date": jv_created_date,
            }
        )

    # HyoTotal[2]: 3連単の票数合計・返還票数合計（1-based 102867 → 0-based 102866）
    totals: dict[str, int] = {}
    refunds: dict[str, int] = {}
    hyo_total_offset = 102866  # 1-based 102867 → 0-based
    if len(data) >= hyo_total_offset + 2 * 11:
        raw_total = extract_string(data, hyo_total_offset, 11).strip()
        raw_refund = extract_string(data, hyo_total_offset + 11, 11).strip()
        totals["trifecta"] = parse_int(raw_total) or 0
        refunds["trifecta"] = parse_int(raw_refund) or 0

    return {
        "record_spec": "H6",
        "race_id": race_id,
        "jv_created_date": jv_created_date,
        "rows": rows,
        "totals": totals,
        "refunds": refunds,
    }
