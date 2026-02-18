"""マイニングバッファ.

DM（タイム型）と TM（対戦型）をバッファリングし、
一定件数ごとに一括 UPSERT する。
"""

from __future__ import annotations

import logging
from typing import Any, Callable

from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from jvstable.exceptions import DatabaseConnectionError
from jvstable.infra.error_logging import log_etl_error
from jvstable.loaders import mining as loaders_mining
from jvstable.orchestration.buffers._base import tune_etl_session
from jvstable.orchestration.constants import (
    MINING_BATCH_COMMIT_SIZE,
    MINING_BATCH_UPSERT_SIZE,
)

logger = logging.getLogger(__name__)


class MiningBuffer:
    """マイニング予想のバッファリングと一括保存を管理するクラス.

    DM（タイム型）と TM（対戦型）をバッファリングし、
    一定件数ごとに一括 UPSERT する。
    """

    def __init__(
        self,
        engine: Engine,
        race_exists_fn: Callable[[Any, str], bool] | None = None,
        *,
        batch_upsert_size: int = MINING_BATCH_UPSERT_SIZE,
        batch_commit_size: int = MINING_BATCH_COMMIT_SIZE,
    ) -> None:
        """初期化."""
        self.engine = engine
        self.race_exists_fn = race_exists_fn
        self.batch_upsert_size = batch_upsert_size
        self.batch_commit_size = batch_commit_size
        self._dm_buffer: list[dict[str, Any]] = []
        self._tm_buffer: list[dict[str, Any]] = []
        self._conn: Any | None = None
        self._trans: Any | None = None
        self._total_count = 0
        self._uncommitted_count = 0
        self._conn_failed = False

    def add_dm(self, record: dict[str, Any]) -> None:
        """DM レコードをバッファに追加する."""
        self._dm_buffer.append(record)
        if len(self._dm_buffer) >= self.batch_upsert_size:
            self._flush_dm()

    def add_tm(self, record: dict[str, Any]) -> None:
        """TM レコードをバッファに追加する."""
        self._tm_buffer.append(record)
        if len(self._tm_buffer) >= self.batch_upsert_size:
            self._flush_tm()

    def extend_dm(self, records: list[dict[str, Any]]) -> None:
        """複数の DM レコードをバッファに追加する."""
        self._dm_buffer.extend(records)
        if len(self._dm_buffer) >= self.batch_upsert_size:
            self._flush_dm()

    def extend_tm(self, records: list[dict[str, Any]]) -> None:
        """複数の TM レコードをバッファに追加する."""
        self._tm_buffer.extend(records)
        if len(self._tm_buffer) >= self.batch_upsert_size:
            self._flush_tm()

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

    def _flush_dm(self) -> None:
        """DM バッファを DB に保存する."""
        if not self._dm_buffer:
            return
        self._ensure_conn()
        loaders_mining.upsert_dm_mining_predictions_batch(
            self._conn, self._dm_buffer, race_exists_fn=self.race_exists_fn
        )
        count = len(self._dm_buffer)
        self._total_count += count
        self._uncommitted_count += count
        self._dm_buffer.clear()
        self._maybe_commit()

    def _flush_tm(self) -> None:
        """TM バッファを DB に保存する."""
        if not self._tm_buffer:
            return
        self._ensure_conn()
        loaders_mining.upsert_tm_mining_predictions_batch(
            self._conn, self._tm_buffer, race_exists_fn=self.race_exists_fn
        )
        count = len(self._tm_buffer)
        self._total_count += count
        self._uncommitted_count += count
        self._tm_buffer.clear()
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
            logger.debug("マイニング %s 行コミット", self._uncommitted_count)
        self._uncommitted_count = 0

    def close(self) -> None:
        """残りのバッファを flush し、接続をクローズする."""
        if self._conn_failed:
            logger.warning(
                "DB 接続が失敗済みのため、未保存のマイニングレコードを破棄する"
            )
            log_etl_error(
                None,
                process_name="MiningBuffer.close",
                error_type="DatabaseConnectionFailure",
                error_message="DB 接続が失敗済みのため、未保存のマイニングレコードを破棄",
                severity_level="ERROR",
                source_table="dm_mining_predictions",
            )
            self._conn = None
            self._trans = None
            return
        self._flush_dm()
        self._flush_tm()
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
