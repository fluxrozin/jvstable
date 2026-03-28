"""error_logs テーブルへの書き込みヘルパー.

ETL 処理中の Fail-Soft エラーを DB に記録する。
この関数自体が例外を投げてはならない（Fail-Soft の Fail-Soft）。
DB 接続が利用できない場合は logger にフォールバックする。
"""

from __future__ import annotations

import json
import logging
import traceback
from typing import Any, Optional

from sqlalchemy import text
from sqlalchemy.engine import Connection

logger = logging.getLogger(__name__)


def log_etl_error(
    conn: Optional[Connection],
    *,
    process_name: str,
    error_type: str,
    error_message: str,
    severity_level: str = "WARNING",
    source_table: Optional[str] = None,
    source_record_id: Optional[str] = None,
    error_data: Optional[dict[str, Any]] = None,
    stack_trace: Optional[str] = None,
) -> None:
    """error_logs テーブルに 1 行 INSERT する.

    conn が None または INSERT に失敗した場合は logger.warning にフォールバックする。

    Args:
        conn: DB 接続。None の場合は logger のみに出力する。
        process_name: エラー発生元の関数・モジュール名（例: "upsert_dm_mining"）
        error_type: エラー種別（例: "MissingReference", "ParseFailure"）
        error_message: 人が読めるエラーメッセージ
        severity_level: "INFO", "WARNING", "ERROR" のいずれか（デフォルト: "WARNING"）
        source_table: 関連テーブル名（例: "dm_mining_predictions"）
        source_record_id: 関連レコードの識別子（例: race_id）
        error_data: 追加コンテキスト（JSONB として格納）
        stack_trace: スタックトレース文字列
    """
    if conn is None:
        _fallback_log(
            process_name,
            error_type,
            error_message,
            severity_level,
            source_table,
            source_record_id,
            error_data,
        )
        return

    try:
        conn.execute(
            text("""
                INSERT INTO error_logs
                    (process_name, error_type, severity_level,
                     error_message, stack_trace,
                     source_table, source_record_id, error_data)
                VALUES
                    (:process_name, :error_type, :severity_level,
                     :error_message, :stack_trace,
                     :source_table, :source_record_id, :error_data)
            """),
            {
                "process_name": process_name,
                "error_type": error_type,
                "severity_level": severity_level,
                "error_message": error_message,
                "stack_trace": stack_trace,
                "source_table": source_table,
                "source_record_id": source_record_id,
                "error_data": json.dumps(error_data, ensure_ascii=False)
                if error_data
                else None,
            },
        )
    except Exception:
        # error_logs への書き込み自体が失敗 → logger にフォールバック
        logger.debug("error_logs への INSERT に失敗: %s", traceback.format_exc())
        _fallback_log(
            process_name,
            error_type,
            error_message,
            severity_level,
            source_table,
            source_record_id,
            error_data,
        )


def upsert_etl_error(
    conn: Optional[Connection],
    *,
    process_name: str,
    error_type: str,
    error_message: str,
    severity_level: str = "WARNING",
    source_table: Optional[str] = None,
    error_data: Optional[dict[str, Any]] = None,
) -> None:
    """同一キーの未解決行があれば UPDATE、なければ INSERT する.

    定期実行される監査コマンド（check-integrity / check-stubs）向け。
    同じ問題が毎日記録されてテーブルが肥大化するのを防ぐ。

    重複排除キー: (process_name, error_type, source_table) かつ resolved_at IS NULL。
    既存行が見つかった場合は error_message / error_data / occurred_at を最新に更新する。

    Args:
        conn: DB 接続。None の場合は logger のみに出力する。
        process_name: エラー発生元の関数・モジュール名
        error_type: エラー種別
        error_message: 人が読めるエラーメッセージ
        severity_level: "INFO", "WARNING", "ERROR" のいずれか
        source_table: 関連テーブル名
        error_data: 追加コンテキスト（JSONB として格納）
    """
    if conn is None:
        _fallback_log(
            process_name,
            error_type,
            error_message,
            severity_level,
            source_table,
            None,
            error_data,
        )
        return

    error_data_json = json.dumps(error_data, ensure_ascii=False) if error_data else None

    try:
        updated = conn.execute(
            text("""
                UPDATE error_logs
                SET error_message  = :error_message,
                    error_data     = :error_data,
                    severity_level = :severity_level,
                    occurred_at    = CURRENT_TIMESTAMP
                WHERE process_name = :process_name
                  AND error_type   = :error_type
                  AND COALESCE(source_table, '') = COALESCE(:source_table, '')
                  AND resolved_at IS NULL
            """),
            {
                "process_name": process_name,
                "error_type": error_type,
                "error_message": error_message,
                "severity_level": severity_level,
                "source_table": source_table,
                "error_data": error_data_json,
            },
        ).rowcount

        if not updated:
            conn.execute(
                text("""
                    INSERT INTO error_logs
                        (process_name, error_type, severity_level,
                         error_message, source_table, error_data)
                    VALUES
                        (:process_name, :error_type, :severity_level,
                         :error_message, :source_table, :error_data)
                """),
                {
                    "process_name": process_name,
                    "error_type": error_type,
                    "severity_level": severity_level,
                    "error_message": error_message,
                    "source_table": source_table,
                    "error_data": error_data_json,
                },
            )
    except Exception:
        logger.debug("error_logs への upsert に失敗: %s", traceback.format_exc())
        _fallback_log(
            process_name,
            error_type,
            error_message,
            severity_level,
            source_table,
            None,
            error_data,
        )


def log_etl_error_batch(
    conn: Optional[Connection],
    *,
    process_name: str,
    error_type: str,
    error_message: str,
    severity_level: str = "WARNING",
    source_table: Optional[str] = None,
    record_ids: Optional[list[str]] = None,
    error_data: Optional[dict[str, Any]] = None,
) -> None:
    """複数レコードに関するエラーを 1 行にまとめて記録する.

    個別の record_id ごとに INSERT するとパフォーマンスに影響するため、
    record_ids リストを error_data に含めて 1 行で記録する。

    Args:
        conn: DB 接続。None の場合は logger のみに出力する。
        process_name: エラー発生元
        error_type: エラー種別
        error_message: エラーメッセージ
        severity_level: 重要度
        source_table: 関連テーブル名
        record_ids: 関連レコード ID のリスト
        error_data: 追加コンテキスト
    """
    merged_data = dict(error_data) if error_data else {}
    if record_ids:
        merged_data["record_ids"] = record_ids

    log_etl_error(
        conn,
        process_name=process_name,
        error_type=error_type,
        error_message=error_message,
        severity_level=severity_level,
        source_table=source_table,
        source_record_id=f"{len(record_ids)} 件" if record_ids else None,
        error_data=merged_data if merged_data else None,
    )


def _fallback_log(
    process_name: str,
    error_type: str,
    error_message: str,
    severity_level: str,
    source_table: Optional[str],
    source_record_id: Optional[str],
    error_data: Optional[dict[str, Any]],
) -> None:
    """DB に書けないとき logger にフォールバックする."""
    parts = [
        f"[error_logs fallback] {error_type}: {error_message}",
        f"process={process_name}",
    ]
    if source_table:
        parts.append(f"table={source_table}")
    if source_record_id:
        parts.append(f"record_id={source_record_id}")
    if error_data:
        parts.append(f"data={error_data}")
    msg = " | ".join(parts)
    if severity_level == "ERROR":
        logger.error(msg)
    else:
        logger.warning(msg)
