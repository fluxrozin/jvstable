"""MiningBuffer の単体テスト."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from pytest_mock import MockerFixture

from jvstable.exceptions import DatabaseConnectionError
from jvstable.orchestration.buffers import MiningBuffer
from tests.unit.buffers.conftest import _make_failing_engine, _make_working_engine


class TestMiningBuffer:
    """MiningBuffer のテスト."""

    def test_init(self) -> None:
        """初期化時はバッファが空."""
        engine = MagicMock()
        buf = MiningBuffer(engine)
        assert buf.total_count == 0

    def test_add_dm_triggers_flush(self, mocker: MockerFixture) -> None:
        """DM の閾値に達すると flush される."""
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.mining.loaders_mining.upsert_dm_mining_predictions_batch"
        )
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn

        buf = MiningBuffer(engine, batch_upsert_size=2)
        buf.add_dm({"race_id": "123"})
        assert mock_upsert.call_count == 0
        buf.add_dm({"race_id": "456"})
        assert mock_upsert.call_count == 1

    def test_add_tm_triggers_flush(self, mocker: MockerFixture) -> None:
        """TM の閾値に達すると flush される."""
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.mining.loaders_mining.upsert_tm_mining_predictions_batch"
        )
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn

        buf = MiningBuffer(engine, batch_upsert_size=2)
        buf.add_tm({"race_id": "123"})
        assert mock_upsert.call_count == 0
        buf.add_tm({"race_id": "456"})
        assert mock_upsert.call_count == 1

    def test_extend_dm_triggers_flush(self, mocker: MockerFixture) -> None:
        """extend_dm で閾値に達すると flush される."""
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.mining.loaders_mining.upsert_dm_mining_predictions_batch"
        )
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn

        buf = MiningBuffer(engine, batch_upsert_size=3)
        buf.extend_dm([{"race_id": "1"}, {"race_id": "2"}])
        assert mock_upsert.call_count == 0
        buf.extend_dm([{"race_id": "3"}])
        assert mock_upsert.call_count == 1

    def test_extend_tm_triggers_flush(self, mocker: MockerFixture) -> None:
        """extend_tm で閾値に達すると flush される."""
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.mining.loaders_mining.upsert_tm_mining_predictions_batch"
        )
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn

        buf = MiningBuffer(engine, batch_upsert_size=3)
        buf.extend_tm([{"race_id": "1"}, {"race_id": "2"}])
        assert mock_upsert.call_count == 0
        buf.extend_tm([{"race_id": "3"}])
        assert mock_upsert.call_count == 1


class TestMiningBufferExtended:
    """MiningBuffer の拡張テスト."""

    def test_close_flushes_both(self, mocker: MockerFixture) -> None:
        """close が DM/TM 両方をフラッシュする."""
        mock_dm = mocker.patch(
            "jvstable.orchestration.buffers.mining.loaders_mining.upsert_dm_mining_predictions_batch"
        )
        mock_tm = mocker.patch(
            "jvstable.orchestration.buffers.mining.loaders_mining.upsert_tm_mining_predictions_batch"
        )
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn

        buf = MiningBuffer(engine, batch_upsert_size=10)
        buf.add_dm({"race_id": "123"})
        buf.add_tm({"race_id": "456"})
        buf.close()

        assert mock_dm.call_count == 1
        assert mock_tm.call_count == 1


class TestMiningBufferConnFailure:
    """MiningBuffer の接続失敗テスト."""

    def test_ensure_conn_raises_on_connect_failure(self) -> None:
        """接続失敗時に DatabaseConnectionError を送出する."""
        engine = _make_failing_engine()
        buf = MiningBuffer(engine, batch_upsert_size=1)
        with pytest.raises(DatabaseConnectionError):
            buf.add_dm({"race_id": "1"})

    def test_ensure_conn_raises_on_repeated_call(self) -> None:
        """接続失敗後の再試行で即座にエラー."""
        engine = _make_failing_engine()
        buf = MiningBuffer(engine, batch_upsert_size=1)
        with pytest.raises(DatabaseConnectionError):
            buf.add_dm({"race_id": "1"})
        engine.connect.reset_mock()
        with pytest.raises(DatabaseConnectionError, match="再試行しない"):
            buf.add_dm({"race_id": "2"})

    def test_close_when_conn_failed(self, mocker: MockerFixture) -> None:
        """接続失敗済みで close するとクリーンアップする."""
        mock_log_etl = mocker.patch(
            "jvstable.orchestration.buffers.mining.log_etl_error"
        )
        engine = MagicMock()
        buf = MiningBuffer(engine)
        buf._conn_failed = True
        buf.close()
        mock_log_etl.assert_called_once()
        assert buf._conn is None

    def test_close_rollback_on_commit_failure(self) -> None:
        """close 時のコミット失敗でロールバックする."""
        engine, _, mock_trans = _make_working_engine()
        mock_trans.commit.side_effect = RuntimeError("commit failed")
        buf = MiningBuffer(engine)
        buf._conn = engine.connect()
        buf._trans = mock_trans
        with pytest.raises(RuntimeError, match="commit failed"):
            buf.close()
        mock_trans.rollback.assert_called_once()

    def test_flush_dm_empty_buffer(self, mocker: MockerFixture) -> None:
        """空バッファの flush_dm は何もしない."""
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.mining.loaders_mining.upsert_dm_mining_predictions_batch"
        )
        engine = MagicMock()
        buf = MiningBuffer(engine)
        buf._flush_dm()
        mock_upsert.assert_not_called()

    def test_flush_tm_empty_buffer(self, mocker: MockerFixture) -> None:
        """空バッファの flush_tm は何もしない."""
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.mining.loaders_mining.upsert_tm_mining_predictions_batch"
        )
        engine = MagicMock()
        buf = MiningBuffer(engine)
        buf._flush_tm()
        mock_upsert.assert_not_called()

    def test_commit_cycle(self, mocker: MockerFixture) -> None:
        """コミットサイクルが正しく動作する."""
        mocker.patch(
            "jvstable.orchestration.buffers.mining.loaders_mining.upsert_dm_mining_predictions_batch"
        )
        engine, _, mock_trans = _make_working_engine()
        buf = MiningBuffer(engine, batch_upsert_size=2, batch_commit_size=4)
        for i in range(4):
            buf.add_dm({"race_id": str(i)})
        assert mock_trans.commit.call_count == 1
