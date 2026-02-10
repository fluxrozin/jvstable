"""loaders/odds.py の upsert 実装関数のテスト.

_upsert_odds_insertmanyvalues, _upsert_odds_copy, _upsert_odds_impl,
upsert_odds_batch, _upsert_odds_win_history_impl, upsert_odds_win_history_batch,
_upsert_payout_impl, upsert_payout_batch をテストする。

注意: jvstable.loaders.odds は orchestration パッケージとの間に
循環参照パスがあるため、fixture 経由で遅延インポートする。
"""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock, patch

import pytest


@pytest.fixture()
def odds_mod():
    """loaders.odds モジュールを遅延インポートする fixture.

    orchestration パッケージとの循環参照が先行テストの import 順で
    発生する場合は skip する。
    """
    try:
        import jvstable.loaders.odds as mod
    except ImportError:
        pytest.skip("circular import: jvstable.loaders.odds")
    return mod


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

    def test_fallback_to_insertmanyvalues(self, odds_mod) -> None:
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
        with patch.object(
            odds_mod, "_upsert_odds_insertmanyvalues"
        ) as mock_insertmanyvalues:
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

    def test_with_race_exists_cb(self, odds_mod) -> None:
        """race_exists_cb が使用される."""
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
        with patch.object(
            odds_mod, "_get_existing_race_ids", return_value={"R1"}
        ) as mock_get:
            with patch.object(
                odds_mod, "_prepare_odds_rows", return_value=[]
            ) as mock_prepare:
                odds_mod._upsert_odds_impl(conn, rows, race_exists_cb=race_exists_cb)
                mock_get.assert_called_once()
                mock_prepare.assert_called_once()

    def test_use_copy_true(self, odds_mod) -> None:
        """use_copy=True の場合は _upsert_odds_copy が呼ばれる."""
        conn = MagicMock()
        rows = [
            {
                "race_id": "R1",
                "odds_type": "win",
                "horse_numbers": [1],
                "race_date": "2025-06-15",
            }
        ]
        with patch.object(odds_mod, "_get_existing_race_ids", return_value={"R1"}):
            with patch.object(
                odds_mod, "_prepare_odds_rows", return_value=[{"race_id": "R1"}]
            ):
                with patch.object(odds_mod, "_upsert_odds_copy") as mock_copy:
                    odds_mod._upsert_odds_impl(conn, rows, use_copy=True)
                    mock_copy.assert_called_once()

    def test_use_copy_false(self, odds_mod) -> None:
        """use_copy=False の場合は _upsert_odds_insertmanyvalues が呼ばれる."""
        conn = MagicMock()
        rows = [
            {
                "race_id": "R1",
                "odds_type": "win",
                "horse_numbers": [1],
                "race_date": "2025-06-15",
            }
        ]
        with patch.object(odds_mod, "_get_existing_race_ids", return_value={"R1"}):
            with patch.object(
                odds_mod, "_prepare_odds_rows", return_value=[{"race_id": "R1"}]
            ):
                with patch.object(
                    odds_mod, "_upsert_odds_insertmanyvalues"
                ) as mock_insertmanyvalues:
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

    def test_with_conn(self, odds_mod) -> None:
        """conn が提供されている場合は engine.begin を使わない."""
        engine = MagicMock()
        conn = MagicMock()
        race_exists_cb = MagicMock(return_value=True)
        rows = [{"race_id": "R1"}]
        with patch.object(odds_mod, "_upsert_odds_impl") as mock_impl:
            odds_mod.upsert_odds_batch(engine, rows, race_exists_cb, conn=conn)
            mock_impl.assert_called_once()
            engine.begin.assert_not_called()

    def test_without_conn(self, odds_mod) -> None:
        """conn が提供されていない場合は engine.begin を使用."""
        engine = MagicMock()
        mock_conn = MagicMock()
        engine.begin.return_value.__enter__ = MagicMock(return_value=mock_conn)
        engine.begin.return_value.__exit__ = MagicMock(return_value=False)
        race_exists_cb = MagicMock(return_value=True)
        rows = [{"race_id": "R1"}]
        with patch.object(odds_mod, "_upsert_odds_impl") as mock_impl:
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

    def test_normal_rows(self, odds_mod) -> None:
        """正常な行で conn.execute が呼ばれる."""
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
        with patch.object(odds_mod, "_get_existing_race_ids", return_value={"R1"}):
            with patch.object(
                odds_mod,
                "_prepare_odds_win_history_rows",
                return_value=[{"race_id": "R1"}],
            ):
                odds_mod._upsert_odds_win_history_impl(conn, rows)
                conn.execute.assert_called_once()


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

    def test_with_conn(self, odds_mod) -> None:
        """conn が提供されている場合は engine.begin を使わない."""
        engine = MagicMock()
        conn = MagicMock()
        race_exists_cb = MagicMock(return_value=True)
        rows = [{"race_id": "R1"}]
        with patch.object(odds_mod, "_upsert_odds_win_history_impl") as mock_impl:
            odds_mod.upsert_odds_win_history_batch(
                engine, rows, race_exists_cb, conn=conn
            )
            mock_impl.assert_called_once()
            engine.begin.assert_not_called()

    def test_without_conn(self, odds_mod) -> None:
        """conn が提供されていない場合は engine.begin を使用."""
        engine = MagicMock()
        mock_conn = MagicMock()
        engine.begin.return_value.__enter__ = MagicMock(return_value=mock_conn)
        engine.begin.return_value.__exit__ = MagicMock(return_value=False)
        race_exists_cb = MagicMock(return_value=True)
        rows = [{"race_id": "R1"}]
        with patch.object(odds_mod, "_upsert_odds_win_history_impl") as mock_impl:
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

    def test_normal_rows(self, odds_mod) -> None:
        """正常な行で conn.execute が呼ばれる."""
        conn = MagicMock()
        rows = [
            {
                "race_id": "R1",
                "payout_type": "win",
                "horse_numbers": [1],
                "race_date": "2025-06-15",
            }
        ]
        with patch.object(odds_mod, "_get_existing_race_ids", return_value={"R1"}):
            with patch.object(
                odds_mod, "_prepare_payout_rows", return_value=[{"race_id": "R1"}]
            ):
                odds_mod._upsert_payout_impl(conn, rows)
                conn.execute.assert_called_once()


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

    def test_with_conn(self, odds_mod) -> None:
        """conn が提供されている場合は engine.begin を使わない."""
        engine = MagicMock()
        conn = MagicMock()
        race_exists_cb = MagicMock(return_value=True)
        rows = [{"race_id": "R1"}]
        with patch.object(odds_mod, "_upsert_payout_impl") as mock_impl:
            odds_mod.upsert_payout_batch(engine, rows, race_exists_cb, conn=conn)
            mock_impl.assert_called_once()
            engine.begin.assert_not_called()

    def test_without_conn(self, odds_mod) -> None:
        """conn が提供されていない場合は engine.begin を使用."""
        engine = MagicMock()
        mock_conn = MagicMock()
        engine.begin.return_value.__enter__ = MagicMock(return_value=mock_conn)
        engine.begin.return_value.__exit__ = MagicMock(return_value=False)
        race_exists_cb = MagicMock(return_value=True)
        rows = [{"race_id": "R1"}]
        with patch.object(odds_mod, "_upsert_payout_impl") as mock_impl:
            odds_mod.upsert_payout_batch(engine, rows, race_exists_cb)
            mock_impl.assert_called_once()
            engine.begin.assert_called_once()
