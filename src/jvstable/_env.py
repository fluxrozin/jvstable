"""環境変数の初期化.

アプリケーションのエントリポイント（CLI, Alembic, テスト）で
``import jvstable._env`` するだけで .env ファイルが読み込まれる。

明示的に呼び出したい場合は ``load_project_env()`` を使用する::

    from jvstable._env import load_project_env
    load_project_env()
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# pyproject.toml がある階層 = プロジェクトルート
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

_loaded = False


def load_project_env() -> None:
    """プロジェクトの .env ファイルを読み込む.

    JVSTABLE_ENV 環境変数に応じて環境別 .env ファイルを優先的に読み込む。
    既に呼び出し済みの場合は何もしない（冪等）。

    読み込み順:
        1. ``.env.{JVSTABLE_ENV}`` — 環境固有の設定（存在する場合のみ）
        2. ``.env`` — 共通設定（環境別で未定義の変数のみ反映）
    """
    global _loaded  # noqa: PLW0603
    if _loaded:
        return
    _loaded = True

    env_name = os.getenv("JVSTABLE_ENV", "development")
    env_specific = PROJECT_ROOT / f".env.{env_name}"
    env_default = PROJECT_ROOT / ".env"

    # 環境別 .env を先に読む（存在する場合のみ）
    if env_specific.exists():
        load_dotenv(dotenv_path=env_specific)

    # 共通 .env を読む（override=False なので環境別で設定済みの変数は上書きしない）
    load_dotenv(dotenv_path=env_default)


# モジュールインポート時に自動実行
load_project_env()
