"""DB統計取得サービス."""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from jvstable.infra.database import create_engine_from_env

logger = logging.getLogger(__name__)

# プロジェクトルート
_PROJECT_ROOT = Path(__file__).parent.parent.parent.parent.parent

# 主要テーブル一覧
MAIN_TABLES = [
    "races",
    "race_entries",
    "horses",
    "jockeys",
    "trainers",
    "owners",
    "breeders",
    "odds",
    "payouts",
]

# ゴースト検知対象テーブル
GHOST_TABLES = ["horses", "jockeys", "trainers", "owners", "breeders"]


def get_engine() -> Engine:
    """DBエンジンを取得."""
    return create_engine_from_env()


def get_record_counts(engine: Engine | None = None) -> dict[str, int]:
    """主要テーブルのレコード数を取得.

    Returns:
        テーブル名をキー、レコード数を値とする辞書
    """
    if engine is None:
        engine = get_engine()

    counts: dict[str, int] = {}
    try:
        with engine.connect() as conn:
            for table in MAIN_TABLES:
                result = conn.execute(
                    text(f"SELECT COUNT(*) FROM {table}")  # noqa: S608
                )
                row = result.fetchone()
                counts[table] = row[0] if row else 0
    except Exception as e:
        logger.exception("レコード数取得エラー: %s", e)
        # エラー時は空の辞書を返す
        return {}
    finally:
        engine.dispose()

    return counts


def get_ghost_counts(engine: Engine | None = None) -> dict[str, int]:
    """残留ゴースト（7日以上is_stub=TRUE）の件数を取得.

    Returns:
        テーブル名をキー、ゴースト件数を値とする辞書
    """
    if engine is None:
        engine = get_engine()

    counts: dict[str, int] = {}
    try:
        with engine.connect() as conn:
            for table in GHOST_TABLES:
                result = conn.execute(
                    text(
                        f"""
                        SELECT COUNT(*) FROM {table}
                        WHERE is_stub = TRUE
                        AND created_at < NOW() - INTERVAL '7 days'
                        """  # noqa: S608
                    )
                )
                row = result.fetchone()
                counts[table] = row[0] if row else 0
    except Exception as e:
        logger.exception("ゴースト件数取得エラー: %s", e)
        return {}
    finally:
        engine.dispose()

    return counts


def get_db_health(engine: Engine | None = None) -> dict[str, Any]:
    """DBヘルス情報を取得.

    Returns:
        接続状態、テーブルサイズ等の情報
    """
    if engine is None:
        engine = get_engine()

    health: dict[str, Any] = {
        "connected": False,
        "table_sizes": [],
        "total_size": "N/A",
    }

    try:
        with engine.connect() as conn:
            health["connected"] = True

            # テーブルサイズTop10
            result = conn.execute(
                text(
                    """
                    SELECT
                        relname AS table_name,
                        pg_size_pretty(pg_total_relation_size(c.oid)) AS total_size,
                        pg_total_relation_size(c.oid) AS size_bytes
                    FROM pg_class c
                    JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.nspname = 'public'
                    AND c.relkind = 'r'
                    ORDER BY pg_total_relation_size(c.oid) DESC
                    LIMIT 10
                    """
                )
            )
            health["table_sizes"] = [
                {"table": row[0], "size": row[1]} for row in result.fetchall()
            ]

            # DB全体サイズ
            result = conn.execute(
                text("SELECT pg_size_pretty(pg_database_size(current_database()))")
            )
            row = result.fetchone()
            health["total_size"] = row[0] if row else "N/A"

    except Exception as e:
        logger.exception("DBヘルス取得エラー: %s", e)
    finally:
        engine.dispose()

    return health


def get_load_progress() -> dict[str, Any]:
    """load_progress.jsonの内容を取得.

    Returns:
        進捗情報の辞書。ファイルがない場合は空の辞書。
    """
    progress_path = _PROJECT_ROOT / "logs" / "load_progress.json"

    if not progress_path.exists():
        return {}

    try:
        with open(progress_path, encoding="utf-8") as f:
            data = json.load(f)
        return data
    except Exception as e:
        logger.exception("load_progress.json読み込みエラー: %s", e)
        return {}


def get_latest_run() -> dict[str, Any] | None:
    """最新のload-data実行情報を取得.

    Returns:
        最新の実行情報。なければNone。
    """
    progress = get_load_progress()
    runs = progress.get("runs", {})

    if not runs:
        return None

    # completed_atでソートして最新を取得
    latest_key = None
    latest_time = None

    for key, run in runs.items():
        completed_at = run.get("completed_at")
        if completed_at:
            try:
                dt = datetime.fromisoformat(completed_at)
                if latest_time is None or dt > latest_time:
                    latest_time = dt
                    latest_key = key
            except ValueError:
                pass

    if latest_key:
        return {"key": latest_key, **runs[latest_key]}
    return None
