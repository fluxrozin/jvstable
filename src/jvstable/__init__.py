"""jvstable パッケージ."""

# パッケージ内のどのモジュールが最初に import されても .env が読み込まれるようにする。
# エントリポイント（CLI, admin_ui, api, alembic, テスト）ごとに個別追加する必要がなくなる。
import jvstable._env  # noqa: F401
