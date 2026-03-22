"""check-integrity / link-postponed コマンド."""

from __future__ import annotations

import logging
from datetime import datetime

from jvstable.cli._common import add_log_file_handler
from sqlalchemy import text

from jvstable.infra.database import create_engine_from_env
from jvstable.loaders.races import link_postponed_races
from jvstable.orchestration.audit import check_integrity, format_integrity_output

logger = logging.getLogger(__name__)


def check_integrity_cmd(
    log_file: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> None:
    """DB 内部の整合性チェックを実行し、結果を出力する.

    不整合が検出された場合は終了コード 1 で終了する。
    --start-date / --end-date を指定すると期間別件数サマリも出力する。

    Args:
        log_file: ログ出力先ファイルパス（省略時は既定の logs/jvstable.log）
        start_date: 件数サマリの開始日（YYYY-MM-DD）
        end_date: 件数サマリの終了日（YYYY-MM-DD）
    """
    add_log_file_handler(log_file)

    parsed_start = None
    parsed_end = None
    if start_date is not None and end_date is not None:
        try:
            parsed_start = datetime.strptime(start_date, "%Y-%m-%d").date()
            parsed_end = datetime.strptime(end_date, "%Y-%m-%d").date()
        except ValueError:
            print(f"日付の形式が不正である（YYYY-MM-DD）: {start_date}, {end_date}")
            raise SystemExit(1)

    engine = create_engine_from_env()
    result = check_integrity(engine, start_date=parsed_start, end_date=parsed_end)
    output = format_integrity_output(result)
    print(output)
    logger.info("check-integrity 実行完了 all_ok=%s", result["all_ok"])

    if not result["all_ok"]:
        raise SystemExit(1)


def link_postponed_cmd(log_file: str | None = None) -> None:
    """順延レースの postponed_to_date / original_date を一括設定する.

    CANCELLED ↔ SCHEDULED/COMPLETED のペアを検出してリンクする。
    """
    add_log_file_handler(log_file)
    engine = create_engine_from_env()
    with engine.begin() as conn:
        count = link_postponed_races(conn)
    if count > 0:
        print(f"順延リンクを {count} ペア設定した。")
    else:
        print("順延リンクの対象ペアなし。")


def prune_error_logs_cmd(
    log_file: str | None = None,
    *,
    retention_days: int = 90,
    include_unresolved: bool = False,
) -> None:
    """error_logs の保持期間ポリシーを適用し、古い行を削除する.

    既定では「解決済み」の古い行のみを削除する。

    Args:
        log_file: ログ出力先ファイルパス（省略時は既定の logs/jvstable.log）
        retention_days: 保持日数（n 日より古い行を削除）
        include_unresolved: True のとき未解決行も削除対象に含める
    """
    if retention_days < 1:
        print(f"--retention-days は 1 以上を指定すること: {retention_days}")
        raise SystemExit(1)

    add_log_file_handler(log_file)
    engine = create_engine_from_env()

    with engine.begin() as conn:
        deleted = conn.execute(
            text(
                """
                WITH deleted AS (
                    DELETE FROM error_logs
                    WHERE occurred_at < CURRENT_TIMESTAMP - make_interval(days => :retention_days)
                      AND (:include_unresolved OR resolved_at IS NOT NULL)
                    RETURNING 1
                )
                SELECT COUNT(*) AS deleted_count
                FROM deleted
                """
            ),
            {
                "retention_days": retention_days,
                "include_unresolved": include_unresolved,
            },
        ).scalar_one()

    scope = "未解決を含む全件" if include_unresolved else "解決済みのみ"
    print(
        "error_logs をクリーンアップした。"
        f"削除件数: {deleted} 件（保持: {retention_days} 日 / 対象: {scope}）"
    )
    logger.info(
        "prune-error-logs 実行完了 deleted=%s retention_days=%s include_unresolved=%s",
        deleted,
        retention_days,
        include_unresolved,
    )
