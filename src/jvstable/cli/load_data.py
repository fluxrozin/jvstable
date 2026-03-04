"""load-data コマンド."""

import time
from datetime import date, datetime, timedelta
from typing import Literal

import structlog
from sqlalchemy import text
from sqlalchemy.engine import Engine

from jvstable.cli._common import PROJECT_ROOT, add_log_file_handler
from jvstable.data_loader import DataLoader
from jvstable.exceptions import DatabaseConnectionError
from jvstable.infra.database import (
    refresh_all_statistics,
    refresh_backtest_statistics,
    run_indexes_with_progress,
    run_sql_file,
)
from jvstable.orchestration.derived_columns import update_all_derived_columns
from jvstable.orchestration.progress import (
    clear_progress_run,
    get_progress_key,
    is_phase_completed,
)

_VIEWS_SQL = PROJECT_ROOT / "schemas" / "views.sql"
_INDEXES_SQL = PROJECT_ROOT / "schemas" / "indexes.sql"

logger = structlog.get_logger(__name__)


def _count_races_in_period(engine: Engine, start: date, end: date) -> int:
    """指定期間に races テーブルにレースが何件あるか返す."""
    with engine.connect() as conn:
        count = conn.execute(
            text(
                "SELECT COUNT(*) FROM races"
                " WHERE race_date >= :start AND race_date <= :end"
            ),
            {"start": start, "end": end},
        ).scalar()
    return count or 0


# フェーズごとの陳腐化検知用テーブル（進捗上「完了済み」でもDBにデータが無い場合はリセット）
_PHASE_CHECK_TABLE: dict[str, str] = {
    "races": "races",
    "masters": "horses",
    "pedigree": "horses",
    "stats": "races",
    "odds": "races",
    "mining": "races",
}


def _is_phase_stale(engine: Engine, start: date, end: date, phase: str) -> bool:
    """進捗上「完了済み」だが DB にデータが無い（陳腐化）場合に True を返す.

    races / odds / mining は races テーブルの件数で判定する。
    masters / pedigree は horses テーブル全件数で判定する（期間フィルタ不可のため）。
    """
    table = _PHASE_CHECK_TABLE.get(phase)
    if table is None:
        return False  # 未知のフェーズ → 安全側でスキップしない

    with engine.connect() as conn:
        if table == "races":
            count = conn.execute(
                text(
                    "SELECT COUNT(*) FROM races"
                    " WHERE race_date >= :start AND race_date <= :end"
                ),
                {"start": start, "end": end},
            ).scalar()
        else:
            # masters / pedigree: horses テーブルの全件数で判定
            count = conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()
    return (count or 0) == 0


def _run_post_mining_tasks(
    engine: Engine,
    *,
    use_setup: bool,
    since_date: date | None = None,
) -> None:
    """mining フェーズ完了後の後処理を順に実行する.

    --setup 時（初回構築）:
      1. apply-indexes: 検索用インデックスを作成（bulk insert 完了後に作成）
      2. apply-views: ビュー・MV 定義を作成/更新（MV 初回実体化）
      3. refresh-statistics: 統計 MV を最新化
      4. refresh-backtest-statistics: バックテスト用 MV を最新化
      5. refresh-derived: 派生カラムを未計算分のみ更新

    日次更新時（--setup なし）:
      1. refresh-statistics: 統計 MV を最新化
      2. refresh-backtest-statistics: バックテスト用 MV を最新化
      3. refresh-derived: 派生カラムを未計算分のみ更新

    各ステップは独立して try/except し、一方が失敗しても他方は実行する。

    Args:
        engine: SQLAlchemy エンジン
        use_setup: --setup フラグ。True の場合はインデックス・ビュー定義の
                   作成を含むフルセットアップを実行する。
        since_date: 派生カラム更新の対象を限定する開始日
    """
    if use_setup:
        # apply-indexes: bulk insert 完了後にインデックスを作成する。
        # MV の不等条件 JOIN（mv_multi_race_trends 等）が高速化される。
        logger.info(f"インデックスを適用しています: {_INDEXES_SQL}")
        try:
            result = run_indexes_with_progress(engine, _INDEXES_SQL)
            logger.info(
                f"インデックスの適用が完了した"
                f" ({result['tables']} テーブル, {result['indexes']} インデックス,"
                f" {result['elapsed_formatted']})"
            )
        except Exception:
            logger.warning(
                "インデックスの適用に失敗した（続行する）",
                exc_info=True,
            )

        # apply-views: ビュー・MV 定義を作成/更新（DDL）
        logger.info(f"ビュー定義を適用しています: {_VIEWS_SQL}")
        try:
            run_sql_file(engine, _VIEWS_SQL)
            logger.info("ビュー定義の適用が完了した")
        except Exception:
            logger.warning(
                "ビュー定義の適用に失敗した（MV の更新はスキップする）",
                exc_info=True,
            )
            return

    # refresh-statistics: 統計 MV を最新化（REFRESH MATERIALIZED VIEW）
    logger.info("統計マテリアライズドビューを更新しています...")
    try:
        refresh_all_statistics(engine)
        logger.info("統計マテリアライズドビューの更新が完了した")
    except Exception:
        logger.warning(
            "統計マテリアライズドビューの更新に失敗した",
            exc_info=True,
        )

    # refresh-backtest-statistics: バックテスト用 MV を最新化
    logger.info("バックテスト用マテリアライズドビューを更新しています...")
    try:
        refresh_backtest_statistics(engine)
        logger.info("バックテスト用マテリアライズドビューの更新が完了した")
    except Exception:
        logger.warning(
            "バックテスト用マテリアライズドビューの更新に失敗した",
            exc_info=True,
        )

    # refresh-derived: 派生カラムを未計算分のみ更新（force=False）
    logger.info("派生カラム（未計算分）を更新しています...")
    try:
        results = update_all_derived_columns(engine, force=False, since_date=since_date)
        total = sum(results.values())
        detail = ", ".join(f"{k}: {v}" for k, v in results.items())
        logger.info(f"派生カラムの更新が完了した（合計 {total} 件: {detail}）")
    except Exception:
        logger.warning(
            "派生カラムの更新に失敗した",
            exc_info=True,
        )


def load_data(
    start_date: str | None,
    end_date: str | None,
    courses: str | None = None,
    log_file: str | None = None,
    *,
    phase: Literal["masters", "races", "stats", "odds", "mining", "pedigree"]
    | None = None,
    setup: bool = False,
    force: bool = False,
    skip_post_mining_tasks: bool = False,
) -> None:
    """
    データを取得して保存.

    Args:
        start_date: 開始日（YYYY-MM-DD形式。省略時は実行日の3日前）
        end_date: 終了日（YYYY-MM-DD形式。省略時は実行日の3日後）
        courses: 競馬場コード（カンマ区切りの文字列、例: "01,02,03"）
        log_file: ログ出力先ファイルパス（省略時はコンソールのみ）
        phase: None=一連実行。--setup でないときはマスタ増分→血統→レース→オッズ→マイニング（日次更新でマスタ・血統も含む）。
               --setup のときは races→odds→mining のみ（マスタ・血統は別コマンドで1回だけ実行する）。
               "masters"=マスタのみ（DIFF→DIFN）,
               "pedigree"=血統のみ（BLDN/HN→breeding_horses）,
               "races"=レース・出走馬のみ（RACE）,
               "odds"=オッズ・払戻・票数のみ（RACE）,
               "mining"=マイニング予想のみ（MING）
        setup: True の場合、RACE およびマスタ（DIFF/DIFN）をセットアップデータ（option=4）で取得する。
               初回構築時に推奨。全履歴を一括ストリームし、保持期間制限を避けつつ整合性を確保できる。
        force: True の場合、完了済みフェーズもスキップせず再実行する。
        skip_post_mining_tasks: True の場合、mining フェーズ完了後の自動後処理
                                 （インデックス/ビュー適用、MV更新、派生カラム更新）を省略する。
    """
    add_log_file_handler(log_file)

    # 省略時のデフォルト: start_date は 3 日前、end_date は 3 日後
    today = date.today()
    if start_date is None:
        start_date = (today - timedelta(days=3)).strftime("%Y-%m-%d")
        logger.info("--start-date 省略→3日前を使用", start_date=start_date)
    if end_date is None:
        end_date = (today + timedelta(days=3)).strftime("%Y-%m-%d")
        logger.info("--end-date 省略→3日後を使用", end_date=end_date)

    try:
        start = datetime.strptime(start_date, "%Y-%m-%d").date()
        end = datetime.strptime(end_date, "%Y-%m-%d").date()
    except ValueError as e:
        logger.error("日付の形式が正しくない", error=str(e))
        return

    course_list = None
    if courses:
        course_list = [c.strip() for c in courses.split(",")]

    loader = DataLoader()
    loader.api.ensure_jvlink_ready()
    run_start = time.monotonic()
    phase_results: list[dict] = []
    try:
        if phase is None:
            # フェーズ未指定: --setup でないときは日次更新としてマスタ増分・血統も含める（masters → pedigree → races → stats → odds → mining）。
            # --setup 時はマスタ・血統は別コマンドで1回だけ実行するため含めず、races → stats → odds → mining のみ。
            if setup:
                phases_to_run: tuple[str, ...] = (
                    "races",
                    "stats",
                    "odds",
                    "mining",
                )
            else:
                phases_to_run = (
                    "masters",
                    "pedigree",
                    "races",
                    "stats",
                    "odds",
                    "mining",
                )
        else:
            phases_to_run = (phase,)

        for ph in phases_to_run:
            # セットアップモードでは完了済みフェーズをスキップする（--force で上書き可能）。
            # 通常モード（日次更新）では JV-Link の fromtime が差分取得を
            # 担保するため、常にフェーズを実行する（新データがなければ即完了）。
            if not force and setup and is_phase_completed(start, end, ph, setup):
                if _is_phase_stale(loader.engine, start, end, ph):
                    prog_key = get_progress_key(start, end, ph, setup)
                    logger.warning(
                        "進捗は完了済みだがDB 0件→再実行",
                        phase=ph,
                    )
                    clear_progress_run(prog_key)
                else:
                    logger.info(
                        "完了済み→スキップ",
                        phase=ph,
                        start=str(start),
                        end=str(end),
                    )
                    continue

            # stats / odds / mining は races が DB に存在しないと無駄になるため事前チェック
            if ph in ("stats", "odds", "mining"):
                race_count = _count_races_in_period(loader.engine, start, end)
                if race_count == 0:
                    logger.warning(
                        "フェーズスキップ: 依存先races 0件。先に --phase races を実行すること",
                        phase=ph,
                        start=str(start),
                        end=str(end),
                    )
                    continue

            r = loader.load_race_data(
                start,
                end,
                course_list,
                phase=ph,
                use_setup_for_race=setup,
            )
            if r is not None:
                phase_results.append(r)
        run_elapsed = time.monotonic() - run_start
        merged_rcs: dict[str, int] = {}
        for p in phase_results:
            for spec, n in (p.get("record_count_by_spec") or {}).items():
                merged_rcs[spec] = merged_rcs.get(spec, 0) + n

        from jvstable.orchestration.metrics import (
            RECORD_SPEC_TO_SAVE_TARGET,
            format_elapsed,
        )

        total_records = sum(merged_rcs.values())
        save_parts = [
            f"{spec}->{RECORD_SPEC_TO_SAVE_TARGET.get(spec, '?')} {n:,}"
            for spec, n in sorted(merged_rcs.items())
        ]
        save_line = "  ".join(save_parts) if save_parts else "(なし)"
        phase_names = ", ".join(p["phase"] for p in phase_results) or "(なし)"
        banner_line = "=" * 56
        logger.info(banner_line)
        logger.info(
            "load-data 完了",
            期間=f"{start} -> {end}",
            経過=format_elapsed(run_elapsed),
            合計=f"{total_records:,}件",
        )
        logger.info("フェーズ", 実行=phase_names)
        logger.info("保存", 内訳=save_line)
        logger.info(banner_line)

        # mining フェーズ完了後の自動後処理
        executed_phases = {p["phase"] for p in phase_results}
        if "mining" in executed_phases:
            if skip_post_mining_tasks:
                logger.info(
                    "mining フェーズ後の自動後処理をスキップ",
                    reason="--skip-post-mining-tasks",
                )
            else:
                _run_post_mining_tasks(loader.engine, use_setup=setup, since_date=start)
    except DatabaseConnectionError as e:
        logger.error("DB接続エラー", error=str(e))
        raise SystemExit(1) from e
    except Exception:
        logger.exception("未処理の例外が発生したため終了する")
        raise
    finally:
        loader.api.cleanup_dump_process()
