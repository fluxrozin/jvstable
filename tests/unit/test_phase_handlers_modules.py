"""orchestration.phases の個別ハンドラーモジュール（0% カバレッジ）のテスト.

各ハンドラーモジュールが _handlers.py から正しくインポートしていることを確認する。
"""

from __future__ import annotations


class TestBreedingHandler:
    """breeding_handler モジュールのテスト."""

    def test_exports_handle_breeding_record(self) -> None:
        from jvstable.orchestration.phases.breeding_handler import (
            handle_breeding_record,
        )

        assert callable(handle_breeding_record)

    def test_all_attribute(self) -> None:
        from jvstable.orchestration.phases import breeding_handler

        assert "handle_breeding_record" in breeding_handler.__all__


class TestCourseHandler:
    """course_handler モジュールのテスト."""

    def test_exports_handle_courses_record(self) -> None:
        from jvstable.orchestration.phases.course_handler import (
            handle_courses_record,
        )

        assert callable(handle_courses_record)

    def test_all_attribute(self) -> None:
        from jvstable.orchestration.phases import course_handler

        assert "handle_courses_record" in course_handler.__all__


class TestJgHandler:
    """jg_handler モジュールのテスト."""

    def test_exports_handle_jg_record(self) -> None:
        from jvstable.orchestration.phases.jg_handler import handle_jg_record

        assert callable(handle_jg_record)

    def test_all_attribute(self) -> None:
        from jvstable.orchestration.phases import jg_handler

        assert "handle_jg_record" in jg_handler.__all__


class TestMastersHandler:
    """masters_handler モジュールのテスト."""

    def test_exports_handle_master_record(self) -> None:
        from jvstable.orchestration.phases.masters_handler import (
            handle_master_record,
        )

        assert callable(handle_master_record)

    def test_all_attribute(self) -> None:
        from jvstable.orchestration.phases import masters_handler

        assert "handle_master_record" in masters_handler.__all__


class TestMiningHandler:
    """mining_handler モジュールのテスト."""

    def test_exports_handle_mining_record(self) -> None:
        from jvstable.orchestration.phases.mining_handler import (
            handle_mining_record,
        )

        assert callable(handle_mining_record)

    def test_all_attribute(self) -> None:
        from jvstable.orchestration.phases import mining_handler

        assert "handle_mining_record" in mining_handler.__all__


class TestOddsHandler:
    """odds_handler モジュールのテスト."""

    def test_exports_handle_odds_record(self) -> None:
        from jvstable.orchestration.phases.odds_handler import handle_odds_record

        assert callable(handle_odds_record)

    def test_all_attribute(self) -> None:
        from jvstable.orchestration.phases import odds_handler

        assert "handle_odds_record" in odds_handler.__all__


class TestRaceHandler:
    """race_handler モジュールのテスト."""

    def test_exports_handle_race_record(self) -> None:
        from jvstable.orchestration.phases.race_handler import handle_race_record

        assert callable(handle_race_record)

    def test_exports_race_in_date_range(self) -> None:
        from jvstable.orchestration.phases.race_handler import _race_in_date_range

        assert callable(_race_in_date_range)

    def test_all_attribute(self) -> None:
        from jvstable.orchestration.phases import race_handler

        assert "handle_race_record" in race_handler.__all__
        assert "_race_in_date_range" in race_handler.__all__


class TestScheduleHandler:
    """schedule_handler モジュールのテスト."""

    def test_exports_handle_schedule_record(self) -> None:
        from jvstable.orchestration.phases.schedule_handler import (
            handle_schedule_record,
        )

        assert callable(handle_schedule_record)

    def test_all_attribute(self) -> None:
        from jvstable.orchestration.phases import schedule_handler

        assert "handle_schedule_record" in schedule_handler.__all__


class TestTrainingHandler:
    """training_handler モジュールのテスト."""

    def test_exports_handle_training_record(self) -> None:
        from jvstable.orchestration.phases.training_handler import (
            handle_training_record,
        )

        assert callable(handle_training_record)

    def test_all_attribute(self) -> None:
        from jvstable.orchestration.phases import training_handler

        assert "handle_training_record" in training_handler.__all__
