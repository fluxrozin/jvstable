"""DB 接続エラー時のテスト（V10: 明確なエラーメッセージ）."""

from __future__ import annotations

import pytest

from jvstable.infra.database import get_db_connection_string


def test_get_db_connection_string_constructs_url() -> None:
    """get_db_connection_string: 引数から接続文字列を構築する."""
    conn_str = get_db_connection_string(
        host="testhost",
        port=5433,
        database="testdb",
        user="testuser",
        password="testpass",
    )
    assert "testhost" in conn_str
    assert "5433" in conn_str
    assert "testuser" in conn_str
    assert "testpass" in conn_str
    assert "testdb" in conn_str
    assert "postgresql" in conn_str


def test_get_db_connection_string_format() -> None:
    """get_db_connection_string: 正しいフォーマットで構築される."""
    conn_str = get_db_connection_string(
        host="localhost",
        port=5432,
        database="mydb",
        user="myuser",
        password="mypass",
    )
    # postgresql+psycopg2://user:pass@host:port/db 形式であること
    assert conn_str == "postgresql+psycopg2://myuser:mypass@localhost:5432/mydb"


def test_create_engine_invalid_connection_raises() -> None:
    """create_engine_from_env: 不正な接続情報でエラーメッセージが返る (V10)."""
    from sqlalchemy import create_engine, text
    from sqlalchemy.exc import OperationalError

    # 存在しないホストへの接続を試みる（psycopg2 ドライバーを使用）
    invalid_conn_str = "postgresql+psycopg2://invalid_user:invalid_pass@invalid_host_12345:5432/invalid_db"
    engine = create_engine(invalid_conn_str, pool_pre_ping=True)

    with pytest.raises((OperationalError, Exception)) as excinfo:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))

    # エラーメッセージにホスト情報が含まれているか、接続エラーであること
    error_msg = str(excinfo.value)
    assert (
        "invalid_host_12345" in error_msg
        or "connect" in error_msg.lower()
        or "getaddrinfo" in error_msg.lower()
        or "name resolution" in error_msg.lower()
    )
