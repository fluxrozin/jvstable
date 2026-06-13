"""orchestration.audit モジュール（整合性チェック）の単体テスト."""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock

from pytest_mock import MockerFixture

from jvstable.orchestration.audit import (
    _check_duplicate_entries,
    _check_odds_race_date_mismatches,
    _check_orphaned_records,
    _check_post_data_missing,
    _check_race_date_mismatches,
    _check_race_entry_stats_missing,
    _check_race_entry_stats_pit_jra,
    _check_races_without_entries,
    _check_redundant_field_mismatches,
    _check_stale_data_division,
    _check_state_conflicts,
    check_integrity,
    format_integrity_output,
)

# ---------------------------------------------------------------------------
# ヘルパー: check_integrity のモック
# ---------------------------------------------------------------------------

_PATCH_BASE = "jvstable.orchestration.audit"


def _mock_engine() -> MagicMock:
    """テスト用の Engine モックを返す."""
    engine = MagicMock()
    conn = MagicMock()
    engine.connect.return_value.__enter__ = MagicMock(return_value=conn)
    engine.connect.return_value.__exit__ = MagicMock(return_value=None)
    return engine


def _run_with_overrides(
    mocker: MockerFixture,
    overrides: dict[str, list] | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
) -> dict:
    """_safe_run をモックし、overrides で指定した結果を返す.

    _ERROR_CHECKS / _WARNING_CHECKS のタプルが関数オブジェクトへの直接参照を
    保持しているため、関数名でパッチしても効かない。代わりに _safe_run を差し替え、
    呼ばれた関数の __name__ から key を引いて overrides の値を返す。
    """
    overrides = overrides or {}

    def mock_safe_run(fn: object, conn: object) -> list:
        fn_name = getattr(fn, "__name__", "")
        key = fn_name.replace("_check_", "")
        return overrides.get(key, [])

    mocker.patch(f"{_PATCH_BASE}._safe_run", side_effect=mock_safe_run)
    mocker.patch(f"{_PATCH_BASE}.upsert_etl_error")
    mocker.patch(f"{_PATCH_BASE}._resolve_if_exists")
    engine = _mock_engine()
    # count_summary 用のモック
    conn = engine.connect.return_value.__enter__.return_value
    if start_date and end_date:
        conn.execute.return_value.fetchall.return_value = []
    return check_integrity(engine, start_date=start_date, end_date=end_date)


# ---------------------------------------------------------------------------
# check_integrity: 統合テスト（後方互換）
# ---------------------------------------------------------------------------


class TestCheckIntegrityBackwardCompat:
    """check_integrity の後方互換キー（race_date_mismatches, duplicate_entries）のテスト."""

    def test_all_ok(self, mocker: MockerFixture) -> None:
        """不整合がない場合 all_ok=True を返す."""
        result = _run_with_overrides(mocker)
        assert result["all_ok"] is True
        assert result["race_date_mismatches"] == []
        assert result["duplicate_entries"] == []
        assert result["count_summary"] is None

    def test_race_date_mismatch(self, mocker: MockerFixture) -> None:
        """race_date 不一致があると all_ok=False になる."""
        mismatch = {
            "race_id": "R1",
            "entries_date": "2022-01-01",
            "races_date": "2022-01-02",
            "count": 1,
        }
        result = _run_with_overrides(mocker, {"race_date_mismatches": [mismatch]})
        assert result["all_ok"] is False
        assert len(result["race_date_mismatches"]) == 1
        assert result["race_date_mismatches"][0]["race_id"] == "R1"

    def test_duplicate_entries(self, mocker: MockerFixture) -> None:
        """重複があると all_ok=False になる."""
        dup = {
            "race_id": "R2",
            "horse_number": 3,
            "race_date": "2022-01-01",
            "count": 2,
        }
        result = _run_with_overrides(mocker, {"duplicate_entries": [dup]})
        assert result["all_ok"] is False
        assert len(result["duplicate_entries"]) == 1
        assert result["duplicate_entries"][0]["horse_number"] == 3

    def test_count_summary_with_dates(self, mocker: MockerFixture) -> None:
        """start_date / end_date 指定時に count_summary が返る."""
        result = _run_with_overrides(
            mocker, start_date=date(2022, 1, 1), end_date=date(2022, 1, 31)
        )
        assert result["all_ok"] is True
        assert result["count_summary"] is not None

    def test_count_summary_none_without_dates(self, mocker: MockerFixture) -> None:
        """日付未指定時は count_summary=None."""
        result = _run_with_overrides(mocker)
        assert result["count_summary"] is None


class TestCheckIntegrityLevels:
    """エラー/警告レベルの区分テスト."""

    def test_warnings_dont_affect_all_ok(self, mocker: MockerFixture) -> None:
        """警告レベルの不整合は all_ok に影響しない."""
        warning_item = {
            "race_id": "R1",
            "race_date": "2022-01-01",
            "race_name": "テスト",
        }
        result = _run_with_overrides(mocker, {"races_without_entries": [warning_item]})
        assert result["all_ok"] is True
        assert result["has_warnings"] is True

    def test_errors_affect_all_ok(self, mocker: MockerFixture) -> None:
        """エラーレベルの不整合は all_ok=False にする."""
        error_item = {
            "race_id": "R1",
            "race_date": "2022-01-01",
            "entry_count": 5,
            "course_cd": True,
            "track_cd": False,
            "distance": False,
            "track_condition_cd": False,
        }
        result = _run_with_overrides(
            mocker, {"redundant_field_mismatches": [error_item]}
        )
        assert result["all_ok"] is False

    def test_checks_list_has_all_items(self, mocker: MockerFixture) -> None:
        """checks リストに全チェック（12項目）が含まれる."""
        result = _run_with_overrides(mocker)
        assert len(result["checks"]) == 12
        keys = {c["key"] for c in result["checks"]}
        assert "race_date_mismatches" in keys
        assert "duplicate_entries" in keys
        assert "redundant_field_mismatches" in keys
        assert "odds_race_date_mismatches" in keys
        assert "race_entry_stats_missing" in keys
        assert "race_entry_stats_pit_jra" in keys
        assert "races_without_entries" in keys
        assert "post_data_missing" in keys
        assert "stale_data_division" in keys
        assert "state_conflicts" in keys
        assert "orphaned_records" in keys
        assert "unlinked_postponed" in keys


# ---------------------------------------------------------------------------
# 個別チェック関数のテスト
# ---------------------------------------------------------------------------


class TestCheckRaceDateMismatches:
    """_check_race_date_mismatches のテスト."""

    def test_returns_empty_when_no_mismatch(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = []
        assert _check_race_date_mismatches(conn) == []

    def test_returns_mismatches(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [
            ("R1", "2022-01-01", "2022-01-02", 3),
        ]
        result = _check_race_date_mismatches(conn)
        assert len(result) == 1
        assert result[0]["race_id"] == "R1"
        assert result[0]["entries_date"] == "2022-01-01"
        assert result[0]["races_date"] == "2022-01-02"
        assert result[0]["count"] == 3


class TestCheckDuplicateEntries:
    """_check_duplicate_entries のテスト."""

    def test_returns_empty_when_no_duplicates(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = []
        assert _check_duplicate_entries(conn) == []

    def test_returns_duplicates(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [
            ("R1", 5, None, "2022-01-01", 2),
        ]
        result = _check_duplicate_entries(conn)
        assert len(result) == 1
        assert result[0]["horse_number"] == 5
        assert result[0]["horse_cd"] is None
        assert result[0]["race_date"] == "2022-01-01"
        assert result[0]["count"] == 2

    def test_returns_tentative_duplicates_grouped_by_horse_cd(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [
            ("R2", None, "H000000001", "2022-01-02", 3),
        ]
        result = _check_duplicate_entries(conn)
        assert len(result) == 1
        assert result[0]["horse_number"] is None
        assert result[0]["horse_cd"] == "H000000001"
        assert result[0]["race_date"] == "2022-01-02"
        assert result[0]["count"] == 3


class TestCheckRedundantFieldMismatches:
    """_check_redundant_field_mismatches のテスト."""

    def test_returns_empty_when_synced(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = []
        assert _check_redundant_field_mismatches(conn) == []

    def test_returns_mismatches_with_flags(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [
            ("R1", "2022-01-01", 10, True, False, True, False),
        ]
        result = _check_redundant_field_mismatches(conn)
        assert len(result) == 1
        assert result[0]["course_cd"] is True
        assert result[0]["track_cd"] is False
        assert result[0]["distance"] is True
        assert result[0]["track_condition_cd"] is False


class TestCheckOddsRaceDateMismatches:
    """_check_odds_race_date_mismatches のテスト."""

    def test_returns_empty_when_all_match(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = []
        assert _check_odds_race_date_mismatches(conn) == []

    def test_returns_mismatches_from_multiple_tables(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [
            ("odds", "R1", "2022-01-01", "2022-01-02", 5),
            ("payouts", "R1", "2022-01-01", "2022-01-02", 3),
        ]
        result = _check_odds_race_date_mismatches(conn)
        assert len(result) == 2
        assert result[0]["source"] == "odds"
        assert result[1]["source"] == "payouts"


class TestCheckRacesWithoutEntries:
    """_check_races_without_entries のテスト."""

    def test_returns_empty_when_all_have_entries(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = []
        assert _check_races_without_entries(conn) == []

    def test_returns_orphaned_races(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [
            ("R1", "2022-01-01", "テストレース"),
        ]
        result = _check_races_without_entries(conn)
        assert len(result) == 1
        assert result[0]["race_name"] == "テストレース"


class TestCheckPostDataMissing:
    """_check_post_data_missing のテスト."""

    def test_returns_empty_when_all_finalized(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = []
        assert _check_post_data_missing(conn) == []

    def test_returns_races_missing_results(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [
            ("R1", "2022-01-01", 16),
        ]
        result = _check_post_data_missing(conn)
        assert len(result) == 1
        assert result[0]["total_entries"] == 16


class TestCheckStaleDataDivision:
    """_check_stale_data_division のテスト."""

    def test_returns_empty_when_data_division_is_finalized(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = []
        assert _check_stale_data_division(conn) == []

    def test_returns_stale_rows(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [
            ("R1", "2022-01-01", "2", 16, 16, 0),
        ]
        result = _check_stale_data_division(conn)
        assert len(result) == 1
        assert result[0]["race_id"] == "R1"
        assert result[0]["race_data_division"] == "2"
        assert result[0]["entry_div2_count"] == 16
        assert result[0]["entry_div7_count"] == 0


class TestCheckStateConflicts:
    """_check_state_conflicts のテスト."""

    def test_returns_empty_when_consistent(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = []
        assert _check_state_conflicts(conn) == []

    def test_returns_conflicts(self) -> None:
        conn = MagicMock()
        # 取消なのに着順あり
        conn.execute.return_value.fetchall.return_value = [
            ("R1", 3, "2022-01-01", "1", 5, False),
        ]
        result = _check_state_conflicts(conn)
        assert len(result) == 1
        assert result[0]["exception_cd"] == "1"
        assert result[0]["post_final_position"] == 5


class TestCheckOrphanedRecords:
    """_check_orphaned_records のテスト."""

    def test_returns_empty_when_no_orphans(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = []
        assert _check_orphaned_records(conn) == []

    def test_returns_orphans(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [
            ("race_events", "R1", 10),
        ]
        result = _check_orphaned_records(conn)
        # race_events + race_entry_snapshots の両方をチェック
        # 同じモックを使うので両方から結果が返る
        assert len(result) == 2
        assert result[0]["source"] == "race_events"

    def test_skips_missing_table(self) -> None:
        """テーブルが存在しない場合はスキップする."""
        conn = MagicMock()
        conn.execute.side_effect = Exception("relation does not exist")
        result = _check_orphaned_records(conn)
        assert result == []


# ---------------------------------------------------------------------------
# error_logs への記録
# ---------------------------------------------------------------------------


class TestErrorLogging:
    """error_logs への記録テスト."""

    def test_logs_errors(self, mocker: MockerFixture) -> None:
        """エラーレベルの不整合が upsert_etl_error で記録される."""
        mismatch = {
            "race_id": "R1",
            "entries_date": "2022-01-01",
            "races_date": "2022-01-02",
            "count": 1,
        }
        from jvstable.orchestration.audit import _log_integrity_errors

        conn = MagicMock()
        checks = [
            {
                "key": "race_date_mismatches",
                "label": "テスト",
                "level": "error",
                "count": 1,
                "details": [mismatch],
            }
        ]
        mock_upsert = mocker.patch(f"{_PATCH_BASE}.upsert_etl_error")
        mocker.patch(f"{_PATCH_BASE}._resolve_if_exists")
        _log_integrity_errors(conn, checks)

        mock_upsert.assert_called_once()
        kwargs = mock_upsert.call_args.kwargs
        assert kwargs["error_type"] == "RaceDateMismatch"
        assert kwargs["severity_level"] == "ERROR"

    def test_logs_warnings(self, mocker: MockerFixture) -> None:
        """警告レベルの不整合が WARNING で記録される."""
        from jvstable.orchestration.audit import _log_integrity_errors

        conn = MagicMock()
        checks = [
            {
                "key": "races_without_entries",
                "label": "テスト",
                "level": "warning",
                "count": 1,
                "details": [{"race_id": "R1"}],
            }
        ]
        mock_upsert = mocker.patch(f"{_PATCH_BASE}.upsert_etl_error")
        mocker.patch(f"{_PATCH_BASE}._resolve_if_exists")
        _log_integrity_errors(conn, checks)

        kwargs = mock_upsert.call_args.kwargs
        assert kwargs["severity_level"] == "WARNING"
        assert kwargs["error_type"] == "RacesWithoutEntries"

    def test_no_logs_when_ok(self, mocker: MockerFixture) -> None:
        """不整合なしの場合は upsert_etl_error を呼ばず、自動解決を試みる."""
        from jvstable.orchestration.audit import _log_integrity_errors

        conn = MagicMock()
        checks = [
            {
                "key": "race_date_mismatches",
                "label": "テスト",
                "level": "error",
                "count": 0,
                "details": [],
            }
        ]
        mock_upsert = mocker.patch(f"{_PATCH_BASE}.upsert_etl_error")
        mock_resolve = mocker.patch(f"{_PATCH_BASE}._resolve_if_exists")
        _log_integrity_errors(conn, checks)

        mock_upsert.assert_not_called()
        mock_resolve.assert_called_once()


# ---------------------------------------------------------------------------
# 出力整形
# ---------------------------------------------------------------------------


class TestFormatIntegrityOutput:
    """format_integrity_output のテスト."""

    def test_all_ok_no_warnings(self) -> None:
        """全チェック OK の出力."""
        result = {
            "all_ok": True,
            "has_warnings": False,
            "checks": [
                {
                    "key": "race_date_mismatches",
                    "label": "テスト1",
                    "level": "error",
                    "count": 0,
                    "details": [],
                },
                {
                    "key": "races_without_entries",
                    "label": "テスト2",
                    "level": "warning",
                    "count": 0,
                    "details": [],
                },
            ],
            "count_summary": None,
        }
        output = format_integrity_output(result)
        assert "OK（不整合なし）" in output

    def test_errors_present(self) -> None:
        """エラーありの出力."""
        result = {
            "all_ok": False,
            "has_warnings": False,
            "checks": [
                {
                    "key": "race_date_mismatches",
                    "label": "race_date 不一致",
                    "level": "error",
                    "count": 1,
                    "details": [
                        {
                            "race_id": "R1",
                            "entries_date": "2022-01-01",
                            "races_date": "2022-01-02",
                            "count": 1,
                        }
                    ],
                },
            ],
            "count_summary": None,
        }
        output = format_integrity_output(result)
        assert "NG（エラーあり）" in output
        assert "R1" in output

    def test_warnings_only(self) -> None:
        """警告のみの出力."""
        result = {
            "all_ok": True,
            "has_warnings": True,
            "checks": [
                {
                    "key": "race_date_mismatches",
                    "label": "テスト",
                    "level": "error",
                    "count": 0,
                    "details": [],
                },
                {
                    "key": "races_without_entries",
                    "label": "出走馬 0 頭",
                    "level": "warning",
                    "count": 1,
                    "details": [
                        {
                            "race_id": "R1",
                            "race_date": "2022-01-01",
                            "race_name": "テストR",
                        }
                    ],
                },
            ],
            "count_summary": None,
        }
        output = format_integrity_output(result)
        assert "OK（エラーなし、警告あり）" in output
        assert "テストR" in output

    def test_with_count_summary(self) -> None:
        """件数サマリありの出力."""
        result = {
            "all_ok": True,
            "has_warnings": False,
            "checks": [],
            "count_summary": [
                {"date": "2022-01-05", "races_count": 12, "entries_count": 168},
            ],
        }
        output = format_integrity_output(result)
        assert "期間別件数サマリ" in output
        assert "2022-01-05" in output
        assert "races=12" in output

    def test_redundant_field_detail_format(self) -> None:
        """冗長フィールドの詳細行フォーマット."""
        result = {
            "all_ok": False,
            "has_warnings": False,
            "checks": [
                {
                    "key": "redundant_field_mismatches",
                    "label": "冗長フィールド",
                    "level": "error",
                    "count": 1,
                    "details": [
                        {
                            "race_id": "R1",
                            "race_date": "2022-01-01",
                            "entry_count": 10,
                            "course_cd": True,
                            "track_cd": False,
                            "distance": True,
                            "track_condition_cd": False,
                        }
                    ],
                },
            ],
            "count_summary": None,
        }
        output = format_integrity_output(result)
        assert "course_cd" in output
        assert "distance" in output

    def test_odds_race_date_detail_format(self) -> None:
        """odds race_date 不一致の詳細行フォーマット."""
        result = {
            "all_ok": False,
            "has_warnings": False,
            "checks": [
                {
                    "key": "odds_race_date_mismatches",
                    "label": "odds 不一致",
                    "level": "error",
                    "count": 1,
                    "details": [
                        {
                            "source": "odds",
                            "race_id": "R1",
                            "table_date": "2022-01-01",
                            "races_date": "2022-01-02",
                            "count": 5,
                        }
                    ],
                },
            ],
            "count_summary": None,
        }
        output = format_integrity_output(result)
        assert "[odds]" in output
        assert "R1" in output

    def test_state_conflicts_detail_format(self) -> None:
        """状態遷移矛盾の詳細行フォーマット."""
        result = {
            "all_ok": True,
            "has_warnings": True,
            "checks": [
                {
                    "key": "state_conflicts",
                    "label": "状態矛盾",
                    "level": "warning",
                    "count": 1,
                    "details": [
                        {
                            "race_id": "R1",
                            "horse_number": 3,
                            "race_date": "2022-01-01",
                            "exception_cd": "1",
                            "post_final_position": 5,
                            "is_cancelled": False,
                        }
                    ],
                },
            ],
            "count_summary": None,
        }
        output = format_integrity_output(result)
        assert "exception_cd=1" in output
        assert "post_final_position=5" in output

    def test_duplicate_entries_tentative_detail_format(self) -> None:
        """重複詳細: 馬番未確定時は horse_cd と horse_number=None を表示する."""
        result = {
            "all_ok": False,
            "has_warnings": False,
            "checks": [
                {
                    "key": "duplicate_entries",
                    "label": "race_entries の重複",
                    "level": "error",
                    "count": 1,
                    "details": [
                        {
                            "race_id": "R2",
                            "horse_number": None,
                            "horse_cd": "H000000001",
                            "race_date": "2022-01-02",
                            "count": 3,
                        }
                    ],
                },
            ],
            "count_summary": None,
        }
        output = format_integrity_output(result)
        assert "horse_cd=H000000001" in output
        assert "horse_number=None" in output


class TestRaceEntryStatsChecks:
    """race_entry_stats 欠落・PiT チェック."""

    def test_race_entry_stats_missing_maps_rows(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [
            ("202001010101", "2020100001", "2020-01-01"),
        ]
        details = _check_race_entry_stats_missing(conn)
        assert details == [
            {
                "race_id": "202001010101",
                "horse_cd": "2020100001",
                "race_date": "2020-01-01",
            }
        ]

    def test_race_entry_stats_pit_jra_maps_rows(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [
            (
                "1998104247",
                "2004-08-28",
                "200408280411",
                26,
                28,
                2,
                "gap_gt_1",
            ),
        ]
        details = _check_race_entry_stats_pit_jra(conn)
        assert details[0]["horse_cd"] == "1998104247"
        assert details[0]["violation_kind"] == "gap_gt_1"

    def test_pit_jra_detail_format(self) -> None:
        result = {
            "all_ok": False,
            "has_warnings": False,
            "checks": [
                {
                    "key": "race_entry_stats_pit_jra",
                    "label": "PiT",
                    "level": "error",
                    "count": 1,
                    "details": [
                        {
                            "horse_cd": "1998104247",
                            "race_date": "2004-08-28",
                            "race_id": "200408280411",
                            "prev_starts": 26,
                            "horse_total_starts": 28,
                            "delta": 2,
                            "violation_kind": "gap_gt_1",
                        }
                    ],
                },
            ],
            "count_summary": None,
        }
        output = format_integrity_output(result)
        assert "horse_cd=1998104247" in output
        assert "gap_gt_1" in output
