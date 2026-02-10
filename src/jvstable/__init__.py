"""jvstable パッケージ."""

# 後方互換のため、infra パッケージの主要シンボルを re-export
from jvstable.core.retry import with_retry
from jvstable.infra.database import (
    create_engine_from_env,
    create_engine_from_env_for_test,
    create_test_database,
    drop_test_database,
    get_db_connection_string,
    get_etl_watermark,
    get_max_race_date,
    get_pg8000_connection,
    get_raw_connection,
    get_test_database_name,
    init_database_schema,
    refresh_all_statistics,
    refresh_pedigree_closure,
    run_sql_file,
    seed_code_masters,
    set_etl_watermark,
)

__all__ = [
    # database
    "create_engine_from_env",
    "create_engine_from_env_for_test",
    "create_test_database",
    "drop_test_database",
    "get_db_connection_string",
    "get_etl_watermark",
    "get_max_race_date",
    "get_pg8000_connection",
    "get_raw_connection",
    "get_test_database_name",
    "init_database_schema",
    "refresh_all_statistics",
    "refresh_pedigree_closure",
    "run_sql_file",
    "seed_code_masters",
    "set_etl_watermark",
    # retry
    "with_retry",
]


def hello() -> str:
    return "Hello from jvstable!"
