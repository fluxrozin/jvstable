"""スクレイピングCLIコマンド.

Dockerコンテナまたはローカル環境で実行可能。
ローカル開発時は ``--skip-vpn --no-headless`` で目視確認しながら作業できる。
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
from datetime import date
from typing import TYPE_CHECKING

from ._common import add_log_file_handler

if TYPE_CHECKING:
    from jvstable.scraping.browser import BrowserConfig
    from jvstable.scraping.sites.keibabook import DanwaEntry, KeibabookScraper
    from jvstable.scraping.sites.netkeiba import NetkeibaScraper, RaceNameEntry

logger = logging.getLogger(__name__)


def _build_site_config(
    site_name: str,
    *,
    headless: bool,
    session_dir: str | None,
) -> tuple["BrowserConfig", str | None]:
    """サイト別プロファイルを適用した BrowserConfig を構築する.

    Args:
        site_name: サイト名（``netkeiba`` / ``keibabook``）
        headless: ヘッドレスモードで起動するか
        session_dir: セッション保存先ディレクトリ

    Returns:
        (プロファイル適用済みの BrowserConfig, サイト内遷移用 Referrer)
    """
    from jvstable.scraping.browser import BrowserConfig
    from jvstable.scraping.profiles import apply_profile_to_config, get_profile

    config = BrowserConfig.from_env()
    config.headless = headless
    if session_dir is not None:
        config.storage_state_dir = session_dir

    profile = get_profile(site_name)
    apply_profile_to_config(profile, config)

    return config, profile.internal_referrer


def _save_race_names_to_db(entries: list[RaceNameEntry]) -> int:
    """スクレイピングしたレース名を races テーブルに保存する.

    races.race_name_netkeiba を UPDATE する。
    既に値がある場合は上書きする。

    Args:
        entries: レース名エントリーのリスト

    Returns:
        更新した行数
    """
    if not entries:
        return 0

    from sqlalchemy import text

    from jvstable.infra.database import create_engine_from_env

    engine = create_engine_from_env()
    updated = 0

    with engine.begin() as conn:
        for entry in entries:
            result = conn.execute(
                text(
                    "UPDATE races "
                    "SET race_name_netkeiba = :race_name "
                    "WHERE race_id = :race_id"
                ),
                {"race_id": entry.race_id, "race_name": entry.race_name},
            )
            updated += result.rowcount

    logger.info("race_name_netkeiba を %d / %d 件更新", updated, len(entries))
    return updated


def _get_dates_missing_race_names(*, setup: bool = False) -> list[date]:
    """race_name_netkeiba が NULL のレースがある日付を取得する.

    Args:
        setup: True の場合は全期間を対象とする（初回バックフィル用）。
               False の場合は ±3 日間のみ対象とする（日次更新用）。
               load-data のデフォルト範囲（±3日）と一致させている。

    Returns:
        日付のリスト（昇順）
    """
    from sqlalchemy import text

    from jvstable.infra.database import create_engine_from_env

    engine = create_engine_from_env()

    if setup:
        query = (
            "SELECT DISTINCT race_date FROM races "
            "WHERE race_name_netkeiba IS NULL "
            "ORDER BY race_date"
        )
    else:
        query = (
            "SELECT DISTINCT race_date FROM races "
            "WHERE race_name_netkeiba IS NULL "
            "  AND race_date BETWEEN CURRENT_DATE - INTERVAL '3 days' "
            "                AND CURRENT_DATE + INTERVAL '3 days' "
            "ORDER BY race_date"
        )

    with engine.connect() as conn:
        rows = conn.execute(text(query)).fetchall()

    dates = [row[0] for row in rows]
    mode = "全期間" if setup else "±3日"
    logger.info("race_name_netkeiba が未設定の日付（%s）: %d 件", mode, len(dates))
    return dates


def _save_danwa_to_db(entries: list[DanwaEntry]) -> int:
    """スクレイピングした談話を race_entries_extra テーブルに保存する.

    UPSERT で (race_id, horse_number, race_date) の一意制約に基づき挿入または更新する。
    race_date は races テーブルから取得する（冗長化フィールドの同期ルール）。

    Args:
        entries: 談話エントリーのリスト

    Returns:
        挿入・更新した行数
    """
    if not entries:
        return 0

    from sqlalchemy import text

    from jvstable.infra.database import create_engine_from_env

    engine = create_engine_from_env()
    upserted = 0

    with engine.begin() as conn:
        for entry in entries:
            result = conn.execute(
                text(
                    "INSERT INTO race_entries_extra "
                    "  (race_id, horse_number, race_date,"
                    "   discourse_evaluation,"
                    "   stable_comment_source, stable_comment) "
                    "VALUES "
                    "  (:race_id, :horse_number,"
                    "   (SELECT race_date FROM races WHERE race_id = :race_id),"
                    "   :discourse_evaluation,"
                    "   :stable_comment_source, :stable_comment) "
                    "ON CONFLICT (race_id, horse_number, race_date) DO UPDATE SET "
                    "  discourse_evaluation = EXCLUDED.discourse_evaluation,"
                    "  stable_comment_source = EXCLUDED.stable_comment_source,"
                    "  stable_comment = EXCLUDED.stable_comment"
                ),
                {
                    "race_id": entry.race_id,
                    "horse_number": entry.horse_number,
                    "discourse_evaluation": entry.discourse_evaluation,
                    "stable_comment_source": entry.stable_comment_source,
                    "stable_comment": entry.stable_comment,
                },
            )
            upserted += result.rowcount

    logger.info("race_entries_extra を %d / %d 件更新", upserted, len(entries))
    return upserted


def _get_race_ids_for_date(target_date: str) -> list[str]:
    """指定日のレース ID を取得する.

    Args:
        target_date: 日付文字列（YYYY-MM-DD 形式）

    Returns:
        race_id のリスト（昇順）
    """
    from sqlalchemy import text

    from jvstable.infra.database import create_engine_from_env

    engine = create_engine_from_env()

    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT race_id FROM races WHERE race_date = :target_date ORDER BY race_id"
            ),
            {"target_date": target_date},
        ).fetchall()

    race_ids = [row[0] for row in rows]
    logger.info("date=%s の race_id: %d 件", target_date, len(race_ids))
    return race_ids


def _get_race_ids_missing_danwa(*, setup: bool = False) -> list[str]:
    """談話が不完全なレース ID を取得する.

    race_entries（出走馬）の頭数と race_entries_extra（談話）の件数を
    比較し、件数が一致しないレースを返す。談話が 0 件のレースだけでなく、
    部分的にしか取得できていないレースも対象となる。

    Args:
        setup: True の場合は全期間を対象とする（初回バックフィル用）。
               False の場合は ±3 日間のみ対象とする（日次更新用）。
               load-data のデフォルト範囲（±3日）と一致させている。

    Returns:
        race_id のリスト（昇順）
    """
    from sqlalchemy import text

    from jvstable.infra.database import create_engine_from_env

    engine = create_engine_from_env()

    date_filter = ""
    if not setup:
        date_filter = (
            "  AND r.race_date BETWEEN CURRENT_DATE - INTERVAL '3 days' "
            "                      AND CURRENT_DATE + INTERVAL '3 days' "
        )

    query = (
        "SELECT r.race_id "
        "FROM races r "
        "JOIN race_entries re ON re.race_id = r.race_id "
        "LEFT JOIN race_entries_extra ex ON ex.race_id = r.race_id "
        f"WHERE 1=1 {date_filter}"
        "GROUP BY r.race_id "
        "HAVING COUNT(DISTINCT re.horse_number) "
        "     > COUNT(DISTINCT ex.horse_number) "
        "ORDER BY r.race_id"
    )

    with engine.connect() as conn:
        rows = conn.execute(text(query)).fetchall()

    race_ids = [row[0] for row in rows]
    mode = "全期間" if setup else "±3日"
    logger.info("談話が不完全な race_id（%s）: %d 件", mode, len(race_ids))
    return race_ids


async def _scrape_keibabook_danwa(
    scraper: KeibabookScraper,
    race_ids: list[str],
) -> int:
    """指定レース ID リストの談話を競馬ブックからスクレイピングし DB に保存する.

    Args:
        scraper: ログイン済みの KeibabookScraper
        race_ids: スクレイピング対象のレース ID リスト

    Returns:
        更新した合計行数
    """
    total_upserted = 0

    for race_id in race_ids:
        try:
            entries = await scraper.scrape_danwa(race_id)
            if entries:
                upserted = _save_danwa_to_db(entries)
                total_upserted += upserted
        except Exception:
            logger.exception(
                "談話取得に失敗: race_id=%s",
                race_id,
            )
            # 1 レース分の失敗で全体を止めない
            continue

    logger.info("談話スクレイピング完了: 合計 %d 件更新", total_upserted)
    return total_upserted


async def _scrape_netkeiba_race_names(
    scraper: NetkeibaScraper,
    dates: list[date],
) -> int:
    """指定日付リストのレース名を netkeiba からスクレイピングし DB に保存する.

    Args:
        scraper: ログイン済みの NetkeibaScraper
        dates: スクレイピング対象の日付リスト

    Returns:
        更新した合計行数
    """
    total_updated = 0

    for target_date in dates:
        try:
            entries = await scraper.scrape_race_names(target_date)
            if entries:
                updated = _save_race_names_to_db(entries)
                total_updated += updated
        except Exception:
            logger.exception(
                "レース名取得に失敗: date=%s",
                target_date.isoformat(),
            )
            # 1 日分の失敗で全体を止めない
            continue

    logger.info("レース名スクレイピング完了: 合計 %d 件更新", total_updated)
    return total_updated


async def _run_scraping(
    source: str,
    rate_limit_sec: float,
    skip_vpn: bool,
    headless: bool = True,
    session_dir: str | None = None,
    target_date: str | None = None,
    race_id: str | None = None,
    setup: bool = False,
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
        target_date: 指定日（YYYY-MM-DD 形式）。省略時は DB の未取得日を自動検出
        race_id: 指定レースID（12桁）。指定時はそのレースのみ取得
        setup: True の場合は全期間を対象とする（初回バックフィル用）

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
            netkeiba_config, netkeiba_referrer = _build_site_config(
                "netkeiba", headless=headless, session_dir=session_dir
            )
            logger.info("netkeibaスクレイピング開始")
            async with BrowserManager(netkeiba_config) as browser:
                netkeiba = NetkeibaScraper(
                    browser=browser,
                    rate_limit_sec=rate_limit_sec,
                    internal_referrer=netkeiba_referrer,
                )
                async with netkeiba:
                    if netkeiba.is_logged_in():
                        logger.info("netkeibaログイン成功")

                    # レース名スクレイピング（公開ページ — ログイン不要）
                    if target_date is not None:
                        # --date 指定時はその日だけ取得
                        dates = [date.fromisoformat(target_date)]
                    else:
                        # 未取得日を DB から自動検出
                        dates = _get_dates_missing_race_names(setup=setup)

                    if dates:
                        await _scrape_netkeiba_race_names(netkeiba, dates)
                    else:
                        logger.info("race_name_netkeiba の補完対象なし")

        # 競馬ブック（スマホサイト向けプロファイル）
        if source in ("all", "keibabook"):
            keibabook_config, keibabook_referrer = _build_site_config(
                "keibabook", headless=headless, session_dir=session_dir
            )
            logger.info("競馬ブックスクレイピング開始")
            async with BrowserManager(keibabook_config) as browser:
                keibabook = KeibabookScraper(
                    browser=browser,
                    rate_limit_sec=rate_limit_sec,
                    internal_referrer=keibabook_referrer,
                )
                async with keibabook:
                    if keibabook.is_logged_in():
                        logger.info("競馬ブックログイン成功")

                        # 談話（厩舎の話）スクレイピング
                        if race_id is not None:
                            # --race-id 指定時はそのレースのみ取得
                            race_ids = [race_id]
                        elif target_date is not None:
                            # --date 指定時はその日の race_id を DB から取得
                            race_ids = _get_race_ids_for_date(target_date)
                        else:
                            # 未取得分を DB から自動検出
                            race_ids = _get_race_ids_missing_danwa(setup=setup)

                        if race_ids:
                            await _scrape_keibabook_danwa(keibabook, race_ids)
                        else:
                            logger.info("談話の補完対象なし")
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
    target_date: str | None = None,
    race_id: str | None = None,
    setup: bool = False,
) -> int:
    """スクレイピングを実行する.

    Args:
        source: スクレイピング対象（all, netkeiba, keibabook）
        rate_limit_sec: リクエスト間の待機秒数
        log_file: ログ出力先ファイルパス
        skip_vpn: VPN接続をスキップする（開発・テスト用）
        headless: ヘッドレスモードで起動するか（False でブラウザ表示）
        session_dir: セッション保存先ディレクトリ
        target_date: 指定日（YYYY-MM-DD 形式）。省略時は DB の未取得日を自動検出
        race_id: 指定レースID（12桁）。指定時はそのレースのみ取得
        setup: True の場合は全期間を対象とする（初回バックフィル用）。
               False の場合は直近 7 日間のみ対象とする（日次更新用）。

    Returns:
        終了コード（0: 成功, 1: 失敗）
    """
    add_log_file_handler(log_file)
    mode = "setup（全期間）" if setup else "daily（直近7日）"
    logger.info(
        "スクレイピング開始: source=%s, mode=%s, rate_limit=%ss, headless=%s, date=%s, race_id=%s",
        source,
        mode,
        rate_limit_sec,
        headless,
        target_date or "auto",
        race_id or "auto",
    )

    return asyncio.run(
        _run_scraping(
            source,
            rate_limit_sec,
            skip_vpn,
            headless,
            session_dir,
            target_date,
            race_id,
            setup,
        )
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
    setup = os.environ.get("SCRAPE_SETUP", "").lower() in ("1", "true", "yes")

    return scrape(
        source=source,
        rate_limit_sec=rate_limit_sec,
        log_file=log_file,
        skip_vpn=skip_vpn,
        setup=setup,
    )


if __name__ == "__main__":
    sys.exit(main())
