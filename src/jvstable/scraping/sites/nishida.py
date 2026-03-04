"""西田式スピード指数スクレイパー.

競馬新聞＆スピード指数（https://jiro8.sakura.ne.jp/）から
レース結果のスピード指数を取得する。ログイン不要の公開サイトである。
"""

from __future__ import annotations

import asyncio
import logging
import random
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from bs4 import BeautifulSoup, Tag

from ..browser import BrowserManager, goto_with_retry, is_redirected_to_different_url

if TYPE_CHECKING:
    from playwright.async_api import Page

logger = logging.getLogger(__name__)


# 競馬新聞＆スピード指数 URL
NISHIDA_BASE_URL = "https://jiro8.sakura.ne.jp"
NISHIDA_RACE_URL = "https://jiro8.sakura.ne.jp/index.php?code={nishida_race_id}"

# 馬番セルの CSS クラス（c22 または c32）
_RE_HORSE_NUMBER_CLASS = re.compile(r"c22|c32")

# JRA 中央10場の競馬場コード → 会場名マッピング
COURSE_NAME_MAP: dict[str, str] = {
    "01": "札幌",
    "02": "函館",
    "03": "福島",
    "04": "新潟",
    "05": "東京",
    "06": "中山",
    "07": "中京",
    "08": "京都",
    "09": "阪神",
    "10": "小倉",
}

# レース識別情報の正規表現（<nobr> 内の「X回{会場名}Z日 NR」を抽出）
# 会場名を明示指定し「第N回ジャパンカップ」等のレース名との誤マッチを防ぐ
_VENUES = "|".join(COURSE_NAME_MAP.values())
_RE_RACE_IDENTITY = re.compile(rf"(\d+)回({_VENUES})(\d+)日\s*(\d+)R")

# 行検索用ラベルテキスト
_LABEL_HORSE_NUMBER = "馬番"
_LABEL_RACE_RESULT = "レース結果"
_TRANSIENT_NAV_ERROR_KEYWORDS: tuple[str, ...] = (
    "ERR_CONNECTION_CLOSED",
    "ERR_CONNECTION_RESET",
    "ERR_CONNECTION_REFUSED",
    "ERR_NETWORK_CHANGED",
    "ERR_TIMED_OUT",
    "ECONNRESET",
    "ECONNREFUSED",
)


@dataclass
class SpeedFigureEntry:
    """スピード指数エントリー.

    1 頭分の西田式スピード指数。race_entries.post_speed_figure_nishida に保存する。
    """

    race_id: str
    horse_number: int
    speed_figure: float


class NishidaScraper:
    """西田式スピード指数スクレイパー.

    ログイン不要。Playwright で HTML を取得し、BeautifulSoup でパースする。
    """

    def __init__(
        self,
        browser: BrowserManager,
        rate_limit_sec: float = 2.0,
        internal_referrer: str | None = None,
    ) -> None:
        """初期化.

        Args:
            browser: ブラウザマネージャー
            rate_limit_sec: リクエスト間の待機秒数
            internal_referrer: サイト内遷移用 Referrer
        """
        self.browser = browser
        self.rate_limit_sec = rate_limit_sec
        self._internal_referrer = internal_referrer
        self._page: Page | None = None

    async def _wait_rate_limit(self) -> None:
        """レート制限の待機（ランダムジッター付き）.

        base ± 50 % の範囲でランダムに遅延する。
        """
        if self.rate_limit_sec > 0:
            jitter = self.rate_limit_sec * random.uniform(0.5, 1.5)
            logger.debug("レート制限待機: %.2f 秒", jitter)
            await asyncio.sleep(jitter)

    async def scrape_speed_figure(
        self,
        race_id: str,
        nishida_race_id: str,
        *,
        page: Page | None = None,
    ) -> list[SpeedFigureEntry]:
        """指定レースのスピード指数を取得する.

        Args:
            race_id: JV-Data 形式のレースID（12桁、DB 保存用）
            nishida_race_id: 競馬新聞＆スピード指数形式のレースID（10桁、URL 構築用）。
                v_race_external_ids ビューから取得すること。
            page: 使用する Playwright ページ。省略時は ``self._page`` を使用する。

        Returns:
            スピード指数エントリーのリスト
        """
        url = NISHIDA_RACE_URL.format(nishida_race_id=nishida_race_id)

        _page = page
        if _page is None:
            if self._page is None:
                self._page = await self.browser.new_page(stealth=True)
            _page = self._page

        logger.debug(
            "スピード指数を取得: %s (race_id=%s → nishida=%s)",
            url,
            race_id,
            nishida_race_id,
        )
        try:
            response = await goto_with_retry(
                _page,
                url,
                wait_until="domcontentloaded",
                referer=self._internal_referrer,
            )
        except Exception as e:
            error_msg = str(e)
            if any(k in error_msg for k in _TRANSIENT_NAV_ERROR_KEYWORDS):
                logger.warning(
                    "スピード指数ページへの接続が一時的に失敗: race_id=%s, url=%s, error=%s",
                    race_id,
                    url,
                    error_msg,
                )
                return []
            raise
        await self._wait_rate_limit()

        actual_url = (
            getattr(response, "url", None)
            if response is not None
            else getattr(_page, "url", None)
        )
        if is_redirected_to_different_url(url, actual_url):
            logger.info(
                "スピード指数ページがリダイレクトされたため未提供として扱う: "
                "race_id=%s, requested=%s, actual=%s",
                race_id,
                url,
                actual_url,
            )
            return []

        if response is not None and response.status >= 400:
            logger.warning(
                "スピード指数ページが取得できない (HTTP %d): race_id=%s, url=%s",
                response.status,
                race_id,
                url,
            )
            return []

        html = await _page.content()

        if not self._verify_race_identity(html, nishida_race_id):
            logger.warning(
                "ページのレース情報が不一致（フォールバック検出）: "
                "race_id=%s, nishida=%s, url=%s",
                race_id,
                nishida_race_id,
                url,
            )
            return []

        return self._parse_speed_figure_html(race_id, html)

    @staticmethod
    def _verify_race_identity(html: str, nishida_race_id: str) -> bool:
        """ページが要求したレースのものか検証する.

        ``<nobr>`` タグ内の「{回次}回{会場名}{日次}日 {レース番号}R」を抽出し、
        ``nishida_race_id`` の各コンポーネントと照合する。
        存在しないレースIDを指定した場合にサイトが別レースにフォールバック
        表示する問題を検出するためのガードである。

        Args:
            html: ページ HTML
            nishida_race_id: 競馬新聞＆スピード指数形式のレースID（10桁）。
                フォーマット: ``YYJJKKDDRR``
                （YY=年下2桁, JJ=場コード, KK=回次, DD=日次, RR=レース番号）

        Returns:
            ページのレース情報が nishida_race_id と一致すれば ``True``
        """
        soup = BeautifulSoup(html, "lxml")
        nobr = soup.find("nobr")
        if nobr is None:
            return False

        match = _RE_RACE_IDENTITY.search(nobr.get_text())
        if match is None:
            return False

        # nishida_race_id: YYJJKKDDRR (10桁)
        course_cd = nishida_race_id[2:4]
        expected_round = int(nishida_race_id[4:6])
        expected_day = int(nishida_race_id[6:8])
        expected_race = int(nishida_race_id[8:10])
        expected_venue = COURSE_NAME_MAP.get(course_cd)

        page_round = int(match.group(1))
        page_venue = match.group(2)
        page_day = int(match.group(3))
        page_race = int(match.group(4))

        return (
            page_round == expected_round
            and page_venue == expected_venue
            and page_day == expected_day
            and page_race == expected_race
        )

    @staticmethod
    def _find_row_by_label(table: Tag, label: str) -> Tag | None:
        """table 内でラベルテキストが一致する最初の <tr> を返す.

        各行の最後の ``<td>``（直接の子要素のみ）のテキストがラベルと
        一致するかを判定する。``table.c1`` にはネストされたテーブル
        （血統表等）が含まれるため、行インデックスではなくラベルテキストで
        検索する。

        Args:
            table: 検索対象のテーブル要素
            label: 最終セルのテキスト（例: ``"馬番"``, ``"レース結果"``）

        Returns:
            一致する最初の ``<tr>`` 要素、または ``None``
        """
        for tr in table.find_all("tr"):
            cells = tr.find_all("td", recursive=False)
            if cells and cells[-1].get_text(strip=True) == label:
                return tr
        return None

    @staticmethod
    def _find_speed_figure_row(table: Tag) -> Tag | None:
        """「レース結果」セクションの最後の行（スピード指数行）を返す.

        ``table.c1`` 内で、最終セルのラベルが「レース結果」の行を起点とし、
        兄弟 ``<tr>`` を前方に辿る。次のラベル付き行（最終セルが空でない行）が
        出現する直前の行がスピード指数行である。

        ラベル「スピード指数」を持つ行は前走以降のデータであり、
        当該レースのスピード指数ではない点に注意する。

        Args:
            table: ``table.c1`` 要素

        Returns:
            スピード指数行の ``<tr>`` 要素、または ``None``
        """
        result_row = NishidaScraper._find_row_by_label(table, _LABEL_RACE_RESULT)
        if result_row is None:
            return None

        last_unlabeled: Tag | None = None
        for sibling in result_row.next_siblings:
            if not isinstance(sibling, Tag) or sibling.name != "tr":
                continue
            cells = sibling.find_all("td", recursive=False)
            if not cells:
                continue
            label_text = cells[-1].get_text(strip=True)
            if label_text:
                # 次のラベル付きセクションに到達 → ここで停止
                break
            # 全セルが空の行（セクション間スペーサー）はスキップする
            if all(not c.get_text(strip=True) for c in cells):
                continue
            last_unlabeled = sibling

        return last_unlabeled

    @staticmethod
    def _parse_speed_figure_html(race_id: str, html: str) -> list[SpeedFigureEntry]:
        """スピード指数ページの HTML をパースして SpeedFigureEntry のリストを返す.

        ``table.c1`` 内で、最終セルのラベルが「馬番」の行から馬番を、
        「レース結果」セクションの最後の行からスピード指数値を取得する。
        馬番は大きい順（降順）に並んでおり、最後の ``<td>`` はラベル列である。

        ``table.c1`` にはネストされたテーブル（血統表等）が含まれ、
        ``find_all("tr")`` が返す行数が大きくなるため、
        固定インデックスではなくラベルテキストで行を特定する。

        Args:
            race_id: レースID（JV-Data 形式）
            html: ページ HTML

        Returns:
            SpeedFigureEntry のリスト
        """
        soup = BeautifulSoup(html, "lxml")
        table = soup.find("table", class_="c1")
        if table is None:
            logger.warning(
                "スピード指数テーブル (table.c1) が見つからない: race_id=%s",
                race_id,
            )
            return []

        # 馬番行: 最終セルのラベルが「馬番」の行
        horse_row = NishidaScraper._find_row_by_label(table, _LABEL_HORSE_NUMBER)
        if horse_row is None:
            logger.warning(
                "馬番行（ラベル「%s」）が見つからない: race_id=%s",
                _LABEL_HORSE_NUMBER,
                race_id,
            )
            return []

        horse_cells = horse_row.find_all("td", class_=_RE_HORSE_NUMBER_CLASS)

        # スピード指数行:「レース結果」ラベル行から次のラベル付き行までの
        # 最後のラベルなし行。ラベル「スピード指数」の行は前走データである。
        speed_row = NishidaScraper._find_speed_figure_row(table)
        if speed_row is None:
            logger.warning(
                "スピード指数行が見つからない（「%s」セクション内）: race_id=%s",
                _LABEL_RACE_RESULT,
                race_id,
            )
            return []

        # スピード指数行の全 <td>（直接の子のみ）を取得し、
        # ラベル列（最終セル）を除外する
        all_speed_tds = speed_row.find_all("td", recursive=False)
        speed_data_cells = all_speed_tds[:-1] if len(all_speed_tds) > 1 else []

        if not horse_cells:
            logger.warning(
                "馬番セルが見つからない: race_id=%s",
                race_id,
            )
            return []

        if len(horse_cells) != len(speed_data_cells):
            logger.warning(
                "馬番セル数 (%d) とスピード指数セル数 (%d) が不一致: race_id=%s",
                len(horse_cells),
                len(speed_data_cells),
                race_id,
            )
            # セル数が少ない方に合わせて処理を続行する

        entries: list[SpeedFigureEntry] = []
        count = min(len(horse_cells), len(speed_data_cells))

        for i in range(count):
            horse_text = horse_cells[i].get_text(strip=True)
            speed_text = speed_data_cells[i].get_text(strip=True)

            if not horse_text.isdigit():
                continue

            if not speed_text:
                # スピード指数が空（レース前など）はスキップ
                continue

            try:
                speed_value = float(speed_text)
            except ValueError:
                logger.debug(
                    "スピード指数の数値変換に失敗: race_id=%s, 馬番=%s, text=%s",
                    race_id,
                    horse_text,
                    speed_text,
                )
                continue

            entries.append(
                SpeedFigureEntry(
                    race_id=race_id,
                    horse_number=int(horse_text),
                    speed_figure=speed_value,
                )
            )

        if not entries:
            logger.warning("スピード指数が 0 件: race_id=%s", race_id)
            return entries

        # 全馬のスピード指数が 0 の場合はまだ確定していないとみなす
        if all(e.speed_figure == 0 for e in entries):
            logger.info(
                "スピード指数未取得: race_id=%s, reason=全馬の指数が0（%d頭）",
                race_id,
                len(entries),
            )
            return []

        logger.debug("スピード指数を %d 件取得: race_id=%s", len(entries), race_id)
        return entries

    async def close(self) -> None:
        """ページを閉じる."""
        if self._page is not None:
            await self._page.close()
            self._page = None

    async def __aenter__(self) -> NishidaScraper:
        """非同期コンテキストマネージャーの開始."""
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: object,
    ) -> None:
        """非同期コンテキストマネージャーの終了."""
        await self.close()
