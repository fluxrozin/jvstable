"""派生カラム（interval_days, post_pace_position_4c_ratio, post_speed_figure）の一括計算.

ETL 完了後に race_entries テーブルの派生カラムを一括更新する。
これらのカラムは事後情報（レース結果確定後）を基に計算される。
"""

import logging

from sqlalchemy import text
from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)


def update_interval_days(engine: Engine) -> int:
    """
    race_entries.interval_days（前走からの日数）を一括計算して更新する.

    前走の定義: 同一馬・対象レースより前のレースのうち、
    post_final_position IS NOT NULL または exception_cd IN ('4','5','6') のもの。
    出走取消・除外（exception_cd IN ('1','2','3')）は前走に含めない。

    Returns:
        更新した行数
    """
    logger.info("interval_days（前走からの日数）の一括計算を開始しています")
    with engine.begin() as conn:
        # 相関サブクエリだと行数分の評価で重いため、
        # ウィンドウ関数で「直前の有効前走日」を一括計算してから UPDATE する
        result = conn.execute(
            text("""
                WITH with_prev AS (
                    SELECT horse_cd, race_date,
                        MAX(race_date) FILTER (
                            WHERE post_final_position IS NOT NULL
                               OR exception_cd IN ('4', '5', '6')
                        ) OVER (
                            PARTITION BY horse_cd
                            ORDER BY race_date
                            ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
                        ) AS prev_race_date
                    FROM race_entries
                )
                UPDATE race_entries re
                SET interval_days = (re.race_date - p.prev_race_date)::INTEGER
                FROM with_prev p
                WHERE re.horse_cd = p.horse_cd
                  AND re.race_date = p.race_date
                  AND re.interval_days IS NULL
                  AND p.prev_race_date IS NOT NULL
            """)
        )
        rowcount = result.rowcount or 0
        if rowcount > 0:
            logger.info("interval_days を %s 件更新しました", rowcount)
        return rowcount


def update_post_pace_position_4c_ratio(engine: Engine) -> int:
    """
    race_entries.post_pace_position_4c_ratio（4コーナー順位率）を一括計算して更新する.

    定義: docs/database/50-ml-features.md

    Returns:
        更新した行数
    """
    logger.info("post_pace_position_4c_ratio の一括計算を開始しています")
    with engine.begin() as conn:
        result = conn.execute(
            text("""
                UPDATE race_entries re
                SET post_pace_position_4c_ratio =
                    CASE
                        WHEN re.post_position_4c IS NOT NULL AND r.starter_count > 1
                        THEN (re.post_position_4c - 1)::DECIMAL / (r.starter_count - 1)
                        WHEN re.post_position_4c IS NOT NULL AND r.starter_count = 1
                        THEN 0
                        ELSE NULL
                    END
                FROM races r
                WHERE re.race_id = r.race_id
                  AND re.post_pace_position_4c_ratio IS NULL
                  AND re.post_position_4c IS NOT NULL
            """)
        )
        rowcount = result.rowcount or 0
        if rowcount > 0:
            logger.info("post_pace_position_4c_ratio を %s 件更新しました", rowcount)
        return rowcount


def update_post_speed_figure(engine: Engine) -> int:
    """
    race_entries.post_speed_figure（スピード指数）を一括計算して更新する.

    定義: docs/database/50-ml-features.md

    Returns:
        更新した行数
    """
    logger.info("post_speed_figure の一括計算を開始しています")
    with engine.begin() as conn:
        result = conn.execute(
            text("""
                UPDATE race_entries re
                SET post_speed_figure = (
                    CASE
                        WHEN r.distance <= 1200 THEN 70.0
                        WHEN r.distance <= 1600 THEN 95.0
                        WHEN r.distance <= 2000 THEN 120.0
                        WHEN r.distance <= 2400 THEN 145.0
                        ELSE 170.0
                    END
                    - re.post_time_sec
                    + (r.distance - 1600) * 0.06
                    + CASE r.track_condition_cd
                        WHEN '1' THEN 0
                        WHEN '2' THEN -1
                        WHEN '3' THEN -2
                        WHEN '4' THEN -3
                        ELSE 0
                      END
                ) * -1 + 80
                FROM races r
                WHERE re.race_id = r.race_id
                  AND re.post_speed_figure IS NULL
                  AND re.post_time_sec IS NOT NULL
            """)
        )
        rowcount = result.rowcount or 0
        if rowcount > 0:
            logger.info("post_speed_figure を %s 件更新しました", rowcount)
        return rowcount


def update_all_derived_columns(engine: Engine) -> dict[str, int]:
    """
    すべての派生カラムを一括更新する.

    Returns:
        各カラムの更新行数を格納した辞書
    """
    return {
        "interval_days": update_interval_days(engine),
        "post_pace_position_4c_ratio": update_post_pace_position_4c_ratio(engine),
        "post_speed_figure": update_post_speed_figure(engine),
    }
