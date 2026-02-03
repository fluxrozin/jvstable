"""JV-Data構造体パーサーモジュール.

全パース処理は docs/database/materials/JVData_Struct.cs の構造体定義に基づく。
C# の MidB2B/MidB2S は開始位置が 1-based（bSt - 1 で 0-based に変換）のため、
配列・フィールドの開始オフセットは「C# の position - 1」を 0-based として使用する。
"""

import logging
from dataclasses import dataclass
from typing import Any, List, Literal, Optional

logger = logging.getLogger(__name__)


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
    record_type: str = ""  # データ区分（1バイト、DataKubun）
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
        record_type = _extract_string(data, offset + 2, 1)
        make_date = YMD.from_bytes(data, offset + 3)
        return cls(
            record_spec=record_spec, record_type=record_type, make_date=make_date
        )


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
                "record_type": header.record_type,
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
                    "kakko": race_info.kakko,
                    "hondai_eng": race_info.hondai_eng,
                    "fukudai_eng": race_info.fukudai_eng,
                    "kakko_eng": race_info.kakko_eng,
                    "ryakusyo10": race_info.ryakusyo10,
                    "ryakusyo6": race_info.ryakusyo6,
                    "ryakusyo3": race_info.ryakusyo3,
                    "kubun": race_info.kubun,
                    "toku_num": race_info.toku_num,
                    "nkai": race_info.nkai,
                },
            }

        # 615-890: GradeCD, GradeCDBefore, JyokenInfo, JyokenName, Kyori, TrackCD, CourseKubunCD, Honsyokin, HassoTime, TorokuTosu, SyussoTosu, NyusenTosu, TenkoBaba
        grade_cd = _extract_string(data, 614, 1).strip() or None
        grade_cd_before = _extract_string(data, 615, 1).strip() or None
        # RACE_JYOKEN: 617-637 (0-based 616, 21 bytes) SyubetuCD 2, KigoCD 3, JyuryoCD 1, JyokenCD 3*5
        race_type_cd = _extract_string(data, 616, 2).strip() or None
        qualification_cd = _extract_string(data, 618, 3).strip() or None
        weight_class_cd = _extract_string(data, 621, 1).strip() or None
        # JyokenCD 5要素（0-based 622, 625, 628, 631, 634 各3バイト）
        eligibility_codes_list: List[Optional[str]] = []
        for i in range(5):
            s = _extract_string(data, 622 + 3 * i, 3).strip()
            eligibility_codes_list.append(s or None)
        eligibility_codes = (
            eligibility_codes_list
            if any(x is not None for x in eligibility_codes_list)
            else None
        )
        eligibility_name = _extract_string(data, 637, 60).strip() or None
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
        post_first_4f_time = _extract_string(data, 972, 3).strip() or None
        post_last_3f_time = _extract_string(data, 975, 3).strip() or None
        post_last_4f_time = _extract_string(data, 978, 3).strip() or None
        post_steeplechase_mile_time = _extract_string(data, 965, 4).strip() or None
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
        # HonsyokinBefore 770 + 8*i (5回)、単位百円
        post_prize_money_before_list: List[Optional[int]] = []
        for i in range(5):
            s = _extract_string(data, 769 + 8 * i, 8).strip()
            v = _parse_int(s)
            post_prize_money_before_list.append(
                v * 100 if v is not None and v > 0 else None
            )
        post_prize_money_before = (
            post_prize_money_before_list
            if any(x is not None for x in post_prize_money_before_list)
            else None
        )
        # Fukasyokin 810 + 8*i (5回)、単位百円
        post_prize_money_additional_list: List[Optional[int]] = []
        for i in range(5):
            s = _extract_string(data, 809 + 8 * i, 8).strip()
            v = _parse_int(s)
            post_prize_money_additional_list.append(
                v * 100 if v is not None and v > 0 else None
            )
        post_prize_money_additional = (
            post_prize_money_additional_list
            if any(x is not None for x in post_prize_money_additional_list)
            else None
        )
        # FukasyokinBefore 850 + 8*i (3回)、単位百円
        post_prize_money_additional_before_list: List[Optional[int]] = []
        for i in range(3):
            s = _extract_string(data, 849 + 8 * i, 8).strip()
            v = _parse_int(s)
            post_prize_money_additional_before_list.append(
                v * 100 if v is not None and v > 0 else None
            )
        post_prize_money_additional_before = (
            post_prize_money_additional_before_list
            if any(x is not None for x in post_prize_money_additional_before_list)
            else None
        )
        # graded_race_info: TokuNum(28,4) + Nkai(612,3) から生成。race_info に toku_num, nkai を追加済み
        graded_race_info = None
        if race_info.toku_num or race_info.nkai:
            graded_race_info = [race_info.toku_num.strip(), race_info.nkai.strip()]

        # 1272バイト以上で CORNER_INFO(4x72) と RecordUpKubun(1) を読む
        post_corner_info = None
        post_record_update_type = None
        if len(data) >= 1272:
            corner_list: List[dict[str, Any]] = []
            for i in range(4):
                base = 981 + 72 * i
                corner = _extract_string(data, base, 1).strip() or None
                syukaisu = _extract_string(data, base + 1, 1).strip() or None
                jyuni = _extract_string(data, base + 2, 70).strip() or None
                corner_list.append(
                    {"corner": corner, "syukaisu": syukaisu, "jyuni": jyuni}
                )
            post_corner_info = corner_list
            post_record_update_type = _extract_string(data, 1269, 1).strip() or None

        return {
            "record_spec": header.record_spec,
            "record_type": header.record_type,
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
                "kakko": race_info.kakko,
                "hondai_eng": race_info.hondai_eng,
                "fukudai_eng": race_info.fukudai_eng,
                "kakko_eng": race_info.kakko_eng,
                "ryakusyo10": race_info.ryakusyo10,
                "ryakusyo6": race_info.ryakusyo6,
                "ryakusyo3": race_info.ryakusyo3,
                "kubun": race_info.kubun,
                "toku_num": race_info.toku_num,
                "nkai": race_info.nkai,
            },
            "grade_cd": grade_cd,
            "grade_cd_before": grade_cd_before,
            "race_type_cd": race_type_cd,
            "qualification_cd": qualification_cd,
            "weight_class_cd": weight_class_cd,
            "eligibility_codes": eligibility_codes,
            "eligibility_name": eligibility_name,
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
            "post_steeplechase_mile_time": post_steeplechase_mile_time,
            "post_first_3f_time": post_first_3f_time,
            "post_first_4f_time": post_first_4f_time,
            "post_last_3f_time": post_last_3f_time,
            "post_last_4f_time": post_last_4f_time,
            "post_prize_money": post_prize_money,
            "post_prize_money_before": post_prize_money_before,
            "post_prize_money_additional": post_prize_money_additional,
            "post_prize_money_additional_before": post_prize_money_additional_before,
            "post_corner_info": post_corner_info,
            "post_record_update_type": post_record_update_type,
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


def _chakukaisu3_from_bytes(data: bytes, offset: int) -> list[int]:
    """CHAKUKAISU3_INFO 18バイト（6要素×3バイト）を [1着,2着,3着,4着,5着,着外] のリストで返す。"""
    if offset + 18 > len(data):
        return [0, 0, 0, 0, 0, 0]
    return [_parse_int(_extract_string(data, offset + i * 3, 3)) or 0 for i in range(6)]


def _chakukaisu6_from_bytes(data: bytes, offset: int) -> list[int]:
    """CHAKUKAISU6_INFO 36バイト（6要素×6バイト）を [1着〜5着,着外] のリストで返す。"""
    if offset + 36 > len(data):
        return [0, 0, 0, 0, 0, 0]
    return [_parse_int(_extract_string(data, offset + i * 6, 6)) or 0 for i in range(6)]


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
    # 競走馬マスタ1609バイトフル対応: RaceCount 位置1605 まで必要
    if len(data) < 1607:
        return None
    try:
        # JVData_Struct.cs JV_UM_UMA に準拠（1-based → 0-based オフセット）
        horse_cd = _extract_string(data, 11, 10)  # 位置12 KettoNum
        if not horse_cd or not horse_cd.strip().isdigit():
            return None
        del_kubun = _extract_string(
            data, 21, 1
        ).strip()  # 位置22 競走馬抹消区分 0:現役 1:抹消
        reg_ymd = _extract_string(data, 22, 8)  # 位置23 RegDate
        del_ymd = _extract_string(data, 30, 8)  # 位置31 DelDate
        birth_ymd = _extract_string(data, 38, 8)  # 位置39 BirthDate
        birth_date = _ymd_to_date(birth_ymd) if birth_ymd else None
        registration_date = _ymd_to_date(reg_ymd) if reg_ymd else None
        deletion_date = _ymd_to_date(del_ymd) if del_ymd else None
        horse_name = _extract_string(data, 46, 36)  # 位置47 Bamei
        horse_name_kana = _extract_string(data, 82, 36)  # 位置83 BameiKana
        horse_name_eng = _extract_string(data, 118, 60)  # 位置119 BameiEng
        jra_facility_flag = _extract_string(data, 178, 1).strip() or None  # 位置179
        horse_symbol_cd = _extract_string(data, 198, 2)  # 位置199 UmaKigoCD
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
        belonging_cd = _extract_string(data, 848, 1)  # 位置849 TozaiCD
        trainer_cd = _extract_string(data, 849, 5).strip() or None  # 位置850
        trainer_short_name = _extract_string(data, 854, 8).strip() or None  # 位置855
        invitation_area = (
            _extract_string(data, 862, 20).strip() or None
        )  # 位置863 Syotai
        # 生産者コード: 旧フォーマット（DIFF）5バイト、新フォーマット（DIFN）8バイト。位置883。
        breeder_cd_len = 5 if use_old_format else 8
        breeder_cd_raw = _extract_string(data, 882, breeder_cd_len)
        breeder_cd = breeder_cd_raw.strip()[:5] if breeder_cd_raw else ""
        breeder_name = _extract_string(data, 890, 72).strip() or None  # 位置891
        birthplace_name = _extract_string(data, 962, 20)  # 位置963
        owner_cd = _extract_string(data, 982, 6).strip() or None  # 位置983
        owner_name = _extract_string(data, 988, 64).strip() or None  # 位置989
        # 賞金累計 単位百円 位置1053〜1098
        total_flat_prize = _parse_int(_extract_string(data, 1052, 9))  # 1053
        total_steeple_prize = _parse_int(_extract_string(data, 1061, 9))  # 1062
        total_flat_added_prize = _parse_int(_extract_string(data, 1070, 9))  # 1071
        total_steeple_added_prize = _parse_int(_extract_string(data, 1079, 9))  # 1080
        total_flat_obtained_prize = _parse_int(_extract_string(data, 1088, 9))  # 1089
        total_steeple_obtained_prize = _parse_int(
            _extract_string(data, 1097, 9)
        )  # 1098
        # 着回数 CHAKUKAISU3_INFO 各18バイト（6×3）
        chaku_sogo = _chakukaisu3_from_bytes(data, 1106)  # 位置1107
        chaku_chuo = _chakukaisu3_from_bytes(data, 1124)  # 位置1125
        chaku_kaisu_ba = [
            _chakukaisu3_from_bytes(data, 1142 + i * 18) for i in range(7)
        ]  # 位置1143 馬場別7
        chaku_kaisu_jyotai = [
            _chakukaisu3_from_bytes(data, 1268 + i * 18) for i in range(12)
        ]  # 位置1269 馬場状態別12
        chaku_kaisu_kyori = [
            _chakukaisu3_from_bytes(data, 1484 + i * 18) for i in range(6)
        ]  # 位置1485 距離別6
        # 位置1593 逃げ・先行・差し・追込 各3バイト（中央レースのみの脚質判定回数）
        kyakusitu_nige = _parse_int(_extract_string(data, 1592, 3))
        kyakusitu_senko = _parse_int(_extract_string(data, 1595, 3))
        kyakusitu_sashi = _parse_int(_extract_string(data, 1598, 3))
        kyakusitu_oikomi = _parse_int(_extract_string(data, 1601, 3))
        race_count = _parse_int(_extract_string(data, 1604, 3))  # 位置1605
        breeding_num = (
            _extract_string(data, 204, 10).strip() or None
        )  # 位置205 父の繁殖登録番号（Ketto3Info[0].HansyokuNum）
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
            "belonging_cd": belonging_cd.strip() or None,
            "breeder_cd": breeder_cd or None,
            "breeder_name": breeder_name,
            "breeding_num": breeding_num or None,
            "birthplace_name": birthplace_name.strip() or None,
            "deletion_type": del_kubun if del_kubun else None,
            "record_type": header.record_type.strip() or None,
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
        }
    except Exception:
        return None


def parse_ks(data: bytes) -> Optional[dict[str, Any]]:
    """
    騎手マスタ（KS）をパースし、jockeys 用辞書を返す.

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
    # 騎手マスタ4173バイトフル: crlf 位置4172 まで必要
    if len(data) < 4172:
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

        # 初騎乗情報 HATUKIJYO_INFO 2件 各67バイト 位置265
        def _hatu_ki_jyo(i: int) -> dict[str, Any]:
            base = 264 + i * 67
            if base + 67 > len(data):
                return {}
            return {
                "race_id": _race_id_from_data(data, base),
                "starter_count": _extract_string(data, base + 16, 2).strip() or None,
                "horse_cd": _extract_string(data, base + 18, 10).strip() or None,
                "horse_name": _extract_string(data, base + 28, 36).strip() or None,
                "final_position": _extract_string(data, base + 64, 2).strip() or None,
                "abnormal_cd": _extract_string(data, base + 66, 1).strip() or None,
            }

        # 初勝利情報 HATUSYORI_INFO 2件 各64バイト 位置399
        def _hatu_syori(i: int) -> dict[str, Any]:
            base = 398 + i * 64
            if base + 64 > len(data):
                return {}
            return {
                "race_id": _race_id_from_data(data, base),
                "starter_count": _extract_string(data, base + 16, 2).strip() or None,
                "horse_cd": _extract_string(data, base + 18, 10).strip() or None,
                "horse_name": _extract_string(data, base + 28, 36).strip() or None,
            }

        # 最近重賞勝利 SAIKIN_JYUSYO_INFO 3件 各163バイト 位置527
        def _saikin_jyusyo(i: int) -> dict[str, Any]:
            base = 526 + i * 163
            if base + 163 > len(data):
                return {}
            return {
                "race_id": _race_id_from_data(data, base),
                "race_name": _extract_string(data, base + 16, 60).strip() or None,
                "race_name_short_10": _extract_string(data, base + 76, 20).strip()
                or None,
                "race_name_short_6": _extract_string(data, base + 96, 12).strip()
                or None,
                "race_name_short_3": _extract_string(data, base + 108, 6).strip()
                or None,
                "grade_cd": _extract_string(data, base + 114, 1).strip() or None,
                "starter_count": _extract_string(data, base + 115, 2).strip() or None,
                "horse_cd": _extract_string(data, base + 117, 10).strip() or None,
                "horse_name": _extract_string(data, base + 127, 36).strip() or None,
            }

        # 本年・前年・累計成績 HON_ZEN_RUIKEISEI_INFO 3件 各1052バイト 位置1016
        def _hon_zen_ruikei(i: int) -> dict[str, Any]:
            base = 1015 + i * 1052
            if base + 1052 > len(data):
                return {}
            return {
                "set_year": _extract_string(data, base, 4).strip() or None,
                "total_flat_prize": _parse_int(_extract_string(data, base + 4, 10)),
                "total_steeple_prize": _parse_int(_extract_string(data, base + 14, 10)),
                "total_flat_added_prize": _parse_int(
                    _extract_string(data, base + 24, 10)
                ),
                "total_steeple_added_prize": _parse_int(
                    _extract_string(data, base + 34, 10)
                ),
                "chaku_kaisu_heichi": _chakukaisu6_from_bytes(data, base + 44),
                "chaku_kaisu_syogai": _chakukaisu6_from_bytes(data, base + 80),
                "chaku_kaisu_jyo": [
                    _chakukaisu6_from_bytes(data, base + 116 + j * 36)
                    for j in range(20)
                ],
                "chaku_kaisu_kyori": [
                    _chakukaisu6_from_bytes(data, base + 836 + k * 36) for k in range(6)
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
            "jockey_name": _extract_string(data, 41, 34).strip() or jockey_cd,  # 位置42
            "jockey_name_phonetic": _extract_string(data, 109, 30).strip()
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
            "deletion_type": del_kubun if del_kubun else None,
            "record_type": header.record_type.strip() or None,
            "license_history": hatu_ki_jyo,
            "race_debut_history": hatu_syori,
            "recent_results": saikin_jyusyo,
            "current_season_record": hon_ruikei,
            "prior_season_record": zen_ruikei,
            "career_record": ruikei,
        }
    except Exception:
        return None


def parse_ch(data: bytes) -> Optional[dict[str, Any]]:
    """
    調教師マスタ（CH）をパースし、trainers 用辞書を返す.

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
    # 調教師マスタ3862バイトフル: crlf 位置3861 まで必要
    if len(data) < 3862:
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
        # 位置194 SexCD, 位置195 TozaiCD, 位置196 Syotai(20)
        gender_cd = _extract_string(data, 193, 1).strip() or None  # 位置194
        belonging_cd = _extract_string(data, 194, 1).strip() or None  # 位置195 TozaiCD
        invitation_area = (
            _extract_string(data, 195, 20).strip() or None
        )  # 位置196 Syotai

        # 最近重賞勝利 SAIKIN_JYUSYO_INFO 3件 各163バイト 位置216
        def _saikin_jyusyo_ch(i: int) -> dict[str, Any]:
            base = 215 + i * 163
            if base + 163 > len(data):
                return {}
            return {
                "race_id": _race_id_from_data(data, base),
                "race_name": _extract_string(data, base + 16, 60).strip() or None,
                "race_name_short_10": _extract_string(data, base + 76, 20).strip()
                or None,
                "race_name_short_6": _extract_string(data, base + 96, 12).strip()
                or None,
                "race_name_short_3": _extract_string(data, base + 108, 6).strip()
                or None,
                "grade_cd": _extract_string(data, base + 114, 1).strip() or None,
                "starter_count": _extract_string(data, base + 115, 2).strip() or None,
                "horse_cd": _extract_string(data, base + 117, 10).strip() or None,
                "horse_name": _extract_string(data, base + 127, 36).strip() or None,
            }

        # 本年・前年・累計成績 HON_ZEN_RUIKEISEI_INFO 3件 各1052バイト 位置705
        def _hon_zen_ruikei_ch(i: int) -> dict[str, Any]:
            base = 704 + i * 1052
            if base + 1052 > len(data):
                return {}
            return {
                "set_year": _extract_string(data, base, 4).strip() or None,
                "total_flat_prize": _parse_int(_extract_string(data, base + 4, 10)),
                "total_steeple_prize": _parse_int(_extract_string(data, base + 14, 10)),
                "total_flat_added_prize": _parse_int(
                    _extract_string(data, base + 24, 10)
                ),
                "total_steeple_added_prize": _parse_int(
                    _extract_string(data, base + 34, 10)
                ),
                "chaku_kaisu_heichi": _chakukaisu6_from_bytes(data, base + 44),
                "chaku_kaisu_syogai": _chakukaisu6_from_bytes(data, base + 80),
                "chaku_kaisu_jyo": [
                    _chakukaisu6_from_bytes(data, base + 116 + j * 36)
                    for j in range(20)
                ],
                "chaku_kaisu_kyori": [
                    _chakukaisu6_from_bytes(data, base + 836 + k * 36) for k in range(6)
                ],
            }

        saikin_jyusyo = [_saikin_jyusyo_ch(i) for i in range(3)]
        hon_ruikei = _hon_zen_ruikei_ch(0)
        zen_ruikei = _hon_zen_ruikei_ch(1)
        ruikei = _hon_zen_ruikei_ch(2)

        return {
            "trainer_cd": trainer_cd.strip(),
            "trainer_name": _extract_string(data, 41, 34).strip()
            or trainer_cd,  # 位置42 ChokyosiName
            "trainer_name_phonetic": _extract_string(data, 75, 30).strip()
            or None,  # 位置76 ChokyosiNameKana
            "trainer_short_name": _extract_string(data, 105, 8).strip()
            or None,  # 位置106 ChokyosiRyakusyo
            "trainer_name_eng": _extract_string(data, 113, 80).strip()
            or None,  # 位置114 ChokyosiNameEng
            "birth_date": _ymd_to_date(birth_ymd) if birth_ymd else None,
            "gender_cd": gender_cd,
            "region_cd": belonging_cd,  # 東西所属＝region_cd
            "belonging_cd": belonging_cd,  # 位置195 TozaiCD
            "invitation_area": invitation_area,
            "issue_date": _ymd_to_date(issue_ymd) if issue_ymd else None,
            "deletion_date": _ymd_to_date(deletion_ymd) if deletion_ymd else None,
            "deletion_type": del_kubun if del_kubun else None,
            "record_type": header.record_type.strip() or None,
            "recent_results": saikin_jyusyo,
            "current_season_record": hon_ruikei,
            "prior_season_record": zen_ruikei,
            "career_record": ruikei,
        }
    except Exception:
        return None


def parse_bn(data: bytes) -> Optional[dict[str, Any]]:
    """
    馬主マスタ（BN）をパースし、owners 用辞書を返す.

    JV_BN_BANUSI 構造体に準拠（477バイト）。JVData_Struct.cs SetDataB:
    BanusiCode(12,6), BanusiName_Co(18,64), BanusiName(82,64), BanusiNameKana(146,50),
    BanusiNameEng(196,100), Fukusyoku(296,60), HonRuikei(356+60*i,60)×2, crlf(476,2).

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
        owner_cd = _extract_string(data, 11, 6).strip()  # 位置12
        if not owner_cd:
            return None
        # 位置18 BanusiName_Co 64, 位置82 BanusiName 64, 位置146 BanusiNameKana 50,
        # 位置196 BanusiNameEng 100, 位置296 Fukusyoku 60
        owner_name_co = _extract_string(data, 17, 64).strip() if len(data) >= 81 else ""
        owner_name = _extract_string(data, 81, 64).strip() or owner_cd
        owner_name_kana = (
            _extract_string(data, 145, 50).strip() if len(data) >= 195 else ""
        )
        owner_name_eng = (
            _extract_string(data, 195, 100).strip() if len(data) >= 295 else ""
        )
        racing_colors = (
            _extract_string(data, 295, 60).strip() if len(data) >= 355 else ""
        )
        # 本年・累計成績 HonRuikei 356, 416 各60バイト（1段ネストなし）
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
        return out
    except Exception:
        return None


def _parse_sei_ruikei_info(chunk: bytes) -> dict[str, Any]:
    """
    SEI_RUIKEI_INFO（60バイト）をパースする.

    JVData_Struct.cs: SetYear(1,4), HonSyokinTotal(5,10), FukaSyokin(15,10),
    ChakuKaisu(25+6*i,6) x6。0-based: 0-4, 4-14, 14-24, 24-60.
    キーは英語。着回数→本賞金→付加賞金の順。
    """
    if len(chunk) < 60:
        return {}
    return {
        "set_year": _extract_string(chunk, 0, 4).strip() or None,
        "finish_count": [
            _extract_string(chunk, 24 + 6 * i, 6).strip() or None for i in range(6)
        ],
        "main_prize_total": _extract_string(chunk, 4, 10).strip() or None,
        "additional_prize_total": _extract_string(chunk, 14, 10).strip() or None,
    }


def parse_br(data: bytes, *, use_old_format: bool = False) -> Optional[dict[str, Any]]:
    """
    生産者マスタ（BR）をパースし、breeders 用辞書を返す.

    JV_BR_BREEDER 構造体に準拠。DIFF（旧フォーマット）では生産者コードが5バイト。
    DIFN（2023年8月以降）では8バイトに拡張。オフセットは JVData_Struct.cs に基づく（1-based→0-based）。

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
        # 生産者コード: 位置12、旧5/新8バイト。DBはVARCHAR(5)なので先頭5文字
        breeder_cd_len = 5 if use_old_format else 8
        breeder_cd_raw = _extract_string(data, 11, breeder_cd_len)
        breeder_cd = breeder_cd_raw.strip()[:5] if breeder_cd_raw else ""
        if not breeder_cd:
            return None
        # 名称・住所（JV: 20/72, 92/72, 164/72, 236/168, 404/20）
        breeder_name_co = (
            _extract_string(data, 19, 72).strip() if len(data) >= 91 else ""
        )
        breeder_name = _extract_string(data, 91, 72).strip() or breeder_cd
        breeder_name_kana = (
            _extract_string(data, 163, 72).strip() if len(data) >= 235 else ""
        )
        breeder_name_eng = (
            _extract_string(data, 235, 168).strip() if len(data) >= 403 else ""
        )
        address = _extract_string(data, 403, 20).strip() if len(data) >= 423 else ""
        # 本年・累計成績（HonRuikei: 424, 484 各60バイト）1段ネストなしで hon_ruikei / ruikei に分離
        hon_ruikei_obj: dict[str, Any] | None = None
        ruikei_obj: dict[str, Any] | None = None
        if len(data) >= 544:
            for i in range(2):
                off = 423 + 60 * i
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
        return out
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
            "training_course_cd": None,
            "track_direction": None,
            "lap_times": lap_times_json if lap_times_json else None,
            "furlong_4_time": furlong_4_time,
            "lap_1_time": lap_1_time,
            "source_type": "HC",
            "track_condition": None,
            "evaluation_rank": None,
            "training_comment": None,
            "race_id": None,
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
        training_course_cd = (
            course_raw if course_raw in ("0", "1", "2", "3", "4") else None
        )
        course_type = "WOOD"
        track_direction = _extract_string(data, 35, 1).strip() or None
        # BabaAround（馬場周り、1-based 36）を track_condition にも投入（JV_WC_WOOD）
        track_condition = _extract_string(data, 35, 1).strip() or None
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
            "training_course_cd": training_course_cd,
            "track_direction": track_direction,
            "lap_times": lap_times_json if lap_times_json else None,
            "furlong_4_time": furlong_4_time,
            "lap_1_time": lap_1_time,
            "source_type": "WC",
            "track_condition": track_condition,
            "evaluation_rank": None,
            "training_comment": None,
            "race_id": None,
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
                "odds_type": "win",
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
                "odds_type": "place",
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
                "odds_type": "quinella_bracket",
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
                "odds_type": "quinella",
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
                "odds_type": "exacta",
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
                "odds_type": "trio",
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
                "odds_type": "trifecta",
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
        ("win", 3, 102, 13),
        ("place", 5, 141, 13),
        ("quinella_bracket", 3, 206, 13),
        ("quinella", 3, 245, 16),
        ("wide", 7, 293, 16),
        ("exacta", 6, 453, 16),
        ("trio", 3, 549, 18),
        ("trifecta", 6, 603, 19),
    ]
    for payout_type, count, start, size in types_and_ranges:
        for i in range(count):
            base = start + size * i
            if base + size > len(data):
                break
            if size == 13:
                umaban = _extract_string(data, base, 2).strip()
                pay = _extract_string(data, base + 2, 9).strip()
                if payout_type == "quinella_bracket" and len(umaban) >= 2:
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
    for ticket_type, start in [("win", 83), ("place", 503)]:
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
                "ticket_type": "trifecta",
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


def parse_dm(data: bytes) -> Optional[dict[str, Any]]:
    """
    タイム型データマイニング予想（DM / JV_DM_INFO）をパースする.

    JVData_Struct.cs JV_DM_INFO: head(11), RACE_ID(16), MakeHM(4), DMInfo[18](15*18), crlf(2)=303B.
    DM_INFO: Umaban(2), DMTime(5), DMGosaP(4), DMGosaM(4)=15B. オフセットは 1-based のため 0-based では position-1.
    """
    if len(data) < 303:
        if len(data) >= 11:
            header = RECORD_ID.from_bytes(data, 0)
            if header.record_spec == "DM":
                race_id = _race_id_from_data(data, 11)
                logger.warning(
                    "DMレコードのデータが途中で切れています: race_id=%s, 期待=303バイト, 実際=%sバイト",
                    race_id or "不明",
                    len(data),
                )
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "DM":
        return None
    race_id = _race_id_from_data(data, 11)
    if not race_id:
        return None
    record_type = (header.record_type or "").strip() or "1"
    make_ymd = header.make_date
    made_date = (
        _ymd_to_date(
            (make_ymd.year or "") + (make_ymd.month or "") + (make_ymd.day or "")
        )
        if make_ymd
        else None
    )
    made_hm = _extract_string(data, 27, 4) if len(data) >= 31 else ""
    entries: List[dict[str, Any]] = []
    for i in range(18):
        # JV-Data構造体定義: DMInfo[i].SetDataB(MidB2B(ref bBuff, 32 + (15 * i), 15));
        # MidB2Bは1-basedなので、0-basedでは 31 + (15 * i)
        off = 31 + i * 15
        if off + 15 > len(data):
            logger.warning(
                "DMレコードのデータが途中で切れています: race_id=%s, 期待=18頭分, 実際=%s頭分まで読めました",
                race_id,
                i,
            )
            break
        # 馬番は2バイトの文字列として格納されている（JV-Data仕様）
        # DMInfo[i]は15バイトで、その中でUmabanは1バイト目から2バイト（1-basedなので0-basedでは0から2バイト）
        # オフセット: 32 + i * 15 がDMInfo[i]の開始位置
        umaban_bytes = data[off : off + 2]
        umaban_s = _extract_string(data, off, 2).strip()

        # まず文字列として解釈を試みる（JV-Data仕様では文字列）
        horse_number = None
        if umaban_s and umaban_s.isdigit():
            horse_number = int(umaban_s)
            # 馬番が1-18の範囲外の場合、無効とする
            if horse_number < 1 or horse_number > 18:
                # 範囲外の場合は、バイト列を数値として解釈を試みる（リトルエンディアン）
                if len(umaban_bytes) == 2:
                    horse_number_val = int.from_bytes(umaban_bytes, byteorder="little")
                    if 1 <= horse_number_val <= 18:
                        horse_number = horse_number_val
                    else:
                        # ビッグエンディアンでも試す
                        horse_number_val_be = int.from_bytes(
                            umaban_bytes, byteorder="big"
                        )
                        if 1 <= horse_number_val_be <= 18:
                            horse_number = horse_number_val_be

                # それでも範囲外の場合は、無効とする
                if horse_number is None or horse_number < 1 or horse_number > 18:
                    continue
        else:
            # 文字列として解釈できない場合、バイト列を数値として解釈を試みる（リトルエンディアン）
            if len(umaban_bytes) == 2:
                horse_number_val = int.from_bytes(umaban_bytes, byteorder="little")
                if 1 <= horse_number_val <= 18:
                    horse_number = horse_number_val
                else:
                    # ビッグエンディアンでも試す
                    horse_number_val_be = int.from_bytes(umaban_bytes, byteorder="big")
                    if 1 <= horse_number_val_be <= 18:
                        horse_number = horse_number_val_be

            # それでも解釈できない場合は、無効とする
            if horse_number is None:
                continue
        dm_time = _extract_string(data, off + 2, 5)
        dm_error_plus = _extract_string(data, off + 7, 4)
        dm_error_minus = _extract_string(data, off + 11, 4)
        if not dm_time and not dm_error_plus and not dm_error_minus:
            continue
        entries.append(
            {
                "race_id": race_id,
                "horse_number": horse_number,
                "record_type": record_type,
                "dm_time": dm_time or None,
                "dm_error_plus": dm_error_plus or None,
                "dm_error_minus": dm_error_minus or None,
                "made_date": made_date,
                "made_hm": made_hm or None,
            }
        )
    return {
        "record_spec": "DM",
        "race_id": race_id,
        "record_type": record_type,
        "made_date": made_date,
        "made_hm": made_hm,
        "entries": entries,
    }


def parse_tm(data: bytes) -> Optional[dict[str, Any]]:
    """
    対戦型データマイニング予想（TM / JV_TM_INFO）をパースする.

    JVData_Struct.cs JV_TM_INFO: head(11), RACE_ID(16), MakeHM(4), TMInfo[18](6*18), crlf(2)=141B.
    TM_INFO: Umaban(2), TMScore(4)=6B.
    """
    if len(data) < 141:
        if len(data) >= 11:
            header = RECORD_ID.from_bytes(data, 0)
            if header.record_spec == "TM":
                race_id = _race_id_from_data(data, 11)
                logger.warning(
                    "TMレコードのデータが途中で切れています: race_id=%s, 期待=141バイト, 実際=%sバイト",
                    race_id or "不明",
                    len(data),
                )
        return None
    header = RECORD_ID.from_bytes(data, 0)
    if header.record_spec != "TM":
        return None
    race_id = _race_id_from_data(data, 11)
    if not race_id:
        return None
    record_type = (header.record_type or "").strip() or "1"
    make_ymd = header.make_date
    made_date = (
        _ymd_to_date(
            (make_ymd.year or "") + (make_ymd.month or "") + (make_ymd.day or "")
        )
        if make_ymd
        else None
    )
    made_hm = _extract_string(data, 27, 4) if len(data) >= 31 else ""
    entries: List[dict[str, Any]] = []
    for i in range(18):
        # JV-Data構造体定義: TMInfo[i].SetDataB(MidB2B(ref bBuff, 32 + (6 * i), 6));
        # MidB2Bは1-basedなので、0-basedでは 31 + (6 * i)
        off = 31 + i * 6
        if off + 6 > len(data):
            logger.warning(
                "TMレコードのデータが途中で切れています: race_id=%s, 期待=18頭分, 実際=%s頭分まで読めました",
                race_id,
                i,
            )
            break
        # 馬番は2バイトの文字列として格納されている（JV-Data仕様）
        # TMInfo[i]は6バイトで、その中でUmabanは1バイト目から2バイト（1-basedなので0-basedでは0から2バイト）
        # オフセット: 32 + i * 6 がTMInfo[i]の開始位置
        umaban_bytes = data[off : off + 2]
        umaban_s = _extract_string(data, off, 2).strip()

        # まず文字列として解釈を試みる（JV-Data仕様では文字列）
        horse_number = None
        if umaban_s and umaban_s.isdigit():
            horse_number = int(umaban_s)
            # 馬番が1-18の範囲外の場合、無効とする
            if horse_number < 1 or horse_number > 18:
                # 範囲外の場合は、バイト列を数値として解釈を試みる（リトルエンディアン）
                if len(umaban_bytes) == 2:
                    horse_number_val = int.from_bytes(umaban_bytes, byteorder="little")
                    if 1 <= horse_number_val <= 18:
                        horse_number = horse_number_val
                    else:
                        # ビッグエンディアンでも試す
                        horse_number_val_be = int.from_bytes(
                            umaban_bytes, byteorder="big"
                        )
                        if 1 <= horse_number_val_be <= 18:
                            horse_number = horse_number_val_be

                # それでも範囲外の場合は、無効とする
                if horse_number is None or horse_number < 1 or horse_number > 18:
                    continue
        else:
            # 文字列として解釈できない場合、バイト列を数値として解釈を試みる（リトルエンディアン）
            if len(umaban_bytes) == 2:
                horse_number_val = int.from_bytes(umaban_bytes, byteorder="little")
                if 1 <= horse_number_val <= 18:
                    horse_number = horse_number_val
                else:
                    # ビッグエンディアンでも試す
                    horse_number_val_be = int.from_bytes(umaban_bytes, byteorder="big")
                    if 1 <= horse_number_val_be <= 18:
                        horse_number = horse_number_val_be

            # それでも解釈できない場合は、無効とする
            if horse_number is None:
                continue
        tm_score = _extract_string(data, off + 2, 4)
        if not tm_score:
            continue
        entries.append(
            {
                "race_id": race_id,
                "horse_number": horse_number,
                "record_type": record_type,
                "tm_score": tm_score,
                "made_date": made_date,
                "made_hm": made_hm or None,
            }
        )
    return {
        "record_spec": "TM",
        "race_id": race_id,
        "record_type": record_type,
        "made_date": made_date,
        "made_hm": made_hm,
        "entries": entries,
    }


def parse_rc(data: bytes) -> Optional[dict[str, Any]]:
    """
    レコードマスタ（RC / JV_RC_RECORD）をパースし、course_records 用辞書を返す。

    JVData_Struct.cs JV_RC_RECORD（501バイト）に準拠。1-based オフセットを 0-based に変換。
    データ区分が '0'（削除）または RecKubun が '3'/'4'（参考・備考）の場合は None を返す。

    Returns:
        course_records 用キー名の辞書。record_spec "RC" を含む。スキップ時は None。
    """
    if len(data) < 107:
        return None
    if _extract_string(data, 0, 2) != "RC":
        return None
    data_kubun = _extract_string(data, 2, 1).strip()
    if data_kubun == "0":
        return None
    # RACE_ID at offset 12, 16 bytes → course_cd at 20,2; set_race_id, set_date
    course_cd = _extract_string(data, 20, 2).strip()
    if not course_cd:
        return None
    set_race_id = _race_id_from_data(data, 12)
    set_date_str = _race_date_from_data(data, 12)
    set_date = set_date_str  # YYYY-MM-DD のまま（DB は DATE で受け取る）
    kyori_s = _extract_string(data, 95, 4).strip()
    distance = _parse_int(kyori_s) if kyori_s else None
    if distance is None:
        return None
    track_cd = _extract_string(data, 99, 2).strip() or None
    rec_kubun = _extract_string(data, 101, 1).strip()
    if rec_kubun not in ("1", "2"):
        return None
    record_type = rec_kubun
    rec_time = _extract_string(data, 102, 4).strip() or None
    return {
        "record_spec": "RC",
        "course_cd": course_cd,
        "track_cd": track_cd or "",
        "distance": distance,
        "record_type": record_type,
        "record_time": rec_time,
        "set_race_id": set_race_id,
        "set_date": set_date,
    }


def parse_record(
    data: bytes,
    *,
    masters_format: Optional[Literal["old", "new"]] = None,
) -> Optional[dict[str, Any]]:
    """
    レコード種別（record_spec）に応じて適切なパーサを呼び、辞書を返す.

    RA/SE/UM/KS/CH/BN/BR/CS/RC を判別し、対応するパーサを実行する。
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
    if record_spec == "RC":
        out = parse_rc(data)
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
    if record_spec == "DM":
        return parse_dm(data)
    if record_spec == "TM":
        return parse_tm(data)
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
        record_type = header.record_type.strip() or None
        # race_id 辞書（race_date 算出用）
        year = race_id.year
        month_day = race_id.month_day
        jyo_cd = race_id.jyo_cd
        kaiji = race_id.kaiji
        nichiji = race_id.nichiji
        race_num = race_id.race_num

        # 0-based: JV_Data_Byte_Position - 1（馬毎レース情報555バイト仕様）
        bracket_number = _extract_string(data, 27, 1)  # 28
        horse_number_str = _extract_string(data, 28, 2)  # 29
        horse_cd = _extract_string(data, 30, 10).strip()  # 31
        if not horse_cd:
            return None
        horse_name = _extract_string(data, 40, 36).strip()  # 41
        horse_symbol_cd = _extract_string(data, 76, 2).strip() or None  # 77 KigoCD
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
        impost_weight_str = _extract_string(
            data, 288, 3
        ).strip()  # 289 Futan 3 bytes（単位0.1kg）
        impost_weight_before = _extract_string(data, 291, 3).strip() or None  # 292
        blinker = _extract_string(data, 294, 1).strip() or None  # 295
        jockey_cd = _extract_string(data, 296, 5).strip() or None  # 297
        jockey_cd_before = _extract_string(data, 301, 5).strip() or None  # 302
        jockey_short_name = _extract_string(data, 306, 8).strip() or None  # 307
        jockey_name_before = _extract_string(data, 314, 8).strip() or None  # 315
        apprentice_cd = _extract_string(data, 322, 1).strip() or None  # 323
        apprentice_cd_before = _extract_string(data, 323, 1).strip() or None  # 324
        body_weight_str = (
            _extract_string(data, 324, 3).strip() or None
        )  # 325 馬体重（kg）
        weight_diff_sign = _extract_string(data, 327, 1).strip() or None  # 328
        weight_diff_str = _extract_string(data, 328, 3).strip() or None  # 329
        exception_cd = _extract_string(data, 331, 1).strip() or "0"  # 332
        post_finish_order_str = _extract_string(data, 332, 2)  # 333 入線順位
        post_final_position_str = _extract_string(data, 334, 2)  # 335 確定着順
        post_dead_heat_type = _extract_string(data, 336, 1).strip() or None  # 337
        post_dead_heat_count_str = _extract_string(data, 337, 1)  # 338
        post_time = _extract_string(data, 338, 4).strip() or None  # 339
        post_margin_cd = _extract_string(data, 342, 3).strip() or None  # 343
        post_margin_plus_cd = _extract_string(data, 345, 3).strip() or None  # 346
        post_margin_plus_plus_cd = _extract_string(data, 348, 3).strip() or None  # 349
        post_position_1c_str = _extract_string(data, 351, 2)  # 352
        post_position_2c_str = _extract_string(data, 353, 2)  # 354
        post_position_3c_str = _extract_string(data, 355, 2)  # 356
        post_position_4c_str = _extract_string(data, 357, 2)  # 358
        odds_str = _extract_string(data, 359, 4).strip()  # 360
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

        body_weight = _int(body_weight_str or "")
        weight_diff = _int(weight_diff_str or "")

        post_winner_info = None
        post_time_diff_sec = None
        post_record_update_type = None
        dm_type = None
        dm_time = None
        dm_error_plus = None
        dm_error_minus = None
        dm_rank = None
        running_style_type = None
        if len(data) >= 554:
            chakumuma_list: List[dict[str, Any]] = []
            for i in range(3):
                base = 393 + 46 * i
                ketto = _extract_string(data, base, 10).strip() or None
                bamei = _extract_string(data, base + 10, 36).strip() or None
                chakumuma_list.append({"horse_cd": ketto, "horse_name": bamei})
            post_winner_info = chakumuma_list
            post_time_diff_sec_str = _extract_string(
                data, 531, 4
            ).strip()  # 532 TimeDiff
            post_record_update_type = (
                _extract_string(data, 535, 1).strip() or None
            )  # 536
            dm_type = _extract_string(data, 536, 1).strip() or None  # 537
            dm_time = _extract_string(data, 537, 5).strip() or None  # 538
            dm_error_plus = _extract_string(data, 542, 4).strip() or None  # 543
            dm_error_minus = _extract_string(data, 546, 4).strip() or None  # 547
            dm_rank = _int(_extract_string(data, 550, 2))  # 551
            running_style_type = _extract_string(data, 552, 1).strip() or None  # 553
            if post_time_diff_sec_str:
                try:
                    v = float(post_time_diff_sec_str)
                    post_time_diff_sec = round(v / 10.0, 1)
                except ValueError:
                    pass

        return {
            "race_id": {
                "year": year,
                "month_day": month_day,
                "jyo_cd": jyo_cd,
                "kaiji": kaiji,
                "nichiji": nichiji,
                "race_num": race_num,
            },
            "record_type": record_type,
            "horse_cd": horse_cd,
            "bracket_number": _int(bracket_number),
            "horse_number": _int(horse_number_str),
            "horse_name": horse_name or None,
            "horse_sex_cd": horse_sex_cd,
            "horse_age": _int(horse_age_str),
            "breed_cd": breed_cd,
            "coat_color_cd": coat_color_cd,
            "horse_symbol_cd": horse_symbol_cd,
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
            "body_weight": body_weight,
            "weight_diff_sign": weight_diff_sign,
            "weight_diff": weight_diff,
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
            "post_winner_info": post_winner_info,
            "post_winner_horse_cd": (
                post_winner_info[0]["horse_cd"]
                if post_winner_info and len(post_winner_info) > 0
                else None
            ),
            "post_time_diff_sec": post_time_diff_sec,
            "post_record_update_type": post_record_update_type,
            "dm_type": dm_type,
            "dm_time": dm_time,
            "dm_error_plus": dm_error_plus,
            "dm_error_minus": dm_error_minus,
            "dm_rank": dm_rank,
            "running_style_type": running_style_type,
        }
    except Exception:
        return None
