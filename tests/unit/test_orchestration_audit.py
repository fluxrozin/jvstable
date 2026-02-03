"""orchestration.audit モジュールの単体テスト."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from jvstable.orchestration.audit import audit_load


def test_audit_load_no_run() -> None:
    """照合対象の run がないとき error を返す."""
    with patch(
        "jvstable.orchestration.audit.load_progress",
        return_value={},
    ):
        out = audit_load(MagicMock(), progress_key=None, phase="races")
    assert out["all_ok"] is False
    assert "error" in out
    assert "照合対象の run がありません" in out["error"]


def test_audit_load_progress_key_phase_mismatch() -> None:
    """指定キーの phase が一致しないとき error を返す."""
    with patch(
        "jvstable.orchestration.audit.load_progress",
        return_value={"key1": {"phase": "odds", "record_count_by_spec": {}}},
    ):
        out = audit_load(MagicMock(), progress_key="key1", phase="races")
    assert out["all_ok"] is False
    assert "error" in out
    assert "phase は odds" in out["error"]


def test_audit_load_no_start_end_date() -> None:
    """run に start_date/end_date がないとき error を返す."""
    with patch(
        "jvstable.orchestration.audit.load_progress",
        return_value={
            "key1": {
                "phase": "races",
                "record_count_by_spec": {"RA": 1, "SE": 2},
                "completed_at": "2022-01-01T00:00:00",
            },
        },
    ):
        # progress_key を指定しないので直近の races が選ばれる
        out = audit_load(MagicMock(), progress_key=None, phase="races")
    assert out["all_ok"] is False
    assert "error" in out
    assert "start_date" in out["error"] or "end_date" in out["error"]


def test_audit_load_invalid_date_format() -> None:
    """start_date/end_date の形式が不正なとき error を返す."""
    with patch(
        "jvstable.orchestration.audit.load_progress",
        return_value={
            "key1": {
                "phase": "races",
                "record_count_by_spec": {"RA": 1},
                "start_date": "invalid",
                "end_date": "2022-12-31",
                "completed_at": "2022-01-01T00:00:00",
            },
        },
    ):
        out = audit_load(MagicMock(), progress_key="key1", phase="races")
    assert out["all_ok"] is False
    assert "error" in out
    assert "形式が不正" in out["error"]


def test_audit_load_masters_phase() -> None:
    """phase=masters のとき _audit_masters が呼ばれ DB 件数を返す."""
    engine = MagicMock()
    conn = MagicMock()
    engine.connect.return_value.__enter__.return_value = conn
    engine.connect.return_value.__exit__.return_value = None
    conn.execute.return_value.scalar.side_effect = [100, 50, 30, 40, 20]

    with patch(
        "jvstable.orchestration.audit.load_progress",
        return_value={
            "key1": {
                "phase": "masters",
                "record_count_by_spec": {
                    "UM": 90,
                    "KS": 40,
                    "CH": 25,
                    "BN": 35,
                    "BR": 15,
                },
                "start_date": "2022-01-01",
                "end_date": "2022-12-31",
                "completed_at": "2022-01-01T00:00:00",
            },
        },
    ):
        out = audit_load(engine, progress_key="key1", phase="masters")

    assert out["phase"] == "masters"
    assert out["all_ok"] is True
    assert out["key"] == "key1"
    assert out["expected"]["UM"] == 90
    assert out["actual"]["horses"] == 100
    assert out["UM"]["ok"] is True


def test_audit_load_races_phase() -> None:
    """phase=races のとき _audit_races が呼ばれ RA/SE 件数を比較する."""
    engine = MagicMock()
    conn = MagicMock()
    engine.connect.return_value.__enter__.return_value = conn
    engine.connect.return_value.__exit__.return_value = None
    conn.execute.return_value.scalar.side_effect = [10, 120]

    with patch(
        "jvstable.orchestration.audit.load_progress",
        return_value={
            "key1": {
                "phase": "races",
                "record_count_by_spec": {"RA": 10, "SE": 120},
                "start_date": "2022-01-01",
                "end_date": "2022-01-31",
                "completed_at": "2022-01-01T00:00:00",
            },
        },
    ):
        out = audit_load(engine, progress_key="key1", phase="races")

    assert out["phase"] == "races"
    assert out["all_ok"] is True
    assert out["RA"]["expected"] == 10
    assert out["RA"]["actual"] == 10
    assert out["SE"]["expected"] == 120
    assert out["SE"]["actual"] == 120


def test_audit_load_odds_phase() -> None:
    """phase=odds のとき _audit_odds が呼ばれ actual を返す."""
    engine = MagicMock()
    conn = MagicMock()
    engine.connect.return_value.__enter__.return_value = conn
    engine.connect.return_value.__exit__.return_value = None
    conn.execute.return_value.scalar.side_effect = [100, 200, 50, 80]

    with patch(
        "jvstable.orchestration.audit.load_progress",
        return_value={
            "key1": {
                "phase": "odds",
                "record_count_by_spec": {"O1": 10, "O2": 10},
                "start_date": "2022-01-01",
                "end_date": "2022-01-31",
                "completed_at": "2022-01-01T00:00:00",
            },
        },
    ):
        out = audit_load(engine, progress_key="key1", phase="odds")

    assert out["phase"] == "odds"
    assert out["all_ok"] is True
    assert "actual" in out
    assert out["actual"]["odds"] == 100
    assert out["actual"]["odds_win_history"] == 200


def test_audit_load_mining_phase() -> None:
    """phase=mining のとき _audit_mining が呼ばれる."""
    engine = MagicMock()
    conn = MagicMock()
    engine.connect.return_value.__enter__.return_value = conn
    engine.connect.return_value.__exit__.return_value = None
    conn.execute.return_value.scalar.side_effect = [5, 5]

    with patch(
        "jvstable.orchestration.audit.load_progress",
        return_value={
            "key1": {
                "phase": "mining",
                "record_count_by_spec": {"DM": 5, "TM": 5},
                "start_date": "2022-01-01",
                "end_date": "2022-01-31",
                "completed_at": "2022-01-01T00:00:00",
            },
        },
    ):
        out = audit_load(engine, progress_key="key1", phase="mining")

    assert out["phase"] == "mining"
    assert out["all_ok"] is True
    assert out["DM"]["expected"] == 5
    assert out["DM"]["actual"] == 5


def test_audit_load_latest_run_by_completed_at() -> None:
    """progress_key 未指定時、completed_at が最も新しい run が選ばれる."""
    engine = MagicMock()
    conn = MagicMock()
    engine.connect.return_value.__enter__.return_value = conn
    engine.connect.return_value.__exit__.return_value = None
    conn.execute.return_value.scalar.side_effect = [1, 2]

    with patch(
        "jvstable.orchestration.audit.load_progress",
        return_value={
            "old": {
                "phase": "races",
                "record_count_by_spec": {"RA": 1, "SE": 2},
                "start_date": "2022-01-01",
                "end_date": "2022-01-01",
                "completed_at": "2022-01-01T00:00:00",
            },
            "new": {
                "phase": "races",
                "record_count_by_spec": {"RA": 1, "SE": 2},
                "start_date": "2022-06-01",
                "end_date": "2022-06-30",
                "completed_at": "2022-06-15T00:00:00",
            },
        },
    ):
        out = audit_load(engine, progress_key=None, phase="races")

    assert out["key"] == "new"
    assert out["start_date"] == "2022-06-01"
    assert out["end_date"] == "2022-06-30"
