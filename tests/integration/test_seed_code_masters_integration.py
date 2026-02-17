"""code_masters シード投入の結合テスト."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from jvstable.infra.database import seed_code_masters


@pytest.mark.integration
def test_seed_code_masters_after_init_populates_table(db_engine) -> None:
    """
    init_database_schema の直後に seed_code_masters を実行すると、
    code_masters にレコードが投入されること。
    """
    with db_engine.begin() as conn:
        conn.execute(text("TRUNCATE code_masters RESTART IDENTITY CASCADE"))
    seed_code_masters(db_engine)

    with db_engine.connect() as conn:
        count = conn.execute(text("SELECT COUNT(*) FROM code_masters")).scalar()
    assert count is not None and count > 0, "code_masters にシードが投入されていること"
