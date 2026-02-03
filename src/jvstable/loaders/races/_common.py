"""レース UPSERT 共通ユーティリティ."""

from datetime import time as datetime_time
from typing import Optional


def _hhmm_to_time(s: Optional[str]) -> Optional[datetime_time]:
    """HHMM形式（4桁）の文字列を datetime.time に変換する。無効な場合は None を返す。"""
    if not s or len(s) < 4:
        return None
    try:
        h = int(s[:2])
        m = int(s[2:4])
        if 0 <= h <= 23 and 0 <= m <= 59:
            return datetime_time(h, m, 0)
    except ValueError:
        pass
    return None
