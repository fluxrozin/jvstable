"""load-timeseries-odds コマンド - 過去の時系列オッズを日付範囲指定で一括取得する."""

from __future__ import annotations

import logging
import time
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from jvstable.cli._common import add_log_file_handler
from jvstable.cli.realtime import (
    _check_db_connection,
    _detect_and_save_anomalies_v2,
    _fetch_and_save_timeseries_odds,
)
from jvstable.infra.database import create_engine_from_env
from jvstable.infra.jra_api import JRAVanAPI

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)

# レース間のスリープ（秒）: JV-Link への連続アクセスを抑制する
DEFAULT_INTERVAL_SEC = 1.0

# 日付間のスリープ（秒）: 日付が切り替わるごとに少し長く休む
DATE_BOUNDARY_SLEEP_SEC = 3.0


def _count_existing_history(
    race_id: str,
    engine: Engine,
) -> int:
    """odds_win_history に既に保存済みの行数を返す."""
    with engine.connect() as conn:
        result = conn.execute(
            text("SELECT COUNT(*) FROM odds_win_history WHERE race_id = :race_id"),
            {"race_id": race_id},
        )
        return result.scalar() or 0


def _get_races_in_range(
    engine: Engine,
    start: date,
    end: date,
) -> list[dict[str, Any]]:
    """指定日付範囲内のレース一覧を取得する."""
    with engine.connect() as conn:
        result = conn.execute(
            text("""
                SELECT race_id, course_cd, race_number, race_date
                FROM races
                WHERE race_date >= :start AND race_date <= :end
                ORDER BY race_date, course_cd, race_number
            """),
            {"start": start, "end": end},
        )
        return [
            {
                "race_id": row[0],
                "course_cd": row[1],
                "race_number": row[2],
                "race_date": row[3],
            }
            for row in result.fetchall()
        ]


def load_timeseries_odds(
    start_date: str | None,
    end_date: str | None,
    log_file: str | None = None,
    *,
    with_anomaly: bool = False,
    force: bool = False,
    interval: float = DEFAULT_INTERVAL_SEC,
) -> None:
    """過去の時系列オッズ（0B41）を日付範囲指定で一括取得する.

    JVRTOpen を使用してレースごとに 0B41 データを取得し、
    odds_win_history テーブルに保存する。データフローは realtime コマンドの
    _fetch_and_save_timeseries_odds と同一である。

    Args:
        start_date: 開始日（YYYY-MM-DD 形式。省略時は実行日の3日前）
        end_date: 終了日（YYYY-MM-DD 形式。省略時は実行日の3日後）
        log_file: ログ出力先ファイルパス
        with_anomaly: True の場合、取得後にオッズ異常検知（8特徴量）も算出する
        force: True の場合、既に odds_win_history にデータがあるレースもスキップせず再取得する
        interval: レース間のスリープ秒数（JV-Link への負荷を抑制する）
    """
    add_log_file_handler(log_file)

    # 日付パース（load_data と同様のデフォルト処理）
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
        logger.error("日付の形式が正しくありません: %s", e)
        return

    if start > end:
        logger.error("開始日が終了日より後になっている: %s > %s", start_date, end_date)
        return

    logger.info(
        "load-timeseries-odds 開始: %s ～ %s (anomaly=%s, force=%s, interval=%.1fs)",
        start,
        end,
        with_anomaly,
        force,
        interval,
    )

    # JV-Link API 初期化
    try:
        api = JRAVanAPI(app_id="JVSTABLE")
    except RuntimeError as e:
        logger.error("JV-Link 初期化失敗: %s", e)
        return

    engine = create_engine_from_env()
    _check_db_connection(engine)

    # 対象レースを取得
    races = _get_races_in_range(engine, start, end)
    if not races:
        logger.warning(
            "対象期間にレースが見つからない（%s ～ %s）。"
            "load-data --phase races が未実行の可能性がある",
            start,
            end,
        )
        return

    total = len(races)
    logger.info("対象レース数: %d", total)

    # 統計カウンタ
    processed = 0
    skipped = 0
    saved_total = 0
    failed = 0
    anomaly_computed = 0
    prev_race_date: date | None = None
    run_start = time.monotonic()

    for i, race in enumerate(races, 1):
        race_id: str = race["race_id"]
        race_date: date = race["race_date"]

        # 日付が変わったタイミングで少し長めに休む
        if prev_race_date is not None and race_date != prev_race_date:
            logger.info("--- 日付切り替え: %s → %s ---", prev_race_date, race_date)
            time.sleep(DATE_BOUNDARY_SLEEP_SEC)
        prev_race_date = race_date

        # レジューム: 既にデータがあるレースはスキップ（--force で無効化）
        if not force:
            existing = _count_existing_history(race_id, engine)
            if existing > 0:
                skipped += 1
                if skipped <= 10 or skipped % 100 == 0:
                    logger.debug(
                        "[%d/%d] スキップ: %s（既存 %d 行）",
                        i,
                        total,
                        race_id,
                        existing,
                    )
                continue

        # 0B41 取得・保存
        try:
            with engine.connect() as conn:
                saved = _fetch_and_save_timeseries_odds(conn, api, race)
                if saved > 0:
                    saved_total += saved
                    processed += 1

                    # 異常検知特徴量の算出
                    if with_anomaly:
                        try:
                            _detect_and_save_anomalies_v2(conn, race_id)
                            anomaly_computed += 1
                        except Exception:
                            logger.warning(
                                "異常検知の算出に失敗: race=%s",
                                race_id,
                                exc_info=True,
                            )
                else:
                    # 0B41 データなし（レース未確定、発売前など）
                    pass

                conn.commit()
        except SQLAlchemyError:
            failed += 1
            logger.warning("[%d/%d] DB エラー: %s", i, total, race_id, exc_info=True)
        except Exception:
            failed += 1
            logger.warning(
                "[%d/%d] 予期しないエラー: %s", i, total, race_id, exc_info=True
            )

        # 進捗ログ（100 件ごと、または最後の1件）
        if i % 100 == 0 or i == total:
            elapsed = time.monotonic() - run_start
            rate = i / elapsed if elapsed > 0 else 0
            logger.info(
                "進捗: %d/%d（取得=%d, スキップ=%d, 失敗=%d, "
                "保存行数=%d, 経過=%.0fs, %.1f件/s）",
                i,
                total,
                processed,
                skipped,
                failed,
                saved_total,
                elapsed,
                rate,
            )

        # レート制限: レース間スリープ
        if i < total and interval > 0:
            time.sleep(interval)

    elapsed = time.monotonic() - run_start
    logger.info(
        "load-timeseries-odds 完了: "
        "取得=%d, スキップ=%d, 失敗=%d, "
        "保存行数=%d, 異常検知=%d, 所要時間=%.1fs",
        processed,
        skipped,
        failed,
        saved_total,
        anomaly_computed,
        elapsed,
    )
