"""infra.jra_api の単体テスト（Windows/COM 依存のためモックで検証）."""

from __future__ import annotations

import importlib
import sys
from unittest.mock import MagicMock, patch

import pytest


def test_jra_api_raises_on_non_windows() -> None:
    """非 Windows 環境ではモジュール import 時に RuntimeError を送出する."""
    with patch("jvstable.infra.jra_api.platform.system", return_value="Linux"):
        if "jvstable.infra.jra_api" in sys.modules:
            del sys.modules["jvstable.infra.jra_api"]
        with pytest.raises(RuntimeError, match="Windows"):
            importlib.import_module("jvstable.infra.jra_api")


def test_jra_van_api_raises_on_64bit() -> None:
    """64bit Python では JRAVanAPI のコンストラクタが RuntimeError を送出する."""
    from jvstable.infra.jra_api import JRAVanAPI

    with patch("jvstable.infra.jra_api.platform.architecture", return_value=("64bit",)):
        with pytest.raises(RuntimeError, match="32bit"):
            JRAVanAPI(app_id="TEST")


def test_jra_van_api_deprecated_methods_raise() -> None:
    """非推奨メソッドは NotImplementedError を送出する."""
    from jvstable.infra.jra_api import JRAVanAPI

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


def test_jra_van_api_init_retries_progid_on_com_error() -> None:
    """最初の ProgID が COM エラー（クラス未登録）のとき次の ProgID を試す."""
    from jvstable.infra.jra_api import JRAVanAPI

    fake_api = MagicMock()
    fake_api.JVInit.return_value = 0

    with patch("jvstable.infra.jra_api.platform.architecture", return_value=("32bit",)):
        with patch(
            "jvstable.infra.jra_api.win32com.client.dynamic.DumbDispatch",
            side_effect=[
                OSError(-2147221005, "クラス文字列が無効です"),
                fake_api,
            ],
        ):
            api = JRAVanAPI(app_id="TEST")
            assert api.api is fake_api
            fake_api.JVInit.assert_called_once_with("TEST")


def test_jra_van_api_init_all_progids_fail_com_error() -> None:
    """全 ProgID が COM 未登録で失敗したときエラーメッセージに原因と ProgID 一覧が出る."""
    from jvstable.infra.jra_api import JRAVanAPI

    com_error = OSError(-2147221164, "クラスが登録されていません")

    with patch("jvstable.infra.jra_api.platform.architecture", return_value=("32bit",)):
        with patch(
            "jvstable.infra.jra_api.win32com.client.dynamic.DumbDispatch",
            side_effect=com_error,
        ):
            with pytest.raises(RuntimeError) as exc_info:
                JRAVanAPI(app_id="TEST")
            msg = str(exc_info.value)
            assert "クラスが登録されていません" in msg or "COM" in msg
            assert "JVDTLab.JVLink" in msg
            assert "JV-Linkがインストールされていない" in msg or "インストール" in msg


def test_jra_van_api_init_non_com_error_raises_immediately() -> None:
    """COM 未登録以外のエラーでは即 RuntimeError を出す."""
    from jvstable.infra.jra_api import JRAVanAPI

    with patch("jvstable.infra.jra_api.platform.architecture", return_value=("32bit",)):
        with patch(
            "jvstable.infra.jra_api.win32com.client.dynamic.DumbDispatch",
            side_effect=RuntimeError("other error"),
        ):
            with pytest.raises(RuntimeError, match="JV-Linkの初期化に失敗しました"):
                JRAVanAPI(app_id="TEST")
