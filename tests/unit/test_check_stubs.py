"""check_stubs の単体テスト."""

from __future__ import annotations

from jvstable.orchestration.check_stubs import format_check_stubs_output


def test_format_check_stubs_output_empty() -> None:
    """format_check_stubs_output: 全テーブル 0 件のとき見出し・テーブル別 0 件・合計が表示される."""
    data = {
        "horses": [],
        "jockeys": [],
        "trainers": [],
        "owners": [],
        "breeders": [],
    }
    out = format_check_stubs_output(data)
    assert "=== 残留ゴースト検知結果 ===" in out
    assert "horses: 0 件" in out
    assert "jockeys: 0 件" in out
    assert "合計: 0 件" in out


def test_format_check_stubs_output_with_records() -> None:
    """format_check_stubs_output: 検知レコードがあるときテーブル別・件数・一覧が表示される."""
    data = {
        "horses": [
            {"horse_cd": "1234567890", "created_at": "2025-01-01"},
        ],
        "jockeys": [],
        "trainers": [],
        "owners": [],
        "breeders": [],
    }
    out = format_check_stubs_output(data)
    assert "=== 残留ゴースト検知結果 ===" in out
    assert "horses: 1 件" in out
    assert "合計: 1 件" in out
    assert "horse_cd=1234567890" in out
    assert "created_at=2025-01-01" in out
