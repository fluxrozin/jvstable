"""マスターデータフェーズのローダー（ダンプモード対応）."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from jvstable.core.models import ReadAndSaveOptions
from jvstable.infra.database import set_etl_watermark
from jvstable.infra.dump_manager import cleanup_dump, make_dump_path
from jvstable.infra.dump_reader import (
    DumpResult,
    is_dump_complete,
    result_from_dump_file,
)
from jvstable.orchestration.metrics import emit_phase_metrics, format_elapsed
from jvstable.orchestration.phase_loaders._config import LoadConfig
from jvstable.orchestration.progress import (
    get_progress_key,
    load_progress,
    save_progress_run,
)

logger = logging.getLogger(__name__)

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
) -> Optional[DumpResult]:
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
        DumpResult（成功時）、None（データなし or エラー時）
    """
    # 前回のダンプファイルを再利用できるか確認
    progress_data = load_progress().get(progress_key, {})
    existing_dump = progress_data.get(dump_file_key)

    if existing_dump and is_dump_complete(existing_dump):
        logger.info(
            "前回のダンプファイルを再利用: %s (データ種別=%s)",
            existing_dump,
            dataspec,
        )
        result = result_from_dump_file(existing_dump)
        if result.return_code != 0 or result.read_count == 0:
            logger.info("該当するデータがありません(データ種別=%s)", dataspec)
            cleanup_dump(existing_dump)
            return None
        return result

    # 既存ファイルが不完全な場合は削除
    if existing_dump:
        cleanup_dump(existing_dump)

    # 新規ダンプ
    dump_path = make_dump_path(dump_label)
    try:
        result = config.api.dump_data(
            dataspec=dataspec,
            fromtime=fromtime,
            option=config.option_masters,
            output_path=dump_path,
        )
        if result.return_code != 0 or result.read_count == 0:
            logger.info("該当するデータがありません(データ種別=%s)", dataspec)
            cleanup_dump(dump_path)
            return None
        # ダンプ成功 → パスを進捗に保存
        save_progress_run(progress_key, {dump_file_key: dump_path})
        return result
    except Exception as e:
        logger.warning("ダンプエラー(phase=masters, データ種別=%s): %s", dataspec, e)
        cleanup_dump(dump_path)
        return None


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
    progress_key_masters = get_progress_key(
        config.start_date, config.end_date, phase="masters", use_setup=config.use_setup
    )
    masters_fromtime = config.fromtime_masters or MASTERS_FROMTIME

    # 第1段階: DIFF で取得（ダンプファイル再利用対応）
    dump_diff: Optional[str] = None
    diff_result = _dump_masters_stream(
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
        if progress_key_masters in progress_runs:
            last = progress_runs[progress_key_masters].get("last_file_index_diff")
            if isinstance(last, int) and last > 0:
                resume_diff = last
                logger.info(
                    "レジューム(phase=masters): ファイル %s から再開（前回 %s ファイルまで処理済み）",
                    last,
                    last,
                )
        logger.info(
            "取得・処理開始: データ種別=DIFF, option=%s, ファイル数=%s",
            config.option_masters,
            diff_result.read_count,
        )
        logger.info(
            "  → レコード種別 UM/KS/CH/BN/BR → horses/jockeys/trainers/owners/breeders"
        )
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
                    )
                )
        except Exception:
            has_read_error = True
            logger.error(
                "データ読み込みエラーが発生しました(phase=masters, データ種別=DIFF)",
                exc_info=True,
            )
        progress_runs = load_progress()
        record_count_by_spec = (
            progress_runs.get(progress_key_masters, {}).get("record_count_by_spec")
            or {}
        )
        elapsed = time.monotonic() - started_at
        logger.info(
            "データ取得完了(phase=masters, データ種別=DIFF): 処理時間 %s",
            format_elapsed(elapsed),
        )
    cleanup_dump(dump_diff)

    # 第2段階: DIFN（新フォーマット）で 2023年8月以降を取得（ダンプファイル再利用対応）
    dump_difn: Optional[str] = None
    difn_result = _dump_masters_stream(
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
        if progress_key_masters in progress_runs:
            last = progress_runs[progress_key_masters].get("last_file_index_difn")
            if isinstance(last, int) and last > 0:
                resume_difn = last
                logger.info(
                    "レジューム(phase=masters): ファイル %s から再開（前回 %s ファイルまで処理済み）",
                    last,
                    last,
                )
        logger.info(
            "取得・処理開始: データ種別=DIFN, option=%s, ファイル数=%s",
            config.option_masters,
            difn_result.read_count,
        )
        logger.info(
            "  → レコード種別 UM/KS/CH/BN/BR → horses/jockeys/trainers/owners/breeders"
        )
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
                    )
                )
        except Exception:
            has_read_error = True
            logger.error(
                "データ読み込みエラーが発生しました(phase=masters, データ種別=DIFN)",
                exc_info=True,
            )
        progress_runs = load_progress()
        record_count_by_spec = (
            progress_runs.get(progress_key_masters, {}).get("record_count_by_spec")
            or {}
        )
        elapsed = time.monotonic() - started_at
        logger.info(
            "データ取得完了(phase=masters, データ種別=DIFN): 処理時間 %s",
            format_elapsed(elapsed),
        )
    cleanup_dump(dump_difn)

    # 読み込みエラーが発生した場合はウォーターマークを更新しない
    if has_read_error:
        logger.warning(
            "読み込みエラーが発生したため etl_watermarks(phase=masters) を更新しない"
            "（次回実行時に再取得される）"
        )
    else:
        with config.engine.begin() as conn:
            set_etl_watermark(conn, "masters", datetime.now(timezone.utc))
        logger.debug("etl_watermarks(phase=masters)を更新しました")

    elapsed = time.monotonic() - started_at
    return emit_phase_metrics(
        "masters",
        elapsed,
        config.start_date,
        config.end_date,
        record_count_by_spec,
    )
