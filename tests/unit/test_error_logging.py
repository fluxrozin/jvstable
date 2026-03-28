"""infra.error_logging の単体テスト."""

from __future__ import annotations

from unittest.mock import MagicMock
from pytest_mock import MockerFixture

from jvstable.infra.error_logging import (
    log_etl_error,
    log_etl_error_batch,
    upsert_etl_error,
)


def test_log_etl_error_inserts_into_db() -> None:
    """conn が有効なとき error_logs に INSERT する."""
    conn = MagicMock()
    log_etl_error(
        conn,
        process_name="test_process",
        error_type="TestError",
        error_message="テストメッセージ",
    )
    conn.execute.assert_called_once()
    call_args = conn.execute.call_args
    params = call_args[0][1]
    assert params["process_name"] == "test_process"
    assert params["error_type"] == "TestError"
    assert params["error_message"] == "テストメッセージ"
    assert params["severity_level"] == "WARNING"


def test_log_etl_error_with_all_params() -> None:
    """全パラメータが正しく渡される."""
    conn = MagicMock()
    log_etl_error(
        conn,
        process_name="proc",
        error_type="Type",
        error_message="msg",
        severity_level="ERROR",
        source_table="races",
        source_record_id="202506010101",
        error_data={"key": "value"},
        stack_trace="traceback...",
    )
    params = conn.execute.call_args[0][1]
    assert params["severity_level"] == "ERROR"
    assert params["source_table"] == "races"
    assert params["source_record_id"] == "202506010101"
    assert '"key": "value"' in params["error_data"]
    assert params["stack_trace"] == "traceback..."


def test_log_etl_error_conn_none_falls_back_to_logger(mocker: MockerFixture) -> None:
    """conn が None のとき logger.warning にフォールバックする."""
    mock_logger = mocker.patch("jvstable.infra.error_logging.logger")
    log_etl_error(
        None,
        process_name="test",
        error_type="TestError",
        error_message="フォールバック",
    )
    mock_logger.warning.assert_called_once()
    msg = mock_logger.warning.call_args[0][0]
    assert "TestError" in msg
    assert "フォールバック" in msg


def test_log_etl_error_conn_none_error_level(mocker: MockerFixture) -> None:
    """severity_level=ERROR のとき logger.error にフォールバックする."""
    mock_logger = mocker.patch("jvstable.infra.error_logging.logger")
    log_etl_error(
        None,
        process_name="test",
        error_type="TestError",
        error_message="重大エラー",
        severity_level="ERROR",
    )
    mock_logger.error.assert_called_once()


def test_log_etl_error_db_failure_falls_back_to_logger(mocker: MockerFixture) -> None:
    """DB INSERT が例外を投げても logger にフォールバックし、例外を伝播しない."""
    conn = MagicMock()
    conn.execute.side_effect = Exception("DB error")
    mock_logger = mocker.patch("jvstable.infra.error_logging.logger")
    log_etl_error(
        conn,
        process_name="test",
        error_type="TestError",
        error_message="DB失敗時",
    )
    # logger.warning（フォールバック）が呼ばれる
    mock_logger.warning.assert_called()


def test_log_etl_error_batch_merges_record_ids() -> None:
    """log_etl_error_batch が record_ids を error_data に含める."""
    conn = MagicMock()
    log_etl_error_batch(
        conn,
        process_name="batch_test",
        error_type="MissingReference",
        error_message="3 件スキップ",
        source_table="dm_mining_predictions",
        record_ids=["id1", "id2", "id3"],
    )
    conn.execute.assert_called_once()
    params = conn.execute.call_args[0][1]
    assert params["source_record_id"] == "3 件"
    assert '"id1"' in params["error_data"]
    assert '"id2"' in params["error_data"]
    assert '"id3"' in params["error_data"]


def test_log_etl_error_batch_empty_record_ids() -> None:
    """record_ids が空のとき source_record_id は None."""
    conn = MagicMock()
    log_etl_error_batch(
        conn,
        process_name="batch_test",
        error_type="TestError",
        error_message="空のバッチ",
        record_ids=[],
    )
    params = conn.execute.call_args[0][1]
    assert params["source_record_id"] is None


# --- 各 error_type の統合的な検証 ---


def test_normalize_grade_cd_logs_unknown_code(mocker: MockerFixture) -> None:
    """未知の grade_cd で UnknownCode がログされる."""
    mock_log = mocker.patch("jvstable.loaders._common.log_etl_error")
    from jvstable.loaders._common import normalize_grade_cd

    result = normalize_grade_cd("Z")
    assert result is None
    mock_log.assert_called_once()
    kwargs = mock_log.call_args
    assert kwargs[1]["error_type"] == "UnknownCode"


def test_normalize_grade_cd_no_log_for_valid(mocker: MockerFixture) -> None:
    """有効な grade_cd ではログされない."""
    mock_log = mocker.patch("jvstable.loaders._common.log_etl_error")
    from jvstable.loaders._common import normalize_grade_cd

    result = normalize_grade_cd("A")
    assert result == "A"
    mock_log.assert_not_called()


def test_normalize_grade_cd_no_log_for_none(mocker: MockerFixture) -> None:
    """None ではログされない."""
    mock_log = mocker.patch("jvstable.loaders._common.log_etl_error")
    from jvstable.loaders._common import normalize_grade_cd

    result = normalize_grade_cd(None)
    assert result is None
    mock_log.assert_not_called()


def test_build_race_context_logs_validation_failure(mocker: MockerFixture) -> None:
    """race_id 必須要素が欠けているとき ValidationFailure がログされる."""
    mock_log = mocker.patch("jvstable.loaders.races.core.log_etl_error")
    from jvstable.loaders.races.core import build_race_context

    result = build_race_context(
        {"race_id": {"year": "", "month_day": "0101"}, "race_info": {}}
    )
    assert result is None
    mock_log.assert_called()
    kwargs = mock_log.call_args
    assert kwargs[1]["error_type"] == "ValidationFailure"


# --- upsert_etl_error ---


class TestUpsertEtlError:
    """upsert_etl_error のテスト."""

    def test_inserts_when_no_existing_row(self) -> None:
        """未解決行が存在しない場合は INSERT する."""
        conn = MagicMock()
        # UPDATE の rowcount = 0（既存行なし）
        conn.execute.return_value.rowcount = 0

        upsert_etl_error(
            conn,
            process_name="check_integrity",
            error_type="RaceDateMismatch",
            error_message="テスト: 3 件",
            source_table="race_entries",
        )

        assert conn.execute.call_count == 2  # UPDATE + INSERT

    def test_updates_when_existing_row(self) -> None:
        """未解決行が存在する場合は UPDATE のみ行う."""
        conn = MagicMock()
        # UPDATE の rowcount = 1（既存行あり）
        conn.execute.return_value.rowcount = 1

        upsert_etl_error(
            conn,
            process_name="check_integrity",
            error_type="RaceDateMismatch",
            error_message="テスト: 5 件",
            source_table="race_entries",
        )

        assert conn.execute.call_count == 1  # UPDATE のみ

    def test_conn_none_falls_back_to_logger(self, mocker: MockerFixture) -> None:
        """conn が None のとき logger にフォールバックする."""
        mock_logger = mocker.patch("jvstable.infra.error_logging.logger")
        upsert_etl_error(
            None,
            process_name="test",
            error_type="TestError",
            error_message="フォールバック",
        )
        mock_logger.warning.assert_called_once()

    def test_db_failure_falls_back_to_logger(self, mocker: MockerFixture) -> None:
        """DB 操作が例外を投げても logger にフォールバックし、例外を伝播しない."""
        conn = MagicMock()
        conn.execute.side_effect = Exception("DB error")
        mock_logger = mocker.patch("jvstable.infra.error_logging.logger")
        upsert_etl_error(
            conn,
            process_name="test",
            error_type="TestError",
            error_message="DB失敗時",
        )
        mock_logger.warning.assert_called()

    def test_error_data_serialized_as_json(self) -> None:
        """error_data が JSON 文字列としてシリアライズされる."""
        conn = MagicMock()
        conn.execute.return_value.rowcount = 0

        upsert_etl_error(
            conn,
            process_name="test",
            error_type="TestError",
            error_message="テスト",
            error_data={"sample": [{"race_id": "R1"}]},
        )

        # INSERT の呼び出し（2回目）のパラメータを確認
        insert_params = conn.execute.call_args_list[1][0][1]
        assert '"race_id": "R1"' in insert_params["error_data"]
