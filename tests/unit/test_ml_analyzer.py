"""ml.analyzer の単体テスト."""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock

from dirty_equals import IsPositiveInt
from pytest_mock import MockerFixture

from jvstable.ml.analyzer import CommentAnalyzer, _is_insufficient_quota_error
from jvstable.ml.prompts import (
    PROMPT_VERSION,
    RaceStableCommentResult,
    RaceTrainingAnalysisResult,
)


class TestCommentAnalyzerInit:
    """CommentAnalyzer の初期化テスト."""

    def test_default_values(self, mocker: MockerFixture) -> None:
        """デフォルト値で初期化できる."""
        mocker.patch.dict("os.environ", {}, clear=True)
        analyzer = CommentAnalyzer()
        assert analyzer.llm_model == "gpt-5-nano-2025-08-07"
        assert analyzer.prompt_version == PROMPT_VERSION
        assert analyzer.dry_run is False
        assert analyzer.batch_mode is False
        assert analyzer.reasoning_effort == "medium"
        assert analyzer.store is False

    def test_custom_values(self) -> None:
        """カスタム値で初期化できる."""
        analyzer = CommentAnalyzer(
            llm_model="gpt-5-nano-2025-08-07",
            prompt_version="v2.0",
            dry_run=True,
            batch_mode=True,
            reasoning_effort="medium",
            store=True,
        )
        assert analyzer.llm_model == "gpt-5-nano-2025-08-07"
        assert analyzer.prompt_version == "v2.0"
        assert analyzer.dry_run is True
        assert analyzer.batch_mode is True
        assert analyzer.reasoning_effort == "medium"
        assert analyzer.store is True

    def test_model_from_env(self, mocker: MockerFixture) -> None:
        """環境変数 OPENAI_MODEL からモデル名を取得する."""
        mocker.patch.dict("os.environ", {"OPENAI_MODEL": "gpt-5-nano-test"})
        analyzer = CommentAnalyzer()
        assert analyzer.llm_model == "gpt-5-nano-test"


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
    """call_llm のテスト（Responses API）."""

    def _make_mock_response(self, comments_data: list[dict]) -> MagicMock:
        """テスト用の Responses API レスポンスモックを作成する."""
        from jvstable.ml.prompts import StableCommentResult

        mock_items = [StableCommentResult(**d) for d in comments_data]
        mock_parsed = MagicMock()
        mock_parsed.comments = mock_items

        mock_response = MagicMock()
        mock_response.output_parsed = mock_parsed
        return mock_response

    def test_call_llm_returns_parsed_results(self, mocker: MockerFixture) -> None:
        """Responses API の応答を構造化結果として返す."""
        comments_data = [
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

        mock_response = self._make_mock_response(comments_data)
        mock_client = MagicMock()
        mock_client.responses.parse.return_value = mock_response

        analyzer = CommentAnalyzer()
        mocker.patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"})
        mocker.patch.object(analyzer, "_get_openai_client", return_value=mock_client)

        result = analyzer.call_llm("system", "user", "kb_stable_comment")
        assert len(result) == 1
        assert result[0]["horse_number"] == IsPositiveInt
        assert result[0]["confidence"] == 4

    def test_call_llm_uses_responses_parse(self, mocker: MockerFixture) -> None:
        """responses.parse() に正しいパラメータが渡される."""
        mock_response = self._make_mock_response(
            [
                {
                    "horse_number": 1,
                    "confidence": 3,
                    "prev_excuse": False,
                    "prev_excuse_type": None,
                    "improvement_expected": False,
                    "fit_mention": "none",
                    "equipment_change": False,
                    "temperament_concern": False,
                    "rest_context": "none",
                    "gate_concern": False,
                    "health_concern": False,
                    "body_mention": "none",
                }
            ]
        )
        mock_client = MagicMock()
        mock_client.responses.parse.return_value = mock_response

        analyzer = CommentAnalyzer()
        mocker.patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"})
        mocker.patch.object(analyzer, "_get_openai_client", return_value=mock_client)

        analyzer.call_llm("system_prompt", "user_prompt", "kb_stable_comment")

        call_kwargs = mock_client.responses.parse.call_args.kwargs
        assert call_kwargs["model"] == "gpt-5-nano-2025-08-07"
        assert call_kwargs["text_format"] is RaceStableCommentResult
        assert call_kwargs["instructions"] == "system_prompt"
        assert call_kwargs["input"] == [{"role": "user", "content": "user_prompt"}]
        assert call_kwargs["reasoning"] == {"effort": "medium"}
        assert call_kwargs["store"] is False

    def test_call_llm_custom_reasoning_effort(self, mocker: MockerFixture) -> None:
        """reasoning_effort のカスタム値が渡される."""
        mock_response = self._make_mock_response(
            [
                {
                    "horse_number": 1,
                    "confidence": 3,
                    "prev_excuse": False,
                    "prev_excuse_type": None,
                    "improvement_expected": False,
                    "fit_mention": "none",
                    "equipment_change": False,
                    "temperament_concern": False,
                    "rest_context": "none",
                    "gate_concern": False,
                    "health_concern": False,
                    "body_mention": "none",
                }
            ]
        )
        mock_client = MagicMock()
        mock_client.responses.parse.return_value = mock_response

        analyzer = CommentAnalyzer(reasoning_effort="high", store=True)
        mocker.patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"})
        mocker.patch.object(analyzer, "_get_openai_client", return_value=mock_client)

        analyzer.call_llm("system", "user", "kb_stable_comment")

        call_kwargs = mock_client.responses.parse.call_args.kwargs
        assert call_kwargs["reasoning"] == {"effort": "high"}
        assert call_kwargs["store"] is True

    def test_call_llm_training_analysis_schema(self, mocker: MockerFixture) -> None:
        """training_analysis 用のラッパースキーマが渡される."""
        from jvstable.ml.prompts import TrainingAnalysisResult

        mock_items = [
            TrainingAnalysisResult(
                horse_number=1,
                overall_score=3,
                fitness_trend="stable",
                intensity="moderate",
                movement_score=3,
            )
        ]
        mock_parsed = MagicMock()
        mock_parsed.comments = mock_items
        mock_response = MagicMock()
        mock_response.output_parsed = mock_parsed

        mock_client = MagicMock()
        mock_client.responses.parse.return_value = mock_response

        analyzer = CommentAnalyzer()
        mocker.patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"})
        mocker.patch.object(analyzer, "_get_openai_client", return_value=mock_client)

        analyzer.call_llm("system", "user", "kb_training_analysis")

        call_kwargs = mock_client.responses.parse.call_args.kwargs
        assert call_kwargs["text_format"] is RaceTrainingAnalysisResult

    def test_call_llm_returns_empty_on_refusal(self, mocker: MockerFixture) -> None:
        """output_parsed が None（refusal）の場合は空リストを返す."""
        mock_response = MagicMock()
        mock_response.output_parsed = None

        mock_client = MagicMock()
        mock_client.responses.parse.return_value = mock_response

        analyzer = CommentAnalyzer()
        mocker.patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"})
        mocker.patch.object(analyzer, "_get_openai_client", return_value=mock_client)

        result = analyzer.call_llm("system", "user", "kb_stable_comment")
        assert result == []


class TestFetchTargetRaces:
    """fetch_target_races のテスト."""

    def test_specific_race_id_returns_as_is(self) -> None:
        """race_id を指定した場合はそのまま返す."""
        analyzer = CommentAnalyzer()
        result = analyzer.fetch_target_races(
            "kb_stable_comment", race_id="202601010101"
        )
        assert result == ["202601010101"]

    def test_invalid_target_column_raises(self) -> None:
        """許可リスト外の target_column は ValueError を送出する."""
        import pytest

        analyzer = CommentAnalyzer()
        with pytest.raises(ValueError, match="不正な target_column"):
            analyzer.fetch_target_races("invalid_column")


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


class TestBuildRequestBody:
    """_build_request_body のテスト（通常 / バッチ共通ボディ）."""

    def test_body_contains_all_required_fields(self) -> None:
        """共通ボディに必要なフィールドがすべて含まれる."""
        analyzer = CommentAnalyzer()
        body = analyzer._build_request_body("sys", "usr", "kb_stable_comment")

        assert body["model"] == "gpt-5-nano-2025-08-07"
        assert body["instructions"] == "sys"
        assert body["input"] == [{"role": "user", "content": "usr"}]
        assert body["text"]["format"]["type"] == "json_schema"
        assert body["text"]["format"]["strict"] is True
        assert body["reasoning"] == {"effort": "medium"}
        assert body["store"] is False

    def test_body_schema_name_matches_wrapper_model(self) -> None:
        """スキーマ名がラッパーモデル名と一致する."""
        analyzer = CommentAnalyzer()

        body_stable = analyzer._build_request_body("s", "u", "kb_stable_comment")
        assert body_stable["text"]["format"]["name"] == "RaceStableCommentResult"

        body_training = analyzer._build_request_body("s", "u", "kb_training_analysis")
        assert body_training["text"]["format"]["name"] == "RaceTrainingAnalysisResult"

    def test_body_schema_is_strict_compatible(self) -> None:
        """スキーマが OpenAI strict モード互換（additionalProperties, required）."""
        analyzer = CommentAnalyzer()
        body = analyzer._build_request_body("s", "u", "kb_stable_comment")
        schema = body["text"]["format"]["schema"]

        # トップレベルに additionalProperties: false が必要
        assert schema.get("additionalProperties") is False

        # ネストされたオブジェクト定義にも additionalProperties: false が必要
        for _name, defn in schema.get("$defs", {}).items():
            if defn.get("type") == "object":
                assert defn.get("additionalProperties") is False, (
                    f"$defs/{_name} に additionalProperties: false がない"
                )

        # default を持つプロパティが required に含まれている
        stable_def = schema["$defs"]["StableCommentResult"]
        props = stable_def["properties"]
        required = stable_def["required"]
        for prop_name in props:
            assert prop_name in required, (
                f"プロパティ {prop_name} が required に含まれていない"
            )

        # default 値が残っていない
        for prop_name, prop_schema in props.items():
            assert "default" not in prop_schema, (
                f"プロパティ {prop_name} に default が残っている"
            )

    def test_batch_and_online_share_same_body(self) -> None:
        """バッチと通常 API で同一のリクエストボディが使われる."""
        analyzer = CommentAnalyzer()
        body_direct = analyzer._build_request_body("sys", "usr", "kb_stable_comment")
        batch_req = analyzer._build_batch_request(
            "202601010101", "kb_stable_comment", "sys", "usr"
        )
        assert batch_req["body"] == body_direct


class TestBuildBatchRequest:
    """_build_batch_request のテスト（Batch API エンベロープ）."""

    def test_build_batch_request_envelope(self) -> None:
        """バッチリクエストが Batch API エンベロープで包まれる."""
        analyzer = CommentAnalyzer()
        req = analyzer._build_batch_request(
            "202601010101",
            "kb_stable_comment",
            "system prompt",
            "[1] test comment",
        )
        assert req["custom_id"] == "202601010101-kb_stable_comment"
        assert req["method"] == "POST"
        assert req["url"] == "/v1/responses"
        assert "body" in req


class TestExtractTextFromResponseBody:
    """_extract_text_from_response_body のテスト."""

    def test_extracts_text_from_valid_response(self) -> None:
        """Responses API のレスポンスからテキストを抽出する."""
        from jvstable.ml.analyzer import _extract_text_from_response_body

        body = {
            "output": [
                {
                    "type": "message",
                    "content": [
                        {"type": "output_text", "text": '{"comments": []}'},
                    ],
                }
            ]
        }
        result = _extract_text_from_response_body(body)
        assert result == '{"comments": []}'

    def test_returns_none_for_empty_output(self) -> None:
        """output が空の場合は None を返す."""
        from jvstable.ml.analyzer import _extract_text_from_response_body

        assert _extract_text_from_response_body({"output": []}) is None

    def test_returns_none_for_missing_output(self) -> None:
        """output キーがない場合は None を返す."""
        from jvstable.ml.analyzer import _extract_text_from_response_body

        assert _extract_text_from_response_body({}) is None


class TestRunModeSelection:
    """run メソッドのモード選択テスト."""

    def test_online_mode_calls_process_race(self, mocker: MockerFixture) -> None:
        """batch_mode=False のとき process_race が呼ばれる."""
        analyzer = CommentAnalyzer(batch_mode=False)
        mocker.patch.object(
            analyzer, "fetch_target_races", return_value=["202601010101"]
        )
        mock_process = mocker.patch.object(analyzer, "process_race", return_value=5)

        total = analyzer.run(target_column="kb_stable_comment")
        assert total == 5
        mock_process.assert_called_once_with("202601010101", "kb_stable_comment")

    def test_batch_mode_calls_run_batch(self, mocker: MockerFixture) -> None:
        """batch_mode=True のとき _run_batch が呼ばれる."""
        analyzer = CommentAnalyzer(batch_mode=True)
        mock_batch = mocker.patch.object(analyzer, "_run_batch", return_value=100)

        total = analyzer.run(target_column="kb_stable_comment")
        assert total == 100
        mock_batch.assert_called_once()


class TestRetryFailedOnline:
    """_retry_failed_online のテスト."""

    def test_quota_error_stops_retry_loop(self, mocker: MockerFixture) -> None:
        """insufficient_quota を検知したら残件リトライを中断する."""
        analyzer = CommentAnalyzer()

        class DummyQuotaError(Exception):
            def __init__(self) -> None:
                super().__init__("insufficient_quota")
                self.code = "insufficient_quota"

        mock_process = mocker.patch.object(
            analyzer,
            "process_race",
            side_effect=DummyQuotaError(),
        )

        total = analyzer._retry_failed_online(
            ["202601010101-kb_stable_comment", "202601010102-kb_stable_comment"],
            {},
        )

        assert total == 0
        assert mock_process.call_count == 1

    def test_non_quota_error_continues_retry(self, mocker: MockerFixture) -> None:
        """quota 以外の例外はログ出力して次のリトライに進む."""
        analyzer = CommentAnalyzer()
        mock_process = mocker.patch.object(
            analyzer,
            "process_race",
            side_effect=[RuntimeError("temporary"), 3],
        )

        total = analyzer._retry_failed_online(
            ["202601010101-kb_stable_comment", "202601010102-kb_stable_comment"],
            {},
        )

        assert total == 3
        assert mock_process.call_count == 2


class TestInsufficientQuotaDetection:
    """_is_insufficient_quota_error のテスト."""

    def test_detect_by_code_attribute(self) -> None:
        """例外の code 属性が insufficient_quota なら True."""

        class DummyQuotaError(Exception):
            def __init__(self) -> None:
                super().__init__("rate limited")
                self.code = "insufficient_quota"

        assert _is_insufficient_quota_error(DummyQuotaError()) is True

    def test_detect_by_error_message(self) -> None:
        """例外メッセージに insufficient_quota があれば True."""
        assert _is_insufficient_quota_error(RuntimeError("INSUFFICIENT_QUOTA")) is True

    def test_non_quota_error(self) -> None:
        """quota 以外は False."""
        assert _is_insufficient_quota_error(RuntimeError("timeout")) is False
