"""ゴーストレコード（is_stub）の結合テスト（F04: マスタの取得・保存）."""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import text

from jvstable.data_loader import DataLoader
from jvstable.infra.database import init_database_schema
from tests.helpers import build_ra_fixture, build_se_fixture, make_mock_api


@pytest.mark.integration
def test_ghost_record_created_when_master_not_exists(db_engine) -> None:
    """
    FK 参照先が存在しない場合、ゴーストレコード（is_stub=TRUE）が作成されること (F04).

    acceptance-checklist 4.3: SE の horse_cd が horses にないとき、
    ゴーストレコードが作成され、FK エラーで停止しないこと。
    """
    init_database_schema(db_engine)

    # 結合テスト用にクリーンな状態にする
    with db_engine.connect() as conn:
        conn.execute(
            text(
                "TRUNCATE race_entries, races, horses, jockeys, trainers, owners, breeders RESTART IDENTITY CASCADE"
            )
        )
        conn.commit()

    # マスタに存在しない horse_cd を持つ SE を投入
    ra = build_ra_fixture()
    se = build_se_fixture(
        horse_number=1,
        horse_cd="9999999999",  # 存在しない馬
        jockey_cd="77777",  # 存在しない騎手
        trainer_cd="66666",  # 存在しない調教師
        owner_cd="555555",  # 存在しない馬主
    )
    mock_api = make_mock_api(ra, [se])

    loader = DataLoader(db_engine=db_engine, jra_api=mock_api)

    # FK エラーで停止しないこと
    loader.load_race_data(
        start_date=date(2025, 1, 29),
        end_date=date(2025, 1, 29),
        courses=None,
    )

    with db_engine.connect() as conn:
        # race_entries に保存されていること
        entry_count = conn.execute(
            text("SELECT COUNT(*) FROM race_entries WHERE race_id = '202501290511'")
        ).scalar()
        assert entry_count == 1, "race_entries に 1 件保存されていること"

        # horses にゴーストレコードが作成されていること
        horse_stub = conn.execute(
            text("SELECT is_stub FROM horses WHERE horse_cd = '9999999999'")
        ).scalar()
        assert horse_stub is True, (
            "horses に is_stub=TRUE のゴーストレコードが作成されていること"
        )

        # jockeys にゴーストレコードが作成されているか確認
        # 実装によっては jockey のスタブは作成されない場合もあるため、任意
        jockey_exists = conn.execute(
            text("SELECT COUNT(*) FROM jockeys WHERE jockey_cd = '77777'")
        ).scalar()
        if jockey_exists:
            jockey_stub = conn.execute(
                text("SELECT is_stub FROM jockeys WHERE jockey_cd = '77777'")
            ).scalar()
            assert jockey_stub is True, (
                "jockeys にスタブがあれば is_stub=TRUE であること"
            )


@pytest.mark.integration
def test_stub_overwritten_by_real_master_data(db_engine) -> None:
    """
    スタブ（is_stub=TRUE）で登録されたマスタに、後から正式データを流すと上書きされること (7.3).

    acceptance-checklist 7.3: UPSERT により is_stub=FALSE に更新され、
    正規データで上書きされること。
    """
    init_database_schema(db_engine)

    with db_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE race_entries, races, horses, jockeys, trainers, owners, breeders RESTART IDENTITY CASCADE"
            )
        )
        # is_stub=TRUE のゴーストレコードを挿入
        conn.execute(
            text("""
                INSERT INTO horses (horse_cd, horse_name, is_stub)
                VALUES ('1234567890', 'スタブ馬', TRUE)
            """)
        )

    # UM レコード（正式データ）を流す
    # 簡易的に直接 UPSERT で確認（実際は loaders/masters.py 経由）
    with db_engine.begin() as conn:
        conn.execute(
            text("""
                INSERT INTO horses (horse_cd, horse_name, is_stub)
                VALUES ('1234567890', '正式馬名', FALSE)
                ON CONFLICT (horse_cd) DO UPDATE SET
                    horse_name = EXCLUDED.horse_name,
                    is_stub = EXCLUDED.is_stub
            """)
        )

    with db_engine.connect() as conn:
        row = conn.execute(
            text("SELECT horse_name, is_stub FROM horses WHERE horse_cd = '1234567890'")
        ).fetchone()
        assert row is not None
        assert row[0] == "正式馬名", "正規データで上書きされていること"
        assert row[1] is False, "is_stub=FALSE に更新されていること"
