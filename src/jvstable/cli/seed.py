"""seed/apply 系コマンド（seed-code-masters, refresh-pedigree, apply-views, apply-indexes, refresh-statistics）."""

import logging
from pathlib import Path

from jvstable.cli._common import PROJECT_ROOT, add_log_file_handler
from jvstable.core.database import (
    create_engine_from_env,
    refresh_all_statistics,
    refresh_pedigree_closure,
    run_sql_file,
    seed_code_masters,
)

logger = logging.getLogger(__name__)


def seed_code_masters_cmd(log_file: str | None = None) -> None:
    """code_masters テーブルにシードデータを投入する（冪等）。"""
    add_log_file_handler(log_file)
    logger.info("code_masters シードを投入しています...")
    engine = create_engine_from_env()
    seed_code_masters(engine)
    logger.info("code_masters シードの投入が完了しました")


def refresh_pedigree_cmd(log_file: str | None = None) -> None:
    """pedigree_closure テーブルを再構築する（horses の sire_cd / dam_cd から5代まで閉包を生成）。"""
    add_log_file_handler(log_file)
    logger.info("pedigree_closure を再構築しています...")
    engine = create_engine_from_env()
    refresh_pedigree_closure(engine)
    logger.info("pedigree_closure の再構築が完了しました")


def apply_views_cmd(
    log_file: str | None = None,
    file_path: str | Path | None = None,
) -> None:
    """views.sql を実行し、分析用ビュー・統計マテリアライズドビューを作成または更新する。"""
    add_log_file_handler(log_file)
    path = (
        file_path if file_path is not None else PROJECT_ROOT / "schemas" / "views.sql"
    )
    logger.info("ビューを適用しています: %s", path)
    engine = create_engine_from_env()
    run_sql_file(engine, path)
    logger.info("ビューの適用が完了しました")


def apply_indexes_cmd(
    log_file: str | None = None,
    file_path: str | Path | None = None,
) -> None:
    """indexes.sql を実行し、検索用インデックスを作成する。"""
    add_log_file_handler(log_file)
    path = (
        file_path if file_path is not None else PROJECT_ROOT / "schemas" / "indexes.sql"
    )
    logger.info("インデックスを適用しています: %s", path)
    engine = create_engine_from_env()
    run_sql_file(engine, path)
    logger.info("インデックスの適用が完了しました")


def refresh_statistics_cmd(log_file: str | None = None) -> None:
    """統計マテリアライズドビュー（mv_horse_statistics 等）を一括更新する。"""
    add_log_file_handler(log_file)
    logger.info("統計マテリアライズドビューを更新しています...")
    engine = create_engine_from_env()
    refresh_all_statistics(engine)
    logger.info("統計マテリアライズドビューの更新が完了しました")
