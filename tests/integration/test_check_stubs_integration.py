"""check-stubs コマンドの結合テスト（Phase 2 受け入れ: 9.3）."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from jvstable.infra.database import init_database_schema
from jvstable.orchestration.check_stubs import run_check_stubs


@pytest.mark.integration
def test_check_stubs_detects_old_stub_records(db_engine) -> None:
    """
    7日以上 is_stub=TRUE のレコードがテーブル別・件数付きで検出されること (9.3).

    acceptance-checklist 9.3: check-stubs を実行すると、7 日以上
    is_stub=TRUE のレコードがテーブル別・件数付きで表示されること。
    """
    init_database_schema(db_engine)

    with db_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE race_entries, races, horses, jockeys, trainers, owners, breeders RESTART IDENTITY CASCADE"
            )
        )
        # 8日前の created_at を持つゴーストレコードを挿入
        old_time = datetime.now(timezone.utc) - timedelta(days=8)
        conn.execute(
            text("""
                INSERT INTO horses (horse_cd, horse_name, is_stub, created_at)
                VALUES (:horse_cd, :horse_name, TRUE, :created_at)
            """),
            {
                "horse_cd": "STUB000001",
                "horse_name": "スタブ馬1",
                "created_at": old_time,
            },
        )
        conn.execute(
            text("""
                INSERT INTO horses (horse_cd, horse_name, is_stub, created_at)
                VALUES (:horse_cd, :horse_name, TRUE, :created_at)
            """),
            {
                "horse_cd": "STUB000002",
                "horse_name": "スタブ馬2",
                "created_at": old_time,
            },
        )
        conn.execute(
            text("""
                INSERT INTO jockeys (jockey_cd, jockey_name, jockey_short_name, is_stub, created_at)
                VALUES (:jockey_cd, :jockey_name, :jockey_short_name, TRUE, :created_at)
            """),
            {
                "jockey_cd": "77777",
                "jockey_name": "スタブ騎手",
                "jockey_short_name": "スタブ",
                "created_at": old_time,
            },
        )

    results = run_check_stubs(db_engine)

    # 結果の検証: run_check_stubs は dict[str, list[dict]] を返す
    assert results is not None, "run_check_stubs が結果を返すこと"
    assert "horses" in results, "horses テーブルが結果に含まれること"
    assert "jockeys" in results, "jockeys テーブルが結果に含まれること"
    assert len(results["horses"]) >= 2, "horses に 2 件以上の残留ゴーストがあること"
    assert len(results["jockeys"]) >= 1, "jockeys に 1 件以上の残留ゴーストがあること"


@pytest.mark.integration
def test_check_stubs_ignores_recent_stubs(db_engine) -> None:
    """
    7日未満の is_stub=TRUE のレコードは検出されないこと.

    新しく作成されたゴーストレコードは残留ゴーストとして扱わない。
    """
    init_database_schema(db_engine)

    with db_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE race_entries, races, horses, jockeys, trainers, owners, breeders RESTART IDENTITY CASCADE"
            )
        )
        # 今日作成された is_stub=TRUE のレコード（検出されないはず）
        conn.execute(
            text("""
                INSERT INTO horses (horse_cd, horse_name, is_stub)
                VALUES ('RECENT0001', '最近のスタブ馬', TRUE)
            """)
        )

    results = run_check_stubs(db_engine)

    # horses が空リストであること（7日未満のスタブは検出されない）
    assert len(results.get("horses", [])) == 0, "7日未満のスタブは検出されないこと"


@pytest.mark.integration
def test_check_stubs_ignores_non_stub_records(db_engine) -> None:
    """
    is_stub=FALSE のレコードは検出されないこと.
    """
    init_database_schema(db_engine)

    with db_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE race_entries, races, horses, jockeys, trainers, owners, breeders RESTART IDENTITY CASCADE"
            )
        )
        # 8日前に作成された is_stub=FALSE のレコード（検出されないはず）
        old_time = datetime.now(timezone.utc) - timedelta(days=8)
        conn.execute(
            text("""
                INSERT INTO horses (horse_cd, horse_name, is_stub, created_at)
                VALUES (:horse_cd, :horse_name, FALSE, :created_at)
            """),
            {"horse_cd": "REAL000001", "horse_name": "正式馬", "created_at": old_time},
        )

    results = run_check_stubs(db_engine)

    # horses が空リストであること（is_stub=FALSE は検出されない）
    assert len(results.get("horses", [])) == 0, (
        "is_stub=FALSE のレコードは検出されないこと"
    )
