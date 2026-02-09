"""血統フェーズ（BLDN / HN）のローダー."""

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

# BLDN（繁殖馬マスタ）は 1986 年以降のデータ。セットアップ時は全件取得のため fromtime を 1986-01-01 に固定する。
PEDIGREE_FROMTIME = "19860101000000"


def load_pedigree_phase(
    config: LoadConfig,
    started_at: float,
) -> Dict[str, Any]:
    """血統フェーズ（BLDN → HN）を実行する.

    BLDN ストリームで繁殖馬マスタ（HN）を取得し、breeding_horses に投入する。
    DIFF/DIFN とは別ストリームのため、masters とは独立したフェーズとして実行する。

    Args:
        config: ロード設定
        started_at: 処理開始時刻（time.monotonic()）

    Returns:
        フェーズ完了時のメトリクス辞書
    """
    try:
        config.api.jv_close()
    except Exception as e:
        logger.debug("JVClose(BLDN 取得前): %s", e)

    option_pedigree = 4 if config.use_setup else 1
    # watermark があれば差分取得、なければ 1986 年からの全件取得
    pedigree_fromtime = config.fromtime_pedigree or PEDIGREE_FROMTIME
    return_code, readcount, downloadcount, _ = with_retry(
        lambda: config.api.jv_open(
            dataspec="BLDN",
            fromtime=pedigree_fromtime,
            option=option_pedigree,
        ),
        should_retry=lambda r: r[0] < -2,  # 0=正常, -1=データなし, -2=キャンセル
        delays=(1.0, 2.0, 4.0),
    )

    # 今回処理したレコード数を追跡（データなしの場合は空）
    record_count_by_spec: Dict[str, int] = {}

    if return_code == 0 and readcount > 0:
        progress_key = get_progress_key(
            config.start_date,
            config.end_date,
            phase="pedigree",
            use_setup=config.use_setup,
        )
        progress_runs = load_progress()
        resume_from: Optional[int] = None
        if progress_key in progress_runs:
            last = progress_runs[progress_key].get("last_file_index")
            if isinstance(last, int) and last > 0:
                resume_from = last
                logger.info(
                    "レジューム: BLDN ファイル %s から再開します(前回 %s ファイルまで処理済み)",
                    last,
                    last,
                )
        logger.info(
            "取得・処理開始: データ種別=BLDN, option=%s, ファイル数=%s → breeding_horses（HN）",
            option_pedigree,
            readcount,
        )
        if downloadcount > 0 and config.wait_for_download:
            config.wait_for_download(downloadcount)
        if config.read_and_save_data:
            config.read_and_save_data(
                ReadAndSaveOptions(
                    readcount=readcount,
                    courses=config.courses,
                    phase="pedigree",
                    current_dataspec="BLDN",
                    resume_from_file_index=resume_from,
                    progress_key=progress_key,
                    progress_run_info={
                        "start_date": str(config.start_date),
                        "end_date": str(config.end_date),
                        "phase": "pedigree",
                        "use_setup": config.use_setup,
                        "pedigree_stream": "BLDN",
                    },
                    progress_file_index_key="last_file_index",
                )
            )
        # 処理完了後に progress から今回のレコード数を取得
        progress_runs = load_progress()
        record_count_by_spec = (
            progress_runs.get(progress_key, {}).get("record_count_by_spec") or {}
        )
        elapsed = time.monotonic() - started_at
        logger.info(
            "データ取得完了(phase=pedigree, データ種別=BLDN): 処理時間 %s",
            format_elapsed(elapsed),
        )
    else:
        logger.info("該当するデータがありません(phase=pedigree)")

    try:
        config.api.jv_close()
    except Exception as e:
        logger.debug("JVClose(BLDN 完了後): %s", e)

    # pedigree は常に etl_watermarks を更新（次回以降の差分取得用）
    with config.engine.begin() as conn:
        set_etl_watermark(conn, "pedigree", datetime.now(timezone.utc))
    logger.debug("etl_watermarks(phase=pedigree)を更新しました")

    elapsed = time.monotonic() - started_at
    return emit_phase_metrics(
        "pedigree",
        elapsed,
        config.start_date,
        config.end_date,
        record_count_by_spec,
    )
