"""JVStable 管理UI アプリケーション."""

import asyncio
import os
import sys
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request

from jvstable.admin_ui.routes import dashboard, entries, error_logs, logs, operations
from jvstable.admin_ui.services.command_runner import get_running_count_fast

# Windows環境での標準出力・標準エラーのエンコーディングをUTF-8に設定
if sys.platform == "win32":
    if (reconfigure := getattr(sys.stdout, "reconfigure", None)) is not None:
        reconfigure(encoding="utf-8")
    if (reconfigure := getattr(sys.stderr, "reconfigure", None)) is not None:
        reconfigure(encoding="utf-8")


def _windows_exception_handler(loop: asyncio.AbstractEventLoop, context: dict) -> None:
    """Windows ProactorEventLoopのソケットシャットダウンエラーを抑制する.

    クライアント接続クローズ時に発生する無害なエラー（WinError 10013, 10022）を
    ログに出力しないようにする。
    """
    exception = context.get("exception")
    if isinstance(exception, OSError) and exception.winerror in (10013, 10022):
        # ソケットシャットダウン時の無害なエラーは無視
        return
    # その他の例外はデフォルトハンドラに委譲
    loop.default_exception_handler(context)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """アプリケーションのライフサイクル管理."""
    # Startup: Windows環境でProactorEventLoopのソケットエラーを抑制
    if sys.platform == "win32":
        loop = asyncio.get_running_loop()
        loop.set_exception_handler(_windows_exception_handler)
    yield
    # Shutdown: 特に処理なし


# FastAPIアプリケーション作成
app = FastAPI(
    title="JVStable Admin UI", docs_url=None, redoc_url=None, lifespan=lifespan
)

# ルーター登録
app.include_router(dashboard.router)
app.include_router(entries.router)
app.include_router(error_logs.router)
app.include_router(logs.router)
app.include_router(operations.router)


@app.middleware("http")
async def inject_global_vars(request: Request, call_next):
    """全テンプレートに共通変数を注入するミドルウェア."""
    # 高速版を使用（メモリ内のみチェック、OSプロセス検索なし）
    request.state.running_commands_count = get_running_count_fast()
    response = await call_next(request)
    return response


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("ADMIN_UI_PORT", "8080"))
    log_level = os.getenv("ADMIN_UI_LOG_LEVEL", "info").lower()
    # 開発時のみ reload を有効化（環境変数で制御）
    reload = os.getenv("ADMIN_UI_RELOAD", "false").lower() == "true"

    if reload:
        # reload 使用時はアプリを文字列で渡す必要がある
        uvicorn.run(
            "jvstable.admin_ui.app:app",
            host="127.0.0.1",
            port=port,
            reload=True,
            log_level=log_level,
            access_log=True,
            timeout_keep_alive=30,
            timeout_graceful_shutdown=10,
        )
    else:
        # 本番環境（NSSM サービス起動時）は reload なし
        uvicorn.run(
            app,
            host="127.0.0.1",
            port=port,
            reload=False,
            log_level=log_level,
            access_log=True,
            # DB クエリが遅い場合でも接続を維持する（既定 5秒 → 30秒）
            timeout_keep_alive=30,
            # NSSM サービス停止時にリクエスト処理中の接続を待つ猶予（秒）
            timeout_graceful_shutdown=10,
        )
