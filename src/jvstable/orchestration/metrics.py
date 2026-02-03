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
