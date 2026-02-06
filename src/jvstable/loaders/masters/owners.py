"""馬主（owners）UPSERT - insertmanyvalues 最適化版."""

from __future__ import annotations

from datetime import date as date_type
from typing import Any, Dict, List, Optional

from sqlalchemy import Boolean, Column, Date, MetaData, String, Table
from sqlalchemy.dialects.postgresql import JSONB, insert as pg_insert
from sqlalchemy.engine import Engine

from jvstable.loaders.masters._common import dedupe_rows_by_key

Conn = Any


def _parse_date(val: str | None) -> date_type | None:
    """YYYY-MM-DD 形式の文字列を datetime.date に変換する。"""
    if not val or val.strip() == "":
        return None
    try:
        return date_type.fromisoformat(val)
    except ValueError:
        return None


# テーブル定義（insertmanyvalues 用）
_metadata = MetaData()
_owners_table = Table(
    "owners",
    _metadata,
    Column("owner_cd", String(6), primary_key=True),
    Column("owner_name", String(64)),
    Column("owner_name_co", String(64)),
    Column("owner_name_phonetic", String(50)),
    Column("owner_name_eng", String(80)),
    Column("racing_colors", String(60)),
    Column("current_season_record", JSONB),
    Column("career_record", JSONB),
    Column("is_stub", Boolean),
    Column("jv_created_date", Date),
)


def _prepare_owner_row(
    data: Dict[str, Any], is_stub: bool = False
) -> Optional[Dict[str, Any]]:
    """owners 用のパラメータを準備する。owner_cd がなければ None."""
    owner_cd = data.get("owner_cd")
    if not owner_cd:
        return None
    owner_name = (data.get("owner_name") or "").strip() or str(owner_cd)

    return {
        "owner_cd": owner_cd,
        "owner_name": owner_name,
        "owner_name_co": (data.get("owner_name_co") or "").strip() or None,
        "owner_name_phonetic": (data.get("owner_name_phonetic") or "").strip() or None,
        "owner_name_eng": (data.get("owner_name_eng") or "").strip() or None,
        "racing_colors": (data.get("racing_colors") or "").strip() or None,
        "current_season_record": data.get("current_season_record"),
        "career_record": data.get("career_record"),
        "is_stub": is_stub,
        "jv_created_date": _parse_date(data.get("jv_created_date")),
    }


def upsert_owner(
    engine: Engine,
    data: Dict[str, Any],
    *,
    conn: Optional[Conn] = None,
    is_stub: bool = False,
) -> None:
    """owners を UPSERT（馬主マスタ477バイトフル対応）。"""
    row = _prepare_owner_row(data, is_stub=is_stub)
    if not row:
        return
    stmt = pg_insert(_owners_table).values([row])
    stmt = stmt.on_conflict_do_update(
        index_elements=["owner_cd"],
        set_={
            col.name: stmt.excluded[col.name]
            for col in _owners_table.columns
            if col.name != "owner_cd"
        },
    )
    if conn is not None:
        conn.execute(stmt)
    else:
        with engine.begin() as c:
            c.execute(stmt)


def upsert_owners_batch(
    conn: Conn,
    rows: List[Dict[str, Any]],
    *,
    is_stub: bool = False,
) -> None:
    """owners を複数行で insertmanyvalues で UPSERT する。conn 必須."""
    if not rows:
        return
    rows = dedupe_rows_by_key(rows, "owner_cd")
    if not rows:
        return
    valid_rows: List[Dict[str, Any]] = []
    for data in rows:
        row = _prepare_owner_row(data, is_stub=is_stub)
        if row:
            valid_rows.append(row)
    if not valid_rows:
        return
    stmt = pg_insert(_owners_table).values(valid_rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["owner_cd"],
        set_={
            col.name: stmt.excluded[col.name]
            for col in _owners_table.columns
            if col.name != "owner_cd"
        },
    )
    conn.execute(stmt)


# 後方互換性のため残す
def _owner_row_params(
    data: Dict[str, Any], i: int, is_stub: bool = False
) -> Optional[Dict[str, Any]]:
    """1件分の owners 用パラメータを接尾辞 _i 付きで返す。owner_cd が無ければ None."""
    owner_cd = data.get("owner_cd")
    if not owner_cd:
        return None
    owner_name = (data.get("owner_name") or "").strip() or str(owner_cd)

    return {
        f"owner_cd_{i}": owner_cd,
        f"owner_name_{i}": owner_name,
        f"owner_name_co_{i}": (data.get("owner_name_co") or "").strip() or None,
        f"owner_name_phonetic_{i}": (data.get("owner_name_phonetic") or "").strip()
        or None,
        f"owner_name_eng_{i}": (data.get("owner_name_eng") or "").strip() or None,
        f"racing_colors_{i}": (data.get("racing_colors") or "").strip() or None,
        f"current_season_record_{i}": data.get("current_season_record"),
        f"career_record_{i}": data.get("career_record"),
        f"is_stub_{i}": is_stub,
        f"jv_created_date_{i}": data.get("jv_created_date"),
    }
