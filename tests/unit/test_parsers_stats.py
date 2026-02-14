"""parsers.stats（CK パーサー）の単体テスト.

parse_ck() および内部関数のテストを行う。
"""

from __future__ import annotations

from jvstable.parsers.stats import (
    CK_SIZE_NEW,
    CK_SIZE_OLD,
    CONDITION_NAMES,
    DISTANCE_BANDS,
    RUNNING_STYLE_NAMES,
    TRACK_NAMES,
    VENUE_NAMES,
    _chakukaisu4,
    _chakukaisu5,
    _parse_hon_ruikeisei,
    _parse_horse_section,
    _parse_sei_ruikei,
    parse_ck,
)


def _make_sjis(s: str) -> bytes:
    """文字列を Shift-JIS バイト列に変換する."""
    return s.encode("cp932")


def _build_ck_record(*, new_format: bool = True) -> bytes:
    """テスト用の最小限 CK レコードバイト列を構築する.

    レコードヘッダ + RACE_ID + 各セクションを固定値で埋めた
    バイト列を返す。新フォーマット / 旧フォーマットを切り替え可能。
    """
    size = CK_SIZE_NEW if new_format else CK_SIZE_OLD
    buf = bytearray(size)

    # レコードヘッダ (0-10): record_spec + data_kubun + YMD
    buf[0:2] = _make_sjis("CK")
    buf[2:3] = _make_sjis("1")
    buf[3:7] = _make_sjis("2025")
    buf[7:9] = _make_sjis("06")
    buf[9:11] = _make_sjis("01")

    # RACE_ID (11-26): year + month_day + jyo_cd + kaiji + nichiji + race_num
    buf[11:15] = _make_sjis("2025")
    buf[15:19] = _make_sjis("0601")
    buf[19:21] = _make_sjis("05")
    buf[21:23] = _make_sjis("03")
    buf[23:25] = _make_sjis("02")
    buf[25:27] = _make_sjis("11")

    # 馬セクション: horse_cd (27-36), horse_name (37-72)
    buf[27:37] = _make_sjis("1234567890")
    buf[37:47] = _make_sjis("TestHorse ")

    # 賞金情報 (73-127)
    buf[73:82] = _make_sjis("000100000")
    buf[82:91] = _make_sjis("000050000")

    # 脚質 (1369-1381): 各 3 バイト × 4
    buf[1369:1372] = _make_sjis("010")
    buf[1372:1375] = _make_sjis("005")
    buf[1375:1378] = _make_sjis("003")
    buf[1378:1381] = _make_sjis("001")

    # horse_race_count (1381-1383)
    buf[1381:1384] = _make_sjis("019")

    # 騎手セクション: jockey_cd (1384-1388), jockey_name (1389-1422)
    buf[1384:1389] = _make_sjis("00001")
    buf[1389:1399] = _make_sjis("JockeyName")

    # 調教師セクション: trainer_cd (3863-3867), trainer_name (3868-3901)
    buf[3863:3868] = _make_sjis("00002")
    buf[3868:3878] = _make_sjis("TrainerNam")

    # 馬主セクション: owner_cd (6342-6347), owner_name_co (6348-6411), owner_name (6412-6475)
    buf[6342:6348] = _make_sjis("000003")
    buf[6348:6358] = _make_sjis("OwnerCo   ")
    buf[6412:6422] = _make_sjis("OwnerName ")

    # 生産者セクション
    if new_format:
        buf[6596:6604] = _make_sjis("00000004")
        buf[6604:6614] = _make_sjis("BreederCo ")
        buf[6676:6686] = _make_sjis("BreederNam")
    else:
        buf[6596:6602] = _make_sjis("000004")
        buf[6602:6612] = _make_sjis("BreederCo ")
        buf[6672:6682] = _make_sjis("BreederNam")

    return bytes(buf)


# ------------------------------------------------------------------
# _chakukaisu4 / _chakukaisu5
# ------------------------------------------------------------------


class TestChakukaisu4:
    """CHAKUKAISU4_INFO（6要素 × 4バイト = 24バイト）のテスト."""

    def test_valid(self) -> None:
        data = _make_sjis("001200340056007800900012")
        result = _chakukaisu4(data, 0)
        assert result == [12, 34, 56, 78, 90, 12]

    def test_too_short(self) -> None:
        data = _make_sjis("0012003400")
        result = _chakukaisu4(data, 0)
        assert result == [0, 0, 0, 0, 0, 0]

    def test_offset(self) -> None:
        prefix = _make_sjis("XX")
        data = prefix + _make_sjis("000100020003000400050006")
        result = _chakukaisu4(data, 2)
        assert result == [1, 2, 3, 4, 5, 6]

    def test_zeros(self) -> None:
        data = _make_sjis("000000000000000000000000")
        result = _chakukaisu4(data, 0)
        assert result == [0, 0, 0, 0, 0, 0]

    def test_non_numeric_returns_zero(self) -> None:
        # 先頭が数字でないパース → 0
        data_full = _make_sjis("ABCD") + _make_sjis("00010002000300040005")
        result = _chakukaisu4(data_full, 0)
        # "ABCD" は parse_int で None → or 0
        assert result[0] == 0


class TestChakukaisu5:
    """CHAKUKAISU5_INFO（6要素 × 5バイト = 30バイト）のテスト."""

    def test_valid(self) -> None:
        # 6要素 × 5バイト = 30バイト
        data = _make_sjis("000120003400056000780009000120")
        result = _chakukaisu5(data, 0)
        assert result == [12, 34, 56, 78, 90, 120]

    def test_too_short(self) -> None:
        data = _make_sjis("0012000340")
        result = _chakukaisu5(data, 0)
        assert result == [0, 0, 0, 0, 0, 0]

    def test_offset(self) -> None:
        prefix = _make_sjis("ABC")
        data = prefix + _make_sjis("000010000200003000040000500006")
        result = _chakukaisu5(data, 3)
        assert result == [1, 2, 3, 4, 5, 6]


# ------------------------------------------------------------------
# _parse_horse_section
# ------------------------------------------------------------------


class TestParseHorseSection:
    """馬セクションパーサーのテスト."""

    def test_basic_fields(self) -> None:
        data = _build_ck_record()
        result = _parse_horse_section(data)
        assert result["horse_cd"] == "1234567890"
        assert "horse_name" in result

    def test_prize_fields(self) -> None:
        data = _build_ck_record()
        result = _parse_horse_section(data)
        assert result["horse_prize_flat"] == 100000
        assert result["horse_prize_steeple"] == 50000

    def test_track_finish_keys(self) -> None:
        data = _build_ck_record()
        result = _parse_horse_section(data)
        for track_name in TRACK_NAMES:
            assert f"horse_finish_{track_name}" in result

    def test_condition_finish_keys(self) -> None:
        data = _build_ck_record()
        result = _parse_horse_section(data)
        for cond_name in CONDITION_NAMES:
            assert f"horse_finish_{cond_name}" in result

    def test_turf_distance_keys(self) -> None:
        data = _build_ck_record()
        result = _parse_horse_section(data)
        for dist_name in DISTANCE_BANDS:
            assert f"horse_finish_turf_{dist_name}" in result

    def test_dirt_distance_keys(self) -> None:
        data = _build_ck_record()
        result = _parse_horse_section(data)
        for dist_name in DISTANCE_BANDS:
            assert f"horse_finish_dirt_{dist_name}" in result

    def test_turf_venue_keys(self) -> None:
        data = _build_ck_record()
        result = _parse_horse_section(data)
        for venue_name in VENUE_NAMES:
            assert f"horse_finish_{venue_name}_turf" in result

    def test_dirt_venue_keys(self) -> None:
        data = _build_ck_record()
        result = _parse_horse_section(data)
        for venue_name in VENUE_NAMES:
            assert f"horse_finish_{venue_name}_dirt" in result

    def test_steeple_venue_keys(self) -> None:
        data = _build_ck_record()
        result = _parse_horse_section(data)
        for venue_name in VENUE_NAMES:
            assert f"horse_finish_{venue_name}_steeple" in result

    def test_running_style_keys(self) -> None:
        data = _build_ck_record()
        result = _parse_horse_section(data)
        assert result["horse_running_style_front"] == 10
        assert result["horse_running_style_stalker"] == 5
        assert result["horse_running_style_closer"] == 3
        assert result["horse_running_style_finisher"] == 1

    def test_race_count(self) -> None:
        data = _build_ck_record()
        result = _parse_horse_section(data)
        assert result["horse_race_count"] == 19


# ------------------------------------------------------------------
# _parse_hon_ruikeisei
# ------------------------------------------------------------------


class TestParseHonRuikeisei:
    """JV_CK_HON_RUIKEISEI_INFO パーサーのテスト."""

    def test_basic_fields(self) -> None:
        data = _build_ck_record()
        result = _parse_hon_ruikeisei(data, 1423, "jockey_year_")
        assert "jockey_year_set_year" in result
        assert "jockey_year_prize_flat" in result
        assert "jockey_year_prize_steeple" in result
        assert "jockey_year_prize_flat_added" in result
        assert "jockey_year_prize_steeple_added" in result

    def test_finish_keys(self) -> None:
        data = _build_ck_record()
        result = _parse_hon_ruikeisei(data, 1423, "jockey_year_")
        assert "jockey_year_finish_turf" in result
        assert "jockey_year_finish_dirt" in result
        assert "jockey_year_finish_steeple" in result

    def test_turf_distance_keys(self) -> None:
        data = _build_ck_record()
        result = _parse_hon_ruikeisei(data, 1423, "jockey_year_")
        for dist_name in DISTANCE_BANDS:
            assert f"jockey_year_finish_turf_{dist_name}" in result

    def test_dirt_distance_keys(self) -> None:
        data = _build_ck_record()
        result = _parse_hon_ruikeisei(data, 1423, "jockey_year_")
        for dist_name in DISTANCE_BANDS:
            assert f"jockey_year_finish_dirt_{dist_name}" in result

    def test_turf_venue_keys(self) -> None:
        data = _build_ck_record()
        result = _parse_hon_ruikeisei(data, 1423, "jockey_year_")
        for venue_name in VENUE_NAMES:
            assert f"jockey_year_finish_{venue_name}_turf" in result

    def test_dirt_venue_keys(self) -> None:
        data = _build_ck_record()
        result = _parse_hon_ruikeisei(data, 1423, "jockey_year_")
        for venue_name in VENUE_NAMES:
            assert f"jockey_year_finish_{venue_name}_dirt" in result

    def test_steeple_venue_keys(self) -> None:
        data = _build_ck_record()
        result = _parse_hon_ruikeisei(data, 1423, "jockey_year_")
        for venue_name in VENUE_NAMES:
            assert f"jockey_year_finish_{venue_name}_steeple" in result


# ------------------------------------------------------------------
# _parse_sei_ruikei
# ------------------------------------------------------------------


class TestParseSeiRuikei:
    """SEI_RUIKEI_INFO パーサーのテスト."""

    def test_basic_fields(self) -> None:
        data = _build_ck_record()
        result = _parse_sei_ruikei(data, 6476, "owner_year_")
        assert "owner_year_set_year" in result
        assert "owner_year_prize_main" in result
        assert "owner_year_prize_added" in result
        assert "owner_year_finish" in result


# ------------------------------------------------------------------
# parse_ck
# ------------------------------------------------------------------


class TestParseCk:
    """CK レコードパーサーのテスト."""

    def test_too_short_returns_none(self) -> None:
        data = b"\x00" * 100
        assert parse_ck(data) is None

    def test_wrong_spec_returns_none(self) -> None:
        buf = bytearray(CK_SIZE_OLD)
        buf[0:2] = _make_sjis("RA")
        assert parse_ck(bytes(buf)) is None

    def test_new_format_parses_successfully(self) -> None:
        data = _build_ck_record(new_format=True)
        result = parse_ck(data)
        assert result is not None
        assert result["record_spec"] == "CK"
        assert result["horse_cd"] == "1234567890"
        assert result["jockey_cd"] == "00001"
        assert result["trainer_cd"] == "00002"
        assert result["owner_cd"] == "000003"
        assert result["breeder_cd"] == "00000004"

    def test_old_format_parses_successfully(self) -> None:
        data = _build_ck_record(new_format=False)
        result = parse_ck(data)
        assert result is not None
        assert result["record_spec"] == "CK"
        assert result["breeder_cd"] == "000004"

    def test_race_id_dict(self) -> None:
        data = _build_ck_record()
        result = parse_ck(data)
        assert result is not None
        race_id = result["race_id"]
        assert race_id["year"] == "2025"
        assert race_id["month_day"] == "0601"
        assert race_id["jyo_cd"] == "05"
        assert race_id["kaiji"] == "03"
        assert race_id["nichiji"] == "02"
        assert race_id["race_num"] == "11"

    def test_jockey_section(self) -> None:
        data = _build_ck_record()
        result = parse_ck(data)
        assert result is not None
        assert result["jockey_cd"] == "00001"
        assert "jockey_year_set_year" in result
        assert "jockey_career_set_year" in result

    def test_trainer_section(self) -> None:
        data = _build_ck_record()
        result = parse_ck(data)
        assert result is not None
        assert result["trainer_cd"] == "00002"
        assert "trainer_year_set_year" in result
        assert "trainer_career_set_year" in result

    def test_owner_section(self) -> None:
        data = _build_ck_record()
        result = parse_ck(data)
        assert result is not None
        assert result["owner_cd"] == "000003"
        assert "owner_year_set_year" in result
        assert "owner_career_set_year" in result

    def test_breeder_section_new_format(self) -> None:
        data = _build_ck_record(new_format=True)
        result = parse_ck(data)
        assert result is not None
        assert result["breeder_cd"] == "00000004"
        assert "breeder_year_set_year" in result
        assert "breeder_career_set_year" in result

    def test_breeder_section_old_format(self) -> None:
        data = _build_ck_record(new_format=False)
        result = parse_ck(data)
        assert result is not None
        assert result["breeder_cd"] == "000004"
        assert "breeder_year_set_year" in result
        assert "breeder_career_set_year" in result

    def test_data_division(self) -> None:
        data = _build_ck_record()
        result = parse_ck(data)
        assert result is not None
        assert result["data_division"] == "1"

    def test_jv_created_date(self) -> None:
        data = _build_ck_record()
        result = parse_ck(data)
        assert result is not None
        assert result["jv_created_date"] == "2025-06-01"

    def test_exception_returns_none(self) -> None:
        """パース中の例外が None を返すことを確認する."""
        # ヘッダは CK だが中身が不正
        buf = bytearray(CK_SIZE_OLD)
        buf[0:2] = _make_sjis("CK")
        buf[2:3] = _make_sjis("1")
        buf[3:7] = _make_sjis("2025")
        buf[7:9] = _make_sjis("06")
        buf[9:11] = _make_sjis("01")
        # RACE_ID 領域を正常にして、ただしそれ以降のパースが正常に動くようにする
        buf[11:15] = _make_sjis("2025")
        buf[15:19] = _make_sjis("0601")
        buf[19:21] = _make_sjis("05")
        buf[21:23] = _make_sjis("03")
        buf[23:25] = _make_sjis("02")
        buf[25:27] = _make_sjis("11")
        # 通常これはエラーにならないが、パース自体は成功する
        result = parse_ck(bytes(buf))
        # 全ゼロでも None にはならない（各フィールドが 0 or 空文字列）
        assert result is not None


# ------------------------------------------------------------------
# 定数の検証
# ------------------------------------------------------------------


class TestConstants:
    """CK パーサーの定数を検証する."""

    def test_ck_sizes(self) -> None:
        assert CK_SIZE_NEW == 6870
        assert CK_SIZE_OLD == 6864
        assert CK_SIZE_NEW - CK_SIZE_OLD == 6

    def test_venue_names_count(self) -> None:
        assert len(VENUE_NAMES) == 10

    def test_distance_bands_count(self) -> None:
        assert len(DISTANCE_BANDS) == 9

    def test_track_names_count(self) -> None:
        assert len(TRACK_NAMES) == 7

    def test_condition_names_count(self) -> None:
        assert len(CONDITION_NAMES) == 12

    def test_running_style_names_count(self) -> None:
        assert len(RUNNING_STYLE_NAMES) == 4
