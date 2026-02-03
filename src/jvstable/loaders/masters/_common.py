"""マスタ UPSERT 共通ユーティリティ."""

from typing import Any, Dict, List

# バッチ UPSERT の1回あたり件数
MASTER_BATCH_UPSERT_SIZE = 200


def dedupe_rows_by_key(rows: List[Dict[str, Any]], key: str) -> List[Dict[str, Any]]:
    """CONFLICT キーで重複を除く。同一キーは最後の行を採用する（upsert の意味と一致）。"""
    seen: Dict[str, Dict[str, Any]] = {}
    for data in rows:
        k = data.get(key)
        if k is not None:
            seen[k] = data
    return list(seen.values())
