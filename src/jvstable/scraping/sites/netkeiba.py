"""netkeibaスクレイパー.

netkeiba（https://www.netkeiba.com/）からデータを取得する。
プレミアムサービスへのログインに対応。
"""

from __future__ import annotations

import asyncio
import logging
import os
import random
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..browser import BrowserManager, goto_with_retry, wait_and_click, wait_and_fill

if TYPE_CHECKING:
    from datetime import date

    from playwright.async_api import Page

logger = logging.getLogger(__name__)


# netkeiba URLs
NETKEIBA_BASE_URL = "https://www.netkeiba.com"
NETKEIBA_LOGIN_URL = "https://regist.netkeiba.com/account/?pid=login"
NETKEIBA_MYPAGE_URL = "https://regist.netkeiba.com/?rf=navi"
NETKEIBA_RACE_LIST_URL = (
    "https://race.netkeiba.com/top/race_list.html?kaisai_date={date}"
)
NETKEIBA_COMMENT_URL = "https://race.netkeiba.com/race/comment.html?race_id={race_id}"
NETKEIBA_OIKIRI_URL = (
    "https://race.netkeiba.com/race/oikiri.html?race_id={race_id}&type=3"
)

# race_id 抽出用正規表現（href から race_id=XXXXXXXXXXXX を取得）
_RE_RACE_ID = re.compile(r"race_id=(\d{12})")

# 厩舎コメント評価アイコンの CSS クラス → 記号マッピング
_ICON_MARK_MAP: dict[str, str] = {
    "Icon_Mark_01": "◎",
    "Icon_Mark_02": "○",
    "Icon_Mark_03": "△",
}
# Icon_Mark クラス抽出用正規表現
_RE_ICON_MARK = re.compile(r"Icon_Mark_\d+")


@dataclass
class NetkeibaCredentials:
    """netkeiba認証情報."""

    username: str
    password: str

    @classmethod
    def from_env(cls) -> "NetkeibaCredentials | None":
        """環境変数から認証情報を取得する.

        Returns:
            認証情報、または環境変数が未設定の場合はNone
        """
        username = os.environ.get("NETKEIBA_USERNAME")
        password = os.environ.get("NETKEIBA_PASSWORD")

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
class RaceNameEntry:
    """レース名エントリー.

    1 つのレースに対応する netkeiba_race_id とレース名のペア。
    netkeiba_race_id は netkeiba 形式（YYYY + 場コード + 回次 + 日次 + R番号、12桁）である。
    DB 更新時に v_race_external_ids ビューで JV-Link 形式の race_id に変換する。
    """

    netkeiba_race_id: str
    race_name: str


@dataclass
class NkCommentEntry:
    """netkeiba 厩舎コメントエントリー.

    1 頭分の厩舎コメントと評価。race_entries_extra テーブルの
    ``nk_stable_comment`` / ``nk_stable_evaluation`` に保存する。

    ``nk_stable_comment`` は記者の質問（dt）と回答（dd）を連結した文字列で、
    回答部分の先頭に ``A　`` を付与する。

    ``nk_stable_evaluation`` は ◎ / ○ / △ のいずれか。
    """

    race_id: str
    horse_number: int
    nk_stable_comment: str | None
    nk_stable_evaluation: str | None


@dataclass
class NkTrainingEntry:
    """netkeiba 調教評価エントリー.

    1 頭分の調教短評と評価。race_entries_extra テーブルの
    ``nk_training_brief`` / ``nk_training_evaluation`` に保存する。

    ``nk_training_brief`` は追い切り短評（例: "キビキビ", "迫力十分"）。
    ``nk_training_evaluation`` は A〜D のランク評価。
    """

    race_id: str
    horse_number: int
    nk_training_brief: str | None
    nk_training_evaluation: str | None


# Rank_ クラス名から評価テキストを抽出する正規表現
_RE_RANK_CLASS = re.compile(r"^Rank_")


class NetkeibaScraper:
    """netkeibaスクレイパー.

    netkeibaにログインし、データを取得する。
    """

    def __init__(
        self,
        browser: BrowserManager,
        credentials: NetkeibaCredentials | None = None,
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
        self.credentials = credentials or NetkeibaCredentials.from_env()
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

        マイページにアクセスし、ログインページへリダイレクトされるかで判定する。
        有効な場合はページを self._page に保持する。

        Returns:
            セッションが有効な場合は True
        """
        if self.browser.config.storage_state_dir is None:
            return False

        page = None
        try:
            page = await self.browser.new_page(stealth=True)
            await page.goto(
                NETKEIBA_MYPAGE_URL,
                wait_until="load",
                timeout=15000,
            )

            current_url = page.url

            # ログインページにリダイレクトされた場合はセッション無効
            if (
                "pid=login" in current_url
                or "regist.netkeiba.com/account" in current_url
            ):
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
                'a[href*="my.netkeiba.com"], a[href*="mypage"],'
                ' a:has-text("マイページ")'
            )

            if logout_link or mypage_link or "netkeiba.com" in current_url:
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
        """netkeibaにログインする.

        保存済みセッションが有効な場合はログインをスキップする。
        セッションが無効な場合は通常のフォームログインを行い、
        成功時にセッション状態を保存する。

        Returns:
            ログイン結果
        """
        # 保存済みセッションが有効か確認
        if await self._check_session_valid():
            self._logged_in = True
            logger.info("保存済みセッションでnetkeibaにログイン済み")
            return LoginResult(
                success=True,
                message="保存済みセッションでログイン済み",
                username=self.credentials.username if self.credentials else None,
            )

        if self.credentials is None:
            return LoginResult(
                success=False,
                message="NETKEIBA_USERNAME または NETKEIBA_PASSWORD が設定されていない",
            )

        logger.info("netkeibaにログイン中...")

        try:
            # 新しいページを取得
            self._page = await self.browser.new_page(stealth=True)

            # ログインページに移動
            await self._page.goto(NETKEIBA_LOGIN_URL, wait_until="load")
            await self._wait_rate_limit()

            # ログインフォームに入力
            # netkeibaのログインフォームセレクター
            # 注: セレクターはサイトの変更により更新が必要になる場合がある
            await wait_and_fill(
                self._page,
                'input[name="login_id"]',
                self.credentials.username,
            )
            await wait_and_fill(
                self._page,
                'input[name="pswd"]',
                self.credentials.password,
            )

            # ログインボタンをクリック
            await wait_and_click(
                self._page, 'input[type="submit"], button[type="submit"]'
            )

            # ログイン完了を待機
            await self._page.wait_for_load_state("load")
            await self._wait_rate_limit()

            # ログイン成功の確認
            current_url = self._page.url

            # 方法1: ログインページから離脱していれば成功
            # ログイン後は db.netkeiba.com や my.netkeiba.com 等へリダイレクトされる
            is_still_on_login = "regist.netkeiba.com/account" in current_url

            # 方法2: ログアウトリンクの存在
            logout_link = await self._page.query_selector(
                'a[href*="logout"], .logout, #logout'
            )

            # 方法3: netkeiba.com のサブドメインにいる
            is_on_netkeiba = "netkeiba.com" in current_url

            if (not is_still_on_login and is_on_netkeiba) or logout_link:
                self._logged_in = True
                # セッション状態を保存
                await self.browser.save_storage_state()
                logger.info(
                    "netkeibaログイン成功（セッション保存済み）: URL=%s",
                    current_url,
                )
                return LoginResult(
                    success=True,
                    message="ログイン成功",
                    username=self.credentials.username,
                )

            # ログインページに留まっている場合はエラーメッセージを確認
            error_element = await self._page.query_selector(
                ".error, .errMsg, .login-error"
            )
            if error_element:
                error_text = await error_element.text_content()
                logger.error("netkeibaログイン失敗: %s", error_text)
                return LoginResult(
                    success=False,
                    message=f"ログイン失敗: {error_text}",
                )

            # 不明なエラー
            logger.warning("netkeibaログイン結果不明: URL=%s", current_url)
            return LoginResult(
                success=False,
                message=f"ログイン結果を確認できない: {current_url}",
            )

        except Exception as e:
            logger.exception(f"netkeibaログイン中にエラー: {e}")
            return LoginResult(
                success=False,
                message=f"エラー: {e}",
            )

    async def logout(self) -> bool:
        """netkeibaからログアウトする.

        Returns:
            ログアウトに成功した場合はTrue
        """
        if not self._logged_in or self._page is None:
            return True

        try:
            # ログアウトリンクをクリック
            logout_link = await self._page.query_selector(
                'a[href*="logout"], .logout, #logout'
            )
            if logout_link:
                await logout_link.click()
                await self._page.wait_for_load_state("load")

            self._logged_in = False
            logger.info("netkeibaログアウト完了")
            return True

        except Exception as e:
            logger.warning(f"netkeibaログアウト中にエラー: {e}")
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

    async def __aenter__(self) -> "NetkeibaScraper":
        """非同期コンテキストマネージャーの開始."""
        result = await self.login()
        if not result.success:
            logger.warning(f"netkeibaログインに失敗: {result.message}")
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

    # -----------------------------------------------------------------
    # レース名スクレイピング
    # -----------------------------------------------------------------

    async def scrape_race_names(
        self,
        target_date: date,
    ) -> list[RaceNameEntry]:
        """指定日のレース一覧ページからレース名を取得する.

        ``race_list.html?kaisai_date=YYYYMMDD`` にアクセスし、
        各レースの ``netkeiba_race_id`` と ``ItemTitle`` を抽出する。

        ログイン不要の公開ページであるが、ログイン状態で取得する。

        Args:
            target_date: 取得対象の開催日

        Returns:
            レース名エントリーのリスト（netkeiba 形式の race_id を含む）
        """
        date_str = target_date.strftime("%Y%m%d")
        url = NETKEIBA_RACE_LIST_URL.format(date=date_str)

        if self._page is None:
            self._page = await self.browser.new_page(stealth=True)

        logger.info("レース一覧を取得: %s", url)
        response = await goto_with_retry(
            self._page, url, wait_until="load", referer=self._internal_referrer
        )
        await self._wait_rate_limit()

        # HTTP ステータスチェック
        if response is not None and response.status >= 400:
            logger.warning(
                "レース一覧ページが取得できない (HTTP %d): date=%s, url=%s",
                response.status,
                date_str,
                url,
            )
            return []

        # #RaceTopRace 内のレースリンクのみを対象にする
        # <a href="...race_id=XXXXXXXXXXXX..."> 内の
        #   <span class="ItemTitle">レース名</span>
        links = await self._page.query_selector_all('#RaceTopRace a[href*="race_id="]')

        entries: list[RaceNameEntry] = []
        seen_ids: set[str] = set()

        for link in links:
            href = await link.get_attribute("href")
            if href is None:
                continue

            m = _RE_RACE_ID.search(href)
            if m is None:
                continue

            netkeiba_race_id = m.group(1)

            # 同一ページ内で重複するリンクを除外
            if netkeiba_race_id in seen_ids:
                continue
            seen_ids.add(netkeiba_race_id)

            # ItemTitle からレース名を取得
            title_el = await link.query_selector("span.ItemTitle")
            if title_el is None:
                logger.debug(
                    "ItemTitle が見つからない: netkeiba_race_id=%s", netkeiba_race_id
                )
                continue

            race_name = (await title_el.text_content() or "").strip()
            if not race_name:
                logger.debug("レース名が空: netkeiba_race_id=%s", netkeiba_race_id)
                continue

            entries.append(
                RaceNameEntry(netkeiba_race_id=netkeiba_race_id, race_name=race_name)
            )

        if not entries:
            logger.warning("レース名が 0 件: date=%s, url=%s", date_str, url)
        else:
            logger.info("レース名を %d 件取得: date=%s", len(entries), date_str)

        return entries

    # -----------------------------------------------------------------
    # 厩舎コメントスクレイピング
    # -----------------------------------------------------------------

    async def scrape_comments(
        self,
        race_id: str,
        netkeiba_race_id: str,
    ) -> list[NkCommentEntry]:
        """厩舎コメントページから各馬のコメントと評価を取得する.

        ``comment.html?race_id={netkeiba_race_id}`` にアクセスし、
        ``#All_Comment_Table`` をパースする。プレミアム会員ログインが必要。

        Args:
            race_id: JV-Link 形式の race_id（DB 保存キー）
            netkeiba_race_id: netkeiba 形式の race_id（URL パラメータ）

        Returns:
            NkCommentEntry のリスト
        """
        url = NETKEIBA_COMMENT_URL.format(race_id=netkeiba_race_id)

        if self._page is None:
            self._page = await self.browser.new_page(stealth=True)

        logger.info("厩舎コメントを取得: race_id=%s, url=%s", race_id, url)
        response = await goto_with_retry(
            self._page, url, wait_until="load", referer=self._internal_referrer
        )
        await self._wait_rate_limit()

        if response is not None and response.status >= 400:
            logger.warning(
                "厩舎コメントページが取得できない (HTTP %d): race_id=%s",
                response.status,
                race_id,
            )
            return []

        # テーブルの表示を待機（最大 5 秒）
        try:
            await self._page.wait_for_selector("#All_Comment_Table", timeout=5000)
        except Exception:
            logger.warning(
                "コメントテーブルの待機がタイムアウト: race_id=%s（未掲載の可能性）",
                race_id,
            )

        html = await self._page.content()
        return self._parse_comment_html(race_id, html)

    @staticmethod
    def _parse_comment_html(race_id: str, html: str) -> list[NkCommentEntry]:
        """厩舎コメントページの HTML をパースして NkCommentEntry のリストを返す.

        テーブル構造（``#All_Comment_Table``）:

        - ヘッダ行（``<th>``）はスキップ
        - データ行: ``<td class="Waku">`` が馬番
        - ``<dl class="Comment_Cell">`` の ``<dt>`` が質問、``<dd>`` が回答
        - ``<td class="Hyoka">`` 内の ``<span class="Icon_Mark_XX">`` が評価

        コメント格納形式::

            {dt テキスト}
            A　{dd テキスト}

        Args:
            race_id: JV-Link 形式の race_id
            html: ページ HTML

        Returns:
            NkCommentEntry のリスト
        """
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(html, "html.parser")
        table = soup.find("table", id="All_Comment_Table")
        if table is None:
            logger.warning("コメントテーブルが見つからない: race_id=%s", race_id)
            return []

        entries: list[NkCommentEntry] = []

        for tr in table.find_all("tr"):
            # ヘッダ行はスキップ
            if tr.find("th"):
                continue

            # 馬番を取得（class が正確に "Waku" の td）
            waku_tds = tr.find_all("td", class_="Waku")
            if not waku_tds:
                continue
            umaban_text = waku_tds[0].get_text(strip=True)
            if not umaban_text.isdigit():
                continue
            horse_number = int(umaban_text)

            # コメントを取得
            comment: str | None = None
            comment_cell = tr.find("dl", class_="Comment_Cell")
            if comment_cell:
                dt = comment_cell.find("dt")
                dd = comment_cell.find("dd")
                dt_text = dt.get_text(strip=True) if dt else ""
                dd_text = dd.get_text(strip=True) if dd else ""
                if dt_text or dd_text:
                    comment = f"{dt_text}\nA　{dd_text}" if dd_text else dt_text

            # 評価を取得
            evaluation: str | None = None
            hyoka_td = tr.find("td", class_="Hyoka")
            if hyoka_td:
                icon_span = hyoka_td.find("span", class_=_RE_ICON_MARK)
                if icon_span:
                    raw_classes = icon_span.get("class")
                    classes = raw_classes if isinstance(raw_classes, list) else []
                    for cls in classes:
                        if cls in _ICON_MARK_MAP:
                            evaluation = _ICON_MARK_MAP[cls]
                            break
                    else:
                        # 未知の Icon_Mark クラス
                        mark_classes = [
                            c for c in classes if c.startswith("Icon_Mark_")
                        ]
                        if mark_classes:
                            logger.warning(
                                "未知の評価アイコン: race_id=%s, 馬番=%d, classes=%s",
                                race_id,
                                horse_number,
                                mark_classes,
                            )

            entries.append(
                NkCommentEntry(
                    race_id=race_id,
                    horse_number=horse_number,
                    nk_stable_comment=comment,
                    nk_stable_evaluation=evaluation,
                )
            )

        if not entries:
            logger.warning("厩舎コメントが 0 件: race_id=%s", race_id)
        else:
            comment_count = sum(1 for e in entries if e.nk_stable_comment)
            eval_count = sum(1 for e in entries if e.nk_stable_evaluation)
            logger.info(
                "厩舎コメントを取得: race_id=%s (コメント=%d/%d件, 評価=%d/%d件)",
                race_id,
                comment_count,
                len(entries),
                eval_count,
                len(entries),
            )

        return entries

    async def scrape_training(
        self,
        race_id: str,
        netkeiba_race_id: str,
    ) -> list[NkTrainingEntry]:
        """調教評価ページをスクレイピングして NkTrainingEntry のリストを返す.

        ``oikiri.html?race_id={netkeiba_race_id}&type=3`` にアクセスし、
        ``#All_Oikiri_Table`` をパースする。プレミアム会員ログインが必要。

        Args:
            race_id: JV-Link 形式の race_id（DB 保存キー）
            netkeiba_race_id: netkeiba 形式の race_id（URL パラメータ）

        Returns:
            NkTrainingEntry のリスト。取得失敗時は空リスト。
        """
        url = NETKEIBA_OIKIRI_URL.format(race_id=netkeiba_race_id)

        if self._page is None:
            self._page = await self.browser.new_page(stealth=True)

        logger.info("調教評価を取得: race_id=%s, url=%s", race_id, url)
        response = await goto_with_retry(
            self._page, url, wait_until="load", referer=self._internal_referrer
        )
        await self._wait_rate_limit()

        if response is not None and response.status >= 400:
            logger.warning(
                "調教評価ページが取得できない (HTTP %d): race_id=%s",
                response.status,
                race_id,
            )
            return []

        # テーブルの表示を待機（最大 5 秒）
        try:
            await self._page.wait_for_selector("#All_Oikiri_Table", timeout=5000)
        except Exception:
            logger.warning(
                "調教評価テーブルの待機がタイムアウト: race_id=%s（未掲載の可能性）",
                race_id,
            )

        html = await self._page.content()
        return self._parse_oikiri_html(race_id, html)

    @staticmethod
    def _parse_oikiri_html(race_id: str, html: str) -> list[NkTrainingEntry]:
        """調教評価ページの HTML をパースして NkTrainingEntry のリストを返す.

        テーブル構造（``#All_Oikiri_Table``）:

        - ヘッダ行（``<th>``）はスキップ
        - データ行: ``<td class="Umaban">`` が馬番
        - ``<td class="Training_Critic">`` が調教短評
        - ``<td>`` の class が ``Rank_*`` 形式のものが調教評価

        Args:
            race_id: JV-Link 形式の race_id
            html: ページ HTML

        Returns:
            NkTrainingEntry のリスト
        """
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(html, "html.parser")
        table = soup.find("table", id="All_Oikiri_Table")
        if table is None:
            logger.warning("調教評価テーブルが見つからない: race_id=%s", race_id)
            return []

        entries: list[NkTrainingEntry] = []
        for tr in table.find_all("tr"):
            # ヘッダ行をスキップ
            if tr.find("th"):
                continue

            # 馬番の取得
            umaban_td = tr.find("td", class_="Umaban")
            if umaban_td is None:
                continue

            umaban_text = umaban_td.get_text(strip=True)
            if not umaban_text.isdigit():
                continue
            horse_number = int(umaban_text)

            # 調教短評の取得
            critic_td = tr.find("td", class_="Training_Critic")
            training_brief: str | None = None
            if critic_td is not None:
                text = critic_td.get_text(strip=True)
                if text:
                    training_brief = text

            # 調教評価の取得（Rank_* クラスを持つ td）
            training_evaluation: str | None = None
            for td in tr.find_all("td"):
                raw_td_classes = td.get("class")
                td_classes = raw_td_classes if isinstance(raw_td_classes, list) else []
                for cls in td_classes:
                    if _RE_RANK_CLASS.match(cls):
                        rank_text = td.get_text(strip=True)
                        if rank_text:
                            training_evaluation = rank_text
                        break
                if training_evaluation is not None:
                    break

            entries.append(
                NkTrainingEntry(
                    race_id=race_id,
                    horse_number=horse_number,
                    nk_training_brief=training_brief,
                    nk_training_evaluation=training_evaluation,
                )
            )

        if not entries:
            logger.warning("調教評価が 0 件: race_id=%s", race_id)
        else:
            brief_count = sum(1 for e in entries if e.nk_training_brief)
            eval_count = sum(1 for e in entries if e.nk_training_evaluation)
            logger.info(
                "調教評価を取得: race_id=%s (短評=%d/%d件, 評価=%d/%d件)",
                race_id,
                brief_count,
                len(entries),
                eval_count,
                len(entries),
            )

        return entries
