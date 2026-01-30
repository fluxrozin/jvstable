"""PostgreSQLデータベース接続とスキーマ管理モジュール."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pg8000
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

# プロジェクトルートの.envファイルを読み込む
_project_root = Path(__file__).parent.parent.parent
load_dotenv(dotenv_path=_project_root / ".env")

# 既定のスキーマファイル（Phase 1 設計書 DDL）
_DEFAULT_SCHEMA_PATH = _project_root / "schemas" / "init.sql"

# code_masters シード（ON CONFLICT で冪等）
_CODE_MASTERS_SEED_PATH = _project_root / "schemas" / "seeds" / "code_masters.sql"


def get_db_connection_string(
    host: str,
    port: int,
    database: str,
    user: str,
    password: str,
) -> str:
    """データベース接続文字列を生成（pg8000ドライバーを使用）."""
    return f"postgresql+pg8000://{user}:{password}@{host}:{port}/{database}"


def create_engine_from_env(database: str | None = None) -> Engine:
    """環境変数からデータベースエンジンを作成.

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
    return create_engine(connection_string, echo=False)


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


# リセット時に DROP するテーブル（FK 依存順: 子→親）
_DROP_TABLE_ORDER = (
    "odds_tansyo_series",  # パーティション親
    "ticket_counts",
    "payouts",
    "odds",
    "training_records",
    "courses",
    "race_entries",
    "races",
    "horses",
    "jockeys",
    "trainers",
    "owners",
    "breeders",
)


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
        reset_data: True のとき既存テーブルを DROP してから再作成（データ削除）。
            False のときは CREATE TABLE IF NOT EXISTS のみで既存データを残す。
    """
    path = Path(schema_path) if schema_path is not None else _DEFAULT_SCHEMA_PATH
    if not path.is_absolute():
        path = _project_root / path
    if not path.exists():
        raise FileNotFoundError(f"スキーマファイルが見つかりません: {path}")

    schema_sql = path.read_text(encoding="utf-8")

    with engine.begin() as conn:
        if reset_data:
            for table in _DROP_TABLE_ORDER:
                conn.execute(text(f"DROP TABLE IF EXISTS {table} CASCADE"))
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
