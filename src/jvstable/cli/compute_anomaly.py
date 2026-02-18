"""compute-anomaly コマンド - DB 上の odds_win_history から異常検知特徴量を再算出する."""

from __future__ import annotations

import logging
import time
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from jvstable.cli._common import add_log_file_handler
from jvstable.cli.realtime import _detect_and_save_anomalies_v2
from jvstable.infra.database import create_engine_from_env

logger = logging.getLogger(__name__)


def _get_races_with_odds_history(
    engine: Any,
    start: date,
    end: date,
    race_id: str | None = None,
) -> list[dict[str, Any]]:
    """odds_win_history にデータがあるレース一覧を取得する."""
    with engine.connect() as conn:
        if race_id:
            result = conn.execute(
                text("""
                    SELECT DISTINCT r.race_id, r.race_date
                    FROM races r
                    INNER JOIN odds_win_history owh ON owh.race_id = r.race_id
                    WHERE r.race_id = :race_id
                    ORDER BY r.race_date
                """),
                {"race_id": race_id},
            )
        else:
            result = conn.execute(
                text("""
                    SELECT DISTINCT r.race_id, r.race_date
                    FROM races r
                    INNER JOIN odds_win_history owh ON owh.race_id = r.race_id
                    WHERE r.race_date >= :start AND r.race_date <= :end
                    ORDER BY r.race_date, r.race_id
                """),
                {"start": start, "end": end},
            )
        return [{"race_id": row[0], "race_date": row[1]} for row in result.fetchall()]


def compute_anomaly(
    start_date: str | None = None,
    end_date: str | None = None,
    race_id: str | None = None,
    log_file: str | None = None,
) -> None:
    """DB 上の odds_win_history から異常検知特徴量を再算出する.

    JV-Link への通信は行わず、既に保存済みの odds_win_history データのみを
    使用して _detect_and_save_anomalies_v2() を実行し、
    race_entries.odds_anomaly（JSONB）を上書き更新する。

    Args:
        start_date: 開始日（YYYY-MM-DD 形式。省略時は実行日の3日前）
        end_date: 終了日（YYYY-MM-DD 形式。省略時は実行日の3日後）
        race_id: 特定レースのみ処理（YYYYMMDDJJRR 形式）
        log_file: ログ出力先ファイルパス
    """
    add_log_file_handler(log_file)

    today = date.today()
    if start_date is None:
        start_date = (today - timedelta(days=3)).strftime("%Y-%m-%d")
        logger.info("--start-date 省略のため実行日の3日前 %s を使用", start_date)
    if end_date is None:
        end_date = (today + timedelta(days=3)).strftime("%Y-%m-%d")
        logger.info("--end-date 省略のため実行日の3日後 %s を使用", end_date)

    try:
        start = datetime.strptime(start_date, "%Y-%m-%d").date()
        end = datetime.strptime(end_date, "%Y-%m-%d").date()
    except ValueError as e:
        logger.error("日付の形式が正しくない: %s", e)
        return

    if start > end:
        logger.error("開始日が終了日より後になっている: %s > %s", start_date, end_date)
        return

    engine = create_engine_from_env()

    races = _get_races_with_odds_history(engine, start, end, race_id)
    if not races:
        if race_id:
            logger.warning(
                "指定レースに odds_win_history のデータが存在しない: %s", race_id
            )
        else:
            logger.warning(
                "対象期間に odds_win_history のデータが存在しない（%s ～ %s）",
                start,
                end,
            )
        return

    total = len(races)
    logger.info(
        "compute-anomaly 開始: %s ～ %s, 対象レース数=%d",
        start,
        end,
        total,
    )

    computed = 0
    failed = 0
    run_start = time.monotonic()

    for i, race in enumerate(races, 1):
        rid: str = race["race_id"]
        try:
            with engine.connect() as conn:
                _detect_and_save_anomalies_v2(conn, rid)
                conn.commit()
                computed += 1
        except SQLAlchemyError:
            failed += 1
            logger.warning("[%d/%d] DB エラー: %s", i, total, rid, exc_info=True)
        except Exception:
            failed += 1
            logger.warning("[%d/%d] 予期しないエラー: %s", i, total, rid, exc_info=True)

        if i % 100 == 0 or i == total:
            elapsed = time.monotonic() - run_start
            rate = i / elapsed if elapsed > 0 else 0
            logger.info(
                "進捗: %d/%d（算出=%d, 失敗=%d, 経過=%.0fs, %.1f件/s）",
                i,
                total,
                computed,
                failed,
                elapsed,
                rate,
            )

    elapsed = time.monotonic() - run_start
    logger.info(
        "compute-anomaly 完了: 算出=%d, 失敗=%d, 所要時間=%.1fs",
        computed,
        failed,
        elapsed,
    )
