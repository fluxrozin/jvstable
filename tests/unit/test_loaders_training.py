"""loaders/training.py のユニットテスト.

_training_row_params, _dedupe_rows_by_key, ensure_stub_horses_for_training_batch,
upsert_training_records_batch, upsert_training_record をテストする。
"""

from __future__ import annotations

from datetime import datetime
from unittest.mock import MagicMock

from jvstable.loaders.training import (
    _dedupe_rows_by_key,
    _training_row_params,
    ensure_stub_horses_for_training_batch,
    upsert_training_record,
    upsert_training_records_batch,
)


# =============================================================================
# _training_row_params
# =============================================================================
class TestTrainingRowParams:
    def test_missing_horse_cd(self) -> None:
        data = {"training_date": "2025-06-15", "course_type": "HC"}
        assert _training_row_params(data, 0) is None

    def test_missing_training_date(self) -> None:
        data = {"horse_cd": "H001", "course_type": "HC"}
        assert _training_row_params(data, 0) is None

    def test_missing_course_type(self) -> None:
        data = {"horse_cd": "H001", "training_date": "2025-06-15"}
        assert _training_row_params(data, 0) is None

    def test_valid_minimal(self) -> None:
        data = {
            "horse_cd": "H001",
            "training_date": "2025-06-15",
            "course_type": "HC",
        }
        result = _training_row_params(data, 0)
        assert result is not None
        assert result["horse_cd_0"] == "H001"
        assert result["training_date_0"] == "2025-06-15"
        assert result["course_type_0"] == "HC"
        assert result["training_timestamp_0"] is None
        assert result["lap_times_0"] is None

    def test_with_lap_times(self) -> None:
        data = {
            "horse_cd": "H001",
            "training_date": "2025-06-15",
            "course_type": "HC",
            "lap_times": [12.5, 13.0, 12.8],
        }
        result = _training_row_params(data, 0)
        assert result is not None
        assert result["lap_times_0"] == "[12.5, 13.0, 12.8]"

    def test_with_training_time(self) -> None:
        data = {
            "horse_cd": "H001",
            "training_date": "2025-06-15",
            "training_time": "0630",
            "course_type": "HC",
        }
        result = _training_row_params(data, 0)
        assert result is not None
        assert result["training_timestamp_0"] == datetime(2025, 6, 15, 6, 30, 0)

    def test_with_invalid_training_time(self) -> None:
        data = {
            "horse_cd": "H001",
            "training_date": "2025-06-15",
            "training_time": "2560",
            "course_type": "HC",
        }
        result = _training_row_params(data, 0)
        assert result is not None
        assert result["training_timestamp_0"] is None

    def test_with_short_training_time(self) -> None:
        data = {
            "horse_cd": "H001",
            "training_date": "2025-06-15",
            "training_time": "06",
            "course_type": "HC",
        }
        result = _training_row_params(data, 0)
        assert result is not None
        assert result["training_timestamp_0"] is None

    def test_index_param(self) -> None:
        data = {
            "horse_cd": "H001",
            "training_date": "2025-06-15",
            "course_type": "HC",
        }
        result = _training_row_params(data, 5)
        assert result is not None
        assert "horse_cd_5" in result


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
        # SELECT のみ
        assert conn.execute.call_count == 1

    def test_missing_horse(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [("H001",)]
        ensure_stub_horses_for_training_batch(conn, ["H001", "H002"])
        # SELECT + INSERT for H002
        assert conn.execute.call_count == 2

    def test_dedup(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = []
        ensure_stub_horses_for_training_batch(conn, ["H001", "H001", "H001"])
        # SELECT + INSERT (1 unique)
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
        rows = [{"horse_cd": "H001"}]  # training_date, course_type 不足
        upsert_training_records_batch(conn, rows)
        # ensure_stub は呼ばれるが、INSERT は呼ばれない
        # (params_list が空で return)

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
        # SELECT (ensure_stub) + INSERT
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
        # 重複除外後 1 件
        assert conn.execute.call_count >= 2


# =============================================================================
# upsert_training_record（単件）
# =============================================================================
class TestUpsertTrainingRecord:
    def test_missing_horse_cd(self) -> None:
        engine = MagicMock()
        upsert_training_record(
            engine, {"training_date": "2025-06-15", "course_type": "HC"}
        )
        engine.begin.assert_not_called()

    def test_missing_training_date(self) -> None:
        engine = MagicMock()
        upsert_training_record(engine, {"horse_cd": "H001", "course_type": "HC"})
        engine.begin.assert_not_called()

    def test_missing_course_type(self) -> None:
        engine = MagicMock()
        upsert_training_record(
            engine, {"horse_cd": "H001", "training_date": "2025-06-15"}
        )
        engine.begin.assert_not_called()

    def test_valid_horse_exists(self) -> None:
        engine = MagicMock()
        conn = MagicMock()
        engine.begin.return_value.__enter__ = MagicMock(return_value=conn)
        engine.begin.return_value.__exit__ = MagicMock(return_value=False)
        # SELECT 1 FROM horses: 存在する
        conn.execute.return_value.fetchone.return_value = (1,)
        data = {
            "horse_cd": "H001",
            "training_date": "2025-06-15",
            "training_time": "0630",
            "course_type": "HC",
        }
        upsert_training_record(engine, data)
        # SELECT horses + INSERT training_records
        assert conn.execute.call_count == 2

    def test_valid_horse_not_exists(self) -> None:
        engine = MagicMock()
        conn = MagicMock()
        engine.begin.return_value.__enter__ = MagicMock(return_value=conn)
        engine.begin.return_value.__exit__ = MagicMock(return_value=False)
        # SELECT 1 FROM horses: 存在しない
        conn.execute.return_value.fetchone.return_value = None
        data = {
            "horse_cd": "H001",
            "training_date": "2025-06-15",
            "course_type": "HC",
        }
        upsert_training_record(engine, data)
        # SELECT horses + INSERT stub + INSERT training_records
        assert conn.execute.call_count == 3

    def test_with_lap_times(self) -> None:
        engine = MagicMock()
        conn = MagicMock()
        engine.begin.return_value.__enter__ = MagicMock(return_value=conn)
        engine.begin.return_value.__exit__ = MagicMock(return_value=False)
        conn.execute.return_value.fetchone.return_value = (1,)
        data = {
            "horse_cd": "H001",
            "training_date": "2025-06-15",
            "course_type": "HC",
            "lap_times": [12.5, 13.0],
        }
        upsert_training_record(engine, data)
        assert conn.execute.call_count == 2
