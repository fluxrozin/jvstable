"""DataLoader 結合テスト（JRAVanAPI モック・RA+SE fixture）."""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock

import pytest
from sqlalchemy import text

from jvstable.data_loader import DataLoader
from jvstable.infra.database import init_database_schema


def _sjis(s: str) -> bytes:
    return s.encode("shift_jis")


def _pad(length: int, char: str = " ") -> bytes:
    return _sjis(char * length)


def _build_ra_fixture() -> bytes:
    """1 件の RA レコード（race_id=202505010211）の最小バイト列."""
    base = bytearray(620)
    base[0:2] = b"RA"
    base[2:3] = b"1"
    base[3:11] = b"20240101"
    base[11:15] = b"2025"
    base[15:19] = b"0129"
    base[19:21] = b"05"
    base[21:23] = b"01"
    base[23:25] = b"02"
    base[25:27] = b"11"
    return bytes(base)


def _build_se_fixture(horse_number: int, horse_cd: str = "1234567890") -> bytes:
    """1 件の SE レコード（同一 race_id=202505010211）の最小バイト列."""
    base = bytearray(400)
    base[0:2] = b"SE"
    base[2:3] = b"1"
    base[3:11] = b"20240101"
    base[11:15] = b"2025"
    base[15:19] = b"0129"
    base[19:21] = b"05"
    base[21:23] = b"01"
    base[23:25] = b"02"
    base[25:27] = b"11"
    base[27:28] = b"1"
    base[28:30] = f"{horse_number:02d}".encode()
    base[30:40] = horse_cd.encode().ljust(10)
    base[40:76] = _sjis("サンプル馬").ljust(36)
    base[85:90] = b"99999"
    base[90:98] = _sjis("調教師").ljust(8)
    base[296:301] = b"01234"
    base[306:314] = _sjis("騎手略").ljust(8)
    base[98:104] = b"123456"
    base[104:168] = _sjis("馬主名").ljust(64)
    return bytes(base)


def _make_mock_api(ra_bytes: bytes, se_list: list[bytes]) -> MagicMock:
    """jv_open / jv_gets / jv_close をモックした API を返す。phase=races 用（RACE のみデータあり、MING は 0 件）。"""
    get_results: list[tuple[int, bytes | None, str]] = []
    for b in [ra_bytes] + se_list:
        get_results.append((len(b), b, ""))
    get_results.append((0, None, ""))  # RACE の EOF
    get_iter = iter(get_results)

    def _jv_open(
        dataspec: str, fromtime: str, option: int
    ) -> tuple[int, int, int, str]:
        if dataspec == "RACE":
            return (0, 1 + len(se_list), 0, "20250101000000")
        # MING は本テストではデータなし（jv_gets を消費しない）
        return (0, 0, 0, "")

    mock = MagicMock()
    mock.jv_open.side_effect = _jv_open
    mock.jv_gets.side_effect = lambda size: next(get_iter)
    mock.jv_status.return_value = 0
    mock.jv_close.return_value = None
    return mock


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
    ra = _build_ra_fixture()
    se1 = _build_se_fixture(horse_number=1, horse_cd="1111111111")
    se2 = _build_se_fixture(horse_number=2, horse_cd="2222222222")
    mock_api = _make_mock_api(ra, [se1, se2])

    loader = DataLoader(db_engine=db_engine, jra_api=mock_api)
    loader.load_race_data(
        start_date=date(2025, 1, 29),
        end_date=date(2025, 1, 29),
        courses=None,
    )

    with db_engine.connect() as conn:
        race_count = conn.execute(
            text("SELECT COUNT(*) FROM races WHERE race_id = '202505010211'")
        ).scalar()
        entry_count = conn.execute(
            text("SELECT COUNT(*) FROM race_entries WHERE race_id = '202505010211'")
        ).scalar()
    assert race_count == 1, "races に 1 件保存されていること"
    assert entry_count == 2, "race_entries に 2 件保存されていること"


@pytest.mark.integration
def test_load_race_data_incremental_one_race_uses_max_date_for_fromtime(
    db_engine,
) -> None:
    """
    増分モードで races に 1 件だけあるとき、MAX(date) を起点に fromtime が組み立てられること.

    DB に 1 レース（date=2025-01-15）を挿入し、incremental=True で load_race_data を実行する。
    JVOpen に渡す fromtime が (MAX(date)-1日) 00:00:00 ～ end_date 23:59:59 であることを検証する。
    """
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE race_entries, races, horses, jockeys, trainers, owners, breeders RESTART IDENTITY CASCADE"
            )
        )
        conn.execute(
            text("""
                INSERT INTO races (race_id, date, course_cd, round_number, day_number, race_number)
                VALUES ('202501150201', '2025-01-15', '05', '01', '02', 1)
            """)
        )

    # RACE で readcount=0 を返し、実際の読取は行わない（fromtime の検証のみが目的）
    mock_api = MagicMock()
    mock_api.jv_open.return_value = (0, 0, 0, "")

    loader = DataLoader(db_engine=db_engine, jra_api=mock_api)
    loader.load_race_data(
        start_date=date(2025, 1, 1),
        end_date=date(2025, 2, 1),
        courses=None,
        phase="races",
        incremental=True,
    )

    # 増分時: start_date は MAX(date)=2025-01-15 に置き換えられ、fromtime は (MAX-1日) 00:00:00 ～ end_date 23:59:59
    mock_api.jv_open.assert_called()
    # jv_open は dataspec=, fromtime=, option= で呼ばれる
    fromtime_arg = mock_api.jv_open.call_args[1]["fromtime"]
    assert "20250114000000" in fromtime_arg, (
        "fromtime 開始が (MAX-1日) 00:00:00 であること"
    )
    assert "20250201235959" in fromtime_arg, (
        "fromtime 終了が end_date 23:59:59 であること"
    )
