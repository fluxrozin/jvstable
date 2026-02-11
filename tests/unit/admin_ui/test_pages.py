"""ルートハンドラのユニットテスト."""

from __future__ import annotations

from pathlib import Path


class TestTemplateFiles:
    """テンプレートファイルの存在確認テスト."""

    _templates_dir = Path("src/jvstable/admin_ui/templates")

    def test_base_template_exists(self) -> None:
        """base.html テンプレートが存在する."""
        assert (self._templates_dir / "base.html").exists()

    def test_dashboard_template_exists(self) -> None:
        """dashboard.html テンプレートが存在する."""
        assert (self._templates_dir / "dashboard.html").exists()

    def test_operations_template_exists(self) -> None:
        """operations.html テンプレートが存在する."""
        assert (self._templates_dir / "operations.html").exists()

    def test_error_logs_template_exists(self) -> None:
        """error_logs.html テンプレートが存在する."""
        assert (self._templates_dir / "error_logs.html").exists()

    def test_logs_template_exists(self) -> None:
        """logs.html テンプレートが存在する."""
        assert (self._templates_dir / "logs.html").exists()


class TestPartialTemplates:
    """パーシャルテンプレートの存在確認テスト."""

    _partials_dir = Path("src/jvstable/admin_ui/templates/partials")

    def test_record_counts_partial_exists(self) -> None:
        """record_counts パーシャルが存在する."""
        assert (self._partials_dir / "record_counts.html").exists()

    def test_ghost_stats_partial_exists(self) -> None:
        """ghost_stats パーシャルが存在する."""
        assert (self._partials_dir / "ghost_stats.html").exists()

    def test_running_commands_partial_exists(self) -> None:
        """running_commands パーシャルが存在する."""
        assert (self._partials_dir / "running_commands.html").exists()

    def test_db_metrics_partial_exists(self) -> None:
        """db_metrics パーシャルが存在する."""
        assert (self._partials_dir / "db_metrics.html").exists()

    def test_error_log_entries_partial_exists(self) -> None:
        """error_log_entries パーシャルが存在する."""
        assert (self._partials_dir / "error_log_entries.html").exists()

    def test_log_entries_partial_exists(self) -> None:
        """log_entries パーシャルが存在する."""
        assert (self._partials_dir / "log_entries.html").exists()
