"""共通の型定義（循環参照の予防用）.

パッケージ間で共有する TypedDict / Protocol / type alias をここに定義する。
data_loader と orchestration の両方から参照する型を置くことで、
下位レイヤーが上位を import する循環を防ぐ。
"""

from __future__ import annotations

from typing import Literal

# フェーズ種別（load_race_data, LoadConfig, PhaseContext, 各フェーズローダーで共通）
PhaseLiteral = Literal["masters", "races", "stats", "odds", "mining", "pedigree"]

# マスタフォーマット（DIFF=old / DIFN=new）。PhaseContext, _read_and_save_data で使用
MastersFormatLiteral = Literal["old", "new"]

__all__ = [
    "PhaseLiteral",
    "MastersFormatLiteral",
]
