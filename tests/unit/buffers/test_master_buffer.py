"""MasterBuffer の単体テスト."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from pytest_mock import MockerFixture

from jvstable.exceptions import DatabaseConnectionError
from jvstable.orchestration.buffers import MasterBuffer
from tests.unit.buffers.conftest import _make_failing_engine, _make_working_engine


class TestMasterBuffer:
    """MasterBuffer のテスト."""

    def test_init(self) -> None:
        """初期化時はバッファが空."""
        engine = MagicMock()
        buf = MasterBuffer(engine)
        assert buf.total_count == 0

    def test_add_um_triggers_flush(self, mocker: MockerFixture) -> None:
        """UM の閾値に達すると flush される."""
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.master.loaders_masters.upsert_horses_batch"
        )
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn

        buf = MasterBuffer(engine, batch_upsert_size=2)
        buf.add("UM", {"horse_cd": "123"})
        assert mock_upsert.call_count == 0
        buf.add("UM", {"horse_cd": "456"})
        assert mock_upsert.call_count == 1

    def test_add_ks_triggers_flush(self, mocker: MockerFixture) -> None:
        """KS の閾値に達すると flush される."""
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.master.loaders_masters.upsert_jockeys_batch"
        )
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn

        buf = MasterBuffer(engine, batch_upsert_size=2)
        buf.add("KS", {"jockey_cd": "123"})
        assert mock_upsert.call_count == 0
        buf.add("KS", {"jockey_cd": "456"})
        assert mock_upsert.call_count == 1

    def test_add_unknown_spec_ignored(self) -> None:
        """未知のレコード種別は無視される."""
        engine = MagicMock()
        buf = MasterBuffer(engine)
        buf.add("UNKNOWN", {"data": "test"})
        assert buf.total_count == 0


class TestMasterBufferExtended:
    """MasterBuffer の拡張テスト."""

    def test_add_ch_triggers_flush(self, mocker: MockerFixture) -> None:
        """CH の閾値に達すると flush される."""
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.master.loaders_masters.upsert_trainers_batch"
        )
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn

        buf = MasterBuffer(engine, batch_upsert_size=2)
        buf.add("CH", {"trainer_cd": "123"})
        assert mock_upsert.call_count == 0
        buf.add("CH", {"trainer_cd": "456"})
        assert mock_upsert.call_count == 1

    def test_add_bn_triggers_flush(self, mocker: MockerFixture) -> None:
        """BN の閾値に達すると flush される."""
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.master.loaders_masters.upsert_owners_batch"
        )
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn

        buf = MasterBuffer(engine, batch_upsert_size=2)
        buf.add("BN", {"owner_cd": "123"})
        assert mock_upsert.call_count == 0
        buf.add("BN", {"owner_cd": "456"})
        assert mock_upsert.call_count == 1

    def test_add_br_triggers_flush(self, mocker: MockerFixture) -> None:
        """BR の閾値に達すると flush される."""
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.master.loaders_masters.upsert_breeders_batch"
        )
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn

        buf = MasterBuffer(engine, batch_upsert_size=2)
        buf.add("BR", {"breeder_cd": "123"})
        assert mock_upsert.call_count == 0
        buf.add("BR", {"breeder_cd": "456"})
        assert mock_upsert.call_count == 1

    def test_add_rc_triggers_flush(self, mocker: MockerFixture) -> None:
        """RC の閾値に達すると flush される."""
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.master.loaders_courses.upsert_course_records_batch"
        )
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn

        buf = MasterBuffer(engine, batch_upsert_size=2)
        buf.add("RC", {"record_id": "123"})
        assert mock_upsert.call_count == 0
        buf.add("RC", {"record_id": "456"})
        assert mock_upsert.call_count == 1

    def test_flush_all_flushes_all_specs(self, mocker: MockerFixture) -> None:
        """flush_all が全レコード種別をフラッシュする."""
        mock_horses = mocker.patch(
            "jvstable.orchestration.buffers.master.loaders_masters.upsert_horses_batch"
        )
        mock_jockeys = mocker.patch(
            "jvstable.orchestration.buffers.master.loaders_masters.upsert_jockeys_batch"
        )
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn

        buf = MasterBuffer(engine, batch_upsert_size=10)
        buf.add("UM", {"horse_cd": "123"})
        buf.add("KS", {"jockey_cd": "456"})
        buf.flush_all()

        assert mock_horses.call_count == 1
        assert mock_jockeys.call_count == 1


class TestMasterBufferConnFailure:
    """MasterBuffer の接続失敗テスト."""

    def test_ensure_conn_raises_on_connect_failure(self) -> None:
        """接続失敗時に DatabaseConnectionError を送出する."""
        engine = _make_failing_engine()
        buf = MasterBuffer(engine, batch_upsert_size=1)
        with pytest.raises(DatabaseConnectionError):
            buf.add("UM", {"horse_cd": "1"})

    def test_ensure_conn_raises_on_repeated_call(self) -> None:
        """接続失敗後の再試行で即座にエラー."""
        engine = _make_failing_engine()
        buf = MasterBuffer(engine, batch_upsert_size=1)
        with pytest.raises(DatabaseConnectionError):
            buf.add("UM", {"horse_cd": "1"})
        engine.connect.reset_mock()
        with pytest.raises(DatabaseConnectionError, match="再試行しない"):
            buf.add("UM", {"horse_cd": "2"})

    def test_close_when_conn_failed(self, mocker: MockerFixture) -> None:
        """接続失敗済みで close するとクリーンアップする."""
        mock_log_etl = mocker.patch(
            "jvstable.orchestration.buffers.master.log_etl_error"
        )
        engine = MagicMock()
        buf = MasterBuffer(engine)
        buf._conn_failed = True
        buf.close()
        mock_log_etl.assert_called_once()
        assert buf._conn is None

    def test_close_rollback_on_commit_failure(self) -> None:
        """close 時のコミット失敗でロールバックする."""
        engine, _, mock_trans = _make_working_engine()
        mock_trans.commit.side_effect = RuntimeError("commit failed")
        buf = MasterBuffer(engine)
        buf._conn = engine.connect()
        buf._trans = mock_trans
        with pytest.raises(RuntimeError, match="commit failed"):
            buf.close()
        mock_trans.rollback.assert_called_once()

    def test_maybe_commit_at_threshold(self, mocker: MockerFixture) -> None:
        """コミット閾値に達するとコミットされる."""
        mocker.patch(
            "jvstable.orchestration.buffers.master.loaders_masters.upsert_horses_batch"
        )
        engine, _, mock_trans = _make_working_engine()
        buf = MasterBuffer(engine, batch_upsert_size=2, batch_commit_size=2)
        buf.add("UM", {"horse_cd": "1"})
        buf.add("UM", {"horse_cd": "2"})
        assert mock_trans.commit.call_count == 1

    def test_commit_with_none_trans(self, mocker: MockerFixture) -> None:
        """_trans が None のとき _commit は何もしない."""
        mocker.patch(
            "jvstable.orchestration.buffers.master.loaders_masters.upsert_horses_batch"
        )
        engine, _, _ = _make_working_engine()
        buf = MasterBuffer(engine, batch_upsert_size=10)
        buf._trans = None
        buf._conn = None
        buf._commit()
