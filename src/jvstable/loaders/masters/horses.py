"""競走馬（horses）UPSERT - insertmanyvalues 最適化版."""

from __future__ import annotations

import json
from datetime import date as date_type
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
)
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
_horses_table = Table(
    "horses",
    _metadata,
    Column("horse_cd", String(10), primary_key=True),
    Column("horse_name", String(36)),
    Column("horse_name_phonetic", String(36)),
    Column("horse_name_eng", String(80)),
    Column("birth_date", Date),
    Column("horse_sex_cd", String(1)),
    Column("breed_cd", String(1)),
    Column("coat_color_cd", String(2)),
    Column("horse_symbol_cd", String(2)),
    Column("belonging_cd", String(1)),
    Column("status", String(10)),
    Column("record_type", String(1)),
    Column("registration_date", Date),
    Column("deletion_date", Date),
    Column("jra_facility_flag", String(1)),
    Column("trainer_cd", String(5)),
    Column("trainer_short_name", String(8)),
    Column("invitation_area", String(20)),
    Column("breeder_cd", String(5)),
    Column("breeder_name", String(72)),
    Column("birthplace_name", String(20)),
    Column("owner_cd", String(6)),
    Column("owner_name", String(64)),
    Column("total_flat_prize", Numeric),
    Column("total_steeple_prize", Numeric),
    Column("total_flat_added_prize", Numeric),
    Column("total_steeple_added_prize", Numeric),
    Column("total_flat_obtained_prize", Numeric),
    Column("total_steeple_obtained_prize", Numeric),
    Column("finish_total", JSONB),
    Column("finish_jra", JSONB),
    Column("finish_count_by_track", JSONB),
    Column("finish_count_by_condition", JSONB),
    Column("finish_count_by_distance", JSONB),
    Column("running_style_front_count", Integer),
    Column("running_style_stalker_count", Integer),
    Column("running_style_closer_count", Integer),
    Column("running_style_finisher_count", Integer),
    Column("race_count", Integer),
    Column("breeding_num", String(8)),
    Column("sire_cd", String(10)),
    Column("sire_name", String(36)),
    Column("dam_cd", String(10)),
    Column("dam_name", String(36)),
    Column("sire_sire_cd", String(10)),
    Column("sire_sire_name", String(36)),
    Column("sire_dam_cd", String(10)),
    Column("sire_dam_name", String(36)),
    Column("dam_sire_cd", String(10)),
    Column("dam_sire_name", String(36)),
    Column("dam_dam_cd", String(10)),
    Column("dam_dam_name", String(36)),
    Column("sire_sire_sire_cd", String(10)),
    Column("sire_sire_sire_name", String(36)),
    Column("sire_sire_dam_cd", String(10)),
    Column("sire_sire_dam_name", String(36)),
    Column("sire_dam_sire_cd", String(10)),
    Column("sire_dam_sire_name", String(36)),
    Column("sire_dam_dam_cd", String(10)),
    Column("sire_dam_dam_name", String(36)),
    Column("dam_sire_sire_cd", String(10)),
    Column("dam_sire_sire_name", String(36)),
    Column("dam_sire_dam_cd", String(10)),
    Column("dam_sire_dam_name", String(36)),
    Column("dam_dam_sire_cd", String(10)),
    Column("dam_dam_sire_name", String(36)),
    Column("dam_dam_dam_cd", String(10)),
    Column("dam_dam_dam_name", String(36)),
    Column("is_stub", Boolean),
)


def _prepare_horse_row(
    data: Dict[str, Any], is_stub: bool = False
) -> Optional[Dict[str, Any]]:
    """horses 用のパラメータを準備する。horse_cd がなければ None."""
    horse_cd = data.get("horse_cd")
    if not horse_cd:
        return None
    horse_name = (data.get("horse_name") or "").strip() or str(horse_cd)
    deletion_type = data.get("deletion_type")
    status = (
        "retired"
        if deletion_type == "1"
        else "active"
        if deletion_type == "0"
        else None
    )

    def _json_val(col: str) -> Optional[str]:
        val = data.get(col)
        return json.dumps(val, ensure_ascii=False) if val is not None else None

    return {
        "horse_cd": horse_cd,
        "horse_name": horse_name,
        "horse_name_phonetic": data.get("horse_name_phonetic"),
        "horse_name_eng": data.get("horse_name_eng"),
        "birth_date": _parse_date(data.get("birth_date")),
        "horse_sex_cd": data.get("horse_sex_cd"),
        "breed_cd": data.get("breed_cd"),
        "coat_color_cd": data.get("coat_color_cd"),
        "horse_symbol_cd": data.get("horse_symbol_cd"),
        "belonging_cd": data.get("belonging_cd"),
        "status": status,
        "record_type": data.get("record_type"),
        "registration_date": _parse_date(data.get("registration_date")),
        "deletion_date": _parse_date(data.get("deletion_date")),
        "jra_facility_flag": data.get("jra_facility_flag"),
        "trainer_cd": data.get("trainer_cd"),
        "trainer_short_name": data.get("trainer_short_name"),
        "invitation_area": data.get("invitation_area"),
        "breeder_cd": data.get("breeder_cd"),
        "breeder_name": data.get("breeder_name"),
        "birthplace_name": data.get("birthplace_name"),
        "owner_cd": data.get("owner_cd"),
        "owner_name": data.get("owner_name"),
        "total_flat_prize": data.get("total_flat_prize"),
        "total_steeple_prize": data.get("total_steeple_prize"),
        "total_flat_added_prize": data.get("total_flat_added_prize"),
        "total_steeple_added_prize": data.get("total_steeple_added_prize"),
        "total_flat_obtained_prize": data.get("total_flat_obtained_prize"),
        "total_steeple_obtained_prize": data.get("total_steeple_obtained_prize"),
        "finish_total": _json_val("finish_total"),
        "finish_jra": _json_val("finish_jra"),
        "finish_count_by_track": _json_val("finish_count_by_track"),
        "finish_count_by_condition": _json_val("finish_count_by_condition"),
        "finish_count_by_distance": _json_val("finish_count_by_distance"),
        "running_style_front_count": data.get("running_style_front_count"),
        "running_style_stalker_count": data.get("running_style_stalker_count"),
        "running_style_closer_count": data.get("running_style_closer_count"),
        "running_style_finisher_count": data.get("running_style_finisher_count"),
        "race_count": data.get("race_count"),
        "breeding_num": data.get("breeding_num"),
        "sire_cd": data.get("sire_cd"),
        "sire_name": data.get("sire_name"),
        "dam_cd": data.get("dam_cd"),
        "dam_name": data.get("dam_name"),
        "sire_sire_cd": data.get("sire_sire_cd"),
        "sire_sire_name": data.get("sire_sire_name"),
        "sire_dam_cd": data.get("sire_dam_cd"),
        "sire_dam_name": data.get("sire_dam_name"),
        "dam_sire_cd": data.get("dam_sire_cd"),
        "dam_sire_name": data.get("dam_sire_name"),
        "dam_dam_cd": data.get("dam_dam_cd"),
        "dam_dam_name": data.get("dam_dam_name"),
        "sire_sire_sire_cd": data.get("sire_sire_sire_cd"),
        "sire_sire_sire_name": data.get("sire_sire_sire_name"),
        "sire_sire_dam_cd": data.get("sire_sire_dam_cd"),
        "sire_sire_dam_name": data.get("sire_sire_dam_name"),
        "sire_dam_sire_cd": data.get("sire_dam_sire_cd"),
        "sire_dam_sire_name": data.get("sire_dam_sire_name"),
        "sire_dam_dam_cd": data.get("sire_dam_dam_cd"),
        "sire_dam_dam_name": data.get("sire_dam_dam_name"),
        "dam_sire_sire_cd": data.get("dam_sire_sire_cd"),
        "dam_sire_sire_name": data.get("dam_sire_sire_name"),
        "dam_sire_dam_cd": data.get("dam_sire_dam_cd"),
        "dam_sire_dam_name": data.get("dam_sire_dam_name"),
        "dam_dam_sire_cd": data.get("dam_dam_sire_cd"),
        "dam_dam_sire_name": data.get("dam_dam_sire_name"),
        "dam_dam_dam_cd": data.get("dam_dam_dam_cd"),
        "dam_dam_dam_name": data.get("dam_dam_dam_name"),
        "is_stub": is_stub,
    }


def upsert_horse(
    engine: Engine,
    data: Dict[str, Any],
    *,
    conn: Optional[Conn] = None,
    is_stub: bool = False,
) -> None:
    """horses を UPSERT（競走馬マスタ1609バイトフル対応）。"""
    row = _prepare_horse_row(data, is_stub=is_stub)
    if not row:
        return
    stmt = pg_insert(_horses_table).values([row])
    stmt = stmt.on_conflict_do_update(
        index_elements=["horse_cd"],
        set_={
            col.name: stmt.excluded[col.name]
            for col in _horses_table.columns
            if col.name != "horse_cd"
        },
    )
    if conn is not None:
        conn.execute(stmt)
    else:
        with engine.begin() as c:
            c.execute(stmt)


def upsert_horses_batch(
    conn: Conn,
    rows: List[Dict[str, Any]],
    *,
    is_stub: bool = False,
) -> None:
    """horses を複数行で insertmanyvalues で UPSERT する。conn 必須."""
    if not rows:
        return
    rows = dedupe_rows_by_key(rows, "horse_cd")
    if not rows:
        return
    valid_rows: List[Dict[str, Any]] = []
    for data in rows:
        row = _prepare_horse_row(data, is_stub=is_stub)
        if row:
            valid_rows.append(row)
    if not valid_rows:
        return
    stmt = pg_insert(_horses_table).values(valid_rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["horse_cd"],
        set_={
            col.name: stmt.excluded[col.name]
            for col in _horses_table.columns
            if col.name != "horse_cd"
        },
    )
    conn.execute(stmt)


# 後方互換性のため、古い関数名を維持（内部テスト用）
def _horse_row_params(
    data: Dict[str, Any], i: int, is_stub: bool = False
) -> Optional[Dict[str, Any]]:
    """1件分の horses 用パラメータを接尾辞 _i 付きで返す。horse_cd が無ければ None.

    注意: この関数は後方互換性のために残されています。新規コードでは使用しないでください。
    """
    horse_cd = data.get("horse_cd")
    if not horse_cd:
        return None
    horse_name = (data.get("horse_name") or "").strip() or str(horse_cd)
    deletion_type = data.get("deletion_type")
    status = (
        "retired"
        if deletion_type == "1"
        else "active"
        if deletion_type == "0"
        else None
    )

    def _j(col: str) -> Optional[str]:
        val = data.get(col)
        return json.dumps(val, ensure_ascii=False) if val is not None else None

    return {
        f"horse_cd_{i}": horse_cd,
        f"horse_name_{i}": horse_name,
        f"horse_name_phonetic_{i}": data.get("horse_name_phonetic"),
        f"horse_name_eng_{i}": data.get("horse_name_eng"),
        f"birth_date_{i}": data.get("birth_date"),
        f"horse_sex_cd_{i}": data.get("horse_sex_cd"),
        f"breed_cd_{i}": data.get("breed_cd"),
        f"coat_color_cd_{i}": data.get("coat_color_cd"),
        f"horse_symbol_cd_{i}": data.get("horse_symbol_cd"),
        f"belonging_cd_{i}": data.get("belonging_cd"),
        f"status_{i}": status,
        f"record_type_{i}": data.get("record_type"),
        f"registration_date_{i}": data.get("registration_date"),
        f"deletion_date_{i}": data.get("deletion_date"),
        f"jra_facility_flag_{i}": data.get("jra_facility_flag"),
        f"trainer_cd_{i}": data.get("trainer_cd"),
        f"trainer_short_name_{i}": data.get("trainer_short_name"),
        f"invitation_area_{i}": data.get("invitation_area"),
        f"breeder_cd_{i}": data.get("breeder_cd"),
        f"breeder_name_{i}": data.get("breeder_name"),
        f"birthplace_name_{i}": data.get("birthplace_name"),
        f"owner_cd_{i}": data.get("owner_cd"),
        f"owner_name_{i}": data.get("owner_name"),
        f"total_flat_prize_{i}": data.get("total_flat_prize"),
        f"total_steeple_prize_{i}": data.get("total_steeple_prize"),
        f"total_flat_added_prize_{i}": data.get("total_flat_added_prize"),
        f"total_steeple_added_prize_{i}": data.get("total_steeple_added_prize"),
        f"total_flat_obtained_prize_{i}": data.get("total_flat_obtained_prize"),
        f"total_steeple_obtained_prize_{i}": data.get("total_steeple_obtained_prize"),
        f"finish_total_{i}": _j("finish_total"),
        f"finish_jra_{i}": _j("finish_jra"),
        f"finish_count_by_track_{i}": _j("finish_count_by_track"),
        f"finish_count_by_condition_{i}": _j("finish_count_by_condition"),
        f"finish_count_by_distance_{i}": _j("finish_count_by_distance"),
        f"running_style_front_count_{i}": data.get("running_style_front_count"),
        f"running_style_stalker_count_{i}": data.get("running_style_stalker_count"),
        f"running_style_closer_count_{i}": data.get("running_style_closer_count"),
        f"running_style_finisher_count_{i}": data.get("running_style_finisher_count"),
        f"race_count_{i}": data.get("race_count"),
        f"breeding_num_{i}": data.get("breeding_num"),
        f"sire_cd_{i}": data.get("sire_cd"),
        f"sire_name_{i}": data.get("sire_name"),
        f"dam_cd_{i}": data.get("dam_cd"),
        f"dam_name_{i}": data.get("dam_name"),
        f"sire_sire_cd_{i}": data.get("sire_sire_cd"),
        f"sire_sire_name_{i}": data.get("sire_sire_name"),
        f"sire_dam_cd_{i}": data.get("sire_dam_cd"),
        f"sire_dam_name_{i}": data.get("sire_dam_name"),
        f"dam_sire_cd_{i}": data.get("dam_sire_cd"),
        f"dam_sire_name_{i}": data.get("dam_sire_name"),
        f"dam_dam_cd_{i}": data.get("dam_dam_cd"),
        f"dam_dam_name_{i}": data.get("dam_dam_name"),
        f"sire_sire_sire_cd_{i}": data.get("sire_sire_sire_cd"),
        f"sire_sire_sire_name_{i}": data.get("sire_sire_sire_name"),
        f"sire_sire_dam_cd_{i}": data.get("sire_sire_dam_cd"),
        f"sire_sire_dam_name_{i}": data.get("sire_sire_dam_name"),
        f"sire_dam_sire_cd_{i}": data.get("sire_dam_sire_cd"),
        f"sire_dam_sire_name_{i}": data.get("sire_dam_sire_name"),
        f"sire_dam_dam_cd_{i}": data.get("sire_dam_dam_cd"),
        f"sire_dam_dam_name_{i}": data.get("sire_dam_dam_name"),
        f"dam_sire_sire_cd_{i}": data.get("dam_sire_sire_cd"),
        f"dam_sire_sire_name_{i}": data.get("dam_sire_sire_name"),
        f"dam_sire_dam_cd_{i}": data.get("dam_sire_dam_cd"),
        f"dam_sire_dam_name_{i}": data.get("dam_sire_dam_name"),
        f"dam_dam_sire_cd_{i}": data.get("dam_dam_sire_cd"),
        f"dam_dam_sire_name_{i}": data.get("dam_dam_sire_name"),
        f"dam_dam_dam_cd_{i}": data.get("dam_dam_dam_cd"),
        f"dam_dam_dam_name_{i}": data.get("dam_dam_dam_name"),
        f"is_stub_{i}": is_stub,
    }
