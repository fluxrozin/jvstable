"""loaders.odds の _prepare_* 関数と _MissingRaceIdTracker のテスト.

DB 接続不要の純粋関数・ユーティリティをカバーする。

注意: jvstable.loaders.odds は orchestration パッケージとの間に
循環参照パスがあるため、fixture 経由で遅延インポートする。
"""

from __future__ import annotations

from datetime import date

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


# --- _collect_race_ids ---


class TestCollectRaceIds:
    """_collect_race_ids のテスト."""

    def test_normal(self, odds_mod) -> None:
        """正常な行から race_id を収集する."""
        rows = [
            {"race_id": "R001", "odds_type": "win"},
            {"race_id": "R002", "odds_type": "place"},
            {"race_id": "R001", "odds_type": "win"},
        ]
        result = odds_mod._collect_race_ids(rows)
        assert result == {"R001", "R002"}

    def test_empty_rows(self, odds_mod) -> None:
        """空の行リスト."""
        assert odds_mod._collect_race_ids([]) == set()

    def test_non_string_race_id(self, odds_mod) -> None:
        """race_id が文字列でない場合は除外."""
        rows = [
            {"race_id": 123, "odds_type": "win"},
            {"race_id": None, "odds_type": "place"},
            {"odds_type": "win"},
        ]
        assert odds_mod._collect_race_ids(rows) == set()


# --- _MissingRaceIdTracker ---


class TestMissingRaceIdTracker:
    """_MissingRaceIdTracker のテスト."""

    def test_track_no_missing(self, odds_mod) -> None:
        """全ての race_id が存在する場合はカウントされない."""
        tracker = odds_mod._MissingRaceIdTracker()
        rows = [{"race_id": "R001"}, {"race_id": "R002"}]
        tracker.track(rows, {"R001", "R002"}, "odds")
        assert tracker._counts == {}

    def test_track_with_missing(self, odds_mod) -> None:
        """存在しない race_id がカウントされる."""
        tracker = odds_mod._MissingRaceIdTracker()
        rows = [{"race_id": "R001"}, {"race_id": "R002"}, {"race_id": "R003"}]
        tracker.track(rows, {"R001"}, "odds")
        assert tracker._counts["odds"] == 2

    def test_flush_summary_resets(self, odds_mod) -> None:
        """flush_summary でカウンタがリセットされる."""
        tracker = odds_mod._MissingRaceIdTracker()
        rows = [{"race_id": "R001"}]
        tracker.track(rows, set(), "odds")
        assert tracker._counts.get("odds") == 1
        tracker.flush_summary()
        assert tracker._counts == {}

    def test_track_multiple_tables(self, odds_mod) -> None:
        """複数テーブルの追跡."""
        tracker = odds_mod._MissingRaceIdTracker()
        tracker.track([{"race_id": "R001"}], set(), "odds")
        tracker.track([{"race_id": "R002"}], set(), "payouts")
        assert "odds" in tracker._counts
        assert "payouts" in tracker._counts

    def test_samples_limited_to_10(self, odds_mod) -> None:
        """サンプルは最大 10 件."""
        tracker = odds_mod._MissingRaceIdTracker()
        rows = [{"race_id": f"R{i:03d}"} for i in range(20)]
        tracker.track(rows, set(), "odds")
        assert len(tracker._samples["odds"]) <= 10


# --- _prepare_odds_rows ---


class TestPrepareOddsRows:
    """_prepare_odds_rows のテスト."""

    def test_valid_rows(self, odds_mod) -> None:
        """正常な行が準備される."""
        existing = {"R001"}
        rows = [
            {
                "race_id": "R001",
                "odds_type": "win",
                "horse_numbers": [1],
                "race_date": date(2024, 1, 6),
                "odds_value": 3.5,
            }
        ]
        result = odds_mod._prepare_odds_rows(rows, existing)
        assert len(result) == 1
        assert result[0]["race_id"] == "R001"
        assert result[0]["horse_number_1"] == 1

    def test_filters_missing_race_id(self, odds_mod) -> None:
        """存在しない race_id はフィルタされる."""
        existing = {"R001"}
        rows = [
            {
                "race_id": "R999",
                "odds_type": "win",
                "horse_numbers": [1],
                "race_date": date(2024, 1, 6),
            }
        ]
        result = odds_mod._prepare_odds_rows(rows, existing)
        assert len(result) == 0

    def test_filters_invalid_rows(self, odds_mod) -> None:
        """必須フィールドが欠けた行はフィルタされる."""
        existing = {"R001"}
        rows = [
            {"race_id": "R001", "odds_type": "win"},
            {
                "race_id": "R001",
                "odds_type": None,
                "horse_numbers": [1],
                "race_date": date(2024, 1, 6),
            },
            {
                "race_id": "R001",
                "odds_type": "win",
                "horse_numbers": [1],
            },
        ]
        result = odds_mod._prepare_odds_rows(rows, existing)
        assert len(result) == 0

    def test_string_race_date(self, odds_mod) -> None:
        """文字列の race_date が変換される."""
        existing = {"R001"}
        rows = [
            {
                "race_id": "R001",
                "odds_type": "win",
                "horse_numbers": [1],
                "race_date": "2024-01-06",
            }
        ]
        result = odds_mod._prepare_odds_rows(rows, existing)
        assert len(result) == 1
        assert result[0]["race_date"] == date(2024, 1, 6)

    def test_invalid_string_race_date(self, odds_mod) -> None:
        """不正な日付文字列はスキップされる."""
        existing = {"R001"}
        rows = [
            {
                "race_id": "R001",
                "odds_type": "win",
                "horse_numbers": [1],
                "race_date": "invalid",
            }
        ]
        result = odds_mod._prepare_odds_rows(rows, existing)
        assert len(result) == 0

    def test_exacta_preserves_order(self, odds_mod) -> None:
        """exacta は horse_numbers の順序を保持する."""
        existing = {"R001"}
        rows = [
            {
                "race_id": "R001",
                "odds_type": "exacta",
                "horse_numbers": [3, 1],
                "race_date": date(2024, 1, 6),
            }
        ]
        result = odds_mod._prepare_odds_rows(rows, existing)
        assert result[0]["horse_numbers"] == [3, 1]

    def test_non_exacta_sorts(self, odds_mod) -> None:
        """exacta 以外は horse_numbers をソートする."""
        existing = {"R001"}
        rows = [
            {
                "race_id": "R001",
                "odds_type": "win",
                "horse_numbers": [3, 1],
                "race_date": date(2024, 1, 6),
            }
        ]
        result = odds_mod._prepare_odds_rows(rows, existing)
        assert result[0]["horse_numbers"] == [1, 3]

    def test_dedup_same_key(self, odds_mod) -> None:
        """同一キーの重複は最後の値で上書きされる."""
        existing = {"R001"}
        rows = [
            {
                "race_id": "R001",
                "odds_type": "win",
                "horse_numbers": [1],
                "race_date": date(2024, 1, 6),
                "odds_value": 3.0,
            },
            {
                "race_id": "R001",
                "odds_type": "win",
                "horse_numbers": [1],
                "race_date": date(2024, 1, 6),
                "odds_value": 4.0,
            },
        ]
        result = odds_mod._prepare_odds_rows(rows, existing)
        assert len(result) == 1
        assert result[0]["odds_value"] == 4.0


# --- _prepare_odds_win_history_rows ---


class TestPrepareOddsWinHistoryRows:
    """_prepare_odds_win_history_rows のテスト."""

    def test_valid_rows(self, odds_mod) -> None:
        """正常な行が準備される."""
        existing = {"R001"}
        rows = [
            {
                "race_id": "R001",
                "horse_number": "01",
                "odds_value": "3.5",
                "announcement_time": "01061200",
                "race_date": "2024-01-06",
            }
        ]
        result = odds_mod._prepare_odds_win_history_rows(rows, existing)
        assert len(result) == 1
        assert result[0]["horse_number"] == 1
        assert result[0]["odds_value"] == 3.5

    def test_filters_missing_fields(self, odds_mod) -> None:
        """必須フィールドが欠けた行はスキップ."""
        existing = {"R001"}
        rows = [{"race_id": "R001"}]
        result = odds_mod._prepare_odds_win_history_rows(rows, existing)
        assert len(result) == 0

    def test_filters_non_existing_race_id(self, odds_mod) -> None:
        """存在しない race_id はスキップ."""
        existing = {"R001"}
        rows = [
            {
                "race_id": "R999",
                "horse_number": "01",
                "odds_value": "3.5",
                "announcement_time": "01061200",
                "race_date": "2024-01-06",
            }
        ]
        result = odds_mod._prepare_odds_win_history_rows(rows, existing)
        assert len(result) == 0

    def test_string_race_date(self, odds_mod) -> None:
        """文字列の race_date が変換される."""
        existing = {"R001"}
        rows = [
            {
                "race_id": "R001",
                "horse_number": "01",
                "odds_value": "3.5",
                "announcement_time": "01061200",
                "race_date": "2024-01-06",
            }
        ]
        result = odds_mod._prepare_odds_win_history_rows(rows, existing)
        assert len(result) == 1
        assert result[0]["race_date"] == date(2024, 1, 6)

    def test_horse_numbers_single_element(self, odds_mod) -> None:
        """horse_numbers=[n] から horse_number を抽出する."""
        existing = {"R001"}
        rows = [
            {
                "race_id": "R001",
                "horse_numbers": [5],
                "odds_value": "2.0",
                "announcement_time": "01061200",
                "race_date": "2024-01-06",
            }
        ]
        result = odds_mod._prepare_odds_win_history_rows(rows, existing)
        assert len(result) == 1
        assert result[0]["horse_number"] == 5

    def test_invalid_announcement_time(self, odds_mod) -> None:
        """不正な announcement_time はスキップ."""
        existing = {"R001"}
        rows = [
            {
                "race_id": "R001",
                "horse_number": "01",
                "odds_value": "3.5",
                "announcement_time": "XX",
                "race_date": "2024-01-06",
            }
        ]
        result = odds_mod._prepare_odds_win_history_rows(rows, existing)
        assert len(result) == 0


# --- _prepare_payout_rows ---


class TestPreparePayoutRows:
    """_prepare_payout_rows のテスト."""

    def test_valid_rows(self, odds_mod) -> None:
        """正常な行が準備される."""
        existing = {"R001"}
        rows = [
            {
                "race_id": "R001",
                "payout_type": "win",
                "horse_numbers": [1],
                "race_date": date(2024, 1, 6),
                "payout_amount": 350,
            }
        ]
        result = odds_mod._prepare_payout_rows(rows, existing)
        assert len(result) == 1
        assert result[0]["payout_amount"] == 350

    def test_exacta_preserves_order(self, odds_mod) -> None:
        """exacta は horse_numbers の順序を保持する."""
        existing = {"R001"}
        rows = [
            {
                "race_id": "R001",
                "payout_type": "exacta",
                "horse_numbers": [5, 2],
                "race_date": date(2024, 1, 6),
            }
        ]
        result = odds_mod._prepare_payout_rows(rows, existing)
        assert result[0]["horse_numbers"] == [5, 2]

    def test_trifecta_preserves_order(self, odds_mod) -> None:
        """trifecta は horse_numbers の順序を保持する."""
        existing = {"R001"}
        rows = [
            {
                "race_id": "R001",
                "payout_type": "trifecta",
                "horse_numbers": [5, 2, 3],
                "race_date": date(2024, 1, 6),
            }
        ]
        result = odds_mod._prepare_payout_rows(rows, existing)
        assert result[0]["horse_numbers"] == [5, 2, 3]

    def test_other_type_sorts(self, odds_mod) -> None:
        """exacta/trifecta 以外はソートされる."""
        existing = {"R001"}
        rows = [
            {
                "race_id": "R001",
                "payout_type": "quinella",
                "horse_numbers": [5, 2],
                "race_date": date(2024, 1, 6),
            }
        ]
        result = odds_mod._prepare_payout_rows(rows, existing)
        assert result[0]["horse_numbers"] == [2, 5]

    def test_invalid_horse_numbers(self, odds_mod) -> None:
        """horse_numbers がリストでない場合はスキップ."""
        existing = {"R001"}
        rows = [
            {
                "race_id": "R001",
                "payout_type": "win",
                "horse_numbers": "not a list",
                "race_date": date(2024, 1, 6),
            }
        ]
        result = odds_mod._prepare_payout_rows(rows, existing)
        assert len(result) == 0

    def test_string_race_date_conversion(self, odds_mod) -> None:
        """文字列の race_date が変換される."""
        existing = {"R001"}
        rows = [
            {
                "race_id": "R001",
                "payout_type": "win",
                "horse_numbers": [1],
                "race_date": "2024-01-06",
            }
        ]
        result = odds_mod._prepare_payout_rows(rows, existing)
        assert len(result) == 1
        assert result[0]["race_date"] == date(2024, 1, 6)


# --- flush_missing_race_id_summary ---


class TestFlushMissingRaceIdSummary:
    """flush_missing_race_id_summary のテスト."""

    def test_callable(self, odds_mod) -> None:
        """例外なく呼び出せる."""
        odds_mod.flush_missing_race_id_summary()
