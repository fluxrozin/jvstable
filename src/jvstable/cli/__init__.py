"""コマンドラインインターフェース."""

import argparse
import logging
import os
import platform

from jvstable.infra.database import (
    create_engine_from_env,
    init_database_schema,
    seed_code_masters,
)

# テスト互換性のため、以前 cli.py で使われていたシンボルを再エクスポート
from jvstable.orchestration.check_stubs import (
    format_check_stubs_output,
    run_check_stubs,
)

from .analyze_comments import analyze_comments
from .audit import check_integrity_cmd, link_postponed_cmd, prune_error_logs_cmd
from .check_stubs import check_stubs_cmd
from .embed_comments import embed_comments
from .extract_comments import extract_comments
from .init_db import init_db
from .scrape import scrape
from .seed import (
    apply_indexes_cmd,
    apply_views_cmd,
    refresh_backtest_statistics_cmd,
    refresh_derived_cmd,
    refresh_pedigree_cmd,
    refresh_statistics_cmd,
    refresh_training_record_race_ids_cmd,
    seed_code_masters_cmd,
    seed_courses_cmd,
)

# Windows専用コマンド（JV-Link COM依存）
_IS_WINDOWS = platform.system() == "Windows"
if _IS_WINDOWS:
    from jvstable.data_loader import DataLoader

    from .load_data import load_data
    from .load_timeseries_odds import load_timeseries_odds
    from .realtime import realtime

__all__ = [
    # main
    "main",
    # コマンド関数
    "compute_anomaly",
    "init_db",
    "scrape",
    "analyze_comments",
    "embed_comments",
    "extract_comments",
    "seed_code_masters_cmd",
    "seed_courses_cmd",
    "refresh_pedigree_cmd",
    "refresh_training_record_race_ids_cmd",
    "refresh_derived_cmd",
    "apply_views_cmd",
    "apply_indexes_cmd",
    "refresh_statistics_cmd",
    "refresh_backtest_statistics_cmd",
    "check_stubs_cmd",
    "check_integrity_cmd",
    "link_postponed_cmd",
    "prune_error_logs_cmd",
    # テスト互換性のための再エクスポート
    "create_engine_from_env",
    "init_database_schema",
    "seed_code_masters",
    "run_check_stubs",
    "format_check_stubs_output",
]

# Windows専用シンボルを__all__に追加
if _IS_WINDOWS:
    __all__ += ["load_data", "load_timeseries_odds", "realtime", "DataLoader"]


def compute_anomaly(
    start_date: str | None = None,
    end_date: str | None = None,
    race_id: str | None = None,
    log_file: str | None = None,
) -> None:
    """compute_anomaly 実装を遅延 import で呼び出す."""
    from .compute_anomaly import compute_anomaly as _compute_anomaly

    _compute_anomaly(
        start_date=start_date,
        end_date=end_date,
        race_id=race_id,
        log_file=log_file,
    )


def _run_admin_ui(*, port: int | None, reload: bool) -> None:
    """管理 UI サーバーを起動する（遅延インポート）."""
    from jvstable.admin_ui.app import run_server

    run_server(port=port, reload=reload or None)


def main() -> None:
    """メイン関数."""
    parser = argparse.ArgumentParser(description="JRA-VAN APIデータローダー")
    subparsers = parser.add_subparsers(dest="command", help="コマンド")

    # init-dbコマンド
    init_parser = subparsers.add_parser("init-db", help="データベーススキーマを初期化")
    init_parser.add_argument(
        "--log-file",
        help="ログ出力先ファイルパス",
    )
    init_parser.add_argument(
        "--no-recreate-database",
        action="store_false",
        dest="recreate_database",
        default=True,
        help="DB を再作成せず、既存 DB 内の MV/VIEW/TABLE を DROP してから init.sql を実行する（DROP DATABASE 権限が無い場合など）",
    )
    init_parser.add_argument(
        "--no-seed-code-masters",
        action="store_false",
        dest="seed_code_masters",
        default=True,
        help="スキーマ初期化後に code_masters のシードを投入しない（デフォルトは投入する）",
    )
    init_parser.add_argument(
        "-y",
        "--yes",
        action="store_true",
        default=False,
        help="確認プロンプトをスキップして即座に実行する",
    )
    init_parser.set_defaults(
        func=lambda args: init_db(
            log_file=getattr(args, "log_file", None),
            seed_code_masters_flag=getattr(args, "seed_code_masters", True),
            recreate_database_flag=getattr(args, "recreate_database", True),
            skip_confirm=getattr(args, "yes", False),
        )
    )

    # load-dataコマンド（Windows専用: JV-Link COM依存）
    if _IS_WINDOWS:
        load_parser = subparsers.add_parser("load-data", help="データを取得して保存")
        load_parser.add_argument(
            "--start-date",
            default=None,
            help="開始日（YYYY-MM-DD形式）。省略時は実行日の3日前",
        )
        load_parser.add_argument(
            "--end-date",
            default=None,
            help="終了日（YYYY-MM-DD形式）。省略時は実行日の3日後",
        )
        load_parser.add_argument(
            "--courses",
            help="競馬場コード（カンマ区切り）",
        )
        load_parser.add_argument(
            "--log-file",
            default="logs/load-data.log",
            help="ログ出力先ファイルパス（既定: logs/load-data.log）",
        )
        load_parser.add_argument(
            "--phase",
            choices=["masters", "races", "stats", "odds", "mining", "pedigree"],
            default=None,
            help="実行する段階: 省略時は一連実行（masters→races→stats→odds→mining）, masters=マスタのみ, races=レース・出走馬のみ, stats=出走別着度数のみ（CK→race_entry_stats）, odds=オッズ・払戻・票数のみ, mining=マイニング予想のみ, pedigree=血統（BLDN/HN→breeding_horses）",
        )
        load_parser.add_argument(
            "--setup",
            action="store_true",
            help="RACE およびマスタ（DIFF/DIFN）をセットアップデータ（option=4）で取得する。初回構築時に推奨。全履歴を一括取得し、保持期間制限を避けつつ整合性を確保する",
        )
        load_parser.add_argument(
            "--force",
            action="store_true",
            help="完了済みフェーズもスキップせず再実行する",
        )
        load_parser.add_argument(
            "--skip-post-mining-tasks",
            action="store_true",
            help="mining フェーズ完了後の自動後処理（インデックス/ビュー適用、MV更新、派生カラム更新）を省略する",
        )
        load_parser.set_defaults(
            func=lambda args: load_data(  # ty: ignore[call-non-callable]
                args.start_date,
                args.end_date,
                args.courses,
                log_file=getattr(args, "log_file", None),
                phase=getattr(args, "phase", None),
                setup=getattr(args, "setup", False),
                force=getattr(args, "force", False),
                skip_post_mining_tasks=getattr(args, "skip_post_mining_tasks", False),
            )
        )

    # seed-code-mastersコマンド
    seed_cm_parser = subparsers.add_parser(
        "seed-code-masters",
        help="code_masters にシードを投入する（冪等）。code_masters.sql を更新したあと、既存DBにだけ反映したいときに実行する",
    )
    seed_cm_parser.add_argument(
        "--log-file",
        help="ログ出力先ファイルパス",
    )
    seed_cm_parser.set_defaults(
        func=lambda args: seed_code_masters_cmd(
            log_file=getattr(args, "log_file", None)
        ),
    )

    # seed-coursesコマンド
    seed_courses_parser = subparsers.add_parser(
        "seed-courses",
        help="CSV からコースの手入力データ（直線距離・高低差・回転方向・フルゲート）を courses テーブルに反映する",
    )
    seed_courses_parser.add_argument(
        "csv_path",
        nargs="?",
        default=None,
        help="手入力データが含まれる CSV ファイルのパス（省略時: schemas/seeds/courses_manual.csv）",
    )
    seed_courses_parser.add_argument(
        "--log-file",
        help="ログ出力先ファイルパス",
    )
    seed_courses_parser.set_defaults(
        func=lambda args: seed_courses_cmd(
            csv_path=args.csv_path,
            log_file=getattr(args, "log_file", None),
        ),
    )

    # refresh-pedigreeコマンド（手動実行用）
    refresh_pedigree_parser = subparsers.add_parser(
        "refresh-pedigree",
        help="pedigree_closure を再構築する。マスタ投入後に閉包を更新したいときや、閉包だけ再構築したいときに手動で使用する",
    )
    refresh_pedigree_parser.add_argument(
        "generations",
        nargs="?",
        type=int,
        default=4,
        choices=[3, 4, 5],
        metavar="GENERATIONS",
        help="閉包を構築する最大世代（3, 4, 5 のいずれか。デフォルト 4）",
    )
    refresh_pedigree_parser.add_argument(
        "--log-file",
        help="ログ出力先ファイルパス",
    )
    refresh_pedigree_parser.set_defaults(
        func=lambda args: refresh_pedigree_cmd(
            log_file=getattr(args, "log_file", None),
            generations=getattr(args, "generations", 4),
        ),
    )

    # refresh-training-race-idsコマンド
    refresh_training_race_ids_parser = subparsers.add_parser(
        "refresh-training-race-ids",
        help="training_records.race_id を推定で更新する（調教日以降のその馬の最初の出走を対応付け）。load-data 後に実行",
    )
    refresh_training_race_ids_parser.add_argument(
        "--log-file",
        help="ログ出力先ファイルパス",
    )
    refresh_training_race_ids_parser.set_defaults(
        func=lambda args: refresh_training_record_race_ids_cmd(
            log_file=getattr(args, "log_file", None)
        ),
    )

    # apply-viewsコマンド
    apply_views_parser = subparsers.add_parser(
        "apply-views",
        help="views.sql を実行し、分析用ビュー・統計マテリアライズドビューを作成または更新する（init-db 実行後に実行）",
    )
    apply_views_parser.add_argument(
        "--file",
        help="実行する SQL ファイルのパス（省略時は schemas/views.sql）",
    )
    apply_views_parser.add_argument(
        "--log-file",
        help="ログ出力先ファイルパス",
    )
    apply_views_parser.set_defaults(
        func=lambda args: apply_views_cmd(
            log_file=getattr(args, "log_file", None),
            file_path=getattr(args, "file", None),
        ),
    )

    # apply-indexesコマンド
    apply_indexes_parser = subparsers.add_parser(
        "apply-indexes",
        help="indexes.sql を実行し、検索用インデックスを作成する（load-data 後に実行すると高速）",
    )
    apply_indexes_parser.add_argument(
        "--file",
        help="実行する SQL ファイルのパス（省略時は schemas/indexes.sql）",
    )
    apply_indexes_parser.add_argument(
        "--log-file",
        help="ログ出力先ファイルパス",
    )
    apply_indexes_parser.set_defaults(
        func=lambda args: apply_indexes_cmd(
            log_file=getattr(args, "log_file", None),
            file_path=getattr(args, "file", None),
        ),
    )

    # refresh-statisticsコマンド
    refresh_stats_parser = subparsers.add_parser(
        "refresh-statistics",
        help="統計マテリアライズドビュー（mv_horse_statistics 等）を一括更新する。load-data や日次バッチ後に実行する（psql が使えない環境向け）",
    )
    refresh_stats_parser.add_argument(
        "--log-file",
        help="ログ出力先ファイルパス",
    )
    refresh_stats_parser.set_defaults(
        func=lambda args: refresh_statistics_cmd(
            log_file=getattr(args, "log_file", None)
        ),
    )

    # refresh-backtest-statisticsコマンド
    refresh_bt_parser = subparsers.add_parser(
        "refresh-backtest-statistics",
        help="バックテスト用 MV（mv_payout_normalized, mv_multi_race_trends, mv_backtest_feature_vector, mv_price_drift）を一括更新する",
    )
    refresh_bt_parser.add_argument(
        "--log-file",
        help="ログ出力先ファイルパス",
    )
    refresh_bt_parser.set_defaults(
        func=lambda args: refresh_backtest_statistics_cmd(
            log_file=getattr(args, "log_file", None)
        ),
    )

    # refresh-derivedコマンド
    refresh_derived_parser = subparsers.add_parser(
        "refresh-derived",
        help="派生カラム（interval_days, post_pace_position_4c_ratio, post_speed_figure）を更新する",
    )
    refresh_derived_parser.add_argument(
        "--target",
        choices=[
            "interval_days",
            "post_pace_position_4c_ratio",
            "post_speed_figure",
            "all",
        ],
        default="all",
        help="更新対象のカラム（既定: all）",
    )
    refresh_derived_parser.add_argument(
        "--force",
        action="store_true",
        help="既に値がある行も再計算する（IS NULL 条件を外す）",
    )
    refresh_derived_parser.add_argument(
        "--log-file",
        help="ログ出力先ファイルパス",
    )
    refresh_derived_parser.set_defaults(
        func=lambda args: refresh_derived_cmd(
            log_file=getattr(args, "log_file", None),
            target=getattr(args, "target", "all"),
            force=getattr(args, "force", False),
        ),
    )

    # check-stubsコマンド
    check_parser = subparsers.add_parser(
        "check-stubs",
        help="残留ゴースト（7 日以上 is_stub=TRUE のレコード）を検知して表示",
    )
    check_parser.add_argument(
        "--log-file",
        help="ログ出力先ファイルパス",
    )
    check_parser.set_defaults(
        func=lambda args: check_stubs_cmd(log_file=getattr(args, "log_file", None)),
    )

    # check-integrityコマンド
    integrity_parser = subparsers.add_parser(
        "check-integrity",
        help="DB 内部の整合性チェック（race_date 不一致・重複検知）。--start-date / --end-date 指定時は期間別件数サマリも出力",
    )
    integrity_parser.add_argument(
        "--log-file",
        help="ログ出力先ファイルパス",
    )
    integrity_parser.add_argument(
        "--start-date",
        default=None,
        help="期間別件数サマリの開始日（YYYY-MM-DD）。--end-date と併用",
    )
    integrity_parser.add_argument(
        "--end-date",
        default=None,
        help="期間別件数サマリの終了日（YYYY-MM-DD）。--start-date と併用",
    )
    integrity_parser.set_defaults(
        func=lambda args: check_integrity_cmd(
            log_file=getattr(args, "log_file", None),
            start_date=getattr(args, "start_date", None),
            end_date=getattr(args, "end_date", None),
        ),
    )

    # link-postponedコマンド
    link_parser = subparsers.add_parser(
        "link-postponed",
        help="順延レースの postponed_to_date / original_date を一括設定",
    )
    link_parser.add_argument(
        "--log-file",
        help="ログ出力先ファイルパス",
    )
    link_parser.set_defaults(
        func=lambda args: link_postponed_cmd(
            log_file=getattr(args, "log_file", None),
        ),
    )

    # prune-error-logsコマンド
    prune_error_logs_parser = subparsers.add_parser(
        "prune-error-logs",
        help="error_logs の保持期間ポリシーを適用し、古い行を削除する（既定: 解決済みのみ・90日保持）",
    )
    prune_error_logs_parser.add_argument(
        "--retention-days",
        type=int,
        default=90,
        help="保持日数（n 日より古い行を削除、既定: 90）",
    )
    prune_error_logs_parser.add_argument(
        "--include-unresolved",
        action="store_true",
        help="未解決行も削除対象に含める（通常は推奨しない）",
    )
    prune_error_logs_parser.add_argument(
        "--log-file",
        help="ログ出力先ファイルパス",
    )
    prune_error_logs_parser.set_defaults(
        func=lambda args: prune_error_logs_cmd(
            log_file=getattr(args, "log_file", None),
            retention_days=getattr(args, "retention_days", 90),
            include_unresolved=getattr(args, "include_unresolved", False),
        ),
    )

    # compute-anomalyコマンド
    ca_parser = subparsers.add_parser(
        "compute-anomaly",
        help="DB 上の odds_win_history から異常検知特徴量（8特徴量）を再算出する（JV-Link 不要）",
    )
    ca_parser.add_argument(
        "--start-date",
        default=None,
        help="開始日（YYYY-MM-DD 形式）。省略時は実行日の3日前",
    )
    ca_parser.add_argument(
        "--end-date",
        default=None,
        help="終了日（YYYY-MM-DD 形式）。省略時は実行日の3日後",
    )
    ca_parser.add_argument(
        "--race-id",
        dest="race_id",
        default=None,
        help="特定レースのみ処理（YYYYMMDDJJRR 形式）",
    )
    ca_parser.add_argument(
        "--log-file",
        default="logs/compute-anomaly.log",
        help="ログ出力先ファイルパス（既定: logs/compute-anomaly.log）",
    )
    ca_parser.set_defaults(
        func=lambda args: compute_anomaly(
            start_date=getattr(args, "start_date", None),
            end_date=getattr(args, "end_date", None),
            race_id=getattr(args, "race_id", None),
            log_file=getattr(args, "log_file", None),
        ),
    )

    # load-timeseries-oddsコマンド（Windows専用: JV-Link COM依存）
    if _IS_WINDOWS:
        lto_parser = subparsers.add_parser(
            "load-timeseries-odds",
            help="過去の時系列オッズ（0B41）を日付範囲指定で一括取得し odds_win_history に保存する",
        )
        lto_parser.add_argument(
            "--start-date",
            default=None,
            help="開始日（YYYY-MM-DD 形式）。省略時は実行日の3日前",
        )
        lto_parser.add_argument(
            "--end-date",
            default=None,
            help="終了日（YYYY-MM-DD 形式）。省略時は実行日の3日後",
        )
        lto_parser.add_argument(
            "--with-anomaly",
            action="store_true",
            help="取得後にオッズ異常検知（8特徴量）も算出する",
        )
        lto_parser.add_argument(
            "--force",
            action="store_true",
            help="既に odds_win_history にデータがあるレースもスキップせず再取得する",
        )
        lto_parser.add_argument(
            "--interval",
            type=float,
            default=1.0,
            help="レース間のスリープ秒数（既定: 1.0）。JV-Link への負荷を抑制する",
        )
        lto_parser.add_argument(
            "--log-file",
            default="logs/load-timeseries-odds.log",
            help="ログ出力先ファイルパス（既定: logs/load-timeseries-odds.log）",
        )
        lto_parser.set_defaults(
            func=lambda args: load_timeseries_odds(  # ty: ignore[call-non-callable]
                args.start_date,
                args.end_date,
                log_file=getattr(args, "log_file", None),
                with_anomaly=getattr(args, "with_anomaly", False),
                force=getattr(args, "force", False),
                interval=getattr(args, "interval", 1.0),
            )
        )

    # realtimeコマンド（Windows専用: JV-Link COM依存）
    if _IS_WINDOWS:
        realtime_parser = subparsers.add_parser(
            "realtime",
            help="リアルタイムデータを取得する（速報オッズ・馬体重等）",
        )
        realtime_parser.add_argument(
            "--target-date",
            help="対象日（YYYY-MM-DD形式）。省略時は実行日当日",
        )
        realtime_parser.add_argument(
            "--race-id",
            dest="race_id",
            help="レースID（YYYYMMDDJJRR形式、カンマ区切りで複数指定可）でオンデマンド取得",
        )
        realtime_parser.add_argument(
            "--log-file",
            default="logs/real-time.log",
            help="ログ出力先ファイルパス（既定: logs/real-time.log）",
        )
        realtime_parser.add_argument(
            "--once",
            action="store_true",
            help="ポーリングせず1回だけ実行して終了",
        )
        realtime_parser.add_argument(
            "--poll-end-time",
            default="16:45",
            help="ポーリング終了時刻（HH:MM・JST）。既定 16:45。--once 時は無視",
        )
        realtime_parser.set_defaults(
            func=lambda args: realtime(  # ty: ignore[call-non-callable]
                target_date=getattr(args, "target_date", None),
                race_id=getattr(args, "race_id", None),
                log_file=getattr(args, "log_file", None),
                once=getattr(args, "once", False),
                poll_end_time=getattr(args, "poll_end_time", None),
            ),
        )

    # extract-commentsコマンド
    extract_parser = subparsers.add_parser(
        "extract-comments",
        help="kb_stable_comment からプレフィックスを除去して kb_stable_comment_extracted に格納する",
    )
    extract_parser.add_argument(
        "--race-id",
        default=None,
        help="特定レースのみ処理（YYYYMMDDJJRR 形式）",
    )
    extract_parser.add_argument(
        "--start-date",
        default=None,
        help="開始日（YYYY-MM-DD 形式）。省略時は実行日の3日前",
    )
    extract_parser.add_argument(
        "--end-date",
        default=None,
        help="終了日（YYYY-MM-DD 形式）。省略時は実行日の3日後",
    )
    extract_parser.add_argument(
        "--force",
        action="store_true",
        help="処理済みレースも含めて強制的に再処理する（既存結果を上書き）",
    )
    extract_parser.add_argument(
        "--log-file",
        default="logs/extract-comments.log",
        help="ログ出力先ファイルパス（既定: logs/extract-comments.log）",
    )
    extract_parser.set_defaults(
        func=lambda args: extract_comments(
            race_id=getattr(args, "race_id", None),
            start_date=getattr(args, "start_date", None),
            end_date=getattr(args, "end_date", None),
            force=getattr(args, "force", False),
            log_file=getattr(args, "log_file", None),
        ),
    )

    # analyze-commentsコマンド
    analyze_parser = subparsers.add_parser(
        "analyze-comments",
        help="コメントを LLM で構造化して race_comments_features に格納する",
    )
    analyze_parser.add_argument(
        "--batch",
        action="store_true",
        help="Batch API で処理する（初回バックフィル / 再生成用、コスト 50%% OFF）。--race-id とは併用不可",
    )
    analyze_parser.add_argument(
        "--race-id",
        default=None,
        help="特定レースのみ処理（YYYYMMDDJJRR 形式）",
    )
    analyze_parser.add_argument(
        "--target-column",
        choices=["kb_stable_comment", "nk_stable_comment", "kb_training_analysis"],
        default=None,
        help="特定カラムのみ処理（省略時は全カラム）",
    )
    analyze_parser.add_argument(
        "--start-date",
        default=None,
        help="開始日（YYYY-MM-DD 形式）。省略時は実行日の3日前",
    )
    analyze_parser.add_argument(
        "--end-date",
        default=None,
        help="終了日（YYYY-MM-DD 形式）。省略時は実行日の3日後",
    )
    analyze_parser.add_argument(
        "--prompt-version",
        default=None,
        help="プロンプトバージョン（省略時はデフォルト）",
    )
    analyze_parser.add_argument(
        "--force",
        action="store_true",
        help="処理済みレースも含めて強制的に再処理する（既存結果を上書き）",
    )
    analyze_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="API を呼ばずにプロンプトを確認する",
    )
    analyze_parser.add_argument(
        "--log-file",
        default="logs/analyze-comments.log",
        help="ログ出力先ファイルパス（既定: logs/analyze-comments.log）",
    )
    analyze_parser.set_defaults(
        func=lambda args: analyze_comments(
            race_id=getattr(args, "race_id", None),
            target_column=getattr(args, "target_column", None),
            start_date=getattr(args, "start_date", None),
            end_date=getattr(args, "end_date", None),
            prompt_version=getattr(args, "prompt_version", None),
            force=getattr(args, "force", False),
            dry_run=getattr(args, "dry_run", False),
            batch=getattr(args, "batch", False),
            log_file=getattr(args, "log_file", None),
        ),
    )

    # embed-commentsコマンド
    embed_parser = subparsers.add_parser(
        "embed-comments",
        help="コメントをベクトル化して race_comments_embeddings に格納する",
    )
    embed_parser.add_argument(
        "--race-id",
        default=None,
        help="特定レースのみ処理（YYYYMMDDJJRR 形式）",
    )
    embed_parser.add_argument(
        "--target-column",
        choices=[
            "kb_stable_comment_extracted",
            "nk_stable_comment_extracted",
            "kb_training_analysis",
            "kb_training_brief",
            "nk_training_brief",
        ],
        default=None,
        help="特定カラムのみ処理（省略時は全 5 カラム）",
    )
    embed_parser.add_argument(
        "--start-date",
        default=None,
        help="開始日（YYYY-MM-DD 形式）。省略時は実行日の3日前",
    )
    embed_parser.add_argument(
        "--end-date",
        default=None,
        help="終了日（YYYY-MM-DD 形式）。省略時は実行日の3日後",
    )
    embed_parser.add_argument(
        "--force",
        action="store_true",
        help="処理済みレースも含めて強制的に再処理する（既存結果を上書き）",
    )
    embed_parser.add_argument(
        "--log-file",
        default="logs/embed-comments.log",
        help="ログ出力先ファイルパス（既定: logs/embed-comments.log）",
    )
    embed_parser.set_defaults(
        func=lambda args: embed_comments(
            race_id=getattr(args, "race_id", None),
            target_column=getattr(args, "target_column", None),
            start_date=getattr(args, "start_date", None),
            end_date=getattr(args, "end_date", None),
            force=getattr(args, "force", False),
            log_file=getattr(args, "log_file", None),
        ),
    )

    # admin-uiコマンド
    admin_ui_parser = subparsers.add_parser(
        "admin-ui",
        help="管理 UI サーバーを起動する（FastAPI + HTMX）",
    )
    admin_ui_parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="ポート番号（既定: 環境変数 ADMIN_UI_PORT or 8080）",
    )
    admin_ui_parser.add_argument(
        "--reload",
        action="store_true",
        default=False,
        help="ホットリロードを有効にする（開発用）",
    )
    admin_ui_parser.set_defaults(
        func=lambda args: _run_admin_ui(
            port=getattr(args, "port", None),
            reload=getattr(args, "reload", False),
        ),
    )

    # scrapeコマンド
    scrape_parser = subparsers.add_parser(
        "scrape",
        help="Webサイトからデータをスクレイピングする",
    )
    scrape_parser.add_argument(
        "--source",
        choices=["all", "netkeiba", "keibabook", "nishida"],
        default=os.environ.get("SCRAPE_SOURCE", "all"),
        help="スクレイピング対象（既定: 環境変数 SCRAPE_SOURCE or all）",
    )
    scrape_parser.add_argument(
        "--start-date",
        default=None,
        help="開始日（YYYY-MM-DD 形式）。省略時は実行日の3日前",
    )
    scrape_parser.add_argument(
        "--end-date",
        default=None,
        help="終了日（YYYY-MM-DD 形式）。省略時は実行日の3日後",
    )
    scrape_parser.add_argument(
        "--no-force",
        action="store_true",
        help="未取得分のみ対象とする（既定は既取得分も含めて強制上書き）",
    )
    scrape_parser.add_argument(
        "--skip-vpn",
        action="store_true",
        help="VPN 接続をスキップする（ローカル開発時向け。環境変数 SCRAPE_SKIP_VPN=1 と同等）",
    )
    scrape_parser.add_argument(
        "--no-resume",
        action="store_true",
        help="起動時の自動リカバリを無効化し、既存チェックポイントを削除して新規開始する",
    )
    scrape_parser.add_argument(
        "--no-headless",
        action="store_true",
        help="ブラウザを表示する（ローカル開発時に目視確認用）",
    )
    scrape_parser.add_argument(
        "--log-file",
        default=os.environ.get("SCRAPE_LOG_FILE", "logs/scrape.log"),
        help="ログ出力先ファイルパス（既定: 環境変数 SCRAPE_LOG_FILE or logs/scrape.log）",
    )
    scrape_parser.set_defaults(
        func=lambda args: scrape(
            source=getattr(args, "source", "all"),
            start_date=getattr(args, "start_date", None),
            end_date=getattr(args, "end_date", None),
            no_force=getattr(args, "no_force", False),
            skip_vpn=getattr(args, "skip_vpn", False),
            no_resume=getattr(args, "no_resume", False),
            log_file=getattr(args, "log_file", None),
            headless=not getattr(args, "no_headless", False),
        ),
    )

    args = parser.parse_args()

    try:
        if hasattr(args, "func"):
            args.func(args)
        else:
            parser.print_help()
    except KeyboardInterrupt:
        logging.getLogger(__name__).warning("ユーザーにより中断された")
        raise SystemExit(130)


if __name__ == "__main__":
    main()
