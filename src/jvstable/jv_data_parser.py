"""JV-Data構造体パーサーモジュール.

全パース処理は docs/database/materials/JVData_Struct.cs の構造体定義に基づく。
C# の MidB2B/MidB2S は開始位置が 1-based（bSt - 1 で 0-based に変換）のため、
配列・フィールドの開始オフセットは「C# の position - 1」を 0-based として使用する。
"""

from dataclasses import dataclass
from typing import Any, List, Literal, Optional


@dataclass
class YMD:
    """年月日構造体."""

    year: str = ""
    month: str = ""
    day: str = ""

    @classmethod
    def from_bytes(cls, data: bytes, offset: int = 0) -> "YMD":
        """
        バイト配列から年月日を抽出.

        Args:
            data: バイト配列（Shift-JISエンコーディング）
            offset: オフセット（0ベース）

        Returns:
            YMDオブジェクト
        """
        year = _extract_string(data, offset, 4)
        month = _extract_string(data, offset + 4, 2)
        day = _extract_string(data, offset + 6, 2)
        return cls(year=year, month=month, day=day)


@dataclass
class HMS:
    """時分秒構造体."""

    hour: str = ""
    minute: str = ""
    second: str = ""

    @classmethod
    def from_bytes(cls, data: bytes, offset: int = 0) -> "HMS":
        """
        バイト配列から時分秒を抽出.

        Args:
            data: バイト配列（Shift-JISエンコーディング）
            offset: オフセット（0ベース）

        Returns:
            HMSオブジェクト
        """
        hour = _extract_string(data, offset, 2)
        minute = _extract_string(data, offset + 2, 2)
        second = _extract_string(data, offset + 4, 2)
        return cls(hour=hour, minute=minute, second=second)


@dataclass
class RECORD_ID:
    """レコードヘッダ構造体."""

    record_spec: str = ""  # レコード種別（2バイト）
    data_kubun: str = ""  # データ区分（1バイト）
    make_date: Optional[YMD] = None  # データ作成年月日（8バイト）

    @classmethod
    def from_bytes(cls, data: bytes, offset: int = 0) -> "RECORD_ID":
        """
        バイト配列からレコードヘッダを抽出.

        Args:
            data: バイト配列（Shift-JISエンコーディング）
            offset: オフセット（0ベース）

        Returns:
            RECORD_IDオブジェクト
        """
        record_spec = _extract_string(data, offset, 2)
        data_kubun = _extract_string(data, offset + 2, 1)
        make_date = YMD.from_bytes(data, offset + 3)
        return cls(record_spec=record_spec, data_kubun=data_kubun, make_date=make_date)


@dataclass
class RACE_ID:
    """レース識別情報構造体."""

    year: str = ""  # 開催年（4バイト）
    month_day: str = ""  # 開催月日（4バイト）
    jyo_cd: str = ""  # 場コード（2バイト）
    kaiji: str = ""  # 回次（2バイト）
    nichiji: str = ""  # 日次（2バイト）
    race_num: str = ""  # レース番号（2バイト）

    @classmethod
    def from_bytes(cls, data: bytes, offset: int = 0) -> "RACE_ID":
        """
        バイト配列からレース識別情報を抽出.

        Args:
            data: バイト配列（Shift-JISエンコーディング）
            offset: オフセット（0ベース）

        Returns:
            RACE_IDオブジェクト
        """
        year = _extract_string(data, offset, 4)
        month_day = _extract_string(data, offset + 4, 4)
        jyo_cd = _extract_string(data, offset + 8, 2)
        kaiji = _extract_string(data, offset + 10, 2)
        nichiji = _extract_string(data, offset + 12, 2)
        race_num = _extract_string(data, offset + 14, 2)
        return cls(
            year=year,
            month_day=month_day,
            jyo_cd=jyo_cd,
            kaiji=kaiji,
            nichiji=nichiji,
            race_num=race_num,
        )


@dataclass
class RACE_INFO:
    """レース情報構造体."""

    youbi_cd: str = ""  # 曜日コード（1バイト）
    toku_num: str = ""  # 特別登録馬番号（4バイト）
    hondai: str = ""  # レース名本題（60バイト）
    fukudai: str = ""  # レース名副題（60バイト）
    kakko: str = ""  # レース名括弧（60バイト）
    hondai_eng: str = ""  # レース名本題英字（120バイト）
    fukudai_eng: str = ""  # レース名副題英字（120バイト）
    kakko_eng: str = ""  # レース名括弧英字（120バイト）
    ryakusyo10: str = ""  # レース名略称10文字（20バイト）
    ryakusyo6: str = ""  # レース名略称6文字（12バイト）
    ryakusyo3: str = ""  # レース名略称3文字（6バイト）
    kubun: str = ""  # レース名区分（1バイト）
    nkai: str = ""  # 重賞回数（3バイト）

    @classmethod
    def from_bytes(cls, data: bytes, offset: int = 0) -> "RACE_INFO":
        """
        バイト配列からレース情報を抽出.

        Args:
            data: バイト配列（Shift-JISエンコーディング）
            offset: オフセット（0ベース）

        Returns:
            RACE_INFOオブジェクト
        """
        youbi_cd = _extract_string(data, offset, 1)
        toku_num = _extract_string(data, offset + 1, 4)
        hondai = _extract_string(data, offset + 5, 60)
        fukudai = _extract_string(data, offset + 65, 60)
        kakko = _extract_string(data, offset + 125, 60)
        hondai_eng = _extract_string(data, offset + 185, 120)
        fukudai_eng = _extract_string(data, offset + 305, 120)
        kakko_eng = _extract_string(data, offset + 425, 120)
        ryakusyo10 = _extract_string(data, offset + 545, 20)
        ryakusyo6 = _extract_string(data, offset + 565, 12)
        ryakusyo3 = _extract_string(data, offset + 577, 6)
        kubun = _extract_string(data, offset + 583, 1)
        nkai = _extract_string(data, offset + 584, 3)
        return cls(
            youbi_cd=youbi_cd,
            toku_num=toku_num,
            hondai=hondai,
            fukudai=fukudai,
            kakko=kakko,
            hondai_eng=hondai_eng,
            fukudai_eng=fukudai_eng,
            kakko_eng=kakko_eng,
            ryakusyo10=ryakusyo10,
            ryakusyo6=ryakusyo6,
            ryakusyo3=ryakusyo3,
            kubun=kubun,
            nkai=nkai,
        )


def _extract_string(data: bytes, offset: int, length: int) -> str:
    """
    バイト配列から文字列を抽出（Shift-JISエンコーディング）.

    Args:
        data: バイト配列
        offset: 開始位置（0ベース）
        length: 長さ（バイト数）

    Returns:
        抽出された文字列（空白をトリム）
    """
    if offset + length > len(data):
        return ""
    try:
        # Shift-JIS (932) でデコード
        text = data[offset : offset + length].decode("shift_jis", errors="ignore")
        # 末尾のNULL文字や空白を削除
        return text.rstrip("\x00").rstrip()
    except Exception:
        return ""


def _extract_bytes(data: bytes, offset: int, length: int) -> bytes:
    """
    バイト配列の一部を抽出.

    Args:
        data: バイト配列
        offset: 開始位置（0ベース）
        length: 長さ（バイト数）

    Returns:
        抽出されたバイト配列
    """
    if offset + length > len(data):
        return b""
    return data[offset : offset + length]


def parse_record_header(data: bytes) -> Optional[RECORD_ID]:
    """
    レコードヘッダをパース.

    Args:
        data: バイト配列（Shift-JISエンコーディング）

    Returns:
        RECORD_IDオブジェクト、パース失敗時はNone
    """
    if len(data) < 11:
        return None
    try:
        return RECORD_ID.from_bytes(data, 0)
    except Exception:
        return None


def parse_race_record(data: bytes) -> Optional[dict[str, Any]]:
    """
    レース詳細レコード（RA）をパース.

    JV_RA_RACE の JVData_Struct.cs SetDataB に合わせ、RACE_JYOKEN / TENKO_BABA / LapTime 等を取得する。
    オフセットは 1-based のため 0-based では position - 1。

    Args:
        data: バイト配列（Shift-JISエンコーディング）

    Returns:
        パースされたレース情報の辞書、パース失敗時はNone
    """
    if len(data) < 11:
        return None

    try:
        # レコードヘッダをパース
        header = RECORD_ID.from_bytes(data, 0)
        if header.record_spec != "RA":
            return None

        # レース識別情報をパース
        race_id = RACE_ID.from_bytes(data, 11)

        # レース情報をパース（オフセット27、RACE_INFO 587バイト）
        if len(data) < 27 + 587:
            return None
        race_info = RACE_INFO.from_bytes(data, 27)

        # JV_RA_RACE の追加フィールド（0-based）。最小 982+72*4=1270 で post_corner_info まで読む
        if len(data) < 985:
            return {
                "record_spec": header.record_spec,
                "data_kubun": header.data_kubun,
                "make_date": (
                    f"{header.make_date.year}-{header.make_date.month}-{header.make_date.day}"
                    if header.make_date
                    else ""
                ),
                "race_id": {
                    "year": race_id.year,
                    "month_day": race_id.month_day,
                    "jyo_cd": race_id.jyo_cd,
                    "kaiji": race_id.kaiji,
                    "nichiji": race_id.nichiji,
                    "race_num": race_id.race_num,
                },
                "race_info": {
                    "youbi_cd": race_info.youbi_cd,
                    "hondai": race_info.hondai,
                    "fukudai": race_info.fukudai,
                    "ryakusyo10": race_info.ryakusyo10,
                    "ryakusyo6": race_info.ryakusyo6,
                    "ryakusyo3": race_info.ryakusyo3,
                    "toku_num": race_info.toku_num,
                    "nkai": race_info.nkai,
                },
            }

        # 615-890: GradeCD, JyokenInfo, JyokenName, Kyori, TrackCD, CourseKubunCD, Honsyokin, HassoTime, TorokuTosu, SyussoTosu, NyusenTosu, TenkoBaba
        grade_cd = _extract_string(data, 614, 1).strip() or None
        # RACE_JYOKEN: 617-637 (0-based 616, 21 bytes) SyubetuCD 2, KigoCD 3, JyuryoCD 1, JyokenCD 3*5
        race_class_cd = _extract_string(data, 616, 2).strip() or None
        qualification_cd = _extract_string(data, 618, 3).strip() or None
        weight_class_cd = _extract_string(data, 621, 1).strip() or None
        condition_name = _extract_string(data, 637, 60).strip() or None
        kyori_s = _extract_string(data, 697, 4).strip()
        distance = _parse_int(kyori_s) if kyori_s else None
        kyori_before_s = _extract_string(data, 701, 4).strip()
        distance_before = _parse_int(kyori_before_s) if kyori_before_s else None
        track_cd = _extract_string(data, 705, 2).strip() or None
        track_cd_before = _extract_string(data, 707, 2).strip() or None
        course_type_cd = _extract_string(data, 709, 2).strip() or None
        course_type_cd_before = _extract_string(data, 711, 2).strip() or None
        start_time = _extract_string(data, 873, 4).strip() or None
        start_time_before = _extract_string(data, 877, 4).strip() or None
        entry_count = _parse_int(_extract_string(data, 881, 2))
        starter_count = _parse_int(_extract_string(data, 883, 2))
        post_finisher_count = _parse_int(_extract_string(data, 885, 2))
        weather_cd = _extract_string(data, 887, 1).strip() or None
        track_condition_cd = _extract_string(data, 888, 1).strip() or None
        track_moisture = _extract_string(data, 889, 1).strip() or None
        # LapTime 891 + 3*i (25回)
        post_lap_time_list: List[Optional[float]] = []
        for i in range(25):
            s = _extract_string(data, 890 + 3 * i, 3).strip()
            if s:
                try:
                    post_lap_time_list.append(round(int(s) / 10.0, 1))
                except ValueError:
                    post_lap_time_list.append(None)
            else:
                post_lap_time_list.append(None)
        post_lap_time = (
            post_lap_time_list
            if any(x is not None for x in post_lap_time_list)
            else None
        )
        post_first_3f_time = _extract_string(data, 969, 3).strip() or None
        post_last_3f_time = _extract_string(data, 975, 3).strip() or None
        # Honsyokin 714 + 8*i (7回)、単位百円
        post_prize_money_list: List[Optional[int]] = []
        for i in range(7):
            s = _extract_string(data, 713 + 8 * i, 8).strip()
            v = _parse_int(s)
            post_prize_money_list.append(v * 100 if v is not None and v > 0 else None)
        post_prize_money = (
            post_prize_money_list
            if any(x is not None for x in post_prize_money_list)
            else None
        )
        # graded_race_info: TokuNum(28,4) + Nkai(612,3) から生成。race_info に toku_num, nkai を追加済み
        graded_race_info = None
        if race_info.toku_num or race_info.nkai:
            graded_race_info = [race_info.toku_num.strip(), race_info.nkai.strip()]

        return {
            "record_spec": header.record_spec,
            "data_kubun": header.data_kubun,
            "make_date": (
                f"{header.make_date.year}-{header.make_date.month}-{header.make_date.day}"
                if header.make_date
                else ""
            ),
            "race_id": {
                "year": race_id.year,
                "month_day": race_id.month_day,
                "jyo_cd": race_id.jyo_cd,
                "kaiji": race_id.kaiji,
                "nichiji": race_id.nichiji,
                "race_num": race_id.race_num,
            },
            "race_info": {
                "youbi_cd": race_info.youbi_cd,
                "hondai": race_info.hondai,
                "fukudai": race_info.fukudai,
                "ryakusyo10": race_info.ryakusyo10,
                "ryakusyo6": race_info.ryakusyo6,
                "ryakusyo3": race_info.ryakusyo3,
                "toku_num": race_info.toku_num,
                "nkai": race_info.nkai,
            },
            "grade_cd": grade_cd,
            "race_class_cd": race_class_cd,
            "qualification_cd": qualification_cd,
            "weight_class_cd": weight_class_cd,
            "condition_name": condition_name,
            "distance": distance,
            "distance_before": distance_before,
            "track_cd": track_cd,
            "track_cd_before": track_cd_before,
            "course_type_cd": course_type_cd,
            "course_type_cd_before": course_type_cd_before,
            "start_time": start_time,
            "start_time_before": start_time_before,
            "entry_count": entry_count,
            "starter_count": starter_count,
            "post_finisher_count": post_finisher_count,
            "weather_cd": weather_cd,
            "track_condition_cd": track_condition_cd,
            "track_moisture": track_moisture,
            "post_lap_time": post_lap_time,
            "post_first_3f_time": post_first_3f_time,
            "post_last_3f_time": post_last_3f_time,
            "post_prize_money": post_prize_money,
            "graded_race_info": graded_race_info,
        }
    except Exception:
        return None


def _ymd_to_date(ymd_str: str) -> Optional[str]:
    """yyyymmdd 形式の文字列を YYYY-MM-DD に変換。空または不正なら None."""
    if not ymd_str or len(ymd_str) != 8:
        return None
    try:
        y, m, d = ymd_str[:4], ymd_str[4:6], ymd_str[6:8]
        if int(m) < 1 or int(m) > 12 or int(d) < 1 or int(d) > 31:
            return None
        return f"{y}-{m}-{d}"
    except (ValueError, TypeError):
        return None


def _race_id_from_data(data: bytes, offset: int = 11) -> Optional[str]:
    """data の offset から RACE_ID（16バイト）を読み、12文字の race_id を返す。"""
    if offset + 16 > len(data):
        return None
    year = _extract_string(data, offset, 4)
    month_day = _extract_string(data, offset + 4, 4)
    jyo_cd = _extract_string(data, offset + 8, 2)
    kaiji = _extract_string(data, offset + 10, 2).zfill(2)
    nichiji = _extract_string(data, offset + 12, 2).zfill(2)
    race_num = _extract_string(data, offset + 14, 2).zfill(2)
    if not all([year, month_day, jyo_cd]):
        return None
    return f"{year}{jyo_cd}{kaiji}{nichiji}{race_num}"


def _race_date_from_data(data: bytes, offset: int = 11) -> Optional[str]:
    """data の offset から RACE_ID の年月日を YYYY-MM-DD で返す。"""
    if offset + 8 > len(data):
        return None
    year = _extract_string(data, offset, 4)
    month_day = _extract_string(data, offset + 4, 4)
    return _ymd_to_date(year + month_day) if year and month_day else None


def race_date_from_record_data(data: bytes) -> Optional[str]:
    """
    レコード先頭が RA/SE の場合に race_id から日付 YYYY-MM-DD を返す.
    キャッシュのファイル単位の日付範囲算出に使用する.
    """
    if len(data) < 13:
        return None
    spec = _extract_string(data, 0, 2)
    if spec not in ("RA", "SE"):
        return None
    return _race_date_from_data(data, 11)


def _odds_jv_to_float(s: Optional[str]) -> Optional[float]:
    """JV-Data オッズ（10倍値の文字列）を倍率に変換。"""
    if s is None or not str(s).strip():
        return None
    try:
        v = float(str(s).strip())
        return round(v / 10.0, 2) if v >= 0 else None
    except (ValueError, TypeError):
        return None


def _parse_int(s: Optional[str]) -> Optional[int]:
    """文字列を int に変換。空・非数字は None。"""
    if s is None or not str(s).strip():
        return None
    try:
        return int(str(s).strip())
    except (ValueError, TypeError):
        return None


def parse_um(data: bytes, *, use_old_format: bool = False) -> Optional[dict[str, Any]]:
    """
    競走馬マスタ（UM）をパースし、horses 用辞書を返す.

    JVData_Specifications_format.csv １３．競走馬マスタ、jv_data_mapping に準拠。
    DIFF（旧フォーマット）では生産者コードが5バイト。DIFN（2023年8月以降）では8バイトに拡張。

    Args:
        data: バイト配列（Shift-JIS）
        use_old_format: True の場合、DIFF 用の旧フォーマット（生産者コード5バイト）でパースする。

    Returns:
        horses テーブル用キー名の辞書。失敗時は None。
    """
    if len(data) < 12:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "UM":
        return None
    # 最小レコード長: 血統登録番号〜産地名程度まで
    if len(data) < 990:
        return None
    try:
        # JVData_Struct.cs JV_UM_UMA に準拠（1-based → 0-based オフセット）
        horse_cd = _extract_string(data, 11, 10)  # 位置12 KettoNum
        if not horse_cd or not horse_cd.strip().isdigit():
            return None
        del_kubun = _extract_string(
            data, 21, 1
        ).strip()  # 位置22 競走馬抹消区分 0:現役 1:抹消
        birth_ymd = _extract_string(data, 38, 8)  # 位置39 BirthDate
        birth_date = _ymd_to_date(birth_ymd) if birth_ymd else None
        horse_name = _extract_string(data, 46, 36)  # 位置47 Bamei
        horse_name_kana = _extract_string(data, 82, 36)  # 位置83 BameiKana
        horse_name_eng = _extract_string(data, 118, 60)  # 位置119 BameiEng
        horse_sign_cd = _extract_string(data, 198, 2)  # 位置199 UmaKigoCD
        horse_sex_cd = _extract_string(data, 200, 1)  # 位置201 SexCD
        breed_cd = _extract_string(data, 201, 1)  # 位置202 HinsyuCD
        coat_color_cd = _extract_string(data, 202, 2)  # 位置203 KeiroCD

        # 3代血統 位置205 14*46 → 0-based 204 + i*46
        def pedigree(i: int) -> tuple[str, str]:
            base = 204 + i * 46
            if base + 46 > len(data):
                return ("", "")
            num = _extract_string(data, base, 10)
            name = _extract_string(data, base + 10, 36)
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
        belonging_cd = _extract_string(data, 848, 1)  # 位置849
        # 生産者コード: 旧フォーマット（DIFF）5バイト、新フォーマット（DIFN）8バイト。位置883。
        breeder_cd_len = 5 if use_old_format else 8
        breeder_cd_raw = _extract_string(data, 882, breeder_cd_len)
        breeder_cd = breeder_cd_raw.strip()[:5] if breeder_cd_raw else ""
        birthplace_name = _extract_string(data, 962, 20)  # 位置963
        breeding_num = (
            _extract_string(data, 204, 10).strip() or None
        )  # 位置205 父の繁殖登録番号（Ketto3Info[0].HansyokuNum）
        return {
            "horse_cd": horse_cd.strip(),
            "horse_name": horse_name.strip() or horse_cd,
            "horse_name_kana": horse_name_kana.strip() or None,
            "horse_name_eng": horse_name_eng.strip() or None,
            "birth_date": birth_date,
            "horse_sex_cd": horse_sex_cd.strip() or None,
            "breed_cd": breed_cd.strip() or None,
            "coat_color_cd": coat_color_cd.strip() or None,
            "horse_sign_cd": horse_sign_cd.strip() or None,
            "belonging_cd": belonging_cd.strip() or None,
            "breeder_cd": breeder_cd or None,
            "breeding_num": breeding_num or None,
            "birthplace_name": birthplace_name.strip() or None,
            "deletion_type": del_kubun
            if del_kubun
            else None,  # 位置22 DelKubun 0:現役 1:抹消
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
        }
    except Exception:
        return None


def parse_ks(data: bytes) -> Optional[dict[str, Any]]:
    """
    騎手マスタ（KS）をパースし、jockeys 用辞書を返す.

    Args:
        data: バイト配列（Shift-JIS）

    Returns:
        jockeys テーブル用キー名の辞書。失敗時は None。
    """
    if len(data) < 265:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "KS":
        return None
    try:
        jockey_cd = _extract_string(data, 11, 5)  # 位置12 KisyuCode
        if not jockey_cd.strip():
            return None
        # JVData_Struct.cs JV_KS_KISYU に準拠（1-based → 0-based オフセット）
        del_kubun = _extract_string(data, 16, 1).strip()  # 位置17 騎手抹消区分
        issue_ymd = _extract_string(data, 17, 8)  # 位置18 IssueDate
        deletion_ymd = _extract_string(data, 25, 8)  # 位置26 DelDate
        birth_ymd = _extract_string(data, 33, 8)  # 位置34 BirthDate
        return {
            "jockey_cd": jockey_cd.strip(),
            "jockey_name": _extract_string(data, 41, 34).strip() or jockey_cd,  # 位置42
            "jockey_name_kana": _extract_string(data, 109, 30).strip()
            or None,  # 位置110
            "jockey_short_name": _extract_string(data, 139, 8).strip()
            or None,  # 位置140
            "jockey_name_eng": _extract_string(data, 147, 80).strip()
            or None,  # 位置148
            "birth_date": _ymd_to_date(birth_ymd) if birth_ymd else None,
            "gender_cd": _extract_string(data, 227, 1).strip() or None,  # 位置228 SexCD
            "license_cd": _extract_string(data, 228, 1).strip()
            or None,  # 位置229 SikakuCD
            "apprentice_cd": _extract_string(data, 229, 1).strip()
            or None,  # 位置230 MinaraiCD
            "region_cd": _extract_string(data, 230, 1).strip()
            or None,  # 位置231 TozaiCD
            "invitation_area": _extract_string(data, 231, 20).strip()
            or None,  # 位置232 Syotai
            "trainer_cd": _extract_string(data, 251, 5).strip()
            or None,  # 位置252 ChokyosiCode
            "trainer_short_name": _extract_string(data, 256, 8).strip()
            or None,  # 位置257 ChokyosiRyakusyo
            "issue_date": _ymd_to_date(issue_ymd) if issue_ymd else None,
            "deletion_date": _ymd_to_date(deletion_ymd) if deletion_ymd else None,
            "deletion_type": del_kubun
            if del_kubun
            else None,  # 位置17 DelKubun 0:現役 1:抹消
        }
    except Exception:
        return None


def parse_ch(data: bytes) -> Optional[dict[str, Any]]:
    """
    調教師マスタ（CH）をパースし、trainers 用辞書を返す.

    Args:
        data: バイト配列（Shift-JIS）

    Returns:
        trainers テーブル用キー名の辞書。失敗時は None。
    """
    if len(data) < 216:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "CH":
        return None
    try:
        trainer_cd = _extract_string(data, 11, 5)  # 位置12 ChokyosiCode
        if not trainer_cd.strip():
            return None
        # JVData_Struct.cs JV_CH_CHOKYOSI に準拠（1-based → 0-based オフセット）
        del_kubun = _extract_string(data, 16, 1).strip()  # 位置17 調教師抹消区分
        issue_ymd = _extract_string(data, 17, 8)  # 位置18 IssueDate
        deletion_ymd = _extract_string(data, 25, 8)  # 位置26 DelDate
        birth_ymd = _extract_string(data, 33, 8)  # 位置34 BirthDate
        return {
            "trainer_cd": trainer_cd.strip(),
            "trainer_name": _extract_string(data, 41, 34).strip()
            or trainer_cd,  # 位置42 ChokyosiName
            "trainer_name_kana": _extract_string(data, 75, 30).strip()
            or None,  # 位置76 ChokyosiNameKana
            "trainer_short_name": _extract_string(data, 105, 8).strip()
            or None,  # 位置106 ChokyosiRyakusyo
            "trainer_name_eng": _extract_string(data, 113, 80).strip()
            or None,  # 位置114 ChokyosiNameEng
            "birth_date": _ymd_to_date(birth_ymd) if birth_ymd else None,
            "region_cd": _extract_string(data, 194, 1).strip()
            or None,  # 位置195 TozaiCD
            "belonging_cd": None,  # CH 仕様になし
            "issue_date": _ymd_to_date(issue_ymd) if issue_ymd else None,
            "deletion_date": _ymd_to_date(deletion_ymd) if deletion_ymd else None,
            "deletion_type": del_kubun
            if del_kubun
            else None,  # 位置17 DelKubun 0:現役 1:抹消
        }
    except Exception:
        return None


def parse_bn(data: bytes) -> Optional[dict[str, Any]]:
    """
    馬主マスタ（BN）をパースし、owners 用辞書を返す.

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
        owner_cd = _extract_string(data, 11, 6)  # 位置12
        if not owner_cd.strip():
            return None
        # 馬主名(法人格無) 位置82 64バイト → 0-based 81
        owner_name = _extract_string(data, 81, 64)
        return {
            "owner_cd": owner_cd.strip(),
            "owner_name": owner_name.strip() or owner_cd,
        }
    except Exception:
        return None


def parse_br(data: bytes, *, use_old_format: bool = False) -> Optional[dict[str, Any]]:
    """
    生産者マスタ（BR）をパースし、breeders 用辞書を返す.

    DIFF（旧フォーマット）では生産者コードが5バイト。DIFN（2023年8月以降）では8バイトに拡張。

    Args:
        data: バイト配列（Shift-JIS）
        use_old_format: True の場合、DIFF 用の旧フォーマット（生産者コード5バイト）でパースする。

    Returns:
        breeders テーブル用キー名の辞書。失敗時は None。
    """
    if len(data) < 92:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "BR":
        return None
    try:
        # 生産者コード: 旧フォーマット（DIFF）5バイト、新フォーマット（DIFN）8バイト。位置12。DBはVARCHAR(5)なので先頭5文字
        breeder_cd_len = 5 if use_old_format else 8
        breeder_cd_raw = _extract_string(data, 11, breeder_cd_len)
        breeder_cd = breeder_cd_raw.strip()[:5] if breeder_cd_raw else ""
        if not breeder_cd:
            return None
        # 生産者名(法人格無) 位置92 72バイト → 0-based 91
        breeder_name = _extract_string(data, 91, 72)
        return {
            "breeder_cd": breeder_cd,
            "breeder_name": breeder_name.strip() or breeder_cd,
        }
    except Exception:
        return None


def parse_hc(data: bytes) -> Optional[dict[str, Any]]:
    """
    坂路調教（HC / JV_HC_HANRO）をパースし、training_records 用辞書を返す.

    JVData_Struct.cs: TresenKubun(12,1), ChokyoDate(13,8), ChokyoTime(21,4),
    KettoNum(25,10), HaronTime4(35,4), LapTime4(39,3)〜LapTime1(56,3).

    Args:
        data: バイト配列（Shift-JIS）

    Returns:
        training_records 用キー名の辞書。失敗時は None。
    """
    if len(data) < 59:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "HC":
        return None
    try:
        horse_cd = _extract_string(data, 24, 10).strip()
        if not horse_cd:
            return None
        chokyo_ymd = _extract_string(data, 12, 8)
        training_date = _ymd_to_date(chokyo_ymd) if chokyo_ymd else None
        if not training_date:
            return None
        training_time = _extract_string(data, 20, 4).strip() or None
        training_center_type = _extract_string(data, 11, 1).strip() or None
        lap4 = _extract_string(data, 38, 3).strip() or None
        lap3 = _extract_string(data, 45, 3).strip() or None
        lap2 = _extract_string(data, 52, 3).strip() or None
        lap1 = _extract_string(data, 55, 3).strip() or None
        lap_times_list: list[Optional[str]] = [lap4, lap3, lap2, lap1]
        lap_times_json = [x for x in lap_times_list if x is not None]
        furlong_4_time = _extract_string(data, 34, 4).strip() or None
        lap_1_time = lap1
        return {
            "horse_cd": horse_cd,
            "training_date": training_date,
            "training_time": training_time,
            "training_center_type": training_center_type,
            "course_type": "HANRO",
            "track_direction": None,
            "lap_times": lap_times_json if lap_times_json else None,
            "furlong_4_time": furlong_4_time,
            "lap_1_time": lap_1_time,
            "source_type": "HC",
        }
    except Exception:
        return None


def parse_wc(data: bytes) -> Optional[dict[str, Any]]:
    """
    ウッドチップ調教（WC / JV_WC_WOOD）をパースし、training_records 用辞書を返す.

    JVData_Struct.cs: TresenKubun(12,1), ChokyoDate(13,8), ChokyoTime(21,4),
    KettoNum(25,10), Course(35,1), BabaAround(36,1), LapTime10(42,3)〜LapTime1(101,3).

    Args:
        data: バイト配列（Shift-JIS）

    Returns:
        training_records 用キー名の辞書。失敗時は None。
    """
    if len(data) < 104:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "WC":
        return None
    try:
        horse_cd = _extract_string(data, 24, 10).strip()
        if not horse_cd:
            return None
        chokyo_ymd = _extract_string(data, 12, 8)
        training_date = _ymd_to_date(chokyo_ymd) if chokyo_ymd else None
        if not training_date:
            return None
        training_time = _extract_string(data, 20, 4).strip() or None
        training_center_type = _extract_string(data, 11, 1).strip() or None
        course_raw = _extract_string(data, 34, 1).strip()
        if course_raw in ("0", "1", "2", "3", "4"):
            course_type = chr(ord("A") + int(course_raw))
        else:
            course_type = course_raw or "A"
        track_direction = _extract_string(data, 35, 1).strip() or None
        lap_times_list: list[Optional[str]] = []
        for start in (41, 48, 55, 62, 69, 76, 83, 90, 97, 100):
            lap_times_list.append(_extract_string(data, start, 3).strip() or None)
        lap_times_json = [x for x in lap_times_list if x is not None]
        furlong_4_time = _extract_string(data, 79, 4).strip() or None
        lap_1_time = _extract_string(data, 100, 3).strip() or None
        return {
            "horse_cd": horse_cd,
            "training_date": training_date,
            "training_time": training_time,
            "training_center_type": training_center_type,
            "course_type": course_type,
            "track_direction": track_direction,
            "lap_times": lap_times_json if lap_times_json else None,
            "furlong_4_time": furlong_4_time,
            "lap_1_time": lap_1_time,
            "source_type": "WC",
        }
    except Exception:
        return None


def parse_o1(data: bytes) -> Optional[dict[str, Any]]:
    """
    O1（単複枠オッズ）をパースし、単勝・複勝・枠連の確定値（事後情報）用の行リストとメタ情報を返す.

    JV_O1_ODDS_TANFUKUWAKU: RACE_ID(12,16), HappyoTime(28,8),
    OddsTansyoInfo[28] at 44+8*i (Umaban 2, Odds 4, Ninki 2),
    OddsFukusyoInfo[28] at 268+12*i, OddsWakurenInfo[36] at 604+9*i.
    戻り値: {"record_spec": "O1", "race_id", "race_date", "announcement_time", "rows": list[dict]}.
    """
    if len(data) < 962:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "O1":
        return None
    race_id = _race_id_from_data(data, 11)
    race_date = _race_date_from_data(data, 11)
    if not race_id:
        return None
    happyo = _extract_string(data, 27, 8)  # MDHM(28,8) 0-based 27
    rows: List[dict[str, Any]] = []
    # OddsTansyoInfo at 44+8*i (JVData_Struct 1-based) → 0-based 43+8*i
    for i in range(28):
        base = 43 + 8 * i
        umaban = _extract_string(data, base, 2).strip()
        odds_s = _extract_string(data, base + 2, 4).strip()
        if not umaban:
            continue
        n = _parse_int(umaban)
        if n is None:
            continue
        rows.append(
            {
                "race_id": race_id,
                "odds_type": "tansyo",
                "horse_numbers": [n],
                "odds_value": _odds_jv_to_float(odds_s) if odds_s else None,
                "odds_low": None,
                "odds_high": None,
                "popularity": _parse_int(_extract_string(data, base + 6, 2)),
                "announcement_time": happyo or None,
                "race_date": race_date,
            }
        )
    # OddsFukusyoInfo at 268+12*i (1-based) → 0-based 267+12*i
    for i in range(28):
        base = 267 + 12 * i
        umaban = _extract_string(data, base, 2).strip()
        odds_lo = _extract_string(data, base + 2, 4).strip()
        odds_hi = _extract_string(data, base + 6, 4).strip()
        if not umaban:
            continue
        n = _parse_int(umaban)
        if n is None:
            continue
        rows.append(
            {
                "race_id": race_id,
                "odds_type": "fukusyo",
                "horse_numbers": [n],
                "odds_value": None,
                "odds_low": _odds_jv_to_float(odds_lo) if odds_lo else None,
                "odds_high": _odds_jv_to_float(odds_hi) if odds_hi else None,
                "popularity": _parse_int(_extract_string(data, base + 10, 2)),
                "announcement_time": None,
                "race_date": race_date,
            }
        )
    # OddsWakurenInfo at 604+9*i (1-based) → 0-based 603+9*i。組番は2バイトで「枠番枠番」（例: "12"=1枠-2枠）
    for i in range(36):
        base = 603 + 9 * i
        kumi = _extract_string(data, base, 2).strip()
        odds_s = _extract_string(data, base + 2, 5).strip()
        if not kumi or len(kumi) < 2:
            continue
        n1, n2 = _parse_int(kumi[0:1]), _parse_int(kumi[1:2])
        if n1 is None or n2 is None:
            continue
        rows.append(
            {
                "race_id": race_id,
                "odds_type": "wakuren",
                "horse_numbers": [n1, n2],
                "odds_value": _odds_jv_to_float(odds_s) if odds_s else None,
                "odds_low": None,
                "odds_high": None,
                "popularity": _parse_int(_extract_string(data, base + 7, 2)),
                "announcement_time": None,
                "race_date": race_date,
            }
        )
    return {
        "record_spec": "O1",
        "race_id": race_id,
        "race_date": race_date,
        "announcement_time": happyo,
        "rows": rows,
    }


def parse_o2(data: bytes) -> Optional[dict[str, Any]]:
    """
    O2（馬連オッズ）をパースし、odds 用の行リストを返す.

    JV_O2_ODDS_UMAREN: OddsUmarenInfo[153] at 41+13*i (Kumi 4, Odds 6, Ninki 3).
    Kumi は "0102" 形式で 2 馬番。
    """
    if len(data) < 2042:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "O2":
        return None
    race_id = _race_id_from_data(data, 11)
    race_date = _race_date_from_data(data, 11)
    if not race_id:
        return None
    # OddsUmarenInfo at 41+13*i (1-based) → 0-based 40+13*i
    rows = []
    for i in range(153):
        base = 40 + 13 * i
        kumi = _extract_string(data, base, 4).strip()
        odds_s = _extract_string(data, base + 4, 6).strip()
        if not kumi:
            continue
        if len(kumi) >= 4:
            n1, n2 = _parse_int(kumi[:2]), _parse_int(kumi[2:4])
        else:
            n1, n2 = _parse_int(kumi), None
        if n1 is None:
            continue
        horse_nums = [n1] if n2 is None else [n1, n2]
        rows.append(
            {
                "race_id": race_id,
                "odds_type": "umaren",
                "horse_numbers": horse_nums,
                "odds_value": _odds_jv_to_float(odds_s) if odds_s else None,
                "odds_low": None,
                "odds_high": None,
                "popularity": _parse_int(_extract_string(data, base + 10, 3)),
                "announcement_time": None,
                "race_date": race_date,
            }
        )
    return {
        "record_spec": "O2",
        "race_id": race_id,
        "race_date": race_date,
        "rows": rows,
    }


def parse_o3(data: bytes) -> Optional[dict[str, Any]]:
    """O3（ワイドオッズ）をパース。OddsWideInfo[153] at 41+17*i (Kumi 4, OddsLow 5, OddsHigh 5, Ninki 3)."""
    if len(data) < 2654:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "O3":
        return None
    race_id = _race_id_from_data(data, 11)
    race_date = _race_date_from_data(data, 11)
    if not race_id:
        return None
    # OddsWideInfo at 41+17*i (1-based) → 0-based 40+17*i
    rows = []
    for i in range(153):
        base = 40 + 17 * i
        kumi = _extract_string(data, base, 4).strip()
        if not kumi:
            continue
        n1, n2 = _parse_int(kumi[:2]), _parse_int(kumi[2:4])
        if n1 is None:
            continue
        horse_nums = [n1, n2] if n2 is not None else [n1]
        odds_lo_s = _extract_string(data, base + 4, 5).strip()
        odds_hi_s = _extract_string(data, base + 9, 5).strip()
        rows.append(
            {
                "race_id": race_id,
                "odds_type": "wide",
                "horse_numbers": horse_nums,
                "odds_value": None,
                "odds_low": _odds_jv_to_float(odds_lo_s) if odds_lo_s else None,
                "odds_high": _odds_jv_to_float(odds_hi_s) if odds_hi_s else None,
                "popularity": _parse_int(_extract_string(data, base + 14, 3)),
                "announcement_time": None,
                "race_date": race_date,
            }
        )
    return {
        "record_spec": "O3",
        "race_id": race_id,
        "race_date": race_date,
        "rows": rows,
    }


def parse_o4(data: bytes) -> Optional[dict[str, Any]]:
    """O4（馬単オッズ）をパース。OddsUmatanInfo[306] at 41+13*i (Kumi 4, Odds 6, Ninki 3)."""
    if len(data) < 4031:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "O4":
        return None
    race_id = _race_id_from_data(data, 11)
    race_date = _race_date_from_data(data, 11)
    if not race_id:
        return None
    # OddsUmatanInfo at 41+13*i (1-based) → 0-based 40+13*i
    rows = []
    for i in range(306):
        base = 40 + 13 * i
        kumi = _extract_string(data, base, 4).strip()
        odds_s = _extract_string(data, base + 4, 6).strip()
        if not kumi:
            continue
        n1, n2 = _parse_int(kumi[:2]), _parse_int(kumi[2:4])
        if n1 is None:
            continue
        horse_nums = [n1, n2] if n2 is not None else [n1]
        rows.append(
            {
                "race_id": race_id,
                "odds_type": "umatan",
                "horse_numbers": horse_nums,
                "odds_value": _odds_jv_to_float(odds_s) if odds_s else None,
                "odds_low": None,
                "odds_high": None,
                "popularity": _parse_int(_extract_string(data, base + 10, 3)),
                "announcement_time": None,
                "race_date": race_date,
            }
        )
    return {
        "record_spec": "O4",
        "race_id": race_id,
        "race_date": race_date,
        "rows": rows,
    }


def parse_o5(data: bytes) -> Optional[dict[str, Any]]:
    """O5（3連複オッズ）をパース。OddsSanrenInfo[816] at 41+15*i (Kumi 6, Odds 6, Ninki 3)."""
    if len(data) < 12293:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "O5":
        return None
    race_id = _race_id_from_data(data, 11)
    race_date = _race_date_from_data(data, 11)
    if not race_id:
        return None
    # OddsSanrenInfo at 41+15*i (1-based) → 0-based 40+15*i
    rows = []
    for i in range(816):
        base = 40 + 15 * i
        kumi = _extract_string(data, base, 6).strip()
        odds_s = _extract_string(data, base + 6, 6).strip()
        if not kumi:
            continue
        nums = [_parse_int(kumi[j : j + 2]) for j in (0, 2, 4)]
        if any(x is None for x in nums):
            continue
        rows.append(
            {
                "race_id": race_id,
                "odds_type": "sanrenpuku",
                "horse_numbers": [x for x in nums if x is not None],
                "odds_value": _odds_jv_to_float(odds_s) if odds_s else None,
                "odds_low": None,
                "odds_high": None,
                "popularity": _parse_int(_extract_string(data, base + 12, 3)),
                "announcement_time": None,
                "race_date": race_date,
            }
        )
    return {
        "record_spec": "O5",
        "race_id": race_id,
        "race_date": race_date,
        "rows": rows,
    }


def parse_o6(data: bytes) -> Optional[dict[str, Any]]:
    """O6（3連単オッズ）をパース。OddsSanrentanInfo[4896] at 41+17*i (Kumi 6, Odds 7, Ninki 4)."""
    if len(data) < 83285:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "O6":
        return None
    race_id = _race_id_from_data(data, 11)
    race_date = _race_date_from_data(data, 11)
    if not race_id:
        return None
    # OddsSanrentanInfo at 41+17*i (1-based) → 0-based 40+17*i
    rows = []
    for i in range(4896):
        base = 40 + 17 * i
        kumi = _extract_string(data, base, 6).strip()
        odds_s = _extract_string(data, base + 6, 7).strip()
        if not kumi:
            continue
        nums = [_parse_int(kumi[j : j + 2]) for j in (0, 2, 4)]
        if any(x is None for x in nums):
            continue
        rows.append(
            {
                "race_id": race_id,
                "odds_type": "sanrentan",
                "horse_numbers": [x for x in nums if x is not None],
                "odds_value": _odds_jv_to_float(odds_s) if odds_s else None,
                "odds_low": None,
                "odds_high": None,
                "popularity": _parse_int(_extract_string(data, base + 13, 4)),
                "announcement_time": None,
                "race_date": race_date,
            }
        )
    return {
        "record_spec": "O6",
        "race_id": race_id,
        "race_date": race_date,
        "rows": rows,
    }


def parse_hr(data: bytes) -> Optional[dict[str, Any]]:
    """
    HR（払戻金）をパースし、payouts 用の行リストを返す.

    JV_HR_PAY: PayTansyo[3] at 103+13*i, PayFukusyo[5] at 142+13*i, PayWakuren[3] at 207+13*i,
    PayUmaren[3] at 246+16*i, PayWide[7] at 294+16*i, PayUmatan[6] at 454+16*i,
    PaySanrenpuku[3] at 550+18*i, PaySanrentan[6] at 604+19*i.
    各 PAY_INFO: Umaban/Kumi, Pay(9), Ninki.
    """
    if len(data) < 720:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "HR":
        return None
    race_id = _race_id_from_data(data, 11)
    if not race_id:
        return None
    rows: List[dict[str, Any]] = []
    # JVData_Struct.cs は 1-based 位置。Python は 0-based のため -1。
    # PAY_INFO1 at 103+13*i, PAY_INFO2 at 246+16*i 等（JV_HR_PAY.SetDataB 参照）
    types_and_ranges: List[tuple[str, int, int, int]] = [
        ("tansyo", 3, 102, 13),
        ("fukusyo", 5, 141, 13),
        ("wakuren", 3, 206, 13),
        ("umaren", 3, 245, 16),
        ("wide", 7, 293, 16),
        ("umatan", 6, 453, 16),
        ("sanrenpuku", 3, 549, 18),
        ("sanrentan", 6, 603, 19),
    ]
    for payout_type, count, start, size in types_and_ranges:
        for i in range(count):
            base = start + size * i
            if base + size > len(data):
                break
            if size == 13:
                umaban = _extract_string(data, base, 2).strip()
                pay = _extract_string(data, base + 2, 9).strip()
                if payout_type == "wakuren" and len(umaban) >= 2:
                    # 枠連: 組番は「枠番-枠番」の2桁（1-1～8-8）。1桁ずつに分解
                    horse_nums = [_parse_int(umaban[0:1]), _parse_int(umaban[1:2])]
                else:
                    horse_nums = [_parse_int(umaban)] if umaban else []
            else:
                kumi = _extract_string(data, base, 4 if size <= 16 else 6).strip()
                pay = _extract_string(data, base + (4 if size <= 16 else 6), 9).strip()
                if len(kumi) >= 6:
                    horse_nums = [_parse_int(kumi[j : j + 2]) for j in (0, 2, 4)]
                elif len(kumi) >= 4:
                    horse_nums = [_parse_int(kumi[:2]), _parse_int(kumi[2:4])]
                else:
                    horse_nums = [_parse_int(kumi)] if kumi else []
            horse_nums = [x for x in horse_nums if x is not None]
            if not horse_nums:
                continue
            # pay が空でも行は出す（payout_amount は null 可）
            payout_amt = _parse_int(pay) if pay else None
            if size == 13:
                pop_offset, pop_len = 11, 2
            elif size == 16:
                pop_offset, pop_len = 13, 3
            elif size == 18:
                pop_offset, pop_len = 15, 3
            else:
                pop_offset, pop_len = 15, 4
            rows.append(
                {
                    "race_id": race_id,
                    "payout_type": payout_type,
                    "horse_numbers": horse_nums,
                    "payout_amount": payout_amt,
                    "popularity": _parse_int(
                        _extract_string(data, base + pop_offset, pop_len)
                    ),
                }
            )
    return {"record_spec": "HR", "race_id": race_id, "rows": rows}


def parse_h1(data: bytes) -> Optional[dict[str, Any]]:
    """
    H1（票数・全賭式）をパースし、ticket_counts 用の行リストを返す.

    JV_H1_HYOSU_ZENKAKE: HyoTansyo[28] at 1-based 84+15*i → 0-based 83+15*i,
    HyoFukusyo[28] at 1-based 504+15*i → 0-based 503+15*i.
    HYO_INFO1: Umaban 2, Hyo 11, Ninki 2（JVData_Struct.cs 参照）.
    """
    if len(data) < 924:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "H1":
        return None
    race_id = _race_id_from_data(data, 11)
    if not race_id:
        return None
    rows: List[dict[str, Any]] = []
    # JVData_Struct 1-based → 0-based: 84→83, 504→503
    for ticket_type, start in [("tansyo", 83), ("fukusyo", 503)]:
        for i in range(28):
            base = start + 15 * i
            umaban = _extract_string(data, base, 2).strip()
            hyo = _extract_string(data, base + 2, 11).strip()
            if not umaban:
                continue
            n = _parse_int(umaban)
            if n is None:
                continue
            # hyo が空でも行は出す（ticket_count は NOT NULL のため 0）
            cnt = _parse_int(hyo) if hyo else None
            rows.append(
                {
                    "race_id": race_id,
                    "ticket_type": ticket_type,
                    "horse_numbers": [n],
                    "ticket_count": cnt if cnt is not None else 0,
                }
            )
    return {"record_spec": "H1", "race_id": race_id, "rows": rows}


def parse_h6(data: bytes) -> Optional[dict[str, Any]]:
    """
    H6（3連単票数）をパースし、ticket_counts 用の行リストを返す.

    JV_H6_HYOSU_SANRENTAN: HyoSanrentan[4896] at 1-based 51+21*i → 0-based 50+21*i.
    HYO_INFO4: Kumi 6, Hyo 11, Ninki 4（JVData_Struct.cs 参照）.
    """
    # 1件分: 50 + 21 = 71 バイト以上。全4896件は 50+21*4895=102845 だが、短いデータでも先頭分だけパースする
    if len(data) < 71:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "H6":
        return None
    race_id = _race_id_from_data(data, 11)
    if not race_id:
        return None
    rows: List[dict[str, Any]] = []
    for i in range(4896):
        base = 50 + 21 * i
        if base + 21 > len(data):
            break
        kumi = _extract_string(data, base, 6).strip()
        hyo = _extract_string(data, base + 6, 11).strip()
        if not kumi:
            continue
        nums = [_parse_int(kumi[j : j + 2]) for j in (0, 2, 4)]
        if any(x is None for x in nums):
            continue
        horse_nums = [x for x in nums if x is not None]
        cnt = _parse_int(hyo) if hyo else None
        rows.append(
            {
                "race_id": race_id,
                "ticket_type": "sanrentan",
                "horse_numbers": horse_nums,
                "ticket_count": cnt if cnt is not None else 0,
            }
        )
    return {"record_spec": "H6", "race_id": race_id, "rows": rows}


def parse_cs(data: bytes) -> Optional[dict[str, Any]]:
    """
    コース情報（CS / JV_CS_COURSE）をパースし、courses 用辞書を返す.

    JVData_Struct.cs: JyoCD(12,2), Kyori(14,4), TrackCD(18,2), KaishuDate(20,8), CourseEx(28,6800).

    Args:
        data: バイト配列（Shift-JIS）

    Returns:
        courses テーブル用キー名の辞書。失敗時は None。
    """
    if len(data) < 28:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "CS":
        return None
    try:
        course_cd = _extract_string(data, 11, 2).strip()
        track_cd = _extract_string(data, 17, 2).strip()
        kyori_str = _extract_string(data, 13, 4).strip()
        if not course_cd or not track_cd:
            return None
        distance: Optional[int] = None
        if kyori_str and kyori_str.isdigit():
            distance = int(kyori_str)
        if distance is None or distance < 0:
            return None
        kaishu_ymd = _extract_string(data, 19, 8)
        modification_date = _ymd_to_date(kaishu_ymd) if kaishu_ymd else None
        course_description_raw = (
            _extract_string(data, 27, 6800).strip() if len(data) >= 6827 else ""
        )
        course_description = (
            course_description_raw[:65535] if course_description_raw else None
        )
        return {
            "course_cd": course_cd,
            "track_cd": track_cd,
            "distance": distance,
            "modification_date": modification_date,
            "course_description": course_description or None,
        }
    except Exception:
        return None


def parse_record(
    data: bytes,
    *,
    masters_format: Optional[Literal["old", "new"]] = None,
) -> Optional[dict[str, Any]]:
    """
    レコード種別（record_spec）に応じて適切なパーサを呼び、辞書を返す.

    RA/SE/UM/KS/CH/BN/BR/CS を判別し、対応するパーサを実行する。
    未対応の record_spec の場合は None を返す。
    masters_format が "old" のとき、UM/BR は DIFF 用の旧フォーマットでパースする。

    Args:
        data: バイト配列（Shift-JIS）
        masters_format: "old" のときマスタ（UM, BR）を旧フォーマット（DIFF）でパースする。None または "new" のときは拡張フォーマット（DIFN）。

    Returns:
        パース結果の辞書。record_spec を含む。未対応時は None。
    """
    if len(data) < 3:
        return None
    record_spec = _extract_string(data, 0, 2)
    use_old_format = masters_format == "old"
    if record_spec == "RA":
        out = parse_race_record(data)
        return out
    if record_spec == "UM":
        out = parse_um(data, use_old_format=use_old_format)
        if out is not None:
            out["record_spec"] = "UM"
        return out
    if record_spec == "KS":
        out = parse_ks(data)
        if out is not None:
            out["record_spec"] = "KS"
        return out
    if record_spec == "CH":
        out = parse_ch(data)
        if out is not None:
            out["record_spec"] = "CH"
        return out
    if record_spec == "BN":
        out = parse_bn(data)
        if out is not None:
            out["record_spec"] = "BN"
        return out
    if record_spec == "BR":
        out = parse_br(data, use_old_format=use_old_format)
        if out is not None:
            out["record_spec"] = "BR"
        return out
    if record_spec == "SE":
        out = parse_se(data)
        if out is not None:
            out["record_spec"] = "SE"
        return out
    if record_spec == "CS":
        out = parse_cs(data)
        if out is not None:
            out["record_spec"] = "CS"
        return out
    if record_spec == "HC":
        out = parse_hc(data)
        if out is not None:
            out["record_spec"] = "HC"
        return out
    if record_spec == "WC":
        out = parse_wc(data)
        if out is not None:
            out["record_spec"] = "WC"
        return out
    if record_spec == "O1":
        return parse_o1(data)
    if record_spec == "O2":
        return parse_o2(data)
    if record_spec == "O3":
        return parse_o3(data)
    if record_spec == "O4":
        return parse_o4(data)
    if record_spec == "O5":
        return parse_o5(data)
    if record_spec == "O6":
        return parse_o6(data)
    if record_spec == "HR":
        return parse_hr(data)
    if record_spec == "H1":
        return parse_h1(data)
    if record_spec == "H6":
        return parse_h6(data)
    return None


def parse_se(data: bytes) -> Optional[dict[str, Any]]:
    """
    馬毎レース情報（SE / JV_SE_RACE_UMA）をパースし、race_entries 用辞書を返す.

    jv_data_mapping.csv に準拠。JV_Data_Byte_Position は 1 始まりのため 0-based に変換。

    Args:
        data: バイト配列（Shift-JIS）

    Returns:
        race_entries 用キー名の辞書。race_id は SE 内の RACE_ID から生成可能。失敗時は None。
    """
    if len(data) < 27:
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "SE":
        return None
    # RACE_ID は RA と同様オフセット 11、馬番・血統登録番号等は 28 以降
    if len(data) < 395:
        return None
    try:
        race_id = RACE_ID.from_bytes(data, 11)
        # race_id 辞書（race_date 算出用）
        year = race_id.year
        month_day = race_id.month_day
        jyo_cd = race_id.jyo_cd
        kaiji = race_id.kaiji
        nichiji = race_id.nichiji
        race_num = race_id.race_num

        # 0-based: JV_Data_Byte_Position - 1
        bracket_number = _extract_string(data, 27, 1)  # 28
        horse_number_str = _extract_string(data, 28, 2)  # 29
        horse_cd = _extract_string(data, 30, 10).strip()  # 31
        if not horse_cd:
            return None
        horse_name = _extract_string(data, 40, 36).strip()  # 41
        horse_sign_cd = _extract_string(data, 76, 2).strip() or None  # 77
        horse_sex_cd = _extract_string(data, 78, 1).strip() or None  # 79
        breed_cd = _extract_string(data, 79, 1).strip() or None  # 80
        coat_color_cd = _extract_string(data, 80, 2).strip() or None  # 81
        horse_age_str = _extract_string(data, 82, 2)  # 83
        belonging_cd = _extract_string(data, 84, 1).strip() or None  # 85
        trainer_cd = _extract_string(data, 85, 5).strip() or None  # 86
        trainer_short_name = _extract_string(data, 90, 8).strip() or None  # 91
        owner_cd = _extract_string(data, 98, 6).strip() or None  # 99
        owner_name = _extract_string(data, 104, 64).strip() or None  # 105
        clothing_info = _extract_string(data, 168, 60).strip() or None  # 169
        impost_weight_before = _extract_string(data, 291, 3).strip() or None  # 292
        blinker = _extract_string(data, 294, 1).strip() or None  # 295
        jockey_cd = _extract_string(data, 296, 5).strip() or None  # 297
        jockey_cd_before = _extract_string(data, 301, 5).strip() or None  # 302
        jockey_short_name = _extract_string(data, 306, 8).strip() or None  # 307
        jockey_name_before = _extract_string(data, 314, 8).strip() or None  # 315
        apprentice_cd = _extract_string(data, 322, 1).strip() or None  # 323
        apprentice_cd_before = _extract_string(data, 323, 1).strip() or None  # 324
        impost_weight_str = _extract_string(data, 288, 4).strip()  # 289 Futan 4 bytes
        exception_cd = _extract_string(data, 331, 1).strip() or "0"  # 332
        post_finish_order_str = _extract_string(data, 332, 2)  # 333
        post_dead_heat_type = _extract_string(data, 336, 1).strip() or None  # 337
        post_dead_heat_count_str = _extract_string(data, 337, 1)  # 338
        post_final_position_str = _extract_string(data, 334, 2)  # 335
        post_time = _extract_string(data, 338, 4).strip() or None  # 339
        post_margin_cd = _extract_string(data, 342, 3).strip() or None  # 343
        post_margin_plus_cd = _extract_string(data, 345, 3).strip() or None  # 346
        post_margin_plus_plus_cd = _extract_string(data, 348, 3).strip() or None  # 349
        post_position_1c_str = _extract_string(data, 351, 2)  # 352
        post_position_2c_str = _extract_string(data, 353, 2)  # 354
        post_position_3c_str = _extract_string(data, 355, 2)  # 356
        post_position_4c_str = _extract_string(data, 357, 2)  # 358
        odds_str = _extract_string(
            data, 359, 4
        ).strip()  # 360 (Decimal 4 bytes in spec)
        popularity_str = _extract_string(data, 363, 2)  # 364
        post_prize_money_str = _extract_string(data, 365, 8).strip()  # 366
        post_prize_money_additional_str = _extract_string(data, 373, 8).strip()  # 374
        post_last_4f_str = _extract_string(data, 387, 3).strip()  # 388
        post_last_3f_str = _extract_string(data, 390, 3).strip()  # 391

        def _int(s: str) -> Optional[int]:
            if not s or not s.strip().replace(" ", "").isdigit():
                return None
            try:
                return int(s.strip())
            except ValueError:
                return None

        def _decimal_str(s: str) -> Optional[str]:
            if not s or not s.strip():
                return None
            return s.strip()

        return {
            "race_id": {
                "year": year,
                "month_day": month_day,
                "jyo_cd": jyo_cd,
                "kaiji": kaiji,
                "nichiji": nichiji,
                "race_num": race_num,
            },
            "horse_cd": horse_cd,
            "bracket_number": _int(bracket_number),
            "horse_number": _int(horse_number_str),
            "horse_name": horse_name or None,
            "horse_sex_cd": horse_sex_cd,
            "horse_age": _int(horse_age_str),
            "breed_cd": breed_cd,
            "coat_color_cd": coat_color_cd,
            "horse_sign_cd": horse_sign_cd,
            "belonging_cd": belonging_cd,
            "jockey_cd": jockey_cd,
            "jockey_short_name": jockey_short_name,
            "jockey_cd_before": jockey_cd_before,
            "jockey_name_before": jockey_name_before,
            "apprentice_cd": apprentice_cd,
            "apprentice_cd_before": apprentice_cd_before,
            "trainer_cd": trainer_cd,
            "trainer_short_name": trainer_short_name,
            "owner_cd": owner_cd,
            "owner_name": owner_name,
            "clothing_info": clothing_info,
            "blinker": blinker,
            "impost_weight": _decimal_str(impost_weight_str),
            "impost_weight_before": _decimal_str(impost_weight_before or ""),
            "exception_cd": exception_cd,
            "post_finish_order": _int(post_finish_order_str),
            "post_final_position": _int(post_final_position_str),
            "post_time": post_time,
            "post_dead_heat_type": post_dead_heat_type,
            "post_dead_heat_count": _int(post_dead_heat_count_str),
            "post_margin_cd": post_margin_cd,
            "post_margin_plus_cd": post_margin_plus_cd,
            "post_margin_plus_plus_cd": post_margin_plus_plus_cd,
            "post_position_1c": _int(post_position_1c_str),
            "post_position_2c": _int(post_position_2c_str),
            "post_position_3c": _int(post_position_3c_str),
            "post_position_4c": _int(post_position_4c_str),
            "odds": _decimal_str(odds_str),
            "popularity": _int(popularity_str),
            "post_prize_money": _decimal_str(post_prize_money_str),
            "post_prize_money_additional": _decimal_str(
                post_prize_money_additional_str
            ),
            "post_last_3f_time": _decimal_str(post_last_3f_str),
            "post_last_4f_time": _decimal_str(post_last_4f_str),
        }
    except Exception:
        return None
