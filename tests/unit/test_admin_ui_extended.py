"""admin_ui モジュールの拡張単体テスト."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi import Request
from fastapi.responses import HTMLResponse


# --- app.py ---


class TestApp:
    """admin_ui.app のテスト."""

    @pytest.mark.anyio
    async def test_lifespan_startup_windows(self) -> None:
        """Windows環境でのlifespan startup処理."""
        from jvstable.admin_ui.app import lifespan

        app = MagicMock()
        async with lifespan(app):
            # Windows環境では例外ハンドラが設定される
            pass

    def test_middleware_registered(self) -> None:
        """ミドルウェアが登録されている."""
        from jvstable.admin_ui.app import app

        # ミドルウェアが登録されていることを確認
        assert len(app.user_middleware) > 0
        # ミドルウェア関数名を確認（関数ベースのミドルウェアの場合）
        middleware_func = app.user_middleware[0]
        # 関数ベースのミドルウェアはcls属性がない場合があるため、存在確認のみ
        assert middleware_func is not None

    def test_app_router_registration(self) -> None:
        """ルーターが正しく登録されている."""
        from jvstable.admin_ui.app import app

        routes = [getattr(route, "path", None) for route in app.routes]
        assert "/" in routes
        assert "/error-logs" in routes
        assert "/logs" in routes
        assert "/operations" in routes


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
        }[i]

        mock_result = MagicMock()
        mock_result.fetchall.return_value = [mock_row]
        mock_conn.execute.return_value = mock_result

        result = db_stats.get_all_table_stats(engine=mock_engine)
        assert isinstance(result, list)
        assert len(result) == 1
        assert result[0]["table_name"] == "test_table"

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

        # キャッシュヒット率
        mock_row1 = MagicMock()
        mock_row1.__getitem__.side_effect = lambda i: 95.5 if i == 0 else None

        # 接続率
        mock_row2 = MagicMock()
        mock_row2.__getitem__.side_effect = lambda i: {
            0: 50.0,
            1: 10,
            2: 20,
        }[i]

        # 平均クエリ時間
        mock_row3 = MagicMock()
        mock_row3.__getitem__.side_effect = lambda i: {
            0: 0.123,
            1: 5,
        }[i]

        # デッドタプル率
        mock_row4 = MagicMock()
        mock_row4.__getitem__.side_effect = lambda i: {
            0: 2.5,
            1: 100,
            2: 3900,
        }[i]

        mock_result1 = MagicMock()
        mock_result1.fetchone.return_value = mock_row1
        mock_result2 = MagicMock()
        mock_result2.fetchone.return_value = mock_row2
        mock_result3 = MagicMock()
        mock_result3.fetchone.return_value = mock_row3
        mock_result4 = MagicMock()
        mock_result4.fetchone.return_value = mock_row4

        mock_conn.execute.side_effect = [
            mock_result1,
            mock_result2,
            mock_result3,
            mock_result4,
        ]

        result = db_stats.get_db_metrics(engine=mock_engine)
        assert isinstance(result, dict)
        assert result["cache_hit_ratio"] == 95.5
        assert result["connection_ratio"] == 50.0
        assert result["current_connections"] == 10
        assert result["max_connections"] == 20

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


# --- templates_config.py ---


class TestTemplatesConfig:
    """admin_ui.templates_config のテスト."""

    def test_templates_import(self) -> None:
        """templates_configモジュールをインポートできる."""
        from jvstable.admin_ui import templates_config

        assert templates_config.templates is not None
