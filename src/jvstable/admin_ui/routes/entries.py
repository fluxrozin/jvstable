"""出馬表関連ルート."""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse

from jvstable.admin_ui.services.entries import (
    get_race_entries,
    get_races_by_date,
)
from jvstable.admin_ui.templates_config import templates

router = APIRouter()

# 日本標準時 (UTC+9)
_JST = timezone(timedelta(hours=9))


@router.get("/entries", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    """出馬表画面."""
    today = datetime.now(_JST).strftime("%Y-%m-%d")
    return templates.TemplateResponse(
        request,
        "entries.html",
        {
            "running_commands_count": request.state.running_commands_count,
            "today": today,
        },
    )


@router.get("/api/races-by-date", response_class=HTMLResponse)
async def api_races_by_date(request: Request, date: str = "") -> HTMLResponse:
    """指定日のレース一覧（HTMX部分更新用）."""
    races = get_races_by_date(date) if date else []
    # 競馬場ごとにグループ化
    courses: dict[str, list] = {}
    for race in races:
        key = race["course_name"] or race["course_cd"]
        courses.setdefault(key, []).append(race)
    return templates.TemplateResponse(
        request,
        "partials/race_list.html",
        {"courses": courses, "race_date": date},
    )


@router.get("/api/race-entries/{race_id}", response_class=HTMLResponse)
async def api_race_entries(
    request: Request,
    race_id: str,
    include_cancelled: bool = Query(default=False),
) -> HTMLResponse:
    """指定レースの出走馬一覧（HTMX部分更新用）."""
    entries = get_race_entries(race_id, include_cancelled=include_cancelled)
    return templates.TemplateResponse(
        request,
        "partials/race_entries.html",
        {
            "entries": entries,
            "race_id": race_id,
            "include_cancelled": include_cancelled,
        },
    )
