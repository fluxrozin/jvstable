"""コマンドラインインターフェース."""

import argparse
import json
import logging
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv

from jvstable.check_stubs import format_check_stubs_output, run_check_stubs
from jvstable.data_loader import DataLoader
from jvstable.database import (
    create_engine_from_env,
    init_database_schema,
    refresh_all_statistics,
    refresh_pedigree_closure,
    run_sql_file,
    seed_code_masters,
)
from jvstable.orchestration.metrics import METRICS_PREFIX as _METRICS_PREFIX
from jvstable.orchestration.progress import audit_load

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

# 5年（うるう年含め約1826日以上で警告）
_DAYS_5_YEARS = 1826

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


def init_db(
    log_file: str | None = None,
    seed_code_masters_flag: bool = True,
) -> None:
    """データベーススキーマを初期化.

    常に既存テーブル・ビュー・マテリアライズドビューを DROP してから init.sql を再実行する（完全初期化。既存データは消える）。
    デフォルトでスキーマ初期化後に code_masters のシードを投入する。--no-seed-code-masters を付けると投入しない。
    """
    _add_log_file_handler(log_file)
    logger.info(
        "データベーススキーマを初期化しています（既存テーブル・データを削除して再作成）..."
    )
    engine = create_engine_from_env()
    init_database_schema(engine, reset_data=True)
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
    phase: Literal["masters", "races", "odds", "mining"] | None = None,
    setup: bool = False,
    incremental: bool = False,
) -> None:
    """
    データを取得して保存.

    Args:
        start_date: 開始日（YYYY-MM-DD形式。--incremental 時は RACE 系で無視され DB の最大日付以降となる）
        end_date: 終了日（YYYY-MM-DD形式。--incremental 時も必須）
        courses: 競馬場コード（カンマ区切りの文字列、例: "01,02,03"）
        log_file: ログ出力先ファイルパス（省略時はコンソールのみ）
        phase: None=レース・出走馬→オッズ→マイニングを一連で実行（既定）,
               "masters"=マスタのみ（DIFF→DIFN）,
               "races"=レース・出走馬のみ（RACE）,
               "odds"=オッズ・払戻・票数のみ（RACE）,
               "mining"=マイニング予想のみ（MING）
        setup: True の場合、RACE およびマスタ（DIFF/DIFN）をセットアップデータ（option=4）で取得する。
               初回構築時に推奨。全履歴を一括ストリームし、保持期間制限を避けつつ整合性を確保できる。
        incremental: True の場合、DB の水準（etl_watermarks または races.date MAX）以降のみ取得する。空 DB ではエラー。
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

    if (end - start).days > _DAYS_5_YEARS:
        logger.warning(
            "指定期間が5年を超えています（%s ～ %s）。"
            "初回フルロードは5年ずつ分割実行することを推奨します。",
            start_date,
            end_date,
        )

    loader = DataLoader()
    run_start = time.monotonic()
    phase_results: list[dict] = []
    try:
        if phase is None:
            # フェーズ未指定: races → odds → mining を一連で実行する（masters は含めない）
            for ph in ("races", "odds", "mining"):
                r = loader.load_race_data(
                    start,
                    end,
                    course_list,
                    phase=ph,
                    use_setup_for_race=setup,
                    incremental=incremental,
                )
                if r is not None:
                    phase_results.append(r)
        else:
            r = loader.load_race_data(
                start,
                end,
                course_list,
                phase=phase,
                use_setup_for_race=setup,
                incremental=incremental,
            )
            if r is not None:
                phase_results.append(r)
        run_elapsed = time.monotonic() - run_start
        merged_rcs: dict[str, int] = {}
        for p in phase_results:
            for spec, n in (p.get("record_count_by_spec") or {}).items():
                merged_rcs[spec] = merged_rcs.get(spec, 0) + n
        run_summary = {
            "event": "run_summary",
            "elapsed_sec": round(run_elapsed, 2),
            "phases": [p["phase"] for p in phase_results],
            "record_count_by_spec": merged_rcs,
            "start_date": str(start),
            "end_date": str(end),
            "incremental": incremental,
        }
        logger.info(
            "%s%s", _METRICS_PREFIX, json.dumps(run_summary, ensure_ascii=False)
        )
    except ValueError as e:
        if incremental and "初回は" in str(e):
            logger.error("%s", e)
        else:
            raise
    except Exception:
        logger.exception("load_race_data で未処理の例外が発生したため終了する")
        raise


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


def apply_views_cmd(
    log_file: str | None = None,
    file_path: str | Path | None = None,
) -> None:
    """views.sql を実行し、分析用ビュー・統計マテリアライズドビューを作成または更新する。"""
    _add_log_file_handler(log_file)
    path = (
        file_path if file_path is not None else _project_root / "schemas" / "views.sql"
    )
    logger.info("ビューを適用しています: %s", path)
    engine = create_engine_from_env()
    run_sql_file(engine, path)
    logger.info("ビューの適用が完了しました")


def apply_indexes_cmd(
    log_file: str | None = None,
    file_path: str | Path | None = None,
) -> None:
    """indexes.sql を実行し、検索用インデックスを作成する。"""
    _add_log_file_handler(log_file)
    path = (
        file_path
        if file_path is not None
        else _project_root / "schemas" / "indexes.sql"
    )
    logger.info("インデックスを適用しています: %s", path)
    engine = create_engine_from_env()
    run_sql_file(engine, path)
    logger.info("インデックスの適用が完了しました")


def refresh_statistics_cmd(log_file: str | None = None) -> None:
    """統計マテリアライズドビュー（mv_horse_statistics 等）を一括更新する。"""
    _add_log_file_handler(log_file)
    logger.info("統計マテリアライズドビューを更新しています...")
    engine = create_engine_from_env()
    refresh_all_statistics(engine)
    logger.info("統計マテリアライズドビューの更新が完了しました")


def check_stubs_cmd(log_file: str | None = None) -> None:
    """
    残留ゴースト（7 日以上 is_stub=TRUE）を検知して出力する.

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
    phase: str = "races",
) -> None:
    """
    直近（または指定キー）の指定 phase ロードの処理件数とDB件数を照合する.

    進捗ファイル（logs/load_progress.json）に record_count_by_spec が保存されている
    run について、同じ期間のDB件数と比較する。phase=races で不一致の場合は終了コード 1。
    """
    _add_log_file_handler(log_file)
    engine = create_engine_from_env()
    result = audit_load(engine, progress_key=progress_key, phase=phase)

    if result.get("error"):
        print(result["error"])
        raise SystemExit(1)

    result_phase = result.get("phase", phase)
    key = result.get("key", "")
    start_date = result.get("start_date") or "—"
    end_date = result.get("end_date") or "—"
    all_ok = result.get("all_ok", False)

    print(f"監査対象: phase={result_phase}, key={key}, {start_date} ～ {end_date}")
    if result_phase == "masters":
        print(
            "  （期待＝処理したレコード数、実件数＝DBのユニーク件数。同一キーが複数回送られるため期待＞実件数になり得る）"
        )
        um = result.get("UM", {})
        ks = result.get("KS", {})
        ch = result.get("CH", {})
        bn = result.get("BN", {})
        br = result.get("BR", {})
        print(f"  UM(horses):    期待={um.get('expected')} / 実件数={um.get('actual')}")
        print(f"  KS(jockeys):   期待={ks.get('expected')} / 実件数={ks.get('actual')}")
        print(f"  CH(trainers):  期待={ch.get('expected')} / 実件数={ch.get('actual')}")
        print(f"  BN(owners):    期待={bn.get('expected')} / 実件数={bn.get('actual')}")
        print(f"  BR(breeders):  期待={br.get('expected')} / 実件数={br.get('actual')}")
    elif result_phase == "races":
        ra = result.get("RA", {})
        se = result.get("SE", {})
        print(
            f"  RA(races):     期待={ra.get('expected')} / 実件数={ra.get('actual')}  "
            f"{'OK' if ra.get('ok') else '不一致'}"
        )
        print(
            f"  SE(race_entries): 期待={se.get('expected')} / 実件数={se.get('actual')}  "
            f"{'OK' if se.get('ok') else '不一致'}"
        )
    elif result_phase == "mining":
        dm = result.get("DM", {})
        tm = result.get("TM", {})
        print(
            f"  DM(dm_mining_predictions): 期待={dm.get('expected')} / 実件数={dm.get('actual')}  "
            f"{'OK' if dm.get('ok') else '不一致'}"
        )
        print(
            f"  TM(tm_mining_predictions): 期待={tm.get('expected')} / 実件数={tm.get('actual')}  "
            f"{'OK' if tm.get('ok') else '不一致'}"
        )
    else:
        # phase == "odds": 参考表示（1レコード→複数行のため厳密一致は求めない）
        expected = result.get("expected") or {}
        actual = result.get("actual") or {}
        print(
            "  期待（処理レコード数）: O1=%s, O2=%s, O3=%s, O4=%s, HR=%s, H1=%s"
            % (
                expected.get("O1"),
                expected.get("O2"),
                expected.get("O3"),
                expected.get("O4"),
                expected.get("HR"),
                expected.get("H1"),
            )
        )
        print(
            "  実件数（DB）: odds=%s, odds_win_history=%s, payouts=%s, ticket_counts=%s"
            % (
                actual.get("odds"),
                actual.get("odds_win_history"),
                actual.get("payouts"),
                actual.get("ticket_counts"),
            )
        )
    if result_phase == "masters":
        print(
            "結果: 参考（UPSERTのため期待と実件数は一致しないことがある。終了コード 0）"
        )
    else:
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
