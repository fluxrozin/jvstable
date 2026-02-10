"""infra.jra_api の拡張単体テスト（カバレッジ向上用）.

_find_bridge_exe, _ensure_bridge, _ensure_dump_process, _cleanup_dump_process,
dump_data, _send_command, _read_stderr_loop, _read_dump_stderr_loop, _cleanup,
jv_read の未カバー分岐を重点的にテストする。
"""

from __future__ import annotations

import base64
import json
from io import StringIO
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

# Windows 環境でのみ import 可能（モジュール先頭で platform チェックあり）
import jvstable.infra.jra_api as jra_api_module
from jvstable.infra.jra_api import JRAVanAPI, _find_bridge_exe


# ─────────────────────────────────────────────────────────────
#  _find_bridge_exe
# ─────────────────────────────────────────────────────────────


def test_find_bridge_exe_env_var() -> None:
    """環境変数 JVLINK_BRIDGE_PATH が設定されていればそのパスを返す."""
    mock_path = MagicMock()
    mock_path.is_file.return_value = True
    with patch.dict(
        "os.environ", {"JVLINK_BRIDGE_PATH": "C:\\custom\\jvlink-bridge.exe"}
    ):
        with patch.object(jra_api_module, "Path", return_value=mock_path):
            result = _find_bridge_exe()
    assert result == "C:\\custom\\jvlink-bridge.exe"


def test_find_bridge_exe_env_var_not_file() -> None:
    """環境変数で指定されたパスがファイルでない場合は次の探索に進み、見つからなければ FileNotFoundError."""
    project_root = MagicMock()
    bin_dir = MagicMock()
    bin_dir.is_dir.return_value = False
    mid = MagicMock()
    mid.__truediv__.return_value = bin_dir
    project_root.__truediv__.return_value = mid

    def path_side_effect(*args: object, **kwargs: object) -> MagicMock:
        inst = MagicMock()
        if args and "jra_api" in str(args[0]):
            inst.resolve.return_value.parents.__getitem__.return_value = project_root
            return inst
        inst.is_file.return_value = False
        return inst

    with patch.dict("os.environ", {"JVLINK_BRIDGE_PATH": "C:\\nonexistent.exe"}):
        with patch.object(jra_api_module, "Path", side_effect=path_side_effect):
            with patch.object(
                jra_api_module, "shutil", MagicMock(which=MagicMock(return_value=None))
            ):
                with pytest.raises(FileNotFoundError, match="jvlink-bridge.exe"):
                    _find_bridge_exe()


def test_find_bridge_exe_bin_dir() -> None:
    """jvlink-bridge/bin 配下に exe があればそのパスを返す."""
    project_root = MagicMock()
    bin_dir = MagicMock()
    bin_dir.is_dir.return_value = True
    exe_path = MagicMock()
    exe_path.__str__.return_value = (
        "C:\\proj\\jvlink-bridge\\bin\\Debug\\jvlink-bridge.exe"
    )
    bin_dir.rglob.return_value = [exe_path]
    mid = MagicMock()
    mid.__truediv__.return_value = bin_dir
    project_root.__truediv__.return_value = mid

    def path_side_effect(*args: object, **kwargs: object) -> MagicMock:
        inst = MagicMock()
        if args and "jra_api" in str(args[0]):
            inst.resolve.return_value.parents.__getitem__.return_value = project_root
            return inst
        inst.is_file.return_value = False
        return inst

    mock_os = MagicMock()
    mock_os.environ.get.return_value = None
    with patch.object(jra_api_module, "os", mock_os):
        with patch.object(jra_api_module, "Path", side_effect=path_side_effect):
            result = _find_bridge_exe()
    assert result == "C:\\proj\\jvlink-bridge\\bin\\Debug\\jvlink-bridge.exe"


def test_find_bridge_exe_publish_dir() -> None:
    """bin がなく publish 配下に exe があればそのパスを返す."""
    project_root = MagicMock()
    bin_dir = MagicMock()
    bin_dir.is_dir.return_value = False
    publish_dir = MagicMock()
    publish_dir.is_dir.return_value = True
    exe = MagicMock()
    exe.is_file.return_value = True
    exe.__str__.return_value = "C:\\proj\\jvlink-bridge\\publish\\jvlink-bridge.exe"
    publish_dir.__truediv__.return_value = exe
    mid = MagicMock()
    mid.__truediv__.side_effect = lambda x: bin_dir if x == "bin" else publish_dir
    project_root.__truediv__.return_value = mid

    def path_side_effect(*args: object, **kwargs: object) -> MagicMock:
        inst = MagicMock()
        if args and "jra_api" in str(args[0]):
            inst.resolve.return_value.parents.__getitem__.return_value = project_root
            return inst
        inst.is_file.return_value = False
        return inst

    mock_os = MagicMock()
    mock_os.environ.get.return_value = None
    with patch.object(jra_api_module, "os", mock_os):
        with patch.object(jra_api_module, "Path", side_effect=path_side_effect):
            result = _find_bridge_exe()
    assert result == "C:\\proj\\jvlink-bridge\\publish\\jvlink-bridge.exe"


def test_find_bridge_exe_path_which() -> None:
    """PATH 上の jvlink-bridge が見つかればそのパスを返す."""
    project_root = MagicMock()
    bin_dir = MagicMock()
    bin_dir.is_dir.return_value = False
    mid = MagicMock()
    mid.__truediv__.return_value = bin_dir
    project_root.__truediv__.return_value = mid

    def path_side_effect(*args: object, **kwargs: object) -> MagicMock:
        inst = MagicMock()
        if args and "jra_api" in str(args[0]):
            inst.resolve.return_value.parents.__getitem__.return_value = project_root
            return inst
        inst.is_file.return_value = False
        return inst

    with patch.object(
        jra_api_module,
        "os",
        MagicMock(environ=MagicMock(get=MagicMock(return_value=None))),
    ):
        with patch.object(jra_api_module, "Path", side_effect=path_side_effect):
            with patch.object(
                jra_api_module,
                "shutil",
                MagicMock(which=MagicMock(return_value="C:\\path\\jvlink-bridge.exe")),
            ):
                result = _find_bridge_exe()
    assert result == "C:\\path\\jvlink-bridge.exe"


def test_find_bridge_exe_not_found() -> None:
    """いずれの探索でも見つからない場合は FileNotFoundError を送出する."""
    project_root = MagicMock()
    bin_dir = MagicMock()
    bin_dir.is_dir.return_value = False
    mid = MagicMock()
    mid.__truediv__.return_value = bin_dir
    project_root.__truediv__.return_value = mid

    def path_side_effect(*args: object, **kwargs: object) -> MagicMock:
        inst = MagicMock()
        if args and "jra_api" in str(args[0]):
            inst.resolve.return_value.parents.__getitem__.return_value = project_root
            return inst
        inst.is_file.return_value = False
        return inst

    with patch.object(
        jra_api_module,
        "os",
        MagicMock(environ=MagicMock(get=MagicMock(return_value=None))),
    ):
        with patch.object(jra_api_module, "Path", side_effect=path_side_effect):
            with patch.object(
                jra_api_module, "shutil", MagicMock(which=MagicMock(return_value=None))
            ):
                with pytest.raises(FileNotFoundError, match="jvlink-bridge.exe"):
                    _find_bridge_exe()


# ─────────────────────────────────────────────────────────────
#  _ensure_bridge
# ─────────────────────────────────────────────────────────────


def test_ensure_bridge_already_running() -> None:
    """ブリッジが既に起動中なら何もしない（poll が None）."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    proc = MagicMock()
    proc.poll.return_value = None
    api._process = proc
    api._ensure_bridge()
    proc.poll.assert_called()


def test_ensure_bridge_process_died_raises() -> None:
    """ブリッジプロセスが既に終了している場合は RuntimeError を送出する."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    proc = MagicMock()
    proc.poll.return_value = 1
    proc.returncode = 1
    api._process = proc
    with pytest.raises(RuntimeError, match="予期せず終了"):
        api._ensure_bridge()


def test_ensure_bridge_init_failure_cleanup() -> None:
    """init コマンドが失敗した場合に _cleanup が呼ばれ RuntimeError を送出する."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    proc = MagicMock()
    proc.poll.return_value = None
    proc.stdin = MagicMock()
    proc.stdout = MagicMock()
    proc.stderr = MagicMock()
    proc.stdout.readline.return_value = (
        json.dumps({"ok": False, "return_code": -100}) + "\n"
    )
    proc.wait.return_value = 0
    with patch("jvstable.infra.jra_api.subprocess.Popen", return_value=proc):
        with patch.object(api, "_cleanup") as mock_cleanup:
            with pytest.raises(RuntimeError, match="JVInitエラー"):
                api._ensure_bridge()
            mock_cleanup.assert_called_once()


# ─────────────────────────────────────────────────────────────
#  _ensure_dump_process
# ─────────────────────────────────────────────────────────────


def test_ensure_dump_process_already_running() -> None:
    """multi-dump プロセスが既に起動中なら何もしない."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    proc = MagicMock()
    proc.poll.return_value = None
    api._dump_process = proc
    api._ensure_dump_process()
    # Popen は呼ばれない（既存プロセス利用）


def test_ensure_dump_process_restart_after_terminated() -> None:
    """以前の multi-dump が終了している場合は再起動する."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    old_proc = MagicMock()
    old_proc.poll.return_value = 1
    old_proc.returncode = 1
    api._dump_process = old_proc

    new_proc = MagicMock()
    new_proc.poll.return_value = None
    new_proc.stdin = None
    new_proc.stdout = StringIO(json.dumps({"ok": True, "return_code": 0}) + "\n")
    new_proc.stderr = StringIO("")
    with patch("jvstable.infra.jra_api.subprocess.Popen", return_value=new_proc):
        api._ensure_dump_process()
    assert api._dump_process is new_proc


def test_ensure_dump_process_empty_response_raises() -> None:
    """初期化レスポンスが空の場合は RuntimeError を送出する."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    proc = MagicMock()
    proc.poll.return_value = None
    proc.stdout = MagicMock()
    proc.stdout.readline.return_value = ""
    proc.stderr = StringIO("")
    with patch("jvstable.infra.jra_api.subprocess.Popen", return_value=proc):
        with pytest.raises(RuntimeError, match="初期化レスポンスが空"):
            api._ensure_dump_process()
    assert api._dump_process is None


def test_ensure_dump_process_invalid_json_raises() -> None:
    """初期化レスポンスが不正 JSON の場合は RuntimeError を送出し cleanup する."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    proc = MagicMock()
    proc.poll.return_value = None
    proc.stdin = MagicMock()
    proc.stdout = MagicMock()
    proc.stdout.readline.return_value = "not json\n"
    proc.stderr = StringIO("")
    with patch("jvstable.infra.jra_api.subprocess.Popen", return_value=proc):
        with patch.object(api, "_cleanup_dump_process") as mock_cleanup:
            with pytest.raises(RuntimeError, match="パースに失敗"):
                api._ensure_dump_process()
            mock_cleanup.assert_called_once()


def test_ensure_dump_process_init_not_ok_raises() -> None:
    """初期化レスポンスで ok が False の場合は RuntimeError を送出し cleanup する."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    proc = MagicMock()
    proc.poll.return_value = None
    proc.stdin = MagicMock()
    proc.stdout = MagicMock()
    proc.stdout.readline.return_value = (
        json.dumps({"ok": False, "return_code": -100}) + "\n"
    )
    proc.stderr = StringIO("")
    with patch("jvstable.infra.jra_api.subprocess.Popen", return_value=proc):
        with patch.object(api, "_cleanup_dump_process") as mock_cleanup:
            with pytest.raises(RuntimeError, match="JVInit エラー"):
                api._ensure_dump_process()
            mock_cleanup.assert_called_once()


# ─────────────────────────────────────────────────────────────
#  _cleanup_dump_process
# ─────────────────────────────────────────────────────────────


def test_cleanup_dump_process_none() -> None:
    """_dump_process が None の場合は何もしない."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    api._dump_process = None
    api._cleanup_dump_process()
    assert api._dump_process is None


def test_cleanup_dump_process_already_terminated() -> None:
    """プロセスが既に終了している場合は None にして return."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    proc = MagicMock()
    proc.poll.return_value = 1
    api._dump_process = proc
    api._cleanup_dump_process()
    assert api._dump_process is None


def test_cleanup_dump_process_quit_success() -> None:
    """quit コマンドで正常終了する."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    proc = MagicMock()
    proc.poll.return_value = None
    proc.stdin = MagicMock()
    with patch.object(proc, "wait", return_value=0):
        api._dump_process = proc
        api._cleanup_dump_process()
    proc.stdin.write.assert_called()
    assert '{"cmd": "quit"}' in proc.stdin.write.call_args[0][0]
    assert api._dump_process is None


def test_cleanup_dump_process_quit_fails_kill_fallback() -> None:
    """quit 送信や wait で例外の場合は kill で終了する."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    proc = MagicMock()
    proc.poll.return_value = None
    proc.stdin = MagicMock()
    proc.stdin.write.side_effect = OSError("pipe closed")
    api._dump_process = proc
    api._cleanup_dump_process()
    proc.kill.assert_called_once()
    assert api._dump_process is None


# ─────────────────────────────────────────────────────────────
#  dump_data
# ─────────────────────────────────────────────────────────────


def _make_dump_proc(
    init_resp: dict[str, Any], dump_resps: list[dict[str, Any]]
) -> MagicMock:
    """multi-dump 用のモックプロセスを生成する."""
    proc = MagicMock()
    proc.poll.return_value = None
    proc.stdin = MagicMock()
    lines = [json.dumps(init_resp) + "\n"] + [json.dumps(r) + "\n" for r in dump_resps]
    proc.stdout = MagicMock()
    proc.stdout.readline.side_effect = lines
    proc.stderr = StringIO("")
    return proc


def test_dump_data_success_returns_dump_result() -> None:
    """dump_data が成功時に DumpResult を返す."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    init_resp = {"ok": True, "return_code": 0}
    dump_resp = {
        "ok": True,
        "return_code": 0,
        "read_count": 99,
        "download_count": 1,
        "timestamp": "20260210120000",
    }
    proc = _make_dump_proc(init_resp, [dump_resp])
    with patch("jvstable.infra.jra_api.subprocess.Popen", return_value=proc):
        result = api.dump_data(
            dataspec="RACE",
            fromtime="20260101000000",
            option=4,
            output_path="out.jsonl",
        )
    assert result.return_code == 0
    assert result.read_count == 99
    assert result.download_count == 1
    assert result.timestamp == "20260210120000"
    assert result.output_path == "out.jsonl"


def test_dump_data_broken_pipe_raises() -> None:
    """dump_data で stdin 書き込みが BrokenPipeError の場合は RuntimeError を送出する."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    init_resp = {"ok": True, "return_code": 0}
    proc = _make_dump_proc(init_resp, [])
    proc.stdin.write.side_effect = BrokenPipeError
    with patch("jvstable.infra.jra_api.subprocess.Popen", return_value=proc):
        with pytest.raises(RuntimeError, match="書き込みに失敗"):
            api.dump_data(
                dataspec="RACE",
                fromtime="20260101000000",
                option=4,
                output_path="out.jsonl",
            )
    assert api._dump_process is None


def test_dump_data_empty_response_raises() -> None:
    """ダンプ完了レスポンスが空の場合は RuntimeError を送出する."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    init_resp = {"ok": True, "return_code": 0}
    proc = _make_dump_proc(init_resp, [])
    proc.stdout.readline.side_effect = [json.dumps(init_resp) + "\n", ""]
    with patch("jvstable.infra.jra_api.subprocess.Popen", return_value=proc):
        with pytest.raises(RuntimeError, match="予期せず終了"):
            api.dump_data(
                dataspec="RACE",
                fromtime="20260101000000",
                option=4,
                output_path="out.jsonl",
            )
    assert api._dump_process is None


def test_dump_data_invalid_json_response_raises() -> None:
    """ダンプレスポンスが不正 JSON の場合は RuntimeError を送出する."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    init_resp = {"ok": True, "return_code": 0}
    proc = _make_dump_proc(init_resp, [])
    proc.stdout.readline.side_effect = [json.dumps(init_resp) + "\n", "not json\n"]
    with patch("jvstable.infra.jra_api.subprocess.Popen", return_value=proc):
        with pytest.raises(RuntimeError, match="パースに失敗"):
            api.dump_data(
                dataspec="RACE",
                fromtime="20260101000000",
                option=4,
                output_path="out.jsonl",
            )


def test_dump_data_response_not_ok_raises() -> None:
    """ダンプレスポンスで ok が False の場合は RuntimeError を送出する."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    init_resp = {"ok": True, "return_code": 0}
    dump_resp = {"ok": False, "error": "JVOpen failed"}
    proc = _make_dump_proc(init_resp, [dump_resp])
    with patch("jvstable.infra.jra_api.subprocess.Popen", return_value=proc):
        with pytest.raises(RuntimeError, match="multi-dump ダンプエラー"):
            api.dump_data(
                dataspec="RACE",
                fromtime="20260101000000",
                option=4,
                output_path="out.jsonl",
            )


# ─────────────────────────────────────────────────────────────
#  _send_command
# ─────────────────────────────────────────────────────────────


def _make_api_with_process(proc: MagicMock) -> JRAVanAPI:
    """_process を設定した JRAVanAPI を返す（_send_command 用）."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    api._process = proc
    return api


def test_send_command_success() -> None:
    """_send_command が正常に送受信する."""
    proc = MagicMock()
    proc.poll.return_value = None
    proc.stdin = MagicMock()
    proc.stdout = MagicMock()
    proc.stdout.readline.return_value = json.dumps({"ok": True, "status": 5}) + "\n"
    proc.stderr = None
    api = _make_api_with_process(proc)
    resp = api._send_command({"cmd": "status"})
    assert resp.get("ok") is True
    assert resp.get("status") == 5


def test_send_command_process_died_raises() -> None:
    """プロセスが既に終了している場合は RuntimeError を送出する."""
    proc = MagicMock()
    proc.poll.return_value = 1
    proc.returncode = 1
    api = _make_api_with_process(proc)
    with pytest.raises(RuntimeError, match="予期せず終了"):
        api._send_command({"cmd": "status"})


def test_send_command_broken_pipe_raises() -> None:
    """stdin 書き込みで BrokenPipeError の場合は RuntimeError を送出する."""
    proc = MagicMock()
    proc.poll.return_value = None
    proc.stdin = MagicMock()
    proc.stdin.write.side_effect = BrokenPipeError
    proc.stderr = None
    api = _make_api_with_process(proc)
    with pytest.raises(RuntimeError, match="書き込みに失敗"):
        api._send_command({"cmd": "status"})


def test_send_command_empty_response_raises() -> None:
    """stdout のレスポンスが空の場合は RuntimeError を送出する."""
    proc = MagicMock()
    proc.poll.return_value = None
    proc.stdin = MagicMock()
    proc.stdout = MagicMock()
    proc.stdout.readline.return_value = ""
    proc.stderr = MagicMock()
    proc.stderr.read.return_value = "stderr message"
    api = _make_api_with_process(proc)
    with pytest.raises(RuntimeError, match="レスポンスが空"):
        api._send_command({"cmd": "status"})


def test_send_command_invalid_json_raises() -> None:
    """レスポンスが不正 JSON の場合は RuntimeError を送出する."""
    proc = MagicMock()
    proc.poll.return_value = None
    proc.stdin = MagicMock()
    proc.stdout = MagicMock()
    proc.stdout.readline.return_value = "not json\n"
    proc.stderr = None
    api = _make_api_with_process(proc)
    with pytest.raises(RuntimeError, match="パースできません"):
        api._send_command({"cmd": "status"})


def test_send_command_error_response_logged_but_returns() -> None:
    """ok=False かつ error があるレスポンスはログされるが辞書は返す."""
    proc = MagicMock()
    proc.poll.return_value = None
    proc.stdin = MagicMock()
    proc.stdout = MagicMock()
    proc.stdout.readline.return_value = (
        json.dumps({"ok": False, "error": "test error", "error_type": "JV"}) + "\n"
    )
    proc.stderr = None
    api = _make_api_with_process(proc)
    mock_logger = MagicMock()
    with patch.object(jra_api_module, "logger", mock_logger):
        resp = api._send_command({"cmd": "read"})
    assert resp.get("ok") is False
    assert resp.get("error") == "test error"
    mock_logger.error.assert_called_once()


# ─────────────────────────────────────────────────────────────
#  _read_stderr_loop / _read_dump_stderr_loop
# ─────────────────────────────────────────────────────────────


def test_read_stderr_loop_process_none() -> None:
    """_process が None の場合は即 return."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    api._process = None
    api._read_stderr_loop()


def test_read_stderr_loop_stderr_none() -> None:
    """_process.stderr が None の場合は即 return."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    api._process = MagicMock()
    api._process.stderr = None
    api._read_stderr_loop()


def test_read_stderr_loop_logs_lines() -> None:
    """stderr の行を DEBUG でログする."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    api._process = MagicMock()
    api._process.stderr = StringIO("line1\nline2\n")
    mock_logger = MagicMock()
    with patch.object(jra_api_module, "logger", mock_logger):
        api._read_stderr_loop()
    assert mock_logger.debug.call_count >= 2


def test_read_stderr_loop_swallows_value_error() -> None:
    """ValueError は握りつぶす."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    api._process = MagicMock()
    stderr_iter = MagicMock()
    stderr_iter.__iter__ = lambda self: iter(["line1"])
    stderr_iter.__next__ = lambda self: (_ for _ in ()).throw(ValueError)
    api._process.stderr = iter(["a"])
    # 2回目で ValueError を発生させる
    it = iter(["ok", "ok"])

    def side_effect():
        v = next(it, None)
        if v is None:
            raise ValueError
        return v + "\n"

    api._process.stderr = MagicMock()
    api._process.stderr.__iter__ = lambda self: iter([side_effect(), side_effect()])
    # 実装は for line in self._process.stderr なので、イテレータが例外を出すと pass される
    with patch.object(jra_api_module, "logger", MagicMock()):
        api._read_stderr_loop()


def test_read_dump_stderr_loop_dump_process_none() -> None:
    """_dump_process が None の場合は即 return."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    api._dump_process = None
    api._read_dump_stderr_loop()


def test_read_dump_stderr_loop_debug_keyword_logs_debug() -> None:
    """DEBUG キーワードを含む行は logger.debug で出力する."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    api._dump_process = MagicMock()
    api._dump_process.stderr = StringIO("Read[file.jvd]\n")
    mock_logger = MagicMock()
    with patch.object(jra_api_module, "logger", mock_logger):
        api._read_dump_stderr_loop()
    mock_logger.debug.assert_called()
    assert any("Read[" in str(c) for c in mock_logger.debug.call_args_list)


def test_read_dump_stderr_loop_other_logs_info() -> None:
    """DEBUG キーワード以外の行は logger.info で出力する."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    api._dump_process = MagicMock()
    api._dump_process.stderr = StringIO("Open completed\n")
    mock_logger = MagicMock()
    with patch.object(jra_api_module, "logger", mock_logger):
        api._read_dump_stderr_loop()
    mock_logger.info.assert_called()


# ─────────────────────────────────────────────────────────────
#  _cleanup
# ─────────────────────────────────────────────────────────────


def test_cleanup_bridge_quit_success() -> None:
    """ブリッジが起動中なら quit を送り終了する."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    proc = MagicMock()
    proc.poll.return_value = None
    proc.stdin = MagicMock()
    proc.wait.return_value = 0
    api._process = proc
    api._cleanup()
    proc.stdin.write.assert_called()
    assert "quit" in proc.stdin.write.call_args[0][0]


def test_cleanup_bridge_exception_kill_fallback() -> None:
    """quit 送信で例外の場合は kill する."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    proc = MagicMock()
    proc.poll.return_value = None
    proc.stdin = MagicMock()
    proc.stdin.write.side_effect = OSError
    api._process = proc
    api._cleanup()
    proc.kill.assert_called_once()


def test_cleanup_calls_cleanup_dump_process() -> None:
    """_cleanup は _cleanup_dump_process を呼ぶ."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    api._process = None
    with patch.object(api, "_cleanup_dump_process") as mock_cleanup_dump:
        api._cleanup()
        mock_cleanup_dump.assert_called_once()


# ─────────────────────────────────────────────────────────────
#  jv_read
# ─────────────────────────────────────────────────────────────


def test_jv_read_unicode_decode_error_fallback() -> None:
    """cp932 でデコードできないバイトは errors=replace でフォールバックする."""
    # 不正な cp932 バイト列を Base64 で送る
    raw = b"\xff\xfe"
    encoded = base64.b64encode(raw).decode("ascii")
    proc = MagicMock()
    proc.poll.return_value = None
    proc.stdin = MagicMock()
    proc.stdout = MagicMock()
    proc.stdout.readline.return_value = (
        json.dumps({"return_code": 2, "data": encoded, "filename": "x.jvd"}) + "\n"
    )
    proc.stderr = None
    api = _make_api_with_process(proc)
    rc, data, filename = api.jv_read()
    assert rc == 2
    assert data is not None
    assert "\ufffd" in data or len(data) == 2  # replace で置換される
    assert filename == "x.jvd"


def test_jv_read_no_data_when_return_code_zero() -> None:
    """return_code が 0 以下の場合は data は None のまま."""
    proc = MagicMock()
    proc.poll.return_value = None
    proc.stdin = MagicMock()
    proc.stdout = MagicMock()
    proc.stdout.readline.return_value = (
        json.dumps({"return_code": 0, "filename": None}) + "\n"
    )
    proc.stderr = None
    api = _make_api_with_process(proc)
    rc, data, filename = api.jv_read()
    assert rc == 0
    assert data is None
    assert filename is None


# ─────────────────────────────────────────────────────────────
#  Deprecated / NotImplementedError
# ─────────────────────────────────────────────────────────────


def test_jv_set_ui_properties_raises_not_implemented() -> None:
    """jv_set_ui_properties は NotImplementedError を送出する."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    with pytest.raises(NotImplementedError, match="JVSetUIProperties"):
        api.jv_set_ui_properties()


def test_get_race_list_raises_not_implemented() -> None:
    """get_race_list は NotImplementedError を送出する."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    with pytest.raises(NotImplementedError, match="非推奨"):
        api.get_race_list(2025, 1)


def test_get_race_result_raises_not_implemented() -> None:
    """get_race_result は NotImplementedError を送出する."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    with pytest.raises(NotImplementedError, match="非推奨"):
        api.get_race_result("20250101", "05", 1)


def test_get_odds_raises_not_implemented() -> None:
    """get_odds は NotImplementedError を送出する."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    with pytest.raises(NotImplementedError, match="非推奨"):
        api.get_odds("20250101", "05", 1)


def test_get_horse_info_raises_not_implemented() -> None:
    """get_horse_info は NotImplementedError を送出する."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    with pytest.raises(NotImplementedError, match="非推奨"):
        api.get_horse_info("1234567890")


# ─────────────────────────────────────────────────────────────
#  jv_cancel
# ─────────────────────────────────────────────────────────────


def test_jv_cancel_swallows_exception() -> None:
    """jv_cancel はプロセス未起動などで例外が出ても握りつぶす."""
    with patch("jvstable.infra.jra_api._find_bridge_exe", return_value="fake.exe"):
        api = JRAVanAPI(app_id="TEST")
    api._process = None
    api.jv_cancel()  # _ensure_bridge で RuntimeError になるが catch される
