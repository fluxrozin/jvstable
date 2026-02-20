"""レジューム用進捗管理モジュール.

logs/load_progress.json を介して、ETL 処理の進捗を保存・復元する。
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# プロジェクトルートの logs ディレクトリ
_PROGRESS_DIR = Path(__file__).resolve().parent.parent.parent.parent / "logs"


_REPLACE_MAX_RETRIES = 5
_REPLACE_INITIAL_WAIT = 0.1


def _atomic_json_write(path: Path, data: dict[str, Any]) -> None:
    """JSON ファイルをアトミックに書き込む.

    一時ファイルに書き込んでから os.replace でリネームすることで、
    クラッシュ時にファイルが破損するリスクを排除する。
    Windows + Dropbox 環境ではファイルロック競合が起きうるため、
    os.replace をリトライする。
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(
        dir=str(path.parent), suffix=".tmp", prefix=".progress_"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        wait = _REPLACE_INITIAL_WAIT
        for attempt in range(_REPLACE_MAX_RETRIES):
            try:
                os.replace(tmp_path, str(path))
                return
            except PermissionError:
                if attempt == _REPLACE_MAX_RETRIES - 1:
                    raise
                logger.debug(
                    "os.replace リトライ %d/%d (%.1f秒後)",
                    attempt + 1,
                    _REPLACE_MAX_RETRIES,
                    wait,
                )
                time.sleep(wait)
                wait = min(wait * 2, 2.0)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def get_progress_key(
    start_date: date,
    end_date: date,
    phase: str,
    use_setup: bool,
) -> str:
    """レジューム用の一意キーを返す."""
    setup_suffix = "_setup" if use_setup else "_normal"
    return f"{phase}{setup_suffix}_{start_date!s}_{end_date!s}"


def load_progress() -> dict[str, Any]:
    """進捗ファイルを読み込む. 存在しなければ空辞書."""
    path = _PROGRESS_DIR / "load_progress.json"
    if not path.exists():
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
            return data.get("runs", {})
    except (json.JSONDecodeError, OSError) as e:
        logger.debug("進捗ファイル読み込みスキップ: %s", e)
        return {}


def save_progress_run(
    key: str,
    run_info: dict[str, Any],
    *,
    replace: bool = False,
) -> None:
    """指定キーの進捗を1件だけ保存する. 他キーは維持する.

    Args:
        key: 進捗キー
        run_info: 保存する進捗情報
        replace: True の場合はマージせず置き換える（完了時に途中経過フィールドをクリア）
    """
    path = _PROGRESS_DIR / "load_progress.json"
    runs = load_progress()
    if replace:
        runs[key] = run_info
    else:
        runs[key] = {**runs.get(key, {}), **run_info}
    try:
        _atomic_json_write(path, {"runs": runs})
    except OSError as e:
        logger.warning("進捗ファイルの保存に失敗: %s", e)


def clear_progress_run(key: str) -> None:
    """指定キーの進捗を削除する."""
    path = _PROGRESS_DIR / "load_progress.json"
    if not path.exists():
        return
    try:
        runs = load_progress()
        if key in runs:
            del runs[key]
            _atomic_json_write(path, {"runs": runs})
    except (json.JSONDecodeError, OSError) as e:
        logger.debug("進捗クリアスキップ: %s", e)


def reset_all_progress() -> int:
    """全進捗をリセットする（DB再構築時に使用）.

    Returns:
        削除したエントリ数
    """
    path = _PROGRESS_DIR / "load_progress.json"
    if not path.exists():
        return 0
    runs = load_progress()
    count = len(runs)
    if count == 0:
        return 0
    try:
        _atomic_json_write(path, {"runs": {}})
        logger.info("進捗ファイルをリセットした（%d 件のエントリを削除）", count)
    except OSError as e:
        logger.warning("進捗ファイルのリセットに失敗: %s", e)
        return 0
    return count


def is_phase_completed(
    start_date: date,
    end_date: date,
    phase: str,
    use_setup: bool,
) -> bool:
    """指定フェーズが完了済みかどうかを返す.

    completed_at と record_count_by_spec の両方が存在すれば完了済みと判定する。
    これにより、DBリセット後に load_progress.json が残っている場合でも、
    record_count_by_spec がなければ再実行される。

    Args:
        start_date: 開始日
        end_date: 終了日
        phase: フェーズ名
        use_setup: セットアップモードか

    Returns:
        完了済みなら True
    """
    key = get_progress_key(start_date, end_date, phase, use_setup)
    runs = load_progress()
    run_info = runs.get(key, {})
    return bool(run_info.get("completed_at") and run_info.get("record_count_by_spec"))


_DUMP_FILE_KEYS = (
    "dump_file",
    "dump_file_diff",
    "dump_file_difn",
    "dump_file_blod",
    "dump_file_bldn",
    "dump_file_snap",
    "dump_file_snpn",
)


def _has_stream_completed(info: dict[str, Any]) -> bool:
    """エントリに中間ストリーム完了マーカーが1つでも存在するかを判定する."""
    return any(k.startswith("stream_completed_") and info[k] for k in info)


def purge_stale_entries() -> int:
    """ダンプファイルが消失した未完了エントリを削除する.

    以下の条件を**すべて**満たすエントリを孤立とみなし削除する:
    - ``completed_at`` が存在しない（未完了）
    - ``stream_completed_*`` マーカーが一切ない（中間ストリーム完了もなし）
    - エントリ内のダンプファイルパスがすべて存在しない、またはダンプパスキーが一切ない

    Returns:
        削除したエントリ数
    """
    path = _PROGRESS_DIR / "load_progress.json"
    if not path.exists():
        return 0

    runs = load_progress()
    if not runs:
        return 0

    stale_keys: list[str] = []
    for key, info in runs.items():
        if info.get("completed_at"):
            continue

        # 中間ストリームが完了済みのエントリは保持する
        # （完了済みストリームのスキップに必要なため）
        if _has_stream_completed(info):
            continue

        dump_paths = [info[k] for k in _DUMP_FILE_KEYS if k in info and info[k]]

        if not dump_paths:
            stale_keys.append(key)
            continue

        if any(os.path.exists(p) for p in dump_paths):
            continue

        stale_keys.append(key)

    if not stale_keys:
        return 0

    for key in stale_keys:
        del runs[key]
        logger.info("孤立した進捗エントリを削除: %s", key)

    try:
        _atomic_json_write(path, {"runs": runs})
    except OSError as e:
        logger.warning("進捗ファイルの保存に失敗: %s", e)

    return len(stale_keys)


class ProgressManager:
    """レジューム用進捗管理クラス.

    進捗ファイル操作を集約し、レジュームインデックスの取得・保存を提供する。
    """

    def __init__(
        self,
        start_date: date,
        end_date: date,
        phase: str,
        use_setup: bool = False,
    ) -> None:
        """初期化."""
        self.start_date = start_date
        self.end_date = end_date
        self.phase = phase
        self.use_setup = use_setup
        self._key = get_progress_key(start_date, end_date, phase, use_setup)

    @property
    def key(self) -> str:
        """進捗キーを返す."""
        return self._key

    def load(self) -> dict[str, Any]:
        """現在のキーの進捗情報を返す。なければ空辞書。"""
        runs = load_progress()
        return runs.get(self._key, {})

    def save(self, run_info: dict[str, Any]) -> None:
        """進捗情報を保存する（マージ）。"""
        save_progress_run(self._key, run_info)

    def clear(self) -> None:
        """進捗情報を削除する。"""
        clear_progress_run(self._key)

    def get_resume_file_index(self, stream: str) -> int | None:
        """レジュームするファイルインデックスを返す.

        Args:
            stream: "DIFF", "DIFN", "RACE", "MING" などのストリーム種別

        Returns:
            前回処理済みのファイルインデックス。レジュームしない場合は None。
        """
        info = self.load()
        key_name = f"last_file_index_{stream.lower()}"
        last = info.get(key_name)
        if isinstance(last, int) and last > 0:
            return last
        return None

    def save_file_index(self, stream: str, file_index: int) -> None:
        """ファイルインデックスを保存する.

        Args:
            stream: "DIFF", "DIFN", "RACE", "MING" などのストリーム種別
            file_index: 処理済みファイルインデックス
        """
        key_name = f"last_file_index_{stream.lower()}"
        self.save({key_name: file_index})

    def mark_completed(
        self,
        record_count_by_spec: dict[str, int] | None = None,
    ) -> None:
        """完了をマークする.

        完了時は途中経過フィールド(last_file_index, last_filename, updated_at 等)を
        削除し、最終結果のみを保持する。
        """
        # 完了時は新しい辞書で置き換え（途中経過フィールドを削除）
        info: dict[str, Any] = {
            "start_date": str(self.start_date),
            "end_date": str(self.end_date),
            "phase": self.phase,
        }
        if record_count_by_spec:
            info["record_count_by_spec"] = record_count_by_spec
        info["completed_at"] = datetime.now().isoformat()
        # マージではなく置き換え
        self._replace(info)

    def _replace(self, run_info: dict[str, Any]) -> None:
        """進捗情報を置き換える（マージではなく上書き）."""
        save_progress_run(self._key, run_info, replace=True)

    # コンテキストマネージャサポート
    _should_clear_on_exit: bool = False

    def __enter__(self) -> "ProgressManager":
        """コンテキスト開始. レジューム情報があればログ出力."""
        info = self.load()
        if info:
            resume_index = info.get("last_file_index")
            if resume_index:
                logger.info(
                    "レジューム: ファイル %s から再開します(前回 %s ファイルまで処理済み)",
                    resume_index,
                    resume_index,
                )
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: Any,
    ) -> None:
        """コンテキスト終了. 正常終了時はフラグに応じて進捗をクリア."""
        if exc_type is None and self._should_clear_on_exit:
            self.clear()
            logger.info("レジューム用進捗をクリアしました(正常完了): %s", self._key)

    def set_clear_on_success(self, clear: bool = True) -> None:
        """正常終了時に進捗をクリアするかを設定する."""
        self._should_clear_on_exit = clear
