"""init-db コマンド."""

import logging
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

from jvstable.cli._common import add_log_file_handler
from jvstable.infra.database import (
    create_engine_from_env,
    init_database_schema,
    recreate_database,
    seed_code_masters,
)
from jvstable.orchestration.progress import reset_all_progress

logger = logging.getLogger(__name__)

ADMIN_UI_SERVICE = "jvstable-admin-ui"

# ---------------------------------------------------------------------------
# NSSM サービス制御ヘルパー
# ---------------------------------------------------------------------------


def _find_elevator() -> str | None:
    """gsudo または sudo が利用可能なら返す."""
    for cmd in ("gsudo", "sudo"):
        if shutil.which(cmd):
            return cmd
    return None


def _run_nssm(
    *args: str,
    elevator: str | None = None,
) -> subprocess.CompletedProcess[str]:
    """nssm コマンドを実行する。elevator が指定されていれば昇格して実行する."""
    cmd: list[str] = [elevator, "nssm", *args] if elevator else ["nssm", *args]
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )


def _get_service_status() -> str | None:
    """サービスの状態を返す。nssm 未導入またはサービス未登録なら None."""
    if not shutil.which("nssm"):
        return None
    try:
        result = _run_nssm("status", ADMIN_UI_SERVICE)
        status = result.stdout.strip()
        return status if result.returncode == 0 and status else None
    except (subprocess.TimeoutExpired, OSError):
        return None


def _stop_admin_ui() -> bool:
    """admin-ui サービスを停止する。停止したら True、不要/失敗なら False."""
    status = _get_service_status()
    if status is None:
        logger.debug("NSSM 未導入またはサービス未登録のためスキップ")
        return False
    if status != "SERVICE_RUNNING":
        logger.debug("admin-ui は実行中でないためスキップ（%s）", status)
        return False

    # まず直接停止を試みる（管理者権限があれば成功する）
    try:
        result = _run_nssm("stop", ADMIN_UI_SERVICE)
        if result.returncode == 0:
            logger.info("admin-ui サービスを停止した")
            return True
    except (subprocess.TimeoutExpired, OSError):
        pass

    # 権限不足 → gsudo/sudo で昇格リトライ
    elevator = _find_elevator()
    if elevator is None:
        logger.warning(
            "admin-ui の停止に失敗した（管理者権限が必要）。"
            "ログファイルがロック中の場合、アーカイブがスキップされる可能性がある"
        )
        return False

    logger.info("%s 経由で admin-ui サービスを停止しています...", elevator)
    try:
        result = _run_nssm("stop", ADMIN_UI_SERVICE, elevator=elevator)
        if result.returncode == 0:
            logger.info("admin-ui サービスを停止した（%s 経由）", elevator)
            return True
    except (subprocess.TimeoutExpired, OSError):
        pass

    logger.warning(
        "admin-ui の停止に失敗した（手動で停止が必要）: %s",
        result.stderr.strip() or result.stdout.strip(),
    )
    return False


def _start_admin_ui() -> None:
    """admin-ui サービスを再開する."""
    try:
        result = _run_nssm("start", ADMIN_UI_SERVICE)
        if result.returncode == 0:
            logger.info("admin-ui サービスを再開した")
            return
    except (subprocess.TimeoutExpired, OSError):
        pass

    # 直接起動に失敗 → 昇格リトライ
    elevator = _find_elevator()
    if elevator:
        try:
            result = _run_nssm("start", ADMIN_UI_SERVICE, elevator=elevator)
            if result.returncode == 0:
                logger.info("admin-ui サービスを再開した（%s 経由）", elevator)
                return
        except (subprocess.TimeoutExpired, OSError):
            pass

    logger.warning("admin-ui の再開に失敗した（手動で開始が必要）")


# ---------------------------------------------------------------------------
# ログハンドラの一時切り離し / 再接続
# ---------------------------------------------------------------------------


def _detach_file_handlers() -> int:
    """ルートロガーの FileHandler をすべて切り離して閉じる.

    アーカイブ時に Windows のファイルロックを解放するために使用する。

    Returns:
        切り離したハンドラの件数。
    """
    root = logging.getLogger()
    detached = 0
    for h in list(root.handlers):
        if isinstance(h, logging.FileHandler):
            h.close()
            root.removeHandler(h)
            detached += 1
    return detached


def _reattach_log_file_handler() -> None:
    """既定のログファイルに FileHandler を再追加する."""
    add_log_file_handler(None)


# ---------------------------------------------------------------------------
# ログアーカイブ
# ---------------------------------------------------------------------------


def _archive_logs(log_dir: Path) -> dict[str, int]:
    """logs/ 内の .log ファイルを整理する.

    - ``test_`` プレフィックスのファイルは削除する（テスト生成物）。
    - それ以外は ``logs/archive/`` にタイムスタンプ付きで移動する。

    Returns:
        ``{"archived": N, "deleted": M}``
    """
    result = {"archived": 0, "deleted": 0}
    if not log_dir.exists():
        return result

    log_files = list(log_dir.glob("*.log"))
    if not log_files:
        return result

    archive_dir = log_dir / "archive"
    suffix = datetime.now().strftime("%Y%m%d_%H%M%S")
    for log_path in log_files:
        try:
            if log_path.name.startswith("test_"):
                log_path.unlink()
                result["deleted"] += 1
            else:
                archive_dir.mkdir(exist_ok=True)
                log_path.rename(
                    archive_dir / f"{log_path.stem}_{suffix}{log_path.suffix}"
                )
                result["archived"] += 1
        except OSError:
            logger.debug("ログファイルの処理をスキップ（ロック中）: %s", log_path.name)
    return result


# ---------------------------------------------------------------------------
# init-db 本体
# ---------------------------------------------------------------------------


def _confirm_destructive_action(*, recreate_database_flag: bool) -> bool:
    """破壊的操作の確認プロンプトを表示する.

    Returns:
        ユーザーが承認したら True、拒否したら False。
    """
    if recreate_database_flag:
        msg = (
            "データベースを DROP して再作成する。"
            "既存のテーブル・データはすべて削除される。"
        )
    else:
        msg = (
            "public スキーマ内の MV/VIEW/TABLE を DROP して再作成する。"
            "既存のデータはすべて削除される。"
        )
    print(f"\n⚠ {msg}")
    try:
        answer = input("続行する？ [y/N]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    return answer in ("y", "yes")


def init_db(
    log_file: str | None = None,
    seed_code_masters_flag: bool = True,
    *,
    recreate_database_flag: bool = True,
    skip_confirm: bool = False,
) -> None:
    """データベーススキーマを初期化.

    デフォルトでは DROP DATABASE + CREATE DATABASE で DB を再作成してから init.sql を実行する（高速）。
    DROP/CREATE には DB 作成権限が必要。対象 DB への他接続は切断される。
    --no-recreate-database を付けると、DB はそのままで public 内の MV/VIEW/TABLE を DROP してから init.sql を実行する（権限が無い場合や他接続を切らずに済ませたい場合に使用）。

    デフォルトでスキーマ初期化後に code_masters のシードを投入する。--no-seed-code-masters で投入しない。
    --yes (-y) で確認プロンプトをスキップする。
    """
    if not skip_confirm:
        if not _confirm_destructive_action(
            recreate_database_flag=recreate_database_flag,
        ):
            print("中止した。")
            return

    add_log_file_handler(log_file)

    # admin-ui サービスを停止（ログファイルのロック解放）
    stopped_admin_ui = _stop_admin_ui()

    try:
        _init_db_core(
            seed_code_masters_flag=seed_code_masters_flag,
            recreate_database_flag=recreate_database_flag,
        )
    finally:
        # init-db が失敗しても必ず再開する
        if stopped_admin_ui:
            _start_admin_ui()


def _init_db_core(
    *,
    seed_code_masters_flag: bool,
    recreate_database_flag: bool,
) -> None:
    """init-db の本体処理."""
    logger.info(
        "データベーススキーマを初期化しています（既存テーブル・データを削除して再作成）..."
    )
    t0 = time.monotonic()
    if recreate_database_flag:
        logger.info(
            "データベースを再作成しています（DROP DATABASE + CREATE DATABASE）..."
        )
        recreate_database()
        engine = create_engine_from_env()
        init_database_schema(engine, reset_data=False)
    else:
        engine = create_engine_from_env()
        init_database_schema(engine, reset_data=True)
    logger.info(
        "データベーススキーマの初期化が完了しました（%.1f 秒）", time.monotonic() - t0
    )

    # DB を再構築したので進捗ファイルもリセットする
    cleared = reset_all_progress()
    if cleared:
        logger.info("load-data 進捗ファイルをリセットした（%d 件）", cleared)

    # 古いダンプファイルを削除する
    dump_dir = Path("data") / "dump"
    if dump_dir.exists():
        try:
            shutil.rmtree(dump_dir)
            logger.info("ダンプディレクトリを削除した: %s", dump_dir)
        except OSError as exc:
            logger.warning(
                "ダンプディレクトリの削除に失敗した（手動削除が必要）: %s (%s)",
                dump_dir,
                exc,
            )

    # ログファイルを整理する（test_ は削除、それ以外はアーカイブ）
    # init-db 自身の FileHandler が jvstable.log をロックしているため、
    # アーカイブ前に一時的に外し、完了後に再追加する
    log_dir = Path("logs")
    detached = _detach_file_handlers()
    try:
        log_result = _archive_logs(log_dir)
    finally:
        _reattach_log_file_handler()
    if log_result["archived"] or log_result["deleted"]:
        parts: list[str] = []
        if log_result["archived"]:
            parts.append(
                f"アーカイブ {log_result['archived']} 件 → {log_dir / 'archive'}"
            )
        if log_result["deleted"]:
            parts.append(f"削除 {log_result['deleted']} 件")
        logger.info("ログファイルを整理した（%s）", "、".join(parts))
    elif detached:
        logger.debug("ログファイルハンドラを %d 件 再接続した", detached)

    if seed_code_masters_flag:
        logger.info("code_masters シードを投入しています...")
        t1 = time.monotonic()
        seed_code_masters(engine)
        logger.info(
            "code_masters シードの投入が完了しました（%.1f 秒）", time.monotonic() - t1
        )
