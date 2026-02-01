"""cli モジュールの単体テスト."""

from __future__ import annotations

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
    """main init-db: init_database_schema を呼び出す."""
    with (
        patch.object(sys, "argv", ["jvstable", "init-db"]),
        patch("jvstable.cli.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.init_database_schema") as mock_init,
    ):
        mock_engine.return_value = MagicMock()
        cli.main()
    mock_init.assert_called_once()
    call_kw = mock_init.call_args[1]
    assert call_kw.get("reset_data") is True


def test_main_init_db_preserve_data() -> None:
    """main init-db --preserve-data: reset_data=False で init_database_schema を呼ぶ."""
    with (
        patch.object(sys, "argv", ["jvstable", "init-db", "--preserve-data"]),
        patch("jvstable.cli.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.init_database_schema") as mock_init,
    ):
        mock_engine.return_value = MagicMock()
        cli.main()
    mock_init.assert_called_once()
    call_kw = mock_init.call_args[1]
    assert call_kw.get("reset_data") is False


def test_main_init_db_reset() -> None:
    """main init-db --reset: 完全初期化（reset_data=True）で init_database_schema を呼ぶ."""
    with (
        patch.object(sys, "argv", ["jvstable", "init-db", "--reset"]),
        patch("jvstable.cli.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.init_database_schema") as mock_init,
    ):
        mock_engine.return_value = MagicMock()
        cli.main()
    mock_init.assert_called_once()
    call_kw = mock_init.call_args[1]
    assert call_kw.get("reset_data") is True


def test_main_init_db_reset_overrides_preserve_data() -> None:
    """main init-db --reset --preserve-data: --reset が優先され reset_data=True になる."""
    with (
        patch.object(
            sys, "argv", ["jvstable", "init-db", "--reset", "--preserve-data"]
        ),
        patch("jvstable.cli.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.init_database_schema") as mock_init,
    ):
        mock_engine.return_value = MagicMock()
        cli.main()
    mock_init.assert_called_once()
    call_kw = mock_init.call_args[1]
    assert call_kw.get("reset_data") is True


def test_main_init_db_seed_code_masters() -> None:
    """main init-db --seed-code-masters: seed_code_masters を呼ぶ."""
    with (
        patch.object(sys, "argv", ["jvstable", "init-db", "--seed-code-masters"]),
        patch("jvstable.cli.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.init_database_schema"),
        patch("jvstable.cli.seed_code_masters") as mock_seed,
    ):
        mock_engine.return_value = MagicMock()
        cli.main()
    mock_seed.assert_called_once()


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
        cli.main()
    mock_loader.load_race_data.assert_called_once()
    call_kw = mock_loader.load_race_data.call_args[1]
    assert call_kw.get("phase") == "masters"
