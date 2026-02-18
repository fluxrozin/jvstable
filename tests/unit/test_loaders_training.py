"""loaders/training.py のユニットテスト.

_prepare_row, _dedupe_rows_by_key, ensure_stub_horses_for_training_batch,
upsert_training_records_batch をテストする。
"""

from __future__ import annotations

from datetime import datetime
from unittest.mock import MagicMock

from jvstable.loaders.training import (
    _dedupe_rows_by_key,
    _prepare_row,
    ensure_stub_horses_for_training_batch,
    upsert_training_records_batch,
)


# =============================================================================
# _prepare_row
# =============================================================================
class TestPrepareRow:
    def test_missing_horse_cd(self) -> None:
        data = {"training_date": "2025-06-15", "course_type": "HC"}
        assert _prepare_row(data) is None

    def test_missing_training_date(self) -> None:
        data = {"horse_cd": "H001", "course_type": "HC"}
        assert _prepare_row(data) is None

    def test_missing_course_type(self) -> None:
        data = {"horse_cd": "H001", "training_date": "2025-06-15"}
        assert _prepare_row(data) is None

    def test_valid_minimal(self) -> None:
        data = {
            "horse_cd": "H001",
            "training_date": "2025-06-15",
            "course_type": "HC",
        }
        result = _prepare_row(data)
        assert result is not None
        assert result["horse_cd"] == "H001"
        assert result["training_date"] == "2025-06-15"
        assert result["course_type"] == "HC"
        assert result["training_timestamp"] is None
        assert result["lap_times"] is None

    def test_with_lap_times(self) -> None:
        data = {
            "horse_cd": "H001",
            "training_date": "2025-06-15",
            "course_type": "HC",
            "lap_times": [12.5, 13.0, 12.8],
        }
        result = _prepare_row(data)
        assert result is not None
        assert result["lap_times"] == [12.5, 13.0, 12.8]

    def test_with_training_time(self) -> None:
        data = {
            "horse_cd": "H001",
            "training_date": "2025-06-15",
            "training_time": "0630",
            "course_type": "HC",
        }
        result = _prepare_row(data)
        assert result is not None
        assert result["training_timestamp"] == datetime(2025, 6, 15, 6, 30, 0)

    def test_with_invalid_training_time(self) -> None:
        data = {
            "horse_cd": "H001",
            "training_date": "2025-06-15",
            "training_time": "2560",
            "course_type": "HC",
        }
        result = _prepare_row(data)
        assert result is not None
        assert result["training_timestamp"] is None

    def test_with_short_training_time(self) -> None:
        data = {
            "horse_cd": "H001",
            "training_date": "2025-06-15",
            "training_time": "06",
            "course_type": "HC",
        }
        result = _prepare_row(data)
        assert result is not None
        assert result["training_timestamp"] is None


# =============================================================================
# _dedupe_rows_by_key
# =============================================================================
class TestDedupeRowsByKey:
    def test_empty(self) -> None:
        assert _dedupe_rows_by_key([], ["a", "b"]) == []

    def test_no_duplicates(self) -> None:
        rows = [
            {"a": 1, "b": 2, "val": "x"},
            {"a": 1, "b": 3, "val": "y"},
        ]
        result = _dedupe_rows_by_key(rows, ["a", "b"])
        assert len(result) == 2

    def test_duplicate_last_wins(self) -> None:
        rows = [
            {"a": 1, "b": 2, "val": "old"},
            {"a": 1, "b": 2, "val": "new"},
        ]
        result = _dedupe_rows_by_key(rows, ["a", "b"])
        assert len(result) == 1
        assert result[0]["val"] == "new"


# =============================================================================
# ensure_stub_horses_for_training_batch
# =============================================================================
class TestEnsureStubHorsesForTrainingBatch:
    def test_empty(self) -> None:
        conn = MagicMock()
        ensure_stub_horses_for_training_batch(conn, [])
        conn.execute.assert_not_called()

    def test_all_empty(self) -> None:
        """空文字のみのリストは全てフィルタされ、execute は呼ばれない."""
        conn = MagicMock()
        ensure_stub_horses_for_training_batch(conn, ["", ""])
        conn.execute.assert_not_called()

    def test_all_existing(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [("H001",), ("H002",)]
        ensure_stub_horses_for_training_batch(conn, ["H001", "H002"])
        assert conn.execute.call_count == 1

    def test_missing_horse(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [("H001",)]
        ensure_stub_horses_for_training_batch(conn, ["H001", "H002"])
        assert conn.execute.call_count == 2

    def test_dedup(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = []
        ensure_stub_horses_for_training_batch(conn, ["H001", "H001", "H001"])
        assert conn.execute.call_count == 2


# =============================================================================
# upsert_training_records_batch
# =============================================================================
class TestUpsertTrainingRecordsBatch:
    def test_empty(self) -> None:
        conn = MagicMock()
        upsert_training_records_batch(conn, [])
        conn.execute.assert_not_called()

    def test_missing_required(self) -> None:
        """必須フィールド不足 → 全スキップ."""
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = []
        rows = [{"horse_cd": "H001"}]
        upsert_training_records_batch(conn, rows)

    def test_single_valid(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [("H001",)]
        rows = [
            {
                "horse_cd": "H001",
                "training_date": "2025-06-15",
                "training_time": "0630",
                "course_type": "HC",
                "training_course_cd": "01",
            }
        ]
        upsert_training_records_batch(conn, rows)
        assert conn.execute.call_count >= 2

    def test_dedup_within_batch(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [("H001",)]
        rows = [
            {
                "horse_cd": "H001",
                "training_date": "2025-06-15",
                "training_time": "0630",
                "course_type": "HC",
                "training_course_cd": "01",
                "furlong_4_time": "50.0",
            },
            {
                "horse_cd": "H001",
                "training_date": "2025-06-15",
                "training_time": "0630",
                "course_type": "HC",
                "training_course_cd": "01",
                "furlong_4_time": "51.0",
            },
        ]
        upsert_training_records_batch(conn, rows)
        assert conn.execute.call_count >= 2
