"""マスタ UPSERT（DIFN 用）およびスタブ挿入."""

from typing import Any, Dict

from sqlalchemy import text
from sqlalchemy.engine import Engine

# Connection は begin() の戻り値（Connection 互換）
Conn = Any


def upsert_breeder(
    engine: Engine, data: Dict[str, Any], *, is_stub: bool = False
) -> None:
    """breeders を UPSERT。参照先不在時は is_stub=TRUE で挿入する用."""
    breeder_cd = data.get("breeder_cd")
    if not breeder_cd:
        return
    breeder_name = (data.get("breeder_name") or "").strip() or str(breeder_cd)
    with engine.begin() as conn:
        conn.execute(
            text("""
                INSERT INTO breeders (breeder_cd, breeder_name, is_stub)
                VALUES (:breeder_cd, :breeder_name, :is_stub)
                ON CONFLICT (breeder_cd) DO UPDATE SET
                    breeder_name = EXCLUDED.breeder_name,
                    is_stub = EXCLUDED.is_stub,
                    updated_at = CURRENT_TIMESTAMP
            """),
            {
                "breeder_cd": breeder_cd,
                "breeder_name": breeder_name,
                "is_stub": is_stub,
            },
        )


def upsert_owner(
    engine: Engine, data: Dict[str, Any], *, is_stub: bool = False
) -> None:
    """owners を UPSERT."""
    owner_cd = data.get("owner_cd")
    if not owner_cd:
        return
    owner_name = (data.get("owner_name") or "").strip() or str(owner_cd)
    with engine.begin() as conn:
        conn.execute(
            text("""
                INSERT INTO owners (owner_cd, owner_name, is_stub)
                VALUES (:owner_cd, :owner_name, :is_stub)
                ON CONFLICT (owner_cd) DO UPDATE SET
                    owner_name = EXCLUDED.owner_name,
                    is_stub = EXCLUDED.is_stub,
                    updated_at = CURRENT_TIMESTAMP
            """),
            {"owner_cd": owner_cd, "owner_name": owner_name, "is_stub": is_stub},
        )


def upsert_jockey(
    engine: Engine, data: Dict[str, Any], *, is_stub: bool = False
) -> None:
    """jockeys を UPSERT."""
    jockey_cd = data.get("jockey_cd")
    if not jockey_cd:
        return
    jockey_name = (data.get("jockey_name") or "").strip() or str(jockey_cd)
    with engine.begin() as conn:
        conn.execute(
            text("""
                INSERT INTO jockeys (
                    jockey_cd, jockey_name, jockey_name_kana, jockey_name_eng,
                    jockey_short_name, birth_date, gender_cd, license_cd, apprentice_cd,
                    region_cd, belonging_cd, invitation_area, trainer_cd, trainer_short_name,
                    issue_date, deletion_date, deletion_type, is_stub
                ) VALUES (
                    :jockey_cd, :jockey_name, :jockey_name_kana, :jockey_name_eng,
                    :jockey_short_name, :birth_date, :gender_cd, :license_cd, :apprentice_cd,
                    :region_cd, :belonging_cd, :invitation_area, :trainer_cd, :trainer_short_name,
                    :issue_date, :deletion_date, :deletion_type, :is_stub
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
                    is_stub = EXCLUDED.is_stub,
                    updated_at = CURRENT_TIMESTAMP
            """),
            {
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
                "is_stub": is_stub,
            },
        )


def upsert_trainer(
    engine: Engine, data: Dict[str, Any], *, is_stub: bool = False
) -> None:
    """trainers を UPSERT."""
    trainer_cd = data.get("trainer_cd")
    if not trainer_cd:
        return
    trainer_name = (data.get("trainer_name") or "").strip() or str(trainer_cd)
    with engine.begin() as conn:
        conn.execute(
            text("""
                INSERT INTO trainers (
                    trainer_cd, trainer_name, trainer_name_kana, trainer_name_eng,
                    trainer_short_name, birth_date, region_cd, belonging_cd,
                    issue_date, deletion_date, deletion_type, is_stub
                ) VALUES (
                    :trainer_cd, :trainer_name, :trainer_name_kana, :trainer_name_eng,
                    :trainer_short_name, :birth_date, :region_cd, :belonging_cd,
                    :issue_date, :deletion_date, :deletion_type, :is_stub
                )
                ON CONFLICT (trainer_cd) DO UPDATE SET
                    trainer_name = EXCLUDED.trainer_name,
                    trainer_name_kana = EXCLUDED.trainer_name_kana,
                    trainer_name_eng = EXCLUDED.trainer_name_eng,
                    trainer_short_name = EXCLUDED.trainer_short_name,
                    birth_date = EXCLUDED.birth_date,
                    region_cd = EXCLUDED.region_cd,
                    belonging_cd = EXCLUDED.belonging_cd,
                    issue_date = EXCLUDED.issue_date,
                    deletion_date = EXCLUDED.deletion_date,
                    deletion_type = EXCLUDED.deletion_type,
                    is_stub = EXCLUDED.is_stub,
                    updated_at = CURRENT_TIMESTAMP
            """),
            {
                "trainer_cd": trainer_cd,
                "trainer_name": trainer_name,
                "trainer_name_kana": data.get("trainer_name_kana"),
                "trainer_name_eng": data.get("trainer_name_eng"),
                "trainer_short_name": data.get("trainer_short_name"),
                "birth_date": data.get("birth_date"),
                "region_cd": data.get("region_cd"),
                "belonging_cd": data.get("belonging_cd"),
                "issue_date": data.get("issue_date"),
                "deletion_date": data.get("deletion_date"),
                "deletion_type": data.get("deletion_type"),
                "is_stub": is_stub,
            },
        )


def upsert_horse(
    engine: Engine, data: Dict[str, Any], *, is_stub: bool = False
) -> None:
    """horses を UPSERT（血統3代非正規化含む）。参照先不在時は is_stub=TRUE で挿入する用."""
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
    with engine.begin() as conn:
        conn.execute(
            text("""
                INSERT INTO horses (
                    horse_cd, horse_name, horse_name_kana, horse_name_eng,
                    birth_date, horse_sex_cd, breed_cd, coat_color_cd, belonging_cd,
                    breeder_cd, breeding_num, birthplace_name,
                    sire_cd, sire_name, dam_cd, dam_name,
                    sire_sire_cd, sire_sire_name, sire_dam_cd, sire_dam_name,
                    dam_sire_cd, dam_sire_name, dam_dam_cd, dam_dam_name,
                    sire_sire_sire_cd, sire_sire_sire_name, sire_sire_dam_cd, sire_sire_dam_name,
                    sire_dam_sire_cd, sire_dam_sire_name, sire_dam_dam_cd, sire_dam_dam_name,
                    dam_sire_sire_cd, dam_sire_sire_name, dam_sire_dam_cd, dam_sire_dam_name,
                    dam_dam_sire_cd, dam_dam_sire_name, dam_dam_dam_cd, dam_dam_dam_name,
                    status, is_stub
                ) VALUES (
                    :horse_cd, :horse_name, :horse_name_kana, :horse_name_eng,
                    :birth_date, :horse_sex_cd, :breed_cd, :coat_color_cd, :belonging_cd,
                    :breeder_cd, :breeding_num, :birthplace_name,
                    :sire_cd, :sire_name, :dam_cd, :dam_name,
                    :sire_sire_cd, :sire_sire_name, :sire_dam_cd, :sire_dam_name,
                    :dam_sire_cd, :dam_sire_name, :dam_dam_cd, :dam_dam_name,
                    :sire_sire_sire_cd, :sire_sire_sire_name, :sire_sire_dam_cd, :sire_sire_dam_name,
                    :sire_dam_sire_cd, :sire_dam_sire_name, :sire_dam_dam_cd, :sire_dam_dam_name,
                    :dam_sire_sire_cd, :dam_sire_sire_name, :dam_sire_dam_cd, :dam_sire_dam_name,
                    :dam_dam_sire_cd, :dam_dam_sire_name, :dam_dam_dam_cd, :dam_dam_dam_name,
                    :status, :is_stub
                )
                ON CONFLICT (horse_cd) DO UPDATE SET
                    horse_name = EXCLUDED.horse_name,
                    horse_name_kana = EXCLUDED.horse_name_kana,
                    horse_name_eng = EXCLUDED.horse_name_eng,
                    birth_date = EXCLUDED.birth_date,
                    horse_sex_cd = EXCLUDED.horse_sex_cd,
                    breed_cd = EXCLUDED.breed_cd,
                    coat_color_cd = EXCLUDED.coat_color_cd,
                    belonging_cd = EXCLUDED.belonging_cd,
                    breeder_cd = EXCLUDED.breeder_cd,
                    breeding_num = EXCLUDED.breeding_num,
                    birthplace_name = EXCLUDED.birthplace_name,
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
                    status = EXCLUDED.status,
                    is_stub = EXCLUDED.is_stub,
                    updated_at = CURRENT_TIMESTAMP
            """),
            {
                "horse_cd": horse_cd,
                "horse_name": horse_name,
                "horse_name_kana": data.get("horse_name_kana"),
                "horse_name_eng": data.get("horse_name_eng"),
                "birth_date": data.get("birth_date"),
                "horse_sex_cd": data.get("horse_sex_cd"),
                "breed_cd": data.get("breed_cd"),
                "coat_color_cd": data.get("coat_color_cd"),
                "belonging_cd": data.get("belonging_cd"),
                "breeder_cd": data.get("breeder_cd"),
                "breeding_num": data.get("breeding_num"),
                "birthplace_name": data.get("birthplace_name"),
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
                "status": status,
                "is_stub": is_stub,
            },
        )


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
