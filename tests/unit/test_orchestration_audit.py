"""orchestration.audit モジュール（整合性チェック）の単体テスト."""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock, patch

from jvstable.orchestration.audit import check_integrity, format_integrity_output


def test_check_integrity_all_ok() -> None:
    """不整合がない場合 all_ok=True を返す."""
    engine = MagicMock()
    conn = MagicMock()
    engine.connect.return_value.__enter__.return_value = conn
    engine.connect.return_value.__exit__.return_value = None

    # mismatches: 0件, duplicates: 0件
    conn.execute.return_value.fetchall.side_effect = [[], []]

    result = check_integrity(engine)
    assert result["all_ok"] is True
    assert result["race_date_mismatches"] == []
    assert result["duplicate_entries"] == []
    assert result["count_summary"] is None  # 期間未指定時はスキップ


def test_check_integrity_race_date_mismatch() -> None:
    """race_date 不一致があると all_ok=False になる."""
    engine = MagicMock()
    conn = MagicMock()
    engine.connect.return_value.__enter__.return_value = conn
    engine.connect.return_value.__exit__.return_value = None

    mismatch_row = ("202201010101", "2022-01-01", "2022-01-02", 1)
    conn.execute.return_value.fetchall.side_effect = [[mismatch_row], []]

    result = check_integrity(engine)
    assert result["all_ok"] is False
    assert len(result["race_date_mismatches"]) == 1
    assert result["race_date_mismatches"][0]["race_id"] == "202201010101"
    assert result["duplicate_entries"] == []


def test_check_integrity_duplicate_entries() -> None:
    """重複があると all_ok=False になる."""
    engine = MagicMock()
    conn = MagicMock()
    engine.connect.return_value.__enter__.return_value = conn
    engine.connect.return_value.__exit__.return_value = None

    dup_row = ("202201010101", 3, "2022-01-01", 2)
    conn.execute.return_value.fetchall.side_effect = [[], [dup_row]]

    result = check_integrity(engine)
    assert result["all_ok"] is False
    assert result["race_date_mismatches"] == []
    assert len(result["duplicate_entries"]) == 1
    assert result["duplicate_entries"][0]["horse_number"] == 3
    assert result["duplicate_entries"][0]["count"] == 2


def test_check_integrity_both_failures() -> None:
    """不一致と重複の両方がある場合."""
    engine = MagicMock()
    conn = MagicMock()
    engine.connect.return_value.__enter__.return_value = conn
    engine.connect.return_value.__exit__.return_value = None

    mismatch_row = ("202201010101", "2022-01-01", "2022-01-02", 1)
    dup_row = ("202201010102", 5, "2022-01-01", 3)
    conn.execute.return_value.fetchall.side_effect = [[mismatch_row], [dup_row]]

    result = check_integrity(engine)
    assert result["all_ok"] is False
    assert len(result["race_date_mismatches"]) == 1
    assert len(result["duplicate_entries"]) == 1


def test_format_integrity_output_ok() -> None:
    """不整合なしの出力フォーマット."""
    result = {
        "all_ok": True,
        "race_date_mismatches": [],
        "duplicate_entries": [],
    }
    output = format_integrity_output(result)
    assert "整合性チェック結果" in output
    assert "不一致: 0 件" in output
    assert "重複: 0 件" in output
    assert "OK（不整合なし）" in output


def test_format_integrity_output_failures() -> None:
    """不整合ありの出力フォーマット."""
    result = {
        "all_ok": False,
        "race_date_mismatches": [
            {
                "race_id": "R1",
                "entries_date": "2022-01-01",
                "races_date": "2022-01-02",
                "count": 1,
            },
        ],
        "duplicate_entries": [
            {"race_id": "R2", "horse_number": 3, "race_date": "2022-01-01", "count": 2},
        ],
    }
    output = format_integrity_output(result)
    assert "不一致: 1 件" in output
    assert "重複: 1 件" in output
    assert "不整合あり" in output
    assert "R1" in output
    assert "R2" in output


# --- error_logs への記録 ---


def test_check_integrity_logs_mismatch_to_error_logs() -> None:
    """race_date 不一致時に error_logs に記録する."""
    engine = MagicMock()
    conn = MagicMock()
    engine.connect.return_value.__enter__.return_value = conn
    engine.connect.return_value.__exit__.return_value = None

    mismatch_row = ("202201010101", "2022-01-01", "2022-01-02", 1)
    conn.execute.return_value.fetchall.side_effect = [[mismatch_row], []]

    with patch("jvstable.orchestration.audit.log_etl_error") as mock_log:
        check_integrity(engine)

    mock_log.assert_called_once()
    call_kwargs = mock_log.call_args.kwargs
    assert call_kwargs["process_name"] == "check_integrity"
    assert call_kwargs["error_type"] == "RaceDateMismatch"
    assert call_kwargs["severity_level"] == "ERROR"
    assert call_kwargs["source_table"] == "race_entries"
    assert "202201010101" in call_kwargs["error_data"]["race_ids"]


def test_check_integrity_logs_duplicates_to_error_logs() -> None:
    """重複時に error_logs に記録する."""
    engine = MagicMock()
    conn = MagicMock()
    engine.connect.return_value.__enter__.return_value = conn
    engine.connect.return_value.__exit__.return_value = None

    dup_row = ("202201010101", 3, "2022-01-01", 2)
    conn.execute.return_value.fetchall.side_effect = [[], [dup_row]]

    with patch("jvstable.orchestration.audit.log_etl_error") as mock_log:
        check_integrity(engine)

    mock_log.assert_called_once()
    call_kwargs = mock_log.call_args.kwargs
    assert call_kwargs["process_name"] == "check_integrity"
    assert call_kwargs["error_type"] == "DuplicateRaceEntry"
    assert call_kwargs["severity_level"] == "ERROR"
    assert "202201010101/3" in call_kwargs["error_data"]["duplicates"]


def test_check_integrity_no_error_logs_when_ok() -> None:
    """不整合なしの場合は error_logs に記録しない."""
    engine = MagicMock()
    conn = MagicMock()
    engine.connect.return_value.__enter__.return_value = conn
    engine.connect.return_value.__exit__.return_value = None

    conn.execute.return_value.fetchall.side_effect = [[], []]

    with patch("jvstable.orchestration.audit.log_etl_error") as mock_log:
        check_integrity(engine)

    mock_log.assert_not_called()


def test_check_integrity_logs_both_errors() -> None:
    """不一致と重複の両方で error_logs に 2 回記録する."""
    engine = MagicMock()
    conn = MagicMock()
    engine.connect.return_value.__enter__.return_value = conn
    engine.connect.return_value.__exit__.return_value = None

    mismatch_row = ("R1", "2022-01-01", "2022-01-02", 1)
    dup_row = ("R2", 5, "2022-01-01", 3)
    conn.execute.return_value.fetchall.side_effect = [[mismatch_row], [dup_row]]

    with patch("jvstable.orchestration.audit.log_etl_error") as mock_log:
        check_integrity(engine)

    assert mock_log.call_count == 2
    error_types = {c.kwargs["error_type"] for c in mock_log.call_args_list}
    assert error_types == {"RaceDateMismatch", "DuplicateRaceEntry"}


# --- 期間別件数サマリ ---


def test_check_integrity_with_count_summary() -> None:
    """start_date / end_date 指定時に count_summary が返る."""
    engine = MagicMock()
    conn = MagicMock()
    engine.connect.return_value.__enter__.return_value = conn
    engine.connect.return_value.__exit__.return_value = None

    summary_row = ("2022-01-05", 12, 168)
    # mismatches: 0件, duplicates: 0件, summary: 1件
    conn.execute.return_value.fetchall.side_effect = [[], [], [summary_row]]

    result = check_integrity(
        engine,
        start_date=date(2022, 1, 1),
        end_date=date(2022, 1, 31),
    )
    assert result["all_ok"] is True
    assert result["count_summary"] is not None
    assert len(result["count_summary"]) == 1
    assert result["count_summary"][0]["date"] == "2022-01-05"
    assert result["count_summary"][0]["races_count"] == 12
    assert result["count_summary"][0]["entries_count"] == 168


def test_check_integrity_without_dates_skips_summary() -> None:
    """start_date / end_date 未指定時は count_summary が None."""
    engine = MagicMock()
    conn = MagicMock()
    engine.connect.return_value.__enter__.return_value = conn
    engine.connect.return_value.__exit__.return_value = None

    conn.execute.return_value.fetchall.side_effect = [[], []]

    result = check_integrity(engine)
    assert result["count_summary"] is None


def test_format_integrity_output_with_summary() -> None:
    """件数サマリありの出力フォーマット."""
    result = {
        "all_ok": True,
        "race_date_mismatches": [],
        "duplicate_entries": [],
        "count_summary": [
            {"date": "2022-01-05", "races_count": 12, "entries_count": 168},
            {"date": "2022-01-06", "races_count": 12, "entries_count": 162},
        ],
    }
    output = format_integrity_output(result)
    assert "期間別件数サマリ" in output
    assert "2022-01-05" in output
    assert "races=12" in output
    assert "entries=168" in output
    assert "2022-01-06" in output


def test_format_integrity_output_without_summary() -> None:
    """件数サマリなし（期間未指定）の出力フォーマット."""
    result = {
        "all_ok": True,
        "race_date_mismatches": [],
        "duplicate_entries": [],
        "count_summary": None,
    }
    output = format_integrity_output(result)
    assert "期間別件数サマリ" not in output


def test_format_integrity_output_empty_summary() -> None:
    """件数サマリが空リスト（該当期間にデータなし）の出力フォーマット."""
    result = {
        "all_ok": True,
        "race_date_mismatches": [],
        "duplicate_entries": [],
        "count_summary": [],
    }
    output = format_integrity_output(result)
    assert "期間別件数サマリ" in output
    assert "該当期間にレースデータなし" in output
