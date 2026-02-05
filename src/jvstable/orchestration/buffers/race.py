"""レースバッファ.

RA（レース詳細）と SE（馬毎レース情報）をバッファリングし、
レース単位でまとめて flush する。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.engine import Engine

from jvstable.loaders import races as loaders_races
from jvstable.orchestration.constants import RACES_BATCH_COMMIT_SIZE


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
        use_batch_transaction: bool = True,
    ) -> None:
        """初期化.

        Args:
            engine: SQLAlchemy エンジン
            batch_commit_size: コミットするレース数の閾値
            use_batch_transaction: バッチトランザクションを使用するか
        """
        self.engine = engine
        self.batch_commit_size = batch_commit_size
        self.use_batch_transaction = use_batch_transaction
        self._race_data: dict[str, Any] | None = None
        self._se_list: list[dict[str, Any]] = []
        self._conn: Any | None = None
        self._trans: Any | None = None
        self._flush_count = 0
        self._total_flush_count = 0
        self._db_elapsed_total = 0.0
        # バッチ内で処理したrace_idを蓄積（sync_race_entries_redundant_batch用）
        self._pending_race_ids: list[str] = []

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

    @property
    def buffered_race_data(self) -> dict[str, Any] | None:
        """現在バッファしているレースデータ."""
        return self._race_data

    @property
    def buffered_se_count(self) -> int:
        """現在バッファしている出走馬の数."""
        return len(self._se_list)

    @property
    def total_flush_count(self) -> int:
        """フラッシュした総レース数."""
        return self._total_flush_count

    @property
    def db_elapsed_total(self) -> float:
        """DB 書き込みに費やした合計時間（秒）."""
        return self._db_elapsed_total

    def buffer_race(self, race_data: dict[str, Any]) -> int:
        """RA レコードをバッファにセットする.

        既にバッファがあれば先に flush する。

        Returns:
            フラッシュされたレコード数（レース1 + 出走馬N）。フラッシュなしは0。
        """
        flushed_count = 0
        if self._race_data is not None:
            se_count = len(self._se_list)
            if self.flush():
                flushed_count = 1 + se_count
        self._race_data = race_data
        self._se_list = []
        return flushed_count

    def add_entry(self, se_data: dict[str, Any]) -> None:
        """SE レコードをバッファに追加する."""
        self._se_list.append(se_data)

    def clear_buffer(self) -> None:
        """バッファをクリアする（フラッシュせずに破棄）."""
        self._race_data = None
        self._se_list = []

    def flush(self) -> bool:
        """バッファしたレースと出走馬を DB に保存する.

        Returns:
            保存が行われた場合は True
        """
        import time

        if self._race_data is None:
            return False

        t_start = time.monotonic()

        if self.use_batch_transaction:
            # バッチトランザクションモード: 接続がなければ作成
            if self._conn is None:
                self._conn = self.engine.connect()
                self._trans = self._conn.begin()

            try:
                # skip_redundant_sync=True でフラッシュし、コミット時にバッチ同期
                flushed_race_id = loaders_races.flush_race_and_entries(
                    self.engine,
                    self._race_data,
                    self._se_list,
                    conn=self._conn,
                    skip_redundant_sync=True,
                )
                if flushed_race_id:
                    self._pending_race_ids.append(flushed_race_id)
                self._flush_count += 1
                self._total_flush_count += 1

                # バッチサイズに達したらコミット
                if self._flush_count >= self.batch_commit_size:
                    self._commit()

                return True
            finally:
                self._db_elapsed_total += time.monotonic() - t_start
                self._race_data = None
                self._se_list = []
        else:
            # 非バッチモード: 毎回新しいトランザクション（skip不要）
            try:
                loaders_races.flush_race_and_entries(
                    self.engine,
                    self._race_data,
                    self._se_list,
                )
                self._total_flush_count += 1
                return True
            finally:
                self._db_elapsed_total += time.monotonic() - t_start
                self._race_data = None
                self._se_list = []

    def _commit(self) -> None:
        """トランザクションをコミットし、新しいトランザクションを開始する."""
        if self._trans is not None and self._conn is not None:
            # コミット前にバッチで sync_race_entries_redundant を実行
            if self._pending_race_ids:
                loaders_races.sync_race_entries_redundant_batch(
                    self._conn, self._pending_race_ids
                )
                self._pending_race_ids = []
            self._trans.commit()
            self._trans = self._conn.begin()
            self._flush_count = 0

    def close(self) -> None:
        """残りのバッファを flush し、接続をクローズする."""
        if self._race_data is not None:
            self.flush()
        if self._trans is not None:
            try:
                # 残りのrace_idsをバッチ同期
                if self._pending_race_ids and self._conn is not None:
                    loaders_races.sync_race_entries_redundant_batch(
                        self._conn, self._pending_race_ids
                    )
                    self._pending_race_ids = []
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
            self._pending_race_ids = []
