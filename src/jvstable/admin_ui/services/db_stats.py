"""DB統計取得サービス."""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError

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

# シングルトンエンジン（コネクションプール共有）
_engine: Engine | None = None


def get_engine() -> Engine:
    """DBエンジンを取得（シングルトン）."""
    global _engine
    if _engine is None:
        _engine = create_engine_from_env()
    return _engine


def check_db_connection(engine: Engine | None = None) -> bool:
    """DB接続可否を軽量にチェックする.

    ``SELECT 1`` のみ実行するため、ポーリング向けである。
    """
    if engine is None:
        engine = get_engine()
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        logger.warning("DB接続チェック失敗")
        return False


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
    except OperationalError:
        logger.warning("レコード数取得エラー: DB接続不可")
        return {}
    except Exception as e:
        logger.exception("レコード数取得エラー: %s", e)
        return {}

    return counts


def get_all_table_stats(engine: Engine | None = None) -> list[dict[str, Any]]:
    """すべてのテーブルの詳細統計を取得.

    パーティションテーブルは親子関係を含めて返す。
    親テーブルの統計値には子パーティションの合計が反映される。

    Returns:
        テーブル統計のリスト。各要素は以下のキーを持つ:
        - table_name: テーブル名
        - row_count: 推定行数（親テーブルは子の合計）
        - column_count: カラム数
        - table_size: テーブルサイズ（人間が読みやすい形式）
        - table_size_bytes: テーブルサイズ（バイト。親は pg_total_relation_size で子を含む）
        - dead_tuples: デッドタプル数（親テーブルは子の合計）
        - seq_scan: シーケンススキャン回数（親テーブルは子の合計）
        - idx_scan: インデックススキャン回数（親テーブルは子の合計）
        - n_tup_ins: 挿入行数・累積（親テーブルは子の合計）
        - last_analyze: 最終ANALYZE日時（親テーブルは子の中で最新）
        - last_vacuum: 最終VACUUM日時（親テーブルは子の中で最新）
        - is_partitioned: パーティション親テーブルか
        - parent_table_name: 親テーブル名（子パーティションのみ、それ以外は None）
        - children: 子テーブルのリスト（親テーブルのみ、それ以外は空リスト）
    """
    if engine is None:
        engine = get_engine()

    results: list[dict[str, Any]] = []
    try:
        with engine.connect() as conn:
            result = conn.execute(
                text(
                    """
                    WITH base_tables AS (
                        SELECT
                            c.oid,
                            c.relname,
                            c.reltuples::bigint AS row_count,
                            c.relkind = 'p' AS is_partitioned,
                            pg_total_relation_size(c.oid) AS size_bytes
                        FROM pg_class c
                        JOIN pg_namespace n ON n.oid = c.relnamespace
                        WHERE n.nspname = 'public'
                        AND c.relkind IN ('r', 'p')
                    ),
                    column_counts AS (
                        SELECT attrelid, COUNT(*) AS cnt
                        FROM pg_attribute
                        WHERE attnum > 0 AND NOT attisdropped
                        GROUP BY attrelid
                    )
                    SELECT
                        t.relname AS table_name,
                        t.row_count,
                        COALESCE(cc.cnt, 0) AS column_count,
                        pg_size_pretty(t.size_bytes) AS table_size,
                        t.size_bytes AS table_size_bytes,
                        COALESCE(s.n_dead_tup, 0) AS dead_tuples,
                        COALESCE(s.seq_scan, 0) AS seq_scan,
                        COALESCE(s.idx_scan, 0) AS idx_scan,
                        COALESCE(s.n_tup_ins, 0) AS n_tup_ins,
                        s.last_analyze,
                        s.last_autovacuum AS last_vacuum,
                        t.is_partitioned,
                        parent_c.relname AS parent_table_name
                    FROM base_tables t
                    LEFT JOIN pg_stat_user_tables s ON s.relid = t.oid
                    LEFT JOIN column_counts cc ON cc.attrelid = t.oid
                    LEFT JOIN pg_inherits inh ON inh.inhrelid = t.oid
                    LEFT JOIN pg_class parent_c ON parent_c.oid = inh.inhparent
                    ORDER BY t.size_bytes DESC
                    """
                )
            )

            for row in result.fetchall():
                results.append(
                    {
                        "table_name": row[0],
                        "row_count": max(0, row[1]) if row[1] else 0,
                        "column_count": row[2] or 0,
                        "table_size": row[3],
                        "table_size_bytes": row[4] or 0,
                        "dead_tuples": row[5] or 0,
                        "seq_scan": row[6] or 0,
                        "idx_scan": row[7] or 0,
                        "n_tup_ins": row[8] or 0,
                        "last_analyze": (row[9].isoformat() if row[9] else None),
                        "last_vacuum": (row[10].isoformat() if row[10] else None),
                        "is_partitioned": row[11],
                        "parent_table_name": row[12],
                        "children": [],
                    }
                )

    except OperationalError:
        logger.warning("テーブル統計取得エラー: DB接続不可")
        return []
    except Exception as e:
        logger.exception("テーブル統計取得エラー: %s", e)
        return []

    return _group_partition_tables(results)


def _pretty_size(size_bytes: int) -> str:
    """バイト数を人間が読みやすい形式に変換する."""
    if size_bytes < 1024:
        return f"{size_bytes} bytes"
    units = ["kB", "MB", "GB", "TB"]
    value = float(size_bytes)
    for unit in units:
        value /= 1024
        if value < 1024 or unit == units[-1]:
            # 10未満は小数1桁、それ以上は整数
            if value < 10:
                return f"{value:.1f} {unit}"
            return f"{int(value)} {unit}"
    return f"{size_bytes} bytes"


def _group_partition_tables(
    tables: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """パーティション親テーブルに子テーブルをネストし、親の統計値を子の合計で上書きする.

    サイズ・行数・デッドタプル・スキャン回数・挿入数は子の合計に置換する。
    last_analyze / last_vacuum は子の中で最新の値を採用する。
    """
    parent_map: dict[str, dict[str, Any]] = {}
    top_level: list[dict[str, Any]] = []

    # 1. 親テーブルをマップに登録
    for t in tables:
        if t["is_partitioned"]:
            parent_map[t["table_name"]] = t

    # 2. 子テーブルを親に紐付け
    for t in tables:
        parent_name = t["parent_table_name"]
        if parent_name and parent_name in parent_map:
            parent_map[parent_name]["children"].append(t)
        elif not t["parent_table_name"]:
            top_level.append(t)
        else:
            # 親がマップにない場合（通常起こらない）はトップレベルに配置
            top_level.append(t)

    # 3. 親テーブルの統計値を子の合計で上書き
    for parent in parent_map.values():
        children = parent["children"]
        if children:
            parent["row_count"] = sum(c["row_count"] for c in children)
            parent["table_size_bytes"] = sum(c["table_size_bytes"] for c in children)
            parent["table_size"] = _pretty_size(parent["table_size_bytes"])
            parent["dead_tuples"] = sum(c["dead_tuples"] for c in children)
            parent["seq_scan"] = sum(c["seq_scan"] for c in children)
            parent["idx_scan"] = sum(c["idx_scan"] for c in children)
            parent["n_tup_ins"] = sum(c["n_tup_ins"] for c in children)

            # last_analyze / last_vacuum は子の中で最新
            analyzes = [c["last_analyze"] for c in children if c["last_analyze"]]
            parent["last_analyze"] = max(analyzes) if analyzes else None
            vacuums = [c["last_vacuum"] for c in children if c["last_vacuum"]]
            parent["last_vacuum"] = max(vacuums) if vacuums else None

            # 子をサイズ降順でソート
            parent["children"].sort(key=lambda c: c["table_size_bytes"], reverse=True)

    # サイズ降順でソート
    top_level.sort(key=lambda t: t["table_size_bytes"], reverse=True)
    return top_level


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
            # 1つのクエリで全サマリを取得（最適化版）
            # パーティション子テーブルを除外してレコード数の二重カウントを防ぐ
            result = conn.execute(
                text(
                    """
                    WITH all_tables AS (
                        SELECT
                            c.oid,
                            c.relname,
                            c.reltuples,
                            c.relkind,
                            pg_total_relation_size(c.oid) AS size_bytes,
                            EXISTS (
                                SELECT 1 FROM pg_inherits i WHERE i.inhrelid = c.oid
                            ) AS is_partition_child
                        FROM pg_class c
                        JOIN pg_namespace n ON n.oid = c.relnamespace
                        WHERE n.nspname = 'public'
                        AND c.relkind IN ('r', 'p')
                    ),
                    -- レコード数はパーティション子を除外（親のreltuplesに含まれるため）
                    non_partition_tables AS (
                        SELECT * FROM all_tables WHERE NOT is_partition_child
                    ),
                    largest AS (
                        SELECT relname, size_bytes
                        FROM non_partition_tables
                        ORDER BY size_bytes DESC
                        LIMIT 1
                    )
                    SELECT
                        (SELECT COUNT(*) FROM non_partition_tables) AS table_count,
                        (SELECT SUM(GREATEST(reltuples, 0))::bigint
                         FROM non_partition_tables) AS total_rows,
                        (SELECT COUNT(*) FROM information_schema.columns
                         WHERE table_schema = 'public') AS column_count,
                        (SELECT COUNT(*) FROM pg_indexes
                         WHERE schemaname = 'public') AS index_count,
                        pg_size_pretty(pg_database_size(current_database())) AS db_size,
                        (SELECT relname FROM largest) AS largest_table,
                        (SELECT pg_size_pretty(size_bytes) FROM largest) AS largest_size
                    """
                )
            )
            row = result.fetchone()
            if row:
                summary["total_tables"] = row[0] or 0
                summary["total_rows"] = row[1] or 0
                summary["total_columns"] = row[2] or 0
                summary["total_indexes"] = row[3] or 0
                summary["total_size"] = row[4] or "N/A"
                summary["largest_table"] = row[5]
                summary["largest_table_size"] = row[6]

    except OperationalError:
        logger.warning("DBサマリ取得エラー: DB接続不可")
    except Exception as e:
        logger.exception("DBサマリ取得エラー: %s", e)

    return summary


def get_ghost_counts(engine: Engine | None = None) -> dict[str, int]:
    """残留ゴースト（7日以上is_stub=TRUE）の件数を取得.

    Returns:
        テーブル名をキー、ゴースト件数を値とする辞書
    """
    if engine is None:
        engine = get_engine()

    counts: dict[str, int] = {table: 0 for table in GHOST_TABLES}
    try:
        with engine.connect() as conn:
            # 1つのクエリで全テーブルのゴースト数を取得
            result = conn.execute(
                text(
                    """
                    SELECT 'horses' AS tbl, COUNT(*) FROM horses
                        WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '7 days'
                    UNION ALL
                    SELECT 'jockeys', COUNT(*) FROM jockeys
                        WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '7 days'
                    UNION ALL
                    SELECT 'trainers', COUNT(*) FROM trainers
                        WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '7 days'
                    UNION ALL
                    SELECT 'owners', COUNT(*) FROM owners
                        WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '7 days'
                    UNION ALL
                    SELECT 'breeders', COUNT(*) FROM breeders
                        WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '7 days'
                    """
                )
            )
            for row in result.fetchall():
                counts[row[0]] = row[1]
    except OperationalError:
        logger.warning("ゴースト件数取得エラー: DB接続不可")
        return {}
    except Exception as e:
        logger.exception("ゴースト件数取得エラー: %s", e)
        return {}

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

    except OperationalError:
        logger.warning("DBヘルス取得エラー: DB接続不可")
    except Exception as e:
        logger.exception("DBヘルス取得エラー: %s", e)

    return health


def _format_uptime(seconds: float) -> str:
    """秒数を「Xd Xh Xm」形式に変換する."""
    days = int(seconds // 86400)
    hours = int((seconds % 86400) // 3600)
    minutes = int((seconds % 3600) // 60)
    if days > 0:
        return f"{days}日 {hours}時間 {minutes}分"
    if hours > 0:
        return f"{hours}時間 {minutes}分"
    return f"{minutes}分"


def get_db_metrics(engine: Engine | None = None) -> dict[str, Any]:
    """DB健康状態メトリクスを包括的に取得する.

    3つの重要度レベルに分類された指標を返す:

    - **レベル1（緊急）**: 接続使用率、TXID Age、レプリケーション遅延
    - **レベル2（パフォーマンス）**: キャッシュヒット率、クエリ時間、
      長時間クエリ、デッドタプル率、ロック待ち
    - **レベル3（キャパシティ）**: TPS、一時ファイル、チェックポイント、
      インデックス使用率

    加えて、サマリ行（稼働時間、接続数、DBサイズ）と
    デッドタプルTOP5・最近のオートバキューム情報を含む。
    """
    if engine is None:
        engine = get_engine()

    metrics: dict[str, Any] = {
        "connected": False,
        # サマリ
        "uptime_text": None,
        "uptime_seconds": None,
        "db_size_bytes": None,
        "db_size_pretty": None,
        "current_connections": None,
        "max_connections": None,
        "connection_ratio": None,
        # レベル1 — 緊急
        "txid_age": None,
        "txid_age_pct": None,
        # レベル2 — パフォーマンス
        "cache_hit_ratio": None,
        "avg_query_duration_sec": None,
        "active_queries": None,
        "long_running_queries": None,
        "dead_tuple_ratio": None,
        "total_dead_tuples": None,
        "total_live_tuples": None,
        "lock_waits": None,
        # レベル3 — キャパシティ
        "tps": None,
        "xact_commit": None,
        "xact_rollback": None,
        "rollback_ratio": None,
        "temp_files": None,
        "temp_bytes_pretty": None,
        "checkpoints_timed": None,
        "checkpoints_req": None,
        "checkpoint_req_pct": None,
        "index_usage_ratio": None,
        "total_seq_scans": None,
        "total_idx_scans": None,
        # 補足情報
        "dead_tuple_top5": [],
        "recent_autovacuum": [],
    }

    try:
        with engine.connect() as conn:
            metrics["connected"] = True

            # ── Query 1: コア指標（スカラーサブクエリで一括取得） ──
            row = conn.execute(
                text("""
                    SELECT
                        EXTRACT(EPOCH FROM current_timestamp
                                - pg_postmaster_start_time()),
                        pg_database_size(current_database()),
                        pg_size_pretty(pg_database_size(current_database())),
                        (SELECT count(*) FROM pg_stat_activity),
                        current_setting('max_connections')::int,
                        (SELECT age(datfrozenxid) FROM pg_database
                         WHERE datname = current_database()),
                        (SELECT CASE
                            WHEN sum(heap_blks_hit) + sum(heap_blks_read) = 0
                            THEN 100
                            ELSE sum(heap_blks_hit)::numeric
                                 / (sum(heap_blks_hit) + sum(heap_blks_read))
                                 * 100
                            END
                         FROM pg_statio_user_tables),
                        (SELECT count(*) FROM pg_stat_activity
                         WHERE state = 'active'
                           AND query NOT LIKE 'autovacuum%%'
                           AND pid != pg_backend_pid()),
                        (SELECT count(*) FROM pg_stat_activity
                         WHERE state = 'active'
                           AND query_start < now() - interval '5 minutes'
                           AND query NOT LIKE 'autovacuum%%'
                           AND pid != pg_backend_pid()),
                        (SELECT count(*) FROM pg_stat_activity
                         WHERE wait_event_type = 'Lock'),
                        (SELECT COALESCE(
                            EXTRACT(EPOCH FROM avg(now() - query_start)), 0)
                         FROM pg_stat_activity
                         WHERE state = 'active'
                           AND query NOT LIKE 'autovacuum%%'
                           AND pid != pg_backend_pid()),
                        (SELECT COALESCE(
                            sum(n_dead_tup)::float
                            / NULLIF(sum(n_live_tup) + sum(n_dead_tup), 0)
                            * 100, 0)
                         FROM pg_stat_user_tables),
                        (SELECT COALESCE(sum(n_dead_tup), 0)
                         FROM pg_stat_user_tables),
                        (SELECT COALESCE(sum(n_live_tup), 0)
                         FROM pg_stat_user_tables),
                        (SELECT COALESCE(
                            sum(idx_scan)::float
                            / NULLIF(sum(idx_scan) + sum(seq_scan), 0)
                            * 100, 0)
                         FROM pg_stat_user_tables),
                        (SELECT COALESCE(sum(seq_scan), 0)
                         FROM pg_stat_user_tables),
                        (SELECT COALESCE(sum(idx_scan), 0)
                         FROM pg_stat_user_tables)
                """)
            ).fetchone()

            if row:
                uptime_sec = float(row[0]) if row[0] else 0
                metrics["uptime_seconds"] = uptime_sec
                metrics["uptime_text"] = _format_uptime(uptime_sec)
                metrics["db_size_bytes"] = row[1]
                metrics["db_size_pretty"] = row[2]
                cur_conn = row[3] or 0
                max_conn = row[4] or 1
                metrics["current_connections"] = cur_conn
                metrics["max_connections"] = max_conn
                metrics["connection_ratio"] = round(cur_conn / max_conn * 100, 1)
                txid_age = row[5] or 0
                metrics["txid_age"] = txid_age
                metrics["txid_age_pct"] = round(txid_age / 2_147_483_648 * 100, 2)
                metrics["cache_hit_ratio"] = (
                    round(float(row[6]), 2) if row[6] is not None else 100
                )
                metrics["active_queries"] = row[7] or 0
                metrics["long_running_queries"] = row[8] or 0
                metrics["lock_waits"] = row[9] or 0
                metrics["avg_query_duration_sec"] = (
                    round(float(row[10]), 3) if row[10] else 0
                )
                metrics["dead_tuple_ratio"] = round(float(row[11]), 2)
                metrics["total_dead_tuples"] = int(row[12])
                metrics["total_live_tuples"] = int(row[13])
                metrics["index_usage_ratio"] = round(float(row[14]), 1)
                metrics["total_seq_scans"] = int(row[15])
                metrics["total_idx_scans"] = int(row[16])

            # ── Query 2: pg_stat_database（TPS・一時ファイル） ──
            row = conn.execute(
                text("""
                    SELECT
                        xact_commit,
                        xact_rollback,
                        temp_files,
                        temp_bytes,
                        pg_size_pretty(COALESCE(temp_bytes, 0)),
                        EXTRACT(EPOCH FROM now() - stats_reset)
                    FROM pg_stat_database
                    WHERE datname = current_database()
                """)
            ).fetchone()

            if row:
                xact_commit = row[0] or 0
                xact_rollback = row[1] or 0
                metrics["xact_commit"] = xact_commit
                metrics["xact_rollback"] = xact_rollback
                total_xact = xact_commit + xact_rollback
                if total_xact > 0:
                    metrics["rollback_ratio"] = round(
                        xact_rollback / total_xact * 100, 2
                    )
                else:
                    metrics["rollback_ratio"] = 0
                metrics["temp_files"] = row[2] or 0
                metrics["temp_bytes_pretty"] = row[4]
                stats_seconds = float(row[5]) if row[5] else None
                elapsed = stats_seconds or (metrics["uptime_seconds"] or 1)
                if elapsed > 0:
                    metrics["tps"] = round(total_xact / elapsed, 1)

            # ── Query 3: チェックポイント（PG17+ は pg_stat_checkpointer） ──
            try:
                row = conn.execute(
                    text("""
                        SELECT num_timed, num_requested
                        FROM pg_stat_checkpointer
                    """)
                ).fetchone()
            except Exception:
                # PG16以前のフォールバック
                row = conn.execute(
                    text("""
                        SELECT checkpoints_timed, checkpoints_req
                        FROM pg_stat_bgwriter
                    """)
                ).fetchone()

            if row:
                timed = row[0] or 0
                requested = row[1] or 0
                metrics["checkpoints_timed"] = timed
                metrics["checkpoints_req"] = requested
                total_cp = timed + requested
                metrics["checkpoint_req_pct"] = (
                    round(requested / total_cp * 100, 1) if total_cp > 0 else 0
                )

            # ── Query 4: デッドタプル TOP5 ──
            rows = conn.execute(
                text("""
                    SELECT
                        relname,
                        n_dead_tup,
                        n_live_tup,
                        CASE WHEN n_live_tup + n_dead_tup = 0 THEN 0
                             ELSE round(
                                 n_dead_tup::numeric
                                 / (n_live_tup + n_dead_tup) * 100, 1)
                        END AS ratio
                    FROM pg_stat_user_tables
                    WHERE n_dead_tup > 0
                    ORDER BY n_dead_tup DESC
                    LIMIT 5
                """)
            ).fetchall()

            metrics["dead_tuple_top5"] = [
                {
                    "table": r[0],
                    "dead": r[1],
                    "live": r[2],
                    "ratio": float(r[3]),
                }
                for r in rows
            ]

            # ── Query 5: 最近のオートバキューム TOP5 ──
            rows = conn.execute(
                text("""
                    SELECT relname, last_autovacuum, autovacuum_count
                    FROM pg_stat_user_tables
                    WHERE last_autovacuum IS NOT NULL
                    ORDER BY last_autovacuum DESC
                    LIMIT 5
                """)
            ).fetchall()

            metrics["recent_autovacuum"] = [
                {
                    "table": r[0],
                    "last_run": r[1].isoformat() if r[1] else None,
                    "count": r[2] or 0,
                }
                for r in rows
            ]

    except OperationalError:
        logger.warning("DBメトリクス取得エラー: DB接続不可")
    except Exception as e:
        logger.exception("DBメトリクス取得エラー: %s", e)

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


def get_error_logs(
    engine: Engine | None = None,
    *,
    resolved: bool | None = False,
    severity: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """error_logs テーブルからレコードを取得する.

    Args:
        engine: SQLAlchemy エンジン（省略時はシングルトン）
        resolved: None=すべて, False=未解決のみ, True=解決済みのみ
        severity: 重要度でフィルタ（"ERROR", "WARNING", "INFO" 等）
        limit: 取得件数上限

    Returns:
        エラーログのリスト（新しい順）
    """
    if engine is None:
        engine = get_engine()

    conditions: list[str] = []
    params: dict[str, Any] = {"limit": limit}

    if resolved is False:
        conditions.append("resolved_at IS NULL")
    elif resolved is True:
        conditions.append("resolved_at IS NOT NULL")

    if severity:
        conditions.append("severity_level = :severity")
        params["severity"] = severity

    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    results: list[dict[str, Any]] = []
    try:
        with engine.connect() as conn:
            rows = conn.execute(
                text(f"""
                    SELECT id, process_name, error_type, severity_level,
                           error_message, source_table, source_record_id,
                           error_data, occurred_at, resolved_at
                    FROM error_logs
                    {where}
                    ORDER BY occurred_at DESC
                    LIMIT :limit
                """),  # noqa: S608
                params,
            ).fetchall()

            for row in rows:
                error_data = row[7]
                if isinstance(error_data, str):
                    try:
                        error_data = json.loads(error_data)
                    except (json.JSONDecodeError, TypeError):
                        pass

                results.append(
                    {
                        "id": row[0],
                        "process_name": row[1],
                        "error_type": row[2],
                        "severity_level": row[3],
                        "error_message": row[4],
                        "source_table": row[5],
                        "source_record_id": row[6],
                        "error_data": error_data,
                        "occurred_at": row[8].isoformat() if row[8] else None,
                        "resolved_at": row[9].isoformat() if row[9] else None,
                    }
                )
    except OperationalError:
        logger.warning("error_logs 取得エラー: DB接続不可")
    except Exception as e:
        logger.exception("error_logs 取得エラー: %s", e)

    return results


def get_error_logs_summary(engine: Engine | None = None) -> dict[str, int]:
    """error_logs の未解決件数サマリを取得する.

    Returns:
        {"total": N, "error": N, "warning": N}
    """
    if engine is None:
        engine = get_engine()

    summary: dict[str, int] = {"total": 0, "error": 0, "warning": 0}
    try:
        with engine.connect() as conn:
            rows = conn.execute(
                text("""
                    SELECT severity_level, COUNT(*)
                    FROM error_logs
                    WHERE resolved_at IS NULL
                    GROUP BY severity_level
                """)
            ).fetchall()

            for row in rows:
                level = (row[0] or "").upper()
                count = row[1]
                summary["total"] += count
                if level == "ERROR":
                    summary["error"] = count
                elif level == "WARNING":
                    summary["warning"] = count

    except OperationalError:
        logger.warning("error_logs サマリ取得エラー: DB接続不可")
    except Exception as e:
        logger.exception("error_logs サマリ取得エラー: %s", e)

    return summary


def resolve_error_log(error_id: int, engine: Engine | None = None) -> bool:
    """error_logs の指定レコードを解決済みにする.

    Args:
        error_id: エラーログID
        engine: SQLAlchemy エンジン

    Returns:
        更新成功なら True
    """
    if engine is None:
        engine = get_engine()

    try:
        with engine.begin() as conn:
            result = conn.execute(
                text("""
                    UPDATE error_logs
                    SET resolved_at = NOW()
                    WHERE id = :id AND resolved_at IS NULL
                """),
                {"id": error_id},
            )
            return result.rowcount > 0
    except OperationalError:
        logger.warning("error_logs 解決済み更新エラー: DB接続不可")
        return False
    except Exception as e:
        logger.exception("error_logs 解決済み更新エラー: %s", e)
        return False
