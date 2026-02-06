"""生産者（breeders）UPSERT - insertmanyvalues 最適化版."""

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
_breeders_table = Table(
    "breeders",
    _metadata,
    Column("breeder_cd", String(5), primary_key=True),
    Column("breeder_name", String(72)),
    Column("breeder_name_co", String(72)),
    Column("breeder_name_phonetic", String(50)),
    Column("breeder_name_eng", String(80)),
    Column("address", String(100)),
    Column("current_season_record", JSONB),
    Column("career_record", JSONB),
    Column("is_stub", Boolean),
    Column("jv_created_date", Date),
)


def _prepare_breeder_row(
    data: Dict[str, Any], is_stub: bool = False
) -> Optional[Dict[str, Any]]:
    """breeders 用のパラメータを準備する。breeder_cd がなければ None."""
    breeder_cd = data.get("breeder_cd")
    if not breeder_cd:
        return None
    breeder_name = (data.get("breeder_name") or "").strip() or str(breeder_cd)

    return {
        "breeder_cd": breeder_cd,
        "breeder_name": breeder_name,
        "breeder_name_co": (data.get("breeder_name_co") or "").strip() or None,
        "breeder_name_phonetic": (data.get("breeder_name_phonetic") or "").strip()
        or None,
        "breeder_name_eng": (data.get("breeder_name_eng") or "").strip() or None,
        "address": (data.get("address") or "").strip() or None,
        "current_season_record": data.get("current_season_record"),
        "career_record": data.get("career_record"),
        "is_stub": is_stub,
        "jv_created_date": _parse_date(data.get("jv_created_date")),
    }


def upsert_breeder(
    engine: Engine,
    data: Dict[str, Any],
    *,
    conn: Optional[Conn] = None,
    is_stub: bool = False,
) -> None:
    """breeders を UPSERT。参照先不在時は is_stub=TRUE で挿入する用。JV_BR_BREEDER フル仕様対応."""
    row = _prepare_breeder_row(data, is_stub=is_stub)
    if not row:
        return
    stmt = pg_insert(_breeders_table).values([row])
    stmt = stmt.on_conflict_do_update(
        index_elements=["breeder_cd"],
        set_={
            col.name: stmt.excluded[col.name]
            for col in _breeders_table.columns
            if col.name != "breeder_cd"
        },
    )
    if conn is not None:
        conn.execute(stmt)
    else:
        with engine.begin() as c:
            c.execute(stmt)


def upsert_breeders_batch(
    conn: Conn,
    rows: List[Dict[str, Any]],
    *,
    is_stub: bool = False,
) -> None:
    """breeders を複数行で insertmanyvalues で UPSERT する。conn 必須."""
    if not rows:
        return
    rows = dedupe_rows_by_key(rows, "breeder_cd")
    if not rows:
        return
    valid_rows: List[Dict[str, Any]] = []
    for data in rows:
        row = _prepare_breeder_row(data, is_stub=is_stub)
        if row:
            valid_rows.append(row)
    if not valid_rows:
        return
    stmt = pg_insert(_breeders_table).values(valid_rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["breeder_cd"],
        set_={
            col.name: stmt.excluded[col.name]
            for col in _breeders_table.columns
            if col.name != "breeder_cd"
        },
    )
    conn.execute(stmt)


# 後方互換性のため残す
def _breeder_row_params(
    data: Dict[str, Any], i: int, is_stub: bool = False
) -> Optional[Dict[str, Any]]:
    """1件分の breeders 用パラメータを接尾辞 _i 付きで返す。breeder_cd が無ければ None."""
    breeder_cd = data.get("breeder_cd")
    if not breeder_cd:
        return None
    breeder_name = (data.get("breeder_name") or "").strip() or str(breeder_cd)

    return {
        f"breeder_cd_{i}": breeder_cd,
        f"breeder_name_{i}": breeder_name,
        f"breeder_name_co_{i}": (data.get("breeder_name_co") or "").strip() or None,
        f"breeder_name_phonetic_{i}": (data.get("breeder_name_phonetic") or "").strip()
        or None,
        f"breeder_name_eng_{i}": (data.get("breeder_name_eng") or "").strip() or None,
        f"address_{i}": (data.get("address") or "").strip() or None,
        f"current_season_record_{i}": data.get("current_season_record"),
        f"career_record_{i}": data.get("career_record"),
        f"is_stub_{i}": is_stub,
        f"jv_created_date_{i}": data.get("jv_created_date"),
    }
