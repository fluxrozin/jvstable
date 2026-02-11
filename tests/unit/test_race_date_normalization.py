"""race_date 正規化ロジックのテスト.

代替開催等で data_division ごとに RACE_ID の month_day が異なるケースにおいて、
races.race_date と race_entries.race_date の整合性が保たれることを検証する。
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from jvstable.loaders.races.core import _resolve_race_date
from jvstable.orchestration.buffers.race import (
    _delete_stale_race_entries,
    _fetch_race_dates,
)


# --- _fetch_race_dates ---


class TestFetchRaceDates:
    """_fetch_race_dates のテスト."""

    def test_returns_empty_for_empty_input(self) -> None:
        """空リストでは空辞書を返す."""
        conn = MagicMock()
        result = _fetch_race_dates(conn, [])
        assert result == {}
        conn.execute.assert_not_called()

    def test_returns_race_dates_from_db(self) -> None:
        """DB から取得した race_date を辞書で返す."""
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [
            ("202405010101", "2024-01-01"),
            ("202405010102", "2024-01-02"),
        ]
        result = _fetch_race_dates(conn, ["202405010101", "202405010102"])
        assert result == {
            "202405010101": "2024-01-01",
            "202405010102": "2024-01-02",
        }

    def test_missing_race_id_not_in_result(self) -> None:
        """DB に存在しない race_id は結果に含まれない."""
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [
            ("202405010101", "2024-01-01"),
        ]
        result = _fetch_race_dates(conn, ["202405010101", "MISSING"])
        assert "MISSING" not in result
        assert result["202405010101"] == "2024-01-01"


# --- _delete_stale_race_entries ---


class TestDeleteStaleRaceEntries:
    """_delete_stale_race_entries のテスト."""

    def test_executes_delete(self) -> None:
        """指定した race_id + race_date で DELETE を実行する."""
        conn = MagicMock()
        _delete_stale_race_entries(conn, "202405010101", "2024-01-01")
        conn.execute.assert_called_once()
        # SQL テキストとパラメータを検証
        args = conn.execute.call_args
        sql_text = str(args[0][0])
        params = args[0][1]
        assert "DELETE FROM race_entries" in sql_text
        assert params["race_id"] == "202405010101"
        assert params["race_date"] == "2024-01-01"


# --- _resolve_race_date ---


class TestResolveRaceDate:
    """_resolve_race_date のテスト."""

    def test_same_date_returns_incoming(self) -> None:
        """DB と incoming が同じ日付なら incoming をそのまま返す."""
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = ("2024-01-01",)
        result = _resolve_race_date(conn, "RACE1", "2024-01-01")
        assert result == "2024-01-01"

    def test_different_date_returns_db_date(self) -> None:
        """DB と incoming が異なる場合、DB の日付を返す."""
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = ("2024-01-03",)
        result = _resolve_race_date(conn, "RACE1", "2024-01-01")
        assert result == "2024-01-03"

    def test_different_date_deletes_stale_entries(self) -> None:
        """DB と incoming が異なる場合、incoming 日付の stale entries を削除する."""
        conn = MagicMock()
        # 1回目の execute: SELECT race_date FROM races
        # 2回目の execute: DELETE FROM race_entries
        select_result = MagicMock()
        select_result.fetchone.return_value = ("2024-03-31",)
        delete_result = MagicMock()
        conn.execute.side_effect = [select_result, delete_result]

        result = _resolve_race_date(conn, "RACE1", "2024-03-29")
        assert result == "2024-03-31"
        # DELETE が呼ばれたことを検証
        assert conn.execute.call_count == 2
        delete_args = conn.execute.call_args_list[1]
        sql_text = str(delete_args[0][0])
        params = delete_args[0][1]
        assert "DELETE FROM race_entries" in sql_text
        assert params["race_id"] == "RACE1"
        assert params["race_date"] == "2024-03-29"

    def test_race_not_in_db_returns_incoming(self) -> None:
        """DB にレースが存在しない場合、incoming をそのまま返す."""
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = None
        result = _resolve_race_date(conn, "NEWRACE", "2024-01-01")
        assert result == "2024-01-01"


# --- races UPSERT の race_date 条件付き更新の検証 ---


class TestRacesUpsertRaceDateGreatest:
    """races UPSERT の ON CONFLICT 句で GREATEST を用いて最新日付が保持されることを検証.

    順延レース等では、後日に開催された実際の日付（大きい方）が常に正しいため、
    GREATEST(races.race_date, EXCLUDED.race_date) で対応する。
    """

    def test_upsert_races_batch_sql_contains_greatest(self) -> None:
        """upsert_races_batch の SQL に GREATEST が含まれる."""
        import inspect

        from jvstable.loaders.races.core import upsert_races_batch

        source = inspect.getsource(upsert_races_batch)
        assert "GREATEST(races.race_date, EXCLUDED.race_date)" in source

    def test_upsert_race_sql_contains_greatest(self) -> None:
        """upsert_race の SQL に GREATEST が含まれる."""
        import inspect

        from jvstable.loaders.races.core import upsert_race

        source = inspect.getsource(upsert_race)
        assert "GREATEST(races.race_date, EXCLUDED.race_date)" in source


# --- RaceBuffer._commit の dedup: data_division='7' 優先 ---


class TestCommitDedupPrefersDiv7:
    """_commit() の dedup で data_division='7'（確定データ）が優先されることを検証する."""

    @patch(
        "jvstable.orchestration.buffers.race.loaders_races.sync_race_entries_redundant_batch"
    )
    @patch(
        "jvstable.orchestration.buffers.race.loaders_races.upsert_race_entries_batch"
    )
    @patch("jvstable.orchestration.buffers.race.loaders_races.upsert_races_batch")
    @patch(
        "jvstable.orchestration.buffers.race.loaders_races.fetch_jockey_trainer_names_with_cache"
    )
    @patch(
        "jvstable.orchestration.buffers.race.loaders_masters.ensure_stub_masters_for_race_entries_batch"
    )
    @patch("jvstable.orchestration.buffers.race._fetch_race_dates")
    @patch("jvstable.orchestration.buffers.race._delete_stale_race_entries")
    def test_dedup_keeps_div7_when_div7_comes_first(
        self,
        mock_delete_stale: MagicMock,
        mock_fetch_dates: MagicMock,
        mock_ensure_stubs: MagicMock,
        mock_fetch_names: MagicMock,
        mock_upsert_races: MagicMock,
        mock_upsert_entries: MagicMock,
        mock_sync_redundant: MagicMock,
    ) -> None:
        """同一 race_id で div='7' が先、div='9' が後の場合、div='7' が残る."""
        from jvstable.orchestration.buffers import RaceBuffer

        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn

        # div='7' の race_date=03/31 が DB にも反映される想定
        mock_fetch_dates.return_value = {"202006030203": "2020-03-31"}
        mock_fetch_names.return_value = ({}, {})

        buf = RaceBuffer(engine)
        buf._conn = mock_conn
        buf._trans = mock_trans
        # div='7' (index 0) → div='9' (index 1)
        buf._pending_race_ids = ["202006030203", "202006030203"]
        buf._pending_race_params = [
            {
                "race_id": "202006030203",
                "race_date": "2020-03-31",
                "data_division": "7",
                "course_cd": "06",
            },
            {
                "race_id": "202006030203",
                "race_date": "2020-03-29",
                "data_division": "9",
                "course_cd": "06",
            },
        ]
        buf._pending_se_lists = [
            [{"horse_cd": "H1", "post_final_position": "1"}],
            [{"horse_cd": "H1"}],
        ]
        buf._flush_count = 2

        buf._commit()

        # upsert_races_batch に渡された race_params は div='7' のもの
        races_call = mock_upsert_races.call_args
        race_params_list = races_call[0][1]
        assert len(race_params_list) == 1
        assert race_params_list[0]["data_division"] == "7"
        assert race_params_list[0]["race_date"] == "2020-03-31"

    @patch(
        "jvstable.orchestration.buffers.race.loaders_races.sync_race_entries_redundant_batch"
    )
    @patch(
        "jvstable.orchestration.buffers.race.loaders_races.upsert_race_entries_batch"
    )
    @patch("jvstable.orchestration.buffers.race.loaders_races.upsert_races_batch")
    @patch(
        "jvstable.orchestration.buffers.race.loaders_races.fetch_jockey_trainer_names_with_cache"
    )
    @patch(
        "jvstable.orchestration.buffers.race.loaders_masters.ensure_stub_masters_for_race_entries_batch"
    )
    @patch("jvstable.orchestration.buffers.race._fetch_race_dates")
    @patch("jvstable.orchestration.buffers.race._delete_stale_race_entries")
    def test_dedup_keeps_div7_when_div9_comes_first(
        self,
        mock_delete_stale: MagicMock,
        mock_fetch_dates: MagicMock,
        mock_ensure_stubs: MagicMock,
        mock_fetch_names: MagicMock,
        mock_upsert_races: MagicMock,
        mock_upsert_entries: MagicMock,
        mock_sync_redundant: MagicMock,
    ) -> None:
        """同一 race_id で div='9' が先、div='7' が後の場合でも div='7' が残る."""
        from jvstable.orchestration.buffers import RaceBuffer

        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn

        mock_fetch_dates.return_value = {"202006030203": "2020-03-31"}
        mock_fetch_names.return_value = ({}, {})

        buf = RaceBuffer(engine)
        buf._conn = mock_conn
        buf._trans = mock_trans
        # div='9' (index 0) → div='7' (index 1)
        buf._pending_race_ids = ["202006030203", "202006030203"]
        buf._pending_race_params = [
            {
                "race_id": "202006030203",
                "race_date": "2020-03-29",
                "data_division": "9",
                "course_cd": "06",
            },
            {
                "race_id": "202006030203",
                "race_date": "2020-03-31",
                "data_division": "7",
                "course_cd": "06",
            },
        ]
        buf._pending_se_lists = [
            [{"horse_cd": "H1"}],
            [{"horse_cd": "H1", "post_final_position": "1"}],
        ]
        buf._flush_count = 2

        buf._commit()

        # upsert_races_batch に渡された race_params は div='7' のもの
        races_call = mock_upsert_races.call_args
        race_params_list = races_call[0][1]
        assert len(race_params_list) == 1
        assert race_params_list[0]["data_division"] == "7"
        assert race_params_list[0]["race_date"] == "2020-03-31"


# --- RaceBuffer._commit の race_date 正規化フロー ---


class TestCommitRaceDateNormalization:
    """_commit() で race_date の正規化が行われることを検証する."""

    @patch(
        "jvstable.orchestration.buffers.race.loaders_races.sync_race_entries_redundant_batch"
    )
    @patch(
        "jvstable.orchestration.buffers.race.loaders_races.upsert_race_entries_batch"
    )
    @patch("jvstable.orchestration.buffers.race.loaders_races.upsert_races_batch")
    @patch(
        "jvstable.orchestration.buffers.race.loaders_races.fetch_jockey_trainer_names_with_cache"
    )
    @patch(
        "jvstable.orchestration.buffers.race.loaders_masters.ensure_stub_masters_for_race_entries_batch"
    )
    @patch("jvstable.orchestration.buffers.race._fetch_race_dates")
    @patch("jvstable.orchestration.buffers.race._delete_stale_race_entries")
    def test_commit_normalizes_race_date_when_different(
        self,
        mock_delete_stale: MagicMock,
        mock_fetch_dates: MagicMock,
        mock_ensure_stubs: MagicMock,
        mock_fetch_names: MagicMock,
        mock_upsert_races: MagicMock,
        mock_upsert_entries: MagicMock,
        mock_sync_redundant: MagicMock,
    ) -> None:
        """DB の race_date が incoming と異なる場合、stale entries を削除し正規化する."""
        from jvstable.orchestration.buffers import RaceBuffer

        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn

        # DB の race_date は 03/31（成績確定日）だが incoming は 03/29（出馬表日）
        mock_fetch_dates.return_value = {"202006030203": "2020-03-31"}
        mock_fetch_names.return_value = ({}, {})

        buf = RaceBuffer(engine)
        buf._conn = mock_conn
        buf._trans = mock_trans
        buf._pending_race_ids = ["202006030203"]
        buf._pending_race_params = [
            {"race_id": "202006030203", "race_date": "2020-03-29", "course_cd": "06"}
        ]
        buf._pending_se_lists = [[{"horse_cd": "1234567890"}]]
        buf._flush_count = 1

        buf._commit()

        # stale entries が削除されたことを検証
        mock_delete_stale.assert_called_once_with(
            mock_conn, "202006030203", "2020-03-29"
        )
        # race_params の race_date が正規化されたことを検証
        assert buf._pending_race_params == []  # コミット後はクリアされている
        # upsert_race_entries_batch に正規化後の race_date が渡されたことを検証
        upsert_call = mock_upsert_entries.call_args
        assert upsert_call[0][2] == "2020-03-31"  # 3番目の引数が race_date

    @patch(
        "jvstable.orchestration.buffers.race.loaders_races.sync_race_entries_redundant_batch"
    )
    @patch(
        "jvstable.orchestration.buffers.race.loaders_races.upsert_race_entries_batch"
    )
    @patch("jvstable.orchestration.buffers.race.loaders_races.upsert_races_batch")
    @patch(
        "jvstable.orchestration.buffers.race.loaders_races.fetch_jockey_trainer_names_with_cache"
    )
    @patch(
        "jvstable.orchestration.buffers.race.loaders_masters.ensure_stub_masters_for_race_entries_batch"
    )
    @patch("jvstable.orchestration.buffers.race._fetch_race_dates")
    @patch("jvstable.orchestration.buffers.race._delete_stale_race_entries")
    def test_commit_no_normalization_when_dates_match(
        self,
        mock_delete_stale: MagicMock,
        mock_fetch_dates: MagicMock,
        mock_ensure_stubs: MagicMock,
        mock_fetch_names: MagicMock,
        mock_upsert_races: MagicMock,
        mock_upsert_entries: MagicMock,
        mock_sync_redundant: MagicMock,
    ) -> None:
        """DB と incoming の race_date が一致する場合、削除や正規化は行わない."""
        from jvstable.orchestration.buffers import RaceBuffer

        engine = MagicMock()
        mock_conn = MagicMock()
        mock_trans = MagicMock()
        mock_conn.begin.return_value = mock_trans
        engine.connect.return_value = mock_conn

        mock_fetch_dates.return_value = {"202405010101": "2024-01-01"}
        mock_fetch_names.return_value = ({}, {})

        buf = RaceBuffer(engine)
        buf._conn = mock_conn
        buf._trans = mock_trans
        buf._pending_race_ids = ["202405010101"]
        buf._pending_race_params = [
            {"race_id": "202405010101", "race_date": "2024-01-01", "course_cd": "05"}
        ]
        buf._pending_se_lists = [[{"horse_cd": "1234567890"}]]
        buf._flush_count = 1

        buf._commit()

        # 日付が一致するため stale 削除は行われない
        mock_delete_stale.assert_not_called()
        # upsert_race_entries_batch に元の race_date がそのまま渡される
        upsert_call = mock_upsert_entries.call_args
        assert upsert_call[0][2] == "2024-01-01"
