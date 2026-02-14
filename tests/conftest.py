"""pytest 共通 fixture とマーカー."""

from __future__ import annotations

import importlib
import logging
from collections.abc import Iterator
from pathlib import Path

import pytest


def pytest_configure(config: pytest.Config) -> None:
    """integration マーカーを登録."""
    config.addinivalue_line(
        "markers",
        "integration: 結合テスト（PostgreSQL 接続が必要、DB 未設定時はスキップ）",
    )


# add_log_file_handler をインポートしている CLI モジュール一覧。
# cli/__init__.py が同名関数をエクスポートしているため、
# monkeypatch.setattr のドット区切り文字列では正しく解決できない。
# importlib.import_module で明示的にモジュールを取得する必要がある。
_CLI_MODULES_WITH_LOG_HANDLER = (
    "jvstable.cli._common",
    "jvstable.cli.init_db",
    "jvstable.cli.load_data",
    "jvstable.cli.scrape",
    "jvstable.cli.realtime",
    "jvstable.cli.audit",
    "jvstable.cli.seed",
    "jvstable.cli.check_stubs",
)


@pytest.fixture(autouse=True)
def _no_file_logging(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """テスト中は add_log_file_handler を無効化する.

    CLI コマンドは add_log_file_handler() を呼んでルートロガーに
    FileHandler（logs/jvstable.log 等）を追加する。テスト中に本番用
    ログファイルへ書き込むのを防ぐため、全インポート先で無効化する。
    テスト終了後にはフォールバックとして FileHandler を除去する。
    """
    _noop = lambda *_a, **_kw: None  # noqa: E731
    for mod_path in _CLI_MODULES_WITH_LOG_HANDLER:
        try:
            mod = importlib.import_module(mod_path)
            if hasattr(mod, "add_log_file_handler"):
                monkeypatch.setattr(mod, "add_log_file_handler", _noop)
        except ImportError:
            pass

    yield

    # フォールバック: パッチをすり抜けた FileHandler を除去する
    root = logging.getLogger()
    for handler in root.handlers[:]:
        if isinstance(handler, logging.FileHandler):
            handler.close()
            root.removeHandler(handler)


@pytest.fixture(autouse=True)
def _no_real_progress_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """テスト中は進捗ファイルを一時ディレクトリにリダイレクトする.

    progress.py の _PROGRESS_DIR はプロジェクトルートの logs/ を指しているため、
    テストで save_progress_run 等が呼ばれると本番用の load_progress.json に
    書き込まれてしまう。全テストで一時ディレクトリにリダイレクトすることで、
    本番データとの混在を防ぐ。
    """
    monkeypatch.setattr("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path)


@pytest.fixture(scope="session")
def db_engine():
    """
    結合テスト用 DB エンジン.

    テスト開始前にテスト用 DB を自動作成し、終了後に自動削除する。
    本番用 DB 名（DB_NAME）に _test を付けた DB を使用する。
    postgres への接続に失敗した場合はスキップする。
    """
    engine = None
    try:
        from sqlalchemy import text

        from jvstable.infra.database import (
            create_engine_from_env_for_test,
            create_test_database,
            drop_test_database,
        )

        create_test_database()
        engine = create_engine_from_env_for_test()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        yield engine
    except Exception as e:
        pytest.skip(
            f"結合テスト用 PostgreSQL に接続できません（.env の DB_* を確認）: {e}"
        )
    finally:
        if engine is not None:
            engine.dispose()
        try:
            from jvstable.infra.database import drop_test_database

            drop_test_database()
        except Exception:
            pass
