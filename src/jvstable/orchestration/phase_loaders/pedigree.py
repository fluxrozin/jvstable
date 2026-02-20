"""血統フェーズ（BLOD → BLDN / HN）のローダー（ダンプモード対応）.

DIFF/DIFN と同じ 2 段階取得方式:
  第 1 段階: BLOD で HN を取得（旧フォーマットだが HN のレイアウトは同一）
  第 2 段階: BLDN で HN を取得（Upsert で上書き、2023-08-08 以降提供分）

BLDN は 2023-08-08 以降に提供されたデータのみを返す可能性があるため、
BLOD で全期間をカバーし、BLDN で最新データを上書きする。
"""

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
from jvstable.infra.dump_reader import (
    DumpResult,
    is_dump_complete,
    result_from_dump_file,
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

PEDIGREE_FROMTIME = "19860101000000"


def _dump_pedigree_stream(
    config: LoadConfig,
    dataspec: str,
    fromtime: str,
    dump_label: str,
    option: int,
    progress_key: str,
    dump_file_key: str,
) -> tuple[DumpResult | None, bool]:
    """血統ストリームをダンプする（ダンプファイル再利用対応）.

    Args:
        config: ロード設定
        dataspec: データ種別（BLOD or BLDN）
        fromtime: fromtime 文字列
        dump_label: ダンプファイルのラベル
        option: JVOpen option パラメータ
        progress_key: 進捗キー
        dump_file_key: 進捗に保存するダンプファイルのキー名

    Returns:
        (DumpResult, is_live) のタプル。is_live=True は C# が書き込み中であることを示す。
        データなし or エラー時は (None, False)。
    """
    progress_data = load_progress().get(progress_key, {})
    stream_key = f"stream_completed_{dataspec.lower()}"
    if progress_data.get(stream_key):
        logger.info(
            "中間ストリーム完了済み→スキップ",
            dataspec=dataspec,
            completed_at=progress_data[stream_key],
        )
        return (None, False)

    existing_dump = progress_data.get(dump_file_key)

    if existing_dump and is_dump_complete(existing_dump):
        if is_dump_loaded(existing_dump):
            logger.info("前回ダンプ ロード済み→スキップ", dataspec=dataspec)
            cleanup_dump(existing_dump)
            return (None, False)
        logger.info("前回ダンプ再利用", dataspec=dataspec, file=existing_dump)
        result = result_from_dump_file(existing_dump)
        if result.return_code != 0 or result.read_count == 0:
            logger.info("該当データなし", dataspec=dataspec)
            cleanup_dump(existing_dump)
            return (None, False)
        return (result, False)

    if existing_dump:
        cleanup_dump(existing_dump)

    dump_path = make_dump_path(dump_label)
    try:
        result = config.api.start_dump(
            dataspec=dataspec,
            fromtime=fromtime,
            option=option,
            output_path=dump_path,
        )
        if result.return_code != 0 or result.read_count == 0:
            logger.info("該当データなし", dataspec=dataspec)
            cleanup_dump(dump_path)
            return (None, False)
        save_progress_run(progress_key, {dump_file_key: dump_path})
        is_live = result.return_code == 0 and result.read_count > 0
        return (result, is_live)
    except Exception as e:
        logger.warning("ダンプエラー", dataspec=dataspec, error=str(e))
        cleanup_dump(dump_path)
        return (None, False)


def load_pedigree_phase(
    config: LoadConfig,
    started_at: float,
) -> Dict[str, Any]:
    """血統フェーズ（BLOD → BLDN）を実行する（ダンプモード）.

    Args:
        config: ロード設定
        started_at: 処理開始時刻（time.monotonic()）

    Returns:
        フェーズ完了時のメトリクス辞書
    """
    option_pedigree = 4 if config.use_setup else 1
    pedigree_fromtime = config.fromtime_pedigree or PEDIGREE_FROMTIME

    record_count_by_spec: Dict[str, int] = {}
    has_read_error = False
    blod_error = False
    bldn_error = False
    progress_key = get_progress_key(
        config.start_date, config.end_date, phase="pedigree", use_setup=config.use_setup
    )

    # 第 1 段階: BLOD
    dump_blod: Optional[str] = None
    blod_result, blod_live = _dump_pedigree_stream(
        config,
        "BLOD",
        pedigree_fromtime,
        "BLOD_pedigree",
        option=option_pedigree,
        progress_key=progress_key,
        dump_file_key="dump_file_blod",
    )

    if blod_result is not None:
        dump_blod = blod_result.output_path
        progress_runs = load_progress()
        resume_blod: Optional[int] = None
        is_resumed = False
        if progress_key in progress_runs:
            last = progress_runs[progress_key].get("last_file_index_blod")
            if isinstance(last, int) and last > 0:
                resume_blod = last
                is_resumed = True

        with phase_context("pedigree", dataspec="BLOD", resumed=is_resumed):
            log_phase_start(
                "pedigree",
                dataspec="BLOD",
                files=blod_result.read_count,
                option=option_pedigree,
                resumed=is_resumed,
                resume_file=resume_blod,
            )
            blod_error = False
            resume_byte_offset_blod: int | None = None
            prog_blod = progress_runs.get(progress_key, {})
            if prog_blod:
                checkpoint = prog_blod.get("checkpoint_byte_offset_blod")
                if isinstance(checkpoint, int) and checkpoint > 0:
                    resume_byte_offset_blod = checkpoint
            try:
                if config.read_and_save_data:
                    config.read_and_save_data(
                        ReadAndSaveOptions(
                            readcount=blod_result.read_count,
                            courses=config.courses,
                            phase="pedigree",
                            current_dataspec="BLOD",
                            resume_from_file_index=resume_blod,
                            resume_byte_offset=resume_byte_offset_blod,
                            progress_key=progress_key,
                            progress_run_info={
                                "start_date": str(config.start_date),
                                "end_date": str(config.end_date),
                                "phase": "pedigree",
                                "use_setup": config.use_setup,
                                "pedigree_stream": "BLOD",
                            },
                            progress_file_index_key="last_file_index_blod",
                            dump_file=dump_blod,
                            tail_mode=blod_live,
                            writer_pid=config.api.dump_process_pid
                            if blod_live
                            else None,
                        )
                    )
            except Exception:
                blod_error = True
                has_read_error = True
                log_phase_error(
                    "pedigree", "データ読み込みエラー", dataspec="BLOD", exc_info=True
                )
            progress_runs = load_progress()
            record_count_by_spec = (
                progress_runs.get(progress_key, {}).get("record_count_by_spec") or {}
            )
            elapsed = time.monotonic() - started_at
            logger.info(
                "ストリーム完了", dataspec="BLOD", elapsed=format_elapsed(elapsed)
            )
    if not blod_error:
        if dump_blod:
            mark_dump_loaded(dump_blod)
        cleanup_dump(dump_blod)
    else:
        logger.warning("エラーのためダンプ保持(レジューム用)", file=dump_blod)

    # 第 2 段階: BLDN
    dump_bldn: Optional[str] = None
    bldn_result, bldn_live = _dump_pedigree_stream(
        config,
        "BLDN",
        pedigree_fromtime,
        "BLDN_pedigree",
        option=option_pedigree,
        progress_key=progress_key,
        dump_file_key="dump_file_bldn",
    )

    if bldn_result is not None:
        dump_bldn = bldn_result.output_path
        progress_runs = load_progress()
        resume_bldn: Optional[int] = None
        is_resumed_bldn = False
        if progress_key in progress_runs:
            last = progress_runs[progress_key].get("last_file_index_bldn")
            if isinstance(last, int) and last > 0:
                resume_bldn = last
                is_resumed_bldn = True

        with phase_context("pedigree", dataspec="BLDN", resumed=is_resumed_bldn):
            log_phase_start(
                "pedigree",
                dataspec="BLDN",
                files=bldn_result.read_count,
                option=option_pedigree,
                resumed=is_resumed_bldn,
                resume_file=resume_bldn,
            )
            bldn_error = False
            resume_byte_offset_bldn: int | None = None
            prog_bldn = progress_runs.get(progress_key, {})
            if prog_bldn:
                checkpoint = prog_bldn.get("checkpoint_byte_offset_bldn")
                if isinstance(checkpoint, int) and checkpoint > 0:
                    resume_byte_offset_bldn = checkpoint
            try:
                if config.read_and_save_data:
                    config.read_and_save_data(
                        ReadAndSaveOptions(
                            readcount=bldn_result.read_count,
                            courses=config.courses,
                            phase="pedigree",
                            current_dataspec="BLDN",
                            resume_from_file_index=resume_bldn,
                            resume_byte_offset=resume_byte_offset_bldn,
                            progress_key=progress_key,
                            progress_run_info={
                                "start_date": str(config.start_date),
                                "end_date": str(config.end_date),
                                "phase": "pedigree",
                                "use_setup": config.use_setup,
                                "pedigree_stream": "BLDN",
                            },
                            progress_file_index_key="last_file_index_bldn",
                            dump_file=dump_bldn,
                            tail_mode=bldn_live,
                            writer_pid=config.api.dump_process_pid
                            if bldn_live
                            else None,
                        )
                    )
            except Exception:
                bldn_error = True
                has_read_error = True
                log_phase_error(
                    "pedigree", "データ読み込みエラー", dataspec="BLDN", exc_info=True
                )
            progress_runs = load_progress()
            record_count_by_spec = (
                progress_runs.get(progress_key, {}).get("record_count_by_spec") or {}
            )
            elapsed = time.monotonic() - started_at
            logger.info(
                "ストリーム完了", dataspec="BLDN", elapsed=format_elapsed(elapsed)
            )
    if not bldn_error:
        if dump_bldn:
            mark_dump_loaded(dump_bldn)
        cleanup_dump(dump_bldn)
    else:
        logger.warning("エラーのためダンプ保持(レジューム用)", file=dump_bldn)

    if has_read_error:
        logger.warning("読み込みエラーのためウォーターマーク未更新（次回再取得）")
    else:
        with config.engine.begin() as conn:
            set_etl_watermark(conn, "pedigree", datetime.now(timezone.utc))
        logger.debug("ウォーターマーク更新完了")

    elapsed = time.monotonic() - started_at
    return emit_phase_metrics(
        "pedigree",
        elapsed,
        config.start_date,
        config.end_date,
        record_count_by_spec,
    )
