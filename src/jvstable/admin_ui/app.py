"""JVStable 管理UI アプリケーション."""

import os
import sys

# Windows環境での標準出力・標準エラーのエンコーディングをUTF-8に設定
if sys.platform == "win32":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

from fastapi import FastAPI, Request

from jvstable.admin_ui.routes import dashboard, logs, operations
from jvstable.admin_ui.services.command_runner import get_running_commands

# FastAPIアプリケーション作成
app = FastAPI(title="JVStable Admin UI", docs_url=None, redoc_url=None)

# ルーター登録
app.include_router(dashboard.router)
app.include_router(logs.router)
app.include_router(operations.router)


@app.middleware("http")
async def inject_global_vars(request: Request, call_next):
    """全テンプレートに共通変数を注入するミドルウェア."""
    commands = get_running_commands(unique_only=True)
    running_count = sum(
        1 for cmd in commands.values() if cmd.get("status") == "running"
    )
    request.state.running_commands_count = running_count
    response = await call_next(request)
    return response


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("ADMIN_UI_PORT", "8080"))
    # 開発時のみreloadを有効化（環境変数で制御）
    reload = os.getenv("ADMIN_UI_RELOAD", "false").lower() == "true"
    if reload:
        # reloadを使う場合は文字列で渡す必要がある
        uvicorn.run(
            "jvstable.admin_ui.app:app",
            host="127.0.0.1",
            port=port,
            reload=True,
        )
    else:
        # 本番環境（サービス起動時）はreloadなし
        uvicorn.run(app, host="127.0.0.1", port=port, reload=False)
