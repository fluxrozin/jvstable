"""pytest 共通 fixture とマーカー."""

from __future__ import annotations

import jvstable._env  # noqa: F401  # テストプロセスでも .env を読み込む

import functools
import importlib
import logging
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

# xdist 並列実行時に init_database_schema を直列化するためのロックファイル。
# pg_partman によるパーティション大量作成が PostgreSQL の共有ロックテーブルを
# 圧迫するため、同時に 1 ワーカーだけが init_database_schema を実行できるようにする。
_SCHEMA_INIT_LOCK = Path(tempfile.gettempdir()) / "jvstable_init_schema.lock"


def pytest_configure(config: pytest.Config) -> None:
    """integration マーカーを登録し、xdist ワーカーでは init_database_schema を直列化する."""
    config.addinivalue_line(
        "markers",
        "integration: 結合テスト（PostgreSQL 接続が必要、DB 未設定時はスキップ）",
    )

    # xdist ワーカープロセスでのみパッチを適用する
    # （コントローラープロセスや -n 0 では workerinput が存在しない）
    if hasattr(config, "workerinput"):
        import filelock

        from jvstable.infra import database as db_mod

        original_init = db_mod.init_database_schema
        lock = filelock.FileLock(_SCHEMA_INIT_LOCK, timeout=600)

        @functools.wraps(original_init)
        def _serialized_init(*args: Any, **kwargs: Any) -> None:
            with lock:
                original_init(*args, **kwargs)

        db_mod.init_database_schema = _serialized_init  # type: ignore[assignment]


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


def _xdist_suffix(worker_id: str) -> str:
    """xdist ワーカー ID から DB サフィックスを返す.

    シリアル実行（``-n 0`` またはオプション未指定）の場合 ``worker_id`` は
    ``"master"`` となるため、空文字（従来どおり _test のみ）を返す。
    並列実行の場合は ``"gw0"``, ``"gw1"`` 等の値が渡されるため、
    それをそのままサフィックスに使用する。
    """
    if worker_id == "master":
        return ""
    return worker_id


@pytest.fixture(scope="session")
def db_engine(worker_id: str):
    """
    結合テスト用 DB エンジン.

    テンプレート DB 方式でワーカーごとに独立した DB を作成する。
    テンプレート DB（スキーマ初期化済み）は最初のワーカーが作成し、
    PostgreSQL アドバイザリロックで排他制御する。
    各ワーカーは ``CREATE DATABASE ... TEMPLATE`` でテンプレートをコピーする
    ことで、高コストな init_database_schema を 1 回だけに抑える。

    xdist 並列実行時: jvstable_db_test_gw0, jvstable_db_test_gw1, ...
    シリアル実行時: jvstable_db_test（従来どおり）
    postgres への接続に失敗した場合はスキップする。
    """
    suffix = _xdist_suffix(worker_id)
    engine = None
    try:
        from sqlalchemy import text

        from jvstable.infra.database import (
            create_engine_from_env_for_test,
            create_test_database,
            create_test_database_from_template,
            drop_test_database,
            ensure_test_template_db,
        )

        if suffix:
            # 並列実行: テンプレート DB を使用
            template_name = ensure_test_template_db()
            create_test_database_from_template(suffix, template_name)
            engine = create_engine_from_env_for_test(suffix)
        else:
            # シリアル実行: 従来どおり
            create_test_database()
            engine = create_engine_from_env_for_test()
            from jvstable.infra.database import init_database_schema

            init_database_schema(engine)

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
            drop_test_database(suffix)
        except Exception:
            pass
