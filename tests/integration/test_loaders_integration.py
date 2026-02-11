"""loaders 系の結合テスト（オッズ/コース/調教/マイニング）."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from jvstable.infra.database import init_database_schema
from jvstable.loaders.courses import upsert_courses_batch
from jvstable.loaders.mining import (
    upsert_dm_mining_predictions_batch,
    upsert_tm_mining_predictions_batch,
)
from jvstable.loaders.odds import (
    upsert_odds_batch,
    upsert_payout_batch,
)
from jvstable.loaders.training import upsert_training_records_batch


@pytest.mark.integration
def test_upsert_courses_batch_inserts_and_updates(db_engine) -> None:
    """
    upsert_courses_batch: courses に複数行を UPSERT できること.
    """
    init_database_schema(db_engine)

    with db_engine.begin() as conn:
        conn.execute(text("TRUNCATE courses RESTART IDENTITY CASCADE"))

        # 1回目: 新規挿入
        rows = [
            {
                "course_cd": "05",
                "track_cd": "22",
                "distance": 2000,
                "modification_date": "2025-01-01",
                "course_description": "中山芝2000m",
            },
            {
                "course_cd": "06",
                "track_cd": "23",
                "distance": 1600,
                "modification_date": "2025-01-01",
                "course_description": "阪神芝1600m",
            },
        ]
        upsert_courses_batch(conn, rows)

    with db_engine.connect() as conn:
        count = conn.execute(text("SELECT COUNT(*) FROM courses")).scalar()
        assert count == 2, "courses に 2 件挿入されていること"

    with db_engine.begin() as conn:
        # 2回目: 更新（同一キーで description を変更）
        rows = [
            {
                "course_cd": "05",
                "track_cd": "22",
                "distance": 2000,
                "modification_date": "2025-01-15",
                "course_description": "中山芝2000m（更新）",
            },
        ]
        upsert_courses_batch(conn, rows)

    with db_engine.connect() as conn:
        count = conn.execute(text("SELECT COUNT(*) FROM courses")).scalar()
        assert count == 2, "UPSERT で件数は増えない"

        desc = conn.execute(
            text(
                "SELECT course_description FROM courses WHERE course_cd = '05' AND track_cd = '22' AND distance = 2000"
            )
        ).scalar()
        assert desc == "中山芝2000m（更新）", "説明が更新されていること"


@pytest.mark.integration
def test_upsert_odds_batch_requires_existing_race(db_engine) -> None:
    """
    upsert_odds_batch: races に存在しない race_id はスキップされること.
    """
    init_database_schema(db_engine)

    with db_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE odds, race_entries, races, horses, jockeys, trainers, owners, breeders RESTART IDENTITY CASCADE"
            )
        )
        # 存在するレースを1件挿入
        conn.execute(
            text("""
                INSERT INTO races (race_id, race_date, course_cd, round_number, day_number, race_number)
                VALUES ('202501010501', '2025-01-01', '05', 1, 1, 1)
            """)
        )

    # race_exists_cb をシンプルに実装
    def race_exists_cb(conn, race_id: str) -> bool:
        result = conn.execute(
            text("SELECT 1 FROM races WHERE race_id = :id"), {"id": race_id}
        ).fetchone()
        return result is not None

    with db_engine.begin() as conn:
        rows = [
            {
                "race_id": "202501010501",  # 存在する
                "race_date": "2025-01-01",
                "odds_type": "win",
                "horse_numbers": [1],
                "odds_value": 2.5,
            },
            {
                "race_id": "999999999999",  # 存在しない
                "race_date": "2099-01-01",
                "odds_type": "win",
                "horse_numbers": [2],
                "odds_value": 3.0,
            },
        ]
        upsert_odds_batch(db_engine, rows, race_exists_cb, conn)

    with db_engine.connect() as conn:
        count = conn.execute(text("SELECT COUNT(*) FROM odds")).scalar()
        assert count == 1, "存在する race_id の 1 件のみ挿入されること"


@pytest.mark.integration
def test_upsert_payout_batch_inserts_payouts(db_engine) -> None:
    """
    upsert_payout_batch: payouts に払戻データを UPSERT できること.
    """
    init_database_schema(db_engine)

    with db_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE payouts, odds, race_entries, races, horses, jockeys, trainers, owners, breeders RESTART IDENTITY CASCADE"
            )
        )
        conn.execute(
            text("""
                INSERT INTO races (race_id, race_date, course_cd, round_number, day_number, race_number)
                VALUES ('202501010501', '2025-01-01', '05', 1, 1, 1)
            """)
        )

    def race_exists_cb(conn, race_id: str) -> bool:
        result = conn.execute(
            text("SELECT 1 FROM races WHERE race_id = :id"), {"id": race_id}
        ).fetchone()
        return result is not None

    with db_engine.begin() as conn:
        rows = [
            {
                "race_id": "202501010501",
                "race_date": "2025-01-01",
                "payout_type": "win",
                "horse_numbers": [1],
                "payout_amount": 250,
                "popularity": 1,
            },
            {
                "race_id": "202501010501",
                "race_date": "2025-01-01",
                "payout_type": "exacta",
                "horse_numbers": [1, 2],
                "payout_amount": 1500,
                "popularity": 3,
            },
        ]
        upsert_payout_batch(db_engine, rows, race_exists_cb, conn)

    with db_engine.connect() as conn:
        count = conn.execute(text("SELECT COUNT(*) FROM payouts")).scalar()
        assert count == 2, "payouts に 2 件挿入されていること"


@pytest.mark.integration
def test_upsert_training_records_batch_creates_stub_horses(db_engine) -> None:
    """
    upsert_training_records_batch: 存在しない horse_cd はスタブで作成されること.
    """
    init_database_schema(db_engine)

    with db_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE training_records, race_entries, races, horses, jockeys, trainers, owners, breeders RESTART IDENTITY CASCADE"
            )
        )

    with db_engine.begin() as conn:
        rows = [
            {
                "horse_cd": "NEWHORSE01",  # horse_cd は 10 文字以内
                "training_date": "2025-01-15",
                "training_time": "0630",
                "course_type": "W",
                "training_course_cd": "1",  # training_course_cd は 1 文字
            },
        ]
        upsert_training_records_batch(conn, rows)

    with db_engine.connect() as conn:
        # training_records に挿入されていること
        count = conn.execute(text("SELECT COUNT(*) FROM training_records")).scalar()
        assert count == 1, "training_records に 1 件挿入されていること"

        # horses にスタブが作成されていること
        horse = conn.execute(
            text("SELECT horse_cd, is_stub FROM horses WHERE horse_cd = 'NEWHORSE01'")
        ).fetchone()
        assert horse is not None, "horses にスタブが作成されていること"
        assert horse[1] is True, "is_stub=TRUE であること"


@pytest.mark.integration
def test_upsert_dm_mining_predictions_requires_existing_race(db_engine) -> None:
    """
    upsert_dm_mining_predictions_batch: races に存在しない race_id はスキップされること.
    """
    init_database_schema(db_engine)

    with db_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE dm_mining_predictions, race_entries, races, horses, jockeys, trainers, owners, breeders RESTART IDENTITY CASCADE"
            )
        )
        conn.execute(
            text("""
                INSERT INTO races (race_id, race_date, course_cd, round_number, day_number, race_number)
                VALUES ('202501010501', '2025-01-01', '05', 1, 1, 1)
            """)
        )

    with db_engine.begin() as conn:
        rows = [
            {
                "race_id": "202501010501",  # 存在する
                "horse_number": 1,
                "prediction_phase": "1",
                "dm_time": "1085",
                "made_date": "2025-01-01",
                "made_hm": "0930",
            },
            {
                "race_id": "999999999999",  # 存在しない
                "horse_number": 2,
                "prediction_phase": "1",
                "dm_time": "1100",
                "made_date": "2025-01-01",
                "made_hm": "0930",
            },
        ]
        upsert_dm_mining_predictions_batch(conn, rows)

    with db_engine.connect() as conn:
        count = conn.execute(
            text("SELECT COUNT(*) FROM dm_mining_predictions")
        ).scalar()
        assert count == 1, "存在する race_id の 1 件のみ挿入されること"


@pytest.mark.integration
def test_upsert_tm_mining_predictions_batch_inserts(db_engine) -> None:
    """
    upsert_tm_mining_predictions_batch: tm_mining_predictions に UPSERT できること.
    """
    init_database_schema(db_engine)

    with db_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE tm_mining_predictions, race_entries, races, horses, jockeys, trainers, owners, breeders RESTART IDENTITY CASCADE"
            )
        )
        conn.execute(
            text("""
                INSERT INTO races (race_id, race_date, course_cd, round_number, day_number, race_number)
                VALUES ('202501010501', '2025-01-01', '05', 1, 1, 1)
            """)
        )

    with db_engine.begin() as conn:
        rows = [
            {
                "race_id": "202501010501",
                "horse_number": 1,
                "prediction_phase": "2",
                "tm_score": 85,
                "made_date": "2025-01-01",
                "made_hm": "0930",
            },
            {
                "race_id": "202501010501",
                "horse_number": 2,
                "prediction_phase": "2",
                "tm_score": 78,
                "made_date": "2025-01-01",
                "made_hm": "0930",
            },
        ]
        upsert_tm_mining_predictions_batch(conn, rows)

    with db_engine.connect() as conn:
        count = conn.execute(
            text("SELECT COUNT(*) FROM tm_mining_predictions")
        ).scalar()
        assert count == 2, "tm_mining_predictions に 2 件挿入されていること"
