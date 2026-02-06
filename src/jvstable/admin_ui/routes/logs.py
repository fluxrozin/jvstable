"""ログ表示関連ルート."""

import json

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from jvstable.admin_ui.templates_config import templates
from jvstable.admin_ui.services.log_reader import (
    get_log_stats,
    read_log_tail,
    read_progress_json,
)

router = APIRouter()


@router.get("/logs", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    """ログ表示画面."""
    return templates.TemplateResponse(
        "logs.html",
        {
            "request": request,
            "running_commands_count": request.state.running_commands_count,
        },
    )


@router.get("/api/logs", response_class=HTMLResponse)
async def api_logs(request: Request, level: str = "all") -> HTMLResponse:
    """ログエントリ（HTMX部分更新用）."""
    lines = read_log_tail(lines=100, level_filter=level)
    return templates.TemplateResponse(
        "partials/log_entries.html",
        {"request": request, "lines": lines},
    )


@router.get("/api/log-stats", response_class=HTMLResponse)
async def api_log_stats(request: Request) -> HTMLResponse:
    """ログ統計（HTMX部分更新用）."""
    stats = get_log_stats()
    return templates.TemplateResponse(
        "partials/log_stats.html",
        {"request": request, "stats": stats},
    )


@router.get("/api/progress-json", response_class=HTMLResponse)
async def api_progress_json(request: Request) -> HTMLResponse:
    """進捗JSON（HTMX部分更新用）."""
    data = read_progress_json()
    json_str = json.dumps(data, indent=2, ensure_ascii=False)
    return templates.TemplateResponse(
        "partials/progress_json.html",
        {"request": request, "json_str": json_str},
    )
