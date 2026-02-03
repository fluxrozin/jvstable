"""調教師（trainers）UPSERT."""

import json
from typing import Any, Dict, List, Optional

from sqlalchemy import text
from sqlalchemy.engine import Engine

from jvstable.loaders.masters._common import dedupe_rows_by_key

Conn = Any


def upsert_trainer(
    engine: Engine,
    data: Dict[str, Any],
    *,
    conn: Optional[Conn] = None,
    is_stub: bool = False,
) -> None:
    """trainers を UPSERT（調教師マスタ3862バイトフル対応）。"""
    trainer_cd = data.get("trainer_cd")
    if not trainer_cd:
        return
    trainer_name = (data.get("trainer_name") or "").strip() or str(trainer_cd)

    def _json(col: str) -> Optional[str]:
        val = data.get(col)
        return json.dumps(val, ensure_ascii=False) if val is not None else None

    params = {
        "trainer_cd": trainer_cd,
        "trainer_name": trainer_name,
        "trainer_name_phonetic": data.get("trainer_name_phonetic"),
        "trainer_name_eng": data.get("trainer_name_eng"),
        "trainer_short_name": data.get("trainer_short_name"),
        "birth_date": data.get("birth_date"),
        "gender_cd": data.get("gender_cd"),
        "region_cd": data.get("region_cd"),
        "belonging_cd": data.get("belonging_cd"),
        "invitation_area": data.get("invitation_area"),
        "issue_date": data.get("issue_date"),
        "deletion_date": data.get("deletion_date"),
        "deletion_type": data.get("deletion_type"),
        "record_type": data.get("record_type"),
        "recent_results": _json("recent_results"),
        "current_season_record": _json("current_season_record"),
        "prior_season_record": _json("prior_season_record"),
        "career_record": _json("career_record"),
        "is_stub": is_stub,
    }
    stmt = text("""
                INSERT INTO trainers (
                    trainer_cd, trainer_name, trainer_name_phonetic, trainer_name_eng,
                    trainer_short_name, birth_date, gender_cd, region_cd, belonging_cd,
                    invitation_area, issue_date, deletion_date, deletion_type,
                    record_type, recent_results, current_season_record, prior_season_record, career_record, is_stub
                ) VALUES (
                    :trainer_cd, :trainer_name, :trainer_name_phonetic, :trainer_name_eng,
                    :trainer_short_name, :birth_date, :gender_cd, :region_cd, :belonging_cd,
                    :invitation_area, :issue_date, :deletion_date, :deletion_type,
                    :record_type,
                    CAST(:recent_results AS jsonb), CAST(:current_season_record AS jsonb),
                    CAST(:prior_season_record AS jsonb), CAST(:career_record AS jsonb), :is_stub
                )
                ON CONFLICT (trainer_cd) DO UPDATE SET
                    trainer_name = EXCLUDED.trainer_name,
                    trainer_name_phonetic = EXCLUDED.trainer_name_phonetic,
                    trainer_name_eng = EXCLUDED.trainer_name_eng,
                    trainer_short_name = EXCLUDED.trainer_short_name,
                    birth_date = EXCLUDED.birth_date,
                    gender_cd = EXCLUDED.gender_cd,
                    region_cd = EXCLUDED.region_cd,
                    belonging_cd = EXCLUDED.belonging_cd,
                    invitation_area = EXCLUDED.invitation_area,
                    issue_date = EXCLUDED.issue_date,
                    deletion_date = EXCLUDED.deletion_date,
                    deletion_type = EXCLUDED.deletion_type,
                    record_type = EXCLUDED.record_type,
                    recent_results = EXCLUDED.recent_results,
                    current_season_record = EXCLUDED.current_season_record,
                    prior_season_record = EXCLUDED.prior_season_record,
                    career_record = EXCLUDED.career_record,
                    is_stub = EXCLUDED.is_stub,
                    updated_at = CURRENT_TIMESTAMP
            """)
    if conn is not None:
        conn.execute(stmt, params)
    else:
        with engine.begin() as c:
            c.execute(stmt, params)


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


def upsert_trainers_batch(
    conn: Conn,
    rows: List[Dict[str, Any]],
    *,
    is_stub: bool = False,
) -> None:
    """trainers を複数行で 1 回の INSERT ON CONFLICT で UPSERT する。conn 必須."""
    if not rows:
        return
    rows = dedupe_rows_by_key(rows, "trainer_cd")
    if not rows:
        return
    params_list: List[Dict[str, Any]] = []
    idx = 0
    for data in rows:
        p = _trainer_row_params(data, idx, is_stub=is_stub)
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
        f"(:trainer_cd_{i}, :trainer_name_{i}, :trainer_name_phonetic_{i}, :trainer_name_eng_{i},"
        f" :trainer_short_name_{i}, :birth_date_{i}, :gender_cd_{i}, :region_cd_{i}, :belonging_cd_{i},"
        f" :invitation_area_{i}, :issue_date_{i}, :deletion_date_{i}, :deletion_type_{i}, :record_type_{i},"
        f" CAST(:recent_results_{i} AS jsonb), CAST(:current_season_record_{i} AS jsonb),"
        f" CAST(:prior_season_record_{i} AS jsonb), CAST(:career_record_{i} AS jsonb), :is_stub_{i})"
        for i in range(n)
    ]
    stmt = text(
        "INSERT INTO trainers (trainer_cd, trainer_name, trainer_name_phonetic, trainer_name_eng,"
        " trainer_short_name, birth_date, gender_cd, region_cd, belonging_cd, invitation_area,"
        " issue_date, deletion_date, deletion_type, record_type, recent_results, current_season_record, prior_season_record, career_record, is_stub)"
        " VALUES "
        + ", ".join(placeholders)
        + """
        ON CONFLICT (trainer_cd) DO UPDATE SET
            trainer_name = EXCLUDED.trainer_name,
            trainer_name_phonetic = EXCLUDED.trainer_name_phonetic,
            trainer_name_eng = EXCLUDED.trainer_name_eng,
            trainer_short_name = EXCLUDED.trainer_short_name,
            birth_date = EXCLUDED.birth_date,
            gender_cd = EXCLUDED.gender_cd,
            region_cd = EXCLUDED.region_cd,
            belonging_cd = EXCLUDED.belonging_cd,
            invitation_area = EXCLUDED.invitation_area,
            issue_date = EXCLUDED.issue_date,
            deletion_date = EXCLUDED.deletion_date,
            deletion_type = EXCLUDED.deletion_type,
            record_type = EXCLUDED.record_type,
            recent_results = EXCLUDED.recent_results,
            current_season_record = EXCLUDED.current_season_record,
            prior_season_record = EXCLUDED.prior_season_record,
            career_record = EXCLUDED.career_record,
            is_stub = EXCLUDED.is_stub,
            updated_at = CURRENT_TIMESTAMP
        """
    )
    conn.execute(stmt, flat)
