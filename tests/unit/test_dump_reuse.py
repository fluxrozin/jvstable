"""ダンプファイル再利用ロジックの単体テスト."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from jvstable.infra.dump_reader import (
    DumpResult,
    is_dump_complete,
    is_dump_partial,
    result_from_dump_file,
)


def _write_dump_file(
    path: Path, *, meta: dict[str, Any] | None = None, eof: bool = True
) -> str:
    """テスト用のダンプファイルを作成する.

    Args:
        path: ファイルパス
        meta: メタデータ行の辞書（デフォルトで有効なメタ行）
        eof: EOF マーカーを含めるか

    Returns:
        ファイルパスの文字列
    """
    if meta is None:
        meta = {
            "type": "meta",
            "return_code": 0,
            "read_count": 10,
            "download_count": 5,
            "timestamp": "20260210120000",
        }
    lines = [json.dumps(meta, ensure_ascii=False)]
    # データ行を1つ追加
    lines.append(json.dumps({"rc": 1, "d": "dGVzdA==", "f": "test.jvd"}))
    if eof:
        lines.append(json.dumps({"rc": 0}))
    path.write_text("\n".join(lines), encoding="utf-8")
    return str(path)


class TestIsDumpComplete:
    """is_dump_complete のテスト."""

    def test_valid_dump_file(self, tmp_path: Path) -> None:
        """メタ行 + データ行 + EOF マーカーがある場合は True."""
        dump = _write_dump_file(tmp_path / "valid.jsonl")
        assert is_dump_complete(dump) is True

    def test_missing_file(self) -> None:
        """ファイルが存在しない場合は False."""
        assert is_dump_complete("/nonexistent/path.jsonl") is False

    def test_no_eof_marker(self, tmp_path: Path) -> None:
        """EOF マーカーがない場合は False."""
        dump = _write_dump_file(tmp_path / "no_eof.jsonl", eof=False)
        assert is_dump_complete(dump) is False

    def test_invalid_meta(self, tmp_path: Path) -> None:
        """メタ行の type が meta でない場合は False."""
        dump = _write_dump_file(
            tmp_path / "bad_meta.jsonl",
            meta={"type": "unknown", "return_code": 0},
        )
        assert is_dump_complete(dump) is False

    def test_empty_file(self, tmp_path: Path) -> None:
        """空ファイルは False."""
        empty = tmp_path / "empty.jsonl"
        empty.write_text("", encoding="utf-8")
        assert is_dump_complete(str(empty)) is False

    def test_meta_only(self, tmp_path: Path) -> None:
        """メタ行のみ（データなし、EOF なし）は False."""
        meta_only = tmp_path / "meta_only.jsonl"
        meta_only.write_text(
            json.dumps({"type": "meta", "return_code": 0, "read_count": 0}),
            encoding="utf-8",
        )
        assert is_dump_complete(str(meta_only)) is False


class TestResultFromDumpFile:
    """result_from_dump_file のテスト."""

    def test_normal(self, tmp_path: Path) -> None:
        """メタ行から DumpResult を正しく復元する."""
        meta = {
            "type": "meta",
            "return_code": 0,
            "read_count": 42,
            "download_count": 10,
            "timestamp": "20260210000000",
        }
        dump = _write_dump_file(tmp_path / "normal.jsonl", meta=meta)
        result = result_from_dump_file(dump)
        assert isinstance(result, DumpResult)
        assert result.return_code == 0
        assert result.read_count == 42
        assert result.download_count == 10
        assert result.timestamp == "20260210000000"
        assert result.output_path == dump

    def test_missing_file(self) -> None:
        """ファイルが存在しない場合は FileNotFoundError."""
        with pytest.raises(FileNotFoundError):
            result_from_dump_file("/nonexistent/path.jsonl")

    def test_missing_fields_defaults(self, tmp_path: Path) -> None:
        """メタ行にフィールドが欠けている場合はデフォルト値を返す."""
        meta = {"type": "meta"}
        dump = _write_dump_file(tmp_path / "partial.jsonl", meta=meta)
        result = result_from_dump_file(dump)
        assert result.return_code == -1
        assert result.read_count == 0
        assert result.download_count == 0
        assert result.timestamp == ""


class TestIsDumpPartial:
    """is_dump_partial のテスト."""

    def test_incomplete_dump_is_partial(self, tmp_path: Path) -> None:
        """メタ行 + データ行あり、EOF マーカーなしの場合は True."""
        dump = _write_dump_file(tmp_path / "no_eof.jsonl", eof=False)
        assert is_dump_partial(dump) is True

    def test_complete_dump_is_not_partial(self, tmp_path: Path) -> None:
        """完全なダンプ（EOF マーカーあり）は False."""
        dump = _write_dump_file(tmp_path / "complete.jsonl", eof=True)
        assert is_dump_partial(dump) is False

    def test_missing_file(self) -> None:
        """ファイルが存在しない場合は False."""
        assert is_dump_partial("/nonexistent/path.jsonl") is False

    def test_empty_file(self, tmp_path: Path) -> None:
        """空ファイルは False."""
        empty = tmp_path / "empty.jsonl"
        empty.write_text("", encoding="utf-8")
        assert is_dump_partial(str(empty)) is False

    def test_invalid_meta(self, tmp_path: Path) -> None:
        """メタ行の type が meta でない場合は False."""
        dump = _write_dump_file(
            tmp_path / "bad_meta.jsonl",
            meta={"type": "unknown", "return_code": 0},
            eof=False,
        )
        assert is_dump_partial(dump) is False

    def test_tiny_file_not_partial(self, tmp_path: Path) -> None:
        """メタ行のみでデータがほぼない場合は False（200バイト以下）."""
        tiny = tmp_path / "tiny.jsonl"
        meta = json.dumps({"type": "meta", "return_code": 0, "read_count": 0})
        tiny.write_text(meta, encoding="utf-8")
        assert is_dump_partial(str(tiny)) is False
