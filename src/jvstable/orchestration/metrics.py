"""メトリクス収集・出力モジュール.

ETL 処理のメトリクス（処理件数・経過時間など）を収集し、
JSON 形式でログに出力する。
"""

from __future__ import annotations

import json
import logging
from datetime import date
from typing import Any

logger = logging.getLogger(__name__)

# load-data メトリクス出力のプレフィックス（ログフィルタ用）。1 行 JSON。
METRICS_PREFIX = "METRICS "

# レコード種別 → 保存先テーブル（ログサマリ用）
RECORD_SPEC_TO_SAVE_TARGET: dict[str, str] = {
    "BR": "breeders",
    "BN": "owners",
    "KS": "jockeys",
    "CH": "trainers",
    "UM": "horses",
    "RC": "course_records",
    "CS": "courses",
    "HC": "training_records",
    "WC": "training_records",
    "RA": "races",
    "SE": "race_entries",
    "O1": "odds/odds_win_history",
    "O2": "odds",
    "O3": "odds",
    "O4": "odds",
    "HR": "payouts",
    "H1": "ticket_counts",
    "DM": "dm_mining_predictions",
    "TM": "tm_mining_predictions",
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
    incremental: bool,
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
        "incremental": incremental,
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
        incremental: bool,
    ) -> dict[str, Any]:
        """メトリクスを出力し、辞書を返す."""
        return emit_phase_metrics(
            phase=phase,
            elapsed_sec=elapsed_sec,
            start_date=start_date,
            end_date=end_date,
            incremental=incremental,
            record_count_by_spec=self._counts,
        )


def log_bottleneck_summary(
    phase: str,
    phase_elapsed: float,
    jv_gets_total_phase: float,
    *,
    parse_elapsed: float | None = None,
    db_elapsed: float | None = None,
) -> None:
    """フェーズ終了時にボトルネック監査サマリを DEBUG で出力する.

    Args:
        phase: フェーズ名（masters, races, odds, mining）
        phase_elapsed: フェーズ全体の経過時間（秒）
        jv_gets_total_phase: JV-Link読取の合計時間（秒）
        parse_elapsed: パース処理の合計時間（秒、オプション）
        db_elapsed: DB処理の合計時間（秒、オプション）
    """
    parse_plus_db_total = max(0.0, phase_elapsed - jv_gets_total_phase)
    if phase_elapsed <= 0:
        pct_jv = 0.0
        pct_parse_db = 0.0
    else:
        pct_jv = 100.0 * jv_gets_total_phase / phase_elapsed
        pct_parse_db = 100.0 * parse_plus_db_total / phase_elapsed
    main_cause = (
        "パース+DB" if parse_plus_db_total >= jv_gets_total_phase else "JV-Link読取"
    )
    logger.debug(
        "【ボトルネック監査サマリ】phase=%s: 合計 %s",
        phase,
        format_elapsed(phase_elapsed),
    )
    logger.debug(
        "  JV-Link読取 %s (%.1f%%), パース+DB %s (%.1f%%). 主因: %s",
        format_elapsed(jv_gets_total_phase),
        pct_jv,
        format_elapsed(parse_plus_db_total),
        pct_parse_db,
        main_cause,
    )
    if (
        phase in ("masters", "races")
        and parse_elapsed is not None
        and db_elapsed is not None
        and parse_plus_db_total > 0
    ):
        pct_parse = 100.0 * parse_elapsed / parse_plus_db_total
        pct_db = 100.0 * db_elapsed / parse_plus_db_total
        logger.info(
            "【パース vs DB】パース %s (%.1f%%), DB %s (%.1f%%)",
            format_elapsed(parse_elapsed),
            pct_parse,
            format_elapsed(db_elapsed),
            pct_db,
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
        "処理・保存サマリ（データ種別=%s, phase=%s）:",
        dataspec_label,
        phase,
    )
    for spec in sorted(record_count_by_spec.keys()):
        n = record_count_by_spec[spec]
        target = RECORD_SPEC_TO_SAVE_TARGET.get(spec, "（未対応）")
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
    if total_record_count is not None:
        logger.info(
            "データ読み込み完了（phase=%s）: %s/%s ファイル, %s/%s レコード（%s）",
            phase,
            reading_count,
            readcount,
            record_count,
            total_record_count,
            format_elapsed(phase_elapsed),
        )
    else:
        logger.info(
            "データ読み込み完了（phase=%s）: %s/%s ファイル, %s レコード（%s）",
            phase,
            reading_count,
            readcount,
            record_count,
            format_elapsed(phase_elapsed),
        )
