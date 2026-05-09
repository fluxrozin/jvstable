"""scraping.browser の単体テスト."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock

import pytest
from pytest_mock import MockerFixture

# playwright が利用可能かチェック
if importlib.util.find_spec("playwright") is None:
    pytest.importorskip("playwright", reason="playwright not available")

if TYPE_CHECKING:
    pass

from jvstable.scraping.browser import (
    BrowserConfig,
    BrowserManager,
    _abort_trackers,
    _is_tracker_url,
    goto_with_retry,
    is_redirected_to_different_url,
    take_screenshot,
    wait_and_click,
    wait_and_fill,
)


class TestBrowserConfig:
    """BrowserConfig のテスト."""

    def test_browser_config_default_values(self) -> None:
        """BrowserConfig のデフォルト値をテストする."""
        config = BrowserConfig()
        assert config.headless is True
        assert config.slow_mo == 0
        assert config.viewport_width == 1920
        assert config.viewport_height == 1080
        assert config.user_agent is None
        assert config.locale == "ja-JP"
        assert config.timezone == "Asia/Tokyo"
        assert config.extra_http_headers == {}
        assert config.storage_state_dir is None
        assert config.is_mobile is False
        assert config.has_touch is False
        assert config.device_scale_factor == 1.0
        assert config.session_name == "default"
        assert config.block_trackers is True

    def test_browser_config_custom_values(self) -> None:
        """BrowserConfig にカスタム値を設定する."""
        config = BrowserConfig(
            headless=False,
            slow_mo=100,
            viewport_width=1280,
            viewport_height=720,
            user_agent="test-agent",
            locale="en-US",
            timezone="UTC",
            extra_http_headers={"X-Test": "value"},
            storage_state_dir="/tmp/sessions",
            is_mobile=True,
            has_touch=True,
            device_scale_factor=2.0,
            session_name="test-session",
        )
        assert config.headless is False
        assert config.slow_mo == 100
        assert config.viewport_width == 1280
        assert config.viewport_height == 720
        assert config.user_agent == "test-agent"
        assert config.locale == "en-US"
        assert config.timezone == "UTC"
        assert config.extra_http_headers == {"X-Test": "value"}
        assert config.storage_state_dir == "/tmp/sessions"
        assert config.is_mobile is True
        assert config.has_touch is True
        assert config.device_scale_factor == 2.0
        assert config.session_name == "test-session"

    def test_browser_config_from_env(self, mocker: MockerFixture) -> None:
        """BrowserConfig.from_env が環境変数から設定を読み込む."""
        import os

        mocker.patch.dict(
            os.environ,
            {
                "BROWSER_HEADLESS": "false",
                "BROWSER_SLOW_MO": "200",
                "BROWSER_STORAGE_STATE_DIR": "/tmp/test",
            },
        )
        config = BrowserConfig.from_env()
        assert config.headless is False
        assert config.slow_mo == 200
        assert config.storage_state_dir == "/tmp/test"
        # BROWSER_BLOCK_TRACKERS 未設定時は True がデフォルト
        assert config.block_trackers is True

    def test_browser_config_from_env_defaults(self, mocker: MockerFixture) -> None:
        """BrowserConfig.from_env が環境変数がない場合のデフォルト値."""
        import os

        mocker.patch.dict(os.environ, {}, clear=True)
        config = BrowserConfig.from_env()
        assert config.headless is True
        assert config.slow_mo == 0
        assert config.storage_state_dir is None
        assert config.block_trackers is True

    def test_browser_config_from_env_block_trackers_disabled(
        self, mocker: MockerFixture
    ) -> None:
        """BROWSER_BLOCK_TRACKERS=false でトラッカーブロックが無効化される."""
        import os

        mocker.patch.dict(os.environ, {"BROWSER_BLOCK_TRACKERS": "false"}, clear=True)
        config = BrowserConfig.from_env()
        assert config.block_trackers is False

    def test_browser_config_from_env_block_trackers_case_insensitive(
        self, mocker: MockerFixture
    ) -> None:
        """BROWSER_BLOCK_TRACKERS の値は大小文字を吸収する."""
        import os

        mocker.patch.dict(os.environ, {"BROWSER_BLOCK_TRACKERS": "FALSE"}, clear=True)
        assert BrowserConfig.from_env().block_trackers is False

        mocker.patch.dict(os.environ, {"BROWSER_BLOCK_TRACKERS": "True"}, clear=True)
        assert BrowserConfig.from_env().block_trackers is True


class TestBrowserManager:
    """BrowserManager のテスト."""

    def test_init_with_config(self) -> None:
        """設定を指定して初期化する."""
        config = BrowserConfig(headless=False)
        manager = BrowserManager(config=config)
        assert manager.config == config
        assert manager._playwright is None
        assert manager._browser is None
        assert manager._context is None

    def test_init_without_config(self, mocker: MockerFixture) -> None:
        """設定なしで初期化する（デフォルト設定を使用）."""
        mock_config = BrowserConfig()
        mocker.patch(
            "jvstable.scraping.browser.BrowserConfig.from_env", return_value=mock_config
        )
        manager = BrowserManager()
        assert manager.config == mock_config

    def test_storage_state_path_with_dir(self) -> None:
        """_storage_state_path がディレクトリが設定されている場合のパスを返す."""
        config = BrowserConfig(storage_state_dir="/tmp/sessions", session_name="test")
        manager = BrowserManager(config=config)
        path = manager._storage_state_path
        assert path is not None
        assert path == Path("/tmp/sessions/test.json")

    def test_storage_state_path_without_dir(self) -> None:
        """_storage_state_path がディレクトリが設定されていない場合 None を返す."""
        config = BrowserConfig(storage_state_dir=None)
        manager = BrowserManager(config=config)
        path = manager._storage_state_path
        assert path is None

    def test_load_storage_state_existing_file(self, tmp_path: Path) -> None:
        """_load_storage_state が既存ファイルを読み込む."""
        session_dir = tmp_path / "sessions"
        session_dir.mkdir()
        session_file = session_dir / "test.json"
        session_data = {"cookies": [], "origins": []}
        session_file.write_text(json.dumps(session_data), encoding="utf-8")

        config = BrowserConfig(
            storage_state_dir=str(session_dir),
            session_name="test",
        )
        manager = BrowserManager(config=config)
        result = manager._load_storage_state()
        assert result == str(session_file)

    def test_load_storage_state_non_existing_file(self, tmp_path: Path) -> None:
        """_load_storage_state が存在しないファイルの場合 None を返す."""
        session_dir = tmp_path / "sessions"
        session_dir.mkdir()

        config = BrowserConfig(
            storage_state_dir=str(session_dir),
            session_name="nonexistent",
        )
        manager = BrowserManager(config=config)
        result = manager._load_storage_state()
        assert result is None

    def test_load_storage_state_invalid_json(self, tmp_path: Path) -> None:
        """_load_storage_state が不正なJSONファイルの場合 None を返す."""
        session_dir = tmp_path / "sessions"
        session_dir.mkdir()
        session_file = session_dir / "test.json"
        session_file.write_text("invalid json", encoding="utf-8")

        config = BrowserConfig(
            storage_state_dir=str(session_dir),
            session_name="test",
        )
        manager = BrowserManager(config=config)
        result = manager._load_storage_state()
        assert result is None

    def test_load_storage_state_invalid_format(self, tmp_path: Path) -> None:
        """_load_storage_state が不正な形式（dict以外）の場合 None を返す."""
        session_dir = tmp_path / "sessions"
        session_dir.mkdir()
        session_file = session_dir / "test.json"
        session_file.write_text('["not", "a", "dict"]', encoding="utf-8")

        config = BrowserConfig(
            storage_state_dir=str(session_dir),
            session_name="test",
        )
        manager = BrowserManager(config=config)
        result = manager._load_storage_state()
        assert result is None

    @pytest.mark.anyio
    async def test_save_storage_state_success(self, tmp_path: Path) -> None:
        """save_storage_state が成功する場合."""
        session_dir = tmp_path / "sessions"
        config = BrowserConfig(
            storage_state_dir=str(session_dir),
            session_name="test",
        )
        manager = BrowserManager(config=config)
        mock_context = AsyncMock()
        manager._context = mock_context

        await manager.save_storage_state()

        mock_context.storage_state.assert_called_once_with(
            path=str(session_dir / "test.json")
        )
        assert (
            session_dir / "test.json"
        ).exists() is False  # ディレクトリは作成されるがファイルは非同期で作成される

    @pytest.mark.anyio
    async def test_save_storage_state_no_dir(self) -> None:
        """save_storage_state がディレクトリが設定されていない場合何もしない."""
        config = BrowserConfig(storage_state_dir=None)
        manager = BrowserManager(config=config)
        await manager.save_storage_state()  # エラーが発生しないことを確認

    @pytest.mark.anyio
    async def test_save_storage_state_no_context(self) -> None:
        """save_storage_state がコンテキストが存在しない場合何もしない."""
        config = BrowserConfig(storage_state_dir="/tmp/sessions")
        manager = BrowserManager(config=config)
        manager._context = None
        await manager.save_storage_state()  # エラーが発生しないことを確認

    @pytest.mark.anyio
    async def test_start_success(self, mocker: MockerFixture) -> None:
        """start が成功する場合."""
        manager = BrowserManager()
        mock_playwright = AsyncMock()
        mock_browser = AsyncMock()
        mock_context = AsyncMock()

        mock_playwright_context = AsyncMock()
        mock_playwright_context.start = AsyncMock(return_value=mock_playwright)

        mocker.patch(
            "jvstable.scraping.browser.async_playwright",
            return_value=mock_playwright_context,
        )
        mock_playwright.chromium.launch = AsyncMock(return_value=mock_browser)
        mock_browser.new_context = AsyncMock(return_value=mock_context)
        mocker.patch.object(manager, "_load_storage_state", return_value=None)
        await manager.start()

        assert manager._playwright == mock_playwright
        assert manager._browser == mock_browser
        assert manager._context == mock_context
        mock_playwright.chromium.launch.assert_called_once()
        mock_browser.new_context.assert_called_once()
        # block_trackers がデフォルトで True のため context.route が呼ばれる
        mock_context.route.assert_called_once()
        route_args = mock_context.route.call_args
        assert route_args[0][0] == "**/*"

    @pytest.mark.anyio
    async def test_start_block_trackers_disabled(self, mocker: MockerFixture) -> None:
        """block_trackers=False の場合 context.route が呼ばれない."""
        manager = BrowserManager(config=BrowserConfig(block_trackers=False))
        mock_playwright = AsyncMock()
        mock_browser = AsyncMock()
        mock_context = AsyncMock()

        mock_playwright_context = AsyncMock()
        mock_playwright_context.start = AsyncMock(return_value=mock_playwright)

        mocker.patch(
            "jvstable.scraping.browser.async_playwright",
            return_value=mock_playwright_context,
        )
        mock_playwright.chromium.launch = AsyncMock(return_value=mock_browser)
        mock_browser.new_context = AsyncMock(return_value=mock_context)
        mocker.patch.object(manager, "_load_storage_state", return_value=None)
        await manager.start()

        mock_context.route.assert_not_called()

    @pytest.mark.anyio
    async def test_start_already_started(self) -> None:
        """start が既に起動済みの場合何もしない."""
        manager = BrowserManager()
        mock_browser = MagicMock()
        manager._browser = mock_browser

        await manager.start()

        # 既存のブラウザがそのまま残る
        assert manager._browser == mock_browser

    @pytest.mark.anyio
    async def test_stop_success(self, mocker: MockerFixture) -> None:
        """stop が成功する場合."""
        manager = BrowserManager()
        mock_playwright = AsyncMock()
        mock_browser = AsyncMock()
        mock_context = AsyncMock()

        manager._playwright = mock_playwright
        manager._browser = mock_browser
        manager._context = mock_context

        mocker.patch.object(manager, "save_storage_state", return_value=None)
        await manager.stop()

        mock_context.close.assert_called_once()
        mock_browser.close.assert_called_once()
        mock_playwright.stop.assert_called_once()
        assert manager._context is None
        assert manager._browser is None
        assert manager._playwright is None

    @pytest.mark.anyio
    async def test_new_page_success(self, mocker: MockerFixture) -> None:
        """new_page が成功する場合."""
        manager = BrowserManager()
        mock_context = AsyncMock()
        mock_page = AsyncMock()
        mock_context.new_page = AsyncMock(return_value=mock_page)

        manager._context = mock_context

        mock_stealth_instance = AsyncMock()
        mocker.patch(
            "jvstable.scraping.browser.Stealth", return_value=mock_stealth_instance
        )
        result = await manager.new_page(stealth=True)

        assert result == mock_page
        mock_context.new_page.assert_called_once()
        mock_stealth_instance.apply_stealth_async.assert_called_once_with(mock_page)

    @pytest.mark.anyio
    async def test_new_page_without_stealth(self, mocker: MockerFixture) -> None:
        """new_page が stealth=False の場合 Stealth を適用しない."""
        manager = BrowserManager()
        mock_context = AsyncMock()
        mock_page = AsyncMock()
        mock_context.new_page = AsyncMock(return_value=mock_page)

        manager._context = mock_context

        mock_stealth_instance = AsyncMock()
        mocker.patch(
            "jvstable.scraping.browser.Stealth", return_value=mock_stealth_instance
        )
        result = await manager.new_page(stealth=False)

        assert result == mock_page
        mock_context.new_page.assert_called_once()
        mock_stealth_instance.apply_stealth_async.assert_not_called()

    @pytest.mark.anyio
    async def test_new_page_auto_start(self, mocker: MockerFixture) -> None:
        """new_page がコンテキストが存在しない場合自動的に start を呼ぶ."""
        manager = BrowserManager()
        mock_context = AsyncMock()
        mock_page = AsyncMock()
        mock_context.new_page = AsyncMock(return_value=mock_page)

        async def mock_start() -> None:
            manager._context = mock_context

        mock_stealth_instance = AsyncMock()
        mock_stealth_instance.apply_stealth_async = AsyncMock()

        mock_start_patch = mocker.patch.object(manager, "start", side_effect=mock_start)
        manager._context = None
        mocker.patch(
            "jvstable.scraping.browser.Stealth", return_value=mock_stealth_instance
        )
        await manager.new_page()

        mock_start_patch.assert_called_once()
        assert manager._context == mock_context

    @pytest.mark.anyio
    async def test_page_context_manager(self, mocker: MockerFixture) -> None:
        """page コンテキストマネージャーが正しく動作する."""
        manager = BrowserManager()
        mock_page = AsyncMock()

        mock_new_page = mocker.patch.object(manager, "new_page", return_value=mock_page)
        async with manager.page() as page:
            assert page == mock_page
            mock_new_page.assert_called_once_with(stealth=True)

        mock_page.close.assert_called_once()

    @pytest.mark.anyio
    async def test_context_manager(self, mocker: MockerFixture) -> None:
        """コンテキストマネージャーとして使用する場合."""
        manager = BrowserManager()

        mock_start = mocker.patch.object(manager, "start", return_value=None)
        mock_stop = mocker.patch.object(manager, "stop", return_value=None)
        async with manager:
            pass

        mock_start.assert_called_once()
        mock_stop.assert_called_once()


class TestGotoWithRetry:
    """goto_with_retry のテスト."""

    @pytest.mark.anyio
    async def test_success(self) -> None:
        """正常遷移時は Response を返す."""
        page = AsyncMock()
        response = AsyncMock()
        response.status = 200
        page.goto = AsyncMock(return_value=response)
        result = await goto_with_retry(page, "https://example.com")
        assert result is response

    @pytest.mark.anyio
    async def test_network_error_retries(self) -> None:
        """ERR_CONNECTION_RESET 等のネットワークエラーはリトライする."""
        page = AsyncMock()
        response = AsyncMock()
        response.status = 200
        page.goto = AsyncMock(
            side_effect=[
                Exception("net::ERR_CONNECTION_RESET"),
                response,
            ]
        )
        result = await goto_with_retry(page, "https://example.com", delays=(0.01,))
        assert result is response
        assert page.goto.call_count == 2

    @pytest.mark.anyio
    async def test_err_aborted_not_retried(self) -> None:
        """ERR_ABORTED はリトライせず即座に例外を送出する."""
        page = AsyncMock()
        page.goto = AsyncMock(
            side_effect=Exception("Page.goto: net::ERR_ABORTED at https://example.com")
        )
        with pytest.raises(Exception, match="ERR_ABORTED"):
            await goto_with_retry(
                page, "https://example.com", delays=(0.01, 0.01, 0.01)
            )
        assert page.goto.call_count == 1


class TestRedirectUrlJudge:
    """リダイレクト判定ユーティリティのテスト."""

    def test_same_url_returns_false(self) -> None:
        assert (
            is_redirected_to_different_url(
                "https://example.com/race?id=1",
                "https://example.com/race?id=1",
            )
            is False
        )

    def test_fragment_only_difference_returns_false(self) -> None:
        assert (
            is_redirected_to_different_url(
                "https://example.com/race?id=1#top",
                "https://example.com/race?id=1#detail",
            )
            is False
        )

    def test_trailing_slash_difference_returns_false(self) -> None:
        assert (
            is_redirected_to_different_url(
                "https://example.com/race?id=1",
                "https://example.com/race/?id=1",
            )
            is False
        )

    def test_different_path_returns_true(self) -> None:
        assert (
            is_redirected_to_different_url(
                "https://example.com/race/comment.html?race_id=123",
                "https://example.com/error/not_found.html",
            )
            is True
        )

    def test_none_actual_url_returns_false(self) -> None:
        assert (
            is_redirected_to_different_url(
                "https://example.com/race?id=1",
                None,
            )
            is False
        )


class TestUtilityFunctions:
    """ユーティリティ関数のテスト."""

    @pytest.mark.anyio
    async def test_take_screenshot(self) -> None:
        """take_screenshot が正しく動作する."""
        mock_page = AsyncMock()
        await take_screenshot(mock_page, "/tmp/screenshot.png")
        mock_page.screenshot.assert_called_once_with(path="/tmp/screenshot.png")

    @pytest.mark.anyio
    async def test_wait_and_click(self) -> None:
        """wait_and_click が正しく動作する."""
        mock_page = AsyncMock()
        await wait_and_click(mock_page, "#button", timeout=5000)
        mock_page.wait_for_selector.assert_called_once_with("#button", timeout=5000)
        mock_page.click.assert_called_once_with("#button")

    @pytest.mark.anyio
    async def test_wait_and_fill(self) -> None:
        """wait_and_fill が正しく動作する."""
        mock_page = AsyncMock()
        await wait_and_fill(mock_page, "#input", "test value", timeout=5000)
        mock_page.wait_for_selector.assert_called_once_with("#input", timeout=5000)
        mock_page.fill.assert_called_once_with("#input", "test value")


class TestIsTrackerUrl:
    """_is_tracker_url のテスト."""

    @pytest.mark.parametrize(
        "url",
        [
            # Google Ads / Analytics ホスト
            "https://www.googletagmanager.com/gtm.js?id=GTM-XXXX",
            "https://www.googletagservices.com/tag/js/gpt.js",
            "https://stats.g.doubleclick.net/dc.js",
            "https://securepubads.g.doubleclick.net/pagead/managed/dict",
            "https://www.google-analytics.com/analytics.js",
            "https://analytics.google.com/g/collect",
            "https://googleadservices.com/pagead/conversion.js",
            "https://pagead2.googlesyndication.com/pagead/ping",
            "https://fundingchoicesmessages.google.com/f/abc",
            # Microsoft Clarity
            "https://www.clarity.ms/tag/abcd",
            "https://k.clarity.ms/collect",
            # Yahoo タグ
            "https://yjtag.yahoo.co.jp/tag/x",
            "https://b92.yahoo.co.jp/b/p",
            # 各種 DSP
            "https://usermatch.krxd.net/um/v2",
            "https://pixel.rubiconproject.com/tap.php",
            "https://sync.teads.tv/um",
            "https://invstatic101.creativecdn.com/encrypted-signals/x.js",
            "https://idsync.rlcdn.com/709149.gif",
            "https://match.adsrvr.org/track/cmf",
            # path で拾うパターン
            "https://www.google.co.jp/ads/ga-audiences?v=1&t=sr",
            "https://www.google.com/pagead/1p-user-list/1003105897/",
            "https://pagead2.googlesyndication.com/pagead/ping?e=1",
        ],
    )
    def test_tracker_urls_are_blocked(self, url: str) -> None:
        """既知のトラッカー URL は True を返す."""
        assert _is_tracker_url(url) is True

    @pytest.mark.parametrize(
        "url",
        [
            # netkeiba 自身のリソースはブロックしない
            "https://www.netkeiba.com/",
            "https://regist.netkeiba.com/account/?pid=login",
            "https://race.netkeiba.com/race/comment.html?race_id=202605100812",
            "https://cdn.netkeiba.com/img.www/style/x.png",
            # 競馬ブック
            "https://s.keibabook.co.jp/",
            "https://p.keibabook.co.jp/login/login",
            # 西田スピード指数
            "https://jiro8.sakura.ne.jp/index.php?code=2608030612",
            # 一般的な assets
            "https://example.com/style.css",
            "https://cdn.example.com/script.js",
            # 空文字
            "",
        ],
    )
    def test_non_tracker_urls_are_allowed(self, url: str) -> None:
        """非トラッカー URL は False を返す."""
        assert _is_tracker_url(url) is False

    def test_case_insensitive_match(self) -> None:
        """大小文字に関係なくマッチする."""
        assert _is_tracker_url("https://WWW.GOOGLE-ANALYTICS.COM/analytics.js") is True


class TestAbortTrackers:
    """_abort_trackers ハンドラのテスト."""

    @pytest.mark.anyio
    async def test_tracker_url_is_aborted(self) -> None:
        """トラッカー URL に対して route.abort() が呼ばれる."""
        route = AsyncMock()
        route.request = MagicMock()
        route.request.url = "https://www.google-analytics.com/g/collect"

        await _abort_trackers(route)

        route.abort.assert_called_once()
        route.continue_.assert_not_called()

    @pytest.mark.anyio
    async def test_non_tracker_url_is_continued(self) -> None:
        """非トラッカー URL に対して route.continue_() が呼ばれる."""
        route = AsyncMock()
        route.request = MagicMock()
        route.request.url = "https://www.netkeiba.com/race/result.html"

        await _abort_trackers(route)

        route.continue_.assert_called_once()
        route.abort.assert_not_called()

    @pytest.mark.anyio
    async def test_abort_failure_falls_back_to_continue(self) -> None:
        """abort 失敗時は continue_ にフォールバックする."""
        from playwright._impl._errors import Error as PlaywrightError

        route = AsyncMock()
        route.request = MagicMock()
        route.request.url = "https://www.google-analytics.com/g/collect"
        route.abort = AsyncMock(side_effect=PlaywrightError("already handled"))

        # 例外が伝播しないこと
        await _abort_trackers(route)

        route.abort.assert_called_once()
        route.continue_.assert_called_once()

    @pytest.mark.anyio
    async def test_continue_failure_is_swallowed(self) -> None:
        """continue_ 失敗時も例外を握り潰す."""
        from playwright._impl._errors import Error as PlaywrightError

        route = AsyncMock()
        route.request = MagicMock()
        route.request.url = "https://www.netkeiba.com/"
        route.continue_ = AsyncMock(side_effect=PlaywrightError("page closed"))

        # 例外が伝播しないこと
        await _abort_trackers(route)

        route.continue_.assert_called_once()
