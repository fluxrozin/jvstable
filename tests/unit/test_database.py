"""database モジュールの単体テスト."""

from __future__ import annotations

from datetime import date, datetime, timezone
from unittest.mock import MagicMock, patch

from jvstable.infra.database import (
    format_duration,
    get_db_connection_string,
    get_etl_watermark,
    get_max_race_date,
    get_test_database_name,
    refresh_jockey_transfers,
    refresh_pedigree_closure,
    refresh_training_record_race_ids,
    set_etl_watermark,
)


def test_get_db_connection_string() -> None:
    """get_db_connection_string: pg8000 用の接続文字列を返す."""
    s = get_db_connection_string(
        host="db.example.com",
        port=5433,
        database="mydb",
        user="myuser",
        password="mypass",
    )
    assert "postgresql+pg8000://" in s
    assert "myuser:mypass@db.example.com:5433/mydb" in s


def test_get_test_database_name_default() -> None:
    """get_test_database_name: DB_NAME が jvstable_db のとき jvstable_db_test を返す."""
    with patch.dict("os.environ", {"DB_NAME": "jvstable_db"}, clear=False):
        name = get_test_database_name()
    assert name == "jvstable_db_test"


def test_get_test_database_name_from_env() -> None:
    """get_test_database_name: DB_NAME が設定されていればその値に _test を付ける."""
    with patch.dict("os.environ", {"DB_NAME": "custom_db"}, clear=False):
        name = get_test_database_name()
    assert name == "custom_db_test"


def test_refresh_pedigree_closure_calls_procedure() -> None:
    """refresh_pedigree_closure: プロシージャ定義を適用したうえで CALL する（デフォルト4代）。"""
    engine = MagicMock()
    conn = MagicMock()
    cm = MagicMock()
    cm.__enter__.return_value = conn
    cm.__exit__.return_value = None
    engine.begin.return_value = cm

    refresh_pedigree_closure(engine)

    engine.begin.assert_called_once()
    assert conn.execute.call_count == 2
    first_sql = str(conn.execute.call_args_list[0][0][0])
    second_sql = str(conn.execute.call_args_list[1][0][0])
    assert "refresh_pedigree_closure(p_max_generation INTEGER DEFAULT 4)" in first_sql
    assert "CALL refresh_pedigree_closure(:gen)" in second_sql
    assert conn.execute.call_args_list[1][0][1] == {"gen": 4}


def test_refresh_pedigree_closure_calls_procedure_with_generations() -> None:
    """refresh_pedigree_closure(engine, 5): CALL に 5 を渡す."""
    engine = MagicMock()
    conn = MagicMock()
    cm = MagicMock()
    cm.__enter__.return_value = conn
    cm.__exit__.return_value = None
    engine.begin.return_value = cm

    refresh_pedigree_closure(engine, generations=5)

    assert conn.execute.call_args_list[1][0][1] == {"gen": 5}


def test_refresh_pedigree_closure_calls_procedure_with_3_generations() -> None:
    """refresh_pedigree_closure(engine, 3): CALL に 3 を渡す（horsesの非正規化カラムのみ使用）."""
    engine = MagicMock()
    conn = MagicMock()
    cm = MagicMock()
    cm.__enter__.return_value = conn
    cm.__exit__.return_value = None
    engine.begin.return_value = cm

    refresh_pedigree_closure(engine, generations=3)

    assert conn.execute.call_args_list[1][0][1] == {"gen": 3}


def test_refresh_jockey_transfers_calls_procedure() -> None:
    """refresh_jockey_transfers: プロシージャ定義を適用したうえで CALL する."""
    engine = MagicMock()
    conn = MagicMock()
    cm = MagicMock()
    cm.__enter__.return_value = conn
    cm.__exit__.return_value = None
    engine.begin.return_value = cm

    refresh_jockey_transfers(engine)

    engine.begin.assert_called_once()
    assert conn.execute.call_count == 2
    first_sql = str(conn.execute.call_args_list[0][0][0])
    second_sql = str(conn.execute.call_args_list[1][0][0])
    assert "CREATE OR REPLACE PROCEDURE refresh_jockey_transfers()" in first_sql
    assert "CALL refresh_jockey_transfers()" in second_sql


def test_refresh_training_record_race_ids_batch_update() -> None:
    """refresh_training_record_race_ids: Python側でバッチ更新を実行し進捗をログ出力する."""
    engine = MagicMock()
    conn = MagicMock()
    cm = MagicMock()
    cm.__enter__.return_value = conn
    cm.__exit__.return_value = None
    engine.begin.return_value = cm
    # rowcount が 0 を返す（更新対象なし → 1回で終了）
    conn.execute.return_value.rowcount = 0

    refresh_training_record_race_ids(engine)

    # begin() が呼ばれる（バッチ処理）
    engine.begin.assert_called_once()
    # SET LOCAL work_mem と UPDATE の2回実行
    assert conn.execute.call_count == 2
    first_sql = str(conn.execute.call_args_list[0][0][0])
    second_sql = str(conn.execute.call_args_list[1][0][0])
    assert "SET LOCAL work_mem" in first_sql
    assert "UPDATE training_records" in second_sql


def test_get_max_race_date_empty() -> None:
    """get_max_race_date: races が空のとき None を返す."""
    conn = MagicMock()
    conn.execute.return_value.fetchone.return_value = (None,)

    result = get_max_race_date(conn)
    assert result is None


def test_get_max_race_date_returns_date() -> None:
    """get_max_race_date: MAX(date) を date で返す."""
    conn = MagicMock()
    conn.execute.return_value.fetchone.return_value = (date(2025, 2, 3),)

    result = get_max_race_date(conn)
    assert result == date(2025, 2, 3)


def test_get_etl_watermark_missing() -> None:
    """get_etl_watermark: 該当 phase が無いとき None を返す."""
    conn = MagicMock()
    conn.execute.return_value.fetchone.return_value = None

    result = get_etl_watermark(conn, "masters")
    assert result is None


def test_get_etl_watermark_returns_datetime() -> None:
    """get_etl_watermark: last_fetched_at を返す."""
    conn = MagicMock()
    ts = datetime(2025, 2, 3, 12, 0, 0, tzinfo=timezone.utc)
    conn.execute.return_value.fetchone.return_value = (ts,)

    result = get_etl_watermark(conn, "masters")
    assert result == ts


def test_set_etl_watermark_executes_upsert() -> None:
    """set_etl_watermark: INSERT ... ON CONFLICT を実行する."""
    conn = MagicMock()
    ts = datetime(2025, 2, 3, 12, 0, 0, tzinfo=timezone.utc)

    set_etl_watermark(conn, "masters", ts)

    conn.execute.assert_called_once()
    call_args = conn.execute.call_args
    statement = call_args[0][0]
    params = call_args[0][1] if len(call_args[0]) > 1 else call_args[1]
    assert "etl_watermarks" in str(statement)
    assert params["phase"] == "masters"
    assert params["last_fetched_at"] == ts


# --- format_duration テスト ---


def test_format_duration_seconds_only() -> None:
    """format_duration: 秒のみの場合."""
    assert format_duration(0) == "0秒"
    assert format_duration(1) == "1秒"
    assert format_duration(45) == "45秒"
    assert format_duration(59.9) == "59秒"


def test_format_duration_minutes_and_seconds() -> None:
    """format_duration: 分と秒の場合."""
    assert format_duration(60) == "1分"
    assert format_duration(65) == "1分5秒"
    assert format_duration(125) == "2分5秒"
    assert format_duration(3599) == "59分59秒"


def test_format_duration_hours() -> None:
    """format_duration: 時間を含む場合."""
    assert format_duration(3600) == "1時間"
    assert format_duration(3661) == "1時間1分1秒"
    assert format_duration(7200) == "2時間"
    assert format_duration(7325) == "2時間2分5秒"


def test_format_duration_days() -> None:
    """format_duration: 日を含む場合."""
    assert format_duration(86400) == "1日"
    assert format_duration(90061) == "1日1時間1分1秒"
    assert format_duration(172800) == "2日"
    assert format_duration(176525) == "2日1時間2分5秒"
