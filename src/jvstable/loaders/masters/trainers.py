"""調教師（trainers）UPSERT - insertmanyvalues 最適化版."""

from __future__ import annotations

import json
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
_trainers_table = Table(
    "trainers",
    _metadata,
    Column("trainer_cd", String(5), primary_key=True),
    Column("trainer_name", String(34)),
    Column("trainer_name_phonetic", String(30)),
    Column("trainer_name_eng", String(80)),
    Column("trainer_short_name", String(8)),
    Column("birth_date", Date),
    Column("gender_cd", String(1)),
    Column("region_cd", String(1)),
    Column("belonging_cd", String(1)),
    Column("invitation_area", String(20)),
    Column("issue_date", Date),
    Column("deletion_date", Date),
    Column("deletion_type", String(1)),
    Column("record_type", String(1)),
    Column("recent_results", JSONB),
    Column("current_season_record", JSONB),
    Column("prior_season_record", JSONB),
    Column("career_record", JSONB),
    Column("is_stub", Boolean),
)


def _prepare_trainer_row(
    data: Dict[str, Any], is_stub: bool = False
) -> Optional[Dict[str, Any]]:
    """trainers 用のパラメータを準備する。trainer_cd がなければ None."""
    trainer_cd = data.get("trainer_cd")
    if not trainer_cd:
        return None
    trainer_name = (data.get("trainer_name") or "").strip() or str(trainer_cd)

    def _json_val(col: str) -> Optional[str]:
        val = data.get(col)
        return json.dumps(val, ensure_ascii=False) if val is not None else None

    return {
        "trainer_cd": trainer_cd,
        "trainer_name": trainer_name,
        "trainer_name_phonetic": data.get("trainer_name_phonetic"),
        "trainer_name_eng": data.get("trainer_name_eng"),
        "trainer_short_name": data.get("trainer_short_name"),
        "birth_date": _parse_date(data.get("birth_date")),
        "gender_cd": data.get("gender_cd"),
        "region_cd": data.get("region_cd"),
        "belonging_cd": data.get("belonging_cd"),
        "invitation_area": data.get("invitation_area"),
        "issue_date": _parse_date(data.get("issue_date")),
        "deletion_date": _parse_date(data.get("deletion_date")),
        "deletion_type": data.get("deletion_type"),
        "record_type": data.get("record_type"),
        "recent_results": _json_val("recent_results"),
        "current_season_record": _json_val("current_season_record"),
        "prior_season_record": _json_val("prior_season_record"),
        "career_record": _json_val("career_record"),
        "is_stub": is_stub,
    }


def upsert_trainer(
    engine: Engine,
    data: Dict[str, Any],
    *,
    conn: Optional[Conn] = None,
    is_stub: bool = False,
) -> None:
    """trainers を UPSERT（調教師マスタ3862バイトフル対応）。"""
    row = _prepare_trainer_row(data, is_stub=is_stub)
    if not row:
        return
    stmt = pg_insert(_trainers_table).values([row])
    stmt = stmt.on_conflict_do_update(
        index_elements=["trainer_cd"],
        set_={
            col.name: stmt.excluded[col.name]
            for col in _trainers_table.columns
            if col.name != "trainer_cd"
        },
    )
    if conn is not None:
        conn.execute(stmt)
    else:
        with engine.begin() as c:
            c.execute(stmt)


def upsert_trainers_batch(
    conn: Conn,
    rows: List[Dict[str, Any]],
    *,
    is_stub: bool = False,
) -> None:
    """trainers を複数行で insertmanyvalues で UPSERT する。conn 必須."""
    if not rows:
        return
    rows = dedupe_rows_by_key(rows, "trainer_cd")
    if not rows:
        return
    valid_rows: List[Dict[str, Any]] = []
    for data in rows:
        row = _prepare_trainer_row(data, is_stub=is_stub)
        if row:
            valid_rows.append(row)
    if not valid_rows:
        return
    stmt = pg_insert(_trainers_table).values(valid_rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["trainer_cd"],
        set_={
            col.name: stmt.excluded[col.name]
            for col in _trainers_table.columns
            if col.name != "trainer_cd"
        },
    )
    conn.execute(stmt)


# 後方互換性のため残す
def _trainer_row_params(
    data: Dict[str, Any], i: int, is_stub: bool = False
) -> Optional[Dict[str, Any]]:
    """1件分の trainers 用パラメータを接尾辞 _i 付きで返す。trainer_cd が無ければ None."""
    trainer_cd = data.get("trainer_cd")
    if not trainer_cd:
        return None
    trainer_name = (data.get("trainer_name") or "").strip() or str(trainer_cd)

    def _j(col: str) -> Optional[str]:
        val = data.get(col)
        return json.dumps(val, ensure_ascii=False) if val is not None else None

    return {
        f"trainer_cd_{i}": trainer_cd,
        f"trainer_name_{i}": trainer_name,
        f"trainer_name_phonetic_{i}": data.get("trainer_name_phonetic"),
        f"trainer_name_eng_{i}": data.get("trainer_name_eng"),
        f"trainer_short_name_{i}": data.get("trainer_short_name"),
        f"birth_date_{i}": data.get("birth_date"),
        f"gender_cd_{i}": data.get("gender_cd"),
        f"region_cd_{i}": data.get("region_cd"),
        f"belonging_cd_{i}": data.get("belonging_cd"),
        f"invitation_area_{i}": data.get("invitation_area"),
        f"issue_date_{i}": data.get("issue_date"),
        f"deletion_date_{i}": data.get("deletion_date"),
        f"deletion_type_{i}": data.get("deletion_type"),
        f"record_type_{i}": data.get("record_type"),
        f"recent_results_{i}": _j("recent_results"),
        f"current_season_record_{i}": _j("current_season_record"),
        f"prior_season_record_{i}": _j("prior_season_record"),
        f"career_record_{i}": _j("career_record"),
        f"is_stub_{i}": is_stub,
    }
