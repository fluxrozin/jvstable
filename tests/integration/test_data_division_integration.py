"""data_division monotonic merge の結合テスト."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from jvstable.loaders.races.core import upsert_race
from jvstable.loaders.races.entries import upsert_race_entry
from tests.integration.conftest import truncate_core


@pytest.mark.integration
def test_race_data_division_not_downgraded_on_upsert(db_engine) -> None:
    """確定区分 7 のレースに 2 が再送されても data_division は 7 を維持する."""
    race_id = "202506150611"
    race_date = "2025-06-15"

    with db_engine.begin() as conn:
        truncate_core(conn)
        upsert_race(
            conn,
            race_id=race_id,
            race_date=race_date,
            course_cd="06",
            round_number="03",
            day_number="08",
            race_number=11,
            data_division="7",
            status="COMPLETED",
            post_finisher_count=16,
            post_last_3f_time="345",
        )
        upsert_race(
            conn,
            race_id=race_id,
            race_date=race_date,
            course_cd="06",
            round_number="03",
            day_number="08",
            race_number=11,
            data_division="2",
            status="SCHEDULED",
            post_finisher_count=None,
            post_last_3f_time=None,
        )
        row = conn.execute(
            text(
                "SELECT data_division, post_finisher_count, post_last_3f_time "
                "FROM races WHERE race_id = :race_id"
            ),
            {"race_id": race_id},
        ).one()

    assert row[0] == "7"
    assert row[1] == 16
    assert row[2] == "345"


@pytest.mark.integration
def test_race_entry_data_division_and_post_not_downgraded(db_engine) -> None:
    """race_entries も区分 7 と post_* が 2 再送で上書きされない."""
    race_id = "202506150611"
    race_date = "2025-06-15"
    se_final = {
        "horse_cd": "2021100001",
        "horse_number": 1,
        "data_division": "7",
        "horse_name": "テスト馬",
        "post_final_position": 1,
        "post_time": "1085",
    }
    se_resend = {
        "horse_cd": "2021100001",
        "horse_number": 1,
        "data_division": "2",
        "horse_name": "テスト馬",
        "post_final_position": None,
        "post_time": None,
    }

    with db_engine.begin() as conn:
        truncate_core(conn)
        upsert_race(
            conn,
            race_id=race_id,
            race_date=race_date,
            course_cd="06",
            round_number="03",
            day_number="08",
            race_number=11,
            data_division="7",
            status="COMPLETED",
        )
        upsert_race_entry(conn, race_id, race_date, "06", se_final)
        upsert_race_entry(conn, race_id, race_date, "06", se_resend)
        row = conn.execute(
            text(
                "SELECT data_division, post_final_position, post_time "
                "FROM race_entries WHERE race_id = :race_id AND horse_number = 1"
            ),
            {"race_id": race_id},
        ).one()

    assert row[0] == "7"
    assert row[1] == 1
    assert row[2] == "1085"


@pytest.mark.integration
def test_data_division_upgrade_still_works(db_engine) -> None:
    """2 から 7 への昇格は引き続き可能である."""
    race_id = "202506150612"
    race_date = "2025-06-15"

    with db_engine.begin() as conn:
        truncate_core(conn)
        upsert_race(
            conn,
            race_id=race_id,
            race_date=race_date,
            course_cd="06",
            round_number="03",
            day_number="08",
            race_number=12,
            data_division="2",
            status="SCHEDULED",
        )
        upsert_race(
            conn,
            race_id=race_id,
            race_date=race_date,
            course_cd="06",
            round_number="03",
            day_number="08",
            race_number=12,
            data_division="7",
            status="COMPLETED",
            post_finisher_count=14,
        )
        div = conn.execute(
            text("SELECT data_division FROM races WHERE race_id = :race_id"),
            {"race_id": race_id},
        ).scalar()

    assert div == "7"
