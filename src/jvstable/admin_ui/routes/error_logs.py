"""エラーログ表示関連ルート."""

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse

from jvstable.admin_ui.services.db_stats import (
    get_error_logs,
    get_error_logs_summary,
    resolve_error_log,
)
from jvstable.admin_ui.templates_config import templates

router = APIRouter()


@router.get("/error-logs", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    """エラーログ一覧画面."""
    return templates.TemplateResponse(
        "error_logs.html",
        {
            "request": request,
            "running_commands_count": request.state.running_commands_count,
        },
    )


@router.get("/api/error-logs", response_class=HTMLResponse)
async def api_error_logs(
    request: Request,
    resolved: str | None = Query(default="unresolved"),
    severity: str | None = Query(default=None),
) -> HTMLResponse:
    """エラーログ一覧（HTMX部分更新用）.

    Args:
        resolved: "unresolved"=未解決のみ, "resolved"=解決済みのみ, "all"=すべて
        severity: 重要度フィルタ（"ERROR", "WARNING" 等）
    """
    resolved_flag: bool | None
    if resolved == "resolved":
        resolved_flag = True
    elif resolved == "all":
        resolved_flag = None
    else:
        resolved_flag = False

    entries = get_error_logs(resolved=resolved_flag, severity=severity or None)
    return templates.TemplateResponse(
        "partials/error_log_entries.html",
        {"request": request, "entries": entries},
    )


@router.get("/api/error-logs-summary", response_class=HTMLResponse)
async def api_error_logs_summary(request: Request) -> HTMLResponse:
    """未解決エラーログのサマリ（HTMX部分更新用）."""
    summary = get_error_logs_summary()
    return templates.TemplateResponse(
        "partials/error_log_summary.html",
        {"request": request, "summary": summary},
    )


@router.get("/api/error-logs-nav-badge", response_class=HTMLResponse)
async def api_error_logs_nav_badge(request: Request) -> HTMLResponse:
    """ナビゲーション用の未解決エラー件数バッジ."""
    summary = get_error_logs_summary()
    total = summary.get("total", 0)
    if total > 0:
        return HTMLResponse(f'<span class="badge badge-error badge-sm">{total}</span>')
    return HTMLResponse("")


@router.post("/api/error-logs/{error_id}/resolve", response_class=HTMLResponse)
async def api_resolve_error_log(
    request: Request,
    error_id: int,
) -> HTMLResponse:
    """エラーログを解決済みにする（HTMX部分更新用）."""
    resolve_error_log(error_id)
    # 解決後にリスト全体を再取得して返す
    entries = get_error_logs(resolved=False)
    return templates.TemplateResponse(
        "partials/error_log_entries.html",
        {"request": request, "entries": entries},
    )
