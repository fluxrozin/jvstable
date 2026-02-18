"""オッズバッファ.

O1〜O4（オッズ）、HR/H1（単勝時系列）、払戻、票数をバッファリングし、
一定件数ごとに並列で一括 UPSERT する。
"""

from __future__ import annotations

import logging
from typing import Any, Callable

from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from jvstable.exceptions import DatabaseConnectionError
from jvstable.infra.error_logging import log_etl_error
from jvstable.loaders import odds as loaders_odds
from jvstable.orchestration.buffers._base import tune_etl_session
from jvstable.orchestration.constants import (
    ODDS_BATCH_SIZE,
    ODDS_COMMIT_EVERY_BATCHES,
)

logger = logging.getLogger(__name__)


class OddsBuffer:
    """オッズ・払戻・票数のバッファリングと一括保存を管理するクラス.

    O1〜O4（オッズ）、HR/H1（単勝時系列）、払戻、票数をバッファリングし、
    一定件数ごとに並列で一括 UPSERT する。
    """

    def __init__(
        self,
        engine: Engine,
        race_exists_fn: Callable[[Any, str], bool],
        *,
        batch_size: int = ODDS_BATCH_SIZE,
        commit_every_batches: int = ODDS_COMMIT_EVERY_BATCHES,
    ) -> None:
        """初期化.

        Args:
            engine: SQLAlchemy エンジン
            race_exists_fn: race_id が存在するか確認する関数
            batch_size: フラッシュするバッチサイズ
            commit_every_batches: コミットするバッチ回数
        """
        self.engine = engine
        self.race_exists_fn = race_exists_fn
        self.batch_size = batch_size
        self.commit_every_batches = commit_every_batches
        self._odds_buffer: list[dict[str, Any]] = []
        self._timeseries_buffer: list[dict[str, Any]] = []
        self._payout_buffer: list[dict[str, Any]] = []
        self._ticket_pool_buffer: list[tuple[str, dict[str, int], dict[str, int]]] = []
        self._conn: Any | None = None
        self._trans: Any | None = None
        self._batches_since_commit = 0
        self._conn_failed = False

    def _ensure_conn(self) -> Any:
        """接続を返す。未作成なら遅延作成する。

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
            self._batches_since_commit = 0
        return self._conn

    def _after_batch(self) -> None:
        """バッチ投入後に呼び、N回ごとにコミットする。"""
        if self._conn is None:
            return
        self._batches_since_commit += 1
        if self._batches_since_commit >= self.commit_every_batches:
            if self._trans is not None:
                self._trans.commit()
                self._trans = self._conn.begin()
            self._batches_since_commit = 0

    def _rollback_and_rebegin(self) -> None:
        """トランザクションをロールバックし、新しいトランザクションを開始する。"""
        if self._trans is not None:
            try:
                self._trans.rollback()
            except Exception:
                logger.debug("ロールバックに失敗", exc_info=True)
        if self._conn is not None:
            try:
                self._trans = self._conn.begin()
            except Exception:
                logger.warning("トランザクション再開に失敗。接続を失敗済みとしてマーク")
                self._conn_failed = True
                return
        self._batches_since_commit = 0

    def _flush_buffer(
        self,
        buf: list[dict[str, Any]],
        upsert_fn: Callable[..., None],
    ) -> None:
        """バッファを DB にフラッシュする。"""
        n = len(buf)
        try:
            conn = self._ensure_conn()
            upsert_fn(
                self.engine,
                buf,
                self.race_exists_fn,
                conn=conn,
            )
        except DatabaseConnectionError:
            raise
        except Exception:
            logger.exception(
                "フラッシュ中にエラーが発生（%d 行を破棄）。"
                "トランザクションをロールバックして復旧する",
                n,
            )
            self._rollback_and_rebegin()
            buf.clear()
            raise
        buf.clear()
        self._after_batch()

    def add_odds(self, row: dict[str, Any]) -> None:
        """オッズレコードをバッファに追加する。"""
        self._odds_buffer.append(row)
        if len(self._odds_buffer) >= self.batch_size:
            self._flush_buffer(self._odds_buffer, loaders_odds.upsert_odds_batch)

    def add_timeseries(self, row: dict[str, Any]) -> None:
        """単勝時系列レコードをバッファに追加する。"""
        self._timeseries_buffer.append(row)
        if len(self._timeseries_buffer) >= self.batch_size:
            self._flush_buffer(
                self._timeseries_buffer, loaders_odds.upsert_odds_win_history_batch
            )

    def add_payout(self, row: dict[str, Any]) -> None:
        """払戻レコードをバッファに追加する。"""
        self._payout_buffer.append(row)
        if len(self._payout_buffer) >= self.batch_size:
            self._flush_buffer(self._payout_buffer, loaders_odds.upsert_payout_batch)

    _TICKET_POOL_FLUSH_SIZE = 200

    def update_ticket_pools(
        self,
        race_id: str,
        totals: dict[str, int],
        refunds: dict[str, int],
    ) -> None:
        """races.post_ticket_pools をバッファに追加し、閾値で一括更新する."""
        if not totals:
            return
        self._ticket_pool_buffer.append((race_id, totals, refunds))
        if len(self._ticket_pool_buffer) >= self._TICKET_POOL_FLUSH_SIZE:
            self._flush_ticket_pools()

    def _flush_ticket_pools(self) -> None:
        """バッファ済み ticket pool 更新を一括実行する."""
        if not self._ticket_pool_buffer:
            return
        try:
            conn = self._ensure_conn()
            for race_id, totals, refunds in self._ticket_pool_buffer:
                loaders_odds.update_race_ticket_pools(conn, race_id, totals, refunds)
        except DatabaseConnectionError:
            raise
        except Exception:
            logger.exception(
                "post_ticket_pools の一括更新に失敗（%d 件）",
                len(self._ticket_pool_buffer),
            )
            self._rollback_and_rebegin()
        self._ticket_pool_buffer.clear()
        self._after_batch()

    def flush_all(self) -> None:
        """全バッファを flush する。"""
        if self._odds_buffer:
            self._flush_buffer(self._odds_buffer, loaders_odds.upsert_odds_batch)
        if self._timeseries_buffer:
            self._flush_buffer(
                self._timeseries_buffer, loaders_odds.upsert_odds_win_history_batch
            )
        if self._payout_buffer:
            self._flush_buffer(self._payout_buffer, loaders_odds.upsert_payout_batch)
        if self._ticket_pool_buffer:
            self._flush_ticket_pools()

    def close(self) -> None:
        """残りのバッファを flush し、接続をクローズする。"""
        if self._conn_failed:
            logger.warning("DB 接続が失敗済みのため、未保存のオッズレコードを破棄する")
            log_etl_error(
                None,
                process_name="OddsBuffer.close",
                error_type="DatabaseConnectionFailure",
                error_message="DB 接続が失敗済みのため、未保存のオッズレコードを破棄",
                severity_level="ERROR",
                source_table="odds",
            )
            if self._conn is not None:
                try:
                    self._conn.close()
                except Exception:
                    pass
            self._conn = None
            self._trans = None
            return
        first_error: Exception | None = None
        try:
            self.flush_all()
        except Exception as e:
            first_error = e
        if self._trans is not None:
            try:
                if first_error is None:
                    self._trans.commit()
                else:
                    self._trans.rollback()
            except Exception as e:
                if first_error is None:
                    first_error = e
                logger.exception("オッズ接続のコミット/ロールバックに失敗しました")
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception as e:
                if first_error is None:
                    first_error = e
                logger.exception("オッズ接続のクローズに失敗しました")
        self._conn = None
        self._trans = None
        if first_error is not None:
            raise first_error

    @property
    def odds_count(self) -> int:
        """オッズバッファの現在の件数。"""
        return len(self._odds_buffer)

    @property
    def timeseries_count(self) -> int:
        """時系列バッファの現在の件数。"""
        return len(self._timeseries_buffer)

    @property
    def payout_count(self) -> int:
        """払戻バッファの現在の件数。"""
        return len(self._payout_buffer)
