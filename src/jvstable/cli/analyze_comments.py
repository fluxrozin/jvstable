"""analyze-comments CLI コマンド.

race_entries_extra のコメントを LLM（Gemini API）で構造化し、
race_comments_features に格納する。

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
    backfill_from: str | None = None,
    prompt_version: str | None = None,
    dry_run: bool = False,
    log_file: str | None = None,
) -> int:
    """コメント構造化パイプラインを実行する.

    Args:
        race_id: 特定レースのみ処理
        target_column: 特定カラムのみ処理
        backfill_from: バックフィル開始日（YYYY-MM-DD）
        prompt_version: プロンプトバージョン（省略時はデフォルト）
        dry_run: API を呼ばずにプロンプトを確認
        log_file: ログ出力先ファイルパス

    Returns:
        終了コード（0: 成功, 1: 失敗）
    """
    add_log_file_handler(log_file)
    logger.info(
        "analyze-comments 開始: race_id=%s, column=%s, backfill=%s, "
        "prompt_version=%s, dry_run=%s",
        race_id,
        target_column,
        backfill_from,
        prompt_version,
        dry_run,
    )

    try:
        from jvstable.ml.analyzer import CommentAnalyzer

        since: date | None = None
        if backfill_from:
            since = date.fromisoformat(backfill_from)

        analyzer = CommentAnalyzer(
            prompt_version=prompt_version,
            dry_run=dry_run,
        )
        total = analyzer.run(
            target_column=target_column,
            race_id=race_id,
            since=since,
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
        backfill_from=os.environ.get("ANALYZE_BACKFILL_FROM"),
        prompt_version=os.environ.get("ANALYZE_PROMPT_VERSION"),
        dry_run=os.environ.get("ANALYZE_DRY_RUN", "").lower() in ("1", "true", "yes"),
        log_file=os.environ.get("ANALYZE_LOG_FILE", "logs/analyze-comments.log"),
    )


if __name__ == "__main__":
    sys.exit(main())
