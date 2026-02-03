"""cli モジュールの単体テスト."""

from __future__ import annotations

import logging
import sys
from unittest.mock import MagicMock, patch

import pytest

from jvstable import cli


def test_main_no_args_prints_help(capsys: pytest.CaptureFixture[str]) -> None:
    """main: サブコマンド未指定で呼ぶとヘルプを表示する."""
    with patch.object(sys, "argv", ["jvstable"]):
        cli.main()
    out, _ = capsys.readouterr()
    assert "init-db" in out or "load-data" in out
    assert "usage" in out.lower() or "JRA-VAN" in out or "データ" in out


def test_main_help_prints_usage(capsys: pytest.CaptureFixture[str]) -> None:
    """main: --help でヘルプを表示する."""
    with patch.object(sys, "argv", ["jvstable", "--help"]):
        with pytest.raises(SystemExit):
            cli.main()
    out, _ = capsys.readouterr()
    assert "init-db" in out or "load-data" in out


def test_main_init_db_calls_init_database_schema() -> None:
    """main init-db: init_database_schema を呼び出し、デフォルトで seed_code_masters を呼ぶ."""
    with (
        patch.object(sys, "argv", ["jvstable", "init-db"]),
        patch("jvstable.cli.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.init_database_schema") as mock_init,
        patch("jvstable.cli.seed_code_masters") as mock_seed,
    ):
        mock_engine.return_value = MagicMock()
        cli.main()
    mock_init.assert_called_once()
    call_kw = mock_init.call_args[1]
    assert call_kw.get("reset_data") is True
    mock_seed.assert_called_once()


def test_main_init_db_seed_code_masters_by_default() -> None:
    """main init-db: デフォルトで seed_code_masters を呼ぶ."""
    with (
        patch.object(sys, "argv", ["jvstable", "init-db"]),
        patch("jvstable.cli.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.init_database_schema"),
        patch("jvstable.cli.seed_code_masters") as mock_seed,
    ):
        mock_engine.return_value = MagicMock()
        cli.main()
    mock_seed.assert_called_once()


def test_main_init_db_no_seed_code_masters() -> None:
    """main init-db --no-seed-code-masters: seed_code_masters を呼ばない."""
    with (
        patch.object(sys, "argv", ["jvstable", "init-db", "--no-seed-code-masters"]),
        patch("jvstable.cli.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.init_database_schema"),
        patch("jvstable.cli.seed_code_masters") as mock_seed,
    ):
        mock_engine.return_value = MagicMock()
        cli.main()
    mock_seed.assert_not_called()


def test_main_seed_code_masters_cmd() -> None:
    """main seed-code-masters: seed_code_masters を呼ぶ."""
    with (
        patch.object(sys, "argv", ["jvstable", "seed-code-masters"]),
        patch("jvstable.cli.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.seed_code_masters") as mock_seed,
    ):
        mock_engine.return_value = MagicMock()
        cli.main()
    mock_seed.assert_called_once()


def test_main_check_stubs_cmd(capsys: pytest.CaptureFixture[str]) -> None:
    """main check-stubs: run_check_stubs の結果を format_check_stubs_output で表示する."""
    with (
        patch.object(sys, "argv", ["jvstable", "check-stubs"]),
        patch("jvstable.cli.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.run_check_stubs") as mock_run,
        patch("jvstable.cli.format_check_stubs_output") as mock_fmt,
    ):
        mock_engine.return_value = MagicMock()
        mock_run.return_value = {
            "horses": [],
            "jockeys": [],
            "trainers": [],
            "owners": [],
            "breeders": [],
        }
        mock_fmt.return_value = "残留ゴースト合計: 0 件"
        cli.main()
    mock_run.assert_called_once()
    mock_fmt.assert_called_once()
    out, _ = capsys.readouterr()
    assert "残留ゴースト合計: 0 件" in out


def test_main_load_data_parses_args() -> None:
    """main load-data: --start-date / --end-date / --phase をパースして load_race_data に渡す."""
    with (
        patch.object(
            sys,
            "argv",
            [
                "jvstable",
                "load-data",
                "--start-date",
                "2025-01-01",
                "--end-date",
                "2025-01-31",
                "--phase",
                "masters",
            ],
        ),
        patch("jvstable.cli.DataLoader") as mock_loader_class,
    ):
        mock_loader = MagicMock()
        mock_loader_class.return_value = mock_loader
        # load_race_data は phase メトリクス dict を返す（run サマリ用）
        mock_loader.load_race_data.return_value = {
            "phase": "masters",
            "elapsed_sec": 1.0,
            "record_count_by_spec": {},
            "start_date": "2025-01-01",
            "end_date": "2025-01-31",
            "incremental": False,
        }
        cli.main()
    mock_loader.load_race_data.assert_called_once()
    call_kw = mock_loader.load_race_data.call_args[1]
    assert call_kw.get("phase") == "masters"


def test_main_load_data_invalid_date_format_logs_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """main load-data: 日付形式が不正な場合はエラーログを出力する (V11)."""
    with (
        patch.object(
            sys,
            "argv",
            [
                "jvstable",
                "load-data",
                "--start-date",
                "2025/01/01",  # 不正な形式（ハイフンではなくスラッシュ）
                "--end-date",
                "2025-01-31",
            ],
        ),
    ):
        with caplog.at_level(logging.ERROR):
            cli.main()
        assert "日付の形式が正しくありません" in caplog.text


def test_main_load_data_invalid_date_value_logs_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """main load-data: 存在しない日付はエラーログを出力する."""
    with (
        patch.object(
            sys,
            "argv",
            [
                "jvstable",
                "load-data",
                "--start-date",
                "2025-02-30",  # 存在しない日付
                "--end-date",
                "2025-03-01",
            ],
        ),
    ):
        with caplog.at_level(logging.ERROR):
            cli.main()
        assert "日付の形式が正しくありません" in caplog.text


def test_main_load_data_courses_option() -> None:
    """main load-data: --courses オプションで競馬場コードを指定する (F05)."""
    with (
        patch.object(
            sys,
            "argv",
            [
                "jvstable",
                "load-data",
                "--start-date",
                "2025-01-01",
                "--end-date",
                "2025-01-31",
                "--courses",
                "05,06",
                "--phase",
                "races",  # 単一フェーズを指定してテストを明確にする
            ],
        ),
        patch("jvstable.cli.DataLoader") as mock_loader_class,
    ):
        mock_loader = MagicMock()
        mock_loader_class.return_value = mock_loader
        mock_loader.load_race_data.return_value = {
            "phase": "races",
            "elapsed_sec": 1.0,
            "record_count_by_spec": {},
            "start_date": "2025-01-01",
            "end_date": "2025-01-31",
            "incremental": False,
        }
        cli.main()
    mock_loader.load_race_data.assert_called_once()
    # load_race_data の第3引数が courses
    call_args = mock_loader.load_race_data.call_args
    assert call_args[0][2] == ["05", "06"]


def test_main_load_data_incremental_option() -> None:
    """main load-data: --incremental オプションで増分モードを指定する."""
    with (
        patch.object(
            sys,
            "argv",
            [
                "jvstable",
                "load-data",
                "--start-date",
                "2025-01-01",
                "--end-date",
                "2025-01-31",
                "--incremental",
                "--phase",
                "races",  # 単一フェーズを指定してテストを明確にする
            ],
        ),
        patch("jvstable.cli.DataLoader") as mock_loader_class,
    ):
        mock_loader = MagicMock()
        mock_loader_class.return_value = mock_loader
        mock_loader.load_race_data.return_value = {
            "phase": "races",
            "elapsed_sec": 1.0,
            "record_count_by_spec": {},
            "start_date": "2025-01-01",
            "end_date": "2025-01-31",
            "incremental": True,
        }
        cli.main()
    mock_loader.load_race_data.assert_called_once()
    call_kw = mock_loader.load_race_data.call_args[1]
    assert call_kw.get("incremental") is True


def test_main_load_data_default_phases() -> None:
    """main load-data: phase 未指定時は races → odds → mining の 3 フェーズを実行する."""
    with (
        patch.object(
            sys,
            "argv",
            [
                "jvstable",
                "load-data",
                "--start-date",
                "2025-01-01",
                "--end-date",
                "2025-01-31",
            ],
        ),
        patch("jvstable.cli.DataLoader") as mock_loader_class,
    ):
        mock_loader = MagicMock()
        mock_loader_class.return_value = mock_loader
        mock_loader.load_race_data.return_value = {
            "phase": "races",
            "elapsed_sec": 1.0,
            "record_count_by_spec": {},
            "start_date": "2025-01-01",
            "end_date": "2025-01-31",
            "incremental": False,
        }
        cli.main()
    # phase 未指定時は races, odds, mining の 3 回呼ばれる
    assert mock_loader.load_race_data.call_count == 3
    phases = [
        call.kwargs.get("phase") for call in mock_loader.load_race_data.call_args_list
    ]
    assert phases == ["races", "odds", "mining"]
