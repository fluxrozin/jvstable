"""orchestration.metrics モジュールの単体テスト."""

from __future__ import annotations

from datetime import date

from jvstable.orchestration.metrics import (
    MetricsCollector,
    PhaseMetricsContext,
    emit_phase_metrics,
    format_elapsed,
    log_bottleneck_summary,
    log_phase_completion,
    log_processing_summary,
    with_phase_metrics,
)


# --- format_elapsed ---


class TestFormatElapsed:
    """format_elapsed のテスト."""

    def test_zero(self) -> None:
        """0秒."""
        assert format_elapsed(0) == "0.0秒"

    def test_negative(self) -> None:
        """負数は 0秒."""
        assert format_elapsed(-5) == "0秒"

    def test_seconds_only(self) -> None:
        """秒のみ."""
        assert format_elapsed(30.5) == "30.5秒"

    def test_minutes_and_seconds(self) -> None:
        """分と秒."""
        result = format_elapsed(90.2)
        assert "1分" in result
        assert "30.2秒" in result

    def test_hours(self) -> None:
        """時間."""
        result = format_elapsed(3661.0)
        assert "1時間" in result
        assert "1分" in result

    def test_days(self) -> None:
        """日."""
        result = format_elapsed(86400 + 3600 + 60 + 1)
        assert "1日" in result
        assert "1時間" in result
        assert "1分" in result


# --- emit_phase_metrics ---


class TestEmitPhaseMetrics:
    """emit_phase_metrics のテスト."""

    def test_returns_metrics_dict(self) -> None:
        """メトリクス辞書を返す."""
        result = emit_phase_metrics(
            "masters", 10.5, date(2024, 1, 1), date(2024, 1, 31)
        )
        assert result["event"] == "phase_metrics"
        assert result["phase"] == "masters"
        assert result["elapsed_sec"] == 10.5
        assert result["start_date"] == "2024-01-01"
        assert result["end_date"] == "2024-01-31"

    def test_with_record_counts(self) -> None:
        """record_count_by_spec が含まれる."""
        counts = {"RA": 10, "SE": 50}
        result = emit_phase_metrics(
            "races", 5.0, date(2024, 1, 1), date(2024, 1, 31), counts
        )
        assert result["record_count_by_spec"] == {"RA": 10, "SE": 50}

    def test_without_record_counts(self) -> None:
        """record_count_by_spec が None のとき空辞書."""
        result = emit_phase_metrics("races", 5.0, date(2024, 1, 1), date(2024, 1, 31))
        assert result["record_count_by_spec"] == {}


# --- MetricsCollector ---


class TestMetricsCollector:
    """MetricsCollector のテスト."""

    def test_init(self) -> None:
        """初期化時はカウントが空."""
        mc = MetricsCollector()
        assert mc.get_counts() == {}

    def test_increment(self) -> None:
        """カウントが増加する."""
        mc = MetricsCollector()
        mc.increment("RA")
        mc.increment("RA", 2)
        mc.increment("SE")
        assert mc.get_counts() == {"RA": 3, "SE": 1}

    def test_reset(self) -> None:
        """リセットでカウントがクリアされる."""
        mc = MetricsCollector()
        mc.increment("RA", 5)
        mc.reset()
        assert mc.get_counts() == {}

    def test_emit(self) -> None:
        """emit がメトリクスを出力する."""
        mc = MetricsCollector()
        mc.increment("RA", 10)
        result = mc.emit("races", 5.0, date(2024, 1, 1), date(2024, 1, 31))
        assert result["phase"] == "races"
        assert result["record_count_by_spec"]["RA"] == 10


# --- log_bottleneck_summary ---


class TestLogBottleneckSummary:
    """log_bottleneck_summary のテスト."""

    def test_normal_case(self) -> None:
        """正常ケースでエラーなく実行できる."""
        log_bottleneck_summary("races", 100.0, 60.0)

    def test_zero_elapsed(self) -> None:
        """phase_elapsed が 0 のとき 0% として処理される."""
        log_bottleneck_summary("races", 0.0, 0.0)

    def test_negative_elapsed(self) -> None:
        """phase_elapsed が負のとき."""
        log_bottleneck_summary("races", -1.0, 0.0)

    def test_with_parse_and_db(self) -> None:
        """parse_elapsed と db_elapsed を指定したケース."""
        log_bottleneck_summary(
            "masters", 100.0, 30.0, parse_elapsed=20.0, db_elapsed=50.0
        )

    def test_with_parse_and_db_races(self) -> None:
        """phase=races で parse_elapsed と db_elapsed を指定."""
        log_bottleneck_summary(
            "races", 100.0, 30.0, parse_elapsed=20.0, db_elapsed=50.0
        )


# --- log_processing_summary ---


class TestLogProcessingSummary:
    """log_processing_summary のテスト."""

    def test_normal_case(self) -> None:
        """正常ケース."""
        log_processing_summary("DIFF", "masters", {"UM": 100, "KS": 50})

    def test_empty_record_counts(self) -> None:
        """空の record_count_by_spec では何も出力しない."""
        log_processing_summary("DIFF", "masters", {})


# --- log_phase_completion ---


class TestLogPhaseCompletion:
    """log_phase_completion のテスト."""

    def test_without_total(self) -> None:
        """total_record_count なし."""
        log_phase_completion("races", 10, 20, 1000, 30.0)

    def test_with_total(self) -> None:
        """total_record_count あり."""
        log_phase_completion("races", 10, 20, 1000, 30.0, total_record_count=5000)

    def test_zero_elapsed(self) -> None:
        """elapsed が 0."""
        log_phase_completion("races", 10, 20, 1000, 0.0)


# --- with_phase_metrics (デコレータ) ---


class TestWithPhaseMetrics:
    """with_phase_metrics のテスト."""

    def test_decorator_returns_result(self) -> None:
        """デコレータ対象関数の戻り値がそのまま返る."""

        @with_phase_metrics("races", date(2024, 1, 1), date(2024, 1, 31))
        def dummy_func() -> dict[str, int]:
            return {"RA": 10, "SE": 50}

        result = dummy_func()
        assert result == {"RA": 10, "SE": 50}

    def test_decorator_with_non_dict_result(self) -> None:
        """戻り値が dict でない場合もエラーにならない."""

        @with_phase_metrics("races", date(2024, 1, 1), date(2024, 1, 31))
        def dummy_func() -> int:
            return 42

        result = dummy_func()
        assert result == 42

    def test_decorator_raises_on_exception(self) -> None:
        """例外発生時は再送出される."""
        import pytest

        @with_phase_metrics("races", date(2024, 1, 1), date(2024, 1, 31))
        def failing_func() -> None:
            raise ValueError("test error")

        with pytest.raises(ValueError, match="test error"):
            failing_func()

    def test_decorator_without_dates(self) -> None:
        """start_date/end_date を省略した場合."""

        @with_phase_metrics("races")
        def dummy_func() -> dict[str, int]:
            return {"RA": 5}

        result = dummy_func()
        assert result == {"RA": 5}


# --- PhaseMetricsContext ---


class TestPhaseMetricsContext:
    """PhaseMetricsContext のテスト."""

    def test_context_manager_success(self) -> None:
        """成功時にメトリクスが出力される."""
        with PhaseMetricsContext("races", date(2024, 1, 1), date(2024, 1, 31)) as ctx:
            ctx.record_counts = {"RA": 10}

    def test_context_manager_failure(self) -> None:
        """失敗時にエラーログが出力される."""
        import pytest

        with pytest.raises(RuntimeError, match="ctx error"):
            with PhaseMetricsContext("races", date(2024, 1, 1), date(2024, 1, 31)):
                raise RuntimeError("ctx error")

    def test_context_manager_empty_record_counts(self) -> None:
        """record_counts が空の場合."""
        with PhaseMetricsContext("races", date(2024, 1, 1), date(2024, 1, 31)) as ctx:
            pass
        assert ctx.record_counts == {}
