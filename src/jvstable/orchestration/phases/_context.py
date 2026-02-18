"""フェーズコンテキスト.

ETL 処理の各フェーズで使用するバッファと状態を管理するクラス。
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Callable, Dict, List, Literal, Optional, Tuple

from sqlalchemy.engine import Engine

from jvstable.orchestration.buffers import (
    BreedingBuffer,
    CoursesBuffer,
    MasterBuffer,
    MiningBuffer,
    OddsBuffer,
    RaceBuffer,
    StatsBuffer,
    TrainingBuffer,
)

logger = logging.getLogger(__name__)


@dataclass
class PhaseContext:
    """フェーズごとのバッファと状態を管理するコンテキスト.

    Attributes:
        engine: SQLAlchemy Engine
        phase: フェーズ種別（"races", "odds", "masters", "mining", "pedigree"）
        start_date: 開始日（日付フィルタ用）
        end_date: 終了日（日付フィルタ用）
        courses: 競馬場コードのリスト（フィルタ用、Noneの場合は全競馬場）
        current_dataspec: 現在読み込んでいるデータ種別（DIFF/DIFN/RACE/MING）
        masters_format: phase が "masters" のとき "old"（DIFF 用）または "new"（DIFN 用）
    """

    engine: Engine
    phase: Literal["races", "odds", "masters", "mining", "pedigree", "stats"]
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    courses: Optional[List[str]] = None
    current_dataspec: Optional[str] = None
    masters_format: Optional[Literal["old", "new"]] = None
    option: Optional[int] = None

    # バッファ（遅延初期化）
    race_buf: Optional[RaceBuffer] = field(default=None, init=False)
    training_buf: Optional[TrainingBuffer] = field(default=None, init=False)
    courses_buf: Optional[CoursesBuffer] = field(default=None, init=False)
    mining_buf: Optional[MiningBuffer] = field(default=None, init=False)
    master_buf: Optional[MasterBuffer] = field(default=None, init=False)
    breeding_buf: Optional[BreedingBuffer] = field(default=None, init=False)
    stats_buf: Optional[StatsBuffer] = field(default=None, init=False)
    odds_buf: Optional[OddsBuffer] = field(default=None, init=False)

    # 統計カウンター
    record_count: int = field(default=0, init=False)
    record_count_in_file: int = field(default=0, init=False)
    record_count_by_spec: Dict[str, int] = field(default_factory=dict, init=False)

    # パフォーマンス計測
    parse_elapsed_total: float = field(default=0.0, init=False)
    db_elapsed_total: float = field(default=0.0, init=False)

    # ファイル内行数（odds フェーズ用）
    odds_rows_in_file: int = field(default=0, init=False)
    odds_win_history_rows_in_file: int = field(default=0, init=False)
    payout_rows_in_file: int = field(default=0, init=False)

    # race_exists キャッシュ用コールバック（外部から注入）
    race_exists_cached: Optional[Callable[[Any, str], bool]] = field(
        default=None, init=False
    )

    # JG（除外情報）バッチバッファ: (race_id, horse_cd, exception_cd)
    _jg_updates: List[Tuple[str, str, str]] = field(default_factory=list, init=False)

    # YS（開催スケジュール）バッチバッファ
    _ys_records: List[Dict[str, Any]] = field(default_factory=list, init=False)

    # 診断用: 対象期間外スキップの DEBUG ログ回数（先頭 N 件のみ）
    _out_of_range_skip_log_count: int = field(default=0, init=False)

    def ensure_race_buffer(self) -> RaceBuffer:
        """RaceBuffer を遅延初期化して返す."""
        if self.race_buf is None:
            self.race_buf = RaceBuffer(
                self.engine,
                use_batch_transaction=(self.phase == "races"),
            )
        return self.race_buf

    def ensure_training_buffer(self) -> TrainingBuffer:
        """TrainingBuffer を遅延初期化して返す."""
        if self.training_buf is None:
            self.training_buf = TrainingBuffer(self.engine)
        return self.training_buf

    def ensure_courses_buffer(self) -> CoursesBuffer:
        """CoursesBuffer を遅延初期化して返す."""
        if self.courses_buf is None:
            self.courses_buf = CoursesBuffer(self.engine)
        return self.courses_buf

    def ensure_mining_buffer(self) -> MiningBuffer:
        """MiningBuffer を遅延初期化して返す."""
        if self.mining_buf is None:
            self.mining_buf = MiningBuffer(
                self.engine, race_exists_fn=self.race_exists_cached
            )
        return self.mining_buf

    def ensure_master_buffer(self) -> MasterBuffer:
        """MasterBuffer を遅延初期化して返す."""
        if self.master_buf is None:
            self.master_buf = MasterBuffer(self.engine)
        return self.master_buf

    def ensure_breeding_buffer(self) -> BreedingBuffer:
        """BreedingBuffer を遅延初期化して返す."""
        if self.breeding_buf is None:
            self.breeding_buf = BreedingBuffer(self.engine)
        return self.breeding_buf

    def ensure_stats_buffer(self) -> StatsBuffer:
        """StatsBuffer を遅延初期化して返す."""
        if self.stats_buf is None:
            self.stats_buf = StatsBuffer(self.engine)
        return self.stats_buf

    def ensure_odds_buffer(self) -> OddsBuffer:
        """OddsBuffer を遅延初期化して返す."""
        if self.odds_buf is None:
            if self.race_exists_cached is None:
                raise ValueError("race_exists_cached が設定されていない")
            self.odds_buf = OddsBuffer(self.engine, self.race_exists_cached)
        return self.odds_buf

    def increment_record_count(self, record_spec: str, count: int = 1) -> None:
        """レコードカウントを増やす."""
        self.record_count += count
        self.record_count_by_spec[record_spec] = (
            self.record_count_by_spec.get(record_spec, 0) + count
        )
        if self.phase == "masters":
            self.record_count_in_file += count

    def add_parse_elapsed(self, elapsed: float) -> None:
        """パース時間を加算."""
        self.parse_elapsed_total += elapsed

    def add_db_elapsed(self, elapsed: float) -> None:
        """DB時間を加算."""
        self.db_elapsed_total += elapsed

    def reset_file_counters(self) -> None:
        """ファイル切り替え時にカウンタをリセット."""
        self.record_count_in_file = 0
        self.odds_rows_in_file = 0
        self.odds_win_history_rows_in_file = 0
        self.payout_rows_in_file = 0

    def close_training_stream(self) -> None:
        """調教バッファをフラッシュし、コミット・クローズする."""
        if self.training_buf is None:
            return
        try:
            self.training_buf.close()
        except Exception:
            logger.exception("調教バッファのクローズに失敗しました")
            raise
        finally:
            self.training_buf = None

    def close_courses_stream(self) -> None:
        """コースバッファをフラッシュし、コミット・クローズする."""
        if self.courses_buf is None:
            return
        try:
            self.courses_buf.close()
        except Exception:
            logger.exception("コースバッファのクローズに失敗しました")
            raise
        finally:
            self.courses_buf = None

    def close_mining_stream(self) -> None:
        """マイニングバッファをフラッシュし、コミット・クローズする."""
        if self.mining_buf is None:
            return
        try:
            self.mining_buf.close()
        except Exception:
            logger.exception("マイニングバッファのクローズに失敗しました")
            raise
        finally:
            self.mining_buf = None

    def close_master_stream(self) -> None:
        """マスタバッファをフラッシュし、コミット・クローズする."""
        if self.master_buf is None:
            return
        try:
            self.master_buf.close()
        except Exception:
            logger.exception("マスタバッファのクローズに失敗しました")
            raise
        finally:
            self.master_buf = None

    def close_breeding_stream(self) -> None:
        """繁殖馬バッファをフラッシュし、コミット・クローズする."""
        if self.breeding_buf is None:
            return
        try:
            self.breeding_buf.close()
        except Exception:
            logger.exception("繁殖馬バッファのクローズに失敗しました")
            raise
        finally:
            self.breeding_buf = None

    def close_stats_stream(self) -> None:
        """出走別着度数バッファをフラッシュし、コミット・クローズする."""
        if self.stats_buf is None:
            return
        try:
            self.stats_buf.close()
        except Exception:
            logger.exception("出走別着度数バッファのクローズに失敗しました")
            raise
        finally:
            self.db_elapsed_total += (
                self.stats_buf.db_elapsed_total if self.stats_buf else 0.0
            )
            self.stats_buf = None

    def buffer_jg_update(self, race_id: str, horse_cd: str, exception_cd: str) -> None:
        """JG 除外情報をバッファに追加する."""
        self._jg_updates.append((race_id, horse_cd, exception_cd))

    def flush_jg_updates(self) -> None:
        """バッファ済み JG 除外情報を一括でDBに反映する."""
        if not self._jg_updates:
            return

        from jvstable.loaders.races.entries import update_exception_status_batch
        from jvstable.orchestration.buffers._base import tune_etl_session

        t0 = time.monotonic()
        with self.engine.begin() as conn:
            tune_etl_session(conn)
            update_exception_status_batch(conn, self._jg_updates)
        elapsed = time.monotonic() - t0
        logger.info(
            "JG 除外情報を一括更新: %d 件 (%.2fs)", len(self._jg_updates), elapsed
        )
        self.db_elapsed_total += elapsed
        self._jg_updates.clear()

    def close_jg_stream(self) -> None:
        """JG バッファをフラッシュする."""
        try:
            self.flush_jg_updates()
        except Exception:
            logger.exception("JG バッファのフラッシュに失敗しました")
            raise

    # ── YS（開催スケジュール）バッチ処理 ──

    _YS_FLUSH_INTERVAL = 500

    def buffer_ys_record(self, parsed: Dict[str, Any]) -> None:
        """YS レコードをバッファに追加し、閾値に達したらフラッシュする."""
        self._ys_records.append(parsed)
        if len(self._ys_records) >= self._YS_FLUSH_INTERVAL:
            self.flush_ys_records()

    def flush_ys_records(self) -> None:
        """バッファ済み YS レコードを一括で DB に反映する."""
        if not self._ys_records:
            return

        from jvstable.loaders.schedule import apply_ys_schedule
        from jvstable.orchestration.buffers._base import tune_etl_session

        t0 = time.monotonic()
        with self.engine.begin() as conn:
            tune_etl_session(conn)
            for rec in self._ys_records:
                apply_ys_schedule(conn, rec)
        elapsed = time.monotonic() - t0
        logger.info(
            "YS スケジュール情報を一括更新: %d 件 (%.2fs)",
            len(self._ys_records),
            elapsed,
        )
        self.db_elapsed_total += elapsed
        self._ys_records.clear()

    def close_ys_stream(self) -> None:
        """YS バッファをフラッシュする."""
        try:
            self.flush_ys_records()
        except Exception:
            logger.exception("YS バッファのフラッシュに失敗しました")
            raise

    def close_race_stream(self) -> None:
        """レースバッファをコミット・クローズする."""
        if self.race_buf is None:
            return
        try:
            self.race_buf.close()
        except Exception:
            logger.exception("レースバッファのクローズに失敗しました")
            raise
        finally:
            self.db_elapsed_total += (
                self.race_buf.db_elapsed_total if self.race_buf else 0.0
            )
            self.race_buf = None

    def close_odds_stream(self) -> None:
        """オッズバッファをフラッシュし、コミット・クローズする."""
        if self.odds_buf is None:
            return
        try:
            self.odds_buf.close()
        except Exception:
            logger.exception("オッズバッファのクローズに失敗しました")
            raise
        finally:
            self.odds_buf = None

    def close_all_streams(self) -> None:
        """すべてのバッファストリームをクローズする.

        1つのストリームのクローズに失敗しても、残りのストリームは
        確実にクローズする。最初に発生した例外を最後に送出する。
        """
        first_error: Optional[Exception] = None
        for close_fn in (
            self.close_jg_stream,
            self.close_ys_stream,
            self.close_training_stream,
            self.close_courses_stream,
            self.close_mining_stream,
            self.close_master_stream,
            self.close_breeding_stream,
            self.close_stats_stream,
            self.close_race_stream,
            self.close_odds_stream,
        ):
            try:
                close_fn()
            except Exception as e:
                if first_error is None:
                    first_error = e
        if first_error is not None:
            raise first_error

    def finalize(
        self,
        *,
        flush_race_buffer_callback: Optional[Callable[[], int]] = None,
    ) -> None:
        """フェーズ終了時のストリームクローズ処理を実行する.

        Args:
            flush_race_buffer_callback: RaceBuffer の残りをフラッシュする際のコールバック。
                戻り値は追加されたレコード数。
        """
        # RaceBuffer: 残りバッファをフラッシュしてコミット・クローズ
        if self.race_buf is not None:
            if self.race_buf.has_buffered_race and flush_race_buffer_callback:
                added = flush_race_buffer_callback()
                self.record_count += added
            self.close_race_stream()

        # odds フェーズ: 残りバッファをフラッシュし、接続をコミット・クローズ
        self.close_odds_stream()

        # phase=races 時: JG・YS・調教・コース・マイニングをフラッシュ
        if self.phase == "races":
            self.close_jg_stream()
            self.close_ys_stream()
            self.close_training_stream()
            self.close_courses_stream()
            self.close_mining_stream()
        # phase=mining 時: マイニングのみフラッシュ
        elif self.phase == "mining":
            self.close_mining_stream()
        # phase=odds: マイニングバッファが残っていればフラッシュ（安全策）
        elif self.phase == "odds" and self.mining_buf is not None:
            self.close_mining_stream()

        # phase=masters: マスタバッファをフラッシュ
        self.close_master_stream()
        # phase=pedigree: 繁殖馬バッファをフラッシュ
        self.close_breeding_stream()
        # phase=stats: 出走別着度数バッファをフラッシュ
        self.close_stats_stream()
