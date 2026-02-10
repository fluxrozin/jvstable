"""テスト間で共有する非 fixture ヘルパー関数.

各テストファイルで重複定義されていたヘルパーを集約したモジュール。
"""

from __future__ import annotations

import base64
import json
import os
from unittest.mock import MagicMock

from jvstable.infra.dump_reader import DumpResult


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
    """dump_data をモックした JRAVanAPI を返す（ダンプモード対応）.

    integration テストで使用する。ra_bytes/se_list を dataspec="RACE" のダンプファイルに
    書き出す dump_data のモックを設定する。
    """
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
