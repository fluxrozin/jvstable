"""レースバッファ.

RA（レース詳細）と SE（馬毎レース情報）をバッファリングし、
レース単位でまとめて flush する。
"""

from __future__ import annotations

import logging
import time
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from jvstable.exceptions import DatabaseConnectionError
from jvstable.infra.error_logging import log_etl_error
from jvstable.loaders import masters as loaders_masters
from jvstable.loaders import races as loaders_races
from jvstable.orchestration.constants import RACES_BATCH_COMMIT_SIZE

logger = logging.getLogger(__name__)


class RaceBuffer:
    """レース・出走馬のバッファリングと一括保存を管理するクラス.

    RA（レース詳細）と SE（馬毎レース情報）をバッファリングし、
    レース単位でまとめて flush する。

    最適化: バッチコミット単位で以下を一括処理
    - ゴーストレコード作成（ensure_stub_masters_for_race_entries_batch）
    - 騎手・調教師名取得（fetch_jockey_trainer_names_with_cache）
    - races UPSERT（upsert_races_batch）
    - race_entries UPSERT（upsert_race_entries_batch）
    - 冗長フィールド同期（sync_race_entries_redundant_batch）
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
        # バッチ内で処理したデータを蓄積（バッチ最適化用）
        self._pending_race_ids: list[str] = []
        self._pending_race_params: list[dict[str, Any]] = []
        self._pending_se_lists: list[list[dict[str, Any]]] = []
        self._conn_failed = False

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
        """バッファしたレースと出走馬をペンディングキューに追加する.

        実際のDB保存はバッチサイズに達したときに _commit() で行う。

        Returns:
            保存が行われた場合は True
        """
        if self._race_data is None:
            return False

        t_start = time.monotonic()

        if self.use_batch_transaction:
            # バッチトランザクションモード: 接続がなければ作成
            if self._conn_failed:
                raise DatabaseConnectionError(
                    "DB 接続は既に失敗しているため再試行しない"
                )
            if self._conn is None:
                try:
                    self._conn = self.engine.connect()
                    self._trans = self._conn.begin()
                except SQLAlchemyError as e:
                    self._conn_failed = True
                    host = getattr(self.engine.url, "host", "?")
                    port = getattr(self.engine.url, "port", "?")
                    raise DatabaseConnectionError(
                        f"データベースに接続できません（{host}:{port}）。"
                        "PostgreSQL が起動しているか、接続設定を確認してください。"
                    ) from e

            try:
                # race_params を構築してペンディングに追加
                race_params = loaders_races.build_race_params(
                    self._conn, self._race_data
                )
                if race_params:
                    race_id = race_params["race_id"]
                    self._pending_race_ids.append(race_id)
                    self._pending_race_params.append(race_params)
                    self._pending_se_lists.append(list(self._se_list))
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
            # 非バッチモード: 毎回新しいトランザクション（従来互換）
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
        """トランザクションをコミットし、新しいトランザクションを開始する.

        バッチ最適化: 蓄積したデータを一括で処理
        1. ゴーストレコード作成（1回のバッチ処理）
        2. 騎手・調教師名取得（キャッシュ併用、1回のDB問い合わせ）
        3. races UPSERT（1回のバッチ処理）
        4. race_entries UPSERT（レースごとだが、名前取得は不要）
        5. 冗長フィールド同期（1回のバッチ処理）
        """
        if self._trans is None or self._conn is None:
            return
        if not self._pending_race_ids:
            return

        # 重複race_idを除去（data_division='7' 優先、それ以外は後勝ち）
        # PostgreSQLのON CONFLICT DO UPDATEは同一バッチ内の重複を許容しないため
        # 順延レース等で同一race_idに div='7'（確定）と div='9'（番組）の両方がある場合、
        # div='7' は実際のレース日（正しい race_date）と成績データを持つため優先する
        seen: dict[str, int] = {}
        for i, race_id in enumerate(self._pending_race_ids):
            prev = seen.get(race_id)
            if prev is not None:
                prev_div = self._pending_race_params[prev].get("data_division")
                if prev_div == "7":
                    # 既に div='7'（確定データ）がある場合は置き換えない
                    continue
            seen[race_id] = i
        unique_indices = sorted(seen.values())

        self._pending_race_ids = [self._pending_race_ids[i] for i in unique_indices]
        self._pending_race_params = [
            self._pending_race_params[i] for i in unique_indices
        ]
        self._pending_se_lists = [self._pending_se_lists[i] for i in unique_indices]

        # 1. ゴーストレコード作成（バッチ）
        loaders_masters.ensure_stub_masters_for_race_entries_batch(
            self._conn, self._pending_se_lists
        )

        # 2. 騎手・調教師名取得（キャッシュ併用）
        jockey_name_map, trainer_name_map = (
            loaders_races.fetch_jockey_trainer_names_with_cache(
                self._conn, self._pending_se_lists
            )
        )

        # 3. races UPSERT（バッチ）
        loaders_races.upsert_races_batch(self._conn, self._pending_race_params)

        # 3.5. races.race_date を DB から取得し、race_entries 用の race_date を正規化
        #      代替開催等で data_division ごとに month_day が異なるケースに対応
        db_race_dates = _fetch_race_dates(self._conn, self._pending_race_ids)
        for i, race_id in enumerate(self._pending_race_ids):
            incoming_date = self._pending_race_params[i]["race_date"]
            db_date = db_race_dates.get(race_id)
            if db_date is not None and incoming_date != db_date:
                logger.info(
                    "race_date 正規化: race_id=%s incoming=%s → DB=%s",
                    race_id,
                    incoming_date,
                    db_date,
                )
                # stale entries（incoming の日付で登録された古い行）を削除
                _delete_stale_race_entries(self._conn, race_id, incoming_date)
                # race_params の race_date を DB の値に上書き
                self._pending_race_params[i]["race_date"] = db_date

        # 4. race_entries UPSERT（レースごと）
        for i, race_id in enumerate(self._pending_race_ids):
            race_params = self._pending_race_params[i]
            se_list = self._pending_se_lists[i]
            race_date = race_params["race_date"]
            course_cd = race_params["course_cd"]
            loaders_races.upsert_race_entries_batch(
                self._conn,
                race_id,
                race_date,
                course_cd,
                se_list,
                jockey_name_map=jockey_name_map,
                trainer_name_map=trainer_name_map,
            )

        # 5. 冗長フィールド同期（バッチ）
        loaders_races.sync_race_entries_redundant_batch(
            self._conn, self._pending_race_ids
        )

        # コミット
        self._trans.commit()
        self._trans = self._conn.begin()

        # ペンディングをクリア
        self._flush_count = 0
        self._pending_race_ids = []
        self._pending_race_params = []
        self._pending_se_lists = []

    def close(self) -> None:
        """残りのバッファを flush し、接続をクローズする."""
        if self._conn_failed:
            logger.warning("DB 接続が失敗済みのため、未保存のレースレコードを破棄する")
            log_etl_error(
                None,
                process_name="RaceBuffer.close",
                error_type="DatabaseConnectionFailure",
                error_message="DB 接続が失敗済みのため、未保存のレースレコードを破棄",
                severity_level="ERROR",
                source_table="races",
            )
            self._conn = None
            self._trans = None
            self._flush_count = 0
            self._pending_race_ids = []
            self._pending_race_params = []
            self._pending_se_lists = []
            return
        if self._race_data is not None:
            self.flush()
        # 残りのペンディングをコミット
        if (
            self._pending_race_ids
            and self._conn is not None
            and self._trans is not None
        ):
            self._commit()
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
            self._pending_race_ids = []
            self._pending_race_params = []
            self._pending_se_lists = []


def _fetch_race_dates(conn: Any, race_ids: list[str]) -> dict[str, str]:
    """races テーブルから race_date を一括取得する.

    Returns:
        {race_id: "YYYY-MM-DD"} の辞書
    """
    if not race_ids:
        return {}
    rows = conn.execute(
        text("SELECT race_id, race_date FROM races WHERE race_id = ANY(:race_ids)"),
        {"race_ids": race_ids},
    ).fetchall()
    return {str(row[0]): str(row[1]) for row in rows}


def _delete_stale_race_entries(conn: Any, race_id: str, stale_date: str) -> None:
    """指定した race_id + race_date の race_entries を削除する.

    代替開催等で race_date が変更された際に、旧日付の entries を除去する。
    """
    conn.execute(
        text(
            "DELETE FROM race_entries"
            " WHERE race_id = :race_id AND race_date = :race_date"
        ),
        {"race_id": race_id, "race_date": stale_date},
    )
