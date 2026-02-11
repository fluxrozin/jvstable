"""orchestration.progress の単体テスト（ProgressManager 中心）."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from unittest.mock import patch

import pytest

from jvstable.orchestration.progress import (
    ProgressManager,
    get_progress_key,
    is_phase_completed,
    load_progress,
    purge_stale_entries,
    reset_all_progress,
    save_progress_run,
)


def test_progress_manager_load_empty(tmp_path: Path) -> None:
    """ProgressManager.load: 進捗が無いとき空辞書を返す."""
    with patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path):
        pm = ProgressManager(
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 31),
            phase="races",
            use_setup=False,
        )
        assert pm.load() == {}


def test_progress_manager_save_and_load(tmp_path: Path) -> None:
    """ProgressManager.save / load: 保存した内容を読み込める."""
    with patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path):
        pm = ProgressManager(
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 31),
            phase="races",
            use_setup=False,
        )
        pm.save({"last_file_index": 5, "custom": "value"})
        info = pm.load()
        assert info.get("last_file_index") == 5
        assert info.get("custom") == "value"
        pm.save({"last_file_index": 7})
        info2 = pm.load()
        assert info2.get("last_file_index") == 7
        assert info2.get("custom") == "value"


def test_progress_manager_clear(tmp_path: Path) -> None:
    """ProgressManager.clear: 進捗が削除される."""
    with patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path):
        pm = ProgressManager(
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 31),
            phase="races",
            use_setup=False,
        )
        pm.save({"last_file_index": 5})
        assert pm.load().get("last_file_index") == 5
        pm.clear()
        assert pm.load() == {}


def test_progress_manager_get_resume_file_index_none(tmp_path: Path) -> None:
    """ProgressManager.get_resume_file_index: 進捗が無いとき None."""
    with patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path):
        pm = ProgressManager(
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 31),
            phase="races",
            use_setup=False,
        )
        assert pm.get_resume_file_index("RACE") is None
        assert pm.get_resume_file_index("DIFF") is None


def test_progress_manager_get_resume_file_index_zero(tmp_path: Path) -> None:
    """ProgressManager.get_resume_file_index: last_file_index が 0 のとき None."""
    with patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path):
        pm = ProgressManager(
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 31),
            phase="masters",
            use_setup=False,
        )
        pm.save({"last_file_index_diff": 0})
        assert pm.get_resume_file_index("DIFF") is None


def test_progress_manager_get_resume_file_index_positive(tmp_path: Path) -> None:
    """ProgressManager.get_resume_file_index: 正の値が保存されているときそれを返す."""
    with patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path):
        pm = ProgressManager(
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 31),
            phase="masters",
            use_setup=False,
        )
        pm.save({"last_file_index_diff": 3})
        assert pm.get_resume_file_index("DIFF") == 3
        pm.save({"last_file_index_difn": 2})
        assert pm.get_resume_file_index("DIFN") == 2


def test_progress_manager_save_file_index(tmp_path: Path) -> None:
    """ProgressManager.save_file_index: ストリーム別にファイルインデックスを保存する."""
    with patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path):
        pm = ProgressManager(
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 31),
            phase="masters",
            use_setup=False,
        )
        pm.save_file_index("DIFF", 5)
        assert pm.get_resume_file_index("DIFF") == 5
        pm.save_file_index("RACE", 10)
        assert pm.get_resume_file_index("RACE") == 10


def test_progress_manager_mark_completed(tmp_path: Path) -> None:
    """ProgressManager.mark_completed: 完了情報が保存される."""
    with patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path):
        pm = ProgressManager(
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 31),
            phase="races",
            use_setup=False,
        )
        pm.mark_completed(record_count_by_spec={"RA": 1, "SE": 2})
        info = pm.load()
        assert info.get("phase") == "races"
        assert info.get("start_date") == "2024-01-01"
        assert info.get("end_date") == "2024-01-31"
        assert info.get("record_count_by_spec") == {"RA": 1, "SE": 2}
        assert "completed_at" in info


def test_progress_manager_mark_completed_without_rcs(tmp_path: Path) -> None:
    """ProgressManager.mark_completed: record_count_by_spec なしでも保存される."""
    with patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path):
        pm = ProgressManager(
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 31),
            phase="races",
            use_setup=False,
        )
        pm.mark_completed()
        info = pm.load()
        assert "completed_at" in info
        assert (
            "record_count_by_spec" not in info
            or info.get("record_count_by_spec") is None
        )


def test_progress_manager_context_enter_exit_no_clear(tmp_path: Path) -> None:
    """ProgressManager __enter__/__exit__: set_clear_on_success 未設定時はクリアしない."""
    with patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path):
        pm = ProgressManager(
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 31),
            phase="races",
            use_setup=False,
        )
        pm.save({"last_file_index": 3})
        with pm:
            assert pm.load().get("last_file_index") == 3
        assert pm.load().get("last_file_index") == 3


def test_progress_manager_context_clear_on_success(tmp_path: Path) -> None:
    """ProgressManager: set_clear_on_success(True) で正常終了時に進捗をクリアする."""
    with patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path):
        pm = ProgressManager(
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 31),
            phase="races",
            use_setup=False,
        )
        pm.save({"last_file_index": 3})
        pm.set_clear_on_success(True)
        with pm:
            pass
        assert pm.load() == {}


def test_progress_manager_context_no_clear_on_exception(tmp_path: Path) -> None:
    """ProgressManager: 例外時は set_clear_on_success でもクリアしない."""
    with patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path):
        pm = ProgressManager(
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 31),
            phase="races",
            use_setup=False,
        )
        pm.save({"last_file_index": 3})
        pm.set_clear_on_success(True)
        with pytest.raises(ValueError):
            with pm:
                raise ValueError("test")
        assert pm.load().get("last_file_index") == 3


def test_save_progress_run_os_error(tmp_path: Path) -> None:
    """save_progress_run: 書き込み失敗時は警告ログのみで例外を出さない."""
    real_open = open

    def open_raise_on_write(path, mode="r", **kwargs):
        if mode == "w":
            raise OSError("Permission denied")
        return real_open(path, mode, **kwargs)

    with patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path):
        key = get_progress_key(
            date(2024, 1, 1), date(2024, 1, 31), phase="races", use_setup=False
        )
        (tmp_path / "load_progress.json").write_text("{}")
        with patch("jvstable.orchestration.progress.open", open_raise_on_write):
            save_progress_run(key, {"last_file_index": 1})
        assert load_progress().get(key, {}).get("last_file_index") != 1


def test_is_phase_completed_true(tmp_path: Path) -> None:
    """is_phase_completed: completed_at と record_count_by_spec があれば True."""
    with patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path):
        key = get_progress_key(
            date(2024, 1, 1), date(2024, 1, 31), phase="races", use_setup=False
        )
        save_progress_run(
            key,
            {
                "completed_at": "2024-01-31T12:00:00",
                "record_count_by_spec": {"RA": 100, "SE": 500},
            },
        )
        assert is_phase_completed(
            date(2024, 1, 1), date(2024, 1, 31), "races", use_setup=False
        )


def test_is_phase_completed_false_no_completed_at(tmp_path: Path) -> None:
    """is_phase_completed: completed_at がなければ False."""
    with patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path):
        key = get_progress_key(
            date(2024, 1, 1), date(2024, 1, 31), phase="races", use_setup=False
        )
        save_progress_run(
            key,
            {
                "last_file_index": 5,
                "record_count_by_spec": {"RA": 100, "SE": 500},
            },
        )
        assert not is_phase_completed(
            date(2024, 1, 1), date(2024, 1, 31), "races", use_setup=False
        )


def test_is_phase_completed_false_no_record_count(tmp_path: Path) -> None:
    """is_phase_completed: record_count_by_spec がなければ False."""
    with patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path):
        key = get_progress_key(
            date(2024, 1, 1), date(2024, 1, 31), phase="races", use_setup=False
        )
        save_progress_run(
            key,
            {
                "completed_at": "2024-01-31T12:00:00",
            },
        )
        assert not is_phase_completed(
            date(2024, 1, 1), date(2024, 1, 31), "races", use_setup=False
        )


def test_is_phase_completed_false_no_entry(tmp_path: Path) -> None:
    """is_phase_completed: 進捗がなければ False."""
    with patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path):
        assert not is_phase_completed(
            date(2024, 1, 1), date(2024, 1, 31), "races", use_setup=False
        )


# =============================================================================
# purge_stale_entries
# =============================================================================


class TestPurgeStaleEntries:
    """purge_stale_entries のテスト."""

    def test_no_progress_file(self, tmp_path: Path) -> None:
        """進捗ファイルが存在しない場合は 0 を返す."""
        with patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path):
            assert purge_stale_entries() == 0

    def test_completed_entries_preserved(self, tmp_path: Path) -> None:
        """completed_at がある完了済みエントリは保持される."""
        with patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path):
            save_progress_run(
                "masters_setup_2024-01-01_2024-01-31",
                {
                    "completed_at": "2024-01-31T12:00:00",
                    "record_count_by_spec": {"UM": 100},
                },
            )
            assert purge_stale_entries() == 0
            runs = load_progress()
            assert "masters_setup_2024-01-01_2024-01-31" in runs

    def test_stale_entry_missing_dump_file(self, tmp_path: Path) -> None:
        """ダンプファイルが存在しない未完了エントリは削除される."""
        with patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path):
            save_progress_run(
                "masters_normal_2024-01-01_2024-01-31",
                {"dump_file_diff": "data/dump/nonexistent.jsonl"},
            )
            assert purge_stale_entries() == 1
            runs = load_progress()
            assert "masters_normal_2024-01-01_2024-01-31" not in runs

    def test_resumable_entry_preserved(self, tmp_path: Path) -> None:
        """ダンプファイルが存在する未完了エントリは保持される（レジューム可能）."""
        with patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path):
            # 実在するダンプファイルを作成
            dump_file = tmp_path / "existing.jsonl"
            dump_file.write_text("{}")
            save_progress_run(
                "masters_normal_2024-01-01_2024-01-31",
                {"dump_file_diff": str(dump_file)},
            )
            assert purge_stale_entries() == 0
            runs = load_progress()
            assert "masters_normal_2024-01-01_2024-01-31" in runs

    def test_no_dump_keys_incomplete(self, tmp_path: Path) -> None:
        """ダンプパスキーが一切ない未完了エントリは削除される."""
        with patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path):
            save_progress_run(
                "mining_normal_2024-01-01_2024-01-31",
                {"last_file_index": 3},
            )
            assert purge_stale_entries() == 1
            runs = load_progress()
            assert "mining_normal_2024-01-01_2024-01-31" not in runs

    def test_mixed_entries(self, tmp_path: Path) -> None:
        """完了・レジューム可能・孤立が混在する場合、孤立のみ削除される."""
        with patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path):
            # 完了済み
            save_progress_run(
                "masters_setup_2024-01-01_2024-01-31",
                {
                    "completed_at": "2024-01-31T12:00:00",
                    "record_count_by_spec": {"UM": 100},
                },
            )
            # 孤立（ダンプ消失）
            save_progress_run(
                "masters_normal_2024-02-01_2024-02-28",
                {"dump_file_diff": "data/dump/gone.jsonl"},
            )
            # 孤立（ダンプパスなし）
            save_progress_run(
                "mining_normal_2024-02-01_2024-02-28",
                {"last_file_index": 5},
            )
            assert purge_stale_entries() == 2
            runs = load_progress()
            assert "masters_setup_2024-01-01_2024-01-31" in runs
            assert "masters_normal_2024-02-01_2024-02-28" not in runs
            assert "mining_normal_2024-02-01_2024-02-28" not in runs

    def test_multiple_dump_keys_one_exists(self, tmp_path: Path) -> None:
        """dump_file_diff と dump_file_difn のうち1つが存在すれば保持される."""
        with patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path):
            dump_file = tmp_path / "difn.jsonl"
            dump_file.write_text("{}")
            save_progress_run(
                "masters_normal_2024-01-01_2024-01-31",
                {
                    "dump_file_diff": "data/dump/gone.jsonl",
                    "dump_file_difn": str(dump_file),
                },
            )
            assert purge_stale_entries() == 0
            runs = load_progress()
            assert "masters_normal_2024-01-01_2024-01-31" in runs


# =============================================================================
# reset_all_progress
# =============================================================================


class TestResetAllProgress:
    """reset_all_progress のテスト."""

    def test_no_progress_file(self, tmp_path: Path) -> None:
        """進捗ファイルが存在しない場合は 0 を返す."""
        with patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path):
            assert reset_all_progress() == 0

    def test_empty_progress(self, tmp_path: Path) -> None:
        """進捗が空の場合は 0 を返す."""
        with patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path):
            (tmp_path / "load_progress.json").write_text('{"runs": {}}')
            assert reset_all_progress() == 0

    def test_clears_all_entries(self, tmp_path: Path) -> None:
        """全エントリが削除される."""
        with patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path):
            save_progress_run(
                "masters_setup_2024-01-01_2024-01-31",
                {
                    "completed_at": "2024-01-31T12:00:00",
                    "record_count_by_spec": {"UM": 100},
                },
            )
            save_progress_run(
                "races_setup_2024-01-01_2024-01-31",
                {
                    "completed_at": "2024-01-31T13:00:00",
                    "record_count_by_spec": {"RA": 50},
                },
            )
            assert reset_all_progress() == 2
            runs = load_progress()
            assert runs == {}

    def test_progress_file_still_exists_after_reset(self, tmp_path: Path) -> None:
        """リセット後もファイル自体は残る（空の runs）."""
        with patch("jvstable.orchestration.progress._PROGRESS_DIR", tmp_path):
            save_progress_run(
                "masters_setup_2024-01-01_2024-01-31",
                {
                    "completed_at": "2024-01-31T12:00:00",
                    "record_count_by_spec": {"UM": 1},
                },
            )
            reset_all_progress()
            path = tmp_path / "load_progress.json"
            assert path.exists()
            import json

            data = json.loads(path.read_text(encoding="utf-8"))
            assert data == {"runs": {}}
