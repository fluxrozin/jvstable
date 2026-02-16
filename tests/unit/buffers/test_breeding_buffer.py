"""BreedingBuffer の単体テスト."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from pytest_mock import MockerFixture

from jvstable.exceptions import DatabaseConnectionError
from jvstable.orchestration.buffers import BreedingBuffer
from tests.unit.buffers.conftest import _make_failing_engine, _make_working_engine


class TestBreedingBuffer:
    """BreedingBuffer のテスト."""

    def test_init(self) -> None:
        """初期化時はバッファが空."""
        engine = MagicMock()
        buf = BreedingBuffer(engine)
        assert buf.total_count == 0

    def test_add_triggers_flush_at_threshold(self, mocker: MockerFixture) -> None:
        """閾値に達すると flush される."""
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.breeding.upsert_breeding_horses_batch"
        )
        engine, _, _ = _make_working_engine()
        buf = BreedingBuffer(engine, batch_upsert_size=2)
        buf.add({"horse_cd": "1"})
        assert mock_upsert.call_count == 0
        buf.add({"horse_cd": "2"})
        assert mock_upsert.call_count == 1
        assert buf.total_count == 2

    def test_close_flushes_remaining(self, mocker: MockerFixture) -> None:
        """close が残りバッファをフラッシュする."""
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.breeding.upsert_breeding_horses_batch"
        )
        engine, mock_conn, mock_trans = _make_working_engine()
        buf = BreedingBuffer(engine, batch_upsert_size=10)
        buf.add({"horse_cd": "1"})
        assert mock_upsert.call_count == 0
        buf.close()
        assert mock_upsert.call_count == 1
        mock_trans.commit.assert_called()
        mock_conn.close.assert_called()

    def test_commit_cycle(self, mocker: MockerFixture) -> None:
        """コミットサイクルが正しく動作する."""
        mocker.patch(
            "jvstable.orchestration.buffers.breeding.upsert_breeding_horses_batch"
        )
        engine, _, mock_trans = _make_working_engine()
        buf = BreedingBuffer(engine, batch_upsert_size=2, batch_commit_size=4)
        for i in range(4):
            buf.add({"horse_cd": str(i)})
        assert mock_trans.commit.call_count == 1


class TestBreedingBufferConnFailure:
    """BreedingBuffer の接続失敗テスト."""

    def test_ensure_conn_raises_on_connect_failure(self) -> None:
        """接続失敗時に DatabaseConnectionError を送出する."""
        engine = _make_failing_engine()
        buf = BreedingBuffer(engine, batch_upsert_size=1)
        with pytest.raises(DatabaseConnectionError):
            buf.add({"horse_cd": "1"})
        assert buf._conn_failed is True

    def test_ensure_conn_raises_on_repeated_call_after_failure(self) -> None:
        """接続失敗後の再試行で即座に DatabaseConnectionError を送出する."""
        engine = _make_failing_engine()
        buf = BreedingBuffer(engine, batch_upsert_size=1)
        with pytest.raises(DatabaseConnectionError):
            buf.add({"horse_cd": "1"})
        engine.connect.reset_mock()
        with pytest.raises(DatabaseConnectionError, match="再試行しない"):
            buf.add({"horse_cd": "2"})
        engine.connect.assert_not_called()

    def test_close_when_conn_failed_logs_and_cleans_up(
        self, mocker: MockerFixture
    ) -> None:
        """接続失敗済みで close すると警告ログを出してクリーンアップする."""
        mock_log_etl = mocker.patch(
            "jvstable.orchestration.buffers.breeding.log_etl_error"
        )
        engine = MagicMock()
        buf = BreedingBuffer(engine)
        buf._conn_failed = True
        buf._buffer = [{"horse_cd": "1"}]
        buf.close()
        mock_log_etl.assert_called_once()
        assert buf._conn is None
        assert buf._trans is None

    def test_close_rollback_on_commit_failure(self) -> None:
        """close 時のコミット失敗でロールバックと例外再送出を行う."""
        engine, _, mock_trans = _make_working_engine()
        mock_trans.commit.side_effect = RuntimeError("commit failed")
        buf = BreedingBuffer(engine)
        buf._conn = engine.connect()
        buf._trans = mock_trans
        buf._buffer = []
        with pytest.raises(RuntimeError, match="commit failed"):
            buf.close()
        mock_trans.rollback.assert_called_once()

    def test_close_without_connection(self) -> None:
        """接続を作成していない状態で close しても安全."""
        engine = MagicMock()
        buf = BreedingBuffer(engine)
        buf.close()
