"""CLI 共通設定・ヘルパー."""

import logging
import os
from pathlib import Path

from dotenv import load_dotenv

# プロジェクトルートの.envファイルを読み込む
PROJECT_ROOT = Path(__file__).parent.parent.parent.parent
load_dotenv(dotenv_path=PROJECT_ROOT / ".env")

# ログレベル: 環境変数でコンソール・ファイルそれぞれ制御
# LOG_LEVEL: コンソール出力のレベル（既定: INFO）
# LOG_FILE_LEVEL: ファイル出力のレベル（既定: DEBUG）
_CONSOLE_LEVEL = getattr(logging, os.getenv("LOG_LEVEL", "INFO").upper(), logging.INFO)
_FILE_LEVEL = getattr(
    logging, os.getenv("LOG_FILE_LEVEL", "DEBUG").upper(), logging.DEBUG
)
_LOG_FORMAT = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"

# ルートロガーを DEBUG に設定し、ハンドラごとにレベルを振り分ける
_root_logger = logging.getLogger()
_root_logger.setLevel(logging.DEBUG)

# コンソール（StreamHandler）: 既存のハンドラをクリアして明示的に追加
_root_logger.handlers.clear()
_console_handler = logging.StreamHandler()
_console_handler.setLevel(_CONSOLE_LEVEL)
_console_handler.setFormatter(logging.Formatter(_LOG_FORMAT))
_root_logger.addHandler(_console_handler)

# 10年（うるう年含め約3652日以上で警告）
DAYS_10_YEARS = 3652

# ログファイルの既定値（--log-file 未指定時に使用）
DEFAULT_LOG_FILE = PROJECT_ROOT / "logs" / "jvstable.log"

logger = logging.getLogger(__name__)


def add_log_file_handler(log_file: str | Path | None) -> None:
    """--log-file で指定されたパス（または既定値）に FileHandler を追加する.

    同一パスに既に FileHandler が付いている場合は追加しない（重複ログを防ぐ）。
    """
    path: Path | None = None
    if log_file:
        path = Path(log_file)
    else:
        path = DEFAULT_LOG_FILE
    if not path:
        return
    path = path.resolve()
    root = logging.getLogger()
    # 既に同じパスの FileHandler があれば追加しない
    for h in root.handlers:
        if (
            isinstance(h, logging.FileHandler)
            and Path(h.baseFilename).resolve() == path
        ):
            return
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setLevel(_FILE_LEVEL)
    handler.setFormatter(logging.Formatter(_LOG_FORMAT))
    root.setLevel(logging.DEBUG)
    root.addHandler(handler)
    logger.info(
        "ログをファイルに出力します: %s（%s 以上を記録）",
        path,
        logging.getLevelName(_FILE_LEVEL),
    )
