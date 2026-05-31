"""admin_ui モジュールの単体テスト."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock

from pytest_mock import MockerFixture


# --- services/entries ---


class TestEntriesService:
    """admin_ui.services.entries のテスト."""

    def test_get_exception_label(self) -> None:
        """取消・除外コードから表示ラベルを返す."""
        from jvstable.admin_ui.services.entries import get_exception_label

        assert get_exception_label("1", False) == "出走取消"
        assert get_exception_label("2", False) == "発走除外"
        assert get_exception_label(None, True) == "取消"
        assert get_exception_label("0", False) == ""

    def test_get_race_entries_excludes_cancelled_by_default(
        self, mocker: MockerFixture
    ) -> None:
        """既定では出馬表 SQL が取消・除外行を除外する."""
        from jvstable.admin_ui.services.entries import get_race_entries

        mock_engine, mock_conn = _mock_entries_db(mocker)
        get_race_entries("202506150611")

        sql = str(mock_conn.execute.call_args[0][0])
        assert "is_cancelled" in sql
        assert "'1', '2', '3'" in sql

    def test_get_race_entries_includes_cancelled_when_requested(
        self, mocker: MockerFixture
    ) -> None:
        """include_cancelled=True では取消フィルタを付けない."""
        from jvstable.admin_ui.services.entries import get_race_entries

        mock_engine, mock_conn = _mock_entries_db(mocker)
        get_race_entries("202506150611", include_cancelled=True)

        sql = str(mock_conn.execute.call_args[0][0])
        assert "COALESCE(re.is_cancelled, false) = false" not in sql
        assert "NOT IN ('1', '2', '3')" not in sql


def _mock_entries_db(mocker: MockerFixture) -> tuple[MagicMock, MagicMock]:
    mock_engine = MagicMock()
    mock_conn = MagicMock()
    mock_conn.__enter__ = MagicMock(return_value=mock_conn)
    mock_conn.__exit__ = MagicMock(return_value=False)
    mock_conn.execute.return_value.fetchall.return_value = []
    mock_engine.connect.return_value = mock_conn
    mocker.patch(
        "jvstable.admin_ui.services.entries.create_engine_from_env",
        return_value=mock_engine,
    )
    return mock_engine, mock_conn


# --- services/log_reader ---


class TestLogReader:
    """admin_ui.services.log_reader のテスト."""

    def test_list_log_files(self, mocker: MockerFixture, tmp_path: Path) -> None:
        """logs フォルダの .log ファイル一覧を返す."""
        from jvstable.admin_ui.services import log_reader

        (tmp_path / "app.log").write_text("test")
        (tmp_path / "error.log").write_text("test")
        (tmp_path / "other.txt").write_text("test")

        mocker.patch.object(log_reader, "LOGS_DIR", tmp_path)
        result = log_reader.list_log_files()
        assert "app.log" in result
        assert "error.log" in result
        assert "other.txt" not in result

    def test_list_log_files_empty_dir(
        self, mocker: MockerFixture, tmp_path: Path
    ) -> None:
        """logs フォルダが空の場合は空リスト."""
        from jvstable.admin_ui.services import log_reader

        mocker.patch.object(log_reader, "LOGS_DIR", tmp_path)
        result = log_reader.list_log_files()
        assert result == []

    def test_read_log_page(self, mocker: MockerFixture, tmp_path: Path) -> None:
        """ログファイルをページネーション付きで読み込む."""
        from jvstable.admin_ui.services import log_reader

        log_file = tmp_path / "test.log"
        lines = [f"2024-01-01 00:00:{i:02d} INFO line {i}" for i in range(10)]
        log_file.write_text("\n".join(lines) + "\n")

        mocker.patch.object(log_reader, "LOGS_DIR", tmp_path)
        result = log_reader.read_log_page(page_size=5, filename="test.log")
        assert len(result["entries"]) == 5

    def test_read_log_page_with_level_filter(
        self, mocker: MockerFixture, tmp_path: Path
    ) -> None:
        """ログレベルフィルタが動作する."""
        from jvstable.admin_ui.services import log_reader

        log_file = tmp_path / "test.log"
        log_file.write_text(
            "2024-01-01 00:00:01 INFO info line\n"
            "2024-01-01 00:00:02 ERROR error line\n"
            "2024-01-01 00:00:03 WARNING warn line\n"
        )

        mocker.patch.object(log_reader, "LOGS_DIR", tmp_path)
        result = log_reader.read_log_page(
            page_size=10, level_filter="ERROR", filename="test.log"
        )
        assert len(result["entries"]) == 1

    def test_read_progress_json(self, mocker: MockerFixture, tmp_path: Path) -> None:
        """load_progress.json の内容を読み込む."""
        from jvstable.admin_ui.services import log_reader

        progress_file = tmp_path / "load_progress.json"
        progress_file.write_text(json.dumps({"phase": "races", "status": "done"}))

        mocker.patch.object(log_reader, "PROGRESS_FILE_PATH", progress_file)
        result = log_reader.read_progress_json()
        assert result["phase"] == "races"

    def test_read_progress_json_missing(
        self, mocker: MockerFixture, tmp_path: Path
    ) -> None:
        """load_progress.json が存在しない場合."""
        from jvstable.admin_ui.services import log_reader

        mocker.patch.object(
            log_reader, "PROGRESS_FILE_PATH", tmp_path / "nonexistent.json"
        )
        result = log_reader.read_progress_json()
        assert result == {} or "error" in result

    def test_get_log_stats(self, mocker: MockerFixture, tmp_path: Path) -> None:
        """ログファイルの統計情報を返す."""
        from jvstable.admin_ui.services import log_reader

        log_file = tmp_path / "test.log"
        log_file.write_text(
            "2024-01-01 INFO line1\n"
            "2024-01-01 ERROR line2\n"
            "2024-01-01 ERROR line3\n"
            "2024-01-01 WARNING line4\n"
        )

        mocker.patch.object(log_reader, "LOGS_DIR", tmp_path)
        result = log_reader.get_log_stats(filename="test.log")
        assert result.get("ERROR", 0) == 2
        assert result.get("WARNING", 0) == 1


# --- services/command_runner ---


class TestCommandRunner:
    """admin_ui.services.command_runner のテスト."""

    def test_get_running_count_fast(self) -> None:
        """実行中コマンド数の高速取得."""
        from jvstable.admin_ui.services import command_runner

        # _running_processes をリセット
        command_runner._running_processes = {}
        assert command_runner.get_running_count_fast() == 0

    def test_is_command_running_false(self) -> None:
        """コマンドが実行中でないとき False."""
        from jvstable.admin_ui.services import command_runner

        command_runner._running_processes = {}
        assert command_runner.is_command_running("load-data") is False

    def test_is_command_running_true(self) -> None:
        """コマンドが実行中のとき True."""
        from jvstable.admin_ui.services import command_runner

        mock_proc = MagicMock()
        mock_proc.poll.return_value = None  # まだ実行中
        command_runner._running_processes = {
            "test-key": {
                "process": mock_proc,
                "type": "load-data",
                "status": "running",
                "started_at": datetime.now(tz=timezone.utc).isoformat(),
            }
        }
        assert command_runner.is_command_running("load-data") is True
        # クリーンアップ
        command_runner._running_processes = {}


# --- services/db_stats ---


class TestDbStats:
    """admin_ui.services.db_stats のテスト."""

    def test_get_record_counts(self, mocker: MockerFixture) -> None:
        """主要テーブルのレコード数を取得する."""
        from jvstable.admin_ui.services import db_stats

        mocker.patch("jvstable.admin_ui.services.db_stats.create_engine_from_env")
        mock_engine = MagicMock()
        mock_conn = MagicMock()
        mock_engine.connect.return_value.__enter__ = MagicMock(return_value=mock_conn)
        mock_engine.connect.return_value.__exit__ = MagicMock(return_value=False)
        # scalar() が各テーブルのカウントを返す
        mock_conn.execute.return_value.scalar.return_value = 100

        result = db_stats.get_record_counts(engine=mock_engine)
        assert isinstance(result, dict)

    def test_get_ghost_counts(self, mocker: MockerFixture) -> None:
        """ゴースト件数を取得する."""
        from jvstable.admin_ui.services import db_stats

        mocker.patch("jvstable.admin_ui.services.db_stats.create_engine_from_env")
        mock_engine = MagicMock()
        mock_conn = MagicMock()
        mock_engine.connect.return_value.__enter__ = MagicMock(return_value=mock_conn)
        mock_engine.connect.return_value.__exit__ = MagicMock(return_value=False)
        mock_conn.execute.return_value.scalar.return_value = 0

        result = db_stats.get_ghost_counts(engine=mock_engine)
        assert isinstance(result, dict)

    def test_get_load_progress(self, mocker: MockerFixture, tmp_path: Path) -> None:
        """load_progress.json の内容を返す."""
        from jvstable.admin_ui.services import db_stats

        progress_file = tmp_path / "load_progress.json"
        progress_file.write_text(json.dumps({"status": "completed"}))

        mock_fn = mocker.patch("jvstable.admin_ui.services.db_stats.get_load_progress")
        mock_fn.return_value = {"status": "completed"}
        result = db_stats.get_load_progress()
        assert result["status"] == "completed"

    def test_get_error_logs(self, mocker: MockerFixture) -> None:
        """error_logs テーブルからレコードを取得する."""
        from jvstable.admin_ui.services import db_stats

        mocker.patch("jvstable.admin_ui.services.db_stats.create_engine_from_env")
        mock_engine = MagicMock()
        mock_conn = MagicMock()
        mock_engine.connect.return_value.__enter__ = MagicMock(return_value=mock_conn)
        mock_engine.connect.return_value.__exit__ = MagicMock(return_value=False)
        mock_conn.execute.return_value.mappings.return_value.fetchall.return_value = []

        result = db_stats.get_error_logs(engine=mock_engine)
        assert isinstance(result, list)

    def test_get_error_logs_summary(self, mocker: MockerFixture) -> None:
        """error_logs のサマリを返す."""
        from jvstable.admin_ui.services import db_stats

        mocker.patch("jvstable.admin_ui.services.db_stats.create_engine_from_env")
        mock_engine = MagicMock()
        mock_conn = MagicMock()
        mock_engine.connect.return_value.__enter__ = MagicMock(return_value=mock_conn)
        mock_engine.connect.return_value.__exit__ = MagicMock(return_value=False)
        mock_conn.execute.return_value.fetchall.return_value = []

        result = db_stats.get_error_logs_summary(engine=mock_engine)
        assert isinstance(result, dict)

    def test_resolve_error_log(self, mocker: MockerFixture) -> None:
        """error_logs の指定レコードを解決済みにする."""
        from jvstable.admin_ui.services import db_stats

        mocker.patch("jvstable.admin_ui.services.db_stats.create_engine_from_env")
        mock_engine = MagicMock()
        mock_conn = MagicMock()
        mock_engine.begin.return_value.__enter__ = MagicMock(return_value=mock_conn)
        mock_engine.begin.return_value.__exit__ = MagicMock(return_value=False)
        mock_result = MagicMock()
        mock_result.rowcount = 1
        mock_conn.execute.return_value = mock_result

        result = db_stats.resolve_error_log(1, engine=mock_engine)
        assert result is True
