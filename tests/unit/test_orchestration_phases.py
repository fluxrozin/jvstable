"""orchestration.phases モジュールの単体テスト."""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock

import pytest
from pytest_mock import MockerFixture

from jvstable.orchestration.phases._context import PhaseContext
from jvstable.orchestration.phases._handlers import (
    _race_in_date_range,
    handle_courses_record,
    handle_master_record,
    handle_mining_record,
    handle_odds_record,
    handle_race_record,
    handle_training_record,
)


@pytest.fixture
def engine():
    """モックエンジン."""
    return MagicMock()


@pytest.fixture
def ctx_races(engine):
    """phase=races の PhaseContext."""
    return PhaseContext(engine=engine, phase="races")


@pytest.fixture
def ctx_masters(engine):
    """phase=masters の PhaseContext."""
    return PhaseContext(engine=engine, phase="masters")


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


# --- _race_in_date_range ---


def test_race_in_date_range_no_filter(ctx_races) -> None:
    """start_date/end_date が None のとき常に True."""
    assert _race_in_date_range(ctx_races, {"foo": 1}) is True
    assert _race_in_date_range(ctx_races, None) is True


def test_race_in_date_range_none_race_data(ctx_races) -> None:
    """race_data が None のとき True（フィルタしない）."""
    ctx_races.start_date = date(2022, 1, 1)
    ctx_races.end_date = date(2022, 12, 31)
    assert _race_in_date_range(ctx_races, None) is True


def test_race_in_date_range_in_range(ctx_races, mocker: MockerFixture) -> None:
    """期間内のレースは True."""
    ctx_races.start_date = date(2022, 6, 1)
    ctx_races.end_date = date(2022, 6, 30)
    race_data = {"race_id": {"year": "2022", "month": "06", "day": "15"}}
    m = mocker.patch(
        "jvstable.orchestration.phases._handlers.loaders_races.build_race_context"
    )
    m.return_value = ("x", "2022-06-15", None, None)
    assert _race_in_date_range(ctx_races, race_data) is True


def test_race_in_date_range_out_of_range(ctx_races, mocker: MockerFixture) -> None:
    """期間外のレースは False."""
    ctx_races.start_date = date(2022, 6, 1)
    ctx_races.end_date = date(2022, 6, 30)
    race_data = {}
    m = mocker.patch(
        "jvstable.orchestration.phases._handlers.loaders_races.build_race_context"
    )
    m.return_value = ("x", "2022-07-01", None, None)
    assert _race_in_date_range(ctx_races, race_data) is False


def test_race_in_date_range_build_context_returns_none(
    ctx_races, mocker: MockerFixture
) -> None:
    """build_race_context が None のとき True（フィルタしない）."""
    ctx_races.start_date = date(2022, 1, 1)
    ctx_races.end_date = date(2022, 12, 31)
    m = mocker.patch(
        "jvstable.orchestration.phases._handlers.loaders_races.build_race_context"
    )
    m.return_value = None
    assert _race_in_date_range(ctx_races, {}) is True


def test_race_in_date_range_invalid_date(ctx_races, mocker: MockerFixture) -> None:
    """日付パース失敗時は True（フィルタしない）."""
    ctx_races.start_date = date(2022, 1, 1)
    ctx_races.end_date = date(2022, 12, 31)
    m = mocker.patch(
        "jvstable.orchestration.phases._handlers.loaders_races.build_race_context"
    )
    m.return_value = ("x", "invalid", None, None)
    assert _race_in_date_range(ctx_races, {}) is True


# --- PhaseContext ---


def test_phase_context_ensure_race_buffer(ctx_races) -> None:
    """ensure_race_buffer は遅延初期化で RaceBuffer を返す."""
    buf = ctx_races.ensure_race_buffer()
    assert buf is not None
    assert ctx_races.race_buf is buf
    assert ctx_races.ensure_race_buffer() is buf


def test_phase_context_ensure_training_buffer(ctx_races) -> None:
    """ensure_training_buffer は遅延初期化で TrainingBuffer を返す."""
    buf = ctx_races.ensure_training_buffer()
    assert buf is not None
    assert ctx_races.ensure_training_buffer() is buf


def test_phase_context_ensure_courses_buffer(ctx_races) -> None:
    """ensure_courses_buffer は遅延初期化で CoursesBuffer を返す."""
    buf = ctx_races.ensure_courses_buffer()
    assert buf is not None
    assert ctx_races.ensure_courses_buffer() is buf


def test_phase_context_ensure_mining_buffer(ctx_mining) -> None:
    """ensure_mining_buffer は遅延初期化で MiningBuffer を返す."""
    buf = ctx_mining.ensure_mining_buffer()
    assert buf is not None
    assert ctx_mining.ensure_mining_buffer() is buf


def test_phase_context_ensure_master_buffer(ctx_masters) -> None:
    """ensure_master_buffer は遅延初期化で MasterBuffer を返す."""
    buf = ctx_masters.ensure_master_buffer()
    assert buf is not None
    assert ctx_masters.ensure_master_buffer() is buf


def test_phase_context_increment_record_count(ctx_races) -> None:
    """increment_record_count で record_count と record_count_by_spec が増える."""
    ctx_races.increment_record_count("RA")
    assert ctx_races.record_count == 1
    assert ctx_races.record_count_by_spec.get("RA") == 1
    ctx_races.increment_record_count("RA", count=2)
    assert ctx_races.record_count == 3
    assert ctx_races.record_count_by_spec.get("RA") == 3


def test_phase_context_add_parse_elapsed(ctx_races) -> None:
    """add_parse_elapsed で parse_elapsed_total が増える."""
    ctx_races.add_parse_elapsed(0.5)
    ctx_races.add_parse_elapsed(0.3)
    assert ctx_races.parse_elapsed_total == 0.8


def test_phase_context_add_db_elapsed(ctx_races) -> None:
    """add_db_elapsed で db_elapsed_total が増える."""
    ctx_races.add_db_elapsed(0.1)
    assert ctx_races.db_elapsed_total == 0.1


def test_phase_context_reset_file_counters(ctx_odds) -> None:
    """reset_file_counters でファイル内カウンタが 0 になる."""
    ctx_odds.odds_rows_in_file = 10
    ctx_odds.record_count_in_file = 5
    ctx_odds.reset_file_counters()
    assert ctx_odds.odds_rows_in_file == 0
    assert ctx_odds.record_count_in_file == 0


def test_phase_context_close_training_stream_none(ctx_races) -> None:
    """training_buf が None のとき close_training_stream は何もしない."""
    ctx_races.close_training_stream()
    assert ctx_races.training_buf is None


def test_phase_context_close_training_stream_with_buf(ctx_races) -> None:
    """close_training_stream でバッファがクローズされ None になる."""
    buf = MagicMock()
    ctx_races.training_buf = buf
    ctx_races.close_training_stream()
    buf.close.assert_called_once()
    assert ctx_races.training_buf is None


def test_phase_context_close_courses_stream(ctx_races) -> None:
    """close_courses_stream でバッファがクローズされる."""
    buf = MagicMock()
    ctx_races.courses_buf = buf
    ctx_races.close_courses_stream()
    buf.close.assert_called_once()
    assert ctx_races.courses_buf is None


def test_phase_context_close_mining_stream(ctx_mining) -> None:
    """close_mining_stream でバッファがクローズされる."""
    buf = MagicMock()
    ctx_mining.mining_buf = buf
    ctx_mining.close_mining_stream()
    buf.close.assert_called_once()
    assert ctx_mining.mining_buf is None


def test_phase_context_close_master_stream(ctx_masters) -> None:
    """close_master_stream でバッファがクローズされる."""
    buf = MagicMock()
    ctx_masters.master_buf = buf
    ctx_masters.close_master_stream()
    buf.close.assert_called_once()
    assert ctx_masters.master_buf is None


def test_phase_context_close_race_stream(ctx_races) -> None:
    """close_race_stream で race_buf がクローズされ db_elapsed_total に加算される."""
    buf = MagicMock()
    buf.db_elapsed_total = 1.5
    ctx_races.race_buf = buf
    ctx_races.close_race_stream()
    assert ctx_races.race_buf is None
    assert ctx_races.db_elapsed_total == 1.5
    buf.close.assert_called_once()


def test_phase_context_close_all_streams(ctx_races) -> None:
    """close_all_streams で全ストリームがクローズされる."""
    ctx_races.ensure_training_buffer()
    ctx_races.ensure_courses_buffer()
    ctx_races.close_all_streams()
    assert ctx_races.training_buf is None
    assert ctx_races.courses_buf is None
    assert ctx_races.race_buf is None


def test_phase_context_close_training_stream_reraises_on_close_failure(
    ctx_races,
) -> None:
    """close_training_stream: バッファ close が失敗したとき例外を再送出する."""
    buf = MagicMock()
    buf.close.side_effect = RuntimeError("close failed")
    ctx_races.training_buf = buf
    with pytest.raises(RuntimeError, match="close failed"):
        ctx_races.close_training_stream()
    assert ctx_races.training_buf is None


def test_phase_context_close_odds_stream_reraises_on_close_failure(ctx_odds) -> None:
    """close_odds_stream: バッファ close が失敗したとき例外を再送出する."""
    buf = MagicMock()
    buf.close.side_effect = RuntimeError("odds close failed")
    buf.db_elapsed_total = 0.0
    ctx_odds.odds_buf = buf
    with pytest.raises(RuntimeError, match="odds close failed"):
        ctx_odds.close_odds_stream()
    assert ctx_odds.odds_buf is None


# --- handle_master_record ---


def test_handle_master_record_invalid_spec(ctx_masters) -> None:
    """BR/BN/KS/CH/UM/RC 以外は False."""
    assert handle_master_record(ctx_masters, "RA", {}) is False
    assert handle_master_record(ctx_masters, "O1", {}) is False


def test_handle_master_record_phase_masters(ctx_masters, mocker: MockerFixture) -> None:
    """phase=masters のとき MasterBuffer に add する."""
    mock_buf = MagicMock()
    mocker.patch.object(ctx_masters, "ensure_master_buffer", return_value=mock_buf)
    assert handle_master_record(ctx_masters, "BR", {"breeder_cd": "123"}) is True
    mock_buf.add.assert_called_once_with("BR", {"breeder_cd": "123"})
    assert ctx_masters.record_count_by_spec.get("BR") == 1


def test_handle_master_record_phase_races_calls_upsert(
    ctx_races, mocker: MockerFixture
) -> None:
    """phase=races のとき個別 upsert が呼ばれる（BR）."""
    m = mocker.patch(
        "jvstable.orchestration.phases._handlers.loaders_masters.upsert_breeder"
    )
    assert handle_master_record(ctx_races, "BR", {"x": 1}) is True
    m.assert_called_once_with(ctx_races.engine, {"x": 1})


def test_handle_master_record_phase_races_bn_ks_ch_um(
    ctx_races, mocker: MockerFixture
) -> None:
    """phase=races で BN/KS/CH/UM はそれぞれの upsert を呼ぶ."""
    m = mocker.patch(
        "jvstable.orchestration.phases._handlers.loaders_masters.upsert_owner"
    )
    handle_master_record(ctx_races, "BN", {})
    m.assert_called_once()
    m = mocker.patch(
        "jvstable.orchestration.phases._handlers.loaders_masters.upsert_jockey"
    )
    handle_master_record(ctx_races, "KS", {})
    m.assert_called_once()
    m = mocker.patch(
        "jvstable.orchestration.phases._handlers.loaders_masters.upsert_trainer"
    )
    handle_master_record(ctx_races, "CH", {})
    m.assert_called_once()
    m = mocker.patch(
        "jvstable.orchestration.phases._handlers.loaders_masters.upsert_horse"
    )
    handle_master_record(ctx_races, "UM", {})
    m.assert_called_once()


# --- handle_race_record ---


def test_handle_race_record_invalid_spec(ctx_races) -> None:
    """RA/SE 以外は False."""
    assert handle_race_record(ctx_races, "O1", {}, b"") is False


def test_handle_race_record_ra_short_data(ctx_races, mocker: MockerFixture) -> None:
    """RA で data が 985 未満のとき warning ログは出るが処理は続行（buffer_race が呼ばれる）."""
    parsed = {"race_id": {"jyo_cd": "01"}}
    rbuf = MagicMock()
    rbuf.has_buffered_race = False
    rbuf.buffered_race_data = None
    rbuf.buffered_se_count = 0
    rbuf.current_race_id = ""
    mocker.patch.object(ctx_races, "ensure_race_buffer", return_value=rbuf)
    result = handle_race_record(ctx_races, "RA", parsed, b"x" * 100)
    assert result is True
    rbuf.buffer_race.assert_called_once_with(parsed)


def test_handle_race_record_ra_courses_filter_out(ctx_races) -> None:
    """RA で競馬場フィルタに引っかかると clear_buffer して False."""
    ctx_races.courses = ["02"]
    parsed = {"race_id": {"jyo_cd": "01"}}
    rbuf = ctx_races.ensure_race_buffer()
    rbuf.clear_buffer = MagicMock()
    result = handle_race_record(ctx_races, "RA", parsed, b"x" * 985)
    assert result is False
    rbuf.clear_buffer.assert_called_once()


def test_handle_race_record_se_no_race_id(ctx_races, mocker: MockerFixture) -> None:
    """SE で race_id が取れないと False."""
    mocker.patch(
        "jvstable.orchestration.phases._handlers.loaders_common.race_id_string_from_dict",
        return_value="",
    )
    assert handle_race_record(ctx_races, "SE", {}, b"") is False


def test_handle_race_record_se_same_race_id(ctx_races, mocker: MockerFixture) -> None:
    """SE で同じ race_id なら add_entry のみ."""
    rbuf = MagicMock()
    rbuf.current_race_id = "202206010101"
    rbuf.has_buffered_race = True
    rbuf.buffered_race_data = None
    rbuf.buffered_se_count = 0
    mocker.patch(
        "jvstable.orchestration.phases._handlers.loaders_common.race_id_string_from_dict",
        return_value="202206010101",
    )
    mocker.patch.object(ctx_races, "ensure_race_buffer", return_value=rbuf)
    parsed = {"race_id": {}}
    result = handle_race_record(ctx_races, "SE", parsed, b"")
    assert result is True
    rbuf.add_entry.assert_called_once_with(parsed)
    assert ctx_races.record_count_by_spec.get("SE") == 1


def test_handle_race_record_se_different_race_id_flush(
    ctx_races, mocker: MockerFixture
) -> None:
    """SE で別 race_id ならフラッシュしてから buffer_race + add_entry."""
    rbuf = MagicMock()
    rbuf.current_race_id = "202206010101"
    rbuf.has_buffered_race = True
    rbuf.buffered_race_data = {}
    rbuf.buffered_se_count = 5
    mocker.patch(
        "jvstable.orchestration.phases._handlers.loaders_common.race_id_string_from_dict",
        return_value="202206010102",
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
    rbuf.flush.assert_called_once()
    rbuf.buffer_race.assert_called_once()
    rbuf.add_entry.assert_called_once_with(parsed)


# --- handle_training_record ---


def test_handle_training_record_invalid_spec(ctx_races) -> None:
    """HC/WC 以外は False."""
    assert handle_training_record(ctx_races, "RA", {}) is False


def test_handle_training_record_hc(ctx_races) -> None:
    """HC はデータ量が莫大なため常にスキップ（False）."""
    assert handle_training_record(ctx_races, "HC", {"horse_cd": "1"}) is False


def test_handle_training_record_wc(ctx_races) -> None:
    """WC はデータ量が莫大なため常にスキップ（False）."""
    assert handle_training_record(ctx_races, "WC", {}) is False


# --- handle_courses_record ---


def test_handle_courses_record_invalid_spec(ctx_races) -> None:
    """CS 以外は False."""
    assert handle_courses_record(ctx_races, "RA", {}) is False


def test_handle_courses_record_phase_races(ctx_races, mocker: MockerFixture) -> None:
    """phase=races のとき CoursesBuffer に add."""
    mock_buf = MagicMock()
    mocker.patch.object(ctx_races, "ensure_courses_buffer", return_value=mock_buf)
    assert handle_courses_record(ctx_races, "CS", {"course_cd": "01"}) is True
    mock_buf.add.assert_called_once_with({"course_cd": "01"})
    assert ctx_races.record_count_by_spec.get("CS") == 1


def test_handle_courses_record_phase_not_races(engine, mocker: MockerFixture) -> None:
    """phase が races でないときは upsert_course を直接呼ぶ."""
    ctx = PhaseContext(engine=engine, phase="masters")
    m = mocker.patch("jvstable.orchestration.phases._handlers.upsert_course")
    assert handle_courses_record(ctx, "CS", {"x": 1}) is True
    m.assert_called_once_with(engine, {"x": 1})


# --- handle_mining_record ---


def test_handle_mining_record_invalid_spec(ctx_mining) -> None:
    """DM/TM 以外は False."""
    assert handle_mining_record(ctx_mining, "RA", {}) is False


def test_handle_mining_record_phase_not_races_or_mining(engine) -> None:
    """phase が races/mining でないときは False."""
    ctx = PhaseContext(engine=engine, phase="masters")
    assert handle_mining_record(ctx, "DM", {"entries": [{}]}) is False


def test_handle_mining_record_dm_empty_entries(ctx_mining) -> None:
    """DM で entries が空でも True（カウントのみ）."""
    assert handle_mining_record(ctx_mining, "DM", {}) is True
    assert ctx_mining.record_count_by_spec.get("DM") == 1
    assert ctx_mining.mining_buf is None


def test_handle_mining_record_dm_with_entries(
    ctx_mining, mocker: MockerFixture
) -> None:
    """DM で entries があると MiningBuffer.extend_dm が呼ばれる."""
    mock_buf = MagicMock()
    entries = [{"race_id": "1", "horse_number": 1}]
    mocker.patch.object(ctx_mining, "ensure_mining_buffer", return_value=mock_buf)
    assert handle_mining_record(ctx_mining, "DM", {"entries": entries}) is True
    mock_buf.extend_dm.assert_called_once_with(entries)
    assert ctx_mining.record_count_by_spec.get("DM") == 1


def test_handle_mining_record_tm_with_entries(
    ctx_mining, mocker: MockerFixture
) -> None:
    """TM で entries があると MiningBuffer.extend_tm が呼ばれる."""
    mock_buf = MagicMock()
    entries = [{"race_id": "1"}]
    mocker.patch.object(ctx_mining, "ensure_mining_buffer", return_value=mock_buf)
    assert handle_mining_record(ctx_mining, "TM", {"entries": entries}) is True
    mock_buf.extend_tm.assert_called_once_with(entries)


# --- handle_odds_record ---


def test_handle_odds_record_invalid_spec(ctx_odds, mocker: MockerFixture) -> None:
    """O1〜O4/HR/H1 以外は False."""
    mock_buf = MagicMock()
    mocker.patch.object(ctx_odds, "ensure_odds_buffer", return_value=mock_buf)
    result = handle_odds_record(ctx_odds, "RA", {})
    assert result is False


def test_handle_odds_record_o1_append_only(ctx_odds, mocker: MockerFixture) -> None:
    """O1 で OddsBuffer.add_odds / add_timeseries が呼び出される."""
    mock_buf = MagicMock()
    parsed = {
        "data_kbn": "1",
        "rows": [
            {
                "odds_type": "win",
                "race_date": "2022-01-01",
                "announcement_time": "1200",
            },
            {"odds_type": "place", "race_date": "2022-01-01"},
        ],
    }
    mocker.patch.object(ctx_odds, "ensure_odds_buffer", return_value=mock_buf)
    result = handle_odds_record(ctx_odds, "O1", parsed)
    assert result is True
    # 2行とも add_odds が呼ばれる
    assert mock_buf.add_odds.call_count == 2
    # win タイプで race_date/announcement_time がある行だけ add_timeseries が呼ばれる
    assert mock_buf.add_timeseries.call_count == 1
    assert ctx_odds.odds_rows_in_file == 2
    assert ctx_odds.odds_win_history_rows_in_file == 1
    # data_kbn がレコードレベルから行に伝搬されている
    ts_row = mock_buf.add_timeseries.call_args[0][0]
    assert ts_row["data_kbn"] == "1"


def test_handle_odds_record_o2_o3_o4(ctx_odds, mocker: MockerFixture) -> None:
    """O2/O3/O4 で OddsBuffer.add_odds が呼び出される."""
    mock_buf = MagicMock()
    parsed = {"rows": [{"race_id": "1"}, {"race_id": "2"}]}
    mocker.patch.object(ctx_odds, "ensure_odds_buffer", return_value=mock_buf)
    result = handle_odds_record(ctx_odds, "O2", parsed)
    assert result is True
    assert mock_buf.add_odds.call_count == 2
    assert ctx_odds.odds_rows_in_file == 2


def test_handle_odds_record_hr(ctx_odds, mocker: MockerFixture) -> None:
    """HR で OddsBuffer.add_payout が呼び出される."""
    mock_buf = MagicMock()
    parsed = {"rows": [{"race_id": "1"}, {"race_id": "2"}]}
    mocker.patch.object(ctx_odds, "ensure_odds_buffer", return_value=mock_buf)
    result = handle_odds_record(ctx_odds, "HR", parsed)
    assert result is True
    assert mock_buf.add_payout.call_count == 2
    assert ctx_odds.payout_rows_in_file == 2


def test_handle_odds_record_h1(ctx_odds, mocker: MockerFixture) -> None:
    """H1 で OddsBuffer.update_ticket_pools が呼び出される."""
    mock_buf = MagicMock()
    parsed = {
        "race_id": "202506010101",
        "totals": {"win": 100, "place": 200},
        "refunds": {"win": 0, "place": 0},
    }
    mocker.patch.object(ctx_odds, "ensure_odds_buffer", return_value=mock_buf)
    result = handle_odds_record(ctx_odds, "H1", parsed)
    assert result is True
    mock_buf.update_ticket_pools.assert_called_once_with(
        "202506010101",
        {"win": 100, "place": 200},
        {"win": 0, "place": 0},
    )
