"""馬主（owners）UPSERT."""

import json
from typing import Any, Dict, List, Optional

from sqlalchemy import text
from sqlalchemy.engine import Engine

from jvstable.loaders.masters._common import dedupe_rows_by_key

Conn = Any


def upsert_owner(
    engine: Engine,
    data: Dict[str, Any],
    *,
    conn: Optional[Conn] = None,
    is_stub: bool = False,
) -> None:
    """owners を UPSERT（馬主マスタ477バイトフル対応）。"""
    owner_cd = data.get("owner_cd")
    if not owner_cd:
        return
    owner_name = (data.get("owner_name") or "").strip() or str(owner_cd)
    owner_name_co = (data.get("owner_name_co") or "").strip() or None
    owner_name_phonetic = (data.get("owner_name_phonetic") or "").strip() or None
    owner_name_eng = (data.get("owner_name_eng") or "").strip() or None
    racing_colors = (data.get("racing_colors") or "").strip() or None
    current_season_record_raw = data.get("current_season_record")
    current_season_record = (
        json.dumps(current_season_record_raw, ensure_ascii=False)
        if current_season_record_raw is not None
        else None
    )
    career_record_raw = data.get("career_record")
    career_record = (
        json.dumps(career_record_raw, ensure_ascii=False)
        if career_record_raw is not None
        else None
    )
    stmt = text("""
                INSERT INTO owners (
                    owner_cd, owner_name, owner_name_co, owner_name_phonetic,
                    owner_name_eng, racing_colors, current_season_record, career_record, is_stub
                )
                VALUES (
                    :owner_cd, :owner_name, :owner_name_co, :owner_name_phonetic,
                    :owner_name_eng, :racing_colors, CAST(:current_season_record AS jsonb), CAST(:career_record AS jsonb), :is_stub
                )
                ON CONFLICT (owner_cd) DO UPDATE SET
                    owner_name = EXCLUDED.owner_name,
                    owner_name_co = EXCLUDED.owner_name_co,
                    owner_name_phonetic = EXCLUDED.owner_name_phonetic,
                    owner_name_eng = EXCLUDED.owner_name_eng,
                    racing_colors = EXCLUDED.racing_colors,
                    current_season_record = EXCLUDED.current_season_record,
                    career_record = EXCLUDED.career_record,
                    is_stub = EXCLUDED.is_stub,
                    updated_at = CURRENT_TIMESTAMP
            """)
    params = {
        "owner_cd": owner_cd,
        "owner_name": owner_name,
        "owner_name_co": owner_name_co,
        "owner_name_phonetic": owner_name_phonetic,
        "owner_name_eng": owner_name_eng,
        "racing_colors": racing_colors,
        "current_season_record": current_season_record,
        "career_record": career_record,
        "is_stub": is_stub,
    }
    if conn is not None:
        conn.execute(stmt, params)
    else:
        with engine.begin() as c:
            c.execute(stmt, params)


def _owner_row_params(
    data: Dict[str, Any], i: int, is_stub: bool = False
) -> Optional[Dict[str, Any]]:
    """1件分の owners 用パラメータを接尾辞 _i 付きで返す。owner_cd が無ければ None."""
    owner_cd = data.get("owner_cd")
    if not owner_cd:
        return None
    owner_name = (data.get("owner_name") or "").strip() or str(owner_cd)

    def _j(raw: Any) -> Optional[str]:
        return json.dumps(raw, ensure_ascii=False) if raw is not None else None

    return {
        f"owner_cd_{i}": owner_cd,
        f"owner_name_{i}": owner_name,
        f"owner_name_co_{i}": (data.get("owner_name_co") or "").strip() or None,
        f"owner_name_phonetic_{i}": (data.get("owner_name_phonetic") or "").strip()
        or None,
        f"owner_name_eng_{i}": (data.get("owner_name_eng") or "").strip() or None,
        f"racing_colors_{i}": (data.get("racing_colors") or "").strip() or None,
        f"current_season_record_{i}": _j(data.get("current_season_record")),
        f"career_record_{i}": _j(data.get("career_record")),
        f"is_stub_{i}": is_stub,
    }


def upsert_owners_batch(
    conn: Conn,
    rows: List[Dict[str, Any]],
    *,
    is_stub: bool = False,
) -> None:
    """owners を複数行で 1 回の INSERT ON CONFLICT で UPSERT する。conn 必須."""
    if not rows:
        return
    rows = dedupe_rows_by_key(rows, "owner_cd")
    if not rows:
        return
    params_list: List[Dict[str, Any]] = []
    idx = 0
    for data in rows:
        p = _owner_row_params(data, idx, is_stub=is_stub)
        if p:
            params_list.append(p)
            idx += 1
    if not params_list:
        return
    n = len(params_list)
    flat: Dict[str, Any] = {}
    for p in params_list:
        flat.update(p)
    placeholders = [
        f"(:owner_cd_{i}, :owner_name_{i}, :owner_name_co_{i}, :owner_name_phonetic_{i},"
        f" :owner_name_eng_{i}, :racing_colors_{i}, CAST(:current_season_record_{i} AS jsonb), CAST(:career_record_{i} AS jsonb), :is_stub_{i})"
        for i in range(n)
    ]
    stmt = text(
        "INSERT INTO owners (owner_cd, owner_name, owner_name_co, owner_name_phonetic,"
        " owner_name_eng, racing_colors, current_season_record, career_record, is_stub) VALUES "
        + ", ".join(placeholders)
        + """
        ON CONFLICT (owner_cd) DO UPDATE SET
            owner_name = EXCLUDED.owner_name,
            owner_name_co = EXCLUDED.owner_name_co,
            owner_name_phonetic = EXCLUDED.owner_name_phonetic,
            owner_name_eng = EXCLUDED.owner_name_eng,
            racing_colors = EXCLUDED.racing_colors,
            current_season_record = EXCLUDED.current_season_record,
            career_record = EXCLUDED.career_record,
            is_stub = EXCLUDED.is_stub,
            updated_at = CURRENT_TIMESTAMP
        """
    )
    conn.execute(stmt, flat)
