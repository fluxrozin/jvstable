"""retry モジュールの単体テスト."""

from __future__ import annotations

from pytest_mock import MockerFixture

import pytest

from jvstable.core.retry import with_retry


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


def test_with_retry_succeeds_after_failures(mocker: MockerFixture) -> None:
    """with_retry: 一時失敗後に成功すれば最大3回まで再試行する."""
    call_count = 0

    def fn() -> tuple[int, str]:
        nonlocal call_count
        call_count += 1
        if call_count < 3:
            return (1, "err")
        return (0, "ok")

    mocker.patch("jvstable.core.retry.time.sleep")
    result = with_retry(fn, should_retry=lambda r: r[0] != 0, delays=(0.01, 0.02))
    assert result == (0, "ok")
    assert call_count == 3


def test_with_retry_raises_after_exhausted(mocker: MockerFixture) -> None:
    """with_retry: 全試行で should_retry が True のままなら RuntimeError."""

    def fn() -> tuple[int, str]:
        return (1, "err")

    mocker.patch("jvstable.core.retry.time.sleep")
    with pytest.raises(RuntimeError, match="リトライ上限"):
        with_retry(fn, should_retry=lambda r: r[0] != 0, delays=(0.01, 0.02))
    # 3回実行（2回の待機後も失敗）
    # 実際の呼び出し回数は with_retry 内で 3 回（len(delays)+1）


def test_with_retry_waits_before_retry(mocker: MockerFixture) -> None:
    """with_retry: 失敗時に delays の秒数だけ sleep する."""
    call_count = 0

    def fn() -> tuple[int, str]:
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return (1, "err")
        return (0, "ok")

    mock_sleep = mocker.patch("jvstable.core.retry.time.sleep")
    result = with_retry(fn, should_retry=lambda r: r[0] != 0, delays=(1.0, 2.0))
    assert result == (0, "ok")
    mock_sleep.assert_called_once_with(1.0)


def test_with_retry_default_delays(mocker: MockerFixture) -> None:
    """with_retry: delays 未指定時は 6 回リトライ（合計 7 回試行）する."""
    call_count = 0

    def fn() -> tuple[int, str]:
        nonlocal call_count
        call_count += 1
        return (1, "err")

    mocker.patch("jvstable.core.retry.time.sleep")
    with pytest.raises(RuntimeError, match="リトライ上限"):
        with_retry(fn, should_retry=lambda r: r[0] != 0)
    # デフォルト delays は 6 要素 → 合計 7 回試行
    assert call_count == 7


def test_with_retry_attempt_count_equals_len_delays_plus_one(
    mocker: MockerFixture,
) -> None:
    """with_retry: 試行回数は len(delays) + 1 である."""
    call_count = 0

    def fn() -> tuple[int, str]:
        nonlocal call_count
        call_count += 1
        return (1, "err")

    mocker.patch("jvstable.core.retry.time.sleep")
    with pytest.raises(RuntimeError):
        with_retry(fn, should_retry=lambda r: r[0] != 0, delays=(0.01, 0.02))
    assert call_count == 3  # len((0.01, 0.02)) + 1
