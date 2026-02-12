"""ダッシュボード関連ルート."""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from jvstable.admin_ui.templates_config import templates
from jvstable.admin_ui.services.db_stats import (
    check_db_connection,
    get_all_table_stats,
    get_database_summary,
    get_db_health,
    get_db_metrics,
    get_ghost_counts,
    get_latest_run,
)

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    """ダッシュボード画面."""
    return templates.TemplateResponse(
        "dashboard.html",
        {
            "request": request,
            "running_commands_count": request.state.running_commands_count,
        },
    )


@router.get("/api/record-counts", response_class=HTMLResponse)
async def api_record_counts(request: Request) -> HTMLResponse:
    """テーブル統計（HTMX部分更新用）."""
    summary = get_database_summary()
    tables = get_all_table_stats()
    return templates.TemplateResponse(
        "partials/record_counts.html",
        {"request": request, "summary": summary, "tables": tables},
    )


@router.get("/api/ghost-stats", response_class=HTMLResponse)
async def api_ghost_stats(request: Request) -> HTMLResponse:
    """残留ゴースト件数（HTMX部分更新用）."""
    counts = get_ghost_counts()
    total = sum(counts.values())
    return templates.TemplateResponse(
        "partials/ghost_stats.html",
        {"request": request, "counts": counts, "total": total},
    )


@router.get("/api/load-progress", response_class=HTMLResponse)
async def api_load_progress(request: Request) -> HTMLResponse:
    """最新ロード情報（HTMX部分更新用）."""
    latest = get_latest_run()
    return templates.TemplateResponse(
        "partials/load_progress.html",
        {"request": request, "latest": latest},
    )


@router.get("/api/db-status-badge", response_class=HTMLResponse)
async def api_db_status_badge(request: Request) -> HTMLResponse:
    """DB接続ステータスバッジ（HTMX部分更新用）."""
    connected = check_db_connection()
    return templates.TemplateResponse(
        "partials/db_status_badge.html",
        {"request": request, "connected": connected},
    )


@router.get("/api/db-health", response_class=HTMLResponse)
async def api_db_health(request: Request) -> HTMLResponse:
    """DBヘルス情報（HTMX部分更新用）."""
    health = get_db_health()
    return templates.TemplateResponse(
        "partials/db_health.html",
        {"request": request, "health": health},
    )


@router.get("/api/db-metrics", response_class=HTMLResponse)
async def api_db_metrics(request: Request) -> HTMLResponse:
    """DBパフォーマンスメトリクス（HTMX部分更新用）."""
    metrics = get_db_metrics()
    return templates.TemplateResponse(
        "partials/db_metrics.html",
        {"request": request, "metrics": metrics},
    )
