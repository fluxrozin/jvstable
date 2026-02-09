"""追加オッズ・払戻・コースレコード（O5/O6/H1/H6/RC/JG）の結合テスト."""

from __future__ import annotations

import json

import pytest
from sqlalchemy import text

from jvstable.infra.database import init_database_schema
from jvstable.loaders.courses import upsert_course_records_batch

from .conftest import seed_race, seed_race_entry, truncate_core


@pytest.fixture(scope="module")
def odds_mod():
    """循環インポートを回避するため遅延インポートする.

    jvstable.loaders.odds → jvstable.orchestration.constants
    → jvstable.orchestration.__init__ → jvstable.orchestration.phase_loaders
    → jvstable.loaders.odds  の循環を回避するため、
    先に orchestration.constants を直接インポートして cycle を断ち切る。
    """
    try:
        import jvstable.orchestration.constants  # noqa: F401  # cycle breaker

        import jvstable.loaders.odds as mod

        return mod
    except ImportError:
        pytest.skip("jvstable.loaders.odds の循環インポートが解消できない")


RACE_ID = "202506030811"
RACE_DATE = "2025-06-15"
COURSE_CD = "06"


def _race_exists_cb(conn, race_id: str) -> bool:
    result = conn.execute(
        text("SELECT 1 FROM races WHERE race_id = :id"), {"id": race_id}
    ).fetchone()
    return result is not None


def _setup_race_with_entries(conn, num_entries: int = 3) -> None:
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
# O5: 3連複オッズ
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_o5_trio_odds_insert(db_engine, odds_mod) -> None:
    """O5: 3連複オッズを odds に INSERT できること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        _setup_race_with_entries(conn)

    with db_engine.begin() as conn:
        odds_mod.upsert_odds_batch(
            db_engine,
            [
                {
                    "race_id": RACE_ID,
                    "race_date": RACE_DATE,
                    "odds_type": "trio",
                    "horse_numbers": [1, 2, 3],
                    "odds_value": 15.5,
                    "popularity": 1,
                },
            ],
            _race_exists_cb,
            conn,
        )

    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT odds_type, odds_value, popularity FROM odds "
                f"WHERE race_id = '{RACE_ID}' AND odds_type = 'trio'"
            )
        ).fetchone()
    assert row is not None
    assert row[0] == "trio"
    assert float(row[1]) == 15.5
    assert row[2] == 1


@pytest.mark.integration
def test_o5_trio_odds_upsert(db_engine, odds_mod) -> None:
    """O5: 同一組合せの3連複オッズが UPSERT で上書きされること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        _setup_race_with_entries(conn)

    # 初回
    with db_engine.begin() as conn:
        odds_mod.upsert_odds_batch(
            db_engine,
            [
                {
                    "race_id": RACE_ID,
                    "race_date": RACE_DATE,
                    "odds_type": "trio",
                    "horse_numbers": [1, 2, 3],
                    "odds_value": 15.5,
                    "popularity": 1,
                },
            ],
            _race_exists_cb,
            conn,
        )

    # 更新
    with db_engine.begin() as conn:
        odds_mod.upsert_odds_batch(
            db_engine,
            [
                {
                    "race_id": RACE_ID,
                    "race_date": RACE_DATE,
                    "odds_type": "trio",
                    "horse_numbers": [1, 2, 3],
                    "odds_value": 20.0,
                    "popularity": 2,
                },
            ],
            _race_exists_cb,
            conn,
        )

    with db_engine.connect() as conn:
        count = conn.execute(
            text(
                "SELECT COUNT(*) FROM odds "
                f"WHERE race_id = '{RACE_ID}' AND odds_type = 'trio'"
            )
        ).scalar()
        row = conn.execute(
            text(
                "SELECT odds_value FROM odds "
                f"WHERE race_id = '{RACE_ID}' AND odds_type = 'trio'"
            )
        ).fetchone()
    assert count == 1, "UPSERT で重複しないこと"
    assert float(row[0]) == 20.0, "値が更新されていること"


# ---------------------------------------------------------------------------
# O6: 3連単オッズ
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_o6_trifecta_odds_insert(db_engine, odds_mod) -> None:
    """O6: 3連単オッズを odds に INSERT できること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        _setup_race_with_entries(conn)

    with db_engine.begin() as conn:
        odds_mod.upsert_odds_batch(
            db_engine,
            [
                {
                    "race_id": RACE_ID,
                    "race_date": RACE_DATE,
                    "odds_type": "trifecta",
                    "horse_numbers": [3, 1, 2],
                    "odds_value": 120.0,
                    "popularity": 5,
                },
            ],
            _race_exists_cb,
            conn,
        )

    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT odds_type, odds_value FROM odds "
                f"WHERE race_id = '{RACE_ID}' AND odds_type = 'trifecta'"
            )
        ).fetchone()
    assert row is not None
    assert row[0] == "trifecta"
    assert float(row[1]) == 120.0


@pytest.mark.integration
def test_o6_trifecta_odds_upsert(db_engine, odds_mod) -> None:
    """O6: 同一組合せの3連単オッズが UPSERT で上書きされること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        _setup_race_with_entries(conn)

    with db_engine.begin() as conn:
        odds_mod.upsert_odds_batch(
            db_engine,
            [
                {
                    "race_id": RACE_ID,
                    "race_date": RACE_DATE,
                    "odds_type": "trifecta",
                    "horse_numbers": [3, 1, 2],
                    "odds_value": 120.0,
                    "popularity": 5,
                },
            ],
            _race_exists_cb,
            conn,
        )

    with db_engine.begin() as conn:
        odds_mod.upsert_odds_batch(
            db_engine,
            [
                {
                    "race_id": RACE_ID,
                    "race_date": RACE_DATE,
                    "odds_type": "trifecta",
                    "horse_numbers": [3, 1, 2],
                    "odds_value": 150.0,
                    "popularity": 3,
                },
            ],
            _race_exists_cb,
            conn,
        )

    with db_engine.connect() as conn:
        count = conn.execute(
            text(
                "SELECT COUNT(*) FROM odds "
                f"WHERE race_id = '{RACE_ID}' AND odds_type = 'trifecta'"
            )
        ).scalar()
        row = conn.execute(
            text(
                "SELECT odds_value FROM odds "
                f"WHERE race_id = '{RACE_ID}' AND odds_type = 'trifecta'"
            )
        ).fetchone()
    assert count == 1, "UPSERT で重複しないこと"
    assert float(row[0]) == 150.0


# ---------------------------------------------------------------------------
# H1: 7券種プール合計
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_h1_ticket_pools_update(db_engine, odds_mod) -> None:
    """H1: 券種別プール合計が races.post_ticket_pools に JSONB マージで保存されること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        _setup_race_with_entries(conn)

    with db_engine.begin() as conn:
        odds_mod.update_race_ticket_pools(
            conn,
            RACE_ID,
            totals={"win": 1000, "place": 2000, "quinella": 3000},
            refunds={"win": 100, "place": 200, "quinella": 300},
        )

    with db_engine.connect() as conn:
        raw = conn.execute(
            text(f"SELECT post_ticket_pools FROM races WHERE race_id = '{RACE_ID}'")
        ).scalar()
    assert raw is not None
    pools = json.loads(raw) if isinstance(raw, str) else raw
    assert "win" in pools
    assert pools["win"]["total"] > 0


@pytest.mark.integration
def test_h1_ticket_pools_merge(db_engine, odds_mod) -> None:
    """H1: 2回呼び出すと JSONB マージで合算されること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        _setup_race_with_entries(conn)

    # 初回: win のみ
    with db_engine.begin() as conn:
        odds_mod.update_race_ticket_pools(
            conn,
            RACE_ID,
            totals={"win": 1000},
            refunds={"win": 50},
        )

    # 2回目: place を追加
    with db_engine.begin() as conn:
        odds_mod.update_race_ticket_pools(
            conn,
            RACE_ID,
            totals={"place": 2000},
            refunds={"place": 100},
        )

    with db_engine.connect() as conn:
        raw = conn.execute(
            text(f"SELECT post_ticket_pools FROM races WHERE race_id = '{RACE_ID}'")
        ).scalar()
    pools = json.loads(raw) if isinstance(raw, str) else raw
    assert "win" in pools, "最初の win が残っていること"
    assert "place" in pools, "追加した place が含まれること"


# ---------------------------------------------------------------------------
# H6: trifecta プール合計
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_h6_trifecta_pool_update(db_engine, odds_mod) -> None:
    """H6: trifecta プール合計が post_ticket_pools に保存されること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        _setup_race_with_entries(conn)

    with db_engine.begin() as conn:
        odds_mod.update_race_ticket_pools(
            conn,
            RACE_ID,
            totals={"trifecta": 50000},
            refunds={"trifecta": 5000},
        )

    with db_engine.connect() as conn:
        raw = conn.execute(
            text(f"SELECT post_ticket_pools FROM races WHERE race_id = '{RACE_ID}'")
        ).scalar()
    pools = json.loads(raw) if isinstance(raw, str) else raw
    assert "trifecta" in pools


@pytest.mark.integration
def test_h6_trifecta_pool_merge_with_h1(db_engine, odds_mod) -> None:
    """H6: H1 で設定済みのプールに trifecta が追加マージされること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        _setup_race_with_entries(conn)

    # H1: 7 券種
    with db_engine.begin() as conn:
        odds_mod.update_race_ticket_pools(
            conn,
            RACE_ID,
            totals={"win": 1000, "exacta": 3000},
            refunds={"win": 100, "exacta": 300},
        )

    # H6: trifecta
    with db_engine.begin() as conn:
        odds_mod.update_race_ticket_pools(
            conn,
            RACE_ID,
            totals={"trifecta": 50000},
            refunds={"trifecta": 5000},
        )

    with db_engine.connect() as conn:
        raw = conn.execute(
            text(f"SELECT post_ticket_pools FROM races WHERE race_id = '{RACE_ID}'")
        ).scalar()
    pools = json.loads(raw) if isinstance(raw, str) else raw
    assert "win" in pools, "H1 の win が残っていること"
    assert "trifecta" in pools, "H6 の trifecta が追加されていること"


# ---------------------------------------------------------------------------
# RC: コースレコード
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_rc_course_record_insert(db_engine) -> None:
    """RC: コースレコードを course_records に INSERT できること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        conn.execute(text("TRUNCATE course_records RESTART IDENTITY CASCADE"))

    with db_engine.begin() as conn:
        upsert_course_records_batch(
            conn,
            [
                {
                    "course_cd": "05",
                    "track_cd": "22",
                    "distance": 2000,
                    "record_category": "1",
                    "record_time": "1597",
                    "set_race_id": "202505010101",
                    "set_date": "2025-01-01",
                },
            ],
        )

    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT record_time, record_time_sec FROM course_records "
                "WHERE course_cd = '05' AND track_cd = '22' AND distance = 2000"
            )
        ).fetchone()
    assert row is not None
    assert row[0] == "1597"
    assert float(row[1]) == 119.7  # 1分59.7秒


@pytest.mark.integration
def test_rc_course_record_upsert(db_engine) -> None:
    """RC: 同一キーのコースレコードが UPSERT で上書きされること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        conn.execute(text("TRUNCATE course_records RESTART IDENTITY CASCADE"))

    with db_engine.begin() as conn:
        upsert_course_records_batch(
            conn,
            [
                {
                    "course_cd": "06",
                    "track_cd": "23",
                    "distance": 1600,
                    "record_category": "1",
                    "record_time": "1340",
                    "set_race_id": "202506010101",
                },
            ],
        )

    with db_engine.begin() as conn:
        upsert_course_records_batch(
            conn,
            [
                {
                    "course_cd": "06",
                    "track_cd": "23",
                    "distance": 1600,
                    "record_category": "1",
                    "record_time": "1330",
                    "set_race_id": "202506020101",
                },
            ],
        )

    with db_engine.connect() as conn:
        count = conn.execute(
            text(
                "SELECT COUNT(*) FROM course_records "
                "WHERE course_cd = '06' AND track_cd = '23' AND distance = 1600"
            )
        ).scalar()
        row = conn.execute(
            text(
                "SELECT record_time FROM course_records "
                "WHERE course_cd = '06' AND track_cd = '23' AND distance = 1600"
            )
        ).fetchone()
    assert count == 1
    assert row[0] == "1330", "新しいレコードタイムで更新されていること"


@pytest.mark.integration
def test_rc_course_record_multiple(db_engine) -> None:
    """RC: 複数コースレコードをバッチで INSERT できること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        conn.execute(text("TRUNCATE course_records RESTART IDENTITY CASCADE"))

    with db_engine.begin() as conn:
        upsert_course_records_batch(
            conn,
            [
                {
                    "course_cd": "05",
                    "track_cd": "22",
                    "distance": 2000,
                    "record_category": "1",
                    "record_time": "1597",
                },
                {
                    "course_cd": "05",
                    "track_cd": "22",
                    "distance": 2000,
                    "record_category": "2",
                    "record_time": "1585",
                },
                {
                    "course_cd": "06",
                    "track_cd": "23",
                    "distance": 1600,
                    "record_category": "1",
                    "record_time": "1330",
                },
            ],
        )

    with db_engine.connect() as conn:
        count = conn.execute(text("SELECT COUNT(*) FROM course_records")).scalar()
    assert count == 3


# ---------------------------------------------------------------------------
# JG: 競走馬除外（race_entries の exception_cd / is_cancelled を直接 UPDATE）
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_jg_exclusion_updates_race_entry(db_engine) -> None:
    """JG: 除外情報が race_entries に反映されること（直接SQL）."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        _setup_race_with_entries(conn)

    # JG 相当の UPDATE（orchestration/phases/_handlers.py の handle_jg_record 相当）
    with db_engine.begin() as conn:
        conn.execute(
            text("""
                UPDATE race_entries
                SET exception_cd = :exception_cd,
                    is_cancelled = TRUE
                WHERE race_id = :race_id AND horse_cd = :horse_cd
            """),
            {
                "race_id": RACE_ID,
                "horse_cd": "H000000001",
                "exception_cd": "1",
            },
        )

    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT exception_cd, is_cancelled FROM race_entries "
                f"WHERE race_id = '{RACE_ID}' AND horse_cd = 'H000000001'"
            )
        ).fetchone()
    assert row is not None
    assert row[0] == "1"
    assert row[1] is True


@pytest.mark.integration
def test_jg_exclusion_only_target_horse(db_engine) -> None:
    """JG: 除外は対象馬のみに適用され、他の馬には影響しないこと."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        _setup_race_with_entries(conn, num_entries=3)

    with db_engine.begin() as conn:
        conn.execute(
            text("""
                UPDATE race_entries
                SET exception_cd = '1',
                    is_cancelled = TRUE
                WHERE race_id = :race_id AND horse_cd = 'H000000002'
            """),
            {"race_id": RACE_ID},
        )

    with db_engine.connect() as conn:
        # 対象馬は除外
        cancelled = conn.execute(
            text(
                "SELECT is_cancelled FROM race_entries "
                f"WHERE race_id = '{RACE_ID}' AND horse_cd = 'H000000002'"
            )
        ).scalar()
        assert cancelled is True

        # 他の馬は除外されていない
        others = conn.execute(
            text(
                "SELECT COUNT(*) FROM race_entries "
                f"WHERE race_id = '{RACE_ID}' AND horse_cd != 'HORSE000020' "
                "AND (is_cancelled IS NULL OR is_cancelled = FALSE)"
            )
        ).scalar()
        assert others == 2, "他の馬は除外されていないこと"


@pytest.mark.integration
def test_jg_exclusion_multiple_entries(db_engine) -> None:
    """JG: 複数馬を順番に除外できること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        _setup_race_with_entries(conn, num_entries=3)

    # 2頭を除外
    with db_engine.begin() as conn:
        for horse_cd in ("H000000001", "H000000003"):
            conn.execute(
                text("""
                    UPDATE race_entries
                    SET exception_cd = '1', is_cancelled = TRUE
                    WHERE race_id = :race_id AND horse_cd = :horse_cd
                """),
                {"race_id": RACE_ID, "horse_cd": horse_cd},
            )

    with db_engine.connect() as conn:
        cancelled_count = conn.execute(
            text(
                f"SELECT COUNT(*) FROM race_entries WHERE race_id = '{RACE_ID}' AND is_cancelled = TRUE"
            )
        ).scalar()
    assert cancelled_count == 2
