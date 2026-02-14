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

import psutil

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


def get_running_commands(*, unique_only: bool = True) -> dict[str, dict[str, Any]]:
    """実行中のコマンド一覧を取得.

    UIから起動したプロセス（メモリ管理）とCLIから起動したプロセス（OS検索）の両方を返す。

    Args:
        unique_only: Trueの場合、同じコマンドタイプは1つだけ表示。
                     Falseの場合、すべてのプロセスを表示。
    """
    result: dict[str, dict[str, Any]] = {}

    # 1. UIから起動したプロセス（メモリ管理）
    with _lock:
        for cmd_id, info in _running_processes.items():
            proc = info.get("process")
            if proc and proc.poll() is not None:
                info["status"] = "completed"
                info["return_code"] = proc.returncode
                info["completed_at"] = datetime.now().isoformat()
            result[cmd_id] = {**info, "source": "ui"}

    # 2. CLIから起動したプロセス（OS検索）
    cli_processes = _find_jvstable_processes(unique_only=unique_only)
    for proc_info in cli_processes:
        pid = proc_info["pid"]
        # UIから起動したプロセスと重複しないようにチェック
        is_ui_process = any(
            info.get("process") and info["process"].pid == pid
            for info in _running_processes.values()
        )
        if not is_ui_process:
            cmd_id = f"cli_{pid}"
            result[cmd_id] = {
                "type": proc_info["type"],
                "command": proc_info["command"],
                "status": "running",
                "started_at": proc_info["started_at"],
                "source": "cli",
                "pid": pid,
            }

    return result


def get_running_count_fast() -> int:
    """実行中コマンド数を高速に取得（メモリ内のみ、OSプロセス検索なし）.

    ミドルウェアでのバッジ表示用。OSプロセス検索を行わないため高速。
    """
    count = 0
    with _lock:
        for info in _running_processes.values():
            proc = info.get("process")
            if proc and proc.poll() is None and info.get("status") == "running":
                count += 1
    return count


def _find_jvstable_processes(*, unique_only: bool = True) -> list[dict[str, Any]]:
    """OSプロセスからjvstableコマンドを検索.

    Args:
        unique_only: Trueの場合、同じコマンドタイプは1つだけ返す。
                     Falseの場合、すべてのプロセスを返す。

    Returns:
        検出されたプロセス情報のリスト
    """
    # 検出対象のコマンドタイプ
    command_types = {
        "realtime": "realtime",
        "load-data": "load-data",
        "check-stubs": "check-stubs",
        "check-integrity": "check-integrity",
        "refresh-statistics": "refresh-statistics",
        "refresh-derived": "refresh-derived",
        "refresh-pedigree": "refresh-pedigree",
        "refresh-training-race-ids": "refresh-training-race-ids",
        "seed-code-masters": "seed-code-masters",
        "seed-courses": "seed-courses",
        "link-postponed": "link-postponed",
        "scrape": "scrape",
    }

    results: list[dict[str, Any]] = []
    # コマンドタイプごとに最初に見つかったプロセスのみを保持（unique_only時）
    found_types: set[str] = set()

    for proc in psutil.process_iter(["pid", "cmdline", "create_time", "name"]):
        try:
            cmdline = proc.info["cmdline"] or []
            if not cmdline:
                continue

            cmd_str = " ".join(cmdline)
            proc_name = (proc.info.get("name") or "").lower()

            # jvstable CLI コマンドを検出
            # パターン: python -m jvstable.cli <command>
            # Pythonプロセスのみを対象（uv等の親プロセスを除外）
            if "jvstable.cli" not in cmd_str:
                continue

            # Pythonプロセスのみを対象
            if not (proc_name.startswith("python") or "python" in cmdline[0].lower()):
                continue

            # コマンドタイプを特定
            detected_type = None
            for keyword, cmd_type in command_types.items():
                if keyword in cmd_str:
                    detected_type = cmd_type
                    break

            # night タスク判別: load-data で night.log を使用している場合
            if detected_type == "load-data" and "night.log" in cmd_str:
                detected_type = "night (load-data)"

            if detected_type:
                # unique_onlyモードで同じコマンドタイプが既にある場合はスキップ
                if unique_only and detected_type in found_types:
                    continue

                create_time = proc.info.get("create_time")
                started_at = (
                    datetime.fromtimestamp(create_time).isoformat()
                    if create_time
                    else None
                )

                results.append(
                    {
                        "pid": proc.info["pid"],
                        "type": detected_type,
                        "command": cmd_str,
                        "started_at": started_at,
                    }
                )
                found_types.add(detected_type)

        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            # プロセスが終了した、またはアクセス権限がない場合はスキップ
            pass

    return results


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


def _run_simple_command(command_name: str) -> CommandResult:
    """引数なしの単純なCLIコマンドを実行する汎用ランナー.

    Args:
        command_name: CLIサブコマンド名（例: "seed-courses"）

    Returns:
        コマンド実行結果
    """
    if is_command_running(command_name):
        return CommandResult(
            success=False, message=f"{command_name}は既に実行中である。"
        )

    cmd = [sys.executable, "-m", "jvstable.cli", command_name]
    cmd_id = f"{command_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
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
                "type": command_name,
                "command": " ".join(cmd),
                "process": proc,
                "status": "running",
                "started_at": started_at,
            }

        return CommandResult(
            success=True,
            message=f"{command_name}を開始した（ID: {cmd_id}）",
            started_at=started_at,
        )

    except Exception as e:
        logger.exception("%s実行エラー: %s", command_name, e)
        return CommandResult(success=False, message=f"実行エラー: {e}")


def run_seed_courses() -> CommandResult:
    """seed-coursesコマンドを実行."""
    return _run_simple_command("seed-courses")


def run_refresh_training_race_ids() -> CommandResult:
    """refresh-training-race-idsコマンドを実行."""
    return _run_simple_command("refresh-training-race-ids")


def run_link_postponed() -> CommandResult:
    """link-postponedコマンドを実行."""
    return _run_simple_command("link-postponed")


def run_refresh_pedigree(generations: int = 4) -> CommandResult:
    """refresh-pedigreeコマンドを実行."""
    if is_command_running("refresh-pedigree"):
        return CommandResult(
            success=False, message="refresh-pedigreeは既に実行中である。"
        )

    cmd = [
        sys.executable,
        "-m",
        "jvstable.cli",
        "refresh-pedigree",
        str(generations),
    ]
    cmd_id = f"refresh-pedigree_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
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
                "type": "refresh-pedigree",
                "command": " ".join(cmd),
                "process": proc,
                "status": "running",
                "started_at": started_at,
            }

        return CommandResult(
            success=True,
            message=f"refresh-pedigreeを開始した（ID: {cmd_id}）",
            started_at=started_at,
        )

    except Exception as e:
        logger.exception("refresh-pedigree実行エラー: %s", e)
        return CommandResult(success=False, message=f"実行エラー: {e}")


def run_seed_code_masters() -> CommandResult:
    """seed-code-mastersコマンドを実行."""
    return _run_simple_command("seed-code-masters")


def run_apply_views() -> CommandResult:
    """apply-viewsコマンドを実行."""
    return _run_simple_command("apply-views")


def run_apply_indexes() -> CommandResult:
    """apply-indexesコマンドを実行."""
    return _run_simple_command("apply-indexes")


def run_check_integrity(
    start_date: str | None = None,
    end_date: str | None = None,
) -> CommandResult:
    """check-integrityコマンドを実行.

    Args:
        start_date: 期間別サマリの開始日（YYYY-MM-DD、オプション）
        end_date: 期間別サマリの終了日（YYYY-MM-DD、オプション）

    Returns:
        コマンド実行結果
    """
    if is_command_running("check-integrity"):
        return CommandResult(
            success=False, message="check-integrityは既に実行中である。"
        )

    cmd = [sys.executable, "-m", "jvstable.cli", "check-integrity"]
    if start_date:
        cmd.extend(["--start-date", start_date])
    if end_date:
        cmd.extend(["--end-date", end_date])

    cmd_id = f"check-integrity_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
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
                "type": "check-integrity",
                "command": " ".join(cmd),
                "process": proc,
                "status": "running",
                "started_at": started_at,
            }

        return CommandResult(
            success=True,
            message=f"check-integrityを開始した（ID: {cmd_id}）",
            started_at=started_at,
        )

    except Exception as e:
        logger.exception("check-integrity実行エラー: %s", e)
        return CommandResult(success=False, message=f"実行エラー: {e}")


def run_build_jvlink_bridge() -> CommandResult:
    """jvlink-bridgeを一括ビルド（Debug + Release/publish）."""
    if is_command_running("build-jvlink-bridge"):
        return CommandResult(
            success=False, message="jvlink-bridgeビルドは既に実行中である。"
        )

    # dotnet build + publish を順次実行
    # publish は -o で jvlink-bridge/publish に出力する
    # (デフォルトの bin/Release/.../publish は Dropbox がロックする場合がある)
    cmd_str = (
        "dotnet build jvlink-bridge -c Debug"
        " && dotnet publish jvlink-bridge -c Release -o jvlink-bridge/publish"
    )
    cmd_id = f"build-jvlink-bridge_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    started_at = datetime.now().isoformat()

    try:
        proc = subprocess.Popen(
            cmd_str,
            shell=True,
            cwd=str(_PROJECT_ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

        with _lock:
            _running_processes[cmd_id] = {
                "type": "build-jvlink-bridge",
                "command": cmd_str,
                "process": proc,
                "status": "running",
                "started_at": started_at,
            }

        return CommandResult(
            success=True,
            message=f"jvlink-bridgeビルドを開始した（ID: {cmd_id}）",
            started_at=started_at,
        )

    except Exception as e:
        logger.exception("jvlink-bridgeビルドエラー: %s", e)
        return CommandResult(success=False, message=f"実行エラー: {e}")
