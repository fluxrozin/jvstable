"""データ整合性チェックモジュール.

DB 内部の一貫性を検証する。

**エラー（構造的不整合 — all_ok に影響）**:
1. race_entries.race_date と races.race_date の不一致
2. race_entries の重複
3. 冗長フィールドの同期ずれ（course_cd/track_cd/distance/track_condition_cd）
4. odds/payouts/odds_win_history の race_date 不一致
5. race_entry_stats 行欠落（2004 年以降 · JRA 確定出走）
6. race_entry_stats PiT 違反（horse_finish_jra · Vanguard 合意 v1.1 監査式）

**警告（データ品質 — all_ok に影響しない）**:
5. 出走馬 0 頭のレース
6. 確定成績が未登録の過去レース
7. 状態遷移の矛盾（exception_cd と着順/is_cancelled）
8. 孤立レコード（FK なしテーブルの参照先不在）
9. data_division の確定遷移停滞（速報=2のまま）

不整合が検出された場合は error_logs テーブルに記録する。
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from jvstable.infra.error_logging import upsert_etl_error

logger = logging.getLogger(__name__)

# 各チェックで返す詳細行の上限
_DETAIL_LIMIT = 100


# ---------------------------------------------------------------------------
# 個別チェック関数
# ---------------------------------------------------------------------------


def _check_race_date_mismatches(conn: Any) -> list[dict[str, Any]]:
    """race_entries.race_date と races.race_date の不一致を検出する."""
    rows = conn.execute(
        text("""
            SELECT re.race_id,
                   re.race_date::text AS entries_date,
                   r.race_date::text  AS races_date,
                   COUNT(*)           AS mismatch_count
            FROM race_entries re
            JOIN races r ON re.race_id = r.race_id
            WHERE re.race_date != r.race_date
            GROUP BY re.race_id, re.race_date, r.race_date
            ORDER BY re.race_id
            LIMIT :lim
        """),
        {"lim": _DETAIL_LIMIT},
    ).fetchall()
    return [
        {
            "race_id": row[0],
            "entries_date": str(row[1]),
            "races_date": str(row[2]),
            "count": row[3],
        }
        for row in rows
    ]


def _check_duplicate_entries(conn: Any) -> list[dict[str, Any]]:
    """race_entries の重複を検出する.

    - horse_number が確定している行: (race_id, horse_number, race_date) 単位
    - horse_number が未確定（NULL）の行: (race_id, horse_cd, race_date) 単位
    """
    rows = conn.execute(
        text("""
            WITH duplicates AS (
                SELECT race_id,
                       horse_number,
                       NULL::text AS horse_cd,
                       race_date::text AS race_date,
                       COUNT(*) AS cnt
                FROM race_entries
                WHERE horse_number IS NOT NULL
                GROUP BY race_id, horse_number, race_date
                HAVING COUNT(*) > 1

                UNION ALL

                SELECT race_id,
                       NULL::integer AS horse_number,
                       horse_cd,
                       race_date::text AS race_date,
                       COUNT(*) AS cnt
                FROM race_entries
                WHERE horse_number IS NULL
                GROUP BY race_id, horse_cd, race_date
                HAVING COUNT(*) > 1
            )
            SELECT race_id, horse_number, horse_cd, race_date, cnt
            FROM duplicates
            ORDER BY race_id, horse_number NULLS LAST, horse_cd
            LIMIT :lim
        """),
        {"lim": _DETAIL_LIMIT},
    ).fetchall()
    return [
        {
            "race_id": row[0],
            "horse_number": row[1],
            "horse_cd": row[2],
            "race_date": str(row[3]),
            "count": row[4],
        }
        for row in rows
    ]


def _check_redundant_field_mismatches(conn: Any) -> list[dict[str, Any]]:
    """冗長フィールド（course_cd/track_cd/distance/track_condition_cd）の同期ずれを検出する."""
    rows = conn.execute(
        text("""
            SELECT re.race_id,
                   re.race_date::text,
                   COUNT(*) AS entry_count,
                   BOOL_OR(re.course_cd IS DISTINCT FROM r.course_cd)
                       AS course_cd_mismatch,
                   BOOL_OR(re.track_cd IS DISTINCT FROM r.track_cd)
                       AS track_cd_mismatch,
                   BOOL_OR(re.distance IS DISTINCT FROM r.distance)
                       AS distance_mismatch,
                   BOOL_OR(re.track_condition_cd IS DISTINCT FROM r.track_condition_cd)
                       AS condition_mismatch
            FROM race_entries re
            JOIN races r ON re.race_id = r.race_id
            WHERE re.course_cd IS DISTINCT FROM r.course_cd
               OR re.track_cd IS DISTINCT FROM r.track_cd
               OR re.distance IS DISTINCT FROM r.distance
               OR re.track_condition_cd IS DISTINCT FROM r.track_condition_cd
            GROUP BY re.race_id, re.race_date
            ORDER BY re.race_id
            LIMIT :lim
        """),
        {"lim": _DETAIL_LIMIT},
    ).fetchall()
    return [
        {
            "race_id": row[0],
            "race_date": str(row[1]),
            "entry_count": row[2],
            "course_cd": bool(row[3]),
            "track_cd": bool(row[4]),
            "distance": bool(row[5]),
            "track_condition_cd": bool(row[6]),
        }
        for row in rows
    ]


def _check_odds_race_date_mismatches(conn: Any) -> list[dict[str, Any]]:
    """odds/payouts/odds_win_history の race_date と races.race_date の不一致を検出する."""
    rows = conn.execute(
        text("""
            (SELECT 'odds' AS source, o.race_id,
                    o.race_date::text AS table_date,
                    r.race_date::text AS races_date,
                    COUNT(*) AS cnt
             FROM odds o
             JOIN races r ON o.race_id = r.race_id
             WHERE o.race_date != r.race_date
             GROUP BY o.race_id, o.race_date, r.race_date)
            UNION ALL
            (SELECT 'payouts', p.race_id,
                    p.race_date::text,
                    r.race_date::text,
                    COUNT(*)
             FROM payouts p
             JOIN races r ON p.race_id = r.race_id
             WHERE p.race_date != r.race_date
             GROUP BY p.race_id, p.race_date, r.race_date)
            UNION ALL
            (SELECT 'odds_win_history', owh.race_id,
                    owh.race_date::text,
                    r.race_date::text,
                    COUNT(*)
             FROM odds_win_history owh
             JOIN races r ON owh.race_id = r.race_id
             WHERE owh.race_date != r.race_date
             GROUP BY owh.race_id, owh.race_date, r.race_date)
            ORDER BY source, race_id
            LIMIT :lim
        """),
        {"lim": _DETAIL_LIMIT},
    ).fetchall()
    return [
        {
            "source": row[0],
            "race_id": row[1],
            "table_date": str(row[2]),
            "races_date": str(row[3]),
            "count": row[4],
        }
        for row in rows
    ]


def _check_races_without_entries(conn: Any) -> list[dict[str, Any]]:
    """出走馬が 0 頭のレースを検出する.

    CANCELLED レースは出走馬が登録されていなくても正常であるため除外する。
    """
    rows = conn.execute(
        text("""
            SELECT r.race_id, r.race_date::text, r.race_name
            FROM races r
            WHERE COALESCE(r.status, 'SCHEDULED') != 'CANCELLED'
              AND NOT EXISTS (
                SELECT 1 FROM race_entries re
                WHERE re.race_id = r.race_id
            )
            ORDER BY r.race_date DESC
            LIMIT :lim
        """),
        {"lim": _DETAIL_LIMIT},
    ).fetchall()
    return [
        {
            "race_id": row[0],
            "race_date": str(row[1]),
            "race_name": row[2],
        }
        for row in rows
    ]


def _check_post_data_missing(conn: Any) -> list[dict[str, Any]]:
    """確定成績が未登録の過去レースを検出する.

    出走馬が存在するが着順が 1 件も登録されていない過去レースを抽出する。
    以下のケースは成績が存在しないのが正常であるため除外する:
    - CANCELLED レース
    - 全出走馬が取消/除外（exception_cd IN ('1','2','3')）のレース
    """
    rows = conn.execute(
        text("""
            SELECT r.race_id, r.race_date::text,
                   (SELECT COUNT(*) FROM race_entries re
                    WHERE re.race_id = r.race_id) AS total_entries
            FROM races r
            WHERE r.race_date < CURRENT_DATE
              AND COALESCE(r.status, 'SCHEDULED') != 'CANCELLED'
              AND EXISTS (
                  SELECT 1 FROM race_entries re WHERE re.race_id = r.race_id
              )
              AND NOT EXISTS (
                  SELECT 1 FROM race_entries re
                  WHERE re.race_id = r.race_id
                    AND re.post_final_position IS NOT NULL
              )
              -- 全出走馬が取消/除外のレースは成績なしで正常
              AND EXISTS (
                  SELECT 1 FROM race_entries re
                  WHERE re.race_id = r.race_id
                    AND COALESCE(re.exception_cd, '0') NOT IN ('1', '2', '3')
              )
            ORDER BY r.race_date DESC
            LIMIT :lim
        """),
        {"lim": _DETAIL_LIMIT},
    ).fetchall()
    return [
        {
            "race_id": row[0],
            "race_date": str(row[1]),
            "total_entries": row[2],
        }
        for row in rows
    ]


def _check_stale_data_division(conn: Any) -> list[dict[str, Any]]:
    """速報 data_division='2' が確定 '7' へ遷移していない過去レースを検出する.

    対象:
    - 当日より前のレース
    - CANCELLED 以外
    - races.data_division='2' または
      race_entries 側に '2' が残存し、'7' が 1 件も存在しない
    """
    rows = conn.execute(
        text("""
            WITH entry_counts AS (
                SELECT
                    re.race_id,
                    COUNT(*) AS total_entries,
                    COUNT(*) FILTER (WHERE re.data_division = '2') AS entry_div2_count,
                    COUNT(*) FILTER (WHERE re.data_division = '7') AS entry_div7_count
                FROM race_entries re
                GROUP BY re.race_id
            )
            SELECT
                r.race_id,
                r.race_date::text,
                r.data_division AS race_data_division,
                COALESCE(ec.total_entries, 0) AS total_entries,
                COALESCE(ec.entry_div2_count, 0) AS entry_div2_count,
                COALESCE(ec.entry_div7_count, 0) AS entry_div7_count
            FROM races r
            LEFT JOIN entry_counts ec ON ec.race_id = r.race_id
            WHERE r.race_date < CURRENT_DATE
              AND COALESCE(r.status, 'SCHEDULED') != 'CANCELLED'
              AND (
                    r.data_division = '2'
                    OR (
                        COALESCE(ec.entry_div2_count, 0) > 0
                        AND COALESCE(ec.entry_div7_count, 0) = 0
                    )
              )
            ORDER BY r.race_date DESC, r.race_id
            LIMIT :lim
        """),
        {"lim": _DETAIL_LIMIT},
    ).fetchall()
    return [
        {
            "race_id": row[0],
            "race_date": str(row[1]),
            "race_data_division": row[2],
            "total_entries": row[3],
            "entry_div2_count": row[4],
            "entry_div7_count": row[5],
        }
        for row in rows
    ]


def _check_state_conflicts(conn: Any) -> list[dict[str, Any]]:
    """状態遷移の矛盾を検出する.

    - 取消/除外（exception_cd IN ('1','2','3')）なのに着順がある
    - is_cancelled=TRUE だが exception_cd が取消系コードでない
    """
    rows = conn.execute(
        text("""
            SELECT race_id, horse_number, race_date::text,
                   exception_cd, post_final_position, is_cancelled
            FROM race_entries
            WHERE
                (exception_cd IN ('1', '2', '3')
                 AND post_final_position IS NOT NULL)
                OR
                (is_cancelled = TRUE
                 AND (exception_cd IS NULL
                      OR exception_cd NOT IN ('1', '2', '3')))
            ORDER BY race_date DESC, race_id, horse_number
            LIMIT :lim
        """),
        {"lim": _DETAIL_LIMIT},
    ).fetchall()
    return [
        {
            "race_id": row[0],
            "horse_number": row[1],
            "race_date": str(row[2]),
            "exception_cd": row[3],
            "post_final_position": row[4],
            "is_cancelled": row[5],
        }
        for row in rows
    ]


def _check_orphaned_records(conn: Any) -> list[dict[str, Any]]:
    """FK なしテーブルの孤立レコードを検出する.

    race_events / race_entry_snapshots が存在しない races を参照しているケース。
    テーブルが未作成の場合はスキップする。
    """
    results: list[dict[str, Any]] = []

    for tbl in ("race_events", "race_entry_snapshots"):
        try:
            rows = conn.execute(
                text(f"""
                    SELECT :tbl_name AS source, t.race_id, COUNT(*) AS cnt
                    FROM {tbl} t
                    WHERE NOT EXISTS (
                        SELECT 1 FROM races r WHERE r.race_id = t.race_id
                    )
                    GROUP BY t.race_id
                    ORDER BY t.race_id
                    LIMIT :lim
                """),
                {"tbl_name": tbl, "lim": _DETAIL_LIMIT // 2},
            ).fetchall()
            results.extend(
                {"source": str(row[0]), "race_id": row[1], "count": row[2]}
                for row in rows
            )
        except Exception:
            logger.debug("テーブル %s のチェックをスキップ", tbl, exc_info=True)
            conn.rollback()

    return results


# ---------------------------------------------------------------------------
# race_entry_stats（PiT · Vanguard 合意 v1.1）
# ---------------------------------------------------------------------------

_PIT_AUDIT_SAMPLE_LIMIT = 1000

_JRA_FINISH_STARTS_SQL = """
(
    COALESCE((res.horse_finish_jra->>0)::int, 0)
  + COALESCE((res.horse_finish_jra->>1)::int, 0)
  + COALESCE((res.horse_finish_jra->>2)::int, 0)
  + COALESCE((res.horse_finish_jra->>3)::int, 0)
  + COALESCE((res.horse_finish_jra->>4)::int, 0)
  + COALESCE((res.horse_finish_jra->>5)::int, 0)
)
"""


def _check_race_entry_stats_missing(conn: Any) -> list[dict[str, Any]]:
    """JRA 確定出走（2004 年以降）に race_entry_stats 行が欠落しているものを検出する."""
    rows = conn.execute(
        text("""
            SELECT re.race_id, re.horse_cd, re.race_date::text AS race_date
            FROM race_entries re
            LEFT JOIN race_entry_stats res
              ON re.race_id = res.race_id AND re.horse_cd = res.horse_cd
            WHERE re.race_date >= '2004-01-01'
              AND re.data_division = '7'
              AND re.is_cancelled = false
              AND re.exception_cd = '0'
              AND res.race_id IS NULL
            ORDER BY re.race_date, re.race_id, re.horse_cd
            LIMIT :lim
        """),
        {"lim": _DETAIL_LIMIT},
    ).fetchall()
    return [
        {
            "race_id": row[0],
            "horse_cd": row[1],
            "race_date": str(row[2]),
        }
        for row in rows
    ]


def _check_race_entry_stats_pit_jra(conn: Any) -> list[dict[str, Any]]:
    """horse_finish_jra の PiT 単調性違反を検出する（Vanguard 合意 v1.1 監査式）."""
    rows = conn.execute(
        text(f"""
            WITH ordered AS (
                SELECT
                    res.horse_cd,
                    re.race_date,
                    re.race_id,
                    {_JRA_FINISH_STARTS_SQL} AS horse_total_starts,
                    LAG({_JRA_FINISH_STARTS_SQL}) OVER (
                        PARTITION BY res.horse_cd
                        ORDER BY re.race_date, re.race_id
                    ) AS prev_starts
                FROM race_entry_stats res
                JOIN race_entries re
                  ON res.race_id = re.race_id
                 AND res.horse_cd = re.horse_cd
                WHERE re.data_division = '7'
                  AND re.is_cancelled = false
                  AND re.exception_cd IN ('0', '4', '5', '6', '7')
                  AND res.horse_cd IS NOT NULL
            ),
            sample_horses AS (
                SELECT horse_cd
                FROM ordered
                GROUP BY horse_cd
                HAVING COUNT(*) >= 2
                ORDER BY RANDOM()
                LIMIT :sample_limit
            ),
            scoped AS (
                SELECT o.*
                FROM ordered o
                JOIN sample_horses s ON s.horse_cd = o.horse_cd
                WHERE o.prev_starts IS NOT NULL
            )
            SELECT
                horse_cd,
                race_date::text AS race_date,
                race_id,
                prev_starts,
                horse_total_starts,
                horse_total_starts - prev_starts AS delta,
                CASE
                    WHEN horse_total_starts < prev_starts THEN 'decrease'
                    WHEN horse_total_starts - prev_starts > 1 THEN 'gap_gt_1'
                END AS violation_kind
            FROM scoped
            WHERE horse_total_starts < prev_starts
               OR horse_total_starts - prev_starts > 1
            ORDER BY horse_cd, race_date, race_id
            LIMIT :lim
        """),
        {"sample_limit": _PIT_AUDIT_SAMPLE_LIMIT, "lim": _DETAIL_LIMIT},
    ).fetchall()
    return [
        {
            "horse_cd": row[0],
            "race_date": str(row[1]),
            "race_id": row[2],
            "prev_starts": row[3],
            "horse_total_starts": row[4],
            "delta": row[5],
            "violation_kind": row[6],
        }
        for row in rows
    ]


# ---------------------------------------------------------------------------
# チェック定義
# ---------------------------------------------------------------------------

# (キー, ラベル, 関数)
_ERROR_CHECKS: list[tuple[str, str, Any]] = [
    (
        "race_date_mismatches",
        "race_entries.race_date と races.race_date の不一致",
        _check_race_date_mismatches,
    ),
    (
        "duplicate_entries",
        "race_entries の重複",
        _check_duplicate_entries,
    ),
    (
        "redundant_field_mismatches",
        "冗長フィールドの同期ずれ（course_cd/track_cd/distance/track_condition_cd）",
        _check_redundant_field_mismatches,
    ),
    (
        "odds_race_date_mismatches",
        "odds/payouts/odds_win_history の race_date 不一致",
        _check_odds_race_date_mismatches,
    ),
    (
        "race_entry_stats_missing",
        "race_entry_stats 行欠落（2004 年以降 · JRA 確定出走）",
        _check_race_entry_stats_missing,
    ),
    (
        "race_entry_stats_pit_jra",
        "race_entry_stats PiT 違反（horse_finish_jra · 1000 頭ランダム）",
        _check_race_entry_stats_pit_jra,
    ),
]


def _check_unlinked_postponed(conn: Any) -> list[dict[str, Any]]:
    """CANCELLED レースで順延先候補が存在するにもかかわらずリンクされていないものを検出する.

    単純に中止されたレース（順延先候補が見つからない）は警告しない。
    順延先候補の条件: 同一 course_cd・race_number で、中止日から 90 日以内に
    CANCELLED でないレースが存在すること。
    """
    rows = conn.execute(
        text("""
            SELECT c.race_id, c.race_date::text, c.course_cd,
                   c.round_number, c.day_number, c.race_number
            FROM races c
            WHERE c.status = 'CANCELLED'
              AND c.postponed_to_date IS NULL
              -- 順延先候補が存在するケースのみ警告する
              AND EXISTS (
                  SELECT 1 FROM races r2
                  WHERE r2.course_cd = c.course_cd
                    AND r2.race_number = c.race_number
                    AND r2.status != 'CANCELLED'
                    AND r2.race_date > c.race_date
                    AND r2.race_date <= c.race_date + INTERVAL '90 days'
                    AND r2.original_date IS NOT NULL
              )
            ORDER BY c.race_date DESC, c.race_id
            LIMIT :lim
        """),
        {"lim": _DETAIL_LIMIT},
    ).fetchall()
    return [
        {
            "race_id": row[0],
            "race_date": str(row[1]),
            "course_cd": row[2],
            "round_number": row[3],
            "day_number": row[4],
            "race_number": row[5],
        }
        for row in rows
    ]


_WARNING_CHECKS: list[tuple[str, str, Any]] = [
    (
        "races_without_entries",
        "出走馬 0 頭のレース",
        _check_races_without_entries,
    ),
    (
        "post_data_missing",
        "確定成績が未登録の過去レース",
        _check_post_data_missing,
    ),
    (
        "stale_data_division",
        "data_division の確定遷移停滞（速報=2のまま）",
        _check_stale_data_division,
    ),
    (
        "state_conflicts",
        "状態遷移の矛盾（exception_cd と着順/is_cancelled）",
        _check_state_conflicts,
    ),
    (
        "orphaned_records",
        "孤立レコード（参照先なし）",
        _check_orphaned_records,
    ),
    (
        "unlinked_postponed",
        "順延リンク未設定の CANCELLED レース",
        _check_unlinked_postponed,
    ),
]


# ---------------------------------------------------------------------------
# メイン関数
# ---------------------------------------------------------------------------


def check_integrity(
    engine: Engine,
    start_date: date | None = None,
    end_date: date | None = None,
) -> dict[str, Any]:
    """DB 内部の整合性チェックを実行する.

    検査項目:
        **エラー（all_ok に影響）**:
        1. race_entries.race_date と races.race_date の不一致
        2. race_entries の重複（同一 race_id, horse_number, race_date が複数行）
        3. 冗長フィールド（course_cd/track_cd/distance/track_condition_cd）の同期ずれ
        4. odds/payouts/odds_win_history の race_date と races.race_date の不一致
        5. race_entry_stats 行欠落（2004 年以降 · JRA 確定出走）
        6. race_entry_stats PiT 違反（horse_finish_jra · 1000 頭ランダム · exception_cd 改訂版）

        **警告（all_ok に影響しない）**:
        7. 出走馬 0 頭のレース
        8. 確定成績が未登録の過去レース
        9. data_division の確定遷移停滞（速報=2のまま）
        10. 状態遷移の矛盾（exception_cd と着順/is_cancelled）
        11. 孤立レコード（FK なしテーブルの参照先不在）

        **情報**:
        12. 期間別件数サマリ（start_date / end_date 指定時のみ）

    Args:
        engine: SQLAlchemy エンジン
        start_date: 件数サマリの開始日（省略時はサマリをスキップ）
        end_date: 件数サマリの終了日（省略時はサマリをスキップ）

    Returns:
        チェック結果を格納した辞書
    """
    checks: list[dict[str, Any]] = []

    # error_logs への INSERT を確実に永続化するためトランザクションを開始する。
    with engine.begin() as conn:
        # --- エラー ---
        for key, label, fn in _ERROR_CHECKS:
            details = _safe_run(fn, conn)
            checks.append(
                {
                    "key": key,
                    "label": label,
                    "level": "error",
                    "count": len(details),
                    "details": details,
                }
            )

        # --- 警告 ---
        for key, label, fn in _WARNING_CHECKS:
            details = _safe_run(fn, conn)
            checks.append(
                {
                    "key": key,
                    "label": label,
                    "level": "warning",
                    "count": len(details),
                    "details": details,
                }
            )

        # 期間別件数サマリ
        count_summary: list[dict[str, Any]] | None = None
        if start_date is not None and end_date is not None:
            count_summary = _count_summary(conn, start_date, end_date)

        # error_logs に記録
        _log_integrity_errors(conn, checks)

    errors = [c for c in checks if c["level"] == "error"]
    all_ok = all(c["count"] == 0 for c in errors)
    has_warnings = any(c["count"] > 0 for c in checks if c["level"] == "warning")

    return {
        "all_ok": all_ok,
        "has_warnings": has_warnings,
        "checks": checks,
        # 後方互換
        "race_date_mismatches": _find_details(checks, "race_date_mismatches"),
        "duplicate_entries": _find_details(checks, "duplicate_entries"),
        "count_summary": count_summary,
    }


# ---------------------------------------------------------------------------
# ヘルパー
# ---------------------------------------------------------------------------


def _safe_run(
    fn: Any,
    conn: Any,
) -> list[dict[str, Any]]:
    """チェック関数を安全に実行する.

    テーブル未作成等で失敗した場合はログを出力し空リストを返す。
    """
    try:
        return fn(conn)
    except Exception:
        logger.warning(
            "チェック %s の実行に失敗（テーブル未作成等）",
            getattr(fn, "__name__", fn),
            exc_info=True,
        )
        try:
            conn.rollback()
        except Exception:
            pass
        return []


def _find_details(checks: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    """checks リストから指定キーの details を取得する."""
    for c in checks:
        if c["key"] == key:
            return c["details"]
    return []


def _log_integrity_errors(
    conn: Any,
    checks: list[dict[str, Any]],
) -> None:
    """不整合を error_logs テーブルに記録する.

    同一キーの未解決行が既に存在する場合は UPDATE で最新化し、
    毎日の実行で同じ警告が蓄積されるのを防ぐ。
    検出件数が 0 になった（解消された）チェックは resolved_at を設定する。
    """
    error_type_map: dict[str, str] = {
        "race_date_mismatches": "RaceDateMismatch",
        "duplicate_entries": "DuplicateRaceEntry",
        "redundant_field_mismatches": "RedundantFieldMismatch",
        "odds_race_date_mismatches": "OddsRaceDateMismatch",
        "race_entry_stats_missing": "RaceEntryStatsMissing",
        "race_entry_stats_pit_jra": "RaceEntryStatsPitViolation",
        "races_without_entries": "RacesWithoutEntries",
        "post_data_missing": "PostDataMissing",
        "stale_data_division": "StaleDataDivision",
        "state_conflicts": "StateConflict",
        "orphaned_records": "OrphanedRecord",
        "unlinked_postponed": "UnlinkedPostponed",
    }

    for check in checks:
        error_type = error_type_map.get(check["key"], check["key"])
        source_table = _source_table(check["key"])

        if check["count"] == 0:
            _resolve_if_exists(conn, error_type, source_table)
            continue

        severity = "ERROR" if check["level"] == "error" else "WARNING"
        sample = check["details"][:50]

        upsert_etl_error(
            conn,
            process_name="check_integrity",
            error_type=error_type,
            error_message=f"{check['label']}: {check['count']} 件",
            severity_level=severity,
            source_table=source_table,
            error_data={"sample": sample},
        )


def _resolve_if_exists(conn: Any, error_type: str, source_table: str) -> None:
    """検出件数が 0 になったチェックの未解決行を自動解決する."""
    try:
        conn.execute(
            text("""
                UPDATE error_logs
                SET resolved_at    = CURRENT_TIMESTAMP,
                    resolution_note = '自動解決（check-integrity で検出件数 0）'
                WHERE process_name = 'check_integrity'
                  AND error_type   = :error_type
                  AND COALESCE(source_table, '') = COALESCE(:source_table, '')
                  AND resolved_at IS NULL
            """),
            {"error_type": error_type, "source_table": source_table},
        )
    except Exception:
        logger.debug("error_logs の自動解決に失敗", exc_info=True)


def _source_table(key: str) -> str:
    """チェックキーから source_table を推定する."""
    table_map: dict[str, str] = {
        "race_date_mismatches": "race_entries",
        "duplicate_entries": "race_entries",
        "redundant_field_mismatches": "race_entries",
        "odds_race_date_mismatches": "odds",
        "race_entry_stats_missing": "race_entry_stats",
        "race_entry_stats_pit_jra": "race_entry_stats",
        "races_without_entries": "races",
        "post_data_missing": "races",
        "stale_data_division": "races",
        "state_conflicts": "race_entries",
        "orphaned_records": "race_events",
        "unlinked_postponed": "races",
    }
    return table_map.get(key, "unknown")


def _count_summary(
    conn: Any,
    start_date: date,
    end_date: date,
) -> list[dict[str, Any]]:
    """期間別件数サマリを取得する."""
    rows = conn.execute(
        text("""
            SELECT
                r.race_date,
                COUNT(DISTINCT r.race_id) AS races_count,
                COUNT(re.race_id)         AS entries_count
            FROM races r
            LEFT JOIN race_entries re
                ON re.race_id = r.race_id AND re.race_date = r.race_date
            WHERE r.race_date >= :start_date AND r.race_date <= :end_date
            GROUP BY r.race_date
            ORDER BY r.race_date
        """),
        {"start_date": start_date, "end_date": end_date},
    ).fetchall()

    return [
        {
            "date": str(row[0]),
            "races_count": row[1],
            "entries_count": row[2],
        }
        for row in rows
    ]


# ---------------------------------------------------------------------------
# 出力整形
# ---------------------------------------------------------------------------


def format_integrity_output(result: dict[str, Any]) -> str:
    """整合性チェック結果を文字列で整形する.

    Args:
        result: check_integrity の戻り値

    Returns:
        整形済み文字列
    """
    lines: list[str] = ["=== 整合性チェック結果 ==="]
    checks: list[dict[str, Any]] = result.get("checks", [])

    # --- エラー ---
    error_checks = [c for c in checks if c["level"] == "error"]
    if error_checks:
        lines.append("\n--- エラー ---")
        for i, c in enumerate(error_checks, 1):
            lines.append(f"\n{i}. {c['label']}: {c['count']} 件")
            _append_details(lines, c)

    # --- 警告 ---
    warning_checks = [c for c in checks if c["level"] == "warning"]
    if warning_checks:
        start_num = len(error_checks) + 1
        lines.append("\n--- 警告 ---")
        for i, c in enumerate(warning_checks, start_num):
            lines.append(f"\n{i}. {c['label']}: {c['count']} 件")
            _append_details(lines, c)

    # --- 結果 ---
    all_ok = result.get("all_ok", False)
    has_warnings = result.get("has_warnings", False)
    if all_ok and not has_warnings:
        lines.append("\n結果: OK（不整合なし）")
    elif all_ok and has_warnings:
        lines.append("\n結果: OK（エラーなし、警告あり）")
    else:
        lines.append("\n結果: NG（エラーあり）")

    # --- 期間別件数サマリ ---
    summary = result.get("count_summary")
    if summary is not None:
        lines.append("")
        if summary:
            first_date = summary[0]["date"]
            last_date = summary[-1]["date"]
            lines.append(f"=== 期間別件数サマリ（{first_date} ～ {last_date}）===")
        else:
            lines.append("=== 期間別件数サマリ ===")
            lines.append("  該当期間にレースデータなし")
        for row in summary:
            lines.append(
                f"  {row['date']}  races={row['races_count']}"
                f"  entries={row['entries_count']}"
            )

    return "\n".join(lines)


def _append_details(lines: list[str], check: dict[str, Any]) -> None:
    """チェック結果の詳細行を追記する."""
    details = check.get("details", [])
    key = check["key"]
    shown = 0
    max_show = 20

    for d in details[:max_show]:
        if key == "race_date_mismatches":
            lines.append(
                f"  - race_id={d['race_id']}  entries={d['entries_date']}"
                f"  races={d['races_date']}  ({d['count']} 行)"
            )
        elif key == "duplicate_entries":
            target = (
                f"horse_number={d['horse_number']}"
                if d.get("horse_number") is not None
                else f"horse_cd={d.get('horse_cd')}  horse_number=None"
            )
            lines.append(
                f"  - race_id={d['race_id']}  {target}"
                f"  race_date={d['race_date']}  ({d['count']} 行)"
            )
        elif key == "redundant_field_mismatches":
            fields = []
            if d.get("course_cd"):
                fields.append("course_cd")
            if d.get("track_cd"):
                fields.append("track_cd")
            if d.get("distance"):
                fields.append("distance")
            if d.get("track_condition_cd"):
                fields.append("track_condition_cd")
            lines.append(
                f"  - race_id={d['race_id']}  race_date={d['race_date']}"
                f"  ずれ: {', '.join(fields)}  ({d['entry_count']} 行)"
            )
        elif key == "odds_race_date_mismatches":
            lines.append(
                f"  - [{d['source']}] race_id={d['race_id']}"
                f"  table={d['table_date']}  races={d['races_date']}"
                f"  ({d['count']} 行)"
            )
        elif key == "races_without_entries":
            name = d.get("race_name") or "(名称なし)"
            lines.append(
                f"  - race_id={d['race_id']}  race_date={d['race_date']}  {name}"
            )
        elif key == "post_data_missing":
            lines.append(
                f"  - race_id={d['race_id']}  race_date={d['race_date']}"
                f"  出走馬={d['total_entries']}頭"
            )
        elif key == "stale_data_division":
            lines.append(
                f"  - race_id={d['race_id']}  race_date={d['race_date']}"
                f"  race_div={d['race_data_division']}"
                f"  entries={d['total_entries']}頭"
                f"  div2={d['entry_div2_count']}  div7={d['entry_div7_count']}"
            )
        elif key == "state_conflicts":
            lines.append(
                f"  - race_id={d['race_id']}  horse_number={d['horse_number']}"
                f"  exception_cd={d['exception_cd']}"
                f"  post_final_position={d['post_final_position']}"
                f"  is_cancelled={d['is_cancelled']}"
            )
        elif key == "orphaned_records":
            lines.append(
                f"  - [{d['source']}] race_id={d['race_id']}  ({d['count']} 行)"
            )
        elif key == "unlinked_postponed":
            lines.append(
                f"  - race_id={d['race_id']}  race_date={d['race_date']}"
                f"  course={d['course_cd']} R{d['race_number']}"
            )
        elif key == "race_entry_stats_missing":
            lines.append(
                f"  - race_id={d['race_id']}  horse_cd={d['horse_cd']}"
                f"  race_date={d['race_date']}"
            )
        elif key == "race_entry_stats_pit_jra":
            lines.append(
                f"  - horse_cd={d['horse_cd']}  race_date={d['race_date']}"
                f"  race_id={d['race_id']}  prev={d['prev_starts']}"
                f"  current={d['horse_total_starts']}  delta=+{d['delta']}"
                f"  ({d['violation_kind']})"
            )
        else:
            lines.append(f"  - {d}")
        shown += 1

    total = check["count"]
    if total > max_show:
        lines.append(f"  ... 他 {total - max_show} 件")
    if total >= _DETAIL_LIMIT:
        lines.append(
            f"  ※ 上限 {_DETAIL_LIMIT} 件で打ち切り（実際はさらに多い可能性あり）"
        )
