"""データ品質検証の結合テスト（V07/V08: 事後情報・NOT NULL 制約）."""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import text

from jvstable.data_loader import DataLoader
from jvstable.infra.database import init_database_schema
from tests.helpers import build_ra_fixture, build_se_fixture, make_mock_api


@pytest.mark.integration
def test_post_fields_are_null_before_race(db_engine) -> None:
    """
    レース確定前の事後情報フィールド（post_*）が NULL であること (V07).

    acceptance-checklist 4.2.1 / 04-quality-testing V07:
    事後情報フィールドがレース確定前は NULL である。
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
        # race_entries の事後情報フィールドを確認
        result = conn.execute(
            text("""
                SELECT
                    post_final_position,
                    post_time,
                    post_time_diff_sec,
                    post_margin_length,
                    post_prize_money
                FROM race_entries
                WHERE race_id = '202501290511' AND horse_number = 1
            """)
        ).fetchone()

    assert result is not None
    # レース確定前なので事後情報フィールドは NULL
    assert result[0] is None, "post_final_position はレース前は NULL"
    assert result[1] is None, "post_time はレース前は NULL"
    assert result[2] is None, "post_time_diff_sec はレース前は NULL"
    assert result[3] is None, "post_margin_length はレース前は NULL"
    assert result[4] is None, "post_prize_money はレース前は NULL"


@pytest.mark.integration
def test_required_fields_not_null(db_engine) -> None:
    """
    必須フィールド（race_id, horse_cd, horse_number）に NULL が入らないこと (V08).

    acceptance-checklist 4.2.2 / 04-quality-testing V08:
    必須フィールドに NOT NULL 制約があり、NULL が入らない。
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
        # race_entries の必須フィールドを確認
        result = conn.execute(
            text("""
                SELECT race_id, horse_cd, horse_number, race_date
                FROM race_entries
                WHERE race_id = '202501290511'
            """)
        ).fetchone()

    assert result is not None
    race_id, horse_cd, horse_number, race_date = result
    assert race_id is not None, "race_id は NULL でない"
    assert horse_cd is not None, "horse_cd は NULL でない"
    assert horse_number is not None, "horse_number は NULL でない"
    assert race_date is not None, "race_date は NULL でない"


@pytest.mark.integration
def test_races_required_fields_not_null(db_engine) -> None:
    """
    races テーブルの必須フィールドに NULL が入らないこと (V08).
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
        result = conn.execute(
            text("""
                SELECT race_id, race_date, course_cd, race_number
                FROM races
                WHERE race_id = '202501290511'
            """)
        ).fetchone()

    assert result is not None
    race_id, race_date, course_cd, race_number = result
    assert race_id is not None, "race_id は NULL でない"
    assert race_date is not None, "date は NULL でない"
    assert course_cd is not None, "course_cd は NULL でない"
    assert race_number is not None, "race_number は NULL でない"
