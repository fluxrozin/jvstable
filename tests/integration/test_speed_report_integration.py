"""速報系ローダー（WH/WE/AV/JC/TC/CC）の結合テスト."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from jvstable.infra.database import init_database_schema
from jvstable.loaders.speed_report import (
    apply_av_exception,
    apply_cc_course_change,
    apply_jc_jockey_change,
    apply_tc_start_time,
    apply_we_weather,
    apply_wh_body_weight,
)

from .conftest import seed_race, seed_race_entry, truncate_core

# 共通テストデータ
RACE_ID = "202506030811"
RACE_DATE = "2025-06-15"
COURSE_CD = "06"


def _setup_race_with_entries(conn, num_entries: int = 2) -> None:
    """テスト用のレースと出走馬をシード投入する."""
    truncate_core(conn)
    seed_race(conn, RACE_ID, RACE_DATE, COURSE_CD, race_number=11)
    for i in range(1, num_entries + 1):
        seed_race_entry(
            conn,
            RACE_ID,
            horse_cd=f"H{i:09d}",
            horse_number=i,
            race_date=RACE_DATE,
            course_cd=COURSE_CD,
            jockey_cd=f"J{i:04d}",
        )


# ---------------------------------------------------------------------------
# WH: 馬体重
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_wh_body_weight_normal_update(db_engine) -> None:
    """WH: 正常な馬体重を race_entries に反映できること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        _setup_race_with_entries(conn)

    with db_engine.begin() as conn:
        count = apply_wh_body_weight(
            conn,
            [
                {
                    "race_id": RACE_ID,
                    "race_date": RACE_DATE,
                    "horse_number": 1,
                    "body_weight": 480,
                    "weight_diff_sign": "+",
                    "weight_diff": 4,
                },
            ],
        )
    assert count == 1

    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT body_weight, weight_diff_sign, weight_diff FROM race_entries "
                f"WHERE race_id = '{RACE_ID}' AND horse_number = 1"
            )
        ).fetchone()
    assert row[0] == 480
    assert row[1] == "+"
    assert row[2] == 4


@pytest.mark.integration
def test_wh_body_weight_multiple_horses(db_engine) -> None:
    """WH: 複数馬の体重を一括で反映できること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        _setup_race_with_entries(conn, num_entries=3)

    with db_engine.begin() as conn:
        count = apply_wh_body_weight(
            conn,
            [
                {
                    "race_id": RACE_ID,
                    "race_date": RACE_DATE,
                    "horse_number": 1,
                    "body_weight": 480,
                    "weight_diff_sign": "+",
                    "weight_diff": 4,
                },
                {
                    "race_id": RACE_ID,
                    "race_date": RACE_DATE,
                    "horse_number": 2,
                    "body_weight": 460,
                    "weight_diff_sign": "-",
                    "weight_diff": 2,
                },
                {
                    "race_id": RACE_ID,
                    "race_date": RACE_DATE,
                    "horse_number": 3,
                    "body_weight": 500,
                    "weight_diff_sign": "+",
                    "weight_diff": 0,
                },
            ],
        )
    assert count == 3


@pytest.mark.integration
def test_wh_body_weight_999_becomes_null(db_engine) -> None:
    """WH: body_weight が 999 の場合は NULL に変換されること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        _setup_race_with_entries(conn)

    with db_engine.begin() as conn:
        apply_wh_body_weight(
            conn,
            [
                {
                    "race_id": RACE_ID,
                    "race_date": RACE_DATE,
                    "horse_number": 1,
                    "body_weight": 999,
                    "weight_diff_sign": None,
                    "weight_diff": 999,
                },
            ],
        )

    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT body_weight, weight_diff FROM race_entries "
                f"WHERE race_id = '{RACE_ID}' AND horse_number = 1"
            )
        ).fetchone()
    assert row[0] is None, "body_weight=999 は NULL になること"
    assert row[1] is None, "weight_diff=999 は NULL になること"


# ---------------------------------------------------------------------------
# WE: 天候馬場
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_we_weather_normal_update(db_engine) -> None:
    """WE: 天候・馬場を races に反映できること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        _setup_race_with_entries(conn)

    # race_id_prefix: 先頭10文字
    prefix = RACE_ID[:10]
    with db_engine.begin() as conn:
        count = apply_we_weather(
            conn,
            {
                "race_id_prefix": prefix,
                "weather_cd": "1",
                "track_condition_cd": "1",
                "track_moisture": "1",
            },
        )
    assert count >= 1

    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                f"SELECT weather_cd, track_condition_cd FROM races WHERE race_id = '{RACE_ID}'"
            )
        ).fetchone()
    assert row[0] == "1"
    assert row[1] == "1"


@pytest.mark.integration
def test_we_weather_preserves_existing_with_coalesce(db_engine) -> None:
    """WE: NULL のフィールドは既存値を保持すること（COALESCE）."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        _setup_race_with_entries(conn)

    prefix = RACE_ID[:10]
    # 初回: weather_cd をセット
    with db_engine.begin() as conn:
        apply_we_weather(
            conn,
            {"race_id_prefix": prefix, "weather_cd": "2"},
        )

    # 2回目: weather_cd=None で track_condition_cd のみ更新
    with db_engine.begin() as conn:
        apply_we_weather(
            conn,
            {"race_id_prefix": prefix, "weather_cd": None, "track_condition_cd": "3"},
        )

    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                f"SELECT weather_cd, track_condition_cd FROM races WHERE race_id = '{RACE_ID}'"
            )
        ).fetchone()
    assert row[0] == "2", "weather_cd は既存値が保持されること"
    assert row[1] == "3", "track_condition_cd は更新されること"


# ---------------------------------------------------------------------------
# AV: 出走取消・競走除外
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_av_exception_sets_cancelled(db_engine) -> None:
    """AV: 出走取消が race_entries に反映されること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        _setup_race_with_entries(conn)

    with db_engine.begin() as conn:
        count = apply_av_exception(
            conn,
            {
                "race_id": RACE_ID,
                "race_date": RACE_DATE,
                "horse_number": 1,
                "exception_cd": "1",
            },
        )
    assert count == 1

    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT exception_cd, is_cancelled FROM race_entries "
                f"WHERE race_id = '{RACE_ID}' AND horse_number = 1"
            )
        ).fetchone()
    assert row[0] == "1"
    assert row[1] is True


@pytest.mark.integration
def test_av_exception_default_code(db_engine) -> None:
    """AV: exception_cd 未指定の場合デフォルト '1' が設定されること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        _setup_race_with_entries(conn)

    with db_engine.begin() as conn:
        count = apply_av_exception(
            conn,
            {
                "race_id": RACE_ID,
                "race_date": RACE_DATE,
                "horse_number": 2,
            },
        )
    assert count == 1

    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT exception_cd FROM race_entries "
                f"WHERE race_id = '{RACE_ID}' AND horse_number = 2"
            )
        ).fetchone()
    assert row[0] == "1", "デフォルトの exception_cd='1' が設定されること"


# ---------------------------------------------------------------------------
# JC: 騎手変更
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_jc_jockey_change_updates(db_engine) -> None:
    """JC: 騎手変更が race_entries に反映されること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        _setup_race_with_entries(conn)

    with db_engine.begin() as conn:
        count = apply_jc_jockey_change(
            conn,
            {
                "race_id": RACE_ID,
                "race_date": RACE_DATE,
                "horse_number": 1,
                "jockey_cd": "99999",
                "jockey_name": "新騎手",
                "jockey_cd_before": "J0001",
                "jockey_name_before": "旧騎手",
            },
        )
    assert count == 1

    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT jockey_cd, jockey_name, jockey_cd_before, jockey_name_before "
                f"FROM race_entries WHERE race_id = '{RACE_ID}' AND horse_number = 1"
            )
        ).fetchone()
    assert row[0] == "99999"
    assert row[1] == "新騎手"
    assert row[2] == "J0001"
    assert row[3] == "旧騎手"


@pytest.mark.integration
def test_jc_jockey_change_preserves_before(db_engine) -> None:
    """JC: _before フィールドが COALESCE で既存値保持されること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        _setup_race_with_entries(conn)

    # 初回: before を設定
    with db_engine.begin() as conn:
        apply_jc_jockey_change(
            conn,
            {
                "race_id": RACE_ID,
                "race_date": RACE_DATE,
                "horse_number": 1,
                "jockey_cd": "88888",
                "jockey_cd_before": "J0001",
            },
        )

    # 2回目: before=None で jockey_cd のみ更新
    with db_engine.begin() as conn:
        apply_jc_jockey_change(
            conn,
            {
                "race_id": RACE_ID,
                "race_date": RACE_DATE,
                "horse_number": 1,
                "jockey_cd": "77777",
                "jockey_cd_before": None,
            },
        )

    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT jockey_cd, jockey_cd_before FROM race_entries "
                f"WHERE race_id = '{RACE_ID}' AND horse_number = 1"
            )
        ).fetchone()
    assert row[0] == "77777", "jockey_cd は最新値"
    assert row[1] == "J0001", "jockey_cd_before は既存値が保持されること"


# ---------------------------------------------------------------------------
# TC: 発走時刻変更
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_tc_start_time_change(db_engine) -> None:
    """TC: 発走時刻変更が races に反映されること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        _setup_race_with_entries(conn)

    with db_engine.begin() as conn:
        count = apply_tc_start_time(
            conn,
            {
                "race_id": RACE_ID,
                "start_time": "1530",
                "start_time_before": "1500",
            },
        )
    assert count == 1

    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                f"SELECT start_time, start_time_before FROM races WHERE race_id = '{RACE_ID}'"
            )
        ).fetchone()
    assert row[0] == "1530"
    assert row[1] == "1500"


@pytest.mark.integration
def test_tc_start_time_before_preserved(db_engine) -> None:
    """TC: start_time_before が COALESCE で既存値保持されること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        _setup_race_with_entries(conn)

    # 初回: before を設定
    with db_engine.begin() as conn:
        apply_tc_start_time(
            conn,
            {
                "race_id": RACE_ID,
                "start_time": "1530",
                "start_time_before": "1500",
            },
        )

    # 2回目: before=None で start_time のみ更新
    with db_engine.begin() as conn:
        apply_tc_start_time(
            conn,
            {
                "race_id": RACE_ID,
                "start_time": "1545",
                "start_time_before": None,
            },
        )

    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                f"SELECT start_time, start_time_before FROM races WHERE race_id = '{RACE_ID}'"
            )
        ).fetchone()
    assert row[0] == "1545", "start_time は最新値"
    assert row[1] == "1500", "start_time_before は既存値が保持"


# ---------------------------------------------------------------------------
# CC: コース変更
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_cc_course_change(db_engine) -> None:
    """CC: コース変更が races に反映されること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        _setup_race_with_entries(conn)

    with db_engine.begin() as conn:
        count = apply_cc_course_change(
            conn,
            {
                "race_id": RACE_ID,
                "distance": 2000,
                "track_cd": "22",
                "distance_before": 1800,
                "track_cd_before": "21",
            },
        )
    assert count == 1

    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT distance, track_cd, distance_before, track_cd_before "
                f"FROM races WHERE race_id = '{RACE_ID}'"
            )
        ).fetchone()
    assert row[0] == 2000
    assert row[1] == "22"
    assert row[2] == 1800
    assert row[3] == "21"


@pytest.mark.integration
def test_cc_course_change_before_preserved(db_engine) -> None:
    """CC: _before フィールドが COALESCE で既存値保持されること."""
    init_database_schema(db_engine)
    with db_engine.begin() as conn:
        _setup_race_with_entries(conn)

    # 初回: before を設定
    with db_engine.begin() as conn:
        apply_cc_course_change(
            conn,
            {
                "race_id": RACE_ID,
                "distance": 2000,
                "track_cd": "22",
                "distance_before": 1800,
                "track_cd_before": "21",
            },
        )

    # 2回目: before=None で distance のみ更新
    with db_engine.begin() as conn:
        apply_cc_course_change(
            conn,
            {
                "race_id": RACE_ID,
                "distance": 2200,
                "track_cd": None,
                "distance_before": None,
                "track_cd_before": None,
            },
        )

    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT distance, track_cd, distance_before, track_cd_before "
                f"FROM races WHERE race_id = '{RACE_ID}'"
            )
        ).fetchone()
    assert row[0] == 2200, "distance は最新値"
    assert row[1] == "22", "track_cd は既存値が保持"
    assert row[2] == 1800, "distance_before は既存値が保持"
    assert row[3] == "21", "track_cd_before は既存値が保持"
