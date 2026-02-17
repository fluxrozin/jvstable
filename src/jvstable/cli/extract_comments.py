"""extract-comments CLI コマンド.

race_entries_extra の kb_stable_comment から馬名・評価記号・出典等の
プレフィックスを正規表現で除去し、ピュアなコメント本文を
kb_stable_comment_extracted に格納する。

Docker コンテナ（ml-pipeline）またはローカル環境で実行可能。
"""

from __future__ import annotations

import logging
import sys
from datetime import date

from ._common import add_log_file_handler

logger = logging.getLogger(__name__)


def extract_comments(
    *,
    race_id: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    force: bool = False,
    log_file: str | None = None,
) -> int:
    """コメント抽出パイプラインを実行する.

    Args:
        race_id: 特定レースのみ処理
        start_date: 開始日（YYYY-MM-DD）。該当日以降を対象
        end_date: 終了日（YYYY-MM-DD）。該当日以前を対象
        force: 処理済みレースも含めて強制再処理する
        log_file: ログ出力先ファイルパス

    Returns:
        終了コード（0: 成功, 1: 失敗）
    """
    add_log_file_handler(log_file)

    from datetime import timedelta

    if bool(start_date) != bool(end_date):
        logger.error("--start-date と --end-date は両方セットで指定する必要がある")
        return 1

    # 未指定時は実行日 ± 3日をデフォルトとする（load-data / scrape と統一）
    today = date.today()
    resolved_start = start_date or (today - timedelta(days=3)).isoformat()
    resolved_end = end_date or (today + timedelta(days=3)).isoformat()

    logger.info(
        "extract-comments 開始: race_id=%s, start_date=%s, end_date=%s, force=%s",
        race_id,
        resolved_start,
        resolved_end,
        force,
    )

    try:
        from jvstable.ml.extractor import CommentExtractor

        since = date.fromisoformat(resolved_start)
        until = date.fromisoformat(resolved_end)

        extractor = CommentExtractor()
        total = extractor.run(
            race_id=race_id,
            since=since,
            until=until,
            force=force,
        )
        logger.info("extract-comments 完了: %d 件処理", total)
        return 0

    except Exception:
        logger.exception("extract-comments でエラーが発生")
        return 1


def main() -> int:
    """CLI エントリーポイント.

    Docker コンテナ内での ``python -m jvstable.cli.extract_comments`` 向け。
    環境変数から設定を読み取る。
    """
    import os

    return extract_comments(
        race_id=os.environ.get("EXTRACT_RACE_ID"),
        start_date=os.environ.get("EXTRACT_START_DATE"),
        end_date=os.environ.get("EXTRACT_END_DATE"),
        force=os.environ.get("EXTRACT_FORCE", "").lower() in ("1", "true", "yes"),
        log_file=os.environ.get("EXTRACT_LOG_FILE", "logs/extract-comments.log"),
    )


if __name__ == "__main__":
    sys.exit(main())
