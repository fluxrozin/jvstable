"""cli.load_data の拡張テスト.

未カバーパス（フェーズスキップ、依存チェック、例外処理）をテストする。
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from pytest_mock import MockerFixture

from jvstable.exceptions import DatabaseConnectionError


@pytest.fixture
def mock_loader(mocker: MockerFixture):
    """DataLoader のモックを返す."""
    mocker.patch("jvstable.cli.load_data.add_log_file_handler")
    mock_dl_cls = mocker.patch("jvstable.cli.load_data.DataLoader")
    mock_dl = MagicMock()
    mock_dl_cls.return_value = mock_dl
    mock_dl.load_race_data.return_value = {
        "event": "phase_metrics",
        "phase": "races",
        "record_count_by_spec": {"RA": 10},
    }
    yield mock_dl


class TestLoadDataSinglePhase:
    """phase 指定あり（直接ロード）のテスト."""

    def test_basic_load(self, mock_loader: MagicMock) -> None:
        """基本的なデータロード."""
        from jvstable.cli.load_data import load_data

        load_data("2024-01-01", "2024-01-31", phase="races")
        mock_loader.load_race_data.assert_called_once()

    def test_database_connection_error(self, mock_loader: MagicMock) -> None:
        """DatabaseConnectionError 発生時に SystemExit."""
        from jvstable.cli.load_data import load_data

        mock_loader.load_race_data.side_effect = DatabaseConnectionError("DB error")
        with pytest.raises(SystemExit):
            load_data("2024-01-01", "2024-01-31", phase="races")

    def test_generic_exception(self, mock_loader: MagicMock) -> None:
        """一般例外発生時にログ出力後に再送出."""
        from jvstable.cli.load_data import load_data

        mock_loader.load_race_data.side_effect = RuntimeError("unexpected error")
        with pytest.raises(RuntimeError, match="unexpected error"):
            load_data("2024-01-01", "2024-01-31", phase="races")

    def test_default_dates(self, mock_loader: MagicMock) -> None:
        """start_date/end_date を省略した場合もエラーにならない."""
        from jvstable.cli.load_data import load_data

        load_data(None, None, phase="masters")
        mock_loader.load_race_data.assert_called_once()

    def test_invalid_date_format(self, mock_loader: MagicMock) -> None:
        """不正な日付形式の場合は早期リターン."""
        from jvstable.cli.load_data import load_data

        load_data("invalid-date", "2024-01-31", phase="races")
        mock_loader.load_race_data.assert_not_called()


class TestLoadDataSequentialPhases:
    """phase=None（一連実行）のテスト."""

    def test_setup_runs_three_phases(
        self, mock_loader: MagicMock, mocker: MockerFixture
    ) -> None:
        """--setup 時は races→odds→mining の 3 フェーズを実行する."""
        from jvstable.cli.load_data import load_data

        mocker.patch("jvstable.cli.load_data.is_phase_completed", return_value=False)
        mocker.patch("jvstable.cli.load_data._count_races_in_period", return_value=10)
        load_data("2024-01-01", "2024-01-31", setup=True)
        assert mock_loader.load_race_data.call_count == 4

    def test_daily_runs_six_phases(
        self, mock_loader: MagicMock, mocker: MockerFixture
    ) -> None:
        """日次更新は masters→pedigree→races→stats→odds→mining の 6 フェーズを実行する."""
        from jvstable.cli.load_data import load_data

        mocker.patch("jvstable.cli.load_data.is_phase_completed", return_value=False)
        mocker.patch("jvstable.cli.load_data._count_races_in_period", return_value=10)
        load_data("2024-01-01", "2024-01-31", setup=False)
        assert mock_loader.load_race_data.call_count == 6

    def test_daily_never_skips_completed_phases(
        self, mock_loader: MagicMock, mocker: MockerFixture
    ) -> None:
        """日次更新（通常モード）では完了済みフェーズもスキップしない."""
        from jvstable.cli.load_data import load_data

        mocker.patch("jvstable.cli.load_data.is_phase_completed", return_value=True)
        mocker.patch("jvstable.cli.load_data._count_races_in_period", return_value=10)
        load_data("2024-01-01", "2024-01-31", setup=False)
        # 通常モードではスキップしないので全 6 フェーズ実行
        assert mock_loader.load_race_data.call_count == 6

    def test_skip_completed_phase_in_setup(
        self, mock_loader: MagicMock, mocker: MockerFixture
    ) -> None:
        """セットアップモードで完了済みの stats フェーズはスキップされる."""
        from jvstable.cli.load_data import load_data

        def is_completed(start, end, ph, setup_flag):
            return ph == "stats"

        mocker.patch(
            "jvstable.cli.load_data.is_phase_completed", side_effect=is_completed
        )
        mocker.patch("jvstable.cli.load_data._count_races_in_period", return_value=10)
        load_data("2024-01-01", "2024-01-31", setup=True)
        # stats がスキップされるので 3 回 (races, odds, mining)
        assert mock_loader.load_race_data.call_count == 3

    def test_races_completed_with_data_skips(
        self, mock_loader: MagicMock, mocker: MockerFixture
    ) -> None:
        """races 完了済み + DB にレースあり → スキップ."""
        from jvstable.cli.load_data import load_data

        def is_completed(start, end, ph, setup_flag):
            return ph == "races"

        mocker.patch(
            "jvstable.cli.load_data.is_phase_completed", side_effect=is_completed
        )
        mocker.patch("jvstable.cli.load_data._count_races_in_period", return_value=100)
        load_data("2024-01-01", "2024-01-31", setup=True)
        # races はスキップ、stats/odds/mining は実行（races_count=100 > 0）
        assert mock_loader.load_race_data.call_count == 3

    def test_races_completed_zero_races_reruns(
        self, mock_loader: MagicMock, mocker: MockerFixture
    ) -> None:
        """races 完了済み + DB にレース 0 件 → 進捗クリアして再実行."""
        from jvstable.cli.load_data import load_data

        def is_completed(start, end, ph, setup_flag):
            return ph == "races"

        def is_stale(engine, start, end, ph):
            return ph == "races"

        mocker.patch(
            "jvstable.cli.load_data.is_phase_completed", side_effect=is_completed
        )
        mocker.patch("jvstable.cli.load_data._is_phase_stale", side_effect=is_stale)
        mocker.patch("jvstable.cli.load_data._count_races_in_period", return_value=0)
        mocker.patch("jvstable.cli.load_data.clear_progress_run")
        load_data("2024-01-01", "2024-01-31", setup=True)
        # races が再実行され、odds/mining は races_count=0 でスキップ → 1 回
        assert mock_loader.load_race_data.call_count == 1

    def test_odds_skip_when_no_races(
        self, mock_loader: MagicMock, mocker: MockerFixture
    ) -> None:
        """odds フェーズは races が 0 件ならスキップ."""
        from jvstable.cli.load_data import load_data

        mocker.patch("jvstable.cli.load_data.is_phase_completed", return_value=False)
        mocker.patch("jvstable.cli.load_data._count_races_in_period", return_value=0)
        # setup=True → races, odds, mining
        # races は実行される（_count_races_in_period は is_phase_completed 後のチェック）
        # odds は _count_races_in_period=0 でスキップ
        # mining は同上でスキップ
        load_data("2024-01-01", "2024-01-31", setup=True)
        # races のみ実行（odds/mining はスキップ）
        assert mock_loader.load_race_data.call_count == 1

    def test_force_ignores_completed(
        self, mock_loader: MagicMock, mocker: MockerFixture
    ) -> None:
        """force=True なら完了済みフェーズも再実行する."""
        from jvstable.cli.load_data import load_data

        mocker.patch("jvstable.cli.load_data.is_phase_completed", return_value=True)
        mocker.patch("jvstable.cli.load_data._count_races_in_period", return_value=100)
        load_data("2024-01-01", "2024-01-31", setup=True, force=True)
        # force=True なので races/stats/odds/mining の 4 フェーズすべて実行
        assert mock_loader.load_race_data.call_count == 4

    def test_skip_post_mining_tasks_true(
        self, mock_loader: MagicMock, mocker: MockerFixture
    ) -> None:
        """skip_post_mining_tasks=True の場合は mining 後処理を実行しない."""
        from jvstable.cli.load_data import load_data

        mocker.patch("jvstable.cli.load_data.is_phase_completed", return_value=False)
        mocker.patch("jvstable.cli.load_data._count_races_in_period", return_value=10)
        mock_loader.load_race_data.return_value = {
            "event": "phase_metrics",
            "phase": "mining",
            "record_count_by_spec": {"DM": 10},
        }
        mock_post = mocker.patch("jvstable.cli.load_data._run_post_mining_tasks")
        load_data(
            "2024-01-01",
            "2024-01-31",
            phase="mining",
            skip_post_mining_tasks=True,
        )
        mock_post.assert_not_called()

    def test_skip_post_mining_tasks_false(
        self, mock_loader: MagicMock, mocker: MockerFixture
    ) -> None:
        """skip_post_mining_tasks=False の場合は mining 後処理を実行する."""
        from jvstable.cli.load_data import load_data

        mocker.patch("jvstable.cli.load_data.is_phase_completed", return_value=False)
        mocker.patch("jvstable.cli.load_data._count_races_in_period", return_value=10)
        mock_loader.load_race_data.return_value = {
            "event": "phase_metrics",
            "phase": "mining",
            "record_count_by_spec": {"DM": 10},
        }
        mock_post = mocker.patch("jvstable.cli.load_data._run_post_mining_tasks")
        load_data(
            "2024-01-01",
            "2024-01-31",
            phase="mining",
            skip_post_mining_tasks=False,
        )
        mock_post.assert_called_once()
