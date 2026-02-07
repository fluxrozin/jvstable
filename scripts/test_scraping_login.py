"""スクレイピングログインの手動テスト.

ローカル環境でnetkeibaと競馬ブックへのログイン機能をテストする。
NordVPNは使用せず、直接ログインを試行する。

使用方法:
    # 環境変数を設定
    $env:NETKEIBA_USERNAME = "your_username"
    $env:NETKEIBA_PASSWORD = "your_password"
    $env:KEIBABOOK_USERNAME = "your_username"
    $env:KEIBABOOK_PASSWORD = "your_password"

    # テスト実行
    uv run python scripts/test_scraping_login.py

    # netkeibaのみテスト
    uv run python scripts/test_scraping_login.py --source netkeiba

    # 競馬ブックのみテスト
    uv run python scripts/test_scraping_login.py --source keibabook

    # ヘッドレスモードを無効化（ブラウザを表示）
    uv run python scripts/test_scraping_login.py --no-headless
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys

# プロジェクトルートをパスに追加
sys.path.insert(0, str(__file__).replace("\\", "/").rsplit("/scripts/", 1)[0] + "/src")

from jvstable.scraping.browser import BrowserConfig, BrowserManager
from jvstable.scraping.sites.keibabook import KeibabookScraper
from jvstable.scraping.sites.netkeiba import NetkeibaScraper

# ログ設定
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


async def test_netkeiba(browser: BrowserManager) -> bool:
    """netkeibaログインをテストする."""
    logger.info("=" * 50)
    logger.info("netkeiba ログインテスト開始")
    logger.info("=" * 50)

    username = os.environ.get("NETKEIBA_USERNAME")
    password = os.environ.get("NETKEIBA_PASSWORD")

    if not username or not password:
        logger.warning("NETKEIBA_USERNAME/PASSWORD が設定されていない（スキップ）")
        return False

    logger.info(f"ユーザー名: {username}")

    scraper = NetkeibaScraper(browser=browser, rate_limit_sec=2.0)

    try:
        result = await scraper.login()
        logger.info(f"ログイン結果: success={result.success}, message={result.message}")

        if result.success:
            logger.info("ログイン成功！マイページにアクセスしてみる...")
            await scraper.navigate_to("https://my.netkeiba.com/")
            content = await scraper.get_page_content()
            logger.info(f"ページ取得完了（{len(content)}文字）")

        return result.success

    except Exception as e:
        logger.exception(f"テスト中にエラー: {e}")
        return False

    finally:
        await scraper.close()


async def test_keibabook(browser: BrowserManager) -> bool:
    """競馬ブックログインをテストする."""
    logger.info("=" * 50)
    logger.info("競馬ブック ログインテスト開始")
    logger.info("=" * 50)

    username = os.environ.get("KEIBABOOK_USERNAME")
    password = os.environ.get("KEIBABOOK_PASSWORD")

    if not username or not password:
        logger.warning("KEIBABOOK_USERNAME/PASSWORD が設定されていない（スキップ）")
        return False

    logger.info(f"ユーザー名: {username}")

    scraper = KeibabookScraper(browser=browser, rate_limit_sec=2.0)

    try:
        result = await scraper.login()
        logger.info(f"ログイン結果: success={result.success}, message={result.message}")

        if result.success:
            logger.info("ログイン成功！マイページにアクセスしてみる...")
            await scraper.navigate_to("https://s.keibabook.co.jp/mypage")
            content = await scraper.get_page_content()
            logger.info(f"ページ取得完了（{len(content)}文字）")

        return result.success

    except Exception as e:
        logger.exception(f"テスト中にエラー: {e}")
        return False

    finally:
        await scraper.close()


async def main(source: str, headless: bool) -> int:
    """メイン処理."""
    logger.info("スクレイピングログインテスト開始")
    logger.info(f"対象: {source}, ヘッドレス: {headless}")

    # ブラウザ設定
    config = BrowserConfig(headless=headless)

    results: dict[str, bool] = {}

    async with BrowserManager(config) as browser:
        if source in ("all", "netkeiba"):
            results["netkeiba"] = await test_netkeiba(browser)

        if source in ("all", "keibabook"):
            results["keibabook"] = await test_keibabook(browser)

    # 結果サマリー
    logger.info("=" * 50)
    logger.info("テスト結果サマリー")
    logger.info("=" * 50)

    for site, success in results.items():
        status = "✓ 成功" if success else "✗ 失敗"
        logger.info(f"  {site}: {status}")

    # 全て成功なら0、1つでも失敗なら1
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="スクレイピングログインテスト")
    parser.add_argument(
        "--source",
        choices=["all", "netkeiba", "keibabook"],
        default="all",
        help="テスト対象（デフォルト: all）",
    )
    parser.add_argument(
        "--no-headless",
        action="store_true",
        help="ヘッドレスモードを無効化（ブラウザを表示）",
    )
    args = parser.parse_args()

    exit_code = asyncio.run(main(args.source, not args.no_headless))
    sys.exit(exit_code)
