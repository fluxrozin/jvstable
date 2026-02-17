"""レースフェーズのローダー."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from jvstable.core.models import ReadAndSaveOptions
from jvstable.infra.database import set_etl_watermark
from jvstable.loaders.courses import update_courses_manual_columns
from jvstable.loaders.races import clear_name_caches
from jvstable.orchestration.metrics import emit_phase_metrics, format_elapsed
from jvstable.orchestration.phase_loaders._config import LoadConfig
from jvstable.orchestration.progress import get_progress_key, load_progress

# コース手入力データ CSV のデフォルトパス
_COURSES_MANUAL_CSV = (
    Path(__file__).resolve().parents[4] / "schemas" / "seeds" / "courses_manual.csv"
)

logger = logging.getLogger(__name__)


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
    logger.info(
        "取得・処理開始: データ種別=RACE, option=%s, ファイル数=%s (ダウンロード=%s)",
        config.option,
        readcount,
        downloadcount,
    )
    logger.info(
        "  → レコード種別 RA/SE/CS/HC/WC/YS → races/race_entries/courses/training_records"
    )

    # ダンプモードではダウンロードは C# 側で完了済み
    if not config.dump_file and downloadcount > 0 and config.wait_for_download:
        config.wait_for_download(downloadcount)

    progress_key = get_progress_key(
        config.start_date, config.end_date, phase="races", use_setup=config.use_setup
    )
    progress_runs = load_progress()
    resume_from_file_index: Optional[int] = None
    if progress_key in progress_runs:
        last = progress_runs[progress_key].get("last_file_index")
        if isinstance(last, int) and last > 0:
            resume_from_file_index = last
            logger.info(
                "レジューム(phase=races): ファイル %s から再開（前回 %s ファイルまで処理済み）",
                last,
                last,
            )

    # フェーズ開始時に騎手・調教師名キャッシュをクリア
    clear_name_caches()

    has_read_error = False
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
                    progress_key=progress_key,
                    progress_run_info={
                        "start_date": str(config.start_date),
                        "end_date": str(config.end_date),
                        "phase": "races",
                        "use_setup": config.use_setup,
                    },
                    dump_file=config.dump_file,
                )
            )
    except Exception:
        has_read_error = True
        logger.error(
            "データ読み込みエラーが発生しました(phase=races, データ種別=RACE)",
            exc_info=True,
        )

    elapsed = time.monotonic() - started_at
    logger.info("(phase=races) RACE読み込み完了: %s", format_elapsed(elapsed))

    # ダンプモードでは JVClose は C# 側で完了済み
    if not config.dump_file:
        try:
            config.api.jv_close()
        except Exception as e:
            logger.debug("JVClose(補助ストリーム取得前): %s", e)

    # 補助ストリーム（COMM/SLOP/WOOD/YSCH）の取得
    logger.info(
        "(phase=races) 取得・処理開始: データ種別=COMM/SLOP/WOOD/YSCH (CS→courses, HC/WC→training_records, YS→races)"
    )
    if config.load_auxiliary_streams:
        config.load_auxiliary_streams(
            config.race_fromtime, config.option, start_date=config.start_date
        )

    elapsed = time.monotonic() - started_at
    logger.info(
        "データ取得完了(phase=races, データ種別=RACE): 処理時間 %s",
        format_elapsed(elapsed),
    )

    # コース手入力データ（直線距離・高低差・回転方向・フルゲート）を反映
    if _COURSES_MANUAL_CSV.exists():
        try:
            updated = update_courses_manual_columns(config.engine, _COURSES_MANUAL_CSV)
            logger.info("(phase=races) コース手入力データを反映: %d 件更新", updated)
        except Exception:
            logger.warning(
                "(phase=races) コース手入力データの反映に失敗（処理は続行する）",
                exc_info=True,
            )
    else:
        logger.debug(
            "(phase=races) コース手入力 CSV が見つからないためスキップ: %s",
            _COURSES_MANUAL_CSV,
        )

    # 読み込みエラーが発生した場合はウォーターマークを更新しない
    if has_read_error:
        logger.warning(
            "読み込みエラーが発生したため etl_watermarks(phase=races) を更新しない"
            "（次回実行時に再取得される）"
        )
    else:
        with config.engine.begin() as conn:
            set_etl_watermark(conn, "races", datetime.now(timezone.utc))
        logger.debug("etl_watermarks(phase=races)を更新しました")

    # 処理完了後に progress から今回のレコード数を取得
    progress_runs = load_progress()
    record_count_by_spec: Dict[str, int] = (
        progress_runs.get(progress_key, {}).get("record_count_by_spec") or {}
    )
    return emit_phase_metrics(
        "races",
        elapsed,
        config.start_date,
        config.end_date,
        record_count_by_spec,
    )
