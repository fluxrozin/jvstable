"""フェーズローダー共通の設定."""

from __future__ import annotations

from dataclasses import dataclass, field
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
    phase: Literal["masters", "races", "odds", "mining"]
    courses: Optional[List[str]] = None
    use_setup: bool = False
    incremental: bool = False

    # 計算済みの値（_prepare_load_config で設定）
    fromtime: str = ""
    fromtime_masters: str = ""  # masters フェーズ用（incremental 時）
    race_fromtime: str = ""
    option: int = 1

    # masters フェーズ用オプション
    option_masters: int = field(default=1, init=False)

    # コールバック（DataLoader のメソッド参照用）
    read_and_save_data: Optional[Callable[..., None]] = None
    wait_for_download: Optional[Callable[[int], None]] = None
    load_auxiliary_streams: Optional[Callable[..., None]] = None
    race_exists_cached: Optional[Callable[[Any, str], bool]] = None

    def __post_init__(self) -> None:
        """初期化後の処理."""
        # option_masters は use_setup に基づいて設定
        self.option_masters = 4 if self.use_setup else 1


@dataclass
class PhaseResult:
    """フェーズ実行結果."""

    phase: Literal["masters", "races", "odds", "mining"]
    elapsed_sec: float
    record_count_by_spec: dict[str, int]
    lastfiletimestamp: str = ""
