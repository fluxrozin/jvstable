"""拡張異常検知（_compute_odds_features, _find_nearest_odds）の単体テスト."""

from __future__ import annotations

from datetime import datetime, timedelta

from jvstable.cli.realtime import _compute_odds_features, _find_nearest_odds


class TestFindNearestOdds:
    """_find_nearest_odds のテスト."""

    def test_exact_match(self) -> None:
        """ターゲット時刻と一致する時点がある場合."""
        t = datetime(2024, 5, 1, 14, 0)
        series = [
            (10.0, t - timedelta(minutes=60), 1),
            (9.0, t, 2),
            (8.0, t + timedelta(minutes=30), 3),
        ]
        result = _find_nearest_odds(series, t)
        assert result is not None
        assert result[0] == 9.0
        assert result[1] == 2
        assert result[2] == t

    def test_nearest_selection(self) -> None:
        """最も近い時点が選択される."""
        base = datetime(2024, 5, 1, 14, 0)
        target = base + timedelta(minutes=25)
        series = [
            (10.0, base, 1),
            (9.0, base + timedelta(minutes=30), 2),
            (8.0, base + timedelta(minutes=60), 3),
        ]
        result = _find_nearest_odds(series, target)
        assert result is not None
        assert result[0] == 9.0  # 30分の時点が最近傍
        assert result[2] == base + timedelta(minutes=30)

    def test_empty_series_returns_none(self) -> None:
        """空の系列は None を返す."""
        result = _find_nearest_odds([], datetime(2024, 5, 1, 14, 0))
        assert result is None

    def test_single_element_no_max_delta(self) -> None:
        """max_delta 未指定時は距離に関係なく返す."""
        t = datetime(2024, 5, 1, 14, 0)
        series = [(5.0, t, 3)]
        result = _find_nearest_odds(series, t + timedelta(hours=2))
        assert result is not None
        assert result[0] == 5.0

    def test_max_delta_rejects_distant_data(self) -> None:
        """max_delta を超える乖離のデータは None を返す."""
        t = datetime(2024, 5, 1, 14, 0)
        series = [(5.0, t, 3)]
        result = _find_nearest_odds(
            series, t + timedelta(hours=2), max_delta=timedelta(minutes=15)
        )
        assert result is None

    def test_max_delta_accepts_within_range(self) -> None:
        """max_delta 以内の乖離のデータは返す."""
        t = datetime(2024, 5, 1, 14, 0)
        series = [(5.0, t, 3)]
        result = _find_nearest_odds(
            series, t + timedelta(minutes=10), max_delta=timedelta(minutes=15)
        )
        assert result is not None
        assert result[0] == 5.0

    def test_max_delta_boundary_equal(self) -> None:
        """max_delta とちょうど同じ乖離のデータは返す."""
        t = datetime(2024, 5, 1, 14, 0)
        series = [(5.0, t, 3)]
        result = _find_nearest_odds(
            series, t + timedelta(minutes=15), max_delta=timedelta(minutes=15)
        )
        assert result is not None
        assert result[0] == 5.0

    def test_max_delta_boundary_exceeded(self) -> None:
        """max_delta を 1 秒でも超えると None を返す."""
        t = datetime(2024, 5, 1, 14, 0)
        series = [(5.0, t, 3)]
        result = _find_nearest_odds(
            series,
            t + timedelta(minutes=15, seconds=1),
            max_delta=timedelta(minutes=15),
        )
        assert result is None

    def test_popularity_none(self) -> None:
        """popularity が None でも動作する."""
        t = datetime(2024, 5, 1, 14, 0)
        series = [(10.0, t, None)]
        result = _find_nearest_odds(series, t)
        assert result is not None
        assert result[0] == 10.0
        assert result[1] is None
        assert result[2] == t


class TestComputeOddsFeatures:
    """_compute_odds_features のテスト."""

    def _make_series(
        self,
        race_start: datetime,
        offsets_minutes: list[int],
        odds_values: list[float],
        popularities: list[int | None] | None = None,
    ) -> list[tuple[float, datetime, int | None]]:
        """テスト用の時系列データを生成する.

        Args:
            race_start: 発走時刻
            offsets_minutes: 発走からの相対分数（負値 = 発走前）
            odds_values: 各時点のオッズ値
            popularities: 各時点の人気順位（省略時は全て None）
        """
        if popularities is None:
            popularities = [None] * len(offsets_minutes)
        return [
            (odds, race_start + timedelta(minutes=offset), pop)
            for odds, offset, pop in zip(odds_values, offsets_minutes, popularities)
        ]

    def test_data_points_counted(self) -> None:
        """data_points がデータ点数を返す."""
        start = datetime(2024, 5, 1, 15, 40)
        series = self._make_series(start, [-300, -60, -30], [10.0, 9.0, 8.0])
        features = _compute_odds_features(series, start)
        assert features["data_points"] == 3
        assert "snapshots" in features

    def test_single_point_returns_data_points_only(self) -> None:
        """データ点が1つでも snapshots を含む基本情報を返す."""
        start = datetime(2024, 5, 1, 15, 40)
        series = self._make_series(start, [-60], [10.0])
        features = _compute_odds_features(series, start)
        assert features["data_points"] == 1
        assert "change_rate_60_30" not in features
        assert "snapshots" in features
        assert features["snapshots"]["t1"] == 10.0
        assert features["snapshots"]["t5"] == 10.0

    def test_change_rate_60_30_drop(self) -> None:
        """change_rate_60_30: T5→T6 で急落を検出する."""
        start = datetime(2024, 5, 1, 15, 40)
        # T5(60分前)=10.0, T6(30分前)=5.0 → change_rate = -0.5
        series = self._make_series(
            start,
            [-300, -240, -120, -90, -60, -30],
            [12.0, 11.0, 10.5, 10.2, 10.0, 5.0],
        )
        features = _compute_odds_features(series, start)
        assert "change_rate_60_30" in features
        assert features["change_rate_60_30"] == -0.5

    def test_change_rate_60_30_stable(self) -> None:
        """change_rate_60_30: 安定時はほぼ0."""
        start = datetime(2024, 5, 1, 15, 40)
        series = self._make_series(
            start,
            [-300, -240, -120, -90, -60, -30],
            [10.0, 10.0, 10.0, 10.0, 10.0, 10.0],
        )
        features = _compute_odds_features(series, start)
        assert features["change_rate_60_30"] == 0.0

    def test_day_change(self) -> None:
        """day_change: T1→T2 の前日→当日朝の変化率."""
        start = datetime(2024, 5, 1, 15, 40)
        # T1(最古, ~300分前)=10.0, T2(240分前)=12.0 → change = 0.2
        series = self._make_series(
            start,
            [-300, -240, -120, -90, -60, -30],
            [10.0, 12.0, 11.0, 10.5, 10.0, 9.5],
        )
        features = _compute_odds_features(series, start)
        assert "day_change" in features
        assert features["day_change"] == 0.2

    def test_acceleration_gradual_decline(self) -> None:
        """acceleration: 漸減パターンでは加速度がほぼ0."""
        start = datetime(2024, 5, 1, 15, 40)
        # 等間隔で均等に下落: 10.0→9.0→8.0 の等差
        # T3=10.0, T4=9.0, T5=8.0
        # rate_34 = (9-10)/10 = -0.1, rate_45 = (8-9)/9 ≈ -0.1111
        # accel = -0.1111 - (-0.1) ≈ -0.0111
        series = self._make_series(
            start,
            [-300, -240, -120, -90, -60, -30],
            [12.0, 11.0, 10.0, 9.0, 8.0, 7.0],
        )
        features = _compute_odds_features(series, start)
        assert "acceleration" in features
        assert abs(features["acceleration"]) < 0.02

    def test_acceleration_sharp_drop(self) -> None:
        """acceleration: 急落パターンでは負の加速度が大きい."""
        start = datetime(2024, 5, 1, 15, 40)
        # T3=10.0, T4=9.5(微減), T5=5.0(急落)
        # rate_34 = (9.5-10)/10 = -0.05
        # rate_45 = (5.0-9.5)/9.5 ≈ -0.4737
        # accel ≈ -0.4737 - (-0.05) ≈ -0.4237
        series = self._make_series(
            start,
            [-300, -240, -120, -90, -60, -30],
            [12.0, 11.0, 10.0, 9.5, 5.0, 4.5],
        )
        features = _compute_odds_features(series, start)
        assert "acceleration" in features
        assert features["acceleration"] < -0.3

    def test_direction_reversals_zero(self) -> None:
        """direction_reversals: 単調減少では方向転換なし."""
        start = datetime(2024, 5, 1, 15, 40)
        series = self._make_series(
            start,
            [-300, -240, -120, -90, -60, -30],
            [12.0, 11.0, 10.0, 9.0, 8.0, 7.0],
        )
        features = _compute_odds_features(series, start)
        assert features.get("direction_reversals") == 0

    def test_direction_reversals_volatile(self) -> None:
        """direction_reversals: 乱高下パターンでは複数の方向転換."""
        start = datetime(2024, 5, 1, 15, 40)
        # T3=10.0→T4=12.0(+)→T5=8.0(-)→T6=11.0(+) → 2回の符号反転
        series = self._make_series(
            start,
            [-300, -240, -120, -90, -60, -30],
            [10.0, 10.0, 10.0, 12.0, 8.0, 11.0],
        )
        features = _compute_odds_features(series, start)
        assert features.get("direction_reversals") == 2

    def test_max_segment_change(self) -> None:
        """max_segment_change: 最大変動区間を検出する."""
        start = datetime(2024, 5, 1, 15, 40)
        # T2=10.0, T3=10.0, T4=9.5, T5=5.0(大幅下落), T6=4.8
        # 最大変動は T4→T5: |5.0-9.5|/9.5 ≈ 0.4737
        series = self._make_series(
            start,
            [-300, -240, -120, -90, -60, -30],
            [11.0, 10.0, 10.0, 9.5, 5.0, 4.8],
        )
        features = _compute_odds_features(series, start)
        assert "max_segment_change" in features
        assert features["max_segment_change"] > 0.4

    def test_timing_ratio(self) -> None:
        """timing_ratio: 後半集中度を算出する."""
        start = datetime(2024, 5, 1, 15, 40)
        # T3=10.0, T4=9.5, T5=9.0, T6=5.0
        # change_34 = |9.5-10.0|/10.0 = 0.05
        # change_56 = |5.0-9.0|/9.0 ≈ 0.4444
        # ratio ≈ 0.4444 / 0.05 ≈ 8.889
        series = self._make_series(
            start,
            [-300, -240, -120, -90, -60, -30],
            [11.0, 10.5, 10.0, 9.5, 9.0, 5.0],
        )
        features = _compute_odds_features(series, start)
        assert "timing_ratio" in features
        assert features["timing_ratio"] > 5.0

    def test_popularity_shift(self) -> None:
        """popularity_shift: T1→T6 の人気順位変動."""
        start = datetime(2024, 5, 1, 15, 40)
        series = self._make_series(
            start,
            [-300, -240, -120, -90, -60, -30],
            [10.0, 9.0, 8.0, 7.0, 6.0, 5.0],
            popularities=[5, 4, 3, 3, 2, 1],
        )
        features = _compute_odds_features(series, start)
        assert "popularity_shift" in features
        # T6(30分前)=1, T1(最古)=5 → shift = 1-5 = -4
        assert features["popularity_shift"] == -4

    def test_popularity_shift_missing(self) -> None:
        """popularity が全て None の場合は popularity_shift が算出されない."""
        start = datetime(2024, 5, 1, 15, 40)
        series = self._make_series(
            start,
            [-300, -240, -120, -90, -60, -30],
            [10.0, 9.0, 8.0, 7.0, 6.0, 5.0],
        )
        features = _compute_odds_features(series, start)
        assert "popularity_shift" not in features

    def test_overall_trend_declining(self) -> None:
        """overall_trend: 下降トレンドでは負の傾き."""
        start = datetime(2024, 5, 1, 15, 40)
        series = self._make_series(
            start,
            [-300, -240, -120, -90, -60, -30],
            [15.0, 13.0, 11.0, 10.0, 8.0, 6.0],
        )
        features = _compute_odds_features(series, start)
        assert "overall_trend" in features
        assert features["overall_trend"] < 0

    def test_overall_trend_rising(self) -> None:
        """overall_trend: 上昇トレンドでは正の傾き."""
        start = datetime(2024, 5, 1, 15, 40)
        series = self._make_series(
            start,
            [-300, -240, -120, -90, -60, -30],
            [5.0, 7.0, 9.0, 11.0, 13.0, 15.0],
        )
        features = _compute_odds_features(series, start)
        assert "overall_trend" in features
        assert features["overall_trend"] > 0

    def test_sparse_data_partial_features(self) -> None:
        """データ点が少ない場合は算出可能な特徴量のみ返す."""
        start = datetime(2024, 5, 1, 15, 40)
        # T5 と T6 に相当する2点のみ
        series = self._make_series(
            start,
            [-60, -30],
            [10.0, 8.0],
        )
        features = _compute_odds_features(series, start)
        assert features["data_points"] == 2
        # change_rate_60_30 は算出可能（T5=10.0, T6=8.0）
        assert "change_rate_60_30" in features
        assert features["change_rate_60_30"] == -0.2
        # T2〜T4 は max_delta の範囲外のため None → day_change / acceleration は算出されない
        assert "day_change" not in features
        assert "acceleration" not in features

    def test_many_data_points(self) -> None:
        """150+ データ点でも正常に動作する."""
        start = datetime(2024, 5, 1, 15, 40)
        # 前日18:00 から発走30分前まで、10分間隔で生成
        offsets = list(range(-1300, -29, 10))  # -1300, -1290, ..., -30
        odds_values = [10.0 - (i * 0.02) for i in range(len(offsets))]
        series = self._make_series(start, offsets, odds_values)

        features = _compute_odds_features(series, start)
        assert features["data_points"] == len(offsets)
        assert "change_rate_60_30" in features
        assert "overall_trend" in features
        assert "acceleration" in features

    def test_snapshots_all_six_points(self) -> None:
        """snapshots: 6点すべて揃う場合に t1〜t6 のオッズ値が格納される."""
        start = datetime(2024, 5, 1, 15, 40)
        series = self._make_series(
            start,
            [-300, -240, -120, -90, -60, -30],
            [12.5, 10.8, 7.3, 5.9, 4.2, 2.0],
        )
        features = _compute_odds_features(series, start)
        assert "snapshots" in features
        snaps = features["snapshots"]
        assert snaps["t1"] == 12.5
        assert snaps["t2"] == 10.8
        assert snaps["t3"] == 7.3
        assert snaps["t4"] == 5.9
        assert snaps["t5"] == 4.2
        assert snaps["t6"] == 2.0

        assert "snapshot_minutes_before" in features
        mb = features["snapshot_minutes_before"]
        assert mb["t1"] == 300
        assert mb["t2"] == 240
        assert mb["t3"] == 120
        assert mb["t4"] == 90
        assert mb["t5"] == 60
        assert mb["t6"] == 30

    def test_snapshots_sparse_data(self) -> None:
        """snapshots: 2点のみの場合は max_delta 範囲内の時点のみ格納される."""
        start = datetime(2024, 5, 1, 15, 40)
        series = self._make_series(start, [-60, -30], [10.0, 8.0])
        features = _compute_odds_features(series, start)
        assert "snapshots" in features
        snaps = features["snapshots"]
        # T1（最古）= 10.0, T5（60分前）= 10.0, T6（30分前）= 8.0 のみ
        assert snaps["t1"] == 10.0
        assert snaps["t5"] == 10.0
        assert snaps["t6"] == 8.0
        # T2〜T4 は max_delta の範囲外のため含まれない
        assert "t2" not in snaps
        assert "t3" not in snaps
        assert "t4" not in snaps

        assert "snapshot_minutes_before" in features
        mb = features["snapshot_minutes_before"]
        assert mb["t1"] == 60
        assert mb["t5"] == 60
        assert mb["t6"] == 30
        assert "t2" not in mb
        assert "t3" not in mb
        assert "t4" not in mb

    def test_snapshot_minutes_before_inexact_match(self) -> None:
        """snapshot_minutes_before: 目標時刻からずれた実測値が記録される."""
        start = datetime(2024, 5, 1, 15, 40)
        # T2 の目標は 240 分前だが、最近傍が 238 分前のデータ
        series = self._make_series(
            start,
            [-300, -238, -118, -88, -59, -31],
            [12.5, 10.8, 7.3, 5.9, 4.2, 2.0],
        )
        features = _compute_odds_features(series, start)
        assert "snapshot_minutes_before" in features
        mb = features["snapshot_minutes_before"]
        assert mb["t1"] == 300
        assert mb["t2"] == 238
        assert mb["t3"] == 118
        assert mb["t4"] == 88
        assert mb["t5"] == 59
        assert mb["t6"] == 31
