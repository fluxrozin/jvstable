"""データマイニング系パーサー（DM, TM）.

タイム型データマイニング予想（DM）と対戦型データマイニング予想（TM）のパーサーを提供する。
"""

import logging
from typing import Any, Optional

from jvstable.parsers._common import (
    RECORD_ID,
    extract_string,
    race_id_from_data,
    ymd_to_date,
)

logger = logging.getLogger(__name__)

__all__ = ["parse_dm", "parse_tm"]


def parse_dm(data: bytes) -> Optional[dict[str, Any]]:
    """タイム型データマイニング予想（DM / JV_DM_INFO）をパースする.

    JVData_Struct.cs JV_DM_INFO: head(11), RACE_ID(16), MakeHM(4), DMInfo[18](15*18), crlf(2)=303B.
    DM_INFO: Umaban(2), DMTime(5), DMGosaP(4), DMGosaM(4)=15B.
    """
    if len(data) < 303:
        if len(data) >= 11:
            header = RECORD_ID.from_bytes(data, 0)
            if header.record_spec == "DM":
                race_id = race_id_from_data(data, 11)
                logger.warning(
                    "DMレコードのデータが途中で切れています: race_id=%s, 期待=303バイト, 実際=%sバイト",
                    race_id or "不明",
                    len(data),
                )
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "DM":
        return None
    race_id = race_id_from_data(data, 11)
    if not race_id:
        return None
    prediction_phase = (header.record_type or "").strip() or "1"
    make_ymd = header.make_date
    made_date = (
        ymd_to_date(
            (make_ymd.year or "") + (make_ymd.month or "") + (make_ymd.day or "")
        )
        if make_ymd
        else None
    )
    made_hm = extract_string(data, 27, 4) if len(data) >= 31 else ""
    entries: list[dict[str, Any]] = []
    for i in range(18):
        off = 31 + i * 15
        if off + 15 > len(data):
            logger.warning(
                "DMレコードのデータが途中で切れています: race_id=%s, 期待=18頭分, 実際=%s頭分まで読めました",
                race_id,
                i,
            )
            break
        umaban_bytes = data[off : off + 2]
        umaban_s = extract_string(data, off, 2).strip()

        horse_number = None
        if umaban_s and umaban_s.isdigit():
            horse_number = int(umaban_s)
            if horse_number < 1 or horse_number > 18:
                if len(umaban_bytes) == 2:
                    horse_number_val = int.from_bytes(umaban_bytes, byteorder="little")
                    if 1 <= horse_number_val <= 18:
                        horse_number = horse_number_val
                    else:
                        horse_number_val_be = int.from_bytes(
                            umaban_bytes, byteorder="big"
                        )
                        if 1 <= horse_number_val_be <= 18:
                            horse_number = horse_number_val_be

                if horse_number is None or horse_number < 1 or horse_number > 18:
                    continue
        else:
            if len(umaban_bytes) == 2:
                horse_number_val = int.from_bytes(umaban_bytes, byteorder="little")
                if 1 <= horse_number_val <= 18:
                    horse_number = horse_number_val
                else:
                    horse_number_val_be = int.from_bytes(umaban_bytes, byteorder="big")
                    if 1 <= horse_number_val_be <= 18:
                        horse_number = horse_number_val_be

            if horse_number is None:
                continue
        dm_time = extract_string(data, off + 2, 5)
        dm_error_plus = extract_string(data, off + 7, 4)
        dm_error_minus = extract_string(data, off + 11, 4)
        if not dm_time and not dm_error_plus and not dm_error_minus:
            continue
        entries.append(
            {
                "race_id": race_id,
                "horse_number": horse_number,
                "prediction_phase": prediction_phase,
                "dm_time": dm_time or None,
                "dm_error_plus": dm_error_plus or None,
                "dm_error_minus": dm_error_minus or None,
                "made_date": made_date,
                "made_hm": made_hm or None,
            }
        )
    return {
        "record_spec": "DM",
        "race_id": race_id,
        "prediction_phase": prediction_phase,
        "made_date": made_date,
        "made_hm": made_hm,
        "entries": entries,
    }


def parse_tm(data: bytes) -> Optional[dict[str, Any]]:
    """対戦型データマイニング予想（TM / JV_TM_INFO）をパースする.

    JVData_Struct.cs JV_TM_INFO: head(11), RACE_ID(16), MakeHM(4), TMInfo[18](6*18), crlf(2)=141B.
    TM_INFO: Umaban(2), TMScore(4)=6B.
    """
    if len(data) < 141:
        if len(data) >= 11:
            header = RECORD_ID.from_bytes(data, 0)
            if header.record_spec == "TM":
                race_id = race_id_from_data(data, 11)
                logger.warning(
                    "TMレコードのデータが途中で切れています: race_id=%s, 期待=141バイト, 実際=%sバイト",
                    race_id or "不明",
                    len(data),
                )
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "TM":
        return None
    race_id = race_id_from_data(data, 11)
    if not race_id:
        return None
    prediction_phase = (header.record_type or "").strip() or "1"
    make_ymd = header.make_date
    made_date = (
        ymd_to_date(
            (make_ymd.year or "") + (make_ymd.month or "") + (make_ymd.day or "")
        )
        if make_ymd
        else None
    )
    made_hm = extract_string(data, 27, 4) if len(data) >= 31 else ""
    entries: list[dict[str, Any]] = []
    for i in range(18):
        off = 31 + i * 6
        if off + 6 > len(data):
            logger.warning(
                "TMレコードのデータが途中で切れています: race_id=%s, 期待=18頭分, 実際=%s頭分まで読めました",
                race_id,
                i,
            )
            break
        umaban_bytes = data[off : off + 2]
        umaban_s = extract_string(data, off, 2).strip()

        horse_number = None
        if umaban_s and umaban_s.isdigit():
            horse_number = int(umaban_s)
            if horse_number < 1 or horse_number > 18:
                if len(umaban_bytes) == 2:
                    horse_number_val = int.from_bytes(umaban_bytes, byteorder="little")
                    if 1 <= horse_number_val <= 18:
                        horse_number = horse_number_val
                    else:
                        horse_number_val_be = int.from_bytes(
                            umaban_bytes, byteorder="big"
                        )
                        if 1 <= horse_number_val_be <= 18:
                            horse_number = horse_number_val_be

                if horse_number is None or horse_number < 1 or horse_number > 18:
                    continue
        else:
            if len(umaban_bytes) == 2:
                horse_number_val = int.from_bytes(umaban_bytes, byteorder="little")
                if 1 <= horse_number_val <= 18:
                    horse_number = horse_number_val
                else:
                    horse_number_val_be = int.from_bytes(umaban_bytes, byteorder="big")
                    if 1 <= horse_number_val_be <= 18:
                        horse_number = horse_number_val_be

            if horse_number is None:
                continue
        tm_score = extract_string(data, off + 2, 4)
        if not tm_score:
            continue
        entries.append(
            {
                "race_id": race_id,
                "horse_number": horse_number,
                "prediction_phase": prediction_phase,
                "tm_score": tm_score,
                "made_date": made_date,
                "made_hm": made_hm or None,
            }
        )
    return {
        "record_spec": "TM",
        "race_id": race_id,
        "prediction_phase": prediction_phase,
        "made_date": made_date,
        "made_hm": made_hm,
        "entries": entries,
    }
