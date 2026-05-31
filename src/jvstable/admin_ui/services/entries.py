"""出馬表データ取得サービス."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import OperationalError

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

# トラックコード → 名称（code_masters 準拠）
TRACK_NAME_MAP: dict[str, str] = {
    # 平地 芝
    "10": "芝・直線",
    "11": "芝・左",
    "12": "芝・左・外",
    "13": "芝・左・内外",
    "14": "芝・左・外内",
    "15": "芝・左・内2周",
    "16": "芝・左・外2周",
    "17": "芝・右",
    "18": "芝・右・外",
    "19": "芝・右・内外",
    "20": "芝・右・外内",
    "21": "芝・右・内2周",
    "22": "芝・右・外2周",
    # 平地 ダート・サンド
    "23": "ダート・左",
    "24": "ダート・右",
    "25": "ダート・左・内",
    "26": "ダート・右・外",
    "27": "サンド・左",
    "28": "サンド・右",
    "29": "ダート・直線",
    # 障害
    "51": "障害・芝・襷",
    "52": "障害・芝ダ",
    "53": "障害・芝・左",
    "54": "障害・芝",
    "55": "障害・芝・外",
    "56": "障害・芝・外内",
    "57": "障害・芝・内外",
    "58": "障害・芝・内2周+",
    "59": "障害・芝・外2周+",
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


# 天候コード → 名称
WEATHER_NAME_MAP: dict[str, str] = {
    "1": "晴",
    "2": "曇",
    "3": "雨",
    "4": "小雨",
    "5": "雪",
    "6": "小雪",
}

# 異常区分（exception_cd）→ 出馬表表示用ラベル（レース前離脱のみ）
EXCEPTION_LABEL_MAP: dict[str, str] = {
    "1": "出走取消",
    "2": "発走除外",
    "3": "競走除外",
}

# 馬場状態コード → 名称（芝・ダート共通）
CONDITION_NAME_MAP: dict[str, str] = {
    "1": "良",
    "2": "稍重",
    "3": "重",
    "4": "不良",
}

# ダート・サンド系トラックコード（馬場状態に track_moisture を使用）
_DIRT_TRACK_CDS: frozenset[str] = frozenset({"23", "24", "25", "26", "27", "28", "29"})


def get_weather_name(weather_cd: str | None) -> str:
    """天候コードから名称を返す."""
    if not weather_cd or weather_cd == "0":
        return ""
    return WEATHER_NAME_MAP.get(weather_cd, "")


def get_exception_label(exception_cd: str | None, is_cancelled: bool | None) -> str:
    """取消・除外の表示ラベルを返す（該当なしなら空文字）."""
    if exception_cd and exception_cd in EXCEPTION_LABEL_MAP:
        return EXCEPTION_LABEL_MAP[exception_cd]
    if is_cancelled:
        return "取消"
    return ""


def get_condition_name(
    track_cd: str | None,
    track_condition_cd: str | None,
    track_moisture: str | None,
) -> str:
    """トラック種別に応じた馬場状態名称を返す.

    芝系 → track_condition_cd、ダート系 → track_moisture を参照する。
    """
    if track_cd in _DIRT_TRACK_CDS:
        cd = track_moisture
    else:
        cd = track_condition_cd
    if not cd or cd == "0":
        return ""
    return CONDITION_NAME_MAP.get(cd, "")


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
                        r.race_name_netkeiba,
                        r.grade_cd,
                        r.distance,
                        r.track_cd,
                        r.start_time,
                        r.entry_count,
                        r.starter_count,
                        r.weather_cd,
                        r.track_condition_cd,
                        r.track_moisture,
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
            race["weather_name"] = get_weather_name(race.get("weather_cd"))
            race["condition_name"] = get_condition_name(
                race.get("track_cd"),
                race.get("track_condition_cd"),
                race.get("track_moisture"),
            )
            # 発走時刻の整形（HHMM → HH:MM）
            st = race.get("start_time") or ""
            if len(st) == 4:
                race["start_time_fmt"] = f"{st[:2]}:{st[2:]}"
            else:
                race["start_time_fmt"] = st
            races.append(race)

        return races
    except OperationalError as e:
        logger.warning("レース一覧取得エラー: DB接続不可 (%s)", e.orig)
        return []
    except Exception:
        logger.exception("レース一覧取得エラー")
        return []


def get_race_entries(
    race_id: str,
    *,
    include_cancelled: bool = False,
) -> list[dict[str, Any]]:
    """指定レースの出走馬一覧を取得.

    Args:
        race_id: レースID（12桁）
        include_cancelled: True のとき出走取消・発走除外・競走除外も含める

    Returns:
        出走馬情報のリスト（horse_number順）
    """
    cancelled_filter = ""
    if not include_cancelled:
        cancelled_filter = """
                      AND COALESCE(re.is_cancelled, false) = false
                      AND COALESCE(re.exception_cd, '0') NOT IN ('1', '2', '3')"""

    engine = create_engine_from_env()
    try:
        with engine.connect() as conn:
            rows = conn.execute(
                text(f"""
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
                        rex.kb_discourse_evaluation,
                        re.body_weight,
                        re.weight_diff,
                        re.weight_diff_sign,
                        COALESCE(NULLIF(re.odds, 0), o.odds_value) AS odds,
                        COALESCE(NULLIF(re.popularity, 0), o.popularity) AS popularity,
                        re.post_final_position,
                        re.post_time,
                        re.post_margin_cd,
                        re.exception_cd,
                        re.is_cancelled
                    FROM race_entries re
                    LEFT JOIN race_entries_extra rex
                        ON re.race_id = rex.race_id
                        AND re.horse_number = rex.horse_number
                    LEFT JOIN odds o
                        ON o.race_id = re.race_id
                        AND o.odds_type = 'win'
                        AND o.horse_number_1 = re.horse_number
                        AND o.race_date = re.race_date
                    WHERE re.race_id = :race_id
                    {cancelled_filter}
                    ORDER BY re.horse_number
                """),
                {"race_id": race_id},
            ).fetchall()

        entries: list[dict[str, Any]] = []
        for row in rows:
            entry = dict(row._mapping)
            entry["exception_label"] = get_exception_label(
                entry.get("exception_cd"),
                entry.get("is_cancelled"),
            )
            entries.append(entry)
        return entries
    except OperationalError as e:
        logger.warning("出走馬一覧取得エラー: DB接続不可 (%s)", e.orig)
        return []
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
    except OperationalError as e:
        logger.warning("日付一覧取得エラー: DB接続不可 (%s)", e.orig)
        return []
    except Exception:
        logger.exception("日付一覧取得エラー")
        return []
