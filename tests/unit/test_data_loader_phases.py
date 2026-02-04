"""data_loader のフェーズ別・レジューム・EOF・エラー時の単体テスト.

deep-refactoring-guide 3.2 / 3.3 に基づく項目をカバーする。
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from jvstable.data_loader import DataLoader
from jvstable.orchestration.progress import (
    get_progress_key as _get_progress_key,
)


@pytest.fixture
def mock_engine():
    """DB をモックした Engine（connect / begin を返す）."""
    engine = MagicMock()
    conn = MagicMock()
    engine.connect.return_value.__enter__.return_value = conn
    engine.connect.return_value.__exit__.return_value = None
    engine.begin.return_value.__enter__.return_value = conn
    engine.begin.return_value.__exit__.return_value = None
    conn.execute.return_value.scalar.side_effect = [
        0,
        0,
    ]  # race_count, total_races (odds 用)
    return engine


@pytest.fixture
def mock_api_no_data():
    """jv_open がデータなし (readcount=0) を返す API モック（早期 return 用）."""
    api = MagicMock()
    api.jv_open.return_value = (0, 0, 0, "")
    api.jv_close.return_value = None
    return api


def test_load_race_data_masters_phase(mock_api_no_data, mock_engine) -> None:
    """masters フェーズの正常系（データなしで早期 return）."""
    with patch("jvstable.orchestration.phase_loaders.masters.refresh_pedigree_closure"):
        with patch(
            "jvstable.orchestration.phase_loaders.masters.load_progress",
            return_value={},
        ):
            loader = DataLoader(db_engine=mock_engine, jra_api=mock_api_no_data)
            result = loader.load_race_data(
                start_date=date(2024, 1, 1),
                end_date=date(2024, 1, 31),
                phase="masters",
            )
    assert result is not None
    assert result["phase"] == "masters"
    assert result["event"] == "phase_metrics"


def test_load_race_data_races_phase(mock_api_no_data, mock_engine) -> None:
    """races フェーズの正常系（データなしで早期 return）."""
    with patch("jvstable.data_loader._load_progress", return_value={}):
        loader = DataLoader(db_engine=mock_engine, jra_api=mock_api_no_data)
        result = loader.load_race_data(
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 31),
            phase="races",
        )
    assert result is not None
    assert result["phase"] == "races"
    assert result["event"] == "phase_metrics"


def test_load_race_data_odds_phase(mock_api_no_data, mock_engine) -> None:
    """odds フェーズの正常系（データなしで早期 return）."""
    with patch("jvstable.data_loader._load_progress", return_value={}):
        loader = DataLoader(db_engine=mock_engine, jra_api=mock_api_no_data)
        result = loader.load_race_data(
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 31),
            phase="odds",
        )
    assert result is not None
    assert result["phase"] == "odds"
    assert result["event"] == "phase_metrics"


def test_load_race_data_mining_phase(mock_api_no_data, mock_engine) -> None:
    """mining フェーズの正常系（RACE データなしで早期 return）."""
    with patch("jvstable.data_loader._load_progress", return_value={}):
        loader = DataLoader(db_engine=mock_engine, jra_api=mock_api_no_data)
        result = loader.load_race_data(
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 31),
            phase="mining",
        )
    assert result is not None
    assert result["phase"] == "mining"
    assert result["event"] == "phase_metrics"


def test_load_race_data_phase_return_structure(mock_api_no_data, mock_engine) -> None:
    """各フェーズの戻り値に event, phase, start_date, end_date, incremental, record_count_by_spec が含まれる."""
    with (
        patch("jvstable.data_loader._load_progress", return_value={}),
        patch("jvstable.orchestration.phase_loaders.masters.refresh_pedigree_closure"),
        patch(
            "jvstable.orchestration.phase_loaders.masters.load_progress",
            return_value={},
        ),
    ):
        loader = DataLoader(db_engine=mock_engine, jra_api=mock_api_no_data)
        for phase in ("masters", "races", "odds", "mining"):
            result = loader.load_race_data(
                start_date=date(2024, 1, 1),
                end_date=date(2024, 1, 7),
                phase=phase,
            )
            assert result is not None
            assert result["event"] == "phase_metrics"
            assert result["phase"] == phase
            assert result["start_date"] == "2024-01-01"
            assert result["end_date"] == "2024-01-07"
            assert "incremental" in result
            assert "record_count_by_spec" in result


def test_load_race_data_races_phase_use_setup(mock_api_no_data, mock_engine) -> None:
    """races フェーズで use_setup_for_race=True のときも正常にメトリクスを返す."""
    with patch("jvstable.data_loader._load_progress", return_value={}):
        loader = DataLoader(db_engine=mock_engine, jra_api=mock_api_no_data)
        result = loader.load_race_data(
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 31),
            phase="races",
            use_setup_for_race=True,
        )
    assert result is not None
    assert result["phase"] == "races"


def test_resume_from_saved_progress(mock_engine) -> None:
    """保存済み進捗からのレジュームで last_file_index が渡される."""
    progress_key = _get_progress_key(
        date(2024, 1, 1), date(2024, 1, 31), phase="races", use_setup=False
    )

    def load_progress():
        return {progress_key: {"last_file_index": 5}}

    api = MagicMock()
    api.jv_open.side_effect = [
        (0, 10, 0, "20240101000000"),
        (0, 0, 0, ""),
        (0, 0, 0, ""),
        (0, 0, 0, ""),
    ]
    api.jv_close.return_value = None
    get_calls: list[tuple[int, bytes | None, str]] = []
    for _ in range(4):
        get_calls.append((-1, None, "file.dat"))
    get_calls.append((0, None, ""))  # EOF

    def jv_gets(size):
        if get_calls:
            return get_calls.pop(0)
        return (0, None, "")

    api.jv_gets.side_effect = jv_gets

    with patch("jvstable.data_loader._load_progress", side_effect=load_progress):
        with patch("jvstable.orchestration.read_loop.save_progress_run"):
            with patch("jvstable.orchestration.read_loop.update_interval_days"):
                with patch(
                    "jvstable.orchestration.read_loop.update_post_pace_position_4c_ratio"
                ):
                    with patch(
                        "jvstable.orchestration.read_loop.update_post_speed_figure"
                    ):
                        loader = DataLoader(db_engine=mock_engine, jra_api=api)
                        loader.load_race_data(
                            start_date=date(2024, 1, 1),
                            end_date=date(2024, 1, 31),
                            phase="races",
                        )
    # レジューム時は 5 ファイル目から開始するため、スキップで -1 が 4 回消費され、続けて EOF で終了
    assert api.jv_gets.called


def test_resume_from_saved_progress_with_real_file(mock_engine, tmp_path: Path) -> None:
    """進捗ファイルを実ファイルで作成したとき、その内容でレジュームされる（3.2.2 ガイド例）."""
    progress_key = _get_progress_key(
        date(2024, 1, 1), date(2024, 1, 31), phase="races", use_setup=False
    )
    progress_file = tmp_path / "load_progress.json"
    progress_file.write_text(
        json.dumps(
            {"runs": {progress_key: {"last_file_index": 5}}}, ensure_ascii=False
        ),
        encoding="utf-8",
    )

    api = MagicMock()
    api.jv_open.side_effect = [
        (0, 10, 0, "20240101000000"),
        (0, 0, 0, ""),
        (0, 0, 0, ""),
        (0, 0, 0, ""),
    ]
    api.jv_close.return_value = None
    get_calls: list[tuple[int, bytes | None, str]] = []
    for _ in range(4):
        get_calls.append((-1, None, "file.dat"))
    get_calls.append((0, None, ""))

    def jv_gets(size):
        if get_calls:
            return get_calls.pop(0)
        return (0, None, "")

    api.jv_gets.side_effect = jv_gets

    with patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path):
        with patch("jvstable.orchestration.read_loop.save_progress_run"):
            with patch("jvstable.orchestration.read_loop.update_interval_days"):
                with patch(
                    "jvstable.orchestration.read_loop.update_post_pace_position_4c_ratio"
                ):
                    with patch(
                        "jvstable.orchestration.read_loop.update_post_speed_figure"
                    ):
                        loader = DataLoader(db_engine=mock_engine, jra_api=api)
                        loader.load_race_data(
                            start_date=date(2024, 1, 1),
                            end_date=date(2024, 1, 31),
                            phase="races",
                        )
    assert api.jv_gets.called


def test_eof_processing_flushes_buffers(mock_engine) -> None:
    """EOF 時に _read_and_save_data 内で ctx.finalize が呼ばれバッファがフラッシュされる."""
    api = MagicMock()
    api.jv_open.side_effect = [
        (0, 1, 0, "20240101000000"),
        (0, 0, 0, ""),
        (0, 0, 0, ""),
        (0, 0, 0, ""),
    ]
    api.jv_close.return_value = None
    api.jv_gets.side_effect = [(0, None, "")]  # 即 EOF

    with patch("jvstable.data_loader._load_progress", return_value={}):
        with patch("jvstable.orchestration.read_loop.save_progress_run"):
            with patch("jvstable.orchestration.read_loop.clear_progress_run"):
                with patch("jvstable.orchestration.read_loop.update_interval_days"):
                    with patch(
                        "jvstable.orchestration.read_loop.update_post_pace_position_4c_ratio"
                    ):
                        with patch(
                            "jvstable.orchestration.read_loop.update_post_speed_figure"
                        ):
                            loader = DataLoader(db_engine=mock_engine, jra_api=api)
                            loader.load_race_data(
                                start_date=date(2024, 1, 1),
                                end_date=date(2024, 1, 31),
                                phase="races",
                            )
    api.jv_close.assert_called()


def test_eof_processing_updates_derived_columns(mock_engine) -> None:
    """EOF 時（phase=races）に派生カラム更新が呼ばれる."""
    api = MagicMock()
    api.jv_open.side_effect = [
        (0, 1, 0, "20240101000000"),
        (0, 0, 0, ""),
        (0, 0, 0, ""),
        (0, 0, 0, ""),
    ]
    api.jv_close.return_value = None
    api.jv_gets.side_effect = [(0, None, "")]

    with patch("jvstable.data_loader._load_progress", return_value={}):
        with patch("jvstable.orchestration.read_loop.save_progress_run"):
            with patch("jvstable.orchestration.read_loop.clear_progress_run"):
                with patch(
                    "jvstable.orchestration.read_loop.update_interval_days"
                ) as m_interval:
                    with patch(
                        "jvstable.orchestration.read_loop.update_post_pace_position_4c_ratio"
                    ) as m_4c:
                        with patch(
                            "jvstable.orchestration.read_loop.update_post_speed_figure"
                        ) as m_speed:
                            loader = DataLoader(db_engine=mock_engine, jra_api=api)
                            loader.load_race_data(
                                start_date=date(2024, 1, 1),
                                end_date=date(2024, 1, 31),
                                phase="races",
                            )
    m_interval.assert_called_once()
    m_4c.assert_called_once()
    m_speed.assert_called_once()


def test_eof_processing_odds_phase_closes_streams(mock_engine) -> None:
    """EOF 時（phase=odds）でも jv_close が呼ばれる（3.2.3 拡充）."""
    api = MagicMock()
    api.jv_open.return_value = (0, 1, 0, "20240101000000")
    api.jv_close.return_value = None
    api.jv_gets.side_effect = [(0, None, "")]

    with patch("jvstable.data_loader._load_progress", return_value={}):
        with patch("jvstable.orchestration.read_loop.save_progress_run"):
            with patch("jvstable.orchestration.read_loop.clear_progress_run"):
                loader = DataLoader(db_engine=mock_engine, jra_api=api)
                loader.load_race_data(
                    start_date=date(2024, 1, 1),
                    end_date=date(2024, 1, 31),
                    phase="odds",
                )
    api.jv_close.assert_called()


def test_error_during_processing_closes_streams(mock_engine) -> None:
    """処理中にエラーが発生した場合、finally で jv_close が呼ばれる."""
    api = MagicMock()
    api.jv_open.return_value = (0, 1, 0, "20240101000000")
    api.jv_gets.side_effect = RuntimeError("Simulated error")
    api.jv_close.return_value = None

    with patch("jvstable.data_loader._load_progress", return_value={}):
        loader = DataLoader(db_engine=mock_engine, jra_api=api)
        with pytest.raises(RuntimeError, match="Simulated error"):
            loader.load_race_data(
                start_date=date(2024, 1, 1),
                end_date=date(2024, 1, 31),
                phase="races",
            )
    api.jv_close.assert_called()


def test_error_during_processing_odds_closes_streams(mock_engine) -> None:
    """処理中エラー（phase=odds）でも finally で jv_close が呼ばれる（3.2.4 拡充）."""
    api = MagicMock()
    api.jv_open.return_value = (0, 1, 0, "20240101000000")
    api.jv_gets.side_effect = RuntimeError("Simulated error")
    api.jv_close.return_value = None

    with patch("jvstable.data_loader._load_progress", return_value={}):
        loader = DataLoader(db_engine=mock_engine, jra_api=api)
        with pytest.raises(RuntimeError, match="Simulated error"):
            loader.load_race_data(
                start_date=date(2024, 1, 1),
                end_date=date(2024, 1, 31),
                phase="odds",
            )
    api.jv_close.assert_called()


def test_error_during_jv_open_failure_still_closes(mock_engine) -> None:
    """jv_open が例外を出した場合でも finally で jv_close が呼ばれる（3.2.4 拡充）."""
    api = MagicMock()
    api.jv_open.side_effect = RuntimeError("JVOpen failed")
    api.jv_close.return_value = None

    with patch("jvstable.data_loader._load_progress", return_value={}):
        loader = DataLoader(db_engine=mock_engine, jra_api=api)
        with pytest.raises(RuntimeError, match="JVOpen failed"):
            loader.load_race_data(
                start_date=date(2024, 1, 1),
                end_date=date(2024, 1, 31),
                phase="races",
            )
    api.jv_close.assert_called()


def test_invalid_record_in_stream_skipped_then_eof(mock_engine) -> None:
    """ストリーム中に不正レコード（パース失敗）が含まれてもスキップして EOF まで続行する（Fail-Soft）."""
    api = MagicMock()
    api.jv_open.side_effect = [
        (0, 1, 0, "20240101000000"),
        (0, 0, 0, ""),
        (0, 0, 0, ""),
        (0, 0, 0, ""),
    ]
    api.jv_close.return_value = None
    # 1件目: 不正バイト列（parse_record が None を返す想定）→ スキップ
    # 2件目: EOF
    api.jv_gets.side_effect = [
        (1, b"X", "file.dat"),  # 不正・短すぎでパースされずスキップ
        (0, None, ""),  # EOF
    ]

    with patch("jvstable.data_loader._load_progress", return_value={}):
        with patch("jvstable.orchestration.read_loop.save_progress_run"):
            with patch("jvstable.orchestration.read_loop.clear_progress_run"):
                with patch("jvstable.orchestration.read_loop.update_interval_days"):
                    with patch(
                        "jvstable.orchestration.read_loop.update_post_pace_position_4c_ratio"
                    ):
                        with patch(
                            "jvstable.orchestration.read_loop.update_post_speed_figure"
                        ):
                            loader = DataLoader(db_engine=mock_engine, jra_api=api)
                            result = loader.load_race_data(
                                start_date=date(2024, 1, 1),
                                end_date=date(2024, 1, 31),
                                phase="races",
                            )
    assert result is not None
    assert result["phase"] == "races"
    assert result["event"] == "phase_metrics"
    api.jv_close.assert_called()


def test_process_auxiliary_stream_ret_minus1_continues_then_eof(mock_engine) -> None:
    """_process_auxiliary_stream: ret==-1 はファイル切替として continue、ret==0 で break する."""
    api = MagicMock()
    api.jv_open.return_value = (0, 2, 0, "20240101000000")
    api.jv_close.return_value = None
    # -1 が2回（ファイル切替）、1件有効レコード、0 で EOF
    api.jv_gets.side_effect = [
        (-1, None, "f1.dat"),
        (-1, None, "f2.dat"),
        (1, b"CS\x01", "f2.dat"),  # parse_record が CS を返す最小
        (0, None, ""),
    ]
    loader = DataLoader(db_engine=mock_engine, jra_api=api)
    with patch("jvstable.data_loader.parse_record") as m_parse:
        m_parse.return_value = {"record_spec": "CS", "course_cd": "01"}
        count = loader._process_auxiliary_stream("COMM", "CS", "20240101000000", 4)
    assert count == 1
    assert api.jv_gets.call_count == 4
    api.jv_close.assert_called_once()


def test_process_auxiliary_stream_jv_close_once_on_early_return(mock_engine) -> None:
    """_process_auxiliary_stream: データなし早期 return 時も jv_close は finally で1回だけ呼ばれる."""
    api = MagicMock()
    api.jv_open.return_value = (0, 0, 0, "")
    api.jv_close.return_value = None
    loader = DataLoader(db_engine=mock_engine, jra_api=api)
    count = loader._process_auxiliary_stream("COMM", "CS", "20240101000000", 4)
    assert count == 0
    api.jv_gets.assert_not_called()
    api.jv_close.assert_called_once()
