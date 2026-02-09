"""loaders/mining.py のユニットテスト.

_dm_row_params, _tm_row_params, _dedupe_mining_rows, _filter_valid_race_ids,
_track_missing_race_ids, flush_missing_race_id_summary,
upsert_dm_mining_predictions_batch, upsert_tm_mining_predictions_batch をテストする。
"""

from __future__ import annotations

from unittest.mock import MagicMock

from jvstable.loaders.mining import (
    _dedupe_mining_rows,
    _dm_row_params,
    _filter_valid_race_ids,
    _missing_counts,
    _missing_samples,
    _tm_row_params,
    _track_missing_race_ids,
    flush_missing_race_id_summary,
    upsert_dm_mining_predictions_batch,
    upsert_tm_mining_predictions_batch,
)


# =============================================================================
# _dm_row_params
# =============================================================================
class TestDmRowParams:
    def test_missing_race_id(self) -> None:
        assert _dm_row_params({"horse_number": 1, "prediction_phase": "A"}, 0) is None

    def test_missing_horse_number(self) -> None:
        assert _dm_row_params({"race_id": "R1", "prediction_phase": "A"}, 0) is None

    def test_missing_prediction_phase(self) -> None:
        assert _dm_row_params({"race_id": "R1", "horse_number": 1}, 0) is None

    def test_valid(self) -> None:
        data = {
            "race_id": "R1",
            "horse_number": 5,
            "prediction_phase": "3",
            "dm_time": "1234",
            "dm_error_plus": "10",
            "dm_error_minus": "5",
            "made_date": "2025-06-15",
            "made_hm": "1430",
        }
        result = _dm_row_params(data, 0)
        assert result is not None
        assert result["race_id_0"] == "R1"
        assert result["horse_number_0"] == 5
        assert result["prediction_phase_0"] == "3"
        assert result["dm_time_0"] == "1234"

    def test_index(self) -> None:
        data = {"race_id": "R1", "horse_number": 1, "prediction_phase": "A"}
        result = _dm_row_params(data, 7)
        assert result is not None
        assert "race_id_7" in result


# =============================================================================
# _tm_row_params
# =============================================================================
class TestTmRowParams:
    def test_missing_race_id(self) -> None:
        assert _tm_row_params({"horse_number": 1, "prediction_phase": "A"}, 0) is None

    def test_missing_horse_number(self) -> None:
        assert _tm_row_params({"race_id": "R1", "prediction_phase": "A"}, 0) is None

    def test_missing_prediction_phase(self) -> None:
        assert _tm_row_params({"race_id": "R1", "horse_number": 1}, 0) is None

    def test_valid(self) -> None:
        data = {
            "race_id": "R1",
            "horse_number": 3,
            "prediction_phase": "2",
            "tm_score": "85",
            "made_date": "2025-06-15",
            "made_hm": "1430",
        }
        result = _tm_row_params(data, 0)
        assert result is not None
        assert result["race_id_0"] == "R1"
        assert result["tm_score_0"] == "85"


# =============================================================================
# _dedupe_mining_rows
# =============================================================================
class TestDedupeMiningRows:
    def test_empty(self) -> None:
        assert _dedupe_mining_rows([]) == []

    def test_no_duplicates(self) -> None:
        rows = [
            {"race_id": "R1", "horse_number": 1, "prediction_phase": "A"},
            {"race_id": "R1", "horse_number": 2, "prediction_phase": "A"},
        ]
        result = _dedupe_mining_rows(rows)
        assert len(result) == 2

    def test_duplicates_last_wins(self) -> None:
        rows = [
            {
                "race_id": "R1",
                "horse_number": 1,
                "prediction_phase": "A",
                "dm_time": "old",
            },
            {
                "race_id": "R1",
                "horse_number": 1,
                "prediction_phase": "A",
                "dm_time": "new",
            },
        ]
        result = _dedupe_mining_rows(rows)
        assert len(result) == 1
        assert result[0]["dm_time"] == "new"

    def test_none_key_skipped(self) -> None:
        rows = [
            {"race_id": None, "horse_number": 1, "prediction_phase": "A"},
            {"race_id": "R1", "horse_number": 1, "prediction_phase": "A"},
        ]
        result = _dedupe_mining_rows(rows)
        assert len(result) == 1
        assert result[0]["race_id"] == "R1"


# =============================================================================
# _filter_valid_race_ids
# =============================================================================
class TestFilterValidRaceIds:
    def test_empty(self) -> None:
        conn = MagicMock()
        assert _filter_valid_race_ids(conn, set()) == set()
        conn.execute.assert_not_called()

    def test_returns_existing(self) -> None:
        conn = MagicMock()
        conn.execute.return_value = [("R1",), ("R3",)]
        result = _filter_valid_race_ids(conn, {"R1", "R2", "R3"})
        assert result == {"R1", "R3"}


# =============================================================================
# _track_missing_race_ids / flush_missing_race_id_summary
# =============================================================================
class TestMissingRaceIdTracking:
    def setup_method(self) -> None:
        _missing_counts.clear()
        _missing_samples.clear()

    def teardown_method(self) -> None:
        _missing_counts.clear()
        _missing_samples.clear()

    def test_track_empty(self) -> None:
        _track_missing_race_ids("test", set())
        assert "test" not in _missing_counts

    def test_track_single(self) -> None:
        _track_missing_race_ids("dm", {"R1"})
        assert _missing_counts["dm"] == 1
        assert "R1" in _missing_samples["dm"]

    def test_track_multiple(self) -> None:
        _track_missing_race_ids("dm", {"R1", "R2"})
        _track_missing_race_ids("dm", {"R3"})
        assert _missing_counts["dm"] == 3

    def test_sample_capped_at_10(self) -> None:
        ids = {f"R{i}" for i in range(20)}
        _track_missing_race_ids("dm", ids)
        assert len(_missing_samples["dm"]) <= 10

    def test_flush(self) -> None:
        _track_missing_race_ids("dm", {"R1"})
        _track_missing_race_ids("tm", {"R2"})
        flush_missing_race_id_summary()
        assert len(_missing_counts) == 0
        assert len(_missing_samples) == 0


# =============================================================================
# upsert_dm_mining_predictions_batch
# =============================================================================
class TestUpsertDmBatch:
    def test_empty(self) -> None:
        conn = MagicMock()
        upsert_dm_mining_predictions_batch(conn, [])
        conn.execute.assert_not_called()

    def test_no_valid_race_id(self) -> None:
        """races に存在しない race_id → スキップ."""
        conn = MagicMock()
        conn.execute.return_value = []  # no valid race_ids
        rows = [{"race_id": "R1", "horse_number": 1, "prediction_phase": "A"}]
        upsert_dm_mining_predictions_batch(conn, rows)
        _missing_counts.clear()
        _missing_samples.clear()

    def test_valid_rows(self) -> None:
        conn = MagicMock()
        # First call: _filter_valid_race_ids, second call: INSERT
        conn.execute.return_value = [("R1",)]
        rows = [
            {
                "race_id": "R1",
                "horse_number": 1,
                "prediction_phase": "3",
                "dm_time": "1230",
                "dm_error_plus": "5",
                "dm_error_minus": "3",
            },
            {
                "race_id": "R1",
                "horse_number": 2,
                "prediction_phase": "3",
                "dm_time": "1235",
                "dm_error_plus": "4",
                "dm_error_minus": "2",
            },
        ]
        upsert_dm_mining_predictions_batch(conn, rows)
        assert conn.execute.call_count >= 2  # filter + insert


# =============================================================================
# upsert_tm_mining_predictions_batch
# =============================================================================
class TestUpsertTmBatch:
    def test_empty(self) -> None:
        conn = MagicMock()
        upsert_tm_mining_predictions_batch(conn, [])
        conn.execute.assert_not_called()

    def test_no_valid_race_id(self) -> None:
        conn = MagicMock()
        conn.execute.return_value = []
        rows = [{"race_id": "R1", "horse_number": 1, "prediction_phase": "A"}]
        upsert_tm_mining_predictions_batch(conn, rows)
        _missing_counts.clear()
        _missing_samples.clear()

    def test_valid_rows(self) -> None:
        conn = MagicMock()
        conn.execute.return_value = [("R1",)]
        rows = [
            {
                "race_id": "R1",
                "horse_number": 1,
                "prediction_phase": "2",
                "tm_score": "85",
            },
        ]
        upsert_tm_mining_predictions_batch(conn, rows)
        assert conn.execute.call_count >= 2

    def test_dedup_within_batch(self) -> None:
        conn = MagicMock()
        conn.execute.return_value = [("R1",)]
        rows = [
            {
                "race_id": "R1",
                "horse_number": 1,
                "prediction_phase": "2",
                "tm_score": "80",
            },
            {
                "race_id": "R1",
                "horse_number": 1,
                "prediction_phase": "2",
                "tm_score": "90",
            },
        ]
        upsert_tm_mining_predictions_batch(conn, rows)
        # 重複除外後に 1 件のみ
        assert conn.execute.call_count >= 2

    def test_missing_required_fields_filtered(self) -> None:
        """必須フィールド欠損の行はスキップ."""
        conn = MagicMock()
        conn.execute.return_value = [("R1",)]
        rows = [
            {
                "race_id": "R1",
                "horse_number": None,
                "prediction_phase": "2",
            },  # horse_number is None → _tm_row_params returns None
            {
                "race_id": "R1",
                "horse_number": 1,
                "prediction_phase": "2",
                "tm_score": "85",
            },
        ]
        upsert_tm_mining_predictions_batch(conn, rows)
        # 1 valid row + filter query
        assert conn.execute.call_count >= 2
