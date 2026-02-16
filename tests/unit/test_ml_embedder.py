"""ml.embedder の単体テスト."""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock

import numpy as np
from pytest_mock import MockerFixture

from jvstable.ml.embedder import CommentEmbedder


class TestCommentEmbedderInit:
    """CommentEmbedder の初期化テスト."""

    def test_default_model(self) -> None:
        """デフォルトのモデル名で初期化できる."""
        embedder = CommentEmbedder()
        assert embedder.embedding_model == "cl-nagoya/ruri-v3-70m"

    def test_custom_model(self) -> None:
        """カスタムモデル名で初期化できる."""
        embedder = CommentEmbedder(embedding_model="test-model")
        assert embedder.embedding_model == "test-model"

    def test_model_from_env(self, mocker: MockerFixture) -> None:
        """環境変数 EMBEDDING_MODEL からモデル名を取得する."""
        mocker.patch.dict("os.environ", {"EMBEDDING_MODEL": "env-model"})
        embedder = CommentEmbedder()
        assert embedder.embedding_model == "env-model"


class TestEncodeTexts:
    """encode_texts のテスト."""

    def test_encode_texts_adds_prefix(self, mocker: MockerFixture) -> None:
        """テキストに 'query: ' プレフィックスを付与してエンコードする."""
        mock_model = MagicMock()
        mock_model.encode.return_value = np.array([[0.1, 0.2, 0.3], [0.4, 0.5, 0.6]])

        embedder = CommentEmbedder()
        embedder._model = mock_model

        result = embedder.encode_texts(["テスト1", "テスト2"])

        mock_model.encode.assert_called_once_with(
            ["query: テスト1", "query: テスト2"],
            normalize_embeddings=True,
        )
        assert len(result) == 2
        assert len(result[0]) == 3

    def test_encode_texts_returns_list_of_lists(self, mocker: MockerFixture) -> None:
        """numpy 配列ではなく list[list[float]] を返す."""
        mock_model = MagicMock()
        mock_model.encode.return_value = np.array([[0.1, 0.2]])

        embedder = CommentEmbedder()
        embedder._model = mock_model

        result = embedder.encode_texts(["テスト"])
        assert isinstance(result, list)
        assert isinstance(result[0], list)


class TestFetchUnprocessedRaces:
    """fetch_unprocessed_races のテスト."""

    def test_specific_race_id_returns_as_is(self) -> None:
        """race_id を指定した場合はそのまま返す."""
        embedder = CommentEmbedder()
        result = embedder.fetch_unprocessed_races(
            "kb_stable_comment", race_id="202601010101"
        )
        assert result == ["202601010101"]


class TestProcessRace:
    """process_race のテスト."""

    def test_no_comments_returns_zero(self, mocker: MockerFixture) -> None:
        """コメントがない場合は 0 を返す."""
        embedder = CommentEmbedder()
        mocker.patch.object(embedder, "fetch_comments_for_race", return_value=[])
        result = embedder.process_race("202601010101", "kb_stable_comment")
        assert result == 0

    def test_process_race_encodes_and_saves(self, mocker: MockerFixture) -> None:
        """コメントをエンコードして保存する."""
        comments = [
            {"horse_number": 1, "comment": "テスト1", "race_date": date(2026, 1, 1)},
            {"horse_number": 2, "comment": "テスト2", "race_date": date(2026, 1, 1)},
        ]
        vectors = [[0.1, 0.2, 0.3], [0.4, 0.5, 0.6]]

        embedder = CommentEmbedder()
        mocker.patch.object(embedder, "fetch_comments_for_race", return_value=comments)
        mock_encode = mocker.patch.object(
            embedder, "encode_texts", return_value=vectors
        )
        mock_save = mocker.patch.object(embedder, "save_results", return_value=2)

        result = embedder.process_race("202601010101", "kb_stable_comment")
        assert result == 2
        mock_encode.assert_called_once_with(["テスト1", "テスト2"])
        mock_save.assert_called_once_with(
            "202601010101", "kb_stable_comment", comments, vectors
        )


class TestSaveResults:
    """save_results のテスト."""

    def test_save_results_upserts(self, mocker: MockerFixture) -> None:
        """結果を DB に保存する."""
        mock_conn = MagicMock()
        mock_conn.__enter__ = MagicMock(return_value=mock_conn)
        mock_conn.__exit__ = MagicMock(return_value=False)

        mock_engine = MagicMock()
        mock_engine.begin.return_value = mock_conn

        embedder = CommentEmbedder()
        embedder._engine = mock_engine

        comments = [
            {"horse_number": 1, "comment": "テスト", "race_date": date(2026, 1, 1)},
        ]
        vectors = [[0.1, 0.2, 0.3]]

        saved = embedder.save_results(
            "202601010101", "kb_stable_comment", comments, vectors
        )
        assert saved == 1
        assert mock_conn.execute.call_count == 1
