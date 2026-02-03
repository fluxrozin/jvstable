"""騎手（jockeys）UPSERT."""

import json
from typing import Any, Dict, List, Optional

from sqlalchemy import text
from sqlalchemy.engine import Engine

from jvstable.loaders.masters._common import dedupe_rows_by_key

Conn = Any


def upsert_jockey(
    engine: Engine,
    data: Dict[str, Any],
    *,
    conn: Optional[Conn] = None,
    is_stub: bool = False,
) -> None:
    """jockeys を UPSERT（騎手マスタ4173バイトフル対応）。"""
    jockey_cd = data.get("jockey_cd")
    if not jockey_cd:
        return
    jockey_name = (data.get("jockey_name") or "").strip() or str(jockey_cd)

    def _json(col: str) -> Optional[str]:
        val = data.get(col)
        return json.dumps(val, ensure_ascii=False) if val is not None else None

    params = {
        "jockey_cd": jockey_cd,
        "jockey_name": jockey_name,
        "jockey_name_phonetic": data.get("jockey_name_phonetic"),
        "jockey_name_eng": data.get("jockey_name_eng"),
        "jockey_short_name": data.get("jockey_short_name"),
        "birth_date": data.get("birth_date"),
        "gender_cd": data.get("gender_cd"),
        "license_cd": data.get("license_cd"),
        "apprentice_cd": data.get("apprentice_cd"),
        "region_cd": data.get("region_cd"),
        "belonging_cd": data.get("belonging_cd"),
        "invitation_area": data.get("invitation_area"),
        "trainer_cd": data.get("trainer_cd"),
        "trainer_short_name": data.get("trainer_short_name"),
        "issue_date": data.get("issue_date"),
        "deletion_date": data.get("deletion_date"),
        "deletion_type": data.get("deletion_type"),
        "record_type": data.get("record_type"),
        "license_history": _json("license_history"),
        "race_debut_history": _json("race_debut_history"),
        "recent_results": _json("recent_results"),
        "current_season_record": _json("current_season_record"),
        "prior_season_record": _json("prior_season_record"),
        "career_record": _json("career_record"),
        "is_stub": is_stub,
    }
    stmt = text("""
                INSERT INTO jockeys (
                    jockey_cd, jockey_name, jockey_name_phonetic, jockey_name_eng,
                    jockey_short_name, birth_date, gender_cd, license_cd, apprentice_cd,
                    region_cd, belonging_cd, invitation_area, trainer_cd, trainer_short_name,
                    issue_date, deletion_date, deletion_type, record_type,
                    license_history, race_debut_history, recent_results,
                    current_season_record, prior_season_record, career_record, is_stub
                ) VALUES (
                    :jockey_cd, :jockey_name, :jockey_name_phonetic, :jockey_name_eng,
                    :jockey_short_name, :birth_date, :gender_cd, :license_cd, :apprentice_cd,
                    :region_cd, :belonging_cd, :invitation_area, :trainer_cd, :trainer_short_name,
                    :issue_date, :deletion_date, :deletion_type, :record_type,
                    CAST(:license_history AS jsonb), CAST(:race_debut_history AS jsonb),
                    CAST(:recent_results AS jsonb),
                    CAST(:current_season_record AS jsonb), CAST(:prior_season_record AS jsonb), CAST(:career_record AS jsonb),
                    :is_stub
                )
                ON CONFLICT (jockey_cd) DO UPDATE SET
                    jockey_name = EXCLUDED.jockey_name,
                    jockey_name_phonetic = EXCLUDED.jockey_name_phonetic,
                    jockey_name_eng = EXCLUDED.jockey_name_eng,
                    jockey_short_name = EXCLUDED.jockey_short_name,
                    birth_date = EXCLUDED.birth_date,
                    gender_cd = EXCLUDED.gender_cd,
                    license_cd = EXCLUDED.license_cd,
                    apprentice_cd = EXCLUDED.apprentice_cd,
                    region_cd = EXCLUDED.region_cd,
                    belonging_cd = EXCLUDED.belonging_cd,
                    invitation_area = EXCLUDED.invitation_area,
                    trainer_cd = EXCLUDED.trainer_cd,
                    trainer_short_name = EXCLUDED.trainer_short_name,
                    issue_date = EXCLUDED.issue_date,
                    deletion_date = EXCLUDED.deletion_date,
                    deletion_type = EXCLUDED.deletion_type,
                    record_type = EXCLUDED.record_type,
                    license_history = EXCLUDED.license_history,
                    race_debut_history = EXCLUDED.race_debut_history,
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


def upsert_jockeys_batch(
    conn: Conn,
    rows: List[Dict[str, Any]],
    *,
    is_stub: bool = False,
) -> None:
    """jockeys を複数行で 1 回の INSERT ON CONFLICT で UPSERT する。conn 必須."""
    if not rows:
        return
    rows = dedupe_rows_by_key(rows, "jockey_cd")
    if not rows:
        return
    params_list: List[Dict[str, Any]] = []
    idx = 0
    for data in rows:
        p = _jockey_row_params(data, idx, is_stub=is_stub)
        if p:
            params_list.append(p)
            idx += 1
    if not params_list:
        return
    n = len(params_list)
    flat: Dict[str, Any] = {}
    for p in params_list:
        flat.update(p)
    cols = (
        "jockey_cd, jockey_name, jockey_name_phonetic, jockey_name_eng, jockey_short_name,"
        " birth_date, gender_cd, license_cd, apprentice_cd, region_cd, belonging_cd,"
        " invitation_area, trainer_cd, trainer_short_name, issue_date, deletion_date,"
        " deletion_type, record_type, license_history, race_debut_history, recent_results,"
        " current_season_record, prior_season_record, career_record, is_stub"
    )
    placeholders = [
        f"(:jockey_cd_{i}, :jockey_name_{i}, :jockey_name_phonetic_{i}, :jockey_name_eng_{i},"
        f" :jockey_short_name_{i}, :birth_date_{i}, :gender_cd_{i}, :license_cd_{i}, :apprentice_cd_{i},"
        f" :region_cd_{i}, :belonging_cd_{i}, :invitation_area_{i}, :trainer_cd_{i}, :trainer_short_name_{i},"
        f" :issue_date_{i}, :deletion_date_{i}, :deletion_type_{i}, :record_type_{i},"
        f" CAST(:license_history_{i} AS jsonb), CAST(:race_debut_history_{i} AS jsonb), CAST(:recent_results_{i} AS jsonb),"
        f" CAST(:current_season_record_{i} AS jsonb), CAST(:prior_season_record_{i} AS jsonb), CAST(:career_record_{i} AS jsonb), :is_stub_{i})"
        for i in range(n)
    ]
    stmt = text(
        f"INSERT INTO jockeys ({cols}) VALUES "
        + ", ".join(placeholders)
        + """
        ON CONFLICT (jockey_cd) DO UPDATE SET
            jockey_name = EXCLUDED.jockey_name,
            jockey_name_phonetic = EXCLUDED.jockey_name_phonetic,
            jockey_name_eng = EXCLUDED.jockey_name_eng,
            jockey_short_name = EXCLUDED.jockey_short_name,
            birth_date = EXCLUDED.birth_date,
            gender_cd = EXCLUDED.gender_cd,
            license_cd = EXCLUDED.license_cd,
            apprentice_cd = EXCLUDED.apprentice_cd,
            region_cd = EXCLUDED.region_cd,
            belonging_cd = EXCLUDED.belonging_cd,
            invitation_area = EXCLUDED.invitation_area,
            trainer_cd = EXCLUDED.trainer_cd,
            trainer_short_name = EXCLUDED.trainer_short_name,
            issue_date = EXCLUDED.issue_date,
            deletion_date = EXCLUDED.deletion_date,
            deletion_type = EXCLUDED.deletion_type,
            record_type = EXCLUDED.record_type,
            license_history = EXCLUDED.license_history,
            race_debut_history = EXCLUDED.race_debut_history,
            recent_results = EXCLUDED.recent_results,
            current_season_record = EXCLUDED.current_season_record,
            prior_season_record = EXCLUDED.prior_season_record,
            career_record = EXCLUDED.career_record,
            is_stub = EXCLUDED.is_stub,
            updated_at = CURRENT_TIMESTAMP
        """
    )
    conn.execute(stmt, flat)
