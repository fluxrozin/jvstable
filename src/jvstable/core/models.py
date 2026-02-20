"""共通のデータモデル（ランタイム用 dataclass）.

型ヒント用の定義は core/types.py、ランタイムで受け渡しする dataclass はここに置く。
data_loader と orchestration の両方から参照するモデルを定義し、循環参照を防ぐ。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, Iterator, List, Optional, Tuple

from jvstable.core.types import MastersFormatLiteral, PhaseLiteral


@dataclass
class ReadAndSaveOptions:
    """_read_and_save_data の引数をまとめる dataclass."""

    readcount: int
    courses: Optional[List[str]] = None
    phase: PhaseLiteral = "races"
    masters_format: Optional[MastersFormatLiteral] = None
    current_dataspec: Optional[str] = None
    record_iter: Iterator[Tuple[int, Any, Optional[str]]] | Iterator[Any] | None = None
    total_record_count: Optional[int] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    resume_from_file_index: Optional[int] = None
    resume_byte_offset: Optional[int] = None
    progress_key: Optional[str] = None
    progress_run_info: Optional[Dict[str, Any]] = None
    progress_file_index_key: Optional[str] = None
    option: Optional[int] = None
    dump_file: Optional[str] = None
    tail_mode: bool = False
    writer_pid: Optional[int] = None


__all__ = [
    "ReadAndSaveOptions",
]
