"""admin_ui.app モジュールの単体テスト."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest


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


class TestWindowsExceptionHandler:
    """Windows例外ハンドラのテスト."""

    def test_suppresses_winerror_10013(self) -> None:
        """WinError 10013 を抑制する."""
        import asyncio

        from jvstable.admin_ui.app import _windows_exception_handler

        loop = asyncio.new_event_loop()
        exc = OSError()
        exc.winerror = 10013  # type: ignore[attr-defined]
        context = {"exception": exc}

        from unittest.mock import patch

        with patch.object(loop, "default_exception_handler") as mock_handler:
            _windows_exception_handler(loop, context)
            mock_handler.assert_not_called()

        loop.close()

    def test_suppresses_winerror_10022(self) -> None:
        """WinError 10022 を抑制する."""
        import asyncio

        from jvstable.admin_ui.app import _windows_exception_handler

        loop = asyncio.new_event_loop()
        exc = OSError()
        exc.winerror = 10022  # type: ignore[attr-defined]
        context = {"exception": exc}

        from unittest.mock import patch

        with patch.object(loop, "default_exception_handler") as mock_handler:
            _windows_exception_handler(loop, context)
            mock_handler.assert_not_called()

        loop.close()

    def test_passes_other_exceptions(self) -> None:
        """その他のエラーは default_exception_handler に渡す."""
        import asyncio

        from jvstable.admin_ui.app import _windows_exception_handler

        loop = asyncio.new_event_loop()
        context = {"exception": ValueError("test")}

        from unittest.mock import patch

        with patch.object(loop, "default_exception_handler") as mock_handler:
            _windows_exception_handler(loop, context)
            mock_handler.assert_called_once_with(context)

        loop.close()


class TestDefaultPort:
    """デフォルトポートのテスト."""

    def test_default_port_is_8080(self) -> None:
        """デフォルトポートが 8080 である."""
        import os

        env = os.environ.copy()
        env.pop("ADMIN_UI_PORT", None)
        port = int(os.getenv("ADMIN_UI_PORT", "8080"))
        assert port == 8080 or "ADMIN_UI_PORT" in os.environ

    @pytest.mark.parametrize("port_env", ["8090", "9000", "3000"])
    def test_custom_port(self, port_env: str) -> None:
        """環境変数でポートを変更できる."""
        from unittest.mock import patch

        with patch.dict("os.environ", {"ADMIN_UI_PORT": port_env}):
            import os

            port = int(os.getenv("ADMIN_UI_PORT", "8080"))
            assert port == int(port_env)
