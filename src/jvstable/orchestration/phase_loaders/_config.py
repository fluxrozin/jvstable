"""フェーズローダー共通の設定."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any, Callable, List, Literal, Optional

from sqlalchemy.engine import Engine

if TYPE_CHECKING:
    from jvstable.core.models import ReadAndSaveOptions


@dataclass
class ExecutionContext:
    """実行時コンテキスト（コールバック群）.

    DataLoader のメソッド参照を保持し、フェーズローダーに渡す。
    設定（LoadConfig）とは分離し、実行時の振る舞いをここにまとめる。
    """

    read_and_save_data: Optional[Callable[["ReadAndSaveOptions"], None]] = None
    wait_for_download: Optional[Callable[[int], None]] = None
    load_auxiliary_streams: Optional[Callable[..., None]] = None
    race_exists_cached: Optional[Callable[[Any, str], bool]] = None


@dataclass
class LoadConfig:
    """データロード設定.

    各フェーズローダーに渡す共通設定をまとめる。
    """

    engine: Engine
    api: Any  # JRAVanAPI（型ヒントは循環インポート回避のため Any）
    start_date: date
    end_date: date
    phase: Literal["masters", "races", "stats", "odds", "mining", "pedigree"]
    courses: Optional[List[str]] = None
    use_setup: bool = False

    # 計算済みの値（_prepare_load_config で設定）
    fromtime: str = ""
    fromtime_masters: str = ""  # masters フェーズ用（watermark 差分取得）
    fromtime_pedigree: str = ""  # pedigree フェーズ用
    fromtime_stats: str = ""  # stats フェーズ用
    race_fromtime: str = ""
    option: int = 1

    # ダンプモード: C# が出力した JSONL ファイルのパス（data_loader が設定）
    dump_file: Optional[str] = None

    # masters フェーズ用オプション
    option_masters: int = field(default=1, init=False)

    # 実行時コンテキスト（コールバック群）
    ctx: Optional[ExecutionContext] = None

    # 後方互換: 個別コールバックプロパティ（ctx から委譲）
    @property
    def read_and_save_data(self) -> Optional[Callable[["ReadAndSaveOptions"], None]]:
        """データ読み込み・保存コールバック."""
        return self.ctx.read_and_save_data if self.ctx else None

    @property
    def wait_for_download(self) -> Optional[Callable[[int], None]]:
        """ダウンロード待機コールバック."""
        return self.ctx.wait_for_download if self.ctx else None

    @property
    def load_auxiliary_streams(self) -> Optional[Callable[..., None]]:
        """補助ストリームロードコールバック."""
        return self.ctx.load_auxiliary_streams if self.ctx else None

    @property
    def race_exists_cached(self) -> Optional[Callable[[Any, str], bool]]:
        """レース存在チェックコールバック."""
        return self.ctx.race_exists_cached if self.ctx else None

    def __post_init__(self) -> None:
        """初期化後の処理."""
        # option_masters は use_setup に基づいて設定
        self.option_masters = 4 if self.use_setup else 1


@dataclass
class PhaseResult:
    """フェーズ実行結果."""

    phase: Literal["masters", "races", "stats", "odds", "mining", "pedigree"]
    elapsed_sec: float
    record_count_by_spec: dict[str, int]
    lastfiletimestamp: str = ""
