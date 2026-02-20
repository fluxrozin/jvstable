"""フェーズローダー共通の設定."""

from __future__ import annotations

from contextlib import contextmanager
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any, Callable, List, Literal, Optional

import structlog
from sqlalchemy.engine import Engine

if TYPE_CHECKING:
    from jvstable.core.models import ReadAndSaveOptions

_phase_log = structlog.get_logger("jvstable.orchestration.phase")


@contextmanager
def phase_context(
    phase: str,
    *,
    dataspec: str | None = None,
    resumed: bool = False,
) -> Iterator[None]:
    """フェーズコンテキストを contextvars にバインドする.

    with ブロック内の全ログに自動的に phase= が付与される。
    """
    ctx: dict[str, Any] = {"phase": phase}
    if dataspec:
        ctx["dataspec"] = dataspec
    if resumed:
        ctx["resumed"] = True
    structlog.contextvars.bind_contextvars(**ctx)
    try:
        yield
    finally:
        structlog.contextvars.unbind_contextvars("phase", "dataspec", "resumed")


def log_phase_start(
    phase: str,
    *,
    dataspec: str | None = None,
    files: int | None = None,
    option: int | None = None,
    resumed: bool = False,
    resume_file: int | None = None,
) -> None:
    """フェーズ/ストリーム開始を目立つ形でログ出力する."""
    kw: dict[str, Any] = {}
    if dataspec:
        kw["dataspec"] = dataspec
    if files is not None:
        kw["files"] = files
    if option is not None:
        kw["option"] = option
    if resumed:
        kw["resumed"] = True
    if resume_file is not None:
        kw["resume_from"] = resume_file

    sep = f"{'=' * 20} {phase.upper()}"
    if dataspec:
        sep += f" / {dataspec}"
    if resumed:
        sep += " (RESUME)"
    sep += f" {'=' * 20}"
    _phase_log.info(sep, **kw)


def log_phase_error(phase: str, msg: str, **kw: Any) -> None:
    """フェーズ内エラーを目立つ形でログ出力する."""
    _phase_log.error(f"[ERROR] {msg}", phase=phase, **kw)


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

    # 並列パイプライン: C# が書き込み中の JSONL を tail-f で読み取る
    tail_mode: bool = False
    writer_pid: Optional[int] = None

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
