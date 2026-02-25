"""cli._common の単体テスト."""

from __future__ import annotations

from pathlib import Path

from jvstable.cli import _common


class TestCliCommonArchiveHelpers:
    """ログアーカイブ関連ヘルパーの動作を検証する."""

    def test_archives_existing_log_file(self, tmp_path: Path) -> None:
        """既存ログを archive/ へ退避し、退避先パスを返す."""
        logs_dir = tmp_path / "logs"
        logs_dir.mkdir()
        target = logs_dir / "scrape.log"
        target.write_text("old-log\n", encoding="utf-8")

        archived = _common._archive_existing_log_file(target)
        assert archived is not None
        assert archived.exists()
        assert archived.read_text(encoding="utf-8") == "old-log\n"
        assert not target.exists()

    def test_archive_existing_log_file_returns_none_when_missing(
        self, tmp_path: Path
    ) -> None:
        """対象ファイルが存在しない場合は None を返す."""
        logs_dir = tmp_path / "logs"
        logs_dir.mkdir()
        target = logs_dir / "missing.log"
        assert _common._archive_existing_log_file(target) is None

    def test_is_startup_archive_target(self, tmp_path: Path, monkeypatch) -> None:
        """管理対象 4 ログのみ起動時アーカイブ対象と判定する."""
        logs_dir = tmp_path / "logs"
        logs_dir.mkdir()
        monkeypatch.setattr(_common, "_LOGS_DIR", logs_dir)

        assert _common._is_startup_archive_target(logs_dir / "scrape.log")
        assert not _common._is_startup_archive_target(logs_dir / "custom.log")
        assert not _common._is_startup_archive_target(
            logs_dir / "archive" / "scrape.log"
        )
