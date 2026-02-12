"""出馬表データ取得サービス."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import text

from jvstable.infra.database import create_engine_from_env

logger = logging.getLogger(__name__)

# 競馬場コード → 名称
COURSE_NAME_MAP: dict[str, str] = {
    "01": "札幌",
    "02": "函館",
    "03": "福島",
    "04": "新潟",
    "05": "東京",
    "06": "中山",
    "07": "中京",
    "08": "京都",
    "09": "阪神",
    "10": "小倉",
}

# トラックコード → 名称
TRACK_NAME_MAP: dict[str, str] = {
    "10": "芝・左",
    "11": "芝・左・内",
    "12": "芝・左・外",
    "13": "芝・左・内→外",
    "14": "芝・左・外→内",
    "17": "芝・右",
    "18": "芝・右・内",
    "19": "芝・右・外",
    "20": "芝・右・内→外",
    "21": "芝・右・外→内",
    "22": "芝・直線",
    "23": "ダート・左",
    "24": "ダート・右",
    "25": "ダート・直線",
    "26": "障害・芝",
    "27": "障害・ダート",
    "29": "芝→ダート",
    "51": "芝・左",
    "52": "芝・右",
}


def get_track_name(track_cd: str | None) -> str:
    """トラックコードから表示名を返す."""
    if not track_cd:
        return ""
    return TRACK_NAME_MAP.get(track_cd, track_cd)


def get_course_name(course_cd: str | None) -> str:
    """競馬場コードから名称を返す."""
    if not course_cd:
        return ""
    return COURSE_NAME_MAP.get(course_cd, course_cd)


def get_races_by_date(race_date: str) -> list[dict[str, Any]]:
    """指定日のレース一覧を取得.

    Args:
        race_date: 日付（YYYY-MM-DD形式）

    Returns:
        レース情報のリスト（course_cd, race_number順）
    """
    engine = create_engine_from_env()
    try:
        with engine.connect() as conn:
            rows = conn.execute(
                text("""
                    SELECT
                        r.race_id,
                        r.race_date,
                        r.course_cd,
                        r.race_number,
                        r.race_name,
                        r.race_name_short_6,
                        r.grade_cd,
                        r.distance,
                        r.track_cd,
                        r.start_time,
                        r.entry_count,
                        r.starter_count,
                        r.weather_cd,
                        r.track_condition_cd,
                        r.status
                    FROM races r
                    WHERE r.race_date = :race_date
                    ORDER BY r.course_cd, r.race_number
                """),
                {"race_date": race_date},
            ).fetchall()

        races = []
        for row in rows:
            race = dict(row._mapping)
            race["course_name"] = get_course_name(race["course_cd"])
            race["track_name"] = get_track_name(race["track_cd"])
            # 発走時刻の整形（HHMM → HH:MM）
            st = race.get("start_time") or ""
            if len(st) == 4:
                race["start_time_fmt"] = f"{st[:2]}:{st[2:]}"
            else:
                race["start_time_fmt"] = st
            races.append(race)

        return races
    except Exception:
        logger.exception("レース一覧取得エラー")
        return []


def get_race_entries(race_id: str) -> list[dict[str, Any]]:
    """指定レースの出走馬一覧を取得.

    Args:
        race_id: レースID（12桁）

    Returns:
        出走馬情報のリスト（horse_number順）
    """
    engine = create_engine_from_env()
    try:
        with engine.connect() as conn:
            rows = conn.execute(
                text("""
                    SELECT
                        re.horse_number,
                        re.bracket_number,
                        re.horse_cd,
                        re.horse_name,
                        re.horse_sex_cd,
                        re.horse_age,
                        re.jockey_cd,
                        re.jockey_name,
                        re.impost_weight,
                        re.body_weight,
                        re.weight_diff,
                        re.weight_diff_sign,
                        re.odds,
                        re.popularity,
                        re.post_final_position,
                        re.post_time,
                        re.post_margin_cd
                    FROM race_entries re
                    WHERE re.race_id = :race_id
                    ORDER BY re.horse_number
                """),
                {"race_id": race_id},
            ).fetchall()

        return [dict(row._mapping) for row in rows]
    except Exception:
        logger.exception("出走馬一覧取得エラー: race_id=%s", race_id)
        return []


def get_available_dates(limit: int = 30) -> list[str]:
    """レースが存在する直近の日付一覧を取得.

    Args:
        limit: 取得件数

    Returns:
        日付文字列のリスト（降順）
    """
    engine = create_engine_from_env()
    try:
        with engine.connect() as conn:
            rows = conn.execute(
                text("""
                    SELECT DISTINCT race_date
                    FROM races
                    ORDER BY race_date DESC
                    LIMIT :limit
                """),
                {"limit": limit},
            ).fetchall()

        return [str(row[0]) for row in rows]
    except Exception:
        logger.exception("日付一覧取得エラー")
        return []
