"""cli モジュールの単体テスト."""

from __future__ import annotations

import logging
import runpy
import sys
from pathlib import Path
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


def test_main_init_db_calls_recreate_and_init_database_schema() -> None:
    """main init-db: デフォルトで recreate_database を呼び、init_database_schema(reset_data=False) と seed_code_masters を呼ぶ."""
    with (
        patch.object(sys, "argv", ["jvstable", "init-db", "-y"]),
        patch("jvstable.cli.init_db._stop_admin_ui", return_value=False),
        patch("jvstable.cli.init_db.recreate_database") as mock_recreate,
        patch("jvstable.cli.init_db.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.init_db.init_database_schema") as mock_init,
        patch("jvstable.cli.init_db.seed_code_masters") as mock_seed,
    ):
        mock_engine.return_value = MagicMock()
        cli.main()
    mock_recreate.assert_called_once()
    mock_init.assert_called_once()
    call_kw = mock_init.call_args[1]
    assert call_kw.get("reset_data") is False
    mock_seed.assert_called_once()


def test_main_init_db_no_recreate_database_uses_drop_objects() -> None:
    """main init-db --no-recreate-database: recreate_database は呼ばず、init_database_schema(reset_data=True) を呼ぶ."""
    with (
        patch.object(
            sys, "argv", ["jvstable", "init-db", "--no-recreate-database", "-y"]
        ),
        patch("jvstable.cli.init_db._stop_admin_ui", return_value=False),
        patch("jvstable.cli.init_db.recreate_database") as mock_recreate,
        patch("jvstable.cli.init_db.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.init_db.init_database_schema") as mock_init,
        patch("jvstable.cli.init_db.seed_code_masters"),
    ):
        mock_engine.return_value = MagicMock()
        cli.main()
    mock_recreate.assert_not_called()
    mock_init.assert_called_once()
    call_kw = mock_init.call_args[1]
    assert call_kw.get("reset_data") is True


def test_main_init_db_seed_code_masters_by_default() -> None:
    """main init-db: デフォルトで seed_code_masters を呼ぶ."""
    with (
        patch.object(sys, "argv", ["jvstable", "init-db", "-y"]),
        patch("jvstable.cli.init_db._stop_admin_ui", return_value=False),
        patch("jvstable.cli.init_db.recreate_database"),
        patch("jvstable.cli.init_db.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.init_db.init_database_schema"),
        patch("jvstable.cli.init_db.seed_code_masters") as mock_seed,
    ):
        mock_engine.return_value = MagicMock()
        cli.main()
    mock_seed.assert_called_once()


def test_main_init_db_no_seed_code_masters() -> None:
    """main init-db --no-seed-code-masters: seed_code_masters を呼ばない."""
    with (
        patch.object(
            sys, "argv", ["jvstable", "init-db", "--no-seed-code-masters", "-y"]
        ),
        patch("jvstable.cli.init_db._stop_admin_ui", return_value=False),
        patch("jvstable.cli.init_db.recreate_database"),
        patch("jvstable.cli.init_db.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.init_db.init_database_schema"),
        patch("jvstable.cli.init_db.seed_code_masters") as mock_seed,
    ):
        mock_engine.return_value = MagicMock()
        cli.main()
    mock_seed.assert_not_called()


def test_main_init_db_resets_progress() -> None:
    """main init-db: DB再構築時に load_progress.json をリセットする."""
    with (
        patch.object(sys, "argv", ["jvstable", "init-db", "-y"]),
        patch("jvstable.cli.init_db._stop_admin_ui", return_value=False),
        patch("jvstable.cli.init_db.recreate_database"),
        patch("jvstable.cli.init_db.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.init_db.init_database_schema"),
        patch("jvstable.cli.init_db.seed_code_masters"),
        patch("jvstable.cli.init_db.reset_all_progress") as mock_reset,
    ):
        mock_engine.return_value = MagicMock()
        mock_reset.return_value = 3
        cli.main()
    mock_reset.assert_called_once()


def test_init_db_stops_and_restarts_admin_ui() -> None:
    """init-db: admin-ui サービスを停止し、処理後に再開する."""
    with (
        patch.object(sys, "argv", ["jvstable", "init-db", "-y"]),
        patch("jvstable.cli.init_db._stop_admin_ui", return_value=True) as mock_stop,
        patch("jvstable.cli.init_db._start_admin_ui") as mock_start,
        patch("jvstable.cli.init_db.recreate_database"),
        patch("jvstable.cli.init_db.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.init_db.init_database_schema"),
        patch("jvstable.cli.init_db.seed_code_masters"),
    ):
        mock_engine.return_value = MagicMock()
        cli.main()
    mock_stop.assert_called_once()
    mock_start.assert_called_once()


def test_init_db_restarts_admin_ui_on_error() -> None:
    """init-db: 処理中にエラーが発生しても admin-ui サービスを再開する."""
    with (
        patch("jvstable.cli.init_db._stop_admin_ui", return_value=True),
        patch("jvstable.cli.init_db._start_admin_ui") as mock_start,
        patch(
            "jvstable.cli.init_db.recreate_database",
            side_effect=RuntimeError("DB error"),
        ),
    ):
        with pytest.raises(RuntimeError, match="DB error"):
            from jvstable.cli.init_db import init_db

            init_db(skip_confirm=True)
    mock_start.assert_called_once()


def test_init_db_skips_restart_when_not_stopped() -> None:
    """init-db: admin-ui を停止しなかった場合は再開もしない."""
    with (
        patch.object(sys, "argv", ["jvstable", "init-db", "-y"]),
        patch("jvstable.cli.init_db._stop_admin_ui", return_value=False),
        patch("jvstable.cli.init_db._start_admin_ui") as mock_start,
        patch("jvstable.cli.init_db.recreate_database"),
        patch("jvstable.cli.init_db.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.init_db.init_database_schema"),
        patch("jvstable.cli.init_db.seed_code_masters"),
    ):
        mock_engine.return_value = MagicMock()
        cli.main()
    mock_start.assert_not_called()


def test_init_db_archives_log_files(tmp_path: Path) -> None:
    """init-db: logs/ 内の .log ファイルをアーカイブする."""
    from jvstable.cli.init_db import _archive_logs

    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    (log_dir / "load-data.log").write_text("test log 1")
    (log_dir / "admin-ui-out.log").write_text("test log 2")
    (log_dir / "progress.json").write_text("{}")  # .log 以外はスキップ

    result = _archive_logs(log_dir)

    assert result["archived"] == 2
    assert result["deleted"] == 0
    assert not (log_dir / "load-data.log").exists()
    assert not (log_dir / "admin-ui-out.log").exists()
    assert (log_dir / "progress.json").exists()  # .json は残る
    archive_dir = log_dir / "archive"
    assert archive_dir.exists()
    archive_files = list(archive_dir.glob("*.log"))
    assert len(archive_files) == 2


def test_init_db_deletes_test_log_files(tmp_path: Path) -> None:
    """init-db: test_ プレフィックスのログは削除する."""
    from jvstable.cli.init_db import _archive_logs

    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    (log_dir / "test_something.log").write_text("test output")
    (log_dir / "test_another.log").write_text("test output 2")
    (log_dir / "load-data.log").write_text("real log")

    result = _archive_logs(log_dir)

    assert result["deleted"] == 2
    assert result["archived"] == 1
    assert not (log_dir / "test_something.log").exists()
    assert not (log_dir / "test_another.log").exists()
    assert not (log_dir / "load-data.log").exists()  # アーカイブ済み
    archive_files = list((log_dir / "archive").glob("*.log"))
    assert len(archive_files) == 1


def test_init_db_archive_logs_skips_locked_files(tmp_path: Path) -> None:
    """init-db: ロック中のログファイルはスキップしてエラーにしない."""
    from jvstable.cli.init_db import _archive_logs

    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    locked_file = log_dir / "locked.log"
    locked_file.write_text("locked content")

    with patch.object(Path, "rename", side_effect=OSError("locked")):
        result = _archive_logs(log_dir)

    assert result["archived"] == 0
    assert locked_file.exists()  # 移動されずに残る


def test_get_service_status_returns_none_without_nssm() -> None:
    """_get_service_status: nssm 未導入時は None を返す."""
    from jvstable.cli.init_db import _get_service_status

    with patch("jvstable.cli.init_db.shutil.which", return_value=None):
        assert _get_service_status() is None


def test_stop_admin_ui_skips_when_not_running() -> None:
    """_stop_admin_ui: サービスが停止中なら何もしない."""
    from jvstable.cli.init_db import _stop_admin_ui

    with patch(
        "jvstable.cli.init_db._get_service_status", return_value="SERVICE_STOPPED"
    ):
        assert _stop_admin_ui() is False


def test_stop_admin_ui_uses_elevator_on_failure() -> None:
    """_stop_admin_ui: 直接停止に失敗したら gsudo/sudo で昇格リトライする."""
    from jvstable.cli.init_db import _stop_admin_ui

    failed = MagicMock(returncode=1, stdout="", stderr="access denied")
    success = MagicMock(returncode=0, stdout="", stderr="")

    with (
        patch(
            "jvstable.cli.init_db._get_service_status", return_value="SERVICE_RUNNING"
        ),
        patch(
            "jvstable.cli.init_db._run_nssm", side_effect=[failed, success]
        ) as mock_run,
        patch("jvstable.cli.init_db._find_elevator", return_value="gsudo"),
    ):
        assert _stop_admin_ui() is True
    # 2回目の呼び出しで elevator=gsudo が渡されている
    assert mock_run.call_count == 2
    assert mock_run.call_args_list[1][1].get("elevator") == "gsudo"


def test_main_seed_code_masters_cmd() -> None:
    """main seed-code-masters: seed_code_masters を呼ぶ."""
    with (
        patch.object(sys, "argv", ["jvstable", "seed-code-masters"]),
        patch("jvstable.cli.seed.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.seed.seed_code_masters") as mock_seed,
    ):
        mock_engine.return_value = MagicMock()
        cli.main()
    mock_seed.assert_called_once()


def test_main_refresh_pedigree_cmd() -> None:
    """main refresh-pedigree: refresh_pedigree_closure をデフォルト4代で呼ぶ."""
    with (
        patch.object(sys, "argv", ["jvstable", "refresh-pedigree"]),
        patch("jvstable.cli.seed.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.seed.refresh_pedigree_closure") as mock_refresh,
    ):
        mock_engine.return_value = MagicMock()
        cli.main()
    mock_refresh.assert_called_once_with(mock_engine.return_value, generations=4)


def test_main_refresh_pedigree_cmd_with_generations() -> None:
    """main refresh-pedigree 5: refresh_pedigree_closure を5代で呼ぶ."""
    with (
        patch.object(sys, "argv", ["jvstable", "refresh-pedigree", "5"]),
        patch("jvstable.cli.seed.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.seed.refresh_pedigree_closure") as mock_refresh,
    ):
        mock_engine.return_value = MagicMock()
        cli.main()
    mock_refresh.assert_called_once_with(mock_engine.return_value, generations=5)


def test_main_refresh_pedigree_cmd_with_3_generations() -> None:
    """main refresh-pedigree 3: refresh_pedigree_closure を3代で呼ぶ."""
    with (
        patch.object(sys, "argv", ["jvstable", "refresh-pedigree", "3"]),
        patch("jvstable.cli.seed.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.seed.refresh_pedigree_closure") as mock_refresh,
    ):
        mock_engine.return_value = MagicMock()
        cli.main()
    mock_refresh.assert_called_once_with(mock_engine.return_value, generations=3)


def test_main_refresh_training_race_ids_cmd() -> None:
    """main refresh-training-race-ids: refresh_training_record_race_ids を呼ぶ."""
    with (
        patch.object(sys, "argv", ["jvstable", "refresh-training-race-ids"]),
        patch("jvstable.cli.seed.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.seed.refresh_training_record_race_ids") as mock_refresh,
    ):
        mock_engine.return_value = MagicMock()
        cli.main()
    mock_refresh.assert_called_once()


def test_main_apply_views_cmd() -> None:
    """main apply-views: run_sql_file(views.sql) を呼ぶ."""
    with (
        patch.object(sys, "argv", ["jvstable", "apply-views"]),
        patch("jvstable.cli.seed.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.seed.run_sql_file") as mock_run,
    ):
        mock_engine.return_value = MagicMock()
        cli.main()
    mock_run.assert_called_once()
    assert "views.sql" in str(mock_run.call_args[0][1])


def test_main_apply_indexes_cmd() -> None:
    """main apply-indexes: run_indexes_with_progress(indexes.sql) を呼ぶ."""
    with (
        patch.object(sys, "argv", ["jvstable", "apply-indexes"]),
        patch("jvstable.cli.seed.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.seed.run_indexes_with_progress") as mock_run,
    ):
        mock_engine.return_value = MagicMock()
        mock_run.return_value = {
            "tables": 26,
            "indexes": 92,
            "elapsed_seconds": 1.5,
            "elapsed_formatted": "1秒",
        }
        cli.main()
    mock_run.assert_called_once()
    assert "indexes.sql" in str(mock_run.call_args[0][1])


def test_main_refresh_statistics_cmd() -> None:
    """main refresh-statistics: refresh_all_statistics を呼ぶ."""
    with (
        patch.object(sys, "argv", ["jvstable", "refresh-statistics"]),
        patch("jvstable.cli.seed.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.seed.refresh_all_statistics") as mock_refresh,
    ):
        mock_engine.return_value = MagicMock()
        cli.main()
    mock_refresh.assert_called_once()


def test_main_check_stubs_cmd(capsys: pytest.CaptureFixture[str]) -> None:
    """main check-stubs: run_check_stubs の結果を format_check_stubs_output で表示する."""
    with (
        patch.object(sys, "argv", ["jvstable", "check-stubs"]),
        patch("jvstable.cli.check_stubs.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.check_stubs.run_check_stubs") as mock_run,
        patch("jvstable.cli.check_stubs.format_check_stubs_output") as mock_fmt,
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
                "--log-file",
                "logs/test_load-data.log",
            ],
        ),
        patch("jvstable.cli.load_data.DataLoader") as mock_loader_class,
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
        }
        cli.main()
    mock_loader.load_race_data.assert_called_once()
    call_kw = mock_loader.load_race_data.call_args[1]
    assert call_kw.get("phase") == "masters"


def test_main_load_data_default_dates(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """main load-data: --start-date 省略時は3日前、--end-date 省略時は3日後をデフォルトとする."""
    from datetime import date, timedelta

    today = date.today()
    three_days_ago = today - timedelta(days=3)
    three_days_later = today + timedelta(days=3)
    with (
        patch.object(
            sys,
            "argv",
            [
                "jvstable",
                "load-data",
                "--phase",
                "masters",
                "--log-file",
                "logs/test_load-data.log",
            ],
        ),
        patch("jvstable.cli.load_data.DataLoader") as mock_loader_class,
        caplog.at_level(logging.INFO),
    ):
        mock_loader = MagicMock()
        mock_loader_class.return_value = mock_loader
        mock_loader.load_race_data.return_value = {
            "phase": "masters",
            "elapsed_sec": 1.0,
            "record_count_by_spec": {},
            "start_date": str(three_days_ago),
            "end_date": str(three_days_later),
        }
        cli.main()
    # デフォルト日付が使用されたログが出力される
    assert "省略のため実行日の3日前" in caplog.text
    assert "省略のため実行日の3日後" in caplog.text
    # load_race_data に 3日前〜3日後 が渡される
    mock_loader.load_race_data.assert_called_once()
    call_args = mock_loader.load_race_data.call_args[0]
    assert call_args[0] == three_days_ago  # start
    assert call_args[1] == three_days_later  # end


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
                "--log-file",
                "logs/test_load-data.log",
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
                "--log-file",
                "logs/test_load-data.log",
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
                "--log-file",
                "logs/test_load-data.log",
            ],
        ),
        patch("jvstable.cli.load_data.DataLoader") as mock_loader_class,
    ):
        mock_loader = MagicMock()
        mock_loader_class.return_value = mock_loader
        mock_loader.load_race_data.return_value = {
            "phase": "races",
            "elapsed_sec": 1.0,
            "record_count_by_spec": {},
            "start_date": "2025-01-01",
            "end_date": "2025-01-31",
        }
        cli.main()
    mock_loader.load_race_data.assert_called_once()
    # load_race_data の第3引数が courses
    call_args = mock_loader.load_race_data.call_args
    assert call_args[0][2] == ["05", "06"]


def test_main_load_data_default_phases() -> None:
    """main load-data: phase 未指定時は masters → pedigree → races → odds → mining の 5 フェーズを実行する."""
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
                "--log-file",
                "logs/test_load-data.log",
            ],
        ),
        patch("jvstable.cli.load_data.DataLoader") as mock_loader_class,
    ):
        mock_loader = MagicMock()
        mock_loader_class.return_value = mock_loader
        mock_loader.load_race_data.return_value = {
            "phase": "races",
            "elapsed_sec": 1.0,
            "record_count_by_spec": {},
            "start_date": "2025-01-01",
            "end_date": "2025-01-31",
        }
        cli.main()
    # phase 未指定時は masters, pedigree, races, stats, odds, mining の 6 回呼ばれる（日次更新でマスタ・血統も含む）
    assert mock_loader.load_race_data.call_count == 6
    phases = [
        call.kwargs.get("phase") for call in mock_loader.load_race_data.call_args_list
    ]
    assert phases == ["masters", "pedigree", "races", "stats", "odds", "mining"]


def test_main_load_data_default_phases_with_setup() -> None:
    """main load-data: phase 未指定かつ --setup 時は races → odds → mining の 3 フェーズのみ（masters は含めない）。"""
    with (
        patch.object(
            sys,
            "argv",
            [
                "jvstable",
                "load-data",
                "--start-date",
                "1986-01-01",
                "--end-date",
                "2025-12-31",
                "--setup",
                "--log-file",
                "logs/test_load-data.log",
            ],
        ),
        patch("jvstable.cli.load_data.DataLoader") as mock_loader_class,
    ):
        mock_loader = MagicMock()
        mock_loader_class.return_value = mock_loader
        mock_loader.load_race_data.return_value = {
            "phase": "races",
            "elapsed_sec": 1.0,
            "record_count_by_spec": {},
            "start_date": "1986-01-01",
            "end_date": "2025-12-31",
        }
        cli.main()
    # --setup 時はマスタは別コマンドで1回だけ実行するため、phase 省略では races, stats, odds, mining の 4 回のみ
    assert mock_loader.load_race_data.call_count == 4
    phases = [
        call.kwargs.get("phase") for call in mock_loader.load_race_data.call_args_list
    ]
    assert phases == ["races", "stats", "odds", "mining"]


def test_cli_main_module_invokes_main() -> None:
    """python -m jvstable.cli で __main__ が main() を呼ぶ（カバレッジ用）."""
    with patch("jvstable.cli.main") as mock_main:
        runpy.run_module("jvstable.cli.__main__", run_name="__main__")
    mock_main.assert_called_once()


def test_check_integrity_cmd_ok(capsys: pytest.CaptureFixture[str]) -> None:
    """check-integrity: 不整合なしの場合は正常終了."""
    with (
        patch("jvstable.cli.audit.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.audit.check_integrity") as mock_check,
    ):
        mock_engine.return_value = MagicMock()
        mock_check.return_value = {
            "all_ok": True,
            "race_date_mismatches": [],
            "duplicate_entries": [],
        }
        cli.check_integrity_cmd()
    out, _ = capsys.readouterr()
    assert "整合性チェック結果" in out
    assert "OK（不整合なし）" in out


def test_check_integrity_cmd_failures_exits(capsys: pytest.CaptureFixture[str]) -> None:
    """check-integrity: 不整合があると SystemExit(1)."""
    with (
        patch("jvstable.cli.audit.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.audit.check_integrity") as mock_check,
    ):
        mock_engine.return_value = MagicMock()
        mock_check.return_value = {
            "all_ok": False,
            "race_date_mismatches": [
                {
                    "race_id": "R1",
                    "entries_date": "2022-01-01",
                    "races_date": "2022-01-02",
                    "count": 1,
                },
            ],
            "duplicate_entries": [],
        }
        with pytest.raises(SystemExit, match="1"):
            cli.check_integrity_cmd()
    out, _ = capsys.readouterr()
    assert "NG" in out


def test_check_integrity_cmd_with_dates(capsys: pytest.CaptureFixture[str]) -> None:
    """check-integrity: --start-date / --end-date 指定時に件数サマリを出力."""
    with (
        patch("jvstable.cli.audit.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.audit.check_integrity") as mock_check,
    ):
        mock_engine.return_value = MagicMock()
        mock_check.return_value = {
            "all_ok": True,
            "race_date_mismatches": [],
            "duplicate_entries": [],
            "count_summary": [
                {"date": "2022-01-05", "races_count": 12, "entries_count": 168},
            ],
        }
        cli.check_integrity_cmd(start_date="2022-01-01", end_date="2022-01-31")
    out, _ = capsys.readouterr()
    assert "期間別件数サマリ" in out
    assert "2022-01-05" in out
    # check_integrity に date オブジェクトが渡されたことを確認
    from datetime import date

    call_args = mock_check.call_args
    assert call_args.kwargs["start_date"] == date(2022, 1, 1)
    assert call_args.kwargs["end_date"] == date(2022, 1, 31)


def test_check_integrity_cmd_invalid_date_exits(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """check-integrity: 不正な日付形式で SystemExit(1)."""
    with pytest.raises(SystemExit, match="1"):
        cli.check_integrity_cmd(start_date="invalid", end_date="2022-01-31")
    out, _ = capsys.readouterr()
    assert "日付の形式が不正" in out


# --- refresh-derived コマンドのテスト ---


def test_refresh_derived_cmd_all(caplog: pytest.LogCaptureFixture) -> None:
    """refresh-derived: target=all で全派生カラムを更新."""
    with (
        patch("jvstable.cli.seed.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.seed.update_derived_column") as mock_update,
    ):
        mock_engine.return_value = MagicMock()
        mock_update.return_value = {
            "interval_days": 100,
            "post_pace_position_4c_ratio": 80,
            "post_speed_figure": 90,
        }
        with caplog.at_level("INFO"):
            cli.refresh_derived_cmd(target="all", force=False)
    mock_update.assert_called_once()
    call_args = mock_update.call_args
    assert call_args[0][1] == "all"
    assert call_args[1]["force"] is False
    assert "派生カラムの更新が完了しました" in caplog.text
    assert "合計 270 件" in caplog.text


def test_refresh_derived_cmd_single_target(caplog: pytest.LogCaptureFixture) -> None:
    """refresh-derived: 単一 target で特定カラムのみ更新."""
    with (
        patch("jvstable.cli.seed.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.seed.update_derived_column") as mock_update,
    ):
        mock_engine.return_value = MagicMock()
        mock_update.return_value = {"interval_days": 50}
        with caplog.at_level("INFO"):
            cli.refresh_derived_cmd(target="interval_days", force=False)
    call_args = mock_update.call_args
    assert call_args[0][1] == "interval_days"
    assert "interval_days: 50 件更新" in caplog.text


def test_refresh_derived_cmd_force(caplog: pytest.LogCaptureFixture) -> None:
    """refresh-derived: --force オプションで強制再計算."""
    with (
        patch("jvstable.cli.seed.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.seed.update_derived_column") as mock_update,
    ):
        mock_engine.return_value = MagicMock()
        mock_update.return_value = {"post_speed_figure": 200}
        with caplog.at_level("INFO"):
            cli.refresh_derived_cmd(target="post_speed_figure", force=True)
    call_args = mock_update.call_args
    assert call_args[1]["force"] is True
    assert "強制再計算" in caplog.text
