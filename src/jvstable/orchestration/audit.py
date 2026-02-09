"""データ整合性チェックモジュール.

DB 内部の一貫性を検証する。
- race_entries.race_date と races.race_date の不一致検知
- race_entries の重複検知
- 期間別件数サマリ（日付ごとのレース数・出走馬数）

不整合が検出された場合は error_logs テーブルに記録する。
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from jvstable.infra.error_logging import log_etl_error


def check_integrity(
    engine: Engine,
    start_date: date | None = None,
    end_date: date | None = None,
) -> dict[str, Any]:
    """DB 内部の整合性チェックを実行する.

    検査項目:
        1. race_entries.race_date と races.race_date の不一致
        2. race_entries の重複（同一 race_id, horse_number, race_date が複数行）
        3. 期間別件数サマリ（start_date / end_date 指定時のみ）

    Args:
        engine: SQLAlchemy エンジン
        start_date: 件数サマリの開始日（省略時はサマリをスキップ）
        end_date: 件数サマリの終了日（省略時はサマリをスキップ）

    Returns:
        {
            "all_ok": bool,
            "race_date_mismatches": [...],
            "duplicate_entries": [...],
            "count_summary": [...] | None,  # 期間指定時のみ
        }
    """
    with engine.connect() as conn:
        # 2.1: race_entries.race_date と races.race_date の不一致
        mismatches_rows = conn.execute(
            text("""
                SELECT re.race_id,
                       re.race_date AS entries_date,
                       r.race_date  AS races_date,
                       COUNT(*)     AS mismatch_count
                FROM race_entries re
                JOIN races r ON re.race_id = r.race_id
                WHERE re.race_date != r.race_date
                GROUP BY re.race_id, re.race_date, r.race_date
                ORDER BY re.race_id
            """)
        ).fetchall()

        race_date_mismatches = [
            {
                "race_id": row[0],
                "entries_date": str(row[1]),
                "races_date": str(row[2]),
                "count": row[3],
            }
            for row in mismatches_rows
        ]

        # 2.2: race_entries の重複
        duplicates_rows = conn.execute(
            text("""
                SELECT race_id, horse_number, race_date, COUNT(*) AS cnt
                FROM race_entries
                GROUP BY race_id, horse_number, race_date
                HAVING COUNT(*) > 1
                ORDER BY race_id, horse_number
            """)
        ).fetchall()

        duplicate_entries = [
            {
                "race_id": row[0],
                "horse_number": row[1],
                "race_date": str(row[2]),
                "count": row[3],
            }
            for row in duplicates_rows
        ]

        # 3: 期間別件数サマリ
        count_summary: list[dict[str, Any]] | None = None
        if start_date is not None and end_date is not None:
            count_summary = _count_summary(conn, start_date, end_date)

        # 不整合を error_logs に記録
        _log_integrity_errors(conn, race_date_mismatches, duplicate_entries)

    all_ok = len(race_date_mismatches) == 0 and len(duplicate_entries) == 0

    return {
        "all_ok": all_ok,
        "race_date_mismatches": race_date_mismatches,
        "duplicate_entries": duplicate_entries,
        "count_summary": count_summary,
    }


def _log_integrity_errors(
    conn: Any,
    race_date_mismatches: list[dict[str, Any]],
    duplicate_entries: list[dict[str, Any]],
) -> None:
    """不整合を error_logs テーブルに記録する."""
    if race_date_mismatches:
        race_ids = [m["race_id"] for m in race_date_mismatches[:50]]
        log_etl_error(
            conn,
            process_name="check_integrity",
            error_type="RaceDateMismatch",
            error_message=(
                f"race_entries.race_date と races.race_date の不一致: {len(race_date_mismatches)} 件"
            ),
            severity_level="ERROR",
            source_table="race_entries",
            error_data={"race_ids": race_ids},
        )

    if duplicate_entries:
        details = [
            f"{d['race_id']}/{d['horse_number']}" for d in duplicate_entries[:50]
        ]
        log_etl_error(
            conn,
            process_name="check_integrity",
            error_type="DuplicateRaceEntry",
            error_message=(f"race_entries の重複: {len(duplicate_entries)} 件"),
            severity_level="ERROR",
            source_table="race_entries",
            error_data={"duplicates": details},
        )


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


def format_integrity_output(result: dict[str, Any]) -> str:
    """整合性チェック結果を文字列で整形する.

    Args:
        result: check_integrity の戻り値

    Returns:
        整形済み文字列
    """
    lines: list[str] = ["=== 整合性チェック結果 ==="]

    # race_date 不一致
    mismatches = result.get("race_date_mismatches", [])
    lines.append(
        f"\n1. race_entries.race_date と races.race_date の不一致: {len(mismatches)} 件"
    )
    for m in mismatches[:20]:
        lines.append(
            f"  - race_id={m['race_id']}  entries_date={m['entries_date']}  races_date={m['races_date']}  ({m['count']} 行)"
        )
    if len(mismatches) > 20:
        lines.append(f"  ... 他 {len(mismatches) - 20} 件")

    # 重複
    duplicates = result.get("duplicate_entries", [])
    lines.append(f"\n2. race_entries の重複: {len(duplicates)} 件")
    for d in duplicates[:20]:
        lines.append(
            f"  - race_id={d['race_id']}  horse_number={d['horse_number']}  race_date={d['race_date']}  ({d['count']} 行)"
        )
    if len(duplicates) > 20:
        lines.append(f"  ... 他 {len(duplicates) - 20} 件")

    all_ok = result.get("all_ok", False)
    lines.append(f"\n結果: {'OK（不整合なし）' if all_ok else '不整合あり'}")

    # 期間別件数サマリ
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
                f"  {row['date']}  races={row['races_count']}  entries={row['entries_count']}"
            )

    return "\n".join(lines)
