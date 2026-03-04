"""scraping.sites.nishida の単体テスト.

NishidaScraper, SpeedFigureEntry, レース検証, パーサーのテスト。
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from jvstable.scraping.sites.nishida import (
    COURSE_NAME_MAP,
    NishidaScraper,
    SpeedFigureEntry,
)


# ------------------------------------------------------------------
# SpeedFigureEntry
# ------------------------------------------------------------------


class TestSpeedFigureEntry:
    """SpeedFigureEntry のテスト."""

    def test_fields(self) -> None:
        entry = SpeedFigureEntry(
            race_id="202506050311", horse_number=5, speed_figure=72.5
        )
        assert entry.race_id == "202506050311"
        assert entry.horse_number == 5
        assert entry.speed_figure == 72.5


# ------------------------------------------------------------------
# COURSE_NAME_MAP
# ------------------------------------------------------------------


class TestCourseNameMap:
    """競馬場コードマッピングのテスト."""

    def test_all_10_venues(self) -> None:
        assert len(COURSE_NAME_MAP) == 10

    def test_known_mappings(self) -> None:
        assert COURSE_NAME_MAP["01"] == "札幌"
        assert COURSE_NAME_MAP["05"] == "東京"
        assert COURSE_NAME_MAP["09"] == "阪神"


# ------------------------------------------------------------------
# NishidaScraper._verify_race_identity (static method)
# ------------------------------------------------------------------


class TestVerifyRaceIdentity:
    """NishidaScraper._verify_race_identity() のテスト."""

    def test_matching_race(self) -> None:
        html = "<html><body><nobr>3回東京2日 11R</nobr></body></html>"
        # nishida_race_id: YYJJKKDDRR → 年下2桁=25, 場コード=05(東京), 回次=03, 日次=02, R=11
        nishida_id = "2505030211"
        assert NishidaScraper._verify_race_identity(html, nishida_id) is True

    def test_mismatched_race(self) -> None:
        html = "<html><body><nobr>1回中山1日 1R</nobr></body></html>"
        nishida_id = "2505030211"
        assert NishidaScraper._verify_race_identity(html, nishida_id) is False

    def test_no_nobr_tag(self) -> None:
        html = "<html><body><p>No nobr</p></body></html>"
        nishida_id = "2505030211"
        assert NishidaScraper._verify_race_identity(html, nishida_id) is False

    def test_no_match_in_nobr(self) -> None:
        html = "<html><body><nobr>テストテキスト</nobr></body></html>"
        nishida_id = "2505030211"
        assert NishidaScraper._verify_race_identity(html, nishida_id) is False

    def test_race_name_with_round_prefix(self) -> None:
        """「第N回」がレース名に含まれていても正しく識別できる."""
        html = (
            '<html><body><nobr><b><font size="+2">第20回ジャパンカップ（GI）'
            "</font></b>　2000年11月26日（日） 15:20　6回東京8日 10R　"
            '<font style="background-color:#ccff99">芝・左 2400m</font>'
            "　晴　良　サラ系4歳以上　オープン （国際）（指定） 定量</nobr>"
            "</body></html>"
        )
        nishida_id = "0005060810"
        assert NishidaScraper._verify_race_identity(html, nishida_id) is True

    def test_race_name_with_round_prefix_mismatch(self) -> None:
        """「第N回」がレース名に含まれるが、実際のレース情報と不一致の場合."""
        html = (
            '<html><body><nobr><b><font size="+2">第20回ジャパンカップ（GI）'
            "</font></b>　2000年11月26日（日） 15:20　6回東京8日 10R　"
            "</nobr></body></html>"
        )
        nishida_id = "0005030211"
        assert NishidaScraper._verify_race_identity(html, nishida_id) is False


# ------------------------------------------------------------------
# NishidaScraper._find_row_by_label (static method)
# ------------------------------------------------------------------


class TestFindRowByLabel:
    """NishidaScraper._find_row_by_label() のテスト."""

    def test_finds_matching_row(self) -> None:
        from bs4 import BeautifulSoup

        html = """
        <table>
            <tr><td>1</td><td>2</td><td>馬番</td></tr>
            <tr><td>A</td><td>B</td><td>着順</td></tr>
        </table>
        """
        soup = BeautifulSoup(html, "lxml")
        table = soup.find("table")
        assert table is not None
        row = NishidaScraper._find_row_by_label(table, "馬番")
        assert row is not None
        cells = row.find_all("td")
        assert cells[0].get_text() == "1"

    def test_no_matching_row(self) -> None:
        from bs4 import BeautifulSoup

        html = """
        <table>
            <tr><td>1</td><td>2</td><td>着順</td></tr>
        </table>
        """
        soup = BeautifulSoup(html, "lxml")
        table = soup.find("table")
        assert table is not None
        row = NishidaScraper._find_row_by_label(table, "馬番")
        assert row is None


# ------------------------------------------------------------------
# NishidaScraper._find_speed_figure_row (static method)
# ------------------------------------------------------------------


class TestFindSpeedFigureRow:
    """NishidaScraper._find_speed_figure_row() のテスト."""

    def test_finds_speed_row(self) -> None:
        from bs4 import BeautifulSoup

        html = """
        <table>
            <tr><td>header</td><td>レース結果</td></tr>
            <tr><td>72.5</td><td></td></tr>
            <tr><td>next</td><td>次のセクション</td></tr>
        </table>
        """
        soup = BeautifulSoup(html, "lxml")
        table = soup.find("table")
        assert table is not None
        row = NishidaScraper._find_speed_figure_row(table)
        assert row is not None
        cells = row.find_all("td")
        assert cells[0].get_text(strip=True) == "72.5"

    def test_no_result_row(self) -> None:
        from bs4 import BeautifulSoup

        html = """
        <table>
            <tr><td>test</td><td>着順</td></tr>
        </table>
        """
        soup = BeautifulSoup(html, "lxml")
        table = soup.find("table")
        assert table is not None
        row = NishidaScraper._find_speed_figure_row(table)
        assert row is None


# ------------------------------------------------------------------
# NishidaScraper._parse_speed_figure_html (static method)
# ------------------------------------------------------------------


class TestParseSpeedFigureHtml:
    """NishidaScraper._parse_speed_figure_html() のテスト."""

    def test_no_table(self) -> None:
        html = "<html><body></body></html>"
        result = NishidaScraper._parse_speed_figure_html("R001", html)
        assert result == []

    def test_no_horse_row(self) -> None:
        html = '<html><body><table class="c1"><tr><td>data</td><td>着順</td></tr></table></body></html>'
        result = NishidaScraper._parse_speed_figure_html("R001", html)
        assert result == []

    def test_valid_data(self) -> None:
        html = """
        <html><body>
        <table class="c1">
            <tr><td class="c22">5</td><td class="c22">3</td><td>馬番</td></tr>
            <tr><td>header</td><td>レース結果</td></tr>
            <tr><td>72.5</td><td>68.3</td><td></td></tr>
            <tr><td>next</td><td>次のセクション</td></tr>
        </table>
        </body></html>
        """
        result = NishidaScraper._parse_speed_figure_html("R001", html)
        assert len(result) == 2
        assert result[0].horse_number == 5
        assert result[0].speed_figure == 72.5
        assert result[1].horse_number == 3
        assert result[1].speed_figure == 68.3

    def test_empty_speed_value_skipped(self) -> None:
        html = """
        <html><body>
        <table class="c1">
            <tr><td class="c22">5</td><td>馬番</td></tr>
            <tr><td>header</td><td>レース結果</td></tr>
            <tr><td></td><td></td></tr>
            <tr><td>next</td><td>次のセクション</td></tr>
        </table>
        </body></html>
        """
        result = NishidaScraper._parse_speed_figure_html("R001", html)
        assert result == []

    def test_non_numeric_speed_skipped(self) -> None:
        html = """
        <html><body>
        <table class="c1">
            <tr><td class="c22">5</td><td>馬番</td></tr>
            <tr><td>header</td><td>レース結果</td></tr>
            <tr><td>abc</td><td></td></tr>
            <tr><td>next</td><td>次のセクション</td></tr>
        </table>
        </body></html>
        """
        result = NishidaScraper._parse_speed_figure_html("R001", html)
        assert result == []

    def test_all_zero_treated_as_undetermined(self) -> None:
        """全馬のスピード指数が 0 の場合は未確定と判定して空リストを返す."""
        html = """
        <html><body>
        <table class="c1">
            <tr><td class="c22">3</td><td class="c22">2</td><td class="c22">1</td><td>馬番</td></tr>
            <tr><td>header</td><td>レース結果</td></tr>
            <tr><td>0</td><td>0</td><td>0</td><td></td></tr>
            <tr><td>next</td><td>次のセクション</td></tr>
        </table>
        </body></html>
        """
        result = NishidaScraper._parse_speed_figure_html("R001", html)
        assert result == []

    def test_partial_zero_not_treated_as_undetermined(self) -> None:
        """一部の馬だけ 0 の場合は有効なデータとして返す."""
        html = """
        <html><body>
        <table class="c1">
            <tr><td class="c22">3</td><td class="c22">2</td><td class="c22">1</td><td>馬番</td></tr>
            <tr><td>header</td><td>レース結果</td></tr>
            <tr><td>72.5</td><td>0</td><td>65.3</td><td></td></tr>
            <tr><td>next</td><td>次のセクション</td></tr>
        </table>
        </body></html>
        """
        result = NishidaScraper._parse_speed_figure_html("R001", html)
        assert len(result) == 3
        assert result[0].speed_figure == 72.5
        assert result[1].speed_figure == 0
        assert result[2].speed_figure == 65.3


# ------------------------------------------------------------------
# NishidaScraper async
# ------------------------------------------------------------------


class TestNishidaScraperInit:
    """NishidaScraper 初期化のテスト."""

    def test_init(self) -> None:
        browser = MagicMock()
        scraper = NishidaScraper(browser, rate_limit_sec=1.5)
        assert scraper.rate_limit_sec == 1.5
        assert scraper._page is None


class TestNishidaScraperAsync:
    """NishidaScraper の非同期メソッドテスト."""

    @pytest.mark.anyio
    async def test_scrape_speed_figure_with_explicit_page(self) -> None:
        """page 引数を渡した場合、self._page を使用せず提供されたページを使う."""
        browser = MagicMock()
        page = AsyncMock()
        response = AsyncMock()
        response.status = 200
        page.goto = AsyncMock(return_value=response)
        page.content = AsyncMock(
            return_value="<html><body><nobr>3回東京2日 11R</nobr></body></html>"
        )
        scraper = NishidaScraper(browser, rate_limit_sec=0)
        entries = await scraper.scrape_speed_figure(
            "202506050511", "2505030211", page=page
        )
        assert entries == []
        assert scraper._page is None
        browser.new_page.assert_not_called()

    @pytest.mark.anyio
    async def test_scrape_speed_figure_redirected_treated_as_unavailable(self) -> None:
        """遷移先が別URLへリダイレクトされた場合は未提供として空リストを返す."""
        browser = MagicMock()
        page = AsyncMock()
        response = AsyncMock()
        response.status = 200
        response.url = "https://jiro8.sakura.ne.jp/error/not_found"
        page.goto = AsyncMock(return_value=response)
        browser.new_page = AsyncMock(return_value=page)
        scraper = NishidaScraper(browser, rate_limit_sec=0)

        entries = await scraper.scrape_speed_figure("202506050511", "2505030211")
        assert entries == []
        page.content.assert_not_awaited()

    @pytest.mark.anyio
    async def test_close(self) -> None:
        browser = MagicMock()
        scraper = NishidaScraper(browser, rate_limit_sec=0)
        page = AsyncMock()
        scraper._page = page
        await scraper.close()
        page.close.assert_awaited_once()
        assert scraper._page is None

    @pytest.mark.anyio
    async def test_close_no_page(self) -> None:
        browser = MagicMock()
        scraper = NishidaScraper(browser, rate_limit_sec=0)
        await scraper.close()
        assert scraper._page is None

    @pytest.mark.anyio
    async def test_context_manager(self) -> None:
        browser = MagicMock()
        scraper = NishidaScraper(browser, rate_limit_sec=0)
        async with scraper as s:
            assert s is scraper
        assert scraper._page is None

    @pytest.mark.anyio
    async def test_wait_rate_limit_zero(self) -> None:
        browser = MagicMock()
        scraper = NishidaScraper(browser, rate_limit_sec=0)
        await scraper._wait_rate_limit()  # rate_limit_sec=0 は即時
