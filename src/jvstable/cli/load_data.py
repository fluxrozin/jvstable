"""load-data コマンド."""

import json
import logging
import time
from datetime import datetime
from typing import Literal

from jvstable.cli._common import DAYS_5_YEARS, add_log_file_handler
from jvstable.data_loader import DataLoader
from jvstable.orchestration.metrics import METRICS_PREFIX

logger = logging.getLogger(__name__)


def load_data(
    start_date: str,
    end_date: str,
    courses: str | None = None,
    log_file: str | None = None,
    *,
    phase: Literal["masters", "races", "odds", "mining"] | None = None,
    setup: bool = False,
    incremental: bool = False,
) -> None:
    """
    データを取得して保存.

    Args:
        start_date: 開始日（YYYY-MM-DD形式。--incremental 時は RACE 系で無視され DB の最大日付以降となる）
        end_date: 終了日（YYYY-MM-DD形式。--incremental 時も必須）
        courses: 競馬場コード（カンマ区切りの文字列、例: "01,02,03"）
        log_file: ログ出力先ファイルパス（省略時はコンソールのみ）
        phase: None=レース・出走馬→オッズ→マイニングを一連で実行（既定）,
               "masters"=マスタのみ（DIFF→DIFN）,
               "races"=レース・出走馬のみ（RACE）,
               "odds"=オッズ・払戻・票数のみ（RACE）,
               "mining"=マイニング予想のみ（MING）
        setup: True の場合、RACE およびマスタ（DIFF/DIFN）をセットアップデータ（option=4）で取得する。
               初回構築時に推奨。全履歴を一括ストリームし、保持期間制限を避けつつ整合性を確保できる。
        incremental: True の場合、DB の水準（etl_watermarks または races.date MAX）以降のみ取得する。空 DB ではエラー。
    """
    add_log_file_handler(log_file)
    try:
        start = datetime.strptime(start_date, "%Y-%m-%d").date()
        end = datetime.strptime(end_date, "%Y-%m-%d").date()
    except ValueError as e:
        logger.error("日付の形式が正しくありません: %s", e)
        return

    course_list = None
    if courses:
        course_list = [c.strip() for c in courses.split(",")]

    if (end - start).days > DAYS_5_YEARS:
        logger.warning(
            "指定期間が5年を超えています（%s ～ %s）。"
            "初回フルロードは5年ずつ分割実行することを推奨します。",
            start_date,
            end_date,
        )

    loader = DataLoader()
    run_start = time.monotonic()
    phase_results: list[dict] = []
    try:
        if phase is None:
            # フェーズ未指定: races → odds → mining を一連で実行する（masters は含めない）
            for ph in ("races", "odds", "mining"):
                r = loader.load_race_data(
                    start,
                    end,
                    course_list,
                    phase=ph,
                    use_setup_for_race=setup,
                    incremental=incremental,
                )
                if r is not None:
                    phase_results.append(r)
        else:
            r = loader.load_race_data(
                start,
                end,
                course_list,
                phase=phase,
                use_setup_for_race=setup,
                incremental=incremental,
            )
            if r is not None:
                phase_results.append(r)
        run_elapsed = time.monotonic() - run_start
        merged_rcs: dict[str, int] = {}
        for p in phase_results:
            for spec, n in (p.get("record_count_by_spec") or {}).items():
                merged_rcs[spec] = merged_rcs.get(spec, 0) + n
        run_summary = {
            "event": "run_summary",
            "elapsed_sec": round(run_elapsed, 2),
            "phases": [p["phase"] for p in phase_results],
            "record_count_by_spec": merged_rcs,
            "start_date": str(start),
            "end_date": str(end),
            "incremental": incremental,
        }
        logger.info("%s%s", METRICS_PREFIX, json.dumps(run_summary, ensure_ascii=False))
    except ValueError as e:
        if incremental and "初回は" in str(e):
            logger.error("%s", e)
        else:
            raise
    except Exception:
        logger.exception("load_race_data で未処理の例外が発生したため終了する")
        raise
