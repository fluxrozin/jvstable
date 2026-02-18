"""JV-Link ダンプファイルの読み取り.

jvlink-bridge.exe dump が出力する JSONL ファイルを読み取り、
run_read_loop の record_iter として使用可能なイテレータを提供する。

PipelinedDumpReader はバックグラウンドスレッドで JSONL 読取 + パースを行い、
メインスレッドの DB 書込と CPU 処理を重ねることで ETL を高速化する。
"""

from __future__ import annotations

import base64
import json
import logging
import queue
import threading
import time
from dataclasses import dataclass
from typing import IO, Any, Callable, Dict, Iterator, Literal, Optional, Tuple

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


# イベント種別
_EVENT_RECORD: Literal["R"] = "R"
_EVENT_FILE_SWITCH: Literal["F"] = "F"
_EVENT_EOF: Literal["E"] = "E"
_EVENT_ERROR: Literal["X"] = "X"

# キューに入るアイテムの型
type _QueueItem = (
    tuple[Literal["R"], str, dict[str, Any], str | None, str | None]
    | tuple[Literal["F"], None, None, None, str | None]
    | tuple[Literal["E"], None, None, None, None]
    | tuple[Literal["X"], BaseException, None, None, None]
)


class PipelinedDumpReader:
    """JSONL 読取 + パースをバックグラウンドスレッドで実行するイテレータ.

    DumpFileIterator + parse_record + スキップ判定をバックグラウンドスレッドで実行し、
    パース済みレコードをキュー経由でメインスレッドに渡す。

    メインスレッドでは route_record + バッファ + DB 書込のみを行うことで、
    パース（CPU バウンド）と DB 書込（I/O バウンド、GIL 解放）を重ねる。

    Yields:
        (event_type, record_spec_or_error, parsed, raw_data, filename)
    """

    def __init__(
        self,
        path: str,
        *,
        phase: str,
        current_dataspec: str | None,
        masters_format: str | None,
        parse_fn: Callable[..., dict[str, Any] | None],
        skip_raw_fn: Callable[[str, str, str | None], bool],
        skip_parsed_fn: Callable[[str, str, str | None], bool],
        queue_size: int = 500,
    ) -> None:
        """初期化.

        Args:
            path: JSONL ダンプファイルのパス
            phase: 処理フェーズ（masters, races, odds 等）
            current_dataspec: データ種別（DIFF, DIFN, RACE 等）
            masters_format: マスタフォーマット（old/new）
            parse_fn: パース関数（parse_record）
            skip_raw_fn: パース前スキップ判定関数（should_skip_raw）
            skip_parsed_fn: パース後スキップ判定関数（should_skip_parsed）
            queue_size: キューの最大サイズ（メモリ制御用）
        """
        self._inner = DumpFileIterator(path)
        self._queue: queue.Queue[_QueueItem] = queue.Queue(maxsize=queue_size)
        self._phase = phase
        self._current_dataspec = current_dataspec
        self._masters_format = masters_format
        self._parse_fn = parse_fn
        self._skip_raw_fn = skip_raw_fn
        self._skip_parsed_fn = skip_parsed_fn
        self._stopped = False
        self._done = False

        self.parse_elapsed_total = 0.0
        self.raw_records_from_stream = 0
        self.raw_record_count_by_head: dict[str, int] = {}

        self._thread = threading.Thread(
            target=self._produce,
            name="pipelined-dump-reader",
            daemon=True,
        )
        self._thread.start()

    def _produce(self) -> None:
        """バックグラウンドスレッドで JSONL 読取 + パースを実行する."""
        parse_fn = self._parse_fn
        skip_raw = self._skip_raw_fn
        skip_parsed = self._skip_parsed_fn
        phase = self._phase
        dataspec = self._current_dataspec
        masters_fmt = self._masters_format if phase == "masters" else None
        put = self._queue.put

        parse_elapsed = 0.0
        raw_count = 0
        head_counts: dict[str, int] = {}

        try:
            inner_iter = iter(self._inner)
            while not self._stopped:
                try:
                    rc, data, filename = next(inner_iter)
                except StopIteration:
                    break

                if rc > 0 and data:
                    raw_count += 1
                    head = data[:2] if isinstance(data, str) else ""
                    if head:
                        head_counts[head] = head_counts.get(head, 0) + 1
                        if skip_raw(head, phase, dataspec):
                            continue

                    t_parse_start = time.monotonic()
                    parsed = parse_fn(data, masters_format=masters_fmt)
                    parse_elapsed += time.monotonic() - t_parse_start

                    if parsed is None:
                        continue

                    record_spec = parsed.get("record_spec", "")
                    if skip_parsed(record_spec, phase, dataspec):
                        continue

                    put((_EVENT_RECORD, record_spec, parsed, data, filename))

                elif rc == -1:
                    put((_EVENT_FILE_SWITCH, None, None, None, filename))

                elif rc == 0:
                    break

        except Exception as e:
            try:
                put((_EVENT_ERROR, e, None, None, None))
            except Exception:
                logger.exception("エラーのキュー投入に失敗")
        finally:
            self.parse_elapsed_total = parse_elapsed
            self.raw_records_from_stream = raw_count
            self.raw_record_count_by_head = head_counts
            try:
                self._queue.put((_EVENT_EOF, None, None, None, None))
            except Exception:
                pass

    def __iter__(self) -> Iterator[_QueueItem]:
        return self

    def __next__(self) -> _QueueItem:
        if self._done:
            raise StopIteration

        item = self._queue.get()
        event = item[0]

        if event == _EVENT_EOF:
            self._done = True
            raise StopIteration
        if event == _EVENT_ERROR:
            self._done = True
            raise item[1]  # type: ignore[misc]

        return item

    def close(self) -> None:
        """リソースを解放する."""
        self._stopped = True
        # キューを排出してプロデューサスレッドのブロックを解除
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        self._inner.close()
        self._thread.join(timeout=5)

    def __enter__(self) -> PipelinedDumpReader:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()
