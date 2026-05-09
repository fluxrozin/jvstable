"""ml.embedder の単体テスト."""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock

import numpy as np
import pytest
from pytest_mock import MockerFixture

from sqlalchemy.exc import OperationalError

from jvstable.ml.embedder import (
    CommentEmbedder,
    _is_transient_postgresql_disconnect,
    _with_pg_transient_retry,
)


class TestTransientPostgresqlDisconnect:
    """PostgreSQL 一時切断の判定・リトライ."""

    def test_shutdown_message_is_transient(self) -> None:
        """シャットダウン中メッセージを一時エラーとみなす."""
        exc = OperationalError(
            "INSERT ...",
            {},
            Exception("FATAL:  the database system is shutting down\n"),
        )
        assert _is_transient_postgresql_disconnect(exc)

    def test_syntax_error_not_transient(self) -> None:
        """SQL の文法エラーは一時エラーとしない."""
        exc = OperationalError(
            "SELECT ...",
            {},
            Exception('syntax error at or near "from"'),
        )
        assert not _is_transient_postgresql_disconnect(exc)

    def test_retry_succeeds_after_transient_failure(
        self, mocker: MockerFixture
    ) -> None:
        """切断系 OperationalError のあとに成功したら結果を返す."""
        mocker.patch("jvstable.ml.embedder.time.sleep")
        calls = 0

        def fn() -> int:
            nonlocal calls
            calls += 1
            if calls == 1:
                raise OperationalError(
                    "stmt",
                    {},
                    Exception("server closed the connection unexpectedly"),
                )
            return 42

        assert _with_pg_transient_retry(fn, log_context="test") == 42
        assert calls == 2

    def test_retry_skips_when_not_transient(self, mocker: MockerFixture) -> None:
        """切断以外の OperationalError は即座に伝播する."""
        mocker.patch("jvstable.ml.embedder.time.sleep")

        def fn() -> None:
            raise OperationalError(
                "stmt",
                {},
                Exception('relation "no_such_tbl" does not exist'),
            )

        with pytest.raises(OperationalError, match="no_such_tbl"):
            _with_pg_transient_retry(fn, log_context="test")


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


class TestFetchTargetRaces:
    """fetch_target_races のテスト."""

    def test_specific_race_id_returns_as_is(self) -> None:
        """race_id を指定した場合はそのまま返す."""
        embedder = CommentEmbedder()
        result = embedder.fetch_target_races(
            "kb_stable_comment_extracted", race_id="202601010101"
        )
        assert result == ["202601010101"]

    def test_invalid_target_column_raises(self) -> None:
        """許可リスト外の target_column は ValueError を送出する."""
        import pytest

        embedder = CommentEmbedder()
        with pytest.raises(ValueError, match="不正な target_column"):
            embedder.fetch_target_races("invalid_column")


class TestProcessRace:
    """process_race のテスト."""

    def test_no_comments_returns_zero(self, mocker: MockerFixture) -> None:
        """コメントがない場合は 0 を返す."""
        embedder = CommentEmbedder()
        mocker.patch.object(embedder, "fetch_comments_for_race", return_value=[])
        result = embedder.process_race("202601010101", "kb_stable_comment_extracted")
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

        result = embedder.process_race("202601010101", "kb_stable_comment_extracted")
        assert result == 2
        mock_encode.assert_called_once_with(["テスト1", "テスト2"])
        mock_save.assert_called_once_with(
            "202601010101", "kb_stable_comment_extracted", comments, vectors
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
            "202601010101", "kb_stable_comment_extracted", comments, vectors
        )
        assert saved == 1
        assert mock_conn.execute.call_count == 1


class TestGetModelOfflineFallback:
    """_get_model のオフラインフォールバックのテスト.

    sentence_transformers の実インポート（torch 等の重い依存）を回避するため、
    sys.modules にフェイクモジュールを差し込んでテストする。
    """

    @staticmethod
    def _fake_st_module(mock_cls: MagicMock) -> MagicMock:
        """SentenceTransformer をモックした偽 sentence_transformers モジュールを生成する."""
        fake_mod = MagicMock()
        fake_mod.SentenceTransformer = mock_cls
        return fake_mod

    def test_offline_fallback_downloads_on_cache_miss(
        self, mocker: MockerFixture
    ) -> None:
        """HF_HUB_OFFLINE=1 でキャッシュ未取得時はオンラインに切り替えてダウンロードする."""
        mocker.patch.dict("os.environ", {"HF_HUB_OFFLINE": "1"})

        call_count = 0

        def _side_effect(model_name: str) -> MagicMock:
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise OSError("Connection error")
            return MagicMock()

        mock_cls = MagicMock(side_effect=_side_effect)
        mocker.patch.dict(
            "sys.modules",
            {"sentence_transformers": self._fake_st_module(mock_cls)},
        )

        embedder = CommentEmbedder()
        import os

        model = embedder._get_model()

        assert model is not None
        assert mock_cls.call_count == 2
        assert os.environ["HF_HUB_OFFLINE"] == "1"

    def test_offline_fallback_restores_env_on_retry_failure(
        self, mocker: MockerFixture
    ) -> None:
        """リトライも失敗した場合でも HF_HUB_OFFLINE を復元する."""
        mocker.patch.dict("os.environ", {"HF_HUB_OFFLINE": "1"})
        mock_cls = MagicMock(side_effect=OSError("Connection error"))
        mocker.patch.dict(
            "sys.modules",
            {"sentence_transformers": self._fake_st_module(mock_cls)},
        )

        embedder = CommentEmbedder()
        import os

        with pytest.raises(OSError, match="Connection error"):
            embedder._get_model()

        assert os.environ["HF_HUB_OFFLINE"] == "1"
        assert mock_cls.call_count == 2

    def test_oserror_without_offline_mode_raises(self, mocker: MockerFixture) -> None:
        """HF_HUB_OFFLINE 未設定時の OSError はそのまま送出する."""
        mocker.patch.dict("os.environ", {}, clear=False)
        mock_cls = MagicMock(side_effect=OSError("Model not found"))
        mocker.patch.dict(
            "sys.modules",
            {"sentence_transformers": self._fake_st_module(mock_cls)},
        )

        embedder = CommentEmbedder()

        with pytest.raises(OSError, match="Model not found"):
            embedder._get_model()
