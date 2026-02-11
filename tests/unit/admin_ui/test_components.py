"""ルート・テンプレート設定のユニットテスト."""

from __future__ import annotations


class TestTemplatesConfig:
    """テンプレート設定のテスト."""

    def test_templates_config_importable(self) -> None:
        """templates_config モジュールがインポートできる."""
        from jvstable.admin_ui.templates_config import templates

        assert templates is not None

    def test_templates_directory(self) -> None:
        """テンプレートディレクトリが正しく設定されている."""
        from pathlib import Path

        templates_dir = Path("src/jvstable/admin_ui/templates")
        assert templates_dir.exists()
        assert (templates_dir / "base.html").exists()


class TestRoutesImport:
    """ルートモジュールのインポートテスト."""

    def test_dashboard_route_importable(self) -> None:
        """dashboard ルートがインポートできる."""
        from jvstable.admin_ui.routes.dashboard import router

        assert router is not None

    def test_operations_route_importable(self) -> None:
        """operations ルートがインポートできる."""
        from jvstable.admin_ui.routes.operations import router

        assert router is not None

    def test_error_logs_route_importable(self) -> None:
        """error_logs ルートがインポートできる."""
        from jvstable.admin_ui.routes.error_logs import router

        assert router is not None

    def test_logs_route_importable(self) -> None:
        """logs ルートがインポートできる."""
        from jvstable.admin_ui.routes.logs import router

        assert router is not None


class TestBaseTemplate:
    """base.html テンプレートのテスト."""

    def test_base_template_has_bootstrap(self) -> None:
        """base.html が Bootstrap（Bootswatch Flatly）を読み込んでいる."""
        from pathlib import Path

        base_html = Path("src/jvstable/admin_ui/templates/base.html").read_text(
            encoding="utf-8"
        )
        assert "bootswatch" in base_html or "bootstrap" in base_html

    def test_base_template_has_flatly_theme(self) -> None:
        """base.html が Flatly テーマを使用している."""
        from pathlib import Path

        base_html = Path("src/jvstable/admin_ui/templates/base.html").read_text(
            encoding="utf-8"
        )
        assert "flatly" in base_html

    def test_base_template_has_htmx(self) -> None:
        """base.html が HTMX を読み込んでいる."""
        from pathlib import Path

        base_html = Path("src/jvstable/admin_ui/templates/base.html").read_text(
            encoding="utf-8"
        )
        assert "htmx" in base_html

    def test_base_template_no_daisyui(self) -> None:
        """base.html が DaisyUI を読み込んでいない（Bootstrap に移行済み）."""
        from pathlib import Path

        base_html = Path("src/jvstable/admin_ui/templates/base.html").read_text(
            encoding="utf-8"
        )
        assert "daisyui" not in base_html

    def test_base_template_no_tailwind(self) -> None:
        """base.html が Tailwind CSS を読み込んでいない（Bootstrap に移行済み）."""
        from pathlib import Path

        base_html = Path("src/jvstable/admin_ui/templates/base.html").read_text(
            encoding="utf-8"
        )
        assert "tailwindcss" not in base_html
