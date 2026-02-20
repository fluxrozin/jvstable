"""オッズフェーズのローダー."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import structlog
from sqlalchemy import text

from jvstable.core.models import ReadAndSaveOptions
from jvstable.infra.database import set_etl_watermark
from jvstable.loaders.odds import flush_missing_race_id_summary
from jvstable.orchestration.metrics import emit_phase_metrics, format_elapsed
from jvstable.orchestration.phase_loaders._config import (
    LoadConfig,
    log_phase_error,
    log_phase_start,
    phase_context,
)
from jvstable.orchestration.progress import get_progress_key, load_progress

logger = structlog.get_logger(__name__)


def load_odds_phase(
    config: LoadConfig,
    started_at: float,
    readcount: int,
    downloadcount: int,
    lastfiletimestamp: str,
) -> Dict[str, Any]:
    """オッズフェーズ（O1〜O4, HR, H1）を実行する.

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

    with config.engine.connect() as conn:
        race_count = conn.execute(
            text(
                "SELECT COUNT(*) FROM races WHERE race_date >= :start AND race_date <= :end"
            ),
            {"start": config.start_date, "end": config.end_date},
        ).scalar()
        total_races = conn.execute(
            text("SELECT COUNT(*) FROM races"),
        ).scalar()

    if race_count == 0:
        logger.warning(
            "指定期間にレースが0件",
            start=str(config.start_date),
            end=str(config.end_date),
        )
        logger.warning(
            "先に同じ期間で --phase races を実行してから --phase odds を実行すること"
        )
        if total_races and total_races > 0:
            logger.warning("races全期間件数", total=total_races)

    progress_key = get_progress_key(
        config.start_date, config.end_date, phase="odds", use_setup=config.use_setup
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

    has_read_error = False
    with phase_context("odds", dataspec="RACE", resumed=is_resumed):
        log_phase_start(
            "odds",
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
                        phase="odds",
                        current_dataspec="RACE",
                        resume_from_file_index=resume_from_file_index,
                        resume_byte_offset=resume_byte_offset,
                        progress_key=progress_key,
                        progress_run_info={
                            "start_date": str(config.start_date),
                            "end_date": str(config.end_date),
                            "phase": "odds",
                            "use_setup": config.use_setup,
                        },
                        option=config.option,
                        dump_file=config.dump_file,
                        tail_mode=config.tail_mode,
                        writer_pid=config.writer_pid,
                    )
                )
        except Exception:
            has_read_error = True
            log_phase_error(
                "odds", "データ読み込みエラー", dataspec="RACE", exc_info=True
            )

    flush_missing_race_id_summary()

    elapsed = time.monotonic() - started_at
    logger.info("フェーズ完了", elapsed=format_elapsed(elapsed))

    if has_read_error:
        logger.warning("読み込みエラーのためウォーターマーク未更新（次回再取得）")
    else:
        with config.engine.begin() as conn:
            set_etl_watermark(conn, "odds", datetime.now(timezone.utc))
        logger.debug("ウォーターマーク更新完了")

    progress_runs = load_progress()
    record_count_by_spec: Dict[str, int] = (
        progress_runs.get(progress_key, {}).get("record_count_by_spec") or {}
    )
    metrics = emit_phase_metrics(
        "odds",
        elapsed,
        config.start_date,
        config.end_date,
        record_count_by_spec,
    )
    if has_read_error:
        metrics["has_read_error"] = True
    return metrics
