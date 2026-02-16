"""TrainingBuffer の単体テスト."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from pytest_mock import MockerFixture

from jvstable.exceptions import DatabaseConnectionError
from jvstable.orchestration.buffers import TrainingBuffer
from tests.unit.buffers.conftest import _make_failing_engine, _make_working_engine


class TestTrainingBuffer:
    """TrainingBuffer のテスト."""

    def test_init(self) -> None:
        """初期化時はバッファが空."""
        engine = MagicMock()
        buf = TrainingBuffer(engine)
        assert buf.total_count == 0

    def test_add_triggers_flush_at_threshold(self, mocker: MockerFixture) -> None:
        """閾値に達すると flush される."""
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.training.loaders_training.upsert_training_records_batch"
        )
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn

        buf = TrainingBuffer(engine, batch_upsert_size=2)
        buf.add({"training_date": "2024-01-01"})
        assert mock_upsert.call_count == 0
        buf.add({"training_date": "2024-01-02"})
        assert mock_upsert.call_count == 1


class TestTrainingBufferExtended:
    """TrainingBuffer の拡張テスト."""

    def test_close_flushes_remaining(self, mocker: MockerFixture) -> None:
        """close が残りバッファをフラッシュする."""
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.training.loaders_training.upsert_training_records_batch"
        )
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn
        buf = TrainingBuffer(engine, batch_upsert_size=10)
        buf.add({"training_date": "2024-01-01"})
        assert mock_upsert.call_count == 0
        buf.close()
        assert mock_upsert.call_count == 1

    def test_commit_cycle(self, mocker: MockerFixture) -> None:
        """コミットサイクルが正しく動作する."""
        mocker.patch(
            "jvstable.orchestration.buffers.training.loaders_training.upsert_training_records_batch"
        )
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn

        buf = TrainingBuffer(engine, batch_upsert_size=2, batch_commit_size=4)

        for i in range(4):
            buf.add({"training_date": f"2024-01-0{i + 1}"})

        assert mock_trans.commit.call_count == 1


class TestTrainingBufferConnFailure:
    """TrainingBuffer の接続失敗テスト."""

    def test_ensure_conn_raises_on_connect_failure(self) -> None:
        """接続失敗時に DatabaseConnectionError を送出する."""
        engine = _make_failing_engine()
        buf = TrainingBuffer(engine, batch_upsert_size=1)
        with pytest.raises(DatabaseConnectionError):
            buf.add({"training_date": "2024-01-01"})

    def test_ensure_conn_raises_on_repeated_call(self) -> None:
        """接続失敗後の再試行で即座にエラー."""
        engine = _make_failing_engine()
        buf = TrainingBuffer(engine, batch_upsert_size=1)
        with pytest.raises(DatabaseConnectionError):
            buf.add({"training_date": "2024-01-01"})
        engine.connect.reset_mock()
        with pytest.raises(DatabaseConnectionError, match="再試行しない"):
            buf.add({"training_date": "2024-01-02"})

    def test_close_when_conn_failed(self, mocker: MockerFixture) -> None:
        """接続失敗済みで close するとクリーンアップする."""
        mock_log_etl = mocker.patch(
            "jvstable.orchestration.buffers.training.log_etl_error"
        )
        engine = MagicMock()
        buf = TrainingBuffer(engine)
        buf._conn_failed = True
        buf.close()
        mock_log_etl.assert_called_once()
        assert buf._conn is None

    def test_close_rollback_on_commit_failure(self) -> None:
        """close 時のコミット失敗でロールバックする."""
        engine, _, mock_trans = _make_working_engine()
        mock_trans.commit.side_effect = RuntimeError("commit failed")
        buf = TrainingBuffer(engine)
        buf._conn = engine.connect()
        buf._trans = mock_trans
        buf._buffer = []
        with pytest.raises(RuntimeError, match="commit failed"):
            buf.close()
        mock_trans.rollback.assert_called_once()
