"""CLI 共通設定・ヘルパー.

NOTE: .env の読み込みは ``jvstable._env`` に集約されている。
CLI エントリポイント（``cli/__init__.py``）で先にインポートされるため、
このモジュールの読み込み時点では環境変数が設定済みである。

ロギングは structlog を経由して設定する。既存の ``logging.getLogger(__name__)``
はすべてそのまま動作する（structlog が標準 logging をラップする）。
- コンソール: カラー付き・コンパクトな人間向け表示 (ConsoleRenderer)
- ファイル: 機械可読な JSON Lines (JSONRenderer)
"""

import logging
import os
import re
from datetime import datetime
from pathlib import Path

import structlog

PROJECT_ROOT = Path(__file__).parent.parent.parent.parent

# ──────────────────────────────────────────────────
#  ログレベル: 環境変数でコンソール・ファイルそれぞれ制御
# ──────────────────────────────────────────────────
_CONSOLE_LEVEL = getattr(logging, os.getenv("LOG_LEVEL", "INFO").upper(), logging.INFO)
_FILE_LEVEL = getattr(
    logging, os.getenv("LOG_FILE_LEVEL", "DEBUG").upper(), logging.DEBUG
)


# ──────────────────────────────────────────────────
#  structlog プロセッサ（関数定義）
# ──────────────────────────────────────────────────

# jvlink-bridge の C# 側ログ形式:
#   "jvlink-bridge: [jvlink-bridge] 13:02:29.645 Init: AxJVLink 作成開始"
# → タイムスタンプと冗長プレフィックスを除去して本体メッセージだけ残す
_BRIDGE_LOG_RE = re.compile(
    r"^jvlink-bridge:\s*\[jvlink-bridge\]\s*\d{2}:\d{2}:\d{2}\.\d+\s*"
)

# C# 側の進捗ログを構造化する
# 旧: "MultiDumpForm: 進捗 10/24 ファイル, 76935 レコード"
# 新: "MultiDumpForm: 進捗 42% 10/24 ファイル, 76935 レコード"
_BRIDGE_PROGRESS_RE = re.compile(
    r"^MultiDumpForm:\s*進捗\s+(?:(\d+)%\s+)?(\d+)/(\d+)\s+ファイル,\s*([\d,]+)\s+レコード$"
)


def _strip_bridge_prefix(
    _logger: object,
    _method_name: str,
    event_dict: structlog.types.EventDict,
) -> structlog.types.EventDict:
    """jvlink-bridge 中継ログの二重タイムスタンプ・冗長プレフィックスを除去する."""
    event = event_dict.get("event")
    if isinstance(event, str):
        m = _BRIDGE_LOG_RE.match(event)
        if m:
            body = event[m.end() :]
            event_dict["_bridge"] = True
            # C# 側進捗ログを意味の明確なイベント名に書き換える
            pm = _BRIDGE_PROGRESS_RE.match(body)
            if pm:
                pct = pm.group(1)
                current, total, records = pm.group(2), pm.group(3), pm.group(4)
                event_dict["event"] = "JVRead→JSONL書出し進捗"
                if pct:
                    event_dict["progress"] = f"{pct}%"
                event_dict["files"] = f"{current}/{total}"
                event_dict["records"] = records
            else:
                event_dict["event"] = body
    return event_dict


def _shorten_logger_name(
    _logger: object,
    _method_name: str,
    event_dict: structlog.types.EventDict,
) -> structlog.types.EventDict:
    """ロガー名から共通プレフィックス ``jvstable.`` を除去する."""
    name = event_dict.get("logger")
    if isinstance(name, str) and name.startswith("jvstable."):
        event_dict["logger"] = name[len("jvstable.") :]
    return event_dict


# ──────────────────────────────────────────────────
#  structlog 共有プロセッサチェーン
# ──────────────────────────────────────────────────
_SHARED_PROCESSORS: list[structlog.types.Processor] = [
    structlog.contextvars.merge_contextvars,
    structlog.stdlib.add_log_level,
    structlog.stdlib.add_logger_name,
    structlog.stdlib.ExtraAdder(),
    _strip_bridge_prefix,
    structlog.processors.TimeStamper(fmt="%Y-%m-%d %H:%M:%S", utc=False),
    structlog.processors.StackInfoRenderer(),
    structlog.processors.UnicodeDecoder(),
]


def _console_formatter() -> structlog.stdlib.ProcessorFormatter:
    """コンソール用フォーマッタを生成する."""
    return structlog.stdlib.ProcessorFormatter(
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            _shorten_logger_name,
            structlog.dev.ConsoleRenderer(
                colors=True,
                columns=_build_console_columns(),
            ),
        ],
        foreign_pre_chain=_SHARED_PROCESSORS,
    )


def _build_console_columns() -> list[structlog.dev.Column]:
    """ConsoleRenderer のカラム順序を定義する.

    デフォルトの timestamp / level / event / logger を
    timestamp / level / logger / event に並べ替える。
    """
    styles = structlog.dev._ColorfulStyles

    level_styles = structlog.dev.ConsoleRenderer.get_default_level_styles(True)
    for key in level_styles:
        level_styles[key] += styles.bright

    logger_fmt = structlog.dev.KeyValueColumnFormatter(
        key_style=None,
        value_style=styles.bright + styles.logger_name,
        reset_style=styles.reset,
        value_repr=str,
        prefix="[",
        postfix="]",
    )

    return [
        structlog.dev.Column(
            "timestamp",
            structlog.dev.KeyValueColumnFormatter(
                key_style=None,
                value_style=styles.timestamp,
                reset_style=styles.reset,
                value_repr=str,
            ),
        ),
        structlog.dev.Column(
            "level",
            structlog.dev.LogLevelColumnFormatter(
                level_styles, reset_style=styles.reset, width=None
            ),
        ),
        structlog.dev.Column("logger", logger_fmt),
        structlog.dev.Column("logger_name", logger_fmt),
        structlog.dev.Column(
            "event",
            structlog.dev.KeyValueColumnFormatter(
                key_style=None,
                value_style=styles.bright,
                reset_style=styles.reset,
                value_repr=str,
                width=0,
            ),
        ),
        structlog.dev.Column(
            "",
            structlog.dev.KeyValueColumnFormatter(
                styles.kv_key,
                styles.kv_value,
                styles.reset,
                value_repr=str,
                width=0,
            ),
        ),
    ]


def _file_formatter() -> structlog.stdlib.ProcessorFormatter:
    """ファイル出力用フォーマッタを生成する（JSON Lines）."""
    return structlog.stdlib.ProcessorFormatter(
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            _shorten_logger_name,
            structlog.processors.TimeStamper(fmt="iso", utc=False),
            structlog.processors.JSONRenderer(ensure_ascii=False),
        ],
        foreign_pre_chain=_SHARED_PROCESSORS,
    )


# ──────────────────────────────────────────────────
#  structlog 初期設定
# ──────────────────────────────────────────────────
structlog.configure(
    processors=[
        *_SHARED_PROCESSORS,
        structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
    ],
    logger_factory=structlog.stdlib.LoggerFactory(),
    wrapper_class=structlog.stdlib.BoundLogger,
    cache_logger_on_first_use=True,
)

# ──────────────────────────────────────────────────
#  標準 logging ハンドラ設定
# ──────────────────────────────────────────────────
_root_logger = logging.getLogger()
_root_logger.setLevel(logging.DEBUG)
_root_logger.handlers.clear()

_console_handler = logging.StreamHandler()
_console_handler.setLevel(_CONSOLE_LEVEL)
_console_handler.setFormatter(_console_formatter())
_root_logger.addHandler(_console_handler)

# ログファイルの既定値（--log-file 未指定時に使用）
DEFAULT_LOG_FILE = PROJECT_ROOT / "logs" / "jvstable.log"
_LOGS_DIR = PROJECT_ROOT / "logs"
_ARCHIVE_TARGET_NAMES = {
    "scrape.log",
    "extract-comments.log",
    "analyze-comments.log",
    "embed-comments.log",
}

logger = logging.getLogger(__name__)


def _is_startup_archive_target(path: Path) -> bool:
    """起動時アーカイブ対象か判定する.

    既定の 4 ログのみを対象とし、``logs/`` 直下の固定ファイルに限定する。
    """
    if path.name not in _ARCHIVE_TARGET_NAMES:
        return False
    try:
        rel = path.relative_to(_LOGS_DIR.resolve())
    except ValueError:
        return False
    return len(rel.parts) == 1


def _archive_existing_log_file(path: Path) -> Path | None:
    """既存ログファイルを ``logs/archive`` に退避する.

    Returns:
        退避先パス。退避しなかった場合は ``None`` を返す。
    """
    if not path.exists() or not path.is_file():
        return None

    archive_dir = path.parent / "archive"
    archive_dir.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    pid = os.getpid()
    candidate = archive_dir / f"{path.stem}_{stamp}_{pid}{path.suffix}"
    seq = 1
    while candidate.exists():
        candidate = archive_dir / f"{path.stem}_{stamp}_{pid}_{seq}{path.suffix}"
        seq += 1

    path.replace(candidate)
    return candidate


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
    for h in root.handlers:
        if (
            isinstance(h, logging.FileHandler)
            and Path(h.baseFilename).resolve() == path
        ):
            return

    if _is_startup_archive_target(path):
        try:
            archived_to = _archive_existing_log_file(path)
            if archived_to is not None:
                logger.info("既存ログをアーカイブ: %s -> %s", path, archived_to)
        except OSError as exc:
            logger.warning(
                "既存ログのアーカイブに失敗（追記で継続）: %s (%s)",
                path,
                exc,
            )

    path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setLevel(_FILE_LEVEL)
    handler.setFormatter(_file_formatter())
    root.setLevel(logging.DEBUG)
    root.addHandler(handler)
    logger.info(
        "ログをファイルに出力: %s（%s 以上を記録）",
        path,
        logging.getLevelName(_FILE_LEVEL),
    )
