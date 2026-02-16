"""cli.analyze_comments の単体テスト."""

from __future__ import annotations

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

    def test_dry_run_flag(self, mocker: MockerFixture) -> None:
        """dry_run フラグが CommentAnalyzer に渡される."""
        mock_cls = mocker.patch("jvstable.ml.analyzer.CommentAnalyzer")
        mock_cls.return_value.run.return_value = 0

        analyze_comments(dry_run=True, log_file=None)
        mock_cls.assert_called_once_with(
            prompt_version=None,
            dry_run=True,
        )

    def test_backfill_from_parsed(self, mocker: MockerFixture) -> None:
        """backfill_from が date に変換されて渡される."""
        mock_analyzer = MagicMock()
        mock_analyzer.run.return_value = 5
        mocker.patch(
            "jvstable.ml.analyzer.CommentAnalyzer",
            return_value=mock_analyzer,
        )
        result = analyze_comments(backfill_from="2016-01-01", log_file=None)
        assert result == 0
        call_kwargs = mock_analyzer.run.call_args.kwargs
        assert call_kwargs["since"].isoformat() == "2016-01-01"

    def test_exception_returns_one(self, mocker: MockerFixture) -> None:
        """例外発生時は 1 を返す."""
        mocker.patch(
            "jvstable.ml.analyzer.CommentAnalyzer",
            side_effect=RuntimeError("API エラー"),
        )
        result = analyze_comments(log_file=None)
        assert result == 1
