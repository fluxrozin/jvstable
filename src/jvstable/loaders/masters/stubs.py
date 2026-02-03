"""マスタスタブ（ゴースト）挿入."""

from typing import Any, Dict, List

from sqlalchemy import text

Conn = Any


def ensure_stub_masters_for_race_entries(
    conn: Conn,
    se_list: List[Dict[str, Any]],
) -> None:
    """1 レース分の se_list から horse_cd / jockey_cd / trainer_cd / owner_cd を集め、
    存在しないコードだけをスタブ（is_stub=TRUE）で一括挿入する。
    race_entries の FK を満たすために flush_race_and_entries の前に呼ぶ。
    """
    horse_cds = [c for c in {se.get("horse_cd") for se in se_list} if c]
    jockey_cds = [c for c in {se.get("jockey_cd") for se in se_list} if c]
    trainer_cds = [c for c in {se.get("trainer_cd") for se in se_list} if c]
    owner_cds = [c for c in {se.get("owner_cd") for se in se_list} if c]

    def _existing_cds(table: str, pk_col: str, cds: List[str]) -> set[str]:
        if not cds:
            return set()
        rows = conn.execute(
            text(f"SELECT {pk_col} FROM {table} WHERE {pk_col} = ANY(:cds)"),
            {"cds": cds},
        ).fetchall()
        return {row[0] for row in rows}

    existing_horses = _existing_cds("horses", "horse_cd", horse_cds)
    missing_horses = [c for c in horse_cds if c not in existing_horses]
    if missing_horses:
        horse_name_by_cd: Dict[str, str] = {}
        for se in se_list:
            cd = se.get("horse_cd")
            if cd and cd not in horse_name_by_cd:
                name = (se.get("horse_name") or "").strip() or cd
                horse_name_by_cd[cd] = name
        names = [horse_name_by_cd.get(c, c) for c in missing_horses]
        conn.execute(
            text("""
                INSERT INTO horses (horse_cd, horse_name, is_stub)
                SELECT u.cd, COALESCE(NULLIF(TRIM(u.name), ''), u.cd), TRUE
                FROM unnest(CAST(:cds AS text[]), CAST(:names AS text[])) AS u(cd, name)
                ON CONFLICT (horse_cd) DO NOTHING
            """),
            {"cds": missing_horses, "names": names},
        )
    existing_jockeys = _existing_cds("jockeys", "jockey_cd", jockey_cds)
    missing_jockeys = [c for c in jockey_cds if c not in existing_jockeys]
    if missing_jockeys:
        conn.execute(
            text("""
                INSERT INTO jockeys (jockey_cd, jockey_name, is_stub)
                SELECT u.cd, u.cd, TRUE
                FROM unnest(CAST(:cds AS text[])) AS u(cd)
                ON CONFLICT (jockey_cd) DO NOTHING
            """),
            {"cds": missing_jockeys},
        )
    existing_trainers = _existing_cds("trainers", "trainer_cd", trainer_cds)
    missing_trainers = [c for c in trainer_cds if c not in existing_trainers]
    if missing_trainers:
        conn.execute(
            text("""
                INSERT INTO trainers (trainer_cd, trainer_name, is_stub)
                SELECT u.cd, u.cd, TRUE
                FROM unnest(CAST(:cds AS text[])) AS u(cd)
                ON CONFLICT (trainer_cd) DO NOTHING
            """),
            {"cds": missing_trainers},
        )
    existing_owners = _existing_cds("owners", "owner_cd", owner_cds)
    missing_owners = [c for c in owner_cds if c not in existing_owners]
    if missing_owners:
        conn.execute(
            text("""
                INSERT INTO owners (owner_cd, owner_name, is_stub)
                SELECT u.cd, u.cd, TRUE
                FROM unnest(CAST(:cds AS text[])) AS u(cd)
                ON CONFLICT (owner_cd) DO NOTHING
            """),
            {"cds": missing_owners},
        )
