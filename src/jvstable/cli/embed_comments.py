"""embed-comments CLI コマンド.

race_entries_extra のコメントを Embedding モデル（Ruri v3-70m）で
ベクトル化し、race_comments_embeddings に格納する。

Docker コンテナ（ml-pipeline）またはローカル環境で実行可能。
"""

from __future__ import annotations

import logging
import sys
from datetime import date

from ._common import add_log_file_handler

logger = logging.getLogger(__name__)


def embed_comments(
    *,
    race_id: str | None = None,
    target_column: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    force: bool = False,
    log_file: str | None = None,
) -> int:
    """コメントベクトル化パイプラインを実行する.

    Args:
        race_id: 特定レースのみ処理
        target_column: 特定カラムのみ処理
        start_date: 開始日（YYYY-MM-DD）。該当日以降を対象
        end_date: 終了日（YYYY-MM-DD）。該当日以前を対象
        force: 処理済みレースも含めて強制再処理する
        log_file: ログ出力先ファイルパス

    Returns:
        終了コード（0: 成功, 1: 失敗）
    """
    from datetime import timedelta

    add_log_file_handler(log_file)

    if bool(start_date) != bool(end_date):
        logger.error("--start-date と --end-date は両方セットで指定する必要がある")
        return 1

    # 未指定時は実行日 ± 3日をデフォルトとする（load-data / scrape と統一）
    today = date.today()
    resolved_start = start_date or (today - timedelta(days=3)).isoformat()
    resolved_end = end_date or (today + timedelta(days=3)).isoformat()

    logger.info(
        "embed-comments 開始: race_id=%s, column=%s, "
        "start_date=%s, end_date=%s, force=%s",
        race_id,
        target_column,
        resolved_start,
        resolved_end,
        force,
    )

    try:
        from jvstable.ml.embedder import CommentEmbedder

        since = date.fromisoformat(resolved_start)
        until = date.fromisoformat(resolved_end)

        embedder = CommentEmbedder()
        total = embedder.run(
            target_column=target_column,
            race_id=race_id,
            since=since,
            until=until,
            force=force,
        )
        logger.info("embed-comments 完了: %d 件処理", total)
        return 0

    except Exception:
        logger.exception("embed-comments でエラーが発生")
        return 1


def main() -> int:
    """CLI エントリーポイント.

    Docker コンテナ内での ``python -m jvstable.cli.embed_comments`` 向け。
    環境変数から設定を読み取る。
    """
    import os

    return embed_comments(
        race_id=os.environ.get("EMBED_RACE_ID"),
        target_column=os.environ.get("EMBED_TARGET_COLUMN"),
        start_date=os.environ.get("EMBED_START_DATE"),
        end_date=os.environ.get("EMBED_END_DATE"),
        force=os.environ.get("EMBED_FORCE", "").lower() in ("1", "true", "yes"),
        log_file=os.environ.get("EMBED_LOG_FILE", "logs/embed-comments.log"),
    )


if __name__ == "__main__":
    sys.exit(main())
