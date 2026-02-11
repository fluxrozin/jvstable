"""init-db コマンド."""

import logging
import time

from jvstable.cli._common import add_log_file_handler
from jvstable.infra.database import (
    create_engine_from_env,
    init_database_schema,
    recreate_database,
    seed_code_masters,
)
from jvstable.orchestration.progress import reset_all_progress

logger = logging.getLogger(__name__)


def init_db(
    log_file: str | None = None,
    seed_code_masters_flag: bool = True,
    *,
    recreate_database_flag: bool = True,
) -> None:
    """データベーススキーマを初期化.

    デフォルトでは DROP DATABASE + CREATE DATABASE で DB を再作成してから init.sql を実行する（高速）。
    DROP/CREATE には DB 作成権限が必要。対象 DB への他接続は切断される。
    --no-recreate-database を付けると、DB はそのままで public 内の MV/VIEW/TABLE を DROP してから init.sql を実行する（権限が無い場合や他接続を切らずに済ませたい場合に使用）。

    デフォルトでスキーマ初期化後に code_masters のシードを投入する。--no-seed-code-masters で投入しない。
    """
    add_log_file_handler(log_file)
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

    if seed_code_masters_flag:
        logger.info("code_masters シードを投入しています...")
        t1 = time.monotonic()
        seed_code_masters(engine)
        logger.info(
            "code_masters シードの投入が完了しました（%.1f 秒）", time.monotonic() - t1
        )
