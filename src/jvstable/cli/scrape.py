"""スクレイピングCLIコマンド.

Dockerコンテナまたはローカル環境で実行可能。
ローカル開発時は ``--skip-vpn --no-headless`` で目視確認しながら作業できる。
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
import time
import uuid
from collections import defaultdict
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
_FETCH_CUMULATIVE_COUNTS: dict[str, int] = defaultdict(int)
_FETCH_STATUS_COUNTS_BY_SITE: dict[str, dict[str, int]] = defaultdict(
    lambda: defaultdict(int)
)
_FETCH_STATUS_COUNTS_BY_CATEGORY: dict[str, dict[str, int]] = defaultdict(
    lambda: defaultdict(int)
)
_CURRENT_RUN_ID: str = ""


def _create_run_id() -> str:
    """スクレイピング実行単位の ID を生成する."""
    timestamp = time.strftime("%Y%m%d%H%M%S")
    return f"{timestamp}-{uuid.uuid4().hex[:8]}"


def _reset_fetch_metrics(run_id: str) -> None:
    """fetch ログ向けの累計メトリクスを初期化する."""
    global _CURRENT_RUN_ID
    _CURRENT_RUN_ID = run_id
    _FETCH_CUMULATIVE_COUNTS.clear()
    _FETCH_STATUS_COUNTS_BY_SITE.clear()
    _FETCH_STATUS_COUNTS_BY_CATEGORY.clear()


def _normalize_fetch_status(status: str) -> str:
    """fetch ステータスを集計用ラベルへ正規化する."""
    if status == "ok":
        return "ok"
    if status == "zero":
        return "zero"
    if status.startswith("error:"):
        return "error"
    return "other"


def _build_metrics_line(
    scope: str, name: str, counts: dict[str, int], stage: str
) -> str:
    """ログ出力用のメトリクス行を生成する."""
    ok = counts.get("ok", 0)
    zero = counts.get("zero", 0)
    error = counts.get("error", 0)
    other = counts.get("other", 0)
    total = ok + zero + error + other
    if total == 0:
        return (
            f"[metrics][{stage}] run_id={_CURRENT_RUN_ID} "
            f"scope={scope} name={name} total=0"
        )
    error_rate = error * 100.0 / total
    zero_rate = zero * 100.0 / total
    return (
        f"[metrics][{stage}] run_id={_CURRENT_RUN_ID} scope={scope} name={name} "
        f"ok={ok} zero={zero} error={error} other={other} total={total} "
        f"error_rate={error_rate:.2f}% zero_rate={zero_rate:.2f}%"
    )


def _log_fetch_metrics_summary(stage: str) -> None:
    """fetch 結果の集計サマリをログ出力する."""
    if not _FETCH_STATUS_COUNTS_BY_SITE and not _FETCH_STATUS_COUNTS_BY_CATEGORY:
        logger.info("[metrics][%s] run_id=%s no_fetch_data", stage, _CURRENT_RUN_ID)
        return
    for site in sorted(_FETCH_STATUS_COUNTS_BY_SITE):
        logger.info(
            _build_metrics_line(
                "site",
                site,
                _FETCH_STATUS_COUNTS_BY_SITE[site],
                stage,
            )
        )
    for category in sorted(_FETCH_STATUS_COUNTS_BY_CATEGORY):
        logger.info(
            _build_metrics_line(
                "category",
                category,
                _FETCH_STATUS_COUNTS_BY_CATEGORY[category],
                stage,
            )
        )


def _is_target_closed_error(exc: BaseException) -> bool:
    """Playwright の TargetClosed 系エラーか判定する."""
    message = str(exc)
    return (
        "Target page, context or browser has been closed" in message
        or "Connection closed while reading from the driver" in message
        or "Protocol error (Target.createTarget): Not supported" in message
    )


def _log_fetch_result(
    category: str,
    url: str,
    fetched_count: int,
    *,
    status: str,
    elapsed_ms: int,
) -> None:
    """fetch 単位の結果を記録する."""
    site = category.split("/", 1)[0]
    status_key = _normalize_fetch_status(status)
    if fetched_count > 0:
        _FETCH_CUMULATIVE_COUNTS[category] += fetched_count
    _FETCH_STATUS_COUNTS_BY_SITE[site][status_key] += 1
    _FETCH_STATUS_COUNTS_BY_CATEGORY[category][status_key] += 1
    cumulative = _FETCH_CUMULATIVE_COUNTS[category]
    logger.info(
        "[fetch][%s] run_id=%s status=%s url=%s fetched=%d件 累計=%d件 elapsed_ms=%d",
        category,
        _CURRENT_RUN_ID,
        status,
        url,
        fetched_count,
        cumulative,
        elapsed_ms,
    )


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

    try:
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
    finally:
        engine.dispose()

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

    try:
        with engine.connect() as conn:
            rows = conn.execute(
                text(query), {"start_date": start_date, "end_date": end_date}
            ).fetchall()
    finally:
        engine.dispose()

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

    try:
        with engine.connect() as conn:
            rows = conn.execute(text(query), params).fetchall()
    finally:
        engine.dispose()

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

    try:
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
    finally:
        engine.dispose()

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

    try:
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
    finally:
        engine.dispose()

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

    try:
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
    finally:
        engine.dispose()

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

    try:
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
    finally:
        engine.dispose()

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

    try:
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
    finally:
        engine.dispose()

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
               False の場合は談話・調教の必須4項目が未取得の馬を含む
               レースのみ返す。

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
            "SELECT v.race_id, v.keibabook_race_id "
            "FROM v_race_external_ids v "
            "JOIN race_entries re ON re.race_id = v.race_id "
            "LEFT JOIN race_entries_extra ex "
            "  ON ex.race_id = re.race_id AND ex.horse_number = re.horse_number "
            "WHERE v.race_date BETWEEN :start_date AND :end_date "
            "GROUP BY v.race_id, v.keibabook_race_id "
            "HAVING COUNT(DISTINCT re.horse_number) "
            "     > COUNT(DISTINCT CASE "
            "                    WHEN ex.kb_discourse_evaluation IS NOT NULL "
            "                     AND ex.kb_stable_comment IS NOT NULL "
            "                     AND ex.kb_training_brief IS NOT NULL "
            "                     AND ex.kb_training_analysis IS NOT NULL "
            "                    THEN re.horse_number END) "
            "ORDER BY v.race_id DESC"
        )

    try:
        with engine.connect() as conn:
            rows = conn.execute(text(query), params).fetchall()
    finally:
        engine.dispose()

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
    *,
    max_concurrent: int = 1,
) -> list[DanwaEntry]:
    """指定レース ID リストの談話を競馬ブックからスクレイピングし収集する.

    DB への保存は行わず、収集した全エントリーを返す。
    保存は呼び出し元の定期フラッシュで行う。

    Args:
        scraper: ログイン済みの KeibabookScraper
        targets: (race_id, keibabook_race_id) のタプルリスト
        max_concurrent: 同時スクレイピング数

    Returns:
        収集した談話エントリーのリスト
    """
    from jvstable.scraping.sites.keibabook import KEIBABOOK_DANWA_URL

    sem = asyncio.Semaphore(max_concurrent)

    async def _scrape_one(race_id: str, kb_race_id: str) -> list[DanwaEntry]:
        async with sem:
            page = await scraper.browser.new_page(stealth=True)
            url = KEIBABOOK_DANWA_URL.format(kb_race_id=kb_race_id)
            started = time.perf_counter()
            try:
                entries = await scraper.scrape_danwa(race_id, kb_race_id, page=page)
                count = len(entries or [])
                elapsed_ms = int((time.perf_counter() - started) * 1000)
                _log_fetch_result(
                    "keibabook/danwa",
                    url,
                    count,
                    status="ok" if count > 0 else "zero",
                    elapsed_ms=elapsed_ms,
                )
                return entries or []
            except Exception as e:
                if _is_target_closed_error(e):
                    raise
                elapsed_ms = int((time.perf_counter() - started) * 1000)
                _log_fetch_result(
                    "keibabook/danwa",
                    url,
                    0,
                    status=f"error:{type(e).__name__}",
                    elapsed_ms=elapsed_ms,
                )
                logger.exception(
                    "談話取得に失敗: race_id=%s, keibabook_race_id=%s, url=%s",
                    race_id,
                    kb_race_id,
                    url,
                )
                return []
            finally:
                await page.close()

    results = await asyncio.gather(*[_scrape_one(r, k) for r, k in targets])
    all_entries = [e for entries in results for e in entries]

    logger.debug("談話スクレイピング完了: %d 件収集", len(all_entries))
    return all_entries


async def _collect_keibabook_training(
    scraper: KeibabookScraper,
    targets: list[tuple[str, str]],
    *,
    max_concurrent: int = 1,
) -> list[TrainingEntry]:
    """指定レース ID リストの調教データを競馬ブックからスクレイピングし収集する.

    DB への保存は行わず、収集した全エントリーを返す。

    Args:
        scraper: ログイン済みの KeibabookScraper
        targets: (race_id, keibabook_race_id) のタプルリスト
        max_concurrent: 同時スクレイピング数

    Returns:
        収集した調教エントリーのリスト
    """
    from jvstable.scraping.sites.keibabook import KEIBABOOK_CYOKYO_URL

    sem = asyncio.Semaphore(max_concurrent)

    async def _scrape_one(race_id: str, kb_race_id: str) -> list[TrainingEntry]:
        async with sem:
            page = await scraper.browser.new_page(stealth=True)
            url = KEIBABOOK_CYOKYO_URL.format(kb_race_id=kb_race_id)
            started = time.perf_counter()
            try:
                entries = await scraper.scrape_training(race_id, kb_race_id, page=page)
                count = len(entries or [])
                elapsed_ms = int((time.perf_counter() - started) * 1000)
                _log_fetch_result(
                    "keibabook/training",
                    url,
                    count,
                    status="ok" if count > 0 else "zero",
                    elapsed_ms=elapsed_ms,
                )
                return entries or []
            except Exception as e:
                if _is_target_closed_error(e):
                    raise
                elapsed_ms = int((time.perf_counter() - started) * 1000)
                _log_fetch_result(
                    "keibabook/training",
                    url,
                    0,
                    status=f"error:{type(e).__name__}",
                    elapsed_ms=elapsed_ms,
                )
                logger.exception(
                    "調教取得に失敗: race_id=%s, keibabook_race_id=%s, url=%s",
                    race_id,
                    kb_race_id,
                    url,
                )
                return []
            finally:
                await page.close()

    results = await asyncio.gather(*[_scrape_one(r, k) for r, k in targets])
    all_entries = [e for entries in results for e in entries]

    logger.debug("調教スクレイピング完了: %d 件収集", len(all_entries))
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

    try:
        with engine.connect() as conn:
            rows = conn.execute(text(query), params).fetchall()
    finally:
        engine.dispose()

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
    *,
    max_concurrent: int = 1,
) -> list[SpeedFigureEntry]:
    """指定レース ID リストのスピード指数をスクレイピングし収集する.

    DB への保存は行わず、収集した全エントリーを返す。

    Args:
        scraper: NishidaScraper
        targets: (race_id, nishida_race_id) のタプルリスト
        max_concurrent: 同時スクレイピング数

    Returns:
        収集したスピード指数エントリーのリスト
    """
    from jvstable.scraping.sites.nishida import NISHIDA_RACE_URL

    sem = asyncio.Semaphore(max_concurrent)

    async def _scrape_one(race_id: str, nishida_id: str) -> list[SpeedFigureEntry]:
        async with sem:
            page = await scraper.browser.new_page(stealth=True)
            url = NISHIDA_RACE_URL.format(nishida_race_id=nishida_id)
            started = time.perf_counter()
            try:
                entries = await scraper.scrape_speed_figure(
                    race_id, nishida_id, page=page
                )
                count = len(entries or [])
                elapsed_ms = int((time.perf_counter() - started) * 1000)
                _log_fetch_result(
                    "nishida/speed",
                    url,
                    count,
                    status="ok" if count > 0 else "zero",
                    elapsed_ms=elapsed_ms,
                )
                return entries or []
            except Exception as e:
                if _is_target_closed_error(e):
                    raise
                elapsed_ms = int((time.perf_counter() - started) * 1000)
                _log_fetch_result(
                    "nishida/speed",
                    url,
                    0,
                    status=f"error:{type(e).__name__}",
                    elapsed_ms=elapsed_ms,
                )
                logger.exception(
                    "スピード指数取得に失敗: race_id=%s, nishida_race_id=%s, url=%s",
                    race_id,
                    nishida_id,
                    url,
                )
                return []
            finally:
                await page.close()

    results = await asyncio.gather(*[_scrape_one(r, n) for r, n in targets])
    all_entries = [e for entries in results for e in entries]

    logger.debug("スピード指数スクレイピング完了: %d 件収集", len(all_entries))
    return all_entries


async def _collect_netkeiba_comments(
    scraper: NetkeibaScraper,
    targets: list[tuple[str, str]],
    *,
    max_concurrent: int = 1,
) -> list[NkCommentEntry]:
    """指定レース ID リストの厩舎コメントを netkeiba からスクレイピングし収集する.

    DB への保存は行わず、収集した全エントリーを返す。

    Args:
        scraper: ログイン済みの NetkeibaScraper
        targets: (race_id, netkeiba_race_id) のタプルリスト
        max_concurrent: 同時スクレイピング数

    Returns:
        収集した厩舎コメントエントリーのリスト
    """
    from jvstable.scraping.sites.netkeiba import NETKEIBA_COMMENT_URL

    sem = asyncio.Semaphore(max_concurrent)

    async def _scrape_one(race_id: str, nk_race_id: str) -> list[NkCommentEntry]:
        async with sem:
            page = await scraper.browser.new_page(stealth=True)
            url = NETKEIBA_COMMENT_URL.format(race_id=nk_race_id)
            started = time.perf_counter()
            try:
                entries = await scraper.scrape_comments(race_id, nk_race_id, page=page)
                count = len(entries or [])
                elapsed_ms = int((time.perf_counter() - started) * 1000)
                _log_fetch_result(
                    "netkeiba/comments",
                    url,
                    count,
                    status="ok" if count > 0 else "zero",
                    elapsed_ms=elapsed_ms,
                )
                return entries or []
            except Exception as e:
                if _is_target_closed_error(e):
                    raise
                elapsed_ms = int((time.perf_counter() - started) * 1000)
                _log_fetch_result(
                    "netkeiba/comments",
                    url,
                    0,
                    status=f"error:{type(e).__name__}",
                    elapsed_ms=elapsed_ms,
                )
                logger.exception(
                    "厩舎コメント取得に失敗: race_id=%s, netkeiba_race_id=%s, url=%s",
                    race_id,
                    nk_race_id,
                    url,
                )
                return []
            finally:
                await page.close()

    results = await asyncio.gather(*[_scrape_one(r, n) for r, n in targets])
    all_entries = [e for entries in results for e in entries]

    logger.debug("netkeiba 厩舎コメントスクレイピング完了: %d 件収集", len(all_entries))
    return all_entries


async def _collect_netkeiba_training(
    scraper: NetkeibaScraper,
    targets: list[tuple[str, str]],
    *,
    max_concurrent: int = 1,
) -> list[NkTrainingEntry]:
    """指定レース ID リストの調教評価を netkeiba からスクレイピングし収集する.

    DB への保存は行わず、収集した全エントリーを返す。

    Args:
        scraper: ログイン済みの NetkeibaScraper
        targets: (race_id, netkeiba_race_id) のタプルリスト
        max_concurrent: 同時スクレイピング数

    Returns:
        収集した調教評価エントリーのリスト
    """
    from jvstable.scraping.sites.netkeiba import NETKEIBA_OIKIRI_URL

    sem = asyncio.Semaphore(max_concurrent)

    async def _scrape_one(race_id: str, nk_race_id: str) -> list[NkTrainingEntry]:
        async with sem:
            page = await scraper.browser.new_page(stealth=True)
            url = NETKEIBA_OIKIRI_URL.format(race_id=nk_race_id)
            started = time.perf_counter()
            try:
                entries = await scraper.scrape_training(race_id, nk_race_id, page=page)
                count = len(entries or [])
                elapsed_ms = int((time.perf_counter() - started) * 1000)
                _log_fetch_result(
                    "netkeiba/training",
                    url,
                    count,
                    status="ok" if count > 0 else "zero",
                    elapsed_ms=elapsed_ms,
                )
                return entries or []
            except Exception as e:
                if _is_target_closed_error(e):
                    raise
                elapsed_ms = int((time.perf_counter() - started) * 1000)
                _log_fetch_result(
                    "netkeiba/training",
                    url,
                    0,
                    status=f"error:{type(e).__name__}",
                    elapsed_ms=elapsed_ms,
                )
                logger.exception(
                    "調教評価取得に失敗: race_id=%s, netkeiba_race_id=%s, url=%s",
                    race_id,
                    nk_race_id,
                    url,
                )
                return []
            finally:
                await page.close()

    results = await asyncio.gather(*[_scrape_one(r, n) for r, n in targets])
    all_entries = [e for entries in results for e in entries]

    logger.debug("netkeiba 調教評価スクレイピング完了: %d 件収集", len(all_entries))
    return all_entries


async def _collect_netkeiba_race_names(
    scraper: NetkeibaScraper,
    dates: list[date],
    *,
    max_concurrent: int = 1,
) -> list[RaceNameEntry]:
    """指定日付リストのレース名を netkeiba からスクレイピングし収集する.

    DB への保存は行わず、収集した全エントリーを返す。
    保存は呼び出し元の定期フラッシュで行う。

    Args:
        scraper: ログイン済みの NetkeibaScraper
        dates: スクレイピング対象の日付リスト
        max_concurrent: 同時スクレイピング数

    Returns:
        収集したレース名エントリーのリスト
    """
    from jvstable.scraping.sites.netkeiba import NETKEIBA_RACE_LIST_URL

    sem = asyncio.Semaphore(max_concurrent)

    async def _scrape_one(target_date: date) -> list[RaceNameEntry]:
        async with sem:
            page = await scraper.browser.new_page(stealth=True)
            date_str = target_date.strftime("%Y%m%d")
            url = NETKEIBA_RACE_LIST_URL.format(date=date_str)
            started = time.perf_counter()
            try:
                entries = await scraper.scrape_race_names(target_date, page=page)
                count = len(entries or [])
                elapsed_ms = int((time.perf_counter() - started) * 1000)
                _log_fetch_result(
                    "netkeiba/race_names",
                    url,
                    count,
                    status="ok" if count > 0 else "zero",
                    elapsed_ms=elapsed_ms,
                )
                return entries or []
            except Exception as e:
                if _is_target_closed_error(e):
                    raise
                elapsed_ms = int((time.perf_counter() - started) * 1000)
                _log_fetch_result(
                    "netkeiba/race_names",
                    url,
                    0,
                    status=f"error:{type(e).__name__}",
                    elapsed_ms=elapsed_ms,
                )
                logger.exception(
                    "レース名取得に失敗: date=%s, url=%s",
                    target_date.isoformat(),
                    url,
                )
                return []
            finally:
                await page.close()

    results = await asyncio.gather(*[_scrape_one(d) for d in dates])
    all_entries = [e for entries in results for e in entries]

    logger.debug("レース名スクレイピング完了: %d 件収集", len(all_entries))
    return all_entries


async def _round_netkeiba(
    scraper: NetkeibaScraper,
    checkpoint: ScrapeCheckpoint,
    dates: list[date],
    targets: list[tuple[str, str]],
    ni: int,
    nci: int,
    *,
    chunk_size: int = 1,
    max_concurrent: int = 1,
) -> tuple[int, int]:
    """netkeiba の1ラウンド分（レース名 + コメント・調教）を処理する.

    Args:
        scraper: ログイン済みの NetkeibaScraper
        checkpoint: JSONL チェックポイント
        dates: レース名取得対象の日付リスト
        targets: (race_id, netkeiba_race_id) のタプルリスト
        ni: レース名の現在インデックス
        nci: コメント・調教の現在インデックス
        chunk_size: 1ラウンドあたりの処理件数
        max_concurrent: 同時スクレイピング数

    Returns:
        更新後の (ni, nci)
    """
    if ni < len(dates):
        chunk = dates[ni : ni + chunk_size]
        entries = await _collect_netkeiba_race_names(
            scraper, chunk, max_concurrent=max_concurrent
        )
        checkpoint.append_race_names(entries)
        ni += len(chunk)

    if nci < len(targets):
        chunk = targets[nci : nci + chunk_size]
        c = await _collect_netkeiba_comments(
            scraper, chunk, max_concurrent=max_concurrent
        )
        checkpoint.append_nk_comments(c)
        t = await _collect_netkeiba_training(
            scraper, chunk, max_concurrent=max_concurrent
        )
        checkpoint.append_nk_training(t)
        nci += len(chunk)

    return ni, nci


async def _round_keibabook(
    scraper: KeibabookScraper,
    checkpoint: ScrapeCheckpoint,
    targets: list[tuple[str, str]],
    ki: int,
    *,
    chunk_size: int = 1,
    max_concurrent: int = 1,
) -> int:
    """keibabook の1ラウンド分（談話 + 調教）を処理する.

    Args:
        scraper: ログイン済みの KeibabookScraper
        checkpoint: JSONL チェックポイント
        targets: (race_id, keibabook_race_id) のタプルリスト
        ki: 現在インデックス
        chunk_size: 1ラウンドあたりの処理件数
        max_concurrent: 同時スクレイピング数

    Returns:
        更新後の ki
    """
    if ki < len(targets):
        chunk = targets[ki : ki + chunk_size]
        d = await _collect_keibabook_danwa(
            scraper, chunk, max_concurrent=max_concurrent
        )
        checkpoint.append_danwa(d)
        t = await _collect_keibabook_training(
            scraper, chunk, max_concurrent=max_concurrent
        )
        checkpoint.append_training(t)
        ki += len(chunk)

    return ki


async def _round_nishida(
    scraper: NishidaScraper,
    checkpoint: ScrapeCheckpoint,
    targets: list[tuple[str, str]],
    si: int,
    *,
    chunk_size: int = 1,
    max_concurrent: int = 1,
) -> int:
    """nishida の1ラウンド分（スピード指数）を処理する.

    Args:
        scraper: NishidaScraper
        checkpoint: JSONL チェックポイント
        targets: (race_id, nishida_race_id) のタプルリスト
        si: 現在インデックス
        chunk_size: 1ラウンドあたりの処理件数
        max_concurrent: 同時スクレイピング数

    Returns:
        更新後の si
    """
    if si < len(targets):
        chunk = targets[si : si + chunk_size]
        entries = await _collect_nishida_speed_figure(
            scraper, chunk, max_concurrent=max_concurrent
        )
        checkpoint.append_speed_figure(entries)
        si += len(chunk)

    return si


class _ActiveCounter:
    """アクティブなスクレイピングチャンクのカウンター.

    ワーカーがチャンク処理中に increment/decrement し、
    VPN ローテーション時にすべてのワーカーが待機状態になるまで
    wait_for_zero で待つために使用する。
    """

    def __init__(self) -> None:
        self._count = 0
        self._zero = asyncio.Event()
        self._zero.set()

    def increment(self) -> None:
        """アクティブチャンク数を +1 する."""
        self._count += 1
        self._zero.clear()

    def decrement(self) -> None:
        """アクティブチャンク数を -1 する."""
        self._count -= 1
        if self._count <= 0:
            self._count = 0
            self._zero.set()

    async def wait_for_zero(self) -> None:
        """全チャンクの処理完了を待つ."""
        await self._zero.wait()


async def _worker_netkeiba(
    scraper: NetkeibaScraper,
    checkpoint: ScrapeCheckpoint,
    dates: list[date],
    targets: list[tuple[str, str]],
    resume: asyncio.Event,
    active: _ActiveCounter,
    concurrent_by_site: dict[str, int],
) -> None:
    """netkeiba の全対象を処理するワーカー.

    レース名取得 → コメント・調教取得の順で処理する。
    各チャンク処理前に resume イベントを確認し、
    VPN ローテーション中は自動的に一時停止する。

    Args:
        scraper: ログイン済みの NetkeibaScraper
        checkpoint: JSONL チェックポイント
        dates: レース名取得対象の日付リスト
        targets: (race_id, netkeiba_race_id) のタプルリスト
        resume: 一時停止/再開制御イベント
        active: アクティブチャンクカウンター
        concurrent_by_site: サイト別の現在同時スクレイピング数
    """
    i = 0
    while i < len(dates):
        await resume.wait()
        current_concurrent = max(1, concurrent_by_site["netkeiba"])
        chunk = dates[i : i + current_concurrent]
        if not chunk:
            break
        active.increment()
        try:
            entries = await _collect_netkeiba_race_names(
                scraper, chunk, max_concurrent=current_concurrent
            )
            checkpoint.append_race_names(entries)
        except Exception as e:
            if _is_target_closed_error(e):
                logger.info("netkeiba ブラウザ終了を検知したためワーカーを停止")
                break
            logger.exception("netkeiba レース名処理でエラー（チャンク %d）", i)
        finally:
            active.decrement()
        i += len(chunk)
        done = min(i, len(dates))
        logger.info("[netkeiba] レース名: %d/%d 日処理済", done, len(dates))

    i = 0
    while i < len(targets):
        await resume.wait()
        current_concurrent = max(1, concurrent_by_site["netkeiba"])
        chunk = targets[i : i + current_concurrent]
        if not chunk:
            break
        active.increment()
        try:
            c = await _collect_netkeiba_comments(
                scraper, chunk, max_concurrent=current_concurrent
            )
            checkpoint.append_nk_comments(c)
            t = await _collect_netkeiba_training(
                scraper, chunk, max_concurrent=current_concurrent
            )
            checkpoint.append_nk_training(t)
        except Exception as e:
            if _is_target_closed_error(e):
                logger.info("netkeiba ブラウザ終了を検知したためワーカーを停止")
                break
            logger.exception("netkeiba コメント・調教処理でエラー（チャンク %d）", i)
        finally:
            active.decrement()
        i += len(chunk)
        done = min(i, len(targets))
        logger.info("[netkeiba] コメント・調教: %d/%d レース処理済", done, len(targets))


async def _worker_keibabook(
    scraper: KeibabookScraper,
    checkpoint: ScrapeCheckpoint,
    targets: list[tuple[str, str]],
    resume: asyncio.Event,
    active: _ActiveCounter,
    concurrent_by_site: dict[str, int],
) -> None:
    """keibabook の全対象を処理するワーカー.

    Args:
        scraper: ログイン済みの KeibabookScraper
        checkpoint: JSONL チェックポイント
        targets: (race_id, keibabook_race_id) のタプルリスト
        resume: 一時停止/再開制御イベント
        active: アクティブチャンクカウンター
        concurrent_by_site: サイト別の現在同時スクレイピング数
    """
    i = 0
    while i < len(targets):
        await resume.wait()
        current_concurrent = max(1, concurrent_by_site["keibabook"])
        chunk = targets[i : i + current_concurrent]
        if not chunk:
            break
        active.increment()
        try:
            d = await _collect_keibabook_danwa(
                scraper, chunk, max_concurrent=current_concurrent
            )
            checkpoint.append_danwa(d)
            t = await _collect_keibabook_training(
                scraper, chunk, max_concurrent=current_concurrent
            )
            checkpoint.append_training(t)
        except Exception as e:
            if _is_target_closed_error(e):
                logger.info("keibabook ブラウザ終了を検知したためワーカーを停止")
                break
            logger.exception("keibabook 処理でエラー（チャンク %d）", i)
        finally:
            active.decrement()
        i += len(chunk)
        done = min(i, len(targets))
        logger.info("[keibabook] %d/%d レース処理済", done, len(targets))


async def _worker_nishida(
    scraper: NishidaScraper,
    checkpoint: ScrapeCheckpoint,
    targets: list[tuple[str, str]],
    resume: asyncio.Event,
    active: _ActiveCounter,
    concurrent_by_site: dict[str, int],
) -> None:
    """nishida の全対象を処理するワーカー.

    Args:
        scraper: NishidaScraper
        checkpoint: JSONL チェックポイント
        targets: (race_id, nishida_race_id) のタプルリスト
        resume: 一時停止/再開制御イベント
        active: アクティブチャンクカウンター
        concurrent_by_site: サイト別の現在同時スクレイピング数
    """
    i = 0
    while i < len(targets):
        await resume.wait()
        current_concurrent = max(1, concurrent_by_site["nishida"])
        chunk = targets[i : i + current_concurrent]
        if not chunk:
            break
        active.increment()
        try:
            entries = await _collect_nishida_speed_figure(
                scraper, chunk, max_concurrent=current_concurrent
            )
            checkpoint.append_speed_figure(entries)
        except Exception as e:
            if _is_target_closed_error(e):
                logger.info("nishida ブラウザ終了を検知したためワーカーを停止")
                break
            logger.exception("nishida 処理でエラー（チャンク %d）", i)
        finally:
            active.decrement()
        i += len(chunk)
        done = min(i, len(targets))
        logger.info("[nishida] %d/%d レース処理済", done, len(targets))


async def _run_scraping(
    source: str,
    rate_limit_sec: float,
    skip_vpn: bool,
    headless: bool,
    session_dir: str | None,
    start_date: str,
    end_date: str,
    force: bool,
    enable_periodic_flush: bool,
    no_resume: bool,
) -> int:
    """スクレイピングを非同期で実行する.

    処理フロー:

    0. **自動リカバリ** — JSONL チェックポイントが残っていれば前回中断と判断し、
       残データを DB にフラッシュしてから ``force=False`` に自動切替する。
    1. **対象取得** — DB から未取得の日付・レース ID を取得
    2. **Worker パイプライン + 定期フラッシュ** — 各サイトを独立した Worker タスクで
       並列処理し、一定時間ごとに VPN 切断 → DB 書き込み → VPN 再接続のサイクルを行う。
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
        enable_periodic_flush: 定期フラッシュ（+ VPN ローテーション）を有効化する。
                               False の場合は定期フラッシュを行わない。
        no_resume: True の場合は起動時に既存チェックポイントを削除し、
                   自動リカバリを行わず新規開始する。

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

    if no_resume and checkpoint.has_data():
        counts = checkpoint.counts()
        counts_str = ", ".join(f"{k}={v}" for k, v in counts.items())
        if not counts_str:
            counts_str = "(件数不明)"
        logger.warning(
            "--no-resume 指定のため既存チェックポイントを削除して開始: %s",
            counts_str,
        )
        checkpoint.cleanup()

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

    try:
        if source in ("all", "netkeiba"):
            netkeiba_dates = _get_netkeiba_target_dates(
                start_date, end_date, force=force
            )
            if not netkeiba_dates:
                logger.info("race_name_netkeiba の補完対象なし")

            netkeiba_targets = _get_netkeiba_targets(start_date, end_date, force=force)
            if not netkeiba_targets:
                logger.info("netkeiba コメント・調教の補完対象なし")

        if source in ("all", "keibabook"):
            keibabook_targets = _get_keibabook_targets(
                start_date, end_date, force=force
            )
            if not keibabook_targets:
                logger.info("競馬ブックの補完対象なし")

        if source in ("all", "nishida"):
            nishida_targets = _get_nishida_targets(start_date, end_date, force=force)
            if not nishida_targets:
                logger.info("スピード指数の補完対象なし")
    except Exception as exc:
        from sqlalchemy.exc import ProgrammingError

        if isinstance(exc, ProgrammingError) and "v_race_external_ids" in str(exc):
            logger.error(
                "ビュー v_race_external_ids が存在しない。"
                "uv run jvstable apply-views を実行してから再実行すること"
            )
            return 1
        raise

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
    # Step 2: Worker パイプライン + 定期フラッシュ
    #
    # 各サイトを独立した Worker タスクとして起動し、それぞれが自分の
    # 全対象を処理する。asyncio.wait で全 Worker 完了またはフラッシュ
    # 間隔のタイムアウトを待ち、タイムアウト時に VPN 切断 → DB 書き
    # 込み → VPN 再接続のサイクルを実行する。
    #
    # Worker 間は asyncio.Event + _ActiveCounter で同期し、VPN ロー
    # テーション中は全 Worker が安全に一時停止する。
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
    flush_interval_enabled = enable_periodic_flush
    flush_secs = float(os.environ.get("SCRAPE_FLUSH_INTERVAL_SECS", "600"))

    if not skip_vpn:
        from jvstable.scraping import NordVPNManager

        vpn = NordVPNManager()
        if not vpn.ensure_connected():
            status = vpn.status()
            logger.error("NordVPN接続に失敗したため終了 (error=%s)", status.error)
            return 1
    else:
        logger.info("VPN接続をスキップ")

    # スクレイピング対象の件数をログ出力
    parts: list[str] = []
    if netkeiba_dates:
        parts.append(f"netkeiba レース名={len(netkeiba_dates)}日")
    if netkeiba_targets:
        parts.append(f"netkeiba コメント・調教={len(netkeiba_targets)}レース")
    if keibabook_targets:
        parts.append(f"keibabook={len(keibabook_targets)}レース")
    if nishida_targets:
        parts.append(f"nishida={len(nishida_targets)}レース")
    if flush_interval_enabled:
        if vpn is not None:
            parts.append(f"VPNローテーション+DBフラッシュ={flush_secs:.0f}秒毎")
        else:
            parts.append(f"DBフラッシュ={flush_secs:.0f}秒毎")
    logger.info("スクレイピング開始（サイト並列）: %s", ", ".join(parts))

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

            # --- Worker パイプライン ---
            mc_nk = int(os.environ.get("SCRAPE_MAX_CONCURRENT_NETKEIBA", "3"))
            mc_kb = int(os.environ.get("SCRAPE_MAX_CONCURRENT_KEIBABOOK", "2"))
            mc_nd = int(os.environ.get("SCRAPE_MAX_CONCURRENT_NISHIDA", "3"))
            # 最後の 1 ワーカーだけになった場合の同時実行数ブースト上限。
            # 過負荷回避のため 8 を絶対上限とする。
            mc_last_worker = min(
                8, max(1, int(os.environ.get("SCRAPE_MAX_CONCURRENT_LAST_WORKER", "4")))
            )
            concurrent_by_site: dict[str, int] = {
                "netkeiba": max(1, mc_nk),
                "keibabook": max(1, mc_kb),
                "nishida": max(1, mc_nd),
            }
            logger.info(
                "スクレイピング起動設定",
                extra={
                    "source": source,
                    "start_date": start_date,
                    "end_date": end_date,
                    "force": force,
                    "headless": headless,
                    "skip_vpn": skip_vpn,
                    "no_resume": no_resume,
                    "rate_limit_sec": rate_limit_sec,
                    "enable_periodic_flush": enable_periodic_flush,
                    "flush_interval_secs": flush_secs,
                    "max_concurrent_netkeiba": concurrent_by_site["netkeiba"],
                    "max_concurrent_keibabook": concurrent_by_site["keibabook"],
                    "max_concurrent_nishida": concurrent_by_site["nishida"],
                    "max_concurrent_last_worker": mc_last_worker,
                },
            )

            resume = asyncio.Event()
            resume.set()
            active = _ActiveCounter()

            worker_tasks: list[asyncio.Task[None]] = []
            task_site: dict[asyncio.Task[None], str] = {}
            if netkeiba_scraper:
                task = asyncio.create_task(
                    _worker_netkeiba(
                        netkeiba_scraper,
                        checkpoint,
                        netkeiba_dates,
                        netkeiba_targets,
                        resume,
                        active,
                        concurrent_by_site,
                    ),
                    name="worker-netkeiba",
                )
                worker_tasks.append(task)
                task_site[task] = "netkeiba"
            if keibabook_scraper:
                task = asyncio.create_task(
                    _worker_keibabook(
                        keibabook_scraper,
                        checkpoint,
                        keibabook_targets,
                        resume,
                        active,
                        concurrent_by_site,
                    ),
                    name="worker-keibabook",
                )
                worker_tasks.append(task)
                task_site[task] = "keibabook"
            if nishida_scraper:
                task = asyncio.create_task(
                    _worker_nishida(
                        nishida_scraper,
                        checkpoint,
                        nishida_targets,
                        resume,
                        active,
                        concurrent_by_site,
                    ),
                    name="worker-nishida",
                )
                worker_tasks.append(task)
                task_site[task] = "nishida"

            logger.info(
                "ワーカー起動: %s",
                ", ".join(t.get_name() for t in worker_tasks),
            )

            # --- オーケストレーター: Worker 監視 + 定期フラッシュ ---
            flush_timeout: float | None = flush_secs if flush_interval_enabled else None
            pending: set[asyncio.Task[None]] = set(worker_tasks)
            boosted_last_worker = False

            while pending:
                done, pending = await asyncio.wait(pending, timeout=flush_timeout)

                for task in done:
                    exc = task.exception()
                    if exc is not None:
                        logger.error(
                            "ワーカー '%s' がエラーで終了: %s",
                            task.get_name(),
                            exc,
                            exc_info=exc,
                        )
                    else:
                        logger.info("ワーカー '%s' が完了", task.get_name())

                if not pending:
                    break

                # 最後の 1 ワーカーが残ったら、そのサイトの同時実行数を引き上げる。
                if not boosted_last_worker and len(pending) == 1:
                    remaining_task = next(iter(pending))
                    remaining_site = task_site.get(remaining_task)
                    if remaining_site is not None:
                        current = concurrent_by_site[remaining_site]
                        boosted = max(current, mc_last_worker)
                        if boosted > current:
                            concurrent_by_site[remaining_site] = boosted
                            logger.info(
                                "最終ワーカー加速: site=%s, concurrent=%d -> %d (上限=%d)",
                                remaining_site,
                                current,
                                boosted,
                                mc_last_worker,
                            )
                    boosted_last_worker = True

                # --- 定期フラッシュ ---
                resume.clear()
                await active.wait_for_zero()

                if vpn is not None:
                    logger.info(
                        "定期フラッシュ: ワーカー一時停止 → "
                        "VPN 切断 → DB 書き込み → VPN 再接続"
                    )
                    vpn.disconnect()
                else:
                    logger.info("定期フラッシュ: DB 中間書き込み")

                try:
                    _flush_checkpoint_to_db(checkpoint)
                except Exception:
                    logger.exception(
                        "DB 中間書き込みに失敗 — JSONL を保持しスクレイピングを継続"
                    )

                if vpn is not None:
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
                            "ワーカーをキャンセルし最終フラッシュへ進む"
                        )
                        for task in pending:
                            task.cancel()
                        await asyncio.gather(*pending, return_exceptions=True)
                        break

                resume.set()

                counts = checkpoint.counts()
                if counts:
                    counts_str = ", ".join(f"{k}={v}" for k, v in counts.items())
                    logger.info(
                        "進捗 [JSONL: %s] 残ワーカー: %s",
                        counts_str,
                        ", ".join(t.get_name() for t in pending),
                    )
                _log_fetch_metrics_summary("progress")

    except Exception as e:
        logger.exception("スクレイピング中にエラー: %s", e)

    finally:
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

    _log_fetch_metrics_summary("final")
    logger.info("スクレイピング完了")
    return 0


def scrape(
    source: str = "all",
    start_date: str | None = None,
    end_date: str | None = None,
    no_force: bool = False,
    skip_vpn: bool = False,
    no_resume: bool = False,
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
        no_resume: True の場合は起動時に既存チェックポイントを削除して開始する。
                   CLI 引数（--no-resume）または環境変数（SCRAPE_NO_RESUME）で有効化する。
        log_file: ログ出力先ファイルパス
        headless: ヘッドレスモードで起動するか（False でブラウザ表示）

    Returns:
        終了コード（0: 成功, 1: 失敗）
    """
    from datetime import timedelta

    add_log_file_handler(log_file)
    run_id = _create_run_id()
    _reset_fetch_metrics(run_id)
    rate_limit_sec = float(os.environ.get("SCRAPE_RATE_LIMIT_SEC", "2"))
    enable_periodic_flush = os.environ.get(
        "SCRAPE_ENABLE_PERIODIC_FLUSH", "1"
    ).lower() in ("1", "true", "yes")
    # CLI 引数（--skip-vpn）が True なら優先、そうでなければ環境変数を参照
    if not skip_vpn:
        skip_vpn = os.environ.get("SCRAPE_SKIP_VPN", "").lower() in (
            "1",
            "true",
            "yes",
        )
    # CLI 引数（--no-resume）が True なら優先、そうでなければ環境変数を参照
    if not no_resume:
        no_resume = os.environ.get("SCRAPE_NO_RESUME", "").lower() in (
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
        "スクレイピング開始: run_id=%s, source=%s, mode=%s, rate_limit=%ss, headless=%s",
        run_id,
        source,
        mode,
        rate_limit_sec,
        headless,
    )

    try:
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
                enable_periodic_flush,
                no_resume,
            )
        )
    except KeyboardInterrupt:
        logger.warning("ユーザーにより中断された")
        return 130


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
