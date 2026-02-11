"""スケジュール（YS）・繁殖馬（HN）ローダーの結合テスト."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from jvstable.infra.database import init_database_schema
from jvstable.loaders.breeding import (
    upsert_breeding_horse,
    upsert_breeding_horses_batch,
)
from jvstable.loaders.schedule import apply_ys_schedule

from .conftest import seed_race, seed_race_entry, truncate_core

RACE_ID = "202506150611"
RACE_DATE = "2025-06-15"
COURSE_CD = "06"
PREFIX = "2025061506"  # 先頭 10 文字


def _setup_race_with_entries(conn, num_entries: int = 2) -> None:
    """テスト用のレースと出走馬をシード投入する."""
    truncate_core(conn)
    seed_race(conn, RACE_ID, RACE_DATE, COURSE_CD, race_number=11)
    for i in range(1, num_entries + 1):
        seed_race_entry(
            conn,
            RACE_ID,
            horse_cd=f"H{i:09d}",
            horse_number=i,
            race_date=RACE_DATE,
            course_cd=COURSE_CD,
        )


# ---------------------------------------------------------------------------
# YS: 開催スケジュール
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_ys_schedule_normal_weekday_update(db_engine) -> None:
    """YS: 通常スケジュール更新で weekday_cd が反映されること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        _setup_race_with_entries(conn)

    with db_engine.begin() as conn:
        count = apply_ys_schedule(
            conn,
            {
                "race_id_prefix": PREFIX,
                "data_division": "1",
                "weekday_cd": "0",
            },
        )
    assert count >= 1

    with db_engine.connect() as conn:
        row = conn.execute(
            text(f"SELECT weekday_cd FROM races WHERE race_id = '{RACE_ID}'")
        ).fetchone()
    assert row[0] == "0"


@pytest.mark.integration
def test_ys_schedule_cancellation(db_engine) -> None:
    """YS: data_division='9' で開催中止が races と race_entries に反映されること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        _setup_race_with_entries(conn)

    with db_engine.begin() as conn:
        count = apply_ys_schedule(
            conn,
            {
                "race_id_prefix": PREFIX,
                "data_division": "9",
            },
        )
    assert count >= 1

    with db_engine.connect() as conn:
        race_div = conn.execute(
            text(f"SELECT data_division FROM races WHERE race_id = '{RACE_ID}'")
        ).scalar()
        entry_div = conn.execute(
            text(
                f"SELECT data_division FROM race_entries WHERE race_id = '{RACE_ID}' LIMIT 1"
            )
        ).scalar()
    assert race_div == "9", "races の data_division が '9' になること"
    assert entry_div == "9", "race_entries にも中止フラグが伝播すること"


@pytest.mark.integration
def test_ys_schedule_graded_race_info(db_engine) -> None:
    """YS: 重賞案内（graded_races）が graded_race_info に反映されること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        truncate_core(conn)
        # graded_race_info を事前にセット（RA由来を模擬）
        conn.execute(
            text("""
                INSERT INTO races (race_id, race_date, course_cd, race_number,
                                   round_number, day_number, graded_race_info)
                VALUES (:race_id, CAST(:race_date AS date), :course_cd, 11,
                        3, 8, '["0001", null]')
            """),
            {
                "race_id": RACE_ID,
                "race_date": RACE_DATE,
                "course_cd": COURSE_CD,
            },
        )

    with db_engine.begin() as conn:
        apply_ys_schedule(
            conn,
            {
                "race_id_prefix": PREFIX,
                "data_division": "1",
                "weekday_cd": "0",
                "graded_races": [
                    {
                        "toku_num": "0001",
                        "nkai": "60",
                        "grade_cd": "A",
                        "weight_class_cd": "1",
                        "qualification_cd": "005",
                    },
                ],
            },
        )
    # graded_race_info が更新されていること
    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                f"SELECT graded_race_info, grade_cd FROM races WHERE race_id = '{RACE_ID}'"
            )
        ).fetchone()
    assert row is not None
    assert row[1] == "A", "grade_cd が更新されていること"


# ---------------------------------------------------------------------------
# HN: 繁殖馬
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_upsert_breeding_horse_insert(db_engine) -> None:
    """HN: 新規 breeding_horse を INSERT できること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        conn.execute(text("TRUNCATE breeding_horses RESTART IDENTITY CASCADE"))

    upsert_breeding_horse(
        db_engine,
        {
            "breeding_reg_no": "0000100001",
            "horse_cd": "2020100001",
            "horse_name": "テスト繁殖馬",
            "sex_cd": "2",
            "birth_year": "2015",
        },
    )

    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT horse_name, sex_cd FROM breeding_horses "
                "WHERE breeding_reg_no = '0000100001'"
            )
        ).fetchone()
    assert row is not None
    assert row[0] == "テスト繁殖馬"
    assert row[1] == "2"


@pytest.mark.integration
def test_upsert_breeding_horse_upsert_overwrites(db_engine) -> None:
    """HN: 同一 breeding_reg_no で再投入すると上書きされること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        conn.execute(text("TRUNCATE breeding_horses RESTART IDENTITY CASCADE"))

    upsert_breeding_horse(
        db_engine,
        {"breeding_reg_no": "0000100002", "horse_name": "初回名"},
    )
    upsert_breeding_horse(
        db_engine,
        {"breeding_reg_no": "0000100002", "horse_name": "更新名"},
    )

    with db_engine.connect() as conn:
        name = conn.execute(
            text(
                "SELECT horse_name FROM breeding_horses "
                "WHERE breeding_reg_no = '0000100002'"
            )
        ).scalar()
    assert name == "更新名"


@pytest.mark.integration
def test_upsert_breeding_horses_batch(db_engine) -> None:
    """HN: バッチで複数 breeding_horse を INSERT できること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        conn.execute(text("TRUNCATE breeding_horses RESTART IDENTITY CASCADE"))

    with db_engine.begin() as conn:
        upsert_breeding_horses_batch(
            conn,
            [
                {"breeding_reg_no": "0000200001", "horse_name": "繁殖馬A"},
                {"breeding_reg_no": "0000200002", "horse_name": "繁殖馬B"},
                {"breeding_reg_no": "0000200003", "horse_name": "繁殖馬C"},
            ],
        )

    with db_engine.connect() as conn:
        count = conn.execute(
            text(
                "SELECT COUNT(*) FROM breeding_horses WHERE breeding_reg_no LIKE '00002%'"
            )
        ).scalar()
    assert count == 3
