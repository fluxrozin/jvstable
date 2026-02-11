"""出走別着度数（CK）パーサー.

JV-Data の CK レコードをパースし、
race_entry_stats テーブルに投入するための辞書を返す。

SNPN（新フォーマット）: 6870 バイト
SNAP（旧フォーマット）: 6864 バイト
差分は生産者セクション（BreederCode 8→6, BreederName_Co 72→70,
BreederName 72→70 で合計 −6 バイト）のみ。
"""

from __future__ import annotations

import logging
from typing import Any, Optional

from jvstable.parsers._common import (
    RACE_ID,
    chakukaisu3_from_bytes,
    chakukaisu6_from_bytes,
    extract_string,
    parse_int,
    parse_record_header,
    ymd_to_date,
)

logger = logging.getLogger(__name__)

# レコードサイズ定数
CK_SIZE_NEW = 6870  # SNPN（新フォーマット）
CK_SIZE_OLD = 6864  # SNAP（旧フォーマット）: 生産者セクションが 6 バイト短い

# 定数
VENUE_NAMES = [
    "sapporo",
    "hakodate",
    "fukushima",
    "niigata",
    "tokyo",
    "nakayama",
    "chukyo",
    "kyoto",
    "hanshin",
    "kokura",
]

DISTANCE_BANDS = [
    "d1200",
    "d1400",
    "d1600",
    "d1800",
    "d2000",
    "d2200",
    "d2400",
    "d2800",
    "d2801",
]

TRACK_NAMES = [
    "turf_straight",
    "turf_right",
    "turf_left",
    "dirt_straight",
    "dirt_right",
    "dirt_left",
    "steeple",
]

CONDITION_NAMES = [
    "turf_good",
    "turf_yielding",
    "turf_heavy",
    "turf_soft",
    "dirt_good",
    "dirt_yielding",
    "dirt_heavy",
    "dirt_soft",
    "steeple_good",
    "steeple_yielding",
    "steeple_heavy",
    "steeple_soft",
]

RUNNING_STYLE_NAMES = ["front", "stalker", "closer", "finisher"]


def _chakukaisu4(data: bytes, offset: int) -> list[int]:
    """CHAKUKAISU4_INFO: 6要素×4バイト = 24バイト."""
    if offset + 24 > len(data):
        return [0, 0, 0, 0, 0, 0]
    return [parse_int(extract_string(data, offset + i * 4, 4)) or 0 for i in range(6)]


def _chakukaisu5(data: bytes, offset: int) -> list[int]:
    """CHAKUKAISU5_INFO: 6要素×5バイト = 30バイト."""
    if offset + 30 > len(data):
        return [0, 0, 0, 0, 0, 0]
    return [parse_int(extract_string(data, offset + i * 5, 5)) or 0 for i in range(6)]


def _parse_horse_section(data: bytes) -> dict[str, Any]:
    """UmaChaku（馬着度数）セクションをパース.

    Args:
        data: バイト配列（CKレコード全体）

    Returns:
        馬セクションのフィールドを含む辞書
    """
    result: dict[str, Any] = {}

    # 基本情報
    result["horse_cd"] = extract_string(data, 27, 10).strip()
    result["horse_name"] = extract_string(data, 37, 36).strip()

    # 賞金情報
    result["horse_prize_flat"] = parse_int(extract_string(data, 73, 9))
    result["horse_prize_steeple"] = parse_int(extract_string(data, 82, 9))
    result["horse_prize_flat_added"] = parse_int(extract_string(data, 91, 9))
    result["horse_prize_steeple_added"] = parse_int(extract_string(data, 100, 9))
    result["horse_prize_flat_obtained"] = parse_int(extract_string(data, 109, 9))
    result["horse_prize_steeple_obtained"] = parse_int(extract_string(data, 118, 9))

    # 総合・中央着度数
    result["horse_finish_total"] = chakukaisu3_from_bytes(data, 127)
    result["horse_finish_jra"] = chakukaisu3_from_bytes(data, 145)

    # コース種別別着度数（7種類）
    track_offsets = [163, 181, 199, 217, 235, 253, 271]
    for i, offset in enumerate(track_offsets):
        track_name = TRACK_NAMES[i]
        result[f"horse_finish_{track_name}"] = chakukaisu3_from_bytes(data, offset)

    # 状態別着度数（12種類）
    condition_offsets = [289, 307, 325, 343, 361, 379, 397, 415, 433, 451, 469, 487]
    for i, offset in enumerate(condition_offsets):
        condition_name = CONDITION_NAMES[i]
        result[f"horse_finish_{condition_name}"] = chakukaisu3_from_bytes(data, offset)

    # 芝距離別着度数（9種類）
    turf_distance_offsets = [505, 523, 541, 559, 577, 595, 613, 631, 649]
    for i, offset in enumerate(turf_distance_offsets):
        distance_name = DISTANCE_BANDS[i]
        result[f"horse_finish_turf_{distance_name}"] = chakukaisu3_from_bytes(
            data, offset
        )

    # ダート距離別着度数（9種類）
    dirt_distance_offsets = [667, 685, 703, 721, 739, 757, 775, 793, 811]
    for i, offset in enumerate(dirt_distance_offsets):
        distance_name = DISTANCE_BANDS[i]
        result[f"horse_finish_dirt_{distance_name}"] = chakukaisu3_from_bytes(
            data, offset
        )

    # 芝競馬場別着度数（10種類）
    turf_venue_offsets = [829, 847, 865, 883, 901, 919, 937, 955, 973, 991]
    for i, offset in enumerate(turf_venue_offsets):
        venue_name = VENUE_NAMES[i]
        result[f"horse_finish_{venue_name}_turf"] = chakukaisu3_from_bytes(data, offset)

    # ダート競馬場別着度数（10種類）
    dirt_venue_offsets = [1009, 1027, 1045, 1063, 1081, 1099, 1117, 1135, 1153, 1171]
    for i, offset in enumerate(dirt_venue_offsets):
        venue_name = VENUE_NAMES[i]
        result[f"horse_finish_{venue_name}_dirt"] = chakukaisu3_from_bytes(data, offset)

    # 障害競馬場別着度数（10種類）
    steeple_venue_offsets = [
        1189,
        1207,
        1225,
        1243,
        1261,
        1279,
        1297,
        1315,
        1333,
        1351,
    ]
    for i, offset in enumerate(steeple_venue_offsets):
        venue_name = VENUE_NAMES[i]
        result[f"horse_finish_{venue_name}_steeple"] = chakukaisu3_from_bytes(
            data, offset
        )

    # 脚質（4種類）
    running_style_offsets = [1369, 1372, 1375, 1378]
    for i, offset in enumerate(running_style_offsets):
        style_name = RUNNING_STYLE_NAMES[i]
        result[f"horse_running_style_{style_name}"] = (
            parse_int(extract_string(data, offset, 3)) or 0
        )

    # レース数
    result["horse_race_count"] = parse_int(extract_string(data, 1381, 3))

    return result


def _parse_hon_ruikeisei(data: bytes, base_offset: int, prefix: str) -> dict[str, Any]:
    """JV_CK_HON_RUIKEISEI_INFO（1220バイト）をパース.

    Args:
        data: バイト配列
        base_offset: セクションの開始オフセット
        prefix: フィールド名のプレフィックス（例: "jockey_year_"）

    Returns:
        パース結果の辞書
    """
    result: dict[str, Any] = {}

    # 基本情報
    result[f"{prefix}set_year"] = parse_int(extract_string(data, base_offset + 0, 4))
    result[f"{prefix}prize_flat"] = parse_int(extract_string(data, base_offset + 4, 10))
    result[f"{prefix}prize_steeple"] = parse_int(
        extract_string(data, base_offset + 14, 10)
    )
    result[f"{prefix}prize_flat_added"] = parse_int(
        extract_string(data, base_offset + 24, 10)
    )
    result[f"{prefix}prize_steeple_added"] = parse_int(
        extract_string(data, base_offset + 34, 10)
    )

    # コース種別別着度数
    result[f"{prefix}finish_turf"] = _chakukaisu5(data, base_offset + 44)
    result[f"{prefix}finish_dirt"] = _chakukaisu5(data, base_offset + 74)
    result[f"{prefix}finish_steeple"] = _chakukaisu4(data, base_offset + 104)

    # 芝距離別着度数（9種類）
    turf_distance_base = base_offset + 128
    for i, offset in enumerate(range(turf_distance_base, turf_distance_base + 216, 24)):
        distance_name = DISTANCE_BANDS[i]
        result[f"{prefix}finish_turf_{distance_name}"] = _chakukaisu4(data, offset)

    # ダート距離別着度数（9種類）
    dirt_distance_base = base_offset + 344
    for i, offset in enumerate(range(dirt_distance_base, dirt_distance_base + 216, 24)):
        distance_name = DISTANCE_BANDS[i]
        result[f"{prefix}finish_dirt_{distance_name}"] = _chakukaisu4(data, offset)

    # 芝競馬場別着度数（10種類）
    turf_venue_base = base_offset + 560
    for i, offset in enumerate(range(turf_venue_base, turf_venue_base + 240, 24)):
        venue_name = VENUE_NAMES[i]
        result[f"{prefix}finish_{venue_name}_turf"] = _chakukaisu4(data, offset)

    # ダート競馬場別着度数（10種類）
    dirt_venue_base = base_offset + 800
    for i, offset in enumerate(range(dirt_venue_base, dirt_venue_base + 240, 24)):
        venue_name = VENUE_NAMES[i]
        result[f"{prefix}finish_{venue_name}_dirt"] = _chakukaisu4(data, offset)

    # 障害競馬場別着度数（10種類）
    steeple_venue_base = base_offset + 1040
    for i, offset in enumerate(range(steeple_venue_base, steeple_venue_base + 180, 18)):
        venue_name = VENUE_NAMES[i]
        result[f"{prefix}finish_{venue_name}_steeple"] = chakukaisu3_from_bytes(
            data, offset
        )

    return result


def _parse_sei_ruikei(data: bytes, base_offset: int, prefix: str) -> dict[str, Any]:
    """SEI_RUIKEI_INFO（60バイト）をパース.

    Args:
        data: バイト配列
        base_offset: セクションの開始オフセット
        prefix: フィールド名のプレフィックス（例: "owner_year_"）

    Returns:
        パース結果の辞書
    """
    result: dict[str, Any] = {}

    result[f"{prefix}set_year"] = parse_int(extract_string(data, base_offset + 0, 4))
    result[f"{prefix}prize_main"] = parse_int(extract_string(data, base_offset + 4, 10))
    result[f"{prefix}prize_added"] = parse_int(
        extract_string(data, base_offset + 14, 10)
    )
    result[f"{prefix}finish"] = chakukaisu6_from_bytes(data, base_offset + 24)

    return result


def parse_ck(data: bytes) -> Optional[dict[str, Any]]:
    """出走別着度数レコード（CK）をパース.

    JV-Data の CK レコードをパースし、
    race_entry_stats テーブルに投入するための辞書を返す。

    SNPN（新フォーマット）は 6870 バイト、
    SNAP（旧フォーマット）は 6864 バイト。
    差分は生産者セクションのみ（BreederCode/BreederName が短い）。

    Args:
        data: バイト配列（Shift-JISエンコーディング）

    Returns:
        パース結果の辞書。パース失敗時はNone。
    """
    if len(data) < CK_SIZE_OLD:
        logger.warning(
            "CK record too short: %d bytes (expected >= %d)", len(data), CK_SIZE_OLD
        )
        return None

    is_new_format = len(data) >= CK_SIZE_NEW

    try:
        # レコードヘッダ
        header = parse_record_header(data)
        if header is None or header.record_spec != "CK":
            return None

        result: dict[str, Any] = {
            "record_spec": "CK",
            "data_division": header.record_type,
            "jv_created_date": (
                ymd_to_date(
                    f"{header.make_date.year}{header.make_date.month}{header.make_date.day}"
                )
                if header.make_date
                else None
            ),
        }

        # レースID
        race_id = RACE_ID.from_bytes(data, 11)
        result["race_id"] = {
            "year": race_id.year,
            "month_day": race_id.month_day,
            "jyo_cd": race_id.jyo_cd,
            "kaiji": race_id.kaiji,
            "nichiji": race_id.nichiji,
            "race_num": race_id.race_num,
        }

        # 馬セクション
        horse_data = _parse_horse_section(data)
        result.update(horse_data)

        # 騎手セクション
        jockey_cd = extract_string(data, 1384, 5).strip()
        jockey_name = extract_string(data, 1389, 34).strip()
        result["jockey_cd"] = jockey_cd
        result["jockey_name"] = jockey_name

        # 騎手年度成績
        jockey_year_data = _parse_hon_ruikeisei(data, 1423, "jockey_year_")
        result.update(jockey_year_data)

        # 騎手通算成績
        jockey_career_data = _parse_hon_ruikeisei(data, 2643, "jockey_career_")
        result.update(jockey_career_data)

        # 調教師セクション
        trainer_cd = extract_string(data, 3863, 5).strip()
        trainer_name = extract_string(data, 3868, 34).strip()
        result["trainer_cd"] = trainer_cd
        result["trainer_name"] = trainer_name

        # 調教師年度成績
        trainer_year_data = _parse_hon_ruikeisei(data, 3902, "trainer_year_")
        result.update(trainer_year_data)

        # 調教師通算成績
        trainer_career_data = _parse_hon_ruikeisei(data, 5122, "trainer_career_")
        result.update(trainer_career_data)

        # 馬主セクション
        owner_cd = extract_string(data, 6342, 6).strip()
        owner_name_co = extract_string(data, 6348, 64).strip()
        owner_name = extract_string(data, 6412, 64).strip()
        result["owner_cd"] = owner_cd
        result["owner_name_co"] = owner_name_co
        result["owner_name"] = owner_name

        # 馬主年度成績
        owner_year_data = _parse_sei_ruikei(data, 6476, "owner_year_")
        result.update(owner_year_data)

        # 馬主通算成績
        owner_career_data = _parse_sei_ruikei(data, 6536, "owner_career_")
        result.update(owner_career_data)

        # 生産者セクション
        # SNPN（新）: BreederCode=8, BreederName_Co=72, BreederName=72
        # SNAP（旧）: BreederCode=6, BreederName_Co=70, BreederName=70 (計 −6B)
        if is_new_format:
            breeder_cd = extract_string(data, 6596, 8).strip()
            breeder_name_co = extract_string(data, 6604, 72).strip()
            breeder_name = extract_string(data, 6676, 72).strip()
            ruikei_base = 6748
        else:
            breeder_cd = extract_string(data, 6596, 6).strip()
            breeder_name_co = extract_string(data, 6602, 70).strip()
            breeder_name = extract_string(data, 6672, 70).strip()
            ruikei_base = 6742  # 6748 - 6

        result["breeder_cd"] = breeder_cd
        result["breeder_name_co"] = breeder_name_co
        result["breeder_name"] = breeder_name

        # 生産者年度成績
        breeder_year_data = _parse_sei_ruikei(data, ruikei_base, "breeder_year_")
        result.update(breeder_year_data)

        # 生産者通算成績
        breeder_career_data = _parse_sei_ruikei(
            data, ruikei_base + 60, "breeder_career_"
        )
        result.update(breeder_career_data)

        return result

    except Exception as e:
        logger.exception(f"Failed to parse CK record: {e}")
        return None
