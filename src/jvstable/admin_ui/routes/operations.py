"""データ運用関連ルート."""

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse

from jvstable.admin_ui.templates_config import templates
from jvstable.admin_ui.services.command_runner import (
    get_running_commands,
    run_check_stubs,
    run_load_data,
    run_refresh_derived,
    run_refresh_statistics,
)
from jvstable.admin_ui.services.db_stats import get_latest_run

router = APIRouter()


@router.get("/operations", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    """データ運用画面."""
    return templates.TemplateResponse(
        "operations.html",
        {
            "request": request,
            "running_commands_count": request.state.running_commands_count,
        },
    )


@router.get("/api/running-commands", response_class=HTMLResponse)
async def api_running_commands(request: Request, mode: str = "unique") -> HTMLResponse:
    """実行中コマンド一覧（HTMX部分更新用）.

    Query params:
        mode: "unique"（デフォルト）または "all"
    """
    unique_only = mode != "all"
    commands = get_running_commands(unique_only=unique_only)
    return templates.TemplateResponse(
        "partials/running_commands.html",
        {"request": request, "commands": commands, "mode": mode},
    )


@router.get("/api/latest-run", response_class=HTMLResponse)
async def api_latest_run(request: Request) -> HTMLResponse:
    """最新ロード情報（HTMX部分更新用）."""
    latest = get_latest_run()
    return templates.TemplateResponse(
        "partials/load_progress.html",
        {"request": request, "latest": latest},
    )


@router.post("/operations/load-data", response_class=HTMLResponse)
async def post_load_data(
    request: Request,
    start_date: str = Form(""),
    end_date: str = Form(""),
    phase: str = Form(None),
    use_setup: bool = Form(False),
) -> HTMLResponse:
    """load-dataを実行."""
    if not start_date or not end_date:
        return templates.TemplateResponse(
            "partials/command_result.html",
            {
                "request": request,
                "result": {"success": False, "message": "開始日と終了日は必須である"},
            },
        )

    result = run_load_data(start_date, end_date, phase, use_setup)
    return templates.TemplateResponse(
        "partials/command_result.html",
        {"request": request, "result": result},
    )


@router.post("/operations/check-stubs", response_class=HTMLResponse)
async def post_check_stubs(request: Request) -> HTMLResponse:
    """check-stubsを実行."""
    result = run_check_stubs()
    return templates.TemplateResponse(
        "partials/command_result.html",
        {"request": request, "result": result},
    )


@router.post("/operations/refresh-statistics", response_class=HTMLResponse)
async def post_refresh_statistics(request: Request) -> HTMLResponse:
    """refresh-statisticsを実行."""
    result = run_refresh_statistics()
    return templates.TemplateResponse(
        "partials/command_result.html",
        {"request": request, "result": result},
    )


@router.post("/operations/refresh-derived", response_class=HTMLResponse)
async def post_refresh_derived(
    request: Request,
    target: str = Form("all"),
    force: bool = Form(False),
) -> HTMLResponse:
    """refresh-derivedを実行."""
    result = run_refresh_derived(target, force)
    return templates.TemplateResponse(
        "partials/command_result.html",
        {"request": request, "result": result},
    )
