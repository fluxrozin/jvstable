"""マイニングフェーズのローダー（ダンプモード対応）."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import structlog

from jvstable.core.models import ReadAndSaveOptions
from jvstable.infra.database import set_etl_watermark
from jvstable.infra.dump_manager import (
    cleanup_dump,
    is_dump_loaded,
    make_dump_path,
    mark_dump_loaded,
)
from jvstable.infra.dump_reader import is_dump_complete, result_from_dump_file
from jvstable.loaders.mining import (
    flush_missing_race_id_summary as flush_mining_missing,
)
from jvstable.orchestration.metrics import emit_phase_metrics, format_elapsed
from jvstable.orchestration.phase_loaders._config import (
    LoadConfig,
    log_phase_error,
    log_phase_start,
    phase_context,
)
from jvstable.orchestration.progress import (
    get_progress_key,
    load_progress,
    save_progress_run,
)

logger = structlog.get_logger(__name__)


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
    is_resumed = False
    if progress_key in progress_runs:
        last = progress_runs[progress_key].get("last_file_index")
        if isinstance(last, int) and last > 0:
            resume_from_file_index = last
            is_resumed = True

    progress_data = progress_runs.get(progress_key, {})
    existing_dump = progress_data.get("dump_file")

    reuse_dump = (
        existing_dump
        and is_dump_complete(existing_dump)
        and not is_dump_loaded(existing_dump)
    )
    if reuse_dump:
        logger.info("前回ダンプ再利用", dataspec="MING", file=existing_dump)
        dump_path = existing_dump
        dump_result = result_from_dump_file(existing_dump)
    else:
        cleanup_dump(existing_dump)
        dump_path = make_dump_path("MING_mining")

        try:
            dump_result = config.api.start_dump(
                dataspec="MING",
                fromtime=config.race_fromtime,
                option=config.option,
                output_path=dump_path,
            )
            save_progress_run(progress_key, {"dump_file": dump_path})
        except Exception as e:
            logger.warning("ダンプエラー", dataspec="MING", error=str(e))
            cleanup_dump(dump_path)
            flush_mining_missing()
            elapsed = time.monotonic() - started_at
            return emit_phase_metrics(
                "mining", elapsed, config.start_date, config.end_date, {}
            )

    has_read_error = False
    mining_error = False
    is_live = (
        not reuse_dump and dump_result.return_code == 0 and dump_result.read_count > 0
    )
    if dump_result.return_code == 0 and dump_result.read_count > 0:
        with phase_context("mining", dataspec="MING", resumed=is_resumed):
            log_phase_start(
                "mining",
                dataspec="MING",
                files=dump_result.read_count,
                option=config.option,
                resumed=is_resumed,
                resume_file=resume_from_file_index,
            )
            try:
                if config.read_and_save_data:
                    resume_byte_offset_ming: int | None = None
                    prog_mining = progress_runs.get(progress_key, {})
                    if prog_mining:
                        checkpoint = prog_mining.get("checkpoint_byte_offset")
                        if isinstance(checkpoint, int) and checkpoint > 0:
                            resume_byte_offset_ming = checkpoint
                    config.read_and_save_data(
                        ReadAndSaveOptions(
                            readcount=dump_result.read_count,
                            courses=config.courses,
                            phase="mining",
                            current_dataspec="MING",
                            start_date=config.start_date,
                            end_date=config.end_date,
                            resume_from_file_index=resume_from_file_index,
                            resume_byte_offset=resume_byte_offset_ming,
                            progress_key=progress_key,
                            progress_run_info={
                                "start_date": str(config.start_date),
                                "end_date": str(config.end_date),
                                "phase": "mining",
                                "use_setup": config.use_setup,
                            },
                            dump_file=dump_path,
                            tail_mode=is_live,
                            writer_pid=config.api.dump_process_pid if is_live else None,
                        )
                    )
            except Exception:
                mining_error = True
                has_read_error = True
                log_phase_error(
                    "mining", "データ読み込みエラー", dataspec="MING", exc_info=True
                )
            progress_runs = load_progress()
            record_count_by_spec = (
                progress_runs.get(progress_key, {}).get("record_count_by_spec") or {}
            )
            elapsed = time.monotonic() - started_at
            logger.info("フェーズ完了", elapsed=format_elapsed(elapsed))
    else:
        logger.info("該当データなし", dataspec="MING")
    if not mining_error:
        mark_dump_loaded(dump_path)
        cleanup_dump(dump_path)
    else:
        logger.warning("エラーのためダンプ保持(レジューム用)", file=dump_path)

    flush_mining_missing()

    if has_read_error:
        logger.warning("読み込みエラーのためウォーターマーク未更新（次回再取得）")
    else:
        with config.engine.begin() as conn:
            set_etl_watermark(conn, "mining", datetime.now(timezone.utc))
        logger.debug("ウォーターマーク更新完了")

    elapsed = time.monotonic() - started_at
    return emit_phase_metrics(
        "mining",
        elapsed,
        config.start_date,
        config.end_date,
        record_count_by_spec,
    )
