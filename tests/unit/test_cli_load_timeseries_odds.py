"""load-timeseries-odds コマンドの単体テスト."""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock

from pytest_mock import MockerFixture


def _patch_deps(mocker: MockerFixture) -> dict[str, MagicMock]:
    """共通の依存をモックする."""
    mocks: dict[str, MagicMock] = {}
    mocks["add_log"] = mocker.patch(
        "jvstable.cli.load_timeseries_odds.add_log_file_handler"
    )
    mocks["api_cls"] = mocker.patch("jvstable.cli.load_timeseries_odds.JRAVanAPI")
    mocks["engine"] = mocker.patch(
        "jvstable.cli.load_timeseries_odds.create_engine_from_env"
    )
    mocks["check_db"] = mocker.patch(
        "jvstable.cli.load_timeseries_odds._check_db_connection"
    )
    mocks["get_races"] = mocker.patch(
        "jvstable.cli.load_timeseries_odds._get_races_in_range"
    )
    mocks["fetch_ts"] = mocker.patch(
        "jvstable.cli.load_timeseries_odds._fetch_and_save_timeseries_odds"
    )
    mocks["detect_v2"] = mocker.patch(
        "jvstable.cli.load_timeseries_odds._detect_and_save_anomalies_v2"
    )
    mocks["count_existing"] = mocker.patch(
        "jvstable.cli.load_timeseries_odds._count_existing_history"
    )
    mocker.patch("jvstable.cli.load_timeseries_odds.time.sleep")
    return mocks


class TestLoadTimeseriesOdds:
    """load_timeseries_odds 関数のテスト."""

    def test_no_races_found(self, mocker: MockerFixture) -> None:
        """対象レースが0件の場合は警告ログを出力して終了する."""
        from jvstable.cli.load_timeseries_odds import load_timeseries_odds

        mocks = _patch_deps(mocker)
        mocks["get_races"].return_value = []

        load_timeseries_odds("2024-01-01", "2024-01-31")

        mocks["fetch_ts"].assert_not_called()

    def test_processes_all_races(self, mocker: MockerFixture) -> None:
        """全レースに対して 0B41 取得が実行される."""
        from jvstable.cli.load_timeseries_odds import load_timeseries_odds

        mocks = _patch_deps(mocker)
        races = [
            {
                "race_id": "202401060101",
                "course_cd": "06",
                "race_number": 1,
                "race_date": date(2024, 1, 6),
            },
            {
                "race_id": "202401060102",
                "course_cd": "06",
                "race_number": 2,
                "race_date": date(2024, 1, 6),
            },
        ]
        mocks["get_races"].return_value = races
        mocks["count_existing"].return_value = 0
        mocks["fetch_ts"].return_value = 150

        engine_mock = mocks["engine"].return_value
        conn_mock = MagicMock()
        engine_mock.connect.return_value.__enter__ = MagicMock(return_value=conn_mock)
        engine_mock.connect.return_value.__exit__ = MagicMock(return_value=False)

        load_timeseries_odds("2024-01-06", "2024-01-06", interval=0)

        assert mocks["fetch_ts"].call_count == 2

    def test_skip_existing_data(self, mocker: MockerFixture) -> None:
        """既にデータがあるレースはスキップする."""
        from jvstable.cli.load_timeseries_odds import load_timeseries_odds

        mocks = _patch_deps(mocker)
        races = [
            {
                "race_id": "202401060101",
                "course_cd": "06",
                "race_number": 1,
                "race_date": date(2024, 1, 6),
            },
        ]
        mocks["get_races"].return_value = races
        mocks["count_existing"].return_value = 100  # 既存データあり

        load_timeseries_odds("2024-01-06", "2024-01-06")

        mocks["fetch_ts"].assert_not_called()

    def test_force_overrides_skip(self, mocker: MockerFixture) -> None:
        """--force の場合は既存データがあってもスキップしない."""
        from jvstable.cli.load_timeseries_odds import load_timeseries_odds

        mocks = _patch_deps(mocker)
        races = [
            {
                "race_id": "202401060101",
                "course_cd": "06",
                "race_number": 1,
                "race_date": date(2024, 1, 6),
            },
        ]
        mocks["get_races"].return_value = races
        mocks["count_existing"].return_value = 100
        mocks["fetch_ts"].return_value = 150

        engine_mock = mocks["engine"].return_value
        conn_mock = MagicMock()
        engine_mock.connect.return_value.__enter__ = MagicMock(return_value=conn_mock)
        engine_mock.connect.return_value.__exit__ = MagicMock(return_value=False)

        load_timeseries_odds("2024-01-06", "2024-01-06", force=True, interval=0)

        mocks["fetch_ts"].assert_called_once()

    def test_anomaly_detection_when_enabled(self, mocker: MockerFixture) -> None:
        """--with-anomaly の場合は異常検知が実行される."""
        from jvstable.cli.load_timeseries_odds import load_timeseries_odds

        mocks = _patch_deps(mocker)
        races = [
            {
                "race_id": "202401060101",
                "course_cd": "06",
                "race_number": 1,
                "race_date": date(2024, 1, 6),
            },
        ]
        mocks["get_races"].return_value = races
        mocks["count_existing"].return_value = 0
        mocks["fetch_ts"].return_value = 150

        engine_mock = mocks["engine"].return_value
        conn_mock = MagicMock()
        engine_mock.connect.return_value.__enter__ = MagicMock(return_value=conn_mock)
        engine_mock.connect.return_value.__exit__ = MagicMock(return_value=False)

        load_timeseries_odds("2024-01-06", "2024-01-06", with_anomaly=True, interval=0)

        mocks["detect_v2"].assert_called_once_with(conn_mock, "202401060101")

    def test_anomaly_not_run_when_disabled(self, mocker: MockerFixture) -> None:
        """--with-anomaly なしの場合は異常検知が実行されない."""
        from jvstable.cli.load_timeseries_odds import load_timeseries_odds

        mocks = _patch_deps(mocker)
        races = [
            {
                "race_id": "202401060101",
                "course_cd": "06",
                "race_number": 1,
                "race_date": date(2024, 1, 6),
            },
        ]
        mocks["get_races"].return_value = races
        mocks["count_existing"].return_value = 0
        mocks["fetch_ts"].return_value = 150

        engine_mock = mocks["engine"].return_value
        conn_mock = MagicMock()
        engine_mock.connect.return_value.__enter__ = MagicMock(return_value=conn_mock)
        engine_mock.connect.return_value.__exit__ = MagicMock(return_value=False)

        load_timeseries_odds("2024-01-06", "2024-01-06", with_anomaly=False, interval=0)

        mocks["detect_v2"].assert_not_called()

    def test_invalid_date_format(self, mocker: MockerFixture) -> None:
        """不正な日付形式の場合はエラーログを出力して終了する."""
        from jvstable.cli.load_timeseries_odds import load_timeseries_odds

        mocks = _patch_deps(mocker)

        load_timeseries_odds("invalid", "2024-01-31")

        mocks["get_races"].assert_not_called()

    def test_start_after_end(self, mocker: MockerFixture) -> None:
        """開始日が終了日より後の場合はエラーで終了する."""
        from jvstable.cli.load_timeseries_odds import load_timeseries_odds

        mocks = _patch_deps(mocker)

        load_timeseries_odds("2024-02-01", "2024-01-01")

        mocks["get_races"].assert_not_called()

    def test_fetch_failure_continues(self, mocker: MockerFixture) -> None:
        """1レースの取得失敗が他レースに影響しない."""
        from jvstable.cli.load_timeseries_odds import load_timeseries_odds

        mocks = _patch_deps(mocker)
        races = [
            {
                "race_id": "202401060101",
                "course_cd": "06",
                "race_number": 1,
                "race_date": date(2024, 1, 6),
            },
            {
                "race_id": "202401060102",
                "course_cd": "06",
                "race_number": 2,
                "race_date": date(2024, 1, 6),
            },
        ]
        mocks["get_races"].return_value = races
        mocks["count_existing"].return_value = 0
        # 1件目は例外、2件目は正常
        mocks["fetch_ts"].side_effect = [Exception("COM error"), 150]

        engine_mock = mocks["engine"].return_value
        conn_mock = MagicMock()
        engine_mock.connect.return_value.__enter__ = MagicMock(return_value=conn_mock)
        engine_mock.connect.return_value.__exit__ = MagicMock(return_value=False)

        load_timeseries_odds("2024-01-06", "2024-01-06", interval=0)

        assert mocks["fetch_ts"].call_count == 2

    def test_zero_rows_no_anomaly(self, mocker: MockerFixture) -> None:
        """0B41 データなし（0行）の場合は異常検知を実行しない."""
        from jvstable.cli.load_timeseries_odds import load_timeseries_odds

        mocks = _patch_deps(mocker)
        races = [
            {
                "race_id": "202401060101",
                "course_cd": "06",
                "race_number": 1,
                "race_date": date(2024, 1, 6),
            },
        ]
        mocks["get_races"].return_value = races
        mocks["count_existing"].return_value = 0
        mocks["fetch_ts"].return_value = 0  # データなし

        engine_mock = mocks["engine"].return_value
        conn_mock = MagicMock()
        engine_mock.connect.return_value.__enter__ = MagicMock(return_value=conn_mock)
        engine_mock.connect.return_value.__exit__ = MagicMock(return_value=False)

        load_timeseries_odds("2024-01-06", "2024-01-06", with_anomaly=True, interval=0)

        mocks["detect_v2"].assert_not_called()

    def test_default_dates(self, mocker: MockerFixture) -> None:
        """日付省略時は3日前〜3日後がデフォルトで使用される."""
        from jvstable.cli.load_timeseries_odds import load_timeseries_odds

        mocks = _patch_deps(mocker)
        mocks["get_races"].return_value = []

        load_timeseries_odds(None, None)

        # _get_races_in_range が呼ばれたことを確認
        mocks["get_races"].assert_called_once()
        args = mocks["get_races"].call_args
        start_arg = args[0][1]
        end_arg = args[0][2]
        assert isinstance(start_arg, date)
        assert isinstance(end_arg, date)
        assert (end_arg - start_arg).days == 6  # 3日前～3日後 = 6日間


class TestCountExistingHistory:
    """_count_existing_history のテスト."""

    def test_returns_count(self) -> None:
        """既存行数を返す."""
        from jvstable.cli.load_timeseries_odds import _count_existing_history

        engine = MagicMock()
        conn = MagicMock()
        engine.connect.return_value.__enter__ = MagicMock(return_value=conn)
        engine.connect.return_value.__exit__ = MagicMock(return_value=False)
        conn.execute.return_value.scalar.return_value = 42

        result = _count_existing_history("202401060101", engine)

        assert result == 42

    def test_returns_zero_on_none(self) -> None:
        """NULL の場合は0を返す."""
        from jvstable.cli.load_timeseries_odds import _count_existing_history

        engine = MagicMock()
        conn = MagicMock()
        engine.connect.return_value.__enter__ = MagicMock(return_value=conn)
        engine.connect.return_value.__exit__ = MagicMock(return_value=False)
        conn.execute.return_value.scalar.return_value = None

        result = _count_existing_history("202401060101", engine)

        assert result == 0


class TestGetRacesInRange:
    """_get_races_in_range のテスト."""

    def test_returns_race_list(self) -> None:
        """レース一覧を辞書のリストで返す."""
        from jvstable.cli.load_timeseries_odds import _get_races_in_range

        engine = MagicMock()
        conn = MagicMock()
        engine.connect.return_value.__enter__ = MagicMock(return_value=conn)
        engine.connect.return_value.__exit__ = MagicMock(return_value=False)
        conn.execute.return_value.fetchall.return_value = [
            ("202401060101", "06", 1, date(2024, 1, 6)),
            ("202401060102", "06", 2, date(2024, 1, 6)),
        ]

        result = _get_races_in_range(engine, date(2024, 1, 6), date(2024, 1, 6))

        assert len(result) == 2
        assert result[0]["race_id"] == "202401060101"
        assert result[1]["race_number"] == 2

    def test_empty_result(self) -> None:
        """レースが0件の場合は空リストを返す."""
        from jvstable.cli.load_timeseries_odds import _get_races_in_range

        engine = MagicMock()
        conn = MagicMock()
        engine.connect.return_value.__enter__ = MagicMock(return_value=conn)
        engine.connect.return_value.__exit__ = MagicMock(return_value=False)
        conn.execute.return_value.fetchall.return_value = []

        result = _get_races_in_range(engine, date(2024, 1, 6), date(2024, 1, 6))

        assert result == []
