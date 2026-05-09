"""Playwrightブラウザ管理.

Playwright-Stealthを使用してブラウザを管理する。
ボット検知を回避しつつ、Webサイトにアクセスする。
セッション永続化（Cookie/LocalStorage）に対応。
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, AsyncGenerator, Literal
from urllib.parse import ParseResult, urlparse, urlunparse

from playwright.async_api import (
    Browser,
    BrowserContext,
    Page,
    Response,
    Route,
    async_playwright,
)
from playwright._impl._errors import Error as PlaywrightError
from playwright._impl._errors import TimeoutError as PlaywrightTimeoutError
from playwright._impl._errors import TargetClosedError as PlaywrightTargetClosedError
from playwright_stealth import Stealth

if TYPE_CHECKING:
    pass

# page.goto の wait_until パラメータ型
WaitUntilState = Literal["commit", "domcontentloaded", "load", "networkidle"]

logger = logging.getLogger(__name__)


# ----------------------------------------------------------------------
# 広告 / トラッキング系ドメインのブロックリスト
# ----------------------------------------------------------------------
#
# Playwright で ``wait_until="load"`` を使うと、ページ内に埋め込まれた
# 広告 / 解析タグのリクエストがすべて完了するまで ``load`` イベントが
# 発火しない。Google Ads の ``ga-audiences`` や ``1p-user-list`` 等の
# トラッキングピクセルはデータセンター/VPN 出口 IP からのアクセス時に
# レスポンスを返さずコネクションを保持し続けることがあり、この場合
# ``page.goto(..., wait_until="load")`` がタイムアウトする。
#
# 通常ブラウザは uBlock 等の拡張機能でこれらをブロックするため事故化
# しないが、Playwright（特にヘッドレス）では何の保護もない。
# そのため ``BrowserManager`` で ``context.route`` を登録し、これらの
# ドメインへのリクエストを ``route.abort()`` で打ち切る。
#
# 一致は URL の host または path への ``in`` 判定（部分一致）で行う。
_DEFAULT_TRACKER_HOST_PATTERNS: tuple[str, ...] = (
    # Google Ads / Analytics
    "googletagmanager.com",
    "googletagservices.com",
    "googlesyndication.com",
    "googleadservices.com",
    "google-analytics.com",
    "analytics.google.com",
    "doubleclick.net",
    "fundingchoicesmessages.google.com",
    # Microsoft Clarity
    "clarity.ms",
    # Yahoo タグ
    "yjtag.yahoo.co.jp",
    "b92.yahoo.co.jp",
    # 各種 DSP / ID 連携
    "krxd.net",
    "rubiconproject.com",
    "teads.tv",
    "creativecdn.com",
    "rlcdn.com",
    "adsrvr.org",
    "criteo.com",
    "criteo.net",
    "scorecardresearch.com",
    "adnxs.com",
    "everesttech.net",
    "adsymptotic.com",
    "agkn.com",
)

# 広告系のパス（host 一致では拾いきれないものを path で補足する）
_DEFAULT_TRACKER_PATH_PATTERNS: tuple[str, ...] = (
    "/ads/ga-audiences",
    "/pagead/1p-user-list",
    "/pagead/ping",
    "/pagead/landing",
)


def _is_tracker_url(url: str) -> bool:
    """広告/トラッキング系 URL かどうかを判定する.

    Args:
        url: 判定対象の URL

    Returns:
        ブロック対象なら True
    """
    if not url:
        return False
    # 大小文字差を吸収するため lower で比較
    lowered = url.lower()
    for host in _DEFAULT_TRACKER_HOST_PATTERNS:
        if host in lowered:
            return True
    for path in _DEFAULT_TRACKER_PATH_PATTERNS:
        if path in lowered:
            return True
    return False


async def _abort_trackers(route: Route) -> None:
    """``context.route`` 用ハンドラ: 広告/トラッキングを ``abort`` する."""
    request = route.request
    if _is_tracker_url(request.url):
        try:
            await route.abort()
        except PlaywrightError:
            # 既にナビゲーションが進んだ等で abort できない場合は continue にフォールバック
            try:
                await route.continue_()
            except PlaywrightError:
                pass
        return
    try:
        await route.continue_()
    except PlaywrightError:
        # ページ閉鎖などで continue できないケースは握り潰す
        pass


def _is_shutdown_related_playwright_error(exc: BaseException) -> bool:
    """終了処理中に起きる既知の Playwright エラーか判定する."""
    message = str(exc)
    return (
        "Target page, context or browser has been closed" in message
        or "Failed to find browser context" in message
        or "Connection closed while reading from the driver" in message
        or "Protocol error (Target.createTarget): Not supported" in message
    )


def _normalize_url_for_compare(url: str) -> str:
    """URL比較用に正規化した文字列を返す.

    比較時にノイズとなる差分（大文字小文字、末尾スラッシュ、fragment）を除外する。
    """
    parsed = urlparse(url.strip())
    normalized_path = parsed.path.rstrip("/") or "/"
    normalized = ParseResult(
        scheme=parsed.scheme.lower(),
        netloc=parsed.netloc.lower(),
        path=normalized_path,
        params=parsed.params,
        query=parsed.query,
        fragment="",
    )
    return urlunparse(normalized)


def is_redirected_to_different_url(requested_url: str, actual_url: str | None) -> bool:
    """要求URLと実際URLが異なるか判定する.

    Args:
        requested_url: アクセス要求したURL
        actual_url: 最終的に遷移したURL。取得できない場合は ``None``。

    Returns:
        URLが取得できず判定不能、または同一URLの場合は ``False``。
        URLが異なる場合は ``True``。
    """
    if not isinstance(actual_url, str):
        return False
    if not actual_url.strip():
        return False
    return _normalize_url_for_compare(requested_url) != _normalize_url_for_compare(
        actual_url
    )


@dataclass
class BrowserConfig:
    """ブラウザ設定."""

    headless: bool = True
    slow_mo: int = 0  # ミリ秒
    viewport_width: int = 1920
    viewport_height: int = 1080
    user_agent: str | None = None
    locale: str = "ja-JP"
    timezone: str = "Asia/Tokyo"
    extra_http_headers: dict[str, str] = field(default_factory=dict)
    storage_state_dir: str | None = None
    """セッション状態の保存先ディレクトリ.

    設定するとCookie/LocalStorageをファイルに保存し、
    次回起動時に復元する。Noneの場合は毎回新規セッション。
    """

    # モバイル / デバイスプロファイル用
    is_mobile: bool = False
    has_touch: bool = False
    device_scale_factor: float = 1.0
    session_name: str = "default"
    """セッションファイルの識別名.

    storage_state_dir と組み合わせて
    ``{storage_state_dir}/{session_name}.json`` にセッションを保存する。
    サイトごとに異なるセッションファイルを使い分けるために使用する。
    """

    block_trackers: bool = True
    """広告 / トラッキング系ドメインのリクエストをブロックするか.

    True の場合、``context.route`` で Google Ads / Analytics や各種
    DSP のリクエストを ``abort`` する。Playwright で ``wait_until="load"``
    を使った際にトラッキングピクセルが応答せず ``load`` が発火しない
    事故（特にデータセンター/VPN 出口 IP）を防ぐ。
    """

    @classmethod
    def from_env(cls) -> "BrowserConfig":
        """環境変数から設定を読み込む."""
        return cls(
            headless=os.environ.get("BROWSER_HEADLESS", "true").lower() == "true",
            slow_mo=int(os.environ.get("BROWSER_SLOW_MO", "0")),
            storage_state_dir=os.environ.get("BROWSER_STORAGE_STATE_DIR"),
            block_trackers=os.environ.get("BROWSER_BLOCK_TRACKERS", "true").lower()
            != "false",
        )


class BrowserManager:
    """Playwrightブラウザマネージャー.

    Playwright-Stealthを使用してボット検知を回避する。
    セッション永続化（Cookie/LocalStorage）に対応する。
    """

    def __init__(self, config: BrowserConfig | None = None) -> None:
        """初期化.

        Args:
            config: ブラウザ設定（省略時はデフォルト設定）
        """
        self.config = config or BrowserConfig.from_env()
        self._playwright = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None

    @property
    def _storage_state_path(self) -> Path | None:
        """セッション状態ファイルのパスを返す.

        ``{storage_state_dir}/{session_name}.json`` の形式で、
        サイトごとに独立したセッションファイルを使用する。
        """
        if self.config.storage_state_dir is None:
            return None
        filename = f"{self.config.session_name}.json"
        return Path(self.config.storage_state_dir) / filename

    def _load_storage_state(self) -> str | None:
        """保存済みセッション状態のパスを返す（存在する場合）.

        Returns:
            セッションファイルのパス文字列、または None
        """
        state_path = self._storage_state_path
        if state_path is None or not state_path.exists():
            return None

        # ファイルの中身が有効なJSONか簡易チェック
        try:
            data = json.loads(state_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                logger.warning("セッションファイルが不正な形式: %s", state_path)
                return None
        except (json.JSONDecodeError, OSError) as e:
            logger.warning("セッションファイルの読み込みに失敗: %s (%s)", state_path, e)
            return None

        logger.info("保存済みセッションを読み込み: %s", state_path)
        return str(state_path)

    async def save_storage_state(self) -> None:
        """現在のセッション状態（Cookie/LocalStorage）をファイルに保存する."""
        state_path = self._storage_state_path
        if state_path is None:
            logger.debug("storage_state_dir が未設定のためセッション保存をスキップ")
            return

        if self._context is None:
            logger.warning(
                "ブラウザコンテキストが存在しないためセッション保存をスキップ"
            )
            return

        state_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            await self._context.storage_state(path=str(state_path))
            logger.info("セッション状態を保存: %s", state_path)
        except (PlaywrightTargetClosedError, PlaywrightError) as e:
            if not _is_shutdown_related_playwright_error(e):
                raise
            logger.info(
                "ブラウザが既に閉じているためセッション保存をスキップ: %s",
                state_path,
            )

    async def start(self) -> None:
        """ブラウザを起動する."""
        if self._browser is not None:
            logger.warning("ブラウザは既に起動済み")
            return

        logger.info("Playwrightブラウザを起動中...")

        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(
            headless=self.config.headless,
            slow_mo=self.config.slow_mo,
        )

        # 保存済みセッション状態を読み込み（存在する場合）
        storage_state = self._load_storage_state()

        # ブラウザコンテキストを作成
        self._context = await self._browser.new_context(
            viewport={
                "width": self.config.viewport_width,
                "height": self.config.viewport_height,
            },
            user_agent=self.config.user_agent,
            locale=self.config.locale,
            timezone_id=self.config.timezone,
            extra_http_headers=self.config.extra_http_headers or {},
            storage_state=storage_state,
            is_mobile=self.config.is_mobile,
            has_touch=self.config.has_touch,
            device_scale_factor=self.config.device_scale_factor,
        )

        if self.config.block_trackers:
            await self._context.route("**/*", _abort_trackers)
            logger.info(
                "広告/トラッキング系リクエストをブロック（host=%d 件, path=%d 件）",
                len(_DEFAULT_TRACKER_HOST_PATTERNS),
                len(_DEFAULT_TRACKER_PATH_PATTERNS),
            )

        logger.info("Playwrightブラウザ起動完了")

    async def stop(self) -> None:
        """ブラウザを停止する.

        セッション永続化が有効な場合、停止前にセッション状態を保存する。
        """
        if self._context is not None:
            try:
                await self.save_storage_state()
            except (PlaywrightTargetClosedError, PlaywrightError) as e:
                if not _is_shutdown_related_playwright_error(e):
                    raise
                logger.debug("セッション保存時に TargetClosedError を無視する")
            try:
                await self._context.close()
            except (PlaywrightTargetClosedError, PlaywrightError) as e:
                if not _is_shutdown_related_playwright_error(e):
                    raise
                logger.debug("context.close 時の TargetClosedError を無視する")
            self._context = None

        if self._browser is not None:
            try:
                await self._browser.close()
            except (PlaywrightTargetClosedError, PlaywrightError) as e:
                if not _is_shutdown_related_playwright_error(e):
                    raise
                logger.debug("browser.close 時の TargetClosedError を無視する")
            self._browser = None

        if self._playwright is not None:
            await self._playwright.stop()
            self._playwright = None

        logger.info("Playwrightブラウザ停止完了")

    async def new_page(self, stealth: bool = True) -> Page:
        """新しいページを作成する.

        Args:
            stealth: Stealthモードを有効にするか

        Returns:
            新しいページ
        """
        if self._context is None:
            await self.start()

        assert self._context is not None  # noqa: S101

        page = await self._context.new_page()

        if stealth:
            await Stealth().apply_stealth_async(page)
            logger.debug("Stealthモードを適用")

        return page

    @asynccontextmanager
    async def page(self, stealth: bool = True) -> AsyncGenerator[Page, None]:
        """ページのコンテキストマネージャー.

        Args:
            stealth: Stealthモードを有効にするか

        Yields:
            ページオブジェクト
        """
        page = await self.new_page(stealth=stealth)
        try:
            yield page
        finally:
            await page.close()

    async def __aenter__(self) -> "BrowserManager":
        """非同期コンテキストマネージャーの開始."""
        await self.start()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:  # noqa: ANN001
        """非同期コンテキストマネージャーの終了."""
        await self.stop()


async def take_screenshot(page: Page, path: str) -> None:
    """スクリーンショットを保存する.

    Args:
        page: ページ
        path: 保存先パス
    """
    await page.screenshot(path=path)
    logger.info(f"スクリーンショットを保存: {path}")


async def wait_and_click(page: Page, selector: str, timeout: int = 30000) -> None:
    """要素を待機してクリックする.

    Args:
        page: ページ
        selector: セレクター
        timeout: タイムアウト（ミリ秒）
    """
    await page.wait_for_selector(selector, timeout=timeout)
    await page.click(selector)


async def wait_and_fill(
    page: Page,
    selector: str,
    value: str,
    timeout: int = 30000,
) -> None:
    """要素を待機して入力する.

    Args:
        page: ページ
        selector: セレクター
        value: 入力値
        timeout: タイムアウト（ミリ秒）
    """
    await page.wait_for_selector(selector, timeout=timeout)
    await page.fill(selector, value)


# デフォルトのリトライ待機秒数（指数バックオフ: 5s, 10s, 20s, 40s, 80s, 160s）
_DEFAULT_RETRY_DELAYS: tuple[float, ...] = (5.0, 10.0, 20.0, 40.0, 80.0, 160.0)


async def goto_with_retry(
    page: Page,
    url: str,
    *,
    wait_until: WaitUntilState = "load",
    timeout: int = 30000,
    referer: str | None = None,
    delays: tuple[float, ...] = _DEFAULT_RETRY_DELAYS,
) -> Response | None:
    """リトライ付きページ遷移.

    ``page.goto()`` を実行し、タイムアウトやネットワークエラー時に
    指数バックオフでリトライする。最大 ``len(delays) + 1`` 回試行する。

    Args:
        page: Playwright の Page オブジェクト
        url: 遷移先 URL
        wait_until: ページ読み込みの待機条件（``"load"``, ``"domcontentloaded"`` 等）
        timeout: 1 回あたりのタイムアウト（ミリ秒）
        referer: Referer ヘッダー
        delays: 各試行失敗後の待機秒数（デフォルト: 5s, 10s, 20s, 40s, 80s, 160s）

    Returns:
        ``page.goto()`` の Response オブジェクト（またはNone）

    Raises:
        PlaywrightTimeoutError: 全試行がタイムアウトした場合
        Exception: リトライ対象外の例外が発生した場合
    """
    max_attempts = len(delays) + 1
    last_error: Exception | None = None

    for attempt in range(max_attempts):
        try:
            return await page.goto(
                url,
                wait_until=wait_until,
                timeout=timeout,
                referer=referer,
            )
        except PlaywrightTimeoutError as e:
            last_error = e
            if attempt < len(delays):
                wait = delays[attempt]
                logger.warning(
                    "ページ遷移タイムアウト（リトライ %d/%d、%.0f 秒後に再試行）: url=%s",
                    attempt + 1,
                    max_attempts,
                    wait,
                    url,
                )
                await asyncio.sleep(wait)
            else:
                logger.error(
                    "ページ遷移タイムアウト（リトライ上限 %d 回に到達）: url=%s",
                    max_attempts,
                    url,
                )
        except Exception as e:
            # ネットワークエラー（ERR_CONNECTION_RESET 等）もリトライ対象とする
            # ただし ERR_ABORTED は並行ナビゲーションやページ閉鎖が原因であり
            # リトライしても回復しないため除外する
            error_msg = str(e)
            is_network_error = (
                any(
                    keyword in error_msg
                    for keyword in ("ERR_", "net::", "ECONNRESET", "ECONNREFUSED")
                )
                and "ERR_ABORTED" not in error_msg
            )
            if is_network_error and attempt < len(delays):
                last_error = e
                wait = delays[attempt]
                logger.warning(
                    "ページ遷移ネットワークエラー（リトライ %d/%d、%.0f 秒後に再試行）: "
                    "url=%s, error=%s",
                    attempt + 1,
                    max_attempts,
                    wait,
                    url,
                    error_msg,
                )
                await asyncio.sleep(wait)
            else:
                raise

    # 全リトライ失敗 → 最後のエラーを再送出
    assert last_error is not None  # noqa: S101
    raise last_error
