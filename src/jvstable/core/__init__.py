"""基盤モジュール群（retry, types, models）を提供する core パッケージ.

JRAVanAPI は外部システム（JV-Link COM）との接続を担当するため、
infra/ パッケージに配置。利用時は `from jvstable.infra import JRAVanAPI` を使用する。
"""

from jvstable.core.models import ReadAndSaveOptions
from jvstable.core.retry import with_retry
from jvstable.core.types import MastersFormatLiteral, PhaseLiteral

__all__ = [
    # types（循環参照回避用）
    "PhaseLiteral",
    "MastersFormatLiteral",
    # models（共有 dataclass）
    "ReadAndSaveOptions",
    # retry
    "with_retry",
]
