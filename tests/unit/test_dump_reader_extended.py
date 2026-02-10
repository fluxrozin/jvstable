"""infra.dump_reader の拡張テスト.

未カバーのエッジケースをテストする。
"""

from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest

from jvstable.infra.dump_reader import (
    DumpFileIterator,
    DumpResult,
    is_dump_complete,
    read_dump_meta,
    result_from_dump_file,
)


def _collect_records(it: DumpFileIterator) -> list[tuple]:
    """DumpFileIterator からレコードを収集する（EOF で停止）."""
    records = []
    for rc, data, fname in it:
        records.append((rc, data, fname))
        if rc == 0:
            break
    return records


# --- DumpFileIterator ---


class TestDumpFileIteratorExtended:
    """DumpFileIterator の拡張テスト."""

    def test_iterate_records(self, tmp_path: Path) -> None:
        """正常なレコードの読み取り."""
        dump_file = tmp_path / "test.jsonl"
        meta = {"type": "meta", "return_code": 0, "read_count": 2}
        raw_data = "テストデータ".encode("shift_jis")
        b64 = base64.b64encode(raw_data).decode()
        rec1 = {"rc": 1, "d": b64, "f": "file1.jvd"}
        rec2 = {"rc": 0}  # EOF
        dump_file.write_text(
            json.dumps(meta) + "\n" + json.dumps(rec1) + "\n" + json.dumps(rec2) + "\n"
        )
        with DumpFileIterator(str(dump_file)) as it:
            records = _collect_records(it)
        # rc=1 のレコードと rc=0 の EOF
        assert len(records) == 2
        assert records[0][0] == 1  # rc
        assert "テストデータ" in records[0][1]  # decoded data
        assert records[1][0] == 0  # EOF

    def test_file_change_record(self, tmp_path: Path) -> None:
        """rc=-1（ファイル切替）のレコード."""
        dump_file = tmp_path / "test.jsonl"
        meta = {"type": "meta", "return_code": 0, "read_count": 1}
        rec1 = {"rc": -1, "f": "newfile.jvd"}
        rec2 = {"rc": 0}
        dump_file.write_text(
            json.dumps(meta) + "\n" + json.dumps(rec1) + "\n" + json.dumps(rec2) + "\n"
        )
        with DumpFileIterator(str(dump_file)) as it:
            records = _collect_records(it)
        assert records[0][0] == -1
        assert records[0][2] == "newfile.jvd"

    def test_no_meta_line(self, tmp_path: Path) -> None:
        """メタ行がない場合は先頭にシークバックする."""
        dump_file = tmp_path / "test.jsonl"
        rec1 = {"rc": 1, "d": base64.b64encode(b"test").decode(), "f": "f.jvd"}
        rec2 = {"rc": 0}
        dump_file.write_text(json.dumps(rec1) + "\n" + json.dumps(rec2) + "\n")
        with DumpFileIterator(str(dump_file)) as it:
            records = _collect_records(it)
        assert len(records) == 2

    def test_close_already_closed(self, tmp_path: Path) -> None:
        """close を2回呼んでも安全."""
        dump_file = tmp_path / "test.jsonl"
        meta = {"type": "meta", "return_code": 0, "read_count": 0}
        rec = {"rc": 0}
        dump_file.write_text(json.dumps(meta) + "\n" + json.dumps(rec) + "\n")
        it = DumpFileIterator(str(dump_file))
        it.close()
        it.close()  # 2回目も例外が発生しないこと

    def test_unknown_rc(self, tmp_path: Path) -> None:
        """未知の rc 値でもイテレーションが継続する."""
        dump_file = tmp_path / "test.jsonl"
        meta = {"type": "meta", "return_code": 0, "read_count": 1}
        rec1 = {"rc": -999}  # 未知のRC
        rec2 = {"rc": 0}
        dump_file.write_text(
            json.dumps(meta) + "\n" + json.dumps(rec1) + "\n" + json.dumps(rec2) + "\n"
        )
        with DumpFileIterator(str(dump_file)) as it:
            records = _collect_records(it)
        # 未知の rc は (rc, None, filename) として返される
        assert any(r[0] == -999 for r in records)

    def test_context_manager(self, tmp_path: Path) -> None:
        """コンテキストマネージャとして使用できる."""
        dump_file = tmp_path / "test.jsonl"
        meta = {"type": "meta", "return_code": 0, "read_count": 0}
        rec = {"rc": 0}
        dump_file.write_text(json.dumps(meta) + "\n" + json.dumps(rec) + "\n")
        with DumpFileIterator(str(dump_file)) as it:
            assert it is not None
            for rc, _, _ in it:
                if rc == 0:
                    break

    def test_data_with_unicode_decode_error(self, tmp_path: Path) -> None:
        """不正な cp932 バイト列でも errors=replace でデコードされる."""
        dump_file = tmp_path / "test.jsonl"
        meta = {"type": "meta", "return_code": 0, "read_count": 1}
        # 不正なバイト列（cp932 でデコード不可）
        bad_bytes = bytes([0x80, 0xFF, 0xFE])
        b64 = base64.b64encode(bad_bytes).decode()
        rec1 = {"rc": 1, "d": b64, "f": "f.jvd"}
        rec2 = {"rc": 0}
        dump_file.write_text(
            json.dumps(meta) + "\n" + json.dumps(rec1) + "\n" + json.dumps(rec2) + "\n"
        )
        with DumpFileIterator(str(dump_file)) as it:
            records = _collect_records(it)
        # デコード成功（replacementあり）
        assert records[0][0] == 1
        assert records[0][1] is not None


# --- is_dump_complete ---


class TestIsDumpCompleteExtended:
    """is_dump_complete の拡張テスト."""

    def test_small_file(self, tmp_path: Path) -> None:
        """30バイト未満のファイルは不完全."""
        dump_file = tmp_path / "small.jsonl"
        dump_file.write_text("x" * 10)
        assert is_dump_complete(str(dump_file)) is False

    def test_complete_file(self, tmp_path: Path) -> None:
        """メタ行 + EOF マーカーがあるファイルは完全."""
        dump_file = tmp_path / "complete.jsonl"
        meta = {"type": "meta", "return_code": 0, "read_count": 1}
        rec = {"rc": 0}
        content = json.dumps(meta) + "\n" + json.dumps(rec) + "\n"
        dump_file.write_text(content)
        assert is_dump_complete(str(dump_file)) is True

    def test_nonexistent_file(self, tmp_path: Path) -> None:
        """存在しないファイルは不完全."""
        assert is_dump_complete(str(tmp_path / "nonexistent.jsonl")) is False

    def test_no_eof_marker(self, tmp_path: Path) -> None:
        """EOF マーカーがないファイルは不完全."""
        dump_file = tmp_path / "no_eof.jsonl"
        meta = {"type": "meta", "return_code": 0, "read_count": 1}
        rec = {"rc": 1, "d": base64.b64encode(b"data").decode(), "f": "f.jvd"}
        content = json.dumps(meta) + "\n" + json.dumps(rec) + "\n"
        dump_file.write_text(content)
        assert is_dump_complete(str(dump_file)) is False


# --- read_dump_meta ---


class TestReadDumpMeta:
    """read_dump_meta のテスト."""

    def test_valid_meta(self, tmp_path: Path) -> None:
        """正常なメタ行を読み取る."""
        dump_file = tmp_path / "test.jsonl"
        meta = {"type": "meta", "return_code": 0, "read_count": 100}
        dump_file.write_text(json.dumps(meta) + "\n")
        result = read_dump_meta(str(dump_file))
        assert result["return_code"] == 0
        assert result["read_count"] == 100

    def test_missing_file(self, tmp_path: Path) -> None:
        """ファイルが存在しない場合は FileNotFoundError."""
        with pytest.raises(FileNotFoundError):
            read_dump_meta(str(tmp_path / "nonexistent.jsonl"))

    def test_invalid_json(self, tmp_path: Path) -> None:
        """不正な JSON の場合は json.JSONDecodeError（ValueError のサブクラス）."""
        dump_file = tmp_path / "test.jsonl"
        dump_file.write_text("not json\n")
        with pytest.raises(ValueError):
            read_dump_meta(str(dump_file))

    def test_empty_file(self, tmp_path: Path) -> None:
        """空ファイルの場合は ValueError."""
        dump_file = tmp_path / "empty.jsonl"
        dump_file.write_text("")
        with pytest.raises(ValueError, match="空"):
            read_dump_meta(str(dump_file))


# --- result_from_dump_file ---


class TestResultFromDumpFile:
    """result_from_dump_file のテスト."""

    def test_valid_dump_file(self, tmp_path: Path) -> None:
        """正常なダンプファイルから DumpResult を復元する."""
        dump_file = tmp_path / "test.jsonl"
        meta = {
            "type": "meta",
            "return_code": 0,
            "read_count": 50,
            "download_count": 10,
            "timestamp": "20240101120000",
        }
        dump_file.write_text(json.dumps(meta) + "\n")
        result = result_from_dump_file(str(dump_file))
        assert isinstance(result, DumpResult)
        assert result.return_code == 0
        assert result.read_count == 50
        assert result.download_count == 10
        assert result.timestamp == "20240101120000"
        assert result.output_path == str(dump_file)

    def test_missing_fields_use_defaults(self, tmp_path: Path) -> None:
        """メタ行にフィールドが欠けていてもデフォルト値で復元される."""
        dump_file = tmp_path / "partial.jsonl"
        meta = {"type": "meta"}
        dump_file.write_text(json.dumps(meta) + "\n")
        result = result_from_dump_file(str(dump_file))
        assert result.return_code == -1  # デフォルト
        assert result.read_count == 0  # デフォルト
