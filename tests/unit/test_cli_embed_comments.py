"""cli.embed_comments の単体テスト."""

from __future__ import annotations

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

    def test_backfill_from_parsed(self, mocker: MockerFixture) -> None:
        """backfill_from が date に変換されて渡される."""
        mock_embedder = MagicMock()
        mock_embedder.run.return_value = 5
        mocker.patch(
            "jvstable.ml.embedder.CommentEmbedder",
            return_value=mock_embedder,
        )
        result = embed_comments(backfill_from="2016-01-01", log_file=None)
        assert result == 0
        call_kwargs = mock_embedder.run.call_args.kwargs
        assert call_kwargs["since"].isoformat() == "2016-01-01"

    def test_target_column_passed(self, mocker: MockerFixture) -> None:
        """target_column が渡される."""
        mock_embedder = MagicMock()
        mock_embedder.run.return_value = 3
        mocker.patch(
            "jvstable.ml.embedder.CommentEmbedder",
            return_value=mock_embedder,
        )
        result = embed_comments(target_column="kb_stable_comment", log_file=None)
        assert result == 0
        call_kwargs = mock_embedder.run.call_args.kwargs
        assert call_kwargs["target_column"] == "kb_stable_comment"

    def test_exception_returns_one(self, mocker: MockerFixture) -> None:
        """例外発生時は 1 を返す."""
        mocker.patch(
            "jvstable.ml.embedder.CommentEmbedder",
            side_effect=RuntimeError("モデルロードエラー"),
        )
        result = embed_comments(log_file=None)
        assert result == 1
