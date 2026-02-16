"""UPSERT 重複なしの結合テスト（F02/F03: レース・出走馬の保存）."""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import text

from jvstable.data_loader import DataLoader
from jvstable.infra.database import init_database_schema
from tests.helpers import build_ra_fixture, build_se_fixture, make_mock_api


@pytest.mark.integration
def test_upsert_same_race_does_not_duplicate(db_engine) -> None:
    """
    同一レースを再実行しても重複なく UPSERT されること (F02).

    acceptance-checklist 2.3: 同一レースを再実行する → 重複なく UPSERT され、
    データが二重にならないこと。
    """
    init_database_schema(db_engine)

    with db_engine.connect() as conn:
        conn.execute(
            text(
                "TRUNCATE race_entries, races, horses, jockeys, trainers, owners, breeders RESTART IDENTITY CASCADE"
            )
        )
        conn.commit()

    ra = build_ra_fixture()
    se1 = build_se_fixture(horse_number=1, horse_cd="1111111111")
    se2 = build_se_fixture(horse_number=2, horse_cd="2222222222")

    # 1回目のロード
    mock_api_1 = make_mock_api(ra, [se1, se2])
    loader_1 = DataLoader(db_engine=db_engine, jra_api=mock_api_1)
    loader_1.load_race_data(
        start_date=date(2025, 1, 29),
        end_date=date(2025, 1, 29),
        courses=None,
    )

    with db_engine.connect() as conn:
        race_count_1 = conn.execute(
            text("SELECT COUNT(*) FROM races WHERE race_id = '202501290511'")
        ).scalar()
        entry_count_1 = conn.execute(
            text("SELECT COUNT(*) FROM race_entries WHERE race_id = '202501290511'")
        ).scalar()

    assert race_count_1 == 1, "1回目: races に 1 件"
    assert entry_count_1 == 2, "1回目: race_entries に 2 件"

    # 2回目のロード（同一データ）
    mock_api_2 = make_mock_api(ra, [se1, se2])
    loader_2 = DataLoader(db_engine=db_engine, jra_api=mock_api_2)
    loader_2.load_race_data(
        start_date=date(2025, 1, 29),
        end_date=date(2025, 1, 29),
        courses=None,
    )

    with db_engine.connect() as conn:
        race_count_2 = conn.execute(
            text("SELECT COUNT(*) FROM races WHERE race_id = '202501290511'")
        ).scalar()
        entry_count_2 = conn.execute(
            text("SELECT COUNT(*) FROM race_entries WHERE race_id = '202501290511'")
        ).scalar()

    assert race_count_2 == 1, "2回目: races は依然 1 件（重複なし）"
    assert entry_count_2 == 2, "2回目: race_entries は依然 2 件（重複なし）"


@pytest.mark.integration
def test_race_id_format_is_12_chars(db_engine) -> None:
    """
    race_id が YYYYKKJJRRNN（12文字）形式であること (F02).

    acceptance-checklist 2.2: 正しい形式で保存されていること。
    """
    init_database_schema(db_engine)

    with db_engine.connect() as conn:
        conn.execute(
            text(
                "TRUNCATE race_entries, races, horses, jockeys, trainers, owners, breeders RESTART IDENTITY CASCADE"
            )
        )
        conn.commit()

    ra = build_ra_fixture()
    se = build_se_fixture(horse_number=1)
    mock_api = make_mock_api(ra, [se])

    loader = DataLoader(db_engine=db_engine, jra_api=mock_api)
    loader.load_race_data(
        start_date=date(2025, 1, 29),
        end_date=date(2025, 1, 29),
        courses=None,
    )

    with db_engine.connect() as conn:
        race_id = conn.execute(text("SELECT race_id FROM races LIMIT 1")).scalar()

    assert race_id is not None
    assert len(race_id) == 12, f"race_id は 12 文字であること: {race_id}"
    assert race_id == "202501290511", f"race_id の形式が YYYYMMDDJJRR: {race_id}"


@pytest.mark.integration
def test_horse_number_unique_within_race(db_engine) -> None:
    """
    同一レース内で horse_number が一意であること (F03).

    acceptance-checklist 3.2: 重複なく保存されていること。
    """
    init_database_schema(db_engine)

    with db_engine.connect() as conn:
        conn.execute(
            text(
                "TRUNCATE race_entries, races, horses, jockeys, trainers, owners, breeders RESTART IDENTITY CASCADE"
            )
        )
        conn.commit()

    ra = build_ra_fixture()
    se1 = build_se_fixture(horse_number=1, horse_cd="1111111111")
    se2 = build_se_fixture(horse_number=2, horse_cd="2222222222")
    se3 = build_se_fixture(horse_number=3, horse_cd="3333333333")
    mock_api = make_mock_api(ra, [se1, se2, se3])

    loader = DataLoader(db_engine=db_engine, jra_api=mock_api)
    loader.load_race_data(
        start_date=date(2025, 1, 29),
        end_date=date(2025, 1, 29),
        courses=None,
    )

    with db_engine.connect() as conn:
        horse_numbers = conn.execute(
            text("""
                SELECT horse_number FROM race_entries
                WHERE race_id = '202501290511'
                ORDER BY horse_number
            """)
        ).fetchall()

    numbers = [r[0] for r in horse_numbers]
    assert numbers == [1, 2, 3], "horse_number が 1, 2, 3 で一意に保存されていること"
    assert len(numbers) == len(set(numbers)), "horse_number に重複がないこと"
