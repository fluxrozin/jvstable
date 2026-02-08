"""orchestration.loaders の単体テスト."""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock, patch

from jvstable.orchestration.phase_loaders._config import ExecutionContext, LoadConfig
from jvstable.orchestration.phase_loaders.masters import load_masters_phase


def test_load_masters_phase_no_data_returns_metrics() -> None:
    """DIFF/DIFN ともにデータなしのときメトリクス辞書を返す."""
    engine = MagicMock()
    api = MagicMock()
    api.jv_open.return_value = (0, 0, 0, "")
    api.jv_close.return_value = None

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
    ):
        result = load_masters_phase(config, started_at)

    assert result is not None
    assert result["phase"] == "masters"
    assert result["event"] == "phase_metrics"
    # fromtime_masters 未設定のため MASTERS_FROMTIME（1986年）にフォールバック
    api.jv_open.assert_any_call(
        dataspec="DIFF",
        fromtime="19860101000000",
        option=1,
    )
    api.jv_open.assert_any_call(
        dataspec="DIFN",
        fromtime="19860101000000",
        option=1,
    )
    assert api.jv_close.call_count >= 1


def test_load_masters_phase_with_diff_data_calls_read_and_save() -> None:
    """DIFF にデータがあるとき read_and_save_data が呼ばれる."""
    engine = MagicMock()
    api = MagicMock()
    api.jv_open.side_effect = [
        (0, 2, 0, ""),
        (0, 0, 0, ""),
    ]
    api.jv_close.return_value = None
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
    ):
        result = load_masters_phase(config, started_at)

    assert result is not None
    assert result["phase"] == "masters"
    read_and_save.assert_called_once()
    # ReadAndSaveOptions が位置引数として渡される
    options = read_and_save.call_args[0][0]
    assert options.phase == "masters"
    assert options.masters_format == "old"
    assert options.current_dataspec == "DIFF"


def test_load_masters_phase_updates_watermark() -> None:
    """masters フェーズ完了時に etl_watermarks が更新される."""
    engine = MagicMock()
    api = MagicMock()
    api.jv_open.return_value = (0, 0, 0, "")
    api.jv_close.return_value = None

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
    ):
        load_masters_phase(config, 0.0)

    mock_watermark.assert_called_once()
    args = mock_watermark.call_args[0]
    assert args[1] == "masters"  # phase


def test_load_masters_phase_uses_watermark_fromtime() -> None:
    """fromtime_masters が設定されていれば JVOpen の fromtime に使用される."""
    engine = MagicMock()
    api = MagicMock()
    api.jv_open.return_value = (0, 0, 0, "")
    api.jv_close.return_value = None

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
    ):
        load_masters_phase(config, 0.0)

    # watermark の fromtime が使われる（日付ベースの fromtime ではなく）
    api.jv_open.assert_any_call(
        dataspec="DIFF",
        fromtime="20240501120000",
        option=1,
    )
    api.jv_open.assert_any_call(
        dataspec="DIFN",
        fromtime="20240501120000",
        option=1,
    )


def test_load_masters_phase_falls_back_to_1986() -> None:
    """fromtime_masters が空のとき 1986 年からの全件取得にフォールバックする."""
    engine = MagicMock()
    api = MagicMock()
    api.jv_open.return_value = (0, 0, 0, "")
    api.jv_close.return_value = None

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
    ):
        load_masters_phase(config, 0.0)

    # CLI の日付ベース fromtime ではなく、1986 年からの全件取得にフォールバック
    api.jv_open.assert_any_call(
        dataspec="DIFF",
        fromtime="19860101000000",
        option=1,
    )
    api.jv_open.assert_any_call(
        dataspec="DIFN",
        fromtime="19860101000000",
        option=1,
    )
