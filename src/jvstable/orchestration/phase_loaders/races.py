"""レースフェーズのローダー."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

import structlog

from jvstable.core.models import ReadAndSaveOptions
from jvstable.infra.database import set_etl_watermark
from jvstable.loaders.courses import update_courses_manual_columns
from jvstable.loaders.races import clear_name_caches
from jvstable.orchestration.metrics import emit_phase_metrics, format_elapsed
from jvstable.orchestration.phase_loaders._config import (
    LoadConfig,
    log_phase_error,
    log_phase_start,
    phase_context,
)
from jvstable.orchestration.progress import get_progress_key, load_progress

_COURSES_MANUAL_CSV = (
    Path(__file__).resolve().parents[4] / "schemas" / "seeds" / "courses_manual.csv"
)

logger = structlog.get_logger(__name__)


def load_races_phase(
    config: LoadConfig,
    started_at: float,
    readcount: int,
    downloadcount: int,
    lastfiletimestamp: str,
) -> Dict[str, Any]:
    """レースフェーズ（RA/SE）を実行する.

    Args:
        config: ロード設定
        started_at: 処理開始時刻（time.monotonic()）
        readcount: 読み込み予定ファイル数
        downloadcount: ダウンロードが必要なファイル数
        lastfiletimestamp: 最終タイムスタンプ

    Returns:
        フェーズ完了時のメトリクス辞書
    """
    if not config.dump_file and downloadcount > 0 and config.wait_for_download:
        config.wait_for_download(downloadcount)

    progress_key = get_progress_key(
        config.start_date, config.end_date, phase="races", use_setup=config.use_setup
    )
    progress_runs = load_progress()
    resume_from_file_index: Optional[int] = None
    resume_byte_offset: Optional[int] = None
    is_resumed = False
    if progress_key in progress_runs:
        prog_data = progress_runs[progress_key]
        last = prog_data.get("last_file_index")
        if isinstance(last, int) and last > 0:
            resume_from_file_index = last
            is_resumed = True
        checkpoint = prog_data.get("checkpoint_byte_offset")
        if isinstance(checkpoint, int) and checkpoint > 0:
            resume_byte_offset = checkpoint

    clear_name_caches()

    has_read_error = False
    with phase_context("races", dataspec="RACE", resumed=is_resumed):
        log_phase_start(
            "races",
            dataspec="RACE",
            files=readcount,
            option=config.option,
            resumed=is_resumed,
            resume_file=resume_from_file_index,
        )
        try:
            if config.read_and_save_data:
                config.read_and_save_data(
                    ReadAndSaveOptions(
                        readcount=readcount,
                        courses=config.courses,
                        phase="races",
                        current_dataspec="RACE",
                        start_date=config.start_date,
                        end_date=config.end_date,
                        resume_from_file_index=resume_from_file_index,
                        resume_byte_offset=resume_byte_offset,
                        progress_key=progress_key,
                        progress_run_info={
                            "start_date": str(config.start_date),
                            "end_date": str(config.end_date),
                            "phase": "races",
                            "use_setup": config.use_setup,
                        },
                        dump_file=config.dump_file,
                        tail_mode=config.tail_mode,
                        writer_pid=config.writer_pid,
                    )
                )
        except Exception:
            has_read_error = True
            log_phase_error(
                "races", "データ読み込みエラー", dataspec="RACE", exc_info=True
            )

        elapsed = time.monotonic() - started_at
        logger.info("RACE読み込み完了", elapsed=format_elapsed(elapsed))

    if not config.dump_file:
        try:
            config.api.jv_close()
        except Exception as e:
            logger.debug("JVClose(補助ストリーム取得前)", error=str(e))

    logger.info("補助ストリーム取得開始: COMM/SLOP/WOOD/YSCH")
    if config.load_auxiliary_streams:
        config.load_auxiliary_streams(
            config.race_fromtime, config.option, start_date=config.start_date
        )

    elapsed = time.monotonic() - started_at
    logger.info("フェーズ完了", elapsed=format_elapsed(elapsed))

    if _COURSES_MANUAL_CSV.exists():
        try:
            updated = update_courses_manual_columns(config.engine, _COURSES_MANUAL_CSV)
            logger.info("コース手入力データ反映", updated=updated)
        except Exception:
            logger.warning("コース手入力データの反映に失敗（続行する）", exc_info=True)
    else:
        logger.debug("コース手入力CSV未検出→スキップ", path=str(_COURSES_MANUAL_CSV))

    if has_read_error:
        logger.warning("読み込みエラーのためウォーターマーク未更新（次回再取得）")
    else:
        with config.engine.begin() as conn:
            set_etl_watermark(conn, "races", datetime.now(timezone.utc))
        logger.debug("ウォーターマーク更新完了")

    progress_runs = load_progress()
    record_count_by_spec: Dict[str, int] = (
        progress_runs.get(progress_key, {}).get("record_count_by_spec") or {}
    )
    metrics = emit_phase_metrics(
        "races",
        elapsed,
        config.start_date,
        config.end_date,
        record_count_by_spec,
    )
    if has_read_error:
        metrics["has_read_error"] = True
    return metrics
