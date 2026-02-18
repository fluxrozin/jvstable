"""出走別着度数（CK）バッファ.

SNAP/SNPN ストリームの CK をバッファリングし、一定件数ごとに一括 UPSERT する。
"""

from __future__ import annotations

import logging
import time
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from jvstable.exceptions import DatabaseConnectionError
from jvstable.infra.error_logging import log_etl_error
from jvstable.loaders._common import race_id_string_from_dict
from jvstable.loaders.stats import upsert_race_entry_stats_batch
from jvstable.orchestration.buffers._base import tune_etl_session
from jvstable.orchestration.constants import (
    STATS_BATCH_COMMIT_SIZE,
    STATS_BATCH_UPSERT_SIZE,
)

logger = logging.getLogger(__name__)


class StatsBuffer:
    """出走別着度数（CK）のバッファリングと一括保存を管理するクラス."""

    def __init__(
        self,
        engine: Engine,
        *,
        batch_upsert_size: int = STATS_BATCH_UPSERT_SIZE,
        batch_commit_size: int = STATS_BATCH_COMMIT_SIZE,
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
        self._total_fk_skipped = 0
        self._db_elapsed_total = 0.0
        self._conn_failed = False
        self._race_id_cache: set[str] | None = None

    def add(self, record: dict[str, Any]) -> None:
        """CK レコードをバッファに追加する."""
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

    def _load_race_id_cache(self) -> set[str]:
        """races テーブルの全 race_id をキャッシュする."""
        if self._race_id_cache is not None:
            return self._race_id_cache
        assert self._conn is not None
        t0 = time.monotonic()
        rows = self._conn.execute(text("SELECT race_id FROM races")).fetchall()
        self._race_id_cache = {r[0] for r in rows}
        logger.info(
            "race_id キャッシュをロード: %d 件 (%.1fs)",
            len(self._race_id_cache),
            time.monotonic() - t0,
        )
        return self._race_id_cache

    def _flush(self) -> None:
        """バッファを DB に保存する.

        Python 側で race_id をキャッシュし、存在しないレースのレコードを除外する。
        これにより SQL 側の FK フィルタ（ステージング DELETE）をスキップできる。
        万一 IntegrityError が発生した場合は安全弁として 1 件ずつリトライする。
        """
        if not self._buffer:
            return
        self._ensure_conn()
        assert self._conn is not None  # _ensure_conn で保証

        valid_race_ids = self._load_race_id_cache()
        original_len = len(self._buffer)
        self._buffer = [
            r
            for r in self._buffer
            if race_id_string_from_dict(r.get("race_id")) in valid_race_ids
        ]
        pre_filtered = original_len - len(self._buffer)

        t_start = time.monotonic()
        flushed = 0
        fk_skipped = pre_filtered
        try:
            try:
                flushed, _ = upsert_race_entry_stats_batch(
                    self._conn,
                    self._buffer,
                    skip_fk_filter=True,
                )
            except IntegrityError:
                # 安全弁: WHERE EXISTS で防げなかった予期しない FK 違反
                logger.warning(
                    "CK バッチ UPSERT で予期しない IntegrityError → 1 件ずつリトライ"
                )
                if self._trans is not None:
                    self._trans.rollback()
                self._trans = self._conn.begin()
                skipped = 0
                inserted = 0
                for rec in self._buffer:
                    try:
                        ins, _ = upsert_race_entry_stats_batch(
                            self._conn, [rec], use_copy=False
                        )
                        inserted += ins
                    except IntegrityError:
                        if self._trans is not None:
                            self._trans.rollback()
                        self._trans = self._conn.begin()
                        skipped += 1
                flushed = inserted
                fk_skipped = pre_filtered + skipped
            self._total_count += flushed
            self._uncommitted_count += flushed
            self._total_fk_skipped += fk_skipped
            self._buffer.clear()
            self._maybe_commit()
        finally:
            self._db_elapsed_total += time.monotonic() - t_start

    def _maybe_commit(self) -> None:
        """未コミット件数が閾値に達したらコミットする.

        モジュロ（%）ではなく閾値比較（>=）を使用し、
        フィルタによるスキップで件数がずれてもコミットが確実に発生するようにする。
        これによりトランザクションの長期化とロック保持を防止する。
        """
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
            logger.warning("DB 接続が失敗済みのため、未保存の CK レコードを破棄する")
            log_etl_error(
                None,
                process_name="StatsBuffer.close",
                error_type="DatabaseConnectionFailure",
                error_message="DB 接続が失敗済みのため、未保存の CK レコードを破棄",
                severity_level="ERROR",
                source_table="race_entry_stats",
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
        # サマリログ出力
        if self._total_fk_skipped > 0:
            logger.warning(
                "CK レコード合計 %d 件を FK 違反のためスキップ"
                "（races テーブルに対応するレースが存在しない）",
                self._total_fk_skipped,
            )
        logger.info(
            "CK 処理完了: %d 件保存, %d 件スキップ（FK 違反）",
            self._total_count,
            self._total_fk_skipped,
        )

    @property
    def total_count(self) -> int:
        """処理した総件数."""
        return self._total_count

    @property
    def total_fk_skipped(self) -> int:
        """FK 違反でスキップした総件数."""
        return self._total_fk_skipped

    @property
    def db_elapsed_total(self) -> float:
        """DB 書き込みに費やした合計時間（秒）."""
        return self._db_elapsed_total
