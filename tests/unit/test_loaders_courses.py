"""loaders.courses の単体テスト."""

from __future__ import annotations

from unittest.mock import MagicMock

from jvstable.loaders.courses import (
    _course_record_row_params,
    _course_row_params,
    _dedupe_course_records_rows,
    _dedupe_rows_by_key,
    _record_time_to_seconds,
    upsert_course,
    upsert_course_records_batch,
    upsert_courses_batch,
)

# --- _course_row_params ---


def test_course_row_params_valid() -> None:
    """_course_row_params: 必須フィールドがあるときパラメータ辞書を返す."""
    data = {
        "course_cd": "05",
        "track_cd": "22",
        "distance": 2000,
        "modification_date": "2025-01-01",
        "course_description": "中山芝2000m",
    }
    result = _course_row_params(data, 0)
    assert result is not None
    assert result["course_cd_0"] == "05"
    assert result["track_cd_0"] == "22"
    assert result["distance_0"] == 2000
    assert result["modification_date_0"] == "2025-01-01"
    assert result["course_description_0"] == "中山芝2000m"


def test_course_row_params_missing_course_cd() -> None:
    """_course_row_params: course_cd がないと None を返す."""
    data = {"track_cd": "22", "distance": 2000}
    assert _course_row_params(data, 0) is None


def test_course_row_params_missing_track_cd() -> None:
    """_course_row_params: track_cd がないと None を返す."""
    data = {"course_cd": "05", "distance": 2000}
    assert _course_row_params(data, 0) is None


def test_course_row_params_missing_distance() -> None:
    """_course_row_params: distance がないと None を返す."""
    data = {"course_cd": "05", "track_cd": "22"}
    assert _course_row_params(data, 0) is None


def test_course_row_params_invalid_distance() -> None:
    """_course_row_params: distance が数値変換できないと None を返す."""
    data = {"course_cd": "05", "track_cd": "22", "distance": "invalid"}
    assert _course_row_params(data, 0) is None


def test_course_row_params_string_distance() -> None:
    """_course_row_params: distance が文字列でも整数変換できればOK."""
    data = {"course_cd": "05", "track_cd": "22", "distance": "2000"}
    result = _course_row_params(data, 0)
    assert result is not None
    assert result["distance_0"] == 2000


# --- _dedupe_rows_by_key ---


def test_dedupe_rows_by_key_unique() -> None:
    """_dedupe_rows_by_key: 一意なキーのときはそのまま返す."""
    rows = [
        {"course_cd": "05", "track_cd": "22", "distance": 2000},
        {"course_cd": "06", "track_cd": "22", "distance": 1600},
    ]
    result = _dedupe_rows_by_key(rows, ["course_cd", "track_cd", "distance"])
    assert len(result) == 2


def test_dedupe_rows_by_key_duplicate() -> None:
    """_dedupe_rows_by_key: 重複があるとき最後の行を採用する."""
    rows = [
        {"course_cd": "05", "track_cd": "22", "distance": 2000, "desc": "first"},
        {"course_cd": "05", "track_cd": "22", "distance": 2000, "desc": "second"},
    ]
    result = _dedupe_rows_by_key(rows, ["course_cd", "track_cd", "distance"])
    assert len(result) == 1
    assert result[0]["desc"] == "second"


def test_dedupe_rows_by_key_empty() -> None:
    """_dedupe_rows_by_key: 空リストは空リストを返す."""
    assert _dedupe_rows_by_key([], ["course_cd"]) == []


# --- _record_time_to_seconds ---


def test_record_time_to_seconds_valid() -> None:
    """_record_time_to_seconds: 4桁のレコードタイムを秒数に変換する."""
    assert _record_time_to_seconds("1123") == 60 + 12 + 0.3
    assert _record_time_to_seconds("0000") == 0.0


def test_record_time_to_seconds_invalid_length() -> None:
    """_record_time_to_seconds: 4桁でないとき None."""
    assert _record_time_to_seconds("") is None
    assert _record_time_to_seconds("123") is None
    assert _record_time_to_seconds("12345") is None


def test_record_time_to_seconds_invalid_value() -> None:
    """_record_time_to_seconds: 数値変換できないとき None."""
    assert _record_time_to_seconds("1a23") is None


def test_record_time_to_seconds_none() -> None:
    """_record_time_to_seconds: None や空は None."""
    assert _record_time_to_seconds(None) is None


# --- _dedupe_course_records_rows ---


def test_dedupe_course_records_rows_unique() -> None:
    """_dedupe_course_records_rows: キーが一意なときはそのまま返す."""
    rows = [
        {"course_cd": "05", "track_cd": "22", "distance": 2000, "record_category": "1"},
        {"course_cd": "06", "track_cd": "22", "distance": 1600, "record_category": "1"},
    ]
    result = _dedupe_course_records_rows(rows)
    assert len(result) == 2


def test_dedupe_course_records_rows_duplicate() -> None:
    """_dedupe_course_records_rows: 重複時は最後の行を採用する."""
    rows = [
        {
            "course_cd": "05",
            "track_cd": "22",
            "distance": 2000,
            "record_category": "1",
            "x": 1,
        },
        {
            "course_cd": "05",
            "track_cd": "22",
            "distance": 2000,
            "record_category": "1",
            "x": 2,
        },
    ]
    result = _dedupe_course_records_rows(rows)
    assert len(result) == 1
    assert result[0]["x"] == 2


def test_dedupe_course_records_rows_incomplete_ignored() -> None:
    """_dedupe_course_records_rows: キーが揃わない行は除外される."""
    rows = [
        {"course_cd": "05", "track_cd": "22", "distance": 2000},
    ]
    result = _dedupe_course_records_rows(rows)
    assert len(result) == 0


# --- _course_record_row_params ---


def test_course_record_row_params_valid() -> None:
    """_course_record_row_params: 必須フィールドがあるときパラメータを返す."""
    data = {
        "course_cd": "05",
        "track_cd": "22",
        "distance": 2000,
        "record_category": "1",
        "record_time": "1123",
        "set_race_id": "202401010101",
        "set_date": "2024-01-01",
    }
    result = _course_record_row_params(data, 0)
    assert result is not None
    assert result["course_cd_0"] == "05"
    assert result["record_category_0"] == "1"
    assert result["record_time_sec_0"] == 60 + 12 + 0.3


def test_course_record_row_params_missing_field() -> None:
    """_course_record_row_params: 必須が欠けていると None."""
    assert _course_record_row_params({"course_cd": "05"}, 0) is None
    assert (
        _course_record_row_params(
            {"course_cd": "05", "track_cd": "22", "distance": 2000}, 0
        )
        is None
    )


# --- upsert_course ---


def test_upsert_course_missing_fields() -> None:
    """upsert_course: course_cd / track_cd / distance が無いとき何もしない."""
    engine = MagicMock()
    upsert_course(engine, {})
    engine.begin.assert_not_called()
    upsert_course(engine, {"course_cd": "05"})
    engine.begin.assert_not_called()


def test_upsert_course_invalid_distance() -> None:
    """upsert_course: distance が数値変換できないとき何もしない."""
    engine = MagicMock()
    upsert_course(
        engine,
        {"course_cd": "05", "track_cd": "22", "distance": "invalid"},
    )
    engine.begin.assert_not_called()


def test_upsert_course_success() -> None:
    """upsert_course: 正常時は engine.begin で INSERT を実行する."""
    engine = MagicMock()
    conn = MagicMock()
    ctx = MagicMock()
    ctx.__enter__.return_value = conn
    ctx.__exit__.return_value = None
    engine.begin.return_value = ctx

    upsert_course(
        engine,
        {
            "course_cd": "05",
            "track_cd": "22",
            "distance": 2000,
            "modification_date": "2025-01-01",
            "course_description": "中山芝2000",
        },
    )
    engine.begin.assert_called_once()
    conn.execute.assert_called_once()


# --- upsert_courses_batch ---


def test_upsert_courses_batch_empty() -> None:
    """upsert_courses_batch: 空リストは何もしない."""
    conn = MagicMock()
    upsert_courses_batch(conn, [])
    conn.execute.assert_not_called()


def test_upsert_courses_batch_all_invalid_rows() -> None:
    """upsert_courses_batch: 全行が _course_row_params で None のとき何もしない."""
    conn = MagicMock()
    upsert_courses_batch(
        conn,
        [
            {"course_cd": "05"},
            {"track_cd": "22"},
        ],
    )
    conn.execute.assert_not_called()


def test_upsert_courses_batch_success() -> None:
    """upsert_courses_batch: 有効な行があるとき conn.execute が呼ばれる."""
    conn = MagicMock()
    rows = [
        {"course_cd": "05", "track_cd": "22", "distance": 2000},
        {"course_cd": "06", "track_cd": "22", "distance": 1600},
    ]
    upsert_courses_batch(conn, rows)
    conn.execute.assert_called_once()


# --- upsert_course_records_batch ---


def test_upsert_course_records_batch_empty() -> None:
    """upsert_course_records_batch: 空リストは何もしない."""
    conn = MagicMock()
    upsert_course_records_batch(conn, [])
    conn.execute.assert_not_called()


def test_upsert_course_records_batch_success() -> None:
    """upsert_course_records_batch: 有効な行があるとき conn.execute が呼ばれる."""
    conn = MagicMock()
    rows = [
        {
            "course_cd": "05",
            "track_cd": "22",
            "distance": 2000,
            "record_category": "1",
            "record_time": "1123",
        },
    ]
    upsert_course_records_batch(conn, rows)
    conn.execute.assert_called_once()
