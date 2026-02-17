"""cli.embed_comments の単体テスト."""

from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import MagicMock

from pytest_mock import MockerFixture

from jvstable.cli.embed_comments import embed_comments


class TestEmbedComments:
    """embed_comments CLI 関数のテスト."""

    def test_success_returns_zero(self, mocker: MockerFixture) -> None:
        """正常終了で 0 を返す."""
        mock_embedder = MagicMock()
        mock_embedder.run.return_value = 10
        mocker.patch(
            "jvstable.ml.embedder.CommentEmbedder",
            return_value=mock_embedder,
        )
        result = embed_comments(log_file=None)
        assert result == 0
        mock_embedder.run.assert_called_once()

    def test_default_date_range(self, mocker: MockerFixture) -> None:
        """日付未指定時は実行日 ± 3日がデフォルトとなる."""
        mock_embedder = MagicMock()
        mock_embedder.run.return_value = 0
        mocker.patch(
            "jvstable.ml.embedder.CommentEmbedder",
            return_value=mock_embedder,
        )
        embed_comments(log_file=None)
        call_kwargs = mock_embedder.run.call_args.kwargs
        today = date.today()
        assert call_kwargs["since"] == today - timedelta(days=3)
        assert call_kwargs["until"] == today + timedelta(days=3)

    def test_date_range_parsed(self, mocker: MockerFixture) -> None:
        """start_date / end_date が date に変換されて since / until として渡される."""
        mock_embedder = MagicMock()
        mock_embedder.run.return_value = 5
        mocker.patch(
            "jvstable.ml.embedder.CommentEmbedder",
            return_value=mock_embedder,
        )
        result = embed_comments(
            start_date="2016-01-01", end_date="2016-12-31", log_file=None
        )
        assert result == 0
        call_kwargs = mock_embedder.run.call_args.kwargs
        assert call_kwargs["since"].isoformat() == "2016-01-01"
        assert call_kwargs["until"].isoformat() == "2016-12-31"

    def test_start_date_only_returns_one(self) -> None:
        """--start-date のみ指定は 1 を返す."""
        result = embed_comments(start_date="2016-01-01", log_file=None)
        assert result == 1

    def test_end_date_only_returns_one(self) -> None:
        """--end-date のみ指定は 1 を返す."""
        result = embed_comments(end_date="2026-12-31", log_file=None)
        assert result == 1

    def test_force_flag_passed(self, mocker: MockerFixture) -> None:
        """force フラグが run() に渡される."""
        mock_embedder = MagicMock()
        mock_embedder.run.return_value = 0
        mocker.patch(
            "jvstable.ml.embedder.CommentEmbedder",
            return_value=mock_embedder,
        )
        embed_comments(force=True, log_file=None)
        call_kwargs = mock_embedder.run.call_args.kwargs
        assert call_kwargs["force"] is True

    def test_target_column_passed(self, mocker: MockerFixture) -> None:
        """target_column が渡される."""
        mock_embedder = MagicMock()
        mock_embedder.run.return_value = 3
        mocker.patch(
            "jvstable.ml.embedder.CommentEmbedder",
            return_value=mock_embedder,
        )
        result = embed_comments(
            target_column="kb_stable_comment_extracted", log_file=None
        )
        assert result == 0
        call_kwargs = mock_embedder.run.call_args.kwargs
        assert call_kwargs["target_column"] == "kb_stable_comment_extracted"

    def test_exception_returns_one(self, mocker: MockerFixture) -> None:
        """例外発生時は 1 を返す."""
        mocker.patch(
            "jvstable.ml.embedder.CommentEmbedder",
            side_effect=RuntimeError("モデルロードエラー"),
        )
        result = embed_comments(log_file=None)
        assert result == 1
