"""scraping.sites.netkeiba の単体テスト.

NetkeibaCredentials, LoginResult, RaceNameEntry, NetkeibaScraper のテスト。
非同期メソッドはブラウザ依存のため、同期テスト可能な部分を中心にカバーする。
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from pytest_mock import MockerFixture

from jvstable.scraping.sites.netkeiba import (
    NETKEIBA_BASE_URL,
    NETKEIBA_LOGIN_URL,
    NETKEIBA_MYPAGE_URL,
    NETKEIBA_RACE_LIST_URL,
    LoginResult,
    NetkeibaCredentials,
    NetkeibaScraper,
    RaceNameEntry,
    _RE_RACE_ID,
)


# ------------------------------------------------------------------
# NetkeibaCredentials
# ------------------------------------------------------------------


class TestNetkeibaCredentials:
    """NetkeibaCredentials のテスト."""

    def test_from_env_both_set(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("NETKEIBA_USERNAME", "user1")
        monkeypatch.setenv("NETKEIBA_PASSWORD", "pass1")
        cred = NetkeibaCredentials.from_env()
        assert cred is not None
        assert cred.username == "user1"
        assert cred.password == "pass1"

    def test_from_env_missing_username(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("NETKEIBA_USERNAME", raising=False)
        monkeypatch.setenv("NETKEIBA_PASSWORD", "pass1")
        assert NetkeibaCredentials.from_env() is None

    def test_from_env_missing_password(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("NETKEIBA_USERNAME", "user1")
        monkeypatch.delenv("NETKEIBA_PASSWORD", raising=False)
        assert NetkeibaCredentials.from_env() is None

    def test_from_env_both_missing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("NETKEIBA_USERNAME", raising=False)
        monkeypatch.delenv("NETKEIBA_PASSWORD", raising=False)
        assert NetkeibaCredentials.from_env() is None

    def test_from_env_empty_username(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("NETKEIBA_USERNAME", "")
        monkeypatch.setenv("NETKEIBA_PASSWORD", "pass1")
        assert NetkeibaCredentials.from_env() is None


# ------------------------------------------------------------------
# LoginResult
# ------------------------------------------------------------------


class TestLoginResult:
    """LoginResult のテスト."""

    def test_success_result(self) -> None:
        r = LoginResult(success=True, message="OK", username="user1")
        assert r.success is True
        assert r.username == "user1"

    def test_failure_result(self) -> None:
        r = LoginResult(success=False, message="failed")
        assert r.success is False
        assert r.username is None


# ------------------------------------------------------------------
# RaceNameEntry
# ------------------------------------------------------------------


class TestRaceNameEntry:
    """RaceNameEntry のテスト."""

    def test_fields(self) -> None:
        entry = RaceNameEntry(netkeiba_race_id="202505060112", race_name="テスト杯")
        assert entry.netkeiba_race_id == "202505060112"
        assert entry.race_name == "テスト杯"


# ------------------------------------------------------------------
# _RE_RACE_ID
# ------------------------------------------------------------------


class TestRaceIdRegex:
    """race_id 抽出用正規表現のテスト."""

    def test_matches_12_digit_id(self) -> None:
        m = _RE_RACE_ID.search("href=/race/result.html?race_id=202505060112")
        assert m is not None
        assert m.group(1) == "202505060112"

    def test_no_match(self) -> None:
        m = _RE_RACE_ID.search("href=/race/result.html?other=abc")
        assert m is None


# ------------------------------------------------------------------
# URL 定数
# ------------------------------------------------------------------


class TestURLConstants:
    """URL 定数のテスト."""

    def test_base_url(self) -> None:
        assert "netkeiba.com" in NETKEIBA_BASE_URL

    def test_login_url(self) -> None:
        assert "login" in NETKEIBA_LOGIN_URL

    def test_mypage_url(self) -> None:
        assert "regist.netkeiba.com" in NETKEIBA_MYPAGE_URL

    def test_race_list_url_template(self) -> None:
        assert "{date}" in NETKEIBA_RACE_LIST_URL


# ------------------------------------------------------------------
# NetkeibaScraper（同期テスト可能部分）
# ------------------------------------------------------------------


class TestNetkeibaScraperInit:
    """NetkeibaScraper 初期化のテスト."""

    def test_init_with_credentials(self) -> None:
        browser = MagicMock()
        creds = NetkeibaCredentials(username="u", password="p")
        scraper = NetkeibaScraper(browser, credentials=creds)
        assert scraper.credentials is creds
        assert scraper.rate_limit_sec == 2.0
        assert scraper.is_logged_in() is False

    def test_init_no_credentials_uses_env(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("NETKEIBA_USERNAME", "env_user")
        monkeypatch.setenv("NETKEIBA_PASSWORD", "env_pass")
        browser = MagicMock()
        scraper = NetkeibaScraper(browser)
        assert scraper.credentials is not None
        assert scraper.credentials.username == "env_user"

    def test_init_custom_rate_limit(self) -> None:
        browser = MagicMock()
        scraper = NetkeibaScraper(browser, rate_limit_sec=5.0)
        assert scraper.rate_limit_sec == 5.0

    def test_is_logged_in_default_false(self) -> None:
        browser = MagicMock()
        scraper = NetkeibaScraper(browser)
        assert scraper.is_logged_in() is False


# ------------------------------------------------------------------
# NetkeibaScraper async メソッド
# ------------------------------------------------------------------


class TestNetkeibaScraperAsync:
    """NetkeibaScraper の非同期メソッドテスト."""

    @pytest.mark.anyio
    async def test_close(self) -> None:
        browser = MagicMock()
        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        page = AsyncMock()
        scraper._page = page
        scraper._logged_in = True
        await scraper.close()
        page.close.assert_awaited_once()
        assert scraper._page is None
        assert scraper._logged_in is False

    @pytest.mark.anyio
    async def test_close_no_page(self) -> None:
        browser = MagicMock()
        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        await scraper.close()
        assert scraper._page is None

    @pytest.mark.anyio
    async def test_get_page_content_no_page(self) -> None:
        browser = MagicMock()
        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        result = await scraper.get_page_content()
        assert result == ""

    @pytest.mark.anyio
    async def test_get_page_content_with_page(self) -> None:
        browser = MagicMock()
        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        page = AsyncMock()
        page.content.return_value = "<html>test</html>"
        scraper._page = page
        result = await scraper.get_page_content()
        assert result == "<html>test</html>"

    @pytest.mark.anyio
    async def test_navigate_to_creates_page(self) -> None:
        browser = MagicMock()
        page = AsyncMock()
        browser.new_page = AsyncMock(return_value=page)
        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        await scraper.navigate_to("https://example.com")
        browser.new_page.assert_awaited_once()
        page.goto.assert_awaited_once()

    @pytest.mark.anyio
    async def test_logout_not_logged_in(self) -> None:
        browser = MagicMock()
        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        result = await scraper.logout()
        assert result is True

    @pytest.mark.anyio
    async def test_wait_rate_limit_zero(self) -> None:
        browser = MagicMock()
        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        # rate_limit_sec=0 の場合は sleep しない
        await scraper._wait_rate_limit()

    @pytest.mark.anyio
    async def test_login_no_credentials(self) -> None:
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir=None)
        scraper = NetkeibaScraper(browser, credentials=None, rate_limit_sec=0)
        scraper.credentials = None
        result = await scraper.login()
        assert result.success is False

    @pytest.mark.anyio
    async def test_check_session_no_storage_dir(self) -> None:
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir=None)
        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        result = await scraper._check_session_valid()
        assert result is False

    @pytest.mark.anyio
    async def test_context_manager_exit_with_storage(self) -> None:
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir="/tmp/state")
        browser.save_storage_state = AsyncMock()
        browser.new_page = AsyncMock()
        page = AsyncMock()
        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        scraper._page = page
        scraper._logged_in = True
        # __aexit__ がログアウトせずに保存する
        await scraper.__aexit__(None, None, None)
        browser.save_storage_state.assert_awaited_once()

    @pytest.mark.anyio
    async def test_context_manager_exit_without_storage(self) -> None:
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir=None)
        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        scraper._logged_in = False
        scraper._page = None
        await scraper.__aexit__(None, None, None)
        # ログインしていないので logout は True

    @pytest.mark.anyio
    async def test_wait_rate_limit_positive(self, mocker: MockerFixture) -> None:
        """rate_limit_sec > 0 の場合に asyncio.sleep が呼ばれる."""
        browser = MagicMock()
        scraper = NetkeibaScraper(browser, rate_limit_sec=0.01)
        mocker.patch(
            "jvstable.scraping.sites.netkeiba.asyncio.sleep", new_callable=AsyncMock
        )
        await scraper._wait_rate_limit()

    @pytest.mark.anyio
    async def test_check_session_valid_success(self) -> None:
        """セッションが有効な場合のテスト."""
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir="/tmp/state")
        page = AsyncMock()
        page.url = "https://my.netkeiba.com/mypage"
        page.query_selector = AsyncMock(return_value=AsyncMock())  # logout_link
        browser.new_page = AsyncMock(return_value=page)
        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        result = await scraper._check_session_valid()
        assert result is True
        assert scraper._page is page

    @pytest.mark.anyio
    async def test_check_session_redirect_to_login(self) -> None:
        """セッションが無効でログインページにリダイレクトされるケース."""
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir="/tmp/state")
        page = AsyncMock()
        page.url = "https://regist.netkeiba.com/account/?pid=login"
        browser.new_page = AsyncMock(return_value=page)
        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        result = await scraper._check_session_valid()
        assert result is False
        page.close.assert_awaited()

    @pytest.mark.anyio
    async def test_check_session_error_returns_false(self) -> None:
        """セッション検証中にエラーが発生した場合."""
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir="/tmp/state")
        browser.new_page = AsyncMock(side_effect=Exception("browser error"))
        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        result = await scraper._check_session_valid()
        assert result is False

    @pytest.mark.anyio
    async def test_check_session_no_indicators(self) -> None:
        """ログイン指標がない場合はセッション無効."""
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir="/tmp/state")
        page = AsyncMock()
        page.url = "https://other.example.com/"
        page.query_selector = AsyncMock(return_value=None)
        browser.new_page = AsyncMock(return_value=page)
        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        result = await scraper._check_session_valid()
        assert result is False

    @pytest.mark.anyio
    async def test_login_with_saved_session(self) -> None:
        """保存済みセッションが有効な場合のログインテスト."""
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir="/tmp/state")
        page = AsyncMock()
        page.url = "https://my.netkeiba.com/"
        page.query_selector = AsyncMock(return_value=AsyncMock())
        browser.new_page = AsyncMock(return_value=page)
        creds = NetkeibaCredentials(username="u", password="p")
        scraper = NetkeibaScraper(browser, credentials=creds, rate_limit_sec=0)
        result = await scraper.login()
        assert result.success is True
        assert scraper._logged_in is True

    @pytest.mark.anyio
    async def test_login_form_success(self) -> None:
        """フォームログインが成功するケース."""
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir=None)
        browser.save_storage_state = AsyncMock()
        page = AsyncMock()
        # ログイン後のリダイレクト先
        page.url = "https://db.netkeiba.com/top/"
        page.query_selector = AsyncMock(return_value=AsyncMock())  # logout_link
        browser.new_page = AsyncMock(return_value=page)
        creds = NetkeibaCredentials(username="u", password="p")
        scraper = NetkeibaScraper(browser, credentials=creds, rate_limit_sec=0)
        result = await scraper.login()
        assert result.success is True
        assert result.username == "u"

    @pytest.mark.anyio
    async def test_login_form_failure_error_message(self) -> None:
        """ログインフォーム送信後にエラーメッセージが表示されるケース."""
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir=None)
        page = AsyncMock()
        page.url = "https://regist.netkeiba.com/account/?pid=login"

        async def _query_selector(sel: str) -> AsyncMock | None:
            if "error" in sel or "errMsg" in sel:
                el = AsyncMock()
                el.text_content = AsyncMock(return_value="パスワードが違います")
                return el
            return None

        page.query_selector = AsyncMock(side_effect=_query_selector)
        browser.new_page = AsyncMock(return_value=page)
        creds = NetkeibaCredentials(username="u", password="p")
        scraper = NetkeibaScraper(browser, credentials=creds, rate_limit_sec=0)
        result = await scraper.login()
        assert result.success is False
        assert "パスワードが違います" in result.message

    @pytest.mark.anyio
    async def test_login_form_unknown_result(self) -> None:
        """ログイン結果が不明なケース."""
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir=None)
        page = AsyncMock()
        page.url = "https://regist.netkeiba.com/account/?pid=login"
        page.query_selector = AsyncMock(return_value=None)
        browser.new_page = AsyncMock(return_value=page)
        creds = NetkeibaCredentials(username="u", password="p")
        scraper = NetkeibaScraper(browser, credentials=creds, rate_limit_sec=0)
        result = await scraper.login()
        assert result.success is False

    @pytest.mark.anyio
    async def test_login_exception(self) -> None:
        """ログイン中に例外が発生するケース."""
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir=None)
        browser.new_page = AsyncMock(side_effect=Exception("browser crash"))
        creds = NetkeibaCredentials(username="u", password="p")
        scraper = NetkeibaScraper(browser, credentials=creds, rate_limit_sec=0)
        result = await scraper.login()
        assert result.success is False
        assert "browser crash" in result.message

    @pytest.mark.anyio
    async def test_logout_success(self) -> None:
        """ログアウト成功のテスト."""
        browser = MagicMock()
        page = AsyncMock()
        logout_link = AsyncMock()
        page.query_selector = AsyncMock(return_value=logout_link)
        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        scraper._logged_in = True
        scraper._page = page
        result = await scraper.logout()
        assert result is True
        assert scraper._logged_in is False
        logout_link.click.assert_awaited_once()

    @pytest.mark.anyio
    async def test_logout_exception(self) -> None:
        """ログアウト中に例外が発生するケース."""
        browser = MagicMock()
        page = AsyncMock()
        page.query_selector = AsyncMock(side_effect=Exception("error"))
        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        scraper._logged_in = True
        scraper._page = page
        result = await scraper.logout()
        assert result is False

    @pytest.mark.anyio
    async def test_scrape_race_names_success(self) -> None:
        """scrape_race_names が正常にレース名を取得する."""
        from datetime import date

        browser = MagicMock()
        page = AsyncMock()
        response = AsyncMock()
        response.status = 200
        page.goto = AsyncMock(return_value=response)

        # リンク要素のモック
        link = AsyncMock()
        link.get_attribute = AsyncMock(
            return_value="/race/result.html?race_id=202505060112"
        )
        title_el = AsyncMock()
        title_el.text_content = AsyncMock(return_value="テスト杯")
        link.query_selector = AsyncMock(return_value=title_el)

        page.query_selector_all = AsyncMock(return_value=[link])
        browser.new_page = AsyncMock(return_value=page)

        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        entries = await scraper.scrape_race_names(date(2025, 6, 1))
        assert len(entries) == 1
        assert entries[0].netkeiba_race_id == "202505060112"
        assert entries[0].race_name == "テスト杯"

    @pytest.mark.anyio
    async def test_scrape_race_names_http_error(self) -> None:
        """HTTP エラー時は空リストを返す."""
        from datetime import date

        browser = MagicMock()
        page = AsyncMock()
        response = AsyncMock()
        response.status = 404
        page.goto = AsyncMock(return_value=response)

        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        scraper._page = page
        entries = await scraper.scrape_race_names(date(2025, 6, 1))
        assert entries == []

    @pytest.mark.anyio
    async def test_scrape_race_names_no_results(self) -> None:
        """レースが 0 件の場合."""
        from datetime import date

        browser = MagicMock()
        page = AsyncMock()
        response = AsyncMock()
        response.status = 200
        page.goto = AsyncMock(return_value=response)
        page.query_selector_all = AsyncMock(return_value=[])

        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        scraper._page = page
        entries = await scraper.scrape_race_names(date(2025, 6, 1))
        assert entries == []

    @pytest.mark.anyio
    async def test_scrape_race_names_no_title(self) -> None:
        """ItemTitle が見つからないリンクはスキップされる."""
        from datetime import date

        browser = MagicMock()
        page = AsyncMock()
        response = AsyncMock()
        response.status = 200
        page.goto = AsyncMock(return_value=response)

        link = AsyncMock()
        link.get_attribute = AsyncMock(
            return_value="/race/result.html?race_id=202505060112"
        )
        link.query_selector = AsyncMock(return_value=None)

        page.query_selector_all = AsyncMock(return_value=[link])

        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        scraper._page = page
        entries = await scraper.scrape_race_names(date(2025, 6, 1))
        assert entries == []

    @pytest.mark.anyio
    async def test_context_manager_enter(self) -> None:
        """__aenter__ のテスト."""
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir=None)
        creds = NetkeibaCredentials(username="u", password="p")
        browser.new_page = AsyncMock(
            return_value=AsyncMock(
                url="https://db.netkeiba.com/",
                query_selector=AsyncMock(return_value=AsyncMock()),
            )
        )
        browser.save_storage_state = AsyncMock()
        scraper = NetkeibaScraper(browser, credentials=creds, rate_limit_sec=0)
        result = await scraper.__aenter__()
        assert result is scraper
