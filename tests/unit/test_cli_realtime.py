"""cli.realtime の単体テスト."""

from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta, timezone
from unittest.mock import MagicMock

from pytest_mock import MockerFixture


from jvstable.cli.realtime import (
    POLL_END_TIME_DEFAULT,
    _is_result_reflected,
    _insert_race_event,
    _race_exists_cb,
    _save_snapshot,
    _update_exception,
    detect_anomaly,
    get_races_for_date,
    get_today_courses,
    is_at_or_past_poll_end,
    netkeiba_to_jvlink_key,
    parse_poll_end_time,
    should_fetch,
    should_stop_polling_before_sleep,
)


class TestInsertRaceEvent:
    """_insert_race_event のテスト."""

    def test_insert_success(self) -> None:
        """正常にイベントを挿入できる."""
        conn = MagicMock()
        race_id = "202405010511"
        event_type = "WEATHER"
        payload = {"weather_cd": "01", "track_condition_cd": "01"}

        _insert_race_event(conn, race_id, event_type, payload)

        conn.execute.assert_called_once()
        call_args = conn.execute.call_args
        assert call_args[0][1]["race_id"] == race_id
        assert call_args[0][1]["event_type"] == event_type
        assert call_args[0][1]["payload"] == json.dumps(payload, ensure_ascii=False)

    def test_insert_exception_handled(self, mocker: MockerFixture) -> None:
        """例外発生時は警告ログを出力して継続する."""
        conn = MagicMock()
        conn.execute.side_effect = Exception("DB error")
        race_id = "202405010511"
        event_type = "JOCKEY_CHANGE"
        payload = {"horse_no": 1, "old": "12345", "new": "67890"}

        mock_logger = mocker.patch("jvstable.cli.realtime.logger")
        _insert_race_event(conn, race_id, event_type, payload)
        mock_logger.warning.assert_called_once()


class TestUpdateException:
    """_update_exception のテスト."""

    def test_delegates_to_apply_av_and_records_event(
        self, mocker: MockerFixture
    ) -> None:
        """apply_av_exception 成功時に CANCEL イベントを記録する."""
        conn = MagicMock()
        parsed = {
            "race_id": "202506150611",
            "race_date": "2025-06-15",
            "horse_number": 5,
            "exception_cd": "1",
        }
        mocker.patch("jvstable.cli.realtime.apply_av_exception", return_value=1)
        mock_event = mocker.patch("jvstable.cli.realtime._insert_race_event")

        _update_exception(conn, parsed)

        mock_event.assert_called_once_with(
            conn,
            "202506150611",
            "CANCEL",
            {"horse_no": 5, "exception_cd": "1"},
        )

    def test_warns_when_no_row_updated(self, mocker: MockerFixture) -> None:
        """対象行が無い場合は警告してイベントを記録しない."""
        conn = MagicMock()
        mocker.patch("jvstable.cli.realtime.apply_av_exception", return_value=0)
        mock_event = mocker.patch("jvstable.cli.realtime._insert_race_event")
        mock_logger = mocker.patch("jvstable.cli.realtime.logger")

        _update_exception(
            conn,
            {
                "race_id": "202506150611",
                "race_date": "2025-06-15",
                "horse_number": 9,
            },
        )

        mock_event.assert_not_called()
        mock_logger.warning.assert_called_once()


class TestSaveSnapshot:
    """_save_snapshot のテスト."""

    def test_save_snapshot_success(self) -> None:
        """正常にスナップショットを保存できる."""
        conn = MagicMock()
        result = MagicMock()
        result.rowcount = 5
        conn.execute.return_value = result

        race_id = "202405010511"
        snapshot_timing = "pre_race"

        rowcount = _save_snapshot(conn, race_id, snapshot_timing)

        assert rowcount == 5
        conn.execute.assert_called_once()
        call_args = conn.execute.call_args
        assert call_args[0][1]["race_id"] == race_id
        assert call_args[0][1]["snapshot_timing"] == snapshot_timing

    def test_save_snapshot_zero_rows(self) -> None:
        """行数が0の場合は0を返す."""
        conn = MagicMock()
        result = MagicMock()
        result.rowcount = 0
        conn.execute.return_value = result

        race_id = "202405010511"
        snapshot_timing = "post_race"

        rowcount = _save_snapshot(conn, race_id, snapshot_timing)

        assert rowcount == 0

    def test_save_snapshot_exception_handled(self, mocker: MockerFixture) -> None:
        """例外発生時は警告ログを出力して0を返す."""
        conn = MagicMock()
        conn.execute.side_effect = Exception("DB error")
        race_id = "202405010511"
        snapshot_timing = "pre_race"

        mock_logger = mocker.patch("jvstable.cli.realtime.logger")
        rowcount = _save_snapshot(conn, race_id, snapshot_timing)
        assert rowcount == 0
        mock_logger.warning.assert_called_once()


class TestDetectAnomaly:
    """detect_anomaly のテスト."""

    def test_detect_anomaly_drop(self) -> None:
        """急落を検知する."""
        odds_old = 10.0
        odds_new = 4.0  # 60%下落
        result = detect_anomaly(odds_old, odds_new)
        assert result == "drop"

    def test_detect_anomaly_surge(self) -> None:
        """急騰を検知する."""
        odds_old = 5.0
        odds_new = 12.0  # 140%上昇
        result = detect_anomaly(odds_old, odds_new)
        assert result == "surge"

    def test_detect_anomaly_normal(self) -> None:
        """正常範囲の変動は検知しない."""
        odds_old = 10.0
        odds_new = 9.0  # 10%下落（閾値未満）
        result = detect_anomaly(odds_old, odds_new)
        assert result is None

    def test_detect_anomaly_threshold_drop(self) -> None:
        """閾値ちょうどの急落を検知する."""
        odds_old = 10.0
        odds_new = 5.0  # 50%下落（閾値ちょうど）
        result = detect_anomaly(odds_old, odds_new)
        assert result == "drop"

    def test_detect_anomaly_threshold_surge(self) -> None:
        """閾値ちょうどの急騰を検知する."""
        odds_old = 10.0
        odds_new = 20.0  # 100%上昇（閾値ちょうど）
        result = detect_anomaly(odds_old, odds_new)
        assert result == "surge"

    def test_detect_anomaly_zero_old(self) -> None:
        """旧オッズが0以下の場合は検知しない."""
        odds_old = 0.0
        odds_new = 10.0
        result = detect_anomaly(odds_old, odds_new)
        assert result is None

    def test_detect_anomaly_negative_old(self) -> None:
        """旧オッズが負の場合は検知しない."""
        odds_old = -1.0
        odds_new = 10.0
        result = detect_anomaly(odds_old, odds_new)
        assert result is None


class TestShouldFetch:
    """should_fetch のテスト."""

    _JST = timezone(timedelta(hours=9))

    def test_should_fetch_first(self) -> None:
        """60分前±5分の範囲でfirstを返す."""
        now = datetime(2024, 5, 1, 10, 0, 0, tzinfo=self._JST)
        start_time = datetime(2024, 5, 1, 11, 0, 0, tzinfo=self._JST)  # 60分後

        result = should_fetch(start_time, now)
        assert result == "first"

    def test_should_fetch_first_boundary_upper(self) -> None:
        """60分前+5分（65分前）の境界は範囲外なのでNoneを返す."""
        now = datetime(2024, 5, 1, 10, 0, 0, tzinfo=self._JST)
        start_time = datetime(
            2024, 5, 1, 11, 5, 0, tzinfo=self._JST
        )  # 65分後（範囲外）

        result = should_fetch(start_time, now)
        assert result is None

    def test_should_fetch_first_boundary_lower(self) -> None:
        """60分前-5分（55分前）の境界でfirstを返す."""
        now = datetime(2024, 5, 1, 10, 0, 0, tzinfo=self._JST)
        start_time = datetime(2024, 5, 1, 10, 55, 0, tzinfo=self._JST)  # 55分後

        result = should_fetch(start_time, now)
        assert result == "first"

    def test_should_fetch_second(self) -> None:
        """30分前±5分の範囲でsecondを返す."""
        now = datetime(2024, 5, 1, 10, 0, 0, tzinfo=self._JST)
        start_time = datetime(2024, 5, 1, 10, 30, 0, tzinfo=self._JST)  # 30分後

        result = should_fetch(start_time, now)
        assert result == "second"

    def test_should_fetch_second_boundary_upper(self) -> None:
        """30分前+5分（35分前）の境界は範囲外なのでNoneを返す."""
        now = datetime(2024, 5, 1, 10, 0, 0, tzinfo=self._JST)
        start_time = datetime(
            2024, 5, 1, 10, 35, 0, tzinfo=self._JST
        )  # 35分後（範囲外）

        result = should_fetch(start_time, now)
        assert result is None

    def test_should_fetch_second_boundary_lower(self) -> None:
        """30分前-5分（25分前）の境界でsecondを返す."""
        now = datetime(2024, 5, 1, 10, 0, 0, tzinfo=self._JST)
        start_time = datetime(2024, 5, 1, 10, 25, 0, tzinfo=self._JST)  # 25分後

        result = should_fetch(start_time, now)
        assert result == "second"

    def test_should_fetch_none_out_of_range(self) -> None:
        """範囲外の場合はNoneを返す."""
        now = datetime(2024, 5, 1, 10, 0, 0, tzinfo=self._JST)
        start_time = datetime(
            2024, 5, 1, 10, 15, 0, tzinfo=self._JST
        )  # 15分後（範囲外）

        result = should_fetch(start_time, now)
        assert result is None

    def test_should_fetch_none_too_early(self) -> None:
        """65分以上前の場合はNoneを返す."""
        now = datetime(2024, 5, 1, 10, 0, 0, tzinfo=self._JST)
        start_time = datetime(2024, 5, 1, 11, 6, 0, tzinfo=self._JST)  # 66分後

        result = should_fetch(start_time, now)
        assert result is None

    def test_should_fetch_none_too_late(self) -> None:
        """25分未満前の場合はNoneを返す."""
        now = datetime(2024, 5, 1, 10, 0, 0, tzinfo=self._JST)
        start_time = datetime(2024, 5, 1, 10, 24, 0, tzinfo=self._JST)  # 24分後

        result = should_fetch(start_time, now)
        assert result is None

    def test_should_fetch_time_type(self) -> None:
        """time型のstart_timeをdatetimeに変換して処理する."""
        now = datetime(2024, 5, 1, 10, 0, 0, tzinfo=self._JST)
        start_time = time(11, 0, 0)  # time型

        result = should_fetch(start_time, now)
        assert result == "first"

    def test_should_fetch_none_start_time_none(self) -> None:
        """start_timeがNoneの場合はNoneを返す."""
        now = datetime(2024, 5, 1, 10, 0, 0, tzinfo=self._JST)

        result = should_fetch(None, now)
        assert result is None


class TestNetkeibaToJvlinkKey:
    """netkeiba_to_jvlink_key のテスト."""

    def test_netkeiba_to_jvlink_key_success(self) -> None:
        """v_race_external_ids ビュー経由で正常に変換できる."""
        conn = MagicMock()
        # ビューから race_id を返すモック
        row = ("202405010511",)
        result = MagicMock()
        result.fetchone.return_value = row
        conn.execute.return_value = result

        netkeiba_id = "202405010211"
        jvlink_key = netkeiba_to_jvlink_key(conn, netkeiba_id)

        assert jvlink_key == "202405010511"
        conn.execute.assert_called_once()
        # ビューの netkeiba_race_id で検索していることを確認
        call_args = conn.execute.call_args
        sql_text = str(call_args[0][0])
        assert "v_race_external_ids" in sql_text
        assert "netkeiba_race_id" in sql_text

    def test_netkeiba_to_jvlink_key_not_found(self) -> None:
        """レースが見つからない場合はNoneを返す."""
        conn = MagicMock()
        result = MagicMock()
        result.fetchone.return_value = None
        conn.execute.return_value = result

        netkeiba_id = "202405010211"
        jvlink_key = netkeiba_to_jvlink_key(conn, netkeiba_id)

        assert jvlink_key is None


class TestGetTodayCourses:
    """get_today_courses のテスト."""

    def test_get_today_courses_success(self) -> None:
        """正常に開催場コードを取得できる."""
        conn = MagicMock()
        rows = [("05",), ("06",), ("09",)]
        result = MagicMock()
        result.fetchall.return_value = rows
        conn.execute.return_value = result

        target_date = date(2024, 5, 1)
        courses = get_today_courses(conn, target_date)

        assert courses == ["05", "06", "09"]
        conn.execute.assert_called_once()

    def test_get_today_courses_empty(self) -> None:
        """データがない場合は空リストを返す."""
        conn = MagicMock()
        result = MagicMock()
        result.fetchall.return_value = []
        conn.execute.return_value = result

        target_date = date(2024, 5, 1)
        courses = get_today_courses(conn, target_date)

        assert courses == []


class TestGetRacesForDate:
    """get_races_for_date のテスト."""

    def test_get_races_for_date_success(self) -> None:
        """正常にレース一覧を取得できる."""
        conn = MagicMock()
        rows = [
            ("202405010511", "05", 11, time(11, 0, 0), date(2024, 5, 1)),
            ("202405010512", "05", 12, time(12, 0, 0), date(2024, 5, 1)),
        ]
        result = MagicMock()
        result.fetchall.return_value = rows
        conn.execute.return_value = result

        target_date = date(2024, 5, 1)
        races = get_races_for_date(conn, target_date)

        assert len(races) == 2
        assert races[0]["race_id"] == "202405010511"
        assert races[0]["course_cd"] == "05"
        assert races[0]["race_number"] == 11
        assert races[0]["start_time"] == time(11, 0, 0)
        assert races[0]["race_date"] == date(2024, 5, 1)

    def test_get_races_for_date_empty(self) -> None:
        """データがない場合は空リストを返す."""
        conn = MagicMock()
        result = MagicMock()
        result.fetchall.return_value = []
        conn.execute.return_value = result

        target_date = date(2024, 5, 1)
        races = get_races_for_date(conn, target_date)

        assert races == []


class TestRaceExistsCb:
    """_race_exists_cb のテスト."""

    def test_race_exists_cb_true(self) -> None:
        """レースが存在する場合はTrueを返す."""
        conn = MagicMock()
        result = MagicMock()
        result.fetchone.return_value = (1,)
        conn.execute.return_value = result

        race_id = "202405010511"
        exists = _race_exists_cb(conn, race_id)

        assert exists is True
        conn.execute.assert_called_once()

    def test_race_exists_cb_false(self) -> None:
        """レースが存在しない場合はFalseを返す."""
        conn = MagicMock()
        result = MagicMock()
        result.fetchone.return_value = None
        conn.execute.return_value = result

        race_id = "202405010511"
        exists = _race_exists_cb(conn, race_id)

        assert exists is False


class TestIsResultReflected:
    """_is_result_reflected のテスト."""

    def test_true_when_odds_and_final_position_exist(self) -> None:
        """odds と着順が反映済みなら True を返す."""
        conn = MagicMock()
        result = MagicMock()
        result.fetchone.return_value = (16, 16, 14, 2)
        conn.execute.return_value = result

        reflected = _is_result_reflected(conn, "202405010511")
        assert reflected is True

    def test_true_when_all_cancelled(self) -> None:
        """全頭取消で着順がなくても反映済みと判定する."""
        conn = MagicMock()
        result = MagicMock()
        result.fetchone.return_value = (10, 10, 0, 10)
        conn.execute.return_value = result

        reflected = _is_result_reflected(conn, "202405010512")
        assert reflected is True

    def test_false_when_final_not_reflected(self) -> None:
        """odds はあっても着順未反映なら False を返す."""
        conn = MagicMock()
        result = MagicMock()
        result.fetchone.return_value = (16, 16, 0, 1)
        conn.execute.return_value = result

        reflected = _is_result_reflected(conn, "202405010513")
        assert reflected is False


_JST = timezone(timedelta(hours=9))


class TestPollEndTime:
    """ポーリング壁時計終了（16:45）のテスト."""

    def test_default_poll_end_time(self) -> None:
        """省略時は 16:45 である."""
        assert parse_poll_end_time(None) == POLL_END_TIME_DEFAULT
        assert parse_poll_end_time(None) == time(16, 45)

    def test_parse_poll_end_time(self) -> None:
        """HH:MM をパースできる."""
        assert parse_poll_end_time("17:00") == time(17, 0)

    def test_parse_poll_end_time_invalid(self) -> None:
        """不正形式は ValueError である."""
        import pytest

        with pytest.raises(ValueError, match="poll-end-time"):
            parse_poll_end_time("invalid")

    def test_is_at_or_past_poll_end(self) -> None:
        """16:45 以降は終了対象である."""
        poll_end = time(16, 45)
        before = datetime(2026, 5, 10, 16, 44, tzinfo=_JST)
        at_end = datetime(2026, 5, 10, 16, 45, tzinfo=_JST)
        assert is_at_or_past_poll_end(before, poll_end) is False
        assert is_at_or_past_poll_end(at_end, poll_end) is True

    def test_should_stop_before_sleep_when_wait_crosses_cutoff(self) -> None:
        """5 分待機で 16:45 以降に醒める場合は sleep 前に止める."""
        poll_end = time(16, 45)
        at_1639 = datetime(2026, 5, 10, 16, 39, tzinfo=_JST)
        at_1640 = datetime(2026, 5, 10, 16, 40, tzinfo=_JST)
        at_1641 = datetime(2026, 5, 10, 16, 41, tzinfo=_JST)
        at_1644 = datetime(2026, 5, 10, 16, 44, tzinfo=_JST)
        assert should_stop_polling_before_sleep(at_1639, poll_end) is False
        assert should_stop_polling_before_sleep(at_1640, poll_end) is True
        assert should_stop_polling_before_sleep(at_1641, poll_end) is True
        assert should_stop_polling_before_sleep(at_1644, poll_end) is True
