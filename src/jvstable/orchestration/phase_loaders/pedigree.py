"""血統フェーズ（BLDN / HN）のローダー（ダンプモード対応）."""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from jvstable.core.models import ReadAndSaveOptions
from jvstable.infra.database import set_etl_watermark
from jvstable.infra.dump_reader import is_dump_complete, result_from_dump_file
from jvstable.orchestration.metrics import emit_phase_metrics, format_elapsed
from jvstable.orchestration.phase_loaders._config import LoadConfig
from jvstable.orchestration.progress import (
    get_progress_key,
    load_progress,
    save_progress_run,
)

logger = logging.getLogger(__name__)

# BLDN（繁殖馬マスタ）は 1986 年以降のデータ。セットアップ時は全件取得のため fromtime を 1986-01-01 に固定する。
PEDIGREE_FROMTIME = "19860101000000"


def load_pedigree_phase(
    config: LoadConfig,
    started_at: float,
) -> Dict[str, Any]:
    """血統フェーズ（BLDN → HN）を実行する（ダンプモード）.

    BLDN ストリームで繁殖馬マスタ（HN）を取得し、breeding_horses に投入する。
    DIFF/DIFN とは別ストリームのため、masters とは独立したフェーズとして実行する。

    Args:
        config: ロード設定
        started_at: 処理開始時刻（time.monotonic()）

    Returns:
        フェーズ完了時のメトリクス辞書
    """
    option_pedigree = 4 if config.use_setup else 1
    pedigree_fromtime = config.fromtime_pedigree or PEDIGREE_FROMTIME

    record_count_by_spec: Dict[str, int] = {}

    # ダンプモード: BLDN ストリームをダンプ（ダンプファイル再利用対応）
    progress_key = get_progress_key(
        config.start_date, config.end_date, phase="pedigree", use_setup=config.use_setup
    )
    progress_data = load_progress().get(progress_key, {})
    existing_dump = progress_data.get("dump_file")

    if existing_dump and is_dump_complete(existing_dump):
        logger.info("前回のダンプファイルを再利用: %s (データ種別=BLDN)", existing_dump)
        dump_path = existing_dump
        dump_result = result_from_dump_file(existing_dump)
    else:
        if existing_dump and os.path.exists(existing_dump):
            os.unlink(existing_dump)
        dump_dir = Path("data") / "dump"
        dump_dir.mkdir(parents=True, exist_ok=True)
        dump_path = str(dump_dir / f"BLDN_pedigree_{int(time.time())}.jsonl")

        try:
            dump_result = config.api.dump_data(
                dataspec="BLDN",
                fromtime=pedigree_fromtime,
                option=option_pedigree,
                output_path=dump_path,
            )
            # ダンプ成功 → パスを進捗に保存
            save_progress_run(progress_key, {"dump_file": dump_path})
        except Exception as e:
            logger.warning("BLDN ダンプエラー: %s", e)
            if os.path.exists(dump_path):
                os.unlink(dump_path)
            with config.engine.begin() as conn:
                set_etl_watermark(conn, "pedigree", datetime.now(timezone.utc))
            elapsed = time.monotonic() - started_at
            return emit_phase_metrics(
                "pedigree", elapsed, config.start_date, config.end_date, {}
            )

    try:
        if dump_result.return_code == 0 and dump_result.read_count > 0:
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
                dump_result.read_count,
            )
            if config.read_and_save_data:
                config.read_and_save_data(
                    ReadAndSaveOptions(
                        readcount=dump_result.read_count,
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
                        dump_file=dump_path,
                    )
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
        else:
            logger.info("該当するデータがありません(phase=pedigree)")
        # 成功 → ダンプファイルを削除
        if os.path.exists(dump_path):
            os.unlink(dump_path)
    except Exception:
        # エラー時はダンプファイルを保持（レジュームで再利用するため）
        raise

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
