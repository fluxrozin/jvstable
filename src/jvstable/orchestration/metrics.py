"""メトリクス収集・出力モジュール.

ETL 処理のメトリクス（処理件数・経過時間など）を収集し、
構造化ログで出力する。
"""

from __future__ import annotations

import functools
import time
from datetime import date
from typing import Any, Callable, ParamSpec, TypeVar

import structlog

logger = structlog.get_logger(__name__)

P = ParamSpec("P")
R = TypeVar("R")

# load-data メトリクス出力のイベント名（ログフィルタ用）
METRICS_PREFIX = "METRICS "

# レコード種別 → 保存先テーブル（ログサマリ用）
RECORD_SPEC_TO_SAVE_TARGET: dict[str, str] = {
    "BR": "breeders",
    "BN": "owners",
    "KS": "jockeys",
    "CH": "trainers",
    "UM": "horses",
    "HN": "breeding_horses",
    "RC": "course_records",
    "CS": "courses",
    "HC": "training_records",
    "WC": "training_records",
    "RA": "races",
    "SE": "race_entries",
    "JG": "race_entries(除外)",
    "O1": "odds/odds_win_history",
    "O2": "odds",
    "O3": "odds",
    "O4": "odds",
    "HR": "payouts",
    "H1": "races",
    "DM": "dm_mining_predictions",
    "TM": "tm_mining_predictions",
    "CK": "race_entry_stats",
}


def format_elapsed(seconds: float) -> str:
    """経過秒数を「日・時間・分・秒」形式の文字列に変換する.

    Args:
        seconds: 経過秒数（浮動小数）

    Returns:
        「N日 N時間 N分 N秒」形式。0の単位は省略する（秒は常に表示）。
    """
    if seconds < 0:
        return "0秒"
    days = int(seconds // 86400)
    remainder = seconds % 86400
    hours = int(remainder // 3600)
    remainder = remainder % 3600
    minutes = int(remainder // 60)
    secs = remainder % 60
    parts: list[str] = []
    if days > 0:
        parts.append(f"{days}日")
    if hours > 0:
        parts.append(f"{hours}時間")
    if minutes > 0:
        parts.append(f"{minutes}分")
    parts.append(f"{secs:.1f}秒")
    return " ".join(parts)


def emit_phase_metrics(
    phase: str,
    elapsed_sec: float,
    start_date: date,
    end_date: date,
    record_count_by_spec: dict[str, int] | None = None,
) -> dict[str, Any]:
    """phase 完了時のメトリクスを構造化ログで出力し、同じ内容の辞書を返す.

    CLI の run サマリ集計に利用する.
    """
    rcs = record_count_by_spec or {}
    metrics: dict[str, Any] = {
        "event": "phase_metrics",
        "phase": phase,
        "elapsed_sec": round(elapsed_sec, 2),
        "start_date": str(start_date),
        "end_date": str(end_date),
        "record_count_by_spec": dict(rcs),
    }
    logger.info(
        METRICS_PREFIX,
        phase=phase,
        elapsed=format_elapsed(elapsed_sec),
        start_date=str(start_date),
        end_date=str(end_date),
        record_count_by_spec=rcs,
    )
    return metrics


class MetricsCollector:
    """メトリクス収集クラス.

    レコード種別ごとの処理件数を集計する。
    """

    def __init__(self) -> None:
        """初期化."""
        self._counts: dict[str, int] = {}

    def increment(self, spec: str, count: int = 1) -> None:
        """レコード種別のカウントを増加させる.

        Args:
            spec: レコード種別（RA, SE, O1 など）
            count: 増加数（デフォルト 1）
        """
        self._counts[spec] = self._counts.get(spec, 0) + count

    def get_counts(self) -> dict[str, int]:
        """現在のカウントを返す."""
        return dict(self._counts)

    def reset(self) -> None:
        """カウントをリセットする."""
        self._counts.clear()

    def emit(
        self,
        phase: str,
        elapsed_sec: float,
        start_date: date,
        end_date: date,
    ) -> dict[str, Any]:
        """メトリクスを出力し、辞書を返す."""
        return emit_phase_metrics(
            phase=phase,
            elapsed_sec=elapsed_sec,
            start_date=start_date,
            end_date=end_date,
            record_count_by_spec=self._counts,
        )


_BANNER_LINE = "-" * 56


def _format_bottleneck(
    phase_elapsed: float,
    read_total: float,
    parse_elapsed: float | None = None,
    db_elapsed: float | None = None,
) -> str:
    """ボトルネック内訳を1行の文字列として返す."""
    if phase_elapsed <= 0:
        return ""
    if parse_elapsed is not None and db_elapsed is not None:
        pct_read = 100.0 * read_total / phase_elapsed
        pct_parse = 100.0 * parse_elapsed / phase_elapsed
        pct_db = 100.0 * db_elapsed / phase_elapsed
        return f"読取 {pct_read:.0f}%  パース {pct_parse:.0f}%  DB {pct_db:.0f}%"
    pct_read = 100.0 * read_total / phase_elapsed
    pct_process = 100.0 * (phase_elapsed - read_total) / phase_elapsed
    return f"読取 {pct_read:.0f}%  パースDB {pct_process:.0f}%"


def log_bottleneck_summary(
    phase: str,
    phase_elapsed: float,
    read_total: float,
    *,
    parse_elapsed: float | None = None,
    db_elapsed: float | None = None,
) -> None:
    """フェーズ終了時にボトルネック監査サマリを DEBUG ログに記録する.

    コンソール向けのサマリは ``log_phase_completion_banner()`` で統合出力する。
    このメソッドはログファイル向けの詳細記録として残す。
    """
    if phase_elapsed <= 0:
        logger.debug(
            "ボトルネック監査", phase=phase, elapsed=format_elapsed(phase_elapsed)
        )
        return

    if parse_elapsed is not None and db_elapsed is not None:
        other = max(0.0, phase_elapsed - read_total - parse_elapsed - db_elapsed)
        pct_read = 100.0 * read_total / phase_elapsed
        pct_parse = 100.0 * parse_elapsed / phase_elapsed
        pct_db = 100.0 * db_elapsed / phase_elapsed
        pct_other = 100.0 * other / phase_elapsed
        components = {
            "読取": read_total,
            "パース": parse_elapsed,
            "DB": db_elapsed,
            "その他": other,
        }
        main_cause = max(components, key=components.get)  # type: ignore[arg-type]
        logger.debug(
            "ボトルネック監査",
            phase=phase,
            elapsed=format_elapsed(phase_elapsed),
            読取=f"{format_elapsed(read_total)} ({pct_read:.1f}%)",
            パース=f"{format_elapsed(parse_elapsed)} ({pct_parse:.1f}%)",
            DB=f"{format_elapsed(db_elapsed)} ({pct_db:.1f}%)",
            その他=f"{format_elapsed(other)} ({pct_other:.1f}%)",
            主因=main_cause,
        )
    else:
        process_total = max(0.0, phase_elapsed - read_total)
        pct_read = 100.0 * read_total / phase_elapsed
        pct_process = 100.0 * process_total / phase_elapsed
        logger.debug(
            "ボトルネック監査",
            phase=phase,
            elapsed=format_elapsed(phase_elapsed),
            読取=f"{format_elapsed(read_total)} ({pct_read:.1f}%)",
            パースDB=f"{format_elapsed(process_total)} ({pct_process:.1f}%)",
        )


def log_processing_summary(
    dataspec_label: str,
    phase: str,
    record_count_by_spec: dict[str, int],
) -> None:
    """処理・保存サマリを DEBUG ログに記録する.

    コンソール向けのサマリは ``log_phase_completion_banner()`` で統合出力する。
    """
    if not record_count_by_spec:
        return
    summary = {
        f"{spec}→{RECORD_SPEC_TO_SAVE_TARGET.get(spec, '?')}": n
        for spec, n in sorted(record_count_by_spec.items())
    }
    logger.debug(
        "保存サマリ",
        dataspec=dataspec_label,
        phase=phase,
        **summary,
    )


def log_phase_completion(
    phase: str,
    reading_count: int,
    readcount: int,
    record_count: int,
    phase_elapsed: float,
    total_record_count: int | None = None,
    *,
    skipped_file_count: int = 0,
) -> None:
    """データ読み込み完了ログを DEBUG に記録する.

    コンソール向けのサマリは ``log_phase_completion_banner()`` で統合出力する。
    """
    rate_per_sec = record_count / phase_elapsed if phase_elapsed > 0 else 0.0
    records_str = (
        f"{record_count}/{total_record_count}"
        if total_record_count is not None
        else str(record_count)
    )
    extra: dict[str, Any] = {}
    unreached = readcount - reading_count
    if skipped_file_count > 0 or unreached > 0:
        processed = reading_count - skipped_file_count
        extra["内訳"] = (
            f"処理={processed} 対象外={skipped_file_count} 未到達={unreached}"
        )
    logger.debug(
        "フェーズ完了(詳細)",
        phase=phase,
        files=f"{reading_count}/{readcount}",
        records=records_str,
        rate=f"{rate_per_sec:.1f}/s",
        elapsed=format_elapsed(phase_elapsed),
        **extra,
    )


def log_phase_completion_banner(
    phase: str,
    dataspec_label: str,
    reading_count: int,
    readcount: int,
    record_count: int,
    phase_elapsed: float,
    read_total: float,
    record_count_by_spec: dict[str, int],
    *,
    parse_elapsed: float | None = None,
    db_elapsed: float | None = None,
    skipped_file_count: int = 0,
) -> None:
    """フェーズ完了サマリをバナー形式でコンソールに出力する.

    フェーズ完了・ボトルネック監査・保存サマリを1つのブロックに統合し、
    視認性を高める。
    """
    rate = record_count / phase_elapsed if phase_elapsed > 0 else 0.0
    save_parts = [
        f"{spec}->{RECORD_SPEC_TO_SAVE_TARGET.get(spec, '?')} {n:,}"
        for spec, n in sorted(record_count_by_spec.items())
    ]
    save_line = "  ".join(save_parts) if save_parts else "(なし)"
    bottleneck = _format_bottleneck(
        phase_elapsed, read_total, parse_elapsed, db_elapsed
    )

    unreached = readcount - reading_count
    processed = reading_count - skipped_file_count

    logger.info(_BANNER_LINE)
    logger.info(
        f"{phase.upper()} / {dataspec_label} 完了",
        elapsed=format_elapsed(phase_elapsed),
        records=f"{record_count:,}",
        rate=f"{rate:,.0f}/s",
    )
    logger.info(
        "ファイル",
        total=f"{reading_count}/{readcount}",
        処理=processed,
        対象外=skipped_file_count,
        未到達=unreached,
    )
    if bottleneck:
        logger.info("ボトルネック", 内訳=bottleneck)
    logger.info("保存", 内訳=save_line)
    logger.info(_BANNER_LINE)


def with_phase_metrics(
    phase: str,
    start_date: date | None = None,
    end_date: date | None = None,
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """フェーズ実行の経過時間とメトリクスを計測するデコレータ.

    デコレート対象の関数が dict[str, int] を返す場合、それを record_count_by_spec として扱う。

    Args:
        phase: フェーズ名（masters, races, odds, mining）
        start_date: 開始日（メトリクス出力用、オプション）
        end_date: 終了日（メトリクス出力用、オプション）

    Returns:
        デコレータ関数

    Example:
        @with_phase_metrics("races", date(2024, 1, 1), date(2024, 1, 31))
        def process_races(...) -> dict[str, int]:
            ...
            return {"RA": 100, "SE": 500}
    """

    def decorator(func: Callable[P, R]) -> Callable[P, R]:
        @functools.wraps(func)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            started_at = time.monotonic()
            logger.info("フェーズ開始", phase=phase)
            try:
                result = func(*args, **kwargs)
                elapsed = time.monotonic() - started_at
                record_counts: dict[str, int] = {}
                if isinstance(result, dict):
                    for k, v in result.items():
                        if isinstance(k, str) and isinstance(v, int):
                            record_counts[k] = v
                emit_phase_metrics(
                    phase=phase,
                    elapsed_sec=elapsed,
                    start_date=start_date or date.today(),
                    end_date=end_date or date.today(),
                    record_count_by_spec=record_counts if record_counts else None,
                )
                logger.info(
                    "フェーズ完了", phase=phase, elapsed=format_elapsed(elapsed)
                )
                return result
            except Exception:
                elapsed = time.monotonic() - started_at
                logger.error(
                    "フェーズ失敗", phase=phase, elapsed=format_elapsed(elapsed)
                )
                raise

        return wrapper

    return decorator


class PhaseMetricsContext:
    """フェーズメトリクスを計測するコンテキストマネージャ.

    with 文で使用し、フェーズの開始・終了時に自動でメトリクスを記録する。

    Example:
        with PhaseMetricsContext("races", start_date, end_date) as ctx:
            # フェーズ処理
            ctx.record_counts = {"RA": 100, "SE": 500}
    """

    def __init__(
        self,
        phase: str,
        start_date: date,
        end_date: date,
    ) -> None:
        """初期化."""
        self.phase = phase
        self.start_date = start_date
        self.end_date = end_date
        self.record_counts: dict[str, int] = {}
        self._started_at: float = 0.0

    def __enter__(self) -> "PhaseMetricsContext":
        """コンテキスト開始."""
        self._started_at = time.monotonic()
        logger.info("フェーズ開始", phase=self.phase)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: Any,
    ) -> None:
        """コンテキスト終了."""
        elapsed = time.monotonic() - self._started_at
        if exc_type is None:
            emit_phase_metrics(
                phase=self.phase,
                elapsed_sec=elapsed,
                start_date=self.start_date,
                end_date=self.end_date,
                record_count_by_spec=self.record_counts if self.record_counts else None,
            )
            logger.info(
                "フェーズ完了", phase=self.phase, elapsed=format_elapsed(elapsed)
            )
        else:
            logger.error(
                "フェーズ失敗", phase=self.phase, elapsed=format_elapsed(elapsed)
            )
