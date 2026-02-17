"""血統フェーズ（BLOD → BLDN / HN）のローダー（ダンプモード対応）.

DIFF/DIFN と同じ 2 段階取得方式:
  第 1 段階: BLOD で HN を取得（旧フォーマットだが HN のレイアウトは同一）
  第 2 段階: BLDN で HN を取得（Upsert で上書き、2023-08-08 以降提供分）

BLDN は 2023-08-08 以降に提供されたデータのみを返す可能性があるため、
BLOD で全期間をカバーし、BLDN で最新データを上書きする。
"""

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

# BLOD/BLDN（繁殖馬マスタ）は 1986 年以降のデータ。セットアップ時は全件取得のため
# fromtime を 1986-01-01 に固定する。
PEDIGREE_FROMTIME = "19860101000000"


def _dump_pedigree_stream(
    config: LoadConfig,
    dataspec: str,
    fromtime: str,
    dump_label: str,
    option: int,
    progress_key: str,
    dump_file_key: str,
) -> Optional[DumpResult]:
    """血統ストリームをダンプする（ダンプファイル再利用対応）.

    前回のダンプファイルが進捗に記録されており、ファイルが完全であれば再利用する。
    そうでなければ新規ダンプを実行し、パスを進捗に記録する。

    Args:
        config: ロード設定
        dataspec: データ種別（BLOD or BLDN）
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
        logger.warning("ダンプエラー(phase=pedigree, データ種別=%s): %s", dataspec, e)
        cleanup_dump(dump_path)
        return None


def load_pedigree_phase(
    config: LoadConfig,
    started_at: float,
) -> Dict[str, Any]:
    """血統フェーズ（BLOD → BLDN）を実行する（ダンプモード）.

    DIFF/DIFN と同じ 2 段階取得方式で繁殖馬マスタ（HN）を取得する。
    HN レコードのバイナリレイアウトは BLOD/BLDN で同一（251B）であるため、
    BLOD の HN もそのままパース可能である。

    第 1 段階: BLOD で HN を取得（全期間カバー）
    第 2 段階: BLDN で HN を取得（Upsert で上書き）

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
    progress_key = get_progress_key(
        config.start_date, config.end_date, phase="pedigree", use_setup=config.use_setup
    )

    # 第 1 段階: BLOD で取得（ダンプファイル再利用対応）
    dump_blod: Optional[str] = None
    blod_result = _dump_pedigree_stream(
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
        if progress_key in progress_runs:
            last = progress_runs[progress_key].get("last_file_index_blod")
            if isinstance(last, int) and last > 0:
                resume_blod = last
                logger.info(
                    "レジューム(phase=pedigree): ファイル %s から再開（前回 %s ファイルまで処理済み）",
                    last,
                    last,
                )
        logger.info(
            "取得・処理開始: データ種別=BLOD, option=%s, ファイル数=%s",
            option_pedigree,
            blod_result.read_count,
        )
        logger.info("  → レコード種別 HN → breeding_horses")
        try:
            if config.read_and_save_data:
                config.read_and_save_data(
                    ReadAndSaveOptions(
                        readcount=blod_result.read_count,
                        courses=config.courses,
                        phase="pedigree",
                        current_dataspec="BLOD",
                        resume_from_file_index=resume_blod,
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
                    )
                )
        except Exception:
            has_read_error = True
            logger.error(
                "データ読み込みエラーが発生しました(phase=pedigree, データ種別=BLOD)",
                exc_info=True,
            )
        progress_runs = load_progress()
        record_count_by_spec = (
            progress_runs.get(progress_key, {}).get("record_count_by_spec") or {}
        )
        elapsed = time.monotonic() - started_at
        logger.info(
            "データ取得完了(phase=pedigree, データ種別=BLOD): 処理時間 %s",
            format_elapsed(elapsed),
        )
    cleanup_dump(dump_blod)

    # 第 2 段階: BLDN（新フォーマット）で取得（ダンプファイル再利用対応）
    dump_bldn: Optional[str] = None
    bldn_result = _dump_pedigree_stream(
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
        if progress_key in progress_runs:
            last = progress_runs[progress_key].get("last_file_index_bldn")
            if isinstance(last, int) and last > 0:
                resume_bldn = last
                logger.info(
                    "レジューム(phase=pedigree): ファイル %s から再開（前回 %s ファイルまで処理済み）",
                    last,
                    last,
                )
        logger.info(
            "取得・処理開始: データ種別=BLDN, option=%s, ファイル数=%s",
            option_pedigree,
            bldn_result.read_count,
        )
        logger.info("  → レコード種別 HN → breeding_horses")
        try:
            if config.read_and_save_data:
                config.read_and_save_data(
                    ReadAndSaveOptions(
                        readcount=bldn_result.read_count,
                        courses=config.courses,
                        phase="pedigree",
                        current_dataspec="BLDN",
                        resume_from_file_index=resume_bldn,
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
                    )
                )
        except Exception:
            has_read_error = True
            logger.error(
                "データ読み込みエラーが発生しました(phase=pedigree, データ種別=BLDN)",
                exc_info=True,
            )
        progress_runs = load_progress()
        record_count_by_spec = (
            progress_runs.get(progress_key, {}).get("record_count_by_spec") or {}
        )
        elapsed = time.monotonic() - started_at
        logger.info(
            "データ取得完了(phase=pedigree, データ種別=BLDN): 処理時間 %s",
            format_elapsed(elapsed),
        )
    cleanup_dump(dump_bldn)

    # 読み込みエラーが発生した場合はウォーターマークを更新しない
    if has_read_error:
        logger.warning(
            "読み込みエラーが発生したため etl_watermarks(phase=pedigree) を更新しない"
            "（次回実行時に再取得される）"
        )
    else:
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
