"""orchestration.loaders の単体テスト（ダンプモード対応）."""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock

from pytest_mock import MockerFixture

from jvstable.orchestration.phase_loaders._config import ExecutionContext, LoadConfig
from jvstable.orchestration.phase_loaders.masters import load_masters_phase
from jvstable.orchestration.phase_loaders.mining import load_mining_phase
from jvstable.orchestration.phase_loaders.odds import load_odds_phase
from jvstable.orchestration.phase_loaders.races import load_races_phase
from tests.helpers import make_dump_result


def test_load_masters_phase_no_data_returns_metrics(mocker: MockerFixture) -> None:
    """DIFF/DIFN ともにデータなしのときメトリクス辞書を返す."""
    engine = MagicMock()
    api = MagicMock()
    # dump_data がデータなし（read_count=0）を返す
    api.start_dump.return_value = make_dump_result(return_code=0, read_count=0)

    config = LoadConfig(
        engine=engine,
        api=api,
        start_date=date(2024, 1, 1),
        end_date=date(2024, 1, 31),
        phase="masters",
        fromtime="20231231000000",
        option=1,
    )
    started_at = 0.0

    mocker.patch(
        "jvstable.orchestration.phase_loaders.masters.load_progress",
        return_value={},
    )
    mocker.patch(
        "jvstable.orchestration.phase_loaders.masters.set_etl_watermark",
    )
    mocker.patch(
        "jvstable.orchestration.phase_loaders.masters.cleanup_dump",
    )
    mocker.patch(
        "jvstable.orchestration.phase_loaders.masters.mark_dump_loaded",
    )
    result = load_masters_phase(config, started_at)

    assert result is not None
    assert result["phase"] == "masters"
    assert result["event"] == "phase_metrics"
    # fromtime_masters 未設定のため MASTERS_FROMTIME（1986年）にフォールバック
    assert api.start_dump.call_count == 2
    calls = api.start_dump.call_args_list
    assert calls[0].kwargs["dataspec"] == "DIFF"
    assert calls[0].kwargs["fromtime"] == "19860101000000"
    assert calls[1].kwargs["dataspec"] == "DIFN"
    assert calls[1].kwargs["fromtime"] == "19860101000000"


def test_load_masters_phase_with_diff_data_calls_read_and_save(
    mocker: MockerFixture,
) -> None:
    """DIFF にデータがあるとき read_and_save_data が呼ばれる."""
    engine = MagicMock()
    api = MagicMock()
    # DIFF: データあり (read_count=2), DIFN: データなし (read_count=0)
    api.start_dump.side_effect = [
        make_dump_result(return_code=0, read_count=2, output_path="diff.jsonl"),
        make_dump_result(return_code=0, read_count=0),
    ]
    read_and_save = MagicMock()

    ctx = ExecutionContext(read_and_save_data=read_and_save)
    config = LoadConfig(
        engine=engine,
        api=api,
        start_date=date(2024, 1, 1),
        end_date=date(2024, 1, 31),
        phase="masters",
        fromtime="20231231000000",
        option=1,
        ctx=ctx,
    )
    started_at = 0.0

    mocker.patch(
        "jvstable.orchestration.phase_loaders.masters.load_progress",
        return_value={},
    )
    mocker.patch(
        "jvstable.orchestration.phase_loaders.masters.set_etl_watermark",
    )
    mocker.patch(
        "jvstable.orchestration.phase_loaders.masters.cleanup_dump",
    )
    mocker.patch(
        "jvstable.orchestration.phase_loaders.masters.mark_dump_loaded",
    )
    result = load_masters_phase(config, started_at)

    assert result is not None
    assert result["phase"] == "masters"
    read_and_save.assert_called_once()
    # ReadAndSaveOptions が位置引数として渡される
    options = read_and_save.call_args[0][0]
    assert options.phase == "masters"
    assert options.masters_format is None
    assert options.current_dataspec == "DIFF"
    assert options.dump_file == "diff.jsonl"


def test_load_masters_phase_updates_watermark(mocker: MockerFixture) -> None:
    """masters フェーズ完了時に etl_watermarks が更新される."""
    engine = MagicMock()
    api = MagicMock()
    api.start_dump.return_value = make_dump_result(return_code=0, read_count=0)

    config = LoadConfig(
        engine=engine,
        api=api,
        start_date=date(2024, 1, 1),
        end_date=date(2024, 1, 31),
        phase="masters",
        fromtime="20231231000000",
        option=1,
    )

    mocker.patch(
        "jvstable.orchestration.phase_loaders.masters.load_progress",
        return_value={},
    )
    mock_watermark = mocker.patch(
        "jvstable.orchestration.phase_loaders.masters.set_etl_watermark",
    )
    mocker.patch(
        "jvstable.orchestration.phase_loaders.masters.cleanup_dump",
    )
    mocker.patch(
        "jvstable.orchestration.phase_loaders.masters.mark_dump_loaded",
    )
    load_masters_phase(config, 0.0)

    mock_watermark.assert_called_once()
    args = mock_watermark.call_args[0]
    assert args[1] == "masters"  # phase


def test_load_masters_phase_uses_watermark_fromtime(mocker: MockerFixture) -> None:
    """fromtime_masters が設定されていれば dump_data の fromtime に使用される."""
    engine = MagicMock()
    api = MagicMock()
    api.start_dump.return_value = make_dump_result(return_code=0, read_count=0)

    config = LoadConfig(
        engine=engine,
        api=api,
        start_date=date(2024, 1, 1),
        end_date=date(2024, 1, 31),
        phase="masters",
        fromtime="20231231000000",
        fromtime_masters="20240501120000",
        option=1,
    )

    mocker.patch(
        "jvstable.orchestration.phase_loaders.masters.load_progress",
        return_value={},
    )
    mocker.patch(
        "jvstable.orchestration.phase_loaders.masters.set_etl_watermark",
    )
    mocker.patch(
        "jvstable.orchestration.phase_loaders.masters.cleanup_dump",
    )
    mocker.patch(
        "jvstable.orchestration.phase_loaders.masters.mark_dump_loaded",
    )
    load_masters_phase(config, 0.0)

    # watermark の fromtime が使われる（日付ベースの fromtime ではなく）
    calls = api.start_dump.call_args_list
    assert calls[0].kwargs["dataspec"] == "DIFF"
    assert calls[0].kwargs["fromtime"] == "20240501120000"
    assert calls[1].kwargs["dataspec"] == "DIFN"
    assert calls[1].kwargs["fromtime"] == "20240501120000"


def test_load_masters_phase_falls_back_to_1986(mocker: MockerFixture) -> None:
    """fromtime_masters が空のとき 1986 年からの全件取得にフォールバックする."""
    engine = MagicMock()
    api = MagicMock()
    api.start_dump.return_value = make_dump_result(return_code=0, read_count=0)

    config = LoadConfig(
        engine=engine,
        api=api,
        start_date=date(2024, 1, 1),
        end_date=date(2024, 1, 31),
        phase="masters",
        fromtime="20231231000000",
        fromtime_masters="",
        option=1,
    )

    mocker.patch(
        "jvstable.orchestration.phase_loaders.masters.load_progress",
        return_value={},
    )
    mocker.patch(
        "jvstable.orchestration.phase_loaders.masters.set_etl_watermark",
    )
    mocker.patch(
        "jvstable.orchestration.phase_loaders.masters.cleanup_dump",
    )
    mocker.patch(
        "jvstable.orchestration.phase_loaders.masters.mark_dump_loaded",
    )
    load_masters_phase(config, 0.0)

    # CLI の日付ベース fromtime ではなく、1986 年からの全件取得にフォールバック
    calls = api.start_dump.call_args_list
    assert calls[0].kwargs["dataspec"] == "DIFF"
    assert calls[0].kwargs["fromtime"] == "19860101000000"
    assert calls[1].kwargs["dataspec"] == "DIFN"
    assert calls[1].kwargs["fromtime"] == "19860101000000"


# --- races フェーズ ---


def test_load_races_phase_updates_watermark(mocker: MockerFixture) -> None:
    """races フェーズ完了時に etl_watermarks が更新される."""
    engine = MagicMock()
    api = MagicMock()

    config = LoadConfig(
        engine=engine,
        api=api,
        start_date=date(2024, 1, 1),
        end_date=date(2024, 1, 31),
        phase="races",
        fromtime="20231231000000",
        option=1,
    )

    mocker.patch(
        "jvstable.orchestration.phase_loaders.races.load_progress",
        return_value={},
    )
    mock_watermark = mocker.patch(
        "jvstable.orchestration.phase_loaders.races.set_etl_watermark",
    )
    load_races_phase(config, 0.0, readcount=0, downloadcount=0, lastfiletimestamp="")

    mock_watermark.assert_called_once()
    args = mock_watermark.call_args[0]
    assert args[1] == "races"  # phase


# --- odds フェーズ ---


def test_load_odds_phase_updates_watermark(mocker: MockerFixture) -> None:
    """odds フェーズ完了時に etl_watermarks が更新される."""
    engine = MagicMock()
    api = MagicMock()

    config = LoadConfig(
        engine=engine,
        api=api,
        start_date=date(2024, 1, 1),
        end_date=date(2024, 1, 31),
        phase="odds",
        fromtime="20231231000000",
        option=1,
    )

    mocker.patch(
        "jvstable.orchestration.phase_loaders.odds.load_progress",
        return_value={},
    )
    mock_watermark = mocker.patch(
        "jvstable.orchestration.phase_loaders.odds.set_etl_watermark",
    )
    mocker.patch(
        "jvstable.orchestration.phase_loaders.odds.flush_missing_race_id_summary",
    )
    load_odds_phase(config, 0.0, readcount=0, downloadcount=0, lastfiletimestamp="")

    mock_watermark.assert_called_once()
    args = mock_watermark.call_args[0]
    assert args[1] == "odds"  # phase


# --- mining フェーズ ---


def test_load_mining_phase_updates_watermark(mocker: MockerFixture) -> None:
    """mining フェーズ完了時に etl_watermarks が更新される."""
    engine = MagicMock()
    api = MagicMock()
    api.start_dump.return_value = make_dump_result(return_code=0, read_count=0)

    config = LoadConfig(
        engine=engine,
        api=api,
        start_date=date(2024, 1, 1),
        end_date=date(2024, 1, 31),
        phase="mining",
        fromtime="20231231000000",
        option=1,
    )

    mocker.patch(
        "jvstable.orchestration.phase_loaders.mining.load_progress",
        return_value={},
    )
    mock_watermark = mocker.patch(
        "jvstable.orchestration.phase_loaders.mining.set_etl_watermark",
    )
    mocker.patch(
        "jvstable.orchestration.phase_loaders.mining.cleanup_dump",
    )
    mocker.patch(
        "jvstable.orchestration.phase_loaders.mining.mark_dump_loaded",
    )
    mocker.patch(
        "jvstable.orchestration.phase_loaders.mining.flush_mining_missing",
    )
    load_mining_phase(config, 0.0)

    mock_watermark.assert_called_once()
    args = mock_watermark.call_args[0]
    assert args[1] == "mining"  # phase
