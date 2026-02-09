"""loaders/breeding.py のユニットテスト.

_normalize_row, upsert_breeding_horse, upsert_breeding_horses_batch をテストする。
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from jvstable.loaders.breeding import (
    _normalize_row,
    upsert_breeding_horse,
    upsert_breeding_horses_batch,
)


# =============================================================================
# _normalize_row
# =============================================================================
class TestNormalizeRow:
    """_normalize_row の正規化ロジック."""

    def test_empty_breeding_reg_no_returns_none(self) -> None:
        assert _normalize_row({}) is None

    def test_whitespace_breeding_reg_no_returns_none(self) -> None:
        assert _normalize_row({"breeding_reg_no": "   "}) is None

    def test_none_breeding_reg_no_returns_none(self) -> None:
        assert _normalize_row({"breeding_reg_no": None}) is None

    def test_minimal_valid(self) -> None:
        result = _normalize_row({"breeding_reg_no": "1234567890"})
        assert result is not None
        assert result["breeding_reg_no"] == "1234567890"
        assert result["horse_cd"] is None
        assert result["horse_name"] is None

    def test_all_fields(self) -> None:
        data = {
            "breeding_reg_no": "1234567890",
            "horse_cd": "0987654321",
            "horse_name": "テスト馬",
            "horse_name_kana": "テストウマ",
            "horse_name_eng": "TestHorse",
            "birth_year": "2020",
            "sex_cd": "1",
            "coat_color_cd": "01",
            "broodmare_type": "1",
            "import_year": "2022",
            "birthplace_name": "北海道",
            "sire_breeding_reg_no": "1111111111",
            "dam_breeding_reg_no": "2222222222",
            "jv_created_date": "2025-01-01",
        }
        result = _normalize_row(data)
        assert result is not None
        assert result["horse_cd"] == "0987654321"
        assert result["horse_name"] == "テスト馬"
        assert result["birth_year"] == "2020"
        assert result["jv_created_date"] == "2025-01-01"

    def test_whitespace_fields_become_none(self) -> None:
        """空白のみのフィールドは None に正規化される."""
        data = {
            "breeding_reg_no": "1234567890",
            "horse_cd": "   ",
            "horse_name": "   ",
        }
        result = _normalize_row(data)
        assert result is not None
        assert result["horse_cd"] is None
        assert result["horse_name"] is None


# =============================================================================
# upsert_breeding_horse
# =============================================================================
class TestUpsertBreedingHorse:
    """upsert_breeding_horse のテスト."""

    def test_invalid_data_no_op(self) -> None:
        """正規化失敗時は何もしない."""
        engine = MagicMock()
        upsert_breeding_horse(engine, {})
        engine.begin.assert_not_called()

    def test_with_conn(self) -> None:
        """conn が渡された場合は conn.execute を使う."""
        engine = MagicMock()
        conn = MagicMock()
        upsert_breeding_horse(
            engine,
            {"breeding_reg_no": "1234567890"},
            conn=conn,
        )
        conn.execute.assert_called_once()
        engine.begin.assert_not_called()

    def test_without_conn(self) -> None:
        """conn がない場合は engine.begin() を使う."""
        engine = MagicMock()
        mock_conn = MagicMock()
        engine.begin.return_value.__enter__ = MagicMock(return_value=mock_conn)
        engine.begin.return_value.__exit__ = MagicMock(return_value=False)
        upsert_breeding_horse(
            engine,
            {"breeding_reg_no": "1234567890"},
        )
        engine.begin.assert_called_once()
        mock_conn.execute.assert_called_once()


# =============================================================================
# upsert_breeding_horses_batch
# =============================================================================
class TestUpsertBreedingHorsesBatch:
    """upsert_breeding_horses_batch のテスト."""

    def test_empty_rows(self) -> None:
        conn = MagicMock()
        upsert_breeding_horses_batch(conn, [])
        conn.execute.assert_not_called()

    def test_all_invalid_rows(self) -> None:
        """全行が正規化失敗."""
        conn = MagicMock()
        upsert_breeding_horses_batch(conn, [{"breeding_reg_no": ""}])
        conn.execute.assert_not_called()

    def test_single_valid_row(self) -> None:
        conn = MagicMock()
        upsert_breeding_horses_batch(
            conn, [{"breeding_reg_no": "1234567890"}]
        )
        conn.execute.assert_called_once()

    def test_duplicate_breeding_reg_no_last_wins(self) -> None:
        """同一 breeding_reg_no の重複は後勝ち."""
        conn = MagicMock()
        rows = [
            {"breeding_reg_no": "1234567890", "horse_name": "First"},
            {"breeding_reg_no": "1234567890", "horse_name": "Second"},
        ]
        upsert_breeding_horses_batch(conn, rows)
        conn.execute.assert_called_once()
        call_args = conn.execute.call_args
        params = call_args[0][1]
        assert params["horse_name_0"] == "Second"

    def test_multiple_valid_rows(self) -> None:
        conn = MagicMock()
        rows = [
            {"breeding_reg_no": "1111111111"},
            {"breeding_reg_no": "2222222222"},
        ]
        upsert_breeding_horses_batch(conn, rows)
        conn.execute.assert_called_once()
        call_args = conn.execute.call_args
        params = call_args[0][1]
        assert "breeding_reg_no_0" in params
        assert "breeding_reg_no_1" in params

    def test_mixed_valid_invalid(self) -> None:
        """有効・無効が混在する場合."""
        conn = MagicMock()
        rows = [
            {"breeding_reg_no": "1111111111"},
            {"breeding_reg_no": ""},
            {"breeding_reg_no": "2222222222"},
        ]
        upsert_breeding_horses_batch(conn, rows)
        conn.execute.assert_called_once()
        call_args = conn.execute.call_args
        params = call_args[0][1]
        assert "breeding_reg_no_0" in params
        assert "breeding_reg_no_1" in params
        assert "breeding_reg_no_2" not in params
