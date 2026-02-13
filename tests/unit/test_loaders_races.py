"""loaders.races の単体テスト."""

from __future__ import annotations

from datetime import time as datetime_time

from jvstable.loaders.races import build_race_context, minimal_race_data_from_se
from jvstable.loaders.races._common import _hhmm_to_time
from jvstable.loaders.races.entries import (
    _post_margin_cd_to_length,
    _post_time_to_sec,
)

# --- _hhmm_to_time ---


def test_hhmm_to_time_valid() -> None:
    """_hhmm_to_time: 正常な HHMM 形式を time に変換する."""
    assert _hhmm_to_time("0930") == datetime_time(9, 30, 0)
    assert _hhmm_to_time("1530") == datetime_time(15, 30, 0)
    assert _hhmm_to_time("0000") == datetime_time(0, 0, 0)
    assert _hhmm_to_time("2359") == datetime_time(23, 59, 0)


def test_hhmm_to_time_invalid() -> None:
    """_hhmm_to_time: 不正な値は None を返す."""
    assert _hhmm_to_time(None) is None
    assert _hhmm_to_time("") is None
    assert _hhmm_to_time("09") is None
    assert _hhmm_to_time("093") is None
    assert _hhmm_to_time("2400") is None
    assert _hhmm_to_time("0960") is None
    assert _hhmm_to_time("abcd") is None


# --- _post_time_to_sec ---


def test_post_time_to_sec_valid() -> None:
    """_post_time_to_sec: 走破タイム 4 桁を秒単位に変換する."""
    # 1:08.5 → 68.5秒
    assert _post_time_to_sec("1085") == 68.5
    # 0:59.0 → 59.0秒
    assert _post_time_to_sec("0590") == 59.0
    # 2:00.0 → 120.0秒
    assert _post_time_to_sec("2000") == 120.0
    # 1:35.7 → 95.7秒
    assert _post_time_to_sec("1357") == 95.7


def test_post_time_to_sec_zero_returns_none() -> None:
    """_post_time_to_sec: 未走レースの "0000" は None を返す."""
    assert _post_time_to_sec("0000") is None


def test_post_time_to_sec_invalid() -> None:
    """_post_time_to_sec: 不正な値は None を返す."""
    assert _post_time_to_sec(None) is None
    assert _post_time_to_sec("") is None
    assert _post_time_to_sec("108") is None  # 3桁
    assert _post_time_to_sec("10850") is None  # 5桁
    assert _post_time_to_sec("abcd") is None


# --- _post_margin_cd_to_length ---


def test_post_margin_cd_to_length_standard() -> None:
    """_post_margin_cd_to_length: 標準的な着差コードを馬身に変換する."""
    assert _post_margin_cd_to_length("1__") == 1.0
    assert _post_margin_cd_to_length("1  ") == 1.0
    assert _post_margin_cd_to_length("2__") == 2.0
    assert _post_margin_cd_to_length("3__") == 3.0
    assert _post_margin_cd_to_length("_12") == 0.5
    assert _post_margin_cd_to_length("_14") == 0.25
    assert _post_margin_cd_to_length("_34") == 0.75
    assert _post_margin_cd_to_length("112") == 1.5
    assert _post_margin_cd_to_length("114") == 1.25
    assert _post_margin_cd_to_length("134") == 1.75
    # 1/2・3/4・1/4 は JV では " 12" " 34" " 14"。パーサーで strip され "12" "34" "14" で渡るときも正しく変換する
    assert _post_margin_cd_to_length("12") == 0.5
    assert _post_margin_cd_to_length("34") == 0.75
    assert _post_margin_cd_to_length("14") == 0.25


def test_post_margin_cd_to_length_special() -> None:
    """_post_margin_cd_to_length: 特殊コード（アタマ、ハナ、クビ、同着、大差）を馬身に変換する."""
    assert _post_margin_cd_to_length("A__") == 0.10  # アタマ
    assert _post_margin_cd_to_length("H__") == 0.05  # ハナ
    assert _post_margin_cd_to_length("K__") == 0.25  # クビ
    assert _post_margin_cd_to_length("D__") == 0.00  # 同着
    assert _post_margin_cd_to_length("T__") == 20.0  # 大差
    assert _post_margin_cd_to_length("Z__") == 10.0  # 10馬身


def test_post_margin_cd_to_length_invalid() -> None:
    """_post_margin_cd_to_length: 不正な値は None を返す."""
    assert _post_margin_cd_to_length(None) is None
    assert _post_margin_cd_to_length("") is None
    assert _post_margin_cd_to_length("___") is None  # 未設定
    assert _post_margin_cd_to_length("   ") is None  # スペースのみ
    assert _post_margin_cd_to_length("X__") is None  # 未定義コード


# --- build_race_context ---


def test_build_race_context_valid() -> None:
    """build_race_context: 正常な race_data から race_id, race_date, course_cd 等を返す."""
    race_data = {
        "race_id": {
            "year": "2025",
            "month_day": "0129",
            "jyo_cd": "05",
            "kaiji": "1",
            "nichiji": "2",
            "race_num": "11",
        },
        "race_info": {
            "youbi_cd": "7",
            "hondai": "  有馬記念  ",
            "fukudai": "  第70回  ",
            "ryakusyo10": "有馬記念",
            "ryakusyo6": "有馬記",
        },
    }
    ctx = build_race_context(race_data)
    assert ctx is not None
    (
        race_id,
        race_date,
        course_cd,
        race_number,
        weekday_cd,
        race_name,
        race_name_sub,
        race_name_short_10,
        race_name_short_6,
    ) = ctx
    assert race_id == "202501290511"
    assert race_date == "2025-01-29"
    assert course_cd == "05"
    assert race_number == 11
    assert weekday_cd == "7"
    assert race_name == "有馬記念"
    assert race_name_sub == "第70回"


def test_build_race_context_missing_race_id_key() -> None:
    """build_race_context: race_id 必須要素が欠けていると None を返す."""
    race_data = {
        "race_id": {
            "year": "2025",
            "month_day": "0129",
            "jyo_cd": "",  # 空
            "kaiji": "1",
            "nichiji": "2",
            "race_num": "11",
        },
        "race_info": {},
    }
    assert build_race_context(race_data) is None


def test_build_race_context_invalid_race_number() -> None:
    """build_race_context: レース番号が 1～14 の範囲外のとき None を返す."""
    race_data = {
        "race_id": {
            "year": "2025",
            "month_day": "0129",
            "jyo_cd": "05",
            "kaiji": "1",
            "nichiji": "2",
            "race_num": "15",  # 範囲外
        },
        "race_info": {},
    }
    assert build_race_context(race_data) is None


def test_build_race_context_zfill_kaiji_nichiji() -> None:
    """build_race_context: kaiji/nichiji/race_num が 1 桁のとき 2 桁にゼロ埋めする."""
    race_data = {
        "race_id": {
            "year": "2025",
            "month_day": "0101",
            "jyo_cd": "01",
            "kaiji": "1",
            "nichiji": "1",
            "race_num": "1",
        },
        "race_info": {},
    }
    ctx = build_race_context(race_data)
    assert ctx is not None
    race_id = ctx[0]
    assert race_id == "202501010101"


# --- minimal_race_data_from_se ---


def test_minimal_race_data_from_se_valid() -> None:
    """minimal_race_data_from_se: SE の race_id 辞書から最小の race_data を返す."""
    se = {
        "race_id": {
            "year": "2025",
            "month_day": "0129",
            "jyo_cd": "05",
            "kaiji": "1",
            "nichiji": "2",
            "race_num": "11",
        },
        "horse_cd": "1234567890",
    }
    result = minimal_race_data_from_se(se)
    assert result.get("race_id") is not None
    assert result["race_id"]["year"] == "2025"
    assert result.get("race_info") == {}


def test_minimal_race_data_from_se_no_race_id() -> None:
    """minimal_race_data_from_se: race_id が無いときは空辞書を返す."""
    se = {"horse_cd": "1234567890"}
    assert minimal_race_data_from_se(se) == {}
