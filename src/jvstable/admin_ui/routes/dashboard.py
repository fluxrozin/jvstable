"""ダッシュボード関連ルート."""

from flask import Blueprint, render_template

from jvstable.admin_ui.services.db_stats import (
    get_all_table_stats,
    get_database_summary,
    get_db_health,
    get_db_metrics,
    get_ghost_counts,
    get_latest_run,
)

bp = Blueprint("dashboard", __name__)


@bp.route("/")
def index() -> str:
    """ダッシュボード画面."""
    return render_template("dashboard.html")


@bp.route("/api/record-counts")
def api_record_counts() -> str:
    """テーブル統計（HTMX部分更新用）."""
    summary = get_database_summary()
    tables = get_all_table_stats()
    return render_template(
        "partials/record_counts.html", summary=summary, tables=tables
    )


@bp.route("/api/ghost-stats")
def api_ghost_stats() -> str:
    """残留ゴースト件数（HTMX部分更新用）."""
    counts = get_ghost_counts()
    total = sum(counts.values())
    return render_template("partials/ghost_stats.html", counts=counts, total=total)


@bp.route("/api/load-progress")
def api_load_progress() -> str:
    """最新ロード情報（HTMX部分更新用）."""
    latest = get_latest_run()
    return render_template("partials/load_progress.html", latest=latest)


@bp.route("/api/db-health")
def api_db_health() -> str:
    """DBヘルス情報（HTMX部分更新用）."""
    health = get_db_health()
    return render_template("partials/db_health.html", health=health)


@bp.route("/api/db-metrics")
def api_db_metrics() -> str:
    """DBパフォーマンスメトリクス（HTMX部分更新用）."""
    metrics = get_db_metrics()
    return render_template("partials/db_metrics.html", metrics=metrics)
