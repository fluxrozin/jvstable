"""データ運用関連ルート."""

from flask import Blueprint, render_template, request

from jvstable.admin_ui.services.command_runner import (
    get_running_commands,
    run_check_stubs,
    run_load_data,
    run_refresh_derived,
    run_refresh_statistics,
)
from jvstable.admin_ui.services.db_stats import get_latest_run

bp = Blueprint("operations", __name__)


@bp.route("/operations")
def index() -> str:
    """データ運用画面."""
    return render_template("operations.html")


@bp.route("/api/running-commands")
def api_running_commands() -> str:
    """実行中コマンド一覧（HTMX部分更新用）.

    Query params:
        mode: "unique"（デフォルト）または "all"
    """
    mode = request.args.get("mode", "unique")
    unique_only = mode != "all"
    commands = get_running_commands(unique_only=unique_only)
    return render_template(
        "partials/running_commands.html", commands=commands, mode=mode
    )


@bp.route("/api/latest-run")
def api_latest_run() -> str:
    """最新ロード情報（HTMX部分更新用）."""
    latest = get_latest_run()
    return render_template("partials/load_progress.html", latest=latest)


@bp.post("/operations/load-data")
def post_load_data() -> str:
    """load-dataを実行."""
    start_date = request.form.get("start_date", "")
    end_date = request.form.get("end_date", "")
    phase = request.form.get("phase", "") or None
    use_setup = request.form.get("use_setup") == "on"

    if not start_date or not end_date:
        return render_template(
            "partials/command_result.html",
            result={"success": False, "message": "開始日と終了日は必須である"},
        )

    result = run_load_data(start_date, end_date, phase, use_setup)
    return render_template("partials/command_result.html", result=result)


@bp.post("/operations/check-stubs")
def post_check_stubs() -> str:
    """check-stubsを実行."""
    result = run_check_stubs()
    return render_template("partials/command_result.html", result=result)


@bp.post("/operations/refresh-statistics")
def post_refresh_statistics() -> str:
    """refresh-statisticsを実行."""
    result = run_refresh_statistics()
    return render_template("partials/command_result.html", result=result)


@bp.post("/operations/refresh-derived")
def post_refresh_derived() -> str:
    """refresh-derivedを実行."""
    target = request.form.get("target", "all")
    force = request.form.get("force") == "on"
    result = run_refresh_derived(target, force)
    return render_template("partials/command_result.html", result=result)
