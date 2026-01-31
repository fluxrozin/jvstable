"""database モジュールの単体テスト."""

from __future__ import annotations

from unittest.mock import MagicMock

from jvstable.database import refresh_pedigree_closure


def test_refresh_pedigree_closure_calls_procedure() -> None:
    """refresh_pedigree_closure: ストアドプロシージャ refresh_pedigree_closure() を呼び出す."""
    engine = MagicMock()
    conn = MagicMock()
    cm = MagicMock()
    cm.__enter__.return_value = conn
    cm.__exit__.return_value = None
    engine.begin.return_value = cm

    refresh_pedigree_closure(engine)

    engine.begin.assert_called_once()
    conn.execute.assert_called_once()
    call_args = conn.execute.call_args[0][0]
    assert "CALL refresh_pedigree_closure()" in str(call_args)
