"""orchestration.buffers.stats（StatsBuffer）の単体テスト.

StatsBuffer の初期化、バッファリング、flush、commit、close をテストする。
"""

from __future__ import annotations

from unittest.mock import MagicMock
from pytest_mock import MockerFixture

import pytest
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from jvstable.exceptions import DatabaseConnectionError
from jvstable.orchestration.buffers.stats import StatsBuffer


_TEST_RACE_ID = "202301010101"


def _make_record(idx: int = 0) -> dict:
    """race_id キャッシュで受理されるテスト用レコードを作成する."""
    return {
        "horse_cd": f"00{idx}",
        "race_id": {
            "year": "2023",
            "month_day": "0101",
            "jyo_cd": "01",
            "race_num": "01",
        },
    }


def _make_engine() -> MagicMock:
    """テスト用のモック Engine を作成する."""
    engine = MagicMock()
    conn = MagicMock()
    trans = MagicMock()
    engine.connect.return_value = conn
    conn.begin.return_value = trans
    return engine


def _preset_cache(buf: StatsBuffer) -> None:
    """race_id キャッシュを事前設定してDBクエリをスキップする."""
    buf._race_id_cache = {_TEST_RACE_ID}


class TestStatsBufferInit:
    """StatsBuffer 初期化のテスト."""

    def test_default_values(self) -> None:
        engine = _make_engine()
        buf = StatsBuffer(engine)
        assert buf.engine is engine
        assert buf.total_count == 0
        assert buf.total_fk_skipped == 0
        assert buf.db_elapsed_total == 0.0

    def test_custom_sizes(self) -> None:
        engine = _make_engine()
        buf = StatsBuffer(engine, batch_upsert_size=50, batch_commit_size=200)
        assert buf.batch_upsert_size == 50
        assert buf.batch_commit_size == 200


class TestStatsBufferAdd:
    """StatsBuffer.add() のテスト."""

    def test_add_below_threshold_no_flush(self, mocker: MockerFixture) -> None:
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.stats.upsert_race_entry_stats_batch"
        )
        engine = _make_engine()
        buf = StatsBuffer(engine, batch_upsert_size=10)
        buf.add(_make_record())
        mock_upsert.assert_not_called()

    def test_add_triggers_flush_at_threshold(self, mocker: MockerFixture) -> None:
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.stats.upsert_race_entry_stats_batch"
        )
        engine = _make_engine()
        buf = StatsBuffer(engine, batch_upsert_size=3, batch_commit_size=1000)
        _preset_cache(buf)
        mock_upsert.return_value = (3, 0)
        for i in range(3):
            buf.add(_make_record(i))
        mock_upsert.assert_called_once()
        assert buf.total_count == 3


class TestStatsBufferEnsureConn:
    """StatsBuffer._ensure_conn() のテスト."""

    def test_raises_on_connect_failure(self) -> None:
        engine = MagicMock()
        engine.connect.side_effect = SQLAlchemyError("connection failed")
        engine.url = MagicMock(host="localhost", port=5432)
        buf = StatsBuffer(engine)
        with pytest.raises(DatabaseConnectionError):
            buf._ensure_conn()

    def test_raises_on_repeated_call_after_failure(self) -> None:
        engine = MagicMock()
        engine.connect.side_effect = SQLAlchemyError("connection failed")
        engine.url = MagicMock(host="localhost", port=5432)
        buf = StatsBuffer(engine)
        with pytest.raises(DatabaseConnectionError):
            buf._ensure_conn()
        with pytest.raises(DatabaseConnectionError, match="既に失敗している"):
            buf._ensure_conn()


class TestStatsBufferFlush:
    """StatsBuffer._flush() のテスト."""

    def test_flush_empty_buffer_noop(self, mocker: MockerFixture) -> None:
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.stats.upsert_race_entry_stats_batch"
        )
        engine = _make_engine()
        buf = StatsBuffer(engine)
        buf._flush()
        mock_upsert.assert_not_called()

    def test_flush_with_data(self, mocker: MockerFixture) -> None:
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.stats.upsert_race_entry_stats_batch"
        )
        engine = _make_engine()
        buf = StatsBuffer(engine, batch_upsert_size=100)
        _preset_cache(buf)
        mock_upsert.return_value = (5, 0)
        buf._buffer = [_make_record(i) for i in range(5)]
        buf._flush()
        assert buf.total_count == 5
        assert buf.total_fk_skipped == 0

    def test_flush_integrity_error_fallback(self, mocker: MockerFixture) -> None:
        """IntegrityError 時に 1 件ずつリトライするテスト."""
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.stats.upsert_race_entry_stats_batch"
        )
        engine = _make_engine()
        buf = StatsBuffer(engine, batch_upsert_size=100, batch_commit_size=10000)
        _preset_cache(buf)

        call_count = 0

        def side_effect(
            conn: MagicMock,
            records: list,
            **kwargs: object,
        ) -> tuple[int, int]:
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise IntegrityError("", {}, Exception())
            return (1, 0)

        mock_upsert.side_effect = side_effect
        buf._buffer = [_make_record(0), _make_record(1)]
        buf._flush()
        assert buf.total_count == 2

    def test_flush_integrity_error_individual_skip(self, mocker: MockerFixture) -> None:
        """個別リトライでも IntegrityError になる場合のテスト."""
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.stats.upsert_race_entry_stats_batch"
        )
        engine = _make_engine()
        buf = StatsBuffer(engine, batch_upsert_size=100, batch_commit_size=10000)
        _preset_cache(buf)

        mock_upsert.side_effect = IntegrityError("", {}, Exception())
        buf._buffer = [_make_record()]
        buf._flush()
        assert buf.total_count == 0
        assert buf.total_fk_skipped == 1


class TestStatsBufferCommit:
    """StatsBuffer._maybe_commit() / _commit() のテスト."""

    def test_commit_at_threshold(self, mocker: MockerFixture) -> None:
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.stats.upsert_race_entry_stats_batch"
        )
        engine = _make_engine()
        buf = StatsBuffer(engine, batch_upsert_size=2, batch_commit_size=4)
        _preset_cache(buf)
        mock_upsert.return_value = (2, 0)
        for i in range(4):
            buf.add(_make_record(i))
        conn = engine.connect.return_value
        trans = conn.begin.return_value
        # commit が呼ばれたか確認
        assert trans.commit.called

    def test_commit_with_none_trans(self) -> None:
        engine = _make_engine()
        buf = StatsBuffer(engine)
        buf._trans = None
        buf._conn = None
        # None の場合は何もしない
        buf._commit()
        assert buf._uncommitted_count == 0


class TestStatsBufferClose:
    """StatsBuffer.close() のテスト."""

    def test_close_flushes_remaining(self, mocker: MockerFixture) -> None:
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.stats.upsert_race_entry_stats_batch"
        )
        engine = _make_engine()
        buf = StatsBuffer(engine, batch_upsert_size=100)
        _preset_cache(buf)
        mock_upsert.return_value = (3, 0)
        buf._buffer = [_make_record(i) for i in range(3)]
        buf.close()
        mock_upsert.assert_called_once()
        assert buf._conn is None

    def test_close_when_conn_failed(self, mocker: MockerFixture) -> None:
        mock_log_error = mocker.patch(
            "jvstable.orchestration.buffers.stats.log_etl_error"
        )
        engine = _make_engine()
        buf = StatsBuffer(engine)
        buf._conn_failed = True
        buf._buffer = [_make_record()]
        buf.close()
        mock_log_error.assert_called_once()
        assert buf._conn is None

    def test_close_rollback_on_commit_failure(self, mocker: MockerFixture) -> None:
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.stats.upsert_race_entry_stats_batch"
        )
        engine = _make_engine()
        buf = StatsBuffer(engine, batch_upsert_size=100)
        mock_upsert.return_value = (0, 0)
        buf._buffer = []
        conn = engine.connect.return_value
        trans = conn.begin.return_value
        # 接続を設定
        buf._conn = conn
        buf._trans = trans
        trans.commit.side_effect = Exception("commit failed")
        with pytest.raises(Exception, match="commit failed"):
            buf.close()
        trans.rollback.assert_called()

    def test_close_with_fk_skipped_logs_warning(self, mocker: MockerFixture) -> None:
        mock_upsert = mocker.patch(
            "jvstable.orchestration.buffers.stats.upsert_race_entry_stats_batch"
        )
        engine = _make_engine()
        buf = StatsBuffer(engine, batch_upsert_size=100)
        _preset_cache(buf)
        mock_upsert.return_value = (2, 0)
        # 5 件中 2 件は有効な race_id、3 件は無効な race_id → Python 側で 3 件除外
        valid = [_make_record(i) for i in range(2)]
        invalid = [{"horse_cd": f"bad{i}"} for i in range(3)]
        buf._buffer = valid + invalid
        buf.close()
        assert buf.total_fk_skipped == 3


class TestStatsBufferProperties:
    """StatsBuffer のプロパティテスト."""

    def test_total_count(self) -> None:
        engine = _make_engine()
        buf = StatsBuffer(engine)
        buf._total_count = 42
        assert buf.total_count == 42

    def test_total_fk_skipped(self) -> None:
        engine = _make_engine()
        buf = StatsBuffer(engine)
        buf._total_fk_skipped = 7
        assert buf.total_fk_skipped == 7

    def test_db_elapsed_total(self) -> None:
        engine = _make_engine()
        buf = StatsBuffer(engine)
        buf._db_elapsed_total = 3.14
        assert buf.db_elapsed_total == pytest.approx(3.14)
