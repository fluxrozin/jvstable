"""マスターデータフェーズのローダー."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from jvstable.core.models import ReadAndSaveOptions
from jvstable.core.retry import with_retry
from jvstable.infra.database import set_etl_watermark
from jvstable.orchestration.metrics import emit_phase_metrics, format_elapsed
from jvstable.orchestration.phase_loaders._config import LoadConfig
from jvstable.orchestration.progress import get_progress_key, load_progress

logger = logging.getLogger(__name__)

# DIFF/DIFN は 1986 年以降のデータを保持。初回（watermark なし）は全件取得のため
# fromtime を 1986-01-01 に固定する。
MASTERS_FROMTIME = "19860101000000"


def load_masters_phase(
    config: LoadConfig,
    started_at: float,
) -> Dict[str, Any]:
    """マスタフェーズ（DIFF → DIFN）を実行する.

    Args:
        config: ロード設定
        started_at: 処理開始時刻（time.monotonic()）

    Returns:
        フェーズ完了時のメトリクス辞書
    """
    # 今回処理したレコード数を追跡（データなしの場合は空）
    record_count_by_spec: Dict[str, int] = {}
    progress_key_masters = get_progress_key(
        config.start_date, config.end_date, phase="masters", use_setup=config.use_setup
    )

    # watermark があれば差分取得、なければ 1986 年からの全件取得
    masters_fromtime = config.fromtime_masters or MASTERS_FROMTIME

    # 第1段階: DIFF で取得（BR/UM は旧フォーマットのため read_loop でスキップ、KS/CH/BN/RC のみ処理）
    # JVOpen の戻り値: 0=正常, -1=該当データなし(正常), -2=キャンセル, それ以外=エラー
    # -1 と -2 はリトライ不要なので、-3 以下の場合のみリトライする
    return_code_diff, readcount_diff, downloadcount_diff, _ = with_retry(
        lambda: config.api.jv_open(
            dataspec="DIFF",
            fromtime=masters_fromtime,
            option=config.option_masters,
        ),
        should_retry=lambda r: r[0] < -2,
        delays=(1.0, 2.0, 4.0),
    )

    if return_code_diff == 0 and readcount_diff > 0:
        progress_runs = load_progress()
        resume_diff: Optional[int] = None
        if progress_key_masters in progress_runs:
            last = progress_runs[progress_key_masters].get("last_file_index_diff")
            if isinstance(last, int) and last > 0:
                resume_diff = last
                logger.info(
                    "レジューム: DIFF ファイル %s から再開します(前回 %s ファイルまで処理済み)",
                    last,
                    last,
                )
        logger.info(
            "取得・処理開始: データ種別=DIFF, option=%s, ファイル数=%s",
            config.option_masters,
            readcount_diff,
        )
        logger.info(
            "  → レコード種別 UM/KS/CH/BN/BR → horses/jockeys/trainers/owners/breeders"
        )
        if downloadcount_diff > 0 and config.wait_for_download:
            config.wait_for_download(downloadcount_diff)
        if config.read_and_save_data:
            config.read_and_save_data(
                ReadAndSaveOptions(
                    readcount=readcount_diff,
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
                )
            )
        # 処理完了後に progress から今回のレコード数を取得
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
    else:
        logger.info("該当するデータがありません(データ種別=DIFF)")

    try:
        config.api.jv_close()
    except Exception as e:
        logger.debug("JVClose(DIFN 取得前): %s", e)

    # 第2段階: DIFN（新フォーマット）で 2023年8月以降を取得
    # JVOpen の戻り値: 0=正常, -1=該当データなし(正常), -2=キャンセル, それ以外=エラー
    return_code_difn, readcount_difn, downloadcount_difn, _ = with_retry(
        lambda: config.api.jv_open(
            dataspec="DIFN",
            fromtime=masters_fromtime,
            option=config.option_masters,
        ),
        should_retry=lambda r: r[0] < -2,
        delays=(1.0, 2.0, 4.0),
    )

    if return_code_difn == 0 and readcount_difn > 0:
        progress_runs = load_progress()
        resume_difn: Optional[int] = None
        if progress_key_masters in progress_runs:
            last = progress_runs[progress_key_masters].get("last_file_index_difn")
            if isinstance(last, int) and last > 0:
                resume_difn = last
                logger.info(
                    "レジューム: DIFN ファイル %s から再開します(前回 %s ファイルまで処理済み)",
                    last,
                    last,
                )
        logger.info(
            "取得・処理開始: データ種別=DIFN, option=%s, ファイル数=%s",
            config.option_masters,
            readcount_difn,
        )
        logger.info(
            "  → レコード種別 UM/KS/CH/BN/BR → horses/jockeys/trainers/owners/breeders"
        )
        if downloadcount_difn > 0 and config.wait_for_download:
            config.wait_for_download(downloadcount_difn)
        if config.read_and_save_data:
            config.read_and_save_data(
                ReadAndSaveOptions(
                    readcount=readcount_difn,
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
                )
            )
        # 処理完了後に progress から今回のレコード数を取得（DIFF の結果とマージ）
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
    else:
        logger.info("該当するデータがありません(データ種別=DIFN)")

    try:
        config.api.jv_close()
    except Exception as e:
        logger.debug("JVClose(RACE 取得前): %s", e)

    # masters は常に etl_watermarks を更新（次回以降の差分取得用）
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
