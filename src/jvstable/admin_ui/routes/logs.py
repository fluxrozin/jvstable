"""ログ表示関連ルート."""

import json

from flask import Blueprint, render_template, request

from jvstable.admin_ui.services.log_reader import (
    get_log_stats,
    read_log_tail,
    read_progress_json,
)

bp = Blueprint("logs", __name__)


@bp.route("/logs")
def index() -> str:
    """ログ表示画面."""
    return render_template("logs.html")


@bp.route("/api/logs")
def api_logs() -> str:
    """ログエントリ（HTMX部分更新用）."""
    level = request.args.get("level", "all")
    lines = read_log_tail(lines=100, level_filter=level)
    return render_template("partials/log_entries.html", lines=lines)


@bp.route("/api/log-stats")
def api_log_stats() -> str:
    """ログ統計（HTMX部分更新用）."""
    stats = get_log_stats()
    return render_template("partials/log_stats.html", stats=stats)


@bp.route("/api/progress-json")
def api_progress_json() -> str:
    """進捗JSON（HTMX部分更新用）."""
    data = read_progress_json()
    json_str = json.dumps(data, indent=2, ensure_ascii=False)
    return render_template("partials/progress_json.html", json_str=json_str)
