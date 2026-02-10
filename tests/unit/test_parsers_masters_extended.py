"""parsers.masters の拡張テスト.

エッジケース（データ長不足、空コード、例外処理）をテストする。
"""

from __future__ import annotations

from jvstable.parsers.masters import (
    parse_bn,
    parse_br,
    parse_ch,
    parse_ks,
    parse_um,
)


def _make_sjis(text: str, length: int) -> bytes:
    """指定長の Shift-JIS バイト列を生成する."""
    encoded = text.encode("shift_jis")
    if len(encoded) < length:
        encoded += b" " * (length - len(encoded))
    return encoded[:length]


# --- parse_um ---


class TestParseUmEdgeCases:
    """parse_um のエッジケーステスト."""

    def test_too_short_data(self) -> None:
        """データが短すぎると None."""
        result = parse_um(b"x" * 10)
        assert result is None

    def test_empty_horse_cd(self) -> None:
        """horse_cd が空のとき None."""
        # UM レコードの先頭部分を構築（horse_cd が空白）
        data = b"UM" + b" " * 2000
        result = parse_um(data)
        assert result is None

    def test_exception_handling(self) -> None:
        """パースエラー時は None を返す（Fail-Soft）."""
        # 不正なバイト列
        result = parse_um(b"\xff" * 5)
        assert result is None


# --- parse_ks ---


class TestParseKsEdgeCases:
    """parse_ks のエッジケーステスト."""

    def test_too_short_data(self) -> None:
        """データが短すぎると None."""
        result = parse_ks(b"KS" + b"x" * 10)
        assert result is None

    def test_empty_jockey_cd(self) -> None:
        """jockey_cd が空のとき None."""
        data = b"KS" + b" " * 3000
        result = parse_ks(data)
        assert result is None

    def test_wrong_record_spec(self) -> None:
        """レコード種別が KS でないとき None."""
        data = b"XX" + b" " * 3000
        result = parse_ks(data)
        assert result is None

    def test_exception_handling(self) -> None:
        """パースエラー時は None."""
        result = parse_ks(b"\xff" * 5)
        assert result is None


# --- parse_ch ---


class TestParseChEdgeCases:
    """parse_ch のエッジケーステスト."""

    def test_too_short_data(self) -> None:
        """データが短すぎると None."""
        result = parse_ch(b"CH" + b"x" * 10)
        assert result is None

    def test_wrong_record_spec(self) -> None:
        """レコード種別が CH でないとき None."""
        data = b"XX" + b" " * 3000
        result = parse_ch(data)
        assert result is None

    def test_empty_trainer_cd(self) -> None:
        """trainer_cd が空のとき None."""
        data = b"CH" + b" " * 3000
        result = parse_ch(data)
        assert result is None

    def test_exception_handling(self) -> None:
        """パースエラー時は None."""
        result = parse_ch(b"\xff" * 5)
        assert result is None


# --- parse_bn ---


class TestParseBnEdgeCases:
    """parse_bn のエッジケーステスト."""

    def test_too_short_data(self) -> None:
        """データが短すぎると None."""
        result = parse_bn(b"BN" + b"x" * 10)
        assert result is None

    def test_wrong_record_spec(self) -> None:
        """レコード種別が BN でないとき None."""
        data = b"XX" + b" " * 3000
        result = parse_bn(data)
        assert result is None

    def test_empty_owner_cd(self) -> None:
        """owner_cd が空のとき None."""
        data = b"BN" + b" " * 3000
        result = parse_bn(data)
        assert result is None

    def test_exception_handling(self) -> None:
        """パースエラー時は None."""
        result = parse_bn(b"\xff" * 5)
        assert result is None


# --- parse_br ---


class TestParseBrEdgeCases:
    """parse_br のエッジケーステスト."""

    def test_too_short_data(self) -> None:
        """データが短すぎると None."""
        result = parse_br(b"BR" + b"x" * 10)
        assert result is None

    def test_wrong_record_spec(self) -> None:
        """レコード種別が BR でないとき None."""
        data = b"XX" + b" " * 3000
        result = parse_br(data)
        assert result is None

    def test_exception_handling(self) -> None:
        """パースエラー時は None."""
        result = parse_br(b"\xff" * 5)
        assert result is None
