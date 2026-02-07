"""競馬ブックスクレイパー.

競馬ブック（https://s.keibabook.co.jp/）からデータを取得する。
会員ログインに対応。
"""

from __future__ import annotations

import asyncio
import logging
import os
import random
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..browser import BrowserManager, wait_and_click, wait_and_fill

if TYPE_CHECKING:
    from playwright.async_api import Page

logger = logging.getLogger(__name__)


# 競馬ブック URLs
KEIBABOOK_BASE_URL = "https://s.keibabook.co.jp"
KEIBABOOK_LOGIN_URL = "https://s.keibabook.co.jp/login/login"
KEIBABOOK_MYPAGE_URL = "https://s.keibabook.co.jp/mypage/top"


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


class KeibabookScraper:
    """競馬ブックスクレイパー.

    競馬ブックにログインし、データを取得する。
    """

    def __init__(
        self,
        browser: BrowserManager,
        credentials: KeibabookCredentials | None = None,
        rate_limit_sec: float = 2.0,
    ) -> None:
        """初期化.

        Args:
            browser: ブラウザマネージャー
            credentials: 認証情報（省略時は環境変数から取得）
            rate_limit_sec: リクエスト間の待機秒数
        """
        self.browser = browser
        self.credentials = credentials or KeibabookCredentials.from_env()
        self.rate_limit_sec = rate_limit_sec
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

        await self._page.goto(url, wait_until="load")
        await self._wait_rate_limit()

    async def get_page_content(self) -> str:
        """現在のページのHTMLを取得する.

        Returns:
            ページのHTML
        """
        if self._page is None:
            return ""
        return await self._page.content()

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
