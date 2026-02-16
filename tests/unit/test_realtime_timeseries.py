"""0B41 時系列オッズ取得（_fetch_and_save_timeseries_odds）の単体テスト."""

from __future__ import annotations

from datetime import date, time
from unittest.mock import MagicMock
from pytest_mock import MockerFixture

from jvstable.cli.realtime import _fetch_and_save_timeseries_odds


class TestFetchAndSaveTimeseriesOdds:
    """_fetch_and_save_timeseries_odds のテスト."""

    def _make_race(self) -> dict:
        """テスト用のレース情報を生成する."""
        return {
            "race_id": "202405010511",
            "course_cd": "05",
            "race_number": 11,
            "start_time": time(15, 40),
            "race_date": date(2024, 5, 1),
        }

    def test_no_data_returns_zero(self, mocker: MockerFixture) -> None:
        """該当データなし（return_code=-1）の場合は0を返す."""
        mock_fetch = mocker.patch("jvstable.cli.realtime.fetch_realtime_data")
        mock_fetch.return_value = (-1, [])
        conn = MagicMock()
        api = MagicMock()

        result = _fetch_and_save_timeseries_odds(conn, api, self._make_race())

        assert result == 0
        mock_fetch.assert_called_once()

    def test_empty_records_returns_zero(self, mocker: MockerFixture) -> None:
        """レコードが空の場合は0を返す."""
        mock_fetch = mocker.patch("jvstable.cli.realtime.fetch_realtime_data")
        mock_fetch.return_value = (0, [])
        conn = MagicMock()
        api = MagicMock()

        result = _fetch_and_save_timeseries_odds(conn, api, self._make_race())

        assert result == 0

    def test_win_rows_saved_to_history(
        self,
        mocker: MockerFixture,
    ) -> None:
        """O1 単勝 win 行が odds_win_history に保存される."""
        mock_fetch = mocker.patch("jvstable.cli.realtime.fetch_realtime_data")
        mock_parse = mocker.patch("jvstable.cli.realtime.parse_record")
        mock_upsert = mocker.patch(
            "jvstable.loaders.odds.upsert_odds_win_history_batch"
        )
        mock_fetch.return_value = (0, ["record1", "record2"])

        # O1 レコード: 単勝 win（保存対象）と複勝 place（除外対象）
        mock_parse.side_effect = [
            {
                "record_spec": "O1",
                "data_kbn": "1",
                "rows": [
                    {
                        "odds_type": "win",
                        "odds_value": 5.0,
                        "announcement_time": "05011400",
                        "race_id": "202405010511",
                        "race_date": date(2024, 5, 1),
                    },
                    {
                        "odds_type": "place",
                        "odds_value": 2.0,
                        "announcement_time": "05011400",
                        "race_id": "202405010511",
                        "race_date": date(2024, 5, 1),
                    },
                ],
            },
            {
                "record_spec": "O1",
                "data_kbn": "2",
                "rows": [
                    {
                        "odds_type": "win",
                        "odds_value": 4.5,
                        "announcement_time": "05011430",
                        "race_id": "202405010511",
                        "race_date": date(2024, 5, 1),
                    },
                ],
            },
        ]

        conn = MagicMock()
        nested = MagicMock()
        conn.begin_nested.return_value = nested
        api = MagicMock()

        result = _fetch_and_save_timeseries_odds(conn, api, self._make_race())

        # win 行のみ2件保存
        assert result == 2
        mock_upsert.assert_called_once()
        saved_rows = mock_upsert.call_args[1]["rows"]
        assert len(saved_rows) == 2
        assert all(r["odds_type"] == "win" for r in saved_rows)

    def test_no_announcement_time_excluded(
        self,
        mocker: MockerFixture,
    ) -> None:
        """announcement_time なしの行は除外される."""
        mock_fetch = mocker.patch("jvstable.cli.realtime.fetch_realtime_data")
        mock_parse = mocker.patch("jvstable.cli.realtime.parse_record")
        mock_fetch.return_value = (0, ["record1"])
        mock_parse.return_value = {
            "record_spec": "O1",
            "data_kbn": "4",
            "rows": [
                {
                    "odds_type": "win",
                    "odds_value": 5.0,
                    "announcement_time": None,
                    "race_id": "202405010511",
                    "race_date": date(2024, 5, 1),
                },
            ],
        }

        conn = MagicMock()
        api = MagicMock()

        result = _fetch_and_save_timeseries_odds(conn, api, self._make_race())

        assert result == 0

    def test_non_o1_records_ignored(
        self,
        mocker: MockerFixture,
    ) -> None:
        """O1 以外のレコードは無視される."""
        mock_fetch = mocker.patch("jvstable.cli.realtime.fetch_realtime_data")
        mock_parse = mocker.patch("jvstable.cli.realtime.parse_record")
        mock_fetch.return_value = (0, ["record1"])
        mock_parse.return_value = {
            "record_spec": "RA",
            "race_id": "202405010511",
        }

        conn = MagicMock()
        api = MagicMock()

        result = _fetch_and_save_timeseries_odds(conn, api, self._make_race())

        assert result == 0

    def test_upsert_failure_returns_zero(
        self,
        mocker: MockerFixture,
    ) -> None:
        """UPSERT 失敗時は0を返す."""
        mock_fetch = mocker.patch("jvstable.cli.realtime.fetch_realtime_data")
        mock_parse = mocker.patch("jvstable.cli.realtime.parse_record")
        mock_upsert = mocker.patch(
            "jvstable.loaders.odds.upsert_odds_win_history_batch"
        )
        mock_fetch.return_value = (0, ["record1"])
        mock_parse.return_value = {
            "record_spec": "O1",
            "data_kbn": "1",
            "rows": [
                {
                    "odds_type": "win",
                    "odds_value": 5.0,
                    "announcement_time": "05011400",
                    "race_id": "202405010511",
                    "race_date": date(2024, 5, 1),
                },
            ],
        }
        mock_upsert.side_effect = Exception("DB error")

        conn = MagicMock()
        nested = MagicMock()
        conn.begin_nested.return_value = nested
        api = MagicMock()

        result = _fetch_and_save_timeseries_odds(conn, api, self._make_race())

        assert result == 0
        # コンテキストマネージャの __exit__ で自動ロールバックされる
        nested.__exit__.assert_called_once()

    def test_data_kbn_preserved(
        self,
        mocker: MockerFixture,
    ) -> None:
        """data_kbn がレコードから行に正しく伝播する."""
        mock_fetch = mocker.patch("jvstable.cli.realtime.fetch_realtime_data")
        mock_parse = mocker.patch("jvstable.cli.realtime.parse_record")
        mock_upsert = mocker.patch(
            "jvstable.loaders.odds.upsert_odds_win_history_batch"
        )
        mock_fetch.return_value = (0, ["record1"])
        mock_parse.return_value = {
            "record_spec": "O1",
            "data_kbn": "4",
            "rows": [
                {
                    "odds_type": "win",
                    "odds_value": 3.2,
                    "announcement_time": "05011540",
                    "race_id": "202405010511",
                    "race_date": date(2024, 5, 1),
                },
            ],
        }

        conn = MagicMock()
        nested = MagicMock()
        conn.begin_nested.return_value = nested
        api = MagicMock()

        result = _fetch_and_save_timeseries_odds(conn, api, self._make_race())

        assert result == 1
        saved_rows = mock_upsert.call_args[1]["rows"]
        assert saved_rows[0]["data_kbn"] == "4"

    def test_retry_on_failure(self, mocker: MockerFixture) -> None:
        """取得失敗時にリトライする."""
        mock_fetch = mocker.patch("jvstable.cli.realtime.fetch_realtime_data")
        # 2回失敗、3回目で該当データなし
        mock_fetch.side_effect = [(-2, []), (-2, []), (-1, [])]

        conn = MagicMock()
        api = MagicMock()

        mocker.patch("jvstable.cli.realtime.time.sleep")
        result = _fetch_and_save_timeseries_odds(conn, api, self._make_race())

        assert result == 0
        assert mock_fetch.call_count == 3

    def test_jvlink_key_format(self, mocker: MockerFixture) -> None:
        """JVRTOpen 用キーが正しい形式で生成される."""
        mock_fetch = mocker.patch("jvstable.cli.realtime.fetch_realtime_data")
        mock_fetch.return_value = (-1, [])
        conn = MagicMock()
        api = MagicMock()

        _fetch_and_save_timeseries_odds(conn, api, self._make_race())

        # 0B41 dataspec で呼ばれたことを確認
        call_args = mock_fetch.call_args
        assert call_args[0][1] == "0B41"
        # キー形式: YYYYMMDD + course_cd + RR
        assert call_args[0][2] == "2024050105" + "11"
