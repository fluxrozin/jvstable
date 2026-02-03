"""JV-Data パーサー共通モジュール.

共通の dataclass とユーティリティ関数を提供する。
全パース処理は docs/database/materials/JVData_Struct.cs の構造体定義に基づく。
C# の MidB2B/MidB2S は開始位置が 1-based（bSt - 1 で 0-based に変換）のため、
配列・フィールドの開始オフセットは「C# の position - 1」を 0-based として使用する。
"""

import logging
from dataclasses import dataclass
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass
class YMD:
    """年月日構造体."""

    year: str = ""
    month: str = ""
    day: str = ""

    @classmethod
    def from_bytes(cls, data: bytes, offset: int = 0) -> "YMD":
        """バイト配列から年月日を抽出."""
        year = extract_string(data, offset, 4)
        month = extract_string(data, offset + 4, 2)
        day = extract_string(data, offset + 6, 2)
        return cls(year=year, month=month, day=day)


@dataclass
class HMS:
    """時分秒構造体."""

    hour: str = ""
    minute: str = ""
    second: str = ""

    @classmethod
    def from_bytes(cls, data: bytes, offset: int = 0) -> "HMS":
        """バイト配列から時分秒を抽出."""
        hour = extract_string(data, offset, 2)
        minute = extract_string(data, offset + 2, 2)
        second = extract_string(data, offset + 4, 2)
        return cls(hour=hour, minute=minute, second=second)


@dataclass
class RECORD_ID:
    """レコードヘッダ構造体."""

    record_spec: str = ""  # レコード種別（2バイト）
    record_type: str = ""  # データ区分（1バイト、DataKubun）
    make_date: Optional[YMD] = None  # データ作成年月日（8バイト）

    @classmethod
    def from_bytes(cls, data: bytes, offset: int = 0) -> "RECORD_ID":
        """バイト配列からレコードヘッダを抽出."""
        record_spec = extract_string(data, offset, 2)
        record_type = extract_string(data, offset + 2, 1)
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
        """バイト配列からレース識別情報を抽出."""
        year = extract_string(data, offset, 4)
        month_day = extract_string(data, offset + 4, 4)
        jyo_cd = extract_string(data, offset + 8, 2)
        kaiji = extract_string(data, offset + 10, 2)
        nichiji = extract_string(data, offset + 12, 2)
        race_num = extract_string(data, offset + 14, 2)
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
        """バイト配列からレース情報を抽出."""
        youbi_cd = extract_string(data, offset, 1)
        toku_num = extract_string(data, offset + 1, 4)
        hondai = extract_string(data, offset + 5, 60)
        fukudai = extract_string(data, offset + 65, 60)
        kakko = extract_string(data, offset + 125, 60)
        hondai_eng = extract_string(data, offset + 185, 120)
        fukudai_eng = extract_string(data, offset + 305, 120)
        kakko_eng = extract_string(data, offset + 425, 120)
        ryakusyo10 = extract_string(data, offset + 545, 20)
        ryakusyo6 = extract_string(data, offset + 565, 12)
        ryakusyo3 = extract_string(data, offset + 577, 6)
        kubun = extract_string(data, offset + 583, 1)
        nkai = extract_string(data, offset + 584, 3)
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


def extract_string(data: bytes, offset: int, length: int) -> str:
    """バイト配列から文字列を抽出（Shift-JISエンコーディング）.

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


def extract_bytes(data: bytes, offset: int, length: int) -> bytes:
    """バイト配列の一部を抽出.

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
    """レコードヘッダをパース.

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


def ymd_to_date(ymd_str: str) -> Optional[str]:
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


def race_id_from_data(data: bytes, offset: int = 11) -> Optional[str]:
    """data の offset から RACE_ID（16バイト）を読み、12文字の race_id を返す."""
    if offset + 16 > len(data):
        return None
    year = extract_string(data, offset, 4)
    jyo_cd = extract_string(data, offset + 8, 2)
    kaiji = extract_string(data, offset + 10, 2).zfill(2)
    nichiji = extract_string(data, offset + 12, 2).zfill(2)
    race_num = extract_string(data, offset + 14, 2).zfill(2)
    if not all([year, jyo_cd]):
        return None
    return f"{year}{jyo_cd}{kaiji}{nichiji}{race_num}"


def race_date_from_data(data: bytes, offset: int = 11) -> Optional[str]:
    """data の offset から RACE_ID の年月日を YYYY-MM-DD で返す."""
    if offset + 8 > len(data):
        return None
    year = extract_string(data, offset, 4)
    month_day = extract_string(data, offset + 4, 4)
    return ymd_to_date(year + month_day) if year and month_day else None


def race_date_from_record_data(data: bytes) -> Optional[str]:
    """レコード先頭が RA/SE の場合に race_id から日付 YYYY-MM-DD を返す."""
    if len(data) < 13:
        return None
    spec = extract_string(data, 0, 2)
    if spec not in ("RA", "SE"):
        return None
    return race_date_from_data(data, 11)


def odds_jv_to_float(s: Optional[str]) -> Optional[float]:
    """JV-Data オッズ（10倍値の文字列）を倍率に変換."""
    if s is None or not str(s).strip():
        return None
    try:
        v = float(str(s).strip())
        return round(v / 10.0, 2) if v >= 0 else None
    except (ValueError, TypeError):
        return None


def parse_int(s: Optional[str]) -> Optional[int]:
    """文字列を int に変換。空・非数字は None."""
    if s is None or not str(s).strip():
        return None
    try:
        return int(str(s).strip())
    except (ValueError, TypeError):
        return None


def chakukaisu3_from_bytes(data: bytes, offset: int) -> list[int]:
    """CHAKUKAISU3_INFO 18バイト（6要素×3バイト）を [1着,2着,3着,4着,5着,着外] のリストで返す."""
    if offset + 18 > len(data):
        return [0, 0, 0, 0, 0, 0]
    return [parse_int(extract_string(data, offset + i * 3, 3)) or 0 for i in range(6)]


def chakukaisu6_from_bytes(data: bytes, offset: int) -> list[int]:
    """CHAKUKAISU6_INFO 36バイト（6要素×6バイト）を [1着〜5着,着外] のリストで返す."""
    if offset + 36 > len(data):
        return [0, 0, 0, 0, 0, 0]
    return [parse_int(extract_string(data, offset + i * 6, 6)) or 0 for i in range(6)]
