"""JVStable 管理UI アプリケーション."""

import os

from flask import Flask

from jvstable.admin_ui.routes.dashboard import bp as dashboard_bp
from jvstable.admin_ui.routes.logs import bp as logs_bp
from jvstable.admin_ui.routes.operations import bp as operations_bp


def create_app() -> Flask:
    """Flaskアプリケーションファクトリ."""
    app = Flask(__name__)

    # テンプレートの自動リロードを有効化
    app.config["TEMPLATES_AUTO_RELOAD"] = True

    # Blueprintを登録
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(logs_bp)
    app.register_blueprint(operations_bp)

    return app


# デフォルトアプリ（flask run用）
app = create_app()


if __name__ == "__main__":
    port = int(os.getenv("ADMIN_UI_PORT", "8080"))
    app.run(debug=True, port=port)
