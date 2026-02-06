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


def get_all_table_stats(engine: Engine | None = None) -> list[dict[str, Any]]:
    """すべてのテーブルの詳細統計を取得.

    Returns:
        テーブル統計のリスト。各要素は以下のキーを持つ:
        - table_name: テーブル名
        - row_count: 推定行数（pg_classより高速取得）
        - column_count: カラム数
        - index_count: インデックス数
        - table_size: テーブルサイズ（人間が読みやすい形式）
        - table_size_bytes: テーブルサイズ（バイト）
        - last_analyze: 最終ANALYZE日時
        - last_vacuum: 最終VACUUM日時
        - is_partitioned: パーティションテーブルか
    """
    if engine is None:
        engine = get_engine()

    results: list[dict[str, Any]] = []
    try:
        with engine.connect() as conn:
            # すべてのテーブル情報を一括取得
            result = conn.execute(
                text(
                    """
                    SELECT
                        c.relname AS table_name,
                        c.reltuples::bigint AS row_count,
                        (SELECT COUNT(*) FROM information_schema.columns col
                         WHERE col.table_schema = 'public'
                         AND col.table_name = c.relname) AS column_count,
                        (SELECT COUNT(*) FROM pg_indexes idx
                         WHERE idx.schemaname = 'public'
                         AND idx.tablename = c.relname) AS index_count,
                        pg_size_pretty(pg_total_relation_size(c.oid)) AS table_size,
                        pg_total_relation_size(c.oid) AS table_size_bytes,
                        s.last_analyze,
                        s.last_autovacuum AS last_vacuum,
                        CASE WHEN c.relkind = 'p' THEN true ELSE false END AS is_partitioned
                    FROM pg_class c
                    JOIN pg_namespace n ON n.oid = c.relnamespace
                    LEFT JOIN pg_stat_user_tables s ON s.relid = c.oid
                    WHERE n.nspname = 'public'
                    AND c.relkind IN ('r', 'p')  -- 通常テーブルとパーティション親
                    ORDER BY pg_total_relation_size(c.oid) DESC
                    """
                )
            )

            for row in result.fetchall():
                results.append(
                    {
                        "table_name": row[0],
                        "row_count": max(0, row[1]) if row[1] else 0,
                        "column_count": row[2] or 0,
                        "index_count": row[3] or 0,
                        "table_size": row[4],
                        "table_size_bytes": row[5] or 0,
                        "last_analyze": (row[6].isoformat() if row[6] else None),
                        "last_vacuum": (row[7].isoformat() if row[7] else None),
                        "is_partitioned": row[8],
                    }
                )

    except Exception as e:
        logger.exception("テーブル統計取得エラー: %s", e)
        return []
    finally:
        engine.dispose()

    return results


def get_database_summary(engine: Engine | None = None) -> dict[str, Any]:
    """データベース全体のサマリ統計を取得.

    Returns:
        データベースサマリ情報:
        - total_tables: テーブル総数
        - total_rows: 推定行数合計
        - total_columns: カラム総数
        - total_indexes: インデックス総数
        - total_size: DB全体サイズ
        - largest_table: 最大テーブル名
        - largest_table_size: 最大テーブルサイズ
    """
    if engine is None:
        engine = get_engine()

    summary: dict[str, Any] = {
        "total_tables": 0,
        "total_rows": 0,
        "total_columns": 0,
        "total_indexes": 0,
        "total_size": "N/A",
        "largest_table": None,
        "largest_table_size": None,
    }

    try:
        with engine.connect() as conn:
            # テーブル数・推定行数・最大テーブル
            result = conn.execute(
                text(
                    """
                    SELECT
                        COUNT(*) AS table_count,
                        SUM(GREATEST(c.reltuples, 0))::bigint AS total_rows,
                        (SELECT relname FROM pg_class c2
                         JOIN pg_namespace n2 ON n2.oid = c2.relnamespace
                         WHERE n2.nspname = 'public' AND c2.relkind IN ('r', 'p')
                         ORDER BY pg_total_relation_size(c2.oid) DESC LIMIT 1
                        ) AS largest_table,
                        (SELECT pg_size_pretty(pg_total_relation_size(c2.oid))
                         FROM pg_class c2
                         JOIN pg_namespace n2 ON n2.oid = c2.relnamespace
                         WHERE n2.nspname = 'public' AND c2.relkind IN ('r', 'p')
                         ORDER BY pg_total_relation_size(c2.oid) DESC LIMIT 1
                        ) AS largest_table_size
                    FROM pg_class c
                    JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.nspname = 'public'
                    AND c.relkind IN ('r', 'p')
                    """
                )
            )
            row = result.fetchone()
            if row:
                summary["total_tables"] = row[0] or 0
                summary["total_rows"] = row[1] or 0
                summary["largest_table"] = row[2]
                summary["largest_table_size"] = row[3]

            # カラム総数
            result = conn.execute(
                text(
                    """
                    SELECT COUNT(*)
                    FROM information_schema.columns
                    WHERE table_schema = 'public'
                    """
                )
            )
            row = result.fetchone()
            summary["total_columns"] = row[0] if row else 0

            # インデックス総数
            result = conn.execute(
                text(
                    """
                    SELECT COUNT(*)
                    FROM pg_indexes
                    WHERE schemaname = 'public'
                    """
                )
            )
            row = result.fetchone()
            summary["total_indexes"] = row[0] if row else 0

            # DB全体サイズ
            result = conn.execute(
                text("SELECT pg_size_pretty(pg_database_size(current_database()))")
            )
            row = result.fetchone()
            summary["total_size"] = row[0] if row else "N/A"

    except Exception as e:
        logger.exception("DBサマリ取得エラー: %s", e)
    finally:
        engine.dispose()

    return summary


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


def get_db_metrics(engine: Engine | None = None) -> dict[str, Any]:
    """DBパフォーマンスメトリクスを取得.

    Returns:
        キャッシュヒット率、接続率、平均クエリ時間、デッドタプル率などの情報
    """
    if engine is None:
        engine = get_engine()

    metrics: dict[str, Any] = {
        "cache_hit_ratio": None,
        "connection_ratio": None,
        "current_connections": None,
        "max_connections": None,
        "avg_query_duration_sec": None,
        "active_queries": None,
        "dead_tuple_ratio": None,
        "total_dead_tuples": None,
        "total_live_tuples": None,
    }

    try:
        with engine.connect() as conn:
            # 1. キャッシュヒット率（pg_statio_user_tables）
            result = conn.execute(
                text(
                    """
                    SELECT
                        CASE WHEN sum(heap_blks_hit) + sum(heap_blks_read) = 0 THEN 100
                        ELSE sum(heap_blks_hit)::numeric /
                             (sum(heap_blks_hit) + sum(heap_blks_read)) * 100
                        END
                    FROM pg_statio_user_tables
                    """
                )
            )
            row = result.fetchone()
            metrics["cache_hit_ratio"] = (
                round(float(row[0]), 2) if row and row[0] is not None else 100
            )

            # 2. 接続率
            result = conn.execute(
                text(
                    """
                    SELECT
                        count(*)::float / current_setting('max_connections')::float * 100,
                        count(*),
                        current_setting('max_connections')::int
                    FROM pg_stat_activity
                    """
                )
            )
            row = result.fetchone()
            if row:
                metrics["connection_ratio"] = round(row[0], 2)
                metrics["current_connections"] = row[1]
                metrics["max_connections"] = row[2]

            # 3. 平均クエリ時間（アクティブなクエリのみ、autovacuum除外）
            result = conn.execute(
                text(
                    """
                    SELECT
                        COALESCE(EXTRACT(EPOCH FROM avg(now() - query_start)), 0),
                        count(*)
                    FROM pg_stat_activity
                    WHERE state = 'active'
                        AND query NOT LIKE 'autovacuum%'
                        AND pid != pg_backend_pid()
                    """
                )
            )
            row = result.fetchone()
            if row:
                metrics["avg_query_duration_sec"] = round(row[0], 3)
                metrics["active_queries"] = row[1]

            # 4. デッドタプル率
            result = conn.execute(
                text(
                    """
                    SELECT
                        sum(n_dead_tup)::float /
                            (sum(n_live_tup) + sum(n_dead_tup) + 1) * 100,
                        sum(n_dead_tup),
                        sum(n_live_tup)
                    FROM pg_stat_user_tables
                    """
                )
            )
            row = result.fetchone()
            if row:
                metrics["dead_tuple_ratio"] = (
                    round(row[0], 2) if row[0] is not None else 0
                )
                metrics["total_dead_tuples"] = row[1] or 0
                metrics["total_live_tuples"] = row[2] or 0

    except Exception as e:
        logger.exception("DBメトリクス取得エラー: %s", e)
    finally:
        engine.dispose()

    return metrics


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
