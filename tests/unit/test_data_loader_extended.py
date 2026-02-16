"""data_loader の拡張テスト.

未カバーパス（フェーズ分岐、初期化、DB接続チェック）をテストする。
"""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock

from pytest_mock import MockerFixture

import pytest

from jvstable.data_loader import DataLoader
from jvstable.exceptions import DatabaseConnectionError


@pytest.fixture(autouse=True)
def _patch_progress(mocker: MockerFixture):
    """進捗関数をモックする."""
    mocker.patch("jvstable.data_loader.load_progress", return_value={})
    mocker.patch("jvstable.data_loader.save_progress_run")
    yield


@pytest.fixture
def mock_engine():
    """モック Engine（connect/begin コンテキストマネージャ対応）."""
    engine = MagicMock()
    mock_conn = MagicMock()
    engine.connect.return_value.__enter__ = MagicMock(return_value=mock_conn)
    engine.connect.return_value.__exit__ = MagicMock(return_value=False)
    engine.begin.return_value.__enter__ = MagicMock(return_value=mock_conn)
    engine.begin.return_value.__exit__ = MagicMock(return_value=False)
    mock_conn.execute.return_value.scalar.return_value = 0
    return engine


@pytest.fixture
def mock_api():
    """モック JRAVanAPI."""
    return MagicMock()


class TestDataLoaderInit:
    """DataLoader の初期化テスト."""

    def test_init_with_engine_and_api(self, mock_engine, mock_api) -> None:
        """engine と api を指定して初期化."""
        dl = DataLoader(db_engine=mock_engine, jra_api=mock_api)
        assert dl.engine is mock_engine

    def test_init_creates_engine_if_none(self, mocker: MockerFixture) -> None:
        """engine が None のとき自動作成を試みる."""
        mock_create = mocker.patch("jvstable.data_loader.create_engine_from_env")
        mock_create.return_value = MagicMock()
        DataLoader(db_engine=None, jra_api=MagicMock())
        mock_create.assert_called_once()


class TestDataLoaderLoadRaceData:
    """DataLoader.load_race_data のテスト."""

    def test_masters_phase(self, mock_engine, mock_api, mocker: MockerFixture) -> None:
        """phase=masters のとき load_masters_phase が呼ばれる."""
        mock_load_masters = mocker.patch("jvstable.data_loader.load_masters_phase")
        mock_load_masters.return_value = {
            "event": "phase_metrics",
            "phase": "masters",
            "record_count_by_spec": {},
        }
        dl = DataLoader(db_engine=mock_engine, jra_api=mock_api)
        mocker.patch("jvstable.data_loader.get_etl_watermark", return_value=None)
        result = dl.load_race_data(date(2024, 1, 1), date(2024, 1, 31), phase="masters")
        mock_load_masters.assert_called_once()
        assert result is not None

    def test_mining_phase(self, mock_engine, mock_api, mocker: MockerFixture) -> None:
        """phase=mining のとき load_mining_phase が呼ばれる."""
        mock_load_mining = mocker.patch("jvstable.data_loader.load_mining_phase")
        mock_load_mining.return_value = {
            "event": "phase_metrics",
            "phase": "mining",
            "record_count_by_spec": {},
        }
        dl = DataLoader(db_engine=mock_engine, jra_api=mock_api)
        result = dl.load_race_data(date(2024, 1, 1), date(2024, 1, 31), phase="mining")
        mock_load_mining.assert_called_once()
        assert result is not None

    def test_pedigree_phase(self, mock_engine, mock_api, mocker: MockerFixture) -> None:
        """phase=pedigree のとき load_pedigree_phase が呼ばれる."""
        mock_load_pedigree = mocker.patch("jvstable.data_loader.load_pedigree_phase")
        mock_load_pedigree.return_value = {
            "event": "phase_metrics",
            "phase": "pedigree",
            "record_count_by_spec": {},
        }
        dl = DataLoader(db_engine=mock_engine, jra_api=mock_api)
        mocker.patch("jvstable.data_loader.get_etl_watermark", return_value=None)
        result = dl.load_race_data(
            date(2024, 1, 1), date(2024, 1, 31), phase="pedigree"
        )
        mock_load_pedigree.assert_called_once()
        assert result is not None


class TestDataLoaderCheckDbConnection:
    """DataLoader.check_db_connection のテスト."""

    def test_successful_connection(self, mock_engine, mock_api) -> None:
        """DB 接続が成功する."""
        dl = DataLoader(db_engine=mock_engine, jra_api=mock_api)
        dl.check_db_connection()  # 例外が発生しないこと

    def test_failed_connection(self, mock_api) -> None:
        """DB 接続失敗時に DatabaseConnectionError を送出する."""
        from sqlalchemy.exc import OperationalError

        engine = MagicMock()
        engine.connect.return_value.__enter__ = MagicMock(
            side_effect=OperationalError("conn refused", {}, Exception())
        )
        engine.connect.return_value.__exit__ = MagicMock(return_value=False)
        dl = DataLoader(db_engine=engine, jra_api=mock_api)
        with pytest.raises(DatabaseConnectionError):
            dl.check_db_connection()


class TestDataLoaderDumpHelpers:
    """DataLoader のダンプ関連ヘルパーメソッドのテスト."""

    def test_make_dump_path(self) -> None:
        """ダンプパスが生成される."""
        path = DataLoader._make_dump_path("TEST_label")
        assert "TEST_label" in path
        assert path.endswith(".jsonl")

    def test_cleanup_dump_nonexistent(self) -> None:
        """存在しないダンプファイルの削除は無視される."""
        DataLoader._cleanup_dump("/tmp/nonexistent_dump_file.jsonl")

    def test_cleanup_dump_none(self) -> None:
        """None パスの場合は何もしない."""
        DataLoader._cleanup_dump(None)

    def test_race_exists_cached(self, mock_engine, mock_api) -> None:
        """キャッシュ付き race_id 存在チェック."""
        dl = DataLoader(db_engine=mock_engine, jra_api=mock_api)
        mock_conn = MagicMock()
        mock_conn.execute.return_value.fetchone.return_value = ("1",)
        # 1回目: DB から取得
        assert dl._race_exists_cached(mock_conn, "R001") is True
        # 2回目: キャッシュから取得（DB は呼ばれない）
        mock_conn.execute.reset_mock()
        assert dl._race_exists_cached(mock_conn, "R001") is True
        mock_conn.execute.assert_not_called()

    def test_clear_race_id_cache(self, mock_engine, mock_api) -> None:
        """キャッシュクリアの検証."""
        dl = DataLoader(db_engine=mock_engine, jra_api=mock_api)
        dl._race_id_cache.add("R001")
        dl._clear_race_id_cache()
        assert len(dl._race_id_cache) == 0
