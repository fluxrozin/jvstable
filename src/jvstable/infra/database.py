"""PostgreSQLデータベース接続とスキーマ管理モジュール."""

from __future__ import annotations

import logging
import os
import threading
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Connection, Engine

_project_root = Path(__file__).parent.parent.parent.parent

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
    """データベース接続文字列を生成（psycopg2 ドライバーを使用）."""
    return f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{database}"


def _set_timezone_asia_tokyo(dbapi_connection: Any, connection_record: Any) -> None:
    """プールで新規接続が作成されたときにセッションのタイムゾーンを JST に設定する（02-architecture タイムゾーン方針）。接続後に SET で指定する。JVSTABLE_TZ_JST=0 のときはスキップ（結合テスト等で無効化可能）。"""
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
    engine = create_engine(
        connection_string,
        echo=False,
        # --- 接続の健全性・タイムアウト設定（NAS 等のリモート DB 向け） ---
        # プールから取り出す前に SELECT 1 で接続の生存を確認する。
        # stale 接続を検出した場合は破棄して新規接続を作成する。
        pool_pre_ping=True,
        # 30 分を超えた接続は破棄して再接続する（NAS のスリープ等で切断されるのを防止）。
        pool_recycle=1800,
        # --- libpq TCP keepalive 設定 ---
        # connect_timeout: 接続確立のタイムアウト（秒）。クエリには影響しない。
        # keepalives: TCP keepalive を有効にする (1=有効)。
        # keepalives_idle: 最後のデータ送受信から keepalive プローブ開始までの秒数。
        # keepalives_interval: keepalive プローブの送信間隔（秒）。
        # keepalives_count: 応答なしと判断するまでのプローブ回数。
        # → ネットワーク障害時、約 90秒（60 + 10×3）で接続断を検出する。
        #   クエリ自体にはタイムアウトを設けないため、大量バッチ操作に影響しない。
        connect_args={
            "connect_timeout": 10,
            "keepalives": 1,
            "keepalives_idle": 60,
            "keepalives_interval": 10,
            "keepalives_count": 3,
        },
    )
    event.listen(engine.pool, "connect", _set_timezone_asia_tokyo)
    return engine


def get_test_database_name(suffix: str = "") -> str:
    """結合テスト用の DB 名を返す（本番用 DB 名 + _test + suffix）.

    Args:
        suffix: xdist ワーカー ID 等の追加サフィックス。
            空文字の場合は ``{DB_NAME}_test``、
            値がある場合は ``{DB_NAME}_test_{suffix}`` となる。
    """
    db_name = os.getenv("DB_NAME", "jvstable_db")
    base = f"{db_name}_test"
    return f"{base}_{suffix}" if suffix else base


def create_engine_from_env_for_test(suffix: str = "") -> Engine:
    """結合テスト用のデータベースエンジンを作成.

    本番・開発用 DB 名（DB_NAME）に _test（+ suffix）を付けた DB に接続する。

    Args:
        suffix: xdist ワーカー ID 等の追加サフィックス。
    """
    return create_engine_from_env(database=get_test_database_name(suffix))


def _terminate_db_connections(conn: Connection, db_name: str) -> None:
    """指定 DB への既存接続を強制切断する.

    ``DROP DATABASE`` はアクティブ接続があると失敗するため、
    事前に ``pg_terminate_backend`` で切断する。
    """
    conn.execute(
        text(
            "SELECT pg_terminate_backend(pid) "
            "FROM pg_stat_activity "
            "WHERE datname = :db AND pid <> pg_backend_pid()"
        ),
        {"db": db_name},
    )


def create_test_database(suffix: str = "") -> None:
    """結合テスト用の DB を自動作成する.

    postgres に接続し、既存なら DROP してから CREATE する。
    テスト実行前に conftest から呼ぶ。

    Args:
        suffix: xdist ワーカー ID 等の追加サフィックス。
    """
    host = os.getenv("DB_HOST", "localhost")
    port = int(os.getenv("DB_PORT", "5432"))
    user = os.getenv("DB_USER", "myuser")
    password = os.getenv("DB_PASSWORD", "mypassword")
    test_db = get_test_database_name(suffix)
    engine = create_engine(
        get_db_connection_string(host, port, "postgres", user, password),
        echo=False,
    )
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        _terminate_db_connections(conn, test_db)
        conn.execute(text(f"DROP DATABASE IF EXISTS {_quote_ident(test_db)}"))
        conn.execute(text(f"CREATE DATABASE {_quote_ident(test_db)}"))
    engine.dispose()


def drop_test_database(suffix: str = "") -> None:
    """結合テスト用の DB を自動削除する.

    postgres に接続し、テスト用 DB を DROP する。
    テスト終了後に conftest から呼ぶ（エンジンは事前に dispose すること）。

    Args:
        suffix: xdist ワーカー ID 等の追加サフィックス。
    """
    host = os.getenv("DB_HOST", "localhost")
    port = int(os.getenv("DB_PORT", "5432"))
    user = os.getenv("DB_USER", "myuser")
    password = os.getenv("DB_PASSWORD", "mypassword")
    test_db = get_test_database_name(suffix)
    engine = create_engine(
        get_db_connection_string(host, port, "postgres", user, password),
        echo=False,
    )
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        _terminate_db_connections(conn, test_db)
        conn.execute(text(f"DROP DATABASE IF EXISTS {_quote_ident(test_db)}"))
    engine.dispose()


def _get_postgres_admin_engine() -> Engine:
    """postgres（管理用）データベースへの接続エンジンを取得する."""
    host = os.getenv("DB_HOST", "localhost")
    port = int(os.getenv("DB_PORT", "5432"))
    user = os.getenv("DB_USER", "myuser")
    password = os.getenv("DB_PASSWORD", "mypassword")
    return create_engine(
        get_db_connection_string(host, port, "postgres", user, password),
        echo=False,
    )


def ensure_test_template_db() -> str:
    """テスト用テンプレート DB を作成し、スキーマを初期化する.

    テンプレート DB が既に存在する場合はスキップする。
    PostgreSQL のアドバイザリロックでワーカー間の競合を防ぐ。

    Returns:
        テンプレート DB 名。
    """
    template_name = get_test_database_name("template")
    admin_engine = _get_postgres_admin_engine()
    try:
        with admin_engine.connect().execution_options(
            isolation_level="AUTOCOMMIT"
        ) as conn:
            # アドバイザリロックでテンプレート作成を排他制御
            conn.execute(text("SELECT pg_advisory_lock(7777777)"))
            try:
                exists = conn.execute(
                    text("SELECT 1 FROM pg_database WHERE datname = :name"),
                    {"name": template_name},
                ).scalar()
                if not exists:
                    conn.execute(text(f"CREATE DATABASE {_quote_ident(template_name)}"))
                    # テンプレート DB にスキーマを初期化
                    tmpl_engine = create_engine_from_env(database=template_name)
                    try:
                        init_database_schema(tmpl_engine)
                    finally:
                        tmpl_engine.dispose()
            finally:
                conn.execute(text("SELECT pg_advisory_unlock(7777777)"))
    finally:
        admin_engine.dispose()
    return template_name


def create_test_database_from_template(suffix: str, template_name: str) -> None:
    """テンプレート DB をコピーしてワーカー用テスト DB を作成する.

    Args:
        suffix: xdist ワーカー ID。
        template_name: コピー元テンプレート DB 名。
    """
    test_db = get_test_database_name(suffix)
    admin_engine = _get_postgres_admin_engine()
    try:
        with admin_engine.connect().execution_options(
            isolation_level="AUTOCOMMIT"
        ) as conn:
            _terminate_db_connections(conn, test_db)
            conn.execute(text(f"DROP DATABASE IF EXISTS {_quote_ident(test_db)}"))
            conn.execute(
                text(
                    f"CREATE DATABASE {_quote_ident(test_db)} "
                    f"TEMPLATE {_quote_ident(template_name)}"
                )
            )
    finally:
        admin_engine.dispose()


def drop_test_template_db() -> None:
    """テスト用テンプレート DB を削除する."""
    template_name = get_test_database_name("template")
    admin_engine = _get_postgres_admin_engine()
    try:
        with admin_engine.connect().execution_options(
            isolation_level="AUTOCOMMIT"
        ) as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {_quote_ident(template_name)}"))
    finally:
        admin_engine.dispose()


def recreate_database(db_name: str | None = None) -> None:
    """対象データベースを DROP してから CREATE し直す（完全初期化の高速手段）。

    postgres に接続し、対象 DB への他接続を切断してから DROP DATABASE / CREATE DATABASE する。
    呼び出し元はその後 create_engine_from_env() で対象 DB に接続し、
    init_database_schema(engine, reset_data=False) で init.sql を実行すること。

    注意:
    - DROP/CREATE には DB 作成権限（CREATEDB またはスーパーユーザ）が必要。
    - 対象 DB に接続中の他セッション（pgAdmin 等）は pg_terminate_backend で切断される。

    Args:
        db_name: 対象 DB 名。省略時は環境変数 DB_NAME（既定: jvstable_db）を使用。
    """
    host = os.getenv("DB_HOST", "localhost")
    port = int(os.getenv("DB_PORT", "5432"))
    user = os.getenv("DB_USER", "myuser")
    password = os.getenv("DB_PASSWORD", "mypassword")
    target = db_name if db_name is not None else os.getenv("DB_NAME", "jvstable_db")
    engine = create_engine(
        get_db_connection_string(host, port, "postgres", user, password),
        echo=False,
    )
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        # 対象 DB への他接続を切断（自分は postgres に接続しているため対象外）
        conn.execute(
            text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = :dbname AND pid <> pg_backend_pid()"
            ),
            {"dbname": target},
        )
        conn.execute(text(f"DROP DATABASE IF EXISTS {_quote_ident(target)}"))
        conn.execute(text(f"CREATE DATABASE {_quote_ident(target)}"))
    engine.dispose()
    logger.info("データベース %s を再作成しました", target)


def _quote_ident(name: str) -> str:
    """PostgreSQL の識別子をエスケープする（予約語・大文字・二重引用符対策）."""
    escaped = name.replace('"', '""')
    return f'"{escaped}"'


def get_raw_connection(
    host: str,
    port: int,
    database: str,
    user: str,
    password: str,
) -> Any:  # psycopg2 connection
    """psycopg2 の生接続を取得する."""
    import psycopg2

    return psycopg2.connect(
        host=host,
        port=port,
        dbname=database,
        user=user,
        password=password,
    )


# 後方互換エイリアス
get_pg8000_connection = get_raw_connection


def _get_public_relations_by_kind(conn: Connection, relkind: str) -> list[str]:
    """public 内の指定 relkind のリレーション名一覧を返す。

    relkind: 'r'=通常テーブル, 'v'=ビュー, 'm'=マテリアライズドビュー
    通常テーブルの場合はパーティション子を除く（親のみ）。
    拡張に属するオブジェクト（例: pg_stat_statements ビュー）は除外する。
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
        AND NOT EXISTS (
            SELECT 1 FROM pg_depend d
            WHERE d.objid = c.oid AND d.deptype = 'e'
        )
        ORDER BY c.relname
        """
        ),
        {"relkind": relkind},
    )
    return [row[0] for row in result]


def _get_public_base_tables(conn: Connection) -> list[str]:
    """DB に存在する public 内の全ベーステーブル名を返す.

    定義リストに依存せず pg_class から取得する。
    通常テーブル (relkind='r') とパーティション親テーブル (relkind='p') の
    両方を含む。パーティション子テーブルは親の CASCADE で削除されるため除外する。
    """
    regular = _get_public_relations_by_kind(conn, "r")
    partitioned = _get_public_relations_by_kind(conn, "p")
    return regular + partitioned


def _get_public_materialized_views(conn: Connection) -> list[str]:
    """public 内のマテリアライズドビュー名一覧を返す。"""
    return _get_public_relations_by_kind(conn, "m")


def _get_public_views(conn: Connection) -> list[str]:
    """public 内のビュー名一覧を返す。"""
    return _get_public_relations_by_kind(conn, "v")


def _cleanup_partman_config(conn: Connection) -> None:
    """pg_partman の part_config から public スキーマのエントリを削除する。

    テーブルを DROP しても partman.part_config は残るため、init.sql で
    create_parent() を再実行すると重複キーエラーになる。
    partman スキーマが存在しない場合は何もしない。
    """
    has_partman = conn.execute(
        text("SELECT 1 FROM pg_namespace WHERE nspname = 'partman'")
    ).fetchone()
    if not has_partman:
        return
    has_part_config = conn.execute(
        text(
            "SELECT 1 FROM information_schema.tables "
            "WHERE table_schema = 'partman' AND table_name = 'part_config'"
        )
    ).fetchone()
    if not has_part_config:
        return
    conn.execute(
        text("DELETE FROM partman.part_config WHERE parent_table LIKE 'public.%'")
    )
    logger.info("partman.part_config の public エントリをクリーンアップしました")


# 行数が数百万〜千万になり得るテーブル。DROP 前に TRUNCATE して空にすると DROP が短時間で終わる。
_LARGE_TABLES_TRUNCATE_BEFORE_DROP = frozenset({"pedigree_closure"})


def _drop_public_schema_objects(conn: Connection) -> None:
    """public スキーマ内のテーブル・ビュー・マテリアライズドビューをすべて DROP する。

    カラム名・テーブル名変更時に古いオブジェクトが残らないよう、init.sql に依存せず
    DB に存在するオブジェクトをすべて削除する。順序: MV → VIEW → TABLE（依存関係を考慮）。
    データ量が多いと DROP TABLE に数十分かかることがある。

    pedigree_closure が遅い理由: 血統閉包は馬数 N に対して祖先-子孫-世代の組が数百万〜千万行になり、
    DROP TABLE はヒープ・インデックス・WAL の処理で行数に応じて時間がかかる。そのため、
    行数が多くなり得るテーブルは先に TRUNCATE してから DROP し、所要時間を短縮する。

    pg_partman の part_config もクリーンアップする（テーブルを DROP しても part_config は
    残るため、再度 create_parent() を呼ぶと重複キーエラーになる）。
    """
    # pg_partman の part_config をクリーンアップ（public スキーマのエントリのみ削除）
    _cleanup_partman_config(conn)

    mvs = _get_public_materialized_views(conn)
    views = _get_public_views(conn)
    tables = _get_public_base_tables(conn)
    logger.info(
        "public 内のオブジェクトを削除しています（MV: %s 件, VIEW: %s 件, TABLE: %s 件）…",
        len(mvs),
        len(views),
        len(tables),
    )
    t0 = time.monotonic()
    for name in mvs:
        conn.execute(
            text(f"DROP MATERIALIZED VIEW IF EXISTS {_quote_ident(name)} CASCADE")
        )
    for name in views:
        conn.execute(text(f"DROP VIEW IF EXISTS {_quote_ident(name)} CASCADE"))
    # 行数が極端に多くなり得るテーブルは先に TRUNCATE してから DROP する（DROP の所要時間短縮）
    to_truncate = [n for n in tables if n in _LARGE_TABLES_TRUNCATE_BEFORE_DROP]
    if to_truncate:
        logger.info("大きなテーブルを TRUNCATE しています: %s", to_truncate)
        for name in to_truncate:
            conn.execute(text(f"TRUNCATE TABLE {_quote_ident(name)}"))
    for name in tables:
        conn.execute(text(f"DROP TABLE IF EXISTS {_quote_ident(name)} CASCADE"))
    logger.info("DROP 完了（%.1f 秒）", time.monotonic() - t0)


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
        logger.info("init.sql を実行しています…")
        t0 = time.monotonic()
        conn.execute(text(schema_sql))
        logger.info("init.sql 完了（%.1f 秒）", time.monotonic() - t0)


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
    """races テーブルの race_date の最大値を返す。1件もない場合は None。"""
    row = conn.execute(text("SELECT MAX(race_date) FROM races")).fetchone()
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
            INSERT INTO etl_watermarks (phase, last_fetched_at)
            VALUES (:phase, :last_fetched_at)
            ON CONFLICT (phase) DO UPDATE SET
                last_fetched_at = EXCLUDED.last_fetched_at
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
        # text() は %(name)s 形式をバインドとして解釈する。DDL コメント内の「%(増)s」等で
        # InvalidRequestError になるため、ドライバへ生の SQL を渡す。
        conn.exec_driver_sql(sql)


def format_duration(seconds: float) -> str:
    """秒数を「日、時間、分、秒」形式の文字列に変換する。

    ゼロの単位は省略する。例: 125.3秒 → "2分5秒"

    Args:
        seconds: 秒数（小数含む）

    Returns:
        フォーマットされた文字列
    """
    total_seconds = int(seconds)
    days, remainder = divmod(total_seconds, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes, secs = divmod(remainder, 60)

    parts: list[str] = []
    if days > 0:
        parts.append(f"{days}日")
    if hours > 0:
        parts.append(f"{hours}時間")
    if minutes > 0:
        parts.append(f"{minutes}分")
    if secs > 0 or not parts:
        parts.append(f"{secs}秒")

    return "".join(parts)


def run_indexes_with_progress(
    engine: Engine,
    file_path: Path | str,
) -> dict[str, Any]:
    """インデックス作成SQLをテーブルごとに実行し、進捗を表示する。

    indexes.sql を解析してテーブルごとにグループ化し、
    テーブル単位で実行しながら進捗をログ出力する。

    Args:
        engine: SQLAlchemy エンジン
        file_path: インデックス定義ファイルのパス（schemas/indexes.sql など）

    Returns:
        実行結果の統計情報（テーブル数、インデックス数、所要時間など）
    """
    import re

    path = Path(file_path)
    if not path.is_absolute():
        path = _project_root / path
    if not path.exists():
        raise FileNotFoundError(f"SQL ファイルが見つかりません: {path}")

    sql_content = path.read_text(encoding="utf-8")

    # CREATE INDEX 文を抽出（複数行にまたがるものも対応）
    # パターン: CREATE [UNIQUE] INDEX ... ON tablename(...)
    index_pattern = re.compile(
        r"CREATE\s+(?:UNIQUE\s+)?INDEX\s+(?:IF\s+NOT\s+EXISTS\s+)?"
        r"(\w+)\s+ON\s+(\w+)",
        re.IGNORECASE,
    )

    # 各行を処理してステートメントを抽出
    statements: list[tuple[str, str, str]] = []  # (table_name, index_name, full_sql)
    current_stmt = ""

    for line in sql_content.split("\n"):
        stripped = line.strip()
        # コメント行はスキップ
        if stripped.startswith("--") or not stripped:
            continue

        current_stmt += " " + line
        if ";" in line:
            # ステートメント完了
            match = index_pattern.search(current_stmt)
            if match:
                index_name = match.group(1)
                table_name = match.group(2)
                statements.append((table_name, index_name, current_stmt.strip()))
            current_stmt = ""

    # テーブルごとにグループ化
    table_indexes: dict[str, list[tuple[str, str]]] = {}
    for table_name, index_name, full_sql in statements:
        if table_name not in table_indexes:
            table_indexes[table_name] = []
        table_indexes[table_name].append((index_name, full_sql))

    total_tables = len(table_indexes)
    total_indexes = len(statements)
    table_list = list(table_indexes.keys())

    logger.info(
        "インデックス適用を開始 (%d テーブル, %d インデックス)",
        total_tables,
        total_indexes,
    )

    start_time = time.time()
    completed_indexes = 0

    with engine.begin() as conn:
        for i, table_name in enumerate(table_list, 1):
            indexes = table_indexes[table_name]
            table_start = time.time()

            for _index_name, full_sql in indexes:
                conn.execute(text(full_sql))
                completed_indexes += 1

            table_elapsed = time.time() - table_start
            logger.info(
                "  [%d/%d] %s (%d indexes, %s)",
                i,
                total_tables,
                table_name,
                len(indexes),
                format_duration(table_elapsed),
            )

    total_elapsed = time.time() - start_time

    return {
        "tables": total_tables,
        "indexes": total_indexes,
        "elapsed_seconds": total_elapsed,
        "elapsed_formatted": format_duration(total_elapsed),
    }


# refresh_pedigree_closure プロシージャを init.sql から抽出するためのマーカー
_PEDIGREE_PROC_START = "CREATE OR REPLACE PROCEDURE refresh_pedigree_closure(p_max_generation INTEGER DEFAULT 4)"
_PEDIGREE_PROC_END = "$$;"

# refresh_training_record_race_ids プロシージャを init.sql から抽出するためのマーカー
_TRAINING_RACE_IDS_PROC_START = (
    "CREATE OR REPLACE PROCEDURE refresh_training_record_race_ids()"
)


def _apply_training_record_race_ids_procedure(conn: Connection) -> None:
    """init.sql に定義された refresh_training_record_race_ids プロシージャを DB に適用する。"""
    init_sql = _DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8")
    start = init_sql.find(_TRAINING_RACE_IDS_PROC_START)
    if start == -1:
        raise ValueError(
            "init.sql に refresh_training_record_race_ids プロシージャが見つかりません"
        )
    as_dollar = init_sql.find("AS $$", start)
    if as_dollar == -1:
        raise ValueError(
            "init.sql の refresh_training_record_race_ids プロシージャ内に AS $$ が見つかりません"
        )
    end = init_sql.find(_PEDIGREE_PROC_END, as_dollar)
    if end == -1:
        raise ValueError(
            "init.sql の refresh_training_record_race_ids プロシージャの終端 $$; が見つかりません"
        )
    procedure_sql = init_sql[start : end + len(_PEDIGREE_PROC_END)]
    conn.execute(text(procedure_sql))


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


def _format_notice(notice: Any) -> str:
    """PostgreSQL の NOTICE メッセージを文字列に変換する。

    psycopg2: notices は文字列のリスト。
    pg8000 (後方互換): notice は dict[bytes, bytes]。
    """
    if isinstance(notice, str):
        return notice.strip()
    if isinstance(notice, dict):
        try:
            msg = notice.get(b"M", b"")
            return msg.decode("utf-8", errors="replace").strip()
        except Exception:
            return str(notice)
    return str(notice)


def refresh_pedigree_closure(engine: Engine, generations: int = 4) -> None:
    """pedigree_closure テーブルを再構築する。

    まず init.sql に定義された refresh_pedigree_closure(p_max_generation) プロシージャを
    DB に適用（CREATE OR REPLACE）し、続けて CALL で指定世代までの祖先-子孫関係を
    TRUNCATE → INSERT で一括投入する。既存 DB でプロシージャが古い場合も
    常に最新定義で上書きしてから実行する。
    実行中は経過を 10 分ごとにログし、完了後に DB の NOTICE をログに出す。

    Args:
        engine: SQLAlchemy エンジン
        generations: 閉包を構築する最大世代（4 または 5。デフォルト 4）
    """
    if generations not in (3, 4, 5):
        raise ValueError("generations must be 3, 4, or 5")
    logger.info("pedigree_closure を再構築しています（%d 代まで）...", generations)
    started = time.monotonic()
    done: list[bool] = []
    exc: list[BaseException] = []
    notices: list[str] = []
    elapsed_minutes_logged: list[int] = [0]

    def run_call() -> None:
        try:
            with engine.begin() as conn:
                _apply_pedigree_closure_procedure(conn)
                conn.execute(
                    text("CALL refresh_pedigree_closure(:gen)"),
                    {"gen": generations},
                )
                raw = getattr(conn.connection, "dbapi_connection", conn.connection)
                if hasattr(raw, "notices"):
                    for n in raw.notices:
                        notices.append(_format_notice(n))
        except BaseException as e:
            exc.append(e)
        finally:
            done.append(True)

    thread = threading.Thread(target=run_call)
    thread.start()
    while not done:
        thread.join(timeout=600)  # 10分ごとに経過をログ
        if done:
            break
        elapsed_min = int((time.monotonic() - started) / 60)
        if elapsed_min >= 10 and (elapsed_min // 10) > (
            elapsed_minutes_logged[0] // 10
        ):
            elapsed_minutes_logged[0] = elapsed_min
            logger.info(
                "pedigree_closure 再構築中（経過 %d 分）...",
                elapsed_min,
            )
    thread.join()
    if exc:
        raise exc[0]
    for msg in notices:
        if msg:
            logger.info("pedigree_closure [DB NOTICE] %s", msg)
    elapsed = time.monotonic() - started
    from jvstable.orchestration.metrics import format_elapsed

    logger.info(
        "pedigree_closure の再構築が完了しました（所要時間: %s）",
        format_elapsed(elapsed),
    )


def refresh_training_record_race_ids(engine: Engine) -> None:
    """training_records.race_id を推定で更新する。

    race_id が NULL の行について、調教日以降のその馬の最初の出走（race_entries）
    を対応付けして race_id を SET する。Python 側でバッチ処理を行い、
    各バッチ後に進捗ログを出力する。

    Args:
        engine: SQLAlchemy エンジン
    """
    from jvstable.orchestration.metrics import format_elapsed

    batch_size = 10000  # 進捗を頻繁に表示するため小さめに設定
    total_count = 0

    # 対象件数を事前に取得
    count_sql = text("SELECT COUNT(*) FROM training_records WHERE race_id IS NULL")

    # バッチ更新用 SQL（DISTINCT ON で調教日以降の最初の出走を取得）
    update_sql = text("""
        UPDATE training_records tr
        SET
            race_id = match.race_id
        FROM (
            SELECT DISTINCT ON (t.id) t.id AS tr_id, re.race_id
            FROM training_records t
            JOIN race_entries re ON re.horse_cd = t.horse_cd
                                AND re.race_date > t.training_date
            WHERE t.race_id IS NULL
            ORDER BY t.id, re.race_date
            LIMIT :batch_size
        ) match
        WHERE tr.id = match.tr_id
    """)

    # 対象件数を表示
    with engine.connect() as conn:
        target_count = conn.execute(count_sql).scalar() or 0
    logger.info(
        "training_records.race_id を更新しています（対象: %d 件）...",
        target_count,
    )
    if target_count == 0:
        logger.info("更新対象がありません")
        return

    started = time.monotonic()

    while True:
        # 各バッチを個別トランザクションで実行（ロック解放・WAL 肥大化防止）
        with engine.begin() as conn:
            # 作業メモリを一時的に増加（ソート・ハッシュ結合の高速化）
            conn.execute(text("SET LOCAL work_mem = '256MB'"))
            result = conn.execute(update_sql, {"batch_size": batch_size})
            updated_count = result.rowcount

        total_count += updated_count

        if updated_count > 0:
            logger.info(
                "バッチ更新 %d 件（累計 %d 件）",
                updated_count,
                total_count,
            )

        # batch_size 未満なら完了
        if updated_count < batch_size:
            break

    elapsed = time.monotonic() - started
    logger.info(
        "training_records.race_id の更新が完了しました（合計 %d 件、所要時間: %s）",
        total_count,
        format_elapsed(elapsed),
    )


def refresh_all_statistics(engine: Engine) -> None:
    """統計マテリアライズドビューを一括更新する。

    views.sql で定義された refresh_all_statistics() プロシージャを呼び出し、
    全 11 統計マテリアライズドビュー（mv_ml_features, mv_horse_statistics,
    mv_jockey_statistics, mv_trainer_statistics, mv_jockey_trainer_statistics,
    mv_jockey_course_statistics, mv_broodmare_sire_statistics,
    mv_sire_statistics, mv_horse_course_statistics,
    mv_trainer_course_statistics, mv_sire_course_statistics）を
    REFRESH MATERIALIZED VIEW CONCURRENTLY で更新する。
    load-data や日次バッチ後に実行する。

    .. note::
        mv_horse_statistics_recent, mv_jockey_statistics_period は
        CURRENT_DATE 依存の構造的欠陥のため廃止された（再設計書 §2.3.2）。
        代替として fn_horse_recent_stats(), fn_jockey_recent_stats() 関数を使用する。

    Args:
        engine: SQLAlchemy エンジン
    """
    with engine.begin() as conn:
        conn.execute(text("CALL refresh_all_statistics()"))


def refresh_backtest_statistics(engine: Engine) -> None:
    """バックテスト用マテリアライズドビューを一括更新する。

    views.sql で定義された refresh_backtest_statistics() プロシージャを呼び出し、
    バックテスト・推論用の 4 MV（mv_payout_normalized, mv_multi_race_trends,
    mv_backtest_feature_vector, mv_price_drift）を依存順序を考慮して
    REFRESH MATERIALIZED VIEW CONCURRENTLY で更新する。

    レース確定データの取り込み後に実行する。

    Args:
        engine: SQLAlchemy エンジン
    """
    with engine.begin() as conn:
        conn.execute(text("CALL refresh_backtest_statistics()"))
