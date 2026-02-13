"""admin_ui.services モジュールの単体テスト."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

# --- services/command_runner.py ---


class TestCommandRunnerExtended:
    """admin_ui.services.command_runner の拡張テスト."""

    def test_run_load_data_success(self) -> None:
        """load-data実行（成功）."""
        from jvstable.admin_ui.services import command_runner

        with (
            patch("subprocess.Popen") as mock_popen,
            patch(
                "jvstable.admin_ui.services.command_runner.is_command_running",
                return_value=False,
            ),
        ):
            mock_proc = MagicMock()
            mock_proc.poll.return_value = None
            mock_popen.return_value = mock_proc

            result = command_runner.run_load_data(
                "2024-01-01", "2024-01-02", "races", False
            )
            assert result.success is True
            assert "load-data" in result.message
            mock_popen.assert_called_once()

    def test_run_load_data_already_running(self) -> None:
        """load-data実行（既に実行中）."""
        from jvstable.admin_ui.services import command_runner

        with patch(
            "jvstable.admin_ui.services.command_runner.is_command_running",
            return_value=True,
        ):
            result = command_runner.run_load_data("2024-01-01", "2024-01-02")
            assert result.success is False
            assert "既に実行中" in result.message

    def test_run_load_data_with_setup(self) -> None:
        """load-data実行（--setupオプション）."""
        from jvstable.admin_ui.services import command_runner

        with (
            patch("subprocess.Popen") as mock_popen,
            patch(
                "jvstable.admin_ui.services.command_runner.is_command_running",
                return_value=False,
            ),
        ):
            mock_proc = MagicMock()
            mock_proc.poll.return_value = None
            mock_popen.return_value = mock_proc

            result = command_runner.run_load_data(
                "2024-01-01", "2024-01-02", None, True
            )
            assert result.success is True
            # --setupオプションが含まれていることを確認
            call_args = mock_popen.call_args[0][0]
            assert "--setup" in call_args or any(
                "setup" in str(arg) for arg in call_args
            )

    def test_run_check_stubs_success(self) -> None:
        """check-stubs実行（成功）."""
        from jvstable.admin_ui.services import command_runner

        with (
            patch("subprocess.Popen") as mock_popen,
            patch(
                "jvstable.admin_ui.services.command_runner.is_command_running",
                return_value=False,
            ),
        ):
            mock_proc = MagicMock()
            mock_proc.poll.return_value = None
            mock_popen.return_value = mock_proc

            result = command_runner.run_check_stubs()
            assert result.success is True
            assert "check-stubs" in result.message

    def test_run_check_stubs_already_running(self) -> None:
        """check-stubs実行（既に実行中）."""
        from jvstable.admin_ui.services import command_runner

        with patch(
            "jvstable.admin_ui.services.command_runner.is_command_running",
            return_value=True,
        ):
            result = command_runner.run_check_stubs()
            assert result.success is False

    def test_run_refresh_statistics_success(self) -> None:
        """refresh-statistics実行（成功）."""
        from jvstable.admin_ui.services import command_runner

        with (
            patch("subprocess.Popen") as mock_popen,
            patch(
                "jvstable.admin_ui.services.command_runner.is_command_running",
                return_value=False,
            ),
        ):
            mock_proc = MagicMock()
            mock_proc.poll.return_value = None
            mock_popen.return_value = mock_proc

            result = command_runner.run_refresh_statistics()
            assert result.success is True
            assert "refresh-statistics" in result.message

    def test_run_refresh_derived_success(self) -> None:
        """refresh-derived実行（成功）."""
        from jvstable.admin_ui.services import command_runner

        with (
            patch("subprocess.Popen") as mock_popen,
            patch(
                "jvstable.admin_ui.services.command_runner.is_command_running",
                return_value=False,
            ),
        ):
            mock_proc = MagicMock()
            mock_proc.poll.return_value = None
            mock_popen.return_value = mock_proc

            result = command_runner.run_refresh_derived("all", False)
            assert result.success is True
            assert "refresh-derived" in result.message

    def test_run_refresh_derived_with_force(self) -> None:
        """refresh-derived実行（--forceオプション）."""
        from jvstable.admin_ui.services import command_runner

        with (
            patch("subprocess.Popen") as mock_popen,
            patch(
                "jvstable.admin_ui.services.command_runner.is_command_running",
                return_value=False,
            ),
        ):
            mock_proc = MagicMock()
            mock_proc.poll.return_value = None
            mock_popen.return_value = mock_proc

            result = command_runner.run_refresh_derived("horses", True)
            assert result.success is True
            # --forceオプションが含まれていることを確認
            call_args = mock_popen.call_args[0][0]
            assert "--force" in call_args

    def test_get_running_commands_ui_only(self) -> None:
        """実行中コマンド取得（UIプロセスのみ）."""
        from jvstable.admin_ui.services import command_runner

        mock_proc = MagicMock()
        mock_proc.poll.return_value = None
        mock_proc.pid = 12345

        command_runner._running_processes = {
            "test-key": {
                "type": "load-data",
                "command": "test command",
                "process": mock_proc,
                "status": "running",
                "started_at": datetime.now(tz=timezone.utc).isoformat(),
            }
        }

        with patch(
            "jvstable.admin_ui.services.command_runner._find_jvstable_processes",
            return_value=[],
        ):
            result = command_runner.get_running_commands(unique_only=True)
            assert len(result) == 1
            assert result["test-key"]["source"] == "ui"

        # クリーンアップ
        command_runner._running_processes = {}

    def test_get_running_commands_cli_only(self) -> None:
        """実行中コマンド取得（CLIプロセスのみ）."""
        from jvstable.admin_ui.services import command_runner

        command_runner._running_processes = {}

        with patch(
            "jvstable.admin_ui.services.command_runner._find_jvstable_processes",
            return_value=[
                {
                    "pid": 12345,
                    "type": "load-data",
                    "command": "python -m jvstable.cli load-data",
                    "started_at": datetime.now(tz=timezone.utc).isoformat(),
                }
            ],
        ):
            result = command_runner.get_running_commands(unique_only=True)
            assert len(result) == 1
            assert "cli_12345" in result
            assert result["cli_12345"]["source"] == "cli"

    def test_get_running_commands_completed_process(self) -> None:
        """実行中コマンド取得（完了済みプロセス）."""
        from jvstable.admin_ui.services import command_runner

        mock_proc = MagicMock()
        mock_proc.poll.return_value = 0  # 完了
        mock_proc.returncode = 0
        mock_proc.pid = 12345

        command_runner._running_processes = {
            "test-key": {
                "type": "load-data",
                "command": "test command",
                "process": mock_proc,
                "status": "running",
                "started_at": datetime.now(tz=timezone.utc).isoformat(),
            }
        }

        with patch(
            "jvstable.admin_ui.services.command_runner._find_jvstable_processes",
            return_value=[],
        ):
            result = command_runner.get_running_commands(unique_only=True)
            assert result["test-key"]["status"] == "completed"
            assert result["test-key"]["return_code"] == 0

        # クリーンアップ
        command_runner._running_processes = {}

    def test_find_jvstable_processes(self) -> None:
        """jvstableプロセス検索."""
        from jvstable.admin_ui.services import command_runner

        mock_proc1 = MagicMock()
        mock_proc1.info = {
            "pid": 12345,
            "cmdline": ["python", "-m", "jvstable.cli", "load-data"],
            "create_time": datetime.now(tz=timezone.utc).timestamp(),
            "name": "python.exe",
        }

        mock_proc2 = MagicMock()
        mock_proc2.info = {
            "pid": 12346,
            "cmdline": ["python", "-m", "jvstable.cli", "check-stubs"],
            "create_time": datetime.now(tz=timezone.utc).timestamp(),
            "name": "python.exe",
        }

        with patch("psutil.process_iter", return_value=[mock_proc1, mock_proc2]):
            result = command_runner._find_jvstable_processes(unique_only=True)
            assert len(result) >= 1
            assert any(p["type"] == "load-data" for p in result)

    def test_find_jvstable_processes_unique_only(self) -> None:
        """jvstableプロセス検索（unique_only=True）."""
        from jvstable.admin_ui.services import command_runner

        mock_proc1 = MagicMock()
        mock_proc1.info = {
            "pid": 12345,
            "cmdline": ["python", "-m", "jvstable.cli", "load-data"],
            "create_time": datetime.now(tz=timezone.utc).timestamp(),
            "name": "python.exe",
        }

        mock_proc2 = MagicMock()
        mock_proc2.info = {
            "pid": 12346,
            "cmdline": ["python", "-m", "jvstable.cli", "load-data"],
            "create_time": datetime.now(tz=timezone.utc).timestamp(),
            "name": "python.exe",
        }

        with patch("psutil.process_iter", return_value=[mock_proc1, mock_proc2]):
            result = command_runner._find_jvstable_processes(unique_only=True)
            # 同じタイプは1つだけ
            load_data_count = sum(1 for p in result if p["type"] == "load-data")
            assert load_data_count == 1

    def test_find_jvstable_processes_all(self) -> None:
        """jvstableプロセス検索（unique_only=False）."""
        from jvstable.admin_ui.services import command_runner

        mock_proc1 = MagicMock()
        mock_proc1.info = {
            "pid": 12345,
            "cmdline": ["python", "-m", "jvstable.cli", "load-data"],
            "create_time": datetime.now(tz=timezone.utc).timestamp(),
            "name": "python.exe",
        }

        mock_proc2 = MagicMock()
        mock_proc2.info = {
            "pid": 12346,
            "cmdline": ["python", "-m", "jvstable.cli", "load-data"],
            "create_time": datetime.now(tz=timezone.utc).timestamp(),
            "name": "python.exe",
        }

        with patch("psutil.process_iter", return_value=[mock_proc1, mock_proc2]):
            result = command_runner._find_jvstable_processes(unique_only=False)
            # すべて返される
            load_data_count = sum(1 for p in result if p["type"] == "load-data")
            assert load_data_count == 2


# --- services/db_stats.py ---


class TestDbStatsExtended:
    """admin_ui.services.db_stats の拡張テスト."""

    def test_get_all_table_stats(self) -> None:
        """すべてのテーブルの詳細統計を取得."""
        from jvstable.admin_ui.services import db_stats

        mock_engine = MagicMock()
        mock_conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=mock_conn)
        cm.__exit__ = MagicMock(return_value=False)
        mock_engine.connect.return_value = cm

        mock_row = MagicMock()
        mock_row.__getitem__.side_effect = lambda i: {
            0: "test_table",
            1: 1000,
            2: 10,
            3: "1 MB",
            4: 1048576,
            5: 0,
            6: 100,
            7: 50,
            8: 1000,
            9: datetime.now(),
            10: datetime.now(),
            11: False,
            12: None,  # parent_table_name（非パーティション子）
        }[i]

        mock_result = MagicMock()
        mock_result.fetchall.return_value = [mock_row]
        mock_conn.execute.return_value = mock_result

        result = db_stats.get_all_table_stats(engine=mock_engine)
        assert isinstance(result, list)
        assert len(result) == 1
        assert result[0]["table_name"] == "test_table"
        assert result[0]["parent_table_name"] is None
        assert result[0]["children"] == []

    def test_get_all_table_stats_partition_grouping(self) -> None:
        """パーティションテーブルの親子グルーピングを検証."""
        from jvstable.admin_ui.services import db_stats

        mock_engine = MagicMock()
        mock_conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=mock_conn)
        cm.__exit__ = MagicMock(return_value=False)
        mock_engine.connect.return_value = cm

        now = datetime.now()

        def make_row(values: dict[int, object]) -> MagicMock:
            r = MagicMock()
            r.__getitem__.side_effect = lambda i: values[i]
            return r

        parent_row = make_row(
            {
                0: "race_entries",
                1: 0,
                2: 50,
                3: "100 MB",
                4: 104857600,
                5: 0,
                6: 0,
                7: 0,
                8: 0,
                9: None,
                10: None,
                11: True,  # is_partitioned
                12: None,  # parent_table_name
            }
        )
        child1_row = make_row(
            {
                0: "race_entries_2024",
                1: 5000,
                2: 50,
                3: "60 MB",
                4: 62914560,
                5: 10,
                6: 200,
                7: 100,
                8: 5000,
                9: now,
                10: now,
                11: False,
                12: "race_entries",
            }
        )
        child2_row = make_row(
            {
                0: "race_entries_2025",
                1: 3000,
                2: 50,
                3: "40 MB",
                4: 41943040,
                5: 5,
                6: 100,
                7: 50,
                8: 3000,
                9: now,
                10: now,
                11: False,
                12: "race_entries",
            }
        )

        mock_result = MagicMock()
        mock_result.fetchall.return_value = [parent_row, child1_row, child2_row]
        mock_conn.execute.return_value = mock_result

        result = db_stats.get_all_table_stats(engine=mock_engine)
        # 子テーブルは親にネストされるため、トップレベルは親のみ
        assert len(result) == 1
        parent = result[0]
        assert parent["table_name"] == "race_entries"
        assert parent["is_partitioned"] is True
        assert len(parent["children"]) == 2
        # 親の統計値は子の合計
        assert parent["row_count"] == 8000
        assert parent["dead_tuples"] == 15
        assert parent["seq_scan"] == 300
        assert parent["idx_scan"] == 150
        assert parent["n_tup_ins"] == 8000

    def test_get_database_summary(self) -> None:
        """データベース全体のサマリ統計を取得."""
        from jvstable.admin_ui.services import db_stats

        mock_engine = MagicMock()
        mock_conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=mock_conn)
        cm.__exit__ = MagicMock(return_value=False)
        mock_engine.connect.return_value = cm

        mock_row = MagicMock()
        mock_row.__getitem__.side_effect = lambda i: {
            0: 10,
            1: 10000,
            2: 100,
            3: 50,
            4: "100 MB",
            5: "test_table",
            6: "10 MB",
        }[i]

        mock_result = MagicMock()
        mock_result.fetchone.return_value = mock_row
        mock_conn.execute.return_value = mock_result

        result = db_stats.get_database_summary(engine=mock_engine)
        assert isinstance(result, dict)
        assert result["total_tables"] == 10
        assert result["total_rows"] == 10000

    def test_get_db_health(self) -> None:
        """DBヘルス情報を取得."""
        from jvstable.admin_ui.services import db_stats

        mock_engine = MagicMock()
        mock_conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=mock_conn)
        cm.__exit__ = MagicMock(return_value=False)
        mock_engine.connect.return_value = cm

        # テーブルサイズ用の結果
        mock_row1 = MagicMock()
        mock_row1.__getitem__.side_effect = lambda i: {
            0: "test_table",
            1: "1 MB",
            2: 1048576,
        }[i]

        # DB全体サイズ用の結果
        mock_row2 = MagicMock()
        mock_row2.__getitem__.side_effect = lambda i: "100 MB" if i == 0 else None

        mock_result1 = MagicMock()
        mock_result1.fetchall.return_value = [mock_row1]
        mock_result2 = MagicMock()
        mock_result2.fetchone.return_value = mock_row2

        mock_conn.execute.side_effect = [mock_result1, mock_result2]

        result = db_stats.get_db_health(engine=mock_engine)
        assert isinstance(result, dict)
        assert result["connected"] is True
        assert len(result["table_sizes"]) == 1

    def test_get_db_metrics(self) -> None:
        """DBパフォーマンスメトリクスを取得."""
        from jvstable.admin_ui.services import db_stats

        mock_engine = MagicMock()
        mock_conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=mock_conn)
        cm.__exit__ = MagicMock(return_value=False)
        mock_engine.connect.return_value = cm

        # Query 1: 17 列の単一行（row[0]〜row[16]）
        query1_data = {
            0: 3600.0,  # uptime (秒)
            1: 1024000,  # db_size_bytes
            2: "1000 kB",  # db_size_pretty
            3: 10,  # current_connections
            4: 20,  # max_connections
            5: 5000,  # txid_age
            6: 95.5,  # cache_hit_ratio
            7: 2,  # active_queries
            8: 0,  # long_running_queries
            9: 0,  # lock_waits
            10: 0.123,  # avg_query_duration_sec
            11: 2.5,  # dead_tuple_ratio
            12: 100,  # total_dead_tuples
            13: 3900,  # total_live_tuples
            14: 80.0,  # index_usage_ratio
            15: 500,  # total_seq_scans
            16: 2000,  # total_idx_scans
        }
        mock_row1 = MagicMock()
        mock_row1.__getitem__.side_effect = lambda i: query1_data[i]
        mock_row1.__bool__ = MagicMock(return_value=True)

        # Query 2: pg_stat_database（6 列）
        query2_data = {0: 1000, 1: 5, 2: 3, 3: 4096, 4: "4 kB", 5: 3600.0}
        mock_row2 = MagicMock()
        mock_row2.__getitem__.side_effect = lambda i: query2_data[i]
        mock_row2.__bool__ = MagicMock(return_value=True)

        # Query 3: チェックポイント（2 列）
        query3_data = {0: 50, 1: 3}
        mock_row3 = MagicMock()
        mock_row3.__getitem__.side_effect = lambda i: query3_data[i]
        mock_row3.__bool__ = MagicMock(return_value=True)

        # Query 4: デッドタプル TOP5（fetchall）
        mock_result4 = MagicMock()
        mock_result4.fetchall.return_value = []

        # Query 5: 最近のオートバキューム TOP5（fetchall）
        mock_result5 = MagicMock()
        mock_result5.fetchall.return_value = []

        mock_result1 = MagicMock()
        mock_result1.fetchone.return_value = mock_row1
        mock_result2 = MagicMock()
        mock_result2.fetchone.return_value = mock_row2
        mock_result3 = MagicMock()
        mock_result3.fetchone.return_value = mock_row3

        mock_conn.execute.side_effect = [
            mock_result1,
            mock_result2,
            mock_result3,
            mock_result4,
            mock_result5,
        ]

        result = db_stats.get_db_metrics(engine=mock_engine)
        assert isinstance(result, dict)
        assert result["cache_hit_ratio"] == 95.5
        assert result["connection_ratio"] == 50.0
        assert result["current_connections"] == 10
        assert result["max_connections"] == 20
        assert result["dead_tuple_ratio"] == 2.5
        assert result["avg_query_duration_sec"] == 0.123

    def test_get_latest_run_with_data(self, tmp_path: Path) -> None:
        """最新のload-data実行情報を取得（データあり）."""
        from jvstable.admin_ui.services import db_stats

        progress_data = {
            "runs": {
                "run1": {
                    "status": "completed",
                    "completed_at": "2024-01-01T00:00:00",
                },
                "run2": {
                    "status": "completed",
                    "completed_at": "2024-01-02T00:00:00",
                },
            }
        }

        with (
            patch("jvstable.admin_ui.services.db_stats._PROJECT_ROOT", tmp_path),
            patch(
                "jvstable.admin_ui.services.db_stats.get_load_progress"
            ) as mock_progress,
        ):
            mock_progress.return_value = progress_data
            result = db_stats.get_latest_run()
            assert result is not None
            assert result["key"] == "run2"  # 最新のもの

    def test_get_latest_run_no_data(self) -> None:
        """最新のload-data実行情報を取得（データなし）."""
        from jvstable.admin_ui.services import db_stats

        with patch(
            "jvstable.admin_ui.services.db_stats.get_load_progress", return_value={}
        ):
            result = db_stats.get_latest_run()
            assert result is None

    def test_get_error_logs_with_filters(self) -> None:
        """error_logs取得（フィルタ付き）."""
        from jvstable.admin_ui.services import db_stats

        mock_engine = MagicMock()
        mock_conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=mock_conn)
        cm.__exit__ = MagicMock(return_value=False)
        mock_engine.connect.return_value = cm

        mock_row = MagicMock()
        mock_row.__getitem__.side_effect = lambda i: {
            0: 1,
            1: "test_process",
            2: "test_error",
            3: "ERROR",
            4: "test message",
            5: "test_table",
            6: "123",
            7: '{"key": "value"}',
            8: datetime.now(),
            9: None,
        }[i]

        mock_result = MagicMock()
        mock_result.fetchall.return_value = [mock_row]
        mock_conn.execute.return_value = mock_result

        result = db_stats.get_error_logs(
            engine=mock_engine, resolved=False, severity="ERROR", limit=50
        )
        assert isinstance(result, list)
        assert len(result) == 1
        assert result[0]["severity_level"] == "ERROR"

    def test_get_error_logs_summary(self) -> None:
        """error_logsサマリ取得."""
        from jvstable.admin_ui.services import db_stats

        mock_engine = MagicMock()
        mock_conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=mock_conn)
        cm.__exit__ = MagicMock(return_value=False)
        mock_engine.connect.return_value = cm

        mock_row1 = MagicMock()
        mock_row1.__getitem__.side_effect = lambda i: {
            0: "ERROR",
            1: 5,
        }[i]

        mock_row2 = MagicMock()
        mock_row2.__getitem__.side_effect = lambda i: {
            0: "WARNING",
            1: 3,
        }[i]

        mock_result = MagicMock()
        mock_result.fetchall.return_value = [mock_row1, mock_row2]
        mock_conn.execute.return_value = mock_result

        result = db_stats.get_error_logs_summary(engine=mock_engine)
        assert isinstance(result, dict)
        assert result["total"] == 8
        assert result["error"] == 5
        assert result["warning"] == 3

    def test_resolve_error_log_success(self) -> None:
        """error_logs解決（成功）."""
        from jvstable.admin_ui.services import db_stats

        mock_engine = MagicMock()
        mock_conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=mock_conn)
        cm.__exit__ = MagicMock(return_value=False)
        mock_engine.begin.return_value = cm

        mock_result = MagicMock()
        mock_result.rowcount = 1
        mock_conn.execute.return_value = mock_result

        result = db_stats.resolve_error_log(1, engine=mock_engine)
        assert result is True

    def test_resolve_error_log_not_found(self) -> None:
        """error_logs解決（見つからない）."""
        from jvstable.admin_ui.services import db_stats

        mock_engine = MagicMock()
        mock_conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=mock_conn)
        cm.__exit__ = MagicMock(return_value=False)
        mock_engine.begin.return_value = cm

        mock_result = MagicMock()
        mock_result.rowcount = 0
        mock_conn.execute.return_value = mock_result

        result = db_stats.resolve_error_log(999, engine=mock_engine)
        assert result is False
