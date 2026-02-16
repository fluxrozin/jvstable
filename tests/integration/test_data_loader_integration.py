"""DataLoader 結合テスト（JRAVanAPI モック・RA+SE fixture）."""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import text

from jvstable.data_loader import DataLoader
from jvstable.infra.database import init_database_schema
from tests.helpers import build_ra_fixture, build_se_fixture, make_mock_api


@pytest.mark.integration
def test_load_race_data_ra_se_saves_races_and_race_entries(db_engine) -> None:
    """
    モックで RA+SE を返したとき、races に 1 件・race_entries に 2 件保存されること.

    DB は conftest の db_engine（init-db 済みを想定）を使用する。
    テスト開始前に init_database_schema でクリーンな状態にする。
    """
    init_database_schema(db_engine)
    # 結合テスト用にクリーンな状態にする（FK のため race_entries → races → マスタの順）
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
    mock_api = make_mock_api(ra, [se1, se2])

    loader = DataLoader(db_engine=db_engine, jra_api=mock_api)
    loader.load_race_data(
        start_date=date(2025, 1, 29),
        end_date=date(2025, 1, 29),
        courses=None,
    )

    with db_engine.connect() as conn:
        race_count = conn.execute(
            text("SELECT COUNT(*) FROM races WHERE race_id = '202501290511'")
        ).scalar()
        entry_count = conn.execute(
            text("SELECT COUNT(*) FROM race_entries WHERE race_id = '202501290511'")
        ).scalar()
    assert race_count == 1, "races に 1 件保存されていること"
    assert entry_count == 2, "race_entries に 2 件保存されていること"
