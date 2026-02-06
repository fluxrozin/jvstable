"""コマンド実行サービス."""

from __future__ import annotations

import logging
import subprocess
import sys
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# プロジェクトルート
_PROJECT_ROOT = Path(__file__).parent.parent.parent.parent.parent

# 実行中のプロセス管理
_running_processes: dict[str, dict[str, Any]] = {}
_lock = threading.Lock()


@dataclass
class CommandResult:
    """コマンド実行結果."""

    success: bool
    message: str
    started_at: str | None = None
    completed_at: str | None = None


def get_running_commands() -> dict[str, dict[str, Any]]:
    """実行中のコマンド一覧を取得."""
    with _lock:
        # 完了したプロセスのステータスを更新
        for _cmd_id, info in _running_processes.items():
            proc = info.get("process")
            if proc and proc.poll() is not None:
                info["status"] = "completed"
                info["return_code"] = proc.returncode
                info["completed_at"] = datetime.now().isoformat()
        return dict(_running_processes)


def is_command_running(command_type: str) -> bool:
    """指定タイプのコマンドが実行中か確認."""
    with _lock:
        for info in _running_processes.values():
            if info.get("type") == command_type and info.get("status") == "running":
                proc = info.get("process")
                if proc and proc.poll() is None:
                    return True
        return False


def run_load_data(
    start_date: str,
    end_date: str,
    phase: str | None = None,
    use_setup: bool = False,
) -> CommandResult:
    """load-dataコマンドを実行.

    Args:
        start_date: 開始日（YYYY-MM-DD）
        end_date: 終了日（YYYY-MM-DD）
        phase: フェーズ（masters, races, odds, mining, pedigree）
        use_setup: --setupオプションを使用するか

    Returns:
        コマンド実行結果
    """
    if is_command_running("load-data"):
        return CommandResult(
            success=False, message="load-dataは既に実行中である。完了を待つこと。"
        )

    # コマンド構築
    cmd = [
        sys.executable,
        "-m",
        "jvstable.cli",
        "load-data",
        "--start-date",
        start_date,
        "--end-date",
        end_date,
    ]

    if phase:
        cmd.extend(["--phase", phase])
    if use_setup:
        cmd.append("--setup")

    cmd_id = f"load-data_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    started_at = datetime.now().isoformat()

    try:
        # バックグラウンドで実行
        proc = subprocess.Popen(
            cmd,
            cwd=str(_PROJECT_ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

        with _lock:
            _running_processes[cmd_id] = {
                "type": "load-data",
                "command": " ".join(cmd),
                "process": proc,
                "status": "running",
                "started_at": started_at,
                "params": {
                    "start_date": start_date,
                    "end_date": end_date,
                    "phase": phase,
                    "use_setup": use_setup,
                },
            }

        return CommandResult(
            success=True,
            message=f"load-dataを開始した（ID: {cmd_id}）",
            started_at=started_at,
        )

    except Exception as e:
        logger.exception("load-data実行エラー: %s", e)
        return CommandResult(success=False, message=f"実行エラー: {e}")


def run_check_stubs() -> CommandResult:
    """check-stubsコマンドを実行."""
    if is_command_running("check-stubs"):
        return CommandResult(success=False, message="check-stubsは既に実行中である。")

    cmd = [sys.executable, "-m", "jvstable.cli", "check-stubs"]
    cmd_id = f"check-stubs_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    started_at = datetime.now().isoformat()

    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(_PROJECT_ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

        with _lock:
            _running_processes[cmd_id] = {
                "type": "check-stubs",
                "command": " ".join(cmd),
                "process": proc,
                "status": "running",
                "started_at": started_at,
            }

        return CommandResult(
            success=True,
            message=f"check-stubsを開始した（ID: {cmd_id}）",
            started_at=started_at,
        )

    except Exception as e:
        logger.exception("check-stubs実行エラー: %s", e)
        return CommandResult(success=False, message=f"実行エラー: {e}")


def run_refresh_statistics() -> CommandResult:
    """refresh-statisticsコマンドを実行."""
    if is_command_running("refresh-statistics"):
        return CommandResult(
            success=False, message="refresh-statisticsは既に実行中である。"
        )

    cmd = [sys.executable, "-m", "jvstable.cli", "refresh-statistics"]
    cmd_id = f"refresh-statistics_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    started_at = datetime.now().isoformat()

    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(_PROJECT_ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

        with _lock:
            _running_processes[cmd_id] = {
                "type": "refresh-statistics",
                "command": " ".join(cmd),
                "process": proc,
                "status": "running",
                "started_at": started_at,
            }

        return CommandResult(
            success=True,
            message=f"refresh-statisticsを開始した（ID: {cmd_id}）",
            started_at=started_at,
        )

    except Exception as e:
        logger.exception("refresh-statistics実行エラー: %s", e)
        return CommandResult(success=False, message=f"実行エラー: {e}")


def run_refresh_derived(target: str = "all", force: bool = False) -> CommandResult:
    """refresh-derivedコマンドを実行."""
    if is_command_running("refresh-derived"):
        return CommandResult(
            success=False, message="refresh-derivedは既に実行中である。"
        )

    cmd = [sys.executable, "-m", "jvstable.cli", "refresh-derived", "--target", target]
    if force:
        cmd.append("--force")

    cmd_id = f"refresh-derived_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    started_at = datetime.now().isoformat()

    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(_PROJECT_ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

        with _lock:
            _running_processes[cmd_id] = {
                "type": "refresh-derived",
                "command": " ".join(cmd),
                "process": proc,
                "status": "running",
                "started_at": started_at,
            }

        return CommandResult(
            success=True,
            message=f"refresh-derivedを開始した（ID: {cmd_id}）",
            started_at=started_at,
        )

    except Exception as e:
        logger.exception("refresh-derived実行エラー: %s", e)
        return CommandResult(success=False, message=f"実行エラー: {e}")
