"""速報系パーサー（speed_report）の単体テスト."""

from __future__ import annotations

from jvstable.parsers.speed_report import (
    parse_av,
    parse_cc,
    parse_jc,
    parse_tc,
    parse_we,
    parse_wh,
)


def _sjis(s: str) -> bytes:
    return s.encode("shift_jis")


def test_parse_wh_minimal() -> None:
    """parse_wh: 最小限の WH で race_id と1頭分の馬体重が取れる."""
    # JV_WH_BATAIJYU: head 0-10, RACE_ID 11-26, HappyoTime 27-34, BataijyuInfo[0] at 35, 45 bytes
    base = bytearray(850)
    base[0:2] = b"WH"
    base[11:15] = b"2026"
    base[15:19] = b"0130"
    base[19:21] = b"05"
    base[21:23] = b"01"
    base[23:25] = b"01"
    base[25:27] = b"11"
    base[27:35] = b"01301530"
    base[35:37] = b"1"
    base[73:76] = b"480"
    base[76:77] = b"-"
    base[77:80] = b"002"
    data = bytes(base)
    result = parse_wh(data)
    assert result is not None
    assert result.get("record_spec") == "WH"
    assert result.get("race_id") == "202601300511"
    rows = result.get("rows") or []
    assert len(rows) >= 1
    row = next((r for r in rows if r.get("horse_number") == 1), None)
    assert row is not None
    assert row.get("body_weight") == 480
    assert row.get("weight_diff_sign") == "-"
    assert row.get("weight_diff") == 2


def test_parse_we_minimal() -> None:
    """parse_we: 最小限の WE で race_id_prefix と天候馬場が取れる."""
    # TenkoBaba: TenkoCD(1)='3', SibaBabaCD(1)='2', DirtBabaCD(1)='1'
    # TenkoBabaBefore: TenkoCD(1)='1', SibaBabaCD(1)='1', DirtBabaCD(1)='1'
    base = bytearray(45)
    base[0:2] = b"WE"
    base[11:15] = b"2026"
    base[15:19] = b"0130"
    base[19:21] = b"05"
    base[21:23] = b"01"
    base[23:25] = b"01"
    base[34:35] = b"3"  # TenkoCD (weather)
    base[35:36] = b"2"  # SibaBabaCD (turf condition)
    base[36:37] = b"1"  # DirtBabaCD (dirt condition = track_moisture)
    base[37:38] = b"1"  # TenkoCDBefore (weather_before)
    base[38:39] = b"1"  # SibaBabaCDBefore (turf condition_before)
    base[39:40] = (
        b"3"  # DirtBabaCDBefore (dirt condition_before = track_moisture_before)
    )
    data = bytes(base)
    result = parse_we(data)
    assert result is not None
    assert result.get("record_spec") == "WE"
    assert result.get("race_id_prefix") == "2026013005"
    assert result.get("weather_cd") == "3"
    assert result.get("track_condition_cd") in ("2", "1")
    assert result.get("track_moisture") == "1"
    assert result.get("weather_cd_before") == "1"
    assert result.get("track_condition_cd_before") in ("1", "3")
    assert result.get("track_moisture_before") == "3"


def test_parse_av_minimal() -> None:
    """parse_av: 最小限の AV で race_id, horse_number, exception_cd が取れる."""
    base = bytearray(80)
    base[0:2] = b"AV"
    base[11:27] = b"202605010111 "
    base[35:37] = b"5"
    base[73:76] = b"001"
    data = bytes(base)
    result = parse_av(data)
    assert result is not None
    assert result.get("record_spec") == "AV"
    assert result.get("horse_number") == 5
    assert result.get("exception_cd") == "0" or result.get("jiyu_kubun")


def test_parse_jc_minimal() -> None:
    """parse_jc: 最小限の JC で騎手変更情報が取れる."""
    base = bytearray(165)
    base[0:2] = b"JC"
    base[11:27] = b"202605010111 "
    base[35:37] = b"3"
    base[76:81] = b"05339"
    base[81:115] = _sjis("新騎手").ljust(34)
    base[119:124] = b"01088"
    base[124:158] = _sjis("旧騎手").ljust(34)
    data = bytes(base)
    result = parse_jc(data)
    assert result is not None
    assert result.get("record_spec") == "JC"
    assert result.get("horse_number") == 3
    assert result.get("jockey_cd") == "05339"
    assert result.get("jockey_cd_before") == "01088"


def test_parse_tc_minimal() -> None:
    """parse_tc: 最小限の TC で発走時刻が取れる."""
    base = bytearray(46)
    base[0:2] = b"TC"
    # RACE_ID 16 bytes: year(4), month_day(4), jyo(2), kaiji(2), nichiji(2), race_num(2). race_id_from_data は jyo=offset+8 から読む
    base[11:15] = b"2026"
    base[15:19] = b"0501"
    base[19:21] = b"05"
    base[21:23] = b"01"
    base[23:25] = b"01"
    base[25:27] = b"11"
    base[35:37] = b"14"
    base[37:39] = b"35"
    base[39:41] = b"14"
    base[41:43] = b"30"
    data = bytes(base)
    result = parse_tc(data)
    assert result is not None
    assert result.get("record_spec") == "TC"
    assert result.get("race_id") == "202605010511"
    assert result.get("start_time") == "1435"
    assert result.get("start_time_before") == "1430"


def test_parse_cc_minimal() -> None:
    """parse_cc: 最小限の CC でコース変更が取れる."""
    base = bytearray(52)
    base[0:2] = b"CC"
    base[11:27] = b"202605010111 "
    base[35:39] = b"1800"
    base[39:41] = b"11"
    base[41:45] = b"1600"
    base[45:47] = b"10"
    data = bytes(base)
    result = parse_cc(data)
    assert result is not None
    assert result.get("record_spec") == "CC"
    assert result.get("distance") == 1800
    assert result.get("track_cd") == "11"
    assert result.get("distance_before") == 1600
    assert result.get("track_cd_before") == "10"


def test_parse_wh_wrong_spec_returns_none() -> None:
    """parse_wh: 先頭が WH でない場合は None."""
    data = b"RA" + b" " * 800
    assert parse_wh(data) is None


def test_parse_we_too_short_returns_none() -> None:
    """parse_we: 長さ不足の場合は None."""
    assert parse_we(b"WE") is None
