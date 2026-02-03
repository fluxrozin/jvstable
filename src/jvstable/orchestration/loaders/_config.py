"""フェーズローダー共通の設定."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Callable, List, Literal, Optional

from sqlalchemy.engine import Engine


@dataclass
class LoadConfig:
    """データロード設定.

    各フェーズローダーに渡す共通設定をまとめる。
    """

    engine: Engine
    api: Any  # JRAVanAPI（型ヒントは循環インポート回避のため Any）
    start_date: date
    end_date: date
    courses: Optional[List[str]] = None
    use_setup: bool = False
    incremental: bool = False

    # 計算済みの値（load_race_data で設定）
    fromtime: str = ""
    race_fromtime: str = ""
    option: int = 1

    # コールバック（DataLoader のメソッド参照用）
    read_and_save_data: Optional[Callable[..., None]] = None
    wait_for_download: Optional[Callable[[int], None]] = None
    load_auxiliary_streams: Optional[Callable[..., None]] = None
    race_exists_cached: Optional[Callable[[Any, str], bool]] = None


@dataclass
class PhaseResult:
    """フェーズ実行結果."""

    phase: Literal["masters", "races", "odds", "mining"]
    elapsed_sec: float
    record_count_by_spec: dict[str, int]
    lastfiletimestamp: str = ""
