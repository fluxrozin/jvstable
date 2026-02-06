"""orchestration.buffers モジュールの単体テスト."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

# _base の logger / Conn をカバーするため import
import jvstable.orchestration.buffers._base as _  # noqa: F401
from jvstable.orchestration.buffers import (
    CoursesBuffer,
    MasterBuffer,
    MiningBuffer,
    OddsBuffer,
    RaceBuffer,
    TrainingBuffer,
)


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
                "jyo_cd": "05",
                "kaiji": "1",
                "nichiji": "1",
                "race_num": "1",
            }
        }
        buf.buffer_race(race_data)
        assert buf.has_buffered_race
        assert buf.current_race_id == "202405010101"

    def test_add_entry(self) -> None:
        """SE をバッファに追加できる."""
        engine = MagicMock()
        buf = RaceBuffer(engine)
        race_data = {
            "race_id": {
                "year": "2024",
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
            "race_id": "202405010101",
            "date": "2024-01-01",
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


class TestTrainingBuffer:
    """TrainingBuffer のテスト."""

    def test_init(self) -> None:
        """初期化時はバッファが空."""
        engine = MagicMock()
        buf = TrainingBuffer(engine)
        assert buf.total_count == 0

    @patch(
        "jvstable.orchestration.buffers.training.loaders_training.upsert_training_records_batch"
    )
    def test_add_triggers_flush_at_threshold(self, mock_upsert: MagicMock) -> None:
        """閾値に達すると flush される."""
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


class TestMiningBuffer:
    """MiningBuffer のテスト."""

    def test_init(self) -> None:
        """初期化時はバッファが空."""
        engine = MagicMock()
        buf = MiningBuffer(engine)
        assert buf.total_count == 0

    @patch(
        "jvstable.orchestration.buffers.mining.loaders_mining.upsert_dm_mining_predictions_batch"
    )
    def test_add_dm_triggers_flush(self, mock_upsert: MagicMock) -> None:
        """DM の閾値に達すると flush される."""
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

    @patch(
        "jvstable.orchestration.buffers.mining.loaders_mining.upsert_tm_mining_predictions_batch"
    )
    def test_add_tm_triggers_flush(self, mock_upsert: MagicMock) -> None:
        """TM の閾値に達すると flush される."""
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

    @patch(
        "jvstable.orchestration.buffers.mining.loaders_mining.upsert_dm_mining_predictions_batch"
    )
    def test_extend_dm_triggers_flush(self, mock_upsert: MagicMock) -> None:
        """extend_dm で閾値に達すると flush される."""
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

    @patch(
        "jvstable.orchestration.buffers.mining.loaders_mining.upsert_tm_mining_predictions_batch"
    )
    def test_extend_tm_triggers_flush(self, mock_upsert: MagicMock) -> None:
        """extend_tm で閾値に達すると flush される."""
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


class TestMasterBuffer:
    """MasterBuffer のテスト."""

    def test_init(self) -> None:
        """初期化時はバッファが空."""
        engine = MagicMock()
        buf = MasterBuffer(engine)
        assert buf.total_count == 0

    @patch("jvstable.orchestration.buffers.master.loaders_masters.upsert_horses_batch")
    def test_add_um_triggers_flush(self, mock_upsert: MagicMock) -> None:
        """UM の閾値に達すると flush される."""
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

    @patch("jvstable.orchestration.buffers.master.loaders_masters.upsert_jockeys_batch")
    def test_add_ks_triggers_flush(self, mock_upsert: MagicMock) -> None:
        """KS の閾値に達すると flush される."""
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


class TestCoursesBuffer:
    """CoursesBuffer のテスト."""

    def test_init(self) -> None:
        """初期化時はバッファが空."""
        engine = MagicMock()
        buf = CoursesBuffer(engine)
        assert buf.total_count == 0

    @patch(
        "jvstable.orchestration.buffers.courses.loaders_courses.upsert_courses_batch"
    )
    def test_add_triggers_flush_at_threshold(self, mock_upsert: MagicMock) -> None:
        """閾値に達すると flush される."""
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn

        buf = CoursesBuffer(engine, batch_upsert_size=2)
        buf.add({"course_cd": "01"})
        assert mock_upsert.call_count == 0
        buf.add({"course_cd": "02"})
        assert mock_upsert.call_count == 1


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
        assert buf.ticket_count_count == 0

    @patch("jvstable.orchestration.buffers.odds.loaders_odds.upsert_odds_batch")
    def test_add_odds_triggers_flush(self, mock_upsert: MagicMock) -> None:
        """オッズの閾値に達すると flush される."""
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

    @patch(
        "jvstable.orchestration.buffers.odds.loaders_odds.upsert_odds_win_history_batch"
    )
    def test_add_timeseries_triggers_flush(self, mock_upsert: MagicMock) -> None:
        """時系列の閾値に達すると flush される."""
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

    @patch("jvstable.orchestration.buffers.odds.loaders_odds.upsert_payout_batch")
    def test_add_payout_triggers_flush(self, mock_upsert: MagicMock) -> None:
        """払戻の閾値に達すると flush される."""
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

    @patch("jvstable.orchestration.buffers.odds.loaders_odds.upsert_ticket_count_batch")
    def test_add_ticket_count_triggers_flush(self, mock_upsert: MagicMock) -> None:
        """票数の閾値に達すると flush される."""
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn
        race_exists_fn = MagicMock(return_value=True)

        buf = OddsBuffer(engine, race_exists_fn, batch_size=2)
        buf.add_ticket_count({"race_id": "123"})
        assert mock_upsert.call_count == 0
        buf.add_ticket_count({"race_id": "456"})
        assert mock_upsert.call_count == 1

    @patch("jvstable.orchestration.buffers.odds.loaders_odds.upsert_odds_batch")
    @patch(
        "jvstable.orchestration.buffers.odds.loaders_odds.upsert_odds_win_history_batch"
    )
    @patch("jvstable.orchestration.buffers.odds.loaders_odds.upsert_payout_batch")
    @patch("jvstable.orchestration.buffers.odds.loaders_odds.upsert_ticket_count_batch")
    def test_flush_all_flushes_all_buffers(
        self,
        mock_ticket: MagicMock,
        mock_payout: MagicMock,
        mock_timeseries: MagicMock,
        mock_odds: MagicMock,
    ) -> None:
        """flush_all が全バッファをフラッシュする."""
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
        buf.add_ticket_count({"race_id": "123"})

        buf.flush_all()

        assert mock_odds.call_count == 1
        assert mock_timeseries.call_count == 1
        assert mock_payout.call_count == 1
        assert mock_ticket.call_count == 1

    @patch("jvstable.orchestration.buffers.odds.loaders_odds.upsert_odds_batch")
    def test_close_commits_and_closes_connections(self, mock_upsert: MagicMock) -> None:
        """close が残りバッファをフラッシュし、接続をクローズする."""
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

    @patch("jvstable.orchestration.buffers.odds.loaders_odds.upsert_odds_batch")
    def test_close_reraises_on_commit_failure(self, mock_upsert: MagicMock) -> None:
        """close: 接続の commit が失敗したとき例外を再送出する."""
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

    @patch("jvstable.orchestration.buffers.odds.loaders_odds.upsert_odds_batch")
    def test_close_reraises_on_connection_close_failure(
        self, mock_upsert: MagicMock
    ) -> None:
        """close: 接続の close が失敗したとき例外を再送出する."""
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

    @patch("jvstable.orchestration.buffers.odds.loaders_odds.upsert_odds_batch")
    def test_commit_cycle_after_n_batches(self, mock_upsert: MagicMock) -> None:
        """N バッチごとにコミットされる."""
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn
        race_exists_fn = MagicMock(return_value=True)

        # batch_size=2, commit_every_batches=2 で設定
        buf = OddsBuffer(engine, race_exists_fn, batch_size=2, commit_every_batches=2)

        # 1回目のバッチ
        buf.add_odds({"odds_type": "1"})
        buf.add_odds({"odds_type": "2"})
        assert mock_trans.commit.call_count == 0

        # 2回目のバッチでコミット
        buf.add_odds({"odds_type": "3"})
        buf.add_odds({"odds_type": "4"})
        assert mock_trans.commit.call_count == 1

    @patch("jvstable.orchestration.buffers.odds.loaders_odds.upsert_odds_batch")
    def test_parallel_flush_single_worker_below_threshold(
        self, mock_upsert: MagicMock
    ) -> None:
        """閾値未満では単一ワーカーで処理される."""
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn
        race_exists_fn = MagicMock(return_value=True)

        # parallel_threshold=100 で batch_size=2
        buf = OddsBuffer(engine, race_exists_fn, batch_size=2, parallel_threshold=100)
        buf.add_odds({"odds_type": "1"})
        buf.add_odds({"odds_type": "2"})

        # 単一ワーカーなので1回だけ呼ばれる
        assert mock_upsert.call_count == 1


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
            "race_id": "202405010101",
            "date": "2024-01-01",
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
            "race_id": "202405010101",
            "date": "2024-01-01",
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
        assert buf.current_race_id == "202405010102"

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
                "race_id": f"20240501010{call_count[0]}",
                "date": "2024-01-01",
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


class TestTrainingBufferExtended:
    """TrainingBuffer の拡張テスト."""

    @patch(
        "jvstable.orchestration.buffers.training.loaders_training.upsert_training_records_batch"
    )
    def test_close_flushes_remaining(self, mock_upsert: MagicMock) -> None:
        """close が残りバッファをフラッシュする."""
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

    @patch(
        "jvstable.orchestration.buffers.training.loaders_training.upsert_training_records_batch"
    )
    def test_commit_cycle(self, mock_upsert: MagicMock) -> None:
        """コミットサイクルが正しく動作する."""
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn

        buf = TrainingBuffer(engine, batch_upsert_size=2, batch_commit_size=4)

        # 4レコード追加で2回フラッシュ、1回コミット
        for i in range(4):
            buf.add({"training_date": f"2024-01-0{i + 1}"})

        assert mock_upsert.call_count == 2
        assert mock_trans.commit.call_count == 1


class TestMiningBufferExtended:
    """MiningBuffer の拡張テスト."""

    @patch(
        "jvstable.orchestration.buffers.mining.loaders_mining.upsert_dm_mining_predictions_batch"
    )
    @patch(
        "jvstable.orchestration.buffers.mining.loaders_mining.upsert_tm_mining_predictions_batch"
    )
    def test_close_flushes_both(self, mock_tm: MagicMock, mock_dm: MagicMock) -> None:
        """close が DM/TM 両方をフラッシュする."""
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


class TestMasterBufferExtended:
    """MasterBuffer の拡張テスト."""

    @patch(
        "jvstable.orchestration.buffers.master.loaders_masters.upsert_trainers_batch"
    )
    def test_add_ch_triggers_flush(self, mock_upsert: MagicMock) -> None:
        """CH の閾値に達すると flush される."""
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

    @patch("jvstable.orchestration.buffers.master.loaders_masters.upsert_owners_batch")
    def test_add_bn_triggers_flush(self, mock_upsert: MagicMock) -> None:
        """BN の閾値に達すると flush される."""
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

    @patch(
        "jvstable.orchestration.buffers.master.loaders_masters.upsert_breeders_batch"
    )
    def test_add_br_triggers_flush(self, mock_upsert: MagicMock) -> None:
        """BR の閾値に達すると flush される."""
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

    @patch(
        "jvstable.orchestration.buffers.master.loaders_courses.upsert_course_records_batch"
    )
    def test_add_rc_triggers_flush(self, mock_upsert: MagicMock) -> None:
        """RC の閾値に達すると flush される."""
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

    @patch("jvstable.orchestration.buffers.master.loaders_masters.upsert_horses_batch")
    @patch("jvstable.orchestration.buffers.master.loaders_masters.upsert_jockeys_batch")
    def test_flush_all_flushes_all_specs(
        self, mock_jockeys: MagicMock, mock_horses: MagicMock
    ) -> None:
        """flush_all が全レコード種別をフラッシュする."""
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


class TestCoursesBufferExtended:
    """CoursesBuffer の拡張テスト."""

    @patch(
        "jvstable.orchestration.buffers.courses.loaders_courses.upsert_courses_batch"
    )
    def test_close_flushes_remaining(self, mock_upsert: MagicMock) -> None:
        """close が残りバッファをフラッシュする."""
        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn

        buf = CoursesBuffer(engine, batch_upsert_size=10)
        buf.add({"course_cd": "01"})
        assert mock_upsert.call_count == 0
        buf.close()
        assert mock_upsert.call_count == 1
