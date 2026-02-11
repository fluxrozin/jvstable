"""RaceBuffer の単体テスト."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from jvstable.exceptions import DatabaseConnectionError
from jvstable.orchestration.buffers import RaceBuffer
from tests.unit.buffers.conftest import _make_failing_engine, _make_working_engine


class TestRaceBuffer:
    """RaceBuffer のテスト."""

    def test_init(self) -> None:
        """初期化時はバッファが空."""
        engine = MagicMock()
        buf = RaceBuffer(engine)
        assert not buf.has_buffered_race
        assert buf.current_race_id is None

    def test_buffer_race(self) -> None:
        """RA をバッファにセットできる."""
        engine = MagicMock()
        buf = RaceBuffer(engine)
        race_data = {
            "race_id": {
                "year": "2024",
                "month_day": "0101",
                "jyo_cd": "05",
                "kaiji": "1",
                "nichiji": "1",
                "race_num": "1",
            }
        }
        buf.buffer_race(race_data)
        assert buf.has_buffered_race
        assert buf.current_race_id == "202401010501"

    def test_add_entry(self) -> None:
        """SE をバッファに追加できる."""
        engine = MagicMock()
        buf = RaceBuffer(engine)
        race_data = {
            "race_id": {
                "year": "2024",
                "month_day": "0101",
                "jyo_cd": "05",
                "kaiji": "1",
                "nichiji": "1",
                "race_num": "1",
            }
        }
        buf.buffer_race(race_data)
        buf.add_entry({"horse_cd": "123456"})
        buf.add_entry({"horse_cd": "789012"})
        assert len(buf._se_list) == 2

    @patch("jvstable.orchestration.buffers.race.loaders_races.build_race_params")
    def test_flush_calls_loader(self, mock_build_params: MagicMock) -> None:
        """flush が loaders_races.build_race_params を呼ぶ（バッチ最適化後）."""
        engine = MagicMock()
        # connect() が返すモックを設定
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn

        # build_race_params がパラメータ辞書を返すようにモック
        mock_build_params.return_value = {
            "race_id": "202401010501",
            "race_date": "2024-01-01",
            "course_cd": "05",
        }

        buf = RaceBuffer(engine)
        race_data = {
            "race_id": {
                "year": "2024",
                "month_day": "0101",
                "jyo_cd": "05",
                "kaiji": "1",
                "nichiji": "1",
                "race_num": "1",
            }
        }
        buf.buffer_race(race_data)
        buf.add_entry({"horse_cd": "123456"})
        buf.flush()

        mock_build_params.assert_called_once()
        assert not buf.has_buffered_race


class TestRaceBufferExtended:
    """RaceBuffer の拡張テスト."""

    @patch(
        "jvstable.orchestration.buffers.race.loaders_races.sync_race_entries_redundant_batch"
    )
    @patch(
        "jvstable.orchestration.buffers.race.loaders_races.upsert_race_entries_batch"
    )
    @patch("jvstable.orchestration.buffers.race.loaders_races.upsert_races_batch")
    @patch(
        "jvstable.orchestration.buffers.race.loaders_races.fetch_jockey_trainer_names_with_cache"
    )
    @patch(
        "jvstable.orchestration.buffers.race.loaders_masters.ensure_stub_masters_for_race_entries_batch"
    )
    @patch("jvstable.orchestration.buffers.race.loaders_races.build_race_params")
    def test_close_flushes_and_commits(
        self,
        mock_build_params: MagicMock,
        mock_ensure_stubs: MagicMock,
        mock_fetch_names: MagicMock,
        mock_upsert_races: MagicMock,
        mock_upsert_entries: MagicMock,
        mock_sync_redundant: MagicMock,
    ) -> None:
        """close が残りバッファをフラッシュし、コミット・クローズする."""
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn

        mock_build_params.return_value = {
            "race_id": "202401010501",
            "race_date": "2024-01-01",
            "course_cd": "05",
        }
        mock_fetch_names.return_value = ({}, {})

        buf = RaceBuffer(engine)
        race_data = {
            "race_id": {
                "year": "2024",
                "month_day": "0101",
                "jyo_cd": "05",
                "kaiji": "1",
                "nichiji": "1",
                "race_num": "1",
            }
        }
        buf.buffer_race(race_data)
        buf.add_entry({"horse_cd": "123"})
        buf.close()

        mock_build_params.assert_called_once()
        mock_trans.commit.assert_called()
        mock_conn.close.assert_called()

    @patch("jvstable.orchestration.buffers.race.loaders_races.build_race_params")
    def test_buffer_race_flushes_previous(self, mock_build_params: MagicMock) -> None:
        """新しいレースをバッファすると前のレースがペンディングに追加される."""
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn

        mock_build_params.return_value = {
            "race_id": "202401010501",
            "race_date": "2024-01-01",
            "course_cd": "05",
        }

        buf = RaceBuffer(engine)
        race1 = {
            "race_id": {
                "year": "2024",
                "month_day": "0101",
                "jyo_cd": "05",
                "kaiji": "1",
                "nichiji": "1",
                "race_num": "1",
            }
        }
        race2 = {
            "race_id": {
                "year": "2024",
                "month_day": "0101",
                "jyo_cd": "05",
                "kaiji": "1",
                "nichiji": "1",
                "race_num": "2",
            }
        }
        buf.buffer_race(race1)
        buf.add_entry({"horse_cd": "111"})
        buf.buffer_race(race2)  # これで race1 がペンディングに追加される

        assert mock_build_params.call_count == 1
        assert buf.current_race_id == "202401010502"

    @patch(
        "jvstable.orchestration.buffers.race.loaders_races.sync_race_entries_redundant_batch"
    )
    @patch(
        "jvstable.orchestration.buffers.race.loaders_races.upsert_race_entries_batch"
    )
    @patch("jvstable.orchestration.buffers.race.loaders_races.upsert_races_batch")
    @patch(
        "jvstable.orchestration.buffers.race.loaders_races.fetch_jockey_trainer_names_with_cache"
    )
    @patch(
        "jvstable.orchestration.buffers.race.loaders_masters.ensure_stub_masters_for_race_entries_batch"
    )
    @patch("jvstable.orchestration.buffers.race.loaders_races.build_race_params")
    def test_commit_cycle_after_batch_size(
        self,
        mock_build_params: MagicMock,
        mock_ensure_stubs: MagicMock,
        mock_fetch_names: MagicMock,
        mock_upsert_races: MagicMock,
        mock_upsert_entries: MagicMock,
        mock_sync_redundant: MagicMock,
    ) -> None:
        """バッチサイズに達するとコミットされる."""
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn

        call_count = [0]

        def side_effect(*args, **kwargs):
            call_count[0] += 1
            return {
                "race_id": f"20240101050{call_count[0]}",
                "race_date": "2024-01-01",
                "course_cd": "05",
            }

        mock_build_params.side_effect = side_effect
        mock_fetch_names.return_value = ({}, {})

        buf = RaceBuffer(engine, batch_commit_size=2)

        for i in range(3):
            race = {
                "race_id": {
                    "year": "2024",
                    "month_day": "0101",
                    "jyo_cd": "05",
                    "kaiji": "1",
                    "nichiji": "1",
                    "race_num": str(i + 1),
                }
            }
            buf.buffer_race(race)
            buf.add_entry({"horse_cd": str(i)})

        # 3レース目でフラッシュ時に2レースがペンディングに追加されている
        assert mock_build_params.call_count == 2
        # コミットは batch_commit_size=2 で1回発生
        assert mock_trans.commit.call_count == 1

    def test_flush_without_race_returns_false(self) -> None:
        """レースがない状態でflushはFalseを返す."""
        engine = MagicMock()
        buf = RaceBuffer(engine)
        assert buf.flush() is False

    def test_current_race_id_with_incomplete_data(self) -> None:
        """race_id データが不完全な場合は None を返す."""
        engine = MagicMock()
        buf = RaceBuffer(engine)
        buf.buffer_race({"race_id": {"year": "2024"}})  # 不完全
        assert buf.current_race_id is None


class TestRaceBufferConnFailure:
    """RaceBuffer の接続失敗テスト."""

    def test_flush_raises_on_connect_failure(self) -> None:
        """接続失敗時に DatabaseConnectionError を送出する."""
        engine = _make_failing_engine()
        buf = RaceBuffer(engine)
        buf._race_data = {
            "race_id": {
                "year": "2024",
                "month_day": "0101",
                "jyo_cd": "05",
                "kaiji": "1",
                "nichiji": "1",
                "race_num": "1",
            }
        }
        with pytest.raises(DatabaseConnectionError):
            buf.flush()
        assert buf._conn_failed is True

    def test_flush_raises_on_repeated_call_after_failure(self) -> None:
        """接続失敗後の再試行で即座にエラー."""
        engine = _make_failing_engine()
        buf = RaceBuffer(engine)
        buf._race_data = {"race_id": {}}
        with pytest.raises(DatabaseConnectionError):
            buf.flush()
        buf._race_data = {"race_id": {}}
        engine.connect.reset_mock()
        with pytest.raises(DatabaseConnectionError, match="再試行しない"):
            buf.flush()

    @patch("jvstable.orchestration.buffers.race.log_etl_error")
    def test_close_when_conn_failed(self, mock_log_etl: MagicMock) -> None:
        """接続失敗済みで close するとクリーンアップする."""
        engine = MagicMock()
        buf = RaceBuffer(engine)
        buf._conn_failed = True
        buf._pending_race_ids = ["R1"]
        buf._pending_race_params = [{}]
        buf._pending_se_lists = [[]]
        buf.close()
        mock_log_etl.assert_called_once()
        assert buf._conn is None
        assert buf._pending_race_ids == []

    def test_close_rollback_on_commit_failure(self) -> None:
        """close 時のコミット失敗でロールバックする."""
        engine, _, mock_trans = _make_working_engine()
        mock_trans.commit.side_effect = RuntimeError("commit failed")
        buf = RaceBuffer(engine)
        buf._conn = engine.connect()
        buf._trans = mock_trans
        with pytest.raises(RuntimeError, match="commit failed"):
            buf.close()
        mock_trans.rollback.assert_called_once()

    def test_total_flush_count_property(self) -> None:
        """total_flush_count プロパティが正しい値を返す."""
        engine = MagicMock()
        buf = RaceBuffer(engine)
        assert buf.total_flush_count == 0
        buf._total_flush_count = 5
        assert buf.total_flush_count == 5

    def test_clear_buffer(self) -> None:
        """clear_buffer でバッファがクリアされる."""
        engine = MagicMock()
        buf = RaceBuffer(engine)
        buf._race_data = {"race_id": {}}
        buf._se_list = [{"horse_cd": "1"}]
        buf.clear_buffer()
        assert buf._race_data is None
        assert buf._se_list == []

    @patch("jvstable.orchestration.buffers.race.loaders_races.flush_race_and_entries")
    def test_flush_non_batch_mode(self, mock_flush: MagicMock) -> None:
        """use_batch_transaction=False で非バッチモードの flush が動作する."""
        engine = MagicMock()
        buf = RaceBuffer(engine, use_batch_transaction=False)
        buf._race_data = {"race_id": {}}
        buf._se_list = [{"horse_cd": "1"}]
        result = buf.flush()
        assert result is True
        mock_flush.assert_called_once()
        assert buf.total_flush_count == 1

    def test_commit_no_pending(self) -> None:
        """_commit はペンディングがなければ何もしない."""
        engine, mock_conn, mock_trans = _make_working_engine()
        buf = RaceBuffer(engine)
        buf._conn = mock_conn
        buf._trans = mock_trans
        buf._pending_race_ids = []
        buf._commit()  # 例外が発生しないこと
        mock_trans.commit.assert_not_called()

    def test_commit_no_trans(self) -> None:
        """_commit は _trans が None のとき何もしない."""
        engine = MagicMock()
        buf = RaceBuffer(engine)
        buf._trans = None
        buf._conn = None
        buf._commit()  # 例外が発生しないこと
