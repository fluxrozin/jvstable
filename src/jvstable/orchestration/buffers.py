"""バッファ管理クラス群.

ETL 処理で使用する各種バッファ（レース、オッズ、調教など）を管理する。
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from sqlalchemy.engine import Engine

from jvstable.loaders import courses as loaders_courses
from jvstable.loaders import masters as loaders_masters
from jvstable.loaders import mining as loaders_mining
from jvstable.loaders import odds as loaders_odds
from jvstable.loaders import races as loaders_races
from jvstable.loaders import training as loaders_training
from jvstable.orchestration.constants import (
    MASTER_BATCH_COMMIT_SIZE,
    MASTER_BATCH_UPSERT_SIZE,
    ODDS_BATCH_SIZE,
    ODDS_COMMIT_EVERY_BATCHES,
    ODDS_PARALLEL_MAX_WORKERS,
    ODDS_PARALLEL_THRESHOLD,
    RACES_BATCH_COMMIT_SIZE,
)

logger = logging.getLogger(__name__)

Conn = Any


class RaceBuffer:
    """レース・出走馬のバッファリングと一括保存を管理するクラス.

    RA（レース詳細）と SE（馬毎レース情報）をバッファリングし、
    レース単位でまとめて flush する。
    """

    def __init__(
        self,
        engine: Engine,
        *,
        batch_commit_size: int = RACES_BATCH_COMMIT_SIZE,
    ) -> None:
        """初期化.

        Args:
            engine: SQLAlchemy エンジン
            batch_commit_size: コミットするレース数の閾値
        """
        self.engine = engine
        self.batch_commit_size = batch_commit_size
        self._race_data: dict[str, Any] | None = None
        self._se_list: list[dict[str, Any]] = []
        self._conn: Any | None = None
        self._trans: Any | None = None
        self._flush_count = 0

    @property
    def has_buffered_race(self) -> bool:
        """バッファにレースがあるか."""
        return self._race_data is not None

    @property
    def current_race_id(self) -> str | None:
        """現在バッファしているレースID."""
        if self._race_data is None:
            return None
        race_id_data = self._race_data.get("race_id", {})
        year = race_id_data.get("year", "")
        jyo_cd = race_id_data.get("jyo_cd", "")
        kaiji = race_id_data.get("kaiji", "").zfill(2)
        nichiji = race_id_data.get("nichiji", "").zfill(2)
        race_num = race_id_data.get("race_num", "").zfill(2)
        if not all([year, jyo_cd, kaiji, nichiji, race_num]):
            return None
        return f"{year}{jyo_cd}{kaiji}{nichiji}{race_num}"

    def buffer_race(self, race_data: dict[str, Any]) -> None:
        """RA レコードをバッファにセットする.

        既にバッファがあれば先に flush する。
        """
        if self._race_data is not None:
            self.flush()
        self._race_data = race_data
        self._se_list = []

    def add_entry(self, se_data: dict[str, Any]) -> None:
        """SE レコードをバッファに追加する."""
        self._se_list.append(se_data)

    def flush(self) -> bool:
        """バッファしたレースと出走馬を DB に保存する.

        Returns:
            保存が行われた場合は True
        """
        if self._race_data is None:
            return False

        # 接続がなければ作成
        if self._conn is None:
            self._conn = self.engine.connect()
            self._trans = self._conn.begin()

        try:
            loaders_races.flush_race_and_entries(
                self.engine,
                self._race_data,
                self._se_list,
                conn=self._conn,
            )
            self._flush_count += 1

            # バッチサイズに達したらコミット
            if self._flush_count >= self.batch_commit_size:
                self._commit()

            return True
        finally:
            self._race_data = None
            self._se_list = []

    def _commit(self) -> None:
        """トランザクションをコミットし、新しいトランザクションを開始する."""
        if self._trans is not None and self._conn is not None:
            self._trans.commit()
            self._trans = self._conn.begin()
            self._flush_count = 0

    def close(self) -> None:
        """残りのバッファを flush し、接続をクローズする."""
        if self._race_data is not None:
            self.flush()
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
            self._flush_count = 0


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


class MiningBuffer:
    """マイニング予想のバッファリングと一括保存を管理するクラス.

    DM（タイム型）と TM（対戦型）をバッファリングし、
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
        self._dm_buffer: list[dict[str, Any]] = []
        self._tm_buffer: list[dict[str, Any]] = []
        self._conn: Any | None = None
        self._trans: Any | None = None
        self._total_count = 0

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
        """接続がなければ作成する."""
        if self._conn is None:
            self._conn = self.engine.connect()
            self._trans = self._conn.begin()

    def _flush_dm(self) -> None:
        """DM バッファを DB に保存する."""
        if not self._dm_buffer:
            return
        self._ensure_conn()
        loaders_mining.upsert_dm_mining_predictions_batch(self._conn, self._dm_buffer)
        self._total_count += len(self._dm_buffer)
        self._dm_buffer.clear()
        self._maybe_commit()

    def _flush_tm(self) -> None:
        """TM バッファを DB に保存する."""
        if not self._tm_buffer:
            return
        self._ensure_conn()
        loaders_mining.upsert_tm_mining_predictions_batch(self._conn, self._tm_buffer)
        self._total_count += len(self._tm_buffer)
        self._tm_buffer.clear()
        self._maybe_commit()

    def _maybe_commit(self) -> None:
        """コミット閾値に達したらコミットする."""
        if self._total_count % self.batch_commit_size == 0 and self._total_count > 0:
            self._commit()

    def _commit(self) -> None:
        """トランザクションをコミットする."""
        if self._trans is not None and self._conn is not None:
            self._trans.commit()
            self._trans = self._conn.begin()
            logger.debug("マイニング %s 行コミット", self.batch_commit_size)

    def close(self) -> None:
        """残りのバッファを flush し、接続をクローズする."""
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

    def add(self, record_spec: str, record: dict[str, Any]) -> None:
        """マスタレコードをバッファに追加する."""
        if record_spec not in self._buffers:
            return
        self._buffers[record_spec].append(record)
        if len(self._buffers[record_spec]) >= self.batch_upsert_size:
            self._flush_spec(record_spec)

    def _ensure_conn(self) -> None:
        """接続がなければ作成する."""
        if self._conn is None:
            self._conn = self.engine.connect()
            self._trans = self._conn.begin()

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
            loaders_masters.upsert_course_records_batch(self._conn, buf)
        self._total_count += len(buf)
        self._buffers[record_spec].clear()
        self._maybe_commit()

    def _maybe_commit(self) -> None:
        """コミット閾値に達したらコミットする."""
        if self._total_count % self.batch_commit_size == 0 and self._total_count > 0:
            self._commit()

    def _commit(self) -> None:
        """トランザクションをコミットする."""
        if self._trans is not None and self._conn is not None:
            self._trans.commit()
            self._trans = self._conn.begin()

    def flush_all(self) -> None:
        """全バッファを flush する."""
        for spec in self._buffers:
            self._flush_spec(spec)

    def close(self) -> None:
        """残りのバッファを flush し、接続をクローズする."""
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

    def add(self, record: dict[str, Any]) -> None:
        """コース情報をバッファに追加し、閾値に達したら flush する."""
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
        loaders_courses.upsert_courses_batch(self._conn, self._buffer)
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

    def _get_conn(self, i: int) -> Any:
        """i 番目の接続を返す。未作成なら遅延作成する。"""
        while len(self._connections) <= i:
            c = self.engine.connect()
            t = c.begin()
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
        self.flush_all()
        for c, t in self._connections:
            try:
                t.commit()
            except Exception:
                try:
                    t.rollback()
                except Exception:
                    pass
            finally:
                try:
                    c.close()
                except Exception:
                    pass
        self._connections.clear()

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
