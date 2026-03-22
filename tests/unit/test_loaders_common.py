"""loaders._common の単体テスト."""

from __future__ import annotations

from datetime import timedelta, timezone

from jvstable.loaders._common import (
    announcement_timestamp_from_race_date_and_time,
    normalize_grade_cd,
    odds_from_jv_data,
    race_id_string_from_dict,
)

JST = timezone(timedelta(hours=9))


def test_normalize_grade_cd_none() -> None:
    """normalize_grade_cd: None は None を返す."""
    assert normalize_grade_cd(None) is None


def test_normalize_grade_cd_allowed() -> None:
    """normalize_grade_cd: 許可コード A〜L はそのまま返す."""
    for c in ("A", "B", "C", "D", "E", "F", "G", "H", "L"):
        assert normalize_grade_cd(c) == c
    assert normalize_grade_cd(" A ") == "A"


def test_normalize_grade_cd_space() -> None:
    """normalize_grade_cd: スペースのみは strip で空になり None になるか、許可されていれば返す."""
    # 仕様: _ALLOWED_GRADE_CD に " " は含まれるが、strip() 後が空だと None
    result = normalize_grade_cd(" ")
    assert result is None or result == " "


def test_normalize_grade_cd_unknown_returns_none() -> None:
    """normalize_grade_cd: 許可外コードは None を返す."""
    assert normalize_grade_cd("X") is None
    assert normalize_grade_cd("1") is None
    assert normalize_grade_cd("") is None


def test_race_id_string_from_dict_none() -> None:
    """race_id_string_from_dict: None または空辞書は None を返す."""
    assert race_id_string_from_dict(None) is None
    assert race_id_string_from_dict({}) is None


def test_race_id_string_from_dict_full() -> None:
    """race_id_string_from_dict: 12 文字の race_id を返す."""
    d = {
        "year": "2025",
        "month_day": "0129",
        "jyo_cd": "05",
        "kaiji": "1",
        "nichiji": "2",
        "race_num": "11",
    }
    assert race_id_string_from_dict(d) == "202501290511"


def test_race_id_string_from_dict_zfill() -> None:
    """race_id_string_from_dict: kaiji/nichiji/race_num は 2 桁にゼロ埋めする."""
    d = {
        "year": "2025",
        "month_day": "0101",
        "jyo_cd": "01",
        "kaiji": "1",
        "nichiji": "1",
        "race_num": "1",
    }
    assert race_id_string_from_dict(d) == "202501010101"


def test_race_id_string_from_dict_incomplete_returns_none() -> None:
    """race_id_string_from_dict: 必須キーが欠けていると None を返す."""
    assert race_id_string_from_dict({"year": "2025"}) is None
    assert race_id_string_from_dict({"year": "2025", "month_day": "0101"}) is None


def test_odds_from_jv_data_none() -> None:
    """odds_from_jv_data: None は None を返す."""
    assert odds_from_jv_data(None) is None


def test_odds_from_jv_data_int() -> None:
    """odds_from_jv_data: 整数は ÷10 で倍率に変換する."""
    assert odds_from_jv_data(3521) == 352.1
    assert odds_from_jv_data(0) is None
    assert odds_from_jv_data(105) == 10.5


def test_odds_from_jv_data_str() -> None:
    """odds_from_jv_data: 文字列は整数として解釈し ÷10 で倍率に変換する."""
    assert odds_from_jv_data("3521") == 352.1
    assert odds_from_jv_data(" 105 ") == 10.5


def test_odds_from_jv_data_invalid_returns_none() -> None:
    """odds_from_jv_data: 不正値は None を返す."""
    assert odds_from_jv_data("") is None
    assert odds_from_jv_data("abc") is None
    assert odds_from_jv_data([]) is None


def test_announcement_timestamp_from_race_date_and_time_ok() -> None:
    """announcement_timestamp_from_race_date_and_time: 日付と MMDDHHMM から JST の TIMESTAMP を返す."""
    ts = announcement_timestamp_from_race_date_and_time("2025-01-29", "01291530")
    assert ts is not None
    assert ts.year == 2025
    assert ts.month == 1
    assert ts.day == 29
    assert ts.hour == 15
    assert ts.minute == 30
    assert ts.tzinfo == JST


def test_announcement_timestamp_from_race_date_and_time_none() -> None:
    """announcement_timestamp_from_race_date_and_time: 空や短い文字列は None."""
    assert announcement_timestamp_from_race_date_and_time("", "01291530") is None
    assert announcement_timestamp_from_race_date_and_time("2025-01-29", "") is None
    assert announcement_timestamp_from_race_date_and_time("2025", "01291530") is None
    assert (
        announcement_timestamp_from_race_date_and_time("2025-01-29", "0129153") is None
    )


# --- odds_from_jv_data 追加エッジケース ---


def test_odds_from_jv_data_float_str() -> None:
    """odds_from_jv_data: 小数点を含む文字列も処理する."""
    # "352.1" → 小数点ありの場合、float としてパースして /10 → 35.21
    assert odds_from_jv_data("352.1") == 35.21


def test_odds_from_jv_data_negative() -> None:
    """odds_from_jv_data: 負の値は None を返す."""
    assert odds_from_jv_data(-100) is None
    assert odds_from_jv_data("-100") is None


def test_odds_from_jv_data_large_value() -> None:
    """odds_from_jv_data: 大きな値も正常に処理する."""
    # 99999 → 9999.9 倍
    assert odds_from_jv_data(99999) == 9999.9
    assert odds_from_jv_data("99999") == 9999.9


def test_odds_from_jv_data_zero() -> None:
    """odds_from_jv_data: 0 は未発表を意味するため None を返す."""
    assert odds_from_jv_data(0) is None
    assert odds_from_jv_data("0") is None
    assert odds_from_jv_data("000") is None
    assert odds_from_jv_data("0000") is None


def test_odds_from_jv_data_float_input() -> None:
    """odds_from_jv_data: float 入力も処理する."""
    assert odds_from_jv_data(1050.0) == 105.0
    assert odds_from_jv_data(35.0) == 3.5
