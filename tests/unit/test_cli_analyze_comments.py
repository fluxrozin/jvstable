"""cli.analyze_comments の単体テスト."""

from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import MagicMock

from pytest_mock import MockerFixture

from jvstable.cli.analyze_comments import analyze_comments


class TestAnalyzeComments:
    """analyze_comments CLI 関数のテスト."""

    def test_success_returns_zero(self, mocker: MockerFixture) -> None:
        """正常終了で 0 を返す."""
        mock_analyzer = MagicMock()
        mock_analyzer.run.return_value = 10
        mocker.patch(
            "jvstable.ml.analyzer.CommentAnalyzer",
            return_value=mock_analyzer,
        )
        result = analyze_comments(log_file=None)
        assert result == 0
        mock_analyzer.run.assert_called_once()

    def test_default_date_range(self, mocker: MockerFixture) -> None:
        """日付未指定時は実行日 ± 3日がデフォルトとなる."""
        mock_analyzer = MagicMock()
        mock_analyzer.run.return_value = 0
        mocker.patch(
            "jvstable.ml.analyzer.CommentAnalyzer",
            return_value=mock_analyzer,
        )
        analyze_comments(log_file=None)
        call_kwargs = mock_analyzer.run.call_args.kwargs
        today = date.today()
        assert call_kwargs["since"] == today - timedelta(days=3)
        assert call_kwargs["until"] == today + timedelta(days=3)

    def test_dry_run_flag(self, mocker: MockerFixture) -> None:
        """dry_run フラグが CommentAnalyzer に渡される."""
        mock_cls = mocker.patch("jvstable.ml.analyzer.CommentAnalyzer")
        mock_cls.return_value.run.return_value = 0

        analyze_comments(dry_run=True, log_file=None)
        mock_cls.assert_called_once_with(
            prompt_version=None,
            dry_run=True,
            batch_mode=False,
        )

    def test_batch_flag(self, mocker: MockerFixture) -> None:
        """batch フラグが CommentAnalyzer に渡される."""
        mock_cls = mocker.patch("jvstable.ml.analyzer.CommentAnalyzer")
        mock_cls.return_value.run.return_value = 0

        analyze_comments(batch=True, log_file=None)
        mock_cls.assert_called_once_with(
            prompt_version=None,
            dry_run=False,
            batch_mode=True,
        )

    def test_date_range_parsed(self, mocker: MockerFixture) -> None:
        """start_date / end_date が date に変換されて since / until として渡される."""
        mock_analyzer = MagicMock()
        mock_analyzer.run.return_value = 5
        mocker.patch(
            "jvstable.ml.analyzer.CommentAnalyzer",
            return_value=mock_analyzer,
        )
        result = analyze_comments(
            start_date="2016-01-01", end_date="2016-12-31", log_file=None
        )
        assert result == 0
        call_kwargs = mock_analyzer.run.call_args.kwargs
        assert call_kwargs["since"].isoformat() == "2016-01-01"
        assert call_kwargs["until"].isoformat() == "2016-12-31"

    def test_start_date_only_returns_one(self) -> None:
        """--start-date のみ指定は 1 を返す."""
        result = analyze_comments(start_date="2016-01-01", log_file=None)
        assert result == 1

    def test_end_date_only_returns_one(self) -> None:
        """--end-date のみ指定は 1 を返す."""
        result = analyze_comments(end_date="2026-12-31", log_file=None)
        assert result == 1

    def test_force_flag_passed(self, mocker: MockerFixture) -> None:
        """force フラグが run() に渡される."""
        mock_analyzer = MagicMock()
        mock_analyzer.run.return_value = 0
        mocker.patch(
            "jvstable.ml.analyzer.CommentAnalyzer",
            return_value=mock_analyzer,
        )
        analyze_comments(force=True, log_file=None)
        call_kwargs = mock_analyzer.run.call_args.kwargs
        assert call_kwargs["force"] is True

    def test_batch_and_race_id_exclusive(self, mocker: MockerFixture) -> None:
        """--batch と --race-id の併用は 1 を返す."""
        result = analyze_comments(batch=True, race_id="202601010101", log_file=None)
        assert result == 1

    def test_exception_returns_one(self, mocker: MockerFixture) -> None:
        """例外発生時は 1 を返す."""
        mocker.patch(
            "jvstable.ml.analyzer.CommentAnalyzer",
            side_effect=RuntimeError("API エラー"),
        )
        result = analyze_comments(log_file=None)
        assert result == 1
