"""環境変数の初期化.

アプリケーションのエントリポイント（CLI, Alembic, テスト）で
``import jvstable._env`` するだけで .env ファイルが読み込まれる。

明示的に呼び出したい場合は ``load_project_env()`` を使用する::

    from jvstable._env import load_project_env
    load_project_env()
"""

from pathlib import Path

from dotenv import load_dotenv

# pyproject.toml がある階層 = プロジェクトルート
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

_loaded = False


def load_project_env() -> None:
    """プロジェクトルートの .env ファイルを読み込む.

    既に呼び出し済みの場合は何もしない（冪等）。
    override=False（既定）のため、OS 環境変数で既に設定されている値は上書きしない。
    """
    global _loaded  # noqa: PLW0603
    if _loaded:
        return
    _loaded = True

    load_dotenv(dotenv_path=PROJECT_ROOT / ".env")


# モジュールインポート時に自動実行
load_project_env()
