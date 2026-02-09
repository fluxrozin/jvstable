"""マスタ系ローダー（UM/KS/CH/BN/BR）の結合テスト."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from jvstable.infra.database import init_database_schema
from jvstable.loaders.masters import (
    upsert_breeder,
    upsert_horse,
    upsert_jockey,
    upsert_owner,
    upsert_trainer,
)


# ---------------------------------------------------------------------------
# UM: horses
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_upsert_horse_insert_new(db_engine) -> None:
    """UM: 新規 horse を INSERT できること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE race_entries, races, horses, jockeys, trainers, owners, breeders RESTART IDENTITY CASCADE"
            )
        )

    upsert_horse(
        db_engine,
        {
            "horse_cd": "2021100001",
            "horse_name": "テスト馬",
            "horse_sex_cd": "1",
            "coat_color_cd": "01",
            "sire_cd": "1990100001",
            "sire_name": "父馬",
            "dam_cd": "1995200001",
            "dam_name": "母馬",
        },
    )

    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT horse_name, horse_sex_cd, is_stub FROM horses WHERE horse_cd = '2021100001'"
            )
        ).fetchone()
    assert row is not None
    assert row[0] == "テスト馬"
    assert row[1] == "1"
    assert row[2] is False


@pytest.mark.integration
def test_upsert_horse_upsert_overwrites(db_engine) -> None:
    """UM: 同一 horse_cd で再投入すると上書きされること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE race_entries, races, horses, jockeys, trainers, owners, breeders RESTART IDENTITY CASCADE"
            )
        )

    upsert_horse(db_engine, {"horse_cd": "2021100002", "horse_name": "初回名"})
    upsert_horse(db_engine, {"horse_cd": "2021100002", "horse_name": "更新名"})

    with db_engine.connect() as conn:
        name = conn.execute(
            text("SELECT horse_name FROM horses WHERE horse_cd = '2021100002'")
        ).scalar()
    assert name == "更新名"


@pytest.mark.integration
def test_upsert_horse_overwrites_ghost(db_engine) -> None:
    """UM: ゴーストレコード（is_stub=TRUE）を正式データで上書きできること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE race_entries, races, horses, jockeys, trainers, owners, breeders RESTART IDENTITY CASCADE"
            )
        )

    # ゴースト作成
    upsert_horse(
        db_engine,
        {"horse_cd": "2021100003", "horse_name": "ゴースト"},
        is_stub=True,
    )
    with db_engine.connect() as conn:
        stub = conn.execute(
            text("SELECT is_stub FROM horses WHERE horse_cd = '2021100003'")
        ).scalar()
    assert stub is True

    # 正式データで上書き
    upsert_horse(
        db_engine,
        {"horse_cd": "2021100003", "horse_name": "正式馬名", "horse_sex_cd": "2"},
    )
    with db_engine.connect() as conn:
        row = conn.execute(
            text("SELECT horse_name, is_stub FROM horses WHERE horse_cd = '2021100003'")
        ).fetchone()
    assert row[0] == "正式馬名"
    assert row[1] is False


@pytest.mark.integration
def test_upsert_horse_bloodline_denormalized(db_engine) -> None:
    """UM: 3代血統が非正規化カラムに保存されること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE race_entries, races, horses, jockeys, trainers, owners, breeders RESTART IDENTITY CASCADE"
            )
        )

    upsert_horse(
        db_engine,
        {
            "horse_cd": "2021100004",
            "horse_name": "血統テスト馬",
            "sire_cd": "1990100001",
            "sire_name": "父馬",
            "dam_cd": "1995200001",
            "dam_name": "母馬",
            "dam_sire_cd": "1985100001",
            "dam_sire_name": "母父馬",
            "sire_sire_cd": "1980100001",
            "sire_sire_name": "父父馬",
        },
    )

    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT sire_cd, sire_name, dam_cd, dam_name, dam_sire_cd, dam_sire_name "
                "FROM horses WHERE horse_cd = '2021100004'"
            )
        ).fetchone()
    assert row is not None
    assert row[0] == "1990100001"
    assert row[1] == "父馬"
    assert row[2] == "1995200001"
    assert row[3] == "母馬"
    assert row[4] == "1985100001"
    assert row[5] == "母父馬"


# ---------------------------------------------------------------------------
# KS: jockeys
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_upsert_jockey_insert_new(db_engine) -> None:
    """KS: 新規 jockey を INSERT できること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE race_entries, races, horses, jockeys, trainers, owners, breeders RESTART IDENTITY CASCADE"
            )
        )

    upsert_jockey(
        db_engine,
        {"jockey_cd": "01234", "jockey_name": "テスト騎手", "gender_cd": "1"},
    )

    with db_engine.connect() as conn:
        row = conn.execute(
            text("SELECT jockey_name, is_stub FROM jockeys WHERE jockey_cd = '01234'")
        ).fetchone()
    assert row is not None
    assert row[0] == "テスト騎手"
    assert row[1] is False


@pytest.mark.integration
def test_upsert_jockey_upsert_overwrites(db_engine) -> None:
    """KS: 同一 jockey_cd で再投入すると上書きされること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE race_entries, races, horses, jockeys, trainers, owners, breeders RESTART IDENTITY CASCADE"
            )
        )

    upsert_jockey(db_engine, {"jockey_cd": "01235", "jockey_name": "初回"})
    upsert_jockey(db_engine, {"jockey_cd": "01235", "jockey_name": "更新"})

    with db_engine.connect() as conn:
        name = conn.execute(
            text("SELECT jockey_name FROM jockeys WHERE jockey_cd = '01235'")
        ).scalar()
    assert name == "更新"


@pytest.mark.integration
def test_upsert_jockey_overwrites_ghost(db_engine) -> None:
    """KS: ゴーストレコードを正式データで上書きできること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE race_entries, races, horses, jockeys, trainers, owners, breeders RESTART IDENTITY CASCADE"
            )
        )

    upsert_jockey(
        db_engine,
        {"jockey_cd": "01236", "jockey_name": "ゴースト"},
        is_stub=True,
    )
    upsert_jockey(
        db_engine,
        {"jockey_cd": "01236", "jockey_name": "正式名"},
    )

    with db_engine.connect() as conn:
        row = conn.execute(
            text("SELECT jockey_name, is_stub FROM jockeys WHERE jockey_cd = '01236'")
        ).fetchone()
    assert row[0] == "正式名"
    assert row[1] is False


# ---------------------------------------------------------------------------
# CH: trainers
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_upsert_trainer_insert_new(db_engine) -> None:
    """CH: 新規 trainer を INSERT できること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE race_entries, races, horses, jockeys, trainers, owners, breeders RESTART IDENTITY CASCADE"
            )
        )

    upsert_trainer(
        db_engine,
        {"trainer_cd": "01001", "trainer_name": "テスト調教師"},
    )

    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT trainer_name, is_stub FROM trainers WHERE trainer_cd = '01001'"
            )
        ).fetchone()
    assert row is not None
    assert row[0] == "テスト調教師"
    assert row[1] is False


@pytest.mark.integration
def test_upsert_trainer_upsert_overwrites(db_engine) -> None:
    """CH: 同一 trainer_cd で再投入すると上書きされること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE race_entries, races, horses, jockeys, trainers, owners, breeders RESTART IDENTITY CASCADE"
            )
        )

    upsert_trainer(db_engine, {"trainer_cd": "01002", "trainer_name": "初回"})
    upsert_trainer(db_engine, {"trainer_cd": "01002", "trainer_name": "更新"})

    with db_engine.connect() as conn:
        name = conn.execute(
            text("SELECT trainer_name FROM trainers WHERE trainer_cd = '01002'")
        ).scalar()
    assert name == "更新"


@pytest.mark.integration
def test_upsert_trainer_overwrites_ghost(db_engine) -> None:
    """CH: ゴーストレコードを正式データで上書きできること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE race_entries, races, horses, jockeys, trainers, owners, breeders RESTART IDENTITY CASCADE"
            )
        )

    upsert_trainer(
        db_engine,
        {"trainer_cd": "01003", "trainer_name": "ゴースト"},
        is_stub=True,
    )
    upsert_trainer(
        db_engine,
        {"trainer_cd": "01003", "trainer_name": "正式調教師"},
    )

    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT trainer_name, is_stub FROM trainers WHERE trainer_cd = '01003'"
            )
        ).fetchone()
    assert row[0] == "正式調教師"
    assert row[1] is False


# ---------------------------------------------------------------------------
# BN: breeders
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_upsert_breeder_insert_new(db_engine) -> None:
    """BN: 新規 breeder を INSERT できること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE race_entries, races, horses, jockeys, trainers, owners, breeders RESTART IDENTITY CASCADE"
            )
        )

    upsert_breeder(
        db_engine,
        {"breeder_cd": "12345", "breeder_name": "テスト牧場"},
    )

    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT breeder_name, is_stub FROM breeders WHERE breeder_cd = '12345'"
            )
        ).fetchone()
    assert row is not None
    assert row[0] == "テスト牧場"
    assert row[1] is False


@pytest.mark.integration
def test_upsert_breeder_upsert_overwrites(db_engine) -> None:
    """BN: 同一 breeder_cd で再投入すると上書きされること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE race_entries, races, horses, jockeys, trainers, owners, breeders RESTART IDENTITY CASCADE"
            )
        )

    upsert_breeder(db_engine, {"breeder_cd": "12346", "breeder_name": "初回"})
    upsert_breeder(db_engine, {"breeder_cd": "12346", "breeder_name": "更新"})

    with db_engine.connect() as conn:
        name = conn.execute(
            text("SELECT breeder_name FROM breeders WHERE breeder_cd = '12346'")
        ).scalar()
    assert name == "更新"


# ---------------------------------------------------------------------------
# BR: owners
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_upsert_owner_insert_new(db_engine) -> None:
    """BR: 新規 owner を INSERT できること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE race_entries, races, horses, jockeys, trainers, owners, breeders RESTART IDENTITY CASCADE"
            )
        )

    upsert_owner(
        db_engine,
        {"owner_cd": "654321", "owner_name": "テスト馬主"},
    )

    with db_engine.connect() as conn:
        row = conn.execute(
            text("SELECT owner_name, is_stub FROM owners WHERE owner_cd = '654321'")
        ).fetchone()
    assert row is not None
    assert row[0] == "テスト馬主"
    assert row[1] is False


@pytest.mark.integration
def test_upsert_owner_upsert_overwrites(db_engine) -> None:
    """BR: 同一 owner_cd で再投入すると上書きされること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE race_entries, races, horses, jockeys, trainers, owners, breeders RESTART IDENTITY CASCADE"
            )
        )

    upsert_owner(db_engine, {"owner_cd": "654322", "owner_name": "初回"})
    upsert_owner(db_engine, {"owner_cd": "654322", "owner_name": "更新"})

    with db_engine.connect() as conn:
        name = conn.execute(
            text("SELECT owner_name FROM owners WHERE owner_cd = '654322'")
        ).scalar()
    assert name == "更新"
