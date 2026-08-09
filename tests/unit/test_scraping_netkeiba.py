"""scraping.sites.netkeiba の単体テスト.

NetkeibaCredentials, LoginResult, RaceNameEntry, NetkeibaScraper のテスト。
非同期メソッドはブラウザ依存のため、同期テスト可能な部分を中心にカバーする。
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from pytest_mock import MockerFixture

from jvstable.scraping.sites.netkeiba import (
    _RE_RACE_ID,
    NETKEIBA_BASE_URL,
    NETKEIBA_COMMENT_URL,
    NETKEIBA_LOGIN_URL,
    NETKEIBA_MYPAGE_URL,
    NETKEIBA_OIKIRI_URL,
    NETKEIBA_RACE_LIST_URL,
    LoginResult,
    NetkeibaCredentials,
    NetkeibaScraper,
    NkCommentEntry,
    NkTrainingEntry,
    RaceNameEntry,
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
        """ログインリンクが存在しない場合はセッション有効."""
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir="/tmp/state")
        mock_path = MagicMock()
        mock_path.exists.return_value = True
        browser._storage_state_path = mock_path
        page = AsyncMock()

        async def _query_selector(selector: str) -> AsyncMock | None:
            # 「ログイン」リンクが無い → セッション有効
            if "ログイン" in selector or "pid=login" in selector:
                return None
            return None

        page.query_selector = AsyncMock(side_effect=_query_selector)
        browser.new_page = AsyncMock(return_value=page)
        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        result = await scraper._check_session_valid()
        assert result is True
        assert scraper._page is page

    @pytest.mark.anyio
    async def test_check_session_has_login_link(self) -> None:
        """ログインリンクがある場合はセッション無効."""
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir="/tmp/state")
        mock_path = MagicMock()
        mock_path.exists.return_value = True
        browser._storage_state_path = mock_path
        page = AsyncMock()

        async def _query_selector(selector: str) -> AsyncMock | None:
            # 「ログイン」リンクがある → 未ログイン
            if "ログイン" in selector or "pid=login" in selector:
                return AsyncMock()
            return None

        page.query_selector = AsyncMock(side_effect=_query_selector)
        browser.new_page = AsyncMock(return_value=page)
        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        result = await scraper._check_session_valid()
        assert result is False
        page.close.assert_awaited()

    @pytest.mark.anyio
    async def test_check_session_no_login_link_means_valid(self) -> None:
        """ログインリンクが無ければログアウトリンクが無くてもセッション有効.

        netkeiba ではログイン後「アカウント」が表示され
        「ログアウト」はドロップダウン内に隠れるため。
        """
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir="/tmp/state")
        mock_path = MagicMock()
        mock_path.exists.return_value = True
        browser._storage_state_path = mock_path
        page = AsyncMock()
        page.query_selector = AsyncMock(return_value=None)
        browser.new_page = AsyncMock(return_value=page)
        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        result = await scraper._check_session_valid()
        assert result is True
        assert scraper._page is page

    @pytest.mark.anyio
    async def test_check_session_error_returns_false(self) -> None:
        """セッション検証中にエラーが発生した場合."""
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir="/tmp/state")
        mock_path = MagicMock()
        mock_path.exists.return_value = True
        browser._storage_state_path = mock_path
        browser.new_page = AsyncMock(side_effect=Exception("browser error"))
        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        result = await scraper._check_session_valid()
        assert result is False

    @pytest.mark.anyio
    async def test_check_session_no_session_file(self) -> None:
        """セッションファイルが存在しない場合はセッション検証をスキップ."""
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir="/tmp/state")
        mock_path = MagicMock()
        mock_path.exists.return_value = False
        browser._storage_state_path = mock_path
        browser.new_page = AsyncMock()
        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        result = await scraper._check_session_valid()
        assert result is False
        browser.new_page.assert_not_awaited()

    @pytest.mark.anyio
    async def test_login_with_saved_session(self) -> None:
        """保存済みセッションが有効な場合のログインテスト."""
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir="/tmp/state")
        mock_path = MagicMock()
        mock_path.exists.return_value = True
        browser._storage_state_path = mock_path
        page = AsyncMock()

        async def _query_selector(selector: str) -> AsyncMock | None:
            # ログインリンクは無い、ログアウトリンクはある → ログイン済み
            if "ログイン" in selector or "pid=login" in selector:
                return None
            if "ログアウト" in selector or "logout" in selector:
                return AsyncMock()
            return None

        page.query_selector = AsyncMock(side_effect=_query_selector)
        browser.new_page = AsyncMock(return_value=page)
        creds = NetkeibaCredentials(username="u", password="p")
        scraper = NetkeibaScraper(browser, credentials=creds, rate_limit_sec=0)
        result = await scraper.login()
        assert result.success is True
        assert scraper._logged_in is True

    @pytest.mark.anyio
    async def test_login_form_success(self) -> None:
        """フォームログインが成功するケース（ログインリンクなし）."""
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir=None)
        browser.save_storage_state = AsyncMock()
        page = AsyncMock()
        page.url = "https://db.netkeiba.com/top/"

        # フォーム要素の mock（login_id と pswd を分ける）
        login_id_mock = AsyncMock()
        pswd_mock = AsyncMock()
        form_mock = AsyncMock()
        form_mock.get_attribute = AsyncMock(return_value=None)

        async def _query_selector(sel: str) -> AsyncMock | None:
            # CAPTCHA 検出: なし
            if "recaptcha" in sel or "hcaptcha" in sel or "sitekey" in sel:
                return None
            if sel == "form":
                return form_mock
            # フォームフィールド
            if 'name="login_id"' in sel:
                return login_id_mock
            if 'name="pswd"' in sel:
                return pswd_mock
            # ログイン成功判定: ログインリンクなし、ログアウトリンクあり
            if "ログイン" in sel or "pid=login" in sel:
                return None
            if "ログアウト" in sel or "logout" in sel:
                return AsyncMock()
            return None

        page.query_selector = AsyncMock(side_effect=_query_selector)

        # expect_navigation の async context manager mock
        nav_cm = AsyncMock()
        nav_cm.__aenter__ = AsyncMock(return_value=None)
        nav_cm.__aexit__ = AsyncMock(return_value=False)
        page.expect_navigation = MagicMock(return_value=nav_cm)

        browser.new_page = AsyncMock(return_value=page)
        creds = NetkeibaCredentials(username="u", password="p")
        scraper = NetkeibaScraper(browser, credentials=creds, rate_limit_sec=0)
        result = await scraper.login()
        assert result.success is True
        assert result.username == "u"
        # Enter キーが pswd フィールドで押されたことを確認
        pswd_mock.press.assert_called_once_with("Enter")

    @pytest.mark.anyio
    async def test_login_form_failure_login_link_remains(self) -> None:
        """ログインフォーム送信後にログインリンクが残存するケース."""
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir=None)
        page = AsyncMock()
        page.url = "https://regist.netkeiba.com/account/?pid=login"

        login_id_mock = AsyncMock()
        pswd_mock = AsyncMock()
        form_mock = AsyncMock()
        form_mock.get_attribute = AsyncMock(return_value=None)

        async def _query_selector(sel: str) -> AsyncMock | None:
            if "recaptcha" in sel or "hcaptcha" in sel or "sitekey" in sel:
                return None
            if sel == "form":
                return form_mock
            if 'name="login_id"' in sel:
                return login_id_mock
            if 'name="pswd"' in sel:
                return pswd_mock
            # ログインリンクあり → 失敗
            if "ログイン" in sel or "pid=login" in sel:
                return AsyncMock()
            if "error" in sel or "errMsg" in sel:
                el = AsyncMock()
                el.text_content = AsyncMock(return_value="パスワードが違います")
                return el
            return None

        page.query_selector = AsyncMock(side_effect=_query_selector)
        nav_cm = AsyncMock()
        nav_cm.__aenter__ = AsyncMock(return_value=None)
        nav_cm.__aexit__ = AsyncMock(return_value=False)
        page.expect_navigation = MagicMock(return_value=nav_cm)

        browser.new_page = AsyncMock(return_value=page)
        creds = NetkeibaCredentials(username="u", password="p")
        scraper = NetkeibaScraper(browser, credentials=creds, rate_limit_sec=0)
        result = await scraper.login()
        assert result.success is False
        assert "パスワードが違います" in result.message

    @pytest.mark.anyio
    async def test_login_form_success_no_logout_link(self) -> None:
        """ログインリンクが消えればログアウトリンクがなくても成功と判定する.

        netkeiba ではログイン後「アカウント」が表示され
        「ログアウト」はドロップダウン内に隠れるため、
        「ログイン」リンクの不在をもって成功と判定する。
        """
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir=None)
        browser.save_storage_state = AsyncMock()
        page = AsyncMock()
        page.url = "https://www.netkeiba.com/"

        login_id_mock = AsyncMock()
        pswd_mock = AsyncMock()
        form_mock = AsyncMock()
        form_mock.get_attribute = AsyncMock(return_value=None)

        async def _query_selector(sel: str) -> AsyncMock | None:
            if "recaptcha" in sel or "hcaptcha" in sel or "sitekey" in sel:
                return None
            if sel == "form":
                return form_mock
            if 'name="login_id"' in sel:
                return login_id_mock
            if 'name="pswd"' in sel:
                return pswd_mock
            # ログインリンクもログアウトリンクもない（「アカウント」のみ）
            return None

        page.query_selector = AsyncMock(side_effect=_query_selector)
        nav_cm = AsyncMock()
        nav_cm.__aenter__ = AsyncMock(return_value=None)
        nav_cm.__aexit__ = AsyncMock(return_value=False)
        page.expect_navigation = MagicMock(return_value=nav_cm)

        browser.new_page = AsyncMock(return_value=page)
        creds = NetkeibaCredentials(username="u", password="p")
        scraper = NetkeibaScraper(browser, credentials=creds, rate_limit_sec=0)
        result = await scraper.login()
        assert result.success is True
        assert result.username == "u"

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
    async def test_scrape_race_names_no_results(self, mocker: MockerFixture) -> None:
        """レースが 0 件の場合."""
        from datetime import date

        mock_logger = mocker.patch("jvstable.scraping.sites.netkeiba.logger")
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
        mock_logger.info.assert_called_once()
        mock_logger.warning.assert_not_called()

    @pytest.mark.anyio
    async def test_scrape_race_names_no_title(self, mocker: MockerFixture) -> None:
        """ItemTitle が見つからないリンクはスキップされる."""
        from datetime import date

        mock_logger = mocker.patch("jvstable.scraping.sites.netkeiba.logger")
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
        mock_logger.warning.assert_called_once()

    @pytest.mark.anyio
    async def test_scrape_comments_with_explicit_page(self) -> None:
        """page 引数を渡した場合、self._page を使用せず提供されたページを使う."""
        browser = MagicMock()
        page = AsyncMock()
        response = AsyncMock()
        response.status = 200
        page.goto = AsyncMock(return_value=response)
        page.content = AsyncMock(
            return_value='<html><body><div class="FileLoader"></div></body></html>'
        )
        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        entries = await scraper.scrape_comments(
            "202602100511", "202605010511", page=page
        )
        assert entries == []
        assert scraper._page is None
        browser.new_page.assert_not_called()

    @pytest.mark.anyio
    async def test_scrape_training_with_explicit_page(self) -> None:
        """page 引数を渡した場合、self._page を使用せず提供されたページを使う."""
        browser = MagicMock()
        page = AsyncMock()
        response = AsyncMock()
        response.status = 200
        page.goto = AsyncMock(return_value=response)
        page.content = AsyncMock(
            return_value='<html><body><div class="FileLoader"></div></body></html>'
        )
        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        entries = await scraper.scrape_training(
            "202602100511", "202605010511", page=page
        )
        assert entries == []
        assert scraper._page is None
        browser.new_page.assert_not_called()

    @pytest.mark.anyio
    async def test_scrape_comments_unavailable_notice_skips(self) -> None:
        """公開対象外の案内文がある場合は空リストを返す."""
        browser = MagicMock()
        page = AsyncMock()
        response = AsyncMock()
        response.status = 200
        page.goto = AsyncMock(return_value=response)
        page.content = AsyncMock(
            return_value=(
                "<html><body>"
                '<p class="Inner_Txt01">'
                "厩舎コメント公開の対象は新馬戦と特別レースです。"
                "</p>"
                "</body></html>"
            )
        )
        browser.new_page = AsyncMock(return_value=page)
        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        entries = await scraper.scrape_comments("202602100511", "202605010511")
        assert entries == []
        # 早期リターンするため wait_for_selector は呼ばれない
        page.wait_for_selector.assert_not_awaited()

    @pytest.mark.anyio
    async def test_scrape_comments_redirected_treated_as_unavailable(self) -> None:
        """遷移先が別URLへリダイレクトされた場合は未提供として空リストを返す."""
        browser = MagicMock()
        page = AsyncMock()
        response = AsyncMock()
        response.status = 200
        response.url = "https://race.netkeiba.com/error/not_available.html"
        page.goto = AsyncMock(return_value=response)
        browser.new_page = AsyncMock(return_value=page)

        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        entries = await scraper.scrape_comments("202602100511", "202605010511")
        assert entries == []
        page.content.assert_not_awaited()
        page.wait_for_selector.assert_not_awaited()

    @pytest.mark.anyio
    async def test_scrape_training_no_oikiri_table_skips(self) -> None:
        """OikiriTable / All_Oikiri_Table が無い場合は空リストを返す."""
        browser = MagicMock()
        page = AsyncMock()
        response = AsyncMock()
        response.status = 200
        page.goto = AsyncMock(return_value=response)
        page.content = AsyncMock(
            return_value=(
                "<html><body>"
                '<div class="FileLoader">'
                '<img src="https://cdn.netkeiba.com/img.race/common/img/common/'
                'gif-load.gif?2019080101" alt="">'
                "</div></body></html>"
            )
        )
        browser.new_page = AsyncMock(return_value=page)
        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        entries = await scraper.scrape_training("202602100511", "202605010511")
        assert entries == []
        page.wait_for_selector.assert_awaited_once()

    @pytest.mark.anyio
    async def test_scrape_training_pre_open_notice_skips_wait(self) -> None:
        """公開予定メッセージがある場合は待機せず未提供として返す."""
        browser = MagicMock()
        page = AsyncMock()
        response = AsyncMock()
        response.status = 200
        response.url = (
            "https://race.netkeiba.com/race/oikiri.html?race_id=202605010511&type=3"
        )
        page.goto = AsyncMock(return_value=response)
        page.content = AsyncMock(
            return_value=(
                "<html><body>"
                '<div class="Race_Infomation_Box">レース前日 13時 公開予定です。</div>'
                "</body></html>"
            )
        )
        browser.new_page = AsyncMock(return_value=page)

        scraper = NetkeibaScraper(browser, rate_limit_sec=0)
        entries = await scraper.scrape_training("202602100511", "202605010511")
        assert entries == []
        page.wait_for_selector.assert_not_awaited()
        page.content.assert_awaited_once()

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


# ------------------------------------------------------------------
# NkCommentEntry
# ------------------------------------------------------------------


class TestNkCommentEntry:
    """NkCommentEntry のテスト."""

    def test_fields(self) -> None:
        entry = NkCommentEntry(
            race_id="202602100511",
            horse_number=1,
            nk_stable_comment="Ｑ　見通しを〈安川〉\nA　好調です。〈萩原師〉",
            nk_stable_comment_extracted="好調です。",
            nk_stable_evaluation="◎",
        )
        assert entry.race_id == "202602100511"
        assert entry.horse_number == 1
        assert entry.nk_stable_comment is not None
        assert "A　好調です" in entry.nk_stable_comment
        assert entry.nk_stable_comment_extracted == "好調です。"
        assert entry.nk_stable_evaluation == "◎"

    def test_extracted_independent_of_comment(self) -> None:
        """nk_stable_comment_extracted は nk_stable_comment とは独立したフィールドである."""
        entry = NkCommentEntry(
            race_id="R001",
            horse_number=1,
            nk_stable_comment="Ｑ　質問\nA　回答テキスト。〈師〉",
            nk_stable_comment_extracted="回答テキスト。",
            nk_stable_evaluation="○",
        )
        # comment には話者名を含む
        assert "〈師〉" in (entry.nk_stable_comment or "")
        # extracted には話者名を含まない
        assert "〈師〉" not in (entry.nk_stable_comment_extracted or "")


# ------------------------------------------------------------------
# NETKEIBA_COMMENT_URL
# ------------------------------------------------------------------


class TestCommentURL:
    """コメント URL テンプレートのテスト."""

    def test_format(self) -> None:
        url = NETKEIBA_COMMENT_URL.format(race_id="202605010511")
        assert "comment.html" in url
        assert "race_id=202605010511" in url


# ------------------------------------------------------------------
# NetkeibaScraper._parse_comment_html
# ------------------------------------------------------------------


class TestParseCommentHtml:
    """_parse_comment_html のテスト."""

    _VALID_HTML = """
    <html><body>
    <table id="All_Comment_Table" class="Stable_Comment">
    <tbody>
    <tr>
      <th>枠</th><th>馬番</th><th>馬名</th><th>コメント</th><th>評価</th>
    </tr>
    <tr>
      <td class="Waku1">1</td>
      <td class="Waku">1</td>
      <td class="Horse_Name"><a href="#">テスト馬A</a></td>
      <td class="txt_l">
        <dl class="Comment_Cell">
          <dt>Ｑ　見通しを〈安川〉</dt>
          <dd>距離はもう少しあってもいい。<span>〈萩原師〉</span></dd>
        </dl>
      </td>
      <td class="Hyoka">
        <span class="Icon_RaceInfo Icon_Mark_01"></span>
      </td>
    </tr>
    <tr>
      <td class="Waku1">1</td>
      <td class="Waku">2</td>
      <td class="Horse_Name"><a href="#">テスト馬B</a></td>
      <td class="txt_l">
        <dl class="Comment_Cell">
          <dt>Ｑ　前走は〈文元〉</dt>
          <dd>いい勝ち方ができた。<span>〈林師〉</span></dd>
        </dl>
      </td>
      <td class="Hyoka">
        <span class="Icon_RaceInfo Icon_Mark_02"></span>
      </td>
    </tr>
    <tr>
      <td class="Waku2">2</td>
      <td class="Waku">3</td>
      <td class="Horse_Name"><a href="#">テスト馬C</a></td>
      <td class="txt_l">
        <dl class="Comment_Cell">
          <dt>Ｑ　期待の程を〈矢野〉</dt>
          <dd>楽しみにしている。<span>〈北村助手〉</span></dd>
        </dl>
      </td>
      <td class="Hyoka">
        <span class="Icon_RaceInfo Icon_Mark_03"></span>
      </td>
    </tr>
    </tbody>
    </table>
    </body></html>
    """

    def test_parse_valid_html(self) -> None:
        """正常な HTML から 3 頭分のエントリーを取得できる."""
        entries = NetkeibaScraper._parse_comment_html("202602100511", self._VALID_HTML)

        assert len(entries) == 3

        # 馬番 1: ◎
        assert entries[0].horse_number == 1
        assert entries[0].nk_stable_comment is not None
        assert "Ｑ　見通しを〈安川〉" in entries[0].nk_stable_comment
        assert (
            "A　距離はもう少しあってもいい。〈萩原師〉" in entries[0].nk_stable_comment
        )
        assert entries[0].nk_stable_evaluation == "◎"

        # 馬番 2: ○
        assert entries[1].horse_number == 2
        assert entries[1].nk_stable_evaluation == "○"

        # 馬番 3: △
        assert entries[2].horse_number == 3
        assert entries[2].nk_stable_evaluation == "△"

    def test_comment_format(self) -> None:
        """コメントが dt + 改行 + 'A　' + dd の形式で格納される."""
        entries = NetkeibaScraper._parse_comment_html("R001", self._VALID_HTML)
        comment = entries[0].nk_stable_comment
        assert comment is not None
        lines = comment.split("\n")
        assert len(lines) == 2
        assert lines[0] == "Ｑ　見通しを〈安川〉"
        assert lines[1].startswith("A　")

    def test_comment_extracted_excludes_span(self) -> None:
        """nk_stable_comment_extracted が dd 要素から span を除外したテキストである."""
        entries = NetkeibaScraper._parse_comment_html("R001", self._VALID_HTML)
        # nk_stable_comment には span テキストを含む（従来通り）
        assert "〈萩原師〉" in (entries[0].nk_stable_comment or "")
        # nk_stable_comment_extracted には span テキストを含まない
        extracted = entries[0].nk_stable_comment_extracted
        assert extracted is not None
        assert "〈萩原師〉" not in extracted
        assert extracted == "距離はもう少しあってもいい。"

    def test_comment_extracted_all_entries(self) -> None:
        """全エントリーで nk_stable_comment_extracted が正しく抽出される."""
        entries = NetkeibaScraper._parse_comment_html("R001", self._VALID_HTML)
        assert entries[0].nk_stable_comment_extracted == "距離はもう少しあってもいい。"
        assert entries[1].nk_stable_comment_extracted == "いい勝ち方ができた。"
        assert entries[2].nk_stable_comment_extracted == "楽しみにしている。"

    def test_comment_extracted_no_span(self) -> None:
        """dd に span がない場合は dd 全体のテキストが extracted になる."""
        html = """
        <table id="All_Comment_Table">
        <tr>
          <td class="Waku1">1</td>
          <td class="Waku">1</td>
          <td class="Horse_Name">テスト</td>
          <td class="txt_l">
            <dl class="Comment_Cell">
              <dt>Ｑ　質問</dt><dd>回答テキスト。</dd>
            </dl>
          </td>
          <td class="Hyoka">
            <span class="Icon_RaceInfo Icon_Mark_01"></span>
          </td>
        </tr>
        </table>
        """
        entries = NetkeibaScraper._parse_comment_html("R001", html)
        assert entries[0].nk_stable_comment_extracted == "回答テキスト。"

    def test_no_table(self) -> None:
        """テーブルが見つからない場合は空リストを返す."""
        html = "<html><body><p>データなし</p></body></html>"
        entries = NetkeibaScraper._parse_comment_html("R001", html)
        assert entries == []

    def test_header_only(self) -> None:
        """ヘッダ行のみでデータ行がない場合."""
        html = """
        <table id="All_Comment_Table">
        <tr><th>枠</th><th>馬番</th><th>馬名</th></tr>
        </table>
        """
        entries = NetkeibaScraper._parse_comment_html("R001", html)
        assert entries == []

    def test_no_evaluation(self) -> None:
        """評価アイコンがない場合は nk_stable_evaluation が None."""
        html = """
        <table id="All_Comment_Table">
        <tr>
          <td class="Waku1">1</td>
          <td class="Waku">5</td>
          <td class="Horse_Name">テスト</td>
          <td class="txt_l">
            <dl class="Comment_Cell">
              <dt>Ｑ　質問</dt><dd>回答</dd>
            </dl>
          </td>
          <td class="Hyoka"></td>
        </tr>
        </table>
        """
        entries = NetkeibaScraper._parse_comment_html("R001", html)
        assert len(entries) == 1
        assert entries[0].horse_number == 5
        assert entries[0].nk_stable_evaluation is None
        assert entries[0].nk_stable_comment is not None

    def test_unknown_icon_mark(self) -> None:
        """未知の Icon_Mark クラスの場合は evaluation が None."""
        html = """
        <table id="All_Comment_Table">
        <tr>
          <td class="Waku1">1</td>
          <td class="Waku">1</td>
          <td class="Horse_Name">テスト</td>
          <td class="txt_l">
            <dl class="Comment_Cell"><dt>Q</dt><dd>A</dd></dl>
          </td>
          <td class="Hyoka">
            <span class="Icon_RaceInfo Icon_Mark_99"></span>
          </td>
        </tr>
        </table>
        """
        entries = NetkeibaScraper._parse_comment_html("R001", html)
        assert len(entries) == 1
        assert entries[0].nk_stable_evaluation is None


# ------------------------------------------------------------------
# NkTrainingEntry
# ------------------------------------------------------------------


class TestNkTrainingEntry:
    """NkTrainingEntry のテスト."""

    def test_fields(self) -> None:
        entry = NkTrainingEntry(
            race_id="202608020211",
            horse_number=1,
            nk_training_brief="キビキビ",
            nk_training_evaluation="B",
        )
        assert entry.race_id == "202608020211"
        assert entry.horse_number == 1
        assert entry.nk_training_brief == "キビキビ"
        assert entry.nk_training_evaluation == "B"

    def test_none_fields(self) -> None:
        entry = NkTrainingEntry(
            race_id="202608020211",
            horse_number=2,
            nk_training_brief=None,
            nk_training_evaluation=None,
        )
        assert entry.nk_training_brief is None
        assert entry.nk_training_evaluation is None


# ------------------------------------------------------------------
# NETKEIBA_OIKIRI_URL
# ------------------------------------------------------------------


class TestOikiriURL:
    """調教評価 URL テンプレートのテスト."""

    def test_format(self) -> None:
        url = NETKEIBA_OIKIRI_URL.format(race_id="202608020211")
        assert "oikiri.html" in url
        assert "race_id=202608020211" in url
        assert "type=3" in url


# ------------------------------------------------------------------
# NetkeibaScraper._parse_oikiri_html
# ------------------------------------------------------------------


class TestParseOikiriHtml:
    """_parse_oikiri_html のテスト."""

    # 現行 DOM: id は空文字、class に OikiriTable がある
    _VALID_HTML = """
    <html><body>
    <table class="race_table_01 nk_tb_common OikiriTable OikiriType2 Stable_Time" id="">
    <tbody>
    <tr align="center">
      <th width="20">枠</th>
      <th width="20">馬<br>番</th>
      <th width="180">馬名</th>
      <th colspan="2">評価</th>
    </tr>
    <tr class="OikiriDataHead1 HorseList">
      <td rowspan="1" class="Waku1"><span>1</span></td>
      <td rowspan="1" class="Umaban">1</td>
      <td rowspan="1" class="Horse_Info fc">
        <div class="Horse_Name"><a href="#">アブキールベイ</a></div>
      </td>
      <td class="Training_Critic">キビキビ</td>
      <td width="25" class="Rank_キビキビ">B</td>
    </tr>
    <tr class="OikiriDataHead2 HorseList">
      <td rowspan="1" class="Waku1"><span>1</span></td>
      <td rowspan="1" class="Umaban">2</td>
      <td rowspan="1" class="Horse_Info fc">
        <div class="Horse_Name"><a href="#">ダノンマッキンリー</a></div>
      </td>
      <td class="Training_Critic">迫力十分</td>
      <td width="25" class="Rank_迫力十分">B</td>
    </tr>
    <tr class="OikiriDataHead7 HorseList">
      <td rowspan="1" class="Waku4"><span>4</span></td>
      <td rowspan="1" class="Umaban">7</td>
      <td rowspan="1" class="Horse_Info fc">
        <div class="Horse_Name"><a href="#">オタルエバー</a></div>
      </td>
      <td class="Training_Critic">反応平凡</td>
      <td width="25" class="Rank_反応平凡">C</td>
    </tr>
    </tbody>
    </table>
    </body></html>
    """

    # 旧 DOM 互換: id="All_Oikiri_Table"（OikiriTable クラスなし）
    _LEGACY_HTML = """
    <html><body>
    <table class="race_table_01" id="All_Oikiri_Table">
    <tbody>
    <tr class="OikiriDataHead1 HorseList">
      <td class="Umaban">1</td>
      <td class="Training_Critic">目立たず</td>
      <td class="Rank_目立たず">C</td>
    </tr>
    </tbody>
    </table>
    </body></html>
    """

    def test_parse_valid_html(self) -> None:
        """正常な HTML から 3 頭分のエントリーを取得できる."""
        entries = NetkeibaScraper._parse_oikiri_html("202608020211", self._VALID_HTML)

        assert len(entries) == 3

        # 馬番 1
        assert entries[0].horse_number == 1
        assert entries[0].nk_training_brief == "キビキビ"
        assert entries[0].nk_training_evaluation == "B"

        # 馬番 2
        assert entries[1].horse_number == 2
        assert entries[1].nk_training_brief == "迫力十分"
        assert entries[1].nk_training_evaluation == "B"

        # 馬番 7
        assert entries[2].horse_number == 7
        assert entries[2].nk_training_brief == "反応平凡"
        assert entries[2].nk_training_evaluation == "C"

    def test_parse_legacy_all_oikiri_table_id(self) -> None:
        """旧 DOM（id=All_Oikiri_Table）からも取得できる."""
        entries = NetkeibaScraper._parse_oikiri_html("202608080412", self._LEGACY_HTML)
        assert len(entries) == 1
        assert entries[0].horse_number == 1
        assert entries[0].nk_training_brief == "目立たず"
        assert entries[0].nk_training_evaluation == "C"

    def test_race_id_preserved(self) -> None:
        """race_id がエントリーに正しく設定される."""
        entries = NetkeibaScraper._parse_oikiri_html("202608020211", self._VALID_HTML)
        for entry in entries:
            assert entry.race_id == "202608020211"

    def test_no_table(self) -> None:
        """テーブルが見つからない場合は空リストを返す."""
        html = "<html><body><p>データなし</p></body></html>"
        entries = NetkeibaScraper._parse_oikiri_html("R001", html)
        assert entries == []

    def test_header_only(self) -> None:
        """ヘッダ行のみでデータ行がない場合."""
        html = """
        <table id="All_Oikiri_Table">
        <tr><th>枠</th><th>馬番</th><th>馬名</th></tr>
        </table>
        """
        entries = NetkeibaScraper._parse_oikiri_html("R001", html)
        assert entries == []

    def test_no_training_critic(self) -> None:
        """Training_Critic がない場合は nk_training_brief が None."""
        html = """
        <table id="All_Oikiri_Table">
        <tr>
          <td class="Waku1"><span>1</span></td>
          <td class="Umaban">5</td>
          <td class="Horse_Info fc">
            <div class="Horse_Name">テスト</div>
          </td>
          <td width="25" class="Rank_好調">A</td>
          <td></td>
        </tr>
        </table>
        """
        entries = NetkeibaScraper._parse_oikiri_html("R001", html)
        assert len(entries) == 1
        assert entries[0].horse_number == 5
        assert entries[0].nk_training_brief is None
        assert entries[0].nk_training_evaluation == "A"

    def test_no_rank(self) -> None:
        """Rank_ クラスがない場合は nk_training_evaluation が None."""
        html = """
        <table id="All_Oikiri_Table">
        <tr>
          <td class="Waku1"><span>1</span></td>
          <td class="Umaban">3</td>
          <td class="Horse_Info fc">
            <div class="Horse_Name">テスト</div>
          </td>
          <td class="Training_Critic">好調持続</td>
          <td></td>
        </tr>
        </table>
        """
        entries = NetkeibaScraper._parse_oikiri_html("R001", html)
        assert len(entries) == 1
        assert entries[0].horse_number == 3
        assert entries[0].nk_training_brief == "好調持続"
        assert entries[0].nk_training_evaluation is None

    def test_various_evaluations(self) -> None:
        """A〜D の各評価が正しく取得される."""
        html = """
        <table id="All_Oikiri_Table">
        <tr>
          <td class="Waku1"><span>1</span></td>
          <td class="Umaban">1</td>
          <td class="Horse_Info fc"><div class="Horse_Name">馬A</div></td>
          <td class="Training_Critic">絶好調</td>
          <td class="Rank_絶好調">A</td>
          <td></td>
        </tr>
        <tr>
          <td class="Waku2"><span>2</span></td>
          <td class="Umaban">3</td>
          <td class="Horse_Info fc"><div class="Horse_Name">馬B</div></td>
          <td class="Training_Critic">平凡</td>
          <td class="Rank_平凡">C</td>
          <td></td>
        </tr>
        <tr>
          <td class="Waku3"><span>3</span></td>
          <td class="Umaban">5</td>
          <td class="Horse_Info fc"><div class="Horse_Name">馬C</div></td>
          <td class="Training_Critic">不安</td>
          <td class="Rank_不安">D</td>
          <td></td>
        </tr>
        </table>
        """
        entries = NetkeibaScraper._parse_oikiri_html("R001", html)
        assert len(entries) == 3
        assert entries[0].nk_training_evaluation == "A"
        assert entries[1].nk_training_evaluation == "C"
        assert entries[2].nk_training_evaluation == "D"
