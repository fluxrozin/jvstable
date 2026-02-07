"""スクレイピングモジュール.

Webサイトからデータを取得し、JV-Dataの欠損を補完する。
Dockerコンテナ内での実行を想定している。
"""

from .browser import BrowserManager
from .profiles import (
    KEIBABOOK_PROFILE,
    NETKEIBA_PROFILE,
    SiteProfile,
    apply_profile_to_config,
    get_profile,
)
from .vpn import NordVPNManager

__all__ = [
    "BrowserManager",
    "KEIBABOOK_PROFILE",
    "NETKEIBA_PROFILE",
    "NordVPNManager",
    "SiteProfile",
    "apply_profile_to_config",
    "get_profile",
]
