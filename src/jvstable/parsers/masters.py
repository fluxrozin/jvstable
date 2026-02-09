"""マスタ系パーサー（UM, KS, CH, BN, BR）.

競走馬（UM）、騎手（KS）、調教師（CH）、馬主（BN）、生産者（BR）マスタのパーサーを提供する。
"""

from typing import Any, Optional

from jvstable.parsers._common import (
    RECORD_ID,
    YMD,
    chakukaisu3_from_bytes,
    chakukaisu6_from_bytes,
    extract_string,
    parse_int,
    race_id_from_data,
    ymd_to_date,
)

__all__ = [
    "parse_um",
    "parse_ks",
    "parse_ch",
    "parse_bn",
    "parse_br",
]


def _make_date_to_iso(ymd: Optional[YMD]) -> Optional[str]:
    """YMD構造体をISO日付文字列（YYYY-MM-DD）に変換."""
    if ymd is None:
        return None
    if not ymd.year or not ymd.month or not ymd.day:
        return None
    try:
        y = int(ymd.year)
        m = int(ymd.month)
        d = int(ymd.day)
        if m < 1 or m > 12 or d < 1 or d > 31:
            return None
        return f"{y:04d}-{m:02d}-{d:02d}"
    except (ValueError, TypeError):
        return None


def _parse_sei_ruikei_info(chunk: bytes) -> dict[str, Any]:
    """SEI_RUIKEI_INFO（60バイト）をパースする.

    JVData_Struct.cs: SetYear(1,4), HonSyokinTotal(5,10), FukaSyokin(15,10),
    ChakuKaisu(25+6*i,6) x6。0-based: 0-4, 4-14, 14-24, 24-60.
    キーは英語。着回数→本賞金→付加賞金の順。
    """
    if len(chunk) < 60:
        return {}
    return {
        "set_year": extract_string(chunk, 0, 4).strip() or None,
        "finish_count": [
            extract_string(chunk, 24 + 6 * i, 6).strip() or None for i in range(6)
        ],
        "main_prize_total": extract_string(chunk, 4, 10).strip() or None,
        "additional_prize_total": extract_string(chunk, 14, 10).strip() or None,
    }


def parse_um(data: bytes, *, use_old_format: bool = False) -> Optional[dict[str, Any]]:
    """競走馬マスタ（UM）をパースし、horses 用辞書を返す.

    JVData_Specifications_format.csv １３．競走馬マスタ、JVData_Struct.cs に準拠。
    DIFN（8バイト生産者コード）のみ対応。DIFF の UM レコードは旧フォーマットのため
    read_loop でスキップし、DIFN で処理する。

    Args:
        data: バイト配列（Shift-JIS）
        use_old_format: 非推奨。DIFF の UM は read_loop でスキップされるため使用されない。

    Returns:
        horses テーブル用キー名の辞書。失敗時は None。
    """
    if len(data) < 12:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "UM":
        return None
    # DIFF/DIFN 共通: 1609バイト（8バイト生産者コード）。use_old_format=True は非推奨。
    min_len = 1604 if use_old_format else 1607
    if len(data) < min_len:
        return None
    try:
        horse_cd = extract_string(data, 11, 10)
        if not horse_cd or not horse_cd.strip().isdigit():
            return None
        del_kubun = extract_string(data, 21, 1).strip()
        reg_ymd = extract_string(data, 22, 8)
        del_ymd = extract_string(data, 30, 8)
        birth_ymd = extract_string(data, 38, 8)
        birth_date = ymd_to_date(birth_ymd) if birth_ymd else None
        registration_date = ymd_to_date(reg_ymd) if reg_ymd else None
        deletion_date = ymd_to_date(del_ymd) if del_ymd else None
        horse_name = extract_string(data, 46, 36)
        horse_name_kana = extract_string(data, 82, 36)
        horse_name_eng = extract_string(data, 118, 60)
        jra_facility_flag = extract_string(data, 178, 1).strip() or None
        horse_symbol_cd = extract_string(data, 198, 2)
        horse_sex_cd = extract_string(data, 200, 1)
        breed_cd = extract_string(data, 201, 1)
        coat_color_cd = extract_string(data, 202, 2)

        def pedigree(i: int) -> tuple[str, str]:
            base = 204 + i * 46
            if base + 46 > len(data):
                return ("", "")
            num = extract_string(data, base, 10)
            name = extract_string(data, base + 10, 36)
            return (num.strip(), name)

        sire_cd, sire_name = pedigree(0)
        dam_cd, dam_name = pedigree(1)
        sire_sire_cd, sire_sire_name = pedigree(2)
        sire_dam_cd, sire_dam_name = pedigree(3)
        dam_sire_cd, dam_sire_name = pedigree(4)
        dam_dam_cd, dam_dam_name = pedigree(5)
        sire_sire_sire_cd, sire_sire_sire_name = pedigree(6)
        sire_sire_dam_cd, sire_sire_dam_name = pedigree(7)
        sire_dam_sire_cd, sire_dam_sire_name = pedigree(8)
        sire_dam_dam_cd, sire_dam_dam_name = pedigree(9)
        dam_sire_sire_cd, dam_sire_sire_name = pedigree(10)
        dam_sire_dam_cd, dam_sire_dam_name = pedigree(11)
        dam_dam_sire_cd, dam_dam_sire_name = pedigree(12)
        dam_dam_dam_cd, dam_dam_dam_name = pedigree(13)
        region_cd = extract_string(data, 848, 1)
        trainer_cd = extract_string(data, 849, 5).strip() or None
        trainer_short_name = extract_string(data, 854, 8).strip() or None
        invitation_area = extract_string(data, 862, 20).strip() or None
        breeder_cd_len = 5 if use_old_format else 8
        breeder_cd_raw = extract_string(data, 882, breeder_cd_len)
        breeder_cd = breeder_cd_raw.strip() if breeder_cd_raw else ""
        # 生産者コードは DIFF/DIFN ともに 8 バイト（JVData_Struct.cs 準拠）。
        # use_old_format=True（5バイト）は非推奨。差分 d で後続オフセットを補正する。
        d = breeder_cd_len - 8  # old: -3, new: 0
        breeder_name = extract_string(data, 890 + d, 72).strip() or None
        birthplace_name = extract_string(data, 962 + d, 20)
        owner_cd = extract_string(data, 982 + d, 6).strip() or None
        owner_name = extract_string(data, 988 + d, 64).strip() or None
        total_flat_prize = parse_int(extract_string(data, 1052 + d, 9))
        total_steeple_prize = parse_int(extract_string(data, 1061 + d, 9))
        total_flat_added_prize = parse_int(extract_string(data, 1070 + d, 9))
        total_steeple_added_prize = parse_int(extract_string(data, 1079 + d, 9))
        total_flat_obtained_prize = parse_int(extract_string(data, 1088 + d, 9))
        total_steeple_obtained_prize = parse_int(extract_string(data, 1097 + d, 9))
        chaku_sogo = chakukaisu3_from_bytes(data, 1106 + d)
        chaku_chuo = chakukaisu3_from_bytes(data, 1124 + d)
        chaku_kaisu_ba = [
            chakukaisu3_from_bytes(data, 1142 + d + i * 18) for i in range(7)
        ]
        chaku_kaisu_jyotai = [
            chakukaisu3_from_bytes(data, 1268 + d + i * 18) for i in range(12)
        ]
        chaku_kaisu_kyori = [
            chakukaisu3_from_bytes(data, 1484 + d + i * 18) for i in range(6)
        ]
        kyakusitu_nige = parse_int(extract_string(data, 1592 + d, 3))
        kyakusitu_senko = parse_int(extract_string(data, 1595 + d, 3))
        kyakusitu_sashi = parse_int(extract_string(data, 1598 + d, 3))
        kyakusitu_oikomi = parse_int(extract_string(data, 1601 + d, 3))
        race_count = parse_int(extract_string(data, 1604 + d, 3))
        breeding_num = extract_string(data, 204, 10).strip() or None
        return {
            "horse_cd": horse_cd.strip(),
            "horse_name": horse_name.strip() or horse_cd,
            "horse_name_phonetic": horse_name_kana.strip() or None,
            "horse_name_eng": horse_name_eng.strip() or None,
            "birth_date": birth_date,
            "horse_sex_cd": horse_sex_cd.strip() or None,
            "breed_cd": breed_cd.strip() or None,
            "coat_color_cd": coat_color_cd.strip() or None,
            "horse_symbol_cd": horse_symbol_cd.strip() or None,
            "region_cd": region_cd.strip() or None,
            "breeder_cd": breeder_cd or None,
            "breeder_name": breeder_name,
            "breeding_num": breeding_num or None,
            "birthplace_name": birthplace_name.strip() or None,
            "deletion_type": del_kubun if del_kubun else None,
            "data_division": header.record_type.strip() or None,
            "registration_date": registration_date,
            "deletion_date": deletion_date,
            "jra_facility_flag": jra_facility_flag,
            "trainer_cd": trainer_cd,
            "trainer_short_name": trainer_short_name,
            "invitation_area": invitation_area,
            "owner_cd": owner_cd,
            "owner_name": owner_name,
            "total_flat_prize": total_flat_prize,
            "total_steeple_prize": total_steeple_prize,
            "total_flat_added_prize": total_flat_added_prize,
            "total_steeple_added_prize": total_steeple_added_prize,
            "total_flat_obtained_prize": total_flat_obtained_prize,
            "total_steeple_obtained_prize": total_steeple_obtained_prize,
            "finish_total": chaku_sogo,
            "finish_jra": chaku_chuo,
            "finish_count_by_track": chaku_kaisu_ba,
            "finish_count_by_condition": chaku_kaisu_jyotai,
            "finish_count_by_distance": chaku_kaisu_kyori,
            "running_style_front_count": kyakusitu_nige,
            "running_style_stalker_count": kyakusitu_senko,
            "running_style_closer_count": kyakusitu_sashi,
            "running_style_finisher_count": kyakusitu_oikomi,
            "race_count": race_count,
            "sire_cd": sire_cd or None,
            "sire_name": sire_name.strip() or None,
            "dam_cd": dam_cd or None,
            "dam_name": dam_name.strip() or None,
            "sire_sire_cd": sire_sire_cd or None,
            "sire_sire_name": sire_sire_name.strip() or None,
            "sire_dam_cd": sire_dam_cd or None,
            "sire_dam_name": sire_dam_name.strip() or None,
            "dam_sire_cd": dam_sire_cd or None,
            "dam_sire_name": dam_sire_name.strip() or None,
            "dam_dam_cd": dam_dam_cd or None,
            "dam_dam_name": dam_dam_name.strip() or None,
            "sire_sire_sire_cd": sire_sire_sire_cd or None,
            "sire_sire_sire_name": sire_sire_sire_name.strip() or None,
            "sire_sire_dam_cd": sire_sire_dam_cd or None,
            "sire_sire_dam_name": sire_sire_dam_name.strip() or None,
            "sire_dam_sire_cd": sire_dam_sire_cd or None,
            "sire_dam_sire_name": sire_dam_sire_name.strip() or None,
            "sire_dam_dam_cd": sire_dam_dam_cd or None,
            "sire_dam_dam_name": sire_dam_dam_name.strip() or None,
            "dam_sire_sire_cd": dam_sire_sire_cd or None,
            "dam_sire_sire_name": dam_sire_sire_name.strip() or None,
            "dam_sire_dam_cd": dam_sire_dam_cd or None,
            "dam_sire_dam_name": dam_sire_dam_name.strip() or None,
            "dam_dam_sire_cd": dam_dam_sire_cd or None,
            "dam_dam_sire_name": dam_dam_sire_name.strip() or None,
            "dam_dam_dam_cd": dam_dam_dam_cd or None,
            "dam_dam_dam_name": dam_dam_dam_name.strip() or None,
            "jv_created_date": _make_date_to_iso(header.make_date),
        }
    except Exception:
        return None


def parse_ks(data: bytes) -> Optional[dict[str, Any]]:
    """騎手マスタ（KS）をパースし、jockeys 用辞書を返す.

    JV_KS_KISYU 4173バイトフル対応。初騎乗・初勝利・最近重賞勝利・本年・前年・累計成績を含む。

    Args:
        data: バイト配列（Shift-JIS）

    Returns:
        jockeys テーブル用キー名の辞書。失敗時は None。
    """
    if len(data) < 12:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "KS":
        return None
    if len(data) < 4172:
        return None
    try:
        jockey_cd = extract_string(data, 11, 5)
        if not jockey_cd.strip():
            return None
        del_kubun = extract_string(data, 16, 1).strip()
        issue_ymd = extract_string(data, 17, 8)
        deletion_ymd = extract_string(data, 25, 8)
        birth_ymd = extract_string(data, 33, 8)

        def _hatu_ki_jyo(i: int) -> dict[str, Any]:
            base = 264 + i * 67
            if base + 67 > len(data):
                return {}
            return {
                "race_id": race_id_from_data(data, base),
                "starter_count": extract_string(data, base + 16, 2).strip() or None,
                "horse_cd": extract_string(data, base + 18, 10).strip() or None,
                "horse_name": extract_string(data, base + 28, 36).strip() or None,
                "final_position": extract_string(data, base + 64, 2).strip() or None,
                "abnormal_cd": extract_string(data, base + 66, 1).strip() or None,
            }

        def _hatu_syori(i: int) -> dict[str, Any]:
            base = 398 + i * 64
            if base + 64 > len(data):
                return {}
            return {
                "race_id": race_id_from_data(data, base),
                "starter_count": extract_string(data, base + 16, 2).strip() or None,
                "horse_cd": extract_string(data, base + 18, 10).strip() or None,
                "horse_name": extract_string(data, base + 28, 36).strip() or None,
            }

        def _saikin_jyusyo(i: int) -> dict[str, Any]:
            base = 526 + i * 163
            if base + 163 > len(data):
                return {}
            return {
                "race_id": race_id_from_data(data, base),
                "race_name": extract_string(data, base + 16, 60).strip() or None,
                "race_name_short_10": extract_string(data, base + 76, 20).strip()
                or None,
                "race_name_short_6": extract_string(data, base + 96, 12).strip()
                or None,
                "race_name_short_3": extract_string(data, base + 108, 6).strip()
                or None,
                "grade_cd": extract_string(data, base + 114, 1).strip() or None,
                "starter_count": extract_string(data, base + 115, 2).strip() or None,
                "horse_cd": extract_string(data, base + 117, 10).strip() or None,
                "horse_name": extract_string(data, base + 127, 36).strip() or None,
            }

        def _hon_zen_ruikei(i: int) -> dict[str, Any]:
            base = 1015 + i * 1052
            if base + 1052 > len(data):
                return {}
            return {
                "set_year": extract_string(data, base, 4).strip() or None,
                "total_flat_prize": parse_int(extract_string(data, base + 4, 10)),
                "total_steeple_prize": parse_int(extract_string(data, base + 14, 10)),
                "total_flat_added_prize": parse_int(
                    extract_string(data, base + 24, 10)
                ),
                "total_steeple_added_prize": parse_int(
                    extract_string(data, base + 34, 10)
                ),
                "chaku_kaisu_heichi": chakukaisu6_from_bytes(data, base + 44),
                "chaku_kaisu_syogai": chakukaisu6_from_bytes(data, base + 80),
                "chaku_kaisu_jyo": [
                    chakukaisu6_from_bytes(data, base + 116 + j * 36) for j in range(20)
                ],
                "chaku_kaisu_kyori": [
                    chakukaisu6_from_bytes(data, base + 836 + k * 36) for k in range(6)
                ],
            }

        hatu_ki_jyo = [_hatu_ki_jyo(i) for i in range(2)]
        hatu_syori = [_hatu_syori(i) for i in range(2)]
        saikin_jyusyo = [_saikin_jyusyo(i) for i in range(3)]
        hon_ruikei = _hon_zen_ruikei(0)
        zen_ruikei = _hon_zen_ruikei(1)
        ruikei = _hon_zen_ruikei(2)

        return {
            "jockey_cd": jockey_cd.strip(),
            "jockey_name": extract_string(data, 41, 34).strip() or jockey_cd,
            "jockey_name_phonetic": extract_string(data, 109, 30).strip() or None,
            "jockey_short_name": extract_string(data, 139, 8).strip() or None,
            "jockey_name_eng": extract_string(data, 147, 80).strip() or None,
            "birth_date": ymd_to_date(birth_ymd) if birth_ymd else None,
            "gender_cd": extract_string(data, 227, 1).strip() or None,
            "license_cd": extract_string(data, 228, 1).strip() or None,
            "apprentice_cd": extract_string(data, 229, 1).strip() or None,
            "region_cd": extract_string(data, 230, 1).strip() or None,
            "invitation_area": extract_string(data, 231, 20).strip() or None,
            "trainer_cd": extract_string(data, 251, 5).strip() or None,
            "trainer_short_name": extract_string(data, 256, 8).strip() or None,
            "issue_date": ymd_to_date(issue_ymd) if issue_ymd else None,
            "deletion_date": ymd_to_date(deletion_ymd) if deletion_ymd else None,
            "deletion_type": del_kubun if del_kubun else None,
            "data_division": header.record_type.strip() or None,
            "license_history": hatu_ki_jyo,
            "race_debut_history": hatu_syori,
            "recent_results": saikin_jyusyo,
            "current_season_record": hon_ruikei,
            "prior_season_record": zen_ruikei,
            "career_record": ruikei,
            "jv_created_date": _make_date_to_iso(header.make_date),
        }
    except Exception:
        return None


def parse_ch(data: bytes) -> Optional[dict[str, Any]]:
    """調教師マスタ（CH）をパースし、trainers 用辞書を返す.

    JV_CH_CHOKYOSI 3862バイトフル対応。最近重賞勝利・本年・前年・累計成績を含む。

    Args:
        data: バイト配列（Shift-JIS）

    Returns:
        trainers テーブル用キー名の辞書。失敗時は None。
    """
    if len(data) < 12:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "CH":
        return None
    if len(data) < 3862:
        return None
    try:
        trainer_cd = extract_string(data, 11, 5)
        if not trainer_cd.strip():
            return None
        del_kubun = extract_string(data, 16, 1).strip()
        issue_ymd = extract_string(data, 17, 8)
        deletion_ymd = extract_string(data, 25, 8)
        birth_ymd = extract_string(data, 33, 8)
        gender_cd = extract_string(data, 193, 1).strip() or None
        region_cd = extract_string(data, 194, 1).strip() or None
        invitation_area = extract_string(data, 195, 20).strip() or None

        def _saikin_jyusyo_ch(i: int) -> dict[str, Any]:
            base = 215 + i * 163
            if base + 163 > len(data):
                return {}
            return {
                "race_id": race_id_from_data(data, base),
                "race_name": extract_string(data, base + 16, 60).strip() or None,
                "race_name_short_10": extract_string(data, base + 76, 20).strip()
                or None,
                "race_name_short_6": extract_string(data, base + 96, 12).strip()
                or None,
                "race_name_short_3": extract_string(data, base + 108, 6).strip()
                or None,
                "grade_cd": extract_string(data, base + 114, 1).strip() or None,
                "starter_count": extract_string(data, base + 115, 2).strip() or None,
                "horse_cd": extract_string(data, base + 117, 10).strip() or None,
                "horse_name": extract_string(data, base + 127, 36).strip() or None,
            }

        def _hon_zen_ruikei_ch(i: int) -> dict[str, Any]:
            base = 704 + i * 1052
            if base + 1052 > len(data):
                return {}
            return {
                "set_year": extract_string(data, base, 4).strip() or None,
                "total_flat_prize": parse_int(extract_string(data, base + 4, 10)),
                "total_steeple_prize": parse_int(extract_string(data, base + 14, 10)),
                "total_flat_added_prize": parse_int(
                    extract_string(data, base + 24, 10)
                ),
                "total_steeple_added_prize": parse_int(
                    extract_string(data, base + 34, 10)
                ),
                "chaku_kaisu_heichi": chakukaisu6_from_bytes(data, base + 44),
                "chaku_kaisu_syogai": chakukaisu6_from_bytes(data, base + 80),
                "chaku_kaisu_jyo": [
                    chakukaisu6_from_bytes(data, base + 116 + j * 36) for j in range(20)
                ],
                "chaku_kaisu_kyori": [
                    chakukaisu6_from_bytes(data, base + 836 + k * 36) for k in range(6)
                ],
            }

        saikin_jyusyo = [_saikin_jyusyo_ch(i) for i in range(3)]
        hon_ruikei = _hon_zen_ruikei_ch(0)
        zen_ruikei = _hon_zen_ruikei_ch(1)
        ruikei = _hon_zen_ruikei_ch(2)

        return {
            "trainer_cd": trainer_cd.strip(),
            "trainer_name": extract_string(data, 41, 34).strip() or trainer_cd,
            "trainer_name_phonetic": extract_string(data, 75, 30).strip() or None,
            "trainer_short_name": extract_string(data, 105, 8).strip() or None,
            "trainer_name_eng": extract_string(data, 113, 80).strip() or None,
            "birth_date": ymd_to_date(birth_ymd) if birth_ymd else None,
            "gender_cd": gender_cd,
            "region_cd": region_cd,
            "invitation_area": invitation_area,
            "issue_date": ymd_to_date(issue_ymd) if issue_ymd else None,
            "deletion_date": ymd_to_date(deletion_ymd) if deletion_ymd else None,
            "deletion_type": del_kubun if del_kubun else None,
            "data_division": header.record_type.strip() or None,
            "recent_results": saikin_jyusyo,
            "current_season_record": hon_ruikei,
            "prior_season_record": zen_ruikei,
            "career_record": ruikei,
            "jv_created_date": _make_date_to_iso(header.make_date),
        }
    except Exception:
        return None


def parse_bn(data: bytes) -> Optional[dict[str, Any]]:
    """馬主マスタ（BN）をパースし、owners 用辞書を返す.

    JV_BN_BANUSI 構造体に準拠（477バイト）。

    Args:
        data: バイト配列（Shift-JIS）

    Returns:
        owners テーブル用キー名の辞書。失敗時は None。
    """
    if len(data) < 82:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "BN":
        return None
    try:
        owner_cd = extract_string(data, 11, 6).strip()
        if not owner_cd:
            return None
        owner_name_co = extract_string(data, 17, 64).strip() if len(data) >= 81 else ""
        owner_name = extract_string(data, 81, 64).strip() or owner_cd
        owner_name_kana = (
            extract_string(data, 145, 50).strip() if len(data) >= 195 else ""
        )
        owner_name_eng = (
            extract_string(data, 195, 100).strip() if len(data) >= 295 else ""
        )
        racing_colors = (
            extract_string(data, 295, 60).strip() if len(data) >= 355 else ""
        )
        hon_ruikei_obj: dict[str, Any] | None = None
        ruikei_obj: dict[str, Any] | None = None
        if len(data) >= 476:
            for i in range(2):
                off = 355 + 60 * i
                chunk = data[off : off + 60]
                parsed = _parse_sei_ruikei_info(chunk)
                if i == 0:
                    hon_ruikei_obj = parsed if parsed else None
                else:
                    ruikei_obj = parsed if parsed else None
        out: dict[str, Any] = {
            "owner_cd": owner_cd,
            "owner_name": owner_name,
            "owner_name_co": owner_name_co or None,
            "owner_name_phonetic": owner_name_kana or None,
            "owner_name_eng": owner_name_eng or None,
            "racing_colors": racing_colors or None,
        }
        if hon_ruikei_obj is not None:
            out["current_season_record"] = hon_ruikei_obj
        if ruikei_obj is not None:
            out["career_record"] = ruikei_obj
        out["jv_created_date"] = _make_date_to_iso(header.make_date)
        return out
    except Exception:
        return None


def parse_br(data: bytes, *, use_old_format: bool = False) -> Optional[dict[str, Any]]:
    """生産者マスタ（BR）をパースし、breeders 用辞書を返す.

    JV_BR_BREEDER 構造体に準拠（545バイト）。
    DIFN（8バイト生産者コード）のみ対応。DIFF の BR レコードは旧フォーマットのため
    read_loop でスキップし、DIFN で処理する。

    Args:
        data: バイト配列（Shift-JIS）
        use_old_format: 非推奨。DIFF の BR は read_loop でスキップされるため使用されない。

    Returns:
        breeders テーブル用キー名の辞書。失敗時は None。
    """
    if len(data) < 92:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "BR":
        return None
    try:
        breeder_cd_len = 5 if use_old_format else 8
        breeder_cd_raw = extract_string(data, 11, breeder_cd_len)
        breeder_cd = breeder_cd_raw.strip() if breeder_cd_raw else ""
        if not breeder_cd:
            return None
        # 生産者コードは DIFF/DIFN ともに 8 バイト（JVData_Struct.cs 準拠）。
        # use_old_format=True（5バイト）は非推奨。差分 d で後続オフセットを補正する。
        d = breeder_cd_len - 8  # old: -3, new: 0
        breeder_name_co = (
            extract_string(data, 19 + d, 72).strip() if len(data) >= 91 + d else ""
        )
        breeder_name = extract_string(data, 91 + d, 72).strip() or breeder_cd
        breeder_name_kana = (
            extract_string(data, 163 + d, 72).strip() if len(data) >= 235 + d else ""
        )
        breeder_name_eng = (
            extract_string(data, 235 + d, 168).strip() if len(data) >= 403 + d else ""
        )
        address = (
            extract_string(data, 403 + d, 20).strip() if len(data) >= 423 + d else ""
        )
        hon_ruikei_obj: dict[str, Any] | None = None
        ruikei_obj: dict[str, Any] | None = None
        if len(data) >= 544 + d:
            for i in range(2):
                off = 423 + d + 60 * i
                chunk = data[off : off + 60]
                parsed = _parse_sei_ruikei_info(chunk)
                if i == 0:
                    hon_ruikei_obj = parsed if parsed else None
                else:
                    ruikei_obj = parsed if parsed else None

        out: dict[str, Any] = {
            "breeder_cd": breeder_cd,
            "breeder_name": breeder_name,
            "breeder_name_co": breeder_name_co or None,
            "breeder_name_phonetic": breeder_name_kana or None,
            "breeder_name_eng": breeder_name_eng or None,
            "address": address or None,
        }
        if hon_ruikei_obj is not None:
            out["current_season_record"] = hon_ruikei_obj
        if ruikei_obj is not None:
            out["career_record"] = ruikei_obj
        out["jv_created_date"] = _make_date_to_iso(header.make_date)
        return out
    except Exception:
        return None
