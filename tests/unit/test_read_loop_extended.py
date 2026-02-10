"""read_loop の拡張単体テスト.

log_file_progress, skip_to_resume_point, run_read_loop の分岐・シナリオをカバーする。
"""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock, patch

import pytest

from jvstable.orchestration import read_loop
from jvstable.orchestration.read_loop import (
    log_file_progress,
    run_read_loop,
    skip_to_resume_point,
)


# --- log_file_progress ---


def test_log_file_progress_final_elapsed_under_threshold_returns_early() -> None:
    """is_final=True かつ elapsed_file < 0.01 のとき早期 return しログを出さない."""
    with (
        patch(
            "jvstable.orchestration.read_loop.format_elapsed",
            return_value="0.00s",
        ),
        patch.object(read_loop.logger, "debug") as debug,
    ):
        log_file_progress(
            phase="races",
            reading_count=1,
            readcount=1,
            record_count=10,
            elapsed_file=0.005,
            jv_read_elapsed_file=0.0,
            phase_started_at=0.0,
            is_final=True,
        )
    debug.assert_not_called()


def test_log_file_progress_final_elapsed_at_least_threshold_logs_debug() -> None:
    """is_final=True かつ elapsed_file >= 0.01 のとき DEBUG で最終ファイルログを出す."""
    with (
        patch(
            "jvstable.orchestration.read_loop.format_elapsed",
            return_value="0.10s",
        ),
        patch.object(read_loop.logger, "debug") as debug,
    ):
        log_file_progress(
            phase="races",
            reading_count=1,
            readcount=1,
            record_count=10,
            elapsed_file=0.1,
            jv_read_elapsed_file=0.05,
            phase_started_at=0.0,
            is_final=True,
        )
    debug.assert_called_once()
    assert "最終ファイル" in debug.call_args[0][0]


def test_log_file_progress_prev_record_count_equal_with_filename_logs_debug() -> None:
    """prev_record_count == record_count かつ filename ありのとき DEBUG のみ出して return."""
    with (
        patch(
            "jvstable.orchestration.read_loop.format_elapsed",
            return_value="0.10s",
        ),
        patch.object(read_loop.logger, "debug") as debug,
        patch.object(read_loop.logger, "info") as info,
    ):
        log_file_progress(
            phase="races",
            reading_count=2,
            readcount=5,
            record_count=100,
            elapsed_file=0.1,
            jv_read_elapsed_file=0.05,
            phase_started_at=0.0,
            filename="file.jvd",
            prev_record_count=100,
        )
    debug.assert_called_once()
    assert "対象レコードなし" in debug.call_args[0][0]
    info.assert_not_called()


def test_log_file_progress_prev_record_count_equal_without_filename_returns_early() -> (
    None
):
    """prev_record_count == record_count かつ filename なしのとき DEBUG も出さず return."""
    with (
        patch(
            "jvstable.orchestration.read_loop.format_elapsed",
            return_value="0.10s",
        ),
        patch.object(read_loop.logger, "debug") as debug,
        patch.object(read_loop.logger, "info") as info,
    ):
        log_file_progress(
            phase="races",
            reading_count=2,
            readcount=5,
            record_count=100,
            elapsed_file=0.1,
            jv_read_elapsed_file=0.05,
            phase_started_at=0.0,
            filename=None,
            prev_record_count=100,
        )
    debug.assert_not_called()
    info.assert_not_called()


def test_log_file_progress_normal_with_total_record_count_logs_info() -> None:
    """通常進捗で total_record_count ありのとき DEBUG + INFO（総レコード数付き）を出す."""
    with (
        patch(
            "jvstable.orchestration.read_loop.format_elapsed",
            return_value="0.10s",
        ),
        patch(
            "jvstable.orchestration.read_loop.time.monotonic",
            return_value=10.0,
        ),
        patch.object(read_loop.logger, "debug") as debug,
        patch.object(read_loop.logger, "info") as info,
    ):
        log_file_progress(
            phase="races",
            reading_count=2,
            readcount=5,
            record_count=50,
            elapsed_file=0.1,
            jv_read_elapsed_file=0.05,
            phase_started_at=0.0,
            total_record_count=200,
            filename="f.jvd",
            is_final=False,
        )
    assert debug.call_count >= 1
    info.assert_called_once()
    assert "50/200" in info.call_args[0][1] or "50" in str(info.call_args)


def test_log_file_progress_normal_without_total_record_count_logs_info() -> None:
    """通常進捗で total_record_count なしのとき DEBUG + INFO（総数なし）を出す."""
    with (
        patch(
            "jvstable.orchestration.read_loop.format_elapsed",
            return_value="0.10s",
        ),
        patch(
            "jvstable.orchestration.read_loop.time.monotonic",
            return_value=10.0,
        ),
        patch.object(read_loop.logger, "debug") as debug,
        patch.object(read_loop.logger, "info") as info,
    ):
        log_file_progress(
            phase="races",
            reading_count=2,
            readcount=5,
            record_count=50,
            elapsed_file=0.1,
            jv_read_elapsed_file=0.05,
            phase_started_at=0.0,
            total_record_count=None,
            filename="f.jvd",
            is_final=False,
        )
    assert debug.call_count >= 1
    info.assert_called_once()
    assert "レコード処理済み" in info.call_args[0][0]


# --- skip_to_resume_point ---


def test_skip_to_resume_point_none_returns_zero() -> None:
    """resume_from_file_index が None のとき 0 を返し jv_read を呼ばない."""
    api = MagicMock()
    result = skip_to_resume_point(api, None)
    assert result == 0
    api.jv_read.assert_not_called()


def test_skip_to_resume_point_one_or_less_returns_zero() -> None:
    """resume_from_file_index が 1 以下のとき 0 を返す."""
    api = MagicMock()
    assert skip_to_resume_point(api, 0) == 0
    assert skip_to_resume_point(api, 1) == 0
    api.jv_read.assert_not_called()


def test_skip_to_resume_point_skips_until_resume_index() -> None:
    """resume_from_file_index が 3 のとき -1 を 2 回返すと 2 ファイルスキップして 2 を返す."""
    api = MagicMock()
    # 2 回ファイル切替 (-1) で reading_count が 2 になり、3-1=2 未満を抜ける
    api.jv_read.side_effect = [
        (-1, None, "f1.jvd"),
        (-1, None, "f2.jvd"),
    ]
    with patch(
        "jvstable.orchestration.read_loop.time.sleep",
    ):
        result = skip_to_resume_point(api, 3)
    assert result == 2
    assert api.jv_read.call_count == 2


def test_skip_to_resume_point_handles_minus_3_download_wait() -> None:
    """return_code -3（ダウンロード待ち）のとき sleep してリトライする."""
    api = MagicMock()
    api.jv_read.side_effect = [
        (-3, None, None),
        (-3, None, None),
        (-1, None, "f1.jvd"),
    ]
    with patch(
        "jvstable.orchestration.read_loop.time.sleep",
    ) as sleep:
        result = skip_to_resume_point(api, 2)
    assert result == 1
    assert sleep.call_count == 2


def test_skip_to_resume_point_eof_breaks_early() -> None:
    """return_code 0（EOF）でスキップ中に達したとき打ち切ってその時点の reading_count を返す."""
    api = MagicMock()
    api.jv_read.side_effect = [
        (-1, None, "f1.jvd"),
        (0, None, None),  # EOF
    ]
    with (
        patch(
            "jvstable.orchestration.read_loop.time.sleep",
        ),
        patch.object(read_loop.logger, "warning") as warning,
    ):
        result = skip_to_resume_point(api, 5)
    assert result == 1
    warning.assert_called_once()
    assert "EOF" in warning.call_args[0][0] or "打ち切り" in str(warning.call_args)


# --- run_read_loop ---


def _make_options(
    *,
    record_iter=None,
    phase: str = "races",
    readcount: int = 1,
    current_dataspec: str | None = "RACE",
    progress_key: str | None = None,
    resume_from_file_index: int | None = None,
    **kwargs: object,
) -> MagicMock:
    """run_read_loop 用の ReadAndSaveOptions 風 MagicMock を生成する."""
    opts = MagicMock()
    opts.readcount = readcount
    opts.courses = None
    opts.phase = phase
    opts.option = None
    opts.masters_format = None
    opts.current_dataspec = current_dataspec
    opts.record_iter = record_iter
    opts.total_record_count = None
    opts.start_date = date(2024, 1, 1)
    opts.end_date = date(2024, 1, 7)
    opts.resume_from_file_index = resume_from_file_index
    opts.progress_key = progress_key
    opts.progress_run_info = None
    opts.progress_file_index_key = None
    for k, v in kwargs.items():
        setattr(opts, k, v)
    return opts


def test_run_read_loop_eof_on_first_read_with_record_iter() -> None:
    """record_iter 使用時、最初の要素が EOF(0) なら即座に終了する."""
    record_iter = iter([(0, None, None)])
    options = _make_options(record_iter=record_iter, progress_key=None)
    engine = MagicMock()
    api = MagicMock()
    race_exists_cached = MagicMock(return_value=True)

    ctx = MagicMock()
    ctx.record_count = 0
    ctx.record_count_by_spec = {}
    ctx.parse_elapsed_total = 0.0
    ctx.db_elapsed_total = 0.0
    ctx.race_buf = None

    monotonic_times = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0]

    with (
        patch(
            "jvstable.orchestration.read_loop.PhaseContext",
            return_value=ctx,
        ),
        patch(
            "jvstable.orchestration.read_loop.time.monotonic",
            side_effect=monotonic_times,
        ),
        patch(
            "jvstable.orchestration.read_loop.clear_progress_run",
        ),
        patch(
            "jvstable.orchestration.read_loop.log_file_progress",
        ),
        patch(
            "jvstable.orchestration.read_loop.log_phase_completion",
        ),
        patch(
            "jvstable.orchestration.read_loop.log_bottleneck_summary",
        ),
        patch(
            "jvstable.orchestration.read_loop.log_processing_summary",
        ),
        patch(
            "jvstable.orchestration.read_loop.update_interval_days",
        ),
        patch(
            "jvstable.orchestration.read_loop.update_post_pace_position_4c_ratio",
        ),
        patch(
            "jvstable.orchestration.read_loop.update_post_speed_figure",
        ),
    ):
        run_read_loop(engine, api, options, race_exists_cached)

    ctx.finalize.assert_called_once()
    api.jv_read.assert_not_called()


def test_run_read_loop_file_switch_then_eof() -> None:
    """return_code -1（ファイル切替）1回のあと EOF で正常終了する."""
    record_iter = iter(
        [
            (
                1,
                b"RA\x00\x00",
                "f1.jvd",
            ),  # ダミーデータ（パースはスキップされる想定で None にしてもよい）
            (-1, None, "f1.jvd"),
            (0, None, None),
        ]
    )
    options = _make_options(record_iter=record_iter, progress_key="key1")
    options.progress_run_info = {"run_id": "test"}
    engine = MagicMock()
    api = MagicMock()
    race_exists_cached = MagicMock(return_value=True)

    ctx = MagicMock()
    ctx.record_count = 0
    ctx.record_count_by_spec = {}
    ctx.parse_elapsed_total = 0.0
    ctx.db_elapsed_total = 0.0
    ctx.race_buf = None
    ctx.odds_rows_in_file = 0
    ctx.odds_win_history_rows_in_file = 0
    ctx.payout_rows_in_file = 0

    monotonic_times = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0]

    with (
        patch(
            "jvstable.orchestration.read_loop.PhaseContext",
            return_value=ctx,
        ),
        patch(
            "jvstable.orchestration.read_loop.time.monotonic",
            side_effect=monotonic_times,
        ),
        patch(
            "jvstable.orchestration.read_loop.parse_record",
            return_value=None,
        ),
        patch(
            "jvstable.orchestration.read_loop.clear_progress_run",
        ),
        patch(
            "jvstable.orchestration.read_loop.save_progress_run",
        ),
        patch(
            "jvstable.orchestration.read_loop.log_file_progress",
        ),
        patch(
            "jvstable.orchestration.read_loop.log_phase_completion",
        ),
        patch(
            "jvstable.orchestration.read_loop.log_bottleneck_summary",
        ),
        patch(
            "jvstable.orchestration.read_loop.log_processing_summary",
        ),
        patch(
            "jvstable.orchestration.read_loop.update_interval_days",
        ),
        patch(
            "jvstable.orchestration.read_loop.update_post_pace_position_4c_ratio",
        ),
        patch(
            "jvstable.orchestration.read_loop.update_post_speed_figure",
        ),
        patch(
            "jvstable.orchestration.read_loop.gc.collect",
        ),
    ):
        run_read_loop(engine, api, options, race_exists_cached)

    ctx.reset_file_counters.assert_called()
    ctx.finalize.assert_called_once()


def test_run_read_loop_error_return_code_raises_runtime_error() -> None:
    """不正な return_code（未定義の負の値）で RuntimeError が発生する."""
    record_iter = iter([(-2, None, None)])
    options = _make_options(record_iter=record_iter)
    engine = MagicMock()
    api = MagicMock()
    race_exists_cached = MagicMock(return_value=True)
    ctx = MagicMock()

    with (
        patch(
            "jvstable.orchestration.read_loop.PhaseContext",
            return_value=ctx,
        ),
        patch(
            "jvstable.orchestration.read_loop.time.monotonic",
            return_value=0.0,
        ),
    ):
        with pytest.raises(RuntimeError, match="JVReadエラー: -2"):
            run_read_loop(engine, api, options, race_exists_cached)


def test_run_read_loop_download_wait_then_eof() -> None:
    """return_code -3 のあと EOF で正常終了する."""
    record_iter = iter(
        [
            (-3, None, None),
            (0, None, None),
        ]
    )
    options = _make_options(record_iter=record_iter)
    engine = MagicMock()
    api = MagicMock()
    race_exists_cached = MagicMock(return_value=True)
    ctx = MagicMock()
    ctx.record_count = 0
    ctx.record_count_by_spec = {}
    ctx.parse_elapsed_total = 0.0
    ctx.db_elapsed_total = 0.0
    ctx.race_buf = None

    monotonic_times = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0]

    with (
        patch(
            "jvstable.orchestration.read_loop.PhaseContext",
            return_value=ctx,
        ),
        patch(
            "jvstable.orchestration.read_loop.time.monotonic",
            side_effect=monotonic_times,
        ),
        patch(
            "jvstable.orchestration.read_loop.time.sleep",
        ),
        patch(
            "jvstable.orchestration.read_loop.clear_progress_run",
        ),
        patch(
            "jvstable.orchestration.read_loop.log_file_progress",
        ),
        patch(
            "jvstable.orchestration.read_loop.log_phase_completion",
        ),
        patch(
            "jvstable.orchestration.read_loop.log_bottleneck_summary",
        ),
        patch(
            "jvstable.orchestration.read_loop.log_processing_summary",
        ),
        patch(
            "jvstable.orchestration.read_loop.update_interval_days",
        ),
        patch(
            "jvstable.orchestration.read_loop.update_post_pace_position_4c_ratio",
        ),
        patch(
            "jvstable.orchestration.read_loop.update_post_speed_figure",
        ),
    ):
        run_read_loop(engine, api, options, race_exists_cached)

    ctx.finalize.assert_called_once()


def test_run_read_loop_exception_calls_close_all_streams() -> None:
    """ループ内で例外発生時に ctx.close_all_streams が呼ばれる."""

    def _raise(*args: object, **kwargs: object) -> None:
        raise ValueError("test error")

    record_iter = iter([(1, b"XX", "f.jvd")])
    options = _make_options(record_iter=record_iter)
    engine = MagicMock()
    api = MagicMock()
    race_exists_cached = MagicMock(return_value=True)
    ctx = MagicMock()
    ctx.record_count = 0
    ctx.record_count_by_spec = {}

    with (
        patch(
            "jvstable.orchestration.read_loop.PhaseContext",
            return_value=ctx,
        ),
        patch(
            "jvstable.orchestration.read_loop.time.monotonic",
            return_value=0.0,
        ),
        patch(
            "jvstable.orchestration.read_loop.parse_record",
            side_effect=_raise,
        ),
    ):
        with pytest.raises(ValueError, match="test error"):
            run_read_loop(engine, api, options, race_exists_cached)

    ctx.close_all_streams.assert_called_once()


def test_run_read_loop_progress_cleared_for_masters_difn() -> None:
    """phase=masters, current_dataspec=DIFN のとき EOF で clear_progress_run が呼ばれる."""
    record_iter = iter([(0, None, None)])
    options = _make_options(
        record_iter=record_iter,
        phase="masters",
        current_dataspec="DIFN",
        progress_key="masters_key",
    )
    engine = MagicMock()
    api = MagicMock()
    race_exists_cached = MagicMock(return_value=True)
    ctx = MagicMock()
    ctx.record_count = 0
    ctx.record_count_by_spec = {}
    ctx.parse_elapsed_total = 0.0
    ctx.db_elapsed_total = 0.0
    ctx.race_buf = None

    monotonic_times = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0]

    with (
        patch(
            "jvstable.orchestration.read_loop.PhaseContext",
            return_value=ctx,
        ),
        patch(
            "jvstable.orchestration.read_loop.time.monotonic",
            side_effect=monotonic_times,
        ),
        patch(
            "jvstable.orchestration.read_loop.clear_progress_run",
        ) as clear_progress,
        patch(
            "jvstable.orchestration.read_loop.log_file_progress",
        ),
        patch(
            "jvstable.orchestration.read_loop.log_phase_completion",
        ),
        patch(
            "jvstable.orchestration.read_loop.log_bottleneck_summary",
        ),
        patch(
            "jvstable.orchestration.read_loop.log_processing_summary",
        ),
    ):
        run_read_loop(engine, api, options, race_exists_cached)

    clear_progress.assert_called_once_with("masters_key")


def test_run_read_loop_progress_not_cleared_for_masters_diff() -> None:
    """phase=masters, current_dataspec=DIFF のとき EOF でも clear_progress_run は呼ばれない."""
    record_iter = iter([(0, None, None)])
    options = _make_options(
        record_iter=record_iter,
        phase="masters",
        current_dataspec="DIFF",
        progress_key="masters_diff_key",
    )
    engine = MagicMock()
    api = MagicMock()
    race_exists_cached = MagicMock(return_value=True)
    ctx = MagicMock()
    ctx.record_count = 0
    ctx.record_count_by_spec = {}
    ctx.parse_elapsed_total = 0.0
    ctx.db_elapsed_total = 0.0
    ctx.race_buf = None

    monotonic_times = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0]

    with (
        patch(
            "jvstable.orchestration.read_loop.PhaseContext",
            return_value=ctx,
        ),
        patch(
            "jvstable.orchestration.read_loop.time.monotonic",
            side_effect=monotonic_times,
        ),
        patch(
            "jvstable.orchestration.read_loop.clear_progress_run",
        ) as clear_progress,
        patch(
            "jvstable.orchestration.read_loop.log_file_progress",
        ),
        patch(
            "jvstable.orchestration.read_loop.log_phase_completion",
        ),
        patch(
            "jvstable.orchestration.read_loop.log_bottleneck_summary",
        ),
        patch(
            "jvstable.orchestration.read_loop.log_processing_summary",
        ),
    ):
        run_read_loop(engine, api, options, race_exists_cached)

    clear_progress.assert_not_called()


def test_run_read_loop_progress_not_cleared_for_races_race() -> None:
    """phase=races, current_dataspec=RACE のとき EOF でも clear_progress_run は呼ばれない."""
    record_iter = iter([(0, None, None)])
    options = _make_options(
        record_iter=record_iter,
        phase="races",
        current_dataspec="RACE",
        progress_key="races_race_key",
    )
    engine = MagicMock()
    api = MagicMock()
    race_exists_cached = MagicMock(return_value=True)
    ctx = MagicMock()
    ctx.record_count = 0
    ctx.record_count_by_spec = {}
    ctx.parse_elapsed_total = 0.0
    ctx.db_elapsed_total = 0.0
    ctx.race_buf = None

    monotonic_times = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0]

    with (
        patch(
            "jvstable.orchestration.read_loop.PhaseContext",
            return_value=ctx,
        ),
        patch(
            "jvstable.orchestration.read_loop.time.monotonic",
            side_effect=monotonic_times,
        ),
        patch(
            "jvstable.orchestration.read_loop.clear_progress_run",
        ) as clear_progress,
        patch(
            "jvstable.orchestration.read_loop.log_file_progress",
        ),
        patch(
            "jvstable.orchestration.read_loop.log_phase_completion",
        ),
        patch(
            "jvstable.orchestration.read_loop.log_bottleneck_summary",
        ),
        patch(
            "jvstable.orchestration.read_loop.log_processing_summary",
        ),
        patch(
            "jvstable.orchestration.read_loop.update_interval_days",
        ),
        patch(
            "jvstable.orchestration.read_loop.update_post_pace_position_4c_ratio",
        ),
        patch(
            "jvstable.orchestration.read_loop.update_post_speed_figure",
        ),
    ):
        run_read_loop(engine, api, options, race_exists_cached)

    clear_progress.assert_not_called()


def test_run_read_loop_progress_cleared_for_odds_phase() -> None:
    """phase=odds のとき EOF で clear_progress_run が呼ばれる."""
    record_iter = iter([(0, None, None)])
    options = _make_options(
        record_iter=record_iter,
        phase="odds",
        current_dataspec="MING",
        progress_key="odds_key",
    )
    engine = MagicMock()
    api = MagicMock()
    race_exists_cached = MagicMock(return_value=True)
    ctx = MagicMock()
    ctx.record_count = 0
    ctx.record_count_by_spec = {}
    ctx.parse_elapsed_total = 0.0
    ctx.db_elapsed_total = 0.0
    ctx.race_buf = None

    monotonic_times = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0]

    with (
        patch(
            "jvstable.orchestration.read_loop.PhaseContext",
            return_value=ctx,
        ),
        patch(
            "jvstable.orchestration.read_loop.time.monotonic",
            side_effect=monotonic_times,
        ),
        patch(
            "jvstable.orchestration.read_loop.clear_progress_run",
        ) as clear_progress,
        patch(
            "jvstable.orchestration.read_loop.log_file_progress",
        ),
        patch(
            "jvstable.orchestration.read_loop.log_phase_completion",
        ),
        patch(
            "jvstable.orchestration.read_loop.log_bottleneck_summary",
        ),
        patch(
            "jvstable.orchestration.read_loop.log_processing_summary",
        ),
    ):
        run_read_loop(engine, api, options, race_exists_cached)

    clear_progress.assert_called_once_with("odds_key")


def test_run_read_loop_close_all_streams_exception_logged() -> None:
    """close_all_streams が例外を出した場合でもログされ、元の例外が再送出される."""
    record_iter = iter([(1, b"XX", "f.jvd")])
    options = _make_options(record_iter=record_iter)
    engine = MagicMock()
    api = MagicMock()
    race_exists_cached = MagicMock(return_value=True)
    ctx = MagicMock()
    ctx.record_count = 0
    ctx.record_count_by_spec = {}
    ctx.close_all_streams.side_effect = RuntimeError("close failed")

    with (
        patch(
            "jvstable.orchestration.read_loop.PhaseContext",
            return_value=ctx,
        ),
        patch(
            "jvstable.orchestration.read_loop.time.monotonic",
            return_value=0.0,
        ),
        patch(
            "jvstable.orchestration.read_loop.parse_record",
            side_effect=ValueError("parse error"),
        ),
        patch.object(read_loop.logger, "exception") as log_exception,
    ):
        with pytest.raises(ValueError, match="parse error"):
            run_read_loop(engine, api, options, race_exists_cached)

    ctx.close_all_streams.assert_called_once()
    log_exception.assert_called_once()
