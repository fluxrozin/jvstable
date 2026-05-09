"""cli.scrape の単体テスト."""

from __future__ import annotations

import asyncio
from datetime import date
from unittest.mock import AsyncMock, MagicMock

from pytest_mock import MockerFixture

from jvstable.cli.scrape import (
    _build_site_config,
    _collect_keibabook_danwa,
    _collect_keibabook_training,
    _collect_netkeiba_race_names,
    _collect_nishida_speed_figure,
    _get_keibabook_targets,
    _get_netkeiba_target_dates,
    _get_nishida_targets,
    _run_scraping,
    _save_danwa_to_db,
    _save_race_names_to_db,
    _save_speed_figure_to_db,
    _save_training_to_db,
    scrape,
)
from jvstable.scraping.sites.keibabook import DanwaEntry


class TestBuildSiteConfig:
    """_build_site_config のテスト."""

    def test_build_site_config_netkeiba(self, mocker: MockerFixture) -> None:
        """netkeibaの設定を構築できる."""
        mock_config_cls = mocker.patch("jvstable.scraping.browser.BrowserConfig")
        mock_get_profile = mocker.patch("jvstable.scraping.profiles.get_profile")
        mock_apply = mocker.patch("jvstable.scraping.profiles.apply_profile_to_config")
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

    def test_build_site_config_keibabook(self, mocker: MockerFixture) -> None:
        """keibabookの設定を構築できる."""
        mock_config_cls = mocker.patch("jvstable.scraping.browser.BrowserConfig")
        mock_get_profile = mocker.patch("jvstable.scraping.profiles.get_profile")
        mocker.patch("jvstable.scraping.profiles.apply_profile_to_config")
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

    def test_save_race_names_to_db_success(self, mocker: MockerFixture) -> None:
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

        mocker.patch(
            "jvstable.infra.database.create_engine_from_env", return_value=engine
        )
        mock_logger = mocker.patch("jvstable.cli.scrape.logger")
        updated = _save_race_names_to_db(entries)  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]

        assert updated == 2
        assert conn.execute.call_count == 2
        mock_logger.info.assert_called_once()

    def test_save_race_names_to_db_empty(self) -> None:
        """エントリが空の場合は0を返す."""
        entries = []

        updated = _save_race_names_to_db(entries)

        assert updated == 0

    def test_save_race_names_to_db_uses_view(self, mocker: MockerFixture) -> None:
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

        mocker.patch(
            "jvstable.infra.database.create_engine_from_env", return_value=engine
        )
        _save_race_names_to_db(entries)  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]

        call_args = conn.execute.call_args
        sql_text = str(call_args[0][0])
        assert "v_race_external_ids" in sql_text
        assert "netkeiba_race_id" in sql_text
        # ビュー自体で CANCELLED はフィルタ済みのため、クエリに含まれない
        assert "CANCELLED" not in sql_text

    def test_save_race_names_to_db_partial_update(self, mocker: MockerFixture) -> None:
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

        mocker.patch(
            "jvstable.infra.database.create_engine_from_env", return_value=engine
        )
        updated = _save_race_names_to_db(entries)  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]

        assert updated == 1


class TestGetNetkeibaTargetDates:
    """_get_netkeiba_target_dates のテスト."""

    def test_force_true_returns_all_dates(self, mocker: MockerFixture) -> None:
        """force=True の場合は IS NULL フィルタなしで降順に日付を返す."""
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

        mocker.patch(
            "jvstable.infra.database.create_engine_from_env", return_value=engine
        )
        mock_logger = mocker.patch("jvstable.cli.scrape.logger")
        dates = _get_netkeiba_target_dates("2024-05-01", "2024-05-02", force=True)

        assert dates == [date(2024, 5, 2), date(2024, 5, 1)]
        sql_text = str(conn.execute.call_args[0][0])
        assert "DESC" in sql_text
        assert "IS NULL" not in sql_text
        mock_logger.info.assert_called_once()

    def test_force_false_filters_null(self, mocker: MockerFixture) -> None:
        """force=False の場合は race_name_netkeiba IS NULL のみ返す."""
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

        mocker.patch(
            "jvstable.infra.database.create_engine_from_env", return_value=engine
        )
        mock_logger = mocker.patch("jvstable.cli.scrape.logger")
        dates = _get_netkeiba_target_dates("2024-05-01", "2024-05-02", force=False)

        assert dates == [date(2024, 5, 1)]
        sql_text = str(conn.execute.call_args[0][0])
        assert "race_name_netkeiba IS NULL" in sql_text
        assert "DESC" in sql_text
        mock_logger.info.assert_called_once()

    def test_empty_result(self, mocker: MockerFixture) -> None:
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

        mocker.patch(
            "jvstable.infra.database.create_engine_from_env", return_value=engine
        )
        dates = _get_netkeiba_target_dates("2024-05-01", "2024-05-02")

        assert dates == []


class TestSaveDanwaToDb:
    """_save_danwa_to_db のテスト."""

    def test_save_danwa_to_db_success(self, mocker: MockerFixture) -> None:
        """正常に談話を保存できる."""
        entries = [
            DanwaEntry(
                race_id="202405010511",
                horse_number=1,
                kb_discourse_evaluation="好走",
                kb_stable_comment_source="keibabook",
                kb_stable_comment="コメント1",
            ),
            DanwaEntry(
                race_id="202405010511",
                horse_number=2,
                kb_discourse_evaluation="要注意",
                kb_stable_comment_source="keibabook",
                kb_stable_comment="コメント2",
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

        mocker.patch(
            "jvstable.infra.database.create_engine_from_env", return_value=engine
        )
        mock_logger = mocker.patch("jvstable.cli.scrape.logger")
        upserted = _save_danwa_to_db(entries)

        assert upserted == 2
        assert conn.execute.call_count == 2
        mock_logger.info.assert_called_once()

    def test_save_danwa_to_db_empty(self) -> None:
        """エントリが空の場合は0を返す."""
        entries = []

        upserted = _save_danwa_to_db(entries)

        assert upserted == 0

    def test_save_danwa_to_db_upsert(self, mocker: MockerFixture) -> None:
        """UPSERTで既存レコードを更新できる."""
        entries = [
            DanwaEntry(
                race_id="202405010511",
                horse_number=1,
                kb_discourse_evaluation="好走",
                kb_stable_comment_source="keibabook",
                kb_stable_comment="コメント1",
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

        mocker.patch(
            "jvstable.infra.database.create_engine_from_env", return_value=engine
        )
        upserted = _save_danwa_to_db(entries)

        assert upserted == 1
        call_args = conn.execute.call_args
        sql_text = str(call_args[0][0])
        assert "ON CONFLICT" in sql_text
        assert "kb_stable_comment" in sql_text


class TestGetKeibabookTargets:
    """_get_keibabook_targets のテスト."""

    def test_force_true_returns_all(self, mocker: MockerFixture) -> None:
        """force=True の場合は v_race_external_ids から全レースを返す."""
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

        mocker.patch(
            "jvstable.infra.database.create_engine_from_env", return_value=engine
        )
        mock_logger = mocker.patch("jvstable.cli.scrape.logger")
        targets = _get_keibabook_targets("2024-05-01", "2024-05-02", force=True)

        assert targets == [
            ("202405010511", "202401010111"),
            ("202405010512", "202401010112"),
        ]
        sql_text = str(conn.execute.call_args[0][0])
        assert "v_race_external_ids" in sql_text
        assert "HAVING" not in sql_text
        assert "kb_discourse_evaluation" not in sql_text
        mock_logger.info.assert_called_once()

    def test_force_false_uses_strict_kb_completion_condition(
        self, mocker: MockerFixture
    ) -> None:
        """force=False では kb_* 4項目の厳密判定SQLを使う."""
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

        mocker.patch(
            "jvstable.infra.database.create_engine_from_env", return_value=engine
        )
        mock_logger = mocker.patch("jvstable.cli.scrape.logger")
        targets = _get_keibabook_targets("2024-05-01", "2024-05-02", force=False)

        assert targets == [("202405010511", "202401010111")]
        sql_text = str(conn.execute.call_args[0][0])
        assert "HAVING" in sql_text
        assert "v_race_external_ids" in sql_text
        assert (
            "ON ex.race_id = re.race_id AND ex.horse_number = re.horse_number"
            in sql_text
        )
        assert "CASE " in sql_text
        assert "WHEN ex.kb_discourse_evaluation IS NOT NULL " in sql_text
        assert "AND ex.kb_stable_comment IS NOT NULL " in sql_text
        assert "AND ex.kb_training_brief IS NOT NULL " in sql_text
        assert "AND ex.kb_training_analysis IS NOT NULL " in sql_text
        assert "THEN re.horse_number END" in sql_text
        assert "COUNT(DISTINCT re.horse_number)" in sql_text
        assert "COUNT(DISTINCT CASE " in sql_text
        mock_logger.info.assert_called_once()

    def test_force_false_does_not_fall_back_to_row_existence_count(
        self, mocker: MockerFixture
    ) -> None:
        """force=False では ex.horse_number の存在数だけで判定しない."""
        engine = MagicMock()
        conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=conn)
        cm.__exit__ = MagicMock(return_value=False)
        engine.connect.return_value = cm

        result = MagicMock()
        result.fetchall.return_value = []
        conn.execute.return_value = result

        mocker.patch(
            "jvstable.infra.database.create_engine_from_env", return_value=engine
        )

        targets = _get_keibabook_targets("2024-05-01", "2024-05-02", force=False)

        assert targets == []
        sql_text = str(conn.execute.call_args[0][0])
        assert "COUNT(DISTINCT ex.horse_number)" not in sql_text
        assert "WHEN ex.kb_discourse_evaluation IS NOT NULL " in sql_text

    def test_empty_result(self, mocker: MockerFixture) -> None:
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

        mocker.patch(
            "jvstable.infra.database.create_engine_from_env", return_value=engine
        )
        targets = _get_keibabook_targets("2024-05-01", "2024-05-02")

        assert targets == []


class TestCollectNetkeibaRaceNames:
    """_collect_netkeiba_race_names のテスト."""

    def test_collect_race_names_success(self) -> None:
        """スクレイピング結果を収集して返す（DB 保存なし）."""
        scraper = MagicMock()
        mock_page = AsyncMock()
        scraper.browser.new_page = AsyncMock(return_value=mock_page)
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
        mock_page = AsyncMock()
        scraper.browser.new_page = AsyncMock(return_value=mock_page)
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
        mock_page = AsyncMock()
        scraper.browser.new_page = AsyncMock(return_value=mock_page)
        scraper.scrape_race_names = AsyncMock(return_value=[])

        dates = [date(2024, 5, 1)]
        result = asyncio.run(_collect_netkeiba_race_names(scraper, dates))

        assert result == []


class TestCollectKeibabookDanwa:
    """_collect_keibabook_danwa のテスト."""

    def test_collect_danwa_success(self) -> None:
        """スクレイピング結果を収集して返す（DB 保存なし）."""
        scraper = MagicMock()
        mock_page = AsyncMock()
        scraper.browser.new_page = AsyncMock(return_value=mock_page)
        entry1 = MagicMock(race_id="202405010511", horse_number=1)
        entry2 = MagicMock(race_id="202405010511", horse_number=2)

        scraper.scrape_danwa = AsyncMock(return_value=[entry1, entry2])

        targets = [("202405010511", "202401010111")]
        result = asyncio.run(_collect_keibabook_danwa(scraper, targets))

        assert len(result) == 2
        assert result[0] is entry1
        scraper.scrape_danwa.assert_called_once_with(
            "202405010511", "202401010111", page=mock_page
        )

    def test_collect_danwa_partial_failure(self) -> None:
        """1 レース分の失敗で全体が止まらず、成功分のみ収集される."""
        scraper = MagicMock()
        mock_page = AsyncMock()
        scraper.browser.new_page = AsyncMock(return_value=mock_page)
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

    def test_save_training_to_db_success(self, mocker: MockerFixture) -> None:
        """正常に調教データを保存できる."""
        entries = [
            MagicMock(
                race_id="202405010511",
                horse_number=1,
                kb_training_brief="一息入るも上々",
                kb_training_analysis="スピード感のある走り",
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

        mocker.patch(
            "jvstable.infra.database.create_engine_from_env", return_value=engine
        )
        upserted = _save_training_to_db(entries)  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]

        assert upserted == 1
        call_args = conn.execute.call_args
        sql_text = str(call_args[0][0])
        assert "kb_training_brief" in sql_text
        assert "kb_training_analysis" in sql_text
        assert "ON CONFLICT" in sql_text

    def test_save_training_to_db_empty(self) -> None:
        """エントリが空の場合は0を返す."""
        assert _save_training_to_db([]) == 0


class TestSaveSpeedFigureToDb:
    """_save_speed_figure_to_db のテスト."""

    def test_save_speed_figure_to_db_success(self, mocker: MockerFixture) -> None:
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

        mocker.patch(
            "jvstable.infra.database.create_engine_from_env", return_value=engine
        )
        updated = _save_speed_figure_to_db(entries)  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]

        assert updated == 1
        call_args = conn.execute.call_args
        sql_text = str(call_args[0][0])
        assert "post_speed_figure_nishida" in sql_text

    def test_save_speed_figure_to_db_empty(self) -> None:
        """エントリが空の場合は0を返す."""
        assert _save_speed_figure_to_db([]) == 0


class TestGetNishidaTargets:
    """_get_nishida_targets のテスト."""

    def test_force_true_returns_all(self, mocker: MockerFixture) -> None:
        """force=True の場合は v_race_external_ids から全レースを返す."""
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

        mocker.patch(
            "jvstable.infra.database.create_engine_from_env", return_value=engine
        )
        targets = _get_nishida_targets("2024-05-01", "2024-05-02", force=True)

        assert targets == [("202405010511", "2401010111")]
        sql_text = str(conn.execute.call_args[0][0])
        assert "v_race_external_ids" in sql_text
        assert "IS NULL" not in sql_text

    def test_force_false_filters_null(self, mocker: MockerFixture) -> None:
        """force=False の場合は post_speed_figure_nishida IS NULL のみ返す."""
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

        mocker.patch(
            "jvstable.infra.database.create_engine_from_env", return_value=engine
        )
        targets = _get_nishida_targets("2024-05-01", "2024-05-02", force=False)

        assert targets == [("202405010511", "2401010111")]
        sql_text = str(conn.execute.call_args[0][0])
        assert "post_speed_figure_nishida IS NULL" in sql_text

    def test_empty_result(self, mocker: MockerFixture) -> None:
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

        mocker.patch(
            "jvstable.infra.database.create_engine_from_env", return_value=engine
        )
        targets = _get_nishida_targets("2024-05-01", "2024-05-02")

        assert targets == []


class TestCollectKeibabookTraining:
    """_collect_keibabook_training のテスト."""

    def test_collect_training_success(self) -> None:
        """調教データを収集して返す."""
        scraper = MagicMock()
        mock_page = AsyncMock()
        scraper.browser.new_page = AsyncMock(return_value=mock_page)
        entry = MagicMock(
            race_id="202405010511",
            horse_number=1,
            kb_training_brief="一息入るも上々",
        )
        scraper.scrape_training = AsyncMock(return_value=[entry])

        targets = [("202405010511", "202401010111")]
        result = asyncio.run(_collect_keibabook_training(scraper, targets))

        assert len(result) == 1
        scraper.scrape_training.assert_called_once_with(
            "202405010511", "202401010111", page=mock_page
        )

    def test_collect_training_partial_failure(self) -> None:
        """1 レース分の失敗で全体が止まらない."""
        scraper = MagicMock()
        mock_page = AsyncMock()
        scraper.browser.new_page = AsyncMock(return_value=mock_page)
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
        mock_page = AsyncMock()
        scraper.browser.new_page = AsyncMock(return_value=mock_page)
        entry = MagicMock(race_id="202405010511", horse_number=1, speed_figure=78.38)
        scraper.scrape_speed_figure = AsyncMock(return_value=[entry])

        targets = [("202405010511", "2401010111")]
        result = asyncio.run(_collect_nishida_speed_figure(scraper, targets))

        assert len(result) == 1
        scraper.scrape_speed_figure.assert_called_once_with(
            "202405010511", "2401010111", page=mock_page
        )

    def test_collect_speed_figure_partial_failure(self) -> None:
        """1 レース分の失敗で全体が止まらない."""
        scraper = MagicMock()
        mock_page = AsyncMock()
        scraper.browser.new_page = AsyncMock(return_value=mock_page)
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


class TestScrapeNoResume:
    """--no-resume のテスト."""

    def test_scrape_passes_no_resume_to_run_scraping(
        self, mocker: MockerFixture
    ) -> None:
        """scrape() が no_resume を _run_scraping に伝搬する."""
        mocker.patch("jvstable.cli.scrape.add_log_file_handler")
        mock_run_scraping = mocker.patch(
            "jvstable.cli.scrape._run_scraping",
            new=AsyncMock(return_value=0),
        )

        rc = scrape(
            source="all",
            start_date="2024-01-01",
            end_date="2024-01-02",
            no_force=False,
            skip_vpn=True,
            no_resume=True,
            log_file=None,
            headless=True,
        )

        assert rc == 0
        mock_run_scraping.assert_awaited_once()
        call = mock_run_scraping.call_args
        assert call is not None
        assert call.args[-1] is True

    def test_scrape_reads_no_resume_from_env(self, mocker: MockerFixture) -> None:
        """CLI 引数未指定時は SCRAPE_NO_RESUME=1 を反映する."""
        mocker.patch("jvstable.cli.scrape.add_log_file_handler")
        mock_run_scraping = mocker.patch(
            "jvstable.cli.scrape._run_scraping",
            new=AsyncMock(return_value=0),
        )
        mocker.patch.dict("os.environ", {"SCRAPE_NO_RESUME": "1"})

        rc = scrape(
            source="all",
            start_date="2024-01-01",
            end_date="2024-01-02",
            no_force=False,
            skip_vpn=True,
            no_resume=False,
            log_file=None,
            headless=True,
        )

        assert rc == 0
        call = mock_run_scraping.call_args
        assert call is not None
        assert call.args[-1] is True

    def test_run_scraping_no_resume_cleans_checkpoint(
        self, mocker: MockerFixture
    ) -> None:
        """no_resume=True なら起動時にチェックポイントを削除する."""
        checkpoint = MagicMock()
        checkpoint.has_data.side_effect = [True, False]
        checkpoint.counts.return_value = {"race_names.jsonl": 2}
        mocker.patch(
            "jvstable.scraping.checkpoint.ScrapeCheckpoint",
            return_value=checkpoint,
        )
        flush_mock = mocker.patch("jvstable.cli.scrape._flush_checkpoint_to_db")
        mocker.patch("jvstable.cli.scrape._get_netkeiba_target_dates", return_value=[])
        mocker.patch("jvstable.cli.scrape._get_netkeiba_targets", return_value=[])
        mocker.patch("jvstable.cli.scrape._get_keibabook_targets", return_value=[])
        mocker.patch("jvstable.cli.scrape._get_nishida_targets", return_value=[])

        rc = asyncio.run(
            _run_scraping(
                source="all",
                rate_limit_sec=0.0,
                skip_vpn=True,
                headless=True,
                session_dir=None,
                start_date="2024-01-01",
                end_date="2024-01-02",
                force=True,
                enable_periodic_flush=True,
                no_resume=True,
            )
        )

        assert rc == 0
        checkpoint.cleanup.assert_called_once()
        flush_mock.assert_not_called()
