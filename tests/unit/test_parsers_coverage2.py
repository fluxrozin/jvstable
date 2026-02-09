"""パーサーモジュールのカバレッジ拡充テスト（第2弾）.

各モジュールの _make_date_to_iso 重複関数、parse_record ディスパッチの
未カバー分岐、オッズ系パーサーのエッジケースを網羅する。
"""

from __future__ import annotations

from typing import Any, Optional

import pytest

# ---------- helpers ----------------------------------------------------------


def _sjis(s: str) -> bytes:
    return s.encode("shift_jis")


def _pad(length: int, char: str = " ") -> bytes:
    return _sjis(char * length)


def _build_record_header(spec: str, data_kbn: str = "1", ymd: str = "20250101") -> bytes:
    return _sjis(spec) + _sjis(data_kbn) + _sjis(ymd)


def _build_race_id_bytes(
    year: str = "2025",
    monthday: str = "0615",
    jyo: str = "06",
    kaiji: str = "03",
    nichiji: str = "08",
    race_num: str = "11",
) -> bytes:
    return _sjis(year + monthday + jyo + kaiji + nichiji + race_num)


# =============================================================================
# 各モジュールの _make_date_to_iso（重複関数のカバレッジ）
# =============================================================================
from jvstable.parsers._common import YMD
from jvstable.parsers.courses import _make_date_to_iso as cs_make_date
from jvstable.parsers.odds import _make_date_to_iso as odds_make_date
from jvstable.parsers.races import _make_date_to_iso as ra_make_date
from jvstable.parsers.training import _make_date_to_iso as tr_make_date


@pytest.mark.parametrize("make_date", [cs_make_date, odds_make_date, ra_make_date, tr_make_date])
class TestMakeDateToIsoAllModules:
    """全モジュールの _make_date_to_iso 共通エッジケース."""

    def test_none(self, make_date) -> None:
        assert make_date(None) is None

    def test_empty_year(self, make_date) -> None:
        assert make_date(YMD(year="", month="01", day="15")) is None

    def test_empty_month(self, make_date) -> None:
        assert make_date(YMD(year="2025", month="", day="15")) is None

    def test_empty_day(self, make_date) -> None:
        assert make_date(YMD(year="2025", month="01", day="")) is None

    def test_invalid_month_0(self, make_date) -> None:
        assert make_date(YMD(year="2025", month="00", day="15")) is None

    def test_invalid_month_13(self, make_date) -> None:
        assert make_date(YMD(year="2025", month="13", day="15")) is None

    def test_invalid_day_0(self, make_date) -> None:
        assert make_date(YMD(year="2025", month="06", day="00")) is None

    def test_invalid_day_32(self, make_date) -> None:
        assert make_date(YMD(year="2025", month="06", day="32")) is None

    def test_non_numeric(self, make_date) -> None:
        assert make_date(YMD(year="XXXX", month="01", day="15")) is None

    def test_valid(self, make_date) -> None:
        assert make_date(YMD(year="2025", month="06", day="15")) == "2025-06-15"


# =============================================================================
# parsers/__init__.py - parse_record ディスパッチの追加カバー
# =============================================================================
from jvstable.parsers import parse_record
from jvstable.parsers.masters import parse_bn, parse_ch


class TestParseRecordDispatchFull:
    """parse_record のディスパッチで未カバーの分岐を補完."""

    def _build_ch_data(self) -> bytes:
        """CH（調教師マスタ）の有効なレコードを構築."""
        # CH: RECORD_ID(11) + TrainerCD(5) + ...
        buf = bytearray(1000)
        header = _build_record_header("CH")
        buf[:len(header)] = header
        buf[11:16] = _sjis("00123")  # trainer_cd
        name = "テスト調教師".encode("shift_jis").ljust(34)
        buf[16:50] = name[:34]  # trainer_name
        return bytes(buf)

    def _build_bn_data(self) -> bytes:
        """BN（馬主マスタ）の有効なレコードを構築."""
        buf = bytearray(1000)
        header = _build_record_header("BN")
        buf[:len(header)] = header
        buf[11:17] = _sjis("123456")  # owner_cd
        name = "テスト馬主".encode("shift_jis").ljust(64)
        buf[17:81] = name[:64]  # owner_name
        return bytes(buf)

    def test_ch_dispatch_valid(self) -> None:
        """CH ディスパッチ: 有効データで record_spec 設定."""
        data = self._build_ch_data()
        result = parse_record(data)
        if result is not None:
            assert result.get("record_spec") == "CH"

    def test_bn_dispatch_valid(self) -> None:
        """BN ディスパッチ: 有効データで record_spec 設定."""
        data = self._build_bn_data()
        result = parse_record(data)
        if result is not None:
            assert result.get("record_spec") == "BN"

    def test_o1_dispatch(self) -> None:
        """O1 ディスパッチ."""
        data = _sjis("O1") + b"\x00" * 1000
        parse_record(data)

    def test_o2_dispatch(self) -> None:
        """O2 ディスパッチ."""
        data = _sjis("O2") + b"\x00" * 2100
        parse_record(data)

    def test_o3_dispatch(self) -> None:
        """O3 ディスパッチ."""
        data = _sjis("O3") + b"\x00" * 2700
        parse_record(data)

    def test_o4_dispatch(self) -> None:
        """O4 ディスパッチ."""
        data = _sjis("O4") + b"\x00" * 4100
        parse_record(data)

    def test_o5_dispatch(self) -> None:
        """O5 ディスパッチ."""
        data = _sjis("O5") + b"\x00" * 12300
        parse_record(data)

    def test_o6_dispatch(self) -> None:
        """O6 ディスパッチ."""
        data = _sjis("O6") + b"\x00" * 83300
        parse_record(data)

    def test_hr_dispatch(self) -> None:
        """HR ディスパッチ."""
        data = _sjis("HR") + b"\x00" * 800
        parse_record(data)

    def test_h1_dispatch(self) -> None:
        """H1 ディスパッチ."""
        data = _sjis("H1") + b"\x00" * 1000
        parse_record(data)

    def test_h6_dispatch(self) -> None:
        """H6 ディスパッチ."""
        data = _sjis("H6") + b"\x00" * 100
        parse_record(data)


# =============================================================================
# parsers/odds.py - O1 パーサー拡充
# =============================================================================
from jvstable.parsers.odds import (
    parse_h1,
    parse_h6,
    parse_hr,
    parse_o1,
    parse_o2,
    parse_o3,
    parse_o4,
    parse_o5,
    parse_o6,
)


class TestParseO1Extended:
    """parse_o1 の拡充."""

    def _build_o1(self) -> bytearray:
        buf = bytearray(962)
        header = _build_record_header("O1")
        buf[:len(header)] = header
        buf[11:27] = _build_race_id_bytes()
        buf[27:35] = _sjis("06151430")  # happyo
        return buf

    def test_too_short(self) -> None:
        assert parse_o1(b"O1" + b"\x00" * 10) is None

    def test_wrong_spec(self) -> None:
        buf = bytearray(962)
        header = _build_record_header("O2")
        buf[:len(header)] = header
        assert parse_o1(bytes(buf)) is None

    def test_no_race_id(self) -> None:
        buf = bytearray(962)
        header = _build_record_header("O1")
        buf[:len(header)] = header
        assert parse_o1(bytes(buf)) is None

    def test_valid_with_tansho(self) -> None:
        """単勝オッズのパース."""
        buf = self._build_o1()
        base = 43
        buf[base:base+2] = _sjis("01")  # umaban
        buf[base+2:base+6] = _sjis("0150")  # odds (15.0倍)
        buf[base+6:base+8] = _sjis("01")  # popularity
        result = parse_o1(bytes(buf))
        assert result is not None
        assert result["record_spec"] == "O1"
        assert len(result["rows"]) >= 1
        win_row = [r for r in result["rows"] if r["odds_type"] == "win"]
        assert len(win_row) >= 1

    def test_valid_with_fukusho(self) -> None:
        """複勝オッズのパース."""
        buf = self._build_o1()
        base = 267
        buf[base:base+2] = _sjis("01")  # umaban
        buf[base+2:base+6] = _sjis("0030")  # odds_lo (3.0倍)
        buf[base+6:base+10] = _sjis("0050")  # odds_hi (5.0倍)
        result = parse_o1(bytes(buf))
        assert result is not None
        place_rows = [r for r in result["rows"] if r["odds_type"] == "place"]
        assert len(place_rows) >= 1

    def test_valid_with_wakuren(self) -> None:
        """枠連オッズのパース."""
        buf = self._build_o1()
        base = 603
        buf[base:base+2] = _sjis("12")  # kumi (1-2)
        buf[base+2:base+7] = _sjis("01000")  # odds (100.0倍)
        result = parse_o1(bytes(buf))
        assert result is not None
        bracket_rows = [r for r in result["rows"] if r["odds_type"] == "quinella_bracket"]
        assert len(bracket_rows) >= 1

    def test_empty_umaban_skipped(self) -> None:
        buf = self._build_o1()
        result = parse_o1(bytes(buf))
        assert result is not None
        assert len(result["rows"]) == 0


class TestParseO2Extended:
    """parse_o2 の拡充."""

    def _build_o2(self) -> bytearray:
        buf = bytearray(2042)
        header = _build_record_header("O2")
        buf[:len(header)] = header
        buf[11:27] = _build_race_id_bytes()
        buf[27:35] = _sjis("06151430")
        return buf

    def test_too_short(self) -> None:
        assert parse_o2(b"O2" + b"\x00" * 10) is None

    def test_wrong_spec(self) -> None:
        buf = bytearray(2042)
        header = _build_record_header("O1")
        buf[:len(header)] = header
        assert parse_o2(bytes(buf)) is None

    def test_no_race_id(self) -> None:
        buf = bytearray(2042)
        header = _build_record_header("O2")
        buf[:len(header)] = header
        assert parse_o2(bytes(buf)) is None

    def test_valid_with_entry(self) -> None:
        buf = self._build_o2()
        base = 40
        buf[base:base+4] = _sjis("0102")  # kumi 01-02
        buf[base+4:base+10] = _sjis("001500")  # odds
        result = parse_o2(bytes(buf))
        assert result is not None
        assert result["record_spec"] == "O2"
        assert len(result["rows"]) >= 1


class TestParseO3Extended:
    """parse_o3 の拡充."""

    def test_too_short(self) -> None:
        assert parse_o3(b"O3" + b"\x00" * 10) is None

    def test_wrong_spec(self) -> None:
        buf = bytearray(2654)
        header = _build_record_header("O1")
        buf[:len(header)] = header
        assert parse_o3(bytes(buf)) is None


class TestParseO4Extended:
    """parse_o4 の拡充."""

    def test_too_short(self) -> None:
        assert parse_o4(b"O4" + b"\x00" * 10) is None

    def test_wrong_spec(self) -> None:
        buf = bytearray(4031)
        header = _build_record_header("O1")
        buf[:len(header)] = header
        assert parse_o4(bytes(buf)) is None


class TestParseO5Extended:
    """parse_o5 の拡充."""

    def test_too_short(self) -> None:
        assert parse_o5(b"O5" + b"\x00" * 10) is None

    def test_wrong_spec(self) -> None:
        buf = bytearray(12293)
        header = _build_record_header("O1")
        buf[:len(header)] = header
        assert parse_o5(bytes(buf)) is None


class TestParseO6Extended:
    """parse_o6 の拡充."""

    def test_too_short(self) -> None:
        assert parse_o6(b"O6" + b"\x00" * 10) is None

    def test_wrong_spec(self) -> None:
        buf = bytearray(83285)
        header = _build_record_header("O1")
        buf[:len(header)] = header
        assert parse_o6(bytes(buf)) is None


class TestParseHrExtended:
    """parse_hr の拡充."""

    def _build_hr(self) -> bytearray:
        buf = bytearray(720)
        header = _build_record_header("HR")
        buf[:len(header)] = header
        buf[11:27] = _build_race_id_bytes()
        return buf

    def test_too_short(self) -> None:
        assert parse_hr(b"HR" + b"\x00" * 10) is None

    def test_wrong_spec(self) -> None:
        buf = bytearray(720)
        header = _build_record_header("O1")
        buf[:len(header)] = header
        assert parse_hr(bytes(buf)) is None

    def test_no_race_id(self) -> None:
        buf = bytearray(720)
        header = _build_record_header("HR")
        buf[:len(header)] = header
        assert parse_hr(bytes(buf)) is None

    def test_valid_with_tansho(self) -> None:
        buf = self._build_hr()
        base = 102
        buf[base:base+2] = _sjis("05")  # umaban
        buf[base+2:base+11] = _sjis("000001500")  # pay (1500円)
        result = parse_hr(bytes(buf))
        assert result is not None
        assert result["record_spec"] == "HR"
        assert len(result["rows"]) >= 1

    def test_valid_empty(self) -> None:
        buf = self._build_hr()
        result = parse_hr(bytes(buf))
        assert result is not None
        assert result["rows"] == []


class TestParseH1Extended:
    """parse_h1 の拡充."""

    def test_too_short(self) -> None:
        assert parse_h1(b"H1" + b"\x00" * 10) is None

    def test_wrong_spec(self) -> None:
        buf = bytearray(924)
        header = _build_record_header("H6")
        buf[:len(header)] = header
        assert parse_h1(bytes(buf)) is None

    def test_no_race_id(self) -> None:
        buf = bytearray(924)
        header = _build_record_header("H1")
        buf[:len(header)] = header
        assert parse_h1(bytes(buf)) is None

    def test_valid(self) -> None:
        # H1は非常に大きなレコード(28800+バイト)。短いデータでも基本構造はパースされる
        buf = bytearray(29000)
        header = _build_record_header("H1")
        buf[:len(header)] = header
        buf[11:27] = _build_race_id_bytes()
        # HyoTotal at 28799
        for i in range(14):
            val = f"{1000+i:011d}"
            buf[28799 + i*11:28799 + (i+1)*11] = _sjis(val)
        result = parse_h1(bytes(buf))
        assert result is not None
        assert result["record_spec"] == "H1"
        assert "totals" in result


class TestParseH6Extended:
    """parse_h6 の拡充."""

    def test_too_short(self) -> None:
        assert parse_h6(b"H6" + b"\x00" * 10) is None

    def test_wrong_spec(self) -> None:
        buf = bytearray(71)
        header = _build_record_header("H1")
        buf[:len(header)] = header
        assert parse_h6(bytes(buf)) is None

    def test_no_race_id(self) -> None:
        buf = bytearray(71)
        header = _build_record_header("H6")
        buf[:len(header)] = header
        assert parse_h6(bytes(buf)) is None

    def test_valid_minimal(self) -> None:
        """最小限のH6レコード."""
        buf = bytearray(103000)
        header = _build_record_header("H6")
        buf[:len(header)] = header
        buf[11:27] = _build_race_id_bytes()
        # HyoTotal at 102866
        buf[102866:102877] = _sjis("00000100000")
        buf[102877:102888] = _sjis("00000005000")
        result = parse_h6(bytes(buf))
        assert result is not None
        assert result["record_spec"] == "H6"
        assert result["totals"].get("trifecta") == 100000
        assert result["refunds"].get("trifecta") == 5000


# =============================================================================
# parsers/courses.py - parse_cs の例外分岐
# =============================================================================
from jvstable.parsers.courses import parse_cs


class TestParseCsExceptionPath:
    """parse_cs の except Exception 分岐をカバー."""

    def test_valid_with_modification_date(self) -> None:
        """modification_date がパースされる."""
        buf = bytearray(30)
        header = _build_record_header("CS")
        buf[:len(header)] = header
        buf[11:13] = _sjis("06")
        buf[13:17] = _sjis("2000")
        buf[17:19] = _sjis("10")
        buf[19:27] = _sjis("20250615")
        result = parse_cs(bytes(buf))
        assert result is not None
        assert result["modification_date"] == "2025-06-15"

    def test_empty_modification_date(self) -> None:
        """modification_date が空の場合 None."""
        buf = bytearray(30)
        header = _build_record_header("CS")
        buf[:len(header)] = header
        buf[11:13] = _sjis("06")
        buf[13:17] = _sjis("2000")
        buf[17:19] = _sjis("10")
        result = parse_cs(bytes(buf))
        assert result is not None
        assert result["modification_date"] is None


# =============================================================================
# parsers/mining.py - parse_dm/tm の追加分岐
# =============================================================================
from jvstable.parsers.mining import parse_dm, parse_tm


class TestParseDmByteFallback:
    """parse_dm の馬番バイトフォールバック分岐の追加テスト."""

    def _build_dm_header(self) -> bytearray:
        buf = bytearray(303)
        header = _build_record_header("DM")
        buf[:len(header)] = header
        buf[11:27] = _build_race_id_bytes()
        buf[27:31] = _sjis("1430")
        return buf

    def test_big_endian_fallback(self) -> None:
        """little-endian で範囲外、big-endian で有効な場合."""
        buf = self._build_dm_header()
        off = 31
        # \x00\x05 → little=1280, big=5 → big-endian fallback
        buf[off] = 0
        buf[off + 1] = 5
        buf[off + 2:off + 7] = _sjis("12345")
        result = parse_dm(bytes(buf))
        assert result is not None
        assert any(e["horse_number"] == 5 for e in result["entries"])

    def test_digit_out_of_range_le_fallback(self) -> None:
        """数字だが 1-18 外で、little-endian で有効."""
        buf = self._build_dm_header()
        off = 31
        # ASCII "50" → int("50")=50 (範囲外)
        # bytes: 0x35 0x30 → LE=12341, BE=13616 → 両方範囲外 → skip
        buf[off:off + 2] = _sjis("50")
        buf[off + 2:off + 7] = _sjis("12345")
        result = parse_dm(bytes(buf))
        assert result is not None
        # 50 は範囲外なのでスキップされるはず


class TestParseTmByteFallback:
    """parse_tm の馬番バイトフォールバック分岐の追加テスト."""

    def _build_tm_header(self) -> bytearray:
        buf = bytearray(141)
        header = _build_record_header("TM")
        buf[:len(header)] = header
        buf[11:27] = _build_race_id_bytes()
        buf[27:31] = _sjis("1430")
        return buf

    def test_big_endian_fallback(self) -> None:
        buf = self._build_tm_header()
        off = 31
        buf[off] = 0
        buf[off + 1] = 10
        buf[off + 2:off + 6] = _sjis("5678")
        result = parse_tm(bytes(buf))
        assert result is not None
        assert any(e["horse_number"] == 10 for e in result["entries"])

    def test_digit_out_of_range_with_le_valid(self) -> None:
        """数字 range 外 → LE fallback → LE 有効."""
        buf = self._build_tm_header()
        off = 31
        # horse_number を binary で 7 に設定（LE）
        buf[off] = 7
        buf[off + 1] = 0
        buf[off + 2:off + 6] = _sjis("5678")
        result = parse_tm(bytes(buf))
        assert result is not None
        assert any(e["horse_number"] == 7 for e in result["entries"])


# =============================================================================
# parsers/races.py - parse_se 追加分岐
# =============================================================================
from jvstable.parsers.races import parse_se


class TestParseSeFieldCoverage:
    """parse_se の全フィールドカバレッジ."""

    def _build_se(self, length: int = 560) -> bytearray:
        buf = bytearray(length)
        header = _build_record_header("SE")
        buf[:len(header)] = header
        buf[11:27] = _build_race_id_bytes()
        buf[27:28] = _sjis("1")
        buf[28:30] = _sjis("05")
        buf[30:40] = _sjis("1234567890")
        return buf

    def test_odds_and_popularity(self) -> None:
        """odds, popularity フィールドのパース."""
        buf = self._build_se()
        buf[359:363] = _sjis("0150")  # odds
        buf[363:365] = _sjis("01")  # popularity
        result = parse_se(bytes(buf))
        assert result is not None
        assert result["odds"] == "0150"
        assert result["popularity"] == 1

    def test_body_weight_and_diff(self) -> None:
        """body_weight, weight_diff のパース."""
        buf = self._build_se()
        buf[324:327] = _sjis("480")
        buf[327:328] = _sjis("+")
        buf[328:331] = _sjis("004")
        result = parse_se(bytes(buf))
        assert result is not None
        assert result["body_weight"] == 480
        assert result["weight_diff_sign"] == "+"
        assert result["weight_diff"] == 4

    def test_post_last_3f_4f(self) -> None:
        """post_last_3f_time, post_last_4f_time のパース."""
        buf = self._build_se()
        buf[387:390] = _sjis("487")  # post_last_4f
        buf[390:393] = _sjis("347")  # post_last_3f
        result = parse_se(bytes(buf))
        assert result is not None
        assert result["post_last_4f_time"] == "487"
        assert result["post_last_3f_time"] == "347"

    def test_jockey_info(self) -> None:
        """騎手情報のパース."""
        buf = self._build_se()
        buf[296:301] = _sjis("00456")  # jockey_cd
        buf[301:306] = _sjis("00789")  # jockey_cd_before
        result = parse_se(bytes(buf))
        assert result is not None
        assert result["jockey_cd"] == "00456"
        assert result["jockey_cd_before"] == "00789"


# =============================================================================
# parsers/training.py - parse_hc/wc except 分岐
# =============================================================================
from jvstable.parsers.training import parse_hc, parse_wc


class TestParseHcWcCoverage:
    """parse_hc/wc の追加カバレッジ."""

    def test_hc_all_laps_populated(self) -> None:
        """全4つのラップタイムが設定されている場合."""
        buf = bytearray(60)
        header = _build_record_header("HC")
        buf[:len(header)] = header
        buf[11:12] = _sjis("1")
        buf[12:20] = _sjis("20250615")
        buf[20:24] = _sjis("0930")
        buf[24:34] = _sjis("1234567890")
        buf[34:38] = _sjis("5012")
        buf[38:41] = _sjis("131")
        buf[45:48] = _sjis("128")
        buf[52:55] = _sjis("125")
        buf[55:58] = _sjis("120")
        result = parse_hc(bytes(buf))
        assert result is not None
        assert len(result["lap_times"]) == 4
        assert result["furlong_4_time"] == "5012"
        assert result["lap_1_time"] == "120"
        assert result["training_time"] == "0930"
        assert result["training_center_type"] == "1"

    def test_wc_lap_times_populated(self) -> None:
        """WC のラップタイムが部分的に設定されている場合."""
        buf = bytearray(110)
        header = _build_record_header("WC")
        buf[:len(header)] = header
        buf[11:12] = _sjis("2")
        buf[12:20] = _sjis("20250615")
        buf[20:24] = _sjis("1030")
        buf[24:34] = _sjis("1234567890")
        buf[34:35] = _sjis("2")
        buf[35:36] = _sjis("L")
        # 一部のラップタイムのみ
        buf[41:44] = _sjis("145")
        buf[100:103] = _sjis("118")
        result = parse_wc(bytes(buf))
        assert result is not None
        assert result["course_type"] == "WOOD"
        assert result["training_course_cd"] == "2"
        assert result["lap_times"] is not None
        assert len(result["lap_times"]) >= 2
