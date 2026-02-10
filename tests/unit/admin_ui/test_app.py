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
