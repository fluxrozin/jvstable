"""core.jra_api の単体テスト（Windows/COM 依存のためモックで検証）."""

from __future__ import annotations

import importlib
import sys
from unittest.mock import patch

import pytest


def test_jra_api_raises_on_non_windows() -> None:
    """非 Windows 環境ではモジュール import 時に RuntimeError を送出する."""
    with patch("jvstable.core.jra_api.platform.system", return_value="Linux"):
        if "jvstable.core.jra_api" in sys.modules:
            del sys.modules["jvstable.core.jra_api"]
        with pytest.raises(RuntimeError, match="Windows"):
            importlib.import_module("jvstable.core.jra_api")


def test_jra_van_api_raises_on_64bit() -> None:
    """64bit Python では JRAVanAPI のコンストラクタが RuntimeError を送出する."""
    from jvstable.core.jra_api import JRAVanAPI

    with patch("jvstable.core.jra_api.platform.architecture", return_value=("64bit",)):
        with pytest.raises(RuntimeError, match="32bit"):
            JRAVanAPI(app_id="TEST")


def test_jra_van_api_deprecated_methods_raise() -> None:
    """非推奨メソッドは NotImplementedError を送出する."""
    from jvstable.core.jra_api import JRAVanAPI

    # COM 初期化をスキップするサブクラスで実インスタンスを作成する
    class FakeAPI(JRAVanAPI):
        def __init__(self) -> None:
            object.__setattr__(self, "api", None)  # 親の __init__ を呼ばない

    api = FakeAPI()
    with pytest.raises(NotImplementedError, match="非推奨"):
        api.get_race_list(2025, 1)
    with pytest.raises(NotImplementedError, match="非推奨"):
        api.get_race_result("20250101", "05", 1)
    with pytest.raises(NotImplementedError, match="非推奨"):
        api.get_odds("20250101", "05", 1)
    with pytest.raises(NotImplementedError, match="非推奨"):
        api.get_horse_info("1234567890")
