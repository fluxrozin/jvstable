"""ログファイル読み込みサービス."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# プロジェクトルート
_PROJECT_ROOT = Path(__file__).parent.parent.parent.parent.parent

# ログファイルパス
LOG_FILE_PATH = _PROJECT_ROOT / "logs" / "jvstable.log"
PROGRESS_FILE_PATH = _PROJECT_ROOT / "logs" / "load_progress.json"

# ログレベルの正規表現パターン
LOG_LEVEL_PATTERN = re.compile(r"\b(DEBUG|INFO|WARNING|ERROR|CRITICAL)\b")


def read_log_tail(lines: int = 100, level_filter: str | None = None) -> list[str]:
    """ログファイルの末尾を読み込む.

    Args:
        lines: 読み込む行数
        level_filter: フィルタするログレベル（INFO, WARNING, ERROR等）

    Returns:
        ログ行のリスト（新しい順）
    """
    if not LOG_FILE_PATH.exists():
        return ["ログファイルが見つかりません: " + str(LOG_FILE_PATH)]

    try:
        with open(LOG_FILE_PATH, encoding="utf-8", errors="replace") as f:
            all_lines = f.readlines()
    except Exception as e:
        logger.exception("ログファイル読み込みエラー: %s", e)
        return [f"ログファイル読み込みエラー: {e}"]

    # フィルタリング
    if level_filter and level_filter != "all":
        filtered = []
        for line in all_lines:
            match = LOG_LEVEL_PATTERN.search(line)
            if match and match.group(1) == level_filter.upper():
                filtered.append(line)
        all_lines = filtered

    # 末尾から指定行数を取得（新しい順）
    tail_lines = all_lines[-lines:] if len(all_lines) > lines else all_lines
    tail_lines.reverse()

    return [line.rstrip() for line in tail_lines]


def read_progress_json() -> dict[str, Any]:
    """load_progress.jsonの内容を読み込む.

    Returns:
        進捗情報の辞書。ファイルがない場合は空の辞書。
    """
    if not PROGRESS_FILE_PATH.exists():
        return {}

    try:
        with open(PROGRESS_FILE_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        logger.exception("load_progress.json読み込みエラー: %s", e)
        return {"error": str(e)}


def get_log_stats() -> dict[str, int]:
    """ログファイルの統計情報を取得.

    Returns:
        ログレベル別の件数
    """
    if not LOG_FILE_PATH.exists():
        return {}

    stats: dict[str, int] = {
        "DEBUG": 0,
        "INFO": 0,
        "WARNING": 0,
        "ERROR": 0,
        "CRITICAL": 0,
    }

    try:
        with open(LOG_FILE_PATH, encoding="utf-8", errors="replace") as f:
            for line in f:
                match = LOG_LEVEL_PATTERN.search(line)
                if match:
                    level = match.group(1)
                    stats[level] = stats.get(level, 0) + 1
    except Exception as e:
        logger.exception("ログ統計取得エラー: %s", e)

    return stats
