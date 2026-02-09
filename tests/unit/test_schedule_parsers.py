"""開催スケジュールパーサー（schedule）の単体テスト."""

from __future__ import annotations

from jvstable.parsers.schedule import parse_ys


def _sjis(s: str) -> bytes:
    return s.encode("shift_jis")


def _build_ys_base(
    *,
    data_division: str = "1",
    year: str = "2026",
    month_day: str = "0209",
    jyo_cd: str = "05",
    kaiji: str = "01",
    nichiji: str = "08",
    weekday_cd: str = "2",
) -> bytearray:
    """YS レコードの雛形を生成する（382バイト）."""
    base = bytearray(382)
    # RecordSpec
    base[0:2] = b"YS"
    # DataKubun
    base[2:3] = data_division.encode("ascii")
    # MakeDate (3-10)
    base[3:11] = b"20260201"
    # RACE_ID2 (11-24): Year, MonthDay, JyoCD, Kaiji, Nichiji
    base[11:15] = year.encode("ascii")
    base[15:19] = month_day.encode("ascii")
    base[19:21] = jyo_cd.encode("ascii")
    base[21:23] = kaiji.encode("ascii")
    base[23:25] = nichiji.encode("ascii")
    # YoubiCD (25)
    base[25:26] = weekday_cd.encode("ascii")
    return base


def _set_jyusyo_info(
    base: bytearray,
    index: int,
    *,
    toku_num: str = "",
    hondai: str = "",
    nkai: str = "",
    grade_cd: str = "",
    race_type_cd: str = "",
    qualification_cd: str = "",
    weight_class_cd: str = "",
    distance: str = "",
    track_cd: str = "",
) -> None:
    """JYUSYO_INFO を bytearray に書き込む."""
    offset = 26 + 118 * index
    if toku_num:
        base[offset : offset + 4] = toku_num.encode("ascii").ljust(4)
    if hondai:
        hondai_bytes = _sjis(hondai)
        base[offset + 4 : offset + 4 + len(hondai_bytes)] = hondai_bytes
    if nkai:
        base[offset + 102 : offset + 105] = nkai.encode("ascii").ljust(3)
    if grade_cd:
        base[offset + 105 : offset + 106] = grade_cd.encode("ascii")
    if race_type_cd:
        base[offset + 106 : offset + 108] = race_type_cd.encode("ascii")
    if qualification_cd:
        base[offset + 108 : offset + 111] = qualification_cd.encode("ascii").ljust(3)
    if weight_class_cd:
        base[offset + 111 : offset + 112] = weight_class_cd.encode("ascii")
    if distance:
        base[offset + 112 : offset + 116] = distance.encode("ascii").ljust(4)
    if track_cd:
        base[offset + 116 : offset + 118] = track_cd.encode("ascii")


class TestParseYsBasic:
    """parse_ys の基本テスト."""

    def test_minimal_ys_record(self) -> None:
        """最小限の YS レコードで必須フィールドが取得できる."""
        base = _build_ys_base()
        data = bytes(base)
        result = parse_ys(data)
        assert result is not None
        assert result["record_spec"] == "YS"
        assert result["data_division"] == "1"
        assert result["race_id_prefix"] == "2026050108"
        assert result["race_date"] == "2026-02-09"
        assert result["course_cd"] == "05"
        assert result["weekday_cd"] == "2"
        assert result["graded_races"] is None

    def test_data_division_cancel(self) -> None:
        """data_division='9' が正しくパースされる."""
        base = _build_ys_base(data_division="9")
        result = parse_ys(bytes(base))
        assert result is not None
        assert result["data_division"] == "9"

    def test_data_division_delete(self) -> None:
        """data_division='0' が正しくパースされる."""
        base = _build_ys_base(data_division="0")
        result = parse_ys(bytes(base))
        assert result is not None
        assert result["data_division"] == "0"

    def test_data_division_pre_event(self) -> None:
        """data_division='2'（開催直前）が正しくパースされる."""
        base = _build_ys_base(data_division="2")
        result = parse_ys(bytes(base))
        assert result is not None
        assert result["data_division"] == "2"

    def test_data_division_finished(self) -> None:
        """data_division='3'（開催終了）が正しくパースされる."""
        base = _build_ys_base(data_division="3")
        result = parse_ys(bytes(base))
        assert result is not None
        assert result["data_division"] == "3"


class TestParseYsGradedRaces:
    """parse_ys の重賞案内テスト."""

    def test_single_graded_race(self) -> None:
        """1件の重賞案内が正しくパースされる."""
        base = _build_ys_base()
        _set_jyusyo_info(
            base,
            0,
            toku_num="0236",
            hondai="東京新聞杯",
            nkai="75",
            grade_cd="C",
            race_type_cd="13",
            qualification_cd="001",
            weight_class_cd="2",
            distance="1600",
            track_cd="11",
        )
        result = parse_ys(bytes(base))
        assert result is not None
        graded = result["graded_races"]
        assert graded is not None
        assert len(graded) == 1
        entry = graded[0]
        assert entry["toku_num"] == "0236"
        assert entry["hondai"] == "東京新聞杯"
        assert entry["nkai"] == "75"
        assert entry["grade_cd"] == "C"
        assert entry["race_type_cd"] == "13"
        assert entry["qualification_cd"] == "001"
        assert entry["weight_class_cd"] == "2"
        assert entry["distance"] == 1600
        assert entry["track_cd"] == "11"

    def test_multiple_graded_races(self) -> None:
        """複数件の重賞案内が正しくパースされる."""
        base = _build_ys_base()
        _set_jyusyo_info(
            base,
            0,
            toku_num="0236",
            hondai="東京新聞杯",
            grade_cd="C",
        )
        _set_jyusyo_info(
            base,
            1,
            toku_num="0500",
            hondai="きさらぎ賞",
            grade_cd="C",
        )
        result = parse_ys(bytes(base))
        assert result is not None
        graded = result["graded_races"]
        assert graded is not None
        assert len(graded) == 2
        assert graded[0]["toku_num"] == "0236"
        assert graded[1]["toku_num"] == "0500"

    def test_empty_graded_races(self) -> None:
        """重賞案内が全て空の場合は None."""
        base = _build_ys_base()
        result = parse_ys(bytes(base))
        assert result is not None
        assert result["graded_races"] is None


class TestParseYsEdgeCases:
    """parse_ys のエッジケーステスト."""

    def test_wrong_spec_returns_none(self) -> None:
        """先頭が YS でない場合は None."""
        data = b"RA" + b"\x00" * 400
        assert parse_ys(data) is None

    def test_too_short_returns_none(self) -> None:
        """長さ不足の場合は None."""
        assert parse_ys(b"YS") is None
        assert parse_ys(b"YS" + b"\x00" * 100) is None

    def test_empty_data_returns_none(self) -> None:
        """空データの場合は None."""
        assert parse_ys(b"") is None

    def test_race_id_prefix_format(self) -> None:
        """race_id_prefix が YYYYKKJJRR 形式になる."""
        base = _build_ys_base(year="2025", jyo_cd="06", kaiji="02", nichiji="03")
        result = parse_ys(bytes(base))
        assert result is not None
        # YYYY=2025, KK=06 (jyo), JJ=02 (kaiji), RR=03 (nichiji)
        assert result["race_id_prefix"] == "2025060203"

    def test_weekday_codes(self) -> None:
        """各曜日コードが正しくパースされる."""
        for code in ("1", "2", "3", "4", "5", "6", "7", "8"):
            base = _build_ys_base(weekday_cd=code)
            result = parse_ys(bytes(base))
            assert result is not None
            assert result["weekday_cd"] == code


class TestParseYsViaDispatcher:
    """parse_record ディスパッチャ経由の YS パーステスト."""

    def test_parse_record_dispatches_ys(self) -> None:
        """parse_record が YS を正しくディスパッチする."""
        from jvstable.parsers import parse_record

        base = _build_ys_base()
        result = parse_record(bytes(base))
        assert result is not None
        assert result["record_spec"] == "YS"
        assert result["race_id_prefix"] == "2026050108"
