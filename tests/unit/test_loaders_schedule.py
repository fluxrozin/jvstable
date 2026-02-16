"""loaders/schedule.py のユニットテスト.

apply_ys_schedule, _apply_graded_races をテストする。
"""

from __future__ import annotations

from unittest.mock import MagicMock

from pytest_mock import MockerFixture

from jvstable.loaders.schedule import _apply_graded_races, apply_ys_schedule


# =============================================================================
# apply_ys_schedule
# =============================================================================
class TestApplyYsSchedule:
    """apply_ys_schedule の各分岐テスト."""

    def test_no_prefix(self) -> None:
        """prefix がない場合は 0."""
        conn = MagicMock()
        assert apply_ys_schedule(conn, {}) == 0
        conn.execute.assert_not_called()

    def test_data_division_9_cancel(self) -> None:
        """data_division='9' で開催中止フラグを反映する."""
        conn = MagicMock()
        # races 更新: 3行
        mock_result_races = MagicMock()
        mock_result_races.rowcount = 3
        # entries 更新: 15行
        mock_result_entries = MagicMock()
        mock_result_entries.rowcount = 15
        conn.execute.side_effect = [mock_result_races, mock_result_entries]

        result = apply_ys_schedule(
            conn,
            {
                "race_id_prefix": "2025060308",
                "data_division": "9",
            },
        )
        assert result == 3
        assert conn.execute.call_count == 2

    def test_data_division_9_no_match(self) -> None:
        """data_division='9' で一致なしの場合."""
        conn = MagicMock()
        mock_result = MagicMock()
        mock_result.rowcount = 0
        conn.execute.return_value = mock_result
        result = apply_ys_schedule(
            conn,
            {
                "race_id_prefix": "2025060308",
                "data_division": "9",
            },
        )
        assert result == 0
        assert conn.execute.call_count == 1  # entries 更新は呼ばれない

    def test_data_division_0_deletion(self) -> None:
        """data_division='0' で削除フラグを反映する."""
        conn = MagicMock()
        mock_result_races = MagicMock()
        mock_result_races.rowcount = 2
        mock_result_entries = MagicMock()
        mock_result_entries.rowcount = 10
        conn.execute.side_effect = [mock_result_races, mock_result_entries]
        result = apply_ys_schedule(
            conn,
            {
                "race_id_prefix": "2025060308",
                "data_division": "0",
            },
        )
        assert result == 2
        assert conn.execute.call_count == 2

    def test_data_division_0_no_match(self) -> None:
        """data_division='0' で一致なし."""
        conn = MagicMock()
        mock_result = MagicMock()
        mock_result.rowcount = 0
        conn.execute.return_value = mock_result
        result = apply_ys_schedule(
            conn,
            {
                "race_id_prefix": "2025060308",
                "data_division": "0",
            },
        )
        assert result == 0

    def test_normal_update_weekday(self, mocker: MockerFixture) -> None:
        """通常更新: weekday_cd を反映."""
        mock_sync = mocker.patch(
            "jvstable.loaders.schedule.sync_race_entries_redundant_by_prefix"
        )
        conn = MagicMock()
        mock_result = MagicMock()
        mock_result.rowcount = 12
        conn.execute.return_value = mock_result
        result = apply_ys_schedule(
            conn,
            {
                "race_id_prefix": "2025060308",
                "data_division": "1",
                "weekday_cd": "6",
            },
        )
        assert result == 12
        mock_sync.assert_called_once_with(conn, "2025060308")

    def test_normal_update_no_weekday(self, mocker: MockerFixture) -> None:
        """weekday_cd なしの場合は weekday 更新はスキップ."""
        mock_sync = mocker.patch(
            "jvstable.loaders.schedule.sync_race_entries_redundant_by_prefix"
        )
        conn = MagicMock()
        mock_result = MagicMock()
        mock_result.rowcount = 0
        conn.execute.return_value = mock_result
        result = apply_ys_schedule(
            conn,
            {
                "race_id_prefix": "2025060308",
                "data_division": "1",
            },
        )
        assert result == 0
        mock_sync.assert_called_once()

    def test_with_graded_races(self, mocker: MockerFixture) -> None:
        """重賞案内がある場合."""
        mocker.patch("jvstable.loaders.schedule.sync_race_entries_redundant_by_prefix")
        mock_graded = mocker.patch("jvstable.loaders.schedule._apply_graded_races")
        mock_graded.return_value = 2
        conn = MagicMock()
        mock_result = MagicMock()
        mock_result.rowcount = 12
        conn.execute.return_value = mock_result
        graded = [{"toku_num": "1234", "nkai": "50", "grade_cd": "A"}]
        result = apply_ys_schedule(
            conn,
            {
                "race_id_prefix": "2025060308",
                "data_division": "1",
                "weekday_cd": "6",
                "graded_races": graded,
            },
        )
        assert result == 14
        mock_graded.assert_called_once()


# =============================================================================
# _apply_graded_races
# =============================================================================
class TestApplyGradedRaces:
    """_apply_graded_races のテスト."""

    def test_empty_toku_num_skipped(self) -> None:
        conn = MagicMock()
        result = _apply_graded_races(conn, "2025060308", [{"toku_num": ""}])
        assert result == 0
        conn.execute.assert_not_called()

    def test_none_toku_num_skipped(self) -> None:
        conn = MagicMock()
        result = _apply_graded_races(conn, "2025060308", [{}])
        assert result == 0

    def test_valid_graded_race(self) -> None:
        conn = MagicMock()
        mock_result = MagicMock()
        mock_result.rowcount = 1
        conn.execute.return_value = mock_result
        result = _apply_graded_races(
            conn,
            "2025060308",
            [
                {
                    "toku_num": "1234",
                    "nkai": "50",
                    "grade_cd": "A",
                    "weight_class_cd": "1",
                    "qualification_cd": "010",
                },
            ],
        )
        assert result == 1
        conn.execute.assert_called_once()

    def test_multiple_graded_races(self) -> None:
        conn = MagicMock()
        mock_result = MagicMock()
        mock_result.rowcount = 1
        conn.execute.return_value = mock_result
        result = _apply_graded_races(
            conn,
            "2025060308",
            [
                {"toku_num": "1234", "nkai": "50"},
                {"toku_num": "5678", "nkai": "10"},
            ],
        )
        assert result == 2
        assert conn.execute.call_count == 2
