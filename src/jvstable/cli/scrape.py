"""スクレイピングCLIコマンド.

Dockerコンテナまたはローカル環境で実行可能。
ローカル開発時は ``--skip-vpn --no-headless`` で目視確認しながら作業できる。
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
from typing import TYPE_CHECKING

from ._common import add_log_file_handler

if TYPE_CHECKING:
    from jvstable.scraping.browser import BrowserConfig

logger = logging.getLogger(__name__)


def _build_site_config(
    site_name: str,
    *,
    headless: bool,
    session_dir: str | None,
) -> "BrowserConfig":
    """サイト別プロファイルを適用した BrowserConfig を構築する.

    Args:
        site_name: サイト名（``netkeiba`` / ``keibabook``）
        headless: ヘッドレスモードで起動するか
        session_dir: セッション保存先ディレクトリ

    Returns:
        プロファイル適用済みの BrowserConfig
    """
    from jvstable.scraping.browser import BrowserConfig
    from jvstable.scraping.profiles import apply_profile_to_config, get_profile

    config = BrowserConfig.from_env()
    config.headless = headless
    if session_dir is not None:
        config.storage_state_dir = session_dir

    profile = get_profile(site_name)
    apply_profile_to_config(profile, config)

    return config


async def _run_scraping(
    source: str,
    rate_limit_sec: float,
    skip_vpn: bool,
    headless: bool = True,
    session_dir: str | None = None,
) -> int:
    """スクレイピングを非同期で実行する.

    サイトごとに専用の BrowserManager を作成し、
    User-Agent・viewport をサイト種別（PC/モバイル）に合わせて最適化する。

    Args:
        source: スクレイピング対象
        rate_limit_sec: リクエスト間の待機秒数
        skip_vpn: VPN接続をスキップする
        headless: ヘッドレスモードで起動するか
        session_dir: セッション保存先ディレクトリ

    Returns:
        終了コード（0: 成功, 1: 失敗）
    """
    from jvstable.scraping.browser import BrowserManager
    from jvstable.scraping.sites import KeibabookScraper, NetkeibaScraper

    vpn = None

    # NordVPN接続
    if not skip_vpn:
        from jvstable.scraping import NordVPNManager

        vpn = NordVPNManager()
        if not vpn.ensure_connected():
            status = vpn.status()
            logger.error("NordVPN接続に失敗したため終了 (error=%s)", status.error)
            return 1
    else:
        logger.info("VPN接続をスキップ")

    try:
        # netkeiba（最優先 — PC サイト向けプロファイル）
        if source in ("all", "netkeiba"):
            netkeiba_config = _build_site_config(
                "netkeiba", headless=headless, session_dir=session_dir
            )
            logger.info("netkeibaスクレイピング開始")
            async with BrowserManager(netkeiba_config) as browser:
                netkeiba = NetkeibaScraper(
                    browser=browser,
                    rate_limit_sec=rate_limit_sec,
                )
                async with netkeiba:
                    if netkeiba.is_logged_in():
                        logger.info("netkeibaログイン成功")
                        # TODO: netkeibaからデータを取得する処理
                        # await _scrape_netkeiba(netkeiba)
                    else:
                        logger.warning("netkeibaログインに失敗（スキップ）")

        # 競馬ブック（スマホサイト向けプロファイル）
        if source in ("all", "keibabook"):
            keibabook_config = _build_site_config(
                "keibabook", headless=headless, session_dir=session_dir
            )
            logger.info("競馬ブックスクレイピング開始")
            async with BrowserManager(keibabook_config) as browser:
                keibabook = KeibabookScraper(
                    browser=browser,
                    rate_limit_sec=rate_limit_sec,
                )
                async with keibabook:
                    if keibabook.is_logged_in():
                        logger.info("競馬ブックログイン成功")
                        # TODO: 競馬ブックからデータを取得する処理
                        # await _scrape_keibabook(keibabook)
                    else:
                        logger.warning("競馬ブックログインに失敗（スキップ）")

        logger.info("スクレイピング完了")
        return 0

    except Exception as e:
        logger.exception("スクレイピング中にエラー: %s", e)
        return 1

    finally:
        # NordVPN切断
        if vpn is not None:
            vpn.disconnect()


def scrape(
    source: str = "all",
    rate_limit_sec: float = 2.0,
    log_file: str | None = None,
    skip_vpn: bool = False,
    headless: bool = True,
    session_dir: str | None = None,
) -> int:
    """スクレイピングを実行する.

    Args:
        source: スクレイピング対象（all, netkeiba, keibabook）
        rate_limit_sec: リクエスト間の待機秒数
        log_file: ログ出力先ファイルパス
        skip_vpn: VPN接続をスキップする（開発・テスト用）
        headless: ヘッドレスモードで起動するか（False でブラウザ表示）
        session_dir: セッション保存先ディレクトリ

    Returns:
        終了コード（0: 成功, 1: 失敗）
    """
    add_log_file_handler(log_file)
    logger.info(
        "スクレイピング開始: source=%s, rate_limit=%ss, headless=%s",
        source,
        rate_limit_sec,
        headless,
    )

    return asyncio.run(
        _run_scraping(source, rate_limit_sec, skip_vpn, headless, session_dir)
    )


def main() -> int:
    """CLIエントリーポイント.

    環境変数から設定を読み取り、スクレイピングを実行する。
    Dockerコンテナ内での ``python -m jvstable.cli.scrape`` 向け。
    """
    source = os.environ.get("SCRAPE_SOURCE", "all")
    rate_limit_sec = float(os.environ.get("SCRAPE_RATE_LIMIT_SEC", "2"))
    log_file = os.environ.get("SCRAPE_LOG_FILE")
    skip_vpn = os.environ.get("SCRAPE_SKIP_VPN", "").lower() in ("1", "true", "yes")

    return scrape(
        source=source,
        rate_limit_sec=rate_limit_sec,
        log_file=log_file,
        skip_vpn=skip_vpn,
    )


if __name__ == "__main__":
    sys.exit(main())
