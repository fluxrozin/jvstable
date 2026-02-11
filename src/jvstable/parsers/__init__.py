"""JV-Data パーサーパッケージ.

共通ユーティリティ、データクラス、およびレコード種別ごとのパーサーを提供する。

主要エントリポイント:
- parse_record: レコード種別に応じて適切なパーサを呼び出すディスパッチャ

パーサーモジュール:
- races: parse_race_record (RA), parse_se (SE)
- masters: parse_um (UM), parse_ks (KS), parse_ch (CH), parse_bn (BN), parse_br (BR)
- training: parse_hc (HC), parse_wc (WC)
- courses: parse_cs (CS), parse_rc (RC)
- odds: parse_o1-o6 (O1-O6), parse_hr (HR), parse_h1 (H1), parse_h6 (H6)
- mining: parse_dm (DM), parse_tm (TM)
- stats: parse_ck (CK)
- _common: 共通 dataclass とユーティリティ
"""

from typing import Any, Literal, Optional, Union

from jvstable.parsers._common import (
    HMS,
    RACE_ID,
    RACE_INFO,
    RECORD_ID,
    YMD,
    chakukaisu3_from_bytes,
    chakukaisu6_from_bytes,
    extract_bytes,
    extract_string,
    odds_jv_to_float,
    parse_int,
    parse_record_header,
    race_date_from_data,
    race_date_from_record_data,
    race_id_from_data,
    ymd_to_date,
)
from jvstable.parsers.breeding import parse_hn
from jvstable.parsers.courses import parse_cs, parse_rc
from jvstable.parsers.masters import (
    parse_bn,
    parse_br,
    parse_ch,
    parse_ks,
    parse_um,
)
from jvstable.parsers.mining import parse_dm, parse_tm
from jvstable.parsers.odds import (
    parse_h1,
    parse_h6,
    parse_hr,
    parse_o1,
    parse_o2,
    parse_o3,
    parse_o4,
    parse_o5,
    parse_o6,
)
from jvstable.parsers.races import parse_jg, parse_race_record, parse_se
from jvstable.parsers.schedule import parse_ys
from jvstable.parsers.speed_report import (
    parse_av,
    parse_cc,
    parse_jc,
    parse_tc,
    parse_we,
    parse_wh,
)
from jvstable.parsers.stats import parse_ck
from jvstable.parsers.training import parse_hc, parse_wc

__all__ = [
    # Main dispatcher
    "parse_record",
    # Dataclasses
    "YMD",
    "HMS",
    "RECORD_ID",
    "RACE_ID",
    "RACE_INFO",
    # Utilities
    "extract_string",
    "extract_bytes",
    "parse_record_header",
    "ymd_to_date",
    "race_id_from_data",
    "race_date_from_data",
    "race_date_from_record_data",
    "odds_jv_to_float",
    "parse_int",
    "chakukaisu3_from_bytes",
    "chakukaisu6_from_bytes",
    # Parsers - Races
    "parse_race_record",
    "parse_se",
    "parse_jg",
    # Parsers - Masters
    "parse_um",
    "parse_ks",
    "parse_ch",
    "parse_bn",
    "parse_br",
    # Parsers - Breeding (HN)
    "parse_hn",
    # Parsers - Training
    "parse_hc",
    "parse_wc",
    # Parsers - Courses
    "parse_cs",
    "parse_rc",
    # Parsers - Odds
    "parse_o1",
    "parse_o2",
    "parse_o3",
    "parse_o4",
    "parse_o5",
    "parse_o6",
    "parse_hr",
    "parse_h1",
    "parse_h6",
    # Parsers - Mining
    "parse_dm",
    "parse_tm",
    # Parsers - Schedule (YS)
    "parse_ys",
    # Parsers - Speed report (realtime / 0B11/0B14/0B20)
    "parse_wh",
    "parse_we",
    "parse_av",
    "parse_jc",
    "parse_tc",
    "parse_cc",
    # Parsers - Stats (CK)
    "parse_ck",
]


def parse_record(
    data: Union[bytes, str],
    *,
    masters_format: Optional[Literal["old", "new"]] = None,
) -> Optional[dict[str, Any]]:
    """レコード種別（record_spec）に応じて適切なパーサを呼び、辞書を返す.

    RA/SE/UM/KS/CH/BN/BR/CS/RC/HC/WC/O1-O6/HR/H1/H6/DM/TM/JG/CK を判別し、対応するパーサを実行する。
    未対応の record_spec の場合は None を返す。
    masters_format が指定された場合、UM/BR のパース方法を切り替える。
    DIFF の BR/UM は旧フォーマットのため read_loop でスキップし、DIFN のみ処理する。
    そのため masters_format は通常 None で呼ばれる。

    Args:
        data: レコードデータ。str（JVRead 由来の BSTR 文字列）または
              bytes（Shift-JIS バイト列）を受け付ける。
              str の場合は内部で cp932 エンコードして bytes に変換してからパースする。
        masters_format: None で 8 バイト生産者コード（DIFN）でパースする。
                        "old" は非推奨（旧フォーマット、DIFF の BR/UM は read_loop でスキップ）。

    Returns:
        パース結果の辞書。record_spec を含む。未対応時は None。
    """
    # str（JVRead 由来の BSTR）→ bytes 変換
    if isinstance(data, str):
        data = data.encode("cp932", errors="replace")
    if len(data) < 3:
        return None
    record_spec = extract_string(data, 0, 2)
    use_old_format = masters_format == "old"
    if record_spec == "RA":
        return parse_race_record(data)
    if record_spec == "SE":
        out = parse_se(data)
        if out is not None:
            out["record_spec"] = "SE"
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
    if record_spec == "CS":
        out = parse_cs(data)
        if out is not None:
            out["record_spec"] = "CS"
        return out
    if record_spec == "RC":
        return parse_rc(data)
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
    if record_spec == "WH":
        return parse_wh(data)
    if record_spec == "WE":
        return parse_we(data)
    if record_spec == "AV":
        return parse_av(data)
    if record_spec == "JC":
        return parse_jc(data)
    if record_spec == "TC":
        return parse_tc(data)
    if record_spec == "CC":
        return parse_cc(data)
    if record_spec == "JG":
        out = parse_jg(data)
        return out
    if record_spec == "HN":
        return parse_hn(data)
    if record_spec == "YS":
        return parse_ys(data)
    if record_spec == "CK":
        return parse_ck(data)
    return None
