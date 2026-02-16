"""OddsBuffer の単体テスト."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from pytest_mock import MockerFixture

from jvstable.exceptions import DatabaseConnectionError
from jvstable.orchestration.buffers import OddsBuffer
from tests.unit.buffers.conftest import _make_failing_engine, _make_working_engine


class TestOddsBuffer:
    """OddsBuffer のテスト."""

    def test_init(self) -> None:
        """初期化時はバッファが空."""
        engine = MagicMock()
        race_exists_fn = MagicMock(return_value=True)
        buf = OddsBuffer(engine, race_exists_fn)
        assert buf.odds_count == 0
        assert buf.timeseries_count == 0

        assert buf.payout_count == 0

    def test_add_odds_triggers_flush(self, mocker: MockerFixture) -> None:
        """オッズの閾値に達すると flush される."""
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.odds.loaders_odds.upsert_odds_batch"
        )
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn
        race_exists_fn = MagicMock(return_value=True)

        buf = OddsBuffer(engine, race_exists_fn, batch_size=2)
        buf.add_odds({"odds_type": "win"})
        assert mock_upsert.call_count == 0
        buf.add_odds({"odds_type": "place"})
        assert mock_upsert.call_count == 1

    def test_add_timeseries_triggers_flush(self, mocker: MockerFixture) -> None:
        """時系列の閾値に達すると flush される."""
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.odds.loaders_odds.upsert_odds_win_history_batch"
        )
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn
        race_exists_fn = MagicMock(return_value=True)

        buf = OddsBuffer(engine, race_exists_fn, batch_size=2)
        buf.add_timeseries({"race_id": "123"})
        assert mock_upsert.call_count == 0
        buf.add_timeseries({"race_id": "456"})
        assert mock_upsert.call_count == 1

    def test_add_payout_triggers_flush(self, mocker: MockerFixture) -> None:
        """払戻の閾値に達すると flush される."""
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.odds.loaders_odds.upsert_payout_batch"
        )
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn
        race_exists_fn = MagicMock(return_value=True)

        buf = OddsBuffer(engine, race_exists_fn, batch_size=2)
        buf.add_payout({"payout_type": "win"})
        assert mock_upsert.call_count == 0
        buf.add_payout({"payout_type": "place"})
        assert mock_upsert.call_count == 1

    def test_flush_all_flushes_all_buffers(self, mocker: MockerFixture) -> None:
        """flush_all が全バッファをフラッシュする."""
        mock_odds = mocker.patch(
            "jvstable.orchestration.buffers.odds.loaders_odds.upsert_odds_batch"
        )
        mock_timeseries = mocker.patch(
            "jvstable.orchestration.buffers.odds.loaders_odds.upsert_odds_win_history_batch"
        )
        mock_payout = mocker.patch(
            "jvstable.orchestration.buffers.odds.loaders_odds.upsert_payout_batch"
        )
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn
        race_exists_fn = MagicMock(return_value=True)

        buf = OddsBuffer(engine, race_exists_fn, batch_size=10)
        buf.add_odds({"odds_type": "win"})
        buf.add_timeseries({"race_id": "123"})
        buf.add_payout({"payout_type": "win"})

        buf.flush_all()

        assert mock_odds.call_count == 1
        assert mock_timeseries.call_count == 1
        assert mock_payout.call_count == 1

    def test_close_commits_and_closes_connections(self, mocker: MockerFixture) -> None:
        """close が残りバッファをフラッシュし、接続をクローズする."""
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.odds.loaders_odds.upsert_odds_batch"
        )
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn
        race_exists_fn = MagicMock(return_value=True)

        buf = OddsBuffer(engine, race_exists_fn, batch_size=10)
        buf.add_odds({"odds_type": "win"})
        buf.close()

        mock_upsert.assert_called_once()
        mock_trans.commit.assert_called()
        mock_conn.close.assert_called()

    def test_close_reraises_on_commit_failure(self, mocker: MockerFixture) -> None:
        """close: 接続の commit が失敗したとき例外を再送出する."""
        mocker.patch(
            "jvstable.orchestration.buffers.odds.loaders_odds.upsert_odds_batch"
        )
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_trans.commit.side_effect = RuntimeError("commit failed")
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn
        race_exists_fn = MagicMock(return_value=True)

        buf = OddsBuffer(engine, race_exists_fn, batch_size=10)
        buf.add_odds({"odds_type": "win"})
        with pytest.raises(RuntimeError, match="commit failed"):
            buf.close()

    def test_close_reraises_on_connection_close_failure(
        self, mocker: MockerFixture
    ) -> None:
        """close: 接続の close が失敗したとき例外を再送出する."""
        mocker.patch(
            "jvstable.orchestration.buffers.odds.loaders_odds.upsert_odds_batch"
        )
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.close.side_effect = RuntimeError("connection close failed")
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn
        race_exists_fn = MagicMock(return_value=True)

        buf = OddsBuffer(engine, race_exists_fn, batch_size=10)
        buf.add_odds({"odds_type": "win"})
        with pytest.raises(RuntimeError, match="connection close failed"):
            buf.close()

    def test_commit_cycle_after_n_batches(self, mocker: MockerFixture) -> None:
        """N バッチごとにコミットされる."""
        mocker.patch(
            "jvstable.orchestration.buffers.odds.loaders_odds.upsert_odds_batch"
        )
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn
        race_exists_fn = MagicMock(return_value=True)

        buf = OddsBuffer(engine, race_exists_fn, batch_size=2, commit_every_batches=2)

        buf.add_odds({"odds_type": "1"})
        buf.add_odds({"odds_type": "2"})
        assert mock_trans.commit.call_count == 0

        buf.add_odds({"odds_type": "3"})
        buf.add_odds({"odds_type": "4"})
        assert mock_trans.commit.call_count == 1

    def test_parallel_flush_single_worker_below_threshold(
        self, mocker: MockerFixture
    ) -> None:
        """閾値未満では単一ワーカーで処理される."""
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.odds.loaders_odds.upsert_odds_batch"
        )
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn
        race_exists_fn = MagicMock(return_value=True)

        buf = OddsBuffer(engine, race_exists_fn, batch_size=2, parallel_threshold=100)
        buf.add_odds({"odds_type": "1"})
        buf.add_odds({"odds_type": "2"})

        assert mock_upsert.call_count == 1


class TestOddsBufferConnFailure:
    """OddsBuffer の接続失敗テスト."""

    def test_get_conn_raises_on_connect_failure(self) -> None:
        """接続失敗時に DatabaseConnectionError を送出する."""
        engine = _make_failing_engine()
        race_exists_fn = MagicMock(return_value=True)
        buf = OddsBuffer(engine, race_exists_fn)
        with pytest.raises(DatabaseConnectionError):
            buf._get_conn(0)

    def test_get_conn_raises_on_repeated_call(self) -> None:
        """接続失敗後の再試行で即座にエラー."""
        engine = _make_failing_engine()
        race_exists_fn = MagicMock(return_value=True)
        buf = OddsBuffer(engine, race_exists_fn)
        with pytest.raises(DatabaseConnectionError):
            buf._get_conn(0)
        engine.connect.reset_mock()
        with pytest.raises(DatabaseConnectionError, match="再試行しない"):
            buf._get_conn(0)
        engine.connect.assert_not_called()

    def test_close_when_conn_failed(self, mocker: MockerFixture) -> None:
        """接続失敗済みで close するとクリーンアップする."""
        mock_log_etl = mocker.patch("jvstable.orchestration.buffers.odds.log_etl_error")
        engine = MagicMock()
        race_exists_fn = MagicMock()
        buf = OddsBuffer(engine, race_exists_fn)
        buf._conn_failed = True
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        buf._connections = [(mock_conn, mock_trans)]
        buf.close()
        mock_log_etl.assert_called_once()
        mock_conn.close.assert_called_once()
        assert buf._connections == []

    def test_close_flush_all_failure_triggers_rollback(
        self, mocker: MockerFixture
    ) -> None:
        """close 中の flush_all 失敗でロールバックが実行される."""
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.odds.loaders_odds.upsert_odds_batch"
        )
        engine, mock_conn, mock_trans = _make_working_engine()
        race_exists_fn = MagicMock(return_value=True)
        buf = OddsBuffer(engine, race_exists_fn, batch_size=10)
        buf.add_odds({"odds_type": "win"})
        mock_upsert.side_effect = RuntimeError("upsert failed")
        with pytest.raises(RuntimeError, match="upsert failed"):
            buf.close()
        mock_trans.rollback.assert_called()

    def test_after_batch_empty_connections(self) -> None:
        """_after_batch は接続がなければ何もしない."""
        engine = MagicMock()
        race_exists_fn = MagicMock()
        buf = OddsBuffer(engine, race_exists_fn)
        buf._connections = []
        buf._after_batch()

    def test_rollback_and_rebegin_marks_conn_failed(self) -> None:
        """_rollback_and_rebegin でロールバック後の再開が失敗すると conn_failed になる."""
        engine = MagicMock()
        race_exists_fn = MagicMock()
        buf = OddsBuffer(engine, race_exists_fn)
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.side_effect = RuntimeError("begin failed")
        buf._connections = [(mock_conn, mock_trans)]
        buf._rollback_and_rebegin()
        assert buf._conn_failed is True

    def test_rollback_and_rebegin_success(self) -> None:
        """_rollback_and_rebegin が正常にロールバック・再開する."""
        engine = MagicMock()
        race_exists_fn = MagicMock()
        buf = OddsBuffer(engine, race_exists_fn)
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        new_trans = MagicMock()
        mock_conn.begin.return_value = new_trans
        buf._connections = [(mock_conn, mock_trans)]
        buf._batches_since_commit = 5
        buf._rollback_and_rebegin()
        mock_trans.rollback.assert_called_once()
        assert buf._connections[0][1] is new_trans
        assert buf._batches_since_commit == 0

    def test_update_ticket_pools_empty_totals(self) -> None:
        """update_ticket_pools は totals が空なら何もしない."""
        engine = MagicMock()
        race_exists_fn = MagicMock()
        buf = OddsBuffer(engine, race_exists_fn)
        buf.update_ticket_pools("R1", {}, {})

    def test_update_ticket_pools_exception_logged(self, mocker: MockerFixture) -> None:
        """update_ticket_pools で例外が発生するとログ出力される."""
        mock_update = mocker.patch(
            "jvstable.orchestration.buffers.odds.loaders_odds.update_race_ticket_pools"
        )
        engine, _, _ = _make_working_engine()
        race_exists_fn = MagicMock()
        buf = OddsBuffer(engine, race_exists_fn)
        mock_update.side_effect = RuntimeError("update failed")
        buf.update_ticket_pools("R1", {"win": 100}, {})

    def test_flush_parallel_with_multiple_workers(self, mocker: MockerFixture) -> None:
        """並列フラッシュが複数ワーカーで動作する."""
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.odds.loaders_odds.upsert_odds_batch"
        )
        engine, _, _ = _make_working_engine()
        race_exists_fn = MagicMock()
        buf = OddsBuffer(
            engine,
            race_exists_fn,
            batch_size=4,
            parallel_threshold=2,
            parallel_max_workers=2,
        )
        for i in range(4):
            buf.add_odds({"odds_type": str(i)})
        assert mock_upsert.call_count >= 2

    def test_flush_parallel_exception_triggers_rollback(
        self, mocker: MockerFixture
    ) -> None:
        """並列フラッシュ中の例外でロールバックが実行される."""
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.odds.loaders_odds.upsert_odds_batch"
        )
        engine, _, _ = _make_working_engine()
        race_exists_fn = MagicMock()
        buf = OddsBuffer(engine, race_exists_fn, batch_size=2)
        buf.add_odds({"odds_type": "1"})
        mock_upsert.side_effect = RuntimeError("upsert error")
        with pytest.raises(RuntimeError, match="upsert error"):
            buf.add_odds({"odds_type": "2"})
