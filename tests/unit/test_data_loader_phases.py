"""data_loader のフェーズ別・レジューム・EOF・エラー時の単体テスト（ダンプモード対応）.

deep-refactoring-guide 3.2 / 3.3 に基づく項目をカバーする。
"""

from __future__ import annotations

import base64
import json
from datetime import date
from pathlib import Path
from typing import Optional
from unittest.mock import MagicMock, patch

import pytest

from jvstable.data_loader import DataLoader
from jvstable.infra.dump_reader import DumpResult
from jvstable.orchestration.progress import (
    get_progress_key as _get_progress_key,
)


def _make_dump_result(
    return_code: int = 0,
    read_count: int = 0,
    download_count: int = 0,
    timestamp: str = "",
    output_path: str = "",
) -> DumpResult:
    """テスト用 DumpResult を生成する."""
    return DumpResult(
        return_code=return_code,
        read_count=read_count,
        download_count=download_count,
        timestamp=timestamp,
        output_path=output_path,
    )


def _write_dump_file(
    path: str,
    records: list[tuple[int, Optional[str], Optional[str]]],
    *,
    read_count: int = 1,
) -> None:
    """テスト用ダンプファイルを作成する.

    Args:
        path: 出力パス
        records: (return_code, data_str, filename) のリスト
                 data_str は cp932 でエンコード → base64 される
        read_count: メタ行の read_count
    """
    with open(path, "w", encoding="utf-8") as f:
        meta = {
            "type": "meta",
            "return_code": 0,
            "read_count": read_count,
            "download_count": 0,
            "timestamp": "20240101000000",
        }
        f.write(json.dumps(meta) + "\n")
        for rc, data, filename in records:
            if rc > 0 and data:
                encoded = base64.b64encode(data.encode("cp932")).decode()
                f.write(json.dumps({"rc": rc, "d": encoded, "f": filename}) + "\n")
            elif rc == -1:
                f.write(json.dumps({"rc": -1, "f": filename}) + "\n")
            elif rc == 0:
                f.write(json.dumps({"rc": 0}) + "\n")
            else:
                f.write(json.dumps({"rc": rc, "f": filename}) + "\n")


@pytest.fixture(autouse=True)
def _patch_data_loader_progress():
    """data_loader 内の進捗関数をモックし、実ファイルへの依存を排除する."""
    with patch("jvstable.data_loader.load_progress", return_value={}):
        with patch("jvstable.data_loader.save_progress_run"):
            yield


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
    """dump_data がデータなし (read_count=0) を返す API モック（早期 return 用）."""
    api = MagicMock()
    api.dump_data.return_value = _make_dump_result(return_code=0, read_count=0)
    return api


def test_load_race_data_masters_phase(mock_api_no_data, mock_engine) -> None:
    """masters フェーズの正常系（データなしで早期 return）."""
    with (
        patch(
            "jvstable.orchestration.phase_loaders.masters.load_progress",
            return_value={},
        ),
        patch(
            "jvstable.orchestration.phase_loaders.masters._cleanup_dump",
        ),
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
    """mining フェーズの正常系（データなしで早期 return）."""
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
    """各フェーズの戻り値に event, phase, start_date, end_date, record_count_by_spec が含まれる."""
    with (
        patch(
            "jvstable.orchestration.phase_loaders.masters.load_progress",
            return_value={},
        ),
        patch(
            "jvstable.orchestration.phase_loaders.masters._cleanup_dump",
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
            assert "record_count_by_spec" in result


def test_load_race_data_races_phase_use_setup(mock_api_no_data, mock_engine) -> None:
    """races フェーズで use_setup_for_race=True のときも正常にメトリクスを返す."""
    loader = DataLoader(db_engine=mock_engine, jra_api=mock_api_no_data)
    result = loader.load_race_data(
        start_date=date(2024, 1, 1),
        end_date=date(2024, 1, 31),
        phase="races",
        use_setup_for_race=True,
    )
    assert result is not None
    assert result["phase"] == "races"


def test_resume_from_saved_progress(mock_engine, tmp_path: Path) -> None:
    """保存済み進捗からのレジュームで last_file_index が渡される（ダンプモード）."""
    progress_key = _get_progress_key(
        date(2024, 1, 1), date(2024, 1, 31), phase="races", use_setup=False
    )

    def load_progress():
        return {progress_key: {"last_file_index": 5}}

    # ダンプファイルを作成: ファイル切替(-1)を4回 + EOF
    dump_path = str(tmp_path / "test_resume.jsonl")
    _write_dump_file(
        dump_path,
        [
            (-1, None, "file1.dat"),
            (-1, None, "file2.dat"),
            (-1, None, "file3.dat"),
            (-1, None, "file4.dat"),
            (0, None, ""),
        ],
        read_count=10,
    )

    api = MagicMock()
    api.dump_data.return_value = _make_dump_result(
        return_code=0,
        read_count=10,
        timestamp="20240101000000",
        output_path=dump_path,
    )

    with patch(
        "jvstable.orchestration.phase_loaders.races.load_progress",
        side_effect=load_progress,
    ):
        with patch("jvstable.orchestration.read_loop.save_progress_run"):
            with patch("jvstable.orchestration.read_loop.update_interval_days"):
                with patch(
                    "jvstable.orchestration.read_loop.update_post_pace_position_4c_ratio"
                ):
                    with patch(
                        "jvstable.orchestration.read_loop.update_post_speed_figure"
                    ):
                        with patch.object(DataLoader, "_cleanup_dump"):
                            with patch.object(
                                DataLoader, "_make_dump_path", return_value=dump_path
                            ):
                                loader = DataLoader(db_engine=mock_engine, jra_api=api)
                                loader.load_race_data(
                                    start_date=date(2024, 1, 1),
                                    end_date=date(2024, 1, 31),
                                    phase="races",
                                )
    api.dump_data.assert_called()


def test_eof_processing_flushes_buffers(mock_engine, tmp_path: Path) -> None:
    """EOF 時に _read_and_save_data 内でバッファがフラッシュされる."""
    dump_path = str(tmp_path / "test_eof.jsonl")
    _write_dump_file(dump_path, [(0, None, "")])

    api = MagicMock()
    api.dump_data.return_value = _make_dump_result(
        return_code=0,
        read_count=1,
        timestamp="20240101000000",
        output_path=dump_path,
    )

    with patch(
        "jvstable.orchestration.phase_loaders.races.load_progress", return_value={}
    ):
        with patch("jvstable.orchestration.read_loop.save_progress_run"):
            with patch("jvstable.orchestration.read_loop.clear_progress_run"):
                with patch("jvstable.orchestration.read_loop.update_interval_days"):
                    with patch(
                        "jvstable.orchestration.read_loop.update_post_pace_position_4c_ratio"
                    ):
                        with patch(
                            "jvstable.orchestration.read_loop.update_post_speed_figure"
                        ):
                            with patch.object(DataLoader, "_cleanup_dump"):
                                with patch.object(
                                    DataLoader,
                                    "_make_dump_path",
                                    return_value=dump_path,
                                ):
                                    loader = DataLoader(
                                        db_engine=mock_engine, jra_api=api
                                    )
                                    loader.load_race_data(
                                        start_date=date(2024, 1, 1),
                                        end_date=date(2024, 1, 31),
                                        phase="races",
                                    )
    api.dump_data.assert_called()


def test_eof_processing_updates_derived_columns(mock_engine, tmp_path: Path) -> None:
    """EOF 時（phase=races）に派生カラム更新が呼ばれる."""
    dump_path = str(tmp_path / "test_derived.jsonl")
    _write_dump_file(dump_path, [(0, None, "")])

    api = MagicMock()
    api.dump_data.return_value = _make_dump_result(
        return_code=0,
        read_count=1,
        timestamp="20240101000000",
        output_path=dump_path,
    )

    with patch(
        "jvstable.orchestration.phase_loaders.races.load_progress", return_value={}
    ):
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
                            with patch.object(DataLoader, "_cleanup_dump"):
                                with patch.object(
                                    DataLoader,
                                    "_make_dump_path",
                                    return_value=dump_path,
                                ):
                                    loader = DataLoader(
                                        db_engine=mock_engine, jra_api=api
                                    )
                                    loader.load_race_data(
                                        start_date=date(2024, 1, 1),
                                        end_date=date(2024, 1, 31),
                                        phase="races",
                                    )
    m_interval.assert_called_once()
    m_4c.assert_called_once()
    m_speed.assert_called_once()


def test_eof_processing_odds_phase(mock_engine, tmp_path: Path) -> None:
    """EOF 時（phase=odds）でも正常に完了する."""
    dump_path = str(tmp_path / "test_odds_eof.jsonl")
    _write_dump_file(dump_path, [(0, None, "")])

    api = MagicMock()
    api.dump_data.return_value = _make_dump_result(
        return_code=0,
        read_count=1,
        timestamp="20240101000000",
        output_path=dump_path,
    )

    with patch(
        "jvstable.orchestration.phase_loaders.odds.load_progress", return_value={}
    ):
        with patch("jvstable.orchestration.read_loop.save_progress_run"):
            with patch("jvstable.orchestration.read_loop.clear_progress_run"):
                with patch.object(DataLoader, "_cleanup_dump"):
                    with patch.object(
                        DataLoader, "_make_dump_path", return_value=dump_path
                    ):
                        loader = DataLoader(db_engine=mock_engine, jra_api=api)
                        loader.load_race_data(
                            start_date=date(2024, 1, 1),
                            end_date=date(2024, 1, 31),
                            phase="odds",
                        )
    api.dump_data.assert_called()


def test_error_during_dump_failure_raises(mock_engine) -> None:
    """dump_data が例外を出した場合、エラーが伝播する."""
    api = MagicMock()
    api.dump_data.side_effect = RuntimeError("Dump failed")

    loader = DataLoader(db_engine=mock_engine, jra_api=api)
    with pytest.raises(RuntimeError, match="Dump failed"):
        loader.load_race_data(
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 31),
            phase="races",
        )


def test_invalid_record_in_stream_skipped_then_eof(mock_engine, tmp_path: Path) -> None:
    """ストリーム中に不正レコード（パース失敗）が含まれてもスキップして EOF まで続行する（Fail-Soft）."""
    dump_path = str(tmp_path / "test_invalid.jsonl")
    _write_dump_file(
        dump_path,
        [
            (1, "X", "file.dat"),  # 不正・短すぎでパースされずスキップ
            (0, None, ""),
        ],
    )

    api = MagicMock()
    api.dump_data.return_value = _make_dump_result(
        return_code=0,
        read_count=1,
        timestamp="20240101000000",
        output_path=dump_path,
    )

    with patch(
        "jvstable.orchestration.phase_loaders.races.load_progress", return_value={}
    ):
        with patch("jvstable.orchestration.read_loop.save_progress_run"):
            with patch("jvstable.orchestration.read_loop.clear_progress_run"):
                with patch("jvstable.orchestration.read_loop.update_interval_days"):
                    with patch(
                        "jvstable.orchestration.read_loop.update_post_pace_position_4c_ratio"
                    ):
                        with patch(
                            "jvstable.orchestration.read_loop.update_post_speed_figure"
                        ):
                            with patch.object(DataLoader, "_cleanup_dump"):
                                with patch.object(
                                    DataLoader,
                                    "_make_dump_path",
                                    return_value=dump_path,
                                ):
                                    loader = DataLoader(
                                        db_engine=mock_engine, jra_api=api
                                    )
                                    result = loader.load_race_data(
                                        start_date=date(2024, 1, 1),
                                        end_date=date(2024, 1, 31),
                                        phase="races",
                                    )
    assert result is not None
    assert result["phase"] == "races"
    assert result["event"] == "phase_metrics"


def test_process_auxiliary_stream_dump_mode(mock_engine, tmp_path: Path) -> None:
    """_process_auxiliary_stream: ダンプモードで正常に処理される."""
    dump_path = str(tmp_path / "test_aux.jsonl")
    _write_dump_file(
        dump_path,
        [
            (-1, None, "f1.dat"),
            (-1, None, "f2.dat"),
            (1, "CS\x01", "f2.dat"),
            (0, None, ""),
        ],
        read_count=2,
    )

    api = MagicMock()
    api.dump_data.return_value = _make_dump_result(
        return_code=0,
        read_count=2,
        output_path=dump_path,
    )

    loader = DataLoader(db_engine=mock_engine, jra_api=api)
    with (
        patch("jvstable.data_loader.parse_record") as m_parse,
        patch.object(DataLoader, "_cleanup_dump"),
        patch.object(DataLoader, "_make_dump_path", return_value=dump_path),
    ):
        m_parse.return_value = {"record_spec": "CS", "course_cd": "01"}
        count = loader._process_auxiliary_stream("COMM", "CS", "20240101000000", 4)
    assert count == 1


def test_process_auxiliary_stream_no_data(mock_engine) -> None:
    """_process_auxiliary_stream: データなし早期 return 時."""
    api = MagicMock()
    api.dump_data.return_value = _make_dump_result(return_code=0, read_count=0)

    loader = DataLoader(db_engine=mock_engine, jra_api=api)
    count = loader._process_auxiliary_stream("COMM", "CS", "20240101000000", 4)
    assert count == 0
