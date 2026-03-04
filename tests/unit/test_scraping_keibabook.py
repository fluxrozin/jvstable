"""scraping.sites.keibabook の単体テスト.

KeibabookCredentials, race_id 変換, 談話パーサー, 調教パーサー,
SVG 評価記号分類, KeibabookScraper のテスト。
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from pytest_mock import MockerFixture
from bs4 import BeautifulSoup

from jvstable.scraping.sites.keibabook import (
    DanwaEntry,
    KeibabookCredentials,
    KeibabookScraper,
    TrainingEntry,
    _classify_svg_eval,
    _is_eval_symbol,
    _normalize_eval_symbol,
    _parse_danwa_text,
    _parse_svg_fill_classes,
    _svg_element_has_fill,
    race_id_to_keibabook,
)


# ------------------------------------------------------------------
# race_id_to_keibabook
# ------------------------------------------------------------------


class TestRaceIdToKeibabook:
    """JV-Data → 競馬ブック race_id 変換のテスト."""

    def test_basic_conversion(self) -> None:
        # 東京 (course_cd=05) → kb place=04
        result = race_id_to_keibabook(
            "202506010511", round_number="03", day_number="02"
        )
        assert result == "202503040211"

    def test_all_courses(self) -> None:
        mappings = {
            "01": "08",
            "02": "09",
            "03": "06",
            "04": "07",
            "05": "04",
            "06": "05",
            "07": "02",
            "08": "00",
            "09": "01",
            "10": "03",
        }
        for jv_cd, kb_cd in mappings.items():
            # race_id は YYYYMMDDJJRR の 12 桁: course_cd は [8:10] に位置する
            race_id = f"20250601{jv_cd}11"
            result = race_id_to_keibabook(race_id, round_number="01", day_number="01")
            assert kb_cd in result

    def test_invalid_length_raises(self) -> None:
        with pytest.raises(ValueError, match="12 桁"):
            race_id_to_keibabook("12345")

    def test_unknown_course_cd_raises(self) -> None:
        with pytest.raises(ValueError, match="未対応"):
            race_id_to_keibabook("202506019911")


# ------------------------------------------------------------------
# _is_eval_symbol / _normalize_eval_symbol
# ------------------------------------------------------------------


class TestEvalSymbol:
    """評価記号の判定と正規化のテスト."""

    def test_known_symbols(self) -> None:
        for ch in "◎○▲△×☆★●◆◇":
            assert _is_eval_symbol(ch) is True

    def test_non_symbol(self) -> None:
        assert _is_eval_symbol("A") is False
        assert _is_eval_symbol("1") is False

    def test_geometric_shapes_range(self) -> None:
        # U+25A0 (Black Square)
        assert _is_eval_symbol("\u25a0") is True
        # U+25FF
        assert _is_eval_symbol("\u25ff") is True

    def test_normalize_ideographic_zero(self) -> None:
        assert _normalize_eval_symbol("\u3007") == "○"

    def test_normalize_multiplication_x(self) -> None:
        assert _normalize_eval_symbol("\u2715") == "×"
        assert _normalize_eval_symbol("\u2716") == "×"

    def test_normalize_unknown_passthrough(self) -> None:
        assert _normalize_eval_symbol("◎") == "◎"
        assert _normalize_eval_symbol("A") == "A"


# ------------------------------------------------------------------
# _parse_danwa_text
# ------------------------------------------------------------------


class TestParseDanwaText:
    """談話テキストパーサーのテスト."""

    def test_empty_text(self) -> None:
        assert _parse_danwa_text("") == (None, None, None)
        assert _parse_danwa_text("   ") == (None, None, None)

    def test_with_eval_and_source(self) -> None:
        text = "○テスト馬【矢野助手】大型で叩いた上積みは…"
        ev, src, comment = _parse_danwa_text(text)
        assert ev == "○"
        assert src == "矢野助手"
        assert comment == text

    def test_with_eval_and_trainer(self) -> None:
        text = "◎メタルスピード\n　斎藤誠師――東京はいい"
        ev, src, comment = _parse_danwa_text(text)
        assert ev == "◎"
        assert src == "斎藤誠師"
        assert comment == text

    def test_no_eval(self) -> None:
        text = "テスト馬【山田助手】状態は良い"
        ev, src, comment = _parse_danwa_text(text)
        assert ev is None
        assert src == "山田助手"
        assert comment == text

    def test_with_jockey_source(self) -> None:
        text = "○テスト馬【田中騎手】折り合い重視で調整した"
        ev, src, comment = _parse_danwa_text(text)
        assert ev == "○"
        assert src == "田中騎手"
        assert comment == text

    def test_with_groom_source(self) -> None:
        text = "○テスト馬【佐藤厩務員】落ち着きがあり状態は上向き"
        ev, src, comment = _parse_danwa_text(text)
        assert ev == "○"
        assert src == "佐藤厩務員"
        assert comment == text

    def test_no_source(self) -> None:
        text = "○テスト馬 普通のコメント"
        ev, src, comment = _parse_danwa_text(text)
        assert ev == "○"
        assert src is None
        assert comment == text

    def test_unicode_variant_normalized(self) -> None:
        text = "\u3007テスト"  # 〇 IDEOGRAPHIC NUMBER ZERO
        ev, src, comment = _parse_danwa_text(text)
        assert ev == "○"  # 正規化される


# ------------------------------------------------------------------
# SVG 評価記号
# ------------------------------------------------------------------


class TestParseSvgFillClasses:
    """_parse_svg_fill_classes() のテスト."""

    def test_with_style(self) -> None:
        html = "<svg><style>.st0{fill:none;} .st1{fill:#111;}</style></svg>"
        soup = BeautifulSoup(html, "lxml")
        svg = soup.find("svg")
        assert svg is not None
        result = _parse_svg_fill_classes(svg)
        assert result == {"st0": False, "st1": True}

    def test_no_style(self) -> None:
        html = "<svg><circle/></svg>"
        soup = BeautifulSoup(html, "lxml")
        svg = soup.find("svg")
        assert svg is not None
        result = _parse_svg_fill_classes(svg)
        assert result == {}


class TestSvgElementHasFill:
    """_svg_element_has_fill() のテスト."""

    def test_inline_fill_none(self) -> None:
        html = '<svg><circle style="fill:none;"/></svg>'
        soup = BeautifulSoup(html, "lxml")
        el = soup.find("circle")
        assert el is not None
        assert _svg_element_has_fill(el, {}) is False

    def test_inline_fill_color(self) -> None:
        html = '<svg><circle style="fill:#000;"/></svg>'
        soup = BeautifulSoup(html, "lxml")
        el = soup.find("circle")
        assert el is not None
        assert _svg_element_has_fill(el, {}) is True

    def test_fill_attribute_none(self) -> None:
        html = '<svg><circle fill="none"/></svg>'
        soup = BeautifulSoup(html, "lxml")
        el = soup.find("circle")
        assert el is not None
        assert _svg_element_has_fill(el, {}) is False

    def test_fill_attribute_color(self) -> None:
        html = '<svg><circle fill="#333"/></svg>'
        soup = BeautifulSoup(html, "lxml")
        el = soup.find("circle")
        assert el is not None
        assert _svg_element_has_fill(el, {}) is True

    def test_css_class(self) -> None:
        html = '<svg><circle class="st0"/></svg>'
        soup = BeautifulSoup(html, "lxml")
        el = soup.find("circle")
        assert el is not None
        assert _svg_element_has_fill(el, {"st0": False}) is False
        assert _svg_element_has_fill(el, {"st0": True}) is True

    def test_default_has_fill(self) -> None:
        html = "<svg><circle/></svg>"
        soup = BeautifulSoup(html, "lxml")
        el = soup.find("circle")
        assert el is not None
        assert _svg_element_has_fill(el, {}) is True


class TestClassifySvgEval:
    """_classify_svg_eval() のテスト."""

    def test_double_circle_no_fill(self) -> None:
        html = '<svg><circle style="fill:none;"/><circle style="fill:none;"/></svg>'
        soup = BeautifulSoup(html, "lxml")
        svg = soup.find("svg")
        assert svg is not None
        assert _classify_svg_eval(svg) == "◎"

    def test_double_circle_inner_fill(self) -> None:
        html = '<svg><circle style="fill:none;"/><circle style="fill:#000;"/></svg>'
        soup = BeautifulSoup(html, "lxml")
        svg = soup.find("svg")
        assert svg is not None
        assert _classify_svg_eval(svg) == "◉"

    def test_single_circle_no_fill(self) -> None:
        html = '<svg><circle style="fill:none;"/></svg>'
        soup = BeautifulSoup(html, "lxml")
        svg = soup.find("svg")
        assert svg is not None
        assert _classify_svg_eval(svg) == "○"

    def test_single_circle_fill(self) -> None:
        html = '<svg><circle style="fill:#000;"/></svg>'
        soup = BeautifulSoup(html, "lxml")
        svg = soup.find("svg")
        assert svg is not None
        assert _classify_svg_eval(svg) == "●"

    def test_two_lines(self) -> None:
        html = "<svg><line/><line/></svg>"
        soup = BeautifulSoup(html, "lxml")
        svg = soup.find("svg")
        assert svg is not None
        assert _classify_svg_eval(svg) == "×"

    def test_polygon_no_fill(self) -> None:
        html = '<svg><polygon style="fill:none;"/></svg>'
        soup = BeautifulSoup(html, "lxml")
        svg = soup.find("svg")
        assert svg is not None
        assert _classify_svg_eval(svg) == "△"

    def test_polygon_fill(self) -> None:
        html = '<svg><polygon style="fill:#000;"/></svg>'
        soup = BeautifulSoup(html, "lxml")
        svg = soup.find("svg")
        assert svg is not None
        assert _classify_svg_eval(svg) == "▲"

    def test_path_no_fill(self) -> None:
        html = '<svg><path style="fill:none;"/></svg>'
        soup = BeautifulSoup(html, "lxml")
        svg = soup.find("svg")
        assert svg is not None
        assert _classify_svg_eval(svg) == "☆"

    def test_path_fill(self) -> None:
        html = '<svg><path style="fill:#000;"/></svg>'
        soup = BeautifulSoup(html, "lxml")
        svg = soup.find("svg")
        assert svg is not None
        assert _classify_svg_eval(svg) == "★"

    def test_empty_svg(self) -> None:
        html = "<svg></svg>"
        soup = BeautifulSoup(html, "lxml")
        svg = soup.find("svg")
        assert svg is not None
        assert _classify_svg_eval(svg) is None


# ------------------------------------------------------------------
# KeibabookCredentials
# ------------------------------------------------------------------


class TestKeibabookCredentials:
    """KeibabookCredentials のテスト."""

    def test_from_env_both_set(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("KEIBABOOK_USERNAME", "kb_user")
        monkeypatch.setenv("KEIBABOOK_PASSWORD", "kb_pass")
        cred = KeibabookCredentials.from_env()
        assert cred is not None
        assert cred.username == "kb_user"

    def test_from_env_missing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("KEIBABOOK_USERNAME", raising=False)
        monkeypatch.delenv("KEIBABOOK_PASSWORD", raising=False)
        assert KeibabookCredentials.from_env() is None


# ------------------------------------------------------------------
# DanwaEntry / TrainingEntry
# ------------------------------------------------------------------


class TestDataclasses:
    """データクラスのテスト."""

    def test_danwa_entry(self) -> None:
        entry = DanwaEntry(
            race_id="202506050311",
            horse_number=1,
            kb_discourse_evaluation="◎",
            kb_stable_comment_source="矢野助手",
            kb_stable_comment="テストコメント",
        )
        assert entry.race_id == "202506050311"
        assert entry.kb_stable_comment == "テストコメント"

    def test_training_entry(self) -> None:
        entry = TrainingEntry(
            race_id="202506050311",
            horse_number=3,
            kb_training_brief="好仕上がり",
            kb_training_analysis="テスト分析",
        )
        assert entry.kb_training_brief == "好仕上がり"


# ------------------------------------------------------------------
# KeibabookScraper._parse_danwa_html (static method)
# ------------------------------------------------------------------


class TestParseDanwaHtml:
    """KeibabookScraper._parse_danwa_html() のテスト."""

    def test_not_found_page(self) -> None:
        html = "<html><body><p>指定されたページは存在しません</p></body></html>"
        result = KeibabookScraper._parse_danwa_html("R001", html)
        assert result == []

    def test_no_danwa_table(self) -> None:
        html = "<html><body><table class='other'></table></body></html>"
        result = KeibabookScraper._parse_danwa_html("R001", html)
        assert result == []

    def test_valid_danwa(self) -> None:
        html = """
        <html><body>
        <table class="default danwa">
            <tr><td>1</td><td>1</td><td>テスト馬</td></tr>
            <tr><td class="danwa"><p>○テスト馬【山田助手】良い状態</p></td></tr>
        </table>
        </body></html>
        """
        result = KeibabookScraper._parse_danwa_html("R001", html)
        assert len(result) == 1
        assert result[0].horse_number == 1
        assert result[0].kb_discourse_evaluation == "○"
        assert result[0].kb_stable_comment_source == "山田助手"

    def test_danwa_without_horse_number(self) -> None:
        html = """
        <html><body>
        <table class="default danwa">
            <tr><td class="danwa"><p>テストコメント</p></td></tr>
        </table>
        </body></html>
        """
        result = KeibabookScraper._parse_danwa_html("R001", html)
        assert result == []

    def test_empty_danwa_text(self) -> None:
        html = """
        <html><body>
        <table class="default danwa">
            <tr><td>1</td><td>1</td><td>テスト馬</td></tr>
            <tr><td class="danwa"><p></p></td></tr>
        </table>
        </body></html>
        """
        result = KeibabookScraper._parse_danwa_html("R001", html)
        assert result == []


# ------------------------------------------------------------------
# KeibabookScraper._parse_training_html (static method)
# ------------------------------------------------------------------


class TestParseTrainingHtml:
    """KeibabookScraper._parse_training_html() のテスト."""

    def test_not_found_page(self) -> None:
        html = "<html><body><p>指定されたページは存在しません</p></body></html>"
        result = KeibabookScraper._parse_training_html("R001", html)
        assert result == []

    def test_valid_training(self) -> None:
        html = """
        <html><body><table>
            <tr>
                <td class="umaban">1</td>
                <td class="tanpyo">好仕上がり</td>
            </tr>
            <tr>
                <div class="semekaisetu"><p>攻めの解説テキスト</p></div>
            </tr>
        </table></body></html>
        """
        result = KeibabookScraper._parse_training_html("R001", html)
        assert len(result) == 1
        assert result[0].horse_number == 1
        assert result[0].kb_training_brief == "好仕上がり"
        assert result[0].kb_training_analysis == "攻めの解説テキスト"

    def test_training_no_analysis(self) -> None:
        html = """
        <html><body><table>
            <tr>
                <td class="umaban">2</td>
                <td class="tanpyo">普通</td>
            </tr>
        </table></body></html>
        """
        result = KeibabookScraper._parse_training_html("R001", html)
        assert len(result) == 1
        assert result[0].kb_training_brief == "普通"
        assert result[0].kb_training_analysis is None

    def test_empty_training(self) -> None:
        html = "<html><body><table></table></body></html>"
        result = KeibabookScraper._parse_training_html("R001", html)
        assert result == []

    def test_non_digit_umaban_skipped(self) -> None:
        html = """
        <html><body><table>
            <tr>
                <td class="umaban">枠</td>
                <td class="tanpyo">テスト</td>
            </tr>
        </table></body></html>
        """
        result = KeibabookScraper._parse_training_html("R001", html)
        assert result == []


# ------------------------------------------------------------------
# KeibabookScraper async（同期テスト可能部分）
# ------------------------------------------------------------------


class TestKeibabookScraperInit:
    """KeibabookScraper 初期化のテスト."""

    def test_init(self) -> None:
        browser = MagicMock()
        creds = KeibabookCredentials(username="u", password="p")
        scraper = KeibabookScraper(browser, credentials=creds, rate_limit_sec=1.0)
        assert scraper.is_logged_in() is False
        assert scraper.rate_limit_sec == 1.0


class TestKeibabookScraperAsync:
    """KeibabookScraper の非同期メソッドテスト."""

    @pytest.mark.anyio
    async def test_close(self) -> None:
        browser = MagicMock()
        scraper = KeibabookScraper(browser, rate_limit_sec=0)
        page = AsyncMock()
        scraper._page = page
        scraper._logged_in = True
        await scraper.close()
        assert scraper._page is None
        assert scraper._logged_in is False

    @pytest.mark.anyio
    async def test_get_page_content_no_page(self) -> None:
        browser = MagicMock()
        scraper = KeibabookScraper(browser, rate_limit_sec=0)
        result = await scraper.get_page_content()
        assert result == ""

    @pytest.mark.anyio
    async def test_logout_not_logged_in(self) -> None:
        browser = MagicMock()
        scraper = KeibabookScraper(browser, rate_limit_sec=0)
        result = await scraper.logout()
        assert result is True

    @pytest.mark.anyio
    async def test_navigate_to_creates_page(self) -> None:
        browser = MagicMock()
        page = AsyncMock()
        browser.new_page = AsyncMock(return_value=page)
        scraper = KeibabookScraper(browser, rate_limit_sec=0)
        await scraper.navigate_to("https://example.com")
        browser.new_page.assert_awaited_once()

    @pytest.mark.anyio
    async def test_check_session_no_storage(self) -> None:
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir=None)
        scraper = KeibabookScraper(browser, rate_limit_sec=0)
        result = await scraper._check_session_valid()
        assert result is False

    @pytest.mark.anyio
    async def test_login_no_credentials(self) -> None:
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir=None)
        scraper = KeibabookScraper(browser, credentials=None, rate_limit_sec=0)
        scraper.credentials = None
        result = await scraper.login()
        assert result.success is False

    @pytest.mark.anyio
    async def test_context_manager_exit_with_storage(self) -> None:
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir="/tmp/state")
        browser.save_storage_state = AsyncMock()
        scraper = KeibabookScraper(browser, rate_limit_sec=0)
        scraper._page = AsyncMock()
        await scraper.__aexit__(None, None, None)
        browser.save_storage_state.assert_awaited_once()

    @pytest.mark.anyio
    async def test_wait_rate_limit_positive(self, mocker: MockerFixture) -> None:
        """rate_limit_sec > 0 の場合に sleep が呼ばれる."""
        browser = MagicMock()
        scraper = KeibabookScraper(browser, rate_limit_sec=0.01)
        mocker.patch(
            "jvstable.scraping.sites.keibabook.asyncio.sleep", new_callable=AsyncMock
        )
        await scraper._wait_rate_limit()

    @pytest.mark.anyio
    async def test_check_session_redirect_to_login(self) -> None:
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir="/tmp/state")
        page = AsyncMock()
        page.url = "https://s.keibabook.co.jp/login/login"
        browser.new_page = AsyncMock(return_value=page)
        scraper = KeibabookScraper(browser, rate_limit_sec=0)
        result = await scraper._check_session_valid()
        assert result is False

    @pytest.mark.anyio
    async def test_check_session_valid_success(self) -> None:
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir="/tmp/state")
        page = AsyncMock()
        page.url = "https://s.keibabook.co.jp/mypage/top"
        page.query_selector = AsyncMock(return_value=AsyncMock())
        browser.new_page = AsyncMock(return_value=page)
        scraper = KeibabookScraper(browser, rate_limit_sec=0)
        result = await scraper._check_session_valid()
        assert result is True

    @pytest.mark.anyio
    async def test_check_session_error(self) -> None:
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir="/tmp/state")
        browser.new_page = AsyncMock(side_effect=Exception("err"))
        scraper = KeibabookScraper(browser, rate_limit_sec=0)
        result = await scraper._check_session_valid()
        assert result is False

    @pytest.mark.anyio
    async def test_check_session_no_indicators(self) -> None:
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir="/tmp/state")
        page = AsyncMock()
        page.url = "https://other.example.com/"
        page.query_selector = AsyncMock(return_value=None)
        browser.new_page = AsyncMock(return_value=page)
        scraper = KeibabookScraper(browser, rate_limit_sec=0)
        result = await scraper._check_session_valid()
        assert result is False

    @pytest.mark.anyio
    async def test_login_with_saved_session(self) -> None:
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir="/tmp/state")
        page = AsyncMock()
        page.url = "https://s.keibabook.co.jp/mypage/top"
        page.query_selector = AsyncMock(return_value=AsyncMock())
        browser.new_page = AsyncMock(return_value=page)
        creds = KeibabookCredentials(username="u", password="p")
        scraper = KeibabookScraper(browser, credentials=creds, rate_limit_sec=0)
        result = await scraper.login()
        assert result.success is True

    @pytest.mark.anyio
    async def test_login_form_success(self) -> None:
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir=None)
        browser.save_storage_state = AsyncMock()
        page = AsyncMock()
        page.url = "https://s.keibabook.co.jp/mypage/top"
        page.query_selector = AsyncMock(return_value=AsyncMock())
        browser.new_page = AsyncMock(return_value=page)
        creds = KeibabookCredentials(username="u", password="p")
        scraper = KeibabookScraper(browser, credentials=creds, rate_limit_sec=0)
        result = await scraper.login()
        assert result.success is True

    @pytest.mark.anyio
    async def test_login_form_error(self) -> None:
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir=None)
        page = AsyncMock()
        page.url = "https://s.keibabook.co.jp/login/login"

        async def _qs(sel: str) -> AsyncMock | None:
            if "error" in sel or "alert" in sel:
                el = AsyncMock()
                el.text_content = AsyncMock(return_value="ログインに失敗しました")
                return el
            return None

        page.query_selector = AsyncMock(side_effect=_qs)
        browser.new_page = AsyncMock(return_value=page)
        creds = KeibabookCredentials(username="u", password="p")
        scraper = KeibabookScraper(browser, credentials=creds, rate_limit_sec=0)
        result = await scraper.login()
        assert result.success is False

    @pytest.mark.anyio
    async def test_login_form_unknown_result(self) -> None:
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir=None)
        page = AsyncMock()
        page.url = "https://s.keibabook.co.jp/login/login"
        page.query_selector = AsyncMock(return_value=None)
        browser.new_page = AsyncMock(return_value=page)
        creds = KeibabookCredentials(username="u", password="p")
        scraper = KeibabookScraper(browser, credentials=creds, rate_limit_sec=0)
        result = await scraper.login()
        assert result.success is False

    @pytest.mark.anyio
    async def test_login_exception(self) -> None:
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir=None)
        browser.new_page = AsyncMock(side_effect=Exception("crash"))
        creds = KeibabookCredentials(username="u", password="p")
        scraper = KeibabookScraper(browser, credentials=creds, rate_limit_sec=0)
        result = await scraper.login()
        assert result.success is False

    @pytest.mark.anyio
    async def test_logout_success(self) -> None:
        browser = MagicMock()
        page = AsyncMock()
        page.query_selector = AsyncMock(return_value=AsyncMock())
        scraper = KeibabookScraper(browser, rate_limit_sec=0)
        scraper._logged_in = True
        scraper._page = page
        result = await scraper.logout()
        assert result is True

    @pytest.mark.anyio
    async def test_logout_exception(self) -> None:
        browser = MagicMock()
        page = AsyncMock()
        page.query_selector = AsyncMock(side_effect=Exception("err"))
        scraper = KeibabookScraper(browser, rate_limit_sec=0)
        scraper._logged_in = True
        scraper._page = page
        result = await scraper.logout()
        assert result is False

    @pytest.mark.anyio
    async def test_scrape_danwa_with_explicit_page(self) -> None:
        """page 引数を渡した場合、self._page を使用せず提供されたページを使う."""
        browser = MagicMock()
        page = AsyncMock()
        response = AsyncMock()
        response.status = 200
        page.goto = AsyncMock(return_value=response)
        page.content = AsyncMock(
            return_value="<html><body><p>指定されたページは存在しません。</p></body></html>"
        )
        scraper = KeibabookScraper(browser, rate_limit_sec=0)
        entries = await scraper.scrape_danwa("202602100511", "202603010211", page=page)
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
            return_value="<html><body><p>指定されたページは存在しません。</p></body></html>"
        )
        scraper = KeibabookScraper(browser, rate_limit_sec=0)
        entries = await scraper.scrape_training(
            "202602100511", "202603010211", page=page
        )
        assert entries == []
        assert scraper._page is None
        browser.new_page.assert_not_called()

    @pytest.mark.anyio
    async def test_scrape_danwa_not_found_skips(self) -> None:
        """「指定されたページは存在しません」が検出された場合は早期リターンする."""
        browser = MagicMock()
        page = AsyncMock()
        response = AsyncMock()
        response.status = 200
        page.goto = AsyncMock(return_value=response)
        page.content = AsyncMock(
            return_value=(
                "<html><body>"
                '<div class="section">'
                "<p>指定されたページは存在しません。</p>"
                "<p>まだ提供を開始していないか、提供外の可能性があります。</p>"
                "</div></body></html>"
            )
        )
        browser.new_page = AsyncMock(return_value=page)
        scraper = KeibabookScraper(browser, rate_limit_sec=0)
        entries = await scraper.scrape_danwa("202602100511", "202603010211")
        assert entries == []
        page.wait_for_selector.assert_not_awaited()

    @pytest.mark.anyio
    async def test_scrape_danwa_redirected_treated_as_unavailable(self) -> None:
        """遷移先が別URLへリダイレクトされた場合は未提供として空リストを返す."""
        browser = MagicMock()
        page = AsyncMock()
        response = AsyncMock()
        response.status = 200
        response.url = "https://s.keibabook.co.jp/error/not_found"
        page.goto = AsyncMock(return_value=response)
        browser.new_page = AsyncMock(return_value=page)

        scraper = KeibabookScraper(browser, rate_limit_sec=0)
        entries = await scraper.scrape_danwa("202602100511", "202603010211")
        assert entries == []
        page.content.assert_not_awaited()
        page.wait_for_selector.assert_not_awaited()

    @pytest.mark.anyio
    async def test_scrape_training_not_found_skips(self) -> None:
        """「指定されたページは存在しません」が検出された場合は早期リターンする."""
        browser = MagicMock()
        page = AsyncMock()
        response = AsyncMock()
        response.status = 200
        page.goto = AsyncMock(return_value=response)
        page.content = AsyncMock(
            return_value=(
                "<html><body>"
                '<div class="section">'
                "<p>指定されたページは存在しません。</p>"
                "<p>まだ提供を開始していないか、提供外の可能性があります。</p>"
                "</div></body></html>"
            )
        )
        browser.new_page = AsyncMock(return_value=page)
        scraper = KeibabookScraper(browser, rate_limit_sec=0)
        entries = await scraper.scrape_training("202602100511", "202603010211")
        assert entries == []
        page.wait_for_selector.assert_not_awaited()

    @pytest.mark.anyio
    async def test_context_manager_exit_without_storage(self) -> None:
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir=None)
        scraper = KeibabookScraper(browser, rate_limit_sec=0)
        scraper._logged_in = False
        scraper._page = None
        await scraper.__aexit__(None, None, None)

    @pytest.mark.anyio
    async def test_context_manager_enter(self) -> None:
        browser = MagicMock()
        browser.config = MagicMock(storage_state_dir=None)
        browser.save_storage_state = AsyncMock()
        page = AsyncMock()
        page.url = "https://s.keibabook.co.jp/mypage/top"
        page.query_selector = AsyncMock(return_value=AsyncMock())
        browser.new_page = AsyncMock(return_value=page)
        creds = KeibabookCredentials(username="u", password="p")
        scraper = KeibabookScraper(browser, credentials=creds, rate_limit_sec=0)
        result = await scraper.__aenter__()
        assert result is scraper
