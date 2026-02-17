"""スクレイピングデータの JSONL チェックポイント.

スクレイピング中にデータを JSONL ファイルへ逐次書き出し、
定期フラッシュ（または最終フラッシュ）でまとめて DB に読み込む。
プロセス異常終了時でも書き込み済みデータを保持し、データ喪失を防止する。

JV-Link のダンプモード（``data/dump/`` に JSONL 書き出し → Python が読み込み）
と同じパターンをスクレイピングにも適用したものである。
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from jvstable.scraping.sites.keibabook import DanwaEntry, TrainingEntry
    from jvstable.scraping.sites.netkeiba import (
        NkCommentEntry,
        NkTrainingEntry,
        RaceNameEntry,
    )
    from jvstable.scraping.sites.nishida import SpeedFigureEntry

logger = logging.getLogger(__name__)

# JSONL ファイル名
_RACE_NAMES_FILE = "race_names.jsonl"
_DANWA_FILE = "danwa.jsonl"
_TRAINING_FILE = "training.jsonl"
_SPEED_FIGURE_FILE = "speed_figure.jsonl"
_NK_COMMENTS_FILE = "nk_comments.jsonl"
_NK_TRAINING_FILE = "nk_training.jsonl"

_ALL_FILES = [
    _RACE_NAMES_FILE,
    _DANWA_FILE,
    _TRAINING_FILE,
    _SPEED_FIGURE_FILE,
    _NK_COMMENTS_FILE,
    _NK_TRAINING_FILE,
]


def _json_default(obj: object) -> str:
    """JSON シリアライズ時の date → ISO 文字列変換."""
    if isinstance(obj, date):
        return obj.isoformat()
    msg = f"Object of type {type(obj).__name__} is not JSON serializable"
    raise TypeError(msg)


class ScrapeCheckpoint:
    """スクレイピングデータの JSONL チェックポイント管理.

    1 ラウンドごとに収集したエントリーを JSONL ファイルへ追記し、
    定期フラッシュ（または最終フラッシュ）でまとめて DB に読み込む。

    ファイルは append モードで書き出すため、プロセスが途中で落ちても
    書き込み済みの行は保持される。

    Args:
        base_dir: JSONL ファイルの保存先ディレクトリ。
                  存在しない場合は自動作成する。
    """

    def __init__(self, base_dir: str | Path = "data/scrape") -> None:
        self._base_dir = Path(base_dir)
        self._base_dir.mkdir(parents=True, exist_ok=True)
        logger.debug("チェックポイントディレクトリ: %s", self._base_dir)

    @property
    def base_dir(self) -> Path:
        """チェックポイントディレクトリのパス."""
        return self._base_dir

    # ------------------------------------------------------------------
    # 書き出し
    # ------------------------------------------------------------------

    def _append_lines(self, filename: str, entries: list[dict[str, Any]]) -> None:
        """JSONL ファイルにエントリーを追記する."""
        if not entries:
            return
        path = self._base_dir / filename
        with open(path, "a", encoding="utf-8") as f:
            for entry in entries:
                f.write(
                    json.dumps(entry, ensure_ascii=False, default=_json_default) + "\n"
                )

    def append_race_names(self, entries: list[RaceNameEntry]) -> None:
        """レース名エントリーを JSONL に追記する."""
        self._append_lines(_RACE_NAMES_FILE, [asdict(e) for e in entries])

    def append_danwa(self, entries: list[DanwaEntry]) -> None:
        """談話エントリーを JSONL に追記する."""
        self._append_lines(_DANWA_FILE, [asdict(e) for e in entries])

    def append_training(self, entries: list[TrainingEntry]) -> None:
        """調教エントリーを JSONL に追記する."""
        self._append_lines(_TRAINING_FILE, [asdict(e) for e in entries])

    def append_speed_figure(self, entries: list[SpeedFigureEntry]) -> None:
        """スピード指数エントリーを JSONL に追記する."""
        self._append_lines(_SPEED_FIGURE_FILE, [asdict(e) for e in entries])

    def append_nk_comments(self, entries: list[NkCommentEntry]) -> None:
        """netkeiba 厩舎コメントエントリーを JSONL に追記する."""
        self._append_lines(_NK_COMMENTS_FILE, [asdict(e) for e in entries])

    def append_nk_training(self, entries: list[NkTrainingEntry]) -> None:
        """netkeiba 調教評価エントリーを JSONL に追記する."""
        self._append_lines(_NK_TRAINING_FILE, [asdict(e) for e in entries])

    # ------------------------------------------------------------------
    # 読み込み
    # ------------------------------------------------------------------

    def _read_lines(self, filename: str) -> list[dict[str, Any]]:
        """JSONL ファイルを読み込んで dict のリストを返す."""
        path = self._base_dir / filename
        if not path.exists():
            return []
        records: list[dict[str, Any]] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped:
                records.append(json.loads(stripped))
        return records

    def load_race_names(self) -> list[RaceNameEntry]:
        """JSONL からレース名エントリーを復元する."""
        from jvstable.scraping.sites.netkeiba import RaceNameEntry

        return [RaceNameEntry(**d) for d in self._read_lines(_RACE_NAMES_FILE)]

    def load_danwa(self) -> list[DanwaEntry]:
        """JSONL から談話エントリーを復元する."""
        from jvstable.scraping.sites.keibabook import DanwaEntry

        return [DanwaEntry(**d) for d in self._read_lines(_DANWA_FILE)]

    def load_training(self) -> list[TrainingEntry]:
        """JSONL から調教エントリーを復元する."""
        from jvstable.scraping.sites.keibabook import TrainingEntry

        return [TrainingEntry(**d) for d in self._read_lines(_TRAINING_FILE)]

    def load_speed_figure(self) -> list[SpeedFigureEntry]:
        """JSONL からスピード指数エントリーを復元する."""
        from jvstable.scraping.sites.nishida import SpeedFigureEntry

        return [SpeedFigureEntry(**d) for d in self._read_lines(_SPEED_FIGURE_FILE)]

    def load_nk_comments(self) -> list[NkCommentEntry]:
        """JSONL から netkeiba 厩舎コメントエントリーを復元する."""
        from jvstable.scraping.sites.netkeiba import NkCommentEntry

        return [NkCommentEntry(**d) for d in self._read_lines(_NK_COMMENTS_FILE)]

    def load_nk_training(self) -> list[NkTrainingEntry]:
        """JSONL から netkeiba 調教評価エントリーを復元する."""
        from jvstable.scraping.sites.netkeiba import NkTrainingEntry

        return [NkTrainingEntry(**d) for d in self._read_lines(_NK_TRAINING_FILE)]

    # ------------------------------------------------------------------
    # 件数取得
    # ------------------------------------------------------------------

    def counts(self) -> dict[str, int]:
        """各 JSONL ファイルの行数（≒エントリー数）を返す."""
        result: dict[str, int] = {}
        for filename in _ALL_FILES:
            path = self._base_dir / filename
            if path.exists():
                count = sum(
                    1
                    for line in path.read_text(encoding="utf-8").splitlines()
                    if line.strip()
                )
                if count > 0:
                    result[filename] = count
        return result

    # ------------------------------------------------------------------
    # クリーンアップ
    # ------------------------------------------------------------------

    def cleanup(self) -> None:
        """チェックポイントファイルを削除する.

        DB フラッシュが完了した後に呼び出す。
        """
        for filename in _ALL_FILES:
            path = self._base_dir / filename
            if path.exists():
                path.unlink()
                logger.debug("チェックポイントファイルを削除: %s", path)

    def has_data(self) -> bool:
        """チェックポイントにデータが存在するかを返す."""
        return any((self._base_dir / f).exists() for f in _ALL_FILES)
