"""派生カラム（interval_days, post_pace_position_4c_ratio, post_speed_figure）の一括計算.

ETL 完了後に race_entries テーブルの派生カラムを一括更新する。
これらのカラムは事後情報（レース結果確定後）を基に計算される。
"""

import logging
from datetime import date
from typing import Literal

from sqlalchemy import text
from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)

# 対象カラム名の型定義
DerivedColumnTarget = Literal[
    "interval_days",
    "post_pace_position_4c_ratio",
    "post_speed_figure",
    "all",
]


def update_interval_days(
    engine: Engine,
    *,
    force: bool = False,
    since_date: date | None = None,
) -> int:
    """
    race_entries.interval_days（前走からの日数）を一括計算して更新する.

    前走の定義: 同一馬・対象レースより前のレースのうち、
    post_final_position IS NOT NULL または exception_cd IN ('4','5','6') のもの。
    出走取消・除外（exception_cd IN ('1','2','3')）は前走に含めない。

    Args:
        engine: SQLAlchemy エンジン
        force: True の場合、既に値がある行も再計算する（IS NULL 条件を外す）
        since_date: 指定した日付以降の race_entries のみ更新対象とする

    Returns:
        更新した行数
    """
    mode = "強制再計算" if force else "未計算分のみ"
    if since_date:
        mode += f"（{since_date} 以降）"
    logger.info("interval_days（前走からの日数）の一括計算を開始しています（%s）", mode)

    null_condition = "" if force else "AND re.interval_days IS NULL"
    date_condition = ""
    params: dict[str, date] = {}
    if since_date:
        date_condition = "AND re.race_date >= :since_date"
        params["since_date"] = since_date

    with engine.begin() as conn:
        result = conn.execute(
            text(f"""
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
                  {null_condition}
                  {date_condition}
                  AND p.prev_race_date IS NOT NULL
            """),
            params,
        )
        rowcount = result.rowcount or 0
        logger.info("interval_days を %s 件更新しました", rowcount)
        return rowcount


def update_post_pace_position_4c_ratio(
    engine: Engine,
    *,
    force: bool = False,
    since_date: date | None = None,
) -> int:
    """
    race_entries.post_pace_position_4c_ratio（4コーナー順位率）を一括計算して更新する.

    定義: docs/database/50-ml-features.md

    Args:
        engine: SQLAlchemy エンジン
        force: True の場合、既に値がある行も再計算する（IS NULL 条件を外す）
        since_date: 指定した日付以降の race_entries のみ更新対象とする

    Returns:
        更新した行数
    """
    mode = "強制再計算" if force else "未計算分のみ"
    if since_date:
        mode += f"（{since_date} 以降）"
    logger.info("post_pace_position_4c_ratio の一括計算を開始しています（%s）", mode)

    null_condition = "" if force else "AND re.post_pace_position_4c_ratio IS NULL"
    date_condition = ""
    params: dict[str, date] = {}
    if since_date:
        date_condition = "AND re.race_date >= :since_date"
        params["since_date"] = since_date

    with engine.begin() as conn:
        result = conn.execute(
            text(f"""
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
                  {null_condition}
                  {date_condition}
                  AND re.post_position_4c IS NOT NULL
            """),
            params,
        )
        rowcount = result.rowcount or 0
        logger.info("post_pace_position_4c_ratio を %s 件更新しました", rowcount)
        return rowcount


def update_post_speed_figure(
    engine: Engine,
    *,
    force: bool = False,
    since_date: date | None = None,
) -> int:
    """
    race_entries.post_speed_figure（スピード指数）を一括計算して更新する.

    定義: docs/database/50-ml-features.md

    Args:
        engine: SQLAlchemy エンジン
        force: True の場合、既に値がある行も再計算する（IS NULL 条件を外す）
        since_date: 指定した日付以降の race_entries のみ更新対象とする

    Returns:
        更新した行数
    """
    mode = "強制再計算" if force else "未計算分のみ"
    if since_date:
        mode += f"（{since_date} 以降）"
    logger.info("post_speed_figure の一括計算を開始しています（%s）", mode)

    null_condition = "" if force else "AND re.post_speed_figure IS NULL"
    date_condition = ""
    params: dict[str, date] = {}
    if since_date:
        date_condition = "AND re.race_date >= :since_date"
        params["since_date"] = since_date

    with engine.begin() as conn:
        result = conn.execute(
            text(f"""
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
                  {null_condition}
                  {date_condition}
                  AND re.post_time_sec IS NOT NULL
                  AND re.post_time_sec > 0
            """),
            params,
        )
        rowcount = result.rowcount or 0
        logger.info("post_speed_figure を %s 件更新しました", rowcount)
        return rowcount


def update_all_derived_columns(
    engine: Engine,
    *,
    force: bool = False,
    since_date: date | None = None,
) -> dict[str, int]:
    """
    すべての派生カラムを一括更新する.

    Args:
        engine: SQLAlchemy エンジン
        force: True の場合、既に値がある行も再計算する（IS NULL 条件を外す）
        since_date: 指定した日付以降の race_entries のみ更新対象とする

    Returns:
        各カラムの更新行数を格納した辞書
    """
    return {
        "interval_days": update_interval_days(
            engine, force=force, since_date=since_date
        ),
        "post_pace_position_4c_ratio": update_post_pace_position_4c_ratio(
            engine, force=force, since_date=since_date
        ),
        "post_speed_figure": update_post_speed_figure(
            engine, force=force, since_date=since_date
        ),
    }


def update_derived_column(
    engine: Engine,
    target: DerivedColumnTarget,
    *,
    force: bool = False,
    since_date: date | None = None,
) -> dict[str, int]:
    """
    指定した派生カラムを更新する.

    Args:
        engine: SQLAlchemy エンジン
        target: 更新対象（interval_days, post_pace_position_4c_ratio,
                post_speed_figure, all）
        force: True の場合、既に値がある行も再計算する（IS NULL 条件を外す）
        since_date: 指定した日付以降の race_entries のみ更新対象とする

    Returns:
        各カラムの更新行数を格納した辞書
    """
    if target == "all":
        return update_all_derived_columns(engine, force=force, since_date=since_date)
    elif target == "interval_days":
        return {
            "interval_days": update_interval_days(
                engine, force=force, since_date=since_date
            )
        }
    elif target == "post_pace_position_4c_ratio":
        return {
            "post_pace_position_4c_ratio": update_post_pace_position_4c_ratio(
                engine, force=force, since_date=since_date
            )
        }
    elif target == "post_speed_figure":
        return {
            "post_speed_figure": update_post_speed_figure(
                engine, force=force, since_date=since_date
            )
        }
    else:
        msg = f"不明な target: {target}"
        raise ValueError(msg)
