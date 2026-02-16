"""ml.prompts の単体テスト."""

from __future__ import annotations

from jvstable.ml.prompts import (
    ANALYSIS_TARGET_COLUMNS,
    EMBEDDING_TARGET_COLUMNS,
    PROMPT_MAP,
    PROMPT_VERSION,
    STABLE_COMMENT_SYSTEM_PROMPT,
    TRAINING_ANALYSIS_SYSTEM_PROMPT,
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
        """ベクトル化対象カラムが 5 カラムである."""
        assert len(EMBEDDING_TARGET_COLUMNS) == 5
        assert "kb_training_brief" in EMBEDDING_TARGET_COLUMNS
        assert "nk_training_brief" in EMBEDDING_TARGET_COLUMNS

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
