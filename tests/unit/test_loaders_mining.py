"""loaders.mining の単体テスト."""

from __future__ import annotations

from jvstable.loaders.mining import (
    _dedupe_mining_rows,
    _dm_row_params,
    _tm_row_params,
)

# --- _dm_row_params ---


def test_dm_row_params_valid() -> None:
    """_dm_row_params: 必須フィールドがあるときパラメータ辞書を返す."""
    data = {
        "race_id": "202505010101",
        "horse_number": 1,
        "prediction_phase": "1",
        "dm_time": "1085",
        "dm_error_plus": "05",
        "dm_error_minus": "03",
        "made_date": "2025-01-01",
        "made_hm": "0930",
    }
    result = _dm_row_params(data, 0)
    assert result is not None
    assert result["race_id_0"] == "202505010101"
    assert result["horse_number_0"] == 1
    assert result["prediction_phase_0"] == "1"
    assert result["dm_time_0"] == "1085"


def test_dm_row_params_missing_race_id() -> None:
    """_dm_row_params: race_id がないと None を返す."""
    data = {"horse_number": 1, "prediction_phase": "1"}
    assert _dm_row_params(data, 0) is None


def test_dm_row_params_missing_horse_number() -> None:
    """_dm_row_params: horse_number がないと None を返す."""
    data = {"race_id": "202505010101", "prediction_phase": "1"}
    assert _dm_row_params(data, 0) is None


def test_dm_row_params_missing_prediction_phase() -> None:
    """_dm_row_params: prediction_phase がないと None を返す."""
    data = {"race_id": "202505010101", "horse_number": 1}
    assert _dm_row_params(data, 0) is None


def test_dm_row_params_horse_number_zero() -> None:
    """_dm_row_params: horse_number=0 でも None にならない."""
    data = {"race_id": "202505010101", "horse_number": 0, "prediction_phase": "1"}
    result = _dm_row_params(data, 0)
    # horse_number が 0 の場合は None（if horse_number is None）
    # 実装を確認すると、horse_number が falsy でも None になる可能性
    # 実装: if not race_id or horse_number is None or not prediction_phase:
    # horse_number=0 は None ではないので通るはず
    assert result is not None
    assert result["horse_number_0"] == 0


# --- _tm_row_params ---


def test_tm_row_params_valid() -> None:
    """_tm_row_params: 必須フィールドがあるときパラメータ辞書を返す."""
    data = {
        "race_id": "202505010101",
        "horse_number": 5,
        "prediction_phase": "2",
        "tm_score": 85,
        "made_date": "2025-01-01",
        "made_hm": "0930",
    }
    result = _tm_row_params(data, 0)
    assert result is not None
    assert result["race_id_0"] == "202505010101"
    assert result["horse_number_0"] == 5
    assert result["prediction_phase_0"] == "2"
    assert result["tm_score_0"] == 85


def test_tm_row_params_missing_race_id() -> None:
    """_tm_row_params: race_id がないと None を返す."""
    data = {"horse_number": 1, "prediction_phase": "1"}
    assert _tm_row_params(data, 0) is None


def test_tm_row_params_missing_horse_number() -> None:
    """_tm_row_params: horse_number がないと None を返す."""
    data = {"race_id": "202505010101", "prediction_phase": "1"}
    assert _tm_row_params(data, 0) is None


# --- _dedupe_mining_rows ---


def test_dedupe_mining_rows_unique() -> None:
    """_dedupe_mining_rows: 一意なキーのときはそのまま返す."""
    rows = [
        {"race_id": "202505010101", "horse_number": 1, "prediction_phase": "1"},
        {"race_id": "202505010101", "horse_number": 2, "prediction_phase": "1"},
    ]
    result = _dedupe_mining_rows(rows)
    assert len(result) == 2


def test_dedupe_mining_rows_duplicate() -> None:
    """_dedupe_mining_rows: 重複があるとき最後の行を採用する."""
    rows = [
        {
            "race_id": "202505010101",
            "horse_number": 1,
            "prediction_phase": "1",
            "score": 80,
        },
        {
            "race_id": "202505010101",
            "horse_number": 1,
            "prediction_phase": "1",
            "score": 90,
        },
    ]
    result = _dedupe_mining_rows(rows)
    assert len(result) == 1
    assert result[0]["score"] == 90


def test_dedupe_mining_rows_empty() -> None:
    """_dedupe_mining_rows: 空リストは空リストを返す."""
    assert _dedupe_mining_rows([]) == []


def test_dedupe_mining_rows_none_key() -> None:
    """_dedupe_mining_rows: キーが None の行はスキップする."""
    rows = [
        {"race_id": "202505010101", "horse_number": 1, "prediction_phase": "1"},
        {"race_id": None, "horse_number": 2, "prediction_phase": "1"},  # None
        {
            "race_id": "202505010101",
            "horse_number": None,
            "prediction_phase": "1",
        },  # None
    ]
    result = _dedupe_mining_rows(rows)
    assert len(result) == 1
    assert result[0]["horse_number"] == 1
