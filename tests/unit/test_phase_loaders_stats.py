"""orchestration.phase_loaders.stats の単体テスト.

_dump_stats_stream() および load_stats_phase() のテストを行う。
"""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock, patch

from jvstable.orchestration.phase_loaders._config import LoadConfig
from jvstable.orchestration.phase_loaders.stats import (
    STATS_FROMTIME,
    _dump_stats_stream,
    load_stats_phase,
)


def _make_config(
    *,
    start_date: date = date(2025, 1, 1),
    end_date: date = date(2025, 12, 31),
    use_setup: bool = False,
    fromtime_stats: str | None = None,
    read_and_save_data: MagicMock | None = None,
) -> LoadConfig:
    """テスト用の LoadConfig を作成する."""
    from jvstable.orchestration.phase_loaders._config import ExecutionContext

    api = MagicMock()
    engine = MagicMock()
    ctx = ExecutionContext(read_and_save_data=read_and_save_data)
    config = LoadConfig(
        api=api,
        engine=engine,
        start_date=start_date,
        end_date=end_date,
        phase="stats",
        use_setup=use_setup,
        fromtime_stats=fromtime_stats or "",
        courses=None,
        ctx=ctx,
    )
    return config


# ------------------------------------------------------------------
# _dump_stats_stream
# ------------------------------------------------------------------


class TestDumpStatsStream:
    """_dump_stats_stream() のテスト."""

    @patch("jvstable.orchestration.phase_loaders.stats.load_progress")
    @patch("jvstable.orchestration.phase_loaders.stats.is_dump_complete")
    @patch("jvstable.orchestration.phase_loaders.stats.result_from_dump_file")
    def test_reuses_existing_complete_dump(
        self,
        mock_result: MagicMock,
        mock_complete: MagicMock,
        mock_progress: MagicMock,
    ) -> None:
        mock_progress.return_value = {"test_key": {"dump_file": "/path/to/dump.jsonl"}}
        mock_complete.return_value = True
        mock_result.return_value = MagicMock(return_code=0, read_count=100)

        config = _make_config()
        result = _dump_stats_stream(
            config,
            "SNAP",
            "20250101000000",
            "SNAP_stats",
            option=1,
            progress_key="test_key",
            dump_file_key="dump_file",
        )
        assert result is not None
        assert result.read_count == 100

    @patch("jvstable.orchestration.phase_loaders.stats.cleanup_dump")
    @patch("jvstable.orchestration.phase_loaders.stats.load_progress")
    @patch("jvstable.orchestration.phase_loaders.stats.is_dump_complete")
    @patch("jvstable.orchestration.phase_loaders.stats.result_from_dump_file")
    def test_existing_dump_no_data(
        self,
        mock_result: MagicMock,
        mock_complete: MagicMock,
        mock_progress: MagicMock,
        mock_cleanup: MagicMock,
    ) -> None:
        mock_progress.return_value = {"test_key": {"dump_file": "/path/to/dump.jsonl"}}
        mock_complete.return_value = True
        mock_result.return_value = MagicMock(return_code=0, read_count=0)

        config = _make_config()
        result = _dump_stats_stream(
            config,
            "SNAP",
            "20250101000000",
            "SNAP_stats",
            option=1,
            progress_key="test_key",
            dump_file_key="dump_file",
        )
        assert result is None
        mock_cleanup.assert_called_once()

    @patch("jvstable.orchestration.phase_loaders.stats.save_progress_run")
    @patch("jvstable.orchestration.phase_loaders.stats.make_dump_path")
    @patch("jvstable.orchestration.phase_loaders.stats.load_progress")
    def test_new_dump_success(
        self,
        mock_progress: MagicMock,
        mock_dump_path: MagicMock,
        mock_save: MagicMock,
    ) -> None:
        mock_progress.return_value = {}
        mock_dump_path.return_value = "/tmp/dump.jsonl"
        config = _make_config()
        config.api.dump_data.return_value = MagicMock(
            return_code=0, read_count=50, output_path="/tmp/dump.jsonl"
        )

        result = _dump_stats_stream(
            config,
            "SNAP",
            "20250101000000",
            "SNAP_stats",
            option=1,
            progress_key="test_key",
            dump_file_key="dump_file",
        )
        assert result is not None
        assert result.read_count == 50
        mock_save.assert_called_once()

    @patch("jvstable.orchestration.phase_loaders.stats.cleanup_dump")
    @patch("jvstable.orchestration.phase_loaders.stats.make_dump_path")
    @patch("jvstable.orchestration.phase_loaders.stats.load_progress")
    def test_new_dump_no_data(
        self,
        mock_progress: MagicMock,
        mock_dump_path: MagicMock,
        mock_cleanup: MagicMock,
    ) -> None:
        mock_progress.return_value = {}
        mock_dump_path.return_value = "/tmp/dump.jsonl"
        config = _make_config()
        config.api.dump_data.return_value = MagicMock(return_code=0, read_count=0)

        result = _dump_stats_stream(
            config,
            "SNAP",
            "20250101000000",
            "SNAP_stats",
            option=1,
            progress_key="test_key",
            dump_file_key="dump_file",
        )
        assert result is None

    @patch("jvstable.orchestration.phase_loaders.stats.cleanup_dump")
    @patch("jvstable.orchestration.phase_loaders.stats.make_dump_path")
    @patch("jvstable.orchestration.phase_loaders.stats.load_progress")
    def test_dump_error_returns_none(
        self,
        mock_progress: MagicMock,
        mock_dump_path: MagicMock,
        mock_cleanup: MagicMock,
    ) -> None:
        mock_progress.return_value = {}
        mock_dump_path.return_value = "/tmp/dump.jsonl"
        config = _make_config()
        config.api.dump_data.side_effect = RuntimeError("dump failed")

        result = _dump_stats_stream(
            config,
            "SNAP",
            "20250101000000",
            "SNAP_stats",
            option=1,
            progress_key="test_key",
            dump_file_key="dump_file",
        )
        assert result is None
        mock_cleanup.assert_called()

    @patch("jvstable.orchestration.phase_loaders.stats.cleanup_dump")
    @patch("jvstable.orchestration.phase_loaders.stats.load_progress")
    @patch("jvstable.orchestration.phase_loaders.stats.is_dump_complete")
    def test_incomplete_existing_dump_deleted(
        self,
        mock_complete: MagicMock,
        mock_progress: MagicMock,
        mock_cleanup: MagicMock,
    ) -> None:
        mock_progress.return_value = {
            "test_key": {"dump_file": "/path/to/incomplete.jsonl"}
        }
        mock_complete.return_value = False

        config = _make_config()
        config.api.dump_data.return_value = MagicMock(return_code=0, read_count=0)

        _dump_stats_stream(
            config,
            "SNAP",
            "20250101000000",
            "SNAP_stats",
            option=1,
            progress_key="test_key",
            dump_file_key="dump_file",
        )
        # 不完全なダンプファイルが削除される
        assert mock_cleanup.call_count >= 1


# ------------------------------------------------------------------
# load_stats_phase
# ------------------------------------------------------------------


class TestLoadStatsPhase:
    """load_stats_phase() のテスト."""

    @patch("jvstable.orchestration.phase_loaders.stats.set_etl_watermark")
    @patch("jvstable.orchestration.phase_loaders.stats.emit_phase_metrics")
    @patch("jvstable.orchestration.phase_loaders.stats._dump_stats_stream")
    @patch("jvstable.orchestration.phase_loaders.stats.cleanup_dump")
    def test_no_data_both_streams(
        self,
        mock_cleanup: MagicMock,
        mock_dump: MagicMock,
        mock_metrics: MagicMock,
        mock_watermark: MagicMock,
    ) -> None:
        mock_dump.return_value = None
        mock_metrics.return_value = {"phase": "stats"}
        config = _make_config()

        result = load_stats_phase(config, started_at=0.0)
        assert result == {"phase": "stats"}
        assert mock_dump.call_count == 2  # SNAP + SNPN
        mock_watermark.assert_called_once()

    @patch("jvstable.orchestration.phase_loaders.stats.set_etl_watermark")
    @patch("jvstable.orchestration.phase_loaders.stats.emit_phase_metrics")
    @patch("jvstable.orchestration.phase_loaders.stats._dump_stats_stream")
    @patch("jvstable.orchestration.phase_loaders.stats.cleanup_dump")
    @patch("jvstable.orchestration.phase_loaders.stats.load_progress")
    def test_with_snap_data(
        self,
        mock_progress: MagicMock,
        mock_cleanup: MagicMock,
        mock_dump: MagicMock,
        mock_metrics: MagicMock,
        mock_watermark: MagicMock,
    ) -> None:
        # SNAP が成功、SNPN は None
        snap_result = MagicMock(output_path="/tmp/snap.jsonl", read_count=100)
        mock_dump.side_effect = [snap_result, None]
        mock_progress.return_value = {}
        mock_metrics.return_value = {"phase": "stats"}

        read_save = MagicMock()
        config = _make_config(read_and_save_data=read_save)

        result = load_stats_phase(config, started_at=0.0)
        assert result == {"phase": "stats"}
        read_save.assert_called_once()

    @patch("jvstable.orchestration.phase_loaders.stats.set_etl_watermark")
    @patch("jvstable.orchestration.phase_loaders.stats.emit_phase_metrics")
    @patch("jvstable.orchestration.phase_loaders.stats._dump_stats_stream")
    @patch("jvstable.orchestration.phase_loaders.stats.cleanup_dump")
    def test_setup_mode_uses_option_4(
        self,
        mock_cleanup: MagicMock,
        mock_dump: MagicMock,
        mock_metrics: MagicMock,
        mock_watermark: MagicMock,
    ) -> None:
        mock_dump.return_value = None
        mock_metrics.return_value = {"phase": "stats"}
        config = _make_config(use_setup=True)

        load_stats_phase(config, started_at=0.0)
        # option=4 が渡されている
        for call_args in mock_dump.call_args_list:
            assert call_args.kwargs.get("option") == 4 or call_args[0][5] == 4

    @patch("jvstable.orchestration.phase_loaders.stats.set_etl_watermark")
    @patch("jvstable.orchestration.phase_loaders.stats.emit_phase_metrics")
    @patch("jvstable.orchestration.phase_loaders.stats._dump_stats_stream")
    @patch("jvstable.orchestration.phase_loaders.stats.cleanup_dump")
    def test_fromtime_stats_override(
        self,
        mock_cleanup: MagicMock,
        mock_dump: MagicMock,
        mock_metrics: MagicMock,
        mock_watermark: MagicMock,
    ) -> None:
        mock_dump.return_value = None
        mock_metrics.return_value = {"phase": "stats"}
        config = _make_config(fromtime_stats="20230101000000")

        load_stats_phase(config, started_at=0.0)
        # fromtime_stats が使用される
        first_call = mock_dump.call_args_list[0]
        assert first_call[0][2] == "20230101000000"

    @patch("jvstable.orchestration.phase_loaders.stats.set_etl_watermark")
    @patch("jvstable.orchestration.phase_loaders.stats.emit_phase_metrics")
    @patch("jvstable.orchestration.phase_loaders.stats._dump_stats_stream")
    @patch("jvstable.orchestration.phase_loaders.stats.cleanup_dump")
    def test_start_date_before_2004_uses_2004(
        self,
        mock_cleanup: MagicMock,
        mock_dump: MagicMock,
        mock_metrics: MagicMock,
        mock_watermark: MagicMock,
    ) -> None:
        mock_dump.return_value = None
        mock_metrics.return_value = {"phase": "stats"}
        config = _make_config(start_date=date(1990, 1, 1))

        load_stats_phase(config, started_at=0.0)
        # 2004-01-01 未満のため 2003-12-31 がフロアとなる
        first_call = mock_dump.call_args_list[0]
        fromtime = first_call[0][2]
        assert fromtime.startswith("2003")

    @patch("jvstable.orchestration.phase_loaders.stats.set_etl_watermark")
    @patch("jvstable.orchestration.phase_loaders.stats.emit_phase_metrics")
    @patch("jvstable.orchestration.phase_loaders.stats._dump_stats_stream")
    @patch("jvstable.orchestration.phase_loaders.stats.cleanup_dump")
    @patch("jvstable.orchestration.phase_loaders.stats.load_progress")
    def test_with_snpn_data(
        self,
        mock_progress: MagicMock,
        mock_cleanup: MagicMock,
        mock_dump: MagicMock,
        mock_metrics: MagicMock,
        mock_watermark: MagicMock,
    ) -> None:
        """SNPN ストリームにデータがあるケース."""
        snpn_result = MagicMock(output_path="/tmp/snpn.jsonl", read_count=50)
        mock_dump.side_effect = [None, snpn_result]
        mock_progress.return_value = {}
        mock_metrics.return_value = {"phase": "stats"}

        read_save = MagicMock()
        config = _make_config(read_and_save_data=read_save)

        result = load_stats_phase(config, started_at=0.0)
        assert result == {"phase": "stats"}
        read_save.assert_called_once()

    @patch("jvstable.orchestration.phase_loaders.stats.set_etl_watermark")
    @patch("jvstable.orchestration.phase_loaders.stats.emit_phase_metrics")
    @patch("jvstable.orchestration.phase_loaders.stats._dump_stats_stream")
    @patch("jvstable.orchestration.phase_loaders.stats.cleanup_dump")
    @patch("jvstable.orchestration.phase_loaders.stats.load_progress")
    def test_with_both_streams_and_resume(
        self,
        mock_progress: MagicMock,
        mock_cleanup: MagicMock,
        mock_dump: MagicMock,
        mock_metrics: MagicMock,
        mock_watermark: MagicMock,
    ) -> None:
        """SNAP + SNPN の両方にデータがあり、レジュームがあるケース."""
        snap_result = MagicMock(output_path="/tmp/snap.jsonl", read_count=100)
        snpn_result = MagicMock(output_path="/tmp/snpn.jsonl", read_count=50)
        mock_dump.side_effect = [snap_result, snpn_result]
        # レジューム情報あり
        progress_key = "test_key"
        mock_progress.return_value = {
            progress_key: {
                "last_file_index_snap": 10,
                "last_file_index_snpn": 5,
                "record_count_by_spec": {"CK": 100},
            }
        }
        mock_metrics.return_value = {"phase": "stats"}

        read_save = MagicMock()
        config = _make_config(read_and_save_data=read_save)

        result = load_stats_phase(config, started_at=0.0)
        assert result == {"phase": "stats"}
        assert read_save.call_count == 2


class TestStatsFromtime:
    """STATS_FROMTIME 定数のテスト."""

    def test_value(self) -> None:
        assert STATS_FROMTIME == "20040101000000"
