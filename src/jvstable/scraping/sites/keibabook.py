"""競馬ブックスクレイパー.

競馬ブック（https://s.keibabook.co.jp/）からデータを取得する。
会員ログインに対応。
"""

from __future__ import annotations

import asyncio
import logging
import os
import random
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from bs4 import BeautifulSoup

from ..browser import (
    BrowserManager,
    goto_with_retry,
    is_redirected_to_different_url,
    wait_and_click,
    wait_and_fill,
)

if TYPE_CHECKING:
    from bs4 import Tag
    from playwright.async_api import Page

logger = logging.getLogger(__name__)


# 競馬ブック URLs
KEIBABOOK_BASE_URL = "https://s.keibabook.co.jp"
KEIBABOOK_LOGIN_URL = "https://s.keibabook.co.jp/login/login"
KEIBABOOK_MYPAGE_URL = "https://s.keibabook.co.jp/mypage/top"
KEIBABOOK_DANWA_URL = "https://s.keibabook.co.jp/cyuou/danwa/0/{kb_race_id}"
KEIBABOOK_CYOKYO_URL = "https://s.keibabook.co.jp/cyuou/cyokyo/0/{kb_race_id}"
# -----------------------------------------------------------------------
# JV-Data race_id ↔ 競馬ブック race_id 変換
# -----------------------------------------------------------------------
# JV-Data race_id (12桁): YYYY + KK(course_cd) + JJ(回次) + RR(日次) + NN(レース番号)
# 競馬ブック race_id (12桁): YYYY + KK(回次) + PP(場所コード) + DD(日次) + RR(レース番号)
#
# 2 つの違い:
#   1. フィールド順: JV-Data は course_cd が先、競馬ブックは回次が先
#   2. 競馬場コード体系が異なる

# JV-Data course_cd → 競馬ブック場所コード
_COURSE_CD_TO_KB: dict[str, str] = {
    "01": "08",  # 札幌
    "02": "09",  # 函館
    "03": "06",  # 福島
    "04": "07",  # 新潟
    "05": "04",  # 東京
    "06": "05",  # 中山
    "07": "02",  # 中京
    "08": "00",  # 京都
    "09": "01",  # 阪神
    "10": "03",  # 小倉
}

# 逆引き: 競馬ブック場所コード → JV-Data course_cd
_KB_TO_COURSE_CD: dict[str, str] = {v: k for k, v in _COURSE_CD_TO_KB.items()}


def race_id_to_keibabook(
    race_id: str,
    *,
    round_number: str = "01",
    day_number: str = "01",
) -> str:
    """JV-Data の race_id を競馬ブック形式に変換する.

    JV-Data:    YYYYMMDDJJRR（年+月日+場コード+レース番号）
    競馬ブック: YYYY + KK(回次) + PP(場所コード) + DD(日次) + RR(レース番号)

    race_id に回次・日次が含まれなくなったため、round_number/day_number を
    別途引数で受け取る。

    Args:
        race_id: JV-Data 形式のレースID（12桁, YYYYMMDDJJRR）
        round_number: 回次（2桁, races.round_number から取得）
        day_number: 日次（2桁, races.day_number から取得）

    Returns:
        競馬ブック形式のレースID（12桁）

    Raises:
        ValueError: race_id の長さが 12 でない場合、
                    または course_cd が JRA 中央競馬のコードでない場合
    """
    if len(race_id) != 12:
        msg = f"race_id は 12 桁である必要がある: {race_id!r}"
        raise ValueError(msg)

    yyyy = race_id[0:4]
    course_cd = race_id[8:10]
    race_no = race_id[10:12]

    kb_place = _COURSE_CD_TO_KB.get(course_cd)
    if kb_place is None:
        msg = f"未対応の course_cd: {course_cd!r} (race_id={race_id!r})"
        raise ValueError(msg)

    return f"{yyyy}{round_number}{kb_place}{day_number}{race_no}"


# 出典抽出用正規表現（「師」「助手」「騎手」「厩務員」で終わる単語）
# 【矢野助手】形式と「斎藤誠師――」形式などに対応する
_RE_SOURCE = re.compile(r"([^\s\u3000\u3010\u3011]+?(?:師|助手|騎手|厩務員))")

# 先頭評価記号の文字セット
# 競馬紙で使用される記号と、見た目が同一の Unicode バリアントを網羅する
_EVAL_SYMBOLS: frozenset[str] = frozenset("◎○〇◉▲△▼▽×✕✖☆★●◆◇♦■□")

# 競馬ブックの既知評価記号体系（厩舎の話における馬の状態評価）
# 談話の評価記号はレース予想の印（本命・対抗等）ではなく、
# 馬の仕上がり・状態に対する評価を表す。
# この集合外の記号（テキスト・SVG 問わず）が検出された場合は warning を出力する。
_KNOWN_KB_EVALS: frozenset[str] = frozenset("◎◉○▲△×☆")

# Unicode バリアントを正規形に変換するマップ
# DB に保存する際は正規形に統一し、クエリの一貫性を保つ
_EVAL_NORMALIZE: dict[str, str] = {
    "\u3007": "○",  # 〇 IDEOGRAPHIC NUMBER ZERO → ○ WHITE CIRCLE (U+25CB)
    "\u2715": "×",  # ✕ MULTIPLICATION X          → × MULTIPLICATION SIGN (U+00D7)
    "\u2716": "×",  # ✖ HEAVY MULTIPLICATION X    → × MULTIPLICATION SIGN (U+00D7)
}


def _is_eval_symbol(ch: str) -> bool:
    """先頭文字が評価記号かどうか判定する.

    明示的な記号セットに加え、Geometric Shapes ブロック (U+25A0–U+25FF) を
    フォールバックとしてカバーする。

    Args:
        ch: 判定対象の 1 文字

    Returns:
        評価記号の場合は True
    """
    if ch in _EVAL_SYMBOLS:
        return True
    # Geometric Shapes (U+25A0-U+25FF) — ◎○●▲△▼◆◇ 等
    return "\u25a0" <= ch <= "\u25ff"


def _normalize_eval_symbol(ch: str) -> str:
    """評価記号を正規形に変換する.

    見た目が同一でも Unicode コードポイントが異なるバリアント
    （例: 〇 U+3007 と ○ U+25CB）を正規形に統一する。
    変換マップにないものはそのまま返す。

    Args:
        ch: 評価記号（1 文字）

    Returns:
        正規化された評価記号
    """
    return _EVAL_NORMALIZE.get(ch, ch)


# -----------------------------------------------------------------------
# SVG 評価記号の分類
# -----------------------------------------------------------------------
# 競馬ブックでは評価記号をインライン SVG で描画する場合がある。
# get_text() では SVG が除去されるため、図形構成から記号を推定する。


def _parse_svg_fill_classes(svg_tag: Tag) -> dict[str, bool]:
    """SVG 内の ``<style>`` ブロックからクラス別の fill 有無を解析する.

    例::

        <style>.st0{fill:none;...} .st1{fill:#111;...}</style>
        → {"st0": False, "st1": True}

    Args:
        svg_tag: SVG の Tag オブジェクト

    Returns:
        {クラス名: fill がある (True) / fill:none (False)} のマッピング
    """
    style_tag = svg_tag.find("style")
    if style_tag is None:
        return {}

    css_text = style_tag.get_text()
    fill_map: dict[str, bool] = {}
    for m in re.finditer(r"\.(\w+)\s*\{([^}]*)\}", css_text):
        cls_name, props = m.group(1), m.group(2).replace(" ", "")
        if "fill:none" in props:
            fill_map[cls_name] = False
        elif "fill:" in props:
            fill_map[cls_name] = True
    return fill_map


def _svg_element_has_fill(element: Tag, fill_map: dict[str, bool]) -> bool:
    """SVG 図形要素に塗りつぶし（fill）があるか判定する.

    判定優先順位: インライン style → fill 属性 → CSS クラス → デフォルト（あり）。

    Args:
        element: SVG 図形要素（circle, polygon 等）
        fill_map: :func:`_parse_svg_fill_classes` の戻り値

    Returns:
        fill がある場合は True
    """
    # インライン style
    style_val = element.get("style")
    style = str(style_val).replace(" ", "") if style_val else ""
    if "fill:none" in style:
        return False
    if "fill:" in style:
        return True

    # fill 属性
    fill_val = element.get("fill")
    if fill_val:
        return str(fill_val).lower() != "none"

    # CSS クラス
    class_val = element.get("class")
    if class_val is None:
        classes: list[str] = []
    elif isinstance(class_val, str):
        classes = class_val.split()
    else:
        classes = list(class_val)
    for cls in classes:
        if cls in fill_map:
            return fill_map[cls]

    # SVG デフォルト: fill="black"（塗りつぶしあり）
    return True


def _classify_svg_eval(svg_tag: Tag) -> str | None:
    """SVG 要素を馬の状態評価記号に変換する.

    競馬ブックの「厩舎の話」では評価記号をインライン SVG で
    描画する場合がある。SVG 内の図形要素の構成から対応する
    評価記号を推定する。

    .. note::

        評価記号は馬の仕上がり・状態に対する評価であり、
        レース予想の印（本命・対抗等）ではない。

    対応パターン:

    - circle × 2 以上（両方輪郭）→ ◎（状態最良）
    - circle × 2 以上（外輪 + 内塗り）→ ◉（◎ と ○ の中間）
    - circle × 1（塗りなし）→ ○（良好）
    - circle × 1（塗りあり）→ ●
    - line × 2 以上（交差）→ ×（不安あり）
    - polygon（塗りなし）→ △
    - polygon（塗りあり）→ ▲
    - path（塗りなし）→ ☆
    - path（塗りあり）→ ★

    Args:
        svg_tag: BeautifulSoup の SVG Tag オブジェクト

    Returns:
        推定される評価記号、判定不能な場合は None
    """
    fill_map = _parse_svg_fill_classes(svg_tag)

    circles = svg_tag.find_all("circle")
    polygons = svg_tag.find_all("polygon")
    lines = svg_tag.find_all("line")
    paths = svg_tag.find_all("path")

    # 二重丸系: 2 つ以上の circle
    # fill パターンで ◎（両方輪郭）と ◉（外輪 + 内塗り）を区別する
    if len(circles) >= 2:
        # 内側（最後の circle）が塗りつぶしかどうかで判定
        inner = circles[-1]
        if _svg_element_has_fill(inner, fill_map):
            return "◉"  # 外輪 + 内塗り（◎ と ○ の中間の状態評価）
        return "◎"  # 両方輪郭（最高評価）

    # ○ / ●: 単一丸
    if len(circles) == 1:
        return "●" if _svg_element_has_fill(circles[0], fill_map) else "○"

    # ×: 2 本以上の line が交差
    if len(lines) >= 2:
        return "×"

    # ▲ / △: polygon（三角形）
    if polygons:
        return "▲" if _svg_element_has_fill(polygons[0], fill_map) else "△"

    # ★ / ☆: path ベースの図形
    if paths:
        return "★" if _svg_element_has_fill(paths[0], fill_map) else "☆"

    return None


@dataclass
class KeibabookCredentials:
    """競馬ブック認証情報."""

    username: str
    password: str

    @classmethod
    def from_env(cls) -> "KeibabookCredentials | None":
        """環境変数から認証情報を取得する.

        Returns:
            認証情報、または環境変数が未設定の場合はNone
        """
        username = os.environ.get("KEIBABOOK_USERNAME")
        password = os.environ.get("KEIBABOOK_PASSWORD")

        if not username or not password:
            return None

        return cls(username=username, password=password)


@dataclass
class LoginResult:
    """ログイン結果."""

    success: bool
    message: str
    username: str | None = None


@dataclass
class DanwaEntry:
    """厩舎の話（談話）エントリー.

    1 頭分の談話データ。race_entries_extra テーブルに保存する。

    ``kb_discourse_evaluation`` はレース予想の印（本命・対抗等）ではなく、
    厩舎関係者が語る **馬の仕上がり・状態に対する評価** である。
    ◎ が最も良い状態、× が不安あり、といった意味合いになる。
    """

    race_id: str
    horse_number: int
    kb_discourse_evaluation: str | None
    kb_stable_comment_source: str | None
    kb_stable_comment: str | None


@dataclass
class TrainingEntry:
    """調教データエントリー.

    1 頭分の調教短評＋攻め解説。race_entries_extra テーブルに保存する。
    """

    race_id: str
    horse_number: int
    kb_training_brief: str | None
    kb_training_analysis: str | None


def _parse_danwa_text(text: str) -> tuple[str | None, str | None, str | None]:
    """談話テキストを評価記号・出典・コメントに分解する.

    評価記号は馬の **仕上がり・状態** に対する評価であり、
    レース予想の印（本命・対抗等）ではない点に注意する。

    出典は「師」「助手」「騎手」「厩務員」で終わる単語から抽出する。
    コメント本文は元のテキスト全体を変更せずに保持する。

    例1（【】形式）::

        ○ローラズウィシュ【矢野助手】大型で叩いた上積みは…
        → ("○", "矢野助手", "○ローラズウィシュ【矢野助手】大型で叩いた上積みは…")

    例2（師/助手形式）::

        ○メタルスピード(相手なりに)
        斎藤誠師――東京はいいイメージがないので京都へ。…
        → ("○", "斎藤誠師", "○メタルスピード(相手なりに)\\n　斎藤誠師――東京は…")

    Args:
        text: 談話テキスト（<p> 内のテキスト）

    Returns:
        (kb_discourse_evaluation, kb_stable_comment_source, kb_stable_comment)
        kb_stable_comment は常に元のテキスト全体を保持する。
        テキストが空の場合は ``(None, None, None)`` を返す。
    """
    text = text.strip()
    if not text:
        return None, None, None

    # 先頭の評価記号を抽出（Unicode バリアントは正規形に変換）
    evaluation = _normalize_eval_symbol(text[0]) if _is_eval_symbol(text[0]) else None

    # 出典を抽出（「師」「助手」で終わる単語）
    source_match = _RE_SOURCE.search(text)
    source = source_match.group(1) if source_match else None

    # コメント本文は元のテキスト全体を保持
    return evaluation, source, text


class KeibabookScraper:
    """競馬ブックスクレイパー.

    競馬ブックにログインし、データを取得する。
    """

    def __init__(
        self,
        browser: BrowserManager,
        credentials: KeibabookCredentials | None = None,
        rate_limit_sec: float = 2.0,
        internal_referrer: str | None = None,
    ) -> None:
        """初期化.

        Args:
            browser: ブラウザマネージャー
            credentials: 認証情報（省略時は環境変数から取得）
            rate_limit_sec: リクエスト間の待機秒数
            internal_referrer: サイト内遷移用 Referrer（データ取得ページで使用）
        """
        self.browser = browser
        self.credentials = credentials or KeibabookCredentials.from_env()
        self.rate_limit_sec = rate_limit_sec
        self._internal_referrer = internal_referrer
        self._logged_in = False
        self._page: Page | None = None

    async def _wait_rate_limit(self) -> None:
        """レート制限の待機（ランダムジッター付き）.

        base ± 50 % の範囲でランダムに遅延する。
        例: base=2.0 → 1.0〜3.0 秒の一様分布。
        """
        if self.rate_limit_sec > 0:
            jitter = self.rate_limit_sec * random.uniform(0.5, 1.5)
            logger.debug("レート制限待機: %.2f 秒", jitter)
            await asyncio.sleep(jitter)

    async def _check_session_valid(self) -> bool:
        """保存済みセッションが有効か確認する.

        マイページにアクセスし、ログイン済みの指標を確認する。
        有効な場合はページを self._page に保持する。

        VPN経由でのアクセスを考慮し、domcontentloaded で高速に判定する。

        Returns:
            セッションが有効な場合は True
        """
        if self.browser.config.storage_state_dir is None:
            return False

        page = None
        try:
            page = await self.browser.new_page(stealth=True)
            # VPN経由では重いため domcontentloaded で早期判定
            await page.goto(
                KEIBABOOK_MYPAGE_URL,
                wait_until="domcontentloaded",
                timeout=15000,
            )

            current_url = page.url

            # マイページにアクセスできていればログイン済み
            # ログインページにリダイレクトされた場合はセッション無効
            if "login" in current_url:
                logger.debug(
                    "マイページからログインページにリダイレクト: セッション無効"
                )
                await page.close()
                return False

            # ログイン済みの指標を確認
            logout_link = await page.query_selector(
                'a[href*="logout"], a:has-text("ログアウト")'
            )
            mypage_link = await page.query_selector(
                'a[href*="mypage"], a:has-text("マイページ")'
            )

            if logout_link or mypage_link or "mypage" in current_url:
                self._page = page
                return True

            await page.close()
        except Exception:
            logger.debug("セッション検証中にエラー（無視して通常ログインへ）")
            if page is not None:
                try:
                    await page.close()
                except Exception:
                    pass

        return False

    async def login(self) -> LoginResult:
        """競馬ブックにログインする.

        保存済みセッションが有効な場合はログインをスキップする。
        セッションが無効な場合は通常のフォームログインを行い、
        成功時にセッション状態を保存する。

        Returns:
            ログイン結果
        """
        # 保存済みセッションが有効か確認
        if await self._check_session_valid():
            self._logged_in = True
            logger.info("保存済みセッションで競馬ブックにログイン済み")
            return LoginResult(
                success=True,
                message="保存済みセッションでログイン済み",
                username=self.credentials.username if self.credentials else None,
            )

        if self.credentials is None:
            return LoginResult(
                success=False,
                message="KEIBABOOK_USERNAME または KEIBABOOK_PASSWORD が設定されていない",
            )

        logger.info("競馬ブックにログイン中...")

        try:
            # 新しいページを取得
            self._page = await self.browser.new_page(stealth=True)

            # ログインページに移動
            # ``wait_until="domcontentloaded"`` を使うのは、広告 / 解析タグの
            # ロード完了を待つと VPN 出口 IP からのアクセスでトラッキング
            # ピクセルが応答せず ``load`` がタイムアウトする事故を避けるため。
            await self._page.goto(
                KEIBABOOK_LOGIN_URL,
                wait_until="domcontentloaded",
                timeout=30000,
            )
            await self._wait_rate_limit()

            # ログインフォームに入力
            # 競馬ブックのログインフォームセレクター（/login/login ページ）
            # 注: セレクターはサイトの変更により更新が必要になる場合がある
            await wait_and_fill(
                self._page,
                'input[name="loginid"], input[name="login_id"],'
                ' input[id="loginid"], input[type="text"]',
                self.credentials.username,
            )
            await wait_and_fill(
                self._page,
                'input[name="password"], input[name="passwd"],'
                ' input[id="password"], input[type="password"]',
                self.credentials.password,
            )

            # 「ログイン状態を保持する（30日間）」チェックボックスをクリック
            keep_login = await self._page.query_selector(
                'input[type="checkbox"][name*="keep"],'
                ' input[type="checkbox"][name*="remember"],'
                ' input[type="checkbox"][id*="keep"],'
                ' input[type="checkbox"][id*="remember"]'
            )
            if keep_login:
                is_checked = await keep_login.is_checked()
                if not is_checked:
                    await keep_login.check()
                    logger.debug("「ログイン状態を保持する」をチェック")
            else:
                # チェックボックスのラベルテキストで探す
                keep_label = await self._page.query_selector(
                    'label:has-text("ログイン状態を保持")'
                )
                if keep_label:
                    await keep_label.click()
                    logger.debug("「ログイン状態を保持する」ラベルをクリック")

            # ログインボタンをクリック
            await wait_and_click(
                self._page,
                'input[type="submit"], button[type="submit"], .login-btn, #login-btn',
            )

            # ログイン完了を待機（``load`` ではなく ``domcontentloaded`` を待つ）
            await self._page.wait_for_load_state("domcontentloaded")
            await self._wait_rate_limit()

            # ログイン成功の確認
            current_url = self._page.url

            # 方法1: ログインページから離脱していれば成功
            is_still_on_login = "/login" in current_url

            # 方法2: ログアウトリンクの存在
            logout_link = await self._page.query_selector(
                'a[href*="logout"], a:has-text("ログアウト")'
            )

            # 方法3: マイページリンクの存在
            mypage_link = await self._page.query_selector(
                'a[href*="mypage"], a:has-text("マイページ")'
            )

            if (
                logout_link
                or mypage_link
                or "mypage" in current_url
                or (not is_still_on_login and "keibabook.co.jp" in current_url)
            ):
                self._logged_in = True
                # セッション状態を保存
                await self.browser.save_storage_state()
                logger.info(
                    "競馬ブックログイン成功（セッション保存済み）: URL=%s",
                    current_url,
                )
                return LoginResult(
                    success=True,
                    message="ログイン成功",
                    username=self.credentials.username,
                )

            # ログインページに留まっている場合はエラーメッセージを確認
            error_element = await self._page.query_selector(
                ".error, .errMsg, .login-error, .alert-danger"
            )
            if error_element:
                error_text = await error_element.text_content()
                logger.error("競馬ブックログイン失敗: %s", error_text)
                return LoginResult(
                    success=False,
                    message=f"ログイン失敗: {error_text}",
                )

            # 不明なエラー
            logger.warning("競馬ブックログイン結果不明: URL=%s", current_url)
            return LoginResult(
                success=False,
                message=f"ログイン結果を確認できない: {current_url}",
            )

        except Exception as e:
            logger.exception(f"競馬ブックログイン中にエラー: {e}")
            return LoginResult(
                success=False,
                message=f"エラー: {e}",
            )

    async def logout(self) -> bool:
        """競馬ブックからログアウトする.

        Returns:
            ログアウトに成功した場合はTrue
        """
        if not self._logged_in or self._page is None:
            return True

        try:
            # ログアウトリンクをクリック
            logout_link = await self._page.query_selector(
                'a[href*="logout"], .logout, #logout, a:has-text("ログアウト")'
            )
            if logout_link:
                await logout_link.click()
                await self._page.wait_for_load_state("domcontentloaded")

            self._logged_in = False
            logger.info("競馬ブックログアウト完了")
            return True

        except Exception as e:
            logger.warning(f"競馬ブックログアウト中にエラー: {e}")
            return False

    async def close(self) -> None:
        """ページを閉じる."""
        if self._page is not None:
            await self._page.close()
            self._page = None
        self._logged_in = False

    def is_logged_in(self) -> bool:
        """ログイン状態を確認する.

        Returns:
            ログイン済みの場合はTrue
        """
        return self._logged_in

    async def navigate_to(self, url: str) -> None:
        """指定URLに移動する.

        Args:
            url: 移動先URL
        """
        if self._page is None:
            self._page = await self.browser.new_page(stealth=True)

        await goto_with_retry(
            self._page, url, wait_until="load", referer=self._internal_referrer
        )
        await self._wait_rate_limit()

    async def get_page_content(self) -> str:
        """現在のページのHTMLを取得する.

        Returns:
            ページのHTML
        """
        if self._page is None:
            return ""
        return await self._page.content()

    # -----------------------------------------------------------------
    # 厩舎の話（談話）スクレイピング
    # -----------------------------------------------------------------

    async def scrape_danwa(
        self,
        race_id: str,
        keibabook_race_id: str,
        *,
        page: Page | None = None,
    ) -> list[DanwaEntry]:
        """指定レースの「厩舎の話」ページから談話を取得する.

        ``<table class="default danwa">`` をパースして
        馬番ごとの談話データを返す。

        返却される DanwaEntry の race_id は JV-Data 形式（DB 保存用）である。

        Args:
            race_id: JV-Data 形式のレースID（12桁、DB 保存用）
            keibabook_race_id: 競馬ブック形式のレースID（12桁、URL 構築用）。
                v_race_external_ids ビューから取得すること。
            page: 使用する Playwright ページ。省略時は ``self._page`` を使用する。

        Returns:
            談話エントリーのリスト
        """
        kb_race_id = keibabook_race_id
        url = KEIBABOOK_DANWA_URL.format(kb_race_id=kb_race_id)

        _page = page
        if _page is None:
            if self._page is None:
                self._page = await self.browser.new_page(stealth=True)
            _page = self._page

        logger.debug(
            "厩舎の話を取得: %s (race_id=%s → kb=%s)", url, race_id, kb_race_id
        )
        response = await goto_with_retry(
            _page, url, wait_until="load", referer=self._internal_referrer
        )
        await self._wait_rate_limit()

        actual_url = (
            getattr(response, "url", None)
            if response is not None
            else getattr(_page, "url", None)
        )
        if is_redirected_to_different_url(url, actual_url):
            logger.info(
                "談話ページがリダイレクトされたため未提供として扱う: "
                "race_id=%s, requested=%s, actual=%s",
                race_id,
                url,
                actual_url,
            )
            return []

        # HTTP ステータスチェック
        if response is not None and response.status >= 400:
            logger.warning(
                "談話ページが取得できない (HTTP %d): race_id=%s, url=%s",
                response.status,
                race_id,
                url,
            )
            return []

        # コンテンツ未提供ページの早期検出
        html = await _page.content()
        if "指定されたページは存在しません" in html:
            logger.info("談話データ未提供: race_id=%s", race_id)
            return []

        # JS による動的レンダリングを待機（タイムアウトしても処理を続行）
        try:
            await _page.wait_for_selector(
                "td.danwa, table.danwa",
                timeout=5000,
            )
        except Exception:
            logger.debug(
                "談話セレクタの待機がタイムアウト: race_id=%s（データ未掲載の可能性）",
                race_id,
            )

        html = await _page.content()
        return self._parse_danwa_html(race_id, html)

    # -----------------------------------------------------------------
    # 調教スクレイピング
    # -----------------------------------------------------------------

    async def scrape_training(
        self,
        race_id: str,
        keibabook_race_id: str,
        *,
        page: Page | None = None,
    ) -> list[TrainingEntry]:
        """指定レースの調教ページから短評・攻め解説を取得する.

        Args:
            race_id: JV-Data 形式のレースID（12桁、DB 保存用）
            keibabook_race_id: 競馬ブック形式のレースID（12桁、URL 構築用）。
                v_race_external_ids ビューから取得すること。
            page: 使用する Playwright ページ。省略時は ``self._page`` を使用する。

        Returns:
            調教エントリーのリスト
        """
        url = KEIBABOOK_CYOKYO_URL.format(kb_race_id=keibabook_race_id)

        _page = page
        if _page is None:
            if self._page is None:
                self._page = await self.browser.new_page(stealth=True)
            _page = self._page

        logger.debug(
            "調教データを取得: %s (race_id=%s → kb=%s)",
            url,
            race_id,
            keibabook_race_id,
        )
        response = await goto_with_retry(
            _page, url, wait_until="load", referer=self._internal_referrer
        )
        await self._wait_rate_limit()

        actual_url = (
            getattr(response, "url", None)
            if response is not None
            else getattr(_page, "url", None)
        )
        if is_redirected_to_different_url(url, actual_url):
            logger.info(
                "調教ページがリダイレクトされたため未提供として扱う: "
                "race_id=%s, requested=%s, actual=%s",
                race_id,
                url,
                actual_url,
            )
            return []

        if response is not None and response.status >= 400:
            logger.warning(
                "調教ページが取得できない (HTTP %d): race_id=%s, url=%s",
                response.status,
                race_id,
                url,
            )
            return []

        # コンテンツ未提供ページの早期検出
        html = await _page.content()
        if "指定されたページは存在しません" in html:
            logger.info("調教データ未提供: race_id=%s", race_id)
            return []

        # JS による動的レンダリングを待機（タイムアウトしても処理を続行）
        try:
            await _page.wait_for_selector(
                "td.tanpyo, table.cyokyo",
                timeout=5000,
            )
        except Exception:
            logger.debug(
                "調教セレクタの待機がタイムアウト: race_id=%s（データ未掲載の可能性）",
                race_id,
            )

        html = await _page.content()
        return self._parse_training_html(race_id, html)

    @staticmethod
    def _parse_training_html(race_id: str, html: str) -> list[TrainingEntry]:
        """調教ページの HTML をパースして TrainingEntry のリストを返す.

        テーブル構造:
        - ``<tr>`` 内の ``<td class="umaban">`` で馬番を取得
        - 同じ ``<tr>`` 内の ``<td class="tanpyo">`` で短評を取得
        - 次の ``<tr>`` 内の ``<div class="semekaisetu"> <p>`` で攻め解説を取得

        Args:
            race_id: レースID（JV-Data 形式）
            html: ページ HTML

        Returns:
            TrainingEntry のリスト
        """
        soup = BeautifulSoup(html, "lxml")

        # 「指定されたページは存在しません」→ データ提供前
        not_found_p = next(
            (p for p in soup.find_all("p") if p.string and "存在しません" in p.string),
            None,
        )
        if not_found_p is not None:
            logger.info("調教データ未提供: race_id=%s", race_id)
            return []

        # 馬番＋短評を馬情報行から取得
        entries: list[TrainingEntry] = []
        current_horse_number: int | None = None
        current_brief: str | None = None

        for tr in soup.find_all("tr"):
            # 馬番の検出
            umaban_td = tr.find("td", class_="umaban")
            if umaban_td is not None:
                umaban_text = umaban_td.get_text(strip=True)
                if umaban_text.isdigit():
                    # 前の馬のエントリーを保存（攻め解説なし）
                    if current_horse_number is not None:
                        entries.append(
                            TrainingEntry(
                                race_id=race_id,
                                horse_number=current_horse_number,
                                kb_training_brief=current_brief,
                                kb_training_analysis=None,
                            )
                        )
                    current_horse_number = int(umaban_text)
                    # 同行の短評
                    tanpyo_td = tr.find("td", class_="tanpyo")
                    current_brief = (
                        tanpyo_td.get_text(strip=True) if tanpyo_td else None
                    )
                continue

            # 攻め解説行の検出（馬番行の直後）
            semekaisetu_div = tr.find("div", class_="semekaisetu")
            if semekaisetu_div is not None and current_horse_number is not None:
                p_tag = semekaisetu_div.find("p")
                analysis = p_tag.get_text(strip=True) if p_tag else None

                entries.append(
                    TrainingEntry(
                        race_id=race_id,
                        horse_number=current_horse_number,
                        kb_training_brief=current_brief,
                        kb_training_analysis=analysis,
                    )
                )
                current_horse_number = None
                current_brief = None

        # 最後の馬のエントリーを保存（攻め解説がなかった場合）
        if current_horse_number is not None:
            entries.append(
                TrainingEntry(
                    race_id=race_id,
                    horse_number=current_horse_number,
                    kb_training_brief=current_brief,
                    kb_training_analysis=None,
                )
            )

        if not entries:
            logger.warning("調教データが 0 件: race_id=%s", race_id)
        else:
            brief_count = sum(1 for e in entries if e.kb_training_brief)
            analysis_count = sum(1 for e in entries if e.kb_training_analysis)
            logger.debug(
                "調教データを取得: race_id=%s (短評=%d/%d件, 攻め解説=%d/%d件)",
                race_id,
                brief_count,
                len(entries),
                analysis_count,
                len(entries),
            )

        return entries

    @staticmethod
    def _parse_danwa_html(race_id: str, html: str) -> list[DanwaEntry]:
        """談話ページの HTML をパースして DanwaEntry のリストを返す.

        テーブル構造:
        - ``<table class="default danwa">`` 内の ``<tr>`` が馬情報行と談話行で交互に並ぶ
        - 馬情報行: 枠番 / 馬番 / 馬名
        - 談話行: ``<td class="danwa">`` 内の ``<p>`` に談話テキスト

        Args:
            race_id: レースID
            html: ページHTML

        Returns:
            DanwaEntry のリスト
        """
        soup = BeautifulSoup(html, "lxml")

        # 「指定されたページは存在しません」→ データ提供前
        not_found_p = next(
            (p for p in soup.find_all("p") if p.string and "存在しません" in p.string),
            None,
        )
        if not_found_p is not None:
            logger.info("談話データ未提供: race_id=%s", race_id)
            return []

        table = soup.find("table", class_="danwa")
        if table is None:
            logger.warning("談話テーブルが見つからない: race_id=%s", race_id)
            return []

        entries: list[DanwaEntry] = []
        current_horse_number: int | None = None

        for tr in table.find_all("tr"):
            # 談話行の判定: <td class="danwa"> が含まれる
            danwa_td = tr.find("td", class_="danwa")
            if danwa_td is not None:
                # 談話行
                if current_horse_number is None:
                    logger.debug("馬番未確定で談話行を検出（スキップ）")
                    continue

                p_tag = danwa_td.find("p")
                container = p_tag if p_tag else danwa_td

                # SVG 評価記号の検出
                svg_eval: str | None = None
                svg_tag = container.find("svg")
                if svg_tag is not None:
                    svg_eval = _classify_svg_eval(svg_tag)
                    if svg_eval:
                        logger.debug(
                            "SVG 評価記号を検出: %s (馬番=%d)",
                            svg_eval,
                            current_horse_number,
                        )
                    else:
                        logger.warning(
                            "未分類の SVG 評価記号: 馬番=%d, race_id=%s",
                            current_horse_number,
                            race_id,
                        )

                raw_text = container.get_text().strip()
                if not raw_text:
                    current_horse_number = None
                    continue

                evaluation, source, comment = _parse_danwa_text(raw_text)

                # テキストから評価記号が取れず SVG から取れた場合は SVG を採用
                if evaluation is None and svg_eval is not None:
                    evaluation = svg_eval

                # 既知の評価記号体系に含まれない記号を検出した場合は警告
                if evaluation is not None and evaluation not in _KNOWN_KB_EVALS:
                    logger.warning(
                        "既知の評価記号体系外の記号を検出: %r (U+%04X)"
                        " 馬番=%d, race_id=%s",
                        evaluation,
                        ord(evaluation),
                        current_horse_number,
                        race_id,
                    )

                entries.append(
                    DanwaEntry(
                        race_id=race_id,
                        horse_number=current_horse_number,
                        kb_discourse_evaluation=evaluation,
                        kb_stable_comment_source=source,
                        kb_stable_comment=comment,
                    )
                )
                current_horse_number = None
            else:
                # 馬情報行: 2 列目（馬番）を取得
                tds = tr.find_all("td")
                if len(tds) >= 2:
                    umaban_text = tds[1].get_text(strip=True)
                    if umaban_text.isdigit():
                        current_horse_number = int(umaban_text)

        if not entries:
            logger.warning("談話が 0 件: race_id=%s", race_id)
        else:
            comment_count = sum(1 for e in entries if e.kb_stable_comment)
            source_count = sum(1 for e in entries if e.kb_stable_comment_source)
            eval_count = sum(1 for e in entries if e.kb_discourse_evaluation)
            logger.debug(
                "談話を取得: race_id=%s (コメント=%d/%d件, 出典=%d/%d件, 評価=%d/%d件)",
                race_id,
                comment_count,
                len(entries),
                source_count,
                len(entries),
                eval_count,
                len(entries),
            )

        return entries

    async def __aenter__(self) -> "KeibabookScraper":
        """非同期コンテキストマネージャーの開始."""
        result = await self.login()
        if not result.success:
            logger.warning(f"競馬ブックログインに失敗: {result.message}")
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:  # noqa: ANN001
        """非同期コンテキストマネージャーの終了.

        セッション永続化が有効な場合はログアウトせずセッションを保存する。
        無効な場合は従来どおりログアウトする。
        """
        if self.browser.config.storage_state_dir:
            # セッション永続化: ログアウトせずセッションを保存
            await self.browser.save_storage_state()
            logger.info("セッション永続化有効: ログアウトをスキップ")
        else:
            await self.logout()
        await self.close()
