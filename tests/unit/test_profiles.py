"""profiles モジュールのユニットテスト.

SiteProfile の Referrer プール、指紋選択、BrowserConfig 適用を検証する。
"""

from __future__ import annotations

import pytest

from jvstable.scraping.profiles import (
    KEIBABOOK_PROFILE,
    NETKEIBA_PROFILE,
    DeviceFingerprint,
    DeviceType,
    SiteProfile,
    apply_profile_to_config,
    get_profile,
)


# ---------------------------------------------------------------------------
# SiteProfile: entry_referrers / internal_referrer
# ---------------------------------------------------------------------------


class TestSiteProfileReferrer:
    """SiteProfile の Referrer 関連テスト."""

    def test_select_entry_referrer_returns_from_pool(self) -> None:
        """entry_referrers プールから選択された値が返る."""
        pool = ("https://www.google.com/", "https://www.google.co.jp/")
        profile = SiteProfile(
            name="test",
            device_type=DeviceType.DESKTOP,
            fingerprints=(_make_fingerprint(),),
            entry_referrers=pool,
        )
        result = profile.select_entry_referrer()
        assert result in pool

    def test_select_entry_referrer_empty_returns_none(self) -> None:
        """entry_referrers が空タプルの場合は None を返す."""
        profile = SiteProfile(
            name="test",
            device_type=DeviceType.DESKTOP,
            fingerprints=(_make_fingerprint(),),
            entry_referrers=(),
        )
        assert profile.select_entry_referrer() is None

    def test_select_entry_referrer_default_is_empty(self) -> None:
        """entry_referrers のデフォルトは空タプルである."""
        profile = SiteProfile(
            name="test",
            device_type=DeviceType.DESKTOP,
            fingerprints=(_make_fingerprint(),),
        )
        assert profile.entry_referrers == ()
        assert profile.select_entry_referrer() is None

    def test_internal_referrer_default_is_none(self) -> None:
        """internal_referrer のデフォルトは None である."""
        profile = SiteProfile(
            name="test",
            device_type=DeviceType.DESKTOP,
            fingerprints=(_make_fingerprint(),),
        )
        assert profile.internal_referrer is None


# ---------------------------------------------------------------------------
# プリセットプロファイルの Referrer 設定
# ---------------------------------------------------------------------------


class TestPresetProfileReferrers:
    """プリセットプロファイルに Referrer が設定されていることを検証する."""

    def test_netkeiba_has_entry_referrers(self) -> None:
        """NETKEIBA_PROFILE に entry_referrers が設定されている."""
        assert len(NETKEIBA_PROFILE.entry_referrers) >= 2
        for ref in NETKEIBA_PROFILE.entry_referrers:
            assert ref.startswith("https://")

    def test_netkeiba_has_internal_referrer(self) -> None:
        """NETKEIBA_PROFILE に internal_referrer が設定されている."""
        assert NETKEIBA_PROFILE.internal_referrer is not None
        assert "netkeiba.com" in NETKEIBA_PROFILE.internal_referrer

    def test_keibabook_has_entry_referrers(self) -> None:
        """KEIBABOOK_PROFILE に entry_referrers が設定されている."""
        assert len(KEIBABOOK_PROFILE.entry_referrers) >= 2
        for ref in KEIBABOOK_PROFILE.entry_referrers:
            assert ref.startswith("https://")

    def test_keibabook_has_internal_referrer(self) -> None:
        """KEIBABOOK_PROFILE に internal_referrer が設定されている."""
        assert KEIBABOOK_PROFILE.internal_referrer is not None
        assert "keibabook.co.jp" in KEIBABOOK_PROFILE.internal_referrer


# ---------------------------------------------------------------------------
# apply_profile_to_config: Referrer 設定の検証
# ---------------------------------------------------------------------------


class TestApplyProfileReferrer:
    """apply_profile_to_config が Referrer を正しく設定することを検証する."""

    def test_entry_referrer_set_in_extra_headers(self) -> None:
        """entry_referrer が extra_http_headers に設定される."""
        config = _make_config()
        profile = SiteProfile(
            name="test",
            device_type=DeviceType.DESKTOP,
            fingerprints=(_make_fingerprint(),),
            entry_referrers=("https://www.google.com/",),
        )
        apply_profile_to_config(profile, config)
        assert config.extra_http_headers.get("Referer") == "https://www.google.com/"

    def test_entry_referrer_not_set_when_empty(self) -> None:
        """entry_referrers が空の場合は Referer ヘッダーを設定しない."""
        config = _make_config()
        profile = SiteProfile(
            name="test",
            device_type=DeviceType.DESKTOP,
            fingerprints=(_make_fingerprint(),),
            entry_referrers=(),
        )
        apply_profile_to_config(profile, config)
        assert "Referer" not in config.extra_http_headers

    def test_entry_referrer_randomized(self) -> None:
        """entry_referrer はプールからランダムに選択される."""
        pool = ("https://a.example.com/", "https://b.example.com/")
        profile = SiteProfile(
            name="test",
            device_type=DeviceType.DESKTOP,
            fingerprints=(_make_fingerprint(),),
            entry_referrers=pool,
        )

        # 複数回適用して、少なくとも 2 種類の値が選択されることを確認
        seen: set[str] = set()
        for _ in range(50):
            config = _make_config()
            apply_profile_to_config(profile, config)
            seen.add(config.extra_http_headers["Referer"])
        assert len(seen) == 2

    def test_existing_extra_headers_preserved(self) -> None:
        """既存の extra_http_headers が上書きされない."""
        config = _make_config()
        config.extra_http_headers["Accept-Language"] = "ja"
        profile = SiteProfile(
            name="test",
            device_type=DeviceType.DESKTOP,
            fingerprints=(_make_fingerprint(),),
            entry_referrers=("https://www.google.com/",),
        )
        apply_profile_to_config(profile, config)
        assert config.extra_http_headers["Accept-Language"] == "ja"
        assert config.extra_http_headers["Referer"] == "https://www.google.com/"


# ---------------------------------------------------------------------------
# get_profile
# ---------------------------------------------------------------------------


class TestGetProfile:
    """get_profile のテスト."""

    def test_netkeiba(self) -> None:
        """netkeiba プロファイルを取得できる."""
        profile = get_profile("netkeiba")
        assert profile.name == "netkeiba"

    def test_keibabook(self) -> None:
        """keibabook プロファイルを取得できる."""
        profile = get_profile("keibabook")
        assert profile.name == "keibabook"

    def test_unknown_raises(self) -> None:
        """不明なサイト名で ValueError が発生する."""
        with pytest.raises(ValueError, match="不明なサイト名"):
            get_profile("unknown")


# ---------------------------------------------------------------------------
# apply_profile_to_config: 既存の指紋適用テスト
# ---------------------------------------------------------------------------


class TestApplyProfileFingerprint:
    """apply_profile_to_config が指紋を正しく適用することを検証する."""

    def test_ua_and_viewport_applied(self) -> None:
        """UA と viewport が config に適用される."""
        fp = DeviceFingerprint(
            user_agent="TestUA/1.0",
            viewport_width=800,
            viewport_height=600,
            device_scale_factor=2.0,
            is_mobile=True,
            has_touch=True,
        )
        profile = SiteProfile(
            name="test",
            device_type=DeviceType.MOBILE,
            fingerprints=(fp,),
        )
        config = _make_config()
        result = apply_profile_to_config(profile, config)

        assert result is fp
        assert config.user_agent == "TestUA/1.0"
        assert config.viewport_width == 800
        assert config.viewport_height == 600
        assert config.device_scale_factor == 2.0
        assert config.is_mobile is True
        assert config.has_touch is True

    def test_locale_and_timezone_applied(self) -> None:
        """locale と timezone が config に適用される."""
        profile = SiteProfile(
            name="test",
            device_type=DeviceType.DESKTOP,
            fingerprints=(_make_fingerprint(),),
            locale="en-US",
            timezone="America/New_York",
        )
        config = _make_config()
        apply_profile_to_config(profile, config)

        assert config.locale == "en-US"
        assert config.timezone == "America/New_York"

    def test_session_name_applied(self) -> None:
        """session_name にプロファイル名が設定される."""
        profile = SiteProfile(
            name="mysite",
            device_type=DeviceType.DESKTOP,
            fingerprints=(_make_fingerprint(),),
        )
        config = _make_config()
        apply_profile_to_config(profile, config)

        assert config.session_name == "mysite"


# ---------------------------------------------------------------------------
# ヘルパー
# ---------------------------------------------------------------------------


def _make_fingerprint() -> DeviceFingerprint:
    """テスト用の最小限の DeviceFingerprint を生成する."""
    return DeviceFingerprint(
        user_agent="TestUA/1.0",
        viewport_width=1920,
        viewport_height=1080,
    )


def _make_config():
    """テスト用の BrowserConfig を生成する."""
    from jvstable.scraping.browser import BrowserConfig

    return BrowserConfig()
