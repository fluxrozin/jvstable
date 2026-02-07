"""cli モジュールの単体テスト."""

from __future__ import annotations

import logging
import runpy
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


def test_main_init_db_calls_recreate_and_init_database_schema() -> None:
    """main init-db: デフォルトで recreate_database を呼び、init_database_schema(reset_data=False) と seed_code_masters を呼ぶ."""
    with (
        patch.object(sys, "argv", ["jvstable", "init-db"]),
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
        patch.object(sys, "argv", ["jvstable", "init-db", "--no-recreate-database"]),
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
        patch.object(sys, "argv", ["jvstable", "init-db"]),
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
        patch.object(sys, "argv", ["jvstable", "init-db", "--no-seed-code-masters"]),
        patch("jvstable.cli.init_db.recreate_database"),
        patch("jvstable.cli.init_db.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.init_db.init_database_schema"),
        patch("jvstable.cli.init_db.seed_code_masters") as mock_seed,
    ):
        mock_engine.return_value = MagicMock()
        cli.main()
    mock_seed.assert_not_called()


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


def test_main_refresh_jockey_transfers_cmd() -> None:
    """main refresh-jockey-transfers: refresh_jockey_transfers を呼ぶ."""
    with (
        patch.object(sys, "argv", ["jvstable", "refresh-jockey-transfers"]),
        patch("jvstable.cli.seed.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.seed.refresh_jockey_transfers") as mock_refresh,
    ):
        mock_engine.return_value = MagicMock()
        cli.main()
    mock_refresh.assert_called_once()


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
    # phase 未指定時は masters, pedigree, races, odds, mining の 5 回呼ばれる（日次更新でマスタ・血統も含む）
    assert mock_loader.load_race_data.call_count == 5
    phases = [
        call.kwargs.get("phase") for call in mock_loader.load_race_data.call_args_list
    ]
    assert phases == ["masters", "pedigree", "races", "odds", "mining"]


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
    # --setup 時はマスタは別コマンドで1回だけ実行するため、phase 省略では races, odds, mining の 3 回のみ
    assert mock_loader.load_race_data.call_count == 3
    phases = [
        call.kwargs.get("phase") for call in mock_loader.load_race_data.call_args_list
    ]
    assert phases == ["races", "odds", "mining"]


def test_cli_main_module_invokes_main() -> None:
    """python -m jvstable.cli で __main__ が main() を呼ぶ（カバレッジ用）."""
    with patch("jvstable.cli.main") as mock_main:
        runpy.run_module("jvstable.cli.__main__", run_name="__main__")
    mock_main.assert_called_once()


def test_audit_load_cmd_error_exits(capsys: pytest.CaptureFixture[str]) -> None:
    """audit-load: audit_load が error を返すとメッセージを表示して SystemExit(1)."""
    with (
        patch("jvstable.cli.audit.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.audit.audit_load") as mock_audit,
    ):
        mock_engine.return_value = MagicMock()
        mock_audit.return_value = {"error": "照合対象の run がありません"}
        with pytest.raises(SystemExit, match="1"):
            cli.audit_load_cmd(phase="races")
    out, _ = capsys.readouterr()
    assert "照合対象の run がありません" in out


def test_audit_load_cmd_success_races(capsys: pytest.CaptureFixture[str]) -> None:
    """audit-load: phase=races で成功時は RA/SE を表示."""
    with (
        patch("jvstable.cli.audit.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.audit.audit_load") as mock_audit,
    ):
        mock_engine.return_value = MagicMock()
        mock_audit.return_value = {
            "phase": "races",
            "key": "k1",
            "start_date": "2022-01-01",
            "end_date": "2022-01-31",
            "all_ok": True,
            "RA": {"expected": 10, "actual": 10, "ok": True},
            "SE": {"expected": 120, "actual": 120, "ok": True},
        }
        cli.audit_load_cmd(phase="races")
    out, _ = capsys.readouterr()
    assert "phase=races" in out
    assert "RA(races)" in out
    assert "SE(race_entries)" in out


def test_audit_load_cmd_success_masters(capsys: pytest.CaptureFixture[str]) -> None:
    """audit-load: phase=masters で成功時は UM/KS/CH/BN/BR を表示."""
    with (
        patch("jvstable.cli.audit.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.audit.audit_load") as mock_audit,
    ):
        mock_engine.return_value = MagicMock()
        mock_audit.return_value = {
            "phase": "masters",
            "key": "k1",
            "all_ok": True,
            "UM": {"expected": 90, "actual": 100},
            "KS": {"expected": 40, "actual": 50},
            "CH": {"expected": 25, "actual": 30},
            "BN": {"expected": 35, "actual": 40},
            "BR": {"expected": 15, "actual": 20},
        }
        cli.audit_load_cmd(phase="masters")
    out, _ = capsys.readouterr()
    assert "phase=masters" in out
    assert "UM(horses)" in out
    assert "BR(breeders)" in out


def test_audit_load_cmd_success_odds(capsys: pytest.CaptureFixture[str]) -> None:
    """audit-load: phase=odds で成功時は actual を表示."""
    with (
        patch("jvstable.cli.audit.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.audit.audit_load") as mock_audit,
    ):
        mock_engine.return_value = MagicMock()
        mock_audit.return_value = {
            "phase": "odds",
            "key": "k1",
            "start_date": "2022-01-01",
            "end_date": "2022-01-31",
            "all_ok": True,
            "actual": {
                "odds": 100,
                "odds_win_history": 200,
                "payouts": 50,
                "ticket_counts": 80,
            },
        }
        cli.audit_load_cmd(phase="odds")
    out, _ = capsys.readouterr()
    assert "phase=odds" in out
    assert "odds" in out


def test_audit_load_cmd_success_mining(capsys: pytest.CaptureFixture[str]) -> None:
    """audit-load: phase=mining で成功時は DM/TM を表示."""
    with (
        patch("jvstable.cli.audit.create_engine_from_env") as mock_engine,
        patch("jvstable.cli.audit.audit_load") as mock_audit,
    ):
        mock_engine.return_value = MagicMock()
        mock_audit.return_value = {
            "phase": "mining",
            "key": "k1",
            "start_date": "2022-01-01",
            "end_date": "2022-01-31",
            "all_ok": True,
            "DM": {"expected": 5, "actual": 5, "ok": True},
            "TM": {"expected": 5, "actual": 5, "ok": True},
        }
        cli.audit_load_cmd(phase="mining")
    out, _ = capsys.readouterr()
    assert "phase=mining" in out
    assert "DM" in out
    assert "TM" in out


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
