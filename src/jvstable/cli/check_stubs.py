"""check-stubs コマンド."""

import logging

from jvstable.cli._common import add_log_file_handler
from jvstable.infra.database import create_engine_from_env
from jvstable.orchestration.check_stubs import (
    format_check_stubs_output,
    run_check_stubs,
)

logger = logging.getLogger(__name__)


def check_stubs_cmd(log_file: str | None = None) -> None:
    """
    残留ゴースト（7 日以上 is_stub=TRUE）を検知して出力する.

    Args:
        log_file: ログ出力先ファイルパス（省略時は既定の logs/jvstable.log）
    """
    add_log_file_handler(log_file)
    engine = create_engine_from_env()
    data = run_check_stubs(engine)
    output = format_check_stubs_output(data)
    print(output)
    logger.info("check-stubs 実行完了 tables=%d", len(data))
