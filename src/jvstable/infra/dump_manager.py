"""ダンプファイルの管理（作成・再利用・削除）.

DataLoader に混在していたダンプファイル管理のロジックを分離したモジュール。
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from typing import Optional

from jvstable.core.retry import with_retry
from jvstable.infra.dump_reader import DumpResult

logger = logging.getLogger(__name__)


def make_dump_path(label: str) -> str:
    """一時ダンプファイルのパスを生成する.

    Args:
        label: ファイル名に含めるラベル（例: "RACE_odds"）

    Returns:
        ダンプファイルの絶対パス
    """
    dump_dir = Path("data") / "dump"
    dump_dir.mkdir(parents=True, exist_ok=True)
    return str(dump_dir / f"{label}_{int(time.time())}.jsonl")


def cleanup_dump(dump_path: Optional[str]) -> None:
    """ダンプファイルを削除する（存在する場合のみ）."""
    if dump_path and os.path.exists(dump_path):
        try:
            os.unlink(dump_path)
            logger.debug("ダンプファイルを削除: %s", dump_path)
        except OSError as e:
            logger.warning(
                "ダンプファイル削除失敗（手動削除が必要）: %s (%s)", dump_path, e
            )


def dump_with_retry(
    api: object,
    dataspec: str,
    fromtime: str,
    option: int,
    output_path: str,
) -> DumpResult:
    """ダンプ実行（リトライ付き）.

    Args:
        api: JRAVanAPI インスタンス
        dataspec: データ種別
        fromtime: 開始時刻
        option: JV-Link オプション
        output_path: 出力パス

    Returns:
        DumpResult: ダンプ結果メタデータ
    """
    return with_retry(
        lambda: api.dump_data(  # type: ignore[union-attr]
            dataspec=dataspec,
            fromtime=fromtime,
            option=option,
            output_path=output_path,
        ),
        should_retry=lambda r: r.return_code < -2,
        delays=(1.0, 2.0, 4.0),
    )
