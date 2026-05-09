"""ダンプファイルの管理（作成・再利用・削除）.

DataLoader に混在していたダンプファイル管理のロジックを分離したモジュール。
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from jvstable.core.retry import with_retry
from jvstable.infra.dump_reader import DumpResult

if TYPE_CHECKING:
    from jvstable.infra.jra_api import JRAVanAPI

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
    """ダンプファイルと .loaded サイドカーを削除する（存在する場合のみ）."""
    if not dump_path:
        return
    for p in (dump_path, dump_path + ".loaded"):
        if os.path.exists(p):
            try:
                os.unlink(p)
                logger.debug("ダンプファイル削除: %s", p)
            except OSError as e:
                logger.warning(
                    "ダンプファイル削除失敗（手動削除が必要）: %s (%s)", p, e
                )


def mark_dump_loaded(dump_path: str) -> None:
    """ダンプファイルのロード完了マーカー（.loaded サイドカー）を作成する.

    ロード完了後に呼び出すことで、再起動時に同じダンプの再処理をスキップできる。
    """
    loaded_path = dump_path + ".loaded"
    try:
        with open(loaded_path, "w", encoding="utf-8") as f:
            from datetime import datetime

            f.write(datetime.now().isoformat())
        logger.debug("ロード完了マーカーを作成: %s", loaded_path)
    except OSError as e:
        logger.warning("ロード完了マーカーの作成に失敗: %s (%s)", loaded_path, e)


def is_dump_loaded(dump_path: Optional[str]) -> bool:
    """ダンプファイルがロード済みかを判定する.

    .loaded サイドカーファイルの存在で判定する。
    """
    if not dump_path:
        return False
    return os.path.exists(dump_path + ".loaded")


def dump_with_retry(
    api: "JRAVanAPI",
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
        lambda: api.dump_data(
            dataspec=dataspec,
            fromtime=fromtime,
            option=option,
            output_path=output_path,
        ),
        should_retry=lambda r: r.return_code < -2,
        delays=(1.0, 2.0, 4.0),
    )
