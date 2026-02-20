"""テスト間で共有する非 fixture ヘルパー関数.

各テストファイルで重複定義されていたヘルパーを集約したモジュール。
"""

from __future__ import annotations

import base64
import json
import os
from unittest.mock import MagicMock

from jvstable.infra.dump_reader import DumpResult


# ---------------------------------------------------------------------------
# バイト列ビルダー（パーサー / 結合テスト共通）
# ---------------------------------------------------------------------------


def sjis(s: str) -> bytes:
    """Shift-JIS にエンコードする."""
    return s.encode("shift_jis")


def pad(length: int, char: str = " ") -> bytes:
    """指定長の Shift-JIS パディングバイト列を返す."""
    return sjis(char * length)


def build_record_header(spec: str, data_kbn: str = "1", ymd: str = "20250101") -> bytes:
    """11バイトのレコードヘッダを生成する."""
    return sjis(spec) + sjis(data_kbn) + sjis(ymd)


def build_race_id_bytes(
    year: str = "2025",
    monthday: str = "0615",
    jyo: str = "06",
    kaiji: str = "03",
    nichiji: str = "08",
    race_num: str = "11",
) -> bytes:
    """16バイトの RACE_ID を生成する."""
    return sjis(year + monthday + jyo + kaiji + nichiji + race_num)


def build_ra_fixture() -> bytes:
    """1 件の RA レコードの最小バイト列."""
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


def build_se_fixture(
    horse_number: int,
    horse_cd: str = "1234567890",
    jockey_cd: str = "01234",
    trainer_cd: str = "99999",
    owner_cd: str = "123456",
) -> bytes:
    """1 件の SE レコードの最小バイト列."""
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
    base[40:76] = sjis("サンプル馬").ljust(36)
    base[85:90] = trainer_cd.encode().ljust(5)
    base[90:98] = sjis("調教師").ljust(8)
    base[296:301] = jockey_cd.encode().ljust(5)
    base[306:314] = sjis("騎手略").ljust(8)
    base[98:104] = owner_cd.encode().ljust(6)
    base[104:168] = sjis("馬主名").ljust(64)
    return bytes(base)


def make_dump_result(
    return_code: int = 0,
    read_count: int = 0,
    download_count: int = 0,
    timestamp: str = "",
    output_path: str = "dummy.jsonl",
) -> DumpResult:
    """テスト用 DumpResult を生成するヘルパー."""
    return DumpResult(
        return_code=return_code,
        read_count=read_count,
        download_count=download_count,
        timestamp=timestamp,
        output_path=output_path,
    )


def make_mock_api(
    ra_bytes: bytes,
    se_list: list[bytes],
) -> MagicMock:
    """dump_data / start_dump をモックした JRAVanAPI を返す（ダンプモード対応）.

    integration テストで使用する。ra_bytes/se_list を dataspec="RACE" のダンプファイルに
    書き出す dump_data / start_dump のモックを設定する。
    """
    all_records = [ra_bytes] + se_list

    def _write_dump(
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
    mock.dump_data.side_effect = _write_dump
    mock.start_dump.side_effect = _write_dump
    mock.dump_process_pid = None
    mock.wait_dump_completion.return_value = {"type": "done", "ok": True}
    return mock
