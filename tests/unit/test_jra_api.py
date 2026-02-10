"""infra.jra_api の単体テスト（C# ブリッジをモックで検証）."""

from __future__ import annotations

import importlib
import json
import sys
from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

import pytest

if TYPE_CHECKING:
    from jvstable.infra.jra_api import JRAVanAPI


def test_jra_api_raises_on_non_windows() -> None:
    """非 Windows 環境ではモジュール import 時に RuntimeError を送出する."""
    with patch("jvstable.infra.jra_api.platform.system", return_value="Linux"):
        if "jvstable.infra.jra_api" in sys.modules:
            del sys.modules["jvstable.infra.jra_api"]
        with pytest.raises(RuntimeError, match="Windows"):
            importlib.import_module("jvstable.infra.jra_api")


class _FakeBridgeProcess:
    """subprocess.Popen をシミュレートするモック.

    stdin に書き込まれた JSON Lines コマンドを解釈し、
    stdout から JSON Lines レスポンスを返す。
    """

    def __init__(self, responses: list[dict] | None = None) -> None:
        self._responses = list(responses or [])
        self._response_idx = 0
        self.stdin = MagicMock()
        self.stdout = MagicMock()
        self.stderr = MagicMock()
        self.returncode = None

        def readline_side_effect() -> str:
            if self._response_idx < len(self._responses):
                resp = self._responses[self._response_idx]
                self._response_idx += 1
                return json.dumps(resp) + "\n"
            return ""

        self.stdout.readline = readline_side_effect

    def poll(self) -> int | None:
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        return 0

    def kill(self) -> None:
        pass


def _make_api_with_responses(responses: list[dict]) -> JRAVanAPI:
    """指定レスポンス列を返す FakeBridgeProcess で JRAVanAPI を生成する.

    ブリッジは遅延初期化のため、_process を直接設定して初期化済み状態を模擬する。
    init レスポンスは含めない（既に初期化済みとして扱う）。
    """
    from jvstable.infra.jra_api import JRAVanAPI

    fake_proc = _FakeBridgeProcess(responses)

    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")

    # ブリッジプロセスが既に起動・初期化済みの状態を模擬
    api._process = fake_proc  # type: ignore[assignment]
    api._stderr_thread = MagicMock()
    return api


def test_jra_van_api_init_success() -> None:
    """正常に初期化（オブジェクト作成）できることを確認する."""
    api = _make_api_with_responses([])
    assert api is not None


def test_jra_van_api_bridge_init_failure() -> None:
    """_ensure_bridge で JVInit が失敗した場合に RuntimeError を送出する."""
    from jvstable.infra.jra_api import JRAVanAPI

    fake_proc = _FakeBridgeProcess(
        [{"ok": False, "return_code": -100, "error": "test error"}]
    )

    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")

    with patch("jvstable.infra.jra_api.subprocess.Popen", return_value=fake_proc):
        with pytest.raises(RuntimeError, match="JVInitエラー"):
            api.jv_open("RACE", "20260101000000", 1)


def test_jv_open() -> None:
    """jv_open が正しいタプルを返すことを確認する."""
    api = _make_api_with_responses(
        [
            {
                "ok": True,
                "return_code": 0,
                "readcount": 42,
                "downloadcount": 5,
                "timestamp": "20260210120000",
            }
        ]
    )
    rc, readcount, downloadcount, timestamp = api.jv_open("RACE", "20260101000000", 1)
    assert rc == 0
    assert readcount == 42
    assert downloadcount == 5
    assert timestamp == "20260210120000"


def test_jv_read_positive() -> None:
    """jv_read が正常データを返すことを確認する."""
    import base64

    # cp932 エンコードされた "RA..." データを Base64 化
    test_data = "RA20260210050511レース名"
    encoded = base64.b64encode(test_data.encode("cp932")).decode("ascii")

    api = _make_api_with_responses(
        [
            {
                "return_code": 100,
                "data": encoded,
                "filename": "test.jvd",
            }
        ]
    )
    rc, data, filename = api.jv_read(110000)
    assert rc == 100
    assert data == test_data
    assert filename == "test.jvd"


def test_jv_read_eof() -> None:
    """jv_read が EOF (return_code=0) を返すことを確認する."""
    api = _make_api_with_responses([{"return_code": 0, "data": None, "filename": None}])
    rc, data, filename = api.jv_read()
    assert rc == 0
    assert data is None
    assert filename is None


def test_jv_read_file_switch() -> None:
    """jv_read がファイル切替 (return_code=-1) を返すことを確認する."""
    api = _make_api_with_responses(
        [{"return_code": -1, "data": None, "filename": "next_file.jvd"}]
    )
    rc, data, filename = api.jv_read()
    assert rc == -1
    assert data is None
    assert filename == "next_file.jvd"


def test_jv_read_download_wait() -> None:
    """jv_read がダウンロード待ち (return_code=-3) を返すことを確認する."""
    api = _make_api_with_responses(
        [{"return_code": -3, "data": None, "filename": None}]
    )
    rc, data, filename = api.jv_read()
    assert rc == -3
    assert data is None
    assert filename is None


def test_jv_close() -> None:
    """jv_close が正常に動作することを確認する."""
    api = _make_api_with_responses([{"ok": True, "return_code": 0}])
    rc = api.jv_close()
    assert rc == 0


def test_jv_status() -> None:
    """jv_status が正常に動作することを確認する."""
    api = _make_api_with_responses([{"ok": True, "status": 10}])
    status = api.jv_status()
    assert status == 10


def test_jv_skip() -> None:
    """jv_skip が例外なく動作することを確認する."""
    api = _make_api_with_responses([{"ok": True}])
    api.jv_skip()  # 例外なし


def test_jv_rt_open() -> None:
    """jv_rt_open が正しい戻り値を返すことを確認する."""
    api = _make_api_with_responses([{"ok": True, "return_code": 3}])
    rc = api.jv_rt_open("0B30", "202602100501")
    assert rc == 3


def test_deprecated_methods_raise() -> None:
    """非推奨メソッドは NotImplementedError を送出する."""
    api = _make_api_with_responses([])
    with pytest.raises(NotImplementedError, match="非推奨"):
        api.get_race_list(2025, 1)
    with pytest.raises(NotImplementedError, match="非推奨"):
        api.get_race_result("20250101", "05", 1)
    with pytest.raises(NotImplementedError, match="非推奨"):
        api.get_odds("20250101", "05", 1)
    with pytest.raises(NotImplementedError, match="非推奨"):
        api.get_horse_info("1234567890")


def test_set_ui_properties_raises() -> None:
    """jv_set_ui_properties は C# ブリッジ経由では利用できない."""
    api = _make_api_with_responses([])
    with pytest.raises(NotImplementedError, match="ブリッジ"):
        api.jv_set_ui_properties()


def test_bridge_process_crash_raises() -> None:
    """ブリッジプロセスがクラッシュした場合に RuntimeError を送出する."""
    api = _make_api_with_responses([])
    # プロセスを終了済みに設定
    assert api._process is not None
    api._process.returncode = 1
    with pytest.raises(RuntimeError, match="予期せず終了"):
        api.jv_read()


# ──────────────────────────────────────────────────
#  multi-dump モードのテスト
# ──────────────────────────────────────────────────


def _make_dump_fake(responses: list[dict]) -> _FakeBridgeProcess:
    """multi-dump 用のフェイクプロセスを作成する.

    Args:
        responses: init レスポンスを先頭に含むレスポンスリスト
    """
    fake = _FakeBridgeProcess(responses)
    # _read_dump_stderr_loop が反復できるよう空イテレータを設定
    fake.stderr.__iter__ = MagicMock(return_value=iter([]))
    return fake


def test_dump_data_multi_dump() -> None:
    """dump_data が multi-dump プロセスでダンプ結果を返すことを確認する."""
    from jvstable.infra.jra_api import JRAVanAPI

    init_resp = {"type": "init", "ok": True, "return_code": 0}
    dump_resp = {
        "ok": True,
        "return_code": 0,
        "read_count": 100,
        "download_count": 5,
        "timestamp": "20260210120000",
    }
    fake_proc = _make_dump_fake([init_resp, dump_resp])

    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")

    with patch("jvstable.infra.jra_api.subprocess.Popen", return_value=fake_proc):
        result = api.dump_data(
            dataspec="RACE",
            fromtime="20260101000000",
            option=4,
            output_path="test.jsonl",
        )

    assert result.return_code == 0
    assert result.read_count == 100
    assert result.download_count == 5
    assert result.timestamp == "20260210120000"
    assert result.output_path == "test.jsonl"


def test_dump_data_init_failure() -> None:
    """multi-dump の JVInit が失敗した場合に RuntimeError を送出する."""
    from jvstable.infra.jra_api import JRAVanAPI

    init_resp = {"type": "init", "ok": False, "return_code": -100}
    fake_proc = _make_dump_fake([init_resp])

    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")

    with patch("jvstable.infra.jra_api.subprocess.Popen", return_value=fake_proc):
        with pytest.raises(RuntimeError, match="JVInit エラー"):
            api.dump_data(
                dataspec="RACE",
                fromtime="20260101000000",
                option=4,
                output_path="test.jsonl",
            )


def test_dump_data_process_crash() -> None:
    """multi-dump プロセスがダンプ中にクラッシュした場合に RuntimeError を送出する."""
    from jvstable.infra.jra_api import JRAVanAPI

    # init は成功するが、dump レスポンスは空（プロセスクラッシュ）
    init_resp = {"type": "init", "ok": True, "return_code": 0}
    fake_proc = _make_dump_fake([init_resp])  # dump レスポンスなし

    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")

    with patch("jvstable.infra.jra_api.subprocess.Popen", return_value=fake_proc):
        with pytest.raises(RuntimeError, match="予期せず終了"):
            api.dump_data(
                dataspec="RACE",
                fromtime="20260101000000",
                option=4,
                output_path="test.jsonl",
            )


def test_dump_data_reuses_process() -> None:
    """2回目の dump_data は同じプロセスを再利用する（JVInit は1回のみ）."""
    from jvstable.infra.jra_api import JRAVanAPI

    init_resp = {"type": "init", "ok": True, "return_code": 0}
    dump_resp_1 = {
        "ok": True,
        "return_code": 0,
        "read_count": 50,
        "download_count": 0,
        "timestamp": "20260210120000",
    }
    dump_resp_2 = {
        "ok": True,
        "return_code": 0,
        "read_count": 30,
        "download_count": 0,
        "timestamp": "20260210130000",
    }
    fake_proc = _make_dump_fake([init_resp, dump_resp_1, dump_resp_2])

    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")

    with patch(
        "jvstable.infra.jra_api.subprocess.Popen", return_value=fake_proc
    ) as mock_popen:
        result1 = api.dump_data(
            dataspec="DIFF",
            fromtime="20260101000000",
            option=4,
            output_path="test1.jsonl",
        )
        result2 = api.dump_data(
            dataspec="DIFN",
            fromtime="20260101000000",
            option=4,
            output_path="test2.jsonl",
        )

    # Popen は1回だけ呼ばれる（プロセス再利用 = JVInit は1回のみ）
    assert mock_popen.call_count == 1
    assert result1.read_count == 50
    assert result2.read_count == 30
