"""loaders.odds の単体テスト."""

from __future__ import annotations

from jvstable.loaders.odds import _collect_race_ids

# --- _collect_race_ids ---


def test_collect_race_ids_valid() -> None:
    """_collect_race_ids: race_id を持つ行から集合を返す."""
    rows = [
        {"race_id": "202505010101", "odds_value": 1.5},
        {"race_id": "202505010102", "odds_value": 2.0},
        {"race_id": "202505010101", "odds_value": 3.0},  # 重複
    ]
    result = _collect_race_ids(rows)
    assert result == {"202505010101", "202505010102"}


def test_collect_race_ids_empty() -> None:
    """_collect_race_ids: 空リストは空集合を返す."""
    assert _collect_race_ids([]) == set()


def test_collect_race_ids_missing_key() -> None:
    """_collect_race_ids: race_id がない行はスキップする."""
    rows = [
        {"odds_value": 1.5},
        {"race_id": "202505010101", "odds_value": 2.0},
        {"race_id": None, "odds_value": 3.0},
    ]
    result = _collect_race_ids(rows)
    assert result == {"202505010101"}


def test_collect_race_ids_non_string() -> None:
    """_collect_race_ids: 文字列以外の race_id はスキップする."""
    rows = [
        {"race_id": 123456789012, "odds_value": 1.5},  # int
        {"race_id": "202505010101", "odds_value": 2.0},  # str
    ]
    result = _collect_race_ids(rows)
    assert result == {"202505010101"}
