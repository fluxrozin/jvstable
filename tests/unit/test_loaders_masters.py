"""loaders.masters の単体テスト."""

from __future__ import annotations

from unittest.mock import MagicMock

from jvstable.loaders.courses import _record_time_to_seconds
from jvstable.loaders.masters import dedupe_rows_by_key
from jvstable.loaders.masters.breeders import (
    _breeder_row_params,
    upsert_breeder,
    upsert_breeders_batch,
)
from jvstable.loaders.masters.horses import (
    _horse_row_params,
    upsert_horse,
    upsert_horses_batch,
)
from jvstable.loaders.masters.jockeys import (
    _jockey_row_params,
    upsert_jockey,
    upsert_jockeys_batch,
)
from jvstable.loaders.masters.owners import (
    _owner_row_params,
    upsert_owner,
    upsert_owners_batch,
)
from jvstable.loaders.masters.trainers import (
    _trainer_row_params,
    upsert_trainer,
    upsert_trainers_batch,
)

# --- _record_time_to_seconds ---


def test_record_time_to_seconds_valid() -> None:
    """_record_time_to_seconds: JV-Data の 4 桁レコードタイムを秒数に変換する."""
    # 1:08.5 → 68.5秒
    assert _record_time_to_seconds("1085") == 68.5
    # 0:59.0 → 59.0秒
    assert _record_time_to_seconds("0590") == 59.0
    # 2:00.0 → 120.0秒
    assert _record_time_to_seconds("2000") == 120.0
    # 1:35.7 → 95.7秒
    assert _record_time_to_seconds("1357") == 95.7
    # 9:59.9 → 599.9秒
    assert _record_time_to_seconds("9599") == 599.9


def test_record_time_to_seconds_invalid() -> None:
    """_record_time_to_seconds: 不正な値は None を返す."""
    assert _record_time_to_seconds(None) is None
    assert _record_time_to_seconds("") is None
    assert _record_time_to_seconds("108") is None  # 3桁
    assert _record_time_to_seconds("10850") is None  # 5桁
    assert _record_time_to_seconds("abcd") is None


# --- dedupe_rows_by_key ---


def testdedupe_rows_by_key_unique() -> None:
    """dedupe_rows_by_key: 一意なキーのときはそのまま返す."""
    rows = [
        {"horse_cd": "AAA", "name": "Horse A"},
        {"horse_cd": "BBB", "name": "Horse B"},
        {"horse_cd": "CCC", "name": "Horse C"},
    ]
    result = dedupe_rows_by_key(rows, "horse_cd")
    assert len(result) == 3
    assert {r["horse_cd"] for r in result} == {"AAA", "BBB", "CCC"}


def testdedupe_rows_by_key_duplicate() -> None:
    """dedupe_rows_by_key: 重複があるとき最後の行を採用する."""
    rows = [
        {"horse_cd": "AAA", "name": "First A"},
        {"horse_cd": "BBB", "name": "Horse B"},
        {"horse_cd": "AAA", "name": "Second A"},  # 重複
    ]
    result = dedupe_rows_by_key(rows, "horse_cd")
    assert len(result) == 2
    # 最後の AAA を採用
    aaa = next(r for r in result if r["horse_cd"] == "AAA")
    assert aaa["name"] == "Second A"


def testdedupe_rows_by_key_empty() -> None:
    """dedupe_rows_by_key: 空リストは空リストを返す."""
    assert dedupe_rows_by_key([], "horse_cd") == []


def testdedupe_rows_by_key_missing_key() -> None:
    """dedupe_rows_by_key: キーが無い行は除外される."""
    rows = [
        {"horse_cd": "AAA", "name": "Horse A"},
        {"name": "No CD"},  # horse_cd が無い
        {"horse_cd": "BBB", "name": "Horse B"},
    ]
    result = dedupe_rows_by_key(rows, "horse_cd")
    assert len(result) == 2
    assert {r["horse_cd"] for r in result} == {"AAA", "BBB"}


def testdedupe_rows_by_key_none_key() -> None:
    """dedupe_rows_by_key: キーが None の行は除外される."""
    rows = [
        {"horse_cd": "AAA", "name": "Horse A"},
        {"horse_cd": None, "name": "None CD"},
        {"horse_cd": "BBB", "name": "Horse B"},
    ]
    result = dedupe_rows_by_key(rows, "horse_cd")
    assert len(result) == 2
    assert {r["horse_cd"] for r in result} == {"AAA", "BBB"}


# --- breeders: _breeder_row_params, upsert_breeder, upsert_breeders_batch ---


def test_breeder_row_params_none_when_no_cd() -> None:
    """_breeder_row_params: breeder_cd が無いとき None を返す."""
    assert _breeder_row_params({}, 0) is None
    assert _breeder_row_params({"breeder_name": "foo"}, 0) is None


def test_breeder_row_params_returns_suffixed_keys() -> None:
    """_breeder_row_params: 接尾辞 _i 付きのパラメータを返す."""
    data = {
        "breeder_cd": "12345",
        "breeder_name": "生産者名",
        "breeder_name_co": " (株) ",
        "current_season_record": {"win": 1},
        "career_record": None,
    }
    p = _breeder_row_params(data, 2, is_stub=True)
    assert p is not None
    assert p["breeder_cd_2"] == "12345"
    assert p["breeder_name_2"] == "生産者名"
    assert p["breeder_name_co_2"] == "(株)"
    assert p["is_stub_2"] is True
    assert "current_season_record_2" in p
    assert p["career_record_2"] is None


def test_breeder_row_params_name_fallback_to_cd() -> None:
    """_breeder_row_params: breeder_name が空のとき breeder_cd を名前とする."""
    p = _breeder_row_params({"breeder_cd": "999"}, 0)
    assert p is not None
    assert p["breeder_name_0"] == "999"


def test_upsert_breeder_no_op_when_no_cd() -> None:
    """upsert_breeder: breeder_cd が無いときは execute を呼ばない."""
    engine = MagicMock()
    upsert_breeder(engine, {})
    engine.begin.assert_not_called()
    upsert_breeder(engine, {"breeder_name": "only name"})
    engine.begin.assert_not_called()


def test_upsert_breeder_calls_engine_begin_when_no_conn() -> None:
    """upsert_breeder: conn なしのとき engine.begin() で execute する."""
    conn = MagicMock()
    ctx = MagicMock()
    ctx.__enter__ = MagicMock(return_value=conn)
    ctx.__exit__ = MagicMock(return_value=False)
    engine = MagicMock()
    engine.begin.return_value = ctx
    upsert_breeder(
        engine,
        {"breeder_cd": "B001", "breeder_name": "Test Breeder"},
    )
    engine.begin.assert_called_once()
    conn.execute.assert_called_once()
    # SQLAlchemy Insert オブジェクトが渡される（insertmanyvalues 最適化）
    call_args = conn.execute.call_args
    stmt = call_args[0][0]
    assert hasattr(stmt, "compile")


def test_upsert_breeder_uses_conn_when_given() -> None:
    """upsert_breeder: conn を渡したときは engine.begin を使わず conn.execute する."""
    conn = MagicMock()
    engine = MagicMock()
    upsert_breeder(
        engine,
        {"breeder_cd": "B002", "breeder_name": "With Conn"},
        conn=conn,
    )
    engine.begin.assert_not_called()
    conn.execute.assert_called_once()


def test_upsert_breeders_batch_empty_no_op() -> None:
    """upsert_breeders_batch: 空リストのとき execute を呼ばない."""
    conn = MagicMock()
    upsert_breeders_batch(conn, [])
    conn.execute.assert_not_called()


def test_upsert_breeders_batch_all_missing_cd_no_op() -> None:
    """upsert_breeders_batch: 全行に breeder_cd が無いとき execute を呼ばない."""
    conn = MagicMock()
    upsert_breeders_batch(conn, [{"breeder_name": "A"}, {"breeder_name": "B"}])
    conn.execute.assert_not_called()


def test_upsert_breeders_batch_calls_execute_with_insert_stmt() -> None:
    """upsert_breeders_batch: 有効な行があるとき 1 回 execute し Insert オブジェクトを渡す."""
    conn = MagicMock()
    rows = [
        {"breeder_cd": "B1", "breeder_name": "Breeder 1"},
        {"breeder_cd": "B2", "breeder_name": "Breeder 2"},
    ]
    upsert_breeders_batch(conn, rows)
    conn.execute.assert_called_once()
    # SQLAlchemy Insert オブジェクトが渡される（insertmanyvalues 最適化）
    call_args = conn.execute.call_args
    stmt = call_args[0][0]
    assert hasattr(stmt, "compile")


# --- owners: _owner_row_params, upsert_owner, upsert_owners_batch ---


def test_owner_row_params_none_when_no_cd() -> None:
    """_owner_row_params: owner_cd が無いとき None を返す."""
    assert _owner_row_params({}, 0) is None


def test_owner_row_params_returns_suffixed_keys() -> None:
    """_owner_row_params: 接尾辞 _i 付きのパラメータを返す."""
    data = {
        "owner_cd": "O001",
        "owner_name": "馬主名",
        "racing_colors": "青",
        "current_season_record": {},
    }
    p = _owner_row_params(data, 1, is_stub=False)
    assert p is not None
    assert p["owner_cd_1"] == "O001"
    assert p["owner_name_1"] == "馬主名"
    assert p["racing_colors_1"] == "青"
    assert p["is_stub_1"] is False


def test_upsert_owner_no_op_when_no_cd() -> None:
    """upsert_owner: owner_cd が無いときは execute を呼ばない."""
    engine = MagicMock()
    upsert_owner(engine, {})
    engine.begin.assert_not_called()


def test_upsert_owner_uses_conn_when_given() -> None:
    """upsert_owner: conn を渡したときは conn.execute する."""
    conn = MagicMock()
    engine = MagicMock()
    upsert_owner(
        engine,
        {"owner_cd": "O002", "owner_name": "Owner Two"},
        conn=conn,
    )
    conn.execute.assert_called_once()


def test_upsert_owners_batch_empty_no_op() -> None:
    """upsert_owners_batch: 空リストのとき execute を呼ばない."""
    conn = MagicMock()
    upsert_owners_batch(conn, [])
    conn.execute.assert_not_called()


def test_upsert_owners_batch_calls_execute() -> None:
    """upsert_owners_batch: 有効な行があるとき execute を 1 回呼ぶ."""
    conn = MagicMock()
    upsert_owners_batch(
        conn,
        [{"owner_cd": "O1", "owner_name": "Owner 1"}],
    )
    conn.execute.assert_called_once()


# --- jockeys: _jockey_row_params, upsert_jockey, upsert_jockeys_batch ---


def test_jockey_row_params_none_when_no_cd() -> None:
    """_jockey_row_params: jockey_cd が無いとき None を返す."""
    assert _jockey_row_params({}, 0) is None


def test_jockey_row_params_returns_suffixed_keys() -> None:
    """_jockey_row_params: 接尾辞 _i 付きのパラメータを返す."""
    data = {
        "jockey_cd": "01234",
        "jockey_name": "騎手名",
        "birth_date": "1990-01-01",
        "license_history": [{"year": 2020}],
    }
    p = _jockey_row_params(data, 0, is_stub=True)
    assert p is not None
    assert p["jockey_cd_0"] == "01234"
    assert p["jockey_name_0"] == "騎手名"
    assert p["birth_date_0"] == "1990-01-01"
    assert p["is_stub_0"] is True
    assert "license_history_0" in p


def test_upsert_jockey_no_op_when_no_cd() -> None:
    """upsert_jockey: jockey_cd が無いときは execute を呼ばない."""
    engine = MagicMock()
    upsert_jockey(engine, {})
    engine.begin.assert_not_called()


def test_upsert_jockey_uses_conn_when_given() -> None:
    """upsert_jockey: conn を渡したときは conn.execute する."""
    conn = MagicMock()
    engine = MagicMock()
    upsert_jockey(
        engine,
        {"jockey_cd": "00001", "jockey_name": "Jockey One"},
        conn=conn,
    )
    conn.execute.assert_called_once()


def test_upsert_jockeys_batch_empty_no_op() -> None:
    """upsert_jockeys_batch: 空リストのとき execute を呼ばない."""
    conn = MagicMock()
    upsert_jockeys_batch(conn, [])
    conn.execute.assert_not_called()


def test_upsert_jockeys_batch_calls_execute() -> None:
    """upsert_jockeys_batch: 有効な行があるとき execute を 1 回呼ぶ."""
    conn = MagicMock()
    upsert_jockeys_batch(
        conn,
        [{"jockey_cd": "00002", "jockey_name": "Jockey Two"}],
    )
    conn.execute.assert_called_once()


# --- trainers: _trainer_row_params, upsert_trainer, upsert_trainers_batch ---


def test_trainer_row_params_none_when_no_cd() -> None:
    """_trainer_row_params: trainer_cd が無いとき None を返す."""
    assert _trainer_row_params({}, 0) is None


def test_trainer_row_params_returns_suffixed_keys() -> None:
    """_trainer_row_params: 接尾辞 _i 付きのパラメータを返す."""
    data = {
        "trainer_cd": "12345",
        "trainer_name": "調教師名",
        "region_cd": "1",
        "career_record": {"races": 100},
    }
    p = _trainer_row_params(data, 3, is_stub=False)
    assert p is not None
    assert p["trainer_cd_3"] == "12345"
    assert p["trainer_name_3"] == "調教師名"
    assert p["region_cd_3"] == "1"
    assert p["is_stub_3"] is False


def test_upsert_trainer_no_op_when_no_cd() -> None:
    """upsert_trainer: trainer_cd が無いときは execute を呼ばない."""
    engine = MagicMock()
    upsert_trainer(engine, {})
    engine.begin.assert_not_called()


def test_upsert_trainer_uses_conn_when_given() -> None:
    """upsert_trainer: conn を渡したときは conn.execute する."""
    conn = MagicMock()
    engine = MagicMock()
    upsert_trainer(
        engine,
        {"trainer_cd": "T001", "trainer_name": "Trainer One"},
        conn=conn,
    )
    conn.execute.assert_called_once()


def test_upsert_trainers_batch_empty_no_op() -> None:
    """upsert_trainers_batch: 空リストのとき execute を呼ばない."""
    conn = MagicMock()
    upsert_trainers_batch(conn, [])
    conn.execute.assert_not_called()


def test_upsert_trainers_batch_calls_execute() -> None:
    """upsert_trainers_batch: 有効な行があるとき execute を 1 回呼ぶ."""
    conn = MagicMock()
    upsert_trainers_batch(
        conn,
        [{"trainer_cd": "T002", "trainer_name": "Trainer Two"}],
    )
    conn.execute.assert_called_once()


# --- horses: _horse_row_params, upsert_horse, upsert_horses_batch ---


def test_horse_row_params_none_when_no_cd() -> None:
    """_horse_row_params: horse_cd が無いとき None を返す."""
    assert _horse_row_params({}, 0) is None


def test_horse_row_params_status_active_retired() -> None:
    """_horse_row_params: deletion_type で status が active/retired/None になる."""
    p0 = _horse_row_params({"horse_cd": "H1", "deletion_type": "0"}, 0)
    assert p0 is not None and p0["status_0"] == "active"
    p1 = _horse_row_params({"horse_cd": "H2", "deletion_type": "1"}, 0)
    assert p1 is not None and p1["status_0"] == "retired"
    p2 = _horse_row_params({"horse_cd": "H3"}, 0)
    assert p2 is not None and p2["status_0"] is None


def test_horse_row_params_returns_suffixed_keys() -> None:
    """_horse_row_params: 接尾辞 _i 付きのパラメータを返す（血統・賞金等含む）."""
    data = {
        "horse_cd": "1234567890",
        "horse_name": "馬名",
        "sire_cd": "S001",
        "sire_name": "父名",
        "dam_cd": "D001",
        "dam_name": "母名",
        "finish_total": [1, 2, 3],
    }
    p = _horse_row_params(data, 0, is_stub=True)
    assert p is not None
    assert p["horse_cd_0"] == "1234567890"
    assert p["horse_name_0"] == "馬名"
    assert p["sire_cd_0"] == "S001"
    assert p["sire_name_0"] == "父名"
    assert p["dam_cd_0"] == "D001"
    assert p["dam_name_0"] == "母名"
    assert p["is_stub_0"] is True
    assert "finish_total_0" in p


def test_upsert_horse_no_op_when_no_cd() -> None:
    """upsert_horse: horse_cd が無いときは execute を呼ばない."""
    engine = MagicMock()
    upsert_horse(engine, {})
    engine.begin.assert_not_called()


def test_upsert_horse_uses_conn_when_given() -> None:
    """upsert_horse: conn を渡したときは conn.execute する."""
    conn = MagicMock()
    engine = MagicMock()
    upsert_horse(
        engine,
        {"horse_cd": "1234567890", "horse_name": "Test Horse"},
        conn=conn,
    )
    conn.execute.assert_called_once()


def test_upsert_horses_batch_empty_no_op() -> None:
    """upsert_horses_batch: 空リストのとき execute を呼ばない."""
    conn = MagicMock()
    upsert_horses_batch(conn, [])
    conn.execute.assert_not_called()


def test_upsert_horses_batch_all_missing_cd_no_op() -> None:
    """upsert_horses_batch: 全行に horse_cd が無いとき execute を呼ばない."""
    conn = MagicMock()
    upsert_horses_batch(conn, [{"horse_name": "A"}, {"horse_name": "B"}])
    conn.execute.assert_not_called()


def test_upsert_horses_batch_calls_execute() -> None:
    """upsert_horses_batch: 有効な行があるとき execute を 1 回呼ぶ."""
    conn = MagicMock()
    upsert_horses_batch(
        conn,
        [{"horse_cd": "1234567890", "horse_name": "Horse One"}],
    )
    conn.execute.assert_called_once()
