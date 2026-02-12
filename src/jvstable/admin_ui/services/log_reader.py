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

# ログディレクトリ
LOGS_DIR = _PROJECT_ROOT / "logs"

# デフォルトログファイル名
DEFAULT_LOG_FILE = "jvstable.log"

PROGRESS_FILE_PATH = LOGS_DIR / "load_progress.json"

# ログレベルの正規表現パターン
LOG_LEVEL_PATTERN = re.compile(r"\b(DEBUG|INFO|WARNING|ERROR|CRITICAL)\b")


def list_log_files() -> list[str]:
    """logsフォルダ内の.logファイル一覧を取得する.

    Returns:
        ログファイル名のリスト（ソート済み）
    """
    if not LOGS_DIR.exists():
        return []
    return sorted(f.name for f in LOGS_DIR.glob("*.log") if f.is_file())


def _resolve_log_path(filename: str | None = None) -> Path:
    """ログファイル名をフルパスに解決する.

    ディレクトリトラバーサルを防止するため、ファイル名のみ受け付ける。

    Args:
        filename: ログファイル名（Noneの場合デフォルト）

    Returns:
        ログファイルのフルパス
    """
    name = filename or DEFAULT_LOG_FILE
    # ディレクトリトラバーサル防止: ファイル名部分のみ使用
    safe_name = Path(name).name
    return LOGS_DIR / safe_name


def read_log_page(
    page: int = 1,
    page_size: int = 100,
    level_filter: str | list[str] | None = None,
    filename: str | None = None,
) -> dict[str, Any]:
    """ログファイルをページネーション付きで読み込む.

    新しい行が先頭に来る（降順）。page=1 がファイル末尾（最新）。

    Args:
        page: ページ番号（1始まり、1=最新）
        page_size: 1ページあたりの行数
        level_filter: フィルタするログレベル（文字列または文字列リスト）
        filename: ログファイル名（Noneの場合デフォルト）

    Returns:
        entries, total_lines, total_pages, current_page を含む辞書
    """
    log_path = _resolve_log_path(filename)
    empty_result: dict[str, Any] = {
        "entries": [],
        "total_lines": 0,
        "total_pages": 1,
        "current_page": 1,
    }

    if not log_path.exists():
        empty_result["entries"] = [
            (0, "ログファイルが見つかりません: " + str(log_path))
        ]
        return empty_result

    try:
        with open(log_path, encoding="utf-8", errors="replace") as f:
            all_lines = f.readlines()
    except Exception as e:
        logger.exception("ログファイル読み込みエラー: %s", e)
        empty_result["entries"] = [(0, f"ログファイル読み込みエラー: {e}")]
        return empty_result

    # 行番号付きリスト（1-based）
    numbered: list[tuple[int, str]] = [(i, line) for i, line in enumerate(all_lines, 1)]

    # フィルタリング（複数レベル対応）
    if level_filter:
        if isinstance(level_filter, str):
            if level_filter == "all":
                levels: set[str] | None = None
            else:
                levels = {level_filter.upper()}
        else:
            levels = {lv.upper() for lv in level_filter if lv != "all"}
            if not levels:
                levels = None

        if levels is not None:
            filtered = []
            for lineno, line in numbered:
                match = LOG_LEVEL_PATTERN.search(line)
                if match and match.group(1) in levels:
                    filtered.append((lineno, line))
            numbered = filtered

    total_lines = len(numbered)
    total_pages = max(1, (total_lines + page_size - 1) // page_size)
    current_page = max(1, min(page, total_pages))

    # 降順ページング: page=1 はファイル末尾（最新）
    # numbered は昇順（古い→新しい）なので、末尾から切り出す
    end_idx = total_lines - (current_page - 1) * page_size
    start_idx = max(0, end_idx - page_size)
    page_entries = numbered[start_idx:end_idx]
    page_entries.reverse()

    return {
        "entries": [(lineno, text.rstrip()) for lineno, text in page_entries],
        "total_lines": total_lines,
        "total_pages": total_pages,
        "current_page": current_page,
    }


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


def get_log_stats(filename: str | None = None) -> dict[str, int]:
    """ログファイルの統計情報を取得.

    Args:
        filename: ログファイル名（Noneの場合デフォルト）

    Returns:
        ログレベル別の件数
    """
    log_path = _resolve_log_path(filename)

    if not log_path.exists():
        return {}

    stats: dict[str, int] = {
        "DEBUG": 0,
        "INFO": 0,
        "WARNING": 0,
        "ERROR": 0,
        "CRITICAL": 0,
    }

    try:
        with open(log_path, encoding="utf-8", errors="replace") as f:
            for line in f:
                match = LOG_LEVEL_PATTERN.search(line)
                if match:
                    level = match.group(1)
                    stats[level] = stats.get(level, 0) + 1
    except Exception as e:
        logger.exception("ログ統計取得エラー: %s", e)

    return stats
