"""orchestration.phase_loaders の拡張テスト（ダンプモード）.

pedigree / mining / odds / races の未カバーパスをテストする。
"""

from __future__ import annotations

from datetime import date
from typing import Any
from unittest.mock import MagicMock, patch


from jvstable.infra.dump_reader import DumpResult
from jvstable.orchestration.phase_loaders._config import ExecutionContext, LoadConfig


def _make_dump_result(
    return_code: int = 0,
    read_count: int = 0,
    download_count: int = 0,
    timestamp: str = "",
    output_path: str = "dummy.jsonl",
) -> DumpResult:
    """テスト用 DumpResult を生成するヘルパー."""
    return DumpResult(
        return_code=return_code,
        read_count=read_count,
        download_count=download_count,
        timestamp=timestamp,
        output_path=output_path,
    )


def _make_engine() -> MagicMock:
    """begin() コンテキストマネージャ対応のモックエンジンを生成する."""
    engine = MagicMock()
    mock_conn = MagicMock()
    engine.begin.return_value.__enter__ = MagicMock(return_value=mock_conn)
    engine.begin.return_value.__exit__ = MagicMock(return_value=False)
    engine.connect.return_value.__enter__ = MagicMock(return_value=mock_conn)
    engine.connect.return_value.__exit__ = MagicMock(return_value=False)
    # scalar() のデフォルト値（race_count 等）
    mock_conn.execute.return_value.scalar.return_value = 0
    return engine


def _make_config(
    engine: MagicMock | None = None,
    api: MagicMock | None = None,
    phase: str = "races",
    ctx: ExecutionContext | None = None,
    **kwargs: Any,
) -> LoadConfig:
    """テスト用 LoadConfig を生成するヘルパー."""
    return LoadConfig(
        engine=engine or _make_engine(),
        api=api or MagicMock(),
        start_date=date(2024, 1, 1),
        end_date=date(2024, 1, 31),
        phase=phase,  # type: ignore[arg-type]
        fromtime="20231231000000",
        race_fromtime="20231231000000-20240131235959",
        option=1,
        ctx=ctx,
        **kwargs,
    )


# ===================================================================
# load_pedigree_phase
# ===================================================================


class TestLoadPedigreePhase:
    """load_pedigree_phase のテスト."""

    @patch(
        "jvstable.orchestration.phase_loaders.pedigree.set_etl_watermark",
    )
    @patch(
        "jvstable.orchestration.phase_loaders.pedigree.save_progress_run",
    )
    @patch(
        "jvstable.orchestration.phase_loaders.pedigree.load_progress",
        return_value={},
    )
    def test_no_data_returns_metrics(
        self, mock_progress: MagicMock, mock_save: MagicMock, mock_wm: MagicMock
    ) -> None:
        """データなしのときメトリクス辞書を返す."""
        from jvstable.orchestration.phase_loaders.pedigree import load_pedigree_phase

        api = MagicMock()
        api.dump_data.return_value = _make_dump_result(read_count=0)
        config = _make_config(api=api, phase="pedigree")
        result = load_pedigree_phase(config, 0.0)
        assert result is not None
        assert result["phase"] == "pedigree"

    @patch(
        "jvstable.orchestration.phase_loaders.pedigree.set_etl_watermark",
    )
    @patch(
        "jvstable.orchestration.phase_loaders.pedigree.save_progress_run",
    )
    @patch(
        "jvstable.orchestration.phase_loaders.pedigree.load_progress",
        return_value={},
    )
    def test_with_data_calls_read_and_save(
        self, mock_progress: MagicMock, mock_save: MagicMock, mock_wm: MagicMock
    ) -> None:
        """データがあるとき read_and_save_data が呼ばれる."""
        from jvstable.orchestration.phase_loaders.pedigree import load_pedigree_phase

        api = MagicMock()
        api.dump_data.return_value = _make_dump_result(
            read_count=5, output_path="pedigree.jsonl"
        )
        read_and_save = MagicMock()
        ctx = ExecutionContext(read_and_save_data=read_and_save)
        config = _make_config(api=api, phase="pedigree", ctx=ctx)

        with patch("os.path.exists", return_value=False):
            result = load_pedigree_phase(config, 0.0)
        assert result is not None
        read_and_save.assert_called_once()

    @patch(
        "jvstable.orchestration.phase_loaders.pedigree.set_etl_watermark",
    )
    @patch(
        "jvstable.orchestration.phase_loaders.pedigree.save_progress_run",
    )
    @patch(
        "jvstable.orchestration.phase_loaders.pedigree.load_progress",
        return_value={},
    )
    def test_dump_error_returns_metrics(
        self, mock_progress: MagicMock, mock_save: MagicMock, mock_wm: MagicMock
    ) -> None:
        """ダンプエラー時もメトリクスを返す."""
        from jvstable.orchestration.phase_loaders.pedigree import load_pedigree_phase

        api = MagicMock()
        api.dump_data.side_effect = RuntimeError("dump error")
        config = _make_config(api=api, phase="pedigree")
        with patch("os.path.exists", return_value=False):
            result = load_pedigree_phase(config, 0.0)
        assert result is not None
        assert result["phase"] == "pedigree"


# ===================================================================
# load_mining_phase
# ===================================================================


class TestLoadMiningPhase:
    """load_mining_phase のテスト."""

    @patch(
        "jvstable.orchestration.phase_loaders.mining.flush_mining_missing",
    )
    @patch(
        "jvstable.orchestration.phase_loaders.mining.save_progress_run",
    )
    @patch(
        "jvstable.orchestration.phase_loaders.mining.load_progress",
        return_value={},
    )
    def test_no_data_returns_metrics(
        self, mock_progress: MagicMock, mock_save: MagicMock, mock_flush: MagicMock
    ) -> None:
        """データなしのときメトリクス辞書を返す."""
        from jvstable.orchestration.phase_loaders.mining import load_mining_phase

        api = MagicMock()
        api.dump_data.return_value = _make_dump_result(read_count=0)
        config = _make_config(api=api, phase="mining")
        result = load_mining_phase(config, 0.0)
        assert result is not None
        assert result["phase"] == "mining"

    @patch(
        "jvstable.orchestration.phase_loaders.mining.flush_mining_missing",
    )
    @patch(
        "jvstable.orchestration.phase_loaders.mining.save_progress_run",
    )
    @patch(
        "jvstable.orchestration.phase_loaders.mining.load_progress",
        return_value={},
    )
    def test_with_data_calls_read_and_save(
        self, mock_progress: MagicMock, mock_save: MagicMock, mock_flush: MagicMock
    ) -> None:
        """データがあるとき read_and_save_data が呼ばれる."""
        from jvstable.orchestration.phase_loaders.mining import load_mining_phase

        api = MagicMock()
        api.dump_data.return_value = _make_dump_result(
            read_count=5, output_path="mining.jsonl"
        )
        read_and_save = MagicMock()
        ctx = ExecutionContext(read_and_save_data=read_and_save)
        config = _make_config(api=api, phase="mining", ctx=ctx)
        with patch("os.path.exists", return_value=False):
            result = load_mining_phase(config, 0.0)
        assert result is not None
        read_and_save.assert_called_once()

    @patch(
        "jvstable.orchestration.phase_loaders.mining.flush_mining_missing",
    )
    @patch(
        "jvstable.orchestration.phase_loaders.mining.save_progress_run",
    )
    @patch(
        "jvstable.orchestration.phase_loaders.mining.load_progress",
        return_value={},
    )
    def test_dump_error_returns_metrics(
        self, mock_progress: MagicMock, mock_save: MagicMock, mock_flush: MagicMock
    ) -> None:
        """ダンプエラー時もメトリクスを返す."""
        from jvstable.orchestration.phase_loaders.mining import load_mining_phase

        api = MagicMock()
        api.dump_data.side_effect = RuntimeError("dump error")
        config = _make_config(api=api, phase="mining")
        with patch("os.path.exists", return_value=False):
            result = load_mining_phase(config, 0.0)
        assert result is not None
        assert result["phase"] == "mining"


# ===================================================================
# load_odds_phase
# ===================================================================


class TestLoadOddsPhase:
    """load_odds_phase のテスト."""

    @patch(
        "jvstable.orchestration.phase_loaders.odds.flush_missing_race_id_summary",
    )
    @patch(
        "jvstable.orchestration.phase_loaders.odds.load_progress",
        return_value={},
    )
    def test_calls_read_and_save(
        self, mock_progress: MagicMock, mock_flush: MagicMock
    ) -> None:
        """read_and_save_data が呼ばれる."""
        from jvstable.orchestration.phase_loaders.odds import load_odds_phase

        read_and_save = MagicMock()
        ctx = ExecutionContext(read_and_save_data=read_and_save)
        config = _make_config(phase="odds", ctx=ctx, dump_file="odds.jsonl")
        result = load_odds_phase(config, 0.0, 10, 0, "")
        assert result is not None
        assert result["phase"] == "odds"
        read_and_save.assert_called_once()

    @patch(
        "jvstable.orchestration.phase_loaders.odds.flush_missing_race_id_summary",
    )
    @patch(
        "jvstable.orchestration.phase_loaders.odds.load_progress",
        return_value={},
    )
    def test_without_ctx_no_error(
        self, mock_progress: MagicMock, mock_flush: MagicMock
    ) -> None:
        """ctx が None でもエラーにならない."""
        from jvstable.orchestration.phase_loaders.odds import load_odds_phase

        config = _make_config(phase="odds", dump_file="odds.jsonl")
        result = load_odds_phase(config, 0.0, 5, 0, "")
        assert result is not None


# ===================================================================
# load_races_phase
# ===================================================================


class TestLoadRacesPhase:
    """load_races_phase のテスト."""

    @patch(
        "jvstable.orchestration.phase_loaders.races.clear_name_caches",
    )
    @patch(
        "jvstable.orchestration.phase_loaders.races.load_progress",
        return_value={},
    )
    def test_calls_read_and_save(
        self, mock_progress: MagicMock, mock_clear: MagicMock
    ) -> None:
        """read_and_save_data が呼ばれる."""
        from jvstable.orchestration.phase_loaders.races import load_races_phase

        read_and_save = MagicMock()
        load_aux = MagicMock()
        ctx = ExecutionContext(
            read_and_save_data=read_and_save, load_auxiliary_streams=load_aux
        )
        config = _make_config(phase="races", ctx=ctx, dump_file="races.jsonl")
        result = load_races_phase(config, 0.0, 20, 0, "")
        assert result is not None
        assert result["phase"] == "races"
        read_and_save.assert_called_once()
        load_aux.assert_called_once()

    @patch(
        "jvstable.orchestration.phase_loaders.races.clear_name_caches",
    )
    @patch(
        "jvstable.orchestration.phase_loaders.races.load_progress",
        return_value={},
    )
    def test_without_ctx_no_error(
        self, mock_progress: MagicMock, mock_clear: MagicMock
    ) -> None:
        """ctx が None でもエラーにならない."""
        from jvstable.orchestration.phase_loaders.races import load_races_phase

        config = _make_config(phase="races", dump_file="races.jsonl")
        result = load_races_phase(config, 0.0, 10, 0, "")
        assert result is not None
