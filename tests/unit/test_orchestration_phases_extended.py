"""orchestration.phases モジュールの拡張テスト.

未カバーのエラーハンドリング・エッジケースをテストする。
"""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock

import pytest
from pytest_mock import MockerFixture

from jvstable.orchestration.phases._context import PhaseContext
from jvstable.orchestration.phases._handlers import (
    handle_breeding_record,
    handle_jg_record,
    handle_odds_record,
    handle_race_record,
    handle_schedule_record,
)


@pytest.fixture
def engine():
    """モックエンジン（begin() コンテキストマネージャ対応）."""
    eng = MagicMock()
    mock_conn = MagicMock()
    eng.begin.return_value.__enter__ = MagicMock(return_value=mock_conn)
    eng.begin.return_value.__exit__ = MagicMock(return_value=False)
    return eng


@pytest.fixture
def ctx_pedigree(engine):
    """phase=pedigree の PhaseContext."""
    return PhaseContext(engine=engine, phase="pedigree")


@pytest.fixture
def ctx_races(engine):
    """phase=races の PhaseContext."""
    return PhaseContext(engine=engine, phase="races")


@pytest.fixture
def ctx_odds(engine):
    """phase=odds の PhaseContext."""
    ctx = PhaseContext(engine=engine, phase="odds")
    ctx.race_exists_cached = MagicMock(return_value=True)
    return ctx


@pytest.fixture
def ctx_mining(engine):
    """phase=mining の PhaseContext."""
    return PhaseContext(engine=engine, phase="mining")


# --- PhaseContext ensure_breeding_buffer ---


class TestPhaseContextEnsureBreedingBuffer:
    """ensure_breeding_buffer のテスト."""

    def test_lazy_init(self, ctx_pedigree) -> None:
        """遅延初期化で BreedingBuffer を返す."""
        buf = ctx_pedigree.ensure_breeding_buffer()
        assert buf is not None
        assert ctx_pedigree.breeding_buf is buf
        # 2回目は同一インスタンス
        assert ctx_pedigree.ensure_breeding_buffer() is buf


class TestPhaseContextEnsureOddsBuffer:
    """ensure_odds_buffer のテスト."""

    def test_lazy_init(self, ctx_odds) -> None:
        """遅延初期化で OddsBuffer を返す."""
        buf = ctx_odds.ensure_odds_buffer()
        assert buf is not None
        assert ctx_odds.odds_buf is buf

    def test_raises_without_race_exists_cached(self, engine) -> None:
        """race_exists_cached が未設定のとき ValueError."""
        ctx = PhaseContext(engine=engine, phase="odds")
        with pytest.raises(ValueError, match="race_exists_cached"):
            ctx.ensure_odds_buffer()


# --- PhaseContext close stream error handling ---


class TestPhaseContextCloseStreamErrors:
    """各 close_*_stream のエラーハンドリングテスト."""

    def test_close_courses_stream_reraises(self, ctx_races) -> None:
        """close_courses_stream: バッファ close 失敗で例外再送出."""
        buf = MagicMock()
        buf.close.side_effect = RuntimeError("courses close error")
        ctx_races.courses_buf = buf
        with pytest.raises(RuntimeError, match="courses close error"):
            ctx_races.close_courses_stream()
        assert ctx_races.courses_buf is None

    def test_close_mining_stream_reraises(self, ctx_mining) -> None:
        """close_mining_stream: バッファ close 失敗で例外再送出."""
        buf = MagicMock()
        buf.close.side_effect = RuntimeError("mining close error")
        ctx_mining.mining_buf = buf
        with pytest.raises(RuntimeError, match="mining close error"):
            ctx_mining.close_mining_stream()
        assert ctx_mining.mining_buf is None

    def test_close_master_stream_reraises(self, engine) -> None:
        """close_master_stream: バッファ close 失敗で例外再送出."""
        ctx = PhaseContext(engine=engine, phase="masters")
        buf = MagicMock()
        buf.close.side_effect = RuntimeError("master close error")
        ctx.master_buf = buf
        with pytest.raises(RuntimeError, match="master close error"):
            ctx.close_master_stream()
        assert ctx.master_buf is None

    def test_close_breeding_stream_reraises(self, ctx_pedigree) -> None:
        """close_breeding_stream: バッファ close 失敗で例外再送出."""
        buf = MagicMock()
        buf.close.side_effect = RuntimeError("breeding close error")
        ctx_pedigree.breeding_buf = buf
        with pytest.raises(RuntimeError, match="breeding close error"):
            ctx_pedigree.close_breeding_stream()
        assert ctx_pedigree.breeding_buf is None

    def test_close_race_stream_reraises(self, ctx_races) -> None:
        """close_race_stream: バッファ close 失敗で例外再送出."""
        buf = MagicMock()
        buf.close.side_effect = RuntimeError("race close error")
        buf.db_elapsed_total = 0.0
        ctx_races.race_buf = buf
        with pytest.raises(RuntimeError, match="race close error"):
            ctx_races.close_race_stream()
        assert ctx_races.race_buf is None


class TestPhaseContextCloseAllStreamsError:
    """close_all_streams のエラーハンドリングテスト."""

    def test_first_error_is_reraised(self, ctx_races) -> None:
        """複数ストリームで最初のエラーが再送出される."""
        training_buf = MagicMock()
        training_buf.close.side_effect = RuntimeError("first error")
        courses_buf = MagicMock()
        ctx_races.training_buf = training_buf
        ctx_races.courses_buf = courses_buf
        with pytest.raises(RuntimeError, match="first error"):
            ctx_races.close_all_streams()
        # 後続のストリームもクローズされていること
        assert ctx_races.training_buf is None
        assert ctx_races.courses_buf is None

    def test_multiple_errors_first_wins(self, ctx_races) -> None:
        """複数ストリームでエラーが発生しても最初のエラーが再送出される."""
        training_buf = MagicMock()
        training_buf.close.side_effect = RuntimeError("training error")
        courses_buf = MagicMock()
        courses_buf.close.side_effect = RuntimeError("courses error")
        ctx_races.training_buf = training_buf
        ctx_races.courses_buf = courses_buf
        with pytest.raises(RuntimeError, match="training error"):
            ctx_races.close_all_streams()


# --- PhaseContext finalize ---


class TestPhaseContextFinalize:
    """finalize のテスト."""

    def test_finalize_mining_phase(self, ctx_mining) -> None:
        """phase=mining で finalize するとマイニングストリームがクローズされる."""
        buf = MagicMock()
        ctx_mining.mining_buf = buf
        ctx_mining.finalize()
        buf.close.assert_called_once()

    def test_finalize_odds_phase_with_mining_buf(self, ctx_odds) -> None:
        """phase=odds で mining_buf がある場合もクローズされる."""
        mining_buf = MagicMock()
        ctx_odds.mining_buf = mining_buf
        ctx_odds.finalize()
        mining_buf.close.assert_called_once()


# --- handle_breeding_record ---


class TestHandleBreedingRecord:
    """handle_breeding_record のテスト."""

    def test_invalid_spec(self, ctx_pedigree) -> None:
        """HN 以外は False."""
        assert handle_breeding_record(ctx_pedigree, "RA", {}) is False

    def test_wrong_phase(self, ctx_races) -> None:
        """phase が pedigree でないとき False."""
        assert handle_breeding_record(ctx_races, "HN", {"horse_cd": "1"}) is False

    def test_valid_hn_record(self, ctx_pedigree, mocker: MockerFixture) -> None:
        """HN レコードが BreedingBuffer に追加される."""
        mock_buf = MagicMock()
        mocker.patch.object(
            ctx_pedigree, "ensure_breeding_buffer", return_value=mock_buf
        )
        result = handle_breeding_record(ctx_pedigree, "HN", {"horse_cd": "1"})
        assert result is True
        mock_buf.add.assert_called_once_with({"horse_cd": "1"})
        assert ctx_pedigree.record_count_by_spec.get("HN") == 1


# --- handle_jg_record ---


class TestHandleJgRecord:
    """handle_jg_record のテスト."""

    def test_invalid_spec(self, ctx_races) -> None:
        """JG 以外は False."""
        assert handle_jg_record(ctx_races, "RA", {}) is False

    def test_jg_no_race_id(self, ctx_races) -> None:
        """JG で race_id が空のとき False."""
        result = handle_jg_record(ctx_races, "JG", {"race_id": "", "horse_cd": ""})
        assert result is False

    def test_jg_with_valid_data(self, ctx_races) -> None:
        """JG で有効なデータがバッファに追加される."""
        parsed = {
            "race_id": "202406010101",
            "horse_cd": "1234567890",
            "entry_status": "2",  # 除外を示す値
        }
        result = handle_jg_record(ctx_races, "JG", parsed)
        assert result is True
        assert ctx_races.record_count_by_spec.get("JG") == 1
        assert len(ctx_races._jg_updates) == 1
        assert ctx_races._jg_updates[0] == ("202406010101", "1234567890", "2")

    def test_jg_without_entry_status(self, ctx_races) -> None:
        """JG で entry_status が None のとき True（バッファには追加されない）."""
        parsed = {
            "race_id": "202406010101",
            "horse_cd": "1234567890",
            "entry_status": None,
        }
        result = handle_jg_record(ctx_races, "JG", parsed)
        assert result is True
        assert len(ctx_races._jg_updates) == 0


# --- handle_schedule_record ---


class TestHandleScheduleRecord:
    """handle_schedule_record のテスト."""

    def test_invalid_spec(self, ctx_races) -> None:
        """YS 以外は False."""
        assert handle_schedule_record(ctx_races, "RA", {}) is False

    def test_valid_ys_record(self, ctx_races, mocker: MockerFixture) -> None:
        """YS レコードが YS バッファに追加される."""
        mock_buffer = mocker.patch.object(ctx_races, "buffer_ys_record")
        parsed = {"schedule": "data"}
        result = handle_schedule_record(ctx_races, "YS", parsed)
        assert result is True
        mock_buffer.assert_called_once_with(parsed)
        assert ctx_races.record_count_by_spec.get("YS") == 1


# --- handle_odds_record edge cases ---


class TestHandleOddsRecordEdgeCases:
    """handle_odds_record のエッジケーステスト."""

    def test_unknown_odds_spec(self, ctx_odds, mocker: MockerFixture) -> None:
        """未対応のオッズ種別は False."""
        mock_buf = MagicMock()
        mocker.patch.object(ctx_odds, "ensure_odds_buffer", return_value=mock_buf)
        result = handle_odds_record(ctx_odds, "XX", {})
        assert result is False

    def test_h6_spec(self, ctx_odds, mocker: MockerFixture) -> None:
        """H6 で update_ticket_pools が呼ばれる."""
        mock_buf = MagicMock()
        parsed = {
            "race_id": "202506010101",
            "totals": {"win": 100},
            "refunds": {},
        }
        mocker.patch.object(ctx_odds, "ensure_odds_buffer", return_value=mock_buf)
        result = handle_odds_record(ctx_odds, "H6", parsed)
        assert result is True
        mock_buf.update_ticket_pools.assert_called_once()


# --- handle_race_record edge cases ---


class TestHandleRaceRecordEdgeCases:
    """handle_race_record のエッジケーステスト."""

    def test_ra_out_of_date_range_clears_buffer(
        self, ctx_races, mocker: MockerFixture
    ) -> None:
        """前のレースが期間外のとき clear_buffer されて新しい RA が buffer される."""
        ctx_races.start_date = date(2024, 1, 1)
        ctx_races.end_date = date(2024, 1, 31)
        parsed = {"race_id": {"jyo_cd": "01"}}
        rbuf = MagicMock()
        # 前のレースがバッファされている状態
        rbuf.has_buffered_race = True
        rbuf.buffered_race_data = {"race_id": {"year": "2023"}}
        rbuf.buffered_se_count = 3
        rbuf.current_race_id = "202306010101"
        mocker.patch.object(ctx_races, "ensure_race_buffer", return_value=rbuf)
        mocker.patch(
            "jvstable.orchestration.phases._handlers._race_in_date_range",
            return_value=False,
        )
        result = handle_race_record(ctx_races, "RA", parsed, b"x" * 985)
        # 前のレースが期間外なので clear_buffer → 新しい RA は buffer_race される
        assert result is True
        rbuf.clear_buffer.assert_called_once()
        rbuf.buffer_race.assert_called_once_with(parsed)

    def test_se_without_buffered_race(self, ctx_races, mocker: MockerFixture) -> None:
        """SE でバッファにレースがない場合 minimal_race_data_from_se で初期化する."""
        rbuf = MagicMock()
        rbuf.current_race_id = None
        rbuf.has_buffered_race = False
        rbuf.buffered_race_data = None
        rbuf.buffered_se_count = 0
        mocker.patch(
            "jvstable.orchestration.phases._handlers.loaders_common.race_id_string_from_dict",
            return_value="202406010101",
        )
        mocker.patch(
            "jvstable.orchestration.phases._handlers.loaders_races.minimal_race_data_from_se",
            return_value={"race_id": {}},
        )
        mocker.patch(
            "jvstable.orchestration.phases._handlers._race_in_date_range",
            return_value=True,
        )
        mocker.patch.object(ctx_races, "ensure_race_buffer", return_value=rbuf)
        parsed = {"race_id": {}}
        result = handle_race_record(ctx_races, "SE", parsed, b"")
        assert result is True
        rbuf.buffer_race.assert_called_once()
        rbuf.add_entry.assert_called_once()
