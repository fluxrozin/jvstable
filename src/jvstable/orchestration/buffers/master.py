"""マスタバッファ.

UM/KS/CH/BN/BR（馬/騎手/調教師/馬主/生産者）をバッファリングし、
一定件数ごとに一括 UPSERT する。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from jvstable.exceptions import DatabaseConnectionError
from jvstable.infra.error_logging import log_etl_error
from jvstable.loaders import courses as loaders_courses
from jvstable.loaders import masters as loaders_masters
from jvstable.orchestration.buffers._base import tune_etl_session
from jvstable.orchestration.constants import (
    MASTER_BATCH_COMMIT_SIZE,
    MASTER_BATCH_UPSERT_SIZE,
)

logger = logging.getLogger(__name__)


class MasterBuffer:
    """マスタ（UM/KS/CH/BN/BR）のバッファリングと一括保存を管理するクラス."""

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
        self._buffers: dict[str, list[dict[str, Any]]] = {
            "UM": [],  # horses
            "KS": [],  # jockeys
            "CH": [],  # trainers
            "BN": [],  # owners
            "BR": [],  # breeders
            "RC": [],  # course_records
        }
        self._conn: Any | None = None
        self._trans: Any | None = None
        self._total_count = 0
        self._uncommitted_count = 0
        self._conn_failed = False

    def add(self, record_spec: str, record: dict[str, Any]) -> None:
        """マスタレコードをバッファに追加する."""
        if record_spec not in self._buffers:
            return
        self._buffers[record_spec].append(record)
        if len(self._buffers[record_spec]) >= self.batch_upsert_size:
            self._flush_spec(record_spec)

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

    def _flush_spec(self, record_spec: str) -> None:
        """指定レコード種別のバッファを DB に保存する."""
        buf = self._buffers.get(record_spec, [])
        if not buf:
            return
        self._ensure_conn()
        if record_spec == "UM":
            loaders_masters.upsert_horses_batch(self._conn, buf)
        elif record_spec == "KS":
            loaders_masters.upsert_jockeys_batch(self._conn, buf)
        elif record_spec == "CH":
            loaders_masters.upsert_trainers_batch(self._conn, buf)
        elif record_spec == "BN":
            loaders_masters.upsert_owners_batch(self._conn, buf)
        elif record_spec == "BR":
            loaders_masters.upsert_breeders_batch(self._conn, buf)
        elif record_spec == "RC":
            loaders_courses.upsert_course_records_batch(self._conn, buf)
        count = len(buf)
        self._total_count += count
        self._uncommitted_count += count
        self._buffers[record_spec].clear()
        self._maybe_commit()

    def _maybe_commit(self) -> None:
        """未コミット件数が閾値に達したらコミットする.

        モジュロ（%）ではなく閾値比較（>=）を使用し、
        フィルタによるスキップで件数がずれてもコミットが確実に発生するようにする。
        """
        if self._uncommitted_count >= self.batch_commit_size:
            self._commit()

    def _commit(self) -> None:
        """トランザクションをコミットする."""
        if self._trans is not None and self._conn is not None:
            self._trans.commit()
            self._trans = self._conn.begin()
        self._uncommitted_count = 0

    def flush_all(self) -> None:
        """全バッファを flush する."""
        for spec in self._buffers:
            self._flush_spec(spec)

    def close(self) -> None:
        """残りのバッファを flush し、接続をクローズする."""
        if self._conn_failed:
            # 接続失敗済みなら flush を試みずクリーンアップのみ
            logger.warning("DB 接続が失敗済みのため、未保存のマスタレコードを破棄する")
            log_etl_error(
                None,
                process_name="MasterBuffer.close",
                error_type="DatabaseConnectionFailure",
                error_message="DB 接続が失敗済みのため、未保存のマスタレコードを破棄",
                severity_level="ERROR",
            )
            self._conn = None
            self._trans = None
            return
        self.flush_all()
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
