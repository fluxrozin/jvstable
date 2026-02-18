"""コースバッファ.

CS（コース情報）をバッファリングし、一定件数ごとに一括 UPSERT する。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from jvstable.exceptions import DatabaseConnectionError
from jvstable.infra.error_logging import log_etl_error
from jvstable.loaders import courses as loaders_courses
from jvstable.orchestration.buffers._base import tune_etl_session
from jvstable.orchestration.constants import (
    MASTER_BATCH_COMMIT_SIZE,
    MASTER_BATCH_UPSERT_SIZE,
)

logger = logging.getLogger(__name__)


class CoursesBuffer:
    """コース情報のバッファリングと一括保存を管理するクラス.

    CS（コース情報）をバッファリングし、一定件数ごとに一括 UPSERT する。
    """

    def __init__(
        self,
        engine: Engine,
        *,
        batch_upsert_size: int = MASTER_BATCH_UPSERT_SIZE,
        batch_commit_size: int = MASTER_BATCH_COMMIT_SIZE,
    ) -> None:
        """初期化."""
        self.engine = engine
        self.batch_upsert_size = batch_upsert_size
        self.batch_commit_size = batch_commit_size
        self._buffer: list[dict[str, Any]] = []
        self._conn: Any | None = None
        self._trans: Any | None = None
        self._total_count = 0
        self._uncommitted_count = 0
        self._conn_failed = False

    def add(self, record: dict[str, Any]) -> None:
        """コース情報をバッファに追加し、閾値に達したら flush する."""
        self._buffer.append(record)
        if len(self._buffer) >= self.batch_upsert_size:
            self._flush()

    def _ensure_conn(self) -> None:
        """接続がなければ作成する.

        Raises:
            DatabaseConnectionError: DB に接続できない場合
        """
        if self._conn_failed:
            raise DatabaseConnectionError("DB 接続は既に失敗しているため再試行しない")
        if self._conn is None:
            try:
                self._conn = self.engine.connect()
                self._trans = self._conn.begin()
                tune_etl_session(self._conn)
            except SQLAlchemyError as e:
                self._conn_failed = True
                host = getattr(self.engine.url, "host", "?")
                port = getattr(self.engine.url, "port", "?")
                raise DatabaseConnectionError(
                    f"データベースに接続できません（{host}:{port}）。"
                    "PostgreSQL が起動しているか、接続設定を確認してください。"
                ) from e

    def _flush(self) -> None:
        """バッファを DB に保存する."""
        if not self._buffer:
            return
        self._ensure_conn()
        loaders_courses.upsert_courses_batch(self._conn, self._buffer)
        count = len(self._buffer)
        self._total_count += count
        self._uncommitted_count += count
        self._buffer.clear()
        self._maybe_commit()

    def _maybe_commit(self) -> None:
        """未コミット件数が閾値に達したらコミットする."""
        if self._uncommitted_count >= self.batch_commit_size:
            self._commit()

    def _commit(self) -> None:
        """トランザクションをコミットする."""
        if self._trans is not None and self._conn is not None:
            self._trans.commit()
            self._trans = self._conn.begin()
        self._uncommitted_count = 0

    def close(self) -> None:
        """残りのバッファを flush し、接続をクローズする."""
        if self._conn_failed:
            logger.warning("DB 接続が失敗済みのため、未保存のコースレコードを破棄する")
            log_etl_error(
                None,
                process_name="CoursesBuffer.close",
                error_type="DatabaseConnectionFailure",
                error_message="DB 接続が失敗済みのため、未保存のコースレコードを破棄",
                severity_level="ERROR",
                source_table="courses",
            )
            self._conn = None
            self._trans = None
            return
        self._flush()
        if self._trans is not None:
            try:
                self._trans.commit()
            except Exception:
                if self._trans is not None:
                    self._trans.rollback()
                raise
        if self._conn is not None:
            self._conn.close()
            self._conn = None
            self._trans = None

    @property
    def total_count(self) -> int:
        """処理した総件数."""
        return self._total_count
