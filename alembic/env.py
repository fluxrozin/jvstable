"""Alembic 環境設定（M3-5 スキーマ変更・既存DB用）.

接続は .env の DB_* を使用する。プロジェクトルートで `alembic upgrade head` 等を実行すること。
"""

from pathlib import Path

from alembic import context  # type: ignore[attr-defined]

# プロジェクトルートで .env を読み込む（database モジュールが読む前に env を設定）
_project_root = Path(__file__).resolve().parent.parent

from dotenv import load_dotenv  # noqa: E402

load_dotenv(dotenv_path=_project_root / ".env")

from jvstable.infra.database import create_engine_from_env  # noqa: E402

config = context.config

if config.get_main_option("sqlalchemy.url", "").startswith("driver://"):
    engine = create_engine_from_env()
    config.set_main_option("sqlalchemy.url", str(engine.url))

target_metadata = None


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    connectable = create_engine_from_env()

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
        )

        with context.begin_transaction():
            context.run_migrations()


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode (SQL のみ生成、DB 接続なし)."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
