"""JRA-VAN Data Lab. SDK JV-Linkラッパーモジュール（C# ブリッジ経由）.

このモジュールは外部システム（JV-Link COM）との接続を担当するため、
infra/ パッケージに配置される。

COM の呼び出しは C# プロセス (jvlink-bridge.exe) に委譲し、
stdin/stdout の JSON Lines プロトコルで通信する。
これにより Python 側の COM/STA 問題（デッドロック、BSTR マーシャリング）を回避する。

アーキテクチャ:
- BridgeProcessManager: プロセスライフサイクル管理（起動・監視・通信・終了）
- JRAVanAPI: JV-Link API メソッドラッパー（BridgeProcessManager に委譲）
"""

from __future__ import annotations

import base64
import json
import logging
import os
import platform
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional, Tuple

if TYPE_CHECKING:
    from jvstable.infra.dump_reader import DumpResult

if platform.system() != "Windows":
    raise RuntimeError("JV-LinkはWindows環境でのみ動作します")


logger = logging.getLogger(__name__)


def _find_bridge_exe() -> str:
    """jvlink-bridge.exe のパスを解決する.

    探索順序:
    1. 環境変数 JVLINK_BRIDGE_PATH
    2. プロジェクトルートの jvlink-bridge/bin 配下（開発時）
    3. プロジェクトルートの jvlink-bridge/publish 配下（publish 済み）
    4. PATH 上の jvlink-bridge.exe

    Raises:
        FileNotFoundError: jvlink-bridge.exe が見つからない場合
    """
    # 1. 環境変数
    env_path = os.environ.get("JVLINK_BRIDGE_PATH")
    if env_path and Path(env_path).is_file():
        return env_path

    # プロジェクトルート（src/jvstable/infra/jra_api.py → 4 階層上）
    project_root = Path(__file__).resolve().parents[3]

    # 2. 開発ビルド: jvlink-bridge/bin/Release|Debug/net*/win-x86/jvlink-bridge.exe
    #    publish/ サブディレクトリは除外（古い dotnet publish の残骸が混入するため）
    bin_dir = project_root / "jvlink-bridge" / "bin"
    if bin_dir.is_dir():
        candidates = [
            p
            for p in sorted(bin_dir.rglob("jvlink-bridge.exe"), reverse=True)
            if "publish" not in p.parts
        ]
        if candidates:
            return str(candidates[0])

    # 3. publish 済み
    publish_dir = project_root / "jvlink-bridge" / "publish"
    if publish_dir.is_dir():
        exe = publish_dir / "jvlink-bridge.exe"
        if exe.is_file():
            return str(exe)

    # 4. PATH 上
    found = shutil.which("jvlink-bridge")
    if found:
        return found

    raise FileNotFoundError(
        "jvlink-bridge.exe が見つかりません。\n"
        "以下のいずれかを実行してください:\n"
        "1. jvlink-bridge をビルドする:\n"
        "   cd jvlink-bridge && dotnet build\n"
        "2. 環境変数 JVLINK_BRIDGE_PATH に exe のパスを設定する\n"
        "3. jvlink-bridge.exe を PATH の通ったディレクトリに配置する"
    )


# ---------------------------------------------------------------------------
# BridgeProcessManager: プロセスライフサイクル管理
# ---------------------------------------------------------------------------


class BridgeProcessManager:
    """jvlink-bridge.exe プロセスのライフサイクル管理.

    ブリッジモード（対話的操作）と multi-dump モード（バッチダンプ）の
    2 種類のプロセスを管理する。
    """

    # C# bridge stderr → Python ログレベルの振り分けキーワード
    _BRIDGE_DEBUG_KEYWORDS: tuple[str, ...] = (
        "Read[",  # ファイル切替（大量出力）
        "Init:",  # 初期化詳細ステップ
        "Close:",  # JVClose 詳細
        "ダンプ応答送信完了",  # 応答完了（Python 側で既に記録）
    )
    _BRIDGE_ERROR_KEYWORDS: tuple[str, ...] = (
        "ERROR",  # C# 側で ERROR プレフィックス付きログ
        "ファイル異常",  # JVRead -402/-403
    )
    _BRIDGE_PROGRESS_INTERVAL = 60.0
    _BRIDGE_PROGRESS_RE = re.compile(r"進捗\s+(?:\d+%\s+)?(\d+)/(\d+)\s+ファイル")

    def __init__(self, app_id: str, bridge_exe: str) -> None:
        self._app_id = app_id
        self._bridge_exe = bridge_exe
        # ブリッジプロセス（対話的操作用、遅延初期化）
        self._process: Optional[subprocess.Popen[str]] = None
        self._stderr_thread: Optional[threading.Thread] = None
        # マルチダンプ用の persistent プロセス（遅延初期化）
        self._dump_process: Optional[subprocess.Popen[str]] = None
        self._dump_stderr_thread: Optional[threading.Thread] = None
        self._last_bridge_progress_at: float = 0.0

    # --- ブリッジモード ---

    def ensure_bridge(self) -> None:
        """ブリッジプロセスを起動する（未起動の場合のみ）.

        Raises:
            RuntimeError: ブリッジプロセスが予期せず終了した場合
        """
        if self._process is not None:
            if self._process.poll() is None:
                return
            raise RuntimeError(
                f"jvlink-bridge プロセスが予期せず終了しました "
                f"(exit_code={self._process.returncode})"
            )

        logger.info("jvlink-bridge ブリッジプロセスを起動: %s", self._bridge_exe)
        self._process = subprocess.Popen(
            [self._bridge_exe],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
        )

        self._stderr_thread = threading.Thread(
            target=self._read_stderr_loop,
            daemon=True,
            name="jvlink-bridge-stderr",
        )
        self._stderr_thread.start()

        resp = self.send_command({"cmd": "init", "app_id": self._app_id})
        if not resp.get("ok"):
            rc = resp.get("return_code", -1)
            err = resp.get("error", "不明なエラー")
            self.cleanup()
            raise RuntimeError(
                f"JVInitエラー: return_code={rc}, error={err}\n"
                "考えられる原因:\n"
                "1. JV-Linkがインストールされていない\n"
                "   → JRA-VAN Data Lab. SDKからインストールしてください\n"
                "   → URL: https://jra-van.jp/dlb/sdv/sdk.html\n"
                "2. JV-LinkのCOMオブジェクトが正しく登録されていない\n"
                "   → 管理者権限でJV-Linkを再インストールしてください"
            )
        logger.info("JV-Link ブリッジ初期化完了")

    def send_command(self, cmd: dict[str, Any]) -> dict[str, Any]:
        """C# ブリッジにコマンドを送信し、レスポンスを受け取る.

        Args:
            cmd: コマンド辞書（"cmd" キー必須）

        Returns:
            レスポンス辞書

        Raises:
            RuntimeError: プロセスが終了済み、または通信エラー
        """
        assert self._process is not None, "ensure_bridge() を先に呼び出すこと"
        if self._process.poll() is not None:
            raise RuntimeError(
                f"jvlink-bridge プロセスが予期せず終了しました "
                f"(exit_code={self._process.returncode})"
            )

        line = json.dumps(cmd, ensure_ascii=False) + "\n"
        try:
            assert self._process.stdin is not None
            self._process.stdin.write(line)
            self._process.stdin.flush()
        except (BrokenPipeError, OSError) as e:
            stderr_out = ""
            if self._process.stderr:
                try:
                    import selectors

                    sel = selectors.DefaultSelector()
                    sel.register(self._process.stderr, selectors.EVENT_READ)
                    ready = sel.select(timeout=1.0)
                    if ready:
                        stderr_out = self._process.stderr.read(4096) or ""
                    sel.close()
                except Exception:
                    pass
            raise RuntimeError(
                f"jvlink-bridge への書き込みに失敗: {e}"
                + (f"\nstderr: {stderr_out}" if stderr_out else "")
            ) from e

        assert self._process.stdout is not None
        resp_line = self._process.stdout.readline()
        if not resp_line:
            stderr_out = ""
            if self._process.stderr:
                try:
                    stderr_out = self._process.stderr.read() or ""
                except Exception:
                    pass
            raise RuntimeError(
                "jvlink-bridge からのレスポンスが空です。プロセスがクラッシュした可能性があります。"
                + (f"\nstderr: {stderr_out}" if stderr_out else "")
            )

        try:
            resp = json.loads(resp_line)
        except json.JSONDecodeError as e:
            raise RuntimeError(
                f"jvlink-bridge のレスポンスをパースできません: {resp_line!r}"
            ) from e

        if resp.get("ok") is False and "error" in resp:
            err_msg = resp.get("error", "不明なエラー")
            err_type = resp.get("error_type", "")
            logger.error(
                "jvlink-bridge エラー: [%s] %s (cmd=%s)",
                err_type,
                err_msg,
                cmd.get("cmd"),
            )

        return resp

    def _read_stderr_loop(self) -> None:
        """stderr を継続的に読み取り、ログに転記する."""
        if self._process is None or self._process.stderr is None:
            return
        try:
            for line in self._process.stderr:
                if line:
                    logger.debug("jvlink-bridge: %s", line.rstrip())
        except (ValueError, OSError):
            pass

    # --- マルチダンプモード ---

    def ensure_dump_process(self) -> None:
        """マルチダンプ用の persistent プロセスを起動する（未起動の場合のみ）.

        Raises:
            RuntimeError: プロセスの起動または JVInit に失敗した場合
        """
        if self._dump_process is not None:
            if self._dump_process.poll() is None:
                return
            logger.warning(
                "multi-dump プロセスが終了していました (exit_code=%s)、再起動します",
                self._dump_process.returncode,
            )
            self._dump_process = None

        logger.info("multi-dump プロセスを起動: %s", self._bridge_exe)
        self._dump_process = subprocess.Popen(
            [self._bridge_exe, "multi-dump", self._app_id],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
        )

        self._dump_stderr_thread = threading.Thread(
            target=self._read_dump_stderr_loop,
            daemon=True,
            name="jvlink-multi-dump-stderr",
        )
        self._dump_stderr_thread.start()

        assert self._dump_process.stdout is not None
        resp_line = self._dump_process.stdout.readline()
        if not resp_line:
            self._dump_process = None
            raise RuntimeError(
                "multi-dump プロセスからの初期化レスポンスが空です。"
                "プロセスがクラッシュした可能性があります。"
            )

        try:
            resp = json.loads(resp_line)
        except json.JSONDecodeError as e:
            self.cleanup_dump_process()
            raise RuntimeError(
                f"multi-dump 初期化レスポンスのパースに失敗: {resp_line!r}"
            ) from e

        if not resp.get("ok"):
            rc = resp.get("return_code", -1)
            err = resp.get("error", "不明なエラー")
            self.cleanup_dump_process()
            raise RuntimeError(
                f"JVInit エラー (multi-dump): return_code={rc}, error={err}\n"
                "考えられる原因:\n"
                "1. JV-Linkがインストールされていない\n"
                "   → JRA-VAN Data Lab. SDKからインストールしてください\n"
                "   → URL: https://jra-van.jp/dlb/sdv/sdk.html\n"
                "2. JV-LinkのCOMオブジェクトが正しく登録されていない\n"
                "   → 管理者権限でJV-Linkを再インストールしてください"
            )
        logger.info("multi-dump プロセス初期化完了（JVInit 1回のみ）")

    def send_dump_request(self, request: dict[str, Any]) -> dict[str, Any]:
        """マルチダンププロセスにリクエストを送信し、レスポンスを返す.

        Args:
            request: ダンプリクエスト辞書

        Returns:
            レスポンス辞書

        Raises:
            RuntimeError: 通信エラーまたはプロセスクラッシュ
        """
        assert self._dump_process is not None
        assert self._dump_process.stdin is not None
        assert self._dump_process.stdout is not None

        line = json.dumps(request, ensure_ascii=False) + "\n"
        try:
            self._dump_process.stdin.write(line)
            self._dump_process.stdin.flush()
        except (BrokenPipeError, OSError) as e:
            self._dump_process = None
            raise RuntimeError(f"multi-dump プロセスへの書き込みに失敗: {e}") from e

        resp_line = self._dump_process.stdout.readline()
        if not resp_line:
            self._dump_process = None
            raise RuntimeError(
                "multi-dump プロセスが予期せず終了しました。"
                "プロセスがクラッシュした可能性があります。"
            )

        try:
            return json.loads(resp_line)
        except json.JSONDecodeError as e:
            raise RuntimeError(
                f"multi-dump レスポンスのパースに失敗: {resp_line!r}"
            ) from e

    def _read_dump_stderr_loop(self) -> None:
        """multi-dump の stderr を継続的に読み取り、ログに転記する.

        C# 側の進捗ログ（「進捗 N/M ファイル」）は時間ベースで間引き、
        通常は debug、一定間隔超過時と最終ファイル到達時のみ info で出力する。
        """
        if self._dump_process is None or self._dump_process.stderr is None:
            return
        self._last_bridge_progress_at = 0.0
        try:
            for line in self._dump_process.stderr:
                if not line:
                    continue
                msg = line.rstrip()
                if any(kw in msg for kw in self._BRIDGE_ERROR_KEYWORDS):
                    logger.error("jvlink-bridge: %s", msg)
                elif any(kw in msg for kw in self._BRIDGE_DEBUG_KEYWORDS):
                    logger.debug("jvlink-bridge: %s", msg)
                elif (pm := self._BRIDGE_PROGRESS_RE.search(msg)) is not None:
                    now = time.monotonic()
                    is_last = pm.group(1) == pm.group(2)
                    elapsed = now - self._last_bridge_progress_at
                    if is_last or elapsed >= self._BRIDGE_PROGRESS_INTERVAL:
                        logger.info("jvlink-bridge: %s", msg)
                        self._last_bridge_progress_at = now
                    else:
                        logger.debug("jvlink-bridge: %s", msg)
                else:
                    logger.info("jvlink-bridge: %s", msg)
        except (ValueError, OSError):
            pass

    # --- クリーンアップ ---

    def cleanup_dump_process(self) -> None:
        """multi-dump プロセスを安全に終了する."""
        if self._dump_process is None:
            return
        if self._dump_process.poll() is not None:
            self._drain_and_join_dump_stderr()
            self._dump_process = None
            return
        try:
            assert self._dump_process.stdin is not None
            self._dump_process.stdin.write(json.dumps({"cmd": "quit"}) + "\n")
            self._dump_process.stdin.flush()
            self._dump_process.wait(timeout=10)
        except Exception:
            try:
                self._dump_process.kill()
                self._dump_process.wait(timeout=3)
            except Exception:
                pass
        # プロセス終了後、パイプ残行を stderr スレッドが読み切るまで待つ。
        # wait() 直後はパイプバッファにデータが残っている場合があるため、
        # スレッドに読み取り時間を与える。
        self._drain_and_join_dump_stderr()
        self._dump_process = None

    def _drain_and_join_dump_stderr(self) -> None:
        """stderr スレッドの完了を待つ。未読データがあれば直接読み取る."""
        thread = self._dump_stderr_thread
        if thread is None:
            return
        thread.join(timeout=3)
        if thread.is_alive():
            # スレッドがまだ動いている場合はさらに待つ
            thread.join(timeout=5)
        self._dump_stderr_thread = None
        # スレッドが終了しても読み残しがある場合に備え、パイプを直接ドレインする
        if self._dump_process is not None and self._dump_process.stderr is not None:
            try:
                remaining = self._dump_process.stderr.read()
                if remaining:
                    for line in remaining.splitlines():
                        line = line.strip()
                        if line:
                            logger.info("jvlink-bridge: %s", line)
            except (ValueError, OSError):
                pass

    def cleanup(self) -> None:
        """子プロセス（ブリッジ + multi-dump）を安全に終了する."""
        if self._process is not None and self._process.poll() is None:
            try:
                assert self._process.stdin is not None
                self._process.stdin.write(json.dumps({"cmd": "quit"}) + "\n")
                self._process.stdin.flush()
                self._process.wait(timeout=5)
            except Exception:
                try:
                    self._process.kill()
                    self._process.wait(timeout=3)
                except Exception:
                    pass
        self.cleanup_dump_process()


# ---------------------------------------------------------------------------
# JRAVanAPI: JV-Link API メソッドラッパー
# ---------------------------------------------------------------------------


class JRAVanAPI:
    """JV-Linkラッパークラス（C# ブリッジ経由）.

    2つのモードをサポートする:

    1. **ダンプモード（推奨）**: ``dump_data()`` で jvlink-bridge.exe dump を起動し、
       JVOpen → JVRead ループ → JSONL 書き出しを一括で行う。
       Python 側は完了を待つだけで、JV-Link COM との対話は C# 内で完結する。
       蓄積系データ（load-data）はすべてこのモードを使用する。

    2. **ブリッジモード**: stdin/stdout の JSON Lines プロトコルで対話的に操作する。
       リアルタイム取得など、対話的な操作に使用する。
       ブリッジプロセスは最初の対話的メソッド呼び出し時に遅延初期化される。

    プロセス管理は BridgeProcessManager に委譲する。
    """

    def __init__(self, app_id: str = "UNKNOWN") -> None:
        """JV-Linkオブジェクトを初期化.

        Args:
            app_id: アプリケーションID（最大64バイト、半角のみ）
        """
        self._app_id = app_id
        self._bridge_exe = _find_bridge_exe()
        self._pm = BridgeProcessManager(app_id, self._bridge_exe)
        logger.info("JRAVanAPI 初期化: bridge_exe=%s", self._bridge_exe)

    # --- 後方互換用プロパティ（テストがアクセスするため） ---

    @property
    def _process(self) -> Optional[subprocess.Popen[str]]:
        return self._pm._process

    @_process.setter
    def _process(self, value: Optional[subprocess.Popen[str]]) -> None:
        self._pm._process = value

    @property
    def _stderr_thread(self) -> Optional[threading.Thread]:
        return self._pm._stderr_thread

    @_stderr_thread.setter
    def _stderr_thread(self, value: Optional[threading.Thread]) -> None:
        self._pm._stderr_thread = value

    @property
    def _dump_process(self) -> Optional[subprocess.Popen[str]]:
        return self._pm._dump_process

    @_dump_process.setter
    def _dump_process(self, value: Optional[subprocess.Popen[str]]) -> None:
        self._pm._dump_process = value

    @property
    def _dump_stderr_thread(self) -> Optional[threading.Thread]:
        return self._pm._dump_stderr_thread

    @_dump_stderr_thread.setter
    def _dump_stderr_thread(self, value: Optional[threading.Thread]) -> None:
        self._pm._dump_stderr_thread = value

    # --- プロセス管理委譲（後方互換） ---

    def _ensure_bridge(self) -> None:
        """ブリッジプロセスを起動する.

        注意: テストが self._cleanup() のパッチを検証するため、
        PM に完全委譲せず self のメソッドを経由する。
        """
        if self._process is not None:
            if self._process.poll() is None:
                return
            raise RuntimeError(
                f"jvlink-bridge プロセスが予期せず終了しました "
                f"(exit_code={self._process.returncode})"
            )

        logger.info("jvlink-bridge ブリッジプロセスを起動: %s", self._bridge_exe)
        self._pm._process = subprocess.Popen(
            [self._bridge_exe],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
        )

        stderr_thread = threading.Thread(
            target=self._pm._read_stderr_loop,
            daemon=True,
            name="jvlink-bridge-stderr",
        )
        self._pm._stderr_thread = stderr_thread
        stderr_thread.start()

        resp = self._send_command({"cmd": "init", "app_id": self._app_id})
        if not resp.get("ok"):
            rc = resp.get("return_code", -1)
            err = resp.get("error", "不明なエラー")
            self._cleanup()
            raise RuntimeError(
                f"JVInitエラー: return_code={rc}, error={err}\n"
                "考えられる原因:\n"
                "1. JV-Linkがインストールされていない\n"
                "   → JRA-VAN Data Lab. SDKからインストールしてください\n"
                "   → URL: https://jra-van.jp/dlb/sdv/sdk.html\n"
                "2. JV-LinkのCOMオブジェクトが正しく登録されていない\n"
                "   → 管理者権限でJV-Linkを再インストールしてください"
            )
        logger.info("JV-Link ブリッジ初期化完了")

    def _ensure_dump_process(self) -> None:
        """マルチダンプ用プロセスを起動する.

        注意: テストが self._cleanup_dump_process() のパッチを検証するため、
        PM に完全委譲せず self のメソッドを経由する。
        """
        if self._dump_process is not None:
            if self._dump_process.poll() is None:
                return
            logger.warning(
                "multi-dump プロセスが終了していました (exit_code=%s)、再起動します",
                self._dump_process.returncode,
            )
            self._pm._dump_process = None

        logger.info("multi-dump プロセスを起動: %s", self._bridge_exe)
        self._pm._dump_process = subprocess.Popen(
            [self._bridge_exe, "multi-dump", self._app_id],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
        )

        dump_stderr_thread = threading.Thread(
            target=self._pm._read_dump_stderr_loop,
            daemon=True,
            name="jvlink-multi-dump-stderr",
        )
        self._pm._dump_stderr_thread = dump_stderr_thread
        dump_stderr_thread.start()

        assert self._dump_process is not None
        assert self._dump_process.stdout is not None
        resp_line = self._dump_process.stdout.readline()
        if not resp_line:
            self._pm._dump_process = None
            raise RuntimeError(
                "multi-dump プロセスからの初期化レスポンスが空です。"
                "プロセスがクラッシュした可能性があります。"
            )

        try:
            resp = json.loads(resp_line)
        except json.JSONDecodeError as e:
            self._cleanup_dump_process()
            raise RuntimeError(
                f"multi-dump 初期化レスポンスのパースに失敗: {resp_line!r}"
            ) from e

        if not resp.get("ok"):
            rc = resp.get("return_code", -1)
            err = resp.get("error", "不明なエラー")
            self._cleanup_dump_process()
            raise RuntimeError(
                f"JVInit エラー (multi-dump): return_code={rc}, error={err}\n"
                "考えられる原因:\n"
                "1. JV-Linkがインストールされていない\n"
                "   → JRA-VAN Data Lab. SDKからインストールしてください\n"
                "   → URL: https://jra-van.jp/dlb/sdv/sdk.html\n"
                "2. JV-LinkのCOMオブジェクトが正しく登録されていない\n"
                "   → 管理者権限でJV-Linkを再インストールしてください"
            )
        logger.info("multi-dump プロセス初期化完了（JVInit 1回のみ）")

    def _send_command(self, cmd: dict[str, Any]) -> dict[str, Any]:
        """コマンド送信（BridgeProcessManager に委譲）."""
        return self._pm.send_command(cmd)

    def _read_stderr_loop(self) -> None:
        """stderr 読み取り（BridgeProcessManager に委譲）."""
        self._pm._read_stderr_loop()

    def _read_dump_stderr_loop(self) -> None:
        """dump stderr 読み取り（BridgeProcessManager に委譲）."""
        self._pm._read_dump_stderr_loop()

    def _cleanup(self) -> None:
        """子プロセスを安全に終了する.

        注意: テストが self._cleanup_dump_process() のパッチを検証するため、
        PM に完全委譲せず self のメソッドを経由する。
        """
        if self._process is not None and self._process.poll() is None:
            try:
                assert self._process.stdin is not None
                self._process.stdin.write(json.dumps({"cmd": "quit"}) + "\n")
                self._process.stdin.flush()
                self._process.wait(timeout=5)
            except Exception:
                try:
                    self._process.kill()
                    self._process.wait(timeout=3)
                except Exception:
                    pass
        self._cleanup_dump_process()

    def _cleanup_dump_process(self) -> None:
        """multi-dump プロセスを終了する（BridgeProcessManager に委譲）."""
        self._pm.cleanup_dump_process()

    def cleanup_dump_process(self) -> None:
        """multi-dump プロセスを安全に終了する（パブリック API）."""
        self._cleanup_dump_process()

    def ensure_jvlink_ready(self) -> None:
        """multi-dump プロセスを事前起動し、JVInit を完了させる.

        レジュームモードでも JV-Link のダイアログ（認証・更新通知等）が
        フェーズ処理開始前に表示されることを保証する。
        """
        self._ensure_dump_process()

    # --- API メソッド ---

    @property
    def dump_process_pid(self) -> int | None:
        """multi-dump プロセスの PID を返す（tail-f 読取時の死活監視用）."""
        proc = self._pm._dump_process
        if proc is not None and proc.poll() is None:
            return proc.pid
        return None

    def start_dump(
        self,
        dataspec: str,
        fromtime: str,
        option: int,
        output_path: str,
        buffer_size: int = 110000,
    ) -> "DumpResult":
        """ダンプリクエストを送信し、早期応答（ack）で即座に DumpResult を返す.

        C# 側は ack 送信後も JSONL ファイルへの書き出しを継続する。
        呼び出し側は戻り値の ``read_count > 0`` の場合、JSONL の tail-f 読取を
        開始し、読取完了後に ``wait_dump_completion()`` で完了応答を回収すること。

        ``read_count == 0`` または ``return_code != 0`` の場合は完了応答も
        内部で消費済みのため、``wait_dump_completion()`` の呼び出しは不要である。

        Args:
            dataspec: データ種別ID（RACE, DIFF, DIFN, MING, BLDN, COMM 等）
            fromtime: 読み出し開始ポイント時刻（YYYYMMDDhhmmss 形式）
            option: JV-Link オプション
            output_path: 出力 JSONL ファイルのパス
            buffer_size: JVRead バッファサイズ

        Returns:
            DumpResult: JVOpen の結果（read_count=0 の場合は「データなし」）

        Raises:
            RuntimeError: 通信エラーまたは JVOpen エラー
        """
        from jvstable.infra.dump_reader import DumpResult

        self._ensure_dump_process()

        request = {
            "cmd": "dump",
            "dataspec": dataspec,
            "fromtime": fromtime,
            "option": option,
            "output_path": output_path,
            "buffer_size": buffer_size,
        }

        logger.info(
            "multi-dump リクエスト送信: dataspec=%s, fromtime=%s, option=%s",
            dataspec,
            fromtime,
            option,
        )

        # リクエスト送信
        assert self._dump_process is not None
        assert self._dump_process.stdin is not None
        assert self._dump_process.stdout is not None

        line = json.dumps(request, ensure_ascii=False) + "\n"
        try:
            self._dump_process.stdin.write(line)
            self._dump_process.stdin.flush()
        except (BrokenPipeError, OSError) as e:
            self._pm._dump_process = None
            raise RuntimeError(f"multi-dump プロセスへの書き込みに失敗: {e}") from e

        # 早期応答（ack）を読み取る
        ack_line = self._dump_process.stdout.readline()
        if not ack_line:
            self._pm._dump_process = None
            raise RuntimeError(
                "multi-dump プロセスが予期せず終了しました（ack 応答なし）。"
            )
        try:
            ack = json.loads(ack_line)
        except json.JSONDecodeError as e:
            raise RuntimeError(
                f"multi-dump ack 応答のパースに失敗: {ack_line!r}"
            ) from e

        if ack.get("type") != "ack":
            raise RuntimeError(
                f"multi-dump: ack 応答を期待したが type={ack.get('type')!r} を受信"
            )

        result = DumpResult(
            return_code=ack.get("return_code", -1),
            read_count=ack.get("read_count", 0),
            download_count=ack.get("download_count", 0),
            timestamp=ack.get("timestamp", ""),
            output_path=output_path,
        )

        if not ack.get("ok"):
            # ack.ok=false: C# は即座に done も送信するため、ここで消費する
            self._consume_done_response()
            logger.info(
                "multi-dump ack: データなしまたはエラー: dataspec=%s, rc=%s, read_count=%s",
                dataspec,
                result.return_code,
                result.read_count,
            )
            return result

        logger.info(
            "multi-dump ack 受信（書出し中）: dataspec=%s, read_count=%s, download_count=%s",
            dataspec,
            result.read_count,
            result.download_count,
        )
        return result

    def wait_dump_completion(self) -> dict[str, Any]:
        """C# の完了応答（done）を読み取る.

        ``start_dump()`` が ``read_count > 0`` の DumpResult を返した場合にのみ
        呼び出すこと。JSONL の tail-f 読取が完了した後に呼ぶ。

        Returns:
            完了応答の辞書（type="done", ok, return_code, read_count 等）

        Raises:
            RuntimeError: 通信エラーまたはパースエラー
        """
        return self._consume_done_response()

    def _consume_done_response(self) -> dict[str, Any]:
        """stdout から done 応答を1行読み取って返す.

        プロセスが既に終了している場合は例外を投げずに合成応答を返す
        （Ctrl+C 等による正常中断を許容するため）。
        """
        if self._dump_process is None or self._dump_process.poll() is not None:
            logger.debug("multi-dump プロセスが既に終了している（done 応答スキップ）")
            return {"type": "done", "ok": False, "error": "プロセスが既に終了している"}

        assert self._dump_process.stdout is not None

        done_line = self._dump_process.stdout.readline()
        if not done_line:
            self._pm._dump_process = None
            logger.debug("multi-dump プロセスが予期せず終了（done 応答なし）")
            return {"type": "done", "ok": False, "error": "プロセスが予期せず終了"}
        try:
            done = json.loads(done_line)
        except json.JSONDecodeError as e:
            raise RuntimeError(
                f"multi-dump done 応答のパースに失敗: {done_line!r}"
            ) from e

        if done.get("type") != "done":
            logger.warning(
                "multi-dump: done 応答を期待したが type=%s を受信",
                done.get("type"),
            )

        if not done.get("ok"):
            error = done.get("error", "")
            if error:
                logger.warning("multi-dump done エラー: %s", error)

        logger.debug(
            "multi-dump done 受信: ok=%s, read_count=%s",
            done.get("ok"),
            done.get("read_count"),
        )
        return done

    def dump_data(
        self,
        dataspec: str,
        fromtime: str,
        option: int,
        output_path: str,
        buffer_size: int = 110000,
    ) -> "DumpResult":
        """JV-Link データをダンプファイルに一括書き出す（同期版）.

        ``start_dump()`` + ``wait_dump_completion()`` を順次呼び出す
        後方互換ラッパー。ダンプが完全に完了してから DumpResult を返す。

        並列パイプラインでは ``start_dump()`` と ``wait_dump_completion()`` を
        個別に呼び出すこと。

        Args:
            dataspec: データ種別ID
            fromtime: 読み出し開始ポイント時刻
            option: JV-Link オプション
            output_path: 出力 JSONL ファイルのパス
            buffer_size: JVRead バッファサイズ

        Returns:
            DumpResult: ダンプ結果のメタデータ

        Raises:
            RuntimeError: ダンプ処理が失敗した場合
        """
        result = self.start_dump(
            dataspec=dataspec,
            fromtime=fromtime,
            option=option,
            output_path=output_path,
            buffer_size=buffer_size,
        )

        # ack.ok=true の場合のみ done を待つ（false の場合は start_dump 内で消費済み）
        if result.return_code == 0 and result.read_count > 0:
            done = self.wait_dump_completion()
            if not done.get("ok"):
                error = done.get("error", "不明なエラー")
                raise RuntimeError(f"multi-dump ダンプエラー: {error}")

        logger.info(
            "multi-dump 完了: dataspec=%s, return_code=%s, read_count=%s",
            dataspec,
            result.return_code,
            result.read_count,
        )
        return result

    def jv_open(
        self,
        dataspec: str,
        fromtime: str,
        option: int,
    ) -> Tuple[int, int, int, str]:
        """蓄積系データの取得要求（ブリッジモード）.

        注意: 蓄積系データの一括取得には dump_data() を推奨する。

        Args:
            dataspec: データ種別ID
            fromtime: 読み出し開始ポイント時刻
            option: オプション

        Returns:
            (return_code, readcount, downloadcount, lastfiletimestamp)のタプル
        """
        self._pm.ensure_bridge()
        resp = self._pm.send_command(
            {
                "cmd": "open",
                "dataspec": dataspec,
                "fromtime": fromtime,
                "option": option,
            }
        )
        return (
            resp.get("return_code", -1),
            resp.get("readcount", 0),
            resp.get("downloadcount", 0),
            resp.get("timestamp", ""),
        )

    def jv_status(self) -> int:
        """ダウンロード進捗情報の取得.

        Returns:
            ダウンロード完了ファイル数（負の値の場合はエラーコード）
        """
        self._pm.ensure_bridge()
        resp = self._pm.send_command({"cmd": "status"})
        return resp.get("status", -1)

    def jv_read(
        self, buffer_size: int = 60000
    ) -> Tuple[int, Optional[str], Optional[str]]:
        """JV-Dataの読み込み（ブリッジモード）.

        注意: 蓄積系データの一括取得には dump_data() を推奨する。

        Args:
            buffer_size: バッファサイズ

        Returns:
            (return_code, data, filename)のタプル
        """
        self._pm.ensure_bridge()
        resp = self._pm.send_command(
            {
                "cmd": "read",
                "buffer_size": buffer_size,
            }
        )
        return_code = resp.get("return_code", 0)

        data: Optional[str] = None
        filename: Optional[str] = resp.get("filename")

        if return_code > 0 and resp.get("data"):
            raw_bytes = base64.b64decode(resp["data"])
            try:
                data = raw_bytes.decode("cp932")
            except UnicodeDecodeError:
                data = raw_bytes.decode("cp932", errors="replace")

        return (return_code, data, filename)

    def jv_close(self) -> int:
        """JV-Data読み込み処理の終了（ブリッジモード）.

        Returns:
            0=正常、負の値=エラーコード
        """
        self._pm.ensure_bridge()
        resp = self._pm.send_command({"cmd": "close"})
        return resp.get("return_code", -1)

    def jv_skip(self) -> None:
        """JV-Dataの読みとばし（ブリッジモード）."""
        self._pm.ensure_bridge()
        self._pm.send_command({"cmd": "skip"})

    def jv_rt_open(self, dataspec: str, key: str) -> int:
        """リアルタイム系データの取得要求.

        Args:
            dataspec: データ種別ID
            key: 要求キー

        Returns:
            return_code
        """
        self._pm.ensure_bridge()
        resp = self._pm.send_command(
            {
                "cmd": "rt_open",
                "dataspec": dataspec,
                "key": key,
            }
        )
        return resp.get("return_code", -1)

    def jv_cancel(self) -> None:
        """ダウンロードスレッドの停止."""
        try:
            self._pm.ensure_bridge()
            self._pm.send_command({"cmd": "cancel"})
        except Exception:
            pass

    def __del__(self) -> None:
        """デストラクタ: 子プロセスを終了する."""
        try:
            self._pm.cleanup()
        except Exception:
            pass
