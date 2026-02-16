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
    backfill_from: str | None = None,
    log_file: str | None = None,
) -> int:
    """コメントベクトル化パイプラインを実行する.

    Args:
        race_id: 特定レースのみ処理
        target_column: 特定カラムのみ処理
        backfill_from: バックフィル開始日（YYYY-MM-DD）
        log_file: ログ出力先ファイルパス

    Returns:
        終了コード（0: 成功, 1: 失敗）
    """
    add_log_file_handler(log_file)
    logger.info(
        "embed-comments 開始: race_id=%s, column=%s, backfill=%s",
        race_id,
        target_column,
        backfill_from,
    )

    try:
        from jvstable.ml.embedder import CommentEmbedder

        since: date | None = None
        if backfill_from:
            since = date.fromisoformat(backfill_from)

        embedder = CommentEmbedder()
        total = embedder.run(
            target_column=target_column,
            race_id=race_id,
            since=since,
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
        backfill_from=os.environ.get("EMBED_BACKFILL_FROM"),
        log_file=os.environ.get("EMBED_LOG_FILE", "logs/embed-comments.log"),
    )


if __name__ == "__main__":
    sys.exit(main())
