"""scraping.vpn の単体テスト."""

from __future__ import annotations

import os
import subprocess
from unittest.mock import MagicMock

from pytest_mock import MockerFixture

from jvstable.scraping.vpn import NordVPNManager, VPNStatus


class TestVPNStatus:
    """VPNStatus のテスト."""

    def test_vpn_status_creation(self) -> None:
        """VPNStatus の作成をテストする."""
        status = VPNStatus(connected=True, server="jp123", ip="1.2.3.4")
        assert status.connected is True
        assert status.server == "jp123"
        assert status.ip == "1.2.3.4"
        assert status.error is None

    def test_vpn_status_with_error(self) -> None:
        """エラー付き VPNStatus の作成をテストする."""
        status = VPNStatus(connected=False, error="接続失敗")
        assert status.connected is False
        assert status.error == "接続失敗"
        assert status.server is None
        assert status.ip is None


class TestNordVPNManager:
    """NordVPNManager のテスト."""

    def test_init_with_token(self) -> None:
        """トークンを指定して初期化する."""
        manager = NordVPNManager(token="test-token", country="Japan")
        assert manager.token == "test-token"
        assert manager.country == "Japan"
        assert manager._connected is False

    def test_init_without_token(self, mocker: MockerFixture) -> None:
        """トークンなしで初期化する（環境変数から取得）."""
        mocker.patch.dict(os.environ, {"NORDVPN_TOKEN": "env-token"})
        manager = NordVPNManager(country="US")
        assert manager.token == "env-token"
        assert manager.country == "US"

    def test_init_without_token_no_env(self, mocker: MockerFixture) -> None:
        """トークンなし・環境変数なしで初期化する."""
        mocker.patch.dict(os.environ, {}, clear=True)
        manager = NordVPNManager()
        assert manager.token is None

    def test_run_command_success(self, mocker: MockerFixture) -> None:
        """_run_command が成功する場合."""
        manager = NordVPNManager(token="test-token")
        mock_result = MagicMock()
        mock_result.returncode = 0
        mock_result.stdout = "Success"
        mock_result.stderr = ""

        mocker.patch("subprocess.run", return_value=mock_result)
        returncode, stdout, stderr = manager._run_command(["status"])
        assert returncode == 0
        assert stdout == "Success"
        assert stderr == ""

    def test_run_command_timeout(self, mocker: MockerFixture) -> None:
        """_run_command がタイムアウトする場合."""
        manager = NordVPNManager(token="test-token")

        mocker.patch(
            "subprocess.run", side_effect=subprocess.TimeoutExpired("nordvpn", 30)
        )
        returncode, stdout, stderr = manager._run_command(["status"], timeout=30)
        assert returncode == -1
        assert stdout == ""
        assert stderr == "コマンドがタイムアウト"

    def test_run_command_file_not_found(self, mocker: MockerFixture) -> None:
        """_run_command でコマンドが見つからない場合."""
        manager = NordVPNManager(token="test-token")

        mocker.patch("subprocess.run", side_effect=FileNotFoundError())
        returncode, stdout, stderr = manager._run_command(["status"])
        assert returncode == -1
        assert stdout == ""
        assert stderr == "nordvpnコマンドが見つからない"

    def test_run_command_called_process_error(self, mocker: MockerFixture) -> None:
        """_run_command で CalledProcessError が発生する場合."""
        manager = NordVPNManager(token="test-token")
        mock_result = MagicMock()
        mock_result.returncode = 1
        mock_result.stdout = "Error output"
        mock_result.stderr = "Error"

        mocker.patch("subprocess.run", return_value=mock_result)
        returncode, stdout, stderr = manager._run_command(["status"])
        assert returncode == 1
        assert stdout == "Error output"
        assert stderr == "Error"

    def test_login_success(self, mocker: MockerFixture) -> None:
        """login が成功する場合."""
        manager = NordVPNManager(token="test-token")
        mock_result = MagicMock()
        mock_result.returncode = 0
        mock_result.stdout = "Login successful"
        mock_result.stderr = ""

        mocker.patch.object(
            manager, "_run_command", return_value=(0, "Login successful", "")
        )
        result = manager.login()
        assert result is True

    def test_login_already_logged_in(self, mocker: MockerFixture) -> None:
        """既にログイン済みの場合."""
        manager = NordVPNManager(token="test-token")

        mocker.patch.object(
            manager,
            "_run_command",
            return_value=(1, "Already logged in", ""),
        )
        result = manager.login()
        assert result is True

    def test_login_failure(self, mocker: MockerFixture) -> None:
        """login が失敗する場合."""
        manager = NordVPNManager(token="test-token")

        mocker.patch.object(
            manager,
            "_run_command",
            return_value=(1, "", "Login failed"),
        )
        result = manager.login()
        assert result is False

    def test_login_no_token(self, mocker: MockerFixture) -> None:
        """トークンが設定されていない場合."""
        manager = NordVPNManager(token=None)

        mocker.patch.dict(os.environ, {}, clear=True)
        result = manager.login()
        assert result is False

    def test_connect_success(self, mocker: MockerFixture) -> None:
        """connect が成功する場合."""
        manager = NordVPNManager(token="test-token", country="Japan")
        mock_status = VPNStatus(connected=True, server="jp123", ip="1.2.3.4")

        mock_run = mocker.patch.object(manager, "_run_command")
        mock_run.side_effect = [
            (0, "Settings", ""),  # settings
            (0, "Connected", ""),  # connect
        ]
        mocker.patch.object(manager, "status", return_value=mock_status)
        mocker.patch("time.sleep")
        result = manager.connect()
        assert result.connected is True
        assert manager._connected is True

    def test_connect_already_connected(self, mocker: MockerFixture) -> None:
        """既に接続済みの場合."""
        manager = NordVPNManager(token="test-token", country="Japan")
        mock_status = VPNStatus(connected=True, server="jp123", ip="1.2.3.4")

        mock_run = mocker.patch.object(manager, "_run_command")
        mock_run.side_effect = [
            (0, "Settings", ""),  # settings
            (1, "Already connected", ""),  # connect
        ]
        mocker.patch.object(manager, "status", return_value=mock_status)
        result = manager.connect()
        assert result.connected is True
        assert manager._connected is True

    def test_connect_retry_on_failure(self, mocker: MockerFixture) -> None:
        """connect がリトライする場合."""
        manager = NordVPNManager(token="test-token", country="Japan")

        mock_run = mocker.patch.object(manager, "_run_command")
        mock_run.side_effect = [
            (0, "Settings", ""),  # settings
            (1, "", "Connection failed"),  # connect attempt 1
            (1, "", "Connection failed"),  # connect attempt 2
            (1, "", "Connection failed"),  # connect attempt 3
        ]
        mocker.patch("time.sleep")
        result = manager.connect(max_retries=3, retry_delay=1)
        assert result.connected is False
        assert "3回の接続試行が全て失敗" in (result.error or "")
        assert mock_run.call_count == 4  # settings + 3 attempts

    def test_disconnect_success(self, mocker: MockerFixture) -> None:
        """disconnect が成功する場合."""
        manager = NordVPNManager(token="test-token")
        manager._connected = True

        mocker.patch.object(
            manager, "_run_command", return_value=(0, "Disconnected", "")
        )
        result = manager.disconnect()
        assert result is True
        assert manager._connected is False

    def test_disconnect_already_disconnected(self, mocker: MockerFixture) -> None:
        """既に切断済みの場合."""
        manager = NordVPNManager(token="test-token")
        manager._connected = False

        mocker.patch.object(
            manager,
            "_run_command",
            return_value=(1, "Not connected", ""),
        )
        result = manager.disconnect()
        assert result is True
        assert manager._connected is False

    def test_disconnect_failure(self, mocker: MockerFixture) -> None:
        """disconnect が失敗する場合."""
        manager = NordVPNManager(token="test-token")
        manager._connected = True

        mocker.patch.object(
            manager,
            "_run_command",
            return_value=(1, "", "Disconnect failed"),
        )
        result = manager.disconnect()
        assert result is False
        assert manager._connected is True  # 失敗時は状態を変更しない

    def test_status_connected(self, mocker: MockerFixture) -> None:
        """status が接続済みを返す場合."""
        manager = NordVPNManager(token="test-token")
        stdout = "Status: Connected\nServer: jp123\nIP: 1.2.3.4"

        mocker.patch.object(manager, "_run_command", return_value=(0, stdout, ""))
        result = manager.status()
        assert result.connected is True
        assert result.server == "jp123"
        assert result.ip == "1.2.3.4"
        assert manager._connected is True

    def test_status_disconnected(self, mocker: MockerFixture) -> None:
        """status が切断済みを返す場合."""
        manager = NordVPNManager(token="test-token")
        stdout = "Status: Disconnected"

        mocker.patch.object(manager, "_run_command", return_value=(0, stdout, ""))
        result = manager.status()
        assert result.connected is False
        assert manager._connected is False

    def test_status_with_error(self, mocker: MockerFixture) -> None:
        """status がエラーを返す場合."""
        manager = NordVPNManager(token="test-token")

        mocker.patch.object(
            manager,
            "_run_command",
            return_value=(1, "", "Command failed"),
        )
        result = manager.status()
        assert result.connected is False
        assert result.error == "Command failed"

    def test_status_parse_server_and_ip(self, mocker: MockerFixture) -> None:
        """status がサーバーとIPを正しくパースする場合."""
        manager = NordVPNManager(token="test-token")
        stdout = "Current Server: jp456\nYour new IP: 5.6.7.8"

        mocker.patch.object(manager, "_run_command", return_value=(0, stdout, ""))
        result = manager.status()
        assert result.server == "jp456"
        assert result.ip == "5.6.7.8"

    def test_rotate_server(self, mocker: MockerFixture) -> None:
        """rotate_server が切断と再接続を実行する場合."""
        manager = NordVPNManager(token="test-token")
        mock_status = VPNStatus(connected=True, server="jp789", ip="9.10.11.12")

        mock_disc = mocker.patch.object(manager, "disconnect", return_value=True)
        mock_conn = mocker.patch.object(manager, "connect", return_value=mock_status)
        mocker.patch("time.sleep")
        result = manager.rotate_server()
        assert result.connected is True
        mock_disc.assert_called_once()
        mock_conn.assert_called_once()

    def test_is_connected_true(self, mocker: MockerFixture) -> None:
        """is_connected が True を返す場合."""
        manager = NordVPNManager(token="test-token")
        mock_status = VPNStatus(connected=True)

        mocker.patch.object(manager, "status", return_value=mock_status)
        result = manager.is_connected()
        assert result is True

    def test_is_connected_false(self, mocker: MockerFixture) -> None:
        """is_connected が False を返す場合."""
        manager = NordVPNManager(token="test-token")
        mock_status = VPNStatus(connected=False)

        mocker.patch.object(manager, "status", return_value=mock_status)
        result = manager.is_connected()
        assert result is False

    def test_ensure_connected_already_connected(self, mocker: MockerFixture) -> None:
        """ensure_connected が既に接続済みの場合."""
        manager = NordVPNManager(token="test-token")

        mocker.patch.object(manager, "is_connected", return_value=True)
        result = manager.ensure_connected()
        assert result is True

    def test_ensure_connected_not_connected_success(
        self, mocker: MockerFixture
    ) -> None:
        """ensure_connected が未接続で接続に成功する場合."""
        manager = NordVPNManager(token="test-token")
        mock_status = VPNStatus(connected=True)

        mocker.patch.object(manager, "is_connected", return_value=False)
        mocker.patch.object(manager, "login", return_value=True)
        mocker.patch.object(manager, "connect", return_value=mock_status)
        result = manager.ensure_connected()
        assert result is True

    def test_ensure_connected_not_connected_login_fails(
        self, mocker: MockerFixture
    ) -> None:
        """ensure_connected がログインに失敗する場合."""
        manager = NordVPNManager(token="test-token")

        mocker.patch.object(manager, "is_connected", return_value=False)
        mocker.patch.object(manager, "login", return_value=False)
        result = manager.ensure_connected()
        assert result is False

    def test_context_manager(self, mocker: MockerFixture) -> None:
        """コンテキストマネージャーとして使用する場合."""
        manager = NordVPNManager(token="test-token")

        mock_ensure = mocker.patch.object(
            manager, "ensure_connected", return_value=True
        )
        mock_disc = mocker.patch.object(manager, "disconnect", return_value=True)
        with manager:
            pass
        mock_ensure.assert_called_once()
        mock_disc.assert_called_once()
