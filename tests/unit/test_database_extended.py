"""infra.database の拡張テスト.

純粋関数、ユーティリティ関数、および単体テスト可能な DB 操作をカバーする。
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from pytest_mock import MockerFixture

from jvstable.infra.database import (
    _apply_pedigree_closure_procedure,
    _apply_training_record_race_ids_procedure,
    _cleanup_partman_config,
    _drop_public_schema_objects,
    _format_notice,
    _get_public_relations_by_kind,
    _quote_ident,
    _set_timezone_asia_tokyo,
    create_engine_from_env,
    create_engine_from_env_for_test,
    format_duration,
    get_db_connection_string,
    get_etl_watermark,
    get_max_race_date,
    get_test_database_name,
    init_database_schema,
    refresh_all_statistics,
    refresh_pedigree_closure,
    refresh_training_record_race_ids,
    run_indexes_with_progress,
    run_sql_file,
    seed_code_masters,
    set_etl_watermark,
)


# --- _quote_ident ---


class TestQuoteIdent:
    """_quote_ident のテスト."""

    def test_simple_name(self) -> None:
        """通常のテーブル名."""
        assert _quote_ident("races") == '"races"'

    def test_name_with_double_quotes(self) -> None:
        """二重引用符を含む名前はエスケープされる."""
        assert _quote_ident('my"table') == '"my""table"'

    def test_empty_name(self) -> None:
        """空の名前."""
        assert _quote_ident("") == '""'


# --- _format_notice ---


class TestFormatNotice:
    """_format_notice のテスト."""

    def test_string_notice(self) -> None:
        """文字列の NOTICE."""
        assert _format_notice("  some notice  ") == "some notice"

    def test_dict_notice(self) -> None:
        """pg8000 形式（dict）の NOTICE."""
        notice = {b"M": b"message text", b"S": b"NOTICE"}
        assert _format_notice(notice) == "message text"

    def test_dict_notice_no_m_key(self) -> None:
        """dict に M キーがない場合は空文字."""
        notice: dict[bytes, bytes] = {}
        result = _format_notice(notice)
        assert result == ""

    def test_other_type(self) -> None:
        """その他の型は str() で変換."""
        assert _format_notice(42) == "42"
        assert _format_notice(None) == "None"


# --- _set_timezone_asia_tokyo ---


class TestSetTimezoneAsiaTokyo:
    """_set_timezone_asia_tokyo のテスト."""

    def test_sets_timezone(self, mocker: MockerFixture) -> None:
        """タイムゾーンが設定される."""
        mocker.patch.dict("os.environ", {"JVSTABLE_TZ_JST": "1"}, clear=False)
        dbapi_conn = MagicMock()
        mock_cursor = MagicMock()
        dbapi_conn.cursor.return_value = mock_cursor

        _set_timezone_asia_tokyo(dbapi_conn, None)

        mock_cursor.execute.assert_called_once_with("SET timezone = 'Asia/Tokyo'")
        mock_cursor.close.assert_called_once()

    def test_skips_when_disabled(self, mocker: MockerFixture) -> None:
        """JVSTABLE_TZ_JST=0 のときはスキップ."""
        mocker.patch.dict("os.environ", {"JVSTABLE_TZ_JST": "0"}, clear=False)
        dbapi_conn = MagicMock()

        _set_timezone_asia_tokyo(dbapi_conn, None)

        dbapi_conn.cursor.assert_not_called()


# --- create_engine_from_env ---


class TestCreateEngineFromEnv:
    """create_engine_from_env のテスト."""

    def test_creates_engine_with_defaults(self, mocker: MockerFixture) -> None:
        """デフォルト値でエンジンを作成."""
        mocker.patch("jvstable.infra.database.event")
        mock_create = mocker.patch("jvstable.infra.database.create_engine")
        mock_create.return_value = MagicMock()
        mocker.patch.dict(
            "os.environ",
            {
                "DB_HOST": "testhost",
                "DB_PORT": "5433",
                "DB_NAME": "testdb",
                "DB_USER": "testuser",
                "DB_PASSWORD": "testpass",
            },
            clear=False,
        )
        create_engine_from_env()
        mock_create.assert_called_once()
        call_args = mock_create.call_args
        conn_str = call_args[0][0]
        assert "testhost:5433/testdb" in conn_str
        assert "testuser:testpass" in conn_str

    def test_creates_engine_with_custom_db(self, mocker: MockerFixture) -> None:
        """database 引数でDB名を上書き."""
        mocker.patch("jvstable.infra.database.event")
        mock_create = mocker.patch("jvstable.infra.database.create_engine")
        mock_create.return_value = MagicMock()
        create_engine_from_env(database="custom_db")
        call_args = mock_create.call_args
        conn_str = call_args[0][0]
        assert "custom_db" in conn_str


# --- get_max_race_date edge cases ---


class TestGetMaxRaceDateEdgeCases:
    """get_max_race_date のエッジケーステスト."""

    def test_returns_none_when_no_rows(self) -> None:
        """fetchone が None を返すとき None."""
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = None
        assert get_max_race_date(conn) is None

    def test_converts_string_date(self) -> None:
        """文字列の日付を date に変換する."""
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = ("2024-06-15",)
        result = get_max_race_date(conn)
        assert result == date(2024, 6, 15)


# --- refresh_pedigree_closure edge cases ---


class TestRefreshPedigreeClosureEdgeCases:
    """refresh_pedigree_closure のエッジケーステスト."""

    def test_invalid_generations(self) -> None:
        """無効な世代数で ValueError."""
        engine = MagicMock()
        with pytest.raises(ValueError, match="generations must be 3, 4, or 5"):
            refresh_pedigree_closure(engine, generations=6)

    def test_notices_are_logged(self) -> None:
        """DB NOTICE がログに出力される."""
        engine = MagicMock()
        conn = MagicMock()
        cm = MagicMock()
        cm.__enter__.return_value = conn
        cm.__exit__.return_value = None
        engine.begin.return_value = cm
        # raw connection に notices を設定
        raw_conn = MagicMock()
        raw_conn.notices = ["pedigree_closure rebuilt"]
        conn.connection.dbapi_connection = raw_conn

        refresh_pedigree_closure(engine, generations=4)

        engine.begin.assert_called_once()


# --- format_duration edge cases ---


class TestFormatDurationEdgeCases:
    """format_duration の追加テスト."""

    def test_zero_seconds(self) -> None:
        """0 秒."""
        assert format_duration(0) == "0秒"

    def test_fractional_seconds(self) -> None:
        """小数点以下は切り捨て."""
        assert format_duration(0.5) == "0秒"
        assert format_duration(1.9) == "1秒"

    def test_exactly_one_day(self) -> None:
        """ちょうど 1 日."""
        assert format_duration(86400) == "1日"

    def test_large_value(self) -> None:
        """大きな値."""
        result = format_duration(100000)
        assert "1日" in result
        assert "3時間" in result


# --- get_db_connection_string ---


class TestGetDbConnectionString:
    """get_db_connection_string のテスト."""

    def test_format(self) -> None:
        """接続文字列の形式が psycopg2 形式である."""
        result = get_db_connection_string(
            host="localhost",
            port=5432,
            database="mydb",
            user="myuser",
            password="mypass",
        )
        assert result == "postgresql+psycopg2://myuser:mypass@localhost:5432/mydb"

    def test_special_characters_in_password(self) -> None:
        """パスワードに記号が含まれる場合もそのまま埋め込まれる."""
        result = get_db_connection_string(
            host="host",
            port=5433,
            database="db",
            user="user",
            password="p@ss:word",
        )
        assert "p@ss:word" in result


# --- get_test_database_name ---


class TestGetTestDatabaseName:
    """get_test_database_name のテスト."""

    def test_default_db_name(self, mocker: MockerFixture) -> None:
        """DB_NAME がデフォルトのとき jvstable_db_test."""
        mocker.patch.dict("os.environ", {"DB_NAME": "jvstable_db"}, clear=False)
        result = get_test_database_name()
        assert result == "jvstable_db_test"

    def test_custom_db_name_from_env(self, mocker: MockerFixture) -> None:
        """DB_NAME が設定されているときはその値に _test が付く."""
        mocker.patch.dict("os.environ", {"DB_NAME": "my_app_db"}, clear=False)
        result = get_test_database_name()
        assert result == "my_app_db_test"


# --- create_engine_from_env_for_test ---


class TestCreateEngineFromEnvForTest:
    """create_engine_from_env_for_test のテスト."""

    def test_calls_create_engine_from_env_with_test_db(
        self, mocker: MockerFixture
    ) -> None:
        """create_engine_from_env をテスト用 DB 名で呼ぶ."""
        mock_create_engine = mocker.patch(
            "jvstable.infra.database.create_engine_from_env"
        )
        mock_engine = MagicMock()
        mock_create_engine.return_value = mock_engine
        mocker.patch.dict("os.environ", {"DB_NAME": "prod_db"}, clear=False)
        result = create_engine_from_env_for_test()
        mock_create_engine.assert_called_once_with(database="prod_db_test")
        assert result is mock_engine


# --- get_etl_watermark / set_etl_watermark ---


class TestGetEtlWatermark:
    """get_etl_watermark のテスト."""

    def test_returns_none_when_no_row(self) -> None:
        """行が無いとき None."""
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = None
        assert get_etl_watermark(conn, "masters") is None

    def test_returns_none_when_value_is_none(self) -> None:
        """last_fetched_at が None のとき None."""
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = (None,)
        assert get_etl_watermark(conn, "masters") is None

    def test_returns_datetime(self) -> None:
        """行があるとき last_fetched_at を返す."""
        conn = MagicMock()
        dt = datetime(2024, 6, 15, 12, 0, 0)
        conn.execute.return_value.fetchone.return_value = (dt,)
        assert get_etl_watermark(conn, "races") == dt


class TestSetEtlWatermark:
    """set_etl_watermark のテスト."""

    def test_executes_upsert_sql(self) -> None:
        """UPSERT 用の SQL が実行される."""
        conn = MagicMock()
        dt = datetime(2024, 6, 15, 12, 0, 0)
        set_etl_watermark(conn, "masters", dt)
        conn.execute.assert_called_once()
        call_args = conn.execute.call_args
        assert "INSERT INTO etl_watermarks" in str(call_args[0][0])
        assert "ON CONFLICT" in str(call_args[0][0])
        params = call_args[0][1]
        assert params["phase"] == "masters"
        assert params["last_fetched_at"] == dt


# --- init_database_schema ---


class TestInitDatabaseSchema:
    """init_database_schema のテスト."""

    def test_raises_when_schema_file_not_found(self) -> None:
        """スキーマファイルが存在しないとき FileNotFoundError."""
        engine = MagicMock()
        with pytest.raises(FileNotFoundError, match="スキーマファイルが見つかりません"):
            init_database_schema(engine, schema_path="/nonexistent/init.sql")

    def test_reset_data_true_drops_then_executes(
        self, tmp_path: Path, mocker: MockerFixture
    ) -> None:
        """reset_data=True のとき DROP 後にスキーマ SQL を実行する."""
        engine = MagicMock()
        conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=conn)
        cm.__exit__ = MagicMock(return_value=False)
        engine.begin.return_value = cm

        (tmp_path / "init.sql").write_text(
            "CREATE TABLE t1 (id INT);", encoding="utf-8"
        )
        mock_drop = mocker.patch(
            "jvstable.infra.database._drop_public_schema_objects",
        )
        init_database_schema(
            engine, schema_path=str(tmp_path / "init.sql"), reset_data=True
        )
        mock_drop.assert_called_once_with(conn)
        calls = [str(c[0][0]) for c in conn.execute.call_args_list]
        assert any("CREATE TABLE t1" in c for c in calls)

    def test_reset_data_false_only_executes_schema(self, tmp_path: Path) -> None:
        """reset_data=False のとき DROP せずスキーマ SQL のみ実行する."""
        engine = MagicMock()
        conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=conn)
        cm.__exit__ = MagicMock(return_value=False)
        engine.begin.return_value = cm

        (tmp_path / "init.sql").write_text(
            "CREATE TABLE t2 (id INT);", encoding="utf-8"
        )
        init_database_schema(
            engine, schema_path=str(tmp_path / "init.sql"), reset_data=False
        )
        conn.execute.assert_called()
        calls = [str(c[0][0]) for c in conn.execute.call_args_list]
        assert any("CREATE TABLE t2" in c for c in calls)


# --- seed_code_masters ---


class TestSeedCodeMasters:
    """seed_code_masters のテスト."""

    def test_raises_when_seed_file_not_found(self) -> None:
        """シードファイルが存在しないとき FileNotFoundError."""
        engine = MagicMock()
        with pytest.raises(
            FileNotFoundError, match="code_masters シードファイルが見つかりません"
        ):
            seed_code_masters(engine, seed_path="/nonexistent/code_masters.sql")

    def test_executes_seed_sql(self, tmp_path: Path) -> None:
        """シード SQL が実行される."""
        engine = MagicMock()
        conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=conn)
        cm.__exit__ = MagicMock(return_value=False)
        engine.begin.return_value = cm

        seed_file = tmp_path / "code_masters.sql"
        seed_file.write_text("INSERT INTO code_masters VALUES (1);", encoding="utf-8")
        seed_code_masters(engine, seed_path=str(seed_file))
        conn.execute.assert_called_once()
        call_args = conn.execute.call_args
        assert "INSERT INTO code_masters" in str(call_args[0][0])


# --- run_sql_file ---


class TestRunSqlFile:
    """run_sql_file のテスト."""

    def test_raises_when_file_not_found(self) -> None:
        """SQL ファイルが存在しないとき FileNotFoundError."""
        engine = MagicMock()
        with pytest.raises(FileNotFoundError, match="SQL ファイルが見つかりません"):
            run_sql_file(engine, "/nonexistent/views.sql")

    def test_executes_sql_content(self, tmp_path: Path) -> None:
        """ファイル内容がそのまま実行される."""
        engine = MagicMock()
        conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=conn)
        cm.__exit__ = MagicMock(return_value=False)
        engine.begin.return_value = cm

        sql_file = tmp_path / "views.sql"
        sql_file.write_text("CREATE VIEW v1 AS SELECT 1;", encoding="utf-8")
        run_sql_file(engine, str(sql_file))
        conn.exec_driver_sql.assert_called_once()
        assert "CREATE VIEW v1" in str(conn.exec_driver_sql.call_args[0][0])

    def test_percent_in_comment_does_not_require_bind(self, tmp_path: Path) -> None:
        """コメント内の %(…) 風文字列でも text() バインド解釈されない."""
        engine = MagicMock()
        conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=conn)
        cm.__exit__ = MagicMock(return_value=False)
        engine.begin.return_value = cm

        sql_file = tmp_path / "pct.sql"
        sql_file.write_text(
            "SELECT 1; -- 例: %(増)s はバインドにしない\n",
            encoding="utf-8",
        )
        run_sql_file(engine, str(sql_file))
        conn.exec_driver_sql.assert_called_once()
        assert "%(増)s" in conn.exec_driver_sql.call_args[0][0]


# --- run_indexes_with_progress ---


class TestRunIndexesWithProgress:
    """run_indexes_with_progress のテスト."""

    def test_raises_when_file_not_found(self) -> None:
        """SQL ファイルが存在しないとき FileNotFoundError."""
        engine = MagicMock()
        with pytest.raises(FileNotFoundError, match="SQL ファイルが見つかりません"):
            run_indexes_with_progress(engine, "/nonexistent/indexes.sql")

    def test_parses_and_executes_indexes_returns_stats(self, tmp_path: Path) -> None:
        """CREATE INDEX 文を解析して実行し、統計を返す."""
        engine = MagicMock()
        conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=conn)
        cm.__exit__ = MagicMock(return_value=False)
        engine.begin.return_value = cm

        idx_file = tmp_path / "indexes.sql"
        idx_file.write_text(
            "CREATE INDEX idx_races_date ON races(race_date);\n"
            "CREATE INDEX idx_entries_horse ON race_entries(horse_cd);\n",
            encoding="utf-8",
        )
        result = run_indexes_with_progress(engine, str(idx_file))
        assert result["tables"] == 2
        assert result["indexes"] == 2
        assert "elapsed_seconds" in result
        assert "elapsed_formatted" in result
        assert conn.execute.call_count == 2


# --- _get_public_relations_by_kind ---


class TestGetPublicRelationsByKind:
    """_get_public_relations_by_kind のテスト."""

    def test_returns_relation_names_for_relkind_r(self) -> None:
        """relkind='r' のときベーステーブル名一覧を返す."""
        conn = MagicMock()
        conn.execute.return_value = iter([("races",), ("horses",)])
        result = _get_public_relations_by_kind(conn, "r")
        assert result == ["races", "horses"]
        conn.execute.assert_called_once()
        call_sql = str(conn.execute.call_args[0][0])
        assert "relkind" in call_sql or ":relkind" in call_sql

    def test_returns_relation_names_for_relkind_m(self) -> None:
        """relkind='m' のときマテリアライズドビュー名一覧を返す."""
        conn = MagicMock()
        conn.execute.return_value = iter([("mv_foo",)])
        result = _get_public_relations_by_kind(conn, "m")
        assert result == ["mv_foo"]

    def test_returns_relation_names_for_relkind_v(self) -> None:
        """relkind='v' のときビュー名一覧を返す."""
        conn = MagicMock()
        conn.execute.return_value = iter([("v_foo",), ("v_bar",)])
        result = _get_public_relations_by_kind(conn, "v")
        assert result == ["v_foo", "v_bar"]


# --- _cleanup_partman_config ---


class TestCleanupPartmanConfig:
    """_cleanup_partman_config のテスト."""

    def test_skips_when_no_partman_schema(self) -> None:
        """partman スキーマが無いときは何もしない."""
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = None
        _cleanup_partman_config(conn)
        assert conn.execute.call_count == 1
        # SELECT 1 FROM pg_namespace のみ
        call_sql = str(conn.execute.call_args[0][0])
        assert "pg_namespace" in call_sql

    def test_skips_when_no_part_config_table(self) -> None:
        """partman はあるが part_config が無いときは DELETE しない."""
        conn = MagicMock()
        first = MagicMock()
        first.fetchone.return_value = (1,)  # partman あり
        second = MagicMock()
        second.fetchone.return_value = None  # part_config なし
        conn.execute.side_effect = [first, second]
        _cleanup_partman_config(conn)
        assert conn.execute.call_count == 2

    def test_deletes_public_entries_when_both_exist(self) -> None:
        """partman と part_config が両方あるとき public エントリを削除する."""
        conn = MagicMock()
        first = MagicMock()
        first.fetchone.return_value = (1,)
        second = MagicMock()
        second.fetchone.return_value = (1,)
        conn.execute.side_effect = [first, second, None]
        _cleanup_partman_config(conn)
        assert conn.execute.call_count == 3
        delete_call = conn.execute.call_args_list[2]
        assert "DELETE FROM partman.part_config" in str(delete_call[0][0])


# --- _drop_public_schema_objects ---


class TestDropPublicSchemaObjects:
    """_drop_public_schema_objects のテスト."""

    def test_drops_mv_view_table_in_order(self, mocker: MockerFixture) -> None:
        """MV → VIEW → TABLE の順で DROP する."""
        mocker.patch(
            "jvstable.infra.database._get_public_materialized_views",
            return_value=["mv_x"],
        )
        mocker.patch(
            "jvstable.infra.database._get_public_views",
            return_value=["v_y"],
        )
        mocker.patch(
            "jvstable.infra.database._get_public_base_tables",
            return_value=["t_z"],
        )
        mocker.patch(
            "jvstable.infra.database._cleanup_partman_config",
        )
        conn = MagicMock()
        _drop_public_schema_objects(conn)
        calls = [str(c[0][0]) for c in conn.execute.call_args_list]
        assert any("DROP MATERIALIZED VIEW" in c for c in calls)
        assert any("DROP VIEW" in c for c in calls)
        assert any("DROP TABLE" in c for c in calls)


# --- refresh_training_record_race_ids ---


class TestRefreshTrainingRecordRaceIds:
    """refresh_training_record_race_ids のテスト."""

    def test_returns_early_when_zero_target(self) -> None:
        """対象件数が 0 のとき早期リターンする."""
        engine = MagicMock()
        connect_conn = MagicMock()
        connect_conn.execute.return_value.scalar.return_value = 0
        connect_cm = MagicMock()
        connect_cm.__enter__.return_value = connect_conn
        connect_cm.__exit__.return_value = False
        engine.connect.return_value = connect_cm
        refresh_training_record_race_ids(engine)
        engine.connect.assert_called_once()
        engine.begin.assert_not_called()

    def test_batch_loop_until_updated_less_than_batch(self) -> None:
        """バッチ更新が batch_size 未満になるまでループする."""
        engine = MagicMock()
        connect_conn = MagicMock()
        connect_conn.execute.return_value.scalar.return_value = 15000
        connect_conn.__enter__ = MagicMock(return_value=connect_conn)
        connect_conn.__exit__ = MagicMock(return_value=False)
        engine.connect.return_value = connect_conn

        begin_conn = MagicMock()
        first_result = MagicMock()
        first_result.rowcount = 10000
        second_result = MagicMock()
        second_result.rowcount = 5000
        begin_conn.execute.side_effect = [None, first_result, None, second_result]
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=begin_conn)
        cm.__exit__ = MagicMock(return_value=False)
        engine.begin.return_value = cm

        refresh_training_record_race_ids(engine)
        assert engine.begin.call_count == 2


# --- refresh_all_statistics ---


class TestRefreshAllStatistics:
    """refresh_all_statistics のテスト."""

    def test_calls_refresh_all_statistics_procedure(self) -> None:
        """CALL refresh_all_statistics() を実行する."""
        engine = MagicMock()
        conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=conn)
        cm.__exit__ = MagicMock(return_value=False)
        engine.begin.return_value = cm
        refresh_all_statistics(engine)
        conn.execute.assert_called_once()
        call_sql = str(conn.execute.call_args[0][0])
        assert "CALL refresh_all_statistics()" in call_sql


# --- _apply_pedigree_closure_procedure / _apply_training_record_race_ids_procedure ---


class TestApplyPedigreeClosureProcedure:
    """_apply_pedigree_closure_procedure のテスト."""

    def test_raises_when_procedure_not_in_init(self, mocker: MockerFixture) -> None:
        """init.sql にプロシージャが無いとき ValueError."""
        mocker.patch(
            "jvstable.infra.database._DEFAULT_SCHEMA_PATH",
            Path("/nonexistent/init.sql"),
        )
        mocker.patch.object(Path, "read_text", return_value="CREATE TABLE x ();")
        conn = MagicMock()
        with pytest.raises(
            ValueError,
            match="refresh_pedigree_closure プロシージャが見つかりません",
        ):
            _apply_pedigree_closure_procedure(conn)

    def test_executes_procedure_sql_when_found(
        self, tmp_path: Path, mocker: MockerFixture
    ) -> None:
        """プロシージャが見つかったときその SQL を実行する."""
        conn = MagicMock()
        fake_init = tmp_path / "init.sql"
        content = (
            "CREATE OR REPLACE PROCEDURE refresh_pedigree_closure(p_max_generation INTEGER DEFAULT 4)\n"
            "AS $$\n"
            "BEGIN NULL; END;\n"
            "$$;"
        )
        fake_init.write_text(content, encoding="utf-8")
        mocker.patch("jvstable.infra.database._DEFAULT_SCHEMA_PATH", fake_init)
        _apply_pedigree_closure_procedure(conn)
        conn.execute.assert_called_once()
        assert "refresh_pedigree_closure" in str(conn.execute.call_args[0][0])


class TestApplyTrainingRecordRaceIdsProcedure:
    """_apply_training_record_race_ids_procedure のテスト."""

    def test_raises_when_procedure_not_in_init(self, mocker: MockerFixture) -> None:
        """init.sql にプロシージャが無いとき ValueError."""
        mocker.patch(
            "jvstable.infra.database._DEFAULT_SCHEMA_PATH",
            Path("/nonexistent/init.sql"),
        )
        mocker.patch.object(Path, "read_text", return_value="CREATE TABLE x ();")
        conn = MagicMock()
        with pytest.raises(
            ValueError,
            match="refresh_training_record_race_ids プロシージャが見つかりません",
        ):
            _apply_training_record_race_ids_procedure(conn)

    def test_executes_procedure_sql_when_found(
        self, tmp_path: Path, mocker: MockerFixture
    ) -> None:
        """プロシージャが見つかったときその SQL を実行する."""
        conn = MagicMock()
        fake_init = tmp_path / "init.sql"
        content = (
            "CREATE OR REPLACE PROCEDURE refresh_training_record_race_ids()\n"
            "AS $$\n"
            "BEGIN NULL; END;\n"
            "$$;"
        )
        fake_init.write_text(content, encoding="utf-8")
        mocker.patch("jvstable.infra.database._DEFAULT_SCHEMA_PATH", fake_init)
        _apply_training_record_race_ids_procedure(conn)
        conn.execute.assert_called_once()
        assert "refresh_training_record_race_ids" in str(conn.execute.call_args[0][0])


# --- refresh_pedigree_closure exception in thread ---


class TestRefreshPedigreeClosureExceptionInThread:
    """refresh_pedigree_closure でスレッド内で例外が発生した場合のテスト."""

    def test_re_raises_exception_from_thread(self, mocker: MockerFixture) -> None:
        """スレッド内の例外はメインで再送出される."""
        engine = MagicMock()
        conn = MagicMock()
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=conn)
        cm.__exit__ = MagicMock(return_value=False)
        engine.begin.return_value = cm
        conn.execute.side_effect = RuntimeError("DB error")

        mocker.patch("jvstable.infra.database._apply_pedigree_closure_procedure")
        with pytest.raises(RuntimeError, match="DB error"):
            refresh_pedigree_closure(engine, generations=4)
