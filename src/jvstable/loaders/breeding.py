"""繁殖馬マスタ（breeding_horses）UPSERT — insertmanyvalues 最適化版.

BLDN ストリームの HN レコードを breeding_horses に投入する。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Column, Date, MetaData, String, Table
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Engine

from jvstable.loaders.masters._common import dedupe_rows_by_key

Conn = Any

_metadata = MetaData()
_breeding_horses_table = Table(
    "breeding_horses",
    _metadata,
    Column("breeding_reg_no", String(8), primary_key=True),
    Column("horse_cd", String(10)),
    Column("horse_name", String(36)),
    Column("horse_name_kana", String(36)),
    Column("horse_name_eng", String(80)),
    Column("birth_year", String(4)),
    Column("sex_cd", String(1)),
    Column("coat_color_cd", String(2)),
    Column("broodmare_type", String(1)),
    Column("import_year", String(4)),
    Column("birthplace_name", String(20)),
    Column("sire_breeding_reg_no", String(8)),
    Column("dam_breeding_reg_no", String(8)),
    Column("jv_created_date", Date),
)


def _prepare_row(data: dict[str, Any]) -> dict[str, Any] | None:
    """1件のHNパース結果をカラム用に正規化する。breeding_reg_no が空なら None."""
    breeding_reg_no = (data.get("breeding_reg_no") or "").strip()
    if not breeding_reg_no:
        return None
    return {
        "breeding_reg_no": breeding_reg_no,
        "horse_cd": (data.get("horse_cd") or "").strip() or None,
        "horse_name": (data.get("horse_name") or "").strip() or None,
        "horse_name_kana": (data.get("horse_name_kana") or "").strip() or None,
        "horse_name_eng": (data.get("horse_name_eng") or "").strip() or None,
        "birth_year": (data.get("birth_year") or "").strip() or None,
        "sex_cd": (data.get("sex_cd") or "").strip() or None,
        "coat_color_cd": (data.get("coat_color_cd") or "").strip() or None,
        "broodmare_type": (data.get("broodmare_type") or "").strip() or None,
        "import_year": (data.get("import_year") or "").strip() or None,
        "birthplace_name": (data.get("birthplace_name") or "").strip() or None,
        "sire_breeding_reg_no": (data.get("sire_breeding_reg_no") or "").strip()
        or None,
        "dam_breeding_reg_no": (data.get("dam_breeding_reg_no") or "").strip() or None,
        "jv_created_date": data.get("jv_created_date"),
    }


def upsert_breeding_horse(
    engine: Engine,
    data: dict[str, Any],
    *,
    conn: Conn | None = None,
) -> None:
    """breeding_horses を UPSERT。HN パース結果を投入する."""
    row = _prepare_row(data)
    if row is None:
        return
    stmt = pg_insert(_breeding_horses_table).values([row])
    stmt = stmt.on_conflict_do_update(
        index_elements=["breeding_reg_no"],
        set_={
            col.name: stmt.excluded[col.name]
            for col in _breeding_horses_table.columns
            if col.name != "breeding_reg_no"
        },
    )
    if conn is not None:
        conn.execute(stmt)
    else:
        with engine.begin() as c:
            c.execute(stmt)


def upsert_breeding_horses_batch(conn: Conn, rows: list[dict[str, Any]]) -> None:
    """breeding_horses を複数行で insertmanyvalues で UPSERT する。conn 必須."""
    if not rows:
        return
    valid_rows: list[dict[str, Any]] = []
    for data in rows:
        row = _prepare_row(data)
        if row is not None:
            valid_rows.append(row)
    if not valid_rows:
        return
    valid_rows = dedupe_rows_by_key(valid_rows, "breeding_reg_no")
    if not valid_rows:
        return
    stmt = pg_insert(_breeding_horses_table).values(valid_rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["breeding_reg_no"],
        set_={
            col.name: stmt.excluded[col.name]
            for col in _breeding_horses_table.columns
            if col.name != "breeding_reg_no"
        },
    )
    conn.execute(stmt)
