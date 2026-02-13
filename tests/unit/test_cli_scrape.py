"""cli.scrape の単体テスト."""

from __future__ import annotations

import asyncio
from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

from jvstable.cli.scrape import (
    _build_site_config,
    _collect_keibabook_danwa,
    _collect_keibabook_training,
    _collect_netkeiba_race_names,
    _collect_nishida_speed_figure,
    _get_dates_missing_race_names,
    _get_race_ids_for_date,
    _get_race_ids_missing_danwa,
    _get_race_ids_missing_speed_figure,
    _save_danwa_to_db,
    _save_race_names_to_db,
    _save_speed_figure_to_db,
    _save_training_to_db,
)
from jvstable.scraping.sites.keibabook import DanwaEntry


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
            MagicMock(netkeiba_race_id="202405010511", race_name="レース名1"),
            MagicMock(netkeiba_race_id="202405010512", race_name="レース名2"),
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

    def test_save_race_names_to_db_uses_view(self) -> None:
        """v_race_external_ids ビューで netkeiba_race_id を変換して更新する."""
        entries = [
            MagicMock(netkeiba_race_id="202405010511", race_name="レース名1"),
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
            _save_race_names_to_db(entries)

            call_args = conn.execute.call_args
            sql_text = str(call_args[0][0])
            assert "v_race_external_ids" in sql_text
            assert "netkeiba_race_id" in sql_text
            # ビュー自体で CANCELLED はフィルタ済みのため、クエリに含まれない
            assert "CANCELLED" not in sql_text

    def test_save_race_names_to_db_partial_update(self) -> None:
        """一部のレースのみ更新される場合."""
        entries = [
            MagicMock(netkeiba_race_id="202405010511", race_name="レース名1"),
            MagicMock(netkeiba_race_id="202405010512", race_name="レース名2"),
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
        """setup=Trueの場合は全期間を対象とし、降順で取得する."""
        engine = MagicMock()
        conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=conn)
        cm.__exit__ = MagicMock(return_value=False)
        engine.connect.return_value = cm

        rows = [
            (date(2024, 5, 2),),
            (date(2024, 5, 1),),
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

            assert dates == [date(2024, 5, 2), date(2024, 5, 1)]
            call_args = conn.execute.call_args
            assert "INTERVAL" not in str(call_args[0][0])
            assert "DESC" in str(call_args[0][0])
            mock_logger.info.assert_called_once()

    def test_get_dates_missing_race_names_daily(self) -> None:
        """setup=Falseの場合は±3日間を対象とし、降順で取得する."""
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
            assert "DESC" in str(call_args[0][0])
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

    def test_get_dates_missing_race_names_force(self) -> None:
        """force=True の場合は IS NULL フィルタが除外される."""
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

        with patch(
            "jvstable.infra.database.create_engine_from_env", return_value=engine
        ):
            dates = _get_dates_missing_race_names(setup=True, force=True)

            assert dates == [date(2024, 5, 1)]
            sql_text = str(conn.execute.call_args[0][0])
            # force=True では IS NULL が含まれない
            assert "IS NULL" not in sql_text


class TestSaveDanwaToDb:
    """_save_danwa_to_db のテスト."""

    def test_save_danwa_to_db_success(self) -> None:
        """正常に談話を保存できる."""
        entries = [
            DanwaEntry(
                race_id="202405010511",
                horse_number=1,
                discourse_evaluation="好走",
                stable_comment_source="keibabook",
                stable_comment="コメント1",
                stable_comment_date=date(2024, 5, 1),
            ),
            DanwaEntry(
                race_id="202405010511",
                horse_number=2,
                discourse_evaluation="要注意",
                stable_comment_source="keibabook",
                stable_comment="コメント2",
                stable_comment_date=date(2024, 5, 1),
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
            DanwaEntry(
                race_id="202405010511",
                horse_number=1,
                discourse_evaluation="好走",
                stable_comment_source="keibabook",
                stable_comment="コメント1",
                stable_comment_date=date(2024, 5, 1),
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
            sql_text = str(call_args[0][0])
            assert "ON CONFLICT" in sql_text
            assert "stable_comment_date" in sql_text


class TestGetRaceIdsForDate:
    """_get_race_ids_for_date のテスト."""

    def test_get_race_ids_for_date_success(self) -> None:
        """正常に (race_id, keibabook_race_id) ペアを取得できる."""
        engine = MagicMock()
        conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=conn)
        cm.__exit__ = MagicMock(return_value=False)
        engine.connect.return_value = cm

        rows = [
            ("202405010511", "202401010111"),
            ("202405010512", "202401010112"),
            ("202405010513", "202401010113"),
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
            targets = _get_race_ids_for_date("2024-05-01")

            assert targets == [
                ("202405010511", "202401010111"),
                ("202405010512", "202401010112"),
                ("202405010513", "202401010113"),
            ]
            call_args = conn.execute.call_args
            sql_text = str(call_args[0][0])
            assert "v_race_external_ids" in sql_text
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
            targets = _get_race_ids_for_date("2024-05-01")

            assert targets == []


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
            ("202405010511", "202401010111"),
            ("202405010512", "202401010112"),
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
            targets = _get_race_ids_missing_danwa(setup=True)

            assert targets == [
                ("202405010511", "202401010111"),
                ("202405010512", "202401010112"),
            ]
            call_args = conn.execute.call_args
            sql_text = str(call_args[0][0])
            assert "v_race_external_ids" in sql_text
            assert "INTERVAL" not in sql_text
            mock_logger.info.assert_called_once()

    def test_get_race_ids_missing_danwa_daily(self) -> None:
        """setup=Falseの場合は±3日間を対象とする."""
        engine = MagicMock()
        conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=conn)
        cm.__exit__ = MagicMock(return_value=False)
        engine.connect.return_value = cm

        rows = [("202405010511", "202401010111")]
        result = MagicMock()
        result.fetchall.return_value = rows
        conn.execute.return_value = result

        with (
            patch(
                "jvstable.infra.database.create_engine_from_env", return_value=engine
            ),
            patch("jvstable.cli.scrape.logger") as mock_logger,
        ):
            targets = _get_race_ids_missing_danwa(setup=False)

            assert targets == [("202405010511", "202401010111")]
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
            targets = _get_race_ids_missing_danwa(setup=False)

            assert targets == []

    def test_get_race_ids_missing_danwa_force(self) -> None:
        """force=True の場合は HAVING 句が除外され全レースが対象になる."""
        engine = MagicMock()
        conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=conn)
        cm.__exit__ = MagicMock(return_value=False)
        engine.connect.return_value = cm

        rows = [("202405010511", "202401010111")]
        result = MagicMock()
        result.fetchall.return_value = rows
        conn.execute.return_value = result

        with patch(
            "jvstable.infra.database.create_engine_from_env", return_value=engine
        ):
            targets = _get_race_ids_missing_danwa(setup=True, force=True)

            assert targets == [("202405010511", "202401010111")]
            sql_text = str(conn.execute.call_args[0][0])
            # force=True では HAVING 句や race_entries JOIN が含まれない
            assert "HAVING" not in sql_text
            assert "v_race_external_ids" in sql_text


class TestCollectNetkeibaRaceNames:
    """_collect_netkeiba_race_names のテスト."""

    def test_collect_race_names_success(self) -> None:
        """スクレイピング結果を収集して返す（DB 保存なし）."""
        scraper = MagicMock()
        entry1 = MagicMock(netkeiba_race_id="202405010511", race_name="レース1")
        entry2 = MagicMock(netkeiba_race_id="202405010512", race_name="レース2")
        entry3 = MagicMock(netkeiba_race_id="202405020101", race_name="レース3")

        scraper.scrape_race_names = AsyncMock(side_effect=[[entry1, entry2], [entry3]])

        dates = [date(2024, 5, 1), date(2024, 5, 2)]
        result = asyncio.run(_collect_netkeiba_race_names(scraper, dates))

        assert len(result) == 3
        assert result[0] is entry1
        assert result[2] is entry3

    def test_collect_race_names_partial_failure(self) -> None:
        """1 日分の失敗で全体が止まらず、成功分のみ収集される."""
        scraper = MagicMock()
        entry = MagicMock(netkeiba_race_id="202405020101", race_name="レース")

        scraper.scrape_race_names = AsyncMock(
            side_effect=[Exception("timeout"), [entry]]
        )

        dates = [date(2024, 5, 1), date(2024, 5, 2)]
        result = asyncio.run(_collect_netkeiba_race_names(scraper, dates))

        assert len(result) == 1
        assert result[0] is entry

    def test_collect_race_names_empty(self) -> None:
        """スクレイピング結果が空の場合は空リストを返す."""
        scraper = MagicMock()
        scraper.scrape_race_names = AsyncMock(return_value=[])

        dates = [date(2024, 5, 1)]
        result = asyncio.run(_collect_netkeiba_race_names(scraper, dates))

        assert result == []


class TestCollectKeibabookDanwa:
    """_collect_keibabook_danwa のテスト."""

    def test_collect_danwa_success(self) -> None:
        """スクレイピング結果を収集して返す（DB 保存なし）."""
        scraper = MagicMock()
        entry1 = MagicMock(race_id="202405010511", horse_number=1)
        entry2 = MagicMock(race_id="202405010511", horse_number=2)

        scraper.scrape_danwa = AsyncMock(return_value=[entry1, entry2])

        targets = [("202405010511", "202401010111")]
        result = asyncio.run(_collect_keibabook_danwa(scraper, targets))

        assert len(result) == 2
        assert result[0] is entry1
        # scrape_danwa に race_id と keibabook_race_id の両方が渡される
        scraper.scrape_danwa.assert_called_once_with("202405010511", "202401010111")

    def test_collect_danwa_partial_failure(self) -> None:
        """1 レース分の失敗で全体が止まらず、成功分のみ収集される."""
        scraper = MagicMock()
        entry = MagicMock(race_id="202405010512", horse_number=1)

        scraper.scrape_danwa = AsyncMock(side_effect=[Exception("timeout"), [entry]])

        targets = [
            ("202405010511", "202401010111"),
            ("202405010512", "202401010112"),
        ]
        result = asyncio.run(_collect_keibabook_danwa(scraper, targets))

        assert len(result) == 1
        assert result[0] is entry


class TestSaveTrainingToDb:
    """_save_training_to_db のテスト."""

    def test_save_training_to_db_success(self) -> None:
        """正常に調教データを保存できる."""
        entries = [
            MagicMock(
                race_id="202405010511",
                horse_number=1,
                training_brief="一息入るも上々",
                training_analysis="スピード感のある走り",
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
            upserted = _save_training_to_db(entries)

            assert upserted == 1
            call_args = conn.execute.call_args
            sql_text = str(call_args[0][0])
            assert "training_brief" in sql_text
            assert "training_analysis" in sql_text
            assert "ON CONFLICT" in sql_text

    def test_save_training_to_db_empty(self) -> None:
        """エントリが空の場合は0を返す."""
        assert _save_training_to_db([]) == 0


class TestSaveSpeedFigureToDb:
    """_save_speed_figure_to_db のテスト."""

    def test_save_speed_figure_to_db_success(self) -> None:
        """正常にスピード指数を保存できる."""
        entries = [
            MagicMock(race_id="202405010511", horse_number=1, speed_figure=78.38),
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
            updated = _save_speed_figure_to_db(entries)

            assert updated == 1
            call_args = conn.execute.call_args
            sql_text = str(call_args[0][0])
            assert "post_speed_figure_nishida" in sql_text

    def test_save_speed_figure_to_db_empty(self) -> None:
        """エントリが空の場合は0を返す."""
        assert _save_speed_figure_to_db([]) == 0


class TestGetRaceIdsMissingSpeedFigure:
    """_get_race_ids_missing_speed_figure のテスト."""

    def test_get_race_ids_missing_speed_figure_setup(self) -> None:
        """setup=True の場合は全期間を対象とする."""
        engine = MagicMock()
        conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=conn)
        cm.__exit__ = MagicMock(return_value=False)
        engine.connect.return_value = cm

        rows = [("202405010511", "2401010111")]
        result = MagicMock()
        result.fetchall.return_value = rows
        conn.execute.return_value = result

        with patch(
            "jvstable.infra.database.create_engine_from_env", return_value=engine
        ):
            targets = _get_race_ids_missing_speed_figure(setup=True)

            assert targets == [("202405010511", "2401010111")]
            call_args = conn.execute.call_args
            sql_text = str(call_args[0][0])
            assert "v_race_external_ids" in sql_text
            assert "post_speed_figure_nishida" in sql_text
            assert "INTERVAL" not in sql_text

    def test_get_race_ids_missing_speed_figure_daily(self) -> None:
        """setup=False の場合は ±3 日間を対象とする."""
        engine = MagicMock()
        conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=conn)
        cm.__exit__ = MagicMock(return_value=False)
        engine.connect.return_value = cm

        rows = [("202405010511", "2401010111")]
        result = MagicMock()
        result.fetchall.return_value = rows
        conn.execute.return_value = result

        with patch(
            "jvstable.infra.database.create_engine_from_env", return_value=engine
        ):
            targets = _get_race_ids_missing_speed_figure(setup=False)

            assert targets == [("202405010511", "2401010111")]
            call_args = conn.execute.call_args
            sql_text = str(call_args[0][0])
            assert "INTERVAL '3 days'" in sql_text

    def test_get_race_ids_missing_speed_figure_force(self) -> None:
        """force=True の場合は IS NULL フィルタが除外される."""
        engine = MagicMock()
        conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=conn)
        cm.__exit__ = MagicMock(return_value=False)
        engine.connect.return_value = cm

        rows = [("202405010511", "2401010111")]
        result = MagicMock()
        result.fetchall.return_value = rows
        conn.execute.return_value = result

        with patch(
            "jvstable.infra.database.create_engine_from_env", return_value=engine
        ):
            targets = _get_race_ids_missing_speed_figure(setup=True, force=True)

            assert targets == [("202405010511", "2401010111")]
            sql_text = str(conn.execute.call_args[0][0])
            # force=True では IS NULL や race_entries JOIN が含まれない
            assert "IS NULL" not in sql_text
            assert "v_race_external_ids" in sql_text


class TestCollectKeibabookTraining:
    """_collect_keibabook_training のテスト."""

    def test_collect_training_success(self) -> None:
        """調教データを収集して返す."""
        scraper = MagicMock()
        entry = MagicMock(
            race_id="202405010511",
            horse_number=1,
            training_brief="一息入るも上々",
        )
        scraper.scrape_training = AsyncMock(return_value=[entry])

        targets = [("202405010511", "202401010111")]
        result = asyncio.run(_collect_keibabook_training(scraper, targets))

        assert len(result) == 1
        scraper.scrape_training.assert_called_once_with("202405010511", "202401010111")

    def test_collect_training_partial_failure(self) -> None:
        """1 レース分の失敗で全体が止まらない."""
        scraper = MagicMock()
        entry = MagicMock(race_id="202405010512", horse_number=1)
        scraper.scrape_training = AsyncMock(side_effect=[Exception("timeout"), [entry]])

        targets = [
            ("202405010511", "202401010111"),
            ("202405010512", "202401010112"),
        ]
        result = asyncio.run(_collect_keibabook_training(scraper, targets))

        assert len(result) == 1


class TestCollectNishidaSpeedFigure:
    """_collect_nishida_speed_figure のテスト."""

    def test_collect_speed_figure_success(self) -> None:
        """スピード指数を収集して返す."""
        scraper = MagicMock()
        entry = MagicMock(race_id="202405010511", horse_number=1, speed_figure=78.38)
        scraper.scrape_speed_figure = AsyncMock(return_value=[entry])

        targets = [("202405010511", "2401010111")]
        result = asyncio.run(_collect_nishida_speed_figure(scraper, targets))

        assert len(result) == 1
        scraper.scrape_speed_figure.assert_called_once_with(
            "202405010511", "2401010111"
        )

    def test_collect_speed_figure_partial_failure(self) -> None:
        """1 レース分の失敗で全体が止まらない."""
        scraper = MagicMock()
        entry = MagicMock(race_id="202405010512", horse_number=1, speed_figure=65.0)
        scraper.scrape_speed_figure = AsyncMock(
            side_effect=[Exception("timeout"), [entry]]
        )

        targets = [
            ("202405010511", "2401010111"),
            ("202405010512", "2401010112"),
        ]
        result = asyncio.run(_collect_nishida_speed_figure(scraper, targets))

        assert len(result) == 1
