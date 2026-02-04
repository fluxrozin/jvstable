"""コマンドラインインターフェース."""

import argparse

from jvstable.data_loader import DataLoader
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

from .audit import audit_load_cmd
from .check_stubs import check_stubs_cmd
from .init_db import init_db
from .load_data import load_data
from .seed import (
    apply_indexes_cmd,
    apply_views_cmd,
    refresh_pedigree_cmd,
    refresh_statistics_cmd,
    seed_code_masters_cmd,
)

__all__ = [
    # main
    "main",
    # コマンド関数
    "init_db",
    "load_data",
    "seed_code_masters_cmd",
    "refresh_pedigree_cmd",
    "apply_views_cmd",
    "apply_indexes_cmd",
    "refresh_statistics_cmd",
    "check_stubs_cmd",
    "audit_load_cmd",
    # テスト互換性のための再エクスポート
    "create_engine_from_env",
    "init_database_schema",
    "seed_code_masters",
    "run_check_stubs",
    "format_check_stubs_output",
    "DataLoader",
]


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
        "--no-seed-code-masters",
        action="store_false",
        dest="seed_code_masters",
        default=True,
        help="スキーマ初期化後に code_masters のシードを投入しない（デフォルトは投入する）",
    )
    init_parser.set_defaults(
        func=lambda args: init_db(
            log_file=getattr(args, "log_file", None),
            seed_code_masters_flag=getattr(args, "seed_code_masters", True),
        )
    )

    # load-dataコマンド
    load_parser = subparsers.add_parser("load-data", help="データを取得して保存")
    load_parser.add_argument(
        "--start-date",
        required=True,
        help="開始日（YYYY-MM-DD形式）",
    )
    load_parser.add_argument(
        "--end-date",
        required=True,
        help="終了日（YYYY-MM-DD形式）",
    )
    load_parser.add_argument(
        "--courses",
        help="競馬場コード（カンマ区切り）",
    )
    load_parser.add_argument(
        "--log-file",
        help="ログ出力先ファイルパス",
    )
    load_parser.add_argument(
        "--phase",
        choices=["masters", "races", "odds", "mining"],
        default=None,
        help="実行する段階: 省略時はレース・出走馬→オッズ→マイニングを一連で実行, masters=マスタのみ, races=レース・出走馬のみ, odds=オッズ・払戻・票数のみ, mining=マイニング予想のみ",
    )
    load_parser.add_argument(
        "--setup",
        action="store_true",
        help="RACE およびマスタ（DIFF/DIFN）をセットアップデータ（option=4）で取得する。初回構築時に推奨。全履歴を一括取得し、保持期間制限を避けつつ整合性を確保する",
    )
    load_parser.add_argument(
        "--incremental",
        action="store_true",
        help="DB の水準（etl_watermarks または races.date の最大日付）以降のみ取得する。空 DB の場合はエラー。--end-date は必須。",
    )
    load_parser.set_defaults(
        func=lambda args: load_data(
            args.start_date,
            args.end_date,
            args.courses,
            log_file=getattr(args, "log_file", None),
            phase=getattr(args, "phase", None),
            setup=getattr(args, "setup", False),
            incremental=getattr(args, "incremental", False),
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

    # refresh-pedigreeコマンド（手動実行用。load-data --phase masters のときは自動実行される）
    refresh_pedigree_parser = subparsers.add_parser(
        "refresh-pedigree",
        help="pedigree_closure を再構築する（手動用）。load-data --phase masters 実行時は自動で実行される。閉包だけ再構築したいときに使用",
    )
    refresh_pedigree_parser.add_argument(
        "--log-file",
        help="ログ出力先ファイルパス",
    )
    refresh_pedigree_parser.set_defaults(
        func=lambda args: refresh_pedigree_cmd(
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

    # audit-loadコマンド
    audit_parser = subparsers.add_parser(
        "audit-load",
        help="直近の指定 phase ロードの処理件数とDB件数を照合する（races/odds/masters/mining）",
    )
    audit_parser.add_argument(
        "--log-file",
        help="ログ出力先ファイルパス",
    )
    audit_parser.add_argument(
        "--progress-key",
        help="進捗キーを指定（未指定時は直近の指定 phase 完了 run を照合）",
    )
    audit_parser.add_argument(
        "--phase",
        choices=["races", "odds", "masters", "mining"],
        default="races",
        help="照合対象の phase（既定: races）",
    )
    audit_parser.set_defaults(
        func=lambda args: audit_load_cmd(
            log_file=getattr(args, "log_file", None),
            progress_key=getattr(args, "progress_key", None),
            phase=getattr(args, "phase", "races"),
        ),
    )

    args = parser.parse_args()

    if hasattr(args, "func"):
        args.func(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
