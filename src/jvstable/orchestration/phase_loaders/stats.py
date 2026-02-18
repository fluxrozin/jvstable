"""出走別着度数フェーズ（SNAP → SNPN / CK）のローダー（ダンプモード対応）.

DIFF/DIFN と同じ 2 段階取得方式:
  第 1 段階: SNAP で CK を取得（旧フォーマット）
  第 2 段階: SNPN で CK を取得（新フォーマット、2023年8月以降提供分。Upsert で上書き）

CK データは 2004 年以降のデータのみ提供される。
"""

from __future__ import annotations

import logging
import time
from datetime import date, datetime, timedelta, timezone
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

# CK（出走別着度数）は 2004 年以降のデータ。セットアップ時は全件取得のため
# fromtime を 2004-01-01 に固定する。
STATS_FROMTIME = "20040101000000"


def _dump_stats_stream(
    config: LoadConfig,
    dataspec: str,
    fromtime: str,
    dump_label: str,
    option: int,
    progress_key: str,
    dump_file_key: str,
) -> Optional[DumpResult]:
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
            option=option,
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
        logger.warning("ダンプエラー(phase=stats, データ種別=%s): %s", dataspec, e)
        cleanup_dump(dump_path)
        return None


def load_stats_phase(
    config: LoadConfig,
    started_at: float,
) -> Dict[str, Any]:
    """出走別着度数フェーズ（SNAP → SNPN）を実行する（ダンプモード）.

    DIFF/DIFN と同じ 2 段階取得方式で CK レコードを取得する。

    第 1 段階: SNAP で CK を取得（全期間カバー）
    第 2 段階: SNPN で CK を取得（Upsert で上書き）

    Args:
        config: ロード設定
        started_at: 処理開始時刻（time.monotonic()）

    Returns:
        フェーズ完了時のメトリクス辞書
    """
    option_stats = 4 if config.use_setup else 1

    # CK データは 2004 年以降のみ提供。end_date が 2004-01-01 より前なら
    # 対応するレースが存在せず全件 FK 違反でスキップされるため、フェーズ自体を省略する
    if config.end_date < date(2004, 1, 1):
        logger.info(
            "stats フェーズをスキップ: end_date=%s が 2004-01-01 より前のため、"
            "CK データの対象レースが存在しない",
            config.end_date,
        )
        elapsed = time.monotonic() - started_at
        return emit_phase_metrics(
            "stats", elapsed, config.start_date, config.end_date, {}
        )

    # fromtime 決定: watermark があれば差分取得、なければユーザ指定日ベース（最低 2004 年）
    if config.fromtime_stats:
        stats_fromtime = config.fromtime_stats
    else:
        # CK データは 2004 年以降のみ提供されるため、2004-01-01 をフロアとする
        stats_start = max(config.start_date, date(2004, 1, 1))
        stats_fromtime = (stats_start - timedelta(days=1)).strftime("%Y%m%d") + "000000"

    record_count_by_spec: Dict[str, int] = {}
    has_read_error = False
    progress_key = get_progress_key(
        config.start_date, config.end_date, phase="stats", use_setup=config.use_setup
    )

    # 2004 年以前の期間を指定した場合のみ情報を出す
    if config.start_date < date(2004, 1, 1):
        logger.info(
            "CK データは 2004 年以降のデータのみ提供されるため、"
            "races フェーズ（1986年〜）より対象期間が狭くなる"
        )

    # setup モード（option=4）では SNPN が全期間をカバーするため SNAP は冗長。
    # 通常モード（option=1）では SNPN は 2023-08-08 以降に提供されたデータのみを
    # 返すため、それ以前の差分を SNAP でカバーする必要がある。
    skip_snap = config.use_setup

    # 第 1 段階: SNAP で取得（setup モードではスキップ）
    dump_snap: Optional[str] = None
    if skip_snap:
        logger.info("setup モードのため SNAP をスキップ（SNPN が全期間をカバーする）")
    else:
        snap_result = _dump_stats_stream(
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
            if progress_key in progress_runs:
                last = progress_runs[progress_key].get("last_file_index_snap")
                if isinstance(last, int) and last > 0:
                    resume_snap = last
                    logger.info(
                        "レジューム(phase=stats): ファイル %s から再開（前回 %s ファイルまで処理済み）",
                        last,
                        last,
                    )
            logger.info(
                "取得・処理開始: データ種別=SNAP, option=%s, ファイル数=%s",
                option_stats,
                snap_result.read_count,
            )
            logger.info("  → レコード種別 CK → race_entry_stats")
            try:
                if config.read_and_save_data:
                    config.read_and_save_data(
                        ReadAndSaveOptions(
                            readcount=snap_result.read_count,
                            courses=config.courses,
                            phase="stats",
                            current_dataspec="SNAP",
                            resume_from_file_index=resume_snap,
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
                        )
                    )
            except Exception:
                has_read_error = True
                logger.error(
                    "データ読み込みエラーが発生しました(phase=stats, データ種別=SNAP)",
                    exc_info=True,
                )
            progress_runs = load_progress()
            record_count_by_spec = (
                progress_runs.get(progress_key, {}).get("record_count_by_spec") or {}
            )
            elapsed = time.monotonic() - started_at
            logger.info(
                "データ取得完了(phase=stats, データ種別=SNAP): 処理時間 %s",
                format_elapsed(elapsed),
            )
        cleanup_dump(dump_snap)

    # 第 2 段階: SNPN（新フォーマット）で取得（ダンプファイル再利用対応）
    dump_snpn: Optional[str] = None
    snpn_result = _dump_stats_stream(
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
        if progress_key in progress_runs:
            last = progress_runs[progress_key].get("last_file_index_snpn")
            if isinstance(last, int) and last > 0:
                resume_snpn = last
                logger.info(
                    "レジューム(phase=stats): ファイル %s から再開（前回 %s ファイルまで処理済み）",
                    last,
                    last,
                )
        logger.info(
            "取得・処理開始: データ種別=SNPN, option=%s, ファイル数=%s",
            option_stats,
            snpn_result.read_count,
        )
        logger.info("  → レコード種別 CK → race_entry_stats")
        try:
            if config.read_and_save_data:
                config.read_and_save_data(
                    ReadAndSaveOptions(
                        readcount=snpn_result.read_count,
                        courses=config.courses,
                        phase="stats",
                        current_dataspec="SNPN",
                        resume_from_file_index=resume_snpn,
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
                    )
                )
        except Exception:
            has_read_error = True
            logger.error(
                "データ読み込みエラーが発生しました(phase=stats, データ種別=SNPN)",
                exc_info=True,
            )
        progress_runs = load_progress()
        record_count_by_spec = (
            progress_runs.get(progress_key, {}).get("record_count_by_spec") or {}
        )
        elapsed = time.monotonic() - started_at
        logger.info(
            "データ取得完了(phase=stats, データ種別=SNPN): 処理時間 %s",
            format_elapsed(elapsed),
        )
    cleanup_dump(dump_snpn)

    # etl_watermarks を更新（次回以降の差分取得用）
    # 読み込みエラーが発生した場合はウォーターマークを更新しない
    if has_read_error:
        logger.warning(
            "読み込みエラーが発生したため etl_watermarks(phase=stats) を更新しない"
            "（次回実行時に再取得される）"
        )
    else:
        with config.engine.begin() as conn:
            set_etl_watermark(conn, "stats", datetime.now(timezone.utc))
        logger.debug("etl_watermarks(phase=stats)を更新しました")

    elapsed = time.monotonic() - started_at
    return emit_phase_metrics(
        "stats",
        elapsed,
        config.start_date,
        config.end_date,
        record_count_by_spec,
    )
