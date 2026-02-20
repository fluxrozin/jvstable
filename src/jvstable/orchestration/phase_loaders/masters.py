"""マスターデータフェーズのローダー（ダンプモード対応）."""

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

# DIFF/DIFN は 1986 年以降のデータを保持。初回（watermark なし）は全件取得のため
# fromtime を 1986-01-01 に固定する。
MASTERS_FROMTIME = "19860101000000"


def _dump_masters_stream(
    config: LoadConfig,
    dataspec: str,
    fromtime: str,
    dump_label: str,
    progress_key: str,
    dump_file_key: str,
) -> tuple[DumpResult | None, bool]:
    """マスタストリームをダンプする（ダンプファイル再利用対応）.

    前回のダンプファイルが進捗に記録されており、ファイルが完全であれば再利用する。
    そうでなければ新規ダンプを実行し、パスを進捗に記録する。

    Args:
        config: ロード設定
        dataspec: データ種別（DIFF or DIFN）
        fromtime: fromtime 文字列
        dump_label: ダンプファイルのラベル
        progress_key: 進捗キー
        dump_file_key: 進捗に保存するダンプファイルのキー名

    Returns:
        (DumpResult, is_live) のタプル。is_live=True は C# が書き込み中であることを示す。
        データなし or エラー時は (None, False)。
    """
    # 前回の実行で中間ストリームが完了済みならスキップ
    progress_data = load_progress().get(progress_key, {})
    stream_key = f"stream_completed_{dataspec.lower()}"
    if progress_data.get(stream_key):
        logger.info(
            "中間ストリーム完了済み→スキップ",
            dataspec=dataspec,
            completed_at=progress_data[stream_key],
        )
        return (None, False)

    # 前回のダンプファイルを再利用できるか確認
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

    # 既存ファイルが不完全な場合は削除
    if existing_dump:
        cleanup_dump(existing_dump)

    # 新規ダンプ
    dump_path = make_dump_path(dump_label)
    try:
        result = config.api.start_dump(
            dataspec=dataspec,
            fromtime=fromtime,
            option=config.option_masters,
            output_path=dump_path,
        )
        if result.return_code != 0 or result.read_count == 0:
            logger.info("該当データなし", dataspec=dataspec)
            cleanup_dump(dump_path)
            return (None, False)
        # ダンプ成功 → パスを進捗に保存
        save_progress_run(progress_key, {dump_file_key: dump_path})
        is_live = result.return_code == 0 and result.read_count > 0
        return (result, is_live)
    except Exception as e:
        logger.warning("ダンプエラー", dataspec=dataspec, error=str(e))
        cleanup_dump(dump_path)
        return (None, False)


def load_masters_phase(
    config: LoadConfig,
    started_at: float,
) -> Dict[str, Any]:
    """マスタフェーズ（DIFF → DIFN）を実行する（ダンプモード）.

    Args:
        config: ロード設定
        started_at: 処理開始時刻（time.monotonic()）

    Returns:
        フェーズ完了時のメトリクス辞書
    """
    record_count_by_spec: Dict[str, int] = {}
    has_read_error = False
    diff_error = False
    difn_error = False
    progress_key_masters = get_progress_key(
        config.start_date, config.end_date, phase="masters", use_setup=config.use_setup
    )
    masters_fromtime = config.fromtime_masters or MASTERS_FROMTIME

    # 第1段階: DIFF で取得（ダンプファイル再利用対応）
    dump_diff: Optional[str] = None
    diff_result, diff_live = _dump_masters_stream(
        config,
        "DIFF",
        masters_fromtime,
        "DIFF_masters",
        progress_key=progress_key_masters,
        dump_file_key="dump_file_diff",
    )

    if diff_result is not None:
        dump_diff = diff_result.output_path
        progress_runs = load_progress()
        resume_diff: Optional[int] = None
        resume_byte_offset_diff: int | None = None
        is_resumed = False
        prog_diff = progress_runs.get(progress_key_masters, {})
        if prog_diff:
            last = prog_diff.get("last_file_index_diff")
            if isinstance(last, int) and last > 0:
                resume_diff = last
                is_resumed = True
            checkpoint = prog_diff.get("checkpoint_byte_offset_diff")
            if isinstance(checkpoint, int) and checkpoint > 0:
                resume_byte_offset_diff = checkpoint

        with phase_context("masters", dataspec="DIFF", resumed=is_resumed):
            log_phase_start(
                "masters",
                dataspec="DIFF",
                files=diff_result.read_count,
                option=config.option_masters,
                resumed=is_resumed,
                resume_file=resume_diff,
            )
            diff_error = False
            try:
                if config.read_and_save_data:
                    config.read_and_save_data(
                        ReadAndSaveOptions(
                            readcount=diff_result.read_count,
                            courses=config.courses,
                            phase="masters",
                            masters_format=None,
                            current_dataspec="DIFF",
                            resume_from_file_index=resume_diff,
                            resume_byte_offset=resume_byte_offset_diff,
                            progress_key=progress_key_masters,
                            progress_run_info={
                                "start_date": str(config.start_date),
                                "end_date": str(config.end_date),
                                "phase": "masters",
                                "use_setup": config.use_setup,
                                "masters_stream": "DIFF",
                            },
                            progress_file_index_key="last_file_index_diff",
                            dump_file=dump_diff,
                            tail_mode=diff_live,
                            writer_pid=config.api.dump_process_pid
                            if diff_live
                            else None,
                        )
                    )
            except Exception:
                diff_error = True
                has_read_error = True
                log_phase_error(
                    "masters", "データ読み込みエラー", dataspec="DIFF", exc_info=True
                )
            progress_runs = load_progress()
            record_count_by_spec = (
                progress_runs.get(progress_key_masters, {}).get("record_count_by_spec")
                or {}
            )
            elapsed = time.monotonic() - started_at
            logger.info(
                "ストリーム完了",
                dataspec="DIFF",
                elapsed=format_elapsed(elapsed),
            )
    if not diff_error:
        if dump_diff:
            mark_dump_loaded(dump_diff)
        cleanup_dump(dump_diff)
    else:
        logger.warning("エラーのためダンプ保持(レジューム用)", file=dump_diff)

    # 第2段階: DIFN（新フォーマット）で 2023年8月以降を取得（ダンプファイル再利用対応）
    dump_difn: Optional[str] = None
    difn_result, difn_live = _dump_masters_stream(
        config,
        "DIFN",
        masters_fromtime,
        "DIFN_masters",
        progress_key=progress_key_masters,
        dump_file_key="dump_file_difn",
    )

    if difn_result is not None:
        dump_difn = difn_result.output_path
        progress_runs = load_progress()
        resume_difn: Optional[int] = None
        resume_byte_offset_difn: int | None = None
        is_resumed_difn = False
        prog_difn = progress_runs.get(progress_key_masters, {})
        if prog_difn:
            last = prog_difn.get("last_file_index_difn")
            if isinstance(last, int) and last > 0:
                resume_difn = last
                is_resumed_difn = True
            checkpoint = prog_difn.get("checkpoint_byte_offset_difn")
            if isinstance(checkpoint, int) and checkpoint > 0:
                resume_byte_offset_difn = checkpoint

        with phase_context("masters", dataspec="DIFN", resumed=is_resumed_difn):
            log_phase_start(
                "masters",
                dataspec="DIFN",
                files=difn_result.read_count,
                option=config.option_masters,
                resumed=is_resumed_difn,
                resume_file=resume_difn,
            )
            difn_error = False
            try:
                if config.read_and_save_data:
                    config.read_and_save_data(
                        ReadAndSaveOptions(
                            readcount=difn_result.read_count,
                            courses=config.courses,
                            phase="masters",
                            masters_format="new",
                            current_dataspec="DIFN",
                            resume_from_file_index=resume_difn,
                            resume_byte_offset=resume_byte_offset_difn,
                            progress_key=progress_key_masters,
                            progress_run_info={
                                "start_date": str(config.start_date),
                                "end_date": str(config.end_date),
                                "phase": "masters",
                                "use_setup": config.use_setup,
                                "masters_stream": "DIFN",
                            },
                            progress_file_index_key="last_file_index_difn",
                            dump_file=dump_difn,
                            tail_mode=difn_live,
                            writer_pid=config.api.dump_process_pid
                            if difn_live
                            else None,
                        )
                    )
            except Exception:
                difn_error = True
                has_read_error = True
                log_phase_error(
                    "masters", "データ読み込みエラー", dataspec="DIFN", exc_info=True
                )
            progress_runs = load_progress()
            record_count_by_spec = (
                progress_runs.get(progress_key_masters, {}).get("record_count_by_spec")
                or {}
            )
            elapsed = time.monotonic() - started_at
            logger.info(
                "ストリーム完了",
                dataspec="DIFN",
                elapsed=format_elapsed(elapsed),
            )
    if not difn_error:
        if dump_difn:
            mark_dump_loaded(dump_difn)
        cleanup_dump(dump_difn)
    else:
        logger.warning("エラーのためダンプ保持(レジューム用)", file=dump_difn)

    if has_read_error:
        logger.warning(
            "読み込みエラーのためウォーターマーク未更新（次回再取得）",
        )
    else:
        with config.engine.begin() as conn:
            set_etl_watermark(conn, "masters", datetime.now(timezone.utc))
        logger.debug("ウォーターマーク更新完了")

    elapsed = time.monotonic() - started_at
    return emit_phase_metrics(
        "masters",
        elapsed,
        config.start_date,
        config.end_date,
        record_count_by_spec,
    )
