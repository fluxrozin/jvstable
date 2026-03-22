"""loaders/odds.py の upsert 実装関数のテスト.

_upsert_odds_insertmanyvalues, _upsert_odds_copy, _upsert_odds_impl,
upsert_odds_batch, _upsert_odds_win_history_impl, upsert_odds_win_history_batch,
_upsert_payout_impl, upsert_payout_batch をテストする。
"""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock

import pytest
from pytest_mock import MockerFixture

import jvstable.loaders.odds as _odds_mod


@pytest.fixture()
def odds_mod():
    """loaders.odds モジュールを返す fixture."""
    return _odds_mod


# =============================================================================
# _upsert_odds_insertmanyvalues
# =============================================================================
class TestUpsertOddsInsertmanyvalues:
    """_upsert_odds_insertmanyvalues のテスト."""

    def test_empty_rows(self, odds_mod) -> None:
        """空の行リストの場合は何もしない."""
        conn = MagicMock()
        odds_mod._upsert_odds_insertmanyvalues(conn, [])
        conn.execute.assert_not_called()

    def test_normal_rows(self, odds_mod) -> None:
        """正常な行で conn.execute が呼ばれる."""
        conn = MagicMock()
        valid_rows = [
            {
                "race_id": "R1",
                "race_date": date(2025, 6, 15),
                "odds_type": "win",
                "horse_number_1": 1,
                "horse_number_2": None,
                "horse_number_3": None,
                "horse_numbers": [1],
                "odds_value": 3.5,
            }
        ]
        odds_mod._upsert_odds_insertmanyvalues(conn, valid_rows)
        conn.execute.assert_called_once()
        # pg_insert の呼び出しを確認
        call_args = conn.execute.call_args[0][0]
        assert hasattr(call_args, "table") or str(call_args).startswith("INSERT")


class TestUpsertOddsCreatedAt:
    """odds 更新時の created_at 非更新を保証するテスト."""

    def test_insertmanyvalues_does_not_update_created_at(self, odds_mod) -> None:
        """ON CONFLICT DO UPDATE に created_at を含めないこと."""
        conn = MagicMock()
        valid_rows = [
            {
                "race_id": "R1",
                "race_date": date(2025, 6, 15),
                "odds_type": "win",
                "horse_number_1": 1,
                "horse_number_2": None,
                "horse_number_3": None,
                "horse_numbers": [1],
                "odds_value": 3.5,
                "odds_low": None,
                "odds_high": None,
                "popularity": 1,
                "announcement_time": "06151430",
                "jv_created_date": None,
            }
        ]

        odds_mod._upsert_odds_insertmanyvalues(conn, valid_rows)
        stmt = conn.execute.call_args[0][0]
        sql_text = str(stmt).lower()

        assert "do update set" in sql_text
        assert "created_at =" not in sql_text

    def test_copy_does_not_update_created_at(self, odds_mod) -> None:
        """COPY 経路の UPSERT SQL でも created_at を更新しないこと."""
        conn = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.copy_expert = MagicMock()
        mock_raw_conn = MagicMock()
        mock_raw_conn.cursor.return_value.__enter__ = MagicMock(
            return_value=mock_cursor
        )
        mock_raw_conn.cursor.return_value.__exit__ = MagicMock(return_value=False)
        conn.connection.dbapi_connection = mock_raw_conn

        valid_rows = [
            {
                "race_id": "R1",
                "race_date": date(2025, 6, 15),
                "odds_type": "win",
                "horse_number_1": 1,
                "horse_number_2": None,
                "horse_number_3": None,
                "horse_numbers": [1],
                "odds_value": 3.5,
                "odds_low": None,
                "odds_high": None,
                "popularity": 1,
                "announcement_time": "06151430",
                "jv_created_date": None,
            }
        ]

        odds_mod._upsert_odds_copy(conn, valid_rows)
        upsert_sql = str(conn.execute.call_args_list[-1][0][0]).lower()

        assert "do update set" in upsert_sql
        assert "created_at =" not in upsert_sql


# =============================================================================
# _upsert_odds_copy
# =============================================================================
class TestUpsertOddsCopy:
    """_upsert_odds_copy のテスト."""

    def test_empty_rows(self, odds_mod) -> None:
        """空の行リストの場合は何もしない."""
        conn = MagicMock()
        odds_mod._upsert_odds_copy(conn, [])
        conn.execute.assert_not_called()

    def test_copy_path(self, odds_mod) -> None:
        """COPY パスが実行される（psycopg2 対応の場合）."""
        conn = MagicMock()
        # psycopg2 の cursor を模擬
        mock_cursor = MagicMock()
        mock_cursor.copy_expert = MagicMock()
        mock_raw_conn = MagicMock()
        mock_raw_conn.cursor.return_value.__enter__ = MagicMock(
            return_value=mock_cursor
        )
        mock_raw_conn.cursor.return_value.__exit__ = MagicMock(return_value=False)
        conn.connection.dbapi_connection = mock_raw_conn

        valid_rows = [
            {
                "race_id": "R1",
                "race_date": date(2025, 6, 15),
                "odds_type": "win",
                "horse_number_1": 1,
                "horse_number_2": None,
                "horse_number_3": None,
                "horse_numbers": [1],
                "odds_value": 3.5,
                "odds_low": None,
                "odds_high": None,
                "popularity": None,
                "announcement_time": None,
                "jv_created_date": None,
            }
        ]
        odds_mod._upsert_odds_copy(conn, valid_rows)
        # CREATE TEMP TABLE と TRUNCATE が呼ばれる
        assert conn.execute.call_count >= 2
        # copy_expert が呼ばれる
        mock_cursor.copy_expert.assert_called_once()

    def test_fallback_to_insertmanyvalues(
        self, odds_mod, mocker: MockerFixture
    ) -> None:
        """COPY 非対応ドライバの場合は insertmanyvalues にフォールバック."""
        conn = MagicMock()
        # copy_expert を持たないドライバを模擬
        mock_raw_conn = MagicMock()

        # cursor() が返すオブジェクトに copy_expert がないようにする
        class CursorWithoutCopyExpert:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

        mock_raw_conn.cursor.return_value = CursorWithoutCopyExpert()
        conn.connection.dbapi_connection = mock_raw_conn

        valid_rows = [
            {
                "race_id": "R1",
                "race_date": date(2025, 6, 15),
                "odds_type": "win",
                "horse_number_1": 1,
                "horse_number_2": None,
                "horse_number_3": None,
                "horse_numbers": [1],
                "odds_value": 3.5,
                "odds_low": None,
                "odds_high": None,
                "popularity": None,
                "announcement_time": None,
                "jv_created_date": None,
            }
        ]
        mock_insertmanyvalues = mocker.patch.object(
            odds_mod, "_upsert_odds_insertmanyvalues"
        )
        odds_mod._upsert_odds_copy(conn, valid_rows)
        mock_insertmanyvalues.assert_called_once_with(conn, valid_rows)


# =============================================================================
# _upsert_odds_impl
# =============================================================================
class TestUpsertOddsImpl:
    """_upsert_odds_impl のテスト."""

    def test_empty_rows(self, odds_mod) -> None:
        """空の行リストの場合は何もしない."""
        conn = MagicMock()
        odds_mod._upsert_odds_impl(conn, [])
        conn.execute.assert_not_called()

    def test_with_race_exists_cb(self, odds_mod, mocker: MockerFixture) -> None:
        """race_exists_cb が使用される."""
        mock_get = mocker.patch.object(
            odds_mod, "_get_existing_race_ids", return_value={"R1"}
        )
        mock_prepare = mocker.patch.object(
            odds_mod, "_prepare_odds_rows", return_value=[]
        )
        conn = MagicMock()
        race_exists_cb = MagicMock(return_value=True)
        rows = [
            {
                "race_id": "R1",
                "odds_type": "win",
                "horse_numbers": [1],
                "race_date": "2025-06-15",
            }
        ]
        odds_mod._upsert_odds_impl(conn, rows, race_exists_cb=race_exists_cb)
        mock_get.assert_called_once()
        mock_prepare.assert_called_once()

    def test_use_copy_true(self, odds_mod, mocker: MockerFixture) -> None:
        """use_copy=True の場合は _upsert_odds_copy が呼ばれる."""
        mocker.patch.object(odds_mod, "_get_existing_race_ids", return_value={"R1"})
        mocker.patch.object(
            odds_mod, "_prepare_odds_rows", return_value=[{"race_id": "R1"}]
        )
        mock_copy = mocker.patch.object(odds_mod, "_upsert_odds_copy")
        conn = MagicMock()
        rows = [
            {
                "race_id": "R1",
                "odds_type": "win",
                "horse_numbers": [1],
                "race_date": "2025-06-15",
            }
        ]
        odds_mod._upsert_odds_impl(conn, rows, use_copy=True)
        mock_copy.assert_called_once()

    def test_use_copy_false(self, odds_mod, mocker: MockerFixture) -> None:
        """use_copy=False の場合は _upsert_odds_insertmanyvalues が呼ばれる."""
        mocker.patch.object(odds_mod, "_get_existing_race_ids", return_value={"R1"})
        mocker.patch.object(
            odds_mod, "_prepare_odds_rows", return_value=[{"race_id": "R1"}]
        )
        mock_insertmanyvalues = mocker.patch.object(
            odds_mod, "_upsert_odds_insertmanyvalues"
        )
        conn = MagicMock()
        rows = [
            {
                "race_id": "R1",
                "odds_type": "win",
                "horse_numbers": [1],
                "race_date": "2025-06-15",
            }
        ]
        odds_mod._upsert_odds_impl(conn, rows, use_copy=False)
        mock_insertmanyvalues.assert_called_once()


# =============================================================================
# upsert_odds_batch
# =============================================================================
class TestUpsertOddsBatch:
    """upsert_odds_batch のテスト."""

    def test_empty_rows(self, odds_mod) -> None:
        """空の行リストの場合は何もしない."""
        engine = MagicMock()
        race_exists_cb = MagicMock()
        odds_mod.upsert_odds_batch(engine, [], race_exists_cb)
        engine.begin.assert_not_called()

    def test_with_conn(self, odds_mod, mocker: MockerFixture) -> None:
        """conn が提供されている場合は engine.begin を使わない."""
        mock_impl = mocker.patch.object(odds_mod, "_upsert_odds_impl")
        engine = MagicMock()
        conn = MagicMock()
        race_exists_cb = MagicMock(return_value=True)
        rows = [{"race_id": "R1"}]
        odds_mod.upsert_odds_batch(engine, rows, race_exists_cb, conn=conn)
        mock_impl.assert_called_once()
        engine.begin.assert_not_called()

    def test_without_conn(self, odds_mod, mocker: MockerFixture) -> None:
        """conn が提供されていない場合は engine.begin を使用."""
        mock_impl = mocker.patch.object(odds_mod, "_upsert_odds_impl")
        engine = MagicMock()
        mock_conn = MagicMock()
        engine.begin.return_value.__enter__ = MagicMock(return_value=mock_conn)
        engine.begin.return_value.__exit__ = MagicMock(return_value=False)
        race_exists_cb = MagicMock(return_value=True)
        rows = [{"race_id": "R1"}]
        odds_mod.upsert_odds_batch(engine, rows, race_exists_cb)
        mock_impl.assert_called_once()
        engine.begin.assert_called_once()


# =============================================================================
# _upsert_odds_win_history_impl
# =============================================================================
class TestUpsertOddsWinHistoryImpl:
    """_upsert_odds_win_history_impl のテスト."""

    def test_empty_rows(self, odds_mod) -> None:
        """空の行リストの場合は何もしない."""
        conn = MagicMock()
        odds_mod._upsert_odds_win_history_impl(conn, [])
        conn.execute.assert_not_called()

    def test_normal_rows(self, odds_mod, mocker: MockerFixture) -> None:
        """正常な行で conn.execute が呼ばれる."""
        mocker.patch.object(odds_mod, "_get_existing_race_ids", return_value={"R1"})
        mocker.patch.object(
            odds_mod,
            "_prepare_odds_win_history_rows",
            return_value=[{"race_id": "R1"}],
        )
        conn = MagicMock()
        rows = [
            {
                "race_id": "R1",
                "horse_number": 1,
                "odds_value": 3.5,
                "announcement_time": "06151430",
                "race_date": "2025-06-15",
            }
        ]
        odds_mod._upsert_odds_win_history_impl(conn, rows)
        conn.execute.assert_called_once()


# =============================================================================
# _upsert_odds_win_history_insertmanyvalues / _upsert_odds_win_history_copy
# =============================================================================
class TestUpsertOddsWinHistoryCreatedAt:
    """odds_win_history 更新時の created_at 非更新を保証するテスト."""

    def test_insertmanyvalues_does_not_update_created_at(self, odds_mod) -> None:
        """ON CONFLICT DO UPDATE に created_at を含めないこと."""
        conn = MagicMock()
        valid_rows = [
            {
                "race_id": "R1",
                "horse_number": 1,
                "odds_value": 3.5,
                "popularity": 1,
                "data_kbn": "1",
                "announcement_timestamp": "2025-06-15T14:30:00+09:00",
                "race_date": date(2025, 6, 15),
                "jv_created_date": None,
            }
        ]

        odds_mod._upsert_odds_win_history_insertmanyvalues(conn, valid_rows)
        stmt = conn.execute.call_args[0][0]
        sql_text = str(stmt).lower()

        assert "do update set" in sql_text
        assert "created_at =" not in sql_text

    def test_copy_does_not_update_created_at(self, odds_mod) -> None:
        """COPY 経路の UPSERT SQL でも created_at を更新しないこと."""
        conn = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.copy_expert = MagicMock()
        mock_raw_conn = MagicMock()
        mock_raw_conn.cursor.return_value.__enter__ = MagicMock(
            return_value=mock_cursor
        )
        mock_raw_conn.cursor.return_value.__exit__ = MagicMock(return_value=False)
        conn.connection.dbapi_connection = mock_raw_conn

        valid_rows = [
            {
                "race_id": "R1",
                "horse_number": 1,
                "odds_value": 3.5,
                "popularity": 1,
                "data_kbn": "1",
                "announcement_timestamp": "2025-06-15T14:30:00+09:00",
                "race_date": date(2025, 6, 15),
                "jv_created_date": None,
            }
        ]

        odds_mod._upsert_odds_win_history_copy(conn, valid_rows)
        upsert_sql = str(conn.execute.call_args_list[-1][0][0]).lower()

        assert "do update set" in upsert_sql
        assert "created_at =" not in upsert_sql


# =============================================================================
# upsert_odds_win_history_batch
# =============================================================================
class TestUpsertOddsWinHistoryBatch:
    """upsert_odds_win_history_batch のテスト."""

    def test_empty_rows(self, odds_mod) -> None:
        """空の行リストの場合は何もしない."""
        engine = MagicMock()
        race_exists_cb = MagicMock()
        odds_mod.upsert_odds_win_history_batch(engine, [], race_exists_cb)
        engine.begin.assert_not_called()

    def test_with_conn(self, odds_mod, mocker: MockerFixture) -> None:
        """conn が提供されている場合は engine.begin を使わない."""
        mock_impl = mocker.patch.object(odds_mod, "_upsert_odds_win_history_impl")
        engine = MagicMock()
        conn = MagicMock()
        race_exists_cb = MagicMock(return_value=True)
        rows = [{"race_id": "R1"}]
        odds_mod.upsert_odds_win_history_batch(engine, rows, race_exists_cb, conn=conn)
        mock_impl.assert_called_once()
        engine.begin.assert_not_called()

    def test_without_conn(self, odds_mod, mocker: MockerFixture) -> None:
        """conn が提供されていない場合は engine.begin を使用."""
        mock_impl = mocker.patch.object(odds_mod, "_upsert_odds_win_history_impl")
        engine = MagicMock()
        mock_conn = MagicMock()
        engine.begin.return_value.__enter__ = MagicMock(return_value=mock_conn)
        engine.begin.return_value.__exit__ = MagicMock(return_value=False)
        race_exists_cb = MagicMock(return_value=True)
        rows = [{"race_id": "R1"}]
        odds_mod.upsert_odds_win_history_batch(engine, rows, race_exists_cb)
        mock_impl.assert_called_once()
        engine.begin.assert_called_once()


# =============================================================================
# _upsert_payout_impl
# =============================================================================
class TestUpsertPayoutImpl:
    """_upsert_payout_impl のテスト."""

    def test_empty_rows(self, odds_mod) -> None:
        """空の行リストの場合は何もしない."""
        conn = MagicMock()
        odds_mod._upsert_payout_impl(conn, [])
        conn.execute.assert_not_called()

    def test_normal_rows(self, odds_mod, mocker: MockerFixture) -> None:
        """正常な行で conn.execute が呼ばれる."""
        mocker.patch.object(odds_mod, "_get_existing_race_ids", return_value={"R1"})
        mocker.patch.object(
            odds_mod, "_prepare_payout_rows", return_value=[{"race_id": "R1"}]
        )
        conn = MagicMock()
        rows = [
            {
                "race_id": "R1",
                "payout_type": "win",
                "horse_numbers": [1],
                "race_date": "2025-06-15",
            }
        ]
        odds_mod._upsert_payout_impl(conn, rows)
        conn.execute.assert_called_once()


class TestUpsertPayoutCreatedAt:
    """payouts 更新時の created_at 非更新を保証するテスト."""

    def test_insertmanyvalues_does_not_update_created_at(self, odds_mod) -> None:
        """ON CONFLICT DO UPDATE に created_at を含めないこと."""
        conn = MagicMock()
        valid_rows = [
            {
                "race_id": "R1",
                "race_date": date(2025, 6, 15),
                "payout_type": "win",
                "horse_numbers": [1],
                "payout_amount": 350,
                "popularity": 1,
                "jv_created_date": None,
            }
        ]

        odds_mod._upsert_payout_insertmanyvalues(conn, valid_rows)
        stmt = conn.execute.call_args[0][0]
        sql_text = str(stmt).lower()

        assert "do update set" in sql_text
        assert "created_at =" not in sql_text

    def test_copy_does_not_update_created_at(self, odds_mod) -> None:
        """COPY 経路の UPSERT SQL でも created_at を更新しないこと."""
        conn = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.copy_expert = MagicMock()
        mock_raw_conn = MagicMock()
        mock_raw_conn.cursor.return_value.__enter__ = MagicMock(
            return_value=mock_cursor
        )
        mock_raw_conn.cursor.return_value.__exit__ = MagicMock(return_value=False)
        conn.connection.dbapi_connection = mock_raw_conn

        valid_rows = [
            {
                "race_id": "R1",
                "race_date": date(2025, 6, 15),
                "payout_type": "win",
                "horse_numbers": [1],
                "payout_amount": 350,
                "popularity": 1,
                "jv_created_date": None,
            }
        ]

        odds_mod._upsert_payout_copy(conn, valid_rows)
        upsert_sql = str(conn.execute.call_args_list[-1][0][0]).lower()

        assert "do update set" in upsert_sql
        assert "created_at =" not in upsert_sql


# =============================================================================
# upsert_payout_batch
# =============================================================================
class TestUpsertPayoutBatch:
    """upsert_payout_batch のテスト."""

    def test_empty_rows(self, odds_mod) -> None:
        """空の行リストの場合は何もしない."""
        engine = MagicMock()
        race_exists_cb = MagicMock()
        odds_mod.upsert_payout_batch(engine, [], race_exists_cb)
        engine.begin.assert_not_called()

    def test_with_conn(self, odds_mod, mocker: MockerFixture) -> None:
        """conn が提供されている場合は engine.begin を使わない."""
        mock_impl = mocker.patch.object(odds_mod, "_upsert_payout_impl")
        engine = MagicMock()
        conn = MagicMock()
        race_exists_cb = MagicMock(return_value=True)
        rows = [{"race_id": "R1"}]
        odds_mod.upsert_payout_batch(engine, rows, race_exists_cb, conn=conn)
        mock_impl.assert_called_once()
        engine.begin.assert_not_called()

    def test_without_conn(self, odds_mod, mocker: MockerFixture) -> None:
        """conn が提供されていない場合は engine.begin を使用."""
        mock_impl = mocker.patch.object(odds_mod, "_upsert_payout_impl")
        engine = MagicMock()
        mock_conn = MagicMock()
        engine.begin.return_value.__enter__ = MagicMock(return_value=mock_conn)
        engine.begin.return_value.__exit__ = MagicMock(return_value=False)
        race_exists_cb = MagicMock(return_value=True)
        rows = [{"race_id": "R1"}]
        odds_mod.upsert_payout_batch(engine, rows, race_exists_cb)
        mock_impl.assert_called_once()
        engine.begin.assert_called_once()
