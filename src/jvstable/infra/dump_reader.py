"""JV-Link ダンプファイルの読み取り.

jvlink-bridge.exe dump が出力する JSONL ファイルを読み取り、
run_read_loop の record_iter として使用可能なイテレータを提供する。
"""

from __future__ import annotations

import base64
import json
import logging
from dataclasses import dataclass
from typing import IO, Any, Dict, Iterator, Optional, Tuple

logger = logging.getLogger(__name__)


@dataclass
class DumpResult:
    """ダンプ結果のメタデータ.

    jvlink-bridge dump の実行結果を保持する。
    JVOpen の戻り値に相当する情報と、ダンプファイルのパスを含む。
    """

    return_code: int
    read_count: int
    download_count: int
    timestamp: str
    output_path: str


def read_dump_meta(path: str) -> Dict[str, Any]:
    """ダンプファイルの先頭行（メタデータ）を読み取る.

    Args:
        path: JSONL ダンプファイルのパス

    Returns:
        メタデータ辞書（type, return_code, read_count, download_count, timestamp）

    Raises:
        FileNotFoundError: ファイルが存在しない場合
        json.JSONDecodeError: メタ行のパースに失敗した場合
    """
    with open(path, "r", encoding="utf-8") as f:
        line = f.readline()
        if not line:
            raise ValueError(f"ダンプファイルが空である: {path}")
        return json.loads(line)


def is_dump_complete(path: str) -> bool:
    """ダンプファイルが完全（メタ行 + EOF マーカーあり）かを判定する.

    レジューム時にダンプファイルの再利用可否を判定するために使用する。
    メタ行が読み取れ、末尾に EOF マーカー ``{"rc":0}`` が存在すれば完全と判定する。

    Args:
        path: ダンプファイルのパス

    Returns:
        ファイルが完全であれば True
    """
    import os

    if not os.path.exists(path):
        return False
    try:
        meta = read_dump_meta(path)
        if meta.get("type") != "meta":
            return False
        file_size = os.path.getsize(path)
        if file_size < 30:
            return False
        # 末尾 200 バイトを読み取り、EOF マーカーを探す
        with open(path, "rb") as f:
            f.seek(max(0, file_size - 200))
            tail = f.read().decode("utf-8", errors="replace").rstrip()
            last_line = tail.split("\n")[-1].strip()
            return '"rc":0' in last_line or '"rc": 0' in last_line
    except Exception:
        return False


def result_from_dump_file(path: str) -> DumpResult:
    """ダンプファイルのメタ行から DumpResult を復元する.

    レジューム時に既存ダンプファイルから DumpResult を再構築するために使用する。

    Args:
        path: ダンプファイルのパス

    Returns:
        メタデータから復元した DumpResult

    Raises:
        FileNotFoundError: ファイルが存在しない場合
        ValueError: メタ行のパースに失敗した場合
    """
    meta = read_dump_meta(path)
    return DumpResult(
        return_code=meta.get("return_code", -1),
        read_count=meta.get("read_count", 0),
        download_count=meta.get("download_count", 0),
        timestamp=meta.get("timestamp", ""),
        output_path=path,
    )


class DumpFileIterator:
    """ダンプファイル（JSONL）からレコードを読み取るイテレータ.

    jvlink-bridge.exe dump が出力した JSONL ファイルを読み取り、
    (return_code, data, filename) タプルを返す。
    これは JRAVanAPI.jv_read() と同じインターフェースであり、
    run_read_loop の record_iter として使用できる。

    JSONL フォーマット:
        1行目: {"type":"meta","return_code":0,"read_count":99,...}  ← スキップ
        以降:  {"rc":1,"d":"<base64>","f":"filename.jvd"}          ← データ
               {"rc":-1,"f":"filename.jvd"}                        ← ファイル切替
               {"rc":0}                                            ← EOF
    """

    def __init__(self, path: str) -> None:
        """イテレータを初期化する.

        Args:
            path: JSONL ダンプファイルのパス
        """
        self._path = path
        self._file: IO[str] = open(path, "r", encoding="utf-8")  # noqa: SIM115
        # メタ行を読み飛ばす（DumpResult で既に処理済み）
        first_line = self._file.readline()
        if first_line:
            try:
                meta = json.loads(first_line)
                if meta.get("type") != "meta":
                    # メタ行がない場合はファイルを巻き戻す
                    self._file.seek(0)
            except json.JSONDecodeError:
                self._file.seek(0)

    def __iter__(self) -> Iterator[Tuple[int, Optional[str], Optional[str]]]:
        return self

    def __next__(self) -> Tuple[int, Optional[str], Optional[str]]:
        line = self._file.readline()
        if not line or not line.strip():
            # ファイル終端（EOF 行が欠落している場合のフォールバック）
            return (0, None, None)

        record = json.loads(line)
        rc: int = record.get("rc", 0)

        if rc > 0:
            # データレコード: base64 デコード → cp932 デコード
            data: Optional[str] = None
            data_b64 = record.get("d")
            if data_b64:
                raw_bytes = base64.b64decode(data_b64)
                try:
                    data = raw_bytes.decode("cp932")
                except UnicodeDecodeError:
                    data = raw_bytes.decode("cp932", errors="replace")
            filename: Optional[str] = record.get("f")
            return (rc, data, filename)

        if rc == -1:
            # ファイル切替
            return (-1, None, record.get("f"))

        if rc == 0:
            # EOF
            return (0, None, None)

        # その他（エラー等）
        return (rc, None, record.get("f"))

    def close(self) -> None:
        """ファイルを閉じる."""
        try:
            self._file.close()
        except Exception:
            pass

    def __enter__(self) -> DumpFileIterator:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()
