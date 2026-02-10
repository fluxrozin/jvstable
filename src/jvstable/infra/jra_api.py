"""JRA-VAN Data Lab. SDK JV-Linkラッパーモジュール（C# ブリッジ経由）.

このモジュールは外部システム（JV-Link COM）との接続を担当するため、
infra/ パッケージに配置される。

COM の呼び出しは C# プロセス (jvlink-bridge.exe) に委譲し、
stdin/stdout の JSON Lines プロトコルで通信する。
これにより Python 側の COM/STA 問題（デッドロック、BSTR マーシャリング）を回避する。
"""

from __future__ import annotations

import base64
import json
import logging
import os
import platform
import shutil
import subprocess
import threading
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

    # 2. 開発ビルド: jvlink-bridge/bin/Debug|Release/net*/win-x86/jvlink-bridge.exe
    bin_dir = project_root / "jvlink-bridge" / "bin"
    if bin_dir.is_dir():
        for exe in sorted(bin_dir.rglob("jvlink-bridge.exe"), reverse=True):
            return str(exe)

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
    """

    def __init__(self, app_id: str = "UNKNOWN") -> None:
        """
        JV-Linkオブジェクトを初期化.

        Args:
            app_id: アプリケーションID（最大64バイト、半角のみ）
        """
        self._app_id = app_id
        self._bridge_exe = _find_bridge_exe()
        # ブリッジプロセスは遅延初期化（対話的操作の初回呼び出し時に起動）
        self._process: Optional[subprocess.Popen[str]] = None
        self._stderr_thread: Optional[threading.Thread] = None
        # マルチダンプ用の persistent プロセス（遅延初期化）
        self._dump_process: Optional[subprocess.Popen[str]] = None
        self._dump_stderr_thread: Optional[threading.Thread] = None
        logger.info("JRAVanAPI 初期化: bridge_exe=%s", self._bridge_exe)

    def _ensure_bridge(self) -> None:
        """ブリッジプロセスを起動する（未起動の場合のみ）.

        対話的操作（jv_open, jv_read 等）の前に呼び出す。
        ダンプモード（dump_data）では不要。

        Raises:
            RuntimeError: ブリッジプロセスが予期せず終了した場合
        """
        if self._process is not None:
            if self._process.poll() is None:
                return  # 起動中
            # 以前起動したプロセスが終了している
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
            bufsize=1,  # 行バッファ
        )

        # stderr バックグラウンドリーダーを起動
        self._stderr_thread = threading.Thread(
            target=self._read_stderr_loop,
            daemon=True,
            name="jvlink-bridge-stderr",
        )
        self._stderr_thread.start()

        # init コマンドを送信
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
        """マルチダンプ用の persistent プロセスを起動する（未起動の場合のみ）.

        jvlink-bridge.exe multi-dump <app_id> を起動し、JVInit を1回だけ実行する。
        以降は stdin/stdout で複数のダンプリクエストを処理する。

        Raises:
            RuntimeError: プロセスの起動または JVInit に失敗した場合
        """
        if self._dump_process is not None:
            if self._dump_process.poll() is None:
                return  # 起動中
            # 以前のプロセスが終了している → 再起動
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
            bufsize=1,  # 行バッファ
        )

        # stderr バックグラウンドリーダーを起動
        self._dump_stderr_thread = threading.Thread(
            target=self._read_dump_stderr_loop,
            daemon=True,
            name="jvlink-multi-dump-stderr",
        )
        self._dump_stderr_thread.start()

        # init レスポンスを読み取り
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

    # C# bridge stderr → Python ログレベルの振り分けキーワード
    _BRIDGE_DEBUG_KEYWORDS: tuple[str, ...] = (
        "Read[",  # ファイル切替（大量出力）
        "Init:",  # 初期化詳細ステップ
        "Close:",  # JVClose 詳細
        "ダンプ応答送信完了",  # 応答完了（Python 側で既に記録）
    )

    def _read_dump_stderr_loop(self) -> None:
        """multi-dump の stderr を継続的に読み取り、ログに転記する.

        C# bridge からの stderr 行を内容に応じて INFO / DEBUG に振り分ける。
        - ファイル切替（Read[xxx]）、初期化詳細、Close 詳細 → DEBUG
        - それ以外（Open 結果、進捗、完了、エラー等）→ INFO
        """
        if self._dump_process is None or self._dump_process.stderr is None:
            return
        try:
            for line in self._dump_process.stderr:
                if line:
                    msg = line.rstrip()
                    if any(kw in msg for kw in self._BRIDGE_DEBUG_KEYWORDS):
                        logger.debug("jvlink-bridge: %s", msg)
                    else:
                        logger.info("jvlink-bridge: %s", msg)
        except (ValueError, OSError):
            pass

    def _cleanup_dump_process(self) -> None:
        """multi-dump プロセスを安全に終了する."""
        if self._dump_process is None:
            return
        if self._dump_process.poll() is not None:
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
        self._dump_process = None

    def dump_data(
        self,
        dataspec: str,
        fromtime: str,
        option: int,
        output_path: str,
        buffer_size: int = 110000,
    ) -> "DumpResult":
        """JV-Link データをダンプファイルに一括書き出す.

        persistent な multi-dump プロセスにダンプリクエストを送信する。
        JVInit は初回起動時に1回だけ呼ばれ、以降のリクエストでは
        JVOpen → JVRead ループ → JSONL 書き出し → JVClose のみ実行する。

        Args:
            dataspec: データ種別ID（RACE, DIFF, DIFN, MING, BLDN, COMM 等）
            fromtime: 読み出し開始ポイント時刻（YYYYMMDDhhmmss 形式）
            option: JV-Link オプション（1=通常, 2=今週, 3=セットアップ, 4=ダイアログ無しセットアップ）
            output_path: 出力 JSONL ファイルのパス
            buffer_size: JVRead バッファサイズ（デフォルト: 110000）

        Returns:
            DumpResult: ダンプ結果のメタデータ

        Raises:
            RuntimeError: ダンプ処理が失敗した場合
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

        # 完了レスポンスを待機
        resp_line = self._dump_process.stdout.readline()
        if not resp_line:
            self._dump_process = None
            raise RuntimeError(
                "multi-dump プロセスが予期せず終了しました。"
                "プロセスがクラッシュした可能性があります。"
            )

        try:
            resp = json.loads(resp_line)
        except json.JSONDecodeError as e:
            raise RuntimeError(
                f"multi-dump レスポンスのパースに失敗: {resp_line!r}"
            ) from e

        if not resp.get("ok"):
            error = resp.get("error", "不明なエラー")
            raise RuntimeError(f"multi-dump ダンプエラー: {error}")

        result = DumpResult(
            return_code=resp.get("return_code", -1),
            read_count=resp.get("read_count", 0),
            download_count=resp.get("download_count", 0),
            timestamp=resp.get("timestamp", ""),
            output_path=output_path,
        )
        logger.info(
            "multi-dump 完了: dataspec=%s, return_code=%s, read_count=%s",
            dataspec,
            result.return_code,
            result.read_count,
        )
        return result

    def _send_command(self, cmd: dict[str, Any]) -> dict[str, Any]:
        """C# ブリッジにコマンドを送信し、レスポンスを受け取る.

        Args:
            cmd: コマンド辞書（"cmd" キー必須）

        Returns:
            レスポンス辞書

        Raises:
            RuntimeError: プロセスが終了済み、または通信エラー
        """
        assert self._process is not None, "_ensure_bridge() を先に呼び出すこと"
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
            # stderr から追加情報を取得
            stderr_out = ""
            if self._process.stderr:
                try:
                    # ノンブロッキングで読み取り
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

        # レスポンスを1行読み取り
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

        # エラーレスポンスの検出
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
        """stderr を継続的に読み取り、ログに転記する（バックグラウンドスレッド）.

        C# ブリッジの stderr パイプバッファが満杯にならないよう、
        継続的に読み取る。daemon スレッドのため、メインスレッド終了時に自動停止する。
        """
        if self._process is None or self._process.stderr is None:
            return
        try:
            for line in self._process.stderr:
                if line:
                    logger.debug("jvlink-bridge: %s", line.rstrip())
        except (ValueError, OSError):
            # パイプ閉鎖 or プロセス終了
            pass

    def _cleanup(self) -> None:
        """子プロセス（ブリッジ + multi-dump）を安全に終了する."""
        # ブリッジモードのプロセス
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
        # multi-dump プロセス
        self._cleanup_dump_process()

    def __del__(self) -> None:
        """デストラクタ: 子プロセスを終了する."""
        try:
            self._cleanup()
        except Exception:
            pass

    def jv_open(
        self,
        dataspec: str,
        fromtime: str,
        option: int,
    ) -> Tuple[int, int, int, str]:
        """
        蓄積系データの取得要求（ブリッジモード）.

        注意: 蓄積系データの一括取得には dump_data() を推奨する。
        このメソッドはリアルタイム取得や後方互換のために残されている。

        Args:
            dataspec: データ種別ID（4桁固定、複数指定可能）
            fromtime: 読み出し開始ポイント時刻（YYYYMMDDhhmmss形式）
                     または開始-終了時刻（YYYYMMDDhhmmss-YYYYMMDDhhmmss形式）
            option: オプション（1=通常データ、2=今週データ、3=セットアップデータ、4=ダイアログ無しセットアップ）

        Returns:
            (return_code, readcount, downloadcount, lastfiletimestamp)のタプル
            - return_code: 0=正常、負の値=エラーコード
            - readcount: 該当する全ファイル数
            - downloadcount: ダウンロードが必要なファイル数
            - lastfiletimestamp: 最も新しいファイルのタイムスタンプ（YYYYMMDDhhmmss形式）
        """
        self._ensure_bridge()
        resp = self._send_command(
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
        """
        ダウンロード進捗情報の取得.

        Returns:
            ダウンロード完了ファイル数（負の値の場合はエラーコード）
        """
        self._ensure_bridge()
        resp = self._send_command({"cmd": "status"})
        return resp.get("status", -1)

    def jv_read(
        self, buffer_size: int = 60000
    ) -> Tuple[int, Optional[str], Optional[str]]:
        """
        JV-Dataの読み込み（ブリッジモード）.

        注意: 蓄積系データの一括取得には dump_data() を推奨する。

        Args:
            buffer_size: バッファサイズ

        Returns:
            (return_code, data, filename)のタプル
            - return_code: >0=正常（読み込んだバイト数）、-1=ファイル切替、
                          0=EOF、-3=ダウンロード/解凍待ち、その他負の値=エラー
            - data: 読み込んだデータ（文字列、Shift-JISエンコーディング）
            - filename: 現在読み込み中のファイル名
        """
        self._ensure_bridge()
        resp = self._send_command(
            {
                "cmd": "read",
                "buffer_size": buffer_size,
            }
        )
        return_code = resp.get("return_code", 0)

        data: Optional[str] = None
        filename: Optional[str] = resp.get("filename")

        if return_code > 0 and resp.get("data"):
            # Base64 デコード → cp932 バイト列 → str
            raw_bytes = base64.b64decode(resp["data"])
            try:
                data = raw_bytes.decode("cp932")
            except UnicodeDecodeError:
                data = raw_bytes.decode("cp932", errors="replace")

        return (return_code, data, filename)

    def jv_close(self) -> int:
        """
        JV-Data読み込み処理の終了（ブリッジモード）.

        Returns:
            0=正常、負の値=エラーコード
        """
        self._ensure_bridge()
        resp = self._send_command({"cmd": "close"})
        return resp.get("return_code", -1)

    def jv_skip(self) -> None:
        """
        JV-Dataの読みとばし（ブリッジモード）.

        現在読み込み中のファイルにレコードが残っていても
        次のファイルの先頭までファイルポインタを進める。

        蓄積系データは1つのファイルにレコード種別は1種類しか収容されていないため、
        不要なレコード種別を検出した場合にJVSkipを呼び出すことで
        そのファイル内の残りのレコードを効率的にスキップできる。
        """
        self._ensure_bridge()
        self._send_command({"cmd": "skip"})

    def jv_rt_open(self, dataspec: str, key: str) -> int:
        """
        リアルタイム系データの取得要求.

        Args:
            dataspec: データ種別ID（4桁固定、1つのみ指定可能）
                     例: 0B30=速報オッズ、0B11=馬体重、0B14=開催情報
            key: 要求キー
                 - レース単位: YYYYMMDDJJRR（例: 202602010511 = 2026/2/1 東京11R）
                 - 開催日単位: YYYYMMDD（0B14のみ）

        Returns:
            return_code:
                >= 0: 成功（読み取りファイル数）
                -1: 該当データなし
                -111: dataspecパラメータ不正
                -114: keyパラメータ不正
                -201: JVInit未実行
                -202: 前回のJVClose未実行
                -301〜-303: 認証エラー
                -401〜-431: サーバーエラー
                -504: サーバーメンテナンス中
        """
        self._ensure_bridge()
        resp = self._send_command(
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
            self._ensure_bridge()
            self._send_command({"cmd": "cancel"})
        except Exception:
            # プロセスが既に終了している場合は無視
            pass

    def jv_set_ui_properties(self) -> int:
        """
        JV-Linkの設定変更（ダイアログ版）.

        注意: C# ブリッジ経由では GUI ダイアログは表示されない。
        直接 JV-Link の設定を変更する場合は JV-Link の管理ツールを使用すること。

        Returns:
            0=正常、-100=エラー
        """
        raise NotImplementedError(
            "JVSetUIProperties は C# ブリッジ経由では利用できません。"
            "JV-Link の設定変更は JV-Link の管理ツールから直接行ってください。"
        )

    # 後方互換性のためのメソッド（非推奨）
    def get_race_list(
        self,
        year: int,
        month: int,
        course: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """
        レース一覧を取得（非推奨：JVOpen/JVReadを使用してください）.

        Args:
            year: 年
            month: 月
            course: 競馬場コード（省略可）

        Returns:
            レース情報のリスト
        """
        raise NotImplementedError(
            "このメソッドは非推奨です。"
            "JVOpen/JVReadを使用してデータを取得してください。"
        )

    def get_race_result(
        self,
        date: str,
        course: str,
        race_number: int,
    ) -> dict[str, Any]:
        """
        レース結果を取得（非推奨：JVOpen/JVReadを使用してください）.

        Args:
            date: 日付（YYYYMMDD形式）
            course: 競馬場コード
            race_number: レース番号

        Returns:
            レース結果情報
        """
        raise NotImplementedError(
            "このメソッドは非推奨です。"
            "JVOpen/JVReadを使用してデータを取得してください。"
        )

    def get_odds(
        self,
        date: str,
        course: str,
        race_number: int,
    ) -> dict[str, Any]:
        """
        オッズ情報を取得（非推奨：JVOpen/JVReadを使用してください）.

        Args:
            date: 日付（YYYYMMDD形式）
            course: 競馬場コード
            race_number: レース番号

        Returns:
            オッズ情報
        """
        raise NotImplementedError(
            "このメソッドは非推奨です。"
            "JVOpen/JVReadを使用してデータを取得してください。"
        )

    def get_horse_info(self, horse_id: str) -> dict[str, Any]:
        """
        馬情報を取得（非推奨：JVOpen/JVReadを使用してください）.

        Args:
            horse_id: 馬ID

        Returns:
            馬情報
        """
        raise NotImplementedError(
            "このメソッドは非推奨です。"
            "JVOpen/JVReadを使用してデータを取得してください。"
        )
