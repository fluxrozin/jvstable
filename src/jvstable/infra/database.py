"""PostgreSQLデータベース接続とスキーマ管理モジュール."""

from __future__ import annotations

import logging
import os
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pg8000
from dotenv import load_dotenv
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Connection, Engine, make_url

# プロジェクトルートの.envファイルを読み込む
_project_root = Path(__file__).parent.parent.parent.parent
load_dotenv(dotenv_path=_project_root / ".env")

# 既定のスキーマファイル（Phase 1 設計書 DDL）
_DEFAULT_SCHEMA_PATH = _project_root / "schemas" / "init.sql"

# code_masters シード（ON CONFLICT で冪等）
_CODE_MASTERS_SEED_PATH = _project_root / "schemas" / "seeds" / "code_masters.sql"

logger = logging.getLogger(__name__)


def get_db_connection_string(
    host: str,
    port: int,
    database: str,
    user: str,
    password: str,
) -> str:
    """データベース接続文字列を生成（pg8000ドライバーを使用）."""
    return f"postgresql+pg8000://{user}:{password}@{host}:{port}/{database}"


def _set_timezone_asia_tokyo(dbapi_connection: Any, connection_record: Any) -> None:
    """プールで新規接続が作成されたときにセッションのタイムゾーンを JST に設定する（02-architecture タイムゾーン方針）。pg8000 は connect() の options 引数に対応していないため、接続後に SET で指定する。JVSTABLE_TZ_JST=0 のときはスキップ（結合テスト等で無効化可能）。"""
    if os.getenv("JVSTABLE_TZ_JST", "1").strip() == "0":
        return
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("SET timezone = 'Asia/Tokyo'")
    finally:
        cursor.close()


def create_engine_from_env(database: str | None = None) -> Engine:
    """環境変数からデータベースエンジンを作成.

    接続ごとにセッションの timezone を Asia/Tokyo（JST）に設定する（02-architecture に準拠）。

    Args:
        database: 省略時は DB_NAME を使用。
    """
    host = os.getenv("DB_HOST", "localhost")
    port = int(os.getenv("DB_PORT", "5432"))
    db_name = database if database is not None else os.getenv("DB_NAME", "jvstable_db")
    user = os.getenv("DB_USER", "myuser")
    password = os.getenv("DB_PASSWORD", "mypassword")

    connection_string = get_db_connection_string(
        host=host,
        port=port,
        database=db_name,
        user=user,
        password=password,
    )
    # pg8000 は connect() の options 引数に対応していない。URL に ?options= が
    # 含まれる（例: パスワードに & や ? が含まれる場合の誤解釈）と kwargs に
    # 渡りエラーになるため、options を除去してから create_engine する。
    url = make_url(connection_string)
    if url.query and "options" in url.query:
        q = dict(url.query)
        del q["options"]
        url = url.set(query=q)
        connection_string = str(url)
    engine = create_engine(connection_string, echo=False)
    event.listen(engine.pool, "connect", _set_timezone_asia_tokyo)
    return engine


def get_test_database_name() -> str:
    """結合テスト用の DB 名を返す（本番用 DB 名 + _test）."""
    db_name = os.getenv("DB_NAME", "jvstable_db")
    return f"{db_name}_test"


def create_engine_from_env_for_test() -> Engine:
    """結合テスト用のデータベースエンジンを作成.

    本番・開発用 DB 名（DB_NAME）に _test を付けた DB に接続する（例: jvstable_db_test）。
    """
    return create_engine_from_env(database=get_test_database_name())


def create_test_database() -> None:
    """結合テスト用の DB を自動作成する.

    postgres に接続し、既存なら DROP してから CREATE する。
    テスト実行前に conftest から呼ぶ。
    """
    host = os.getenv("DB_HOST", "localhost")
    port = int(os.getenv("DB_PORT", "5432"))
    user = os.getenv("DB_USER", "myuser")
    password = os.getenv("DB_PASSWORD", "mypassword")
    test_db = get_test_database_name()
    engine = create_engine(
        get_db_connection_string(host, port, "postgres", user, password),
        echo=False,
    )
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS {_quote_ident(test_db)}"))
        conn.execute(text(f"CREATE DATABASE {_quote_ident(test_db)}"))
    engine.dispose()


def drop_test_database() -> None:
    """結合テスト用の DB を自動削除する.

    postgres に接続し、テスト用 DB を DROP する。
    テスト終了後に conftest から呼ぶ（エンジンは事前に dispose すること）。
    """
    host = os.getenv("DB_HOST", "localhost")
    port = int(os.getenv("DB_PORT", "5432"))
    user = os.getenv("DB_USER", "myuser")
    password = os.getenv("DB_PASSWORD", "mypassword")
    test_db = get_test_database_name()
    engine = create_engine(
        get_db_connection_string(host, port, "postgres", user, password),
        echo=False,
    )
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS {_quote_ident(test_db)}"))
    engine.dispose()


def _quote_ident(name: str) -> str:
    """PostgreSQL の識別子をエスケープする（予約語・大文字・二重引用符対策）."""
    escaped = name.replace('"', '""')
    return f'"{escaped}"'


def get_pg8000_connection(
    host: str,
    port: int,
    database: str,
    user: str,
    password: str,
) -> Any:  # pg8000.Connection
    """pg8000接続を取得."""
    return pg8000.connect(
        host=host,
        port=port,
        database=database,
        user=user,
        password=password,
    )


def _get_public_relations_by_kind(conn: Connection, relkind: str) -> list[str]:
    """public 内の指定 relkind のリレーション名一覧を返す。

    relkind: 'r'=通常テーブル, 'v'=ビュー, 'm'=マテリアライズドビュー
    通常テーブルの場合はパーティション子を除く（親のみ）。
    """
    kind_filter = (
        "AND NOT EXISTS (SELECT 1 FROM pg_inherits i WHERE i.inhrelid = c.oid)"
        if relkind == "r"
        else ""
    )
    result = conn.execute(
        text(
            f"""
        SELECT c.relname
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind = :relkind
        {kind_filter}
        ORDER BY c.relname
        """
        ),
        {"relkind": relkind},
    )
    return [row[0] for row in result]


def _get_public_base_tables(conn: Connection) -> list[str]:
    """DB に存在する public 内の全ベーステーブル名を返す（定義リストに依存せず pg_class から取得。パーティション子は除く）。"""
    return _get_public_relations_by_kind(conn, "r")


def _get_public_materialized_views(conn: Connection) -> list[str]:
    """public 内のマテリアライズドビュー名一覧を返す。"""
    return _get_public_relations_by_kind(conn, "m")


def _get_public_views(conn: Connection) -> list[str]:
    """public 内のビュー名一覧を返す。"""
    return _get_public_relations_by_kind(conn, "v")


def _drop_public_schema_objects(conn: Connection) -> None:
    """public スキーマ内のテーブル・ビュー・マテリアライズドビューをすべて DROP する。

    カラム名・テーブル名変更時に古いオブジェクトが残らないよう、init.sql に依存せず
    DB に存在するオブジェクトをすべて削除する。順序: MV → VIEW → TABLE（依存関係を考慮）。
    """
    for name in _get_public_materialized_views(conn):
        conn.execute(
            text(f"DROP MATERIALIZED VIEW IF EXISTS {_quote_ident(name)} CASCADE")
        )
    for name in _get_public_views(conn):
        conn.execute(text(f"DROP VIEW IF EXISTS {_quote_ident(name)} CASCADE"))
    for name in _get_public_base_tables(conn):
        conn.execute(text(f"DROP TABLE IF EXISTS {_quote_ident(name)} CASCADE"))


def init_database_schema(
    engine: Engine,
    schema_path: Path | str | None = None,
    *,
    reset_data: bool = True,
) -> None:
    """データベーススキーマを初期化する。

    指定した SQL ファイルを読み込み、その内容を実行する。
    パス未指定の場合は schemas/init.sql を使用する。

    Args:
        engine: SQLAlchemy エンジン
        schema_path: DDL ファイルのパス。None の場合は既定の init.sql を使用
        reset_data: True のとき public 内のマテリアライズドビュー・ビュー・テーブルをすべて DROP してから init.sql を再実行する（定義リストに依存せず、DB に存在するオブジェクトを削除するため、カラム名・テーブル名変更後も古いオブジェクトは残らない）。False のときは DROP せず CREATE TABLE IF NOT EXISTS のみで既存データを残す。
    """
    path = Path(schema_path) if schema_path is not None else _DEFAULT_SCHEMA_PATH
    if not path.is_absolute():
        path = _project_root / path
    if not path.exists():
        raise FileNotFoundError(f"スキーマファイルが見つかりません: {path}")

    schema_sql = path.read_text(encoding="utf-8")

    with engine.begin() as conn:
        if reset_data:
            _drop_public_schema_objects(conn)
        conn.execute(text(schema_sql))


def seed_code_masters(
    engine: Engine,
    seed_path: Path | str | None = None,
) -> None:
    """code_masters テーブルにシードデータを投入する。

    正本: docs/database/code-reference.md, schemas/seeds/code_masters.sql
    ON CONFLICT で冪等のため、繰り返し実行可能。

    Args:
        engine: SQLAlchemy エンジン
        seed_path: シード SQL ファイルのパス。None の場合は既定の code_masters.sql を使用
    """
    path = Path(seed_path) if seed_path is not None else _CODE_MASTERS_SEED_PATH
    if not path.is_absolute():
        path = _project_root / path
    if not path.exists():
        raise FileNotFoundError(f"code_masters シードファイルが見つかりません: {path}")

    seed_sql = path.read_text(encoding="utf-8")
    with engine.begin() as conn:
        conn.execute(text(seed_sql))


def get_max_race_date(conn: Connection) -> date | None:
    """races テーブルの date の最大値を返す。1件もない場合は None。"""
    row = conn.execute(text("SELECT MAX(date) FROM races")).fetchone()
    if row is None or row[0] is None:
        return None
    val = row[0]
    return val if isinstance(val, date) else date.fromisoformat(str(val))


def get_etl_watermark(conn: Connection, phase: str) -> datetime | None:
    """etl_watermarks の指定 phase の last_fetched_at を返す。行がなければ None。"""
    row = conn.execute(
        text("SELECT last_fetched_at FROM etl_watermarks WHERE phase = :phase"),
        {"phase": phase},
    ).fetchone()
    if row is None or row[0] is None:
        return None
    return row[0]


def set_etl_watermark(
    conn: Connection,
    phase: str,
    last_fetched_at: datetime,
) -> None:
    """etl_watermarks の指定 phase の last_fetched_at を UPSERT する。"""
    conn.execute(
        text(
            """
            INSERT INTO etl_watermarks (phase, last_fetched_at, updated_at)
            VALUES (:phase, :last_fetched_at, CURRENT_TIMESTAMP)
            ON CONFLICT (phase) DO UPDATE SET
                last_fetched_at = EXCLUDED.last_fetched_at,
                updated_at = CURRENT_TIMESTAMP
            """
        ),
        {"phase": phase, "last_fetched_at": last_fetched_at},
    )


def run_sql_file(
    engine: Engine,
    file_path: Path | str,
) -> None:
    """指定した SQL ファイルの内容をそのまま実行する。

    ビュー・マテリアライズドビュー・インデックスなど、DROP せずに定義を適用する用途で使用する。
    psql -f の代替として、Python のみで SQL を投入したいときに利用する。

    Args:
        engine: SQLAlchemy エンジン
        file_path: 実行する SQL ファイルのパス（schemas/views.sql や schemas/indexes.sql など）
    """
    path = Path(file_path)
    if not path.is_absolute():
        path = _project_root / path
    if not path.exists():
        raise FileNotFoundError(f"SQL ファイルが見つかりません: {path}")

    sql = path.read_text(encoding="utf-8")
    with engine.begin() as conn:
        conn.execute(text(sql))


# refresh_pedigree_closure プロシージャを init.sql から抽出するためのマーカー
_PEDIGREE_PROC_START = "CREATE OR REPLACE PROCEDURE refresh_pedigree_closure()"
_PEDIGREE_PROC_END = "$$;"


def _apply_pedigree_closure_procedure(conn: Connection) -> None:
    """init.sql に定義された refresh_pedigree_closure プロシージャを DB に適用する。

    既存 DB でプロシージャが古い場合に、CALL の前に最新定義で上書きする。
    """
    init_sql = _DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8")
    start = init_sql.find(_PEDIGREE_PROC_START)
    if start == -1:
        raise ValueError(
            "init.sql に refresh_pedigree_closure プロシージャが見つかりません"
        )
    as_dollar = init_sql.find("AS $$", start)
    if as_dollar == -1:
        raise ValueError(
            "init.sql の refresh_pedigree_closure プロシージャ内に AS $$ が見つかりません"
        )
    end = init_sql.find(_PEDIGREE_PROC_END, as_dollar)
    if end == -1:
        raise ValueError(
            "init.sql の refresh_pedigree_closure プロシージャの終端 $$; が見つかりません"
        )
    procedure_sql = init_sql[start : end + len(_PEDIGREE_PROC_END)]
    conn.execute(text(procedure_sql))


def refresh_pedigree_closure(engine: Engine) -> None:
    """pedigree_closure テーブルを再構築する。

    まず init.sql に定義された refresh_pedigree_closure() プロシージャを
    DB に適用（CREATE OR REPLACE）し、続けて CALL で 5 代までの祖先-子孫関係を
    TRUNCATE → INSERT で一括投入する。既存 DB でプロシージャが古い場合も
    常に最新定義で上書きしてから実行する。

    Args:
        engine: SQLAlchemy エンジン
    """
    logger.info("pedigree_closure を再構築しています...")
    started = time.monotonic()
    with engine.begin() as conn:
        _apply_pedigree_closure_procedure(conn)
        conn.execute(text("CALL refresh_pedigree_closure()"))
    elapsed = time.monotonic() - started
    from jvstable.orchestration.metrics import format_elapsed

    logger.info(
        "pedigree_closure の再構築が完了しました（所要時間: %s）",
        format_elapsed(elapsed),
    )


def refresh_all_statistics(engine: Engine) -> None:
    """統計マテリアライズドビューを一括更新する。

    views.sql で定義された refresh_all_statistics() プロシージャを呼び出し、
    mv_horse_statistics, mv_jockey_statistics 等のマテリアライズドビューを
    REFRESH MATERIALIZED VIEW CONCURRENTLY で更新する。load-data や日次バッチ後に実行する。

    Args:
        engine: SQLAlchemy エンジン
    """
    with engine.begin() as conn:
        conn.execute(text("CALL refresh_all_statistics()"))
