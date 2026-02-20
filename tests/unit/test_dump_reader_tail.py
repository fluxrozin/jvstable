"""DumpFileIterator の tail-f モードのテスト."""

from __future__ import annotations

import base64
import json
import os
import threading
import time

from jvstable.infra.dump_reader import DumpFileIterator, PipelinedDumpReader


def _write_meta(f, read_count: int = 10) -> None:
    f.write(json.dumps({"type": "meta", "read_count": read_count}) + "\n")
    f.flush()


def _write_record(f, payload: str = "XX") -> None:
    data_b64 = base64.b64encode(payload.encode("cp932")).decode("ascii")
    f.write(json.dumps({"rc": 1, "d": data_b64}) + "\n")


def _write_file_switch(f, filename: str = "next.jvd") -> None:
    f.write(json.dumps({"rc": -1, "f": filename}) + "\n")
    f.flush()


def _write_eof(f) -> None:
    f.write(json.dumps({"rc": 0}) + "\n")
    f.flush()


class TestDumpFileIteratorTailMode:
    """DumpFileIterator(tail=True) のテスト."""

    def test_tail_reads_complete_file(self, tmp_path):
        """完成済みファイルを tail=True で読んでも正常に動作する."""
        p = tmp_path / "test.jsonl"
        with open(p, "w", encoding="utf-8") as f:
            _write_meta(f, read_count=3)
            for _ in range(3):
                _write_record(f)
            f.flush()
            _write_file_switch(f, "a.jvd")
            for _ in range(2):
                _write_record(f)
            f.flush()
            _write_eof(f)

        records = []
        with DumpFileIterator(str(p), tail=True) as it:
            for rc, data, fname in it:
                records.append((rc, data, fname))
                if rc == 0:
                    break

        data_count = sum(1 for r in records if r[0] > 0)
        eof_count = sum(1 for r in records if r[0] == 0)
        file_switch_count = sum(1 for r in records if r[0] == -1)
        assert data_count == 5
        assert eof_count == 1
        assert file_switch_count == 1

    def test_tail_follows_slow_writer(self, tmp_path):
        """tail=True で writer の遅延書き込みに追従できる."""
        p = tmp_path / "test.jsonl"
        write_done = threading.Event()

        def writer():
            with open(p, "w", encoding="utf-8") as f:
                _write_meta(f, read_count=2)
                time.sleep(0.1)
                _write_record(f)
                f.flush()
                time.sleep(0.1)
                _write_record(f)
                f.flush()
                time.sleep(0.1)
                _write_eof(f)
            write_done.set()

        t = threading.Thread(target=writer)
        t.start()
        time.sleep(0.05)

        records = []
        with DumpFileIterator(str(p), tail=True) as it:
            for rc, data, fname in it:
                records.append(rc)
                if rc == 0:
                    break

        t.join(timeout=5)
        assert records.count(1) == 2
        assert records[-1] == 0

    def test_tail_detects_writer_death(self, tmp_path):
        """writer_pid のプロセスが死亡したら EOF を返す."""
        p = tmp_path / "test.jsonl"
        with open(p, "w", encoding="utf-8") as f:
            _write_meta(f, read_count=5)
            _write_record(f)
            _write_record(f)
            f.flush()
            # EOF を書かずに終了

        # 存在しない PID を指定（プロセス死亡をシミュレーション）
        dead_pid = 99999
        while True:
            try:
                os.kill(dead_pid, 0)
                dead_pid += 1
            except (OSError, ProcessLookupError):
                break

        records = []
        with DumpFileIterator(str(p), tail=True, writer_pid=dead_pid) as it:
            for rc, data, fname in it:
                records.append(rc)
                if rc == 0:
                    break

        assert records.count(1) == 2
        assert records[-1] == 0

    def test_normal_mode_returns_eof_immediately(self, tmp_path):
        """tail=False（デフォルト）ではファイル終端で即座に EOF を返す."""
        p = tmp_path / "test.jsonl"
        with open(p, "w", encoding="utf-8") as f:
            _write_meta(f, read_count=5)
            _write_record(f)
            f.flush()
            # EOF を書かずに終了

        records = []
        with DumpFileIterator(str(p), tail=False) as it:
            for rc, data, fname in it:
                records.append(rc)
                if rc == 0:
                    break

        assert records == [1, 0]

    def test_checkpoint_byte_offset_in_tail_mode(self, tmp_path):
        """tail モードでもチェックポイントオフセットが正しく記録される."""
        p = tmp_path / "test.jsonl"
        with open(p, "w", encoding="utf-8") as f:
            _write_meta(f, read_count=2)
            _write_record(f)
            _write_file_switch(f, "a.jvd")
            _write_record(f)
            _write_eof(f)

        with DumpFileIterator(str(p), tail=True) as it:
            offsets = []
            for rc, data, fname in it:
                if rc == -1:
                    offsets.append(it.checkpoint_byte_offset)
                if rc == 0:
                    break

        assert len(offsets) == 1
        assert offsets[0] > 0

    def test_resume_offset_in_tail_mode(self, tmp_path):
        """tail モードでも resume_offset が正しく動作する."""
        p = tmp_path / "test.jsonl"
        with open(p, "w", encoding="utf-8") as f:
            _write_meta(f, read_count=3)
            _write_record(f)
            _write_file_switch(f, "a.jvd")
            pos = f.tell()
            _write_record(f)
            _write_record(f)
            _write_eof(f)

        records = []
        with DumpFileIterator(str(p), tail=True, resume_offset=pos) as it:
            for rc, data, fname in it:
                records.append(rc)
                if rc == 0:
                    break

        assert records == [1, 1, 0]


class TestPipelinedDumpReaderTailMode:
    """PipelinedDumpReader(tail=True) のテスト."""

    def test_tail_mode_passed_through(self, tmp_path):
        """tail パラメータが内部の DumpFileIterator に伝播する."""
        p = tmp_path / "test.jsonl"
        with open(p, "w", encoding="utf-8") as f:
            _write_meta(f, read_count=2)
            _write_record(f)
            _write_record(f)
            _write_eof(f)

        events = []
        with PipelinedDumpReader(
            str(p),
            phase="races",
            current_dataspec="RACE",
            masters_format=None,
            parse_fn=lambda data, **kw: {
                "record_spec": "RA",
                "data": data,
            },
            skip_raw_fn=lambda *a: False,
            skip_parsed_fn=lambda *a: False,
            tail=True,
        ) as reader:
            for item in reader:
                events.append(item[0])

        assert events.count("R") == 2

    def test_slow_writer_with_pipelined_reader(self, tmp_path):
        """PipelinedDumpReader が tail-f で遅延書き込みに追従する."""
        p = tmp_path / "test.jsonl"

        def writer():
            with open(p, "w", encoding="utf-8") as f:
                _write_meta(f, read_count=2)
                time.sleep(0.1)
                _write_record(f)
                f.flush()
                time.sleep(0.1)
                _write_record(f)
                f.flush()
                _write_eof(f)

        t = threading.Thread(target=writer)
        t.start()
        time.sleep(0.05)

        events = []
        with PipelinedDumpReader(
            str(p),
            phase="races",
            current_dataspec="RACE",
            masters_format=None,
            parse_fn=lambda data, **kw: {
                "record_spec": "RA",
                "data": data,
            },
            skip_raw_fn=lambda *a: False,
            skip_parsed_fn=lambda *a: False,
            tail=True,
        ) as reader:
            for item in reader:
                events.append(item[0])

        t.join(timeout=5)
        assert events.count("R") == 2
