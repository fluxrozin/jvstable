"""orchestration.phase_loaders の拡張テスト（ダンプモード）.

pedigree / mining / odds / races の未カバーパスをテストする。
"""

from __future__ import annotations

from datetime import date
from typing import Any
from unittest.mock import MagicMock

from pytest_mock import MockerFixture

from jvstable.orchestration.phase_loaders._config import ExecutionContext, LoadConfig
from tests.helpers import make_dump_result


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
        phase=phase,  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]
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
    """load_pedigree_phase のテスト（BLOD → BLDN 2 段階取得）."""

    def test_no_data_returns_metrics(self, mocker: MockerFixture) -> None:
        """BLOD/BLDN 両方データなしのときメトリクス辞書を返す."""
        from jvstable.orchestration.phase_loaders.pedigree import load_pedigree_phase

        mocker.patch(
            "jvstable.orchestration.phase_loaders.pedigree.set_etl_watermark",
        )
        mocker.patch(
            "jvstable.orchestration.phase_loaders.pedigree.save_progress_run",
        )
        mocker.patch(
            "jvstable.orchestration.phase_loaders.pedigree.load_progress",
            return_value={},
        )
        mocker.patch(
            "jvstable.orchestration.phase_loaders.pedigree.mark_dump_loaded",
        )
        api = MagicMock()
        api.start_dump.return_value = make_dump_result(read_count=0)
        config = _make_config(api=api, phase="pedigree")
        result = load_pedigree_phase(config, 0.0)
        assert result is not None
        assert result["phase"] == "pedigree"
        # BLOD と BLDN の 2 回ダンプが試行される
        assert api.start_dump.call_count == 2

    def test_with_data_calls_read_and_save_twice(self, mocker: MockerFixture) -> None:
        """BLOD/BLDN 両方にデータがあるとき read_and_save_data が 2 回呼ばれる."""
        from jvstable.orchestration.phase_loaders.pedigree import load_pedigree_phase

        mocker.patch(
            "jvstable.orchestration.phase_loaders.pedigree.set_etl_watermark",
        )
        mocker.patch(
            "jvstable.orchestration.phase_loaders.pedigree.save_progress_run",
        )
        mocker.patch(
            "jvstable.orchestration.phase_loaders.pedigree.load_progress",
            return_value={},
        )
        mocker.patch(
            "jvstable.orchestration.phase_loaders.pedigree.mark_dump_loaded",
        )
        api = MagicMock()
        api.start_dump.return_value = make_dump_result(
            read_count=5, output_path="pedigree.jsonl"
        )
        read_and_save = MagicMock()
        ctx = ExecutionContext(read_and_save_data=read_and_save)
        config = _make_config(api=api, phase="pedigree", ctx=ctx)

        mocker.patch("os.path.exists", return_value=False)
        result = load_pedigree_phase(config, 0.0)
        assert result is not None
        # BLOD + BLDN で 2 回呼ばれる
        assert read_and_save.call_count == 2
        # 1 回目は BLOD
        first_call_opts = read_and_save.call_args_list[0][0][0]
        assert first_call_opts.current_dataspec == "BLOD"
        # 2 回目は BLDN
        second_call_opts = read_and_save.call_args_list[1][0][0]
        assert second_call_opts.current_dataspec == "BLDN"

    def test_blod_only_data(self, mocker: MockerFixture) -> None:
        """BLOD のみデータがある場合でも正常終了する."""
        from jvstable.orchestration.phase_loaders.pedigree import load_pedigree_phase

        mocker.patch(
            "jvstable.orchestration.phase_loaders.pedigree.set_etl_watermark",
        )
        mocker.patch(
            "jvstable.orchestration.phase_loaders.pedigree.save_progress_run",
        )
        mocker.patch(
            "jvstable.orchestration.phase_loaders.pedigree.load_progress",
            return_value={},
        )
        mocker.patch(
            "jvstable.orchestration.phase_loaders.pedigree.mark_dump_loaded",
        )
        api = MagicMock()
        blod_result = make_dump_result(read_count=3, output_path="blod.jsonl")
        bldn_result = make_dump_result(read_count=0)
        api.start_dump.side_effect = [blod_result, bldn_result]
        read_and_save = MagicMock()
        ctx = ExecutionContext(read_and_save_data=read_and_save)
        config = _make_config(api=api, phase="pedigree", ctx=ctx)

        mocker.patch("os.path.exists", return_value=False)
        result = load_pedigree_phase(config, 0.0)
        assert result is not None
        # BLOD のみ処理
        read_and_save.assert_called_once()
        opts = read_and_save.call_args[0][0]
        assert opts.current_dataspec == "BLOD"

    def test_dump_error_both_streams_returns_metrics(
        self, mocker: MockerFixture
    ) -> None:
        """BLOD/BLDN 両方でダンプエラー時もメトリクスを返す."""
        from jvstable.orchestration.phase_loaders.pedigree import load_pedigree_phase

        mocker.patch(
            "jvstable.orchestration.phase_loaders.pedigree.set_etl_watermark",
        )
        mocker.patch(
            "jvstable.orchestration.phase_loaders.pedigree.save_progress_run",
        )
        mocker.patch(
            "jvstable.orchestration.phase_loaders.pedigree.load_progress",
            return_value={},
        )
        mocker.patch(
            "jvstable.orchestration.phase_loaders.pedigree.mark_dump_loaded",
        )
        api = MagicMock()
        api.start_dump.side_effect = RuntimeError("dump error")
        config = _make_config(api=api, phase="pedigree")
        mocker.patch("os.path.exists", return_value=False)
        result = load_pedigree_phase(config, 0.0)
        assert result is not None
        assert result["phase"] == "pedigree"

    def test_blod_error_bldn_ok(self, mocker: MockerFixture) -> None:
        """BLOD がエラーでも BLDN で処理を継続する."""
        from jvstable.orchestration.phase_loaders.pedigree import load_pedigree_phase

        mocker.patch(
            "jvstable.orchestration.phase_loaders.pedigree.set_etl_watermark",
        )
        mocker.patch(
            "jvstable.orchestration.phase_loaders.pedigree.save_progress_run",
        )
        mocker.patch(
            "jvstable.orchestration.phase_loaders.pedigree.load_progress",
            return_value={},
        )
        mocker.patch(
            "jvstable.orchestration.phase_loaders.pedigree.mark_dump_loaded",
        )
        api = MagicMock()
        bldn_result = make_dump_result(read_count=5, output_path="bldn.jsonl")
        api.start_dump.side_effect = [RuntimeError("blod error"), bldn_result]
        read_and_save = MagicMock()
        ctx = ExecutionContext(read_and_save_data=read_and_save)
        config = _make_config(api=api, phase="pedigree", ctx=ctx)

        mocker.patch("os.path.exists", return_value=False)
        result = load_pedigree_phase(config, 0.0)
        assert result is not None
        # BLDN のみ処理
        read_and_save.assert_called_once()
        opts = read_and_save.call_args[0][0]
        assert opts.current_dataspec == "BLDN"


# ===================================================================
# load_mining_phase
# ===================================================================


class TestLoadMiningPhase:
    """load_mining_phase のテスト."""

    def test_no_data_returns_metrics(self, mocker: MockerFixture) -> None:
        """データなしのときメトリクス辞書を返す."""
        from jvstable.orchestration.phase_loaders.mining import load_mining_phase

        mocker.patch(
            "jvstable.orchestration.phase_loaders.mining.flush_mining_missing",
        )
        mocker.patch(
            "jvstable.orchestration.phase_loaders.mining.save_progress_run",
        )
        mocker.patch(
            "jvstable.orchestration.phase_loaders.mining.load_progress",
            return_value={},
        )
        mocker.patch(
            "jvstable.orchestration.phase_loaders.mining.mark_dump_loaded",
        )
        api = MagicMock()
        api.start_dump.return_value = make_dump_result(read_count=0)
        config = _make_config(api=api, phase="mining")
        result = load_mining_phase(config, 0.0)
        assert result is not None
        assert result["phase"] == "mining"

    def test_with_data_calls_read_and_save(self, mocker: MockerFixture) -> None:
        """データがあるとき read_and_save_data が呼ばれる."""
        from jvstable.orchestration.phase_loaders.mining import load_mining_phase

        mocker.patch(
            "jvstable.orchestration.phase_loaders.mining.flush_mining_missing",
        )
        mocker.patch(
            "jvstable.orchestration.phase_loaders.mining.save_progress_run",
        )
        mocker.patch(
            "jvstable.orchestration.phase_loaders.mining.load_progress",
            return_value={},
        )
        mocker.patch(
            "jvstable.orchestration.phase_loaders.mining.mark_dump_loaded",
        )
        api = MagicMock()
        api.start_dump.return_value = make_dump_result(
            read_count=5, output_path="mining.jsonl"
        )
        read_and_save = MagicMock()
        ctx = ExecutionContext(read_and_save_data=read_and_save)
        config = _make_config(api=api, phase="mining", ctx=ctx)
        mocker.patch("os.path.exists", return_value=False)
        result = load_mining_phase(config, 0.0)
        assert result is not None
        read_and_save.assert_called_once()

    def test_dump_error_returns_metrics(self, mocker: MockerFixture) -> None:
        """ダンプエラー時もメトリクスを返す."""
        from jvstable.orchestration.phase_loaders.mining import load_mining_phase

        mocker.patch(
            "jvstable.orchestration.phase_loaders.mining.flush_mining_missing",
        )
        mocker.patch(
            "jvstable.orchestration.phase_loaders.mining.save_progress_run",
        )
        mocker.patch(
            "jvstable.orchestration.phase_loaders.mining.load_progress",
            return_value={},
        )
        mocker.patch(
            "jvstable.orchestration.phase_loaders.mining.mark_dump_loaded",
        )
        api = MagicMock()
        api.start_dump.side_effect = RuntimeError("dump error")
        config = _make_config(api=api, phase="mining")
        mocker.patch("os.path.exists", return_value=False)
        result = load_mining_phase(config, 0.0)
        assert result is not None
        assert result["phase"] == "mining"


# ===================================================================
# load_odds_phase
# ===================================================================


class TestLoadOddsPhase:
    """load_odds_phase のテスト."""

    def test_calls_read_and_save(self, mocker: MockerFixture) -> None:
        """read_and_save_data が呼ばれる."""
        from jvstable.orchestration.phase_loaders.odds import load_odds_phase

        mocker.patch(
            "jvstable.orchestration.phase_loaders.odds.flush_missing_race_id_summary",
        )
        mocker.patch(
            "jvstable.orchestration.phase_loaders.odds.load_progress",
            return_value={},
        )
        read_and_save = MagicMock()
        ctx = ExecutionContext(read_and_save_data=read_and_save)
        config = _make_config(phase="odds", ctx=ctx, dump_file="odds.jsonl")
        result = load_odds_phase(config, 0.0, 10, 0, "")
        assert result is not None
        assert result["phase"] == "odds"
        read_and_save.assert_called_once()

    def test_without_ctx_no_error(self, mocker: MockerFixture) -> None:
        """ctx が None でもエラーにならない."""
        from jvstable.orchestration.phase_loaders.odds import load_odds_phase

        mocker.patch(
            "jvstable.orchestration.phase_loaders.odds.flush_missing_race_id_summary",
        )
        mocker.patch(
            "jvstable.orchestration.phase_loaders.odds.load_progress",
            return_value={},
        )
        config = _make_config(phase="odds", dump_file="odds.jsonl")
        result = load_odds_phase(config, 0.0, 5, 0, "")
        assert result is not None


# ===================================================================
# load_races_phase
# ===================================================================


class TestLoadRacesPhase:
    """load_races_phase のテスト."""

    def test_calls_read_and_save(self, mocker: MockerFixture) -> None:
        """read_and_save_data が呼ばれる."""
        from jvstable.orchestration.phase_loaders.races import load_races_phase

        mocker.patch(
            "jvstable.orchestration.phase_loaders.races.clear_name_caches",
        )
        mocker.patch(
            "jvstable.orchestration.phase_loaders.races.load_progress",
            return_value={},
        )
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

    def test_without_ctx_no_error(self, mocker: MockerFixture) -> None:
        """ctx が None でもエラーにならない."""
        from jvstable.orchestration.phase_loaders.races import load_races_phase

        mocker.patch(
            "jvstable.orchestration.phase_loaders.races.clear_name_caches",
        )
        mocker.patch(
            "jvstable.orchestration.phase_loaders.races.load_progress",
            return_value={},
        )
        config = _make_config(phase="races", dump_file="races.jsonl")
        result = load_races_phase(config, 0.0, 10, 0, "")
        assert result is not None
