"""api モジュールの単体テスト."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from jvstable.api import app


@pytest.fixture
def client() -> TestClient:
    """FastAPI テストクライアント."""
    return TestClient(app)


@pytest.fixture(autouse=True)
def _reset_api() -> None:
    """テストごとに _api をリセットする."""
    import jvstable.api as api_mod

    api_mod._api = None


# --- ヘルスチェック ---


class TestHealthCheck:
    """GET /health のテスト."""

    @patch("jvstable.api.get_api")
    def test_health_ok(self, mock_get_api: MagicMock, client: TestClient) -> None:
        """JV-Link が利用可能なとき status=ok."""
        mock_get_api.return_value = MagicMock()
        resp = client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["jvlink_available"] is True

    @patch("jvstable.api.get_api")
    def test_health_degraded(self, mock_get_api: MagicMock, client: TestClient) -> None:
        """JV-Link が利用不可のとき status=degraded."""
        from fastapi import HTTPException

        mock_get_api.side_effect = HTTPException(status_code=503)
        resp = client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "degraded"
        assert data["jvlink_available"] is False


# --- dataspecs ---


class TestGetAvailableDataspecs:
    """GET /realtime/dataspecs のテスト."""

    def test_returns_dataspec_list(self, client: TestClient) -> None:
        """dataspec 一覧が返る."""
        resp = client.get("/realtime/dataspecs")
        assert resp.status_code == 200
        data = resp.json()
        assert "race_unit" in data
        assert "body_weight" in data
        assert "kaisai" in data
        assert "descriptions" in data


# --- レースリアルタイムデータ ---


class TestFetchRaceRealtime:
    """POST /realtime/race のテスト."""

    @patch("jvstable.api.create_engine_from_env")
    @patch("jvstable.api.get_api")
    @patch("jvstable.api.fetch_realtime_data")
    def test_jvlink_format_race_id(
        self,
        mock_fetch: MagicMock,
        mock_get_api: MagicMock,
        mock_engine: MagicMock,
        client: TestClient,
    ) -> None:
        """JVLink 形式のレースID で正常取得できる."""
        mock_get_api.return_value = MagicMock()
        mock_fetch.return_value = (0, ["record1", "record2"])
        mock_conn = MagicMock()
        mock_engine.return_value.connect.return_value.__enter__ = MagicMock(
            return_value=mock_conn
        )
        mock_engine.return_value.connect.return_value.__exit__ = MagicMock(
            return_value=False
        )
        with patch("jvstable.api.save_realtime_records", return_value={"RA": 1}):
            resp = client.post(
                "/realtime/race",
                json={
                    "race_id": "202401060112",  # YYYYMMDDJJRR JVLink形式
                    "dataspecs": ["0B31"],  # 1 dataspec のみ指定
                    "save_to_db": True,
                },
            )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["records_count"] == 2

    @patch("jvstable.api.create_engine_from_env")
    @patch("jvstable.api.get_api")
    @patch("jvstable.api.netkeiba_to_jvlink_key")
    @patch("jvstable.api.fetch_realtime_data")
    def test_netkeiba_format_race_id(
        self,
        mock_fetch: MagicMock,
        mock_netkeiba: MagicMock,
        mock_get_api: MagicMock,
        mock_engine: MagicMock,
        client: TestClient,
    ) -> None:
        """netkeiba 形式のレースID が変換されて取得される."""
        mock_get_api.return_value = MagicMock()
        mock_netkeiba.return_value = "202401060112"
        mock_fetch.return_value = (0, ["record1"])
        mock_conn = MagicMock()
        mock_engine.return_value.connect.return_value.__enter__ = MagicMock(
            return_value=mock_conn
        )
        mock_engine.return_value.connect.return_value.__exit__ = MagicMock(
            return_value=False
        )
        with patch("jvstable.api.save_realtime_records", return_value={"SE": 1}):
            resp = client.post(
                "/realtime/race",
                json={
                    "race_id": "202413010112",  # netkeiba形式（5-8桁が無効な月日→変換パスへ）
                    "save_to_db": True,
                },
            )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True

    @patch("jvstable.api.create_engine_from_env")
    @patch("jvstable.api.get_api")
    @patch("jvstable.api.netkeiba_to_jvlink_key")
    def test_race_not_found(
        self,
        mock_netkeiba: MagicMock,
        mock_get_api: MagicMock,
        mock_engine: MagicMock,
        client: TestClient,
    ) -> None:
        """レースが見つからないとき success=False."""
        mock_get_api.return_value = MagicMock()
        mock_netkeiba.return_value = None
        mock_conn = MagicMock()
        mock_engine.return_value.connect.return_value.__enter__ = MagicMock(
            return_value=mock_conn
        )
        mock_engine.return_value.connect.return_value.__exit__ = MagicMock(
            return_value=False
        )
        resp = client.post(
            "/realtime/race",
            json={"race_id": "999999999999", "save_to_db": False},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is False
        assert "見つかりません" in data["error"]

    @patch("jvstable.api.create_engine_from_env")
    @patch("jvstable.api.get_api")
    @patch("jvstable.api.fetch_realtime_data")
    def test_no_save_to_db(
        self,
        mock_fetch: MagicMock,
        mock_get_api: MagicMock,
        mock_engine: MagicMock,
        client: TestClient,
    ) -> None:
        """save_to_db=False のとき DB 保存をスキップする."""
        mock_get_api.return_value = MagicMock()
        mock_fetch.return_value = (0, ["record1"])
        resp = client.post(
            "/realtime/race",
            json={
                "race_id": "202401060112",
                "save_to_db": False,
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["saved_counts"] is None

    @patch("jvstable.api.create_engine_from_env")
    @patch("jvstable.api.get_api")
    @patch("jvstable.api.fetch_realtime_data")
    def test_fetch_failure_warning(
        self,
        mock_fetch: MagicMock,
        mock_get_api: MagicMock,
        mock_engine: MagicMock,
        client: TestClient,
    ) -> None:
        """dataspec 取得失敗時は warning ログを出す."""
        mock_get_api.return_value = MagicMock()
        mock_fetch.return_value = (-2, [])  # エラーコード
        resp = client.post(
            "/realtime/race",
            json={"race_id": "202401060112", "save_to_db": False},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["records_count"] == 0


# --- 開催情報リアルタイムデータ ---


class TestFetchKaisaiRealtime:
    """POST /realtime/kaisai のテスト."""

    @patch("jvstable.api.create_engine_from_env")
    @patch("jvstable.api.get_api")
    @patch("jvstable.api.fetch_realtime_data")
    def test_normal(
        self,
        mock_fetch: MagicMock,
        mock_get_api: MagicMock,
        mock_engine: MagicMock,
        client: TestClient,
    ) -> None:
        """正常ケース."""
        mock_get_api.return_value = MagicMock()
        mock_fetch.return_value = (0, ["record1"])
        mock_conn = MagicMock()
        mock_engine.return_value.connect.return_value.__enter__ = MagicMock(
            return_value=mock_conn
        )
        mock_engine.return_value.connect.return_value.__exit__ = MagicMock(
            return_value=False
        )
        with patch("jvstable.api.save_realtime_records", return_value={"YS": 1}):
            resp = client.post(
                "/realtime/kaisai",
                json={"target_date": "2024-01-06", "save_to_db": True},
            )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["records_count"] == 1

    @patch("jvstable.api.get_api")
    def test_invalid_date_format(
        self, mock_get_api: MagicMock, client: TestClient
    ) -> None:
        """不正な日付形式で success=False."""
        mock_get_api.return_value = MagicMock()
        resp = client.post(
            "/realtime/kaisai",
            json={"target_date": "invalid", "save_to_db": False},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is False
        assert "日付形式" in data["error"]

    @patch("jvstable.api.create_engine_from_env")
    @patch("jvstable.api.get_api")
    @patch("jvstable.api.fetch_realtime_data")
    def test_fetch_failure(
        self,
        mock_fetch: MagicMock,
        mock_get_api: MagicMock,
        mock_engine: MagicMock,
        client: TestClient,
    ) -> None:
        """取得失敗時."""
        mock_get_api.return_value = MagicMock()
        mock_fetch.return_value = (-3, [])
        resp = client.post(
            "/realtime/kaisai",
            json={"target_date": "2024-01-06", "save_to_db": False},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is False
        assert "取得失敗" in data["error"]

    @patch("jvstable.api.create_engine_from_env")
    @patch("jvstable.api.get_api")
    @patch("jvstable.api.fetch_realtime_data")
    def test_no_data(
        self,
        mock_fetch: MagicMock,
        mock_get_api: MagicMock,
        mock_engine: MagicMock,
        client: TestClient,
    ) -> None:
        """該当データなし（-1）は正常扱い."""
        mock_get_api.return_value = MagicMock()
        mock_fetch.return_value = (-1, [])
        resp = client.post(
            "/realtime/kaisai",
            json={"target_date": "2024-01-06", "save_to_db": False},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["records_count"] == 0
