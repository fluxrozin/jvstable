"""サイト別ブラウザプロファイル.

スクレイピング対象サイトに応じた User-Agent ローテーション、
ブラウザコンテキスト設定、および Referrer 偽装を提供する。

- netkeiba: PC サイト（デスクトップ UA + デスクトップ viewport）
- 競馬ブック: スマホサイト（モバイル UA + モバイル viewport）

起動ごとにプールからランダムに 1 つ選択し、セッション中は固定する。
Referrer はエントリーポイント用（検索エンジン）とサイト内遷移用の
2 種を使い分ける。
"""

from __future__ import annotations

import logging
import random
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .browser import BrowserConfig

logger = logging.getLogger(__name__)


class DeviceType(Enum):
    """デバイス種別."""

    DESKTOP = "desktop"
    MOBILE = "mobile"


@dataclass(frozen=True)
class DeviceFingerprint:
    """デバイス指紋.

    User-Agent 文字列と、それに整合する viewport・デバイス属性をセットで保持する。
    """

    user_agent: str
    viewport_width: int
    viewport_height: int
    device_scale_factor: float = 1.0
    is_mobile: bool = False
    has_touch: bool = False


@dataclass(frozen=True)
class SiteProfile:
    """サイト別ブラウザプロファイル.

    同一サイトへのアクセスで使用する指紋プール、Referrer プール、
    および共通設定を保持する。
    """

    name: str
    device_type: DeviceType
    fingerprints: tuple[DeviceFingerprint, ...]
    locale: str = "ja-JP"
    timezone: str = "Asia/Tokyo"
    entry_referrers: tuple[str, ...] = ()
    """エントリーポイント用 Referrer プール（検索エンジン等）.

    初回アクセス（ログインページ等）で使用する。
    起動時にプールからランダムに 1 つ選択され、
    ブラウザコンテキストの ``extra_http_headers["Referer"]`` に設定される。
    空タプルの場合は Referrer を設定しない。
    """
    internal_referrer: str | None = None
    """サイト内遷移用 Referrer.

    データ取得ページへの遷移時に ``page.goto(referer=...)`` で使用する。
    サイトのトップページや一覧ページからの遷移を模倣する。
    ``None`` の場合はコンテキストのデフォルト（entry_referrer）が適用される。
    """

    def select_fingerprint(self) -> DeviceFingerprint:
        """プールからランダムにデバイス指紋を 1 つ選択する."""
        return random.choice(self.fingerprints)

    def select_entry_referrer(self) -> str | None:
        """エントリーポイント用 Referrer をランダムに 1 つ選択する.

        Returns:
            選択された Referrer URL、またはプールが空の場合は ``None``
        """
        if not self.entry_referrers:
            return None
        return random.choice(self.entry_referrers)


# ---------------------------------------------------------------------------
# デスクトップ指紋プール（netkeiba 用）
# ---------------------------------------------------------------------------
_DESKTOP_FINGERPRINTS: tuple[DeviceFingerprint, ...] = (
    # Chrome 131 – Windows 10/11, 1920x1080
    DeviceFingerprint(
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
        viewport_width=1920,
        viewport_height=1080,
    ),
    # Chrome 130 – Windows, 1366x768
    DeviceFingerprint(
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/130.0.0.0 Safari/537.36"
        ),
        viewport_width=1366,
        viewport_height=768,
    ),
    # Edge 131 – Windows, 1536x864
    DeviceFingerprint(
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0"
        ),
        viewport_width=1536,
        viewport_height=864,
    ),
    # Chrome 131 – macOS, 1440x900
    DeviceFingerprint(
        user_agent=(
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
        viewport_width=1440,
        viewport_height=900,
    ),
    # Safari 18.1 – macOS, 1440x900
    DeviceFingerprint(
        user_agent=(
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) "
            "Version/18.1 Safari/605.1.15"
        ),
        viewport_width=1440,
        viewport_height=900,
    ),
    # Firefox 133 – Windows, 1920x1080
    DeviceFingerprint(
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) "
            "Gecko/20100101 Firefox/133.0"
        ),
        viewport_width=1920,
        viewport_height=1080,
    ),
)


# ---------------------------------------------------------------------------
# モバイル指紋プール（競馬ブック用）
# ---------------------------------------------------------------------------
_MOBILE_FINGERPRINTS: tuple[DeviceFingerprint, ...] = (
    # iPhone 15 – Safari 18.1, iOS 18
    DeviceFingerprint(
        user_agent=(
            "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) "
            "Version/18.1 Mobile/15E148 Safari/604.1"
        ),
        viewport_width=393,
        viewport_height=852,
        device_scale_factor=3.0,
        is_mobile=True,
        has_touch=True,
    ),
    # iPhone 14 – Safari 17.6, iOS 17
    DeviceFingerprint(
        user_agent=(
            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_6 like Mac OS X) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) "
            "Version/17.6 Mobile/15E148 Safari/604.1"
        ),
        viewport_width=390,
        viewport_height=844,
        device_scale_factor=3.0,
        is_mobile=True,
        has_touch=True,
    ),
    # iPhone 13 – Safari 17.5, iOS 17
    DeviceFingerprint(
        user_agent=(
            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) "
            "Version/17.5 Mobile/15E148 Safari/604.1"
        ),
        viewport_width=390,
        viewport_height=844,
        device_scale_factor=3.0,
        is_mobile=True,
        has_touch=True,
    ),
    # Pixel 8 – Chrome 131, Android 14
    DeviceFingerprint(
        user_agent=(
            "Mozilla/5.0 (Linux; Android 14; Pixel 8) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Mobile Safari/537.36"
        ),
        viewport_width=412,
        viewport_height=915,
        device_scale_factor=2.625,
        is_mobile=True,
        has_touch=True,
    ),
    # Galaxy S24 – Chrome 131, Android 14
    DeviceFingerprint(
        user_agent=(
            "Mozilla/5.0 (Linux; Android 14; SM-S921B) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Mobile Safari/537.36"
        ),
        viewport_width=360,
        viewport_height=780,
        device_scale_factor=3.0,
        is_mobile=True,
        has_touch=True,
    ),
    # Pixel 7 – Chrome 130, Android 14
    DeviceFingerprint(
        user_agent=(
            "Mozilla/5.0 (Linux; Android 14; Pixel 7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/130.0.0.0 Mobile Safari/537.36"
        ),
        viewport_width=412,
        viewport_height=915,
        device_scale_factor=2.625,
        is_mobile=True,
        has_touch=True,
    ),
)


# ---------------------------------------------------------------------------
# プリセットプロファイル
# ---------------------------------------------------------------------------

NETKEIBA_PROFILE = SiteProfile(
    name="netkeiba",
    device_type=DeviceType.DESKTOP,
    fingerprints=_DESKTOP_FINGERPRINTS,
    entry_referrers=(
        "https://www.google.com/",
        "https://www.google.co.jp/",
        "https://search.yahoo.co.jp/",
    ),
    internal_referrer="https://race.netkeiba.com/top/",
)

KEIBABOOK_PROFILE = SiteProfile(
    name="keibabook",
    device_type=DeviceType.MOBILE,
    fingerprints=_MOBILE_FINGERPRINTS,
    entry_referrers=(
        "https://www.google.com/",
        "https://www.google.co.jp/",
        "https://search.yahoo.co.jp/",
    ),
    internal_referrer="https://s.keibabook.co.jp/",
)

NISHIDA_PROFILE = SiteProfile(
    name="nishida",
    device_type=DeviceType.DESKTOP,
    fingerprints=_DESKTOP_FINGERPRINTS,
    entry_referrers=(
        "https://www.google.com/",
        "https://www.google.co.jp/",
        "https://search.yahoo.co.jp/",
    ),
    internal_referrer="https://jiro8.sakura.ne.jp/",
)

_PROFILES: dict[str, SiteProfile] = {
    "netkeiba": NETKEIBA_PROFILE,
    "keibabook": KEIBABOOK_PROFILE,
    "nishida": NISHIDA_PROFILE,
}


def get_profile(site_name: str) -> SiteProfile:
    """サイト名からプロファイルを取得する.

    Args:
        site_name: サイト名（``netkeiba`` / ``keibabook`` / ``nishida``）

    Returns:
        対応する SiteProfile

    Raises:
        ValueError: 不明なサイト名の場合
    """
    profile = _PROFILES.get(site_name)
    if profile is None:
        valid = ", ".join(sorted(_PROFILES))
        raise ValueError(f"不明なサイト名: {site_name!r}（有効値: {valid}）")
    return profile


def apply_profile_to_config(
    profile: SiteProfile,
    config: BrowserConfig,
) -> DeviceFingerprint:
    """プロファイルからランダムに指紋を選択し BrowserConfig に適用する.

    BrowserConfig を **in-place** で変更し、選択された指紋を返す。

    Args:
        profile: サイトプロファイル
        config: 変更対象のブラウザ設定

    Returns:
        選択されたデバイス指紋
    """
    fp = profile.select_fingerprint()

    config.user_agent = fp.user_agent
    config.viewport_width = fp.viewport_width
    config.viewport_height = fp.viewport_height
    config.device_scale_factor = fp.device_scale_factor
    config.is_mobile = fp.is_mobile
    config.has_touch = fp.has_touch
    config.locale = profile.locale
    config.timezone = profile.timezone
    config.session_name = profile.name

    # エントリーポイント用 Referrer をコンテキストレベルで設定
    # ログインページ等の初回アクセスで使用される
    entry_referrer = profile.select_entry_referrer()
    if entry_referrer is not None:
        config.extra_http_headers["Referer"] = entry_referrer

    logger.info(
        "ブラウザプロファイル適用: site=%s, device=%s, viewport=%dx%d,"
        " ua=%.60s…, referrer=%s",
        profile.name,
        profile.device_type.value,
        fp.viewport_width,
        fp.viewport_height,
        fp.user_agent,
        entry_referrer or "(なし)",
    )

    return fp
