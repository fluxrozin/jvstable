"""scraping.sites の単体テスト."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from bs4 import Tag

from jvstable.scraping.sites.keibabook import (
    KeibabookCredentials,
    KeibabookScraper,
    _classify_svg_eval,
    _is_eval_symbol,
    _normalize_eval_symbol,
    _parse_danwa_text,
    race_id_to_keibabook,
)
from jvstable.scraping.sites.nishida import NishidaScraper


class TestRaceIdToKeibabook:
    """race_id_to_keibabook のテスト."""

    def test_race_id_to_keibabook_success(self) -> None:
        """race_id_to_keibabook が正常に変換する."""
        # 阪神09, 1回, 1日, 1R（新形式: YYYYMMDDJJRR）
        jv_race_id = "202101010901"
        kb_race_id = race_id_to_keibabook(
            jv_race_id, round_number="01", day_number="01"
        )
        assert kb_race_id == "202101010101"  # 1回, 阪神01, 1日, 1R

    def test_race_id_to_keibabook_tokyo(self) -> None:
        """東京競馬場の変換をテストする."""
        # 東京05, 2回, 3日, 5R（新形式: YYYYMMDDJJRR）
        jv_race_id = "202103010505"
        kb_race_id = race_id_to_keibabook(
            jv_race_id, round_number="02", day_number="03"
        )
        assert kb_race_id == "202102040305"  # 2回, 東京04, 3日, 5R

    def test_race_id_to_keibabook_kyoto(self) -> None:
        """京都競馬場の変換をテストする."""
        # 京都08, 3回, 2日, 10R（新形式: YYYYMMDDJJRR）
        jv_race_id = "202306010810"
        kb_race_id = race_id_to_keibabook(
            jv_race_id, round_number="03", day_number="02"
        )
        assert kb_race_id == "202303000210"  # 3回, 京都00, 2日, 10R

    def test_race_id_to_keibabook_invalid_length(self) -> None:
        """race_id の長さが不正な場合 ValueError を送出する."""
        with pytest.raises(ValueError, match="race_id は 12 桁である必要がある"):
            race_id_to_keibabook("12345")

    def test_race_id_to_keibabook_invalid_course_cd(self) -> None:
        """未対応の course_cd の場合 ValueError を送出する."""
        with pytest.raises(ValueError, match="未対応の course_cd"):
            race_id_to_keibabook("202101019901")  # course_cd=99 は未対応


class TestParseDanwaText:
    """_parse_danwa_text のテスト.

    出典は「師」「助手」で終わる単語から抽出し、
    コメント本文は元のテキスト全体を変更せずに保持する。
    """

    def test_parse_danwa_text_bracket_format(self) -> None:
        """【助手】形式の出典を抽出する."""
        text = "◎サクラバクシンオー【矢野助手】大型で叩いた上積みは…"
        marker, source, content = _parse_danwa_text(text)
        assert marker == "◎"
        assert source == "矢野助手"
        assert content == text  # 元のテキスト全体を保持

    def test_parse_danwa_text_trainer_format(self) -> None:
        """師形式（斎藤誠師――）の出典を抽出する."""
        text = "○メタルスピード(相手なりに)\n　斎藤誠師――東京はいいイメージがないので京都へ。"
        marker, source, content = _parse_danwa_text(text)
        assert marker == "○"
        assert source == "斎藤誠師"
        assert content == text

    def test_parse_danwa_text_assistant_format(self) -> None:
        """助手形式（中田助手――）の出典を抽出する."""
        text = "○サヴォンリンナ(気配は上向き)\n　中田助手――前走はダートの走りは悪くなかったものの"
        marker, source, content = _parse_danwa_text(text)
        assert marker == "○"
        assert source == "中田助手"
        assert content == text

    def test_parse_danwa_text_without_marker(self) -> None:
        """評価記号なしの談話テキストをパースする."""
        text = "サクラバクシンオー\n　田中助手――この馬は好調です。"
        marker, source, content = _parse_danwa_text(text)
        assert marker is None
        assert source == "田中助手"
        assert content == text

    def test_parse_danwa_text_multiline(self) -> None:
        """複数行の談話テキストをパースする."""
        text = "○テスト馬\n　山田師――1行目\n2行目\n3行目"
        marker, source, content = _parse_danwa_text(text)
        assert marker == "○"
        assert source == "山田師"
        assert content == text  # 元のテキスト全体を保持

    def test_parse_danwa_text_no_source(self) -> None:
        """出典がない談話テキストをパースする."""
        text = "サクラバクシンオーこの馬は好調です。"
        marker, source, content = _parse_danwa_text(text)
        # 「師」「助手」が含まれない場合、source は None
        assert marker is None
        assert source is None
        assert content == text

    def test_parse_danwa_text_empty(self) -> None:
        """空テキストの場合は全て None を返す."""
        marker, source, content = _parse_danwa_text("")
        assert marker is None
        assert source is None
        assert content is None

    def test_parse_danwa_text_whitespace_only(self) -> None:
        """空白のみのテキストの場合は全て None を返す."""
        marker, source, content = _parse_danwa_text("  \n  ")
        assert marker is None
        assert source is None
        assert content is None

    def test_parse_danwa_text_ideographic_circle(self) -> None:
        """〇（U+3007 漢数字ゼロ）を正規形 ○（U+25CB）に変換して格納する."""
        text = "\u3007テスト馬\n　田中師――好調です"
        marker, source, content = _parse_danwa_text(text)
        assert marker == "○"  # U+25CB に正規化
        assert source == "田中師"
        assert content == text

    def test_parse_danwa_text_multiplication_x(self) -> None:
        """✕（U+2715 MULTIPLICATION X）を正規形 ×（U+00D7）に変換して格納する."""
        text = "\u2715テスト馬\n　佐藤助手――穴馬候補"
        marker, source, content = _parse_danwa_text(text)
        assert marker == "×"  # U+00D7 に正規化
        assert source == "佐藤助手"
        assert content == text

    def test_parse_danwa_text_source_not_greedy(self) -> None:
        """テキスト中に「助手」が後方に出現しても最短一致で出典を抽出する.

        regression: 貪欲マッチだと「田島俊師――…今週２４日は助手」まで
        キャプチャされ VARCHAR(20) を超過していた。
        """
        text = (
            "○カピリナ(割って入りたい)\n"
            "\u3000田島俊師――１８日の１週前追い切りで戸崎騎手に乗ってもらい、"
            "今週２４日は助手で調整。"
        )
        marker, source, content = _parse_danwa_text(text)
        assert marker == "○"
        assert source == "田島俊師"
        assert len(source) <= 20  # VARCHAR(20) に収まる
        assert content == text


class TestIsEvalSymbol:
    """_is_eval_symbol のテスト."""

    def test_standard_symbols(self) -> None:
        """標準的な評価記号を検出する."""
        for ch in "◎○◉▲△×☆★◇♦●▼":
            assert _is_eval_symbol(ch), f"{ch!r} (U+{ord(ch):04X}) を検出できない"

    def test_unicode_variants(self) -> None:
        """見た目が同一の Unicode バリアントを検出する."""
        variants = {
            "\u3007": "〇 IDEOGRAPHIC NUMBER ZERO",
            "\u2715": "✕ MULTIPLICATION X",
            "\u2716": "✖ HEAVY MULTIPLICATION X",
        }
        for ch, desc in variants.items():
            assert _is_eval_symbol(ch), f"{desc} (U+{ord(ch):04X}) を検出できない"

    def test_geometric_shapes_range(self) -> None:
        """Geometric Shapes ブロック内の記号をフォールバックで検出する."""
        # ◆ U+25C6 (明示リストにも含まれるが範囲でもカバー)
        assert _is_eval_symbol("\u25c6")
        # ▽ U+25BD
        assert _is_eval_symbol("\u25bd")

    def test_non_symbols(self) -> None:
        """通常文字は評価記号として検出しない."""
        for ch in "アイウ馬名ABCabc123":
            assert not _is_eval_symbol(ch), f"{ch!r} を誤検出"


class TestNormalizeEvalSymbol:
    """_normalize_eval_symbol のテスト."""

    def test_normalize_ideographic_zero(self) -> None:
        """〇（U+3007）を ○（U+25CB）に正規化する."""
        assert _normalize_eval_symbol("\u3007") == "○"

    def test_normalize_multiplication_x(self) -> None:
        """✕（U+2715）を ×（U+00D7）に正規化する."""
        assert _normalize_eval_symbol("\u2715") == "×"

    def test_normalize_heavy_multiplication_x(self) -> None:
        """✖（U+2716）を ×（U+00D7）に正規化する."""
        assert _normalize_eval_symbol("\u2716") == "×"

    def test_no_normalization_needed(self) -> None:
        """正規形の記号はそのまま返す."""
        for ch in "◎○▲△×☆★◇♦●▼":
            assert _normalize_eval_symbol(ch) == ch


class TestClassifySvgEval:
    """_classify_svg_eval のテスト.

    競馬ブックでは評価記号をインライン SVG で描画する場合がある。
    SVG 内の図形要素の構成から評価記号を推定する。
    """

    @staticmethod
    def _make_svg(body: str, style: str = "") -> Tag:
        """テスト用の SVG Tag を構築する."""
        from bs4 import BeautifulSoup

        style_block = f"<style>{style}</style>" if style else ""
        html = (
            f'<svg version="1.1" xmlns="http://www.w3.org/2000/svg"'
            f' viewBox="0 0 300 300">{style_block}{body}</svg>'
        )
        soup = BeautifulSoup(html, "lxml")
        svg = soup.find("svg")
        assert svg is not None
        return svg

    def test_double_circle_both_outline_is_nijuumaru(self) -> None:
        """circle × 2（両方輪郭）→ ◎ と判定する."""
        svg = self._make_svg(
            '<g><circle class="st0" cx="150" cy="170" r="120"/>'
            '<circle class="st0" cx="150" cy="170" r="80"/></g>',
            style=".st0{fill:none;stroke:#111;}",
        )
        assert _classify_svg_eval(svg) == "◎"

    def test_double_circle_inner_filled_is_fisheye(self) -> None:
        """circle × 2（外輪 + 内塗り）→ ◉（◎ と ○ の中間）と判定する."""
        svg = self._make_svg(
            '<g><circle class="st0" cx="150" cy="170" r="120"/>'
            '<circle class="st1" cx="150" cy="170" r="80"/></g>',
            style=".st0{fill:none;stroke:#111;} .st1{fill:#111;stroke:#111;}",
        )
        assert _classify_svg_eval(svg) == "◉"

    def test_single_circle_no_fill_is_maru(self) -> None:
        """circle × 1（fill:none）→ ○ と判定する."""
        svg = self._make_svg(
            '<circle class="st0" cx="150" cy="150" r="120"/>',
            style=".st0{fill:none;stroke:#111;}",
        )
        assert _classify_svg_eval(svg) == "○"

    def test_single_circle_filled_is_kuro_maru(self) -> None:
        """circle × 1（fill あり）→ ● と判定する."""
        svg = self._make_svg(
            '<circle class="st1" cx="150" cy="150" r="120"/>',
            style=".st1{fill:#111;stroke:#111;}",
        )
        assert _classify_svg_eval(svg) == "●"

    def test_single_circle_inline_fill_none(self) -> None:
        """circle × 1（インライン style で fill:none）→ ○ と判定する."""
        svg = self._make_svg(
            '<circle style="fill:none;stroke:#111;" cx="150" cy="150" r="120"/>',
        )
        assert _classify_svg_eval(svg) == "○"

    def test_single_circle_fill_attribute_none(self) -> None:
        """circle × 1（fill 属性 "none"）→ ○ と判定する."""
        svg = self._make_svg(
            '<circle fill="none" stroke="#111" cx="150" cy="150" r="120"/>',
        )
        assert _classify_svg_eval(svg) == "○"

    def test_two_lines_is_batsu(self) -> None:
        """line × 2（交差）→ × と判定する."""
        svg = self._make_svg(
            '<line x1="50" y1="50" x2="250" y2="250"/>'
            '<line x1="250" y1="50" x2="50" y2="250"/>',
        )
        assert _classify_svg_eval(svg) == "×"

    def test_polygon_filled_is_sankaku(self) -> None:
        """polygon（fill あり）→ ▲ と判定する."""
        svg = self._make_svg(
            '<polygon class="st1" points="150,30 270,270 30,270"/>',
            style=".st1{fill:#111;stroke:#111;}",
        )
        assert _classify_svg_eval(svg) == "▲"

    def test_polygon_no_fill_is_open_sankaku(self) -> None:
        """polygon（fill:none）→ △ と判定する."""
        svg = self._make_svg(
            '<polygon class="st0" points="150,30 270,270 30,270"/>',
            style=".st0{fill:none;stroke:#111;}",
        )
        assert _classify_svg_eval(svg) == "△"

    def test_path_filled_is_filled_star(self) -> None:
        """path（fill あり）→ ★ と判定する."""
        svg = self._make_svg(
            '<path class="st1" d="M150,20 L180,110 L270,110 L195,165 L220,260'
            ' L150,200 L80,260 L105,165 L30,110 L120,110 Z"/>',
            style=".st1{fill:#111;stroke:#111;}",
        )
        assert _classify_svg_eval(svg) == "★"

    def test_path_no_fill_is_open_star(self) -> None:
        """path（fill:none）→ ☆ と判定する."""
        svg = self._make_svg(
            '<path class="st0" d="M150,20 L180,110 L270,110 L195,165 L220,260'
            ' L150,200 L80,260 L105,165 L30,110 L120,110 Z"/>',
            style=".st0{fill:none;stroke:#111;}",
        )
        assert _classify_svg_eval(svg) == "☆"

    def test_empty_svg_returns_none(self) -> None:
        """図形要素がない SVG → None を返す."""
        svg = self._make_svg("<g></g>")
        assert _classify_svg_eval(svg) is None

    def test_real_keibabook_svg(self) -> None:
        """実際の競馬ブック SVG（外輪 + 内塗り = ◉）を正しく分類する."""
        svg = self._make_svg(
            '<g><circle class="st0" cx="150" cy="170" r="120"></circle>'
            '<circle class="st1" cx="150" cy="170" r="80"></circle></g>',
            style=(
                ".st0{fill:none;stroke:#111;stroke-width:16;"
                "stroke-linecap:round;stroke-linejoin:round;stroke-miterlimit:10;}"
                " .st1{fill:#111;stroke:#111;stroke-width:8;"
                "stroke-linecap:round;stroke-linejoin:round;stroke-miterlimit:10;}"
            ),
        )
        assert _classify_svg_eval(svg) == "◉"


class TestParseDanwaHtmlSvg:
    """_parse_danwa_html での SVG 評価記号統合テスト.

    談話テキストの先頭が SVG 要素の場合に、get_text() では
    取得できない評価記号を SVG 構造から補完する。
    """

    def test_svg_evaluation_extracted(self) -> None:
        """SVG ◉（外輪 + 内塗り）を評価記号として取得する."""
        html = """
        <html><body>
        <table class="default danwa">
        <tr>
          <td>1</td><td>1</td><td>テスト馬</td>
        </tr>
        <tr>
          <td class="danwa">
            <p><svg version="1.1" xmlns="http://www.w3.org/2000/svg"
                width="1em" height="1em" viewBox="0 0 300 300">
              <style type="text/css">
                .st0{fill:none;stroke:#111;stroke-width:16;}
                .st1{fill:#111;stroke:#111;stroke-width:8;}
              </style>
              <g>
                <circle class="st0" cx="150" cy="170" r="120"/>
                <circle class="st1" cx="150" cy="170" r="80"/>
              </g>
            </svg>ノリマル【尾形和師】中１週だがすこぶる順調。</p>
          </td>
        </tr>
        </table>
        </body></html>
        """
        entries = KeibabookScraper._parse_danwa_html("202602141005", html)

        assert len(entries) == 1
        assert entries[0].horse_number == 1
        assert entries[0].kb_discourse_evaluation == "◉"
        assert entries[0].kb_stable_comment_source == "尾形和師"
        assert "ノリマル" in (entries[0].kb_stable_comment or "")

    def test_text_and_svg_mixed(self) -> None:
        """テキスト評価記号の馬と SVG 評価記号の馬が混在するケース."""
        html = """
        <html><body>
        <table class="default danwa">
        <tr><td>1</td><td>1</td><td>馬A</td></tr>
        <tr>
          <td class="danwa">
            <p>○馬A【田中師】好調である。</p>
          </td>
        </tr>
        <tr><td>2</td><td>2</td><td>馬B</td></tr>
        <tr>
          <td class="danwa">
            <p><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 300">
              <style>.st0{fill:none;stroke:#111;} .st1{fill:#111;}</style>
              <g>
                <circle class="st0" cx="150" cy="170" r="120"/>
                <circle class="st1" cx="150" cy="170" r="80"/>
              </g>
            </svg>馬B【佐藤助手】順調である。</p>
          </td>
        </tr>
        </table>
        </body></html>
        """
        entries = KeibabookScraper._parse_danwa_html("202602141005", html)

        assert len(entries) == 2
        # 馬A: テキスト評価 ○
        assert entries[0].horse_number == 1
        assert entries[0].kb_discourse_evaluation == "○"
        # 馬B: SVG 評価 ◉（外輪 + 内塗り = ◎ と ○ の中間）
        assert entries[1].horse_number == 2
        assert entries[1].kb_discourse_evaluation == "◉"

    def test_text_eval_takes_precedence_over_svg(self) -> None:
        """テキストから評価が取れた場合は SVG よりテキストを優先する.

        万一 SVG と先頭テキストの両方に評価記号がある場合（通常はありえないが）、
        テキストのほうを採用する。
        """
        html = """
        <html><body>
        <table class="default danwa">
        <tr><td>1</td><td>1</td><td>テスト馬</td></tr>
        <tr>
          <td class="danwa">
            <p><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 300">
              <circle fill="none" stroke="#111" cx="150" cy="150" r="120"/>
            </svg>▲テスト馬【田中師】注意。</p>
          </td>
        </tr>
        </table>
        </body></html>
        """
        entries = KeibabookScraper._parse_danwa_html("202602141005", html)

        assert len(entries) == 1
        # テキストの ▲ が優先される（SVG は ○ だが使わない）
        assert entries[0].kb_discourse_evaluation == "▲"


class TestParseDanwaHtmlWarnings:
    """_parse_danwa_html の警告ログテスト.

    既知の評価記号体系（◎◉○▲△×☆）外の記号や
    未分類の SVG が検出された場合に warning を出力する。
    """

    def test_unknown_text_eval_warns(self, caplog: pytest.LogCaptureFixture) -> None:
        """既知体系外のテキスト評価記号で warning を出力する."""
        html = """
        <html><body>
        <table class="default danwa">
        <tr><td>1</td><td>1</td><td>テスト馬</td></tr>
        <tr>
          <td class="danwa">
            <p>★テスト馬【田中師】注目。</p>
          </td>
        </tr>
        </table>
        </body></html>
        """
        import logging

        with caplog.at_level(
            logging.WARNING, logger="jvstable.scraping.sites.keibabook"
        ):
            entries = KeibabookScraper._parse_danwa_html("202602141005", html)

        assert len(entries) == 1
        assert entries[0].kb_discourse_evaluation == "★"
        assert any("既知の評価記号体系外" in msg for msg in caplog.messages)

    def test_known_eval_no_warning(self, caplog: pytest.LogCaptureFixture) -> None:
        """既知体系内の評価記号では warning を出力しない."""
        html = """
        <html><body>
        <table class="default danwa">
        <tr><td>1</td><td>1</td><td>テスト馬</td></tr>
        <tr>
          <td class="danwa">
            <p>○テスト馬【田中師】好調。</p>
          </td>
        </tr>
        </table>
        </body></html>
        """
        import logging

        with caplog.at_level(
            logging.WARNING, logger="jvstable.scraping.sites.keibabook"
        ):
            entries = KeibabookScraper._parse_danwa_html("202602141005", html)

        assert len(entries) == 1
        assert entries[0].kb_discourse_evaluation == "○"
        assert not any("既知の評価記号体系外" in msg for msg in caplog.messages)

    def test_unclassified_svg_warns(self, caplog: pytest.LogCaptureFixture) -> None:
        """分類不能な SVG で warning を出力する."""
        html = """
        <html><body>
        <table class="default danwa">
        <tr><td>1</td><td>1</td><td>テスト馬</td></tr>
        <tr>
          <td class="danwa">
            <p><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 300">
              <g></g>
            </svg>テスト馬【田中師】好調。</p>
          </td>
        </tr>
        </table>
        </body></html>
        """
        import logging

        with caplog.at_level(
            logging.WARNING, logger="jvstable.scraping.sites.keibabook"
        ):
            KeibabookScraper._parse_danwa_html("202602141005", html)

        assert any("未分類の SVG 評価記号" in msg for msg in caplog.messages)


class TestKeibabookCredentials:
    """KeibabookCredentials のテスト."""

    def test_keibabook_credentials_creation(self) -> None:
        """KeibabookCredentials の作成をテストする."""
        creds = KeibabookCredentials(username="test_user", password="test_pass")
        assert creds.username == "test_user"
        assert creds.password == "test_pass"

    def test_keibabook_credentials_from_env_success(self, mocker) -> None:
        """環境変数から認証情報を取得する."""
        import os
        from pytest_mock import MockerFixture

        mocker: MockerFixture
        mocker.patch.dict(
            os.environ,
            {"KEIBABOOK_USERNAME": "env_user", "KEIBABOOK_PASSWORD": "env_pass"},
        )
        creds = KeibabookCredentials.from_env()
        assert creds is not None
        assert creds.username == "env_user"
        assert creds.password == "env_pass"

    def test_keibabook_credentials_from_env_none(self, mocker) -> None:
        """環境変数が未設定の場合 None を返す."""
        import os
        from pytest_mock import MockerFixture

        mocker: MockerFixture
        mocker.patch.dict(os.environ, {}, clear=True)
        creds = KeibabookCredentials.from_env()
        assert creds is None

    def test_keibabook_credentials_from_env_partial(self, mocker) -> None:
        """環境変数が一部のみ設定されている場合 None を返す."""
        import os
        from pytest_mock import MockerFixture

        mocker: MockerFixture
        # 環境変数を削除してから一部のみ設定
        mocker.patch.dict(os.environ, {}, clear=True)
        os.environ["KEIBABOOK_USERNAME"] = "env_user"
        # KEIBABOOK_PASSWORD は設定しない
        creds = KeibabookCredentials.from_env()
        assert creds is None
        # クリーンアップ
        del os.environ["KEIBABOOK_USERNAME"]


class TestParseTrainingHtml:
    """KeibabookScraper._parse_training_html のテスト."""

    def test_parse_training_success(self) -> None:
        """調教ページの HTML を正常にパースする."""
        html = """
        <html><body>
        <table>
        <tr>
          <td class="waku"><p class="waku1">1</p></td>
          <td class="umaban">1</td>
          <td class="kbamei"><a href="/db/uma/001">テスト馬1</a></td>
          <td class="tanpyo">一息入るも上々</td>
          <td class="yajirusi"><span>→</span></td>
        </tr>
        <tr>
          <td colspan="5">
            <div class="semekaisetu">
              <span class="semekaisetu-title">攻め解説</span>
              <p>スピード感のある走り。あとは滞在で落ち着きがあれば</p>
            </div>
          </td>
        </tr>
        <tr>
          <td class="waku"><p class="waku2">2</p></td>
          <td class="umaban">2</td>
          <td class="kbamei"><a href="/db/uma/002">テスト馬2</a></td>
          <td class="tanpyo">好仕上がり</td>
          <td class="yajirusi"><span>↑</span></td>
        </tr>
        <tr>
          <td colspan="5">
            <div class="semekaisetu">
              <span class="semekaisetu-title">攻め解説</span>
              <p>動きが素軽い</p>
            </div>
          </td>
        </tr>
        </table>
        </body></html>
        """
        entries = KeibabookScraper._parse_training_html("202405010511", html)

        assert len(entries) == 2
        assert entries[0].race_id == "202405010511"
        assert entries[0].horse_number == 1
        assert entries[0].kb_training_brief == "一息入るも上々"
        assert (
            entries[0].kb_training_analysis
            == "スピード感のある走り。あとは滞在で落ち着きがあれば"
        )
        assert entries[1].horse_number == 2
        assert entries[1].kb_training_brief == "好仕上がり"
        assert entries[1].kb_training_analysis == "動きが素軽い"

    def test_parse_training_no_semekaisetu(self) -> None:
        """攻め解説がない馬もエントリーとして取得する.

        未勝利戦などでは攻め解説（semekaisetu）が掲載されないことがある。
        その場合でも馬番と短評は取得できる必要がある。
        """
        html = """
        <html><body>
        <table>
        <tr>
          <td class="umaban">1</td>
          <td class="tanpyo">一息入るも上々</td>
        </tr>
        <tr><td colspan="5"><!-- 調教タイム等（攻め解説なし） --></td></tr>
        <tr>
          <td class="umaban">2</td>
          <td class="tanpyo">好仕上がり</td>
        </tr>
        <tr><td colspan="5"><!-- 調教タイム等（攻め解説なし） --></td></tr>
        <tr>
          <td class="umaban">3</td>
          <td class="tanpyo">平凡</td>
        </tr>
        </table>
        </body></html>
        """
        entries = KeibabookScraper._parse_training_html("202405010501", html)

        assert len(entries) == 3
        assert entries[0].horse_number == 1
        assert entries[0].kb_training_brief == "一息入るも上々"
        assert entries[0].kb_training_analysis is None
        assert entries[1].horse_number == 2
        assert entries[1].kb_training_brief == "好仕上がり"
        assert entries[1].kb_training_analysis is None
        assert entries[2].horse_number == 3
        assert entries[2].kb_training_brief == "平凡"
        assert entries[2].kb_training_analysis is None

    def test_parse_training_mixed(self) -> None:
        """攻め解説がある馬とない馬が混在するケース.

        一部の馬には攻め解説があり、他の馬にはないケース。
        """
        html = """
        <html><body>
        <table>
        <tr>
          <td class="umaban">1</td>
          <td class="tanpyo">一息入る</td>
        </tr>
        <tr><td colspan="5"><!-- 攻め解説なし --></td></tr>
        <tr>
          <td class="umaban">2</td>
          <td class="tanpyo">好調</td>
        </tr>
        <tr>
          <td colspan="5">
            <div class="semekaisetu">
              <span class="semekaisetu-title">攻め解説</span>
              <p>動きが素軽い</p>
            </div>
          </td>
        </tr>
        <tr>
          <td class="umaban">3</td>
          <td class="tanpyo">平凡</td>
        </tr>
        </table>
        </body></html>
        """
        entries = KeibabookScraper._parse_training_html("202405010501", html)

        assert len(entries) == 3
        assert entries[0].horse_number == 1
        assert entries[0].kb_training_brief == "一息入る"
        assert entries[0].kb_training_analysis is None
        assert entries[1].horse_number == 2
        assert entries[1].kb_training_brief == "好調"
        assert entries[1].kb_training_analysis == "動きが素軽い"
        assert entries[2].horse_number == 3
        assert entries[2].kb_training_brief == "平凡"
        assert entries[2].kb_training_analysis is None

    def test_parse_training_no_data(self) -> None:
        """調教データが見つからない場合は空リストを返す."""
        html = "<html><body><p>データなし</p></body></html>"
        entries = KeibabookScraper._parse_training_html("202405010511", html)
        assert entries == []


class TestParseSpeedFigureHtml:
    """NishidaScraper._parse_speed_figure_html のテスト.

    実際のサイト（jiro8.sakura.ne.jp）の table.c1 構造を模擬する。
    - 「馬番」ラベル行で馬番を取得する
    - 「レース結果」ラベル行〜次のラベル付き行の間の最後の行が
      スピード指数行である
    - テーブル内にネストされた血統表が含まれる場合がある
    """

    @staticmethod
    def _build_html(
        horse_numbers: list[str],
        speed_figures: list[str],
        *,
        include_nested_table: bool = False,
    ) -> str:
        """テスト用 HTML を構築する.

        Args:
            horse_numbers: 馬番（降順）
            speed_figures: スピード指数値（馬番と同じ並び順）
            include_nested_table: 血統ネストテーブルを含めるか
        """
        rows: list[str] = []

        # 枠番行
        rows.append(
            "<tr><td>1</td>" * len(horse_numbers) + '<td class="c57">枠番</td></tr>'
        )

        # 馬番行
        horse_cells = "".join(
            f'<td class="{"c22" if i % 2 == 0 else "c32"}">{h}</td>'
            for i, h in enumerate(horse_numbers)
        )
        rows.append(f'<tr>{horse_cells}<td class="c57">馬番</td></tr>')

        # 馬名行（ネストテーブルを含む可能性がある）
        if include_nested_table:
            nested = (
                "<td><table><tr><td>父名</td></tr><tr><td>毛色</td></tr></table></td>"
            )
            rows.append(f"<tr>{nested * len(horse_numbers)}<td>馬名</td></tr>")
        else:
            rows.append(
                "<tr>" + "<td>馬名</td>" * len(horse_numbers) + "<td>馬名</td></tr>"
            )

        # 中間行（性齢〜調教師）
        for label in ["性齢", "斤量", "騎手", "調教師"]:
            rows.append(
                "<tr>" + "<td>x</td>" * len(horse_numbers) + f"<td>{label}</td></tr>"
            )

        # 着順行（ラベルなし）
        rows.append("<tr>" + "<td>1着</td>" * len(horse_numbers) + "<td></td></tr>")

        # 単勝オッズ行
        rows.append(
            "<tr>" + "<td>1.5</td>" * len(horse_numbers) + "<td>単勝オッズ</td></tr>"
        )

        # レース結果行
        rows.append(
            "<tr>" + "<td>1.35.0</td>" * len(horse_numbers) + "<td>レース結果</td></tr>"
        )

        # レース結果セクション内の行（ラベルなし）
        for _ in range(6):  # ペース、通過順位、馬体重、先行指数、ペース指数、上がり指数
            rows.append("<tr>" + "<td>0</td>" * len(horse_numbers) + "<td></td></tr>")

        # スピード指数行（ラベルなし＝レース結果セクションの最後）
        speed_cells = "".join(f"<td>{s}</td>" for s in speed_figures)
        rows.append(f"<tr>{speed_cells}<td></td></tr>")

        # 空スペーサー行（実際の HTML ではセクション間に全セル空の行が挿入される）
        rows.append("<tr>" + "<td></td>" * len(horse_numbers) + "<td></td></tr>")

        # 本紙)独自指数行（次のラベル付きセクション）
        rows.append(
            "<tr>" + "<td>◎</td>" * len(horse_numbers) + "<td>本紙)独自指数</td></tr>"
        )

        return (
            '<html><body><table class="c1">' + "".join(rows) + "</table></body></html>"
        )

    def test_parse_speed_figure_success(self) -> None:
        """レース結果セクションからスピード指数を正常に取得する."""
        html = self._build_html(
            horse_numbers=["3", "2", "1"],
            speed_figures=["64.42", "72.38", "75.84"],
        )
        entries = NishidaScraper._parse_speed_figure_html("202405010511", html)

        assert len(entries) == 3
        assert entries[0].horse_number == 3
        assert entries[0].speed_figure == 64.42
        assert entries[1].horse_number == 2
        assert entries[1].speed_figure == 72.38
        assert entries[2].horse_number == 1
        assert entries[2].speed_figure == 75.84

    def test_parse_speed_figure_with_nested_tables(self) -> None:
        """ネストされた血統テーブルがあっても正しく取得する.

        table.c1 内に血統表（ネストテーブル）が含まれると
        find_all("tr") の行数が増えるが、ラベルベースの検索で
        正しい行を特定できる。
        """
        html = self._build_html(
            horse_numbers=["3", "2", "1"],
            speed_figures=["54.72", "50.04", "30.13"],
            include_nested_table=True,
        )
        entries = NishidaScraper._parse_speed_figure_html("202405010511", html)

        assert len(entries) == 3
        assert entries[0].horse_number == 3
        assert entries[0].speed_figure == 54.72
        assert entries[1].horse_number == 2
        assert entries[1].speed_figure == 50.04
        assert entries[2].horse_number == 1
        assert entries[2].speed_figure == 30.13

    def test_parse_speed_figure_no_table(self) -> None:
        """table.c1 が見つからない場合は空リストを返す."""
        html = "<html><body><p>データなし</p></body></html>"
        entries = NishidaScraper._parse_speed_figure_html("202405010511", html)
        assert entries == []

    def test_parse_speed_figure_empty_value(self) -> None:
        """スピード指数が空の場合（レース前など）はスキップする.

        レース前はレース結果セクション全体が空になるため、
        中間行（ペース、通過順位等）も空で構築する。
        """
        # レース前シナリオ: レース結果セクション内が全て空
        rows: list[str] = []
        hn = ["2", "1"]
        horse_cells = "".join(
            f'<td class="{"c22" if i % 2 == 0 else "c32"}">{h}</td>'
            for i, h in enumerate(hn)
        )
        rows.append(f'<tr>{horse_cells}<td class="c57">馬番</td></tr>')
        rows.append("<tr><td>1.35.0</td><td>1.35.0</td><td>レース結果</td></tr>")
        # 中間行もスピード指数行も全セル空（レース前）
        for _ in range(7):
            rows.append("<tr><td></td><td></td><td></td></tr>")
        # スペーサー
        rows.append("<tr><td></td><td></td><td></td></tr>")
        # 本紙)独自指数
        rows.append("<tr><td>◎</td><td>◎</td><td>本紙)独自指数</td></tr>")
        html = (
            '<html><body><table class="c1">' + "".join(rows) + "</table></body></html>"
        )
        entries = NishidaScraper._parse_speed_figure_html("202405010511", html)
        assert entries == []

    def test_parse_speed_figure_no_race_result_label(self) -> None:
        """レース結果ラベルが見つからない場合は空リストを返す."""
        # 馬番行はあるがレース結果行がないテーブル
        html = (
            '<html><body><table class="c1">'
            '<tr><td class="c22">1</td><td class="c57">馬番</td></tr>'
            "<tr><td>dummy</td><td>other</td></tr>"
            "</table></body></html>"
        )
        entries = NishidaScraper._parse_speed_figure_html("202405010511", html)
        assert entries == []


class TestVerifyRaceIdentity:
    """NishidaScraper._verify_race_identity のテスト.

    <nobr> タグ内の「X回Y場Z日 NR」を nishida_race_id と照合し、
    フォールバック表示を検出する。
    """

    @staticmethod
    def _build_page_html(header_text: str) -> str:
        """<nobr> ヘッダーを含むテスト用 HTML を構築する.

        Args:
            header_text: <nobr> 内に挿入するテキスト
        """
        return (
            "<html><body>"
            f"<nobr>{header_text}</nobr>"
            '<table class="c1"><tr><td>dummy</td></tr></table>'
            "</body></html>"
        )

    def test_verify_match(self) -> None:
        """ページのレース情報が nishida_race_id と一致する場合 True を返す."""
        # nishida_race_id=2610010711: YY=26, course=10(小倉), round=01, day=07, race=11
        html = self._build_page_html(
            "下関S\u30002026年2月14日（土） 15:20\u30001回小倉7日 11R\u3000芝・右 1200m"
        )
        assert NishidaScraper._verify_race_identity(html, "2610010711") is True

    def test_verify_mismatch_race_number(self) -> None:
        """レース番号が異なる場合 False を返す（フォールバック検出）."""
        # 期待: 11R だがページは 12R
        html = self._build_page_html(
            "レース名\u30002026年2月14日（土）\u30001回小倉7日 12R\u3000芝 1200m"
        )
        assert NishidaScraper._verify_race_identity(html, "2610010711") is False

    def test_verify_mismatch_venue(self) -> None:
        """会場が異なる場合 False を返す."""
        # 期待: 小倉(10) だがページは 阪神
        html = self._build_page_html(
            "レース名\u30002026年2月14日（土）\u30001回阪神7日 11R\u3000芝 1200m"
        )
        assert NishidaScraper._verify_race_identity(html, "2610010711") is False

    def test_verify_mismatch_round(self) -> None:
        """回次が異なる場合 False を返す."""
        # 期待: 1回 だがページは 2回
        html = self._build_page_html(
            "レース名\u30002026年2月14日（土）\u30002回小倉7日 11R\u3000芝 1200m"
        )
        assert NishidaScraper._verify_race_identity(html, "2610010711") is False

    def test_verify_mismatch_day(self) -> None:
        """日次が異なる場合 False を返す."""
        # 期待: 7日 だがページは 8日
        html = self._build_page_html(
            "レース名\u30002026年2月14日（土）\u30001回小倉8日 11R\u3000芝 1200m"
        )
        assert NishidaScraper._verify_race_identity(html, "2610010711") is False

    def test_verify_no_nobr(self) -> None:
        """<nobr> タグが存在しない場合 False を返す."""
        html = "<html><body><p>データなし</p></body></html>"
        assert NishidaScraper._verify_race_identity(html, "2610010711") is False

    def test_verify_nobr_without_race_info(self) -> None:
        """<nobr> はあるがレース識別パターンが見つからない場合 False を返す."""
        html = self._build_page_html("メンテナンス中")
        assert NishidaScraper._verify_race_identity(html, "2610010711") is False
