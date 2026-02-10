"""admin_ui.routes モジュールの単体テスト."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest
from fastapi import Request
from fastapi.responses import HTMLResponse

# --- routes/dashboard.py ---


class TestDashboardRoutes:
    """admin_ui.routes.dashboard のテスト."""

    @pytest.mark.anyio
    async def test_index(self) -> None:
        """ダッシュボード画面."""
        from jvstable.admin_ui.routes import dashboard

        mock_request = MagicMock(spec=Request)
        mock_request.state.running_commands_count = 0

        with patch("jvstable.admin_ui.routes.dashboard.templates") as mock_templates:
            mock_templates.TemplateResponse.return_value = HTMLResponse("test")
            response = await dashboard.index(mock_request)
            assert isinstance(response, HTMLResponse)
            mock_templates.TemplateResponse.assert_called_once()

    @pytest.mark.anyio
    async def test_api_record_counts(self) -> None:
        """テーブル統計API."""
        from jvstable.admin_ui.routes import dashboard

        mock_request = MagicMock(spec=Request)

        with (
            patch(
                "jvstable.admin_ui.routes.dashboard.get_database_summary"
            ) as mock_summary,
            patch(
                "jvstable.admin_ui.routes.dashboard.get_all_table_stats"
            ) as mock_tables,
            patch("jvstable.admin_ui.routes.dashboard.templates") as mock_templates,
        ):
            mock_summary.return_value = {"total_tables": 10}
            mock_tables.return_value = []
            mock_templates.TemplateResponse.return_value = HTMLResponse("test")

            response = await dashboard.api_record_counts(mock_request)
            assert isinstance(response, HTMLResponse)
            mock_summary.assert_called_once()
            mock_tables.assert_called_once()

    @pytest.mark.anyio
    async def test_api_ghost_stats(self) -> None:
        """残留ゴースト件数API."""
        from jvstable.admin_ui.routes import dashboard

        mock_request = MagicMock(spec=Request)

        with (
            patch("jvstable.admin_ui.routes.dashboard.get_ghost_counts") as mock_counts,
            patch("jvstable.admin_ui.routes.dashboard.templates") as mock_templates,
        ):
            mock_counts.return_value = {"horses": 5, "jockeys": 2}
            mock_templates.TemplateResponse.return_value = HTMLResponse("test")

            response = await dashboard.api_ghost_stats(mock_request)
            assert isinstance(response, HTMLResponse)
            mock_counts.assert_called_once()

    @pytest.mark.anyio
    async def test_api_load_progress(self) -> None:
        """最新ロード情報API."""
        from jvstable.admin_ui.routes import dashboard

        mock_request = MagicMock(spec=Request)

        with (
            patch("jvstable.admin_ui.routes.dashboard.get_latest_run") as mock_latest,
            patch("jvstable.admin_ui.routes.dashboard.templates") as mock_templates,
        ):
            mock_latest.return_value = {"key": "test", "status": "completed"}
            mock_templates.TemplateResponse.return_value = HTMLResponse("test")

            response = await dashboard.api_load_progress(mock_request)
            assert isinstance(response, HTMLResponse)
            mock_latest.assert_called_once()

    @pytest.mark.anyio
    async def test_api_db_health(self) -> None:
        """DBヘルス情報API."""
        from jvstable.admin_ui.routes import dashboard

        mock_request = MagicMock(spec=Request)

        with (
            patch("jvstable.admin_ui.routes.dashboard.get_db_health") as mock_health,
            patch("jvstable.admin_ui.routes.dashboard.templates") as mock_templates,
        ):
            mock_health.return_value = {"connected": True}
            mock_templates.TemplateResponse.return_value = HTMLResponse("test")

            response = await dashboard.api_db_health(mock_request)
            assert isinstance(response, HTMLResponse)
            mock_health.assert_called_once()

    @pytest.mark.anyio
    async def test_api_db_metrics(self) -> None:
        """DBパフォーマンスメトリクスAPI."""
        from jvstable.admin_ui.routes import dashboard

        mock_request = MagicMock(spec=Request)

        with (
            patch("jvstable.admin_ui.routes.dashboard.get_db_metrics") as mock_metrics,
            patch("jvstable.admin_ui.routes.dashboard.templates") as mock_templates,
        ):
            mock_metrics.return_value = {"cache_hit_ratio": 95.5}
            mock_templates.TemplateResponse.return_value = HTMLResponse("test")

            response = await dashboard.api_db_metrics(mock_request)
            assert isinstance(response, HTMLResponse)
            mock_metrics.assert_called_once()


# --- routes/error_logs.py ---


class TestErrorLogsRoutes:
    """admin_ui.routes.error_logs のテスト."""

    @pytest.mark.anyio
    async def test_index(self) -> None:
        """エラーログ一覧画面."""
        from jvstable.admin_ui.routes import error_logs

        mock_request = MagicMock(spec=Request)
        mock_request.state.running_commands_count = 0

        with patch("jvstable.admin_ui.routes.error_logs.templates") as mock_templates:
            mock_templates.TemplateResponse.return_value = HTMLResponse("test")
            response = await error_logs.index(mock_request)
            assert isinstance(response, HTMLResponse)

    @pytest.mark.anyio
    async def test_api_error_logs_unresolved(self) -> None:
        """エラーログ一覧API（未解決のみ）."""
        from jvstable.admin_ui.routes import error_logs

        mock_request = MagicMock(spec=Request)

        with (
            patch(
                "jvstable.admin_ui.routes.error_logs.get_error_logs"
            ) as mock_get_logs,
            patch("jvstable.admin_ui.routes.error_logs.templates") as mock_templates,
        ):
            mock_get_logs.return_value = []
            mock_templates.TemplateResponse.return_value = HTMLResponse("test")

            response = await error_logs.api_error_logs(
                mock_request, resolved="unresolved"
            )
            assert isinstance(response, HTMLResponse)
            # FastAPIのQueryオブジェクトが渡されるため、呼び出しが行われたことを確認
            assert mock_get_logs.called
            call_args = mock_get_logs.call_args
            assert call_args.kwargs["resolved"] is False
            # severityは実際の値またはQueryオブジェクトのいずれか
            severity_value = call_args.kwargs.get("severity")
            assert (
                severity_value is None
                or str(severity_value) == "None"
                or hasattr(severity_value, "default")
            )

    @pytest.mark.anyio
    async def test_api_error_logs_resolved(self) -> None:
        """エラーログ一覧API（解決済みのみ）."""
        from jvstable.admin_ui.routes import error_logs

        mock_request = MagicMock(spec=Request)

        with (
            patch(
                "jvstable.admin_ui.routes.error_logs.get_error_logs"
            ) as mock_get_logs,
            patch("jvstable.admin_ui.routes.error_logs.templates") as mock_templates,
        ):
            mock_get_logs.return_value = []
            mock_templates.TemplateResponse.return_value = HTMLResponse("test")

            response = await error_logs.api_error_logs(
                mock_request, resolved="resolved"
            )
            assert isinstance(response, HTMLResponse)
            # FastAPIのQueryオブジェクトが渡されるため、呼び出しが行われたことを確認
            assert mock_get_logs.called
            call_args = mock_get_logs.call_args
            assert call_args.kwargs["resolved"] is True
            # severityは実際の値またはQueryオブジェクトのいずれか
            severity_value = call_args.kwargs.get("severity")
            assert (
                severity_value is None
                or str(severity_value) == "None"
                or hasattr(severity_value, "default")
            )

    @pytest.mark.anyio
    async def test_api_error_logs_all(self) -> None:
        """エラーログ一覧API（すべて）."""
        from jvstable.admin_ui.routes import error_logs

        mock_request = MagicMock(spec=Request)

        with (
            patch(
                "jvstable.admin_ui.routes.error_logs.get_error_logs"
            ) as mock_get_logs,
            patch("jvstable.admin_ui.routes.error_logs.templates") as mock_templates,
        ):
            mock_get_logs.return_value = []
            mock_templates.TemplateResponse.return_value = HTMLResponse("test")

            response = await error_logs.api_error_logs(mock_request, resolved="all")
            assert isinstance(response, HTMLResponse)
            # FastAPIのQueryオブジェクトが渡されるため、呼び出しが行われたことを確認
            assert mock_get_logs.called
            call_args = mock_get_logs.call_args
            assert call_args.kwargs["resolved"] is None
            # severityは実際の値またはQueryオブジェクトのいずれか
            severity_value = call_args.kwargs.get("severity")
            assert (
                severity_value is None
                or str(severity_value) == "None"
                or hasattr(severity_value, "default")
            )

    @pytest.mark.anyio
    async def test_api_error_logs_with_severity(self) -> None:
        """エラーログ一覧API（重要度フィルタ）."""
        from jvstable.admin_ui.routes import error_logs

        mock_request = MagicMock(spec=Request)

        with (
            patch(
                "jvstable.admin_ui.routes.error_logs.get_error_logs"
            ) as mock_get_logs,
            patch("jvstable.admin_ui.routes.error_logs.templates") as mock_templates,
        ):
            mock_get_logs.return_value = []
            mock_templates.TemplateResponse.return_value = HTMLResponse("test")

            response = await error_logs.api_error_logs(
                mock_request, resolved="unresolved", severity="ERROR"
            )
            assert isinstance(response, HTMLResponse)
            mock_get_logs.assert_called_once_with(resolved=False, severity="ERROR")

    @pytest.mark.anyio
    async def test_api_error_logs_summary(self) -> None:
        """エラーログサマリAPI."""
        from jvstable.admin_ui.routes import error_logs

        mock_request = MagicMock(spec=Request)

        with (
            patch(
                "jvstable.admin_ui.routes.error_logs.get_error_logs_summary"
            ) as mock_summary,
            patch("jvstable.admin_ui.routes.error_logs.templates") as mock_templates,
        ):
            mock_summary.return_value = {"total": 5, "error": 3, "warning": 2}
            mock_templates.TemplateResponse.return_value = HTMLResponse("test")

            response = await error_logs.api_error_logs_summary(mock_request)
            assert isinstance(response, HTMLResponse)
            mock_summary.assert_called_once()

    @pytest.mark.anyio
    async def test_api_error_logs_nav_badge_with_errors(self) -> None:
        """ナビゲーションバッジAPI（エラーあり）."""
        from jvstable.admin_ui.routes import error_logs

        mock_request = MagicMock(spec=Request)

        with patch(
            "jvstable.admin_ui.routes.error_logs.get_error_logs_summary"
        ) as mock_summary:
            mock_summary.return_value = {"total": 5, "error": 3, "warning": 2}

            response = await error_logs.api_error_logs_nav_badge(mock_request)
            assert isinstance(response, HTMLResponse)
            assert "badge" in response.body.decode()

    @pytest.mark.anyio
    async def test_api_error_logs_nav_badge_no_errors(self) -> None:
        """ナビゲーションバッジAPI（エラーなし）."""
        from jvstable.admin_ui.routes import error_logs

        mock_request = MagicMock(spec=Request)

        with patch(
            "jvstable.admin_ui.routes.error_logs.get_error_logs_summary"
        ) as mock_summary:
            mock_summary.return_value = {"total": 0, "error": 0, "warning": 0}

            response = await error_logs.api_error_logs_nav_badge(mock_request)
            assert isinstance(response, HTMLResponse)
            assert response.body.decode() == ""

    @pytest.mark.anyio
    async def test_api_resolve_error_log(self) -> None:
        """エラーログ解決API."""
        from jvstable.admin_ui.routes import error_logs

        mock_request = MagicMock(spec=Request)

        with (
            patch(
                "jvstable.admin_ui.routes.error_logs.resolve_error_log"
            ) as mock_resolve,
            patch(
                "jvstable.admin_ui.routes.error_logs.get_error_logs"
            ) as mock_get_logs,
            patch("jvstable.admin_ui.routes.error_logs.templates") as mock_templates,
        ):
            mock_resolve.return_value = True
            mock_get_logs.return_value = []
            mock_templates.TemplateResponse.return_value = HTMLResponse("test")

            response = await error_logs.api_resolve_error_log(mock_request, error_id=1)
            assert isinstance(response, HTMLResponse)
            mock_resolve.assert_called_once_with(1)
            mock_get_logs.assert_called_once_with(resolved=False)


# --- routes/logs.py ---


class TestLogsRoutes:
    """admin_ui.routes.logs のテスト."""

    @pytest.mark.anyio
    async def test_index(self) -> None:
        """ログ表示画面."""
        from jvstable.admin_ui.routes import logs

        mock_request = MagicMock(spec=Request)
        mock_request.state.running_commands_count = 0

        with (
            patch("jvstable.admin_ui.routes.logs.list_log_files") as mock_list_files,
            patch("jvstable.admin_ui.routes.logs.templates") as mock_templates,
        ):
            mock_list_files.return_value = ["app.log", "error.log"]
            mock_templates.TemplateResponse.return_value = HTMLResponse("test")

            response = await logs.index(mock_request)
            assert isinstance(response, HTMLResponse)
            mock_list_files.assert_called_once()

    @pytest.mark.anyio
    async def test_api_log_files(self) -> None:
        """ログファイル一覧API."""
        from jvstable.admin_ui.routes import logs

        with patch("jvstable.admin_ui.routes.logs.list_log_files") as mock_list_files:
            mock_list_files.return_value = ["app.log", "error.log"]

            response = await logs.api_log_files()
            assert response.status_code == 200
            data = json.loads(response.body.decode())
            assert data == ["app.log", "error.log"]

    @pytest.mark.anyio
    async def test_api_logs(self) -> None:
        """ログエントリAPI."""
        from jvstable.admin_ui.routes import logs

        mock_request = MagicMock(spec=Request)

        with (
            patch("jvstable.admin_ui.routes.logs.read_log_tail") as mock_read_tail,
            patch("jvstable.admin_ui.routes.logs.templates") as mock_templates,
        ):
            mock_read_tail.return_value = ["line1", "line2"]
            mock_templates.TemplateResponse.return_value = HTMLResponse("test")

            response = await logs.api_logs(mock_request, level=None, file="app.log")
            assert isinstance(response, HTMLResponse)
            mock_read_tail.assert_called_once_with(
                lines=100, level_filter=None, filename="app.log"
            )

    @pytest.mark.anyio
    async def test_api_log_stats(self) -> None:
        """ログ統計API."""
        from jvstable.admin_ui.routes import logs

        mock_request = MagicMock(spec=Request)

        with (
            patch("jvstable.admin_ui.routes.logs.get_log_stats") as mock_stats,
            patch("jvstable.admin_ui.routes.logs.templates") as mock_templates,
        ):
            mock_stats.return_value = {"ERROR": 5, "WARNING": 3}
            mock_templates.TemplateResponse.return_value = HTMLResponse("test")

            response = await logs.api_log_stats(mock_request, file="app.log")
            assert isinstance(response, HTMLResponse)
            mock_stats.assert_called_once_with(filename="app.log")

    @pytest.mark.anyio
    async def test_api_progress_json(self) -> None:
        """進捗JSON API."""
        from jvstable.admin_ui.routes import logs

        mock_request = MagicMock(spec=Request)

        with (
            patch("jvstable.admin_ui.routes.logs.read_progress_json") as mock_progress,
            patch("jvstable.admin_ui.routes.logs.templates") as mock_templates,
        ):
            mock_progress.return_value = {"phase": "races", "status": "done"}
            mock_templates.TemplateResponse.return_value = HTMLResponse("test")

            response = await logs.api_progress_json(mock_request)
            assert isinstance(response, HTMLResponse)
            mock_progress.assert_called_once()


# --- routes/operations.py ---


class TestOperationsRoutes:
    """admin_ui.routes.operations のテスト."""

    @pytest.mark.anyio
    async def test_index(self) -> None:
        """データ運用画面."""
        from jvstable.admin_ui.routes import operations

        mock_request = MagicMock(spec=Request)
        mock_request.state.running_commands_count = 0

        with patch("jvstable.admin_ui.routes.operations.templates") as mock_templates:
            mock_templates.TemplateResponse.return_value = HTMLResponse("test")
            response = await operations.index(mock_request)
            assert isinstance(response, HTMLResponse)

    @pytest.mark.anyio
    async def test_api_running_commands_unique(self) -> None:
        """実行中コマンド一覧API（uniqueモード）."""
        from jvstable.admin_ui.routes import operations

        mock_request = MagicMock(spec=Request)

        with (
            patch(
                "jvstable.admin_ui.routes.operations.get_running_commands"
            ) as mock_get_commands,
            patch("jvstable.admin_ui.routes.operations.templates") as mock_templates,
        ):
            mock_get_commands.return_value = {}
            mock_templates.TemplateResponse.return_value = HTMLResponse("test")

            response = await operations.api_running_commands(
                mock_request, mode="unique"
            )
            assert isinstance(response, HTMLResponse)
            mock_get_commands.assert_called_once_with(unique_only=True)

    @pytest.mark.anyio
    async def test_api_running_commands_all(self) -> None:
        """実行中コマンド一覧API（allモード）."""
        from jvstable.admin_ui.routes import operations

        mock_request = MagicMock(spec=Request)

        with (
            patch(
                "jvstable.admin_ui.routes.operations.get_running_commands"
            ) as mock_get_commands,
            patch("jvstable.admin_ui.routes.operations.templates") as mock_templates,
        ):
            mock_get_commands.return_value = {}
            mock_templates.TemplateResponse.return_value = HTMLResponse("test")

            response = await operations.api_running_commands(mock_request, mode="all")
            assert isinstance(response, HTMLResponse)
            mock_get_commands.assert_called_once_with(unique_only=False)

    @pytest.mark.anyio
    async def test_api_latest_run(self) -> None:
        """最新ロード情報API."""
        from jvstable.admin_ui.routes import operations

        mock_request = MagicMock(spec=Request)

        with (
            patch("jvstable.admin_ui.routes.operations.get_latest_run") as mock_latest,
            patch("jvstable.admin_ui.routes.operations.templates") as mock_templates,
        ):
            mock_latest.return_value = {"key": "test", "status": "completed"}
            mock_templates.TemplateResponse.return_value = HTMLResponse("test")

            response = await operations.api_latest_run(mock_request)
            assert isinstance(response, HTMLResponse)
            mock_latest.assert_called_once()

    @pytest.mark.anyio
    async def test_post_load_data_success(self) -> None:
        """load-data実行（成功）."""
        from jvstable.admin_ui.routes import operations

        mock_request = MagicMock(spec=Request)

        with (
            patch("jvstable.admin_ui.routes.operations.run_load_data") as mock_run,
            patch("jvstable.admin_ui.routes.operations.templates") as mock_templates,
        ):
            mock_run.return_value = MagicMock(success=True, message="開始")
            mock_templates.TemplateResponse.return_value = HTMLResponse("test")

            response = await operations.post_load_data(
                mock_request, start_date="2024-01-01", end_date="2024-01-02"
            )
            assert isinstance(response, HTMLResponse)
            # FastAPIのFormオブジェクトが渡されるため、呼び出しが行われたことを確認
            assert mock_run.called
            call_args = mock_run.call_args
            assert call_args[0][0] == "2024-01-01"
            assert call_args[0][1] == "2024-01-02"
            # phaseとuse_setupは実際の値またはFormオブジェクトのいずれか
            phase_value = call_args[0][2]
            assert (
                phase_value is None
                or str(phase_value) == "None"
                or hasattr(phase_value, "default")
            )
            use_setup_value = call_args[0][3]
            assert (
                use_setup_value is False
                or str(use_setup_value) == "False"
                or hasattr(use_setup_value, "default")
            )

    @pytest.mark.anyio
    async def test_post_load_data_missing_dates(self) -> None:
        """load-data実行（日付未指定）."""
        from jvstable.admin_ui.routes import operations

        mock_request = MagicMock(spec=Request)

        with patch("jvstable.admin_ui.routes.operations.templates") as mock_templates:
            mock_templates.TemplateResponse.return_value = HTMLResponse("test")

            response = await operations.post_load_data(
                mock_request, start_date="", end_date=""
            )
            assert isinstance(response, HTMLResponse)
            # エラーメッセージが含まれることを確認
            assert mock_templates.TemplateResponse.called
            call_args = mock_templates.TemplateResponse.call_args
            # call_argsは(args, kwargs)のタプル
            # TemplateResponse(template_name, context_dict)の形式
            if isinstance(call_args, tuple) and len(call_args) > 0:
                # args[0]がテンプレート名、args[1]がコンテキスト辞書
                if len(call_args[0]) > 1:
                    context = call_args[0][1]
                elif len(call_args) > 1 and isinstance(call_args[1], dict):
                    context = call_args[1]
                elif hasattr(call_args, "kwargs"):
                    context = call_args.kwargs
                else:
                    context = {}
            else:
                context = {}
            assert "result" in context
            assert context["result"]["success"] is False

    @pytest.mark.anyio
    async def test_post_load_data_with_phase(self) -> None:
        """load-data実行（フェーズ指定）."""
        from jvstable.admin_ui.routes import operations

        mock_request = MagicMock(spec=Request)

        with (
            patch("jvstable.admin_ui.routes.operations.run_load_data") as mock_run,
            patch("jvstable.admin_ui.routes.operations.templates") as mock_templates,
        ):
            mock_run.return_value = MagicMock(success=True, message="開始")
            mock_templates.TemplateResponse.return_value = HTMLResponse("test")

            response = await operations.post_load_data(
                mock_request,
                start_date="2024-01-01",
                end_date="2024-01-02",
                phase="races",
            )
            assert isinstance(response, HTMLResponse)
            # FastAPIのFormオブジェクトが渡されるため、呼び出しが行われたことを確認
            assert mock_run.called
            call_args = mock_run.call_args
            assert call_args[0][0] == "2024-01-01"
            assert call_args[0][1] == "2024-01-02"
            # phaseは実際の値またはFormオブジェクトのいずれか
            phase_value = call_args[0][2]
            assert phase_value == "races" or (
                hasattr(phase_value, "default") and phase_value.default == "races"
            )
            use_setup_value = call_args[0][3]
            assert (
                use_setup_value is False
                or str(use_setup_value) == "False"
                or hasattr(use_setup_value, "default")
            )

    @pytest.mark.anyio
    async def test_post_check_stubs(self) -> None:
        """check-stubs実行."""
        from jvstable.admin_ui.routes import operations

        mock_request = MagicMock(spec=Request)

        with (
            patch("jvstable.admin_ui.routes.operations.run_check_stubs") as mock_run,
            patch("jvstable.admin_ui.routes.operations.templates") as mock_templates,
        ):
            mock_run.return_value = MagicMock(success=True, message="開始")
            mock_templates.TemplateResponse.return_value = HTMLResponse("test")

            response = await operations.post_check_stubs(mock_request)
            assert isinstance(response, HTMLResponse)
            mock_run.assert_called_once()

    @pytest.mark.anyio
    async def test_post_refresh_statistics(self) -> None:
        """refresh-statistics実行."""
        from jvstable.admin_ui.routes import operations

        mock_request = MagicMock(spec=Request)

        with (
            patch(
                "jvstable.admin_ui.routes.operations.run_refresh_statistics"
            ) as mock_run,
            patch("jvstable.admin_ui.routes.operations.templates") as mock_templates,
        ):
            mock_run.return_value = MagicMock(success=True, message="開始")
            mock_templates.TemplateResponse.return_value = HTMLResponse("test")

            response = await operations.post_refresh_statistics(mock_request)
            assert isinstance(response, HTMLResponse)
            mock_run.assert_called_once()

    @pytest.mark.anyio
    async def test_post_refresh_derived(self) -> None:
        """refresh-derived実行."""
        from jvstable.admin_ui.routes import operations

        mock_request = MagicMock(spec=Request)

        with (
            patch(
                "jvstable.admin_ui.routes.operations.run_refresh_derived"
            ) as mock_run,
            patch("jvstable.admin_ui.routes.operations.templates") as mock_templates,
        ):
            mock_run.return_value = MagicMock(success=True, message="開始")
            mock_templates.TemplateResponse.return_value = HTMLResponse("test")

            response = await operations.post_refresh_derived(
                mock_request, target="all", force=False
            )
            assert isinstance(response, HTMLResponse)
            mock_run.assert_called_once_with("all", False)
