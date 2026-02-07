"""NordVPN接続管理.

Dockerコンテナ内でNordVPN CLIを使用してVPN接続を管理する。
"""

from __future__ import annotations

import logging
import os
import subprocess
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)


@dataclass
class VPNStatus:
    """VPN接続状態."""

    connected: bool
    server: str | None = None
    ip: str | None = None
    error: str | None = None


class NordVPNManager:
    """NordVPN接続マネージャー.

    環境変数から認証情報を取得し、VPN接続を管理する。
    """

    def __init__(
        self,
        token: str | None = None,
        country: str = "Japan",
    ) -> None:
        """初期化.

        Args:
            token: NordVPNアクセストークン（省略時は環境変数から取得）
            country: 接続先の国（デフォルト: Japan）
        """
        self.token = token or os.environ.get("NORDVPN_TOKEN")
        self.country = country
        self._connected = False

    def _run_command(
        self,
        args: list[str],
        timeout: int = 60,
    ) -> tuple[int, str, str]:
        """NordVPNコマンドを実行する.

        Args:
            args: コマンド引数
            timeout: タイムアウト秒数

        Returns:
            (終了コード, stdout, stderr)のタプル
        """
        try:
            result = subprocess.run(
                ["nordvpn", *args],
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            return result.returncode, result.stdout, result.stderr
        except subprocess.TimeoutExpired:
            return -1, "", "コマンドがタイムアウト"
        except FileNotFoundError:
            return -1, "", "nordvpnコマンドが見つからない"
        except Exception as e:
            return -1, "", str(e)

    def login(self) -> bool:
        """NordVPNにログインする.

        Returns:
            ログインに成功した場合はTrue
        """
        if not self.token:
            logger.error("NORDVPN_TOKEN が設定されていない")
            return False

        logger.info("NordVPNにログイン中...")

        # アクセストークンでログイン
        returncode, stdout, stderr = self._run_command(
            ["login", "--token", self.token],
            timeout=60,
        )

        if returncode != 0:
            # 既にログイン済みの場合
            if (
                "already logged in" in stdout.lower()
                or "already logged in" in stderr.lower()
            ):
                logger.info("既にNordVPNにログイン済み")
                return True

            logger.error(f"NordVPNログイン失敗: {stderr or stdout}")
            return False

        logger.info("NordVPNログイン成功")
        return True

    def connect(
        self,
        country: str | None = None,
        max_retries: int = 3,
        retry_delay: int = 10,
    ) -> VPNStatus:
        """VPNに接続する.

        Args:
            country: 接続先の国（省略時はコンストラクタで指定した国）
            max_retries: 最大リトライ回数
            retry_delay: リトライ間隔（秒）

        Returns:
            VPN接続状態
        """
        target_country = country or self.country

        # 初回のみ設定情報をログ出力（診断用）
        settings_rc, settings_out, _ = self._run_command(["settings"], timeout=10)
        if settings_rc == 0:
            logger.debug(f"NordVPN設定:\n{settings_out.strip()}")

        for attempt in range(1, max_retries + 1):
            logger.info(
                f"NordVPN接続中: {target_country}... (試行 {attempt}/{max_retries})"
            )

            returncode, stdout, stderr = self._run_command(
                ["connect", target_country],
                timeout=90,
            )

            if returncode == 0:
                self._connected = True
                logger.info(f"NordVPN接続成功: {target_country}")
                # 接続完了まで少し待機
                time.sleep(3)
                return self.status()

            # 既に接続済みの場合
            if (
                "already connected" in stdout.lower()
                or "already connected" in stderr.lower()
            ):
                logger.info("既にVPN接続済み")
                self._connected = True
                return self.status()

            error_msg = stderr or stdout
            logger.warning(
                f"NordVPN接続失敗 (試行 {attempt}/{max_retries}): {error_msg}"
            )

            if attempt < max_retries:
                logger.info(f"{retry_delay}秒後にリトライ...")
                time.sleep(retry_delay)

        # 全リトライ失敗
        logger.error(f"NordVPN接続に{max_retries}回失敗: {target_country}")
        return VPNStatus(connected=False, error=f"{max_retries}回の接続試行が全て失敗")

    def disconnect(self) -> bool:
        """VPNから切断する.

        Returns:
            切断に成功した場合はTrue
        """
        logger.info("NordVPN切断中...")

        returncode, stdout, stderr = self._run_command(["disconnect"], timeout=30)

        if returncode != 0:
            # 既に切断済みの場合
            if "not connected" in stdout.lower() or "not connected" in stderr.lower():
                logger.info("既にVPN切断済み")
                self._connected = False
                return True

            logger.warning(f"NordVPN切断失敗: {stderr or stdout}")
            return False

        self._connected = False
        logger.info("NordVPN切断完了")
        return True

    def status(self) -> VPNStatus:
        """VPN接続状態を取得する.

        Returns:
            VPN接続状態
        """
        returncode, stdout, stderr = self._run_command(["status"], timeout=10)

        if returncode != 0:
            return VPNStatus(connected=False, error=stderr or stdout)

        # 出力をパース
        connected = (
            "connected" in stdout.lower() and "disconnected" not in stdout.lower()
        )
        server = None
        ip = None

        for line in stdout.split("\n"):
            line_lower = line.lower()
            if "server:" in line_lower or "current server:" in line_lower:
                server = line.split(":", 1)[1].strip() if ":" in line else None
            elif "ip:" in line_lower or "your new ip:" in line_lower:
                ip = line.split(":", 1)[1].strip() if ":" in line else None

        self._connected = connected
        return VPNStatus(connected=connected, server=server, ip=ip)

    def rotate_server(self) -> VPNStatus:
        """サーバーを変更してIPを更新する.

        Returns:
            新しいVPN接続状態
        """
        logger.info("NordVPNサーバーをローテーション中...")

        # 一度切断してから再接続
        self.disconnect()
        time.sleep(2)
        return self.connect()

    def is_connected(self) -> bool:
        """VPNに接続されているか確認する.

        Returns:
            接続されている場合はTrue
        """
        return self.status().connected

    def ensure_connected(self) -> bool:
        """VPN接続を確保する（未接続の場合は接続を試行）.

        Returns:
            接続されている（または接続に成功した）場合はTrue
        """
        if self.is_connected():
            return True

        if not self.login():
            return False

        status = self.connect()
        return status.connected

    def __enter__(self) -> "NordVPNManager":
        """コンテキストマネージャーの開始."""
        self.ensure_connected()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:  # noqa: ANN001
        """コンテキストマネージャーの終了."""
        self.disconnect()
