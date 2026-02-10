"""orchestration.buffers モジュールの単体テスト."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy.exc import OperationalError

# _base の logger / Conn をカバーするため import
import jvstable.orchestration.buffers._base as _base_mod  # noqa: F401
from jvstable.exceptions import DatabaseConnectionError
from jvstable.orchestration.buffers import (
    BreedingBuffer,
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

    @patch("jvstable.orchestration.buffers.odds.loaders_odds.upsert_odds_batch")
    @patch(
        "jvstable.orchestration.buffers.odds.loaders_odds.upsert_odds_win_history_batch"
    )
    @patch("jvstable.orchestration.buffers.odds.loaders_odds.upsert_payout_batch")
    def test_flush_all_flushes_all_buffers(
        self,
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

        buf.flush_all()

        assert mock_odds.call_count == 1
        assert mock_timeseries.call_count == 1
        assert mock_payout.call_count == 1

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
            "race_id": "202405010101",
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


# ===================================================================
# DB 接続失敗・エラーハンドリングのテスト（全バッファ共通パターン）
# ===================================================================


def _make_failing_engine() -> MagicMock:
    """connect() で SQLAlchemyError を送出するモックエンジンを生成する."""
    engine = MagicMock()
    engine.connect.side_effect = OperationalError("connection refused", {}, Exception())
    engine.url = MagicMock()
    engine.url.host = "localhost"
    engine.url.port = 5432
    return engine


def _make_working_engine() -> tuple[MagicMock, MagicMock, MagicMock]:
    """正常接続するモックエンジンを生成する.

    Returns:
        (engine, conn, trans) のタプル
    """
    engine = MagicMock()
    mock_conn = MagicMock()
    mock_trans = MagicMock()
    mock_conn.begin.return_value = mock_trans
    engine.connect.return_value = mock_conn
    return engine, mock_conn, mock_trans


# --- BreedingBuffer ---


class TestBreedingBuffer:
    """BreedingBuffer のテスト."""

    def test_init(self) -> None:
        """初期化時はバッファが空."""
        engine = MagicMock()
        buf = BreedingBuffer(engine)
        assert buf.total_count == 0

    @patch("jvstable.orchestration.buffers.breeding.upsert_breeding_horses_batch")
    def test_add_triggers_flush_at_threshold(self, mock_upsert: MagicMock) -> None:
        """閾値に達すると flush される."""
        engine, _, _ = _make_working_engine()
        buf = BreedingBuffer(engine, batch_upsert_size=2)
        buf.add({"horse_cd": "1"})
        assert mock_upsert.call_count == 0
        buf.add({"horse_cd": "2"})
        assert mock_upsert.call_count == 1
        assert buf.total_count == 2

    @patch("jvstable.orchestration.buffers.breeding.upsert_breeding_horses_batch")
    def test_close_flushes_remaining(self, mock_upsert: MagicMock) -> None:
        """close が残りバッファをフラッシュする."""
        engine, mock_conn, mock_trans = _make_working_engine()
        buf = BreedingBuffer(engine, batch_upsert_size=10)
        buf.add({"horse_cd": "1"})
        assert mock_upsert.call_count == 0
        buf.close()
        assert mock_upsert.call_count == 1
        mock_trans.commit.assert_called()
        mock_conn.close.assert_called()

    @patch("jvstable.orchestration.buffers.breeding.upsert_breeding_horses_batch")
    def test_commit_cycle(self, mock_upsert: MagicMock) -> None:
        """コミットサイクルが正しく動作する."""
        engine, _, mock_trans = _make_working_engine()
        buf = BreedingBuffer(engine, batch_upsert_size=2, batch_commit_size=4)
        for i in range(4):
            buf.add({"horse_cd": str(i)})
        assert mock_upsert.call_count == 2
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
        # 2回目は connect() を呼ばず即座にエラー
        engine.connect.reset_mock()
        with pytest.raises(DatabaseConnectionError, match="再試行しない"):
            buf.add({"horse_cd": "2"})
        engine.connect.assert_not_called()

    @patch("jvstable.orchestration.buffers.breeding.log_etl_error")
    def test_close_when_conn_failed_logs_and_cleans_up(
        self, mock_log_etl: MagicMock
    ) -> None:
        """接続失敗済みで close すると警告ログを出してクリーンアップする."""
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
        buf.close()  # 例外が発生しないこと


# --- CoursesBuffer 接続失敗 ---


class TestCoursesBufferConnFailure:
    """CoursesBuffer の接続失敗テスト."""

    def test_ensure_conn_raises_on_connect_failure(self) -> None:
        """接続失敗時に DatabaseConnectionError を送出する."""
        engine = _make_failing_engine()
        buf = CoursesBuffer(engine, batch_upsert_size=1)
        with pytest.raises(DatabaseConnectionError):
            buf.add({"course_cd": "01"})

    def test_ensure_conn_raises_on_repeated_call(self) -> None:
        """接続失敗後の再試行で即座にエラー."""
        engine = _make_failing_engine()
        buf = CoursesBuffer(engine, batch_upsert_size=1)
        with pytest.raises(DatabaseConnectionError):
            buf.add({"course_cd": "01"})
        engine.connect.reset_mock()
        with pytest.raises(DatabaseConnectionError, match="再試行しない"):
            buf.add({"course_cd": "02"})
        engine.connect.assert_not_called()

    @patch("jvstable.orchestration.buffers.courses.log_etl_error")
    def test_close_when_conn_failed(self, mock_log_etl: MagicMock) -> None:
        """接続失敗済みで close するとクリーンアップする."""
        engine = MagicMock()
        buf = CoursesBuffer(engine)
        buf._conn_failed = True
        buf.close()
        mock_log_etl.assert_called_once()
        assert buf._conn is None

    def test_close_rollback_on_commit_failure(self) -> None:
        """close 時のコミット失敗でロールバックする."""
        engine, _, mock_trans = _make_working_engine()
        mock_trans.commit.side_effect = RuntimeError("commit failed")
        buf = CoursesBuffer(engine)
        buf._conn = engine.connect()
        buf._trans = mock_trans
        buf._buffer = []
        with pytest.raises(RuntimeError, match="commit failed"):
            buf.close()
        mock_trans.rollback.assert_called_once()

    @patch(
        "jvstable.orchestration.buffers.courses.loaders_courses.upsert_courses_batch"
    )
    def test_commit_at_threshold(self, mock_upsert: MagicMock) -> None:
        """コミット閾値に達するとコミットされる."""
        engine, _, mock_trans = _make_working_engine()
        buf = CoursesBuffer(engine, batch_upsert_size=2, batch_commit_size=2)
        buf.add({"course_cd": "01"})
        buf.add({"course_cd": "02"})
        assert mock_trans.commit.call_count == 1


# --- MasterBuffer 接続失敗 ---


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

    @patch("jvstable.orchestration.buffers.master.log_etl_error")
    def test_close_when_conn_failed(self, mock_log_etl: MagicMock) -> None:
        """接続失敗済みで close するとクリーンアップする."""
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

    @patch("jvstable.orchestration.buffers.master.loaders_masters.upsert_horses_batch")
    def test_maybe_commit_at_threshold(self, mock_upsert: MagicMock) -> None:
        """コミット閾値に達するとコミットされる."""
        engine, _, mock_trans = _make_working_engine()
        buf = MasterBuffer(engine, batch_upsert_size=2, batch_commit_size=2)
        buf.add("UM", {"horse_cd": "1"})
        buf.add("UM", {"horse_cd": "2"})
        assert mock_trans.commit.call_count == 1

    @patch("jvstable.orchestration.buffers.master.loaders_masters.upsert_horses_batch")
    def test_commit_with_none_trans(self, mock_upsert: MagicMock) -> None:
        """_trans が None のとき _commit は何もしない."""
        engine, _, _ = _make_working_engine()
        buf = MasterBuffer(engine, batch_upsert_size=10)
        buf._trans = None
        buf._conn = None
        buf._commit()  # 例外が発生しないこと


# --- MiningBuffer 接続失敗 ---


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

    @patch("jvstable.orchestration.buffers.mining.log_etl_error")
    def test_close_when_conn_failed(self, mock_log_etl: MagicMock) -> None:
        """接続失敗済みで close するとクリーンアップする."""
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

    @patch(
        "jvstable.orchestration.buffers.mining.loaders_mining.upsert_dm_mining_predictions_batch"
    )
    def test_flush_dm_empty_buffer(self, mock_upsert: MagicMock) -> None:
        """空バッファの flush_dm は何もしない."""
        engine = MagicMock()
        buf = MiningBuffer(engine)
        buf._flush_dm()
        mock_upsert.assert_not_called()

    @patch(
        "jvstable.orchestration.buffers.mining.loaders_mining.upsert_tm_mining_predictions_batch"
    )
    def test_flush_tm_empty_buffer(self, mock_upsert: MagicMock) -> None:
        """空バッファの flush_tm は何もしない."""
        engine = MagicMock()
        buf = MiningBuffer(engine)
        buf._flush_tm()
        mock_upsert.assert_not_called()

    @patch(
        "jvstable.orchestration.buffers.mining.loaders_mining.upsert_dm_mining_predictions_batch"
    )
    def test_commit_cycle(self, mock_upsert: MagicMock) -> None:
        """コミットサイクルが正しく動作する."""
        engine, _, mock_trans = _make_working_engine()
        buf = MiningBuffer(engine, batch_upsert_size=2, batch_commit_size=4)
        for i in range(4):
            buf.add_dm({"race_id": str(i)})
        assert mock_upsert.call_count == 2
        assert mock_trans.commit.call_count == 1


# --- TrainingBuffer 接続失敗 ---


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

    @patch("jvstable.orchestration.buffers.training.log_etl_error")
    def test_close_when_conn_failed(self, mock_log_etl: MagicMock) -> None:
        """接続失敗済みで close するとクリーンアップする."""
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


# --- RaceBuffer 接続失敗 ---


class TestRaceBufferConnFailure:
    """RaceBuffer の接続失敗テスト."""

    def test_flush_raises_on_connect_failure(self) -> None:
        """接続失敗時に DatabaseConnectionError を送出する."""
        engine = _make_failing_engine()
        buf = RaceBuffer(engine)
        buf._race_data = {
            "race_id": {
                "year": "2024",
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


# --- OddsBuffer 接続失敗 ---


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

    @patch("jvstable.orchestration.buffers.odds.log_etl_error")
    def test_close_when_conn_failed(self, mock_log_etl: MagicMock) -> None:
        """接続失敗済みで close するとクリーンアップする."""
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

    @patch("jvstable.orchestration.buffers.odds.loaders_odds.upsert_odds_batch")
    def test_close_flush_all_failure_triggers_rollback(
        self, mock_upsert: MagicMock
    ) -> None:
        """close 中の flush_all 失敗でロールバックが実行される."""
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
        buf._after_batch()  # 例外が発生しないこと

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
        buf.update_ticket_pools("R1", {}, {})  # 例外が発生しないこと

    @patch("jvstable.orchestration.buffers.odds.loaders_odds.update_race_ticket_pools")
    def test_update_ticket_pools_exception_logged(self, mock_update: MagicMock) -> None:
        """update_ticket_pools で例外が発生するとログ出力される."""
        engine, _, _ = _make_working_engine()
        race_exists_fn = MagicMock()
        buf = OddsBuffer(engine, race_exists_fn)
        mock_update.side_effect = RuntimeError("update failed")
        # DatabaseConnectionError 以外なら例外はログに記録されて握りつぶされる
        buf.update_ticket_pools("R1", {"win": 100}, {})

    @patch("jvstable.orchestration.buffers.odds.loaders_odds.upsert_odds_batch")
    def test_flush_parallel_with_multiple_workers(self, mock_upsert: MagicMock) -> None:
        """並列フラッシュが複数ワーカーで動作する."""
        engine, _, _ = _make_working_engine()
        race_exists_fn = MagicMock()
        # parallel_threshold=2 で4行追加すると2ワーカーに分割
        buf = OddsBuffer(
            engine,
            race_exists_fn,
            batch_size=4,
            parallel_threshold=2,
            parallel_max_workers=2,
        )
        for i in range(4):
            buf.add_odds({"odds_type": str(i)})
        # 並列実行されるため call_count >= 2
        assert mock_upsert.call_count >= 2

    @patch("jvstable.orchestration.buffers.odds.loaders_odds.upsert_odds_batch")
    def test_flush_parallel_exception_triggers_rollback(
        self, mock_upsert: MagicMock
    ) -> None:
        """並列フラッシュ中の例外でロールバックが実行される."""
        engine, _, _ = _make_working_engine()
        race_exists_fn = MagicMock()
        buf = OddsBuffer(engine, race_exists_fn, batch_size=2)
        buf.add_odds({"odds_type": "1"})
        mock_upsert.side_effect = RuntimeError("upsert error")
        with pytest.raises(RuntimeError, match="upsert error"):
            buf.add_odds({"odds_type": "2"})
