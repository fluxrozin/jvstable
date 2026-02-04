"""pytest 共通 fixture とマーカー."""

from __future__ import annotations

import pytest


def pytest_configure(config: pytest.Config) -> None:
    """integration マーカーを登録."""
    config.addinivalue_line(
        "markers",
        "integration: 結合テスト（PostgreSQL 接続が必要、DB 未設定時はスキップ）",
    )


@pytest.fixture(scope="session")
def db_engine():
    """
    結合テスト用 DB エンジン.

    テスト開始前にテスト用 DB を自動作成し、終了後に自動削除する。
    本番用 DB 名（DB_NAME）に _test を付けた DB を使用する。
    postgres への接続に失敗した場合はスキップする。
    """
    engine = None
    try:
        from sqlalchemy import text

        from jvstable.infra.database import (
            create_engine_from_env_for_test,
            create_test_database,
            drop_test_database,
        )

        create_test_database()
        engine = create_engine_from_env_for_test()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        yield engine
    except Exception as e:
        pytest.skip(
            f"結合テスト用 PostgreSQL に接続できません（.env の DB_* を確認）: {e}"
        )
    finally:
        if engine is not None:
            engine.dispose()
        try:
            from jvstable.infra.database import drop_test_database

            drop_test_database()
        except Exception:
            pass
