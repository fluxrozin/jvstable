"""データ品質検証の結合テスト（V07/V08: 事後情報・NOT NULL 制約）."""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock

import pytest
from sqlalchemy import text

from jvstable.data_loader import DataLoader
from jvstable.infra.database import init_database_schema


def _sjis(s: str) -> bytes:
    return s.encode("shift_jis")


def _build_ra_fixture() -> bytes:
    """1 件の RA レコードの最小バイト列（レース確定前）."""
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
    """1 件の SE レコードの最小バイト列（レース確定前）."""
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

    ra = _build_ra_fixture()
    se = _build_se_fixture(horse_number=1)
    mock_api = _make_mock_api(ra, [se])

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
                WHERE race_id = '202505010211' AND horse_number = 1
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

    ra = _build_ra_fixture()
    se = _build_se_fixture(horse_number=1)
    mock_api = _make_mock_api(ra, [se])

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
                WHERE race_id = '202505010211'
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

    ra = _build_ra_fixture()
    se = _build_se_fixture(horse_number=1)
    mock_api = _make_mock_api(ra, [se])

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
                WHERE race_id = '202505010211'
            """)
        ).fetchone()

    assert result is not None
    race_id, race_date, course_cd, race_number = result
    assert race_id is not None, "race_id は NULL でない"
    assert race_date is not None, "date は NULL でない"
    assert course_cd is not None, "course_cd は NULL でない"
    assert race_number is not None, "race_number は NULL でない"
