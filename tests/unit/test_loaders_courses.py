"""loaders.courses の単体テスト."""

from __future__ import annotations

import textwrap
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock

from jvstable.loaders.courses import (
    _course_record_row_params,
    _course_row_params,
    _dedupe_course_records_rows,
    _dedupe_rows_by_key,
    _parse_manual_row,
    _record_time_to_seconds,
    update_courses_manual_columns,
    upsert_course,
    upsert_course_records_batch,
    upsert_courses_batch,
)

# --- _course_row_params ---


def test_course_row_params_valid() -> None:
    """_course_row_params: 必須フィールドがあるときパラメータ辞書を返す."""
    data = {
        "course_cd": "05",
        "track_cd": "22",
        "distance": 2000,
        "modification_date": "2025-01-01",
        "course_description": "中山芝2000m",
    }
    result = _course_row_params(data, 0)
    assert result is not None
    assert result["course_cd_0"] == "05"
    assert result["track_cd_0"] == "22"
    assert result["distance_0"] == 2000
    assert result["modification_date_0"] == "2025-01-01"
    assert result["course_description_0"] == "中山芝2000m"


def test_course_row_params_missing_course_cd() -> None:
    """_course_row_params: course_cd がないと None を返す."""
    data = {"track_cd": "22", "distance": 2000}
    assert _course_row_params(data, 0) is None


def test_course_row_params_missing_track_cd() -> None:
    """_course_row_params: track_cd がないと None を返す."""
    data = {"course_cd": "05", "distance": 2000}
    assert _course_row_params(data, 0) is None


def test_course_row_params_missing_distance() -> None:
    """_course_row_params: distance がないと None を返す."""
    data = {"course_cd": "05", "track_cd": "22"}
    assert _course_row_params(data, 0) is None


def test_course_row_params_invalid_distance() -> None:
    """_course_row_params: distance が数値変換できないと None を返す."""
    data = {"course_cd": "05", "track_cd": "22", "distance": "invalid"}
    assert _course_row_params(data, 0) is None


def test_course_row_params_string_distance() -> None:
    """_course_row_params: distance が文字列でも整数変換できればOK."""
    data = {"course_cd": "05", "track_cd": "22", "distance": "2000"}
    result = _course_row_params(data, 0)
    assert result is not None
    assert result["distance_0"] == 2000


# --- _dedupe_rows_by_key ---


def test_dedupe_rows_by_key_unique() -> None:
    """_dedupe_rows_by_key: 一意なキーのときはそのまま返す."""
    rows = [
        {"course_cd": "05", "track_cd": "22", "distance": 2000},
        {"course_cd": "06", "track_cd": "22", "distance": 1600},
    ]
    result = _dedupe_rows_by_key(rows, ["course_cd", "track_cd", "distance"])
    assert len(result) == 2


def test_dedupe_rows_by_key_duplicate() -> None:
    """_dedupe_rows_by_key: 重複があるとき最後の行を採用する."""
    rows = [
        {"course_cd": "05", "track_cd": "22", "distance": 2000, "desc": "first"},
        {"course_cd": "05", "track_cd": "22", "distance": 2000, "desc": "second"},
    ]
    result = _dedupe_rows_by_key(rows, ["course_cd", "track_cd", "distance"])
    assert len(result) == 1
    assert result[0]["desc"] == "second"


def test_dedupe_rows_by_key_empty() -> None:
    """_dedupe_rows_by_key: 空リストは空リストを返す."""
    assert _dedupe_rows_by_key([], ["course_cd"]) == []


# --- _record_time_to_seconds ---


def test_record_time_to_seconds_valid() -> None:
    """_record_time_to_seconds: 4桁のレコードタイムを秒数に変換する."""
    assert _record_time_to_seconds("1123") == 60 + 12 + 0.3
    assert _record_time_to_seconds("0000") == 0.0


def test_record_time_to_seconds_invalid_length() -> None:
    """_record_time_to_seconds: 4桁でないとき None."""
    assert _record_time_to_seconds("") is None
    assert _record_time_to_seconds("123") is None
    assert _record_time_to_seconds("12345") is None


def test_record_time_to_seconds_invalid_value() -> None:
    """_record_time_to_seconds: 数値変換できないとき None."""
    assert _record_time_to_seconds("1a23") is None


def test_record_time_to_seconds_none() -> None:
    """_record_time_to_seconds: None や空は None."""
    assert _record_time_to_seconds(None) is None


# --- _dedupe_course_records_rows ---


def test_dedupe_course_records_rows_unique() -> None:
    """_dedupe_course_records_rows: キーが一意なときはそのまま返す."""
    rows = [
        {"course_cd": "05", "track_cd": "22", "distance": 2000, "record_category": "1"},
        {"course_cd": "06", "track_cd": "22", "distance": 1600, "record_category": "1"},
    ]
    result = _dedupe_course_records_rows(rows)
    assert len(result) == 2


def test_dedupe_course_records_rows_duplicate() -> None:
    """_dedupe_course_records_rows: 重複時は最後の行を採用する."""
    rows = [
        {
            "course_cd": "05",
            "track_cd": "22",
            "distance": 2000,
            "record_category": "1",
            "x": 1,
        },
        {
            "course_cd": "05",
            "track_cd": "22",
            "distance": 2000,
            "record_category": "1",
            "x": 2,
        },
    ]
    result = _dedupe_course_records_rows(rows)
    assert len(result) == 1
    assert result[0]["x"] == 2


def test_dedupe_course_records_rows_incomplete_ignored() -> None:
    """_dedupe_course_records_rows: キーが揃わない行は除外される."""
    rows = [
        {"course_cd": "05", "track_cd": "22", "distance": 2000},
    ]
    result = _dedupe_course_records_rows(rows)
    assert len(result) == 0


# --- _course_record_row_params ---


def test_course_record_row_params_valid() -> None:
    """_course_record_row_params: 必須フィールドがあるときパラメータを返す."""
    data = {
        "course_cd": "05",
        "track_cd": "22",
        "distance": 2000,
        "record_category": "1",
        "record_time": "1123",
        "set_race_id": "202406010101",
        "set_date": "2024-01-01",
    }
    result = _course_record_row_params(data, 0)
    assert result is not None
    assert result["course_cd_0"] == "05"
    assert result["record_category_0"] == "1"
    assert result["record_time_sec_0"] == 60 + 12 + 0.3


def test_course_record_row_params_missing_field() -> None:
    """_course_record_row_params: 必須が欠けていると None."""
    assert _course_record_row_params({"course_cd": "05"}, 0) is None
    assert (
        _course_record_row_params(
            {"course_cd": "05", "track_cd": "22", "distance": 2000}, 0
        )
        is None
    )


# --- upsert_course ---


def test_upsert_course_missing_fields() -> None:
    """upsert_course: course_cd / track_cd / distance が無いとき何もしない."""
    engine = MagicMock()
    upsert_course(engine, {})
    engine.begin.assert_not_called()
    upsert_course(engine, {"course_cd": "05"})
    engine.begin.assert_not_called()


def test_upsert_course_invalid_distance() -> None:
    """upsert_course: distance が数値変換できないとき何もしない."""
    engine = MagicMock()
    upsert_course(
        engine,
        {"course_cd": "05", "track_cd": "22", "distance": "invalid"},
    )
    engine.begin.assert_not_called()


def test_upsert_course_success() -> None:
    """upsert_course: 正常時は engine.begin で INSERT を実行する."""
    engine = MagicMock()
    conn = MagicMock()
    ctx = MagicMock()
    ctx.__enter__.return_value = conn
    ctx.__exit__.return_value = None
    engine.begin.return_value = ctx

    upsert_course(
        engine,
        {
            "course_cd": "05",
            "track_cd": "22",
            "distance": 2000,
            "modification_date": "2025-01-01",
            "course_description": "中山芝2000",
        },
    )
    engine.begin.assert_called_once()
    conn.execute.assert_called_once()


# --- upsert_courses_batch ---


def test_upsert_courses_batch_empty() -> None:
    """upsert_courses_batch: 空リストは何もしない."""
    conn = MagicMock()
    upsert_courses_batch(conn, [])
    conn.execute.assert_not_called()


def test_upsert_courses_batch_all_invalid_rows() -> None:
    """upsert_courses_batch: 全行が _course_row_params で None のとき何もしない."""
    conn = MagicMock()
    upsert_courses_batch(
        conn,
        [
            {"course_cd": "05"},
            {"track_cd": "22"},
        ],
    )
    conn.execute.assert_not_called()


def test_upsert_courses_batch_success() -> None:
    """upsert_courses_batch: 有効な行があるとき conn.execute が呼ばれる."""
    conn = MagicMock()
    rows = [
        {"course_cd": "05", "track_cd": "22", "distance": 2000},
        {"course_cd": "06", "track_cd": "22", "distance": 1600},
    ]
    upsert_courses_batch(conn, rows)
    conn.execute.assert_called_once()


# --- upsert_course_records_batch ---


def test_upsert_course_records_batch_empty() -> None:
    """upsert_course_records_batch: 空リストは何もしない."""
    conn = MagicMock()
    upsert_course_records_batch(conn, [])
    conn.execute.assert_not_called()


def test_upsert_course_records_batch_success() -> None:
    """upsert_course_records_batch: 有効な行があるとき conn.execute が呼ばれる."""
    conn = MagicMock()
    rows = [
        {
            "course_cd": "05",
            "track_cd": "22",
            "distance": 2000,
            "record_category": "1",
            "record_time": "1123",
        },
    ]
    upsert_course_records_batch(conn, rows)
    conn.execute.assert_called_once()


# --- _parse_manual_row ---


class TestParseManualRow:
    """_parse_manual_row のテスト."""

    def test_valid_full(self) -> None:
        """必須キー + 手入力 4 カラムすべてある行を正しくパースする."""
        row = {
            "course_cd": "01",
            "track_cd": "17",
            "distance": "1000",
            "straight_distance": "266.1",
            "elevation_diff": "0.7",
            "rotation_direction": "Right",
            "full_gate": "14",
        }
        result = _parse_manual_row(row)
        assert result is not None
        assert result["course_cd"] == "01"
        assert result["track_cd"] == "17"
        assert result["distance"] == 1000
        assert result["straight_distance"] == Decimal("266.1")
        assert result["elevation_diff"] == Decimal("0.7")
        assert result["rotation_direction"] == "Right"
        assert result["full_gate"] == 14

    def test_missing_key_returns_none(self) -> None:
        """必須キー (course_cd, track_cd, distance) が欠けると None."""
        assert _parse_manual_row({"track_cd": "17", "distance": "1000"}) is None
        assert _parse_manual_row({"course_cd": "01", "distance": "1000"}) is None
        assert _parse_manual_row({"course_cd": "01", "track_cd": "17"}) is None

    def test_all_manual_empty_returns_none(self) -> None:
        """手入力 4 カラムがすべて空のとき None を返す."""
        row = {
            "course_cd": "01",
            "track_cd": "17",
            "distance": "1000",
            "straight_distance": "",
            "elevation_diff": "",
            "rotation_direction": "",
            "full_gate": "",
        }
        assert _parse_manual_row(row) is None

    def test_partial_manual_fields(self) -> None:
        """手入力カラムが一部だけ埋まっている場合も正しくパースする."""
        row = {
            "course_cd": "01",
            "track_cd": "17",
            "distance": "1000",
            "straight_distance": "266.1",
            "elevation_diff": "",
            "rotation_direction": "",
            "full_gate": "",
        }
        result = _parse_manual_row(row)
        assert result is not None
        assert result["straight_distance"] == Decimal("266.1")
        assert result["elevation_diff"] is None
        assert result["rotation_direction"] is None
        assert result["full_gate"] is None

    def test_invalid_distance_returns_none(self) -> None:
        """distance が数値変換できないとき None を返す."""
        row = {
            "course_cd": "01",
            "track_cd": "17",
            "distance": "abc",
            "straight_distance": "266.1",
        }
        assert _parse_manual_row(row) is None

    def test_invalid_decimal_becomes_none(self) -> None:
        """straight_distance / elevation_diff が不正な値のとき None になる."""
        row = {
            "course_cd": "01",
            "track_cd": "17",
            "distance": "1000",
            "straight_distance": "invalid",
            "elevation_diff": "bad",
            "rotation_direction": "Right",
            "full_gate": "14",
        }
        result = _parse_manual_row(row)
        assert result is not None
        assert result["straight_distance"] is None
        assert result["elevation_diff"] is None

    def test_invalid_full_gate_becomes_none(self) -> None:
        """full_gate が整数変換できないとき None になる."""
        row = {
            "course_cd": "01",
            "track_cd": "17",
            "distance": "1000",
            "straight_distance": "",
            "elevation_diff": "",
            "rotation_direction": "Right",
            "full_gate": "abc",
        }
        result = _parse_manual_row(row)
        assert result is not None
        assert result["full_gate"] is None


# --- update_courses_manual_columns ---


class TestUpdateCoursesManualColumns:
    """update_courses_manual_columns のテスト."""

    def test_file_not_found(self, tmp_path: Path) -> None:
        """存在しない CSV を指定すると FileNotFoundError を送出する."""
        engine = MagicMock()
        import pytest

        with pytest.raises(FileNotFoundError):
            update_courses_manual_columns(engine, tmp_path / "no_such_file.csv")

    def test_empty_csv(self, tmp_path: Path) -> None:
        """ヘッダのみの CSV は 0 件で終了する."""
        csv_file = tmp_path / "empty.csv"
        csv_file.write_text(
            "course_cd,track_cd,distance,straight_distance,elevation_diff,rotation_direction,full_gate\n",
            encoding="utf-8",
        )
        engine = MagicMock()
        result = update_courses_manual_columns(engine, csv_file)
        assert result == 0
        engine.begin.assert_not_called()

    def test_all_manual_empty_skipped(self, tmp_path: Path) -> None:
        """手入力カラムが全行で空のとき 0 件で終了する."""
        csv_file = tmp_path / "no_manual.csv"
        csv_file.write_text(
            textwrap.dedent("""\
                course_cd,track_cd,distance,straight_distance,elevation_diff,rotation_direction,full_gate
                01,17,1000,,,,
                01,17,1200,,,,
            """),
            encoding="utf-8",
        )
        engine = MagicMock()
        result = update_courses_manual_columns(engine, csv_file)
        assert result == 0

    def test_valid_csv_executes_update(self, tmp_path: Path) -> None:
        """手入力データのある CSV を渡すと UPDATE が実行される."""
        csv_file = tmp_path / "manual.csv"
        csv_file.write_text(
            textwrap.dedent("""\
                course_cd,track_cd,distance,straight_distance,elevation_diff,rotation_direction,full_gate
                01,17,1000,266.1,0.7,Right,14
                01,17,1200,266.1,0.7,Right,16
            """),
            encoding="utf-8",
        )
        engine = MagicMock()
        conn = MagicMock()
        ctx = MagicMock()
        ctx.__enter__ = MagicMock(return_value=conn)
        ctx.__exit__ = MagicMock(return_value=None)
        engine.begin.return_value = ctx

        # rowcount を 1 として返す
        mock_result = MagicMock()
        mock_result.rowcount = 1
        conn.execute.return_value = mock_result

        result = update_courses_manual_columns(engine, csv_file)
        assert result == 2
        assert conn.execute.call_count == 2

    def test_deduplication(self, tmp_path: Path) -> None:
        """同一キーの重複行は最後の行で上書きされ、1 回だけ UPDATE される."""
        csv_file = tmp_path / "dup.csv"
        csv_file.write_text(
            textwrap.dedent("""\
                course_cd,track_cd,distance,straight_distance,elevation_diff,rotation_direction,full_gate
                01,17,1000,266.1,0.7,Right,14
                01,17,1000,300.0,1.0,Left,16
            """),
            encoding="utf-8",
        )
        engine = MagicMock()
        conn = MagicMock()
        ctx = MagicMock()
        ctx.__enter__ = MagicMock(return_value=conn)
        ctx.__exit__ = MagicMock(return_value=None)
        engine.begin.return_value = ctx

        mock_result = MagicMock()
        mock_result.rowcount = 1
        conn.execute.return_value = mock_result

        result = update_courses_manual_columns(engine, csv_file)
        assert result == 1
        assert conn.execute.call_count == 1
        # 最後の行（Left, 16）のデータが使われていることを確認
        call_args = conn.execute.call_args
        params = call_args[0][1]
        assert params["rotation_direction"] == "Left"
        assert params["full_gate"] == 16
