"""データ運用関連ルート."""

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse

from jvstable.admin_ui.templates_config import templates
from jvstable.admin_ui.services.command_runner import (
    get_running_commands,
    run_apply_indexes,
    run_apply_views,
    run_build_jvlink_bridge,
    run_check_integrity,
    run_check_stubs,
    run_link_postponed,
    run_load_data,
    run_refresh_derived,
    run_refresh_pedigree,
    run_refresh_statistics,
    run_refresh_training_race_ids,
    run_seed_code_masters,
    run_seed_courses,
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


@router.post("/operations/refresh-pedigree", response_class=HTMLResponse)
async def post_refresh_pedigree(
    request: Request,
    generations: int = Form(4),
) -> HTMLResponse:
    """refresh-pedigreeを実行."""
    result = run_refresh_pedigree(generations)
    return templates.TemplateResponse(
        "partials/command_result.html",
        {"request": request, "result": result},
    )


@router.post("/operations/refresh-training-race-ids", response_class=HTMLResponse)
async def post_refresh_training_race_ids(request: Request) -> HTMLResponse:
    """refresh-training-race-idsを実行."""
    result = run_refresh_training_race_ids()
    return templates.TemplateResponse(
        "partials/command_result.html",
        {"request": request, "result": result},
    )


@router.post("/operations/seed-code-masters", response_class=HTMLResponse)
async def post_seed_code_masters(request: Request) -> HTMLResponse:
    """seed-code-mastersを実行."""
    result = run_seed_code_masters()
    return templates.TemplateResponse(
        "partials/command_result.html",
        {"request": request, "result": result},
    )


@router.post("/operations/seed-courses", response_class=HTMLResponse)
async def post_seed_courses(request: Request) -> HTMLResponse:
    """seed-coursesを実行."""
    result = run_seed_courses()
    return templates.TemplateResponse(
        "partials/command_result.html",
        {"request": request, "result": result},
    )


@router.post("/operations/check-integrity", response_class=HTMLResponse)
async def post_check_integrity(
    request: Request,
    integrity_start_date: str = Form(""),
    integrity_end_date: str = Form(""),
) -> HTMLResponse:
    """check-integrityを実行."""
    result = run_check_integrity(
        start_date=integrity_start_date or None,
        end_date=integrity_end_date or None,
    )
    return templates.TemplateResponse(
        "partials/command_result.html",
        {"request": request, "result": result},
    )


@router.post("/operations/link-postponed", response_class=HTMLResponse)
async def post_link_postponed(request: Request) -> HTMLResponse:
    """link-postponedを実行."""
    result = run_link_postponed()
    return templates.TemplateResponse(
        "partials/command_result.html",
        {"request": request, "result": result},
    )


@router.post("/operations/apply-views", response_class=HTMLResponse)
async def post_apply_views(request: Request) -> HTMLResponse:
    """apply-viewsを実行."""
    result = run_apply_views()
    return templates.TemplateResponse(
        "partials/command_result.html",
        {"request": request, "result": result},
    )


@router.post("/operations/apply-indexes", response_class=HTMLResponse)
async def post_apply_indexes(request: Request) -> HTMLResponse:
    """apply-indexesを実行."""
    result = run_apply_indexes()
    return templates.TemplateResponse(
        "partials/command_result.html",
        {"request": request, "result": result},
    )


@router.post("/operations/build-jvlink-bridge", response_class=HTMLResponse)
async def post_build_jvlink_bridge(request: Request) -> HTMLResponse:
    """jvlink-bridgeを一括ビルド."""
    result = run_build_jvlink_bridge()
    return templates.TemplateResponse(
        "partials/command_result.html",
        {"request": request, "result": result},
    )
