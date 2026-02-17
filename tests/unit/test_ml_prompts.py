"""ml.prompts の単体テスト."""

from __future__ import annotations

from jvstable.ml.prompts import (
    ANALYSIS_TARGET_COLUMNS,
    EMBEDDING_COLUMN_FALLBACKS,
    EMBEDDING_TARGET_COLUMNS,
    PROMPT_MAP,
    PROMPT_VERSION,
    RESPONSE_SCHEMA_MAP,
    STABLE_COMMENT_SYSTEM_PROMPT,
    TRAINING_ANALYSIS_SYSTEM_PROMPT,
    RaceStableCommentResult,
    RaceTrainingAnalysisResult,
    StableCommentResult,
    TrainingAnalysisResult,
)


class TestPromptConstants:
    """プロンプト定数のテスト."""

    def test_prompt_version_format(self) -> None:
        """プロンプトバージョンが v X.Y 形式である."""
        assert PROMPT_VERSION.startswith("v")
        parts = PROMPT_VERSION[1:].split(".")
        assert len(parts) == 2

    def test_analysis_target_columns(self) -> None:
        """構造化対象カラムが 3 カラムである."""
        assert len(ANALYSIS_TARGET_COLUMNS) == 3
        assert "kb_stable_comment" in ANALYSIS_TARGET_COLUMNS
        assert "nk_stable_comment" in ANALYSIS_TARGET_COLUMNS
        assert "kb_training_analysis" in ANALYSIS_TARGET_COLUMNS

    def test_embedding_target_columns(self) -> None:
        """ベクトル化対象カラムが 5 カラム（_extracted 版を含む）である."""
        assert len(EMBEDDING_TARGET_COLUMNS) == 5
        assert "kb_stable_comment_extracted" in EMBEDDING_TARGET_COLUMNS
        assert "nk_stable_comment_extracted" in EMBEDDING_TARGET_COLUMNS
        assert "kb_training_brief" in EMBEDDING_TARGET_COLUMNS
        assert "nk_training_brief" in EMBEDDING_TARGET_COLUMNS

    def test_embedding_column_fallbacks(self) -> None:
        """_extracted カラムにフォールバック先が定義されている."""
        assert (
            EMBEDDING_COLUMN_FALLBACKS["kb_stable_comment_extracted"]
            == "kb_stable_comment"
        )
        assert (
            EMBEDDING_COLUMN_FALLBACKS["nk_stable_comment_extracted"]
            == "nk_stable_comment"
        )
        assert EMBEDDING_COLUMN_FALLBACKS["kb_training_analysis"] is None
        assert set(EMBEDDING_COLUMN_FALLBACKS.keys()) == set(EMBEDDING_TARGET_COLUMNS)

    def test_prompt_map_keys_match_analysis_columns(self) -> None:
        """PROMPT_MAP のキーが構造化対象カラムと一致する."""
        assert set(PROMPT_MAP.keys()) == set(ANALYSIS_TARGET_COLUMNS)

    def test_stable_comment_shared_prompt(self) -> None:
        """kb/nk の stable_comment は同一プロンプトを共有する."""
        assert PROMPT_MAP["kb_stable_comment"] is PROMPT_MAP["nk_stable_comment"]

    def test_training_analysis_has_own_prompt(self) -> None:
        """training_analysis は独自プロンプトを持つ."""
        assert PROMPT_MAP["kb_training_analysis"] is not PROMPT_MAP["kb_stable_comment"]

    def test_stable_comment_prompt_has_fewshot(self) -> None:
        """stable_comment プロンプトに Few-Shot 例が含まれる."""
        assert "Few-Shot" in STABLE_COMMENT_SYSTEM_PROMPT
        assert "horse_number" in STABLE_COMMENT_SYSTEM_PROMPT
        assert "confidence" in STABLE_COMMENT_SYSTEM_PROMPT

    def test_training_analysis_prompt_has_fewshot(self) -> None:
        """training_analysis プロンプトに Few-Shot 例が含まれる."""
        assert "Few-Shot" in TRAINING_ANALYSIS_SYSTEM_PROMPT
        assert "overall_score" in TRAINING_ANALYSIS_SYSTEM_PROMPT
        assert "fitness_trend" in TRAINING_ANALYSIS_SYSTEM_PROMPT


class TestResponseSchemaMap:
    """RESPONSE_SCHEMA_MAP のテスト."""

    def test_schema_map_uses_wrapper_models(self) -> None:
        """RESPONSE_SCHEMA_MAP がラッパーモデルを返す."""
        assert RESPONSE_SCHEMA_MAP["kb_stable_comment"] is RaceStableCommentResult
        assert RESPONSE_SCHEMA_MAP["nk_stable_comment"] is RaceStableCommentResult
        assert RESPONSE_SCHEMA_MAP["kb_training_analysis"] is RaceTrainingAnalysisResult

    def test_schema_map_keys_match_analysis_columns(self) -> None:
        """RESPONSE_SCHEMA_MAP のキーが構造化対象カラムと一致する."""
        assert set(RESPONSE_SCHEMA_MAP.keys()) == set(ANALYSIS_TARGET_COLUMNS)


class TestWrapperModels:
    """ラッパー Pydantic モデルのテスト."""

    def test_race_stable_comment_result_wraps_list(self) -> None:
        """RaceStableCommentResult が StableCommentResult のリストを包む."""
        item = StableCommentResult(
            horse_number=1,
            confidence=3,
            prev_excuse=False,
            prev_excuse_type=None,
            improvement_expected=False,
            fit_mention="none",
            equipment_change=False,
            temperament_concern=False,
            rest_context="none",
            gate_concern=False,
            health_concern=False,
            body_mention="none",
        )
        wrapper = RaceStableCommentResult(comments=[item])
        assert len(wrapper.comments) == 1
        assert wrapper.comments[0].horse_number == 1
        assert wrapper.comments[0].confidence == 3

    def test_race_training_analysis_result_wraps_list(self) -> None:
        """RaceTrainingAnalysisResult が TrainingAnalysisResult のリストを包む."""
        item = TrainingAnalysisResult(
            horse_number=2,
            overall_score=4,
            fitness_trend="improving",
            intensity="moderate",
            movement_score=5,
        )
        wrapper = RaceTrainingAnalysisResult(comments=[item])
        assert len(wrapper.comments) == 1
        assert wrapper.comments[0].horse_number == 2
        assert wrapper.comments[0].overall_score == 4

    def test_wrapper_model_json_schema_generation(self) -> None:
        """ラッパーモデルから JSON Schema が生成できる."""
        schema = RaceStableCommentResult.model_json_schema()
        assert "properties" in schema
        assert "comments" in schema["properties"]

        schema_ta = RaceTrainingAnalysisResult.model_json_schema()
        assert "properties" in schema_ta
        assert "comments" in schema_ta["properties"]
