"""速報系データの反映（0B11/0B14/0B20）.

WH→race_entries.body_weight, WE/TC/CC→races, AV/JC→race_entries,
0B20 H1/H6→ticket_sales_history.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Dict, List

from sqlalchemy import text

logger = logging.getLogger(__name__)


def apply_wh_body_weight(
    conn: Any,
    rows: List[Dict[str, Any]],
) -> int:
    """WH（馬体重）の行を race_entries に反映する. body_weight が 0/999 の場合は NULL にする."""
    count = 0
    for row in rows:
        race_id = row.get("race_id")
        race_date = row.get("race_date")
        horse_number = row.get("horse_number")
        body_weight = row.get("body_weight")
        weight_diff_sign = row.get("weight_diff_sign")
        weight_diff = row.get("weight_diff")
        if not race_id or not race_date or horse_number is None:
            continue
        if body_weight is not None and (body_weight == 0 or body_weight == 999):
            body_weight = None
        if weight_diff is not None and weight_diff == 999:
            weight_diff = None
        r = conn.execute(
            text("""
                UPDATE race_entries SET
                    body_weight = :body_weight,
                    weight_diff_sign = :weight_diff_sign,
                    weight_diff = :weight_diff,
                    updated_at = CURRENT_TIMESTAMP
                WHERE race_id = :race_id AND horse_number = :horse_number AND race_date = CAST(:race_date AS date)
            """),
            {
                "race_id": race_id,
                "race_date": str(race_date),
                "horse_number": horse_number,
                "body_weight": body_weight,
                "weight_diff_sign": weight_diff_sign,
                "weight_diff": weight_diff,
            },
        )
        count += r.rowcount
    return count


def apply_we_weather(
    conn: Any,
    record: Dict[str, Any],
) -> int:
    """WE（天候馬場）を races に反映する. race_id_prefix に一致する全レースを更新."""
    prefix = record.get("race_id_prefix")
    if not prefix:
        return 0
    weather_cd = record.get("weather_cd")
    track_condition_cd = record.get("track_condition_cd")
    weather_cd_before = record.get("weather_cd_before")
    track_condition_cd_before = record.get("track_condition_cd_before")
    r = conn.execute(
        text("""
            UPDATE races SET
                weather_cd = COALESCE(:weather_cd, weather_cd),
                track_condition_cd = COALESCE(:track_condition_cd, track_condition_cd),
                weather_cd_before = COALESCE(:weather_cd_before, weather_cd_before),
                track_condition_cd_before = COALESCE(:track_condition_cd_before, track_condition_cd_before),
                updated_at = CURRENT_TIMESTAMP
            WHERE race_id LIKE :prefix_pattern
        """),
        {
            "prefix_pattern": prefix + "%",
            "weather_cd": weather_cd,
            "track_condition_cd": track_condition_cd,
            "weather_cd_before": weather_cd_before,
            "track_condition_cd_before": track_condition_cd_before,
        },
    )
    return r.rowcount


def apply_av_exception(
    conn: Any,
    record: Dict[str, Any],
) -> int:
    """AV（出走取消・競走除外）を race_entries に反映する."""
    race_id = record.get("race_id")
    race_date = record.get("race_date")
    horse_number = record.get("horse_number")
    exception_cd = record.get("exception_cd") or "1"
    if not race_id or not race_date or horse_number is None:
        return 0
    r = conn.execute(
        text("""
            UPDATE race_entries SET
                exception_cd = :exception_cd,
                is_cancelled = TRUE,
                updated_at = CURRENT_TIMESTAMP
            WHERE race_id = :race_id AND horse_number = :horse_number AND race_date = CAST(:race_date AS date)
        """),
        {
            "race_id": race_id,
            "race_date": str(race_date),
            "horse_number": horse_number,
            "exception_cd": exception_cd,
        },
    )
    return r.rowcount


def apply_jc_jockey_change(
    conn: Any,
    record: Dict[str, Any],
) -> int:
    """JC（騎手変更）を race_entries に反映する. 変更後を現行、変更前を _before に保存."""
    race_id = record.get("race_id")
    race_date = record.get("race_date")
    horse_number = record.get("horse_number")
    if not race_id or not race_date or horse_number is None:
        return 0
    r = conn.execute(
        text("""
            UPDATE race_entries SET
                jockey_cd = COALESCE(:jockey_cd, jockey_cd),
                jockey_name = COALESCE(:jockey_name, jockey_name),
                apprentice_cd = COALESCE(:apprentice_cd, apprentice_cd),
                jockey_cd_before = COALESCE(:jockey_cd_before, jockey_cd_before),
                jockey_name_before = COALESCE(:jockey_name_before, jockey_name_before),
                apprentice_cd_before = COALESCE(:apprentice_cd_before, apprentice_cd_before),
                updated_at = CURRENT_TIMESTAMP
            WHERE race_id = :race_id AND horse_number = :horse_number AND race_date = CAST(:race_date AS date)
        """),
        {
            "race_id": race_id,
            "race_date": str(race_date),
            "horse_number": horse_number,
            "jockey_cd": record.get("jockey_cd"),
            "jockey_name": record.get("jockey_name"),
            "apprentice_cd": record.get("apprentice_cd"),
            "jockey_cd_before": record.get("jockey_cd_before"),
            "jockey_name_before": record.get("jockey_name_before"),
            "apprentice_cd_before": record.get("apprentice_cd_before"),
        },
    )
    return r.rowcount


def apply_tc_start_time(
    conn: Any,
    record: Dict[str, Any],
) -> int:
    """TC（発走時刻変更）を races に反映する."""
    race_id = record.get("race_id")
    start_time = record.get("start_time")
    start_time_before = record.get("start_time_before")
    if not race_id:
        return 0
    r = conn.execute(
        text("""
            UPDATE races SET
                start_time = COALESCE(:start_time, start_time),
                start_time_before = COALESCE(:start_time_before, start_time_before),
                updated_at = CURRENT_TIMESTAMP
            WHERE race_id = :race_id
        """),
        {
            "race_id": race_id,
            "start_time": start_time,
            "start_time_before": start_time_before,
        },
    )
    return r.rowcount


def apply_cc_course_change(
    conn: Any,
    record: Dict[str, Any],
) -> int:
    """CC（コース変更）を races に反映する."""
    race_id = record.get("race_id")
    distance = record.get("distance")
    track_cd = record.get("track_cd")
    distance_before = record.get("distance_before")
    track_cd_before = record.get("track_cd_before")
    if not race_id:
        return 0
    r = conn.execute(
        text("""
            UPDATE races SET
                distance = COALESCE(:distance, distance),
                track_cd = COALESCE(:track_cd, track_cd),
                distance_before = COALESCE(:distance_before, distance_before),
                track_cd_before = COALESCE(:track_cd_before, track_cd_before),
                updated_at = CURRENT_TIMESTAMP
            WHERE race_id = :race_id
        """),
        {
            "race_id": race_id,
            "distance": distance,
            "track_cd": track_cd,
            "distance_before": distance_before,
            "track_cd_before": track_cd_before,
        },
    )
    return r.rowcount


def insert_ticket_sales_history(
    conn: Any,
    race_id: str,
    announcement_time: datetime,
    win_total: int = 0,
    place_total: int = 0,
    quinella_bracket_total: int = 0,
    quinella_total: int = 0,
    wide_total: int = 0,
    exacta_total: int = 0,
    trio_total: int = 0,
    trifecta_total: int = 0,
) -> None:
    """ticket_sales_history に1件 INSERT. announcement_time は取得時刻（JST）で渡す。時系列で積み上げるため UPSERT は行わない."""
    total_turnover = (
        win_total
        + place_total
        + quinella_bracket_total
        + quinella_total
        + wide_total
        + exacta_total
        + trio_total
        + trifecta_total
    )
    conn.execute(
        text("""
            INSERT INTO ticket_sales_history (
                race_id, announcement_time,
                win_total, place_total, quinella_bracket_total, quinella_total,
                wide_total, exacta_total, trio_total, trifecta_total, total_turnover
            ) VALUES (
                :race_id, :announcement_time,
                :win_total, :place_total, :quinella_bracket_total, :quinella_total,
                :wide_total, :exacta_total, :trio_total, :trifecta_total, :total_turnover
            )
        """),
        {
            "race_id": race_id,
            "announcement_time": announcement_time,
            "win_total": win_total,
            "place_total": place_total,
            "quinella_bracket_total": quinella_bracket_total,
            "quinella_total": quinella_total,
            "wide_total": wide_total,
            "exacta_total": exacta_total,
            "trio_total": trio_total,
            "trifecta_total": trifecta_total,
            "total_turnover": total_turnover,
        },
    )
