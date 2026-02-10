"""パース→DB保存 E2E 統合テスト.

バイト列を parse_record() でパース → ローダー関数で DB 保存 → SQL で検証する一気通貫テスト。
"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from jvstable.infra.database import init_database_schema
from jvstable.loaders.courses import upsert_course
from jvstable.loaders.masters import upsert_horse
from jvstable.loaders.races.core import flush_race_and_entries
from jvstable.parsers import parse_cs, parse_race_record, parse_se

from .conftest import truncate_core


def _sjis(s: str) -> bytes:
    """Shift-JIS エンコードのヘルパー."""
    return s.encode("shift_jis")


# ---------------------------------------------------------------------------
# バイト列ビルダー
# ---------------------------------------------------------------------------


def _build_ra_bytes(
    *,
    year: str = "2025",
    month_day: str = "0615",
    jyo_cd: str = "06",
    kaiji: str = "03",
    nichiji: str = "08",
    race_num: str = "11",
    make_date: str = "20250610",
) -> bytes:
    """最小限の RA レコードバイト列を構築する."""
    buf = bytearray(1000)
    buf[0:2] = b"RA"
    buf[2:3] = b"1"
    buf[3:11] = make_date.encode()
    buf[11:15] = year.encode()
    buf[15:19] = month_day.encode()
    buf[19:21] = jyo_cd.encode()
    buf[21:23] = kaiji.encode()
    buf[23:25] = nichiji.encode()
    buf[25:27] = race_num.encode()
    return bytes(buf)


def _build_se_bytes(
    *,
    year: str = "2025",
    month_day: str = "0615",
    jyo_cd: str = "06",
    kaiji: str = "03",
    nichiji: str = "08",
    race_num: str = "11",
    horse_number: int = 1,
    horse_cd: str = "2021100001",
    horse_name: str = "テスト馬",
    jockey_cd: str = "01234",
    trainer_cd: str = "01001",
    owner_cd: str = "654321",
    make_date: str = "20250610",
) -> bytes:
    """最小限の SE レコードバイト列を構築する."""
    buf = bytearray(600)
    buf[0:2] = b"SE"
    buf[2:3] = b"1"
    buf[3:11] = make_date.encode()
    buf[11:15] = year.encode()
    buf[15:19] = month_day.encode()
    buf[19:21] = jyo_cd.encode()
    buf[21:23] = kaiji.encode()
    buf[23:25] = nichiji.encode()
    buf[25:27] = race_num.encode()
    buf[27:28] = b"1"
    buf[28:30] = f"{horse_number:02d}".encode()
    buf[30:40] = horse_cd.encode().ljust(10)
    buf[40:76] = _sjis(horse_name).ljust(36)
    buf[85:90] = jockey_cd.encode().ljust(5)
    buf[90:98] = _sjis("調教師").ljust(8)
    buf[296:301] = trainer_cd.encode().ljust(5)
    buf[306:314] = _sjis("騎手略").ljust(8)
    buf[98:104] = owner_cd.encode().ljust(6)
    buf[104:168] = _sjis("馬主名").ljust(64)
    return bytes(buf)


def _build_cs_bytes(
    *,
    course_cd: str = "05",
    track_cd: str = "22",
    distance: str = "2000",
    make_date: str = "20250610",
) -> bytes:
    """最小限の CS レコードバイト列を構築する."""
    buf = bytearray(7000)
    buf[0:2] = b"CS"
    buf[2:3] = b"1"
    buf[3:11] = make_date.encode()
    buf[11:13] = course_cd.encode()
    buf[13:17] = distance.encode()
    buf[17:19] = track_cd.encode()
    buf[19:27] = b"20250101"  # modification_date
    # course_description (offset 27 以降): テストでは空
    return bytes(buf)


# ---------------------------------------------------------------------------
# E2E テスト: RA + SE → races + race_entries
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_e2e_ra_se_to_races_and_entries(db_engine) -> None:
    """RA + SE バイト列をパースし、flush_race_and_entries で DB に保存できること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        truncate_core(conn)

    # バイト列をパース
    ra_bytes = _build_ra_bytes()
    se1_bytes = _build_se_bytes(horse_number=1, horse_cd="2021100001")
    se2_bytes = _build_se_bytes(horse_number=2, horse_cd="2021200002")

    ra_parsed = parse_race_record(ra_bytes)
    assert ra_parsed is not None, "RA パース成功"

    se1_parsed = parse_se(se1_bytes)
    se2_parsed = parse_se(se2_bytes)
    assert se1_parsed is not None, "SE1 パース成功"
    assert se2_parsed is not None, "SE2 パース成功"

    # DB に保存
    race_id = flush_race_and_entries(
        db_engine,
        ra_parsed,
        [se1_parsed, se2_parsed],
        skip_redundant_sync=True,
    )
    assert race_id is not None, "flush_race_and_entries が race_id を返すこと"
    assert len(race_id) == 12, "race_id は 12 文字"

    # 検証
    with db_engine.connect() as conn:
        race_count = conn.execute(
            text(f"SELECT COUNT(*) FROM races WHERE race_id = '{race_id}'")
        ).scalar()
        entry_count = conn.execute(
            text(f"SELECT COUNT(*) FROM race_entries WHERE race_id = '{race_id}'")
        ).scalar()

    assert race_count == 1, "races に 1 件"
    assert entry_count == 2, "race_entries に 2 件"


@pytest.mark.integration
def test_e2e_ra_se_upsert_idempotent(db_engine) -> None:
    """RA + SE を2回投入しても重複しないこと（UPSERT 冪等性）."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        truncate_core(conn)

    ra_bytes = _build_ra_bytes()
    se_bytes = _build_se_bytes(horse_number=1, horse_cd="2021100001")

    ra_parsed = parse_race_record(ra_bytes)
    se_parsed = parse_se(se_bytes)
    assert ra_parsed is not None
    assert se_parsed is not None

    # 1回目
    flush_race_and_entries(db_engine, ra_parsed, [se_parsed], skip_redundant_sync=True)

    # 2回目（同一データ）
    ra_parsed2 = parse_race_record(ra_bytes)
    se_parsed2 = parse_se(se_bytes)
    assert ra_parsed2 is not None
    assert se_parsed2 is not None
    flush_race_and_entries(
        db_engine, ra_parsed2, [se_parsed2], skip_redundant_sync=True
    )

    # 検証: 重複なし
    with db_engine.connect() as conn:
        race_id = "202506030811"
        race_count = conn.execute(
            text(f"SELECT COUNT(*) FROM races WHERE race_id = '{race_id}'")
        ).scalar()
        entry_count = conn.execute(
            text(f"SELECT COUNT(*) FROM race_entries WHERE race_id = '{race_id}'")
        ).scalar()

    assert race_count == 1
    assert entry_count == 1


# ---------------------------------------------------------------------------
# E2E テスト: UM → horses（マスタパース→DB）
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_e2e_um_horse_parsed_to_db(db_engine) -> None:
    """UM のパース結果を upsert_horse で DB に保存できること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        truncate_core(conn)

    # UM パース結果を模擬（バイト列のパースは unit テストでカバー済み、
    # ここではパース結果 dict を直接使い、ローダーの DB 保存を E2E で検証する）
    parsed = {
        "horse_cd": "2021100099",
        "horse_name": "E2Eテスト馬",
        "horse_sex_cd": "1",
        "coat_color_cd": "01",
        "birth_date": "2021-03-15",
        "sire_cd": "1990100001",
        "sire_name": "父馬",
        "dam_cd": "1995200001",
        "dam_name": "母馬",
        "dam_sire_cd": "1985100001",
        "dam_sire_name": "母父馬",
    }

    upsert_horse(db_engine, parsed)

    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT horse_name, horse_sex_cd, sire_name, dam_sire_name, is_stub "
                "FROM horses WHERE horse_cd = '2021100099'"
            )
        ).fetchone()
    assert row is not None
    assert row[0] == "E2Eテスト馬"
    assert row[1] == "1"
    assert row[2] == "父馬"
    assert row[3] == "母父馬"
    assert row[4] is False


@pytest.mark.integration
def test_e2e_um_ghost_then_real(db_engine) -> None:
    """UM: ゴースト→正式データの上書きフローを E2E で検証."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        truncate_core(conn)

    # SE 経由でゴースト作成（horse_cd のスタブ）
    upsert_horse(
        db_engine,
        {"horse_cd": "2021100088", "horse_name": "2021100088"},
        is_stub=True,
    )

    with db_engine.connect() as conn:
        stub = conn.execute(
            text("SELECT is_stub FROM horses WHERE horse_cd = '2021100088'")
        ).scalar()
    assert stub is True

    # UM 正式データで上書き
    upsert_horse(
        db_engine,
        {
            "horse_cd": "2021100088",
            "horse_name": "正式名E2E",
            "horse_sex_cd": "2",
        },
    )

    with db_engine.connect() as conn:
        row = conn.execute(
            text("SELECT horse_name, is_stub FROM horses WHERE horse_cd = '2021100088'")
        ).fetchone()
    assert row[0] == "正式名E2E"
    assert row[1] is False


# ---------------------------------------------------------------------------
# E2E テスト: CS → courses（コースパース→DB）
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_e2e_cs_to_courses(db_engine) -> None:
    """CS バイト列をパースし、upsert_course で DB に保存できること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        conn.execute(text("TRUNCATE courses RESTART IDENTITY CASCADE"))

    cs_bytes = _build_cs_bytes(course_cd="05", track_cd="22", distance="2000")
    parsed = parse_cs(cs_bytes)
    assert parsed is not None, "CS パース成功"
    assert parsed.get("course_cd") == "05"
    assert parsed.get("distance") == 2000

    upsert_course(db_engine, parsed)

    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT course_cd, track_cd, distance FROM courses "
                "WHERE course_cd = '05' AND track_cd = '22' AND distance = 2000"
            )
        ).fetchone()
    assert row is not None, "courses に保存されていること"
    assert row[0] == "05"
    assert row[1] == "22"
    assert row[2] == 2000


# ---------------------------------------------------------------------------
# E2E テスト: DM/TM → mining（マイニングパース→DB、race存在チェック含む）
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_e2e_dm_mining_to_db(db_engine) -> None:
    """DM: パース結果 dict を upsert_dm_mining_predictions_batch で DB に保存できること."""
    from jvstable.loaders.mining import upsert_dm_mining_predictions_batch

    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        truncate_core(conn)
        conn.execute(text("TRUNCATE dm_mining_predictions RESTART IDENTITY CASCADE"))
        # races にシード
        conn.execute(
            text("""
                INSERT INTO races (race_id, race_date, course_cd, race_number,
                                   round_number, day_number)
                VALUES ('202506030811', '2025-06-15', '06', 11, 3, 8)
                ON CONFLICT DO NOTHING
            """)
        )

    # DM パース結果を模擬
    rows = [
        {
            "race_id": "202506030811",
            "horse_number": 1,
            "prediction_phase": "1",
            "dm_time": "1085",
            "made_date": "2025-06-14",
            "made_hm": "0930",
        },
        {
            "race_id": "202506030811",
            "horse_number": 2,
            "prediction_phase": "1",
            "dm_time": "1100",
            "made_date": "2025-06-14",
            "made_hm": "0930",
        },
    ]
    with db_engine.begin() as conn:
        upsert_dm_mining_predictions_batch(conn, rows)

    with db_engine.connect() as conn:
        count = conn.execute(
            text(
                "SELECT COUNT(*) FROM dm_mining_predictions WHERE race_id = '202506030811'"
            )
        ).scalar()
    assert count == 2


@pytest.mark.integration
def test_e2e_tm_mining_to_db(db_engine) -> None:
    """TM: パース結果 dict を upsert_tm_mining_predictions_batch で DB に保存できること."""
    from jvstable.loaders.mining import upsert_tm_mining_predictions_batch

    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        truncate_core(conn)
        conn.execute(text("TRUNCATE tm_mining_predictions RESTART IDENTITY CASCADE"))
        conn.execute(
            text("""
                INSERT INTO races (race_id, race_date, course_cd, race_number,
                                   round_number, day_number)
                VALUES ('202506030811', '2025-06-15', '06', 11, 3, 8)
                ON CONFLICT DO NOTHING
            """)
        )

    rows = [
        {
            "race_id": "202506030811",
            "horse_number": 1,
            "prediction_phase": "2",
            "tm_score": 85,
            "made_date": "2025-06-14",
            "made_hm": "0930",
        },
    ]
    with db_engine.begin() as conn:
        upsert_tm_mining_predictions_batch(conn, rows)

    with db_engine.connect() as conn:
        count = conn.execute(
            text(
                "SELECT COUNT(*) FROM tm_mining_predictions WHERE race_id = '202506030811'"
            )
        ).scalar()
    assert count == 1
