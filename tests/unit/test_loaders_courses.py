"""loaders.courses の単体テスト."""

from __future__ import annotations

from jvstable.loaders.courses import _course_row_params, _dedupe_rows_by_key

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
