"""loaders.training の単体テスト."""

from __future__ import annotations

from datetime import datetime

from jvstable.loaders.training import _dedupe_rows_by_key, _training_row_params

# --- _training_row_params ---


def test_training_row_params_valid() -> None:
    """_training_row_params: 必須フィールドがあるときパラメータ辞書を返す."""
    data = {
        "horse_cd": "1234567890",
        "training_date": "2025-01-15",
        "training_time": "0630",
        "course_type": "W",
        "training_course_cd": "01",
        "lap_times": [12.5, 13.0, 12.8],
        "furlong_4_time": 52.3,
    }
    result = _training_row_params(data, 0)
    assert result is not None
    assert result["horse_cd_0"] == "1234567890"
    assert result["training_date_0"] == "2025-01-15"
    assert result["training_time_0"] == "0630"
    assert result["course_type_0"] == "W"
    # training_timestamp が組み立てられていること
    assert result["training_timestamp_0"] is not None
    assert isinstance(result["training_timestamp_0"], datetime)


def test_training_row_params_missing_horse_cd() -> None:
    """_training_row_params: horse_cd がないと None を返す."""
    data = {
        "training_date": "2025-01-15",
        "course_type": "W",
    }
    assert _training_row_params(data, 0) is None


def test_training_row_params_missing_training_date() -> None:
    """_training_row_params: training_date がないと None を返す."""
    data = {
        "horse_cd": "1234567890",
        "course_type": "W",
    }
    assert _training_row_params(data, 0) is None


def test_training_row_params_missing_course_type() -> None:
    """_training_row_params: course_type がないと None を返す."""
    data = {
        "horse_cd": "1234567890",
        "training_date": "2025-01-15",
    }
    assert _training_row_params(data, 0) is None


def test_training_row_params_invalid_time() -> None:
    """_training_row_params: training_time が不正でも None にならない（timestamp は None）."""
    data = {
        "horse_cd": "1234567890",
        "training_date": "2025-01-15",
        "training_time": "invalid",
        "course_type": "W",
    }
    result = _training_row_params(data, 0)
    assert result is not None
    assert result["training_timestamp_0"] is None


def test_training_row_params_lap_times_json() -> None:
    """_training_row_params: lap_times が JSON 文字列に変換される."""
    data = {
        "horse_cd": "1234567890",
        "training_date": "2025-01-15",
        "training_time": "0630",
        "course_type": "W",
        "lap_times": [12.5, 13.0],
    }
    result = _training_row_params(data, 0)
    assert result is not None
    assert result["lap_times_0"] == "[12.5, 13.0]"


def test_training_row_params_no_lap_times() -> None:
    """_training_row_params: lap_times がないときは None."""
    data = {
        "horse_cd": "1234567890",
        "training_date": "2025-01-15",
        "course_type": "W",
    }
    result = _training_row_params(data, 0)
    assert result is not None
    assert result["lap_times_0"] is None


# --- _dedupe_rows_by_key ---


def test_dedupe_rows_by_key_unique() -> None:
    """_dedupe_rows_by_key: 一意なキーのときはそのまま返す."""
    rows = [
        {"horse_cd": "AAA", "training_date": "2025-01-01", "course_type": "W"},
        {"horse_cd": "BBB", "training_date": "2025-01-01", "course_type": "W"},
    ]
    result = _dedupe_rows_by_key(rows, ["horse_cd", "training_date", "course_type"])
    assert len(result) == 2


def test_dedupe_rows_by_key_duplicate() -> None:
    """_dedupe_rows_by_key: 重複があるとき最後の行を採用する."""
    rows = [
        {
            "horse_cd": "AAA",
            "training_date": "2025-01-01",
            "course_type": "W",
            "note": "first",
        },
        {
            "horse_cd": "AAA",
            "training_date": "2025-01-01",
            "course_type": "W",
            "note": "second",
        },
    ]
    result = _dedupe_rows_by_key(rows, ["horse_cd", "training_date", "course_type"])
    assert len(result) == 1
    assert result[0]["note"] == "second"


def test_dedupe_rows_by_key_empty() -> None:
    """_dedupe_rows_by_key: 空リストは空リストを返す."""
    assert _dedupe_rows_by_key([], ["horse_cd"]) == []
