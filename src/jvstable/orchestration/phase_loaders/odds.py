"""オッズフェーズのローダー."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy import text

from jvstable.core.models import ReadAndSaveOptions
from jvstable.infra.database import set_etl_watermark
from jvstable.loaders.odds import flush_missing_race_id_summary
from jvstable.orchestration.metrics import emit_phase_metrics, format_elapsed
from jvstable.orchestration.phase_loaders._config import LoadConfig
from jvstable.orchestration.progress import get_progress_key, load_progress

logger = logging.getLogger(__name__)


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
    logger.info(
        "取得・処理開始: データ種別=RACE, option=%s, ファイル数=%s (ダウンロード=%s)",
        config.option,
        readcount,
        downloadcount,
    )
    logger.info(
        "  → レコード種別 O1～O4/HR/H1/H6 等 → odds/payouts/races.post_ticket_pools"
    )

    # ダンプモードではダウンロードは C# 側で完了済み
    if not config.dump_file and downloadcount > 0 and config.wait_for_download:
        config.wait_for_download(downloadcount)

    # オッズは「race_id が races に存在する場合のみ」登録する。
    # 指定期間にレースが1件も無いとオッズが一切入らないため、事前に警告する。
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
            "指定期間(%s ～ %s)に races テーブルにレースが1件も登録されていません。",
            config.start_date,
            config.end_date,
        )
        logger.warning(
            "  オッズは「該当 race_id が races に存在する場合のみ」保存されます。"
            "先に同じ期間で --phase races を実行してから --phase odds を実行してください。"
        )
        if total_races and total_races > 0:
            logger.warning(
                "ヒント: races には全期間で %s 件ありますが、指定日には0件です。",
                total_races,
            )

    progress_key = get_progress_key(
        config.start_date, config.end_date, phase="odds", use_setup=config.use_setup
    )
    progress_runs = load_progress()
    resume_from_file_index: Optional[int] = None
    if progress_key in progress_runs:
        last = progress_runs[progress_key].get("last_file_index")
        if isinstance(last, int) and last > 0:
            resume_from_file_index = last
            logger.info(
                "レジューム(phase=odds): ファイル %s から再開（前回 %s ファイルまで処理済み）",
                last,
                last,
            )

    has_read_error = False
    try:
        if config.read_and_save_data:
            config.read_and_save_data(
                ReadAndSaveOptions(
                    readcount=readcount,
                    courses=config.courses,
                    phase="odds",
                    current_dataspec="RACE",
                    resume_from_file_index=resume_from_file_index,
                    progress_key=progress_key,
                    progress_run_info={
                        "start_date": str(config.start_date),
                        "end_date": str(config.end_date),
                        "phase": "odds",
                        "use_setup": config.use_setup,
                    },
                    option=config.option,
                    dump_file=config.dump_file,
                )
            )
    except Exception:
        has_read_error = True
        logger.error(
            "データ読み込みエラーが発生しました(phase=odds, データ種別=RACE)",
            exc_info=True,
        )

    # スキップされた race_id のサマリを出力
    flush_missing_race_id_summary()

    elapsed = time.monotonic() - started_at
    logger.info(
        "データ取得完了(phase=odds, データ種別=RACE): 処理時間 %s",
        format_elapsed(elapsed),
    )

    # 読み込みエラーが発生した場合はウォーターマークを更新しない
    if has_read_error:
        logger.warning(
            "読み込みエラーが発生したため etl_watermarks(phase=odds) を更新しない"
            "（次回実行時に再取得される）"
        )
    else:
        with config.engine.begin() as conn:
            set_etl_watermark(conn, "odds", datetime.now(timezone.utc))
        logger.debug("etl_watermarks(phase=odds)を更新しました")

    # 処理完了後に progress から今回のレコード数を取得
    progress_runs = load_progress()
    record_count_by_spec: Dict[str, int] = (
        progress_runs.get(progress_key, {}).get("record_count_by_spec") or {}
    )
    return emit_phase_metrics(
        "odds",
        elapsed,
        config.start_date,
        config.end_date,
        record_count_by_spec,
    )
