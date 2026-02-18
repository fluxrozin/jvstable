"""メトリクス収集・出力モジュール.

ETL 処理のメトリクス（処理件数・経過時間など）を収集し、
JSON 形式でログに出力する。
"""

from __future__ import annotations

import functools
import json
import logging
import time
from datetime import date
from typing import Any, Callable, ParamSpec, TypeVar

logger = logging.getLogger(__name__)

P = ParamSpec("P")
R = TypeVar("R")

# load-data メトリクス出力のプレフィックス（ログフィルタ用）。1 行 JSON。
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
    """phase 完了時のメトリクスを JSON 1 行でログに出力し、同じ内容の辞書を返す.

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
    logger.info("%s%s", METRICS_PREFIX, json.dumps(metrics, ensure_ascii=False))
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


def log_bottleneck_summary(
    phase: str,
    phase_elapsed: float,
    read_total: float,
    *,
    parse_elapsed: float | None = None,
    db_elapsed: float | None = None,
) -> None:
    """フェーズ終了時にボトルネック監査サマリを出力する.

    Args:
        phase: フェーズ名（masters, races, odds, mining）
        phase_elapsed: フェーズ全体の経過時間（秒）
        read_total: レコード読取の合計時間（秒）。JSONL デコードまたは JV-Link 読取。
        parse_elapsed: パース処理の合計時間（秒、オプション）
        db_elapsed: DB処理の合計時間（秒、オプション）
    """
    logger.debug(
        "【ボトルネック監査サマリ】phase=%s: 合計 %s",
        phase,
        format_elapsed(phase_elapsed),
    )
    if phase_elapsed <= 0:
        return

    if parse_elapsed is not None and db_elapsed is not None:
        other = max(0.0, phase_elapsed - read_total - parse_elapsed - db_elapsed)
        pct_read = 100.0 * read_total / phase_elapsed
        pct_parse = 100.0 * parse_elapsed / phase_elapsed
        pct_db = 100.0 * db_elapsed / phase_elapsed
        pct_other = 100.0 * other / phase_elapsed
        logger.info(
            "  読取 %s (%.1f%%), パース %s (%.1f%%), "
            "DB %s (%.1f%%), その他 %s (%.1f%%)",
            format_elapsed(read_total),
            pct_read,
            format_elapsed(parse_elapsed),
            pct_parse,
            format_elapsed(db_elapsed),
            pct_db,
            format_elapsed(other),
            pct_other,
        )
        components = {
            "読取": read_total,
            "パース": parse_elapsed,
            "DB": db_elapsed,
            "その他": other,
        }
        main_cause = max(components, key=components.get)  # type: ignore[arg-type]
        logger.info("  主因: %s", main_cause)
    else:
        process_total = max(0.0, phase_elapsed - read_total)
        pct_read = 100.0 * read_total / phase_elapsed
        pct_process = 100.0 * process_total / phase_elapsed
        logger.debug(
            "  読取 %s (%.1f%%), パース+DB %s (%.1f%%)",
            format_elapsed(read_total),
            pct_read,
            format_elapsed(process_total),
            pct_process,
        )


def log_processing_summary(
    dataspec_label: str,
    phase: str,
    record_count_by_spec: dict[str, int],
) -> None:
    """処理・保存サマリをログ出力する.

    Args:
        dataspec_label: データ種別ラベル（DIFF/DIFN/RACE 等）
        phase: フェーズ名（masters, races, odds, mining）
        record_count_by_spec: レコード種別ごとの件数辞書
    """
    if not record_count_by_spec:
        return
    logger.info(
        "処理・保存サマリ(データ種別=%s, phase=%s):",
        dataspec_label,
        phase,
    )
    for spec in sorted(record_count_by_spec.keys()):
        n = record_count_by_spec[spec]
        target = RECORD_SPEC_TO_SAVE_TARGET.get(spec, "(未対応)")
        logger.info("  %s → %s %s件", spec, target, n)


def log_phase_completion(
    phase: str,
    reading_count: int,
    readcount: int,
    record_count: int,
    phase_elapsed: float,
    total_record_count: int | None = None,
) -> None:
    """データ読み込み完了ログを出力する.

    Args:
        phase: フェーズ名
        reading_count: 読み込んだファイル数
        readcount: 予定ファイル数
        record_count: 処理したレコード数
        phase_elapsed: フェーズ経過時間（秒）
        total_record_count: 全体レコード数（指定時のみ表示）
    """
    rate_per_sec = record_count / phase_elapsed if phase_elapsed > 0 else 0.0
    if total_record_count is not None:
        logger.info(
            "(phase=%s) 完了: %s/%s ファイル, %s/%s レコード (%.1f 件/秒, %s)",
            phase,
            reading_count,
            readcount,
            record_count,
            total_record_count,
            rate_per_sec,
            format_elapsed(phase_elapsed),
        )
    else:
        logger.info(
            "(phase=%s) 完了: %s/%s ファイル, %s レコード (%.1f 件/秒, %s)",
            phase,
            reading_count,
            readcount,
            record_count,
            rate_per_sec,
            format_elapsed(phase_elapsed),
        )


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
            logger.info("フェーズ開始: %s", phase)
            try:
                result = func(*args, **kwargs)
                elapsed = time.monotonic() - started_at
                # 戻り値が dict[str, int] の場合は record_count_by_spec として扱う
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
                    "フェーズ完了: %s (%s)",
                    phase,
                    format_elapsed(elapsed),
                )
                return result
            except Exception:
                elapsed = time.monotonic() - started_at
                logger.error(
                    "フェーズ失敗: %s (%s)",
                    phase,
                    format_elapsed(elapsed),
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
        logger.info("フェーズ開始: %s", self.phase)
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
                "フェーズ完了: %s (%s)",
                self.phase,
                format_elapsed(elapsed),
            )
        else:
            logger.error(
                "フェーズ失敗: %s (%s)",
                self.phase,
                format_elapsed(elapsed),
            )
