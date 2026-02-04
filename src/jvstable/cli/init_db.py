"""init-db コマンド."""

import logging

from jvstable.cli._common import add_log_file_handler
from jvstable.infra.database import (
    create_engine_from_env,
    init_database_schema,
    seed_code_masters,
)

logger = logging.getLogger(__name__)


def init_db(
    log_file: str | None = None,
    seed_code_masters_flag: bool = True,
) -> None:
    """データベーススキーマを初期化.

    常に既存テーブル・ビュー・マテリアライズドビューを DROP してから init.sql を再実行する（完全初期化。既存データは消える）。
    デフォルトでスキーマ初期化後に code_masters のシードを投入する。--no-seed-code-masters を付けると投入しない。
    """
    add_log_file_handler(log_file)
    logger.info(
        "データベーススキーマを初期化しています（既存テーブル・データを削除して再作成）..."
    )
    engine = create_engine_from_env()
    init_database_schema(engine, reset_data=True)
    logger.info("データベーススキーマの初期化が完了しました")
    if seed_code_masters_flag:
        logger.info("code_masters シードを投入しています...")
        seed_code_masters(engine)
        logger.info("code_masters シードの投入が完了しました")
