"""loaders/speed_report.py のユニットテスト.

apply_wh_body_weight, apply_we_weather, apply_av_exception,
apply_jc_jockey_change, apply_tc_start_time, apply_cc_course_change をテストする。
"""

from __future__ import annotations

from unittest.mock import MagicMock

from jvstable.loaders.speed_report import (
    apply_av_exception,
    apply_cc_course_change,
    apply_jc_jockey_change,
    apply_tc_start_time,
    apply_we_weather,
    apply_wh_body_weight,
)


# =============================================================================
# apply_wh_body_weight
# =============================================================================
class TestApplyWhBodyWeight:
    """apply_wh_body_weight のテスト."""

    def test_empty_rows(self) -> None:
        conn = MagicMock()
        assert apply_wh_body_weight(conn, []) == 0
        conn.execute.assert_not_called()

    def test_missing_race_id(self) -> None:
        conn = MagicMock()
        assert (
            apply_wh_body_weight(conn, [{"horse_number": 1, "race_date": "2025-06-15"}])
            == 0
        )

    def test_missing_race_date(self) -> None:
        conn = MagicMock()
        assert apply_wh_body_weight(conn, [{"race_id": "R1", "horse_number": 1}]) == 0

    def test_missing_horse_number(self) -> None:
        conn = MagicMock()
        assert (
            apply_wh_body_weight(conn, [{"race_id": "R1", "race_date": "2025-06-15"}])
            == 0
        )

    def test_body_weight_zero_becomes_none(self) -> None:
        """body_weight == 0 は None に変換."""
        conn = MagicMock()
        mock_result = MagicMock()
        mock_result.rowcount = 1
        conn.execute.return_value = mock_result
        row = {
            "race_id": "202506030811",
            "race_date": "2025-06-15",
            "horse_number": 1,
            "body_weight": 0,
            "weight_diff_sign": None,
            "weight_diff": None,
        }
        result = apply_wh_body_weight(conn, [row])
        assert result == 1
        params = conn.execute.call_args[0][1]
        assert params["body_weight"] is None

    def test_body_weight_999_becomes_none(self) -> None:
        """body_weight == 999 は None に変換."""
        conn = MagicMock()
        mock_result = MagicMock()
        mock_result.rowcount = 1
        conn.execute.return_value = mock_result
        row = {
            "race_id": "202506030811",
            "race_date": "2025-06-15",
            "horse_number": 1,
            "body_weight": 999,
            "weight_diff_sign": None,
            "weight_diff": None,
        }
        result = apply_wh_body_weight(conn, [row])
        assert result == 1
        params = conn.execute.call_args[0][1]
        assert params["body_weight"] is None

    def test_weight_diff_999_becomes_none(self) -> None:
        """weight_diff == 999 は None に変換."""
        conn = MagicMock()
        mock_result = MagicMock()
        mock_result.rowcount = 1
        conn.execute.return_value = mock_result
        row = {
            "race_id": "202506030811",
            "race_date": "2025-06-15",
            "horse_number": 1,
            "body_weight": 480,
            "weight_diff_sign": "+",
            "weight_diff": 999,
        }
        result = apply_wh_body_weight(conn, [row])
        assert result == 1
        params = conn.execute.call_args[0][1]
        assert params["weight_diff"] is None

    def test_valid_body_weight(self) -> None:
        conn = MagicMock()
        mock_result = MagicMock()
        mock_result.rowcount = 1
        conn.execute.return_value = mock_result
        row = {
            "race_id": "202506030811",
            "race_date": "2025-06-15",
            "horse_number": 5,
            "body_weight": 480,
            "weight_diff_sign": "+",
            "weight_diff": 4,
        }
        result = apply_wh_body_weight(conn, [row])
        assert result == 1
        params = conn.execute.call_args[0][1]
        assert params["body_weight"] == 480
        assert params["weight_diff"] == 4

    def test_multiple_rows(self) -> None:
        conn = MagicMock()
        mock_result = MagicMock()
        mock_result.rowcount = 1
        conn.execute.return_value = mock_result
        rows = [
            {
                "race_id": "R1",
                "race_date": "2025-06-15",
                "horse_number": 1,
                "body_weight": 480,
                "weight_diff_sign": None,
                "weight_diff": None,
            },
            {
                "race_id": "R1",
                "race_date": "2025-06-15",
                "horse_number": 2,
                "body_weight": 460,
                "weight_diff_sign": None,
                "weight_diff": None,
            },
        ]
        result = apply_wh_body_weight(conn, rows)
        assert result == 2
        assert conn.execute.call_count == 2


# =============================================================================
# apply_we_weather
# =============================================================================
class TestApplyWeWeather:
    """apply_we_weather のテスト."""

    def test_no_prefix(self) -> None:
        conn = MagicMock()
        assert apply_we_weather(conn, {}) == 0

    def test_valid(self) -> None:
        conn = MagicMock()
        mock_result = MagicMock()
        mock_result.rowcount = 12
        conn.execute.return_value = mock_result
        record = {
            "race_id_prefix": "2025060308",
            "weather_cd": "1",
            "track_condition_cd": "1",
            "track_moisture": "2",
            "weather_cd_before": "2",
            "track_condition_cd_before": "2",
            "track_moisture_before": "3",
        }
        result = apply_we_weather(conn, record)
        assert result == 12
        conn.execute.assert_called_once()
        params = conn.execute.call_args[0][1]
        assert params["prefix_pattern"] == "2025060308%"


# =============================================================================
# apply_av_exception
# =============================================================================
class TestApplyAvException:
    """apply_av_exception のテスト."""

    def test_missing_race_id(self) -> None:
        conn = MagicMock()
        assert (
            apply_av_exception(conn, {"race_date": "2025-06-15", "horse_number": 1})
            == 0
        )

    def test_missing_race_date(self) -> None:
        conn = MagicMock()
        assert apply_av_exception(conn, {"race_id": "R1", "horse_number": 1}) == 0

    def test_missing_horse_number(self) -> None:
        conn = MagicMock()
        assert (
            apply_av_exception(conn, {"race_id": "R1", "race_date": "2025-06-15"}) == 0
        )

    def test_default_exception_cd(self) -> None:
        """exception_cd がない場合デフォルト '1'."""
        conn = MagicMock()
        mock_result = MagicMock()
        mock_result.rowcount = 1
        conn.execute.return_value = mock_result
        record = {
            "race_id": "202506030811",
            "race_date": "2025-06-15",
            "horse_number": 5,
        }
        result = apply_av_exception(conn, record)
        assert result == 1
        params = conn.execute.call_args[0][1]
        assert params["exception_cd"] == "1"

    def test_valid(self) -> None:
        conn = MagicMock()
        mock_result = MagicMock()
        mock_result.rowcount = 1
        conn.execute.return_value = mock_result
        record = {
            "race_id": "202506030811",
            "race_date": "2025-06-15",
            "horse_number": 5,
            "exception_cd": "3",
        }
        result = apply_av_exception(conn, record)
        assert result == 1


# =============================================================================
# apply_jc_jockey_change
# =============================================================================
class TestApplyJcJockeyChange:
    """apply_jc_jockey_change のテスト."""

    def test_missing_race_id(self) -> None:
        conn = MagicMock()
        assert (
            apply_jc_jockey_change(conn, {"race_date": "2025-06-15", "horse_number": 1})
            == 0
        )

    def test_missing_horse_number(self) -> None:
        conn = MagicMock()
        assert (
            apply_jc_jockey_change(conn, {"race_id": "R1", "race_date": "2025-06-15"})
            == 0
        )

    def test_valid(self) -> None:
        conn = MagicMock()
        mock_result = MagicMock()
        mock_result.rowcount = 1
        conn.execute.return_value = mock_result
        record = {
            "race_id": "202506030811",
            "race_date": "2025-06-15",
            "horse_number": 3,
            "jockey_cd": "00123",
            "jockey_name": "テスト騎手",
            "apprentice_cd": "0",
            "jockey_cd_before": "00456",
            "jockey_name_before": "前騎手",
            "apprentice_cd_before": "0",
        }
        result = apply_jc_jockey_change(conn, record)
        assert result == 1
        params = conn.execute.call_args[0][1]
        assert params["jockey_cd"] == "00123"
        assert params["jockey_cd_before"] == "00456"


# =============================================================================
# apply_tc_start_time
# =============================================================================
class TestApplyTcStartTime:
    """apply_tc_start_time のテスト."""

    def test_no_race_id(self) -> None:
        conn = MagicMock()
        assert apply_tc_start_time(conn, {}) == 0

    def test_valid(self) -> None:
        conn = MagicMock()
        mock_result = MagicMock()
        mock_result.rowcount = 1
        conn.execute.return_value = mock_result
        record = {
            "race_id": "202506030811",
            "start_time": "1430",
            "start_time_before": "1400",
        }
        result = apply_tc_start_time(conn, record)
        assert result == 1
        params = conn.execute.call_args[0][1]
        assert params["start_time"] == "1430"
        assert params["start_time_before"] == "1400"


# =============================================================================
# apply_cc_course_change
# =============================================================================
class TestApplyCcCourseChange:
    """apply_cc_course_change のテスト."""

    def test_no_race_id(self) -> None:
        conn = MagicMock()
        assert apply_cc_course_change(conn, {}) == 0

    def test_valid(self) -> None:
        conn = MagicMock()
        mock_result = MagicMock()
        mock_result.rowcount = 1
        conn.execute.return_value = mock_result
        record = {
            "race_id": "202506030811",
            "distance": 2000,
            "track_cd": "10",
            "distance_before": 1800,
            "track_cd_before": "11",
        }
        result = apply_cc_course_change(conn, record)
        assert result == 1
        params = conn.execute.call_args[0][1]
        assert params["distance"] == 2000
        assert params["track_cd"] == "10"
        assert params["distance_before"] == 1800
