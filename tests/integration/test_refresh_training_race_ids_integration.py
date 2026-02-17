"""training_records.race_id 推定更新の結合テスト."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from jvstable.infra.database import refresh_training_record_race_ids


@pytest.mark.integration
def test_refresh_training_record_race_ids_sets_race_id(db_engine) -> None:
    """
    調教（horse_cd, training_date）と、その後の出走（race_entries）を投入したあと
    refresh_training_record_race_ids を実行すると、    training_records.race_id が
    調教日以降の最初の出走の race_id で更新されること。
    """
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE training_records, race_entries, races, horses, jockeys, trainers, owners RESTART IDENTITY CASCADE"
            )
        )

    with db_engine.begin() as conn:
        conn.execute(
            text("""
                INSERT INTO horses (horse_cd, horse_name)
                VALUES ('0000000001', 'テスト馬')
            """)
        )
        conn.execute(
            text("""
                INSERT INTO jockeys (jockey_cd, jockey_name)
                VALUES ('00001', 'テスト騎手')
            """)
        )
        conn.execute(
            text("""
                INSERT INTO trainers (trainer_cd, trainer_name)
                VALUES ('00001', 'テスト調教師')
            """)
        )
        conn.execute(
            text("""
                INSERT INTO owners (owner_cd, owner_name)
                VALUES ('000001', 'テスト馬主')
            """)
        )
        conn.execute(
            text("""
                INSERT INTO races (race_id, race_date, course_cd, round_number, day_number, race_number)
                VALUES ('202401150501', '2024-01-15', '05', '01', '01', 1)
            """)
        )
        conn.execute(
            text("""
                INSERT INTO race_entries (race_id, horse_number, race_date, horse_cd, jockey_cd, trainer_cd, owner_cd)
                VALUES ('202401150501', 1, '2024-01-15', '0000000001', '00001', '00001', '000001')
            """)
        )
        conn.execute(
            text("""
                INSERT INTO training_records (horse_cd, training_date, course_type, source_type)
                VALUES ('0000000001', '2024-01-10', 'HANRO', 'HC')
            """)
        )

    refresh_training_record_race_ids(db_engine)

    with db_engine.connect() as conn:
        row = conn.execute(
            text("""
                SELECT race_id FROM training_records
                WHERE horse_cd = '0000000001' AND training_date = '2024-01-10'
            """)
        ).fetchone()
    assert row is not None and row[0] == "202401150501"
