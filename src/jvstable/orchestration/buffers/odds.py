"""オッズバッファ.

O1〜O4（オッズ）、HR/H1（単勝時系列）、払戻、票数をバッファリングし、
一定件数ごとに並列で一括 UPSERT する。
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from jvstable.exceptions import DatabaseConnectionError
from jvstable.loaders import odds as loaders_odds
from jvstable.orchestration.constants import (
    ODDS_BATCH_SIZE,
    ODDS_COMMIT_EVERY_BATCHES,
    ODDS_PARALLEL_MAX_WORKERS,
    ODDS_PARALLEL_THRESHOLD,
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
        parallel_threshold: int = ODDS_PARALLEL_THRESHOLD,
        parallel_max_workers: int = ODDS_PARALLEL_MAX_WORKERS,
    ) -> None:
        """初期化.

        Args:
            engine: SQLAlchemy エンジン
            race_exists_fn: race_id が存在するか確認する関数
            batch_size: フラッシュするバッチサイズ
            commit_every_batches: コミットするバッチ回数
            parallel_threshold: 並列分割する行数閾値
            parallel_max_workers: 最大並列ワーカー数
        """
        self.engine = engine
        self.race_exists_fn = race_exists_fn
        self.batch_size = batch_size
        self.commit_every_batches = commit_every_batches
        self.parallel_threshold = parallel_threshold
        self.parallel_max_workers = parallel_max_workers
        self._odds_buffer: list[dict[str, Any]] = []
        self._timeseries_buffer: list[dict[str, Any]] = []
        self._payout_buffer: list[dict[str, Any]] = []
        self._ticket_count_buffer: list[dict[str, Any]] = []
        self._connections: list[tuple[Any, Any]] = []
        self._batches_since_commit = 0
        self._conn_failed = False

    def _get_conn(self, i: int) -> Any:
        """i 番目の接続を返す。未作成なら遅延作成する。

        Raises:
            DatabaseConnectionError: DB に接続できない場合
        """
        if self._conn_failed:
            raise DatabaseConnectionError("DB 接続は既に失敗しているため再試行しない")
        while len(self._connections) <= i:
            try:
                c = self.engine.connect()
                t = c.begin()
            except SQLAlchemyError as e:
                self._conn_failed = True
                host = getattr(self.engine.url, "host", "?")
                port = getattr(self.engine.url, "port", "?")
                raise DatabaseConnectionError(
                    f"データベースに接続できません（{host}:{port}）。"
                    "PostgreSQL が起動しているか、接続設定を確認してください。"
                ) from e
            self._connections.append((c, t))
            if len(self._connections) == 1:
                self._batches_since_commit = 0
        return self._connections[i][0]

    def _after_batch(self) -> None:
        """バッチ投入後に呼び、N回ごとに全接続をコミットする。"""
        if not self._connections:
            return
        self._batches_since_commit += 1
        if self._batches_since_commit >= self.commit_every_batches:
            for idx in range(len(self._connections)):
                c, t = self._connections[idx]
                t.commit()
                self._connections[idx] = (c, c.begin())
            self._batches_since_commit = 0

    def _flush_parallel(
        self,
        buf: list[dict[str, Any]],
        upsert_fn: Callable[..., None],
    ) -> None:
        """行数に応じて1本または複数本で並列フラッシュする。"""
        n = len(buf)
        if n < self.parallel_threshold:
            n_workers = 1
        else:
            n_workers = min(
                max(2, n // self.parallel_threshold),
                self.parallel_max_workers,
            )
        if n_workers == 1:
            upsert_fn(
                self.engine,
                buf,
                self.race_exists_fn,
                conn=self._get_conn(0),
            )
        else:
            chunk_size = n // n_workers
            chunks = [
                buf[i * chunk_size : (i + 1) * chunk_size] for i in range(n_workers - 1)
            ]
            chunks.append(buf[(n_workers - 1) * chunk_size :])
            with ThreadPoolExecutor(max_workers=n_workers) as executor:
                futures = [
                    executor.submit(
                        upsert_fn,
                        self.engine,
                        ch,
                        self.race_exists_fn,
                        self._get_conn(i),
                    )
                    for i, ch in enumerate(chunks)
                ]
                for f in futures:
                    f.result()
        buf.clear()
        self._after_batch()

    def add_odds(self, row: dict[str, Any]) -> None:
        """オッズレコードをバッファに追加する。"""
        self._odds_buffer.append(row)
        if len(self._odds_buffer) >= self.batch_size:
            self._flush_parallel(self._odds_buffer, loaders_odds.upsert_odds_batch)

    def add_timeseries(self, row: dict[str, Any]) -> None:
        """単勝時系列レコードをバッファに追加する。"""
        self._timeseries_buffer.append(row)
        if len(self._timeseries_buffer) >= self.batch_size:
            self._flush_parallel(
                self._timeseries_buffer, loaders_odds.upsert_odds_win_history_batch
            )

    def add_payout(self, row: dict[str, Any]) -> None:
        """払戻レコードをバッファに追加する。"""
        self._payout_buffer.append(row)
        if len(self._payout_buffer) >= self.batch_size:
            self._flush_parallel(self._payout_buffer, loaders_odds.upsert_payout_batch)

    def add_ticket_count(self, row: dict[str, Any]) -> None:
        """票数レコードをバッファに追加する。"""
        self._ticket_count_buffer.append(row)
        if len(self._ticket_count_buffer) >= self.batch_size:
            self._flush_parallel(
                self._ticket_count_buffer, loaders_odds.upsert_ticket_count_batch
            )

    def flush_all(self) -> None:
        """全バッファを flush する。"""
        if self._odds_buffer:
            self._flush_parallel(self._odds_buffer, loaders_odds.upsert_odds_batch)
        if self._timeseries_buffer:
            self._flush_parallel(
                self._timeseries_buffer, loaders_odds.upsert_odds_win_history_batch
            )
        if self._payout_buffer:
            self._flush_parallel(self._payout_buffer, loaders_odds.upsert_payout_batch)
        if self._ticket_count_buffer:
            self._flush_parallel(
                self._ticket_count_buffer, loaders_odds.upsert_ticket_count_batch
            )

    def close(self) -> None:
        """残りのバッファを flush し、接続をクローズする。"""
        if self._conn_failed:
            logger.warning("DB 接続が失敗済みのため、未保存のオッズレコードを破棄する")
            for c, _t in self._connections:
                try:
                    c.close()
                except Exception:
                    pass
            self._connections.clear()
            return
        first_error: Exception | None = None
        self.flush_all()
        for c, t in self._connections:
            try:
                t.commit()
            except Exception as e:
                if first_error is None:
                    first_error = e
                logger.exception("オッズ接続のコミットに失敗しました")
                try:
                    t.rollback()
                except Exception as rollback_err:
                    logger.exception(
                        "オッズ接続のロールバックに失敗しました: %s", rollback_err
                    )
            finally:
                try:
                    c.close()
                except Exception as e:
                    if first_error is None:
                        first_error = e
                    logger.exception("オッズ接続のクローズに失敗しました")
        self._connections.clear()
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

    @property
    def ticket_count_count(self) -> int:
        """票数バッファの現在の件数。"""
        return len(self._ticket_count_buffer)
