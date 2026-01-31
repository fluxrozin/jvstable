"""マスタ UPSERT（DIFN 用）およびスタブ挿入."""

import json
from typing import Any, Dict, List, Optional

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
    breeder_name_kana = (data.get("breeder_name_kana") or "").strip() or None
    breeder_name_eng = (data.get("breeder_name_eng") or "").strip() or None
    address = (data.get("address") or "").strip() or None
    hon_ruikei_raw = data.get("hon_ruikei")
    hon_ruikei = (
        json.dumps(hon_ruikei_raw, ensure_ascii=False)
        if hon_ruikei_raw is not None
        else None
    )
    ruikei_raw = data.get("ruikei")
    ruikei = (
        json.dumps(ruikei_raw, ensure_ascii=False) if ruikei_raw is not None else None
    )
    params = {
        "breeder_cd": breeder_cd,
        "breeder_name": breeder_name,
        "breeder_name_co": breeder_name_co,
        "breeder_name_kana": breeder_name_kana,
        "breeder_name_eng": breeder_name_eng,
        "address": address,
        "hon_ruikei": hon_ruikei,
        "ruikei": ruikei,
        "is_stub": is_stub,
    }
    stmt = text("""
                INSERT INTO breeders (
                    breeder_cd, breeder_name, breeder_name_co, breeder_name_kana,
                    breeder_name_eng, address, hon_ruikei, ruikei, is_stub
                )
                VALUES (
                    :breeder_cd, :breeder_name, :breeder_name_co, :breeder_name_kana,
                    :breeder_name_eng, :address, CAST(:hon_ruikei AS jsonb), CAST(:ruikei AS jsonb), :is_stub
                )
                ON CONFLICT (breeder_cd) DO UPDATE SET
                    breeder_name = EXCLUDED.breeder_name,
                    breeder_name_co = EXCLUDED.breeder_name_co,
                    breeder_name_kana = EXCLUDED.breeder_name_kana,
                    breeder_name_eng = EXCLUDED.breeder_name_eng,
                    address = EXCLUDED.address,
                    hon_ruikei = EXCLUDED.hon_ruikei,
                    ruikei = EXCLUDED.ruikei,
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
        f"breeder_name_kana_{i}": (data.get("breeder_name_kana") or "").strip() or None,
        f"breeder_name_eng_{i}": (data.get("breeder_name_eng") or "").strip() or None,
        f"address_{i}": (data.get("address") or "").strip() or None,
        f"hon_ruikei_{i}": _j(data.get("hon_ruikei")),
        f"ruikei_{i}": _j(data.get("ruikei")),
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
        f"(:breeder_cd_{i}, :breeder_name_{i}, :breeder_name_co_{i}, :breeder_name_kana_{i},"
        f" :breeder_name_eng_{i}, :address_{i}, CAST(:hon_ruikei_{i} AS jsonb), CAST(:ruikei_{i} AS jsonb), :is_stub_{i})"
        for i in range(n)
    ]
    stmt = text(
        "INSERT INTO breeders (breeder_cd, breeder_name, breeder_name_co, breeder_name_kana,"
        " breeder_name_eng, address, hon_ruikei, ruikei, is_stub) VALUES "
        + ", ".join(placeholders)
        + """
        ON CONFLICT (breeder_cd) DO UPDATE SET
            breeder_name = EXCLUDED.breeder_name,
            breeder_name_co = EXCLUDED.breeder_name_co,
            breeder_name_kana = EXCLUDED.breeder_name_kana,
            breeder_name_eng = EXCLUDED.breeder_name_eng,
            address = EXCLUDED.address,
            hon_ruikei = EXCLUDED.hon_ruikei,
            ruikei = EXCLUDED.ruikei,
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
    owner_name_kana = (data.get("owner_name_kana") or "").strip() or None
    owner_name_eng = (data.get("owner_name_eng") or "").strip() or None
    fukusyoku = (data.get("fukusyoku") or "").strip() or None
    hon_ruikei_raw = data.get("hon_ruikei")
    hon_ruikei = (
        json.dumps(hon_ruikei_raw, ensure_ascii=False)
        if hon_ruikei_raw is not None
        else None
    )
    ruikei_raw = data.get("ruikei")
    ruikei = (
        json.dumps(ruikei_raw, ensure_ascii=False) if ruikei_raw is not None else None
    )
    stmt = text("""
                INSERT INTO owners (
                    owner_cd, owner_name, owner_name_co, owner_name_kana,
                    owner_name_eng, fukusyoku, hon_ruikei, ruikei, is_stub
                )
                VALUES (
                    :owner_cd, :owner_name, :owner_name_co, :owner_name_kana,
                    :owner_name_eng, :fukusyoku, CAST(:hon_ruikei AS jsonb), CAST(:ruikei AS jsonb), :is_stub
                )
                ON CONFLICT (owner_cd) DO UPDATE SET
                    owner_name = EXCLUDED.owner_name,
                    owner_name_co = EXCLUDED.owner_name_co,
                    owner_name_kana = EXCLUDED.owner_name_kana,
                    owner_name_eng = EXCLUDED.owner_name_eng,
                    fukusyoku = EXCLUDED.fukusyoku,
                    hon_ruikei = EXCLUDED.hon_ruikei,
                    ruikei = EXCLUDED.ruikei,
                    is_stub = EXCLUDED.is_stub,
                    updated_at = CURRENT_TIMESTAMP
            """)
    params = {
        "owner_cd": owner_cd,
        "owner_name": owner_name,
        "owner_name_co": owner_name_co,
        "owner_name_kana": owner_name_kana,
        "owner_name_eng": owner_name_eng,
        "fukusyoku": fukusyoku,
        "hon_ruikei": hon_ruikei,
        "ruikei": ruikei,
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
        f"owner_name_kana_{i}": (data.get("owner_name_kana") or "").strip() or None,
        f"owner_name_eng_{i}": (data.get("owner_name_eng") or "").strip() or None,
        f"fukusyoku_{i}": (data.get("fukusyoku") or "").strip() or None,
        f"hon_ruikei_{i}": _j(data.get("hon_ruikei")),
        f"ruikei_{i}": _j(data.get("ruikei")),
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
        f"(:owner_cd_{i}, :owner_name_{i}, :owner_name_co_{i}, :owner_name_kana_{i},"
        f" :owner_name_eng_{i}, :fukusyoku_{i}, CAST(:hon_ruikei_{i} AS jsonb), CAST(:ruikei_{i} AS jsonb), :is_stub_{i})"
        for i in range(n)
    ]
    stmt = text(
        "INSERT INTO owners (owner_cd, owner_name, owner_name_co, owner_name_kana,"
        " owner_name_eng, fukusyoku, hon_ruikei, ruikei, is_stub) VALUES "
        + ", ".join(placeholders)
        + """
        ON CONFLICT (owner_cd) DO UPDATE SET
            owner_name = EXCLUDED.owner_name,
            owner_name_co = EXCLUDED.owner_name_co,
            owner_name_kana = EXCLUDED.owner_name_kana,
            owner_name_eng = EXCLUDED.owner_name_eng,
            fukusyoku = EXCLUDED.fukusyoku,
            hon_ruikei = EXCLUDED.hon_ruikei,
            ruikei = EXCLUDED.ruikei,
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
        "jockey_name_kana": data.get("jockey_name_kana"),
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
        "data_kubun": data.get("data_kubun"),
        "hatu_ki_jyo": _json("hatu_ki_jyo"),
        "hatu_syori": _json("hatu_syori"),
        "saikin_jyusyo": _json("saikin_jyusyo"),
        "hon_ruikei": _json("hon_ruikei"),
        "zen_ruikei": _json("zen_ruikei"),
        "ruikei": _json("ruikei"),
        "is_stub": is_stub,
    }
    stmt = text("""
                INSERT INTO jockeys (
                    jockey_cd, jockey_name, jockey_name_kana, jockey_name_eng,
                    jockey_short_name, birth_date, gender_cd, license_cd, apprentice_cd,
                    region_cd, belonging_cd, invitation_area, trainer_cd, trainer_short_name,
                    issue_date, deletion_date, deletion_type, data_kubun,
                    hatu_ki_jyo, hatu_syori, saikin_jyusyo,
                    hon_ruikei, zen_ruikei, ruikei, is_stub
                ) VALUES (
                    :jockey_cd, :jockey_name, :jockey_name_kana, :jockey_name_eng,
                    :jockey_short_name, :birth_date, :gender_cd, :license_cd, :apprentice_cd,
                    :region_cd, :belonging_cd, :invitation_area, :trainer_cd, :trainer_short_name,
                    :issue_date, :deletion_date, :deletion_type, :data_kubun,
                    CAST(:hatu_ki_jyo AS jsonb), CAST(:hatu_syori AS jsonb),
                    CAST(:saikin_jyusyo AS jsonb),
                    CAST(:hon_ruikei AS jsonb), CAST(:zen_ruikei AS jsonb), CAST(:ruikei AS jsonb),
                    :is_stub
                )
                ON CONFLICT (jockey_cd) DO UPDATE SET
                    jockey_name = EXCLUDED.jockey_name,
                    jockey_name_kana = EXCLUDED.jockey_name_kana,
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
                    data_kubun = EXCLUDED.data_kubun,
                    hatu_ki_jyo = EXCLUDED.hatu_ki_jyo,
                    hatu_syori = EXCLUDED.hatu_syori,
                    saikin_jyusyo = EXCLUDED.saikin_jyusyo,
                    hon_ruikei = EXCLUDED.hon_ruikei,
                    zen_ruikei = EXCLUDED.zen_ruikei,
                    ruikei = EXCLUDED.ruikei,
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
        f"jockey_name_kana_{i}": data.get("jockey_name_kana"),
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
        f"data_kubun_{i}": data.get("data_kubun"),
        f"hatu_ki_jyo_{i}": _j("hatu_ki_jyo"),
        f"hatu_syori_{i}": _j("hatu_syori"),
        f"saikin_jyusyo_{i}": _j("saikin_jyusyo"),
        f"hon_ruikei_{i}": _j("hon_ruikei"),
        f"zen_ruikei_{i}": _j("zen_ruikei"),
        f"ruikei_{i}": _j("ruikei"),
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
        "jockey_cd, jockey_name, jockey_name_kana, jockey_name_eng, jockey_short_name,"
        " birth_date, gender_cd, license_cd, apprentice_cd, region_cd, belonging_cd,"
        " invitation_area, trainer_cd, trainer_short_name, issue_date, deletion_date,"
        " deletion_type, data_kubun, hatu_ki_jyo, hatu_syori, saikin_jyusyo,"
        " hon_ruikei, zen_ruikei, ruikei, is_stub"
    )
    placeholders = [
        f"(:jockey_cd_{i}, :jockey_name_{i}, :jockey_name_kana_{i}, :jockey_name_eng_{i},"
        f" :jockey_short_name_{i}, :birth_date_{i}, :gender_cd_{i}, :license_cd_{i}, :apprentice_cd_{i},"
        f" :region_cd_{i}, :belonging_cd_{i}, :invitation_area_{i}, :trainer_cd_{i}, :trainer_short_name_{i},"
        f" :issue_date_{i}, :deletion_date_{i}, :deletion_type_{i}, :data_kubun_{i},"
        f" CAST(:hatu_ki_jyo_{i} AS jsonb), CAST(:hatu_syori_{i} AS jsonb), CAST(:saikin_jyusyo_{i} AS jsonb),"
        f" CAST(:hon_ruikei_{i} AS jsonb), CAST(:zen_ruikei_{i} AS jsonb), CAST(:ruikei_{i} AS jsonb), :is_stub_{i})"
        for i in range(n)
    ]
    stmt = text(
        f"INSERT INTO jockeys ({cols}) VALUES "
        + ", ".join(placeholders)
        + """
        ON CONFLICT (jockey_cd) DO UPDATE SET
            jockey_name = EXCLUDED.jockey_name,
            jockey_name_kana = EXCLUDED.jockey_name_kana,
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
            data_kubun = EXCLUDED.data_kubun,
            hatu_ki_jyo = EXCLUDED.hatu_ki_jyo,
            hatu_syori = EXCLUDED.hatu_syori,
            saikin_jyusyo = EXCLUDED.saikin_jyusyo,
            hon_ruikei = EXCLUDED.hon_ruikei,
            zen_ruikei = EXCLUDED.zen_ruikei,
            ruikei = EXCLUDED.ruikei,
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
        "trainer_name_kana": data.get("trainer_name_kana"),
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
        "data_kubun": data.get("data_kubun"),
        "saikin_jyusyo": _json("saikin_jyusyo"),
        "hon_ruikei": _json("hon_ruikei"),
        "zen_ruikei": _json("zen_ruikei"),
        "ruikei": _json("ruikei"),
        "is_stub": is_stub,
    }
    stmt = text("""
                INSERT INTO trainers (
                    trainer_cd, trainer_name, trainer_name_kana, trainer_name_eng,
                    trainer_short_name, birth_date, gender_cd, region_cd, belonging_cd,
                    invitation_area, issue_date, deletion_date, deletion_type,
                    data_kubun, saikin_jyusyo, hon_ruikei, zen_ruikei, ruikei, is_stub
                ) VALUES (
                    :trainer_cd, :trainer_name, :trainer_name_kana, :trainer_name_eng,
                    :trainer_short_name, :birth_date, :gender_cd, :region_cd, :belonging_cd,
                    :invitation_area, :issue_date, :deletion_date, :deletion_type,
                    :data_kubun,
                    CAST(:saikin_jyusyo AS jsonb), CAST(:hon_ruikei AS jsonb),
                    CAST(:zen_ruikei AS jsonb), CAST(:ruikei AS jsonb), :is_stub
                )
                ON CONFLICT (trainer_cd) DO UPDATE SET
                    trainer_name = EXCLUDED.trainer_name,
                    trainer_name_kana = EXCLUDED.trainer_name_kana,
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
                    data_kubun = EXCLUDED.data_kubun,
                    saikin_jyusyo = EXCLUDED.saikin_jyusyo,
                    hon_ruikei = EXCLUDED.hon_ruikei,
                    zen_ruikei = EXCLUDED.zen_ruikei,
                    ruikei = EXCLUDED.ruikei,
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
        f"trainer_name_kana_{i}": data.get("trainer_name_kana"),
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
        f"data_kubun_{i}": data.get("data_kubun"),
        f"saikin_jyusyo_{i}": _j("saikin_jyusyo"),
        f"hon_ruikei_{i}": _j("hon_ruikei"),
        f"zen_ruikei_{i}": _j("zen_ruikei"),
        f"ruikei_{i}": _j("ruikei"),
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
        f"(:trainer_cd_{i}, :trainer_name_{i}, :trainer_name_kana_{i}, :trainer_name_eng_{i},"
        f" :trainer_short_name_{i}, :birth_date_{i}, :gender_cd_{i}, :region_cd_{i}, :belonging_cd_{i},"
        f" :invitation_area_{i}, :issue_date_{i}, :deletion_date_{i}, :deletion_type_{i}, :data_kubun_{i},"
        f" CAST(:saikin_jyusyo_{i} AS jsonb), CAST(:hon_ruikei_{i} AS jsonb),"
        f" CAST(:zen_ruikei_{i} AS jsonb), CAST(:ruikei_{i} AS jsonb), :is_stub_{i})"
        for i in range(n)
    ]
    stmt = text(
        "INSERT INTO trainers (trainer_cd, trainer_name, trainer_name_kana, trainer_name_eng,"
        " trainer_short_name, birth_date, gender_cd, region_cd, belonging_cd, invitation_area,"
        " issue_date, deletion_date, deletion_type, data_kubun, saikin_jyusyo, hon_ruikei, zen_ruikei, ruikei, is_stub)"
        " VALUES "
        + ", ".join(placeholders)
        + """
        ON CONFLICT (trainer_cd) DO UPDATE SET
            trainer_name = EXCLUDED.trainer_name,
            trainer_name_kana = EXCLUDED.trainer_name_kana,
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
            data_kubun = EXCLUDED.data_kubun,
            saikin_jyusyo = EXCLUDED.saikin_jyusyo,
            hon_ruikei = EXCLUDED.hon_ruikei,
            zen_ruikei = EXCLUDED.zen_ruikei,
            ruikei = EXCLUDED.ruikei,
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
        "horse_name_kana": data.get("horse_name_kana"),
        "horse_name_eng": data.get("horse_name_eng"),
        "birth_date": data.get("birth_date"),
        "horse_sex_cd": data.get("horse_sex_cd"),
        "breed_cd": data.get("breed_cd"),
        "coat_color_cd": data.get("coat_color_cd"),
        "horse_symbol_cd": data.get("horse_symbol_cd"),
        "belonging_cd": data.get("belonging_cd"),
        "status": status,
        "data_kubun": data.get("data_kubun"),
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
        "chaku_sogo": _json("chaku_sogo"),
        "chaku_chuo": _json("chaku_chuo"),
        "chaku_kaisu_ba": _json("chaku_kaisu_ba"),
        "chaku_kaisu_jyotai": _json("chaku_kaisu_jyotai"),
        "chaku_kaisu_kyori": _json("chaku_kaisu_kyori"),
        "kyakusitu_nige": data.get("kyakusitu_nige"),
        "kyakusitu_senko": data.get("kyakusitu_senko"),
        "kyakusitu_sashi": data.get("kyakusitu_sashi"),
        "kyakusitu_oikomi": data.get("kyakusitu_oikomi"),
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
                    horse_cd, horse_name, horse_name_kana, horse_name_eng,
                    birth_date, horse_sex_cd, breed_cd, coat_color_cd, horse_symbol_cd,
                    belonging_cd, status, data_kubun, registration_date, deletion_date,
                    jra_facility_flag, trainer_cd, trainer_short_name, invitation_area,
                    breeder_cd, breeder_name, birthplace_name, owner_cd, owner_name,
                    total_flat_prize, total_steeple_prize, total_flat_added_prize,
                    total_steeple_added_prize, total_flat_obtained_prize, total_steeple_obtained_prize,
                    chaku_sogo, chaku_chuo, chaku_kaisu_ba, chaku_kaisu_jyotai, chaku_kaisu_kyori,
                    kyakusitu_nige, kyakusitu_senko, kyakusitu_sashi, kyakusitu_oikomi,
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
                    :horse_cd, :horse_name, :horse_name_kana, :horse_name_eng,
                    :birth_date, :horse_sex_cd, :breed_cd, :coat_color_cd, :horse_symbol_cd,
                    :belonging_cd, :status, :data_kubun, :registration_date, :deletion_date,
                    :jra_facility_flag, :trainer_cd, :trainer_short_name, :invitation_area,
                    :breeder_cd, :breeder_name, :birthplace_name, :owner_cd, :owner_name,
                    :total_flat_prize, :total_steeple_prize, :total_flat_added_prize,
                    :total_steeple_added_prize, :total_flat_obtained_prize, :total_steeple_obtained_prize,
                    CAST(:chaku_sogo AS jsonb), CAST(:chaku_chuo AS jsonb), CAST(:chaku_kaisu_ba AS jsonb),
                    CAST(:chaku_kaisu_jyotai AS jsonb), CAST(:chaku_kaisu_kyori AS jsonb),
                    :kyakusitu_nige, :kyakusitu_senko, :kyakusitu_sashi, :kyakusitu_oikomi,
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
                    horse_name_kana = EXCLUDED.horse_name_kana,
                    horse_name_eng = EXCLUDED.horse_name_eng,
                    birth_date = EXCLUDED.birth_date,
                    horse_sex_cd = EXCLUDED.horse_sex_cd,
                    breed_cd = EXCLUDED.breed_cd,
                    coat_color_cd = EXCLUDED.coat_color_cd,
                    horse_symbol_cd = EXCLUDED.horse_symbol_cd,
                    belonging_cd = EXCLUDED.belonging_cd,
                    status = EXCLUDED.status,
                    data_kubun = EXCLUDED.data_kubun,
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
                    chaku_sogo = EXCLUDED.chaku_sogo,
                    chaku_chuo = EXCLUDED.chaku_chuo,
                    chaku_kaisu_ba = EXCLUDED.chaku_kaisu_ba,
                    chaku_kaisu_jyotai = EXCLUDED.chaku_kaisu_jyotai,
                    chaku_kaisu_kyori = EXCLUDED.chaku_kaisu_kyori,
                    kyakusitu_nige = EXCLUDED.kyakusitu_nige,
                    kyakusitu_senko = EXCLUDED.kyakusitu_senko,
                    kyakusitu_sashi = EXCLUDED.kyakusitu_sashi,
                    kyakusitu_oikomi = EXCLUDED.kyakusitu_oikomi,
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
        f"horse_name_kana_{i}": data.get("horse_name_kana"),
        f"horse_name_eng_{i}": data.get("horse_name_eng"),
        f"birth_date_{i}": data.get("birth_date"),
        f"horse_sex_cd_{i}": data.get("horse_sex_cd"),
        f"breed_cd_{i}": data.get("breed_cd"),
        f"coat_color_cd_{i}": data.get("coat_color_cd"),
        f"horse_symbol_cd_{i}": data.get("horse_symbol_cd"),
        f"belonging_cd_{i}": data.get("belonging_cd"),
        f"status_{i}": status,
        f"data_kubun_{i}": data.get("data_kubun"),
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
        f"chaku_sogo_{i}": _j("chaku_sogo"),
        f"chaku_chuo_{i}": _j("chaku_chuo"),
        f"chaku_kaisu_ba_{i}": _j("chaku_kaisu_ba"),
        f"chaku_kaisu_jyotai_{i}": _j("chaku_kaisu_jyotai"),
        f"chaku_kaisu_kyori_{i}": _j("chaku_kaisu_kyori"),
        f"kyakusitu_nige_{i}": data.get("kyakusitu_nige"),
        f"kyakusitu_senko_{i}": data.get("kyakusitu_senko"),
        f"kyakusitu_sashi_{i}": data.get("kyakusitu_sashi"),
        f"kyakusitu_oikomi_{i}": data.get("kyakusitu_oikomi"),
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
        "(:horse_cd_{i}, :horse_name_{i}, :horse_name_kana_{i}, :horse_name_eng_{i},"
        " :birth_date_{i}, :horse_sex_cd_{i}, :breed_cd_{i}, :coat_color_cd_{i}, :horse_symbol_cd_{i},"
        " :belonging_cd_{i}, :status_{i}, :data_kubun_{i}, :registration_date_{i}, :deletion_date_{i},"
        " :jra_facility_flag_{i}, :trainer_cd_{i}, :trainer_short_name_{i}, :invitation_area_{i},"
        " :breeder_cd_{i}, :breeder_name_{i}, :birthplace_name_{i}, :owner_cd_{i}, :owner_name_{i},"
        " :total_flat_prize_{i}, :total_steeple_prize_{i}, :total_flat_added_prize_{i},"
        " :total_steeple_added_prize_{i}, :total_flat_obtained_prize_{i}, :total_steeple_obtained_prize_{i},"
        " CAST(:chaku_sogo_{i} AS jsonb), CAST(:chaku_chuo_{i} AS jsonb), CAST(:chaku_kaisu_ba_{i} AS jsonb),"
        " CAST(:chaku_kaisu_jyotai_{i} AS jsonb), CAST(:chaku_kaisu_kyori_{i} AS jsonb),"
        " :kyakusitu_nige_{i}, :kyakusitu_senko_{i}, :kyakusitu_sashi_{i}, :kyakusitu_oikomi_{i},"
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
        "horse_cd, horse_name, horse_name_kana, horse_name_eng, birth_date, horse_sex_cd, breed_cd,"
        " coat_color_cd, horse_symbol_cd, belonging_cd, status, data_kubun, registration_date, deletion_date,"
        " jra_facility_flag, trainer_cd, trainer_short_name, invitation_area, breeder_cd, breeder_name,"
        " birthplace_name, owner_cd, owner_name, total_flat_prize, total_steeple_prize, total_flat_added_prize,"
        " total_steeple_added_prize, total_flat_obtained_prize, total_steeple_obtained_prize,"
        " chaku_sogo, chaku_chuo, chaku_kaisu_ba, chaku_kaisu_jyotai, chaku_kaisu_kyori,"
        " kyakusitu_nige, kyakusitu_senko, kyakusitu_sashi, kyakusitu_oikomi, race_count, breeding_num,"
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
            horse_name_kana = EXCLUDED.horse_name_kana,
            horse_name_eng = EXCLUDED.horse_name_eng,
            birth_date = EXCLUDED.birth_date,
            horse_sex_cd = EXCLUDED.horse_sex_cd,
            breed_cd = EXCLUDED.breed_cd,
            coat_color_cd = EXCLUDED.coat_color_cd,
            horse_symbol_cd = EXCLUDED.horse_symbol_cd,
            belonging_cd = EXCLUDED.belonging_cd,
            status = EXCLUDED.status,
            data_kubun = EXCLUDED.data_kubun,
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
            chaku_sogo = EXCLUDED.chaku_sogo,
            chaku_chuo = EXCLUDED.chaku_chuo,
            chaku_kaisu_ba = EXCLUDED.chaku_kaisu_ba,
            chaku_kaisu_jyotai = EXCLUDED.chaku_kaisu_jyotai,
            chaku_kaisu_kyori = EXCLUDED.chaku_kaisu_kyori,
            kyakusitu_nige = EXCLUDED.kyakusitu_nige,
            kyakusitu_senko = EXCLUDED.kyakusitu_senko,
            kyakusitu_sashi = EXCLUDED.kyakusitu_sashi,
            kyakusitu_oikomi = EXCLUDED.kyakusitu_oikomi,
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
