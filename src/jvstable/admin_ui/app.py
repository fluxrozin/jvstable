"""JVStable 管理UI アプリケーション."""

import os
from typing import Any

from flask import Flask

from jvstable.admin_ui.routes.dashboard import bp as dashboard_bp
from jvstable.admin_ui.routes.logs import bp as logs_bp
from jvstable.admin_ui.routes.operations import bp as operations_bp
from jvstable.admin_ui.services.command_runner import get_running_commands


def create_app() -> Flask:
    """Flaskアプリケーションファクトリ."""
    app = Flask(__name__)

    # テンプレートの自動リロードを有効化
    app.config["TEMPLATES_AUTO_RELOAD"] = True

    # Blueprintを登録
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(logs_bp)
    app.register_blueprint(operations_bp)

    # コンテキストプロセッサ: 全テンプレートで使用可能な変数を注入
    @app.context_processor
    def inject_global_vars() -> dict[str, Any]:
        """全テンプレートに共通変数を注入."""
        commands = get_running_commands(unique_only=True)
        running_count = sum(
            1 for cmd in commands.values() if cmd.get("status") == "running"
        )
        return {
            "running_commands_count": running_count,
        }

    return app


# デフォルトアプリ（flask run用）
app = create_app()


if __name__ == "__main__":
    port = int(os.getenv("ADMIN_UI_PORT", "8080"))
    app.run(debug=True, port=port)
