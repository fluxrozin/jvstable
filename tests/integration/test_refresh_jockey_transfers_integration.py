"""jockey_transfers 再構築の結合テスト."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from jvstable.infra.database import init_database_schema, refresh_jockey_transfers


@pytest.mark.integration
def test_refresh_jockey_transfers_populates_table(db_engine) -> None:
    """
    race_entries に同一騎手で日付ごとに異なる trainer_cd を投入したあと
    refresh_jockey_transfers を実行すると、jockey_transfers に所属期間が投入されること。
    """
    init_database_schema(db_engine)

    with db_engine.begin() as conn:
        conn.execute(
            text("""
                INSERT INTO jockeys (jockey_cd, jockey_name)
                VALUES ('00001', 'テスト騎手')
            """)
        )
        conn.execute(
            text("""
                INSERT INTO trainers (trainer_cd, trainer_name, belonging_cd)
                VALUES ('00001', '調教師A', '1'), ('00002', '調教師B', '2')
            """)
        )
        conn.execute(
            text("""
                INSERT INTO horses (horse_cd, horse_name)
                VALUES ('0000000001', 'テスト馬')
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
                INSERT INTO races (race_id, date, course_cd, round_number, day_number, race_number)
                VALUES ('202401010101', '2024-01-01', '05', '01', '01', 1),
                       ('202401150101', '2024-01-15', '05', '01', '01', 1)
            """)
        )
        conn.execute(
            text("""
                INSERT INTO race_entries (race_id, horse_number, race_date, horse_cd, jockey_cd, trainer_cd, owner_cd)
                VALUES ('202401010101', 1, '2024-01-01', '0000000001', '00001', '00001', '000001'),
                       ('202401150101', 1, '2024-01-15', '0000000001', '00001', '00002', '000001')
            """)
        )

    refresh_jockey_transfers(db_engine)

    with db_engine.connect() as conn:
        count = conn.execute(text("SELECT COUNT(*) FROM jockey_transfers")).scalar()
    assert count is not None and count == 2, "騎手1人・2期間で2行が投入されること"

    with db_engine.connect() as conn:
        rows = conn.execute(
            text("""
                SELECT jockey_cd, trainer_cd, start_date, end_date
                FROM jockey_transfers
                ORDER BY start_date
            """)
        ).fetchall()
    assert len(rows) == 2
    assert rows[0][0] == "00001" and rows[0][1] == "00001"
    assert str(rows[0][2]) == "2024-01-01" and str(rows[0][3]) == "2024-01-14"
    assert rows[1][0] == "00001" and rows[1][1] == "00002"
    assert str(rows[1][2]) == "2024-01-15" and rows[1][3] is None
