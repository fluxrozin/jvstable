"""一時エラー時のリトライ用ユーティリティ."""

import logging
import time
from typing import Callable, TypeVar

logger = logging.getLogger(__name__)

T = TypeVar("T")


def with_retry(
    fn: Callable[[], T],
    *,
    should_retry: Callable[[T], bool],
    delays: tuple[float, ...] = (1.0, 2.0, 4.0, 8.0, 16.0, 32.0),
) -> T:
    """
    一時エラー時に待機してから再試行する.

    fn を実行し、should_retry(result) が True の場合は delays に従って待機後に再試行する。
    最大 (len(delays) + 1) 回実行する。

    Args:
        fn: 引数なしで実行する呼び出し可能オブジェクト
        should_retry: 戻り値を受け取り、リトライすべきなら True を返す
        delays: 各試行失敗後の待機秒数（デフォルト: 1s, 2s, 4s, 8s, 16s, 32s）

    Returns:
        fn の戻り値（should_retry が False になった時点の結果）

    Raises:
        RuntimeError: 全試行後に should_retry が True のままの場合（最後の結果は保持しない）
    """
    last_result: T | None = None
    for attempt in range(len(delays) + 1):
        last_result = fn()
        if not should_retry(last_result):
            return last_result
        if attempt < len(delays):
            wait = delays[attempt]
            logger.warning(
                "一時エラー（リトライ %d/%d、%s 秒後に再試行）: result=%s",
                attempt + 1,
                len(delays) + 1,
                wait,
                last_result,
            )
            time.sleep(wait)
    raise RuntimeError(
        f"リトライ上限（{len(delays) + 1} 回）に達しました。最後の結果でエラーとみなされます。result={last_result}"
    )
