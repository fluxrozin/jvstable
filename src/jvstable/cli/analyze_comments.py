"""analyze-comments CLI コマンド.

race_entries_extra のコメントを LLM（OpenAI API）で構造化し、
race_comments_features に格納する。

通常モード（日次更新）と Batch API モード（初回バックフィル / 再生成）
の 2 つの動作モードを持つ。

Docker コンテナ（ml-pipeline）またはローカル環境で実行可能。
"""

from __future__ import annotations

import logging
import sys
from datetime import date

from ._common import add_log_file_handler

logger = logging.getLogger(__name__)


def analyze_comments(
    *,
    race_id: str | None = None,
    target_column: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    prompt_version: str | None = None,
    force: bool = False,
    dry_run: bool = False,
    batch: bool = False,
    log_file: str | None = None,
) -> int:
    """コメント構造化パイプラインを実行する.

    Args:
        race_id: 特定レースのみ処理（batch=True 時は無視される）
        target_column: 特定カラムのみ処理
        start_date: 開始日（YYYY-MM-DD）。該当日以降を対象
        end_date: 終了日（YYYY-MM-DD）。該当日以前を対象
        prompt_version: プロンプトバージョン（省略時はデフォルト）
        force: 処理済みレースも含めて強制再処理する
        dry_run: API を呼ばずにプロンプトを確認
        batch: Batch API で処理する（初回バックフィル / 再生成用）
        log_file: ログ出力先ファイルパス

    Returns:
        終了コード（0: 成功, 1: 失敗）
    """
    add_log_file_handler(log_file)

    from datetime import timedelta

    if batch and race_id:
        logger.error("--batch と --race-id は併用不可である")
        return 1

    if bool(start_date) != bool(end_date):
        logger.error("--start-date と --end-date は両方セットで指定する必要がある")
        return 1

    # 未指定時は実行日 ± 3日をデフォルトとする（load-data / scrape と統一）
    today = date.today()
    resolved_start = start_date or (today - timedelta(days=3)).isoformat()
    resolved_end = end_date or (today + timedelta(days=3)).isoformat()

    logger.info(
        "analyze-comments 開始: race_id=%s, column=%s, "
        "start_date=%s, end_date=%s, prompt_version=%s, "
        "force=%s, dry_run=%s, batch=%s",
        race_id,
        target_column,
        resolved_start,
        resolved_end,
        prompt_version,
        force,
        dry_run,
        batch,
    )

    try:
        from jvstable.ml.analyzer import CommentAnalyzer

        since = date.fromisoformat(resolved_start)
        until = date.fromisoformat(resolved_end)

        analyzer = CommentAnalyzer(
            prompt_version=prompt_version,
            dry_run=dry_run,
            batch_mode=batch,
        )
        total = analyzer.run(
            target_column=target_column,
            race_id=race_id,
            since=since,
            until=until,
            force=force,
        )
        logger.info("analyze-comments 完了: %d 件処理", total)
        return 0

    except Exception:
        logger.exception("analyze-comments でエラーが発生")
        return 1


def main() -> int:
    """CLI エントリーポイント.

    Docker コンテナ内での ``python -m jvstable.cli.analyze_comments`` 向け。
    環境変数から設定を読み取る。
    """
    import os

    return analyze_comments(
        race_id=os.environ.get("ANALYZE_RACE_ID"),
        target_column=os.environ.get("ANALYZE_TARGET_COLUMN"),
        start_date=os.environ.get("ANALYZE_START_DATE"),
        end_date=os.environ.get("ANALYZE_END_DATE"),
        prompt_version=os.environ.get("ANALYZE_PROMPT_VERSION"),
        force=os.environ.get("ANALYZE_FORCE", "").lower() in ("1", "true", "yes"),
        dry_run=os.environ.get("ANALYZE_DRY_RUN", "").lower() in ("1", "true", "yes"),
        batch=os.environ.get("ANALYZE_BATCH", "").lower() in ("1", "true", "yes"),
        log_file=os.environ.get("ANALYZE_LOG_FILE", "logs/analyze-comments.log"),
    )


if __name__ == "__main__":
    sys.exit(main())
