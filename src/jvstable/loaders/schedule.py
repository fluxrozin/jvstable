"""開催スケジュール（YS）の反映.

YS → races テーブルへの反映を行う。
- data_division='9'（開催中止）: 該当日・場の全レースを中止扱いに更新し、
  race_entries にも data_division を伝播する
- data_division='0'（削除）: 該当日・場の全レースの data_division を '0' に更新し、
  race_entries にも data_division を伝播する
- その他: weekday_cd を更新し、race_entries の冗長フィールドを再同期する
"""

from __future__ import annotations

import json
import logging
from typing import Any, Dict

from sqlalchemy import text

from jvstable.loaders.races.entries import sync_race_entries_redundant_by_prefix

logger = logging.getLogger(__name__)


def apply_ys_schedule(
    conn: Any,
    record: Dict[str, Any],
) -> int:
    """YS（開催スケジュール）を races に反映する.

    RACE_ID2（レース番号なし）の race_id_prefix で一致する全レースを更新する。

    data_division の値に応じて:
      '9'（開催中止）: 全レースの data_division を '9' に更新
      '0'（削除）    : 全レースの data_division を '0' に更新
      その他         : weekday_cd を更新

    graded_races（重賞案内）が存在する場合は、該当レースの graded_race_info を更新する。
    重賞案内の toku_num（特別競走番号）が一致するレースに対して個別に反映する。

    Args:
        conn: SQLAlchemy 接続（トランザクション内）
        record: parse_ys() の返り値

    Returns:
        更新された行数の合計
    """
    prefix = record.get("race_id_prefix")
    if not prefix:
        return 0

    data_division = record.get("data_division")
    weekday_cd = record.get("weekday_cd")
    total_count = 0

    if data_division == "9":
        # 開催中止: 全レースの data_division を '9' に更新
        r = conn.execute(
            text("""
                UPDATE races SET
                    data_division = '9'
                WHERE race_id LIKE :prefix_pattern
            """),
            {"prefix_pattern": prefix + "%"},
        )
        total_count += r.rowcount
        if r.rowcount > 0:
            # P3: race_entries にも中止フラグを伝播
            re = conn.execute(
                text("""
                    UPDATE race_entries SET
                        data_division = '9'
                    WHERE race_id LIKE :prefix_pattern
                """),
                {"prefix_pattern": prefix + "%"},
            )
            logger.info(
                "YS: 開催中止を反映 prefix=%s, 更新レース数=%d, 更新出走馬数=%d",
                prefix,
                r.rowcount,
                re.rowcount,
            )
        return total_count

    if data_division == "0":
        # 削除: 全レースの data_division を '0' に更新
        r = conn.execute(
            text("""
                UPDATE races SET
                    data_division = '0'
                WHERE race_id LIKE :prefix_pattern
            """),
            {"prefix_pattern": prefix + "%"},
        )
        total_count += r.rowcount
        if r.rowcount > 0:
            # P3: race_entries にも削除フラグを伝播
            re = conn.execute(
                text("""
                    UPDATE race_entries SET
                        data_division = '0'
                    WHERE race_id LIKE :prefix_pattern
                """),
                {"prefix_pattern": prefix + "%"},
            )
            logger.info(
                "YS: レコード削除を反映 prefix=%s, 更新レース数=%d, 更新出走馬数=%d",
                prefix,
                r.rowcount,
                re.rowcount,
            )
        return total_count

    # 通常の更新: weekday_cd を全レースに反映
    if weekday_cd:
        r = conn.execute(
            text("""
                UPDATE races SET
                    weekday_cd = COALESCE(:weekday_cd, weekday_cd)
                WHERE race_id LIKE :prefix_pattern
            """),
            {
                "prefix_pattern": prefix + "%",
                "weekday_cd": weekday_cd,
            },
        )
        total_count += r.rowcount

    # 重賞案内（graded_races）の反映
    graded_races = record.get("graded_races")
    if graded_races:
        total_count += _apply_graded_races(conn, prefix, graded_races)

    # P2: races 更新後に race_entries の冗長フィールド（track_cd 等）を再同期
    sync_race_entries_redundant_by_prefix(conn, prefix)

    return total_count


def _apply_graded_races(
    conn: Any,
    prefix: str,
    graded_races: list[Dict[str, Any]],
) -> int:
    """重賞案内を個別レースに反映する.

    toku_num（特別競走番号）を持つレースに対して graded_race_info を更新する。
    toku_num は RA レコード由来で races テーブルの graded_race_info JSONB 内の
    先頭要素として格納されている（[toku_num, nkai] 形式）。

    Args:
        conn: SQLAlchemy 接続
        prefix: race_id プレフィックス（YYYYKKJJRR 10文字）
        graded_races: 重賞案内のリスト（最大3件）

    Returns:
        更新された行数
    """
    count = 0
    for info in graded_races:
        toku_num = info.get("toku_num")
        if not toku_num:
            continue
        nkai = info.get("nkai")
        graded_json = json.dumps([toku_num, nkai])
        grade_cd = info.get("grade_cd")
        weight_class_cd = info.get("weight_class_cd")
        qualification_cd = info.get("qualification_cd")

        # graded_race_info の toku_num（先頭要素）が一致するレースを更新
        # RA 未着の場合は graded_race_info が NULL なので、
        # toku_num 一致条件では更新されない（RA 着後の補完を期待する設計）
        r = conn.execute(
            text("""
                UPDATE races SET
                    graded_race_info = CAST(:graded_json AS jsonb),
                    grade_cd = COALESCE(:grade_cd, grade_cd),
                    weight_class_cd = COALESCE(:weight_class_cd, weight_class_cd),
                    qualification_cd = COALESCE(:qualification_cd, qualification_cd)
                WHERE race_id LIKE :prefix_pattern
                  AND graded_race_info IS NOT NULL
                  AND graded_race_info->>0 = :toku_num
            """),
            {
                "prefix_pattern": prefix + "%",
                "graded_json": graded_json,
                "grade_cd": grade_cd,
                "weight_class_cd": weight_class_cd,
                "qualification_cd": qualification_cd,
                "toku_num": toku_num,
            },
        )
        count += r.rowcount
    return count
