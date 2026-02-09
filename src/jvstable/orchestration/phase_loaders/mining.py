"""マイニングフェーズのローダー."""

from __future__ import annotations

import logging
import time
from typing import Any, Dict, Optional

from jvstable.core.models import ReadAndSaveOptions
from jvstable.core.retry import with_retry
from jvstable.loaders.mining import (
    flush_missing_race_id_summary as flush_mining_missing,
)
from jvstable.orchestration.metrics import emit_phase_metrics, format_elapsed
from jvstable.orchestration.phase_loaders._config import LoadConfig
from jvstable.orchestration.progress import get_progress_key, load_progress

logger = logging.getLogger(__name__)


def load_mining_phase(
    config: LoadConfig,
    started_at: float,
) -> Dict[str, Any]:
    """マイニングフェーズ（DM/TM）を実行する.

    Args:
        config: ロード設定
        started_at: 処理開始時刻（time.monotonic()）

    Returns:
        フェーズ完了時のメトリクス辞書
    """
    # 今回処理したレコード数を追跡（データなしの場合は空）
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
                "レジューム: ファイル %s から再開します(前回 %s ファイルまで処理済み)",
                last,
                last,
            )

    try:
        config.api.jv_close()
    except Exception as e:
        logger.debug("JVClose(MING 取得前): %s", e)

    return_code_ming, readcount_ming, downloadcount_ming, _ = with_retry(
        lambda: config.api.jv_open(
            dataspec="MING",
            fromtime=config.race_fromtime,
            option=config.option,
        ),
        should_retry=lambda r: r[0] < -2,  # 0=正常, -1=データなし, -2=キャンセル
        delays=(1.0, 2.0, 4.0),
    )

    if return_code_ming == 0 and readcount_ming > 0:
        if downloadcount_ming > 0 and config.wait_for_download:
            config.wait_for_download(downloadcount_ming)
        logger.info(
            "取得・処理開始: データ種別=MING, option=%s, ファイル数=%s → dm_mining_predictions / tm_mining_predictions",
            config.option,
            readcount_ming,
        )
        if config.read_and_save_data:
            config.read_and_save_data(
                ReadAndSaveOptions(
                    readcount=readcount_ming,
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
                )
            )
        # 処理完了後に progress から今回のレコード数を取得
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

    # スキップされた race_id のサマリを出力
    flush_mining_missing()

    try:
        config.api.jv_close()
    except Exception as e:
        logger.debug("JVClose(MING 完了後): %s", e)

    elapsed = time.monotonic() - started_at
    return emit_phase_metrics(
        "mining",
        elapsed,
        config.start_date,
        config.end_date,
        record_count_by_spec,
    )
