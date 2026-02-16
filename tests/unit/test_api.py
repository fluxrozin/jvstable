"""api モジュールの単体テスト."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from dirty_equals import IsPartialDict
from fastapi.testclient import TestClient
from pytest_mock import MockerFixture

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

    def test_health_ok(self, client: TestClient, mocker: MockerFixture) -> None:
        """JV-Link が利用可能なとき status=ok."""
        mocker.patch("jvstable.api.get_api", return_value=MagicMock())
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json() == IsPartialDict(status="ok", jvlink_available=True)

    def test_health_degraded(self, client: TestClient, mocker: MockerFixture) -> None:
        """JV-Link が利用不可のとき status=degraded."""
        from fastapi import HTTPException

        mocker.patch("jvstable.api.get_api", side_effect=HTTPException(status_code=503))
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json() == IsPartialDict(status="degraded", jvlink_available=False)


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

    def test_jvlink_format_race_id(
        self, client: TestClient, mocker: MockerFixture
    ) -> None:
        """JVLink 形式のレースID で正常取得できる."""
        mocker.patch("jvstable.api.get_api", return_value=MagicMock())
        mocker.patch(
            "jvstable.api.fetch_realtime_data",
            return_value=(0, ["record1", "record2"]),
        )
        mock_engine = mocker.patch("jvstable.api.create_engine_from_env")
        mock_conn = MagicMock()
        mock_engine.return_value.connect.return_value.__enter__ = MagicMock(
            return_value=mock_conn
        )
        mock_engine.return_value.connect.return_value.__exit__ = MagicMock(
            return_value=False
        )
        mocker.patch("jvstable.api.save_realtime_records", return_value={"RA": 1})
        resp = client.post(
            "/realtime/race",
            json={
                "race_id": "202401060112",  # YYYYMMDDJJRR JVLink形式
                "dataspecs": ["0B31"],  # 1 dataspec のみ指定
                "save_to_db": True,
            },
        )
        assert resp.status_code == 200
        assert resp.json() == IsPartialDict(success=True, records_count=2)

    def test_netkeiba_format_race_id(
        self, client: TestClient, mocker: MockerFixture
    ) -> None:
        """netkeiba 形式のレースID が変換されて取得される."""
        mocker.patch("jvstable.api.get_api", return_value=MagicMock())
        mocker.patch("jvstable.api.netkeiba_to_jvlink_key", return_value="202401060112")
        mocker.patch("jvstable.api.fetch_realtime_data", return_value=(0, ["record1"]))
        mock_engine = mocker.patch("jvstable.api.create_engine_from_env")
        mock_conn = MagicMock()
        mock_engine.return_value.connect.return_value.__enter__ = MagicMock(
            return_value=mock_conn
        )
        mock_engine.return_value.connect.return_value.__exit__ = MagicMock(
            return_value=False
        )
        mocker.patch("jvstable.api.save_realtime_records", return_value={"SE": 1})
        resp = client.post(
            "/realtime/race",
            json={
                "race_id": "202413010112",  # netkeiba形式（5-8桁が無効な月日→変換パスへ）
                "save_to_db": True,
            },
        )
        assert resp.status_code == 200
        assert resp.json() == IsPartialDict(success=True)

    def test_race_not_found(self, client: TestClient, mocker: MockerFixture) -> None:
        """レースが見つからないとき success=False."""
        mocker.patch("jvstable.api.get_api", return_value=MagicMock())
        mocker.patch("jvstable.api.netkeiba_to_jvlink_key", return_value=None)
        mock_engine = mocker.patch("jvstable.api.create_engine_from_env")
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
        assert data == IsPartialDict(success=False)
        assert "見つかりません" in data["error"]

    def test_no_save_to_db(self, client: TestClient, mocker: MockerFixture) -> None:
        """save_to_db=False のとき DB 保存をスキップする."""
        mocker.patch("jvstable.api.get_api", return_value=MagicMock())
        mocker.patch("jvstable.api.fetch_realtime_data", return_value=(0, ["record1"]))
        mocker.patch("jvstable.api.create_engine_from_env")
        resp = client.post(
            "/realtime/race",
            json={
                "race_id": "202401060112",
                "save_to_db": False,
            },
        )
        assert resp.status_code == 200
        assert resp.json() == IsPartialDict(success=True, saved_counts=None)

    def test_fetch_failure_warning(
        self, client: TestClient, mocker: MockerFixture
    ) -> None:
        """dataspec 取得失敗時は warning ログを出す."""
        mocker.patch("jvstable.api.get_api", return_value=MagicMock())
        mocker.patch("jvstable.api.fetch_realtime_data", return_value=(-2, []))
        mocker.patch("jvstable.api.create_engine_from_env")
        resp = client.post(
            "/realtime/race",
            json={"race_id": "202401060112", "save_to_db": False},
        )
        assert resp.status_code == 200
        assert resp.json() == IsPartialDict(success=True, records_count=0)


# --- 開催情報リアルタイムデータ ---


class TestFetchKaisaiRealtime:
    """POST /realtime/kaisai のテスト."""

    def test_normal(self, client: TestClient, mocker: MockerFixture) -> None:
        """正常ケース."""
        mocker.patch("jvstable.api.get_api", return_value=MagicMock())
        mocker.patch("jvstable.api.fetch_realtime_data", return_value=(0, ["record1"]))
        mock_engine = mocker.patch("jvstable.api.create_engine_from_env")
        mock_conn = MagicMock()
        mock_engine.return_value.connect.return_value.__enter__ = MagicMock(
            return_value=mock_conn
        )
        mock_engine.return_value.connect.return_value.__exit__ = MagicMock(
            return_value=False
        )
        mocker.patch("jvstable.api.save_realtime_records", return_value={"YS": 1})
        resp = client.post(
            "/realtime/kaisai",
            json={"target_date": "2024-01-06", "save_to_db": True},
        )
        assert resp.status_code == 200
        assert resp.json() == IsPartialDict(success=True, records_count=1)

    def test_invalid_date_format(
        self, client: TestClient, mocker: MockerFixture
    ) -> None:
        """不正な日付形式で success=False."""
        mocker.patch("jvstable.api.get_api", return_value=MagicMock())
        resp = client.post(
            "/realtime/kaisai",
            json={"target_date": "invalid", "save_to_db": False},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data == IsPartialDict(success=False)
        assert "日付形式" in data["error"]

    def test_fetch_failure(self, client: TestClient, mocker: MockerFixture) -> None:
        """取得失敗時."""
        mocker.patch("jvstable.api.get_api", return_value=MagicMock())
        mocker.patch("jvstable.api.fetch_realtime_data", return_value=(-3, []))
        mocker.patch("jvstable.api.create_engine_from_env")
        resp = client.post(
            "/realtime/kaisai",
            json={"target_date": "2024-01-06", "save_to_db": False},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data == IsPartialDict(success=False)
        assert "取得失敗" in data["error"]

    def test_no_data(self, client: TestClient, mocker: MockerFixture) -> None:
        """該当データなし（-1）は正常扱い."""
        mocker.patch("jvstable.api.get_api", return_value=MagicMock())
        mocker.patch("jvstable.api.fetch_realtime_data", return_value=(-1, []))
        mocker.patch("jvstable.api.create_engine_from_env")
        resp = client.post(
            "/realtime/kaisai",
            json={"target_date": "2024-01-06", "save_to_db": False},
        )
        assert resp.status_code == 200
        assert resp.json() == IsPartialDict(success=True, records_count=0)
