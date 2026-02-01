"""マスタ UPSERT（DIFN 用）およびスタブ挿入."""

import json
from typing import Any, Dict, List, Optional, Set

from sqlalchemy import text
from sqlalchemy.engine import Engine

# Connection は begin() の戻り値（Connection 互換）
Conn = Any

# バッチ UPSERT の1回あたり件数（data_loader と揃える）
MASTER_BATCH_UPSERT_SIZE = 200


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

    def _j(raw):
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


def _dedupe_rows_by_key(rows: List[Dict[str, Any]], key: str) -> List[Dict[str, Any]]:
    """CONFLICT キーで重複を除く。同一キーは最後の行を採用する（upsert の意味と一致）。"""
    seen: Dict[str, Dict[str, Any]] = {}
    for data in rows:
        k = data.get(key)
        if k is not None:
            seen[k] = data
    return list(seen.values())


def upsert_breeders_batch(
    conn: Conn,
    rows: List[Dict[str, Any]],
    *,
    is_stub: bool = False,
) -> None:
    """breeders を複数行で 1 回の INSERT ON CONFLICT で UPSERT する。conn 必須."""
    if not rows:
        return
    rows = _dedupe_rows_by_key(rows, "breeder_cd")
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

    def _j(raw):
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
    rows = _dedupe_rows_by_key(rows, "owner_cd")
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

    def _json(col: str):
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

    def _j(col: str):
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
    rows = _dedupe_rows_by_key(rows, "jockey_cd")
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

    def _json(col: str):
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

    def _j(col: str):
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
    rows = _dedupe_rows_by_key(rows, "trainer_cd")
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


def upsert_horse(
    engine: Engine,
    data: Dict[str, Any],
    *,
    conn: Optional[Conn] = None,
    is_stub: bool = False,
) -> None:
    """horses を UPSERT（競走馬マスタ1609バイトフル対応）。参照先不在時は is_stub=TRUE で挿入する用."""
    horse_cd = data.get("horse_cd")
    if not horse_cd:
        return
    horse_name = (data.get("horse_name") or "").strip() or str(horse_cd)
    deletion_type = data.get("deletion_type")
    status = (
        "retired"
        if deletion_type == "1"
        else "active"
        if deletion_type == "0"
        else None
    )

    # JSONB用: リストをJSON文字列に
    def _json(col: str):
        val = data.get(col)
        return json.dumps(val, ensure_ascii=False) if val is not None else None

    params = {
        "horse_cd": horse_cd,
        "horse_name": horse_name,
        "horse_name_phonetic": data.get("horse_name_phonetic"),
        "horse_name_eng": data.get("horse_name_eng"),
        "birth_date": data.get("birth_date"),
        "horse_sex_cd": data.get("horse_sex_cd"),
        "breed_cd": data.get("breed_cd"),
        "coat_color_cd": data.get("coat_color_cd"),
        "horse_symbol_cd": data.get("horse_symbol_cd"),
        "belonging_cd": data.get("belonging_cd"),
        "status": status,
        "record_type": data.get("record_type"),
        "registration_date": data.get("registration_date"),
        "deletion_date": data.get("deletion_date"),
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
        "finish_total": _json("finish_total"),
        "finish_jra": _json("finish_jra"),
        "finish_count_by_track": _json("finish_count_by_track"),
        "finish_count_by_condition": _json("finish_count_by_condition"),
        "finish_count_by_distance": _json("finish_count_by_distance"),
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
    stmt = text("""
                INSERT INTO horses (
                    horse_cd, horse_name, horse_name_phonetic, horse_name_eng,
                    birth_date, horse_sex_cd, breed_cd, coat_color_cd, horse_symbol_cd,
                    belonging_cd, status, record_type, registration_date, deletion_date,
                    jra_facility_flag, trainer_cd, trainer_short_name, invitation_area,
                    breeder_cd, breeder_name, birthplace_name, owner_cd, owner_name,
                    total_flat_prize, total_steeple_prize, total_flat_added_prize,
                    total_steeple_added_prize, total_flat_obtained_prize, total_steeple_obtained_prize,
                    finish_total, finish_jra, finish_count_by_track, finish_count_by_condition, finish_count_by_distance,
                    running_style_front_count, running_style_stalker_count, running_style_closer_count, running_style_finisher_count,
                    race_count,
                    breeding_num,
                    sire_cd, sire_name, dam_cd, dam_name,
                    sire_sire_cd, sire_sire_name, sire_dam_cd, sire_dam_name,
                    dam_sire_cd, dam_sire_name, dam_dam_cd, dam_dam_name,
                    sire_sire_sire_cd, sire_sire_sire_name, sire_sire_dam_cd, sire_sire_dam_name,
                    sire_dam_sire_cd, sire_dam_sire_name, sire_dam_dam_cd, sire_dam_dam_name,
                    dam_sire_sire_cd, dam_sire_sire_name, dam_sire_dam_cd, dam_sire_dam_name,
                    dam_dam_sire_cd, dam_dam_sire_name, dam_dam_dam_cd, dam_dam_dam_name,
                    is_stub
                ) VALUES (
                    :horse_cd, :horse_name, :horse_name_phonetic, :horse_name_eng,
                    :birth_date, :horse_sex_cd, :breed_cd, :coat_color_cd, :horse_symbol_cd,
                    :belonging_cd, :status, :record_type, :registration_date, :deletion_date,
                    :jra_facility_flag, :trainer_cd, :trainer_short_name, :invitation_area,
                    :breeder_cd, :breeder_name, :birthplace_name, :owner_cd, :owner_name,
                    :total_flat_prize, :total_steeple_prize, :total_flat_added_prize,
                    :total_steeple_added_prize, :total_flat_obtained_prize, :total_steeple_obtained_prize,
                    CAST(:finish_total AS jsonb), CAST(:finish_jra AS jsonb), CAST(:finish_count_by_track AS jsonb),
                    CAST(:finish_count_by_condition AS jsonb), CAST(:finish_count_by_distance AS jsonb),
                    :running_style_front_count, :running_style_stalker_count, :running_style_closer_count, :running_style_finisher_count,
                    :race_count,
                    :breeding_num,
                    :sire_cd, :sire_name, :dam_cd, :dam_name,
                    :sire_sire_cd, :sire_sire_name, :sire_dam_cd, :sire_dam_name,
                    :dam_sire_cd, :dam_sire_name, :dam_dam_cd, :dam_dam_name,
                    :sire_sire_sire_cd, :sire_sire_sire_name, :sire_sire_dam_cd, :sire_sire_dam_name,
                    :sire_dam_sire_cd, :sire_dam_sire_name, :sire_dam_dam_cd, :sire_dam_dam_name,
                    :dam_sire_sire_cd, :dam_sire_sire_name, :dam_sire_dam_cd, :dam_sire_dam_name,
                    :dam_dam_sire_cd, :dam_dam_sire_name, :dam_dam_dam_cd, :dam_dam_dam_name,
                    :is_stub
                )
                ON CONFLICT (horse_cd) DO UPDATE SET
                    horse_name = EXCLUDED.horse_name,
                    horse_name_phonetic = EXCLUDED.horse_name_phonetic,
                    horse_name_eng = EXCLUDED.horse_name_eng,
                    birth_date = EXCLUDED.birth_date,
                    horse_sex_cd = EXCLUDED.horse_sex_cd,
                    breed_cd = EXCLUDED.breed_cd,
                    coat_color_cd = EXCLUDED.coat_color_cd,
                    horse_symbol_cd = EXCLUDED.horse_symbol_cd,
                    belonging_cd = EXCLUDED.belonging_cd,
                    status = EXCLUDED.status,
                    record_type = EXCLUDED.record_type,
                    registration_date = EXCLUDED.registration_date,
                    deletion_date = EXCLUDED.deletion_date,
                    jra_facility_flag = EXCLUDED.jra_facility_flag,
                    trainer_cd = EXCLUDED.trainer_cd,
                    trainer_short_name = EXCLUDED.trainer_short_name,
                    invitation_area = EXCLUDED.invitation_area,
                    breeder_cd = EXCLUDED.breeder_cd,
                    breeder_name = EXCLUDED.breeder_name,
                    birthplace_name = EXCLUDED.birthplace_name,
                    owner_cd = EXCLUDED.owner_cd,
                    owner_name = EXCLUDED.owner_name,
                    total_flat_prize = EXCLUDED.total_flat_prize,
                    total_steeple_prize = EXCLUDED.total_steeple_prize,
                    total_flat_added_prize = EXCLUDED.total_flat_added_prize,
                    total_steeple_added_prize = EXCLUDED.total_steeple_added_prize,
                    total_flat_obtained_prize = EXCLUDED.total_flat_obtained_prize,
                    total_steeple_obtained_prize = EXCLUDED.total_steeple_obtained_prize,
                    finish_total = EXCLUDED.finish_total,
                    finish_jra = EXCLUDED.finish_jra,
                    finish_count_by_track = EXCLUDED.finish_count_by_track,
                    finish_count_by_condition = EXCLUDED.finish_count_by_condition,
                    finish_count_by_distance = EXCLUDED.finish_count_by_distance,
                    running_style_front_count = EXCLUDED.running_style_front_count,
                    running_style_stalker_count = EXCLUDED.running_style_stalker_count,
                    running_style_closer_count = EXCLUDED.running_style_closer_count,
                    running_style_finisher_count = EXCLUDED.running_style_finisher_count,
                    race_count = EXCLUDED.race_count,
                    breeding_num = EXCLUDED.breeding_num,
                    sire_cd = EXCLUDED.sire_cd, sire_name = EXCLUDED.sire_name,
                    dam_cd = EXCLUDED.dam_cd, dam_name = EXCLUDED.dam_name,
                    sire_sire_cd = EXCLUDED.sire_sire_cd, sire_sire_name = EXCLUDED.sire_sire_name,
                    sire_dam_cd = EXCLUDED.sire_dam_cd, sire_dam_name = EXCLUDED.sire_dam_name,
                    dam_sire_cd = EXCLUDED.dam_sire_cd, dam_sire_name = EXCLUDED.dam_sire_name,
                    dam_dam_cd = EXCLUDED.dam_dam_cd, dam_dam_name = EXCLUDED.dam_dam_name,
                    sire_sire_sire_cd = EXCLUDED.sire_sire_sire_cd, sire_sire_sire_name = EXCLUDED.sire_sire_sire_name,
                    sire_sire_dam_cd = EXCLUDED.sire_sire_dam_cd, sire_sire_dam_name = EXCLUDED.sire_sire_dam_name,
                    sire_dam_sire_cd = EXCLUDED.sire_dam_sire_cd, sire_dam_sire_name = EXCLUDED.sire_dam_sire_name,
                    sire_dam_dam_cd = EXCLUDED.sire_dam_dam_cd, sire_dam_dam_name = EXCLUDED.sire_dam_dam_name,
                    dam_sire_sire_cd = EXCLUDED.dam_sire_sire_cd, dam_sire_sire_name = EXCLUDED.dam_sire_sire_name,
                    dam_sire_dam_cd = EXCLUDED.dam_sire_dam_cd, dam_sire_dam_name = EXCLUDED.dam_sire_dam_name,
                    dam_dam_sire_cd = EXCLUDED.dam_dam_sire_cd, dam_dam_sire_name = EXCLUDED.dam_dam_sire_name,
                    dam_dam_dam_cd = EXCLUDED.dam_dam_dam_cd, dam_dam_dam_name = EXCLUDED.dam_dam_dam_name,
                    is_stub = EXCLUDED.is_stub,
                    updated_at = CURRENT_TIMESTAMP
            """)
    if conn is not None:
        conn.execute(stmt, params)
    else:
        with engine.begin() as c:
            c.execute(stmt, params)


def _horse_row_params(
    data: Dict[str, Any], i: int, is_stub: bool = False
) -> Optional[Dict[str, Any]]:
    """1件分の horses 用パラメータを接尾辞 _i 付きで返す。horse_cd が無ければ None."""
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

    def _j(col: str):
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


def upsert_horses_batch(
    conn: Conn,
    rows: List[Dict[str, Any]],
    *,
    is_stub: bool = False,
) -> None:
    """horses を複数行で 1 回の INSERT ON CONFLICT で UPSERT する。conn 必須."""
    if not rows:
        return
    rows = _dedupe_rows_by_key(rows, "horse_cd")
    if not rows:
        return
    params_list: List[Dict[str, Any]] = []
    idx = 0
    for data in rows:
        p = _horse_row_params(data, idx, is_stub=is_stub)
        if p:
            params_list.append(p)
            idx += 1
    if not params_list:
        return
    n = len(params_list)
    flat: Dict[str, Any] = {}
    for p in params_list:
        flat.update(p)
    val_row = (
        "(:horse_cd_{i}, :horse_name_{i}, :horse_name_phonetic_{i}, :horse_name_eng_{i},"
        " :birth_date_{i}, :horse_sex_cd_{i}, :breed_cd_{i}, :coat_color_cd_{i}, :horse_symbol_cd_{i},"
        " :belonging_cd_{i}, :status_{i}, :record_type_{i}, :registration_date_{i}, :deletion_date_{i},"
        " :jra_facility_flag_{i}, :trainer_cd_{i}, :trainer_short_name_{i}, :invitation_area_{i},"
        " :breeder_cd_{i}, :breeder_name_{i}, :birthplace_name_{i}, :owner_cd_{i}, :owner_name_{i},"
        " :total_flat_prize_{i}, :total_steeple_prize_{i}, :total_flat_added_prize_{i},"
        " :total_steeple_added_prize_{i}, :total_flat_obtained_prize_{i}, :total_steeple_obtained_prize_{i},"
        " CAST(:finish_total_{i} AS jsonb), CAST(:finish_jra_{i} AS jsonb), CAST(:finish_count_by_track_{i} AS jsonb),"
        " CAST(:finish_count_by_condition_{i} AS jsonb), CAST(:finish_count_by_distance_{i} AS jsonb),"
        " :running_style_front_count_{i}, :running_style_stalker_count_{i}, :running_style_closer_count_{i}, :running_style_finisher_count_{i},"
        " :race_count_{i}, :breeding_num_{i},"
        " :sire_cd_{i}, :sire_name_{i}, :dam_cd_{i}, :dam_name_{i},"
        " :sire_sire_cd_{i}, :sire_sire_name_{i}, :sire_dam_cd_{i}, :sire_dam_name_{i},"
        " :dam_sire_cd_{i}, :dam_sire_name_{i}, :dam_dam_cd_{i}, :dam_dam_name_{i},"
        " :sire_sire_sire_cd_{i}, :sire_sire_sire_name_{i}, :sire_sire_dam_cd_{i}, :sire_sire_dam_name_{i},"
        " :sire_dam_sire_cd_{i}, :sire_dam_sire_name_{i}, :sire_dam_dam_cd_{i}, :sire_dam_dam_name_{i},"
        " :dam_sire_sire_cd_{i}, :dam_sire_sire_name_{i}, :dam_sire_dam_cd_{i}, :dam_sire_dam_name_{i},"
        " :dam_dam_sire_cd_{i}, :dam_dam_sire_name_{i}, :dam_dam_dam_cd_{i}, :dam_dam_dam_name_{i},"
        " :is_stub_{i})"
    )
    placeholders = [val_row.format(i=i) for i in range(n)]
    cols = (
        "horse_cd, horse_name, horse_name_phonetic, horse_name_eng, birth_date, horse_sex_cd, breed_cd,"
        " coat_color_cd, horse_symbol_cd, belonging_cd, status, record_type, registration_date, deletion_date,"
        " jra_facility_flag, trainer_cd, trainer_short_name, invitation_area, breeder_cd, breeder_name,"
        " birthplace_name, owner_cd, owner_name, total_flat_prize, total_steeple_prize, total_flat_added_prize,"
        " total_steeple_added_prize, total_flat_obtained_prize, total_steeple_obtained_prize,"
        " finish_total, finish_jra, finish_count_by_track, finish_count_by_condition, finish_count_by_distance,"
        " running_style_front_count, running_style_stalker_count, running_style_closer_count, running_style_finisher_count, race_count, breeding_num,"
        " sire_cd, sire_name, dam_cd, dam_name, sire_sire_cd, sire_sire_name, sire_dam_cd, sire_dam_name,"
        " dam_sire_cd, dam_sire_name, dam_dam_cd, dam_dam_name,"
        " sire_sire_sire_cd, sire_sire_sire_name, sire_sire_dam_cd, sire_sire_dam_name,"
        " sire_dam_sire_cd, sire_dam_sire_name, sire_dam_dam_cd, sire_dam_dam_name,"
        " dam_sire_sire_cd, dam_sire_sire_name, dam_sire_dam_cd, dam_sire_dam_name,"
        " dam_dam_sire_cd, dam_dam_sire_name, dam_dam_dam_cd, dam_dam_dam_name, is_stub"
    )
    stmt = text(
        f"INSERT INTO horses ({cols}) VALUES "
        + ", ".join(placeholders)
        + """
        ON CONFLICT (horse_cd) DO UPDATE SET
            horse_name = EXCLUDED.horse_name,
            horse_name_phonetic = EXCLUDED.horse_name_phonetic,
            horse_name_eng = EXCLUDED.horse_name_eng,
            birth_date = EXCLUDED.birth_date,
            horse_sex_cd = EXCLUDED.horse_sex_cd,
            breed_cd = EXCLUDED.breed_cd,
            coat_color_cd = EXCLUDED.coat_color_cd,
            horse_symbol_cd = EXCLUDED.horse_symbol_cd,
            belonging_cd = EXCLUDED.belonging_cd,
            status = EXCLUDED.status,
            record_type = EXCLUDED.record_type,
            registration_date = EXCLUDED.registration_date,
            deletion_date = EXCLUDED.deletion_date,
            jra_facility_flag = EXCLUDED.jra_facility_flag,
            trainer_cd = EXCLUDED.trainer_cd,
            trainer_short_name = EXCLUDED.trainer_short_name,
            invitation_area = EXCLUDED.invitation_area,
            breeder_cd = EXCLUDED.breeder_cd,
            breeder_name = EXCLUDED.breeder_name,
            birthplace_name = EXCLUDED.birthplace_name,
            owner_cd = EXCLUDED.owner_cd,
            owner_name = EXCLUDED.owner_name,
            total_flat_prize = EXCLUDED.total_flat_prize,
            total_steeple_prize = EXCLUDED.total_steeple_prize,
            total_flat_added_prize = EXCLUDED.total_flat_added_prize,
            total_steeple_added_prize = EXCLUDED.total_steeple_added_prize,
            total_flat_obtained_prize = EXCLUDED.total_flat_obtained_prize,
            total_steeple_obtained_prize = EXCLUDED.total_steeple_obtained_prize,
            finish_total = EXCLUDED.finish_total,
            finish_jra = EXCLUDED.finish_jra,
            finish_count_by_track = EXCLUDED.finish_count_by_track,
            finish_count_by_condition = EXCLUDED.finish_count_by_condition,
            finish_count_by_distance = EXCLUDED.finish_count_by_distance,
            running_style_front_count = EXCLUDED.running_style_front_count,
            running_style_stalker_count = EXCLUDED.running_style_stalker_count,
            running_style_closer_count = EXCLUDED.running_style_closer_count,
            running_style_finisher_count = EXCLUDED.running_style_finisher_count,
            race_count = EXCLUDED.race_count,
            breeding_num = EXCLUDED.breeding_num,
            sire_cd = EXCLUDED.sire_cd, sire_name = EXCLUDED.sire_name,
            dam_cd = EXCLUDED.dam_cd, dam_name = EXCLUDED.dam_name,
            sire_sire_cd = EXCLUDED.sire_sire_cd, sire_sire_name = EXCLUDED.sire_sire_name,
            sire_dam_cd = EXCLUDED.sire_dam_cd, sire_dam_name = EXCLUDED.sire_dam_name,
            dam_sire_cd = EXCLUDED.dam_sire_cd, dam_sire_name = EXCLUDED.dam_sire_name,
            dam_dam_cd = EXCLUDED.dam_dam_cd, dam_dam_name = EXCLUDED.dam_dam_name,
            sire_sire_sire_cd = EXCLUDED.sire_sire_sire_cd, sire_sire_sire_name = EXCLUDED.sire_sire_sire_name,
            sire_sire_dam_cd = EXCLUDED.sire_sire_dam_cd, sire_sire_dam_name = EXCLUDED.sire_sire_dam_name,
            sire_dam_sire_cd = EXCLUDED.sire_dam_sire_cd, sire_dam_sire_name = EXCLUDED.sire_dam_sire_name,
            sire_dam_dam_cd = EXCLUDED.sire_dam_dam_cd, sire_dam_dam_name = EXCLUDED.sire_dam_dam_name,
            dam_sire_sire_cd = EXCLUDED.dam_sire_sire_cd, dam_sire_sire_name = EXCLUDED.dam_sire_sire_name,
            dam_sire_dam_cd = EXCLUDED.dam_sire_dam_cd, dam_sire_dam_name = EXCLUDED.dam_sire_dam_name,
            dam_dam_sire_cd = EXCLUDED.dam_dam_sire_cd, dam_dam_sire_name = EXCLUDED.dam_dam_sire_name,
            dam_dam_dam_cd = EXCLUDED.dam_dam_dam_cd, dam_dam_dam_name = EXCLUDED.dam_dam_dam_name,
            is_stub = EXCLUDED.is_stub,
            updated_at = CURRENT_TIMESTAMP
        """
    )
    conn.execute(stmt, flat)


def ensure_stub_masters_batch(
    conn: Conn,
    se_list: List[Dict[str, Any]],
    *,
    ensured_master_cache: Optional[Dict[str, Set[str]]] = None,
) -> None:
    """
    se_list 内の race_entry が参照する horse / jockey / trainer / owner について、
    存在しなければ is_stub=TRUE で一括挿入する。conn は既存トランザクション内の接続。

    1 レース分の se_list を渡す想定。同一コードは先頭の se の名称を使用する。

    ensured_master_cache を渡すと、既に存在確認済みのコードをスキップして SELECT を削減する。
    キーは "horses", "jockeys", "trainers", "owners"。値はコードの集合（呼び出し側で更新する）。
    """
    # コード -> 名称（先頭の se を採用）
    horse_cd_to_name: Dict[str, str] = {}
    jockey_cd_to_name: Dict[str, str] = {}
    trainer_cd_to_name: Dict[str, str] = {}
    owner_cd_to_name: Dict[str, str] = {}
    for se in se_list:
        horse_cd = se.get("horse_cd")
        if horse_cd and horse_cd not in horse_cd_to_name:
            horse_cd_to_name[horse_cd] = (
                se.get("horse_name") or ""
            ).strip() or horse_cd
        jockey_cd = se.get("jockey_cd")
        if jockey_cd and jockey_cd not in jockey_cd_to_name:
            jockey_cd_to_name[jockey_cd] = (
                se.get("jockey_short_name") or ""
            ).strip() or jockey_cd
        trainer_cd = se.get("trainer_cd")
        if trainer_cd and trainer_cd not in trainer_cd_to_name:
            trainer_cd_to_name[trainer_cd] = (
                se.get("trainer_short_name") or ""
            ).strip() or trainer_cd
        owner_cd = se.get("owner_cd")
        if owner_cd and owner_cd not in owner_cd_to_name:
            owner_cd_to_name[owner_cd] = (
                se.get("owner_name") or ""
            ).strip() or owner_cd

    cache = ensured_master_cache or {}
    horses_cache = cache.get("horses")
    jockeys_cache = cache.get("jockeys")
    trainers_cache = cache.get("trainers")
    owners_cache = cache.get("owners")

    def _ensure_stubs_horses() -> None:
        if not horse_cd_to_name:
            return
        cds = list(horse_cd_to_name.keys())
        if horses_cache is not None:
            cds = [c for c in cds if c not in horses_cache]
            if not cds:
                return
        rows = conn.execute(
            text("SELECT horse_cd FROM horses WHERE horse_cd = ANY(:cds)"),
            {"cds": cds},
        ).fetchall()
        existing = {row[0] for row in rows}
        if horses_cache is not None:
            horses_cache.update(existing)
        missing_cds = [c for c in cds if c not in existing]
        if not missing_cds:
            return
        missing_names = [horse_cd_to_name[c] for c in missing_cds]
        conn.execute(
            text("""
                INSERT INTO horses (horse_cd, horse_name, is_stub)
                SELECT t.cd, t.name, TRUE
                FROM unnest(CAST(:cds AS text[]), CAST(:names AS text[])) AS t(cd, name)
                ON CONFLICT (horse_cd) DO NOTHING
            """),
            {"cds": missing_cds, "names": missing_names},
        )
        if horses_cache is not None:
            horses_cache.update(missing_cds)

    def _ensure_stubs_jockeys() -> None:
        if not jockey_cd_to_name:
            return
        cds = list(jockey_cd_to_name.keys())
        if jockeys_cache is not None:
            cds = [c for c in cds if c not in jockeys_cache]
            if not cds:
                return
        rows = conn.execute(
            text("SELECT jockey_cd FROM jockeys WHERE jockey_cd = ANY(:cds)"),
            {"cds": cds},
        ).fetchall()
        existing = {row[0] for row in rows}
        if jockeys_cache is not None:
            jockeys_cache.update(existing)
        missing_cds = [c for c in cds if c not in existing]
        if not missing_cds:
            return
        missing_names = [jockey_cd_to_name[c] for c in missing_cds]
        conn.execute(
            text("""
                INSERT INTO jockeys (jockey_cd, jockey_name, is_stub)
                SELECT t.cd, t.name, TRUE
                FROM unnest(CAST(:cds AS text[]), CAST(:names AS text[])) AS t(cd, name)
                ON CONFLICT (jockey_cd) DO NOTHING
            """),
            {"cds": missing_cds, "names": missing_names},
        )
        if jockeys_cache is not None:
            jockeys_cache.update(missing_cds)

    def _ensure_stubs_trainers() -> None:
        if not trainer_cd_to_name:
            return
        cds = list(trainer_cd_to_name.keys())
        if trainers_cache is not None:
            cds = [c for c in cds if c not in trainers_cache]
            if not cds:
                return
        rows = conn.execute(
            text("SELECT trainer_cd FROM trainers WHERE trainer_cd = ANY(:cds)"),
            {"cds": cds},
        ).fetchall()
        existing = {row[0] for row in rows}
        if trainers_cache is not None:
            trainers_cache.update(existing)
        missing_cds = [c for c in cds if c not in existing]
        if not missing_cds:
            return
        missing_names = [trainer_cd_to_name[c] for c in missing_cds]
        conn.execute(
            text("""
                INSERT INTO trainers (trainer_cd, trainer_name, is_stub)
                SELECT t.cd, t.name, TRUE
                FROM unnest(CAST(:cds AS text[]), CAST(:names AS text[])) AS t(cd, name)
                ON CONFLICT (trainer_cd) DO NOTHING
            """),
            {"cds": missing_cds, "names": missing_names},
        )
        if trainers_cache is not None:
            trainers_cache.update(missing_cds)

    def _ensure_stubs_owners() -> None:
        if not owner_cd_to_name:
            return
        cds = list(owner_cd_to_name.keys())
        if owners_cache is not None:
            cds = [c for c in cds if c not in owners_cache]
            if not cds:
                return
        rows = conn.execute(
            text("SELECT owner_cd FROM owners WHERE owner_cd = ANY(:cds)"),
            {"cds": cds},
        ).fetchall()
        existing = {row[0] for row in rows}
        if owners_cache is not None:
            owners_cache.update(existing)
        missing_cds = [c for c in cds if c not in existing]
        if not missing_cds:
            return
        missing_names = [owner_cd_to_name[c] for c in missing_cds]
        conn.execute(
            text("""
                INSERT INTO owners (owner_cd, owner_name, is_stub)
                SELECT t.cd, t.name, TRUE
                FROM unnest(CAST(:cds AS text[]), CAST(:names AS text[])) AS t(cd, name)
                ON CONFLICT (owner_cd) DO NOTHING
            """),
            {"cds": missing_cds, "names": missing_names},
        )
        if owners_cache is not None:
            owners_cache.update(missing_cds)

    _ensure_stubs_horses()
    _ensure_stubs_jockeys()
    _ensure_stubs_trainers()
    _ensure_stubs_owners()


def ensure_stub_masters(conn: Conn, se: Dict[str, Any]) -> None:
    """race_entry の FK 参照先がなければ is_stub=TRUE でマスタに挿入する。conn は既存トランザクション内の接続."""
    horse_cd = se.get("horse_cd")
    if horse_cd:
        row = conn.execute(
            text("SELECT 1 FROM horses WHERE horse_cd = :cd"),
            {"cd": horse_cd},
        ).fetchone()
        if not row:
            name = (se.get("horse_name") or "").strip() or horse_cd
            conn.execute(
                text("""
                    INSERT INTO horses (horse_cd, horse_name, is_stub)
                    VALUES (:horse_cd, :horse_name, TRUE)
                    ON CONFLICT (horse_cd) DO NOTHING
                """),
                {"horse_cd": horse_cd, "horse_name": name},
            )
    jockey_cd = se.get("jockey_cd")
    if jockey_cd:
        row = conn.execute(
            text("SELECT 1 FROM jockeys WHERE jockey_cd = :cd"),
            {"cd": jockey_cd},
        ).fetchone()
        if not row:
            name = (se.get("jockey_short_name") or "").strip() or jockey_cd
            conn.execute(
                text("""
                    INSERT INTO jockeys (jockey_cd, jockey_name, is_stub)
                    VALUES (:cd, :name, TRUE)
                    ON CONFLICT (jockey_cd) DO NOTHING
                """),
                {"cd": jockey_cd, "name": name},
            )
    trainer_cd = se.get("trainer_cd")
    if trainer_cd:
        row = conn.execute(
            text("SELECT 1 FROM trainers WHERE trainer_cd = :cd"),
            {"cd": trainer_cd},
        ).fetchone()
        if not row:
            name = (se.get("trainer_short_name") or "").strip() or trainer_cd
            conn.execute(
                text("""
                    INSERT INTO trainers (trainer_cd, trainer_name, is_stub)
                    VALUES (:cd, :name, TRUE)
                    ON CONFLICT (trainer_cd) DO NOTHING
                """),
                {"cd": trainer_cd, "name": name},
            )
    owner_cd = se.get("owner_cd")
    if owner_cd:
        row = conn.execute(
            text("SELECT 1 FROM owners WHERE owner_cd = :cd"),
            {"cd": owner_cd},
        ).fetchone()
        if not row:
            name = (se.get("owner_name") or "").strip() or owner_cd
            conn.execute(
                text("""
                    INSERT INTO owners (owner_cd, owner_name, is_stub)
                    VALUES (:cd, :name, TRUE)
                    ON CONFLICT (owner_cd) DO NOTHING
                """),
                {"cd": owner_cd, "name": name},
            )
