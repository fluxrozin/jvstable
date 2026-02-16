"""orchestration/check_stubs.py のテスト.

run_check_stubs と format_check_stubs_output をテストする。
"""

from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import MagicMock
from pytest_mock import MockerFixture

import pytest


@pytest.fixture()
def check_stubs_mod():
    """check_stubs モジュールをインポートする fixture."""
    from jvstable.orchestration import check_stubs

    return check_stubs


@pytest.fixture()
def mock_engine():
    """モックエンジンを生成する fixture."""
    engine = MagicMock()
    mock_conn = MagicMock()
    engine.connect.return_value.__enter__ = MagicMock(return_value=mock_conn)
    engine.connect.return_value.__exit__ = MagicMock(return_value=False)
    return engine, mock_conn


# =============================================================================
# run_check_stubs
# =============================================================================
class TestRunCheckStubs:
    """run_check_stubs のテスト."""

    def test_no_stubs_found(self, check_stubs_mod, mock_engine) -> None:
        """ゴーストレコードが見つからない場合."""
        engine, mock_conn = mock_engine
        # すべてのクエリが空の結果を返す
        mock_conn.execute.return_value.fetchall.return_value = []

        result = check_stubs_mod.run_check_stubs(engine)

        assert result == {
            "horses": [],
            "jockeys": [],
            "trainers": [],
            "owners": [],
            "breeders": [],
        }
        # 5つのテーブルに対してクエリが実行される
        assert mock_conn.execute.call_count == 5

    def test_stubs_found(
        self, check_stubs_mod, mock_engine, mocker: MockerFixture
    ) -> None:
        """ゴーストレコードが見つかった場合."""
        engine, mock_conn = mock_engine
        # horses テーブルに1件、jockeys テーブルに2件のゴーストレコード
        mock_conn.execute.return_value.fetchall.side_effect = [
            [("H001", date(2025, 1, 1))],  # horses
            [("J001", date(2025, 1, 2)), ("J002", date(2025, 1, 3))],  # jockeys
            [],  # trainers
            [],  # owners
            [],  # breeders
        ]

        mock_log_error = mocker.patch.object(check_stubs_mod, "log_etl_error")
        result = check_stubs_mod.run_check_stubs(engine)

        assert len(result["horses"]) == 1
        assert result["horses"][0]["horse_cd"] == "H001"
        assert len(result["jockeys"]) == 2
        assert result["jockeys"][0]["jockey_cd"] == "J001"
        # ゴーストレコードが見つかったテーブルに対してエラーログが記録される
        assert mock_log_error.call_count == 2

    def test_all_tables_have_stubs(
        self, check_stubs_mod, mock_engine, mocker: MockerFixture
    ) -> None:
        """すべてのテーブルにゴーストレコードがある場合."""
        engine, mock_conn = mock_engine
        # すべてのテーブルに1件ずつゴーストレコード
        mock_conn.execute.return_value.fetchall.return_value = [
            ("CODE001", date(2025, 1, 1))
        ]

        mock_log_error = mocker.patch.object(check_stubs_mod, "log_etl_error")
        result = check_stubs_mod.run_check_stubs(engine)

        # すべてのテーブルにレコードがある
        for table_name in ["horses", "jockeys", "trainers", "owners", "breeders"]:
            assert len(result[table_name]) == 1
        # 5つのテーブルすべてに対してエラーログが記録される
        assert mock_log_error.call_count == 5

    def test_threshold_date(self, check_stubs_mod, mock_engine) -> None:
        """閾値日付が正しく使用される."""
        engine, mock_conn = mock_engine
        threshold = date.today() - timedelta(days=7)
        mock_conn.execute.return_value.fetchall.return_value = []

        check_stubs_mod.run_check_stubs(engine)

        # 閾値日付がパラメータとして渡される
        calls = mock_conn.execute.call_args_list
        for call in calls:
            # call は (args, kwargs) のタプル
            # text() の呼び出しでは位置引数として (text(...), {"threshold": ...}) が渡される
            args, kwargs = call
            if len(args) > 1 and isinstance(args[1], dict):
                assert args[1]["threshold"] == threshold.isoformat()
            elif "threshold" in kwargs:
                assert kwargs["threshold"] == threshold.isoformat()

    def test_error_logging(
        self, check_stubs_mod, mock_engine, mocker: MockerFixture
    ) -> None:
        """エラーログが正しく記録される."""
        engine, mock_conn = mock_engine
        mock_conn.execute.return_value.fetchall.side_effect = [
            [("H001", date(2025, 1, 1))],  # horses
            [],  # jockeys
            [],  # trainers
            [],  # owners
            [],  # breeders
        ]

        mock_log_error = mocker.patch.object(check_stubs_mod, "log_etl_error")
        check_stubs_mod.run_check_stubs(engine)

        # horses テーブルに対してエラーログが記録される
        mock_log_error.assert_called_once()
        call_args = mock_log_error.call_args
        assert call_args[1]["process_name"] == "run_check_stubs"
        assert call_args[1]["error_type"] == "StaleStubRecord"
        assert call_args[1]["source_table"] == "horses"
        assert "record_ids" in call_args[1]["error_data"]


# =============================================================================
# format_check_stubs_output
# =============================================================================
class TestFormatCheckStubsOutput:
    """format_check_stubs_output のテスト."""

    def test_empty_data(self, check_stubs_mod) -> None:
        """空のデータの場合."""
        data = {
            "horses": [],
            "jockeys": [],
            "trainers": [],
            "owners": [],
            "breeders": [],
        }
        result = check_stubs_mod.format_check_stubs_output(data)
        assert "合計: 0 件" in result
        assert "horses: 0 件" in result

    def test_with_data(self, check_stubs_mod) -> None:
        """データがある場合."""
        data = {
            "horses": [
                {"horse_cd": "H001", "created_at": "2025-01-01"},
                {"horse_cd": "H002", "created_at": "2025-01-02"},
            ],
            "jockeys": [{"jockey_cd": "J001", "created_at": "2025-01-03"}],
            "trainers": [],
            "owners": [],
            "breeders": [],
        }
        result = check_stubs_mod.format_check_stubs_output(data)
        assert "horses: 2 件" in result
        assert "jockeys: 1 件" in result
        assert "合計: 3 件" in result
        assert "horse_cd=H001" in result
        assert "jockey_cd=J001" in result

    def test_more_than_20_records(self, check_stubs_mod) -> None:
        """20件を超えるレコードがある場合."""
        data = {
            "horses": [
                {"horse_cd": f"H{i:03d}", "created_at": "2025-01-01"} for i in range(25)
            ],
            "jockeys": [],
            "trainers": [],
            "owners": [],
            "breeders": [],
        }
        result = check_stubs_mod.format_check_stubs_output(data)
        assert "horses: 25 件" in result
        assert "他 5 件" in result  # 25 - 20 = 5
        # 最初の20件が表示される
        assert "horse_cd=H000" in result
        assert "horse_cd=H019" in result
        # 21件目以降は表示されない
        assert "horse_cd=H020" not in result

    def test_multiple_tables(self, check_stubs_mod) -> None:
        """複数のテーブルにデータがある場合."""
        data = {
            "horses": [{"horse_cd": "H001", "created_at": "2025-01-01"}],
            "jockeys": [{"jockey_cd": "J001", "created_at": "2025-01-02"}],
            "trainers": [{"trainer_cd": "T001", "created_at": "2025-01-03"}],
            "owners": [{"owner_cd": "O001", "created_at": "2025-01-04"}],
            "breeders": [{"breeder_cd": "B001", "created_at": "2025-01-05"}],
        }
        result = check_stubs_mod.format_check_stubs_output(data)
        assert "合計: 5 件" in result
        for table in ["horses", "jockeys", "trainers", "owners", "breeders"]:
            assert f"{table}: 1 件" in result

    def test_no_created_at(self, check_stubs_mod) -> None:
        """created_at が None の場合."""
        data = {
            "horses": [{"horse_cd": "H001", "created_at": None}],
            "jockeys": [],
            "trainers": [],
            "owners": [],
            "breeders": [],
        }
        result = check_stubs_mod.format_check_stubs_output(data)
        assert "horse_cd=H001" in result
        assert "created_at=" in result  # None の場合は空文字列
