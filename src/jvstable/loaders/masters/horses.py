"""競走馬（horses）UPSERT."""

import json
from typing import Any, Dict, List, Optional

from sqlalchemy import text
from sqlalchemy.engine import Engine

from jvstable.loaders.masters._common import dedupe_rows_by_key

Conn = Any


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

    def _json(col: str) -> Optional[str]:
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


def upsert_horses_batch(
    conn: Conn,
    rows: List[Dict[str, Any]],
    *,
    is_stub: bool = False,
) -> None:
    """horses を複数行で 1 回の INSERT ON CONFLICT で UPSERT する。conn 必須."""
    if not rows:
        return
    rows = dedupe_rows_by_key(rows, "horse_cd")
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
