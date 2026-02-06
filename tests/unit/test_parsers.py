"""parsers パッケージの単体テスト."""

from __future__ import annotations

from jvstable.parsers import (
    parse_bn,
    parse_br,
    parse_ch,
    parse_cs,
    parse_dm,
    parse_h1,
    parse_h6,
    parse_hc,
    parse_hn,
    parse_hr,
    parse_jg,
    parse_ks,
    parse_o1,
    parse_o2,
    parse_o3,
    parse_o4,
    parse_o5,
    parse_o6,
    parse_rc,
    parse_record,
    parse_se,
    parse_tm,
    parse_um,
    parse_wc,
)


def _sjis(s: str) -> bytes:
    return s.encode("shift_jis")


def _pad(length: int, char: str = " ") -> bytes:
    return _sjis(char * length)


def test_parse_um_minimal() -> None:
    """parse_um: 最小限の UM バイト列で horse_cd / horse_name / birth_date が取れる."""
    # UM レコード1609バイト: 競走馬マスタフル対応のため 1607 バイト以上必要
    base = bytearray(1610)
    base[0:2] = b"UM"
    base[2:3] = b"1"
    base[3:11] = b"20240101"
    base[11:21] = b"1234567890"  # horse_cd (0-based 11)
    base[38:46] = b"19900501"  # birth_date (仕様位置39 → 0-based 38)
    base[46:82] = _sjis("サンプル馬").ljust(36)  # 馬名 (仕様位置47 → 0-based 46)
    data = bytes(base)
    result = parse_um(data)
    assert result is not None
    assert result.get("horse_cd") == "1234567890"
    assert "サンプル馬" in (result.get("horse_name") or "")
    assert result.get("birth_date") == "1990-05-01"
    assert result.get("jv_created_date") == "2024-01-01"


def test_parse_um_deletion_type() -> None:
    """parse_um: 競走馬抹消区分（deletion_type）が取れる."""
    base = bytearray(1610)
    base[0:2] = b"UM"
    base[2:3] = b"1"
    base[3:11] = b"20240101"
    base[11:21] = b"1234567890"
    base[21:22] = b"0"  # 位置22 DelKubun 0:現役
    base[38:46] = b"19900501"
    base[46:82] = _sjis("サンプル馬").ljust(36)
    data = bytes(base)
    result = parse_um(data)
    assert result is not None
    assert result.get("deletion_type") == "0"
    base[21:22] = b"1"  # 1:抹消
    result1 = parse_um(bytes(base))
    assert result1 is not None
    assert result1.get("deletion_type") == "1"


def test_parse_um_wrong_spec_returns_none() -> None:
    """parse_um: record_spec が UM でない場合は None."""
    data = b"RA" + b"1" + b"20240101" + _pad(1000)
    assert parse_um(data) is None


def test_parse_um_short_data_returns_none() -> None:
    """parse_um: 長さ不足で None."""
    assert parse_um(b"UM") is None
    assert parse_um(b"UM1" + b"20240101" + b"1234567890") is None


def test_parse_ks_minimal() -> None:
    """parse_ks: 最小限の KS で jockey_cd / jockey_name が取れる."""
    # 騎手マスタ4173バイトフル対応のため 4172 バイト以上必要
    base = bytearray(4173)
    base[0:2] = b"KS"
    base[2:3] = b"1"
    base[3:11] = b"20240101"
    base[11:16] = b"01234"  # jockey_cd
    base[34:42] = b"19900815"  # birth_date
    base[42:76] = _sjis("山田 太郎").ljust(34)
    data = bytes(base)
    result = parse_ks(data)
    assert result is not None
    assert result.get("jockey_cd") == "01234"
    assert "山田" in (result.get("jockey_name") or "")
    assert result.get("jv_created_date") == "2024-01-01"


def test_parse_ks_all_fields() -> None:
    """parse_ks: KS 全フィールドが jockeys 用辞書に投入される."""
    base = bytearray(4173)
    base[0:2] = b"KS"
    base[2:3] = b"1"
    base[3:11] = b"20240101"
    base[11:16] = b"05678"  # jockey_cd
    base[16:17] = b"0"  # 騎手抹消区分 0:現役
    base[17:25] = b"20150401"  # issue_date
    base[25:33] = b"00000000"  # deletion_date (未抹消)
    base[33:41] = b"19920820"  # birth_date
    base[41:75] = _sjis("武 豊").ljust(34)  # jockey_name
    base[109:139] = _sjis("タケユタカ").ljust(30)  # jockey_name_kana
    base[139:147] = _sjis("武").ljust(8)  # jockey_short_name
    base[147:227] = b"Yutaka Take".ljust(80)  # jockey_name_eng
    base[227:228] = b"1"  # gender_cd
    base[228:229] = b"1"  # license_cd
    base[229:230] = b"0"  # apprentice_cd
    base[230:231] = b"1"  # region_cd (東西)
    base[231:251] = _sjis("関西").ljust(20)  # invitation_area
    base[251:256] = b"00123"  # trainer_cd
    base[256:264] = _sjis("佐藤").ljust(8)  # trainer_short_name
    data = bytes(base)
    result = parse_ks(data)
    assert result is not None
    assert result["jockey_cd"] == "05678"
    assert "武" in (result.get("jockey_name") or "")
    assert (
        result.get("jockey_name_phonetic") is not None
        and "タケ" in result["jockey_name_phonetic"]
    )
    assert (
        result.get("jockey_short_name") is not None
        and "武" in result["jockey_short_name"]
    )
    assert (
        result.get("jockey_name_eng") is not None
        and "Take" in result["jockey_name_eng"]
    )
    assert result.get("birth_date") == "1992-08-20"
    assert result.get("gender_cd") == "1"
    assert result.get("license_cd") == "1"
    assert result.get("apprentice_cd") == "0"
    assert result.get("region_cd") == "1"
    assert (
        result.get("invitation_area") is not None
        and "関西" in result["invitation_area"]
    )
    assert result.get("trainer_cd") == "00123"
    assert (
        result.get("trainer_short_name") is not None
        and "佐藤" in result["trainer_short_name"]
    )
    assert result.get("issue_date") == "2015-04-01"
    assert result.get("deletion_type") == "0"


def test_parse_ks_wrong_spec_returns_none() -> None:
    """parse_ks: record_spec が KS でない場合は None."""
    data = b"UM" + b"1" + b"20240101" + _pad(250)
    assert parse_ks(data) is None


def test_parse_ch_minimal() -> None:
    """parse_ch: 最小限の CH で trainer_cd / trainer_name が取れる."""
    # 調教師マスタ3862バイトフル対応のため 3862 バイト必要
    base = bytearray(3862)
    base[0:2] = b"CH"
    base[2:3] = b"1"
    base[3:11] = b"20240101"
    base[11:16] = b"99999"  # trainer_cd
    base[34:42] = b"19600301"  # birth_date
    base[42:76] = _sjis("鈴木 一郎").ljust(34)
    data = bytes(base)
    result = parse_ch(data)
    assert result is not None
    assert result.get("trainer_cd") == "99999"
    assert "鈴木" in (result.get("trainer_name") or "")
    assert result.get("jv_created_date") == "2024-01-01"


def test_parse_ch_all_fields() -> None:
    """parse_ch: CH 全フィールドが trainers 用辞書に投入される."""
    base = bytearray(3862)
    base[0:2] = b"CH"
    base[2:3] = b"1"
    base[3:11] = b"20240101"
    base[11:16] = b"00123"  # trainer_cd
    base[16:17] = b"0"  # 調教師抹消区分 0:現役
    base[17:25] = b"19900401"  # issue_date
    base[25:33] = b"00000000"  # deletion_date
    base[33:41] = b"19550810"  # birth_date
    base[41:75] = _sjis("藤原 英明").ljust(34)  # trainer_name
    base[75:105] = _sjis("フジワラヒデアキ").ljust(30)  # trainer_name_kana
    base[105:113] = _sjis("藤原").ljust(8)  # trainer_short_name
    base[113:193] = b"Hideaki Fujiwara".ljust(80)  # trainer_name_eng
    base[194:195] = b"1"  # region_cd (TozaiCD 東西)
    data = bytes(base)
    result = parse_ch(data)
    assert result is not None
    assert result["trainer_cd"] == "00123"
    assert "藤原" in (result.get("trainer_name") or "")
    assert (
        result.get("trainer_name_phonetic") is not None
        and "フジワラ" in result["trainer_name_phonetic"]
    )
    assert (
        result.get("trainer_short_name") is not None
        and "藤原" in result["trainer_short_name"]
    )
    assert (
        result.get("trainer_name_eng") is not None
        and "Fujiwara" in result["trainer_name_eng"]
    )
    assert result.get("birth_date") == "1955-08-10"
    assert result.get("region_cd") == "1"
    assert result.get("belonging_cd") == "1"  # TozaiCD 東西＝region_cd と同値
    assert result.get("issue_date") == "1990-04-01"
    assert result.get("deletion_type") == "0"


def test_parse_bn_minimal() -> None:
    """parse_bn: 最小限の BN で owner_cd / owner_name が取れる."""
    base = bytearray(150)
    base[0:2] = b"BN"
    base[2:3] = b"1"
    base[3:11] = b"20240101"
    base[11:17] = b"123456"  # owner_cd (6)
    base[82:146] = _sjis("有限会社サンプル").ljust(64)  # owner_name 位置82, 64
    data = bytes(base)
    result = parse_bn(data)
    assert result is not None
    assert result.get("owner_cd") == "123456"
    assert "サンプル" in (result.get("owner_name") or "")
    assert result.get("jv_created_date") == "2024-01-01"


def test_parse_bn_full() -> None:
    """parse_bn: 477バイトフルで owner_name_co / phonetic / eng / racing_colors / current_season_record / career_record が取れる."""
    base = bytearray(477)
    base[0:2] = b"BN"
    base[2:3] = b"1"
    base[3:11] = b"20240101"
    base[11:17] = b"999888"  # owner_cd
    base[17:81] = _sjis("有限会社テスト馬主").ljust(64)  # owner_name_co 位置18, 64
    base[81:145] = _sjis("テスト馬主").ljust(64)  # owner_name 位置82, 64
    base[145:195] = _sjis("テストバヌシ").ljust(50)  # owner_name_kana 位置146, 50
    base[195:295] = b"Test Owner Co.".ljust(100)  # owner_name_eng 位置196, 100
    base[295:355] = _sjis("青・白").ljust(60)  # racing_colors 位置296, 60
    base[355:359] = b"2024"  # HonRuikei[0] set_year
    base[359:369] = b"1111111111"  # hon_syokin_total
    base[369:379] = b"2222222222"  # fuka_syokin
    for i in range(6):
        base[379 + 6 * i : 385 + 6 * i] = str(i).zfill(6).encode()  # chaku_kaisu
    base[415:419] = b"0000"  # HonRuikei[1] set_year
    base[419:429] = b"9999999999"
    base[429:439] = b"8888888888"
    data = bytes(base)
    result = parse_bn(data)
    assert result is not None
    assert result.get("owner_cd") == "999888"
    assert "テスト馬主" in (result.get("owner_name") or "")
    assert "有限会社" in (result.get("owner_name_co") or "")
    assert "テストバヌシ" in (result.get("owner_name_phonetic") or "")
    assert "Test Owner" in (result.get("owner_name_eng") or "")
    assert "青" in (result.get("racing_colors") or "")
    hon = result.get("current_season_record")
    assert isinstance(hon, dict)
    assert hon.get("set_year") == "2024"
    assert hon.get("main_prize_total") == "1111111111"
    career = result.get("career_record")
    assert isinstance(career, dict)
    assert career.get("set_year") == "0000"
    assert career.get("main_prize_total") == "9999999999"


def test_parse_hn_minimal() -> None:
    """parse_hn: 最小限の HN で breeding_reg_no / horse_cd / sire_breeding_reg_no / dam_breeding_reg_no が取れる."""
    base = bytearray(251)
    base[0:2] = b"HN"
    base[11:21] = b"1234567890"  # 繁殖登録番号 (12/10 → 0-based 11)
    base[29:39] = b"0000123456"  # 血統登録番号 (30/10 → 0-based 29)
    base[40:76] = _sjis("サンプル馬").ljust(36)  # 馬名 (41/36 → 0-based 40)
    base[229:239] = b"1111111111"  # 父馬繁殖登録番号 (230/10 → 0-based 229)
    base[239:249] = b"2222222222"  # 母馬繁殖登録番号 (240/10 → 0-based 239)
    data = bytes(base)
    result = parse_hn(data)
    assert result is not None
    assert result.get("record_spec") == "HN"
    assert result.get("breeding_reg_no") == "1234567890"
    assert result.get("horse_cd") == "0000123456"
    assert "サンプル馬" in (result.get("horse_name") or "")
    assert result.get("sire_breeding_reg_no") == "1111111111"
    assert result.get("dam_breeding_reg_no") == "2222222222"


def test_parse_hn_full_fields() -> None:
    """parse_hn: HN の全フィールド（馬名カナ/英字/生年/性別/毛色/産地/jv_created_date）がパースできる."""
    base = bytearray(251)
    base[0:2] = b"HN"
    base[2:3] = b"1"  # DataKubun (3/1 → 0-based 2)
    base[3:11] = b"20240315"  # MakeDate (4/8 → 0-based 3)
    base[11:21] = b"1234567890"  # 繁殖登録番号 (12/10 → 0-based 11)
    base[29:39] = b"0000123456"  # 血統登録番号 (30/10 → 0-based 29)
    base[40:76] = _sjis("サンプル馬").ljust(36)  # 馬名 (41/36 → 0-based 40)
    base[76:116] = b"SANPURUUMA".ljust(40)  # 馬名カナ (77/40 → 0-based 76)
    base[116:196] = b"Sample Horse".ljust(80)  # 馬名英字 (117/80 → 0-based 116)
    base[196:200] = b"2020"  # 生年 (197/4 → 0-based 196)
    base[200:201] = b"1"  # 性別コード (201/1 → 0-based 200)
    base[202:204] = b"01"  # 毛色コード (203/2 → 0-based 202)
    base[209:229] = _sjis("北海道").ljust(20)  # 産地名 (210/20 → 0-based 209)
    base[229:239] = b"1111111111"  # 父馬繁殖登録番号 (230/10 → 0-based 229)
    base[239:249] = b"2222222222"  # 母馬繁殖登録番号 (240/10 → 0-based 239)
    data = bytes(base)
    result = parse_hn(data)
    assert result is not None
    assert result.get("record_spec") == "HN"
    assert result.get("breeding_reg_no") == "1234567890"
    assert result.get("horse_cd") == "0000123456"
    assert "サンプル馬" in (result.get("horse_name") or "")
    assert result.get("horse_name_kana") == "SANPURUUMA"
    assert result.get("horse_name_eng") == "Sample Horse"
    assert result.get("birth_year") == "2020"
    assert result.get("sex_cd") == "1"
    assert result.get("coat_color_cd") == "01"
    assert "北海道" in (result.get("birthplace_name") or "")
    assert result.get("sire_breeding_reg_no") == "1111111111"
    assert result.get("dam_breeding_reg_no") == "2222222222"
    assert result.get("jv_created_date") == "2024-03-15"


def test_parse_hn_too_short_returns_none() -> None:
    """parse_hn: 250バイト未満は None を返す."""
    short_data = b"HN" + _pad(248)
    assert len(short_data) == 250
    assert parse_hn(short_data) is None


def test_parse_br_minimal() -> None:
    """parse_br: 最小限の BR で breeder_cd / breeder_name が取れる."""
    base = bytearray(200)
    base[0:2] = b"BR"
    base[2:3] = b"1"
    base[3:11] = b"20240101"
    base[11:19] = b"12345678"  # breeder_cd (8)、DBは5文字
    base[91:163] = _sjis("テスト牧場").ljust(72)  # breeder_name (0-based 91, 72バイト)
    data = bytes(base)
    result = parse_br(data)
    assert result is not None
    assert result.get("breeder_cd") == "12345"  # 先頭5文字
    assert "テスト" in (result.get("breeder_name") or "")
    assert result.get("breeder_name_co") is None  # 91バイト未満で name_co は取らない
    assert (
        "current_season_record" not in result and "career_record" not in result
    )  # 544未満なので成績なし
    assert result.get("jv_created_date") == "2024-01-01"


def test_parse_br_full() -> None:
    """parse_br: フル仕様で breeder_name_co / phonetic / eng / address / current_season_record / career_record が取れる（1段ネストなし）."""
    base = bytearray(600)
    base[0:2] = b"BR"
    base[2:3] = b"1"
    base[3:11] = b"20240101"
    base[11:19] = b"87654321"  # breeder_cd
    base[19:91] = _sjis("有限会社テスト牧場").ljust(
        72
    )  # breeder_name_co (0-based 19, 72)
    base[91:163] = _sjis("テスト牧場").ljust(72)  # breeder_name
    base[163:235] = _sjis("テストボクジョウ").ljust(72)  # breeder_name_kana
    base[235:403] = b"Test Farm Co.".ljust(168)  # breeder_name_eng
    base[403:423] = _sjis("北海道").ljust(20)  # address
    # HonRuikei[0]: 本年
    base[423:427] = b"2024"  # set_year
    base[427:437] = b"1234567890"  # hon_syokin_total
    base[437:447] = b"0000123456"  # fuka_syokin
    for i in range(6):
        base[447 + 6 * i : 453 + 6 * i] = b"00000" + str(i).encode()  # chaku_kaisu
    # HonRuikei[1]: 累計
    base[483:487] = b"0000"  # set_year
    base[487:497] = b"9999999999"
    base[497:507] = b"0000987654"
    data = bytes(base)
    result = parse_br(data)
    assert result is not None
    assert result.get("breeder_cd") == "87654"
    assert "テスト牧場" in (result.get("breeder_name") or "")
    assert "有限会社" in (result.get("breeder_name_co") or "")
    assert "テストボクジョウ" in (result.get("breeder_name_phonetic") or "")
    assert "Test Farm" in (result.get("breeder_name_eng") or "")
    assert "北海道" in (result.get("address") or "")
    hon = result.get("current_season_record")
    assert isinstance(hon, dict), (
        "current_season_record は1件オブジェクト（1段ネストなし）"
    )
    assert hon.get("set_year") == "2024"
    assert hon.get("main_prize_total") == "1234567890"
    assert hon.get("additional_prize_total") == "0000123456"
    assert hon.get("finish_count") == [
        "000000",
        "000001",
        "000002",
        "000003",
        "000004",
        "000005",
    ]
    career = result.get("career_record")
    assert isinstance(career, dict), "career_record は1件オブジェクト（1段ネストなし）"
    assert career.get("set_year") == "0000"
    assert career.get("main_prize_total") == "9999999999"


def test_parse_rc_minimal() -> None:
    """parse_rc: 最小限の RC で course_cd / track_cd / distance / record_type / record_time / set_race_id / set_date が取れる."""
    # JV_RC_RECORD 501バイト。最低 107 バイト（RecTime まで）必要
    base = bytearray(120)
    base[0:2] = b"RC"
    base[2:3] = b"1"  # データ区分 1（削除でない）
    # RACE_ID at offset 12, 16 bytes: Year(4), MonthDay(4), JyoCD(2), Kaiji(2), Nichiji(2), RaceNum(2)
    base[12:16] = b"2024"
    base[16:20] = b"0107"
    base[20:22] = b"05"  # course_cd (東京)
    base[22:24] = b"01"
    base[24:26] = b"01"
    base[26:28] = b"11"
    base[95:99] = b"1200"  # Kyori
    base[99:101] = b"01"  # TrackCD
    base[101:102] = b"1"  # RecKubun 1:基準タイム
    base[102:106] = b"1085"  # RecTime (1:08.5)
    data = bytes(base)
    result = parse_rc(data)
    assert result is not None
    assert result.get("record_spec") == "RC"
    assert result.get("course_cd") == "05"
    assert result.get("track_cd") == "01"
    assert result.get("distance") == 1200
    assert result.get("record_type") == "1"
    assert result.get("record_time") == "1085"
    assert result.get("set_race_id") == "202405010111"
    assert result.get("set_date") == "2024-01-07"


def test_parse_rc_record_type_2() -> None:
    """parse_rc: RecKubun 2（コースレコード）で record_type が 2 になる."""
    base = bytearray(120)
    base[0:2] = b"RC"
    base[2:3] = b"1"
    base[12:16] = b"2023"
    base[16:20] = b"1201"
    base[20:22] = b"01"
    base[22:28] = b"010111"
    base[95:99] = b"1800"
    base[99:101] = b"02"
    base[101:102] = b"2"  # コースレコード
    base[102:106] = b"1092"
    data = bytes(base)
    result = parse_rc(data)
    assert result is not None
    assert result.get("record_type") == "2"
    assert result.get("distance") == 1800
    assert result.get("record_time") == "1092"


def test_parse_rc_returns_none_for_data_kubun_0() -> None:
    """parse_rc: データ区分 0（削除）の場合は None."""
    base = bytearray(120)
    base[0:2] = b"RC"
    base[2:3] = b"0"
    base[12:28] = b"2024010705010111"
    base[95:106] = b"12000111085"
    data = bytes(base)
    assert parse_rc(data) is None


def test_parse_rc_returns_none_for_rec_kubun_3() -> None:
    """parse_rc: RecKubun 3（参考タイム）の場合は None."""
    base = bytearray(120)
    base[0:2] = b"RC"
    base[2:3] = b"1"
    base[12:28] = b"2024010705010111"
    base[95:99] = b"1200"
    base[99:101] = b"01"
    base[101:102] = b"3"  # 参考タイムはスキップ
    base[102:106] = b"1085"
    data = bytes(base)
    assert parse_rc(data) is None


def test_parse_rc_short_data_returns_none() -> None:
    """parse_rc: 長さ不足で None."""
    assert parse_rc(b"RC") is None
    assert parse_rc(b"RC1" + b"0" * 50) is None


def test_parse_record_routes_rc() -> None:
    """parse_record: RC バイト列で parse_rc が呼ばれ record_spec が付く."""
    base = bytearray(120)
    base[0:2] = b"RC"
    base[2:3] = b"1"
    base[12:22] = b"2024010705"
    base[22:28] = b"010111"
    base[95:106] = b"12000111085"
    data = bytes(base)
    result = parse_record(data)
    assert result is not None
    assert result.get("record_spec") == "RC"
    assert result.get("course_cd") == "05"
    assert result.get("record_type") == "1"


def test_parse_record_routes_um() -> None:
    """parse_record: UM バイト列で parse_um が呼ばれ record_spec が付く."""
    base = bytearray(1610)
    base[0:2] = b"UM"
    base[2:3] = b"1"
    base[3:11] = b"20240101"
    base[11:21] = b"9999888777"
    base[39:47] = b"20100401"
    base[47:83] = _sjis("ルーティング馬").ljust(36)
    data = bytes(base)
    result = parse_record(data)
    assert result is not None
    assert result.get("record_spec") == "UM"
    assert result.get("horse_cd") == "9999888777"


def test_parse_record_routes_ks() -> None:
    """parse_record: KS バイト列で parse_ks が呼ばれ record_spec が付く."""
    base = bytearray(4173)
    base[0:2] = b"KS"
    base[11:16] = b"11111"
    base[42:76] = _sjis("騎手名").ljust(34)
    data = bytes(base)
    result = parse_record(data)
    assert result is not None
    assert result.get("record_spec") == "KS"
    assert result.get("jockey_cd") == "11111"


def test_parse_record_unknown_spec_returns_none() -> None:
    """parse_record: 未対応の record_spec は None."""
    data = b"XX" + b"1" + b"20240101" + _pad(100)
    assert parse_record(data) is None


def test_parse_cs_minimal() -> None:
    """parse_cs: 最小限の CS で course_cd / track_cd / distance が取れる."""
    base = bytearray(100)
    base[0:2] = b"CS"
    base[2:3] = b"1"
    base[3:11] = b"20240101"
    base[11:13] = b"05"  # JyoCD (東京)
    base[13:17] = b"2400"  # Kyori
    base[17:19] = b"11"  # TrackCD (芝右)
    base[19:27] = b"20200101"  # KaishuDate
    data = bytes(base)
    result = parse_cs(data)
    assert result is not None
    assert result.get("course_cd") == "05"
    assert result.get("track_cd") == "11"
    assert result.get("distance") == 2400
    assert result.get("modification_date") == "2020-01-01"
    assert result.get("jv_created_date") == "2024-01-01"


def test_parse_cs_wrong_spec_returns_none() -> None:
    """parse_cs: record_spec が CS でない場合は None."""
    data = b"RA" + b"1" + b"20240101" + _pad(50)
    assert parse_cs(data) is None


def test_parse_record_routes_cs() -> None:
    """parse_record: CS バイト列で parse_cs が呼ばれ record_spec が付く."""
    base = bytearray(100)
    base[0:2] = b"CS"
    base[2:3] = b"1"
    base[3:11] = b"20240101"
    base[11:13] = b"01"
    base[13:17] = b"1800"
    base[17:19] = b"10"
    data = bytes(base)
    result = parse_record(data)
    assert result is not None
    assert result.get("record_spec") == "CS"
    assert result.get("course_cd") == "01"
    assert result.get("distance") == 1800


def test_parse_hc_minimal() -> None:
    """parse_hc: 最小限の HC で horse_cd / training_date / course_type=HANRO が取れる."""
    base = bytearray(65)
    base[0:2] = b"HC"
    base[2:3] = b"1"
    base[3:11] = b"20240101"
    base[11:12] = b"1"  # TresenKubun (栗東)
    base[12:20] = b"20250115"  # ChokyoDate
    base[20:24] = b"0930"  # ChokyoTime
    base[24:34] = b"1234567890"  # KettoNum
    base[34:38] = b"52.1"  # HaronTime4
    base[38:41] = b"13.1"  # LapTime4
    base[55:58] = b"11.2"  # LapTime1
    data = bytes(base)
    result = parse_hc(data)
    assert result is not None
    assert result.get("horse_cd") == "1234567890"
    assert result.get("training_date") == "2025-01-15"
    assert result.get("training_time") == "0930"
    assert result.get("course_type") == "HANRO"
    assert result.get("training_course_cd") is None
    assert result.get("training_center_type") == "1"
    assert result.get("lap_times") is not None
    assert result.get("source_type") == "HC"
    assert result.get("track_condition") is None
    assert result.get("evaluation_rank") is None
    assert result.get("training_comment") is None
    assert result.get("race_id") is None
    assert result.get("jv_created_date") == "2024-01-01"


def test_parse_hc_wrong_spec_returns_none() -> None:
    """parse_hc: record_spec が HC でない場合は None."""
    data = b"WC" + b"1" + b"20240101" + _pad(60)
    assert parse_hc(data) is None


def test_parse_wc_minimal() -> None:
    """parse_wc: 最小限の WC で horse_cd / course_type=WOOD / training_course_cd=0 が取れる."""
    base = bytearray(106)
    base[0:2] = b"WC"
    base[2:3] = b"1"
    base[3:11] = b"20240101"
    base[11:12] = b"0"  # TresenKubun (美浦)
    base[12:20] = b"20250601"  # ChokyoDate
    base[20:24] = b"1000"  # ChokyoTime
    base[24:34] = b"9876543210"  # KettoNum
    base[34:35] = b"0"  # Course (0=A)
    base[35:36] = b"1"  # BabaAround (左)
    base[41:44] = b"24.5"  # LapTime10
    base[100:103] = b"11.0"  # LapTime1
    data = bytes(base)
    result = parse_wc(data)
    assert result is not None
    assert result.get("horse_cd") == "9876543210"
    assert result.get("training_date") == "2025-06-01"
    assert result.get("training_time") == "1000"
    assert result.get("course_type") == "WOOD"
    assert result.get("training_course_cd") == "0"
    assert result.get("track_direction") == "1"
    assert result.get("training_center_type") == "0"
    assert result.get("source_type") == "WC"
    assert result.get("track_condition") == "1"  # BabaAround (1-based 36)
    assert result.get("evaluation_rank") is None
    assert result.get("training_comment") is None
    assert result.get("race_id") is None
    assert result.get("jv_created_date") == "2024-01-01"


def test_parse_wc_course_type_b() -> None:
    """parse_wc: Course=1 のとき training_course_cd=1（B に対応）."""
    base = bytearray(106)
    base[0:2] = b"WC"
    base[2:3] = b"1"
    base[3:11] = b"20240101"
    base[12:20] = b"20250601"
    base[24:34] = b"1111111111"
    base[34:35] = b"1"  # Course 1 (=B)
    data = bytes(base)
    result = parse_wc(data)
    assert result is not None
    assert result.get("course_type") == "WOOD"
    assert result.get("training_course_cd") == "1"


def test_parse_record_routes_hc_wc() -> None:
    """parse_record: HC / WC バイト列で対応するパーサが呼ばれ record_spec が付く."""
    base_hc = bytearray(65)
    base_hc[0:2] = b"HC"
    base_hc[2:3] = b"1"
    base_hc[3:11] = b"20240101"
    base_hc[12:20] = b"20250101"
    base_hc[24:34] = b"0000111111"
    result_hc = parse_record(bytes(base_hc))
    assert result_hc is not None
    assert result_hc.get("record_spec") == "HC"
    assert result_hc.get("horse_cd") == "0000111111"

    base_wc = bytearray(106)
    base_wc[0:2] = b"WC"
    base_wc[2:3] = b"1"
    base_wc[3:11] = b"20240101"
    base_wc[12:20] = b"20250201"
    base_wc[24:34] = b"2222333333"
    base_wc[34:35] = b"2"  # Course 2 (=C)
    result_wc = parse_record(bytes(base_wc))
    assert result_wc is not None
    assert result_wc.get("record_spec") == "WC"
    assert result_wc.get("course_type") == "WOOD"
    assert result_wc.get("training_course_cd") == "2"


def test_parse_se_minimal() -> None:
    """parse_se: 最小限の SE で horse_cd / horse_number / race_id が取れる."""
    base = bytearray(400)
    base[0:2] = b"SE"
    base[2:3] = b"1"
    base[3:11] = b"20240101"
    base[11:15] = b"2025"  # year
    base[15:19] = b"0129"  # month_day
    base[19:21] = b"05"  # jyo_cd
    base[21:23] = b"01"  # kaiji
    base[23:25] = b"02"  # nichiji
    base[25:27] = b"11"  # race_num
    base[27:28] = b"3"  # bracket_number
    base[28:30] = b"07"  # horse_number (Umaban 2 bytes)
    base[30:40] = b"1234567890"  # horse_cd (KettoNum)
    base[40:76] = _sjis("サンプル馬").ljust(36)  # horse_name
    base[85:90] = b"99999"  # trainer_cd
    base[90:98] = _sjis("調教師").ljust(8)  # trainer_short_name
    base[296:301] = b"01234"  # jockey_cd
    base[306:314] = _sjis("騎手略").ljust(8)  # jockey_short_name
    base[98:104] = b"123456"  # owner_cd
    base[104:168] = _sjis("馬主名").ljust(64)  # owner_name
    data = bytes(base)
    result = parse_se(data)
    assert result is not None
    assert result.get("horse_cd") == "1234567890"
    assert result.get("horse_number") == 7
    assert result.get("bracket_number") == 3
    assert result.get("record_spec") is None  # parse_se は record_spec を付けない
    rid = result.get("race_id") or {}
    assert rid.get("year") == "2025"
    assert rid.get("jyo_cd") == "05"
    out = parse_record(data)
    assert out is not None
    assert out.get("record_spec") == "SE"
    assert out.get("horse_cd") == "1234567890"
    assert result.get("jv_created_date") == "2024-01-01"


def test_parse_jg_minimal() -> None:
    """parse_jg: 最小限の JG で race_id / horse_cd / entry_status が取れる."""
    base = bytearray(80)
    base[0:2] = b"JG"
    base[2:3] = b"1"
    base[3:11] = b"20240101"
    base[11:15] = b"2025"
    base[15:19] = b"0129"
    base[19:21] = b"05"
    base[21:23] = b"01"
    base[23:25] = b"02"
    base[25:27] = b"11"
    base[27:37] = b"1234567890"
    base[37:73] = _sjis("サンプル馬").ljust(36)
    base[73:76] = b"001"
    base[76:77] = b"2"  # 出走区分: 締切での除外馬
    base[77:78] = b"1"  # 除外状態区分: 非抽選馬
    base[78:80] = b"\r\n"
    data = bytes(base)
    result = parse_jg(data)
    assert result is not None
    assert result.get("record_spec") == "JG"
    assert result.get("race_id") == "202505010211"
    assert result.get("horse_cd") == "1234567890"
    assert result.get("horse_name") == "サンプル馬"
    assert result.get("entry_status") == "2"
    assert result.get("exclusion_status") == "1"
    assert result.get("entry_reception_order") == "001"


def test_parse_jg_wrong_spec_returns_none() -> None:
    """parse_jg: 先頭が JG でない場合は None."""
    data = b"RA" + b"1" + b"20240101" + _pad(80 - 11)
    assert parse_jg(data) is None


def test_parse_jg_too_short() -> None:
    """parse_jg: 80バイト未満は None."""
    assert parse_jg(b"JG" + b"1" + b"20240101") is None


def test_parse_record_routes_jg() -> None:
    """parse_record: JG は parse_jg にルーティングされ record_spec JG を返す."""
    base = bytearray(80)
    base[0:2] = b"JG"
    base[2:3] = b"1"
    base[3:11] = b"20240101"
    base[11:15] = b"2025"
    base[15:19] = b"0131"
    base[19:21] = b"06"
    base[21:23] = b"01"
    base[23:25] = b"01"
    base[25:27] = b"01"
    base[27:37] = b"0000111111"
    base[37:73] = _pad(36)
    base[76:77] = b"1"
    base[77:78] = b"0"
    base[78:80] = b"\r\n"
    data = bytes(base)
    result = parse_record(data)
    assert result is not None
    assert result.get("record_spec") == "JG"
    assert result.get("race_id") == "202506010101"


def test_parse_record_ra_and_race_id_format_yyykkjjrrnn() -> None:
    """parse_record(RA): race_id を YYYYKKJJRRNN（12文字）で組み立てられる."""
    # RA 最小: ヘッダ + RACE_ID(11〜26) + RACE_INFO(28〜614) → 615バイト以上
    base = bytearray(620)
    base[0:2] = b"RA"
    base[2:3] = b"1"
    base[3:11] = b"20240101"
    base[11:15] = b"2025"  # year
    base[15:19] = b"0129"  # month_day
    base[19:21] = b"05"  # jyo_cd (東京)
    base[21:23] = b"01"  # kaiji
    base[23:25] = b"02"  # nichiji
    base[25:27] = b"11"  # race_num
    data = bytes(base)
    result = parse_record(data)
    assert result is not None
    assert result.get("record_spec") == "RA"
    rid = result.get("race_id") or {}
    year = rid.get("year", "")
    jyo_cd = rid.get("jyo_cd", "")
    kaiji = (rid.get("kaiji") or "").zfill(2)
    nichiji = (rid.get("nichiji") or "").zfill(2)
    race_num = (rid.get("race_num") or "").zfill(2)
    race_id = f"{year}{jyo_cd}{kaiji}{nichiji}{race_num}"
    assert len(race_id) == 12, "race_id は12文字であること"
    assert race_id == "202505010211", "YYYYKKJJRRNN 形式であること"
    assert result.get("jv_created_date") == "2024-01-01"


def test_parse_record_ra_extended_fields_985_bytes() -> None:
    """parse_record(RA): 985バイト以上で distance, track_cd, weather_cd 等の拡張フィールドが取れる."""
    base = bytearray(990)
    base[0:2] = b"RA"
    base[2:3] = b"1"
    base[3:11] = b"20240101"
    base[11:27] = b"2025012905010211"  # RACE_ID
    # 614+: grade_cd, 697: distance(4), 705: track_cd(2), 887: weather_cd(1), 888: track_condition_cd(1)
    base[697:701] = b"1800"  # distance
    base[705:707] = b"10"  # track_cd
    base[887:888] = b"1"  # weather_cd
    base[888:889] = b"2"  # track_condition_cd
    base[881:883] = b"16"  # entry_count
    base[873:877] = b"1030"  # start_time
    data = bytes(base)
    result = parse_record(data)
    assert result is not None
    assert result.get("record_spec") == "RA"
    assert result.get("distance") == 1800
    assert result.get("track_cd") == "10"
    assert result.get("weather_cd") == "1"
    assert result.get("track_condition_cd") == "2"
    assert result.get("entry_count") == 16
    assert result.get("start_time") == "1030"


def test_parse_o1_minimal() -> None:
    """parse_o1: 最小限の O1 で race_id / race_date / rows（単勝・複勝・枠連）が取れる."""
    # O1: 962 bytes。JVData_Struct は 1-based → 0-based: OddsTansyoInfo 43+8*i, OddsFukusyoInfo 267+12*i, OddsWakurenInfo 603+9*i
    base = bytearray(962)
    base[0:2] = b"O1"
    base[2:3] = b"1"
    base[3:11] = b"20240101"
    base[11:15] = b"2025"
    base[15:19] = b"0129"
    base[19:21] = b"05"
    base[21:23] = b"01"
    base[23:25] = b"02"
    base[25:27] = b"11"
    base[27:35] = b"01291530"  # HappyoTime MMDDHHMM
    base[43:45] = b"01"  # 単勝1件目: Umaban
    base[45:49] = b"0350"  # Odds 4バイト → 35.0倍
    base[49:51] = b"01"  # Ninki
    base[267:269] = b"02"  # 複勝1件目: Umaban
    base[269:273] = b"0120"  # OddsLow
    base[273:277] = b"0120"  # OddsHigh
    base[277:279] = b"02"  # Ninki
    base[603:605] = b"12"  # 枠連1件目: Kumi 1-2
    base[605:610] = b"01234"  # Odds 5バイト
    base[610:612] = b"01"  # Ninki
    data = bytes(base)
    result = parse_o1(data)
    assert result is not None
    assert result.get("record_spec") == "O1"
    assert result.get("race_id") == "202505010211"
    assert result.get("race_date") == "2025-01-29"
    assert result.get("announcement_time") == "01291530"
    rows = result.get("rows") or []
    assert len(rows) >= 1
    win_row = next((r for r in rows if r.get("odds_type") == "win"), None)
    assert win_row is not None
    assert win_row.get("horse_numbers") == [1]
    assert win_row.get("odds_value") == 35.0
    assert win_row.get("announcement_time") == "01291530"
    quinella_bracket = next(
        (r for r in rows if r.get("odds_type") == "quinella_bracket"), None
    )
    assert quinella_bracket is not None
    assert quinella_bracket.get("horse_numbers") == [1, 2], (
        "枠連組番2桁(12)を枠番2つ[1,2]に分割して格納"
    )


def test_parse_o1_wrong_spec_returns_none() -> None:
    """parse_o1: record_spec が O1 でない場合は None."""
    base = bytearray(962)
    base[0:2] = b"O2"
    base[11:27] = b"2025012905010211"
    assert parse_o1(bytes(base)) is None


def test_parse_o2_minimal() -> None:
    """parse_o2: 最小限の O2 で race_id / rows（馬連）が取れる."""
    # O2: 2042 bytes。OddsUmarenInfo at 0-based 40+13*i (JVData_Struct 1-based 41+13*i)
    base = bytearray(2050)
    base[0:2] = b"O2"
    base[2:3] = b"1"
    base[3:11] = b"20240101"
    base[11:27] = b"2025013006010105"  # RACE_ID 16 bytes
    base[40:44] = b"0102"  # 1件目: Kumi 1-2
    base[44:50] = b"012345"  # Odds 6桁 → 1234.5倍
    base[50:53] = b"001"  # Ninki 3
    data = bytes(base)
    result = parse_o2(data)
    assert result is not None
    assert result.get("record_spec") == "O2"
    assert result.get("race_id") == "202506010105"
    rows = result.get("rows") or []
    assert len(rows) >= 1
    row = rows[0]
    assert row.get("odds_type") == "quinella"
    assert row.get("horse_numbers") == [1, 2]
    assert row.get("odds_value") == 1234.5  # 012345 → 1234.5


def test_parse_hr_minimal() -> None:
    """parse_hr: 最小限の HR で race_id / rows（払戻種別・馬番・金額）が取れる."""
    # HR: 720 bytes 以上。PayTansyo[3] at 0-based 102+13*i（JVData_Struct 1-based 103+13*i）
    # PAY_INFO1: Umaban 2, Pay 9, Ninki 2
    base = bytearray(720)
    base[0:2] = b"HR"
    base[2:3] = b"1"
    base[3:11] = b"20240101"
    base[11:15] = b"2025"
    base[15:19] = b"0201"
    base[19:21] = b"01"
    base[21:23] = b"01"
    base[23:25] = b"01"
    base[25:27] = b"01"
    base[102:104] = b"03"  # 単勝1件目: 馬番3
    base[104:113] = b"000000120"  # Pay 9バイト＝円単位 → payout_amount 120
    base[113:115] = b"01"
    data = bytes(base)
    result = parse_hr(data)
    assert result is not None
    assert result.get("record_spec") == "HR"
    assert result.get("race_id") == "202501010101"
    rows = result.get("rows") or []
    assert len(rows) >= 1
    row = rows[0]
    assert row.get("payout_type") == "win"
    assert row.get("horse_numbers") == [3]
    assert row.get("payout_amount") == 120  # JV-Data Pay は円単位でそのまま保存


def test_parse_h1_minimal() -> None:
    """parse_h1: 最小限の H1 で race_id / rows（単勝・複勝票数）が取れる."""
    # H1: 924 bytes。HyoTansyo[28] at 0-based 83+15*i（JVData_Struct 1-based 84+15*i）
    # HYO_INFO1: Umaban 2, Hyo 11, Ninki 2
    base = bytearray(924)
    base[0:2] = b"H1"
    base[2:3] = b"1"
    base[3:11] = b"20240101"
    base[11:15] = b"2025"
    base[15:19] = b"0301"
    base[19:21] = b"05"
    base[21:23] = b"01"
    base[23:25] = b"02"
    base[25:27] = b"08"
    base[83:85] = b"01"  # 単勝票数1件目: Umaban
    base[85:96] = b"00001234567"  # Hyo 11バイト → 1234567票
    base[96:98] = b"01"  # Ninki
    data = bytes(base)
    result = parse_h1(data)
    assert result is not None
    assert result.get("record_spec") == "H1"
    assert result.get("race_id") == "202505010208"
    rows = result.get("rows") or []
    assert len(rows) >= 1
    row = rows[0]
    assert row.get("ticket_type") == "win"
    assert row.get("horse_numbers") == [1]
    assert row.get("ticket_count") == 1234567


def test_parse_h6_minimal() -> None:
    """parse_h6: 最小限の H6 で race_id / rows（3連単票数）が取れる."""
    # H6: HyoSanrentan[4896] at 0-based 50+21*i. HYO_INFO4: Kumi 6, Hyo 11, Ninki 4
    base = bytearray(102850)
    base[0:2] = b"H6"
    base[2:3] = b"1"
    base[3:11] = b"20240101"
    base[11:15] = b"2025"
    base[15:19] = b"0301"
    base[19:21] = b"05"
    base[21:23] = b"01"
    base[23:25] = b"02"
    base[25:27] = b"08"
    base[50:56] = b"010203"  # 1着2着3着の組み
    base[56:67] = b"00001234567"  # Hyo 11バイト → 1234567票
    base[67:71] = b"0001"  # Ninki 4
    data = bytes(base)
    result = parse_h6(data)
    assert result is not None
    assert result.get("record_spec") == "H6"
    assert result.get("race_id") == "202505010208"
    rows = result.get("rows") or []
    assert len(rows) >= 1
    row = rows[0]
    assert row.get("ticket_type") == "trifecta"
    assert row.get("horse_numbers") == [1, 2, 3]
    assert row.get("ticket_count") == 1234567


def test_parse_record_routes_o1_hr_h1() -> None:
    """parse_record: O1 / HR / H1 バイト列で対応するパーサが呼ばれ record_spec が付く."""
    base_o1 = bytearray(962)
    base_o1[0:2] = b"O1"
    base_o1[2:11] = b"120240101"
    base_o1[11:27] = b"2025012905010211"
    out_o1 = parse_record(bytes(base_o1))
    assert out_o1 is not None
    assert out_o1.get("record_spec") == "O1"

    base_hr = bytearray(720)
    base_hr[0:2] = b"HR"
    base_hr[2:11] = b"120240101"
    base_hr[11:27] = b"2025020101010101"
    out_hr = parse_record(bytes(base_hr))
    assert out_hr is not None
    assert out_hr.get("record_spec") == "HR"

    base_h1 = bytearray(924)
    base_h1[0:2] = b"H1"
    base_h1[2:11] = b"120240101"
    base_h1[11:27] = b"2025030105010208"
    out_h1 = parse_record(bytes(base_h1))
    assert out_h1 is not None
    assert out_h1.get("record_spec") == "H1"


# ============================================================
# V09: 異常系テスト（Fail-Soft: 不正データでもスキップまたは None を返す）
# ============================================================


def test_parse_record_empty_bytes() -> None:
    """parse_record: 空のバイト列は None を返す (V09)."""
    assert parse_record(b"") is None


def test_parse_record_one_byte() -> None:
    """parse_record: 1バイトのみの場合は None を返す (V09)."""
    assert parse_record(b"R") is None


def test_parse_record_two_bytes_unknown_spec() -> None:
    """parse_record: 2バイトで未知の spec の場合は None を返す (V09)."""
    assert parse_record(b"XX") is None


def test_parse_um_too_short() -> None:
    """parse_um: 最小バイト長未満は None を返す (V09)."""
    # UM は 1607+ バイト必要
    short_data = b"UM" + b"1" + b"20240101" + b"0" * 100
    assert parse_um(short_data) is None


def test_parse_se_too_short() -> None:
    """parse_se: 最小バイト長未満は None を返す (V09)."""
    # SE の最小長を満たさない
    short_data = b"SE" + b"1" + b"20240101" + b"0" * 10
    assert parse_se(short_data) is None


def test_parse_ks_too_short() -> None:
    """parse_ks: 最小バイト長未満は None を返す (V09)."""
    short_data = b"KS" + b"1" + b"20240101" + b"0" * 10
    assert parse_ks(short_data) is None


def test_parse_ch_too_short() -> None:
    """parse_ch: 最小バイト長未満は None を返す (V09)."""
    short_data = b"CH" + b"1" + b"20240101" + b"0" * 10
    assert parse_ch(short_data) is None


def test_parse_bn_too_short() -> None:
    """parse_bn: 最小バイト長未満は None を返す (V09)."""
    short_data = b"BN" + b"1" + b"20240101" + b"0" * 10
    assert parse_bn(short_data) is None


def test_parse_br_too_short() -> None:
    """parse_br: 最小バイト長未満は None を返す (V09)."""
    short_data = b"BR" + b"1" + b"20240101" + b"0" * 10
    assert parse_br(short_data) is None


def test_parse_cs_too_short() -> None:
    """parse_cs: 最小バイト長未満は None を返す (V09)."""
    short_data = b"CS" + b"1" + b"20240101" + b"0" * 10
    assert parse_cs(short_data) is None


def test_parse_hc_too_short() -> None:
    """parse_hc: 最小バイト長未満は None を返す (V09)."""
    short_data = b"HC" + b"1" + b"20240101" + b"0" * 10
    assert parse_hc(short_data) is None


def test_parse_wc_too_short() -> None:
    """parse_wc: 最小バイト長未満は None を返す (V09)."""
    short_data = b"WC" + b"1" + b"20240101" + b"0" * 10
    assert parse_wc(short_data) is None


def test_parse_o1_too_short() -> None:
    """parse_o1: 最小バイト長未満は None を返す (V09)."""
    short_data = b"O1" + b"1" + b"20240101" + b"0" * 10
    assert parse_o1(short_data) is None


def test_parse_o2_too_short() -> None:
    """parse_o2: 最小バイト長未満は None を返す (V09)."""
    short_data = b"O2" + b"1" + b"20240101" + b"0" * 10
    assert parse_o2(short_data) is None


def test_parse_hr_too_short() -> None:
    """parse_hr: 最小バイト長未満は None を返す (V09)."""
    short_data = b"HR" + b"1" + b"20240101" + b"0" * 10
    assert parse_hr(short_data) is None


def test_parse_h1_too_short() -> None:
    """parse_h1: 最小バイト長未満は None を返す (V09)."""
    short_data = b"H1" + b"1" + b"20240101" + b"0" * 10
    assert parse_h1(short_data) is None


def test_parse_h6_too_short() -> None:
    """parse_h6: 最小バイト長未満は None を返す (V09)."""
    short_data = b"H6" + b"1" + b"20240101" + b"0" * 10
    assert parse_h6(short_data) is None


def test_parse_rc_too_short() -> None:
    """parse_rc: 最小バイト長未満は None を返す (V09)."""
    short_data = b"RC" + b"1" + b"20240101" + b"0" * 10
    assert parse_rc(short_data) is None


def test_parse_record_non_ascii_spec() -> None:
    """parse_record: 非 ASCII の spec は None を返す (V09)."""
    # 日本語を含むバイト列
    data = "あい".encode("shift_jis") + b"1" + b"20240101" + b"0" * 100
    assert parse_record(data) is None


def test_parse_um_all_zeros() -> None:
    """parse_um: 全てゼロのデータは horse_cd が空で None を返す可能性 (V09)."""
    data = bytearray(1610)
    data[0:2] = b"UM"
    data[2:3] = b"1"
    data[3:11] = b"20240101"
    # horse_cd はすべてゼロ → 空または "0000000000"
    result = parse_um(bytes(data))
    # 実装によっては None を返すか、空の horse_cd を返すか
    # Fail-Soft なのでエラーにはならないことを確認
    # 結果は None でも辞書でもよい（クラッシュしないことが重要）
    assert result is None or isinstance(result, dict)


# === O3 (ワイドオッズ) テスト ===


def test_parse_o3_minimal() -> None:
    """parse_o3: 最小限の O3 バイト列で wide オッズが取れる."""
    # O3は2654バイト必要
    data = bytearray(2700)
    data[0:2] = b"O3"
    data[2:3] = b"1"
    data[3:11] = b"20240101"
    # RACE_ID: 位置12(1-based)→11(0-based) から16バイト
    data[11:27] = b"2024050101010112"  # year4,jyo2,kaiji2,nichiji2,race2,day2,
    # OddsWideInfo at 41(1-based)→40(0-based), 17バイト*153組
    # Kumi(4) + OddsLow(5) + OddsHigh(5) + Ninki(3) = 17
    # 1組目 (馬番0102, odds 12.3-45.6, ninki 001)
    data[40:44] = b"0102"
    data[44:49] = b" 1230"
    data[49:54] = b" 4560"
    data[54:57] = b"001"
    result = parse_o3(bytes(data))
    assert result is not None
    assert result.get("record_spec") == "O3"
    assert len(result.get("rows") or []) >= 1
    row = result["rows"][0]
    assert row["odds_type"] == "wide"
    assert row["horse_numbers"] == [1, 2]


def test_parse_o3_wrong_spec_returns_none() -> None:
    """parse_o3: record_spec が O3 でない場合は None."""
    data = b"O1" + b"1" + b"20240101" + _pad(2700)
    assert parse_o3(data) is None


def test_parse_o3_too_short() -> None:
    """parse_o3: 長さ不足で None."""
    data = b"O3" + b"1" + b"20240101" + _pad(100)
    assert parse_o3(data) is None


# === O4 (馬単オッズ) テスト ===


def test_parse_o4_minimal() -> None:
    """parse_o4: 最小限の O4 バイト列で exacta オッズが取れる."""
    # O4は4031バイト必要
    data = bytearray(4100)
    data[0:2] = b"O4"
    data[2:3] = b"1"
    data[3:11] = b"20240101"
    data[11:27] = b"2024050101010112"
    # OddsUmatanInfo at 41(1-based)→40(0-based), 13バイト*306組
    # Kumi(4) + Odds(6) + Ninki(3) = 13
    data[40:44] = b"0102"
    data[44:50] = b" 12300"
    data[50:53] = b"001"
    result = parse_o4(bytes(data))
    assert result is not None
    assert result.get("record_spec") == "O4"
    assert len(result.get("rows") or []) >= 1
    row = result["rows"][0]
    assert row["odds_type"] == "exacta"
    assert row["horse_numbers"] == [1, 2]


def test_parse_o4_wrong_spec_returns_none() -> None:
    """parse_o4: record_spec が O4 でない場合は None."""
    data = b"O1" + b"1" + b"20240101" + _pad(4100)
    assert parse_o4(data) is None


def test_parse_o4_too_short() -> None:
    """parse_o4: 長さ不足で None."""
    data = b"O4" + b"1" + b"20240101" + _pad(100)
    assert parse_o4(data) is None


# === O5 (3連複オッズ) テスト ===


def test_parse_o5_minimal() -> None:
    """parse_o5: 最小限の O5 バイト列で trio オッズが取れる."""
    # O5は12293バイト必要
    data = bytearray(12400)
    data[0:2] = b"O5"
    data[2:3] = b"1"
    data[3:11] = b"20240101"
    data[11:27] = b"2024050101010112"
    # OddsSanrenInfo at 41(1-based)→40(0-based), 15バイト*816組
    # Kumi(6) + Odds(6) + Ninki(3) = 15
    data[40:46] = b"010203"
    data[46:52] = b" 12300"
    data[52:55] = b"001"
    result = parse_o5(bytes(data))
    assert result is not None
    assert result.get("record_spec") == "O5"
    assert len(result.get("rows") or []) >= 1
    row = result["rows"][0]
    assert row["odds_type"] == "trio"
    assert row["horse_numbers"] == [1, 2, 3]


def test_parse_o5_wrong_spec_returns_none() -> None:
    """parse_o5: record_spec が O5 でない場合は None."""
    data = b"O1" + b"1" + b"20240101" + _pad(12400)
    assert parse_o5(data) is None


def test_parse_o5_too_short() -> None:
    """parse_o5: 長さ不足で None."""
    data = b"O5" + b"1" + b"20240101" + _pad(100)
    assert parse_o5(data) is None


# === O6 (3連単オッズ) テスト ===


def test_parse_o6_minimal() -> None:
    """parse_o6: 最小限の O6 バイト列で trifecta オッズが取れる."""
    # O6 は 83285 バイト必要 (4896組 * 17バイト + ヘッダ等)
    data = bytearray(83300)
    data[0:2] = b"O6"
    data[2:3] = b"1"
    data[3:11] = b"20240101"
    data[11:27] = b"2024050105010112"
    # OddsSanrentanInfo at 41(1-based)→40(0-based), 17バイト*4896組
    # Kumi(6) + Odds(7) + Ninki(4) = 17
    data[40:46] = b"010203"
    data[46:53] = b" 123000"
    data[53:57] = b"0001"
    result = parse_o6(bytes(data))
    assert result is not None
    assert result.get("record_spec") == "O6"
    assert len(result.get("rows") or []) >= 1
    row = result["rows"][0]
    assert row["odds_type"] == "trifecta"
    assert row["horse_numbers"] == [1, 2, 3]


def test_parse_o6_wrong_spec_returns_none() -> None:
    """parse_o6: record_spec が O6 でない場合は None."""
    data = b"O1" + b"1" + b"20240101" + _pad(73600)
    assert parse_o6(data) is None


def test_parse_o6_too_short() -> None:
    """parse_o6: 長さ不足で None."""
    data = b"O6" + b"1" + b"20240101" + _pad(100)
    assert parse_o6(data) is None


# === DM (タイム型マイニング予想) テスト ===


def test_parse_dm_minimal() -> None:
    """parse_dm: 最小限の DM バイト列でマイニング予想が取れる."""
    # DM は 303 バイト必要
    data = bytearray(310)
    data[0:2] = b"DM"
    data[2:3] = b"1"
    data[3:11] = b"20240101"
    # RACE_ID: 位置12(1-based)→11(0-based) から16バイト
    # フォーマット: year(4) + month_day(4) + jyo_cd(2) + kaiji(2) + nichiji(2) + race_num(2)
    # race_id は year + jyo_cd + kaiji + nichiji + race_num = 12桁
    data[11:27] = (
        b"2024050105010112"  # year=2024, md=0501, jyo=05, kai=01, nichi=01, race=12
    )
    # MakeHM: 4バイト at 28(1-based)→27(0-based)
    data[27:31] = b"1430"
    # DMInfo[0]: 32(1-based)→31(0-based), 15バイト
    # Umaban(2) + DMTime(5) + DMGosaP(4) + DMGosaM(4)
    data[31:33] = b"01"  # 馬番 01
    data[33:38] = b"12345"  # DMTime
    data[38:42] = b"0100"  # DMGosaP
    data[42:46] = b"0050"  # DMGosaM
    result = parse_dm(bytes(data))
    assert result is not None
    assert result.get("record_spec") == "DM"
    assert result.get("race_id") == "202405010112"
    entries = result.get("entries") or []
    assert len(entries) >= 1
    entry = entries[0]
    assert entry["horse_number"] == 1
    assert entry["dm_time"] == "12345"


def test_parse_dm_wrong_spec_returns_none() -> None:
    """parse_dm: record_spec が DM でない場合は None."""
    data = b"TM" + b"1" + b"20240101" + _pad(310)
    assert parse_dm(data) is None


def test_parse_dm_too_short() -> None:
    """parse_dm: 長さ不足で None."""
    data = b"DM" + b"1" + b"20240101" + _pad(50)
    assert parse_dm(data) is None


def test_parse_dm_multiple_entries() -> None:
    """parse_dm: 複数の馬番エントリが取れる."""
    data = bytearray(310)
    data[0:2] = b"DM"
    data[2:3] = b"1"
    data[3:11] = b"20240101"
    data[11:27] = b"2024050101010112"
    data[27:31] = b"1430"
    # 馬番01
    data[31:33] = b"01"
    data[33:38] = b"12345"
    data[38:42] = b"0100"
    data[42:46] = b"0050"
    # 馬番02 (offset 31+15=46)
    data[46:48] = b"02"
    data[48:53] = b"12400"
    data[53:57] = b"0080"
    data[57:61] = b"0040"
    result = parse_dm(bytes(data))
    assert result is not None
    entries = result.get("entries") or []
    assert len(entries) >= 2
    assert entries[0]["horse_number"] == 1
    assert entries[1]["horse_number"] == 2


# === TM (対戦型マイニング予想) テスト ===


def test_parse_tm_minimal() -> None:
    """parse_tm: 最小限の TM バイト列でマイニング予想が取れる."""
    # TM は 141 バイト必要
    data = bytearray(150)
    data[0:2] = b"TM"
    data[2:3] = b"1"
    data[3:11] = b"20240101"
    # RACE_ID: 位置12(1-based)→11(0-based) から16バイト
    # フォーマット: year(4) + month_day(4) + jyo_cd(2) + kaiji(2) + nichiji(2) + race_num(2)
    data[11:27] = (
        b"2024050105010112"  # year=2024, md=0501, jyo=05, kai=01, nichi=01, race=12
    )
    # MakeHM: 4バイト at 28(1-based)→27(0-based)
    data[27:31] = b"1430"
    # TMInfo[0]: 32(1-based)→31(0-based), 6バイト
    # Umaban(2) + TMScore(4)
    data[31:33] = b"01"  # 馬番 01
    data[33:37] = b"0850"  # TMScore
    result = parse_tm(bytes(data))
    assert result is not None
    assert result.get("record_spec") == "TM"
    assert result.get("race_id") == "202405010112"
    entries = result.get("entries") or []
    assert len(entries) >= 1
    entry = entries[0]
    assert entry["horse_number"] == 1
    assert entry["tm_score"] == "0850"


def test_parse_tm_wrong_spec_returns_none() -> None:
    """parse_tm: record_spec が TM でない場合は None."""
    data = b"DM" + b"1" + b"20240101" + _pad(150)
    assert parse_tm(data) is None


def test_parse_tm_too_short() -> None:
    """parse_tm: 長さ不足で None."""
    data = b"TM" + b"1" + b"20240101" + _pad(50)
    assert parse_tm(data) is None


def test_parse_tm_multiple_entries() -> None:
    """parse_tm: 複数の馬番エントリが取れる."""
    data = bytearray(150)
    data[0:2] = b"TM"
    data[2:3] = b"1"
    data[3:11] = b"20240101"
    data[11:27] = b"2024050101010112"
    data[27:31] = b"1430"
    # 馬番01
    data[31:33] = b"01"
    data[33:37] = b"0850"
    # 馬番02 (offset 31+6=37)
    data[37:39] = b"02"
    data[39:43] = b"0720"
    result = parse_tm(bytes(data))
    assert result is not None
    entries = result.get("entries") or []
    assert len(entries) >= 2
    assert entries[0]["horse_number"] == 1
    assert entries[1]["horse_number"] == 2


def test_parse_dm_short_with_dm_header_returns_none() -> None:
    """parse_dm: 11バイト以上303未満で DM ヘッダのとき警告分岐を通り None."""
    data = bytearray(200)
    data[0:2] = b"DM"
    data[2:3] = b"1"
    data[3:11] = b"20240101"
    data[11:27] = b"2024050101010112"
    assert 11 <= len(data) < 303
    result = parse_dm(bytes(data))
    assert result is None


def test_parse_dm_entry_skip_when_all_empty() -> None:
    """parse_dm: dm_time / dm_error_plus / dm_error_minus が全て空のエントリはスキップ."""
    data = bytearray(310)
    data[0:2] = b"DM"
    data[2:3] = b"1"
    data[3:11] = b"20240101"
    data[11:27] = b"2024050101010112"
    data[27:31] = b"1430"
    data[31:33] = b"01"
    data[33:38] = b"     "
    data[38:42] = b"    "
    data[42:46] = b"    "
    result = parse_dm(bytes(data))
    assert result is not None
    entries = result.get("entries") or []
    assert len(entries) == 0


def test_parse_tm_short_with_tm_header_returns_none() -> None:
    """parse_tm: 11バイト以上141未満で TM ヘッダのとき警告分岐を通り None."""
    data = bytearray(100)
    data[0:2] = b"TM"
    data[2:3] = b"1"
    data[3:11] = b"20240101"
    data[11:27] = b"2024050101010112"
    assert 11 <= len(data) < 141
    result = parse_tm(bytes(data))
    assert result is None


def test_parse_tm_entry_skip_when_score_empty() -> None:
    """parse_tm: tm_score が空のエントリはスキップされる."""
    data = bytearray(150)
    data[0:2] = b"TM"
    data[2:3] = b"1"
    data[3:11] = b"20240101"
    data[11:27] = b"2024050101010112"
    data[27:31] = b"1430"
    data[31:33] = b"01"
    data[33:37] = b"    "
    result = parse_tm(bytes(data))
    assert result is not None
    entries = result.get("entries") or []
    assert len(entries) == 0


# === parse_record ルーティングテスト ===


def test_parse_record_routes_o3() -> None:
    """parse_record: O3 レコードが正しくルーティングされる."""
    data = bytearray(2700)
    data[0:2] = b"O3"
    data[2:3] = b"1"
    data[3:11] = b"20240101"
    data[11:27] = b"2024050101010112"
    result = parse_record(bytes(data))
    assert result is not None
    assert result.get("record_spec") == "O3"


def test_parse_record_routes_o4() -> None:
    """parse_record: O4 レコードが正しくルーティングされる."""
    data = bytearray(4100)
    data[0:2] = b"O4"
    data[2:3] = b"1"
    data[3:11] = b"20240101"
    data[11:27] = b"2024050101010112"
    result = parse_record(bytes(data))
    assert result is not None
    assert result.get("record_spec") == "O4"


def test_parse_record_routes_o5() -> None:
    """parse_record: O5 レコードが正しくルーティングされる."""
    data = bytearray(12400)
    data[0:2] = b"O5"
    data[2:3] = b"1"
    data[3:11] = b"20240101"
    data[11:27] = b"2024050101010112"
    result = parse_record(bytes(data))
    assert result is not None
    assert result.get("record_spec") == "O5"


def test_parse_record_routes_o6() -> None:
    """parse_record: O6 レコードが正しくルーティングされる."""
    data = bytearray(83300)
    data[0:2] = b"O6"
    data[2:3] = b"1"
    data[3:11] = b"20240101"
    data[11:27] = b"2024050105010112"
    result = parse_record(bytes(data))
    assert result is not None
    assert result.get("record_spec") == "O6"


def test_parse_record_routes_dm() -> None:
    """parse_record: DM レコードが正しくルーティングされる."""
    data = bytearray(310)
    data[0:2] = b"DM"
    data[2:3] = b"1"
    data[3:11] = b"20240101"
    data[11:27] = b"2024050101010112"
    data[27:31] = b"1430"
    data[31:33] = b"01"
    data[33:38] = b"12345"
    data[38:42] = b"0100"
    data[42:46] = b"0050"
    result = parse_record(bytes(data))
    assert result is not None
    assert result.get("record_spec") == "DM"


def test_parse_record_routes_tm() -> None:
    """parse_record: TM レコードが正しくルーティングされる."""
    data = bytearray(150)
    data[0:2] = b"TM"
    data[2:3] = b"1"
    data[3:11] = b"20240101"
    data[11:27] = b"2024050101010112"
    data[27:31] = b"1430"
    data[31:33] = b"01"
    data[33:37] = b"0850"
    result = parse_record(bytes(data))
    assert result is not None
    assert result.get("record_spec") == "TM"


# --- parsers._common: extract_string, extract_bytes, YMD, HMS, RECORD_ID, RACE_ID, ユーティリティ ---


def test_common_extract_string_normal() -> None:
    """extract_string: 正常に Shift-JIS で抽出し、末尾の NULL/空白をトリムする."""
    from jvstable.parsers._common import extract_string

    data = _sjis("2024    ").ljust(20) + _sjis("01")
    assert extract_string(data, 0, 8) == "2024"
    assert extract_string(data, 20, 2) == "01"


def test_common_extract_string_short_data() -> None:
    """extract_string: 長さ不足のとき空文字を返す."""
    from jvstable.parsers._common import extract_string

    assert extract_string(b"ab", 0, 5) == ""


def test_common_extract_bytes() -> None:
    """extract_bytes: 指定範囲のバイトを返す."""
    from jvstable.parsers._common import extract_bytes

    data = b"abcdefghij"
    assert extract_bytes(data, 2, 3) == b"cde"
    assert extract_bytes(data, 0, 10) == data
    assert extract_bytes(data, 9, 5) == b""


def test_common_ymd_from_bytes() -> None:
    """YMD.from_bytes: 年月日を抽出する."""
    from jvstable.parsers._common import YMD

    data = b"20240115"
    ymd = YMD.from_bytes(data, 0)
    assert ymd.year == "2024" and ymd.month == "01" and ymd.day == "15"


def test_common_hms_from_bytes() -> None:
    """HMS.from_bytes: 時分秒を抽出する."""
    from jvstable.parsers._common import HMS

    data = b"143052"
    hms = HMS.from_bytes(data, 0)
    assert hms.hour == "14" and hms.minute == "30" and hms.second == "52"


def test_common_record_id_from_bytes() -> None:
    """RECORD_ID.from_bytes: レコードヘッダを抽出する."""
    from jvstable.parsers._common import RECORD_ID

    data = b"RA" + b"1" + b"20240101"
    rec = RECORD_ID.from_bytes(data, 0)
    assert rec.record_spec == "RA" and rec.record_type == "1"
    assert rec.make_date is not None
    assert (
        rec.make_date.year == "2024"
        and rec.make_date.month == "01"
        and rec.make_date.day == "01"
    )


def test_common_race_id_from_bytes() -> None:
    """RACE_ID.from_bytes: レース識別情報を抽出する."""
    from jvstable.parsers._common import RACE_ID

    data = b"2025012905010211"
    rid = RACE_ID.from_bytes(data, 0)
    assert rid.year == "2025" and rid.month_day == "0129"
    assert (
        rid.jyo_cd == "05"
        and rid.kaiji == "01"
        and rid.nichiji == "02"
        and rid.race_num == "11"
    )


def test_common_parse_record_header_short() -> None:
    """parse_record_header: 11バイト未満で None."""
    from jvstable.parsers._common import parse_record_header

    assert parse_record_header(b"RA1") is None


def test_common_parse_record_header_ok() -> None:
    """parse_record_header: 11バイト以上で RECORD_ID を返す."""
    from jvstable.parsers._common import parse_record_header

    data = b"SE" + b"1" + b"20240101" + b"xx"
    rec = parse_record_header(data)
    assert rec is not None
    assert rec.record_spec == "SE"


def test_common_ymd_to_date() -> None:
    """ymd_to_date: yyyymmdd を YYYY-MM-DD に変換する."""
    from jvstable.parsers._common import ymd_to_date

    assert ymd_to_date("20240115") == "2024-01-15"
    assert ymd_to_date("") is None
    assert ymd_to_date("20241301") is None  # 月不正
    assert ymd_to_date("20240132") is None  # 日不正


def test_common_race_id_from_data() -> None:
    """race_id_from_data: 16バイトから race_id 文字列を返す."""
    from jvstable.parsers._common import race_id_from_data

    data = b"2025" + b"0129" + b"05" + b"01" + b"02" + b"11"
    assert race_id_from_data(data, 0) == "202505010211"
    assert race_id_from_data(b"12", 0) is None


def test_common_race_date_from_data() -> None:
    """race_date_from_data: RACE_ID 先頭8バイトから日付を返す."""
    from jvstable.parsers._common import race_date_from_data

    data = b"20250129" + b"05010211"
    assert race_date_from_data(data, 0) == "2025-01-29"
    assert race_date_from_data(b"20", 0) is None


def test_common_race_date_from_record_data() -> None:
    """race_date_from_record_data: RA/SE レコードから日付を返す."""
    from jvstable.parsers._common import race_date_from_record_data

    data = (
        b"RA" + b"1" + b"20240101" + b"20240115" + b"05010211"
    )  # 日付は offset 11 から 8 バイト
    assert race_date_from_record_data(data) == "2024-01-15"
    assert race_date_from_record_data(b"DM1") is None
    assert race_date_from_record_data(b"RA") is None


def test_common_odds_jv_to_float() -> None:
    """odds_jv_to_float: JV 10倍値文字列を倍率に変換する."""
    from jvstable.parsers._common import odds_jv_to_float

    assert odds_jv_to_float("135") == 13.5
    assert odds_jv_to_float("0") == 0.0
    assert odds_jv_to_float(None) is None
    assert odds_jv_to_float("  ") is None
    assert odds_jv_to_float("-1") is None


def test_common_parse_int() -> None:
    """parse_int: 文字列を int に変換する."""
    from jvstable.parsers._common import parse_int

    assert parse_int("42") == 42
    assert parse_int("  99  ") == 99
    assert parse_int(None) is None
    assert parse_int("") is None
    assert parse_int("abc") is None


def test_common_chakukaisu3_from_bytes() -> None:
    """chakukaisu3_from_bytes: 18バイトから6要素のリストを返す."""
    from jvstable.parsers._common import chakukaisu3_from_bytes

    data = b"001" + b"002" + b"003" + b"004" + b"005" + b"010"
    assert chakukaisu3_from_bytes(data, 0) == [1, 2, 3, 4, 5, 10]
    assert chakukaisu3_from_bytes(b"12", 0) == [0, 0, 0, 0, 0, 0]


def test_common_chakukaisu6_from_bytes() -> None:
    """chakukaisu6_from_bytes: 36バイトから6要素のリストを返す."""
    from jvstable.parsers._common import chakukaisu6_from_bytes

    data = b"000001" + b"000002" + b"000003" + b"000004" + b"000005" + b"000100"
    assert chakukaisu6_from_bytes(data, 0) == [1, 2, 3, 4, 5, 100]
    assert chakukaisu6_from_bytes(b"12", 0) == [0, 0, 0, 0, 0, 0]
