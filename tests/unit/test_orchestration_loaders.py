"""orchestration.loaders の単体テスト（ダンプモード対応）."""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock, patch

from jvstable.orchestration.phase_loaders._config import ExecutionContext, LoadConfig
from jvstable.orchestration.phase_loaders.masters import load_masters_phase
from jvstable.orchestration.phase_loaders.mining import load_mining_phase
from jvstable.orchestration.phase_loaders.odds import load_odds_phase
from jvstable.orchestration.phase_loaders.races import load_races_phase
from tests.helpers import make_dump_result


def test_load_masters_phase_no_data_returns_metrics() -> None:
    """DIFF/DIFN ともにデータなしのときメトリクス辞書を返す."""
    engine = MagicMock()
    api = MagicMock()
    # dump_data がデータなし（read_count=0）を返す
    api.dump_data.return_value = make_dump_result(return_code=0, read_count=0)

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

    with (
        patch(
            "jvstable.orchestration.phase_loaders.masters.load_progress",
            return_value={},
        ),
        patch(
            "jvstable.orchestration.phase_loaders.masters.set_etl_watermark",
        ),
        patch(
            "jvstable.orchestration.phase_loaders.masters.cleanup_dump",
        ),
    ):
        result = load_masters_phase(config, started_at)

    assert result is not None
    assert result["phase"] == "masters"
    assert result["event"] == "phase_metrics"
    # fromtime_masters 未設定のため MASTERS_FROMTIME（1986年）にフォールバック
    assert api.dump_data.call_count == 2
    calls = api.dump_data.call_args_list
    assert calls[0].kwargs["dataspec"] == "DIFF"
    assert calls[0].kwargs["fromtime"] == "19860101000000"
    assert calls[1].kwargs["dataspec"] == "DIFN"
    assert calls[1].kwargs["fromtime"] == "19860101000000"


def test_load_masters_phase_with_diff_data_calls_read_and_save() -> None:
    """DIFF にデータがあるとき read_and_save_data が呼ばれる."""
    engine = MagicMock()
    api = MagicMock()
    # DIFF: データあり (read_count=2), DIFN: データなし (read_count=0)
    api.dump_data.side_effect = [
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

    with (
        patch(
            "jvstable.orchestration.phase_loaders.masters.load_progress",
            return_value={},
        ),
        patch(
            "jvstable.orchestration.phase_loaders.masters.set_etl_watermark",
        ),
        patch(
            "jvstable.orchestration.phase_loaders.masters.cleanup_dump",
        ),
    ):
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


def test_load_masters_phase_updates_watermark() -> None:
    """masters フェーズ完了時に etl_watermarks が更新される."""
    engine = MagicMock()
    api = MagicMock()
    api.dump_data.return_value = make_dump_result(return_code=0, read_count=0)

    config = LoadConfig(
        engine=engine,
        api=api,
        start_date=date(2024, 1, 1),
        end_date=date(2024, 1, 31),
        phase="masters",
        fromtime="20231231000000",
        option=1,
    )

    with (
        patch(
            "jvstable.orchestration.phase_loaders.masters.load_progress",
            return_value={},
        ),
        patch(
            "jvstable.orchestration.phase_loaders.masters.set_etl_watermark",
        ) as mock_watermark,
        patch(
            "jvstable.orchestration.phase_loaders.masters.cleanup_dump",
        ),
    ):
        load_masters_phase(config, 0.0)

    mock_watermark.assert_called_once()
    args = mock_watermark.call_args[0]
    assert args[1] == "masters"  # phase


def test_load_masters_phase_uses_watermark_fromtime() -> None:
    """fromtime_masters が設定されていれば dump_data の fromtime に使用される."""
    engine = MagicMock()
    api = MagicMock()
    api.dump_data.return_value = make_dump_result(return_code=0, read_count=0)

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

    with (
        patch(
            "jvstable.orchestration.phase_loaders.masters.load_progress",
            return_value={},
        ),
        patch(
            "jvstable.orchestration.phase_loaders.masters.set_etl_watermark",
        ),
        patch(
            "jvstable.orchestration.phase_loaders.masters.cleanup_dump",
        ),
    ):
        load_masters_phase(config, 0.0)

    # watermark の fromtime が使われる（日付ベースの fromtime ではなく）
    calls = api.dump_data.call_args_list
    assert calls[0].kwargs["dataspec"] == "DIFF"
    assert calls[0].kwargs["fromtime"] == "20240501120000"
    assert calls[1].kwargs["dataspec"] == "DIFN"
    assert calls[1].kwargs["fromtime"] == "20240501120000"


def test_load_masters_phase_falls_back_to_1986() -> None:
    """fromtime_masters が空のとき 1986 年からの全件取得にフォールバックする."""
    engine = MagicMock()
    api = MagicMock()
    api.dump_data.return_value = make_dump_result(return_code=0, read_count=0)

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

    with (
        patch(
            "jvstable.orchestration.phase_loaders.masters.load_progress",
            return_value={},
        ),
        patch(
            "jvstable.orchestration.phase_loaders.masters.set_etl_watermark",
        ),
        patch(
            "jvstable.orchestration.phase_loaders.masters.cleanup_dump",
        ),
    ):
        load_masters_phase(config, 0.0)

    # CLI の日付ベース fromtime ではなく、1986 年からの全件取得にフォールバック
    calls = api.dump_data.call_args_list
    assert calls[0].kwargs["dataspec"] == "DIFF"
    assert calls[0].kwargs["fromtime"] == "19860101000000"
    assert calls[1].kwargs["dataspec"] == "DIFN"
    assert calls[1].kwargs["fromtime"] == "19860101000000"


# --- races フェーズ ---


def test_load_races_phase_updates_watermark() -> None:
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

    with (
        patch(
            "jvstable.orchestration.phase_loaders.races.load_progress",
            return_value={},
        ),
        patch(
            "jvstable.orchestration.phase_loaders.races.set_etl_watermark",
        ) as mock_watermark,
    ):
        load_races_phase(
            config, 0.0, readcount=0, downloadcount=0, lastfiletimestamp=""
        )

    mock_watermark.assert_called_once()
    args = mock_watermark.call_args[0]
    assert args[1] == "races"  # phase


# --- odds フェーズ ---


def test_load_odds_phase_updates_watermark() -> None:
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

    with (
        patch(
            "jvstable.orchestration.phase_loaders.odds.load_progress",
            return_value={},
        ),
        patch(
            "jvstable.orchestration.phase_loaders.odds.set_etl_watermark",
        ) as mock_watermark,
        patch(
            "jvstable.orchestration.phase_loaders.odds.flush_missing_race_id_summary",
        ),
    ):
        load_odds_phase(config, 0.0, readcount=0, downloadcount=0, lastfiletimestamp="")

    mock_watermark.assert_called_once()
    args = mock_watermark.call_args[0]
    assert args[1] == "odds"  # phase


# --- mining フェーズ ---


def test_load_mining_phase_updates_watermark() -> None:
    """mining フェーズ完了時に etl_watermarks が更新される."""
    engine = MagicMock()
    api = MagicMock()
    api.dump_data.return_value = make_dump_result(return_code=0, read_count=0)

    config = LoadConfig(
        engine=engine,
        api=api,
        start_date=date(2024, 1, 1),
        end_date=date(2024, 1, 31),
        phase="mining",
        fromtime="20231231000000",
        option=1,
    )

    with (
        patch(
            "jvstable.orchestration.phase_loaders.mining.load_progress",
            return_value={},
        ),
        patch(
            "jvstable.orchestration.phase_loaders.mining.set_etl_watermark",
        ) as mock_watermark,
        patch(
            "jvstable.orchestration.phase_loaders.mining.cleanup_dump",
        ),
        patch(
            "jvstable.orchestration.phase_loaders.mining.flush_mining_missing",
        ),
    ):
        load_mining_phase(config, 0.0)

    mock_watermark.assert_called_once()
    args = mock_watermark.call_args[0]
    assert args[1] == "mining"  # phase
