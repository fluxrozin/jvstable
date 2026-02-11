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

from ..browser import BrowserManager, wait_and_click, wait_and_fill

if TYPE_CHECKING:
    from playwright.async_api import Page

logger = logging.getLogger(__name__)


# 競馬ブック URLs
KEIBABOOK_BASE_URL = "https://s.keibabook.co.jp"
KEIBABOOK_LOGIN_URL = "https://s.keibabook.co.jp/login/login"
KEIBABOOK_MYPAGE_URL = "https://s.keibabook.co.jp/mypage/top"
KEIBABOOK_DANWA_URL = "https://s.keibabook.co.jp/cyuou/danwa/0/{kb_race_id}"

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


# 談話テキストのパース用正規表現
# 先頭記号（◎○▲△×☆★◇♦●▼ 等）、【出典】、本文
_RE_DANWA = re.compile(
    r"^([◎○▲△×☆★◇♦●▼\u25A0-\u25FF]?)"  # 先頭の評価記号（0 or 1 文字）
    r"[^\u3010]*"  # 馬名（【 の手前まで読み飛ばす）
    r"\u3010(.+?)\u3011"  # 【出典】
    r"(.+)$",  # 本文
    re.DOTALL,
)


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
    """

    race_id: str
    horse_number: int
    discourse_evaluation: str | None
    stable_comment_source: str | None
    stable_comment: str | None


def _parse_danwa_text(text: str) -> tuple[str | None, str | None, str | None]:
    """談話テキストを評価記号・出典・コメントに分解する.

    例: ``○ローラズウィシュ【矢野助手】大型で叩いた上積みは…``
    → (``"○"``, ``"矢野助手"``, ``"大型で叩いた上積みは…"``)

    Args:
        text: 談話テキスト（<p> 内のテキスト）

    Returns:
        (discourse_evaluation, stable_comment_source, stable_comment)
        パースできない場合は ``(None, None, text)``
    """
    text = text.strip()
    if not text:
        return None, None, None

    m = _RE_DANWA.match(text)
    if m is None:
        # 【】が含まれないケース → コメント全体を stable_comment に
        return None, None, text

    evaluation = m.group(1) or None
    source = m.group(2).strip()
    comment = m.group(3).strip()

    return evaluation, source, comment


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
            await self._page.goto(KEIBABOOK_LOGIN_URL, wait_until="load")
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

            # ログイン完了を待機
            await self._page.wait_for_load_state("load")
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
                await self._page.wait_for_load_state("load")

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

        await self._page.goto(url, wait_until="load", referer=self._internal_referrer)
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

    async def scrape_danwa(self, race_id: str) -> list[DanwaEntry]:
        """指定レースの「厩舎の話」ページから談話を取得する.

        JV-Data の race_id を競馬ブック形式に変換してアクセスし、
        ``<table class="default danwa">`` をパースして
        馬番ごとの談話データを返す。

        返却される DanwaEntry の race_id は JV-Data 形式（DB 保存用）である。

        Args:
            race_id: JV-Data 形式のレースID（12桁）

        Returns:
            談話エントリーのリスト
        """
        kb_race_id = race_id_to_keibabook(race_id)
        url = KEIBABOOK_DANWA_URL.format(kb_race_id=kb_race_id)

        if self._page is None:
            self._page = await self.browser.new_page(stealth=True)

        logger.info("厩舎の話を取得: %s (race_id=%s → kb=%s)", url, race_id, kb_race_id)
        response = await self._page.goto(
            url,
            wait_until="domcontentloaded",
            referer=self._internal_referrer,
        )
        await self._wait_rate_limit()

        # HTTP ステータスチェック
        if response is not None and response.status >= 400:
            logger.warning(
                "談話ページが取得できない (HTTP %d): race_id=%s, url=%s",
                response.status,
                race_id,
                url,
            )
            return []

        html = await self._page.content()
        # DanwaEntry には JV-Data の race_id を格納する（DB 保存時のキー）
        return self._parse_danwa_html(race_id, html)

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
                raw_text = (p_tag.get_text() if p_tag else danwa_td.get_text()).strip()
                if not raw_text:
                    current_horse_number = None
                    continue

                evaluation, source, comment = _parse_danwa_text(raw_text)

                entries.append(
                    DanwaEntry(
                        race_id=race_id,
                        horse_number=current_horse_number,
                        discourse_evaluation=evaluation,
                        stable_comment_source=source,
                        stable_comment=comment,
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
            logger.info("談話を %d 件取得: race_id=%s", len(entries), race_id)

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
