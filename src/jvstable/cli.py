"""コマンドラインインターフェース."""

import argparse
import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv

from jvstable.check_stubs import format_check_stubs_output, run_check_stubs
from jvstable.data_loader import DataLoader, audit_load
from jvstable.database import (
    create_engine_from_env,
    init_database_schema,
    refresh_pedigree_closure,
    seed_code_masters,
)

# プロジェクトルートの.envファイルを読み込む
_project_root = Path(__file__).parent.parent.parent
load_dotenv(dotenv_path=_project_root / ".env")

# ログレベル: 環境変数 LOG_LEVEL でターミナル出力レベルを切り替え（DEBUG, INFO, WARNING, ERROR）
_LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
_CONSOLE_LEVEL = getattr(logging, _LOG_LEVEL, logging.INFO)
_LOG_FORMAT = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"

# ルートロガーを DEBUG に設定し、ハンドラごとにレベルを振り分ける
_root_logger = logging.getLogger()
_root_logger.setLevel(logging.DEBUG)

# コンソール（StreamHandler）: 既存のハンドラをクリアして明示的に追加
_root_logger.handlers.clear()
_console_handler = logging.StreamHandler()
_console_handler.setLevel(_CONSOLE_LEVEL)
_console_handler.setFormatter(logging.Formatter(_LOG_FORMAT))
_root_logger.addHandler(_console_handler)

logger = logging.getLogger(__name__)

# 3年（うるう年含め約1096日以上で警告）
_DAYS_3_YEARS = 1096

# ログファイルの既定値（--log-file 未指定時に使用）
_DEFAULT_LOG_FILE = _project_root / "logs" / "jvstable.log"


def _add_log_file_handler(log_file: str | Path | None) -> None:
    """--log-file で指定されたパス（または既定値）に FileHandler を追加する.

    同一パスに既に FileHandler が付いている場合は追加しない（重複ログを防ぐ）。
    """
    path: Path | None = None
    if log_file:
        path = Path(log_file)
    else:
        path = _DEFAULT_LOG_FILE
    if not path:
        return
    path = path.resolve()
    root = logging.getLogger()
    # 既に同じパスの FileHandler があれば追加しない
    for h in root.handlers:
        if (
            isinstance(h, logging.FileHandler)
            and Path(h.baseFilename).resolve() == path
        ):
            return
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setLevel(logging.DEBUG)
    handler.setFormatter(
        logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    )
    root.setLevel(logging.DEBUG)
    root.addHandler(handler)
    logger.info("ログをファイルに出力します: %s（DEBUG 以上を記録）", path)


def _init_db_preserve_data(args: argparse.Namespace) -> bool:
    """init-db の preserve_data を決定する。--reset 指定時は常に False（完全初期化）。"""
    if getattr(args, "reset", False):
        return False
    return bool(getattr(args, "preserve_data", False))


def init_db(
    log_file: str | None = None,
    preserve_data: bool = False,
    seed_code_masters_flag: bool = False,
) -> None:
    """データベーススキーマを初期化.

    デフォルトでは既存テーブルを DROP してから再作成する（データは消える）。
    --preserve-data を付けると既存データを残し、存在しないテーブルのみ作成する。
    --seed-code-masters を付けるとスキーマ初期化後に code_masters のシードを投入する。
    """
    _add_log_file_handler(log_file)
    if preserve_data:
        logger.info("データベーススキーマを初期化しています（既存データは残します）...")
    else:
        logger.info(
            "データベーススキーマを初期化しています（既存テーブル・データを削除して再作成）..."
        )
    engine = create_engine_from_env()
    init_database_schema(engine, reset_data=not preserve_data)
    logger.info("データベーススキーマの初期化が完了しました")
    if seed_code_masters_flag:
        logger.info("code_masters シードを投入しています...")
        seed_code_masters(engine)
        logger.info("code_masters シードの投入が完了しました")


def load_data(
    start_date: str,
    end_date: str,
    courses: str | None = None,
    log_file: str | None = None,
    *,
    phase: Literal["masters", "races", "odds"] = "races",
    setup: bool = False,
) -> None:
    """
    データを取得して保存.

    Args:
        start_date: 開始日（YYYY-MM-DD形式）
        end_date: 終了日（YYYY-MM-DD形式）
        courses: 競馬場コード（カンマ区切りの文字列、例: "01,02,03"）
        log_file: ログ出力先ファイルパス（省略時はコンソールのみ）
        phase: "masters"=マスタのみ（DIFF→DIFN）,
               "races"=レース・出走馬のみ（RACE。既定）,
               "odds"=オッズ・払戻・票数のみ（RACE）
        setup: True の場合、RACE をセットアップデータ（option=4）で取得する。
               初回構築時に推奨。全履歴を一括ストリームし、保持期間制限を避けつつ整合性を確保できる。
    """
    _add_log_file_handler(log_file)
    try:
        start = datetime.strptime(start_date, "%Y-%m-%d").date()
        end = datetime.strptime(end_date, "%Y-%m-%d").date()
    except ValueError as e:
        logger.error("日付の形式が正しくありません: %s", e)
        return

    course_list = None
    if courses:
        course_list = [c.strip() for c in courses.split(",")]

    if (end - start).days > _DAYS_3_YEARS:
        logger.warning(
            "指定期間が3年を超えています（%s ～ %s）。"
            "初回フルロードは3年分ずつ分割実行することを推奨します。",
            start_date,
            end_date,
        )

    loader = DataLoader()
    loader.load_race_data(
        start,
        end,
        course_list,
        phase=phase,
        use_setup_for_race=setup,
    )


def seed_code_masters_cmd(log_file: str | None = None) -> None:
    """code_masters テーブルにシードデータを投入する（冪等）。"""
    _add_log_file_handler(log_file)
    logger.info("code_masters シードを投入しています...")
    engine = create_engine_from_env()
    seed_code_masters(engine)
    logger.info("code_masters シードの投入が完了しました")


def refresh_pedigree_cmd(log_file: str | None = None) -> None:
    """pedigree_closure テーブルを再構築する（horses の sire_cd / dam_cd から5代まで閉包を生成）。"""
    _add_log_file_handler(log_file)
    logger.info("pedigree_closure を再構築しています...")
    engine = create_engine_from_env()
    refresh_pedigree_closure(engine)
    logger.info("pedigree_closure の再構築が完了しました")


def check_stubs_cmd(log_file: str | None = None) -> None:
    """
    残留ゴースト（3 日以上 is_stub=TRUE）を検知して出力する.

    Args:
        log_file: ログ出力先ファイルパス（省略時は既定の logs/jvstable.log）
    """
    _add_log_file_handler(log_file)
    engine = create_engine_from_env()
    data = run_check_stubs(engine)
    print(format_check_stubs_output(data))


def audit_load_cmd(
    log_file: str | None = None,
    progress_key: str | None = None,
) -> None:
    """
    直近（または指定キー）の phase=races ロードの処理件数とDB件数を照合する.

    進捗ファイル（logs/load_progress.json）に record_count_by_spec が保存されている
    run について、同じ期間のDB件数と比較し、一致しない場合は終了コード 1 で終了する。
    """
    _add_log_file_handler(log_file)
    engine = create_engine_from_env()
    result = audit_load(engine, progress_key=progress_key)

    if result.get("error"):
        print(result["error"])
        raise SystemExit(1)

    key = result.get("key", "")
    start_date = result.get("start_date", "")
    end_date = result.get("end_date", "")
    ra = result.get("RA", {})
    se = result.get("SE", {})
    all_ok = result.get("all_ok", False)

    print(f"監査対象: key={key}, {start_date} ～ {end_date}")
    print(
        f"  RA(races):     期待={ra.get('expected')} / 実件数={ra.get('actual')}  "
        f"{'OK' if ra.get('ok') else '不一致'}"
    )
    print(
        f"  SE(race_entries): 期待={se.get('expected')} / 実件数={se.get('actual')}  "
        f"{'OK' if se.get('ok') else '不一致'}"
    )
    print("結果:", "一致" if all_ok else "不一致あり")
    if not all_ok:
        raise SystemExit(1)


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
        "--reset",
        action="store_true",
        help="完全初期化（public 内のテーブル・ビュー・MV をすべて DROP してから再作成）。指定しない場合のデフォルト動作と同じだが、意図を明示するために指定できる",
    )
    init_parser.add_argument(
        "--preserve-data",
        action="store_true",
        help="既存データを残す（テーブルが無い場合のみ作成）。--reset と同時指定時は --reset が優先される",
    )
    init_parser.add_argument(
        "--seed-code-masters",
        action="store_true",
        help="スキーマ初期化後に code_masters のシードを投入する（冪等）",
    )
    init_parser.set_defaults(
        func=lambda args: init_db(
            log_file=getattr(args, "log_file", None),
            preserve_data=_init_db_preserve_data(args),
            seed_code_masters_flag=getattr(args, "seed_code_masters", False),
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
        choices=["masters", "races", "odds"],
        default="races",
        help="実行する段階: masters=マスタのみ, races=レース・出走馬のみ（既定）, odds=オッズ・払戻・票数のみ",
    )
    load_parser.add_argument(
        "--setup",
        action="store_true",
        help="RACE をセットアップデータ（option=4）で取得する。初回構築時に推奨。全履歴を一括取得し、保持期間制限を避けつつ整合性を確保する",
    )
    load_parser.set_defaults(
        func=lambda args: load_data(
            args.start_date,
            args.end_date,
            args.courses,
            log_file=getattr(args, "log_file", None),
            phase=getattr(args, "phase", "races"),
            setup=getattr(args, "setup", False),
        )
    )

    # seed-code-mastersコマンド
    seed_cm_parser = subparsers.add_parser(
        "seed-code-masters",
        help="code_masters にシードデータを投入する（冪等。init-db のあとや更新時に実行可能）",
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

    # check-stubsコマンド
    check_parser = subparsers.add_parser(
        "check-stubs",
        help="残留ゴースト（3 日以上 is_stub=TRUE のレコード）を検知して表示",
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
        help="直近の phase=races ロードの処理件数とDB件数を照合する（全件登録の監査）",
    )
    audit_parser.add_argument(
        "--log-file",
        help="ログ出力先ファイルパス",
    )
    audit_parser.add_argument(
        "--progress-key",
        help="進捗キーを指定（未指定時は直近の races 完了 run を照合）",
    )
    audit_parser.set_defaults(
        func=lambda args: audit_load_cmd(
            log_file=getattr(args, "log_file", None),
            progress_key=getattr(args, "progress_key", None),
        ),
    )

    args = parser.parse_args()

    if hasattr(args, "func"):
        args.func(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
