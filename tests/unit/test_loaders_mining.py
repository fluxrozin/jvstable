"""loaders/mining.py のユニットテスト.

_prepare_dm_row, _prepare_tm_row, _dedupe_mining_rows,
_track_missing_race_ids, flush_missing_race_id_summary,
upsert_dm_mining_predictions_batch, upsert_tm_mining_predictions_batch をテストする。
"""

from __future__ import annotations

from unittest.mock import MagicMock

from jvstable.loaders.mining import (
    _dedupe_mining_rows,
    _missing_counts,
    _missing_samples,
    _prepare_dm_row,
    _prepare_tm_row,
    _track_missing_race_ids,
    flush_missing_race_id_summary,
    upsert_dm_mining_predictions_batch,
    upsert_tm_mining_predictions_batch,
)


# =============================================================================
# _prepare_dm_row
# =============================================================================
class TestPrepareDmRow:
    def test_missing_race_id(self) -> None:
        assert _prepare_dm_row({"horse_number": 1, "prediction_phase": "A"}) is None

    def test_missing_horse_number(self) -> None:
        assert _prepare_dm_row({"race_id": "R1", "prediction_phase": "A"}) is None

    def test_missing_prediction_phase(self) -> None:
        assert _prepare_dm_row({"race_id": "R1", "horse_number": 1}) is None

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
        result = _prepare_dm_row(data)
        assert result is not None
        assert result["race_id"] == "R1"
        assert result["horse_number"] == 5
        assert result["prediction_phase"] == "3"
        assert result["dm_time"] == "1234"


# =============================================================================
# _prepare_tm_row
# =============================================================================
class TestPrepareTmRow:
    def test_missing_race_id(self) -> None:
        assert _prepare_tm_row({"horse_number": 1, "prediction_phase": "A"}) is None

    def test_missing_horse_number(self) -> None:
        assert _prepare_tm_row({"race_id": "R1", "prediction_phase": "A"}) is None

    def test_missing_prediction_phase(self) -> None:
        assert _prepare_tm_row({"race_id": "R1", "horse_number": 1}) is None

    def test_valid(self) -> None:
        data = {
            "race_id": "R1",
            "horse_number": 3,
            "prediction_phase": "2",
            "tm_score": "85",
            "made_date": "2025-06-15",
            "made_hm": "1430",
        }
        result = _prepare_tm_row(data)
        assert result is not None
        assert result["race_id"] == "R1"
        assert result["tm_score"] == "85"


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
        conn.execute.return_value.fetchall.return_value = []
        rows = [{"race_id": "R1", "horse_number": 1, "prediction_phase": "A"}]
        upsert_dm_mining_predictions_batch(conn, rows)
        _missing_counts.clear()
        _missing_samples.clear()

    def test_valid_rows(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [("R1",)]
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
        assert conn.execute.call_count >= 2

    def test_with_race_exists_fn(self) -> None:
        """race_exists_fn を渡すとキャッシュ経由で存在チェックする."""
        conn = MagicMock()
        race_exists_fn = MagicMock(return_value=True)
        rows = [
            {
                "race_id": "R1",
                "horse_number": 1,
                "prediction_phase": "3",
                "dm_time": "1230",
            },
        ]
        upsert_dm_mining_predictions_batch(conn, rows, race_exists_fn=race_exists_fn)
        race_exists_fn.assert_called_once_with(conn, "R1")
        assert conn.execute.call_count >= 1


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
        conn.execute.return_value.fetchall.return_value = []
        rows = [{"race_id": "R1", "horse_number": 1, "prediction_phase": "A"}]
        upsert_tm_mining_predictions_batch(conn, rows)
        _missing_counts.clear()
        _missing_samples.clear()

    def test_valid_rows(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [("R1",)]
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
        conn.execute.return_value.fetchall.return_value = [("R1",)]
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
        assert conn.execute.call_count >= 2

    def test_missing_required_fields_filtered(self) -> None:
        """必須フィールド欠損の行はスキップ."""
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [("R1",)]
        rows = [
            {
                "race_id": "R1",
                "horse_number": None,
                "prediction_phase": "2",
            },
            {
                "race_id": "R1",
                "horse_number": 1,
                "prediction_phase": "2",
                "tm_score": "85",
            },
        ]
        upsert_tm_mining_predictions_batch(conn, rows)
        assert conn.execute.call_count >= 2
