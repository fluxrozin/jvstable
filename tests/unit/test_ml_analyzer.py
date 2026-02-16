"""ml.analyzer の単体テスト."""

from __future__ import annotations

import json
from datetime import date
from unittest.mock import MagicMock

from dirty_equals import IsPositiveInt
from pytest_mock import MockerFixture

from jvstable.ml.analyzer import CommentAnalyzer
from jvstable.ml.prompts import (
    PROMPT_VERSION,
    StableCommentResult,
    TrainingAnalysisResult,
)


class TestCommentAnalyzerInit:
    """CommentAnalyzer の初期化テスト."""

    def test_default_values(self, mocker: MockerFixture) -> None:
        """デフォルト値で初期化できる."""
        mocker.patch.dict("os.environ", {}, clear=True)
        analyzer = CommentAnalyzer()
        assert analyzer.llm_model == "gemini-2.5-flash"
        assert analyzer.prompt_version == PROMPT_VERSION
        assert analyzer.dry_run is False

    def test_custom_values(self) -> None:
        """カスタム値で初期化できる."""
        analyzer = CommentAnalyzer(
            llm_model="gemini-2.5-flash",
            prompt_version="v2.0",
            dry_run=True,
        )
        assert analyzer.llm_model == "gemini-2.5-flash"
        assert analyzer.prompt_version == "v2.0"
        assert analyzer.dry_run is True

    def test_model_from_env(self, mocker: MockerFixture) -> None:
        """環境変数 GEMINI_MODEL からモデル名を取得する."""
        mocker.patch.dict("os.environ", {"GEMINI_MODEL": "gemini-test"})
        analyzer = CommentAnalyzer()
        assert analyzer.llm_model == "gemini-test"


class TestBuildUserPrompt:
    """build_user_prompt のテスト."""

    def test_single_comment(self) -> None:
        """1 件のコメントからプロンプトを構築する."""
        analyzer = CommentAnalyzer()
        comments = [
            {"horse_number": 1, "comment": "状態は上々", "race_date": date(2026, 1, 1)},
        ]
        result = analyzer.build_user_prompt(comments)
        assert result == "[1] 状態は上々"

    def test_multiple_comments(self) -> None:
        """複数コメントを馬番付きで連結する."""
        analyzer = CommentAnalyzer()
        comments = [
            {"horse_number": 1, "comment": "コメント1", "race_date": date(2026, 1, 1)},
            {"horse_number": 2, "comment": "コメント2", "race_date": date(2026, 1, 1)},
            {"horse_number": 3, "comment": "コメント3", "race_date": date(2026, 1, 1)},
        ]
        result = analyzer.build_user_prompt(comments)
        assert result == "[1] コメント1\n[2] コメント2\n[3] コメント3"


class TestProcessRaceDryRun:
    """process_race のドライラン テスト."""

    def test_dry_run_returns_zero(self, mocker: MockerFixture) -> None:
        """dry_run 時は API を呼ばず 0 を返す."""
        analyzer = CommentAnalyzer(dry_run=True)
        mocker.patch.object(
            analyzer,
            "fetch_comments_for_race",
            return_value=[
                {"horse_number": 1, "comment": "テスト", "race_date": date(2026, 1, 1)},
            ],
        )
        result = analyzer.process_race("202601010101", "kb_stable_comment")
        assert result == 0

    def test_no_comments_returns_zero(self, mocker: MockerFixture) -> None:
        """コメントがない場合は 0 を返す."""
        analyzer = CommentAnalyzer()
        mocker.patch.object(analyzer, "fetch_comments_for_race", return_value=[])
        result = analyzer.process_race("202601010101", "kb_stable_comment")
        assert result == 0


class TestCallLlm:
    """call_llm のテスト."""

    def test_call_llm_returns_parsed_json(self, mocker: MockerFixture) -> None:
        """Gemini API の応答を JSON パースして返す."""
        expected = [
            {
                "horse_number": 1,
                "confidence": 4,
                "prev_excuse": False,
                "prev_excuse_type": None,
                "improvement_expected": True,
                "fit_mention": "none",
                "equipment_change": False,
                "temperament_concern": False,
                "rest_context": "none",
                "gate_concern": False,
                "health_concern": False,
                "body_mention": "none",
            }
        ]

        mock_response = MagicMock()
        mock_response.text = json.dumps(expected)

        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = mock_response

        analyzer = CommentAnalyzer()
        mocker.patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"})
        mocker.patch(
            "jvstable.ml.analyzer.CommentAnalyzer._get_genai_model",
            return_value=mock_client,
        )

        result = analyzer.call_llm("system", "user", "kb_stable_comment")
        assert len(result) == 1
        assert result[0]["horse_number"] == IsPositiveInt
        assert result[0]["confidence"] == 4

    def test_call_llm_passes_response_schema(self, mocker: MockerFixture) -> None:
        """response_schema が config に渡される."""
        mock_response = MagicMock()
        mock_response.text = json.dumps([{"horse_number": 1, "confidence": 3}])

        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = mock_response

        analyzer = CommentAnalyzer()
        mocker.patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"})
        mocker.patch(
            "jvstable.ml.analyzer.CommentAnalyzer._get_genai_model",
            return_value=mock_client,
        )

        analyzer.call_llm("system", "user", "kb_stable_comment")

        call_kwargs = mock_client.models.generate_content.call_args
        config = call_kwargs.kwargs["config"]
        assert config["response_mime_type"] == "application/json"
        assert config["response_schema"] == list[StableCommentResult]

    def test_call_llm_training_analysis_schema(self, mocker: MockerFixture) -> None:
        """training_analysis 用のスキーマが渡される."""
        mock_response = MagicMock()
        mock_response.text = json.dumps([{"horse_number": 1, "overall_score": 3}])

        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = mock_response

        analyzer = CommentAnalyzer()
        mocker.patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"})
        mocker.patch(
            "jvstable.ml.analyzer.CommentAnalyzer._get_genai_model",
            return_value=mock_client,
        )

        analyzer.call_llm("system", "user", "kb_training_analysis")

        call_kwargs = mock_client.models.generate_content.call_args
        config = call_kwargs.kwargs["config"]
        assert config["response_schema"] == list[TrainingAnalysisResult]


class TestFetchUnprocessedRaces:
    """fetch_unprocessed_races のテスト."""

    def test_specific_race_id_returns_as_is(self) -> None:
        """race_id を指定した場合はそのまま返す."""
        analyzer = CommentAnalyzer()
        result = analyzer.fetch_unprocessed_races(
            "kb_stable_comment", race_id="202601010101"
        )
        assert result == ["202601010101"]


class TestSaveResults:
    """save_results のテスト."""

    def test_save_results_upserts(self, mocker: MockerFixture) -> None:
        """結果を DB に保存する."""
        mock_conn = MagicMock()
        mock_conn.__enter__ = MagicMock(return_value=mock_conn)
        mock_conn.__exit__ = MagicMock(return_value=False)

        mock_engine = MagicMock()
        mock_engine.begin.return_value = mock_conn

        analyzer = CommentAnalyzer()
        analyzer._engine = mock_engine

        results = [
            {"horse_number": 1, "confidence": 4},
            {"horse_number": 2, "confidence": 3},
        ]
        saved = analyzer.save_results(
            "202601010101",
            "kb_stable_comment",
            date(2026, 1, 1),
            results,
        )
        assert saved == 2
        assert mock_conn.execute.call_count == 2

    def test_save_results_skips_missing_horse_number(
        self, mocker: MockerFixture
    ) -> None:
        """horse_number がない結果はスキップする."""
        mock_conn = MagicMock()
        mock_conn.__enter__ = MagicMock(return_value=mock_conn)
        mock_conn.__exit__ = MagicMock(return_value=False)

        mock_engine = MagicMock()
        mock_engine.begin.return_value = mock_conn

        analyzer = CommentAnalyzer()
        analyzer._engine = mock_engine

        results = [{"confidence": 4}]
        saved = analyzer.save_results(
            "202601010101",
            "kb_stable_comment",
            date(2026, 1, 1),
            results,
        )
        assert saved == 0
