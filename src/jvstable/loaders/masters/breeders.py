"""生産者（breeders）UPSERT."""

import json
from typing import Any, Dict, List, Optional

from sqlalchemy import text
from sqlalchemy.engine import Engine

from jvstable.loaders.masters._common import dedupe_rows_by_key

Conn = Any


def upsert_breeder(
    engine: Engine,
    data: Dict[str, Any],
    *,
    conn: Optional[Conn] = None,
    is_stub: bool = False,
) -> None:
    """breeders を UPSERT。参照先不在時は is_stub=TRUE で挿入する用。JV_BR_BREEDER フル仕様対応."""
    breeder_cd = data.get("breeder_cd")
    if not breeder_cd:
        return
    breeder_name = (data.get("breeder_name") or "").strip() or str(breeder_cd)
    breeder_name_co = (data.get("breeder_name_co") or "").strip() or None
    breeder_name_phonetic = (data.get("breeder_name_phonetic") or "").strip() or None
    breeder_name_eng = (data.get("breeder_name_eng") or "").strip() or None
    address = (data.get("address") or "").strip() or None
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
    params = {
        "breeder_cd": breeder_cd,
        "breeder_name": breeder_name,
        "breeder_name_co": breeder_name_co,
        "breeder_name_phonetic": breeder_name_phonetic,
        "breeder_name_eng": breeder_name_eng,
        "address": address,
        "current_season_record": current_season_record,
        "career_record": career_record,
        "is_stub": is_stub,
    }
    stmt = text("""
                INSERT INTO breeders (
                    breeder_cd, breeder_name, breeder_name_co, breeder_name_phonetic,
                    breeder_name_eng, address, current_season_record, career_record, is_stub
                )
                VALUES (
                    :breeder_cd, :breeder_name, :breeder_name_co, :breeder_name_phonetic,
                    :breeder_name_eng, :address, CAST(:current_season_record AS jsonb), CAST(:career_record AS jsonb), :is_stub
                )
                ON CONFLICT (breeder_cd) DO UPDATE SET
                    breeder_name = EXCLUDED.breeder_name,
                    breeder_name_co = EXCLUDED.breeder_name_co,
                    breeder_name_phonetic = EXCLUDED.breeder_name_phonetic,
                    breeder_name_eng = EXCLUDED.breeder_name_eng,
                    address = EXCLUDED.address,
                    current_season_record = EXCLUDED.current_season_record,
                    career_record = EXCLUDED.career_record,
                    is_stub = EXCLUDED.is_stub,
                    updated_at = CURRENT_TIMESTAMP
            """)
    if conn is not None:
        conn.execute(stmt, params)
    else:
        with engine.begin() as c:
            c.execute(stmt, params)


def _breeder_row_params(
    data: Dict[str, Any], i: int, is_stub: bool = False
) -> Optional[Dict[str, Any]]:
    """1件分の breeders 用パラメータを接尾辞 _i 付きで返す。breeder_cd が無ければ None."""
    breeder_cd = data.get("breeder_cd")
    if not breeder_cd:
        return None
    breeder_name = (data.get("breeder_name") or "").strip() or str(breeder_cd)

    def _j(raw: Any) -> Optional[str]:
        return json.dumps(raw, ensure_ascii=False) if raw is not None else None

    return {
        f"breeder_cd_{i}": breeder_cd,
        f"breeder_name_{i}": breeder_name,
        f"breeder_name_co_{i}": (data.get("breeder_name_co") or "").strip() or None,
        f"breeder_name_phonetic_{i}": (data.get("breeder_name_phonetic") or "").strip()
        or None,
        f"breeder_name_eng_{i}": (data.get("breeder_name_eng") or "").strip() or None,
        f"address_{i}": (data.get("address") or "").strip() or None,
        f"current_season_record_{i}": _j(data.get("current_season_record")),
        f"career_record_{i}": _j(data.get("career_record")),
        f"is_stub_{i}": is_stub,
    }


def upsert_breeders_batch(
    conn: Conn,
    rows: List[Dict[str, Any]],
    *,
    is_stub: bool = False,
) -> None:
    """breeders を複数行で 1 回の INSERT ON CONFLICT で UPSERT する。conn 必須."""
    if not rows:
        return
    rows = dedupe_rows_by_key(rows, "breeder_cd")
    if not rows:
        return
    params_list: List[Dict[str, Any]] = []
    idx = 0
    for data in rows:
        p = _breeder_row_params(data, idx, is_stub=is_stub)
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
        f"(:breeder_cd_{i}, :breeder_name_{i}, :breeder_name_co_{i}, :breeder_name_phonetic_{i},"
        f" :breeder_name_eng_{i}, :address_{i}, CAST(:current_season_record_{i} AS jsonb), CAST(:career_record_{i} AS jsonb), :is_stub_{i})"
        for i in range(n)
    ]
    stmt = text(
        "INSERT INTO breeders (breeder_cd, breeder_name, breeder_name_co, breeder_name_phonetic,"
        " breeder_name_eng, address, current_season_record, career_record, is_stub) VALUES "
        + ", ".join(placeholders)
        + """
        ON CONFLICT (breeder_cd) DO UPDATE SET
            breeder_name = EXCLUDED.breeder_name,
            breeder_name_co = EXCLUDED.breeder_name_co,
            breeder_name_phonetic = EXCLUDED.breeder_name_phonetic,
            breeder_name_eng = EXCLUDED.breeder_name_eng,
            address = EXCLUDED.address,
            current_season_record = EXCLUDED.current_season_record,
            career_record = EXCLUDED.career_record,
            is_stub = EXCLUDED.is_stub,
            updated_at = CURRENT_TIMESTAMP
        """
    )
    conn.execute(stmt, flat)
