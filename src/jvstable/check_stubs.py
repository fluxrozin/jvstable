"""残留ゴースト（is_stub=TRUE が 3 日以上経過）検知モジュール."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

# 3 日以上経過しても is_stub=TRUE のままのレコードを「残留ゴースト」とする
_STUB_DAYS_THRESHOLD = 3


def run_check_stubs(engine: Engine) -> dict[str, list[dict[str, Any]]]:
    """
    各マスタテーブルで 3 日以上 is_stub=TRUE のレコードを検知する.

    Args:
        engine: SQLAlchemy エンジン

    Returns:
        テーブル名をキー、検知レコードのリストを値とする辞書。
        各レコードはテーブルごとのキー（horse_cd, jockey_cd 等）と created_at を含む。
    """
    threshold = date.today() - timedelta(days=_STUB_DAYS_THRESHOLD)
    threshold_str = threshold.isoformat()
    result: dict[str, list[dict[str, Any]]] = {}

    # horses
    with engine.connect() as conn:
        row = conn.execute(
            text("""
                SELECT horse_cd, created_at::date AS created_date
                FROM horses
                WHERE is_stub = TRUE
                  AND (created_at::date <= :threshold OR updated_at::date <= :threshold)
                ORDER BY horse_cd
            """),
            {"threshold": threshold_str},
        ).fetchall()
        result["horses"] = [
            {"horse_cd": r[0], "created_at": str(r[1]) if r[1] else None} for r in row
        ]

        row = conn.execute(
            text("""
                SELECT jockey_cd, created_at::date AS created_date
                FROM jockeys
                WHERE is_stub = TRUE
                  AND (created_at::date <= :threshold OR updated_at::date <= :threshold)
                ORDER BY jockey_cd
            """),
            {"threshold": threshold_str},
        ).fetchall()
        result["jockeys"] = [
            {"jockey_cd": r[0], "created_at": str(r[1]) if r[1] else None} for r in row
        ]

        row = conn.execute(
            text("""
                SELECT trainer_cd, created_at::date AS created_date
                FROM trainers
                WHERE is_stub = TRUE
                  AND (created_at::date <= :threshold OR updated_at::date <= :threshold)
                ORDER BY trainer_cd
            """),
            {"threshold": threshold_str},
        ).fetchall()
        result["trainers"] = [
            {"trainer_cd": r[0], "created_at": str(r[1]) if r[1] else None} for r in row
        ]

        row = conn.execute(
            text("""
                SELECT owner_cd, created_at::date AS created_date
                FROM owners
                WHERE is_stub = TRUE
                  AND (created_at::date <= :threshold OR updated_at::date <= :threshold)
                ORDER BY owner_cd
            """),
            {"threshold": threshold_str},
        ).fetchall()
        result["owners"] = [
            {"owner_cd": r[0], "created_at": str(r[1]) if r[1] else None} for r in row
        ]

        row = conn.execute(
            text("""
                SELECT breeder_cd, created_at::date AS created_date
                FROM breeders
                WHERE is_stub = TRUE
                  AND (created_at::date <= :threshold OR updated_at::date <= :threshold)
                ORDER BY breeder_cd
            """),
            {"threshold": threshold_str},
        ).fetchall()
        result["breeders"] = [
            {"breeder_cd": r[0], "created_at": str(r[1]) if r[1] else None} for r in row
        ]

    return result


def format_check_stubs_output(data: dict[str, list[dict[str, Any]]]) -> str:
    """
    検知結果をテーブル別・件数付きの文字列で整形する.

    Args:
        data: run_check_stubs の戻り値

    Returns:
        一覧・件数・テーブル別の文字列
    """
    lines: list[str] = []
    total = 0
    for table, records in data.items():
        count = len(records)
        total += count
        lines.append(f"[{table}] {count} 件")
        for rec in records[:20]:  # 最大20件表示
            key_col = next((k for k in rec if k != "created_at"), "")
            key_val = rec.get(key_col, "")
            created = rec.get("created_at", "")
            lines.append(f"  - {key_col}={key_val} created_at={created}")
        if count > 20:
            lines.append(f"  ... 他 {count - 20} 件")
        lines.append("")
    lines.insert(
        0, f"残留ゴースト合計: {total} 件（{_STUB_DAYS_THRESHOLD} 日以上 is_stub=TRUE）"
    )
    lines.insert(1, "")
    return "\n".join(lines).strip()
