"""cli.scrape の単体テスト."""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock, patch


from jvstable.cli.scrape import (
    _build_site_config,
    _get_dates_missing_race_names,
    _get_race_ids_for_date,
    _get_race_ids_missing_danwa,
    _save_danwa_to_db,
    _save_race_names_to_db,
)


class TestBuildSiteConfig:
    """_build_site_config のテスト."""

    def test_build_site_config_netkeiba(self) -> None:
        """netkeibaの設定を構築できる."""
        with (
            patch("jvstable.scraping.browser.BrowserConfig") as mock_config_cls,
            patch("jvstable.scraping.profiles.get_profile") as mock_get_profile,
            patch("jvstable.scraping.profiles.apply_profile_to_config") as mock_apply,
        ):
            mock_config = MagicMock()
            mock_config_cls.from_env.return_value = mock_config
            mock_profile = MagicMock()
            mock_profile.internal_referrer = "https://example.com"
            mock_get_profile.return_value = mock_profile

            config, referrer = _build_site_config(
                "netkeiba", headless=True, session_dir=None
            )

            assert config == mock_config
            assert referrer == "https://example.com"
            assert mock_config.headless is True
            mock_get_profile.assert_called_once_with("netkeiba")
            mock_apply.assert_called_once_with(mock_profile, mock_config)

    def test_build_site_config_keibabook(self) -> None:
        """keibabookの設定を構築できる."""
        with (
            patch("jvstable.scraping.browser.BrowserConfig") as mock_config_cls,
            patch("jvstable.scraping.profiles.get_profile") as mock_get_profile,
            patch("jvstable.scraping.profiles.apply_profile_to_config"),
        ):
            mock_config = MagicMock()
            mock_config_cls.from_env.return_value = mock_config
            mock_profile = MagicMock()
            mock_profile.internal_referrer = "https://keibabook.com"
            mock_get_profile.return_value = mock_profile

            config, referrer = _build_site_config(
                "keibabook", headless=False, session_dir="/tmp/session"
            )

            assert config == mock_config
            assert referrer == "https://keibabook.com"
            assert mock_config.headless is False
            assert mock_config.storage_state_dir == "/tmp/session"
            mock_get_profile.assert_called_once_with("keibabook")


class TestSaveRaceNamesToDb:
    """_save_race_names_to_db のテスト."""

    def test_save_race_names_to_db_success(self) -> None:
        """正常にレース名を保存できる."""
        entries = [
            MagicMock(race_id="202405010511", race_name="レース名1"),
            MagicMock(race_id="202405010512", race_name="レース名2"),
        ]

        engine = MagicMock()
        conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=conn)
        cm.__exit__ = MagicMock(return_value=False)
        engine.begin.return_value = cm

        result1 = MagicMock()
        result1.rowcount = 1
        result2 = MagicMock()
        result2.rowcount = 1
        conn.execute.side_effect = [result1, result2]

        with (
            patch(
                "jvstable.infra.database.create_engine_from_env", return_value=engine
            ),
            patch("jvstable.cli.scrape.logger") as mock_logger,
        ):
            updated = _save_race_names_to_db(entries)

            assert updated == 2
            assert conn.execute.call_count == 2
            mock_logger.info.assert_called_once()

    def test_save_race_names_to_db_empty(self) -> None:
        """エントリが空の場合は0を返す."""
        entries = []

        updated = _save_race_names_to_db(entries)

        assert updated == 0

    def test_save_race_names_to_db_partial_update(self) -> None:
        """一部のレースのみ更新される場合."""
        entries = [
            MagicMock(race_id="202405010511", race_name="レース名1"),
            MagicMock(race_id="202405010512", race_name="レース名2"),
        ]

        engine = MagicMock()
        conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=conn)
        cm.__exit__ = MagicMock(return_value=False)
        engine.begin.return_value = cm

        result1 = MagicMock()
        result1.rowcount = 1
        result2 = MagicMock()
        result2.rowcount = 0  # 2件目は更新されなかった
        conn.execute.side_effect = [result1, result2]

        with patch(
            "jvstable.infra.database.create_engine_from_env", return_value=engine
        ):
            updated = _save_race_names_to_db(entries)

            assert updated == 1


class TestGetDatesMissingRaceNames:
    """_get_dates_missing_race_names のテスト."""

    def test_get_dates_missing_race_names_setup(self) -> None:
        """setup=Trueの場合は全期間を対象とする."""
        engine = MagicMock()
        conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=conn)
        cm.__exit__ = MagicMock(return_value=False)
        engine.connect.return_value = cm

        rows = [
            (date(2024, 5, 1),),
            (date(2024, 5, 2),),
        ]
        result = MagicMock()
        result.fetchall.return_value = rows
        conn.execute.return_value = result

        with (
            patch(
                "jvstable.infra.database.create_engine_from_env", return_value=engine
            ),
            patch("jvstable.cli.scrape.logger") as mock_logger,
        ):
            dates = _get_dates_missing_race_names(setup=True)

            assert dates == [date(2024, 5, 1), date(2024, 5, 2)]
            call_args = conn.execute.call_args
            assert "INTERVAL" not in str(call_args[0][0])
            mock_logger.info.assert_called_once()

    def test_get_dates_missing_race_names_daily(self) -> None:
        """setup=Falseの場合は±3日間を対象とする."""
        engine = MagicMock()
        conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=conn)
        cm.__exit__ = MagicMock(return_value=False)
        engine.connect.return_value = cm

        rows = [(date(2024, 5, 1),)]
        result = MagicMock()
        result.fetchall.return_value = rows
        conn.execute.return_value = result

        with (
            patch(
                "jvstable.infra.database.create_engine_from_env", return_value=engine
            ),
            patch("jvstable.cli.scrape.logger") as mock_logger,
        ):
            dates = _get_dates_missing_race_names(setup=False)

            assert dates == [date(2024, 5, 1)]
            call_args = conn.execute.call_args
            assert "INTERVAL '3 days'" in str(call_args[0][0])
            mock_logger.info.assert_called_once()

    def test_get_dates_missing_race_names_empty(self) -> None:
        """データがない場合は空リストを返す."""
        engine = MagicMock()
        conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=conn)
        cm.__exit__ = MagicMock(return_value=False)
        engine.connect.return_value = cm

        result = MagicMock()
        result.fetchall.return_value = []
        conn.execute.return_value = result

        with patch(
            "jvstable.infra.database.create_engine_from_env", return_value=engine
        ):
            dates = _get_dates_missing_race_names(setup=False)

            assert dates == []


class TestSaveDanwaToDb:
    """_save_danwa_to_db のテスト."""

    def test_save_danwa_to_db_success(self) -> None:
        """正常に談話を保存できる."""
        entries = [
            MagicMock(
                race_id="202405010511",
                horse_number=1,
                discourse_evaluation="好走",
                stable_comment_source="keibabook",
                stable_comment="コメント1",
            ),
            MagicMock(
                race_id="202405010511",
                horse_number=2,
                discourse_evaluation="要注意",
                stable_comment_source="keibabook",
                stable_comment="コメント2",
            ),
        ]

        engine = MagicMock()
        conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=conn)
        cm.__exit__ = MagicMock(return_value=False)
        engine.begin.return_value = cm

        result1 = MagicMock()
        result1.rowcount = 1
        result2 = MagicMock()
        result2.rowcount = 1
        conn.execute.side_effect = [result1, result2]

        with (
            patch(
                "jvstable.infra.database.create_engine_from_env", return_value=engine
            ),
            patch("jvstable.cli.scrape.logger") as mock_logger,
        ):
            upserted = _save_danwa_to_db(entries)

            assert upserted == 2
            assert conn.execute.call_count == 2
            mock_logger.info.assert_called_once()

    def test_save_danwa_to_db_empty(self) -> None:
        """エントリが空の場合は0を返す."""
        entries = []

        upserted = _save_danwa_to_db(entries)

        assert upserted == 0

    def test_save_danwa_to_db_upsert(self) -> None:
        """UPSERTで既存レコードを更新できる."""
        entries = [
            MagicMock(
                race_id="202405010511",
                horse_number=1,
                discourse_evaluation="好走",
                stable_comment_source="keibabook",
                stable_comment="コメント1",
            ),
        ]

        engine = MagicMock()
        conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=conn)
        cm.__exit__ = MagicMock(return_value=False)
        engine.begin.return_value = cm

        result = MagicMock()
        result.rowcount = 1
        conn.execute.return_value = result

        with patch(
            "jvstable.infra.database.create_engine_from_env", return_value=engine
        ):
            upserted = _save_danwa_to_db(entries)

            assert upserted == 1
            call_args = conn.execute.call_args
            assert "ON CONFLICT" in str(call_args[0][0])


class TestGetRaceIdsForDate:
    """_get_race_ids_for_date のテスト."""

    def test_get_race_ids_for_date_success(self) -> None:
        """正常にレースIDを取得できる."""
        engine = MagicMock()
        conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=conn)
        cm.__exit__ = MagicMock(return_value=False)
        engine.connect.return_value = cm

        rows = [
            ("202405010511",),
            ("202405010512",),
            ("202405010513",),
        ]
        result = MagicMock()
        result.fetchall.return_value = rows
        conn.execute.return_value = result

        with (
            patch(
                "jvstable.infra.database.create_engine_from_env", return_value=engine
            ),
            patch("jvstable.cli.scrape.logger") as mock_logger,
        ):
            race_ids = _get_race_ids_for_date("2024-05-01")

            assert race_ids == ["202405010511", "202405010512", "202405010513"]
            call_args = conn.execute.call_args
            assert call_args[0][1]["target_date"] == "2024-05-01"
            mock_logger.info.assert_called_once()

    def test_get_race_ids_for_date_empty(self) -> None:
        """データがない場合は空リストを返す."""
        engine = MagicMock()
        conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=conn)
        cm.__exit__ = MagicMock(return_value=False)
        engine.connect.return_value = cm

        result = MagicMock()
        result.fetchall.return_value = []
        conn.execute.return_value = result

        with patch(
            "jvstable.infra.database.create_engine_from_env", return_value=engine
        ):
            race_ids = _get_race_ids_for_date("2024-05-01")

            assert race_ids == []


class TestGetRaceIdsMissingDanwa:
    """_get_race_ids_missing_danwa のテスト."""

    def test_get_race_ids_missing_danwa_setup(self) -> None:
        """setup=Trueの場合は全期間を対象とする."""
        engine = MagicMock()
        conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=conn)
        cm.__exit__ = MagicMock(return_value=False)
        engine.connect.return_value = cm

        rows = [
            ("202405010511",),
            ("202405010512",),
        ]
        result = MagicMock()
        result.fetchall.return_value = rows
        conn.execute.return_value = result

        with (
            patch(
                "jvstable.infra.database.create_engine_from_env", return_value=engine
            ),
            patch("jvstable.cli.scrape.logger") as mock_logger,
        ):
            race_ids = _get_race_ids_missing_danwa(setup=True)

            assert race_ids == ["202405010511", "202405010512"]
            call_args = conn.execute.call_args
            assert "INTERVAL" not in str(call_args[0][0])
            mock_logger.info.assert_called_once()

    def test_get_race_ids_missing_danwa_daily(self) -> None:
        """setup=Falseの場合は±3日間を対象とする."""
        engine = MagicMock()
        conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=conn)
        cm.__exit__ = MagicMock(return_value=False)
        engine.connect.return_value = cm

        rows = [("202405010511",)]
        result = MagicMock()
        result.fetchall.return_value = rows
        conn.execute.return_value = result

        with (
            patch(
                "jvstable.infra.database.create_engine_from_env", return_value=engine
            ),
            patch("jvstable.cli.scrape.logger") as mock_logger,
        ):
            race_ids = _get_race_ids_missing_danwa(setup=False)

            assert race_ids == ["202405010511"]
            call_args = conn.execute.call_args
            assert "INTERVAL '3 days'" in str(call_args[0][0])
            mock_logger.info.assert_called_once()

    def test_get_race_ids_missing_danwa_empty(self) -> None:
        """データがない場合は空リストを返す."""
        engine = MagicMock()
        conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=conn)
        cm.__exit__ = MagicMock(return_value=False)
        engine.connect.return_value = cm

        result = MagicMock()
        result.fetchall.return_value = []
        conn.execute.return_value = result

        with patch(
            "jvstable.infra.database.create_engine_from_env", return_value=engine
        ):
            race_ids = _get_race_ids_missing_danwa(setup=False)

            assert race_ids == []
