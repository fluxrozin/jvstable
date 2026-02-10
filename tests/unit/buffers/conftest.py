"""buffers テスト共通ヘルパー."""

from __future__ import annotations

from unittest.mock import MagicMock

from sqlalchemy.exc import OperationalError


def _make_failing_engine() -> MagicMock:
    """connect() で SQLAlchemyError を送出するモックエンジンを生成する."""
    engine = MagicMock()
    engine.connect.side_effect = OperationalError("connection refused", {}, Exception())
    engine.url = MagicMock()
    engine.url.host = "localhost"
    engine.url.port = 5432
    return engine


def _make_working_engine() -> tuple[MagicMock, MagicMock, MagicMock]:
    """正常接続するモックエンジンを生成する.

    Returns:
        (engine, conn, trans) のタプル
    """
    engine = MagicMock()
    mock_conn = MagicMock()
    mock_trans = MagicMock()
    mock_conn.begin.return_value = mock_trans
    engine.connect.return_value = mock_conn
    return engine, mock_conn, mock_trans
