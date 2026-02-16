"""data_loader モジュールの単体テスト."""

from __future__ import annotations

import json
import threading
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

from pytest_mock import MockerFixture

from jvstable.data_loader import DataLoader
from jvstable.orchestration.metrics import format_elapsed as _format_elapsed
from jvstable.orchestration.progress import (
    clear_progress_run as _clear_progress_run,
)
from jvstable.orchestration.progress import (
    get_progress_key as _get_progress_key,
)
from jvstable.orchestration.progress import (
    load_progress as _load_progress,
)
from jvstable.orchestration.progress import (
    save_progress_run as _save_progress_run,
)


def test_format_elapsed_zero() -> None:
    """_format_elapsed: 0 秒は秒単位で表示する."""
    out = _format_elapsed(0)
    assert "秒" in out
    assert out.endswith("秒")
    assert "秒" in _format_elapsed(0.5)


def test_format_elapsed_negative() -> None:
    """_format_elapsed: 負の値は「0秒」を返す."""
    assert _format_elapsed(-1.0) == "0秒"


def test_format_elapsed_minutes_seconds() -> None:
    """_format_elapsed: 分・秒のみのとき単位を省略しない."""
    out = _format_elapsed(125.5)  # 2分5.5秒
    assert "2分" in out
    assert "5.5秒" in out
    assert "日" not in out
    assert "時間" not in out


def test_format_elapsed_days_hours() -> None:
    """_format_elapsed: 日・時間・分・秒を組み合わせる."""
    out = _format_elapsed(90061.0)  # 1日1時間1分1秒
    assert "1日" in out
    assert "1時間" in out
    assert "1分" in out
    assert "1.0秒" in out


def test_data_loader_race_exists_cached_miss() -> None:
    """DataLoader._race_exists_cached: キャッシュに無いとき DB を問い合わせる."""
    engine = MagicMock()
    conn = MagicMock()
    engine.connect.return_value.__enter__.return_value = conn
    engine.connect.return_value.__exit__.return_value = None
    conn.execute.return_value.fetchone.return_value = (1,)  # 存在する

    loader = DataLoader(db_engine=engine)
    result = loader._race_exists_cached(conn, "202506010101")
    assert result is True
    conn.execute.assert_called_once()
    assert "202506010101" in loader._race_id_cache


def test_data_loader_race_exists_cached_hit() -> None:
    """DataLoader._race_exists_cached: キャッシュに有るとき DB を問い合わせない."""
    engine = MagicMock()
    conn = MagicMock()
    loader = DataLoader(db_engine=engine)
    loader._race_id_cache.add("202506010101")

    result = loader._race_exists_cached(conn, "202506010101")
    assert result is True
    conn.execute.assert_not_called()


def test_data_loader_race_exists_not_found() -> None:
    """DataLoader._race_exists_cached: レースが無いとき False を返す."""
    engine = MagicMock()
    conn = MagicMock()
    conn.execute.return_value.fetchone.return_value = None

    loader = DataLoader(db_engine=engine)
    result = loader._race_exists_cached(conn, "999999999999")
    assert result is False
    assert "999999999999" not in loader._race_id_cache


def test_data_loader_clear_race_id_cache() -> None:
    """DataLoader._clear_race_id_cache: キャッシュを空にする."""
    loader = DataLoader(db_engine=MagicMock())
    loader._race_id_cache.add("202506010101")
    loader._clear_race_id_cache()
    assert len(loader._race_id_cache) == 0


def test_data_loader_clear_race_id_cache_under_lock() -> None:
    """DataLoader._clear_race_id_cache: ロックを取得してから clear する（並行呼び出しで例外が出ない）."""
    engine = MagicMock()
    conn = MagicMock()
    engine.connect.return_value.__enter__.return_value = conn
    engine.connect.return_value.__exit__.return_value = None
    conn.execute.return_value.fetchone.return_value = None  # 存在しない
    loader = DataLoader(db_engine=engine)
    errors: list[Exception] = []

    def clear_many() -> None:
        for _ in range(50):
            try:
                loader._clear_race_id_cache()
            except Exception as e:
                errors.append(e)

    threads = [threading.Thread(target=clear_many) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert len(loader._race_id_cache) == 0


def test_get_progress_key() -> None:
    """_get_progress_key: phase と use_setup と日付で一意キーが生成される."""
    key_setup = _get_progress_key(
        date(2022, 1, 1), date(2023, 1, 1), phase="races", use_setup=True
    )
    key_normal = _get_progress_key(
        date(2022, 1, 1), date(2023, 1, 1), phase="races", use_setup=False
    )
    assert key_setup == "races_setup_2022-01-01_2023-01-01"
    assert key_normal == "races_normal_2022-01-01_2023-01-01"
    assert key_setup != key_normal


def test_load_progress_missing_file(tmp_path: Path, mocker: MockerFixture) -> None:
    """_load_progress: ファイルが無いときは空辞書を返す."""
    mocker.patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path)
    assert _load_progress() == {}


def test_save_and_load_progress(tmp_path: Path, mocker: MockerFixture) -> None:
    """_save_progress_run で保存した内容を _load_progress で読み込める."""
    mocker.patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path)
    key = "races_setup_2022-01-01_2023-01-01"
    run_info = {
        "start_date": "2022-01-01",
        "end_date": "2023-01-01",
        "last_file_index": 50,
        "updated_at": "2026-02-01T00:00:00",
    }
    _save_progress_run(key, run_info)
    runs = _load_progress()
    assert key in runs
    assert runs[key]["last_file_index"] == 50


def test_clear_progress_run(tmp_path: Path, mocker: MockerFixture) -> None:
    """_clear_progress_run: 指定キーの進捗が削除される."""
    mocker.patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path)
    key = "races_setup_2022-01-01_2023-01-01"
    progress_file = tmp_path / "load_progress.json"
    progress_file.write_text(
        json.dumps({"runs": {key: {"last_file_index": 50}}}, ensure_ascii=False),
        encoding="utf-8",
    )
    _clear_progress_run(key)
    runs = _load_progress()
    assert key not in runs


def test_load_progress_invalid_json(tmp_path: Path, mocker: MockerFixture) -> None:
    """_load_progress: JSON が不正なときは空辞書を返す."""
    mocker.patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path)
    progress_file = tmp_path / "load_progress.json"
    progress_file.write_text("not json", encoding="utf-8")
    assert _load_progress() == {}


def test_clear_progress_run_file_not_exists(
    tmp_path: Path, mocker: MockerFixture
) -> None:
    """_clear_progress_run: ファイルが無いときは何もしない."""
    mocker.patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path)
    _clear_progress_run("nonexistent_key")
    assert not (tmp_path / "load_progress.json").exists()


def test_progress_manager_key() -> None:
    """ProgressManager.key が get_progress_key と一致する."""
    from jvstable.orchestration.progress import ProgressManager

    pm = ProgressManager(
        start_date=date(2022, 6, 1),
        end_date=date(2022, 6, 30),
        phase="odds",
        use_setup=True,
    )
    assert pm.key == "odds_setup_2022-06-01_2022-06-30"


# =============================================================================
# DataLoader 追加テスト
# =============================================================================


def test_data_loader_race_exists() -> None:
    """DataLoader._race_exists: DB 存在チェック."""
    engine = MagicMock()
    conn = MagicMock()
    conn.execute.return_value.fetchone.return_value = (1,)

    loader = DataLoader(db_engine=engine)
    assert loader._race_exists(conn, "202506010101") is True


def test_data_loader_race_exists_miss() -> None:
    """DataLoader._race_exists: 見つからないとき False."""
    engine = MagicMock()
    conn = MagicMock()
    conn.execute.return_value.fetchone.return_value = None

    loader = DataLoader(db_engine=engine)
    assert loader._race_exists(conn, "999999999999") is False


def test_data_loader_check_db_connection_success() -> None:
    """check_db_connection: 正常時は例外なし."""
    engine = MagicMock()
    conn = MagicMock()
    engine.connect.return_value.__enter__ = MagicMock(return_value=conn)
    engine.connect.return_value.__exit__ = MagicMock(return_value=False)

    loader = DataLoader(db_engine=engine)
    loader.check_db_connection()  # 例外なし


def test_data_loader_check_db_connection_failure() -> None:
    """check_db_connection: DB接続失敗時は DatabaseConnectionError."""
    from sqlalchemy.exc import OperationalError

    from jvstable.exceptions import DatabaseConnectionError

    engine = MagicMock()
    engine.connect.side_effect = OperationalError(
        "", {}, Exception("connection refused")
    )
    engine.url = MagicMock()
    engine.url.host = "localhost"
    engine.url.port = 5432

    loader = DataLoader(db_engine=engine)
    import pytest

    with pytest.raises(DatabaseConnectionError):
        loader.check_db_connection()


def test_data_loader_compute_fromtime_watermark_none(mocker: MockerFixture) -> None:
    """_compute_fromtime_watermark: watermark が None → 空文字."""
    engine = MagicMock()
    conn = MagicMock()
    engine.connect.return_value.__enter__ = MagicMock(return_value=conn)
    engine.connect.return_value.__exit__ = MagicMock(return_value=False)

    mocker.patch("jvstable.data_loader.get_etl_watermark", return_value=None)
    loader = DataLoader(db_engine=engine)
    result = loader._compute_fromtime_watermark("masters")
    assert result == ""


def test_data_loader_compute_fromtime_watermark_with_value(
    mocker: MockerFixture,
) -> None:
    """_compute_fromtime_watermark: watermark あり → JST 形式の日時文字列."""
    from datetime import datetime, timezone

    engine = MagicMock()
    conn = MagicMock()
    engine.connect.return_value.__enter__ = MagicMock(return_value=conn)
    engine.connect.return_value.__exit__ = MagicMock(return_value=False)

    # UTC 2025-06-15 00:00:00 → JST 2025-06-15 09:00:00
    wm = datetime(2025, 6, 15, 0, 0, 0, tzinfo=timezone.utc)
    mocker.patch("jvstable.data_loader.get_etl_watermark", return_value=wm)
    loader = DataLoader(db_engine=engine)
    result = loader._compute_fromtime_watermark("masters")
    assert result == "20250615090000"


def test_data_loader_compute_fromtime_pedigree(mocker: MockerFixture) -> None:
    """_compute_fromtime_pedigree: pedigree フェーズ用."""
    engine = MagicMock()
    conn = MagicMock()
    engine.connect.return_value.__enter__ = MagicMock(return_value=conn)
    engine.connect.return_value.__exit__ = MagicMock(return_value=False)

    mocker.patch("jvstable.data_loader.get_etl_watermark", return_value=None)
    loader = DataLoader(db_engine=engine)
    result = loader._compute_fromtime_pedigree()
    assert result == ""


def test_data_loader_prepare_load_config(mocker: MockerFixture) -> None:
    """_prepare_load_config: LoadConfig を生成."""
    engine = MagicMock()
    conn = MagicMock()
    engine.connect.return_value.__enter__ = MagicMock(return_value=conn)
    engine.connect.return_value.__exit__ = MagicMock(return_value=False)

    mocker.patch("jvstable.data_loader.get_etl_watermark", return_value=None)
    loader = DataLoader(db_engine=engine)
    config = loader._prepare_load_config(
        start_date=date(2025, 6, 1),
        end_date=date(2025, 6, 30),
        phase="races",
        courses=None,
        use_setup_for_race=False,
    )
    assert config.phase == "races"
    assert config.option == 1
    assert config.start_date == date(2025, 6, 1)
    assert config.end_date == date(2025, 6, 30)


def test_data_loader_prepare_load_config_setup(mocker: MockerFixture) -> None:
    """_prepare_load_config: setup=True → option=4."""
    engine = MagicMock()
    conn = MagicMock()
    engine.connect.return_value.__enter__ = MagicMock(return_value=conn)
    engine.connect.return_value.__exit__ = MagicMock(return_value=False)

    mocker.patch("jvstable.data_loader.get_etl_watermark", return_value=None)
    loader = DataLoader(db_engine=engine)
    config = loader._prepare_load_config(
        start_date=date(2025, 1, 1),
        end_date=date(2025, 12, 31),
        phase="races",
        courses=["06"],
        use_setup_for_race=True,
    )
    assert config.option == 4
    assert config.courses == ["06"]
