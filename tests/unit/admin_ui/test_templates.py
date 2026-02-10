"""admin_ui.templates_config モジュールの単体テスト."""

from __future__ import annotations


class TestTemplatesConfig:
    """admin_ui.templates_config のテスト."""

    def test_templates_import(self) -> None:
        """templates_configモジュールをインポートできる."""
        from jvstable.admin_ui import templates_config

        assert templates_config.templates is not None
