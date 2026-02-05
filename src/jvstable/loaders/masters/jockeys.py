"""騎手（jockeys）UPSERT - insertmanyvalues 最適化版."""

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
_jockeys_table = Table(
    "jockeys",
    _metadata,
    Column("jockey_cd", String(5), primary_key=True),
    Column("jockey_name", String(34)),
    Column("jockey_name_phonetic", String(30)),
    Column("jockey_name_eng", String(80)),
    Column("jockey_short_name", String(8)),
    Column("birth_date", Date),
    Column("gender_cd", String(1)),
    Column("license_cd", String(1)),
    Column("apprentice_cd", String(1)),
    Column("region_cd", String(1)),
    Column("belonging_cd", String(1)),
    Column("invitation_area", String(20)),
    Column("trainer_cd", String(5)),
    Column("trainer_short_name", String(8)),
    Column("issue_date", Date),
    Column("deletion_date", Date),
    Column("deletion_type", String(1)),
    Column("record_type", String(1)),
    Column("license_history", JSONB),
    Column("race_debut_history", JSONB),
    Column("recent_results", JSONB),
    Column("current_season_record", JSONB),
    Column("prior_season_record", JSONB),
    Column("career_record", JSONB),
    Column("is_stub", Boolean),
)


def _prepare_jockey_row(
    data: Dict[str, Any], is_stub: bool = False
) -> Optional[Dict[str, Any]]:
    """jockeys 用のパラメータを準備する。jockey_cd がなければ None."""
    jockey_cd = data.get("jockey_cd")
    if not jockey_cd:
        return None
    jockey_name = (data.get("jockey_name") or "").strip() or str(jockey_cd)

    def _json_val(col: str) -> Optional[str]:
        val = data.get(col)
        return json.dumps(val, ensure_ascii=False) if val is not None else None

    return {
        "jockey_cd": jockey_cd,
        "jockey_name": jockey_name,
        "jockey_name_phonetic": data.get("jockey_name_phonetic"),
        "jockey_name_eng": data.get("jockey_name_eng"),
        "jockey_short_name": data.get("jockey_short_name"),
        "birth_date": _parse_date(data.get("birth_date")),
        "gender_cd": data.get("gender_cd"),
        "license_cd": data.get("license_cd"),
        "apprentice_cd": data.get("apprentice_cd"),
        "region_cd": data.get("region_cd"),
        "belonging_cd": data.get("belonging_cd"),
        "invitation_area": data.get("invitation_area"),
        "trainer_cd": data.get("trainer_cd"),
        "trainer_short_name": data.get("trainer_short_name"),
        "issue_date": _parse_date(data.get("issue_date")),
        "deletion_date": _parse_date(data.get("deletion_date")),
        "deletion_type": data.get("deletion_type"),
        "record_type": data.get("record_type"),
        "license_history": _json_val("license_history"),
        "race_debut_history": _json_val("race_debut_history"),
        "recent_results": _json_val("recent_results"),
        "current_season_record": _json_val("current_season_record"),
        "prior_season_record": _json_val("prior_season_record"),
        "career_record": _json_val("career_record"),
        "is_stub": is_stub,
    }


def upsert_jockey(
    engine: Engine,
    data: Dict[str, Any],
    *,
    conn: Optional[Conn] = None,
    is_stub: bool = False,
) -> None:
    """jockeys を UPSERT（騎手マスタ4173バイトフル対応）。"""
    row = _prepare_jockey_row(data, is_stub=is_stub)
    if not row:
        return
    stmt = pg_insert(_jockeys_table).values([row])
    stmt = stmt.on_conflict_do_update(
        index_elements=["jockey_cd"],
        set_={
            col.name: stmt.excluded[col.name]
            for col in _jockeys_table.columns
            if col.name != "jockey_cd"
        },
    )
    if conn is not None:
        conn.execute(stmt)
    else:
        with engine.begin() as c:
            c.execute(stmt)


def upsert_jockeys_batch(
    conn: Conn,
    rows: List[Dict[str, Any]],
    *,
    is_stub: bool = False,
) -> None:
    """jockeys を複数行で insertmanyvalues で UPSERT する。conn 必須."""
    if not rows:
        return
    rows = dedupe_rows_by_key(rows, "jockey_cd")
    if not rows:
        return
    valid_rows: List[Dict[str, Any]] = []
    for data in rows:
        row = _prepare_jockey_row(data, is_stub=is_stub)
        if row:
            valid_rows.append(row)
    if not valid_rows:
        return
    stmt = pg_insert(_jockeys_table).values(valid_rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["jockey_cd"],
        set_={
            col.name: stmt.excluded[col.name]
            for col in _jockeys_table.columns
            if col.name != "jockey_cd"
        },
    )
    conn.execute(stmt)


# 後方互換性のため残す
def _jockey_row_params(
    data: Dict[str, Any], i: int, is_stub: bool = False
) -> Optional[Dict[str, Any]]:
    """1件分の jockeys 用パラメータを接尾辞 _i 付きで返す。jockey_cd が無ければ None."""
    jockey_cd = data.get("jockey_cd")
    if not jockey_cd:
        return None
    jockey_name = (data.get("jockey_name") or "").strip() or str(jockey_cd)

    def _j(col: str) -> Optional[str]:
        val = data.get(col)
        return json.dumps(val, ensure_ascii=False) if val is not None else None

    return {
        f"jockey_cd_{i}": jockey_cd,
        f"jockey_name_{i}": jockey_name,
        f"jockey_name_phonetic_{i}": data.get("jockey_name_phonetic"),
        f"jockey_name_eng_{i}": data.get("jockey_name_eng"),
        f"jockey_short_name_{i}": data.get("jockey_short_name"),
        f"birth_date_{i}": data.get("birth_date"),
        f"gender_cd_{i}": data.get("gender_cd"),
        f"license_cd_{i}": data.get("license_cd"),
        f"apprentice_cd_{i}": data.get("apprentice_cd"),
        f"region_cd_{i}": data.get("region_cd"),
        f"belonging_cd_{i}": data.get("belonging_cd"),
        f"invitation_area_{i}": data.get("invitation_area"),
        f"trainer_cd_{i}": data.get("trainer_cd"),
        f"trainer_short_name_{i}": data.get("trainer_short_name"),
        f"issue_date_{i}": data.get("issue_date"),
        f"deletion_date_{i}": data.get("deletion_date"),
        f"deletion_type_{i}": data.get("deletion_type"),
        f"record_type_{i}": data.get("record_type"),
        f"license_history_{i}": _j("license_history"),
        f"race_debut_history_{i}": _j("race_debut_history"),
        f"recent_results_{i}": _j("recent_results"),
        f"current_season_record_{i}": _j("current_season_record"),
        f"prior_season_record_{i}": _j("prior_season_record"),
        f"career_record_{i}": _j("career_record"),
        f"is_stub_{i}": is_stub,
    }
