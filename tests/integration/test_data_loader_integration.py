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
    """dump_data をモックした API を返す（ダンプモード対応）."""
    import base64
    import json
    import os

    from jvstable.infra.dump_reader import DumpResult

    all_records = [ra_bytes] + se_list

    def _dump_data(
        dataspec: str,
        fromtime: str,
        option: int,
        output_path: str,
        buffer_size: int = 110000,
    ) -> DumpResult:
        records = all_records if dataspec == "RACE" else []
        os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            meta = {
                "type": "meta",
                "return_code": 0,
                "read_count": len(records),
                "download_count": 0,
                "timestamp": "20250101000000",
            }
            f.write(json.dumps(meta) + "\n")
            for rec in records:
                line = {
                    "rc": len(rec),
                    "d": base64.b64encode(rec).decode("ascii"),
                    "f": "test.jvd",
                }
                f.write(json.dumps(line) + "\n")
            f.write(json.dumps({"rc": 0}) + "\n")
        return DumpResult(
            return_code=0,
            read_count=len(records),
            download_count=0,
            timestamp="20250101000000",
            output_path=output_path,
        )

    mock = MagicMock()
    mock.dump_data.side_effect = _dump_data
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
