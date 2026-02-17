"""統合テスト用 共通ヘルパー・シード fixture."""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import text

# ---------------------------------------------------------------------------
# xdist グルーピング — 統合テストを 1 ワーカーに集約
# ---------------------------------------------------------------------------
# --dist loadgroup では同一 xdist_group のテストが同一ワーカーに割り当てられる。
# 統合テストは全て同一の PostgreSQL テスト DB を使用するため、
# 1 ワーカーに集約することで CREATE DATABASE ... TEMPLATE の同時実行競合を防ぐ。
_INTEGRATION_GROUP = pytest.mark.xdist_group("integration")


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """統合テスト（tests/integration/ 配下）に xdist_group マーカーを自動付与する."""
    for item in items:
        if "/integration/" in item.nodeid or "\\integration\\" in item.nodeid:
            item.add_marker(_INTEGRATION_GROUP)


# ---------------------------------------------------------------------------
# DB シードヘルパー
# ---------------------------------------------------------------------------


def seed_race(
    conn: Any,
    race_id: str = "202506150611",
    race_date: str = "2025-06-15",
    course_cd: str = "06",
    race_number: int = 11,
    round_number: int = 3,
    day_number: int = 8,
) -> None:
    """テスト用のレースを1件シード投入する."""
    conn.execute(
        text("""
            INSERT INTO races (race_id, race_date, course_cd, race_number,
                               round_number, day_number)
            VALUES (:race_id, CAST(:race_date AS date), :course_cd, :race_number,
                    :round_number, :day_number)
            ON CONFLICT (race_id) DO NOTHING
        """),
        {
            "race_id": race_id,
            "race_date": race_date,
            "course_cd": course_cd,
            "race_number": race_number,
            "round_number": round_number,
            "day_number": day_number,
        },
    )


def seed_race_entry(
    conn: Any,
    race_id: str = "202506150611",
    horse_cd: str = "2021100001",
    horse_number: int = 1,
    race_date: str = "2025-06-15",
    course_cd: str = "06",
    jockey_cd: str | None = None,
    trainer_cd: str | None = None,
) -> None:
    """テスト用の出走馬を1件シード投入する. horse ゴーストも自動作成."""
    conn.execute(
        text("""
            INSERT INTO horses (horse_cd, horse_name, is_stub)
            VALUES (:horse_cd, :horse_cd, TRUE)
            ON CONFLICT (horse_cd) DO NOTHING
        """),
        {"horse_cd": horse_cd},
    )
    if jockey_cd:
        conn.execute(
            text("""
                INSERT INTO jockeys (jockey_cd, jockey_name, is_stub)
                VALUES (:jockey_cd, :jockey_cd, TRUE)
                ON CONFLICT (jockey_cd) DO NOTHING
            """),
            {"jockey_cd": jockey_cd},
        )
    if trainer_cd:
        conn.execute(
            text("""
                INSERT INTO trainers (trainer_cd, trainer_name, is_stub)
                VALUES (:trainer_cd, :trainer_cd, TRUE)
                ON CONFLICT (trainer_cd) DO NOTHING
            """),
            {"trainer_cd": trainer_cd},
        )
    conn.execute(
        text("""
            INSERT INTO race_entries (race_id, horse_cd, horse_number, race_date, course_cd,
                                      jockey_cd, trainer_cd)
            VALUES (:race_id, :horse_cd, :horse_number, CAST(:race_date AS date), :course_cd,
                    :jockey_cd, :trainer_cd)
            ON CONFLICT (race_id, horse_number, race_date) DO NOTHING
        """),
        {
            "race_id": race_id,
            "horse_cd": horse_cd,
            "horse_number": horse_number,
            "race_date": race_date,
            "course_cd": course_cd,
            "jockey_cd": jockey_cd,
            "trainer_cd": trainer_cd,
        },
    )


# ---------------------------------------------------------------------------
# テーブル TRUNCATE ヘルパー
# ---------------------------------------------------------------------------

CORE_TABLES = "race_entries, races, horses, jockeys, trainers, owners, breeders"


def truncate_core(conn: Any) -> None:
    """コアテーブルを TRUNCATE する."""
    conn.execute(text(f"TRUNCATE {CORE_TABLES} RESTART IDENTITY CASCADE"))
