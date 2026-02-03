"""基盤モジュール群（database, retry）を提供する core パッケージ.

JRAVanAPI は外部システム（JV-Link COM）との接続を担当するため、
infra/ パッケージに移動した。後方互換性のため、ここから再エクスポートする。
"""

from jvstable.core.database import (
    create_engine_from_env,
    create_engine_from_env_for_test,
    create_test_database,
    drop_test_database,
    get_db_connection_string,
    get_etl_watermark,
    get_max_race_date,
    get_pg8000_connection,
    get_test_database_name,
    init_database_schema,
    refresh_all_statistics,
    refresh_pedigree_closure,
    run_sql_file,
    seed_code_masters,
    set_etl_watermark,
)
from jvstable.core.retry import with_retry

# 後方互換性のため infra から再エクスポート
from jvstable.infra import JRAVanAPI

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
    "get_test_database_name",
    "init_database_schema",
    "refresh_all_statistics",
    "refresh_pedigree_closure",
    "run_sql_file",
    "seed_code_masters",
    "set_etl_watermark",
    # jra_api（infra から再エクスポート）
    "JRAVanAPI",
    # retry
    "with_retry",
]
