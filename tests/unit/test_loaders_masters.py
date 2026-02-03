"""loaders.masters の単体テスト."""

from __future__ import annotations

from jvstable.loaders.masters import (
    _dedupe_rows_by_key,
    _record_time_to_seconds,
)

# --- _record_time_to_seconds ---


def test_record_time_to_seconds_valid() -> None:
    """_record_time_to_seconds: JV-Data の 4 桁レコードタイムを秒数に変換する."""
    # 1:08.5 → 68.5秒
    assert _record_time_to_seconds("1085") == 68.5
    # 0:59.0 → 59.0秒
    assert _record_time_to_seconds("0590") == 59.0
    # 2:00.0 → 120.0秒
    assert _record_time_to_seconds("2000") == 120.0
    # 1:35.7 → 95.7秒
    assert _record_time_to_seconds("1357") == 95.7
    # 9:59.9 → 599.9秒
    assert _record_time_to_seconds("9599") == 599.9


def test_record_time_to_seconds_invalid() -> None:
    """_record_time_to_seconds: 不正な値は None を返す."""
    assert _record_time_to_seconds(None) is None
    assert _record_time_to_seconds("") is None
    assert _record_time_to_seconds("108") is None  # 3桁
    assert _record_time_to_seconds("10850") is None  # 5桁
    assert _record_time_to_seconds("abcd") is None


# --- _dedupe_rows_by_key ---


def test_dedupe_rows_by_key_unique() -> None:
    """_dedupe_rows_by_key: 一意なキーのときはそのまま返す."""
    rows = [
        {"horse_cd": "AAA", "name": "Horse A"},
        {"horse_cd": "BBB", "name": "Horse B"},
        {"horse_cd": "CCC", "name": "Horse C"},
    ]
    result = _dedupe_rows_by_key(rows, "horse_cd")
    assert len(result) == 3
    assert {r["horse_cd"] for r in result} == {"AAA", "BBB", "CCC"}


def test_dedupe_rows_by_key_duplicate() -> None:
    """_dedupe_rows_by_key: 重複があるとき最後の行を採用する."""
    rows = [
        {"horse_cd": "AAA", "name": "First A"},
        {"horse_cd": "BBB", "name": "Horse B"},
        {"horse_cd": "AAA", "name": "Second A"},  # 重複
    ]
    result = _dedupe_rows_by_key(rows, "horse_cd")
    assert len(result) == 2
    # 最後の AAA を採用
    aaa = next(r for r in result if r["horse_cd"] == "AAA")
    assert aaa["name"] == "Second A"


def test_dedupe_rows_by_key_empty() -> None:
    """_dedupe_rows_by_key: 空リストは空リストを返す."""
    assert _dedupe_rows_by_key([], "horse_cd") == []


def test_dedupe_rows_by_key_missing_key() -> None:
    """_dedupe_rows_by_key: キーが無い行は除外される."""
    rows = [
        {"horse_cd": "AAA", "name": "Horse A"},
        {"name": "No CD"},  # horse_cd が無い
        {"horse_cd": "BBB", "name": "Horse B"},
    ]
    result = _dedupe_rows_by_key(rows, "horse_cd")
    assert len(result) == 2
    assert {r["horse_cd"] for r in result} == {"AAA", "BBB"}


def test_dedupe_rows_by_key_none_key() -> None:
    """_dedupe_rows_by_key: キーが None の行は除外される."""
    rows = [
        {"horse_cd": "AAA", "name": "Horse A"},
        {"horse_cd": None, "name": "None CD"},
        {"horse_cd": "BBB", "name": "Horse B"},
    ]
    result = _dedupe_rows_by_key(rows, "horse_cd")
    assert len(result) == 2
    assert {r["horse_cd"] for r in result} == {"AAA", "BBB"}
