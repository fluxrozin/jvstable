"""調教バッファ.

HC（坂路調教）と WC（ウッドチップ調教）をバッファリングし、
一定件数ごとに一括 UPSERT する。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.engine import Engine

from jvstable.loaders import training as loaders_training
from jvstable.orchestration.constants import (
    MASTER_BATCH_COMMIT_SIZE,
    MASTER_BATCH_UPSERT_SIZE,
)


class TrainingBuffer:
    """調教記録のバッファリングと一括保存を管理するクラス.

    HC（坂路調教）と WC（ウッドチップ調教）をバッファリングし、
    一定件数ごとに一括 UPSERT する。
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

    def add(self, record: dict[str, Any]) -> None:
        """調教記録をバッファに追加し、閾値に達したら flush する."""
        self._buffer.append(record)
        if len(self._buffer) >= self.batch_upsert_size:
            self._flush()

    def _ensure_conn(self) -> None:
        """接続がなければ作成する."""
        if self._conn is None:
            self._conn = self.engine.connect()
            self._trans = self._conn.begin()

    def _flush(self) -> None:
        """バッファを DB に保存する."""
        if not self._buffer:
            return
        self._ensure_conn()
        loaders_training.upsert_training_records_batch(self._conn, self._buffer)
        self._total_count += len(self._buffer)
        self._buffer.clear()
        # コミット閾値に達したらコミット
        if self._total_count % self.batch_commit_size == 0:
            self._commit()

    def _commit(self) -> None:
        """トランザクションをコミットする."""
        if self._trans is not None and self._conn is not None:
            self._trans.commit()
            self._trans = self._conn.begin()

    def close(self) -> None:
        """残りのバッファを flush し、接続をクローズする."""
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
