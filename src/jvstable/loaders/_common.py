"""共通ヘルパ（race_id 文字列化、オッズ値変換、日時変換、grade_cd 正規化など）."""

import logging
from datetime import datetime
from typing import Any, Dict, Optional

from jvstable.infra.error_logging import log_etl_error

logger = logging.getLogger(__name__)

# races.chk_grade_cd で許可されている値（JV-Data コード表 2003.グレードコード: A〜L, スペース）
_ALLOWED_GRADE_CD = frozenset(("A", "B", "C", "D", "E", "F", "G", "H", "L", " "))


def normalize_grade_cd(grade_cd: Optional[str]) -> Optional[str]:
    """DB 制約 chk_grade_cd に合うよう grade_cd を正規化する。未知コードは NULL とする（Fail-Soft）。"""
    if grade_cd is None:
        return None
    v = grade_cd.strip()
    if v and v not in _ALLOWED_GRADE_CD:
        log_etl_error(
            None,
            process_name="normalize_grade_cd",
            error_type="UnknownCode",
            error_message=f"未知の grade_cd を NULL に正規化: {v!r}",
            source_table="races",
            error_data={"grade_cd": v},
        )
        return None
    return v if v in _ALLOWED_GRADE_CD else None


def race_id_string_from_dict(
    race_id_dict: Optional[Dict[str, Any]],
) -> Optional[str]:
    """race_id 辞書（year, month_day, jyo_cd, kaiji, nichiji, race_num）から 12 文字の race_id を返す."""
    if not race_id_dict:
        return None
    year = race_id_dict.get("year", "")
    month_day = race_id_dict.get("month_day", "")
    jyo_cd = race_id_dict.get("jyo_cd", "")
    kaiji = race_id_dict.get("kaiji", "").zfill(2)
    nichiji = race_id_dict.get("nichiji", "").zfill(2)
    race_num = race_id_dict.get("race_num", "").zfill(2)
    if not all([year, month_day, jyo_cd, kaiji, nichiji, race_num]):
        return None
    race_id = f"{year}{jyo_cd}{kaiji}{nichiji}{race_num}"
    return race_id if len(race_id) == 12 else None


def odds_from_jv_data(raw: Any) -> Optional[float]:
    """JV-Data のオッズ（整数で小数第1位まで保持、例: 3521=352.1）を倍率に変換する。÷10 時にエラーは None を返す。"""
    if raw is None:
        return None
    try:
        if isinstance(raw, str):
            s = raw.strip()
            if not s:
                return None
            if "." in s:
                num = float(s)
            else:
                num = int(s)
        elif isinstance(raw, (int, float)):
            num = raw
        else:
            return None
        result = round(float(num) / 10.0, 2)
        if result < 0 or not float("-inf") < result < float("inf"):
            return None
        return result
    except (ValueError, TypeError, OverflowError):
        return None


def announcement_timestamp_from_race_date_and_time(
    race_date: str, announcement_time: str
) -> Optional[datetime]:
    """race_date (YYYY-MM-DD) と announcement_time (MMDDHHMM) から TIMESTAMP を返す."""
    if (
        not race_date
        or not announcement_time
        or len(race_date) < 10
        or len(announcement_time) < 8
    ):
        return None
    try:
        year = int(race_date[:4])
        month = int(announcement_time[0:2])
        day = int(announcement_time[2:4])
        hour = int(announcement_time[4:6])
        minute = int(announcement_time[6:8])
        return datetime(year, month, day, hour, minute, 0)
    except (ValueError, TypeError):
        return None
