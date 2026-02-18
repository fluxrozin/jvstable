"""マスタ UPSERT 共通ユーティリティ."""

from typing import Any


def dedupe_rows_by_key(rows: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    """CONFLICT キーで重複を除く。同一キーは最後の行を採用する（upsert の意味と一致）。"""
    seen: dict[str, dict[str, Any]] = {}
    for data in rows:
        k = data.get(key)
        if k is not None:
            seen[k] = data
    return list(seen.values())
