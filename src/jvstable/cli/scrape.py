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
    from jvstable.scraping.sites.keibabook import (
        DanwaEntry,
        KeibabookScraper,
        TrainingEntry,
    )
    from jvstable.scraping.sites.netkeiba import NetkeibaScraper, RaceNameEntry
    from jvstable.scraping.sites.nishida import NishidaScraper, SpeedFigureEntry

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

    netkeiba 形式の race_id を v_race_external_ids ビューで
    JV-Link 形式の race_id に変換してから races.race_name_netkeiba を UPDATE する。
    既に値がある場合は上書きする。

    Args:
        entries: レース名エントリーのリスト（netkeiba_race_id を含む）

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
                    "WHERE race_id = ("
                    "  SELECT race_id FROM v_race_external_ids "
                    "  WHERE netkeiba_race_id = :netkeiba_race_id"
                    ")"
                ),
                {
                    "netkeiba_race_id": entry.netkeiba_race_id,
                    "race_name": entry.race_name,
                },
            )
            if result.rowcount == 0:
                logger.warning(
                    "race_id が見つからない: netkeiba_race_id=%s",
                    entry.netkeiba_race_id,
                )
            updated += result.rowcount

    logger.info("race_name_netkeiba を %d / %d 件更新", updated, len(entries))
    return updated


def _get_dates_missing_race_names(
    *, setup: bool = False, force: bool = False
) -> list[date]:
    """race_name_netkeiba が未設定の日付を取得する.

    Args:
        setup: True の場合は全期間を対象とする（初回バックフィル用）。
               False の場合は ±3 日間のみ対象とする（日次更新用）。
               load-data のデフォルト範囲（±3日）と一致させている。
        force: True の場合は既取得分も含めて全日付を返す（強制上書き用）。

    Returns:
        日付のリスト（降順 — 新しい日付から古い日付の順）
    """
    from sqlalchemy import text

    from jvstable.infra.database import create_engine_from_env

    engine = create_engine_from_env()

    null_filter = "" if force else "WHERE race_name_netkeiba IS NULL "
    date_filter = ""
    if not setup:
        conjunction = "AND" if null_filter else "WHERE"
        date_filter = (
            f"  {conjunction} race_date BETWEEN CURRENT_DATE - INTERVAL '3 days' "
            "                AND CURRENT_DATE + INTERVAL '3 days' "
        )

    query = (
        "SELECT DISTINCT race_date FROM races "
        f"{null_filter}{date_filter}"
        "ORDER BY race_date DESC"
    )

    with engine.connect() as conn:
        rows = conn.execute(text(query)).fetchall()

    dates = [row[0] for row in rows]
    mode_parts = []
    mode_parts.append("全期間" if setup else "±3日")
    if force:
        mode_parts.append("強制上書き")
    mode = "・".join(mode_parts)
    logger.info("race_name_netkeiba 対象日付（%s）: %d 件", mode, len(dates))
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
                    "   stable_comment_source, stable_comment,"
                    "   stable_comment_date) "
                    "VALUES "
                    "  (:race_id, :horse_number,"
                    "   (SELECT race_date FROM races WHERE race_id = :race_id),"
                    "   :discourse_evaluation,"
                    "   :stable_comment_source, :stable_comment,"
                    "   :stable_comment_date) "
                    "ON CONFLICT (race_id, horse_number, race_date) DO UPDATE SET "
                    "  discourse_evaluation = EXCLUDED.discourse_evaluation,"
                    "  stable_comment_source = EXCLUDED.stable_comment_source,"
                    "  stable_comment = EXCLUDED.stable_comment,"
                    "  stable_comment_date = EXCLUDED.stable_comment_date"
                ),
                {
                    "race_id": entry.race_id,
                    "horse_number": entry.horse_number,
                    "discourse_evaluation": entry.discourse_evaluation,
                    "stable_comment_source": entry.stable_comment_source,
                    "stable_comment": entry.stable_comment,
                    "stable_comment_date": entry.stable_comment_date,
                },
            )
            upserted += result.rowcount

    logger.info("race_entries_extra を %d / %d 件更新", upserted, len(entries))
    return upserted


def _save_training_to_db(entries: list[TrainingEntry]) -> int:
    """スクレイピングした調教データを race_entries_extra テーブルに保存する.

    UPSERT で (race_id, horse_number, race_date) の一意制約に基づき挿入または更新する。
    既に談話データがある場合は training_brief / training_analysis のみ更新する。

    Args:
        entries: 調教エントリーのリスト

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
                    "   training_brief, training_analysis) "
                    "VALUES "
                    "  (:race_id, :horse_number,"
                    "   (SELECT race_date FROM races WHERE race_id = :race_id),"
                    "   :training_brief, :training_analysis) "
                    "ON CONFLICT (race_id, horse_number, race_date) DO UPDATE SET "
                    "  training_brief = EXCLUDED.training_brief,"
                    "  training_analysis = EXCLUDED.training_analysis"
                ),
                {
                    "race_id": entry.race_id,
                    "horse_number": entry.horse_number,
                    "training_brief": entry.training_brief,
                    "training_analysis": entry.training_analysis,
                },
            )
            upserted += result.rowcount

    logger.info("調教データを %d / %d 件更新", upserted, len(entries))
    return upserted


def _save_speed_figure_to_db(entries: list[SpeedFigureEntry]) -> int:
    """スクレイピングしたスピード指数を race_entries テーブルに保存する.

    race_entries.post_speed_figure_nishida を UPDATE する。

    Args:
        entries: スピード指数エントリーのリスト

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
                    "UPDATE race_entries "
                    "SET post_speed_figure_nishida = :speed_figure "
                    "WHERE race_id = :race_id AND horse_number = :horse_number"
                ),
                {
                    "race_id": entry.race_id,
                    "horse_number": entry.horse_number,
                    "speed_figure": entry.speed_figure,
                },
            )
            updated += result.rowcount

    logger.info("スピード指数を %d / %d 件更新", updated, len(entries))
    return updated


def _lookup_keibabook_race_id(race_id: str) -> str | None:
    """race_id から競馬ブック形式のレースIDをビューで取得する.

    v_race_external_ids ビューに存在しない場合（非中央競馬等）は None を返す。

    Args:
        race_id: JV-Data 形式のレースID（12桁）

    Returns:
        競馬ブック形式のレースID（12桁）、またはビューに存在しない場合 None
    """
    from sqlalchemy import text

    from jvstable.infra.database import create_engine_from_env

    engine = create_engine_from_env()

    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT keibabook_race_id FROM v_race_external_ids "
                "WHERE race_id = :race_id"
            ),
            {"race_id": race_id},
        ).fetchone()

    return row[0] if row else None


def _get_race_ids_for_date(target_date: str) -> list[tuple[str, str]]:
    """指定日の (race_id, keibabook_race_id) ペアを取得する.

    v_race_external_ids ビュー経由で JRA 中央競馬のレースのみ返す。

    Args:
        target_date: 日付文字列（YYYY-MM-DD 形式）

    Returns:
        (race_id, keibabook_race_id) のタプルリスト（降順）
    """
    from sqlalchemy import text

    from jvstable.infra.database import create_engine_from_env

    engine = create_engine_from_env()

    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT race_id, keibabook_race_id "
                "FROM v_race_external_ids "
                "WHERE race_date = :target_date "
                "ORDER BY race_id DESC"
            ),
            {"target_date": target_date},
        ).fetchall()

    targets = [(row[0], row[1]) for row in rows]
    logger.info("date=%s の race_id: %d 件", target_date, len(targets))
    return targets


def _get_race_ids_missing_danwa(
    *, setup: bool = False, force: bool = False
) -> list[tuple[str, str]]:
    """談話が不完全な (race_id, keibabook_race_id) ペアを取得する.

    race_entries（出走馬）の頭数と race_entries_extra（談話）の件数を
    比較し、件数が一致しないレースを返す。談話が 0 件のレースだけでなく、
    部分的にしか取得できていないレースも対象となる。
    v_race_external_ids ビュー経由で JRA 中央競馬のレースのみ返す。

    Args:
        setup: True の場合は全期間を対象とする（初回バックフィル用）。
               False の場合は ±3 日間のみ対象とする（日次更新用）。
               load-data のデフォルト範囲（±3日）と一致させている。
        force: True の場合は既取得分も含めて全レースを返す（強制上書き用）。

    Returns:
        (race_id, keibabook_race_id) のタプルリスト（降順）
    """
    from sqlalchemy import text

    from jvstable.infra.database import create_engine_from_env

    engine = create_engine_from_env()

    date_filter = ""
    if not setup:
        date_filter = (
            "  AND v.race_date BETWEEN CURRENT_DATE - INTERVAL '3 days' "
            "                      AND CURRENT_DATE + INTERVAL '3 days' "
        )

    if force:
        # 強制上書き: 全レースを対象とする（不完全チェックをスキップ）
        query = (
            "SELECT v.race_id, v.keibabook_race_id "
            "FROM v_race_external_ids v "
            f"WHERE 1=1 {date_filter}"
            "ORDER BY v.race_id DESC"
        )
    else:
        query = (
            "SELECT r.race_id, v.keibabook_race_id "
            "FROM races r "
            "JOIN v_race_external_ids v ON v.race_id = r.race_id "
            "JOIN race_entries re ON re.race_id = r.race_id "
            "LEFT JOIN race_entries_extra ex ON ex.race_id = r.race_id "
            f"WHERE 1=1 {date_filter}"
            "GROUP BY r.race_id, v.keibabook_race_id "
            "HAVING COUNT(DISTINCT re.horse_number) "
            "     > COUNT(DISTINCT ex.horse_number) "
            "ORDER BY r.race_id DESC"
        )

    with engine.connect() as conn:
        rows = conn.execute(text(query)).fetchall()

    targets = [(row[0], row[1]) for row in rows]
    mode_parts = []
    mode_parts.append("全期間" if setup else "±3日")
    if force:
        mode_parts.append("強制上書き")
    mode = "・".join(mode_parts)
    logger.info("競馬ブック対象 race_id（%s）: %d 件", mode, len(targets))
    return targets


async def _collect_keibabook_danwa(
    scraper: KeibabookScraper,
    targets: list[tuple[str, str]],
) -> list[DanwaEntry]:
    """指定レース ID リストの談話を競馬ブックからスクレイピングし収集する.

    DB への保存は行わず、収集した全エントリーを返す。
    VPN 接続中は DB にアクセスできないため、保存は呼び出し元で行う。

    Args:
        scraper: ログイン済みの KeibabookScraper
        targets: (race_id, keibabook_race_id) のタプルリスト

    Returns:
        収集した談話エントリーのリスト
    """
    all_entries: list[DanwaEntry] = []

    for race_id, kb_race_id in targets:
        try:
            entries = await scraper.scrape_danwa(race_id, kb_race_id)
            if entries:
                all_entries.extend(entries)
        except Exception:
            logger.exception(
                "談話取得に失敗: race_id=%s, keibabook_race_id=%s",
                race_id,
                kb_race_id,
            )
            # 1 レース分の失敗で全体を止めない
            continue

    logger.info("談話スクレイピング完了: %d 件収集", len(all_entries))
    return all_entries


async def _collect_keibabook_training(
    scraper: KeibabookScraper,
    targets: list[tuple[str, str]],
) -> list[TrainingEntry]:
    """指定レース ID リストの調教データを競馬ブックからスクレイピングし収集する.

    DB への保存は行わず、収集した全エントリーを返す。

    Args:
        scraper: ログイン済みの KeibabookScraper
        targets: (race_id, keibabook_race_id) のタプルリスト

    Returns:
        収集した調教エントリーのリスト
    """
    all_entries: list[TrainingEntry] = []

    for race_id, kb_race_id in targets:
        try:
            entries = await scraper.scrape_training(race_id, kb_race_id)
            if entries:
                all_entries.extend(entries)
        except Exception:
            logger.exception(
                "調教取得に失敗: race_id=%s, keibabook_race_id=%s",
                race_id,
                kb_race_id,
            )
            continue

    logger.info("調教スクレイピング完了: %d 件収集", len(all_entries))
    return all_entries


def _lookup_nishida_race_id(race_id: str) -> str | None:
    """race_id から西田式スピード指数形式のレースIDをビューで取得する.

    v_race_external_ids ビューに存在しない場合は None を返す。

    Args:
        race_id: JV-Data 形式のレースID（12桁）

    Returns:
        西田式形式のレースID（10桁）、またはビューに存在しない場合 None
    """
    from sqlalchemy import text

    from jvstable.infra.database import create_engine_from_env

    engine = create_engine_from_env()

    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT nishida_race_id FROM v_race_external_ids "
                "WHERE race_id = :race_id"
            ),
            {"race_id": race_id},
        ).fetchone()

    return row[0] if row else None


def _get_nishida_targets_for_date(
    target_date: str,
) -> list[tuple[str, str]]:
    """指定日の (race_id, nishida_race_id) ペアを取得する.

    v_race_external_ids ビュー経由で JRA 中央競馬のレースのみ返す。

    Args:
        target_date: 日付文字列（YYYY-MM-DD 形式）

    Returns:
        (race_id, nishida_race_id) のタプルリスト（降順）
    """
    from sqlalchemy import text

    from jvstable.infra.database import create_engine_from_env

    engine = create_engine_from_env()

    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT race_id, nishida_race_id "
                "FROM v_race_external_ids "
                "WHERE race_date = :target_date "
                "ORDER BY race_id DESC"
            ),
            {"target_date": target_date},
        ).fetchall()

    targets = [(row[0], row[1]) for row in rows]
    logger.info("date=%s のスピード指数対象: %d 件", target_date, len(targets))
    return targets


def _get_race_ids_missing_speed_figure(
    *, setup: bool = False, force: bool = False
) -> list[tuple[str, str]]:
    """スピード指数が未取得の (race_id, nishida_race_id) ペアを取得する.

    race_entries.post_speed_figure_nishida が NULL のレースを対象とする。
    v_race_external_ids ビュー経由で JRA 中央競馬のレースのみ返す。

    Args:
        setup: True の場合は全期間を対象とする（初回バックフィル用）。
               False の場合は ±3 日間のみ対象とする（日次更新用）。
        force: True の場合は既取得分も含めて全レースを返す（強制上書き用）。

    Returns:
        (race_id, nishida_race_id) のタプルリスト（降順）
    """
    from sqlalchemy import text

    from jvstable.infra.database import create_engine_from_env

    engine = create_engine_from_env()

    date_filter = ""
    if not setup:
        date_filter = (
            "  AND v.race_date BETWEEN CURRENT_DATE - INTERVAL '3 days' "
            "                      AND CURRENT_DATE + INTERVAL '3 days' "
        )

    if force:
        # 強制上書き: 全レースを対象とする（IS NULL チェックをスキップ）
        query = (
            "SELECT v.race_id, v.nishida_race_id "
            "FROM v_race_external_ids v "
            f"WHERE 1=1 {date_filter}"
            "ORDER BY v.race_id DESC"
        )
    else:
        query = (
            "SELECT DISTINCT v.race_id, v.nishida_race_id "
            "FROM v_race_external_ids v "
            "JOIN race_entries re ON re.race_id = v.race_id "
            f"WHERE re.post_speed_figure_nishida IS NULL {date_filter}"
            "ORDER BY v.race_id DESC"
        )

    with engine.connect() as conn:
        rows = conn.execute(text(query)).fetchall()

    targets = [(row[0], row[1]) for row in rows]
    mode_parts = []
    mode_parts.append("全期間" if setup else "±3日")
    if force:
        mode_parts.append("強制上書き")
    mode = "・".join(mode_parts)
    logger.info("スピード指数対象 race_id（%s）: %d 件", mode, len(targets))
    return targets


async def _collect_nishida_speed_figure(
    scraper: NishidaScraper,
    targets: list[tuple[str, str]],
) -> list[SpeedFigureEntry]:
    """指定レース ID リストのスピード指数をスクレイピングし収集する.

    DB への保存は行わず、収集した全エントリーを返す。

    Args:
        scraper: NishidaScraper
        targets: (race_id, nishida_race_id) のタプルリスト

    Returns:
        収集したスピード指数エントリーのリスト
    """
    all_entries: list[SpeedFigureEntry] = []

    for race_id, nishida_id in targets:
        try:
            entries = await scraper.scrape_speed_figure(race_id, nishida_id)
            if entries:
                all_entries.extend(entries)
        except Exception:
            logger.exception(
                "スピード指数取得に失敗: race_id=%s, nishida_race_id=%s",
                race_id,
                nishida_id,
            )
            continue

    logger.info("スピード指数スクレイピング完了: %d 件収集", len(all_entries))
    return all_entries


async def _collect_netkeiba_race_names(
    scraper: NetkeibaScraper,
    dates: list[date],
) -> list[RaceNameEntry]:
    """指定日付リストのレース名を netkeiba からスクレイピングし収集する.

    DB への保存は行わず、収集した全エントリーを返す。
    VPN 接続中は DB にアクセスできないため、保存は呼び出し元で行う。

    Args:
        scraper: ログイン済みの NetkeibaScraper
        dates: スクレイピング対象の日付リスト

    Returns:
        収集したレース名エントリーのリスト
    """
    all_entries: list[RaceNameEntry] = []

    for target_date in dates:
        try:
            entries = await scraper.scrape_race_names(target_date)
            if entries:
                all_entries.extend(entries)
        except Exception:
            logger.exception(
                "レース名取得に失敗: date=%s",
                target_date.isoformat(),
            )
            # 1 日分の失敗で全体を止めない
            continue

    logger.info("レース名スクレイピング完了: %d 件収集", len(all_entries))
    return all_entries


async def _run_scraping(
    source: str,
    rate_limit_sec: float,
    skip_vpn: bool,
    headless: bool = True,
    session_dir: str | None = None,
    target_date: str | None = None,
    race_id: str | None = None,
    setup: bool = False,
    force: bool = True,
    vpn_rotate_interval: int = 20,
) -> int:
    """スクレイピングを非同期で実行する.

    NordVPN 接続中は Docker 内部 DNS が使えなくなり DB にアクセスできないため、
    処理を以下の 3 フェーズに分離する:

    1. **DB 読み取り（VPN 接続前）** — スクレイピング対象の日付・レース ID を取得
    2. **VPN 接続 + スクレイピング** — データを JSONL ファイルに逐次書き出し
       （DB アクセスなし）。一定ラウンドごとに VPN サーバーをローテーションする。
    3. **DB 書き込み（VPN 切断後）** — JSONL ファイルを読み込んで一括保存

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
        force: True の場合は既取得分も含めて再取得し上書きする（既定: True）。
               False にすると未取得分のみ対象とする。
        vpn_rotate_interval: VPN サーバーをローテーションするラウンド間隔。
                             0 以下の場合はローテーションしない。

    Returns:
        終了コード（0: 成功, 1: 失敗）
    """
    # ==================================================================
    # Phase 1: DB 読み取り（VPN 接続前）
    # ==================================================================
    netkeiba_dates: list[date] = []
    keibabook_targets: list[tuple[str, str]] = []  # (race_id, keibabook_race_id)
    nishida_targets: list[tuple[str, str]] = []  # (race_id, nishida_race_id)

    if source in ("all", "netkeiba"):
        if target_date is not None:
            netkeiba_dates = [date.fromisoformat(target_date)]
        else:
            netkeiba_dates = _get_dates_missing_race_names(setup=setup, force=force)

        if not netkeiba_dates:
            logger.info("race_name_netkeiba の補完対象なし")

    if source in ("all", "keibabook"):
        if race_id is not None:
            kb_id = _lookup_keibabook_race_id(race_id)
            if kb_id is not None:
                keibabook_targets = [(race_id, kb_id)]
            else:
                logger.warning(
                    "ビューに race_id が見つからない（非中央競馬の可能性）: %s",
                    race_id,
                )
        elif target_date is not None:
            keibabook_targets = _get_race_ids_for_date(target_date)
        else:
            keibabook_targets = _get_race_ids_missing_danwa(setup=setup, force=force)

        if not keibabook_targets:
            logger.info("競馬ブックの補完対象なし")

    if source in ("all", "nishida"):
        if race_id is not None:
            nishida_id = _lookup_nishida_race_id(race_id)
            if nishida_id is not None:
                nishida_targets = [(race_id, nishida_id)]
            else:
                logger.warning(
                    "ビューに race_id が見つからない（非中央競馬の可能性）: %s",
                    race_id,
                )
        elif target_date is not None:
            nishida_targets = _get_nishida_targets_for_date(target_date)
        else:
            nishida_targets = _get_race_ids_missing_speed_figure(
                setup=setup, force=force
            )

        if not nishida_targets:
            logger.info("スピード指数の補完対象なし")

    # スクレイピング対象がない場合は早期終了
    if not netkeiba_dates and not keibabook_targets and not nishida_targets:
        logger.info("スクレイピング対象なし — 終了")
        return 0

    # ==================================================================
    # Phase 2: VPN 接続 + スクレイピング（DB アクセスなし）
    #
    # 各サイトをラウンドロビンで少量ずつ巡回する。
    # 1 ラウンドあたりの処理量:
    #   - netkeiba: 1 日分（1 ページ → 複数レース名）
    #   - keibabook: 1 レース分（談話 + 調教 = 2 ページ）
    #   - nishida: 1 レース分（1 ページ）
    #
    # 収集データはメモリに溜めず JSONL ファイルに逐次書き出す。
    # プロセス異常終了時でも書き込み済みデータは保持される。
    # ==================================================================
    from contextlib import AsyncExitStack

    from jvstable.scraping.browser import BrowserManager
    from jvstable.scraping.checkpoint import ScrapeCheckpoint
    from jvstable.scraping.sites import (
        KeibabookScraper,
        NetkeibaScraper,
        NishidaScraper,
    )

    checkpoint = ScrapeCheckpoint()
    vpn = None

    if not skip_vpn:
        from jvstable.scraping import NordVPNManager

        vpn = NordVPNManager()
        if not vpn.ensure_connected():
            status = vpn.status()
            logger.error("NordVPN接続に失敗したため終了 (error=%s)", status.error)
            return 1
    else:
        logger.info("VPN接続をスキップ")

    # ラウンドロビン対象の件数をログ出力
    parts: list[str] = []
    if netkeiba_dates:
        parts.append(f"netkeiba={len(netkeiba_dates)}日")
    if keibabook_targets:
        parts.append(f"keibabook={len(keibabook_targets)}レース")
    if nishida_targets:
        parts.append(f"nishida={len(nishida_targets)}レース")
    if vpn is not None and vpn_rotate_interval > 0:
        parts.append(f"VPNローテーション={vpn_rotate_interval}ラウンド毎")
    logger.info("スクレイピング開始（ラウンドロビン）: %s", ", ".join(parts))

    try:
        async with AsyncExitStack() as stack:
            # --- 必要なブラウザ・スクレイパーをすべて起動 ---
            netkeiba_scraper: NetkeibaScraper | None = None
            keibabook_scraper: KeibabookScraper | None = None
            nishida_scraper: NishidaScraper | None = None

            if netkeiba_dates:
                netkeiba_config, netkeiba_referrer = _build_site_config(
                    "netkeiba", headless=headless, session_dir=session_dir
                )
                nb_browser = await stack.enter_async_context(
                    BrowserManager(netkeiba_config)
                )
                netkeiba_scraper = NetkeibaScraper(
                    browser=nb_browser,
                    rate_limit_sec=rate_limit_sec,
                    internal_referrer=netkeiba_referrer,
                )
                await stack.enter_async_context(netkeiba_scraper)
                if netkeiba_scraper.is_logged_in():
                    logger.info("netkeibaログイン成功")

            if keibabook_targets:
                keibabook_config, keibabook_referrer = _build_site_config(
                    "keibabook", headless=headless, session_dir=session_dir
                )
                kb_browser = await stack.enter_async_context(
                    BrowserManager(keibabook_config)
                )
                keibabook_scraper = KeibabookScraper(
                    browser=kb_browser,
                    rate_limit_sec=rate_limit_sec,
                    internal_referrer=keibabook_referrer,
                )
                await stack.enter_async_context(keibabook_scraper)
                if keibabook_scraper.is_logged_in():
                    logger.info("競馬ブックログイン成功")
                else:
                    logger.warning("競馬ブックログインに失敗（スキップ）")
                    keibabook_scraper = None

            if nishida_targets:
                nishida_config, nishida_referrer = _build_site_config(
                    "nishida", headless=headless, session_dir=session_dir
                )
                nd_browser = await stack.enter_async_context(
                    BrowserManager(nishida_config)
                )
                nishida_scraper = NishidaScraper(
                    browser=nd_browser,
                    rate_limit_sec=rate_limit_sec,
                    internal_referrer=nishida_referrer,
                )
                await stack.enter_async_context(nishida_scraper)

            # --- ラウンドロビンループ ---
            ni, ki, si = 0, 0, 0  # 各ソースの進捗インデックス
            round_num = 0
            total_rounds = max(
                len(netkeiba_dates) if netkeiba_scraper else 0,
                len(keibabook_targets) if keibabook_scraper else 0,
                len(nishida_targets) if nishida_scraper else 0,
            )

            while True:
                progress = False
                round_num += 1

                # netkeiba: 1 日分
                if netkeiba_scraper is not None and ni < len(netkeiba_dates):
                    chunk = netkeiba_dates[ni : ni + 1]
                    entries = await _collect_netkeiba_race_names(
                        netkeiba_scraper, chunk
                    )
                    checkpoint.append_race_names(entries)
                    ni += 1
                    progress = True

                # keibabook: 1 レース分（談話＋調教をまとめて処理）
                if keibabook_scraper is not None and ki < len(keibabook_targets):
                    chunk = keibabook_targets[ki : ki + 1]
                    d = await _collect_keibabook_danwa(keibabook_scraper, chunk)
                    checkpoint.append_danwa(d)
                    t = await _collect_keibabook_training(keibabook_scraper, chunk)
                    checkpoint.append_training(t)
                    ki += 1
                    progress = True

                # nishida: 1 レース分
                if nishida_scraper is not None and si < len(nishida_targets):
                    chunk = nishida_targets[si : si + 1]
                    entries = await _collect_nishida_speed_figure(
                        nishida_scraper, chunk
                    )
                    checkpoint.append_speed_figure(entries)
                    si += 1
                    progress = True

                if not progress:
                    break

                if round_num % 10 == 0:
                    counts = checkpoint.counts()
                    counts_str = ", ".join(f"{k}={v}" for k, v in counts.items())
                    logger.info(
                        "ラウンドロビン進捗: %d/%d "
                        "(netkeiba=%d/%d, keibabook=%d/%d, nishida=%d/%d) "
                        "[JSONL: %s]",
                        round_num,
                        total_rounds,
                        ni,
                        len(netkeiba_dates) if netkeiba_scraper else 0,
                        ki,
                        len(keibabook_targets) if keibabook_scraper else 0,
                        si,
                        len(nishida_targets) if nishida_scraper else 0,
                        counts_str or "0",
                    )

                # VPN サーバーローテーション
                if (
                    vpn is not None
                    and vpn_rotate_interval > 0
                    and round_num % vpn_rotate_interval == 0
                ):
                    logger.info(
                        "VPN サーバーローテーション（%d ラウンド経過）",
                        round_num,
                    )
                    new_status = vpn.rotate_server()
                    if new_status.connected:
                        logger.info(
                            "VPN ローテーション完了: server=%s, ip=%s",
                            new_status.server,
                            new_status.ip,
                        )
                    else:
                        logger.warning(
                            "VPN ローテーション後の接続に失敗 — "
                            "スクレイピングを中断し DB 書き込みへ進む"
                        )
                        break

    except Exception as e:
        logger.exception("スクレイピング中にエラー: %s", e)
        # スクレイピング途中で失敗しても、JSONL 書き込み済みデータは
        # Phase 3 で DB に保存する

    finally:
        # NordVPN切断
        if vpn is not None:
            vpn.disconnect()

    # ==================================================================
    # Phase 3: DB 書き込み（VPN 切断後）
    #
    # JSONL チェックポイントファイルからデータを読み込み、DB に保存する。
    # 保存完了後にチェックポイントファイルを削除する。
    # ==================================================================
    try:
        race_name_entries = checkpoint.load_race_names()
        if race_name_entries:
            _save_race_names_to_db(race_name_entries)

        danwa_entries = checkpoint.load_danwa()
        if danwa_entries:
            _save_danwa_to_db(danwa_entries)

        training_entries = checkpoint.load_training()
        if training_entries:
            _save_training_to_db(training_entries)

        speed_figure_entries = checkpoint.load_speed_figure()
        if speed_figure_entries:
            _save_speed_figure_to_db(speed_figure_entries)

        checkpoint.cleanup()
    except Exception as e:
        logger.exception("DB 書き込み中にエラー: %s", e)
        logger.info(
            "チェックポイントファイルを保持: %s（手動リカバリ用）",
            checkpoint.base_dir,
        )
        return 1

    logger.info("スクレイピング完了")
    return 0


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
    force: bool = True,
    vpn_rotate_interval: int = 20,
) -> int:
    """スクレイピングを実行する.

    Args:
        source: スクレイピング対象（all, netkeiba, keibabook, nishida）
        rate_limit_sec: リクエスト間の待機秒数
        log_file: ログ出力先ファイルパス
        skip_vpn: VPN接続をスキップする（開発・テスト用）
        headless: ヘッドレスモードで起動するか（False でブラウザ表示）
        session_dir: セッション保存先ディレクトリ
        target_date: 指定日（YYYY-MM-DD 形式）。省略時は DB の未取得日を自動検出
        race_id: 指定レースID（12桁）。指定時はそのレースのみ取得
        setup: True の場合は全期間を対象とする（初回バックフィル用）。
               False の場合は直近 7 日間のみ対象とする（日次更新用）。
        force: True（既定）の場合は既取得分も含めて再取得し上書きする。
               False にすると未取得分のみ対象とする（``--no-force``）。
        vpn_rotate_interval: VPN サーバーをローテーションするラウンド間隔。
                             0 以下の場合はローテーションしない。

    Returns:
        終了コード（0: 成功, 1: 失敗）
    """
    add_log_file_handler(log_file)
    mode_parts = ["setup（全期間）" if setup else "daily（直近7日）"]
    if force:
        mode_parts.append("force（強制上書き）")
    mode = ", ".join(mode_parts)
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
            force,
            vpn_rotate_interval,
        )
    )


def main() -> int:
    """CLIエントリーポイント.

    環境変数から設定を読み取り、スクレイピングを実行する。
    Dockerコンテナ内での ``python -m jvstable.cli.scrape`` 向け。
    """
    source = os.environ.get("SCRAPE_SOURCE", "all")
    rate_limit_sec = float(os.environ.get("SCRAPE_RATE_LIMIT_SEC", "2"))
    log_file = os.environ.get("SCRAPE_LOG_FILE", "logs/scrape.log")
    skip_vpn = os.environ.get("SCRAPE_SKIP_VPN", "").lower() in ("1", "true", "yes")
    setup = os.environ.get("SCRAPE_SETUP", "").lower() in ("1", "true", "yes")
    # force はデフォルト有効。SCRAPE_NO_FORCE=1 で無効化（未取得分のみ対象）
    force = os.environ.get("SCRAPE_NO_FORCE", "").lower() not in ("1", "true", "yes")
    vpn_rotate_interval = int(os.environ.get("SCRAPE_VPN_ROTATE_INTERVAL", "20"))

    return scrape(
        source=source,
        rate_limit_sec=rate_limit_sec,
        log_file=log_file,
        skip_vpn=skip_vpn,
        setup=setup,
        force=force,
        vpn_rotate_interval=vpn_rotate_interval,
    )


if __name__ == "__main__":
    sys.exit(main())
