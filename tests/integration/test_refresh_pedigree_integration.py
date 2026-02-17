"""pedigree_closure 再構築の結合テスト."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from jvstable.infra.database import refresh_pedigree_closure


@pytest.mark.integration
def test_refresh_pedigree_closure_populates_table(db_engine) -> None:
    """
    horses に sire_cd / dam_cd を持つ馬を投入したあと refresh_pedigree_closure を実行すると、
    pedigree_closure に祖先-子孫の組が投入されること。
    """
    with db_engine.begin() as conn:
        conn.execute(text("TRUNCATE pedigree_closure, horses RESTART IDENTITY CASCADE"))

    with db_engine.begin() as conn:
        conn.execute(
            text("""
                INSERT INTO horses (horse_cd, horse_name)
                VALUES ('0000000002', '馬B'), ('0000000003', '馬C')
            """)
        )
        conn.execute(
            text("""
                INSERT INTO horses (horse_cd, horse_name, sire_cd, dam_cd)
                VALUES ('0000000001', '馬A', '0000000002', '0000000003')
            """)
        )

    refresh_pedigree_closure(db_engine)

    with db_engine.connect() as conn:
        count = conn.execute(text("SELECT COUNT(*) FROM pedigree_closure")).scalar()
    assert count is not None and count >= 2, (
        "pedigree_closure に親-子の組が投入されていること（馬B→馬A, 馬C→馬A）"
    )

    with db_engine.connect() as conn:
        rows = conn.execute(
            text("""
                SELECT ancestor_cd, descendant_cd, generation
                FROM pedigree_closure
                WHERE descendant_cd = '0000000001' AND generation = 1
            """)
        ).fetchall()
    ancestor_cds = {r[0] for r in rows}
    assert "0000000002" in ancestor_cds and "0000000003" in ancestor_cds
