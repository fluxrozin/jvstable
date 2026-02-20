"""出走別着度数フェーズ（SNAP → SNPN / CK）のローダー（ダンプモード対応）.

DIFF/DIFN と同じ 2 段階取得方式:
  第 1 段階: SNAP で CK を取得（旧フォーマット）
  第 2 段階: SNPN で CK を取得（新フォーマット、2023年8月以降提供分。Upsert で上書き）

CK データは 2004 年以降のデータのみ提供される。
"""

from __future__ import annotations

import time
from datetime import date, datetime, timedelta, timezone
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

STATS_FROMTIME = "20040101000000"


def _dump_stats_stream(
    config: LoadConfig,
    dataspec: str,
    fromtime: str,
    dump_label: str,
    option: int,
    progress_key: str,
    dump_file_key: str,
) -> tuple[DumpResult | None, bool]:
    """出走別着度数ストリームをダンプする（ダンプファイル再利用対応）.

    Args:
        config: ロード設定
        dataspec: データ種別（SNAP or SNPN）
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


def load_stats_phase(
    config: LoadConfig,
    started_at: float,
) -> Dict[str, Any]:
    """出走別着度数フェーズ（SNAP → SNPN）を実行する（ダンプモード）.

    Args:
        config: ロード設定
        started_at: 処理開始時刻（time.monotonic()）

    Returns:
        フェーズ完了時のメトリクス辞書
    """
    option_stats = 4 if config.use_setup else 1

    if config.end_date < date(2004, 1, 1):
        logger.info(
            "statsフェーズスキップ: CKデータ対象外",
            end_date=str(config.end_date),
        )
        elapsed = time.monotonic() - started_at
        return emit_phase_metrics(
            "stats", elapsed, config.start_date, config.end_date, {}
        )

    if config.fromtime_stats:
        stats_fromtime = config.fromtime_stats
    else:
        stats_start = max(config.start_date, date(2004, 1, 1))
        stats_fromtime = (stats_start - timedelta(days=1)).strftime("%Y%m%d") + "000000"

    record_count_by_spec: Dict[str, int] = {}
    has_read_error = False
    snap_error = False
    snpn_error = False
    progress_key = get_progress_key(
        config.start_date, config.end_date, phase="stats", use_setup=config.use_setup
    )

    if config.start_date < date(2004, 1, 1):
        logger.info("CKデータは2004年以降のみ提供。racesフェーズより対象期間が狭い")

    skip_snap = config.use_setup

    # 第 1 段階: SNAP
    dump_snap: Optional[str] = None
    if skip_snap:
        logger.info("setupモードのためSNAPスキップ（SNPNが全期間カバー）")
    else:
        snap_result, snap_live = _dump_stats_stream(
            config,
            "SNAP",
            stats_fromtime,
            "SNAP_stats",
            option=option_stats,
            progress_key=progress_key,
            dump_file_key="dump_file_snap",
        )

        if snap_result is not None:
            dump_snap = snap_result.output_path
            progress_runs = load_progress()
            resume_snap: Optional[int] = None
            is_resumed = False
            if progress_key in progress_runs:
                last = progress_runs[progress_key].get("last_file_index_snap")
                if isinstance(last, int) and last > 0:
                    resume_snap = last
                    is_resumed = True

            with phase_context("stats", dataspec="SNAP", resumed=is_resumed):
                log_phase_start(
                    "stats",
                    dataspec="SNAP",
                    files=snap_result.read_count,
                    option=option_stats,
                    resumed=is_resumed,
                    resume_file=resume_snap,
                )
                snap_error = False
                resume_byte_offset_snap: int | None = None
                prog_snap = progress_runs.get(progress_key, {})
                if prog_snap:
                    checkpoint = prog_snap.get("checkpoint_byte_offset_snap")
                    if isinstance(checkpoint, int) and checkpoint > 0:
                        resume_byte_offset_snap = checkpoint
                try:
                    if config.read_and_save_data:
                        config.read_and_save_data(
                            ReadAndSaveOptions(
                                readcount=snap_result.read_count,
                                courses=config.courses,
                                phase="stats",
                                current_dataspec="SNAP",
                                resume_from_file_index=resume_snap,
                                resume_byte_offset=resume_byte_offset_snap,
                                progress_key=progress_key,
                                progress_run_info={
                                    "start_date": str(config.start_date),
                                    "end_date": str(config.end_date),
                                    "phase": "stats",
                                    "use_setup": config.use_setup,
                                    "stats_stream": "SNAP",
                                },
                                progress_file_index_key="last_file_index_snap",
                                option=option_stats,
                                dump_file=dump_snap,
                                tail_mode=snap_live,
                                writer_pid=config.api.dump_process_pid
                                if snap_live
                                else None,
                            )
                        )
                except Exception:
                    snap_error = True
                    has_read_error = True
                    log_phase_error(
                        "stats", "データ読み込みエラー", dataspec="SNAP", exc_info=True
                    )
                progress_runs = load_progress()
                record_count_by_spec = (
                    progress_runs.get(progress_key, {}).get("record_count_by_spec")
                    or {}
                )
                elapsed = time.monotonic() - started_at
                logger.info(
                    "ストリーム完了",
                    dataspec="SNAP",
                    elapsed=format_elapsed(elapsed),
                )
            if not snap_error:
                if dump_snap:
                    mark_dump_loaded(dump_snap)
                cleanup_dump(dump_snap)
            else:
                logger.warning("エラーのためダンプ保持(レジューム用)", file=dump_snap)

    # 第 2 段階: SNPN
    dump_snpn: Optional[str] = None
    snpn_result, snpn_live = _dump_stats_stream(
        config,
        "SNPN",
        stats_fromtime,
        "SNPN_stats",
        option=option_stats,
        progress_key=progress_key,
        dump_file_key="dump_file_snpn",
    )

    if snpn_result is not None:
        dump_snpn = snpn_result.output_path
        progress_runs = load_progress()
        resume_snpn: Optional[int] = None
        is_resumed_snpn = False
        if progress_key in progress_runs:
            last = progress_runs[progress_key].get("last_file_index_snpn")
            if isinstance(last, int) and last > 0:
                resume_snpn = last
                is_resumed_snpn = True

        with phase_context("stats", dataspec="SNPN", resumed=is_resumed_snpn):
            log_phase_start(
                "stats",
                dataspec="SNPN",
                files=snpn_result.read_count,
                option=option_stats,
                resumed=is_resumed_snpn,
                resume_file=resume_snpn,
            )
            snpn_error = False
            resume_byte_offset_snpn: int | None = None
            prog_snpn = progress_runs.get(progress_key, {})
            if prog_snpn:
                checkpoint = prog_snpn.get("checkpoint_byte_offset_snpn")
                if isinstance(checkpoint, int) and checkpoint > 0:
                    resume_byte_offset_snpn = checkpoint
            try:
                if config.read_and_save_data:
                    config.read_and_save_data(
                        ReadAndSaveOptions(
                            readcount=snpn_result.read_count,
                            courses=config.courses,
                            phase="stats",
                            current_dataspec="SNPN",
                            resume_from_file_index=resume_snpn,
                            resume_byte_offset=resume_byte_offset_snpn,
                            progress_key=progress_key,
                            progress_run_info={
                                "start_date": str(config.start_date),
                                "end_date": str(config.end_date),
                                "phase": "stats",
                                "use_setup": config.use_setup,
                                "stats_stream": "SNPN",
                            },
                            progress_file_index_key="last_file_index_snpn",
                            option=option_stats,
                            dump_file=dump_snpn,
                            tail_mode=snpn_live,
                            writer_pid=config.api.dump_process_pid
                            if snpn_live
                            else None,
                        )
                    )
            except Exception:
                snpn_error = True
                has_read_error = True
                log_phase_error(
                    "stats", "データ読み込みエラー", dataspec="SNPN", exc_info=True
                )
            progress_runs = load_progress()
            record_count_by_spec = (
                progress_runs.get(progress_key, {}).get("record_count_by_spec") or {}
            )
            elapsed = time.monotonic() - started_at
            logger.info(
                "ストリーム完了", dataspec="SNPN", elapsed=format_elapsed(elapsed)
            )
    if not snpn_error:
        if dump_snpn:
            mark_dump_loaded(dump_snpn)
        cleanup_dump(dump_snpn)
    else:
        logger.warning("エラーのためダンプ保持(レジューム用)", file=dump_snpn)

    if has_read_error:
        logger.warning("読み込みエラーのためウォーターマーク未更新（次回再取得）")
    else:
        with config.engine.begin() as conn:
            set_etl_watermark(conn, "stats", datetime.now(timezone.utc))
        logger.debug("ウォーターマーク更新完了")

    elapsed = time.monotonic() - started_at
    return emit_phase_metrics(
        "stats",
        elapsed,
        config.start_date,
        config.end_date,
        record_count_by_spec,
    )
