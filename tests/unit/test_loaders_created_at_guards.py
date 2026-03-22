"""各ローダーの UPSERT で created_at を更新しないことを検証する."""

from __future__ import annotations

from unittest.mock import MagicMock

from jvstable.loaders.breeding import upsert_breeding_horses_batch
from jvstable.loaders.courses import upsert_course_records_batch, upsert_courses_batch
from jvstable.loaders.masters.breeders import upsert_breeders_batch
from jvstable.loaders.masters.horses import upsert_horses_batch
from jvstable.loaders.masters.jockeys import upsert_jockeys_batch
from jvstable.loaders.masters.owners import upsert_owners_batch
from jvstable.loaders.masters.trainers import upsert_trainers_batch
from jvstable.loaders.mining import (
    upsert_dm_mining_predictions_batch,
    upsert_tm_mining_predictions_batch,
)
from jvstable.loaders.training import upsert_training_records_batch


def _assert_no_created_at_update(stmt: object) -> None:
    sql_text = str(stmt).lower()
    assert "do update set" in sql_text
    assert "created_at =" not in sql_text


def test_masters_upsert_do_not_update_created_at() -> None:
    conn = MagicMock()

    upsert_breeders_batch(conn, [{"breeder_cd": "B1", "breeder_name": "Breeder"}])
    _assert_no_created_at_update(conn.execute.call_args[0][0])

    upsert_owners_batch(conn, [{"owner_cd": "O1", "owner_name": "Owner"}])
    _assert_no_created_at_update(conn.execute.call_args[0][0])

    upsert_jockeys_batch(conn, [{"jockey_cd": "00001", "jockey_name": "Jockey"}])
    _assert_no_created_at_update(conn.execute.call_args[0][0])

    upsert_trainers_batch(conn, [{"trainer_cd": "T0001", "trainer_name": "Trainer"}])
    _assert_no_created_at_update(conn.execute.call_args[0][0])

    upsert_horses_batch(conn, [{"horse_cd": "H000000001", "horse_name": "Horse"}])
    _assert_no_created_at_update(conn.execute.call_args[0][0])


def test_breeding_upsert_do_not_update_created_at() -> None:
    conn = MagicMock()
    upsert_breeding_horses_batch(conn, [{"breeding_reg_no": "12345678"}])
    _assert_no_created_at_update(conn.execute.call_args[0][0])


def test_courses_upsert_do_not_update_created_at() -> None:
    conn = MagicMock()
    upsert_courses_batch(
        conn,
        [{"course_cd": "01", "track_cd": "22", "distance": 1200}],
    )
    _assert_no_created_at_update(conn.execute.call_args[0][0])

    upsert_course_records_batch(
        conn,
        [
            {
                "course_cd": "01",
                "track_cd": "22",
                "distance": 1200,
                "record_category": "1",
                "record_time": "1123",
            }
        ],
    )
    _assert_no_created_at_update(conn.execute.call_args[0][0])


def test_training_upsert_do_not_update_created_at() -> None:
    conn = MagicMock()
    conn.execute.return_value.fetchall.return_value = [("H001",)]
    upsert_training_records_batch(
        conn,
        [
            {
                "horse_cd": "H001",
                "training_date": "2025-06-15",
                "training_time": "0630",
                "course_type": "HC",
                "training_course_cd": "01",
            }
        ],
    )
    _assert_no_created_at_update(conn.execute.call_args_list[-1][0][0])


def test_mining_upsert_do_not_update_created_at() -> None:
    conn = MagicMock()
    conn.execute.return_value.fetchall.return_value = [("R1",)]

    upsert_dm_mining_predictions_batch(
        conn,
        [{"race_id": "R1", "horse_number": 1, "prediction_phase": "1"}],
    )
    _assert_no_created_at_update(conn.execute.call_args_list[-1][0][0])

    upsert_tm_mining_predictions_batch(
        conn,
        [{"race_id": "R1", "horse_number": 1, "prediction_phase": "1"}],
    )
    _assert_no_created_at_update(conn.execute.call_args_list[-1][0][0])
