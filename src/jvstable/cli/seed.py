"""seed/apply 系コマンド（seed-code-masters, refresh-pedigree, apply-views, apply-indexes, refresh-statistics, refresh-derived）."""

import logging
from pathlib import Path

from jvstable.cli._common import PROJECT_ROOT, add_log_file_handler
from jvstable.infra.database import (
    create_engine_from_env,
    refresh_all_statistics,
    refresh_jockey_transfers,
    refresh_pedigree_closure,
    refresh_training_record_race_ids,
    run_indexes_with_progress,
    run_sql_file,
    seed_code_masters,
)
from jvstable.orchestration.derived_columns import (
    DerivedColumnTarget,
    update_derived_column,
)

logger = logging.getLogger(__name__)


def seed_code_masters_cmd(log_file: str | None = None) -> None:
    """code_masters テーブルにシードデータを投入する（冪等）。"""
    add_log_file_handler(log_file)
    logger.info("code_masters シードを投入しています...")
    engine = create_engine_from_env()
    seed_code_masters(engine)
    logger.info("code_masters シードの投入が完了しました")


def refresh_pedigree_cmd(
    log_file: str | None = None,
    generations: int = 4,
) -> None:
    """pedigree_closure テーブルを再構築する（horses の sire_cd / dam_cd から指定世代まで閉包を生成）。"""
    add_log_file_handler(log_file)
    engine = create_engine_from_env()
    refresh_pedigree_closure(engine, generations=generations)


def refresh_jockey_transfers_cmd(log_file: str | None = None) -> None:
    """jockey_transfers テーブルを再構築する（race_entries から騎手所属期間を推定）。"""
    add_log_file_handler(log_file)
    engine = create_engine_from_env()
    refresh_jockey_transfers(engine)


def refresh_training_record_race_ids_cmd(log_file: str | None = None) -> None:
    """training_records.race_id を推定で更新する（調教日以降のその馬の最初の出走を対応付け）。"""
    add_log_file_handler(log_file)
    engine = create_engine_from_env()
    refresh_training_record_race_ids(engine)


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
    """indexes.sql を実行し、検索用インデックスを作成する。テーブルごとに進捗を表示する。"""
    add_log_file_handler(log_file)
    path = (
        file_path if file_path is not None else PROJECT_ROOT / "schemas" / "indexes.sql"
    )
    logger.info("インデックスを適用しています: %s", path)
    engine = create_engine_from_env()
    result = run_indexes_with_progress(engine, path)
    logger.info(
        "インデックスの適用が完了しました (%d テーブル, %d インデックス, %s)",
        result["tables"],
        result["indexes"],
        result["elapsed_formatted"],
    )


def refresh_statistics_cmd(log_file: str | None = None) -> None:
    """統計マテリアライズドビュー（mv_horse_statistics 等）を一括更新する。"""
    add_log_file_handler(log_file)
    logger.info("統計マテリアライズドビューを更新しています...")
    engine = create_engine_from_env()
    refresh_all_statistics(engine)
    logger.info("統計マテリアライズドビューの更新が完了しました")


def refresh_derived_cmd(
    log_file: str | None = None,
    target: DerivedColumnTarget = "all",
    force: bool = False,
) -> None:
    """派生カラム（interval_days, post_pace_position_4c_ratio, post_speed_figure）を更新する。"""
    add_log_file_handler(log_file)
    mode = "強制再計算" if force else "未計算分のみ"
    logger.info("派生カラムを更新しています（対象: %s, モード: %s）", target, mode)
    engine = create_engine_from_env()
    results = update_derived_column(engine, target, force=force)
    total = sum(results.values())
    for col, count in results.items():
        logger.info("  %s: %s 件更新", col, count)
    logger.info("派生カラムの更新が完了しました（合計 %s 件）", total)
