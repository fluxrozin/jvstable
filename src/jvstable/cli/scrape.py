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
    from jvstable.scraping.checkpoint import ScrapeCheckpoint
    from jvstable.scraping.sites.keibabook import (
        DanwaEntry,
        KeibabookScraper,
        TrainingEntry,
    )
    from jvstable.scraping.sites.netkeiba import (
        NetkeibaScraper,
        NkCommentEntry,
        NkTrainingEntry,
        RaceNameEntry,
    )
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


def _get_netkeiba_target_dates(
    start_date: str, end_date: str, *, force: bool = True
) -> list[date]:
    """netkeiba スクレイピング対象の日付を取得する.

    Args:
        start_date: 開始日（YYYY-MM-DD 形式）
        end_date: 終了日（YYYY-MM-DD 形式）
        force: True の場合は既取得分も含めて全日付を返す（強制上書き用）。
               False の場合は race_name_netkeiba が未設定の日付のみ返す。

    Returns:
        日付のリスト（降順 — 新しい日付から古い日付の順）
    """
    from sqlalchemy import text

    from jvstable.infra.database import create_engine_from_env

    engine = create_engine_from_env()

    null_filter = "" if force else "AND race_name_netkeiba IS NULL "

    query = (
        "SELECT DISTINCT race_date FROM races "
        "WHERE race_date BETWEEN :start_date AND :end_date "
        f"{null_filter}"
        "ORDER BY race_date DESC"
    )

    with engine.connect() as conn:
        rows = conn.execute(
            text(query), {"start_date": start_date, "end_date": end_date}
        ).fetchall()

    dates = [row[0] for row in rows]
    mode = "強制上書き" if force else "未取得のみ"
    logger.info(
        "race_name_netkeiba 対象日付（%s 〜 %s, %s）: %d 件",
        start_date,
        end_date,
        mode,
        len(dates),
    )
    return dates


def _get_netkeiba_targets(
    start_date: str, end_date: str, *, force: bool = True
) -> list[tuple[str, str]]:
    """netkeiba コメント・調教評価スクレイピング対象の (race_id, netkeiba_race_id) を取得する.

    v_race_external_ids ビュー経由で JRA 中央競馬のレースのみ返す。

    Args:
        start_date: 開始日（YYYY-MM-DD 形式）
        end_date: 終了日（YYYY-MM-DD 形式）
        force: True の場合は全レースを対象とする（強制上書き用）。
               False の場合は nk_stable_comment が未設定のレースのみ返す。

    Returns:
        (race_id, netkeiba_race_id) のタプルリスト（降順）
    """
    from sqlalchemy import text

    from jvstable.infra.database import create_engine_from_env

    engine = create_engine_from_env()

    params = {"start_date": start_date, "end_date": end_date}

    if force:
        query = (
            "SELECT v.race_id, v.netkeiba_race_id "
            "FROM v_race_external_ids v "
            "WHERE v.race_date BETWEEN :start_date AND :end_date "
            "ORDER BY v.race_id DESC"
        )
    else:
        query = (
            "SELECT v.race_id, v.netkeiba_race_id "
            "FROM v_race_external_ids v "
            "JOIN race_entries re ON re.race_id = v.race_id "
            "LEFT JOIN race_entries_extra ex "
            "  ON ex.race_id = v.race_id AND ex.horse_number = re.horse_number "
            "WHERE v.race_date BETWEEN :start_date AND :end_date "
            "GROUP BY v.race_id, v.netkeiba_race_id "
            "HAVING COUNT(DISTINCT re.horse_number) "
            "     > COUNT(DISTINCT CASE WHEN ex.nk_stable_comment IS NOT NULL "
            "                            THEN ex.horse_number END) "
            "ORDER BY v.race_id DESC"
        )

    with engine.connect() as conn:
        rows = conn.execute(text(query), params).fetchall()

    targets = [(row[0], row[1]) for row in rows]
    mode = "強制上書き" if force else "未取得のみ"
    logger.info(
        "netkeiba コメント・調教対象 race_id（%s 〜 %s, %s）: %d 件",
        start_date,
        end_date,
        mode,
        len(targets),
    )
    return targets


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
                    "   kb_discourse_evaluation,"
                    "   kb_stable_comment_source, kb_stable_comment) "
                    "VALUES "
                    "  (:race_id, :horse_number,"
                    "   (SELECT race_date FROM races WHERE race_id = :race_id),"
                    "   :kb_discourse_evaluation,"
                    "   :kb_stable_comment_source, :kb_stable_comment) "
                    "ON CONFLICT (race_id, horse_number, race_date) DO UPDATE SET "
                    "  kb_discourse_evaluation = EXCLUDED.kb_discourse_evaluation,"
                    "  kb_stable_comment_source = EXCLUDED.kb_stable_comment_source,"
                    "  kb_stable_comment = EXCLUDED.kb_stable_comment"
                ),
                {
                    "race_id": entry.race_id,
                    "horse_number": entry.horse_number,
                    "kb_discourse_evaluation": entry.kb_discourse_evaluation,
                    "kb_stable_comment_source": entry.kb_stable_comment_source,
                    "kb_stable_comment": entry.kb_stable_comment,
                },
            )
            upserted += result.rowcount

    logger.info("race_entries_extra を %d / %d 件更新", upserted, len(entries))
    return upserted


def _save_training_to_db(entries: list[TrainingEntry]) -> int:
    """スクレイピングした調教データを race_entries_extra テーブルに保存する.

    UPSERT で (race_id, horse_number, race_date) の一意制約に基づき挿入または更新する。
    既に談話データがある場合は kb_training_brief / kb_training_analysis のみ更新する。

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
                    "   kb_training_brief, kb_training_analysis) "
                    "VALUES "
                    "  (:race_id, :horse_number,"
                    "   (SELECT race_date FROM races WHERE race_id = :race_id),"
                    "   :kb_training_brief, :kb_training_analysis) "
                    "ON CONFLICT (race_id, horse_number, race_date) DO UPDATE SET "
                    "  kb_training_brief = EXCLUDED.kb_training_brief,"
                    "  kb_training_analysis = EXCLUDED.kb_training_analysis"
                ),
                {
                    "race_id": entry.race_id,
                    "horse_number": entry.horse_number,
                    "kb_training_brief": entry.kb_training_brief,
                    "kb_training_analysis": entry.kb_training_analysis,
                },
            )
            upserted += result.rowcount

    logger.info("調教データを %d / %d 件更新", upserted, len(entries))
    return upserted


def _save_nk_comments_to_db(entries: list[NkCommentEntry]) -> int:
    """netkeiba 厩舎コメントを race_entries_extra テーブルに保存する.

    UPSERT で (race_id, horse_number, race_date) の一意制約に基づき挿入または更新する。
    既に競馬ブックデータがある場合は nk_stable_comment / nk_stable_comment_extracted /
    nk_stable_evaluation のみ更新する。

    Args:
        entries: NkCommentEntry のリスト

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
                    "   nk_stable_comment, nk_stable_comment_extracted,"
                    "   nk_stable_evaluation) "
                    "VALUES "
                    "  (:race_id, :horse_number,"
                    "   (SELECT race_date FROM races WHERE race_id = :race_id),"
                    "   :nk_stable_comment, :nk_stable_comment_extracted,"
                    "   :nk_stable_evaluation) "
                    "ON CONFLICT (race_id, horse_number, race_date) DO UPDATE SET "
                    "  nk_stable_comment = EXCLUDED.nk_stable_comment,"
                    "  nk_stable_comment_extracted = EXCLUDED.nk_stable_comment_extracted,"
                    "  nk_stable_evaluation = EXCLUDED.nk_stable_evaluation"
                ),
                {
                    "race_id": entry.race_id,
                    "horse_number": entry.horse_number,
                    "nk_stable_comment": entry.nk_stable_comment,
                    "nk_stable_comment_extracted": entry.nk_stable_comment_extracted,
                    "nk_stable_evaluation": entry.nk_stable_evaluation,
                },
            )
            upserted += result.rowcount

    logger.info("netkeiba コメントを %d / %d 件更新", upserted, len(entries))
    return upserted


def _save_nk_training_to_db(entries: list[NkTrainingEntry]) -> int:
    """netkeiba 調教評価を race_entries_extra テーブルに保存する.

    UPSERT で (race_id, horse_number, race_date) の一意制約に基づき挿入または更新する。
    既にデータがある場合は nk_training_brief / nk_training_evaluation のみ更新する。

    Args:
        entries: NkTrainingEntry のリスト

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
                    "   nk_training_brief, nk_training_evaluation) "
                    "VALUES "
                    "  (:race_id, :horse_number,"
                    "   (SELECT race_date FROM races WHERE race_id = :race_id),"
                    "   :nk_training_brief, :nk_training_evaluation) "
                    "ON CONFLICT (race_id, horse_number, race_date) DO UPDATE SET "
                    "  nk_training_brief = EXCLUDED.nk_training_brief,"
                    "  nk_training_evaluation = EXCLUDED.nk_training_evaluation"
                ),
                {
                    "race_id": entry.race_id,
                    "horse_number": entry.horse_number,
                    "nk_training_brief": entry.nk_training_brief,
                    "nk_training_evaluation": entry.nk_training_evaluation,
                },
            )
            upserted += result.rowcount

    logger.info("netkeiba 調教評価を %d / %d 件更新", upserted, len(entries))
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


def _flush_checkpoint_to_db(checkpoint: ScrapeCheckpoint) -> None:
    """チェックポイント JSONL を DB に書き込み、成功時にファイルを削除する.

    すべての ``_save_*_to_db`` 関数は UPSERT ベースであるため、
    重複呼び出しでもデータの整合性は保たれる。

    Args:
        checkpoint: ScrapeCheckpoint インスタンス

    Raises:
        Exception: DB 書き込み中にエラーが発生した場合。
                   ファイルは削除されず次回フラッシュで再試行可能である。
    """
    if not checkpoint.has_data():
        return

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

    nk_comment_entries = checkpoint.load_nk_comments()
    if nk_comment_entries:
        _save_nk_comments_to_db(nk_comment_entries)

    nk_training_entries = checkpoint.load_nk_training()
    if nk_training_entries:
        _save_nk_training_to_db(nk_training_entries)

    checkpoint.cleanup()
    logger.info("DB フラッシュ完了（チェックポイント削除済み）")


def _get_keibabook_targets(
    start_date: str, end_date: str, *, force: bool = True
) -> list[tuple[str, str]]:
    """競馬ブックスクレイピング対象の (race_id, keibabook_race_id) を取得する.

    v_race_external_ids ビュー経由で JRA 中央競馬のレースのみ返す。

    Args:
        start_date: 開始日（YYYY-MM-DD 形式）
        end_date: 終了日（YYYY-MM-DD 形式）
        force: True の場合は全レースを対象とする（強制上書き用）。
               False の場合は談話が不完全なレースのみ返す。

    Returns:
        (race_id, keibabook_race_id) のタプルリスト（降順）
    """
    from sqlalchemy import text

    from jvstable.infra.database import create_engine_from_env

    engine = create_engine_from_env()

    params = {"start_date": start_date, "end_date": end_date}

    if force:
        query = (
            "SELECT v.race_id, v.keibabook_race_id "
            "FROM v_race_external_ids v "
            "WHERE v.race_date BETWEEN :start_date AND :end_date "
            "ORDER BY v.race_id DESC"
        )
    else:
        query = (
            "SELECT r.race_id, v.keibabook_race_id "
            "FROM races r "
            "JOIN v_race_external_ids v ON v.race_id = r.race_id "
            "JOIN race_entries re ON re.race_id = r.race_id "
            "LEFT JOIN race_entries_extra ex ON ex.race_id = r.race_id "
            "WHERE v.race_date BETWEEN :start_date AND :end_date "
            "GROUP BY r.race_id, v.keibabook_race_id "
            "HAVING COUNT(DISTINCT re.horse_number) "
            "     > COUNT(DISTINCT ex.horse_number) "
            "ORDER BY r.race_id DESC"
        )

    with engine.connect() as conn:
        rows = conn.execute(text(query), params).fetchall()

    targets = [(row[0], row[1]) for row in rows]
    mode = "強制上書き" if force else "未取得のみ"
    logger.info(
        "競馬ブック対象 race_id（%s 〜 %s, %s）: %d 件",
        start_date,
        end_date,
        mode,
        len(targets),
    )
    return targets


async def _collect_keibabook_danwa(
    scraper: KeibabookScraper,
    targets: list[tuple[str, str]],
) -> list[DanwaEntry]:
    """指定レース ID リストの談話を競馬ブックからスクレイピングし収集する.

    DB への保存は行わず、収集した全エントリーを返す。
    保存は呼び出し元の定期フラッシュで行う。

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


def _get_nishida_targets(
    start_date: str, end_date: str, *, force: bool = True
) -> list[tuple[str, str]]:
    """西田式スピード指数スクレイピング対象の (race_id, nishida_race_id) を取得する.

    v_race_external_ids ビュー経由で JRA 中央競馬のレースのみ返す。

    Args:
        start_date: 開始日（YYYY-MM-DD 形式）
        end_date: 終了日（YYYY-MM-DD 形式）
        force: True の場合は全レースを対象とする（強制上書き用）。
               False の場合はスピード指数が未取得のレースのみ返す。

    Returns:
        (race_id, nishida_race_id) のタプルリスト（降順）
    """
    from sqlalchemy import text

    from jvstable.infra.database import create_engine_from_env

    engine = create_engine_from_env()

    params = {"start_date": start_date, "end_date": end_date}

    if force:
        query = (
            "SELECT v.race_id, v.nishida_race_id "
            "FROM v_race_external_ids v "
            "WHERE v.race_date BETWEEN :start_date AND :end_date "
            "ORDER BY v.race_id DESC"
        )
    else:
        query = (
            "SELECT DISTINCT v.race_id, v.nishida_race_id "
            "FROM v_race_external_ids v "
            "JOIN race_entries re ON re.race_id = v.race_id "
            "WHERE re.post_speed_figure_nishida IS NULL "
            "  AND v.race_date BETWEEN :start_date AND :end_date "
            "ORDER BY v.race_id DESC"
        )

    with engine.connect() as conn:
        rows = conn.execute(text(query), params).fetchall()

    targets = [(row[0], row[1]) for row in rows]
    mode = "強制上書き" if force else "未取得のみ"
    logger.info(
        "スピード指数対象 race_id（%s 〜 %s, %s）: %d 件",
        start_date,
        end_date,
        mode,
        len(targets),
    )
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


async def _collect_netkeiba_comments(
    scraper: NetkeibaScraper,
    targets: list[tuple[str, str]],
) -> list[NkCommentEntry]:
    """指定レース ID リストの厩舎コメントを netkeiba からスクレイピングし収集する.

    DB への保存は行わず、収集した全エントリーを返す。

    Args:
        scraper: ログイン済みの NetkeibaScraper
        targets: (race_id, netkeiba_race_id) のタプルリスト

    Returns:
        収集した厩舎コメントエントリーのリスト
    """
    all_entries: list[NkCommentEntry] = []

    for race_id, nk_race_id in targets:
        try:
            entries = await scraper.scrape_comments(race_id, nk_race_id)
            if entries:
                all_entries.extend(entries)
        except Exception:
            logger.exception(
                "厩舎コメント取得に失敗: race_id=%s, netkeiba_race_id=%s",
                race_id,
                nk_race_id,
            )
            continue

    logger.info("netkeiba 厩舎コメントスクレイピング完了: %d 件収集", len(all_entries))
    return all_entries


async def _collect_netkeiba_training(
    scraper: NetkeibaScraper,
    targets: list[tuple[str, str]],
) -> list[NkTrainingEntry]:
    """指定レース ID リストの調教評価を netkeiba からスクレイピングし収集する.

    DB への保存は行わず、収集した全エントリーを返す。

    Args:
        scraper: ログイン済みの NetkeibaScraper
        targets: (race_id, netkeiba_race_id) のタプルリスト

    Returns:
        収集した調教評価エントリーのリスト
    """
    all_entries: list[NkTrainingEntry] = []

    for race_id, nk_race_id in targets:
        try:
            entries = await scraper.scrape_training(race_id, nk_race_id)
            if entries:
                all_entries.extend(entries)
        except Exception:
            logger.exception(
                "調教評価取得に失敗: race_id=%s, netkeiba_race_id=%s",
                race_id,
                nk_race_id,
            )
            continue

    logger.info("netkeiba 調教評価スクレイピング完了: %d 件収集", len(all_entries))
    return all_entries


async def _collect_netkeiba_race_names(
    scraper: NetkeibaScraper,
    dates: list[date],
) -> list[RaceNameEntry]:
    """指定日付リストのレース名を netkeiba からスクレイピングし収集する.

    DB への保存は行わず、収集した全エントリーを返す。
    保存は呼び出し元の定期フラッシュで行う。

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
    headless: bool,
    session_dir: str | None,
    start_date: str,
    end_date: str,
    force: bool,
    vpn_rotate_interval: int,
) -> int:
    """スクレイピングを非同期で実行する.

    処理フロー:

    0. **自動リカバリ** — JSONL チェックポイントが残っていれば前回中断と判断し、
       残データを DB にフラッシュしてから ``force=False`` に自動切替する。
    1. **対象取得** — DB から未取得の日付・レース ID を取得
    2. **ラウンドロビン + 定期フラッシュ** — 各サイトを少量ずつ巡回し、
       一定ラウンドごとに VPN 切断 → DB 書き込み → VPN 再接続のサイクルを行う。
       これにより長時間実行時のデータロスリスクを低減する。
    3. **最終フラッシュ** — ループ終了後、残りの JSONL を DB に書き込む

    VPN 使用時は定期フラッシュのタイミングで VPN サーバーもローテーションする。
    ``skip_vpn=True`` の場合は VPN 操作なしで DB フラッシュのみ行う。

    サイトごとに専用の BrowserManager を作成し、
    User-Agent・viewport をサイト種別（PC/モバイル）に合わせて最適化する。

    Args:
        source: スクレイピング対象
        rate_limit_sec: リクエスト間の待機秒数
        skip_vpn: VPN接続をスキップする
        headless: ヘッドレスモードで起動するか
        session_dir: セッション保存先ディレクトリ
        start_date: 開始日（YYYY-MM-DD 形式）
        end_date: 終了日（YYYY-MM-DD 形式）
        force: True の場合は既取得分も含めて再取得し上書きする。
               False にすると未取得分のみ対象とする。
        vpn_rotate_interval: VPN ローテーション（= DB フラッシュ）のラウンド間隔。
                             0 以下の場合はローテーションもフラッシュもしない。

    Returns:
        終了コード（0: 成功, 1: 失敗）
    """
    # ==================================================================
    # Step 0: 前回中断データの自動リカバリ
    #
    # JSONL チェックポイントが残っている場合、前回の実行が中断した
    # と判断する。残データを先に DB にフラッシュし、force を False に
    # 切り替えて DB 確定済みの再スクレイピングを回避する。
    # ==================================================================
    from jvstable.scraping.checkpoint import ScrapeCheckpoint

    checkpoint = ScrapeCheckpoint()

    if checkpoint.has_data():
        logger.info(
            "前回の未保存データを検出 — DB にフラッシュし、未取得分のみモードに切替"
        )
        try:
            _flush_checkpoint_to_db(checkpoint)
        except Exception:
            logger.exception(
                "起動時フラッシュに失敗 — JSONL を保持しスクレイピングを継続"
            )
        if force:
            force = False
            logger.info("force=False に自動切替（DB 確定済み分の再取得を回避）")

    # ==================================================================
    # Step 1: 対象取得（DB 読み取り）
    # ==================================================================
    netkeiba_dates: list[date] = []
    netkeiba_targets: list[tuple[str, str]] = []  # (race_id, netkeiba_race_id)
    keibabook_targets: list[tuple[str, str]] = []  # (race_id, keibabook_race_id)
    nishida_targets: list[tuple[str, str]] = []  # (race_id, nishida_race_id)

    if source in ("all", "netkeiba"):
        netkeiba_dates = _get_netkeiba_target_dates(start_date, end_date, force=force)
        if not netkeiba_dates:
            logger.info("race_name_netkeiba の補完対象なし")

        netkeiba_targets = _get_netkeiba_targets(start_date, end_date, force=force)
        if not netkeiba_targets:
            logger.info("netkeiba コメント・調教の補完対象なし")

    if source in ("all", "keibabook"):
        keibabook_targets = _get_keibabook_targets(start_date, end_date, force=force)
        if not keibabook_targets:
            logger.info("競馬ブックの補完対象なし")

    if source in ("all", "nishida"):
        nishida_targets = _get_nishida_targets(start_date, end_date, force=force)
        if not nishida_targets:
            logger.info("スピード指数の補完対象なし")

    # スクレイピング対象がない場合は早期終了
    if (
        not netkeiba_dates
        and not netkeiba_targets
        and not keibabook_targets
        and not nishida_targets
    ):
        logger.info("スクレイピング対象なし — 終了")
        return 0

    # ==================================================================
    # Step 2: ラウンドロビン + 定期フラッシュ
    #
    # 各サイトを少量ずつ巡回しながら JSONL に書き出す。
    # flush_interval ラウンドごとに VPN 切断 → DB 書き込み → VPN 再接続
    # のサイクルを実行し、中間データを DB に確定させる。
    #
    # 1 ラウンドあたりの処理量:
    #   - netkeiba: 1 日分（1 ページ → 複数レース名）
    #   - keibabook: 1 レース分（談話 + 調教 = 2 ページ）
    #   - nishida: 1 レース分（1 ページ）
    # ==================================================================
    from contextlib import AsyncExitStack

    from jvstable.scraping.browser import BrowserManager
    from jvstable.scraping.sites import (
        KeibabookScraper,
        NetkeibaScraper,
        NishidaScraper,
    )

    # checkpoint は Step 0 で生成済み
    vpn = None
    flush_interval = (
        vpn_rotate_interval  # DB フラッシュ間隔（VPN ローテーション間隔と同一）
    )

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
        parts.append(f"netkeiba レース名={len(netkeiba_dates)}日")
    if netkeiba_targets:
        parts.append(f"netkeiba コメント・調教={len(netkeiba_targets)}レース")
    if keibabook_targets:
        parts.append(f"keibabook={len(keibabook_targets)}レース")
    if nishida_targets:
        parts.append(f"nishida={len(nishida_targets)}レース")
    if flush_interval > 0:
        if vpn is not None:
            parts.append(f"VPNローテーション+DBフラッシュ={flush_interval}ラウンド毎")
        else:
            parts.append(f"DBフラッシュ={flush_interval}ラウンド毎")
    logger.info("スクレイピング開始（ラウンドロビン）: %s", ", ".join(parts))

    try:
        async with AsyncExitStack() as stack:
            # --- 必要なブラウザ・スクレイパーをすべて起動 ---
            netkeiba_scraper: NetkeibaScraper | None = None
            keibabook_scraper: KeibabookScraper | None = None
            nishida_scraper: NishidaScraper | None = None

            if netkeiba_dates or netkeiba_targets:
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
                else:
                    logger.warning("netkeibaログインに失敗（スキップ）")
                    netkeiba_scraper = None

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
            # ni=レース名, nci=コメント・調教, ki=競馬ブック, si=西田
            ni, nci, ki, si = 0, 0, 0, 0
            round_num = 0
            total_rounds = max(
                len(netkeiba_dates) if netkeiba_scraper else 0,
                len(netkeiba_targets) if netkeiba_scraper else 0,
                len(keibabook_targets) if keibabook_scraper else 0,
                len(nishida_targets) if nishida_scraper else 0,
            )

            while True:
                progress = False
                round_num += 1

                # netkeiba レース名: 1 日分
                if netkeiba_scraper is not None and ni < len(netkeiba_dates):
                    chunk = netkeiba_dates[ni : ni + 1]
                    entries = await _collect_netkeiba_race_names(
                        netkeiba_scraper, chunk
                    )
                    checkpoint.append_race_names(entries)
                    ni += 1
                    progress = True

                # netkeiba コメント・調教: 1 レース分
                if netkeiba_scraper is not None and nci < len(netkeiba_targets):
                    chunk = netkeiba_targets[nci : nci + 1]
                    c = await _collect_netkeiba_comments(netkeiba_scraper, chunk)
                    checkpoint.append_nk_comments(c)
                    t = await _collect_netkeiba_training(netkeiba_scraper, chunk)
                    checkpoint.append_nk_training(t)
                    nci += 1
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
                        "(netkeiba名=%d/%d, netkeiba コメ・調=%d/%d, "
                        "keibabook=%d/%d, nishida=%d/%d) "
                        "[JSONL: %s]",
                        round_num,
                        total_rounds,
                        ni,
                        len(netkeiba_dates) if netkeiba_scraper else 0,
                        nci,
                        len(netkeiba_targets) if netkeiba_scraper else 0,
                        ki,
                        len(keibabook_targets) if keibabook_scraper else 0,
                        si,
                        len(nishida_targets) if nishida_scraper else 0,
                        counts_str or "0",
                    )

                # --- 定期フラッシュ: DB 中間書き込み ---
                if flush_interval > 0 and round_num % flush_interval == 0:
                    if vpn is not None:
                        logger.info(
                            "定期フラッシュ: VPN 切断 → DB 書き込み"
                            " → VPN 再接続（%d ラウンド経過）",
                            round_num,
                        )
                        vpn.disconnect()

                        try:
                            _flush_checkpoint_to_db(checkpoint)
                        except Exception:
                            logger.exception(
                                "DB 中間書き込みに失敗 — "
                                "JSONL を保持しスクレイピングを継続"
                            )

                        new_status = vpn.connect()
                        if new_status.connected:
                            logger.info(
                                "VPN 再接続完了: server=%s, ip=%s",
                                new_status.server,
                                new_status.ip,
                            )
                        else:
                            logger.warning(
                                "VPN 再接続に失敗 — "
                                "スクレイピングを中断し最終フラッシュへ進む"
                            )
                            break
                    else:
                        logger.info(
                            "定期フラッシュ: DB 中間書き込み（%d ラウンド経過）",
                            round_num,
                        )
                        try:
                            _flush_checkpoint_to_db(checkpoint)
                        except Exception:
                            logger.exception(
                                "DB 中間書き込みに失敗 — "
                                "JSONL を保持しスクレイピングを継続"
                            )

    except Exception as e:
        logger.exception("スクレイピング中にエラー: %s", e)
        # スクレイピング途中で失敗しても、JSONL 書き込み済みデータは
        # 最終フラッシュで DB に保存する

    finally:
        # NordVPN切断
        if vpn is not None:
            vpn.disconnect()

    # ==================================================================
    # Step 3: 最終フラッシュ
    #
    # ループ終了後、JSONL に残っているデータを DB に書き込む。
    # 定期フラッシュで書き込み済みの場合はデータが空のため no-op となる。
    # ==================================================================
    try:
        _flush_checkpoint_to_db(checkpoint)
    except Exception as e:
        logger.exception("最終 DB 書き込み中にエラー: %s", e)
        logger.info(
            "チェックポイントファイルを保持: %s（手動リカバリ用）",
            checkpoint.base_dir,
        )
        return 1

    logger.info("スクレイピング完了")
    return 0


def scrape(
    source: str = "all",
    start_date: str | None = None,
    end_date: str | None = None,
    no_force: bool = False,
    skip_vpn: bool = False,
    log_file: str | None = None,
    headless: bool = True,
) -> int:
    """スクレイピングを実行する.

    Args:
        source: スクレイピング対象（all, netkeiba, keibabook, nishida）
        start_date: 開始日（YYYY-MM-DD 形式）。省略時は実行日の3日前
        end_date: 終了日（YYYY-MM-DD 形式）。省略時は実行日の3日後
        no_force: True の場合は未取得分のみ対象とする。
                  False（既定）の場合は既取得分も含めて強制上書きする。
        skip_vpn: True の場合は VPN 接続をスキップする。
                  CLI 引数（--skip-vpn）または環境変数（SCRAPE_SKIP_VPN）で有効化する。
        log_file: ログ出力先ファイルパス
        headless: ヘッドレスモードで起動するか（False でブラウザ表示）

    Returns:
        終了コード（0: 成功, 1: 失敗）
    """
    from datetime import timedelta

    add_log_file_handler(log_file)
    rate_limit_sec = float(os.environ.get("SCRAPE_RATE_LIMIT_SEC", "2"))
    vpn_rotate_interval = int(os.environ.get("SCRAPE_VPN_ROTATE_INTERVAL", "20"))
    # CLI 引数（--skip-vpn）が True なら優先、そうでなければ環境変数を参照
    if not skip_vpn:
        skip_vpn = os.environ.get("SCRAPE_SKIP_VPN", "").lower() in (
            "1",
            "true",
            "yes",
        )
    session_dir = os.environ.get("BROWSER_STORAGE_STATE_DIR")

    today = date.today()
    resolved_start = start_date or (today - timedelta(days=3)).isoformat()
    resolved_end = end_date or (today + timedelta(days=3)).isoformat()
    force = not no_force

    mode_parts = [f"{resolved_start} 〜 {resolved_end}"]
    if force:
        mode_parts.append("force（強制上書き）")
    mode = ", ".join(mode_parts)
    logger.info(
        "スクレイピング開始: source=%s, mode=%s, rate_limit=%ss, headless=%s",
        source,
        mode,
        rate_limit_sec,
        headless,
    )

    return asyncio.run(
        _run_scraping(
            source,
            rate_limit_sec,
            skip_vpn,
            headless,
            session_dir,
            resolved_start,
            resolved_end,
            force,
            vpn_rotate_interval,
        )
    )


def main() -> int:
    """CLIエントリーポイント.

    環境変数から設定を読み取り、スクレイピングを実行する。
    Dockerコンテナ内での ``python -m jvstable.cli.scrape`` 向け。
    """
    return scrape(
        source=os.environ.get("SCRAPE_SOURCE", "all"),
        start_date=os.environ.get("SCRAPE_START_DATE"),
        end_date=os.environ.get("SCRAPE_END_DATE"),
        no_force=os.environ.get("SCRAPE_NO_FORCE", "").lower() in ("1", "true", "yes"),
        log_file=os.environ.get("SCRAPE_LOG_FILE", "logs/scrape.log"),
    )


if __name__ == "__main__":
    sys.exit(main())
