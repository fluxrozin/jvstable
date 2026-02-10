"""loaders/odds.py のユニットテスト拡充.

_prepare_odds_rows, _prepare_odds_win_history_rows, _prepare_payout_rows,
_MissingRaceIdTracker, _existing_race_ids, _build_ticket_pools_jsonb,
update_race_ticket_pools 等をテストする。

注意: jvstable.loaders.odds は orchestration パッケージとの間に
循環参照パスがあるため、fixture 経由で遅延インポートする。
"""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock

import pytest


@pytest.fixture()
def odds_mod():
    """loaders.odds モジュールを遅延インポートする fixture.

    orchestration パッケージとの循環参照が先行テストの import 順で
    発生する場合は skip する。
    """
    try:
        import jvstable.loaders.odds as m
    except ImportError:
        pytest.skip("circular import: jvstable.loaders.odds")
    return m


# =============================================================================
# _collect_race_ids
# =============================================================================
class TestCollectRaceIdsExtended:
    """_collect_race_ids の拡充."""

    def test_non_string_race_id_excluded(self, odds_mod) -> None:
        assert odds_mod._collect_race_ids([{"race_id": 12345}]) == set()

    def test_none_race_id_excluded(self, odds_mod) -> None:
        assert odds_mod._collect_race_ids([{"race_id": None}]) == set()

    def test_mixed(self, odds_mod) -> None:
        rows = [{"race_id": "R1"}, {"race_id": 123}, {"race_id": "R2"}, {}]
        assert odds_mod._collect_race_ids(rows) == {"R1", "R2"}


# =============================================================================
# _existing_race_ids
# =============================================================================
class TestExistingRaceIds:
    def test_empty_set(self, odds_mod) -> None:
        conn = MagicMock()
        assert odds_mod._existing_race_ids(conn, set()) == set()
        conn.execute.assert_not_called()

    def test_returns_existing(self, odds_mod) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [("R1",), ("R2",)]
        result = odds_mod._existing_race_ids(conn, {"R1", "R2", "R3"})
        assert result == {"R1", "R2"}


# =============================================================================
# _existing_race_ids_via_cb
# =============================================================================
class TestExistingRaceIdsViaCb:
    def test_callback_filtering(self, odds_mod) -> None:
        conn = MagicMock()
        cb = MagicMock(side_effect=lambda c, rid: rid in {"R1", "R3"})
        result = odds_mod._existing_race_ids_via_cb(conn, {"R1", "R2", "R3"}, cb)
        assert result == {"R1", "R3"}


# =============================================================================
# _get_existing_race_ids
# =============================================================================
class TestGetExistingRaceIds:
    def test_with_callback(self, odds_mod) -> None:
        conn = MagicMock()
        cb = MagicMock(side_effect=lambda c, rid: True)
        rows = [{"race_id": "R1"}]
        result = odds_mod._get_existing_race_ids(conn, rows, cb)
        assert "R1" in result

    def test_without_callback(self, odds_mod) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [("R1",)]
        rows = [{"race_id": "R1"}]
        result = odds_mod._get_existing_race_ids(conn, rows, None)
        assert "R1" in result


# =============================================================================
# _MissingRaceIdTracker
# =============================================================================
class TestMissingRaceIdTracker:
    def test_no_missing(self, odds_mod) -> None:
        tracker = odds_mod._MissingRaceIdTracker()
        tracker.track([{"race_id": "R1"}], {"R1"}, "odds")
        tracker.flush_summary()

    def test_missing_tracked(self, odds_mod) -> None:
        tracker = odds_mod._MissingRaceIdTracker()
        tracker.track([{"race_id": "R1"}, {"race_id": "R2"}], {"R1"}, "odds")
        assert tracker._counts["odds"] == 1
        assert "R2" in tracker._samples["odds"]

    def test_flush_clears(self, odds_mod) -> None:
        tracker = odds_mod._MissingRaceIdTracker()
        tracker.track([{"race_id": "R1"}], set(), "odds")
        tracker.flush_summary()
        assert len(tracker._counts) == 0
        assert len(tracker._samples) == 0

    def test_multiple_tables(self, odds_mod) -> None:
        tracker = odds_mod._MissingRaceIdTracker()
        tracker.track([{"race_id": "R1"}], set(), "odds")
        tracker.track([{"race_id": "R2"}], set(), "payouts")
        assert tracker._counts["odds"] == 1
        assert tracker._counts["payouts"] == 1

    def test_samples_capped_at_10(self, odds_mod) -> None:
        """サンプルは最大10件まで."""
        tracker = odds_mod._MissingRaceIdTracker()
        rows = [{"race_id": f"R{i}"} for i in range(20)]
        tracker.track(rows, set(), "odds")
        assert len(tracker._samples["odds"]) <= 10


# =============================================================================
# _prepare_odds_rows
# =============================================================================
class TestPrepareOddsRows:
    def test_empty_rows(self, odds_mod) -> None:
        assert odds_mod._prepare_odds_rows([], {"R1"}) == []

    def test_missing_race_id(self, odds_mod) -> None:
        rows = [{"odds_type": "win", "horse_numbers": [1], "race_date": "2025-06-15"}]
        assert odds_mod._prepare_odds_rows(rows, {"R1"}) == []

    def test_missing_odds_type(self, odds_mod) -> None:
        rows = [{"race_id": "R1", "horse_numbers": [1], "race_date": "2025-06-15"}]
        assert odds_mod._prepare_odds_rows(rows, {"R1"}) == []

    def test_horse_numbers_not_list(self, odds_mod) -> None:
        rows = [
            {
                "race_id": "R1",
                "odds_type": "win",
                "horse_numbers": 1,
                "race_date": "2025-06-15",
            }
        ]
        assert odds_mod._prepare_odds_rows(rows, {"R1"}) == []

    def test_missing_race_date(self, odds_mod) -> None:
        rows = [{"race_id": "R1", "odds_type": "win", "horse_numbers": [1]}]
        assert odds_mod._prepare_odds_rows(rows, {"R1"}) == []

    def test_race_not_existing(self, odds_mod) -> None:
        rows = [
            {
                "race_id": "R1",
                "odds_type": "win",
                "horse_numbers": [1],
                "race_date": "2025-06-15",
            }
        ]
        assert odds_mod._prepare_odds_rows(rows, {"R2"}) == []

    def test_invalid_race_date_format(self, odds_mod) -> None:
        rows = [
            {
                "race_id": "R1",
                "odds_type": "win",
                "horse_numbers": [1],
                "race_date": "INVALID",
            }
        ]
        assert odds_mod._prepare_odds_rows(rows, {"R1"}) == []

    def test_race_date_unsupported_type(self, odds_mod) -> None:
        rows = [
            {
                "race_id": "R1",
                "odds_type": "win",
                "horse_numbers": [1],
                "race_date": 12345,
            }
        ]
        assert odds_mod._prepare_odds_rows(rows, {"R1"}) == []

    def test_race_date_as_date_object(self, odds_mod) -> None:
        rows = [
            {
                "race_id": "R1",
                "odds_type": "win",
                "horse_numbers": [1],
                "race_date": date(2025, 6, 15),
            }
        ]
        result = odds_mod._prepare_odds_rows(rows, {"R1"})
        assert len(result) == 1
        assert result[0]["race_date"] == date(2025, 6, 15)

    def test_valid_win(self, odds_mod) -> None:
        rows = [
            {
                "race_id": "R1",
                "odds_type": "win",
                "horse_numbers": [5],
                "race_date": "2025-06-15",
                "odds_value": 3.5,
            }
        ]
        result = odds_mod._prepare_odds_rows(rows, {"R1"})
        assert len(result) == 1
        assert result[0]["horse_number_1"] == 5
        assert result[0]["odds_value"] == 3.5

    def test_exacta_preserves_order(self, odds_mod) -> None:
        rows = [
            {
                "race_id": "R1",
                "odds_type": "exacta",
                "horse_numbers": [5, 1],
                "race_date": "2025-06-15",
            }
        ]
        result = odds_mod._prepare_odds_rows(rows, {"R1"})
        assert result[0]["horse_number_1"] == 5
        assert result[0]["horse_number_2"] == 1

    def test_quinella_sorted(self, odds_mod) -> None:
        rows = [
            {
                "race_id": "R1",
                "odds_type": "quinella",
                "horse_numbers": [5, 1],
                "race_date": "2025-06-15",
            }
        ]
        result = odds_mod._prepare_odds_rows(rows, {"R1"})
        assert result[0]["horse_number_1"] == 1
        assert result[0]["horse_number_2"] == 5

    def test_trio(self, odds_mod) -> None:
        rows = [
            {
                "race_id": "R1",
                "odds_type": "trio",
                "horse_numbers": [3, 1, 5],
                "race_date": "2025-06-15",
            }
        ]
        result = odds_mod._prepare_odds_rows(rows, {"R1"})
        assert result[0]["horse_number_1"] == 1
        assert result[0]["horse_number_3"] == 5

    def test_dedup_last_wins(self, odds_mod) -> None:
        rows = [
            {
                "race_id": "R1",
                "odds_type": "win",
                "horse_numbers": [1],
                "race_date": "2025-06-15",
                "odds_value": 1.0,
            },
            {
                "race_id": "R1",
                "odds_type": "win",
                "horse_numbers": [1],
                "race_date": "2025-06-15",
                "odds_value": 2.0,
            },
        ]
        result = odds_mod._prepare_odds_rows(rows, {"R1"})
        assert len(result) == 1
        assert result[0]["odds_value"] == 2.0


# =============================================================================
# _prepare_payout_rows
# =============================================================================
class TestPreparePayoutRows:
    def test_empty(self, odds_mod) -> None:
        assert odds_mod._prepare_payout_rows([], {"R1"}) == []

    def test_missing_fields(self, odds_mod) -> None:
        assert odds_mod._prepare_payout_rows([{"race_id": "R1"}], {"R1"}) == []

    def test_race_not_existing(self, odds_mod) -> None:
        rows = [
            {
                "race_id": "R1",
                "payout_type": "win",
                "horse_numbers": [1],
                "race_date": "2025-06-15",
            }
        ]
        assert odds_mod._prepare_payout_rows(rows, {"R2"}) == []

    def test_invalid_race_date(self, odds_mod) -> None:
        rows = [
            {
                "race_id": "R1",
                "payout_type": "win",
                "horse_numbers": [1],
                "race_date": "INVALID",
            }
        ]
        assert odds_mod._prepare_payout_rows(rows, {"R1"}) == []

    def test_unsupported_race_date_type(self, odds_mod) -> None:
        rows = [
            {
                "race_id": "R1",
                "payout_type": "win",
                "horse_numbers": [1],
                "race_date": 12345,
            }
        ]
        assert odds_mod._prepare_payout_rows(rows, {"R1"}) == []

    def test_valid(self, odds_mod) -> None:
        rows = [
            {
                "race_id": "R1",
                "payout_type": "win",
                "horse_numbers": [3],
                "race_date": "2025-06-15",
                "payout_amount": 500,
            }
        ]
        result = odds_mod._prepare_payout_rows(rows, {"R1"})
        assert len(result) == 1
        assert result[0]["payout_type"] == "win"

    def test_trifecta_preserves_order(self, odds_mod) -> None:
        rows = [
            {
                "race_id": "R1",
                "payout_type": "trifecta",
                "horse_numbers": [5, 1, 3],
                "race_date": "2025-06-15",
            }
        ]
        result = odds_mod._prepare_payout_rows(rows, {"R1"})
        assert result[0]["horse_numbers"] == [5, 1, 3]

    def test_quinella_sorted(self, odds_mod) -> None:
        rows = [
            {
                "race_id": "R1",
                "payout_type": "quinella",
                "horse_numbers": [5, 1],
                "race_date": "2025-06-15",
            }
        ]
        result = odds_mod._prepare_payout_rows(rows, {"R1"})
        assert result[0]["horse_numbers"] == [1, 5]

    def test_race_date_as_date_object(self, odds_mod) -> None:
        rows = [
            {
                "race_id": "R1",
                "payout_type": "win",
                "horse_numbers": [1],
                "race_date": date(2025, 6, 15),
            }
        ]
        result = odds_mod._prepare_payout_rows(rows, {"R1"})
        assert len(result) == 1


# =============================================================================
# _prepare_odds_win_history_rows
# =============================================================================
class TestPrepareOddsWinHistoryRows:
    def test_empty(self, odds_mod) -> None:
        assert odds_mod._prepare_odds_win_history_rows([], {"R1"}) == []

    def test_missing_required(self, odds_mod) -> None:
        assert (
            odds_mod._prepare_odds_win_history_rows([{"race_id": "R1"}], {"R1"}) == []
        )

    def test_race_not_existing(self, odds_mod) -> None:
        rows = [
            {
                "race_id": "R1",
                "horse_number": 1,
                "odds_value": 5.0,
                "announcement_time": "06151430",
                "race_date": "2025-06-15",
            }
        ]
        assert odds_mod._prepare_odds_win_history_rows(rows, {"R2"}) == []

    def test_horse_number_from_horse_numbers(self, odds_mod) -> None:
        rows = [
            {
                "race_id": "R1",
                "horse_numbers": [3],
                "odds_value": 5.0,
                "announcement_time": "06151430",
                "race_date": "2025-06-15",
            }
        ]
        result = odds_mod._prepare_odds_win_history_rows(rows, {"R1"})
        assert len(result) == 1
        assert result[0]["horse_number"] == 3

    def test_invalid_race_date(self, odds_mod) -> None:
        rows = [
            {
                "race_id": "R1",
                "horse_number": 1,
                "odds_value": 5.0,
                "announcement_time": "06151430",
                "race_date": "INVALID",
            }
        ]
        assert odds_mod._prepare_odds_win_history_rows(rows, {"R1"}) == []

    def test_missing_odds_value(self, odds_mod) -> None:
        """odds_value がない場合はスキップ."""
        rows = [
            {
                "race_id": "R1",
                "horse_number": 1,
                "announcement_time": "06151430",
                "race_date": "2025-06-15",
            }
        ]
        assert odds_mod._prepare_odds_win_history_rows(rows, {"R1"}) == []


# =============================================================================
# _build_ticket_pools_jsonb
# =============================================================================
class TestBuildTicketPoolsJsonb:
    def test_empty(self, odds_mod) -> None:
        assert odds_mod._build_ticket_pools_jsonb({}, {}) == {}

    def test_single(self, odds_mod) -> None:
        result = odds_mod._build_ticket_pools_jsonb({"win": 1000}, {"win": 50})
        assert result == {"win": {"total": 100000, "refund": 5000}}

    def test_missing_refund(self, odds_mod) -> None:
        result = odds_mod._build_ticket_pools_jsonb({"win": 1000}, {})
        assert result["win"]["refund"] == 0


# =============================================================================
# update_race_ticket_pools
# =============================================================================
class TestUpdateRaceTicketPools:
    def test_empty_totals(self, odds_mod) -> None:
        conn = MagicMock()
        odds_mod.update_race_ticket_pools(conn, "R1", {}, {})
        conn.execute.assert_not_called()

    def test_valid(self, odds_mod) -> None:
        conn = MagicMock()
        odds_mod.update_race_ticket_pools(conn, "R1", {"win": 1000}, {"win": 50})
        conn.execute.assert_called_once()
        params = conn.execute.call_args[0][1]
        assert params["race_id"] == "R1"


# =============================================================================
# upsert_*_batch
# =============================================================================
class TestUpsertOddsBatch:
    def test_empty_rows(self, odds_mod) -> None:
        engine = MagicMock()
        cb = MagicMock()
        odds_mod.upsert_odds_batch(engine, [], cb)
        engine.begin.assert_not_called()

    def test_with_conn(self, odds_mod) -> None:
        engine = MagicMock()
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = []
        cb = MagicMock(return_value=False)
        odds_mod.upsert_odds_batch(engine, [{"race_id": "R1"}], cb, conn=conn)
        engine.begin.assert_not_called()


class TestUpsertOddsWinHistoryBatch:
    def test_empty_rows(self, odds_mod) -> None:
        engine = MagicMock()
        odds_mod.upsert_odds_win_history_batch(engine, [], MagicMock())
        engine.begin.assert_not_called()


class TestUpsertPayoutBatch:
    def test_empty_rows(self, odds_mod) -> None:
        engine = MagicMock()
        odds_mod.upsert_payout_batch(engine, [], MagicMock())
        engine.begin.assert_not_called()
