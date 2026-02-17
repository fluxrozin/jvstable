"""マイニングフェーズのローダー（ダンプモード対応）."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from jvstable.core.models import ReadAndSaveOptions
from jvstable.infra.database import set_etl_watermark
from jvstable.infra.dump_manager import cleanup_dump, make_dump_path
from jvstable.infra.dump_reader import is_dump_complete, result_from_dump_file
from jvstable.loaders.mining import (
    flush_missing_race_id_summary as flush_mining_missing,
)
from jvstable.orchestration.metrics import emit_phase_metrics, format_elapsed
from jvstable.orchestration.phase_loaders._config import LoadConfig
from jvstable.orchestration.progress import (
    get_progress_key,
    load_progress,
    save_progress_run,
)

logger = logging.getLogger(__name__)


def load_mining_phase(
    config: LoadConfig,
    started_at: float,
) -> Dict[str, Any]:
    """マイニングフェーズ（DM/TM）を実行する（ダンプモード）.

    Args:
        config: ロード設定
        started_at: 処理開始時刻（time.monotonic()）

    Returns:
        フェーズ完了時のメトリクス辞書
    """
    record_count_by_spec: Dict[str, int] = {}

    progress_key = get_progress_key(
        config.start_date, config.end_date, phase="mining", use_setup=config.use_setup
    )
    progress_runs = load_progress()
    resume_from_file_index: Optional[int] = None
    if progress_key in progress_runs:
        last = progress_runs[progress_key].get("last_file_index")
        if isinstance(last, int) and last > 0:
            resume_from_file_index = last
            logger.info(
                "レジューム(phase=mining): ファイル %s から再開（前回 %s ファイルまで処理済み）",
                last,
                last,
            )

    # ダンプモード: MING ストリームをダンプ（ダンプファイル再利用対応）
    progress_data = progress_runs.get(progress_key, {})
    existing_dump = progress_data.get("dump_file")

    if existing_dump and is_dump_complete(existing_dump):
        logger.info("前回のダンプファイルを再利用: %s (データ種別=MING)", existing_dump)
        dump_path = existing_dump
        dump_result = result_from_dump_file(existing_dump)
    else:
        cleanup_dump(existing_dump)
        dump_path = make_dump_path("MING_mining")

        try:
            dump_result = config.api.dump_data(
                dataspec="MING",
                fromtime=config.race_fromtime,
                option=config.option,
                output_path=dump_path,
            )
            # ダンプ成功 → パスを進捗に保存
            save_progress_run(progress_key, {"dump_file": dump_path})
        except Exception as e:
            logger.warning("ダンプエラー(phase=mining, データ種別=MING): %s", e)
            cleanup_dump(dump_path)
            flush_mining_missing()
            elapsed = time.monotonic() - started_at
            return emit_phase_metrics(
                "mining", elapsed, config.start_date, config.end_date, {}
            )

    has_read_error = False
    if dump_result.return_code == 0 and dump_result.read_count > 0:
        logger.info(
            "取得・処理開始: データ種別=MING, option=%s, ファイル数=%s",
            config.option,
            dump_result.read_count,
        )
        logger.info(
            "  → レコード種別 DM/TM → dm_mining_predictions/tm_mining_predictions"
        )
        try:
            if config.read_and_save_data:
                config.read_and_save_data(
                    ReadAndSaveOptions(
                        readcount=dump_result.read_count,
                        courses=config.courses,
                        phase="mining",
                        current_dataspec="MING",
                        start_date=config.start_date,
                        end_date=config.end_date,
                        resume_from_file_index=resume_from_file_index,
                        progress_key=progress_key,
                        progress_run_info={
                            "start_date": str(config.start_date),
                            "end_date": str(config.end_date),
                            "phase": "mining",
                            "use_setup": config.use_setup,
                        },
                        dump_file=dump_path,
                    )
                )
        except Exception:
            has_read_error = True
            logger.error(
                "データ読み込みエラーが発生しました(phase=mining, データ種別=MING)",
                exc_info=True,
            )
        progress_runs = load_progress()
        record_count_by_spec = (
            progress_runs.get(progress_key, {}).get("record_count_by_spec") or {}
        )
        elapsed = time.monotonic() - started_at
        logger.info(
            "データ取得完了(phase=mining, データ種別=MING): 処理時間 %s",
            format_elapsed(elapsed),
        )
    else:
        logger.info("該当するデータがありません(phase=mining)")
    cleanup_dump(dump_path)

    flush_mining_missing()

    # 読み込みエラーが発生した場合はウォーターマークを更新しない
    if has_read_error:
        logger.warning(
            "読み込みエラーが発生したため etl_watermarks(phase=mining) を更新しない"
            "（次回実行時に再取得される）"
        )
    else:
        with config.engine.begin() as conn:
            set_etl_watermark(conn, "mining", datetime.now(timezone.utc))
        logger.debug("etl_watermarks(phase=mining)を更新しました")

    elapsed = time.monotonic() - started_at
    return emit_phase_metrics(
        "mining",
        elapsed,
        config.start_date,
        config.end_date,
        record_count_by_spec,
    )
