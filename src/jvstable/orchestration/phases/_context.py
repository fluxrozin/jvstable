"""フェーズコンテキスト.

ETL 処理の各フェーズで使用するバッファと状態を管理するクラス。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Callable, Dict, List, Literal, Optional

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
            self.mining_buf = MiningBuffer(self.engine)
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

        # phase=races 時: 調教・コース・マイニングをフラッシュ
        if self.phase == "races":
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
