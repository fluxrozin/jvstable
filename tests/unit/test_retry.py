"""retry モジュールの単体テスト."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from jvstable.retry import with_retry


def test_with_retry_succeeds_first_time() -> None:
    """with_retry: 1回目で成功すればそのまま返る."""
    call_count = 0

    def fn() -> tuple[int, str]:
        nonlocal call_count
        call_count += 1
        return (0, "ok")

    result = with_retry(fn, should_retry=lambda r: r[0] != 0, delays=(0.01, 0.02))
    assert result == (0, "ok")
    assert call_count == 1


def test_with_retry_succeeds_after_failures() -> None:
    """with_retry: 一時失敗後に成功すれば最大3回まで再試行する."""
    call_count = 0

    def fn() -> tuple[int, str]:
        nonlocal call_count
        call_count += 1
        if call_count < 3:
            return (1, "err")
        return (0, "ok")

    with patch("jvstable.retry.time.sleep"):
        result = with_retry(fn, should_retry=lambda r: r[0] != 0, delays=(0.01, 0.02))
    assert result == (0, "ok")
    assert call_count == 3


def test_with_retry_raises_after_exhausted() -> None:
    """with_retry: 全試行で should_retry が True のままなら RuntimeError."""

    def fn() -> tuple[int, str]:
        return (1, "err")

    with patch("jvstable.retry.time.sleep"):
        with pytest.raises(RuntimeError, match="リトライ上限"):
            with_retry(fn, should_retry=lambda r: r[0] != 0, delays=(0.01, 0.02))
    # 3回実行（2回の待機後も失敗）
    # 実際の呼び出し回数は with_retry 内で 3 回（len(delays)+1）


def test_with_retry_waits_before_retry() -> None:
    """with_retry: 失敗時に delays の秒数だけ sleep する."""
    call_count = 0

    def fn() -> tuple[int, str]:
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return (1, "err")
        return (0, "ok")

    with patch("jvstable.retry.time.sleep") as mock_sleep:
        result = with_retry(fn, should_retry=lambda r: r[0] != 0, delays=(1.0, 2.0))
    assert result == (0, "ok")
    mock_sleep.assert_called_once_with(1.0)
