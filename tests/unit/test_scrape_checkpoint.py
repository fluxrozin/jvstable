"""scraping.checkpoint の単体テスト."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from jvstable.scraping.checkpoint import ScrapeCheckpoint
from jvstable.scraping.sites.keibabook import DanwaEntry, TrainingEntry
from jvstable.scraping.sites.netkeiba import RaceNameEntry
from jvstable.scraping.sites.nishida import SpeedFigureEntry


class TestScrapeCheckpointRaceNames:
    """レース名エントリーの書き出し・読み込みテスト."""

    def test_round_trip(self, tmp_path: Path) -> None:
        """書き出したレース名エントリーを正しく復元できる."""
        cp = ScrapeCheckpoint(base_dir=tmp_path)
        entries = [
            RaceNameEntry(netkeiba_race_id="202405010511", race_name="テスト杯"),
            RaceNameEntry(netkeiba_race_id="202405010512", race_name="サンプル賞"),
        ]

        cp.append_race_names(entries)
        loaded = cp.load_race_names()

        assert len(loaded) == 2
        assert loaded[0].netkeiba_race_id == "202405010511"
        assert loaded[0].race_name == "テスト杯"
        assert loaded[1].netkeiba_race_id == "202405010512"
        assert loaded[1].race_name == "サンプル賞"

    def test_incremental_append(self, tmp_path: Path) -> None:
        """複数回の append で追記される."""
        cp = ScrapeCheckpoint(base_dir=tmp_path)
        cp.append_race_names([RaceNameEntry(netkeiba_race_id="001", race_name="R1")])
        cp.append_race_names([RaceNameEntry(netkeiba_race_id="002", race_name="R2")])

        loaded = cp.load_race_names()
        assert len(loaded) == 2

    def test_load_empty(self, tmp_path: Path) -> None:
        """ファイルが存在しない場合は空リストを返す."""
        cp = ScrapeCheckpoint(base_dir=tmp_path)
        assert cp.load_race_names() == []


class TestScrapeCheckpointDanwa:
    """談話エントリーの書き出し・読み込みテスト."""

    def test_round_trip(self, tmp_path: Path) -> None:
        """書き出した談話エントリーを正しく復元できる."""
        cp = ScrapeCheckpoint(base_dir=tmp_path)
        entries = [
            DanwaEntry(
                race_id="202405010511",
                horse_number=1,
                discourse_evaluation="◎",
                stable_comment_source="keibabook",
                stable_comment="好調",
                stable_comment_date=date(2024, 5, 1),
            ),
        ]

        cp.append_danwa(entries)
        loaded = cp.load_danwa()

        assert len(loaded) == 1
        assert loaded[0].race_id == "202405010511"
        assert loaded[0].horse_number == 1
        assert loaded[0].discourse_evaluation == "◎"
        assert loaded[0].stable_comment_date == date(2024, 5, 1)

    def test_none_date(self, tmp_path: Path) -> None:
        """stable_comment_date が None の場合も正しく復元できる."""
        cp = ScrapeCheckpoint(base_dir=tmp_path)
        entries = [
            DanwaEntry(
                race_id="202405010511",
                horse_number=2,
                discourse_evaluation=None,
                stable_comment_source=None,
                stable_comment=None,
                stable_comment_date=None,
            ),
        ]

        cp.append_danwa(entries)
        loaded = cp.load_danwa()

        assert len(loaded) == 1
        assert loaded[0].stable_comment_date is None
        assert loaded[0].discourse_evaluation is None


class TestScrapeCheckpointTraining:
    """調教エントリーの書き出し・読み込みテスト."""

    def test_round_trip(self, tmp_path: Path) -> None:
        """書き出した調教エントリーを正しく復元できる."""
        cp = ScrapeCheckpoint(base_dir=tmp_path)
        entries = [
            TrainingEntry(
                race_id="202405010511",
                horse_number=3,
                training_brief="一息入るも上々",
                training_analysis="スピード感のある走り",
            ),
        ]

        cp.append_training(entries)
        loaded = cp.load_training()

        assert len(loaded) == 1
        assert loaded[0].race_id == "202405010511"
        assert loaded[0].training_brief == "一息入るも上々"


class TestScrapeCheckpointSpeedFigure:
    """スピード指数エントリーの書き出し・読み込みテスト."""

    def test_round_trip(self, tmp_path: Path) -> None:
        """書き出したスピード指数エントリーを正しく復元できる."""
        cp = ScrapeCheckpoint(base_dir=tmp_path)
        entries = [
            SpeedFigureEntry(
                race_id="202405010511",
                horse_number=5,
                speed_figure=78.38,
            ),
        ]

        cp.append_speed_figure(entries)
        loaded = cp.load_speed_figure()

        assert len(loaded) == 1
        assert loaded[0].race_id == "202405010511"
        assert loaded[0].horse_number == 5
        assert loaded[0].speed_figure == 78.38


class TestScrapeCheckpointCounts:
    """counts メソッドのテスト."""

    def test_counts_empty(self, tmp_path: Path) -> None:
        """データがない場合は空辞書を返す."""
        cp = ScrapeCheckpoint(base_dir=tmp_path)
        assert cp.counts() == {}

    def test_counts_with_data(self, tmp_path: Path) -> None:
        """データがある場合はファイル名と件数を返す."""
        cp = ScrapeCheckpoint(base_dir=tmp_path)
        cp.append_race_names(
            [
                RaceNameEntry(netkeiba_race_id="001", race_name="R1"),
                RaceNameEntry(netkeiba_race_id="002", race_name="R2"),
            ]
        )
        cp.append_speed_figure(
            [SpeedFigureEntry(race_id="001", horse_number=1, speed_figure=70.0)]
        )

        counts = cp.counts()
        assert counts["race_names.jsonl"] == 2
        assert counts["speed_figure.jsonl"] == 1
        assert "danwa.jsonl" not in counts


class TestScrapeCheckpointCleanup:
    """cleanup メソッドのテスト."""

    def test_cleanup_removes_files(self, tmp_path: Path) -> None:
        """cleanup でチェックポイントファイルが削除される."""
        cp = ScrapeCheckpoint(base_dir=tmp_path)
        cp.append_race_names([RaceNameEntry(netkeiba_race_id="001", race_name="R1")])
        cp.append_danwa(
            [
                DanwaEntry(
                    race_id="001",
                    horse_number=1,
                    discourse_evaluation="○",
                    stable_comment_source="kb",
                    stable_comment="良い",
                )
            ]
        )

        assert cp.has_data()

        cp.cleanup()

        assert not cp.has_data()
        assert cp.load_race_names() == []
        assert cp.load_danwa() == []

    def test_cleanup_idempotent(self, tmp_path: Path) -> None:
        """cleanup を2回呼んでもエラーにならない."""
        cp = ScrapeCheckpoint(base_dir=tmp_path)
        cp.cleanup()
        cp.cleanup()


class TestScrapeCheckpointHasData:
    """has_data メソッドのテスト."""

    def test_no_data(self, tmp_path: Path) -> None:
        """データがない場合は False を返す."""
        cp = ScrapeCheckpoint(base_dir=tmp_path)
        assert not cp.has_data()

    def test_with_data(self, tmp_path: Path) -> None:
        """データがある場合は True を返す."""
        cp = ScrapeCheckpoint(base_dir=tmp_path)
        cp.append_speed_figure(
            [SpeedFigureEntry(race_id="001", horse_number=1, speed_figure=70.0)]
        )
        assert cp.has_data()
