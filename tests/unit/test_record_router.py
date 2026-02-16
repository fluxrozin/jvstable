"""orchestration.record_router の単体テスト.

should_skip_raw(), should_skip_parsed(), route_record() のテストを行う。
"""

from __future__ import annotations

from unittest.mock import MagicMock
from pytest_mock import MockerFixture

from jvstable.orchestration.record_router import (
    route_record,
    should_skip_parsed,
    should_skip_raw,
)


# ------------------------------------------------------------------
# should_skip_raw
# ------------------------------------------------------------------


class TestShouldSkipRaw:
    """should_skip_raw() のテスト."""

    def test_races_phase_skips_odds(self) -> None:
        for spec in ("O1", "O2", "O3", "O4", "O5", "O6"):
            assert should_skip_raw(spec, "races", None, None) is True

    def test_races_phase_skips_hr_h1_h6_wf(self) -> None:
        for spec in ("HR", "H1", "H6", "WF"):
            assert should_skip_raw(spec, "races", None, None) is True

    def test_races_phase_keeps_ra(self) -> None:
        assert should_skip_raw("RA", "races", None, None) is False

    def test_races_phase_keeps_se(self) -> None:
        assert should_skip_raw("SE", "races", None, None) is False

    def test_odds_phase_skips_base(self) -> None:
        for spec in ("O5", "O6", "BR", "BN", "KS", "CH", "UM"):
            assert (
                should_skip_raw(spec, "odds", option=2, current_dataspec=None) is True
            )

    def test_odds_phase_option_not_2_skips_h6(self) -> None:
        assert should_skip_raw("H6", "odds", option=1, current_dataspec=None) is True

    def test_odds_phase_option_2_keeps_h6(self) -> None:
        assert should_skip_raw("H6", "odds", option=2, current_dataspec=None) is False

    def test_odds_phase_keeps_o1(self) -> None:
        assert should_skip_raw("O1", "odds", option=2, current_dataspec=None) is False

    def test_masters_diff_skips_br_um(self) -> None:
        assert should_skip_raw("BR", "masters", None, "DIFF") is True
        assert should_skip_raw("UM", "masters", None, "DIFF") is True

    def test_masters_difn_keeps_br_um(self) -> None:
        assert should_skip_raw("BR", "masters", None, "DIFN") is False
        assert should_skip_raw("UM", "masters", None, "DIFN") is False

    def test_unknown_phase_returns_false(self) -> None:
        assert should_skip_raw("RA", "unknown", None, None) is False

    def test_stats_phase_returns_false(self) -> None:
        assert should_skip_raw("CK", "stats", None, None) is False


# ------------------------------------------------------------------
# should_skip_parsed
# ------------------------------------------------------------------


class TestShouldSkipParsed:
    """should_skip_parsed() のテスト."""

    def test_races_phase_skips_odds(self) -> None:
        assert should_skip_parsed("O1", "races", None, None) is True

    def test_odds_phase_skips_base_specs(self) -> None:
        assert should_skip_parsed("BR", "odds", None, None) is True
        assert should_skip_parsed("UM", "odds", None, None) is True

    def test_races_phase_race_dataspec_skips_cs_hc_wc(self) -> None:
        assert should_skip_parsed("CS", "races", None, "RACE") is True
        assert should_skip_parsed("HC", "races", None, "RACE") is True
        assert should_skip_parsed("WC", "races", None, "RACE") is True

    def test_races_phase_non_race_dataspec_keeps_cs(self) -> None:
        assert should_skip_parsed("CS", "races", None, "COMM") is False

    def test_masters_phase_accepts_only_known_specs(self) -> None:
        assert should_skip_parsed("UM", "masters", None, "DIFN") is False
        assert should_skip_parsed("KS", "masters", None, None) is False
        assert should_skip_parsed("RA", "masters", None, None) is True
        assert should_skip_parsed("SE", "masters", None, None) is True

    def test_masters_diff_skips_br_um(self) -> None:
        assert should_skip_parsed("BR", "masters", None, "DIFF") is True
        assert should_skip_parsed("UM", "masters", None, "DIFF") is True

    def test_masters_difn_keeps_br_um(self) -> None:
        assert should_skip_parsed("BR", "masters", None, "DIFN") is False
        assert should_skip_parsed("UM", "masters", None, "DIFN") is False


# ------------------------------------------------------------------
# route_record
# ------------------------------------------------------------------


_HANDLERS = "jvstable.orchestration.phases._handlers"


class TestRouteRecord:
    """route_record() のテスト."""

    def _make_ctx(self, phase: str) -> MagicMock:
        ctx = MagicMock()
        ctx.phase = phase
        return ctx

    def test_pedigree_hn_dispatches(self, mocker: MockerFixture) -> None:
        mock_handler = mocker.patch(f"{_HANDLERS}.handle_breeding_record")
        ctx = self._make_ctx("pedigree")
        route_record(ctx, "HN", {"data": 1})
        mock_handler.assert_called_once_with(ctx, "HN", {"data": 1})

    def test_pedigree_non_hn_skips(self, mocker: MockerFixture) -> None:
        mock_handler = mocker.patch(f"{_HANDLERS}.handle_breeding_record")
        ctx = self._make_ctx("pedigree")
        route_record(ctx, "UM", {"data": 1})
        mock_handler.assert_not_called()

    def test_stats_ck_dispatches(self, mocker: MockerFixture) -> None:
        mock_handler = mocker.patch(f"{_HANDLERS}.handle_stats_record")
        ctx = self._make_ctx("stats")
        route_record(ctx, "CK", {"data": 1})
        mock_handler.assert_called_once_with(ctx, "CK", {"data": 1})

    def test_stats_non_ck_skips(self, mocker: MockerFixture) -> None:
        mock_handler = mocker.patch(f"{_HANDLERS}.handle_stats_record")
        ctx = self._make_ctx("stats")
        route_record(ctx, "RA", {"data": 1})
        mock_handler.assert_not_called()

    def test_master_specs_dispatched(self, mocker: MockerFixture) -> None:
        mock_handler = mocker.patch(f"{_HANDLERS}.handle_master_record")
        ctx = self._make_ctx("races")
        for spec in ("BR", "BN", "KS", "CH", "UM", "RC"):
            route_record(ctx, spec, {"data": 1})
        assert mock_handler.call_count == 6

    def test_cs_dispatched(self, mocker: MockerFixture) -> None:
        mock_handler = mocker.patch(f"{_HANDLERS}.handle_courses_record")
        ctx = self._make_ctx("races")
        route_record(ctx, "CS", {"data": 1})
        mock_handler.assert_called_once()

    def test_hc_wc_dispatched(self, mocker: MockerFixture) -> None:
        mock_handler = mocker.patch(f"{_HANDLERS}.handle_training_record")
        ctx = self._make_ctx("races")
        route_record(ctx, "HC", {"data": 1})
        route_record(ctx, "WC", {"data": 1})
        assert mock_handler.call_count == 2

    def test_dm_tm_dispatched(self, mocker: MockerFixture) -> None:
        mock_handler = mocker.patch(f"{_HANDLERS}.handle_mining_record")
        ctx = self._make_ctx("races")
        route_record(ctx, "DM", {"data": 1})
        route_record(ctx, "TM", {"data": 1})
        assert mock_handler.call_count == 2

    def test_odds_specs_dispatched(self, mocker: MockerFixture) -> None:
        mock_handler = mocker.patch(f"{_HANDLERS}.handle_odds_record")
        ctx = self._make_ctx("races")
        for spec in ("O1", "O2", "O3", "O4", "HR", "H1", "H6"):
            route_record(ctx, spec, {"data": 1})
        assert mock_handler.call_count == 7

    def test_ra_se_dispatched_with_raw_data(self, mocker: MockerFixture) -> None:
        mock_handler = mocker.patch(f"{_HANDLERS}.handle_race_record")
        ctx = self._make_ctx("races")
        route_record(ctx, "RA", {"data": 1}, raw_data=b"raw")
        mock_handler.assert_called_once_with(ctx, "RA", {"data": 1}, b"raw")

    def test_ra_no_raw_data_uses_empty_bytes(self, mocker: MockerFixture) -> None:
        mock_handler = mocker.patch(f"{_HANDLERS}.handle_race_record")
        ctx = self._make_ctx("races")
        route_record(ctx, "SE", {"data": 1})
        mock_handler.assert_called_once_with(ctx, "SE", {"data": 1}, b"")

    def test_jg_dispatched(self, mocker: MockerFixture) -> None:
        mock_handler = mocker.patch(f"{_HANDLERS}.handle_jg_record")
        ctx = self._make_ctx("races")
        route_record(ctx, "JG", {"data": 1})
        mock_handler.assert_called_once()

    def test_ys_dispatched(self, mocker: MockerFixture) -> None:
        mock_handler = mocker.patch(f"{_HANDLERS}.handle_schedule_record")
        ctx = self._make_ctx("races")
        route_record(ctx, "YS", {"data": 1})
        mock_handler.assert_called_once()
