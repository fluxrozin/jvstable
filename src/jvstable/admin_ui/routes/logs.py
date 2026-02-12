"""ログ表示関連ルート."""

import json
from typing import Union

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse

from jvstable.admin_ui.services.log_reader import (
    get_log_stats,
    list_log_files,
    read_log_page,
    read_progress_json,
)
from jvstable.admin_ui.templates_config import templates

router = APIRouter()


@router.get("/logs", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    """ログ表示画面."""
    log_files = list_log_files()
    return templates.TemplateResponse(
        "logs.html",
        {
            "request": request,
            "running_commands_count": request.state.running_commands_count,
            "log_files": log_files,
        },
    )


@router.get("/api/log-files")
async def api_log_files() -> JSONResponse:
    """ログファイル一覧（JSON）."""
    return JSONResponse(content=list_log_files())


@router.get("/api/logs", response_class=HTMLResponse)
async def api_logs(
    request: Request,
    level: Union[list[str], None] = Query(default=None),
    file: str | None = None,
    page: int = Query(default=1, ge=1),
    lines: int = Query(default=100, ge=10, le=1000),
) -> HTMLResponse:
    """ログエントリ（HTMX部分更新用、ページネーション対応）."""
    result = read_log_page(
        page=page, page_size=lines, level_filter=level, filename=file
    )
    return templates.TemplateResponse(
        "partials/log_entries.html",
        {
            "request": request,
            "entries": result["entries"],
            "total_lines": result["total_lines"],
            "total_pages": result["total_pages"],
            "current_page": result["current_page"],
            "page_size": lines,
        },
    )


@router.get("/api/log-stats", response_class=HTMLResponse)
async def api_log_stats(
    request: Request,
    file: str | None = None,
) -> HTMLResponse:
    """ログ統計（HTMX部分更新用）."""
    stats = get_log_stats(filename=file)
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
