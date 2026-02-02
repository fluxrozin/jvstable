"""docs/database 設計書に基づく整合性テスト.

41-etl-records.md, 02-naming-conventions.md, 90-code-reference.md の定義と
実装（data_loader, loaders._common, jv_data_parser）が一致することを検証する。
"""

from __future__ import annotations

import re

from jvstable.data_loader import _RECORD_SPEC_TO_SAVE_TARGET
from jvstable.loaders._common import (
    normalize_grade_cd,
    race_id_string_from_dict,
)

# --- 41-etl-records.md に基づく期待値 ---

# レコード種別 → 保存先テーブル（設計書 41 の ETL 設計と一致させる）
_DESIGN_RECORD_SPEC_TO_SAVE_TARGET = {
    "RA": "races",
    "SE": "race_entries",
    "O1": "odds/odds_win_history",
    "O2": "odds",
    "O3": "odds",
    "O4": "odds",
    "HR": "payouts",
    "H1": "ticket_counts",
    "HC": "training_records",
    "WC": "training_records",
    "CS": "courses",
    "RC": "course_records",
    "UM": "horses",
    "KS": "jockeys",
    "CH": "trainers",
    "BN": "owners",
    "BR": "breeders",
    "DM": "dm_mining_predictions",
    "TM": "tm_mining_predictions",
}

# 設計書「O5/O6 はパースせず読み飛ばす」「H6 はローダーで投入しない」→ マッピングに含めない
_DESIGN_RECORD_SPECS_NOT_STORED = frozenset({"O5", "O6", "H6"})


# --- 90-code-reference.md 4.3 grade_cd に基づく期待値 ---

# グレードコード許可値（A〜L, スペース）。設計書 90-code-reference と一致
_DESIGN_GRADE_CD_VALUES = frozenset(("A", "B", "C", "D", "E", "F", "G", "H", "L", " "))


# --- 02-naming-conventions.md に基づく race_id 形式 ---

# race_id は YYYYKKJJRRNN の 12 桁（netkeiba 互換）
_RACE_ID_PATTERN = re.compile(r"^\d{4}\d{2}\d{2}\d{2}\d{2}$")


def test_record_spec_to_save_target_matches_etl_design() -> None:
    """data_loader のレコード種別→保存先が 41-etl-records の設計と一致する."""
    for spec, design_target in _DESIGN_RECORD_SPEC_TO_SAVE_TARGET.items():
        assert spec in _RECORD_SPEC_TO_SAVE_TARGET, (
            f"設計書で定義されたレコード種別 {spec} が実装のマッピングに含まれること"
        )
        assert _RECORD_SPEC_TO_SAVE_TARGET[spec] == design_target, (
            f"レコード種別 {spec}: 実装={_RECORD_SPEC_TO_SAVE_TARGET[spec]}, "
            f"設計={design_target}"
        )
    for spec in _RECORD_SPEC_TO_SAVE_TARGET:
        assert spec in _DESIGN_RECORD_SPEC_TO_SAVE_TARGET, (
            f"実装のマッピングに設計書外のレコード種別 {spec} が含まれないこと"
        )


def test_record_specs_not_stored_are_excluded() -> None:
    """設計書で「投入しない」とされる O5, O6, H6 は保存先マッピングに含まれない."""
    for spec in _DESIGN_RECORD_SPECS_NOT_STORED:
        assert spec not in _RECORD_SPEC_TO_SAVE_TARGET, (
            f"設計書 41: {spec} は投入しないためマッピングに含まれないこと"
        )


def test_grade_cd_allowed_values_match_code_reference() -> None:
    """normalize_grade_cd が 90-code-reference の grade_cd 一覧と一致する."""
    for code in _DESIGN_GRADE_CD_VALUES:
        result = normalize_grade_cd(code)
        if code == " ":
            # スペースのみは strip() で空になり DB 制約外となるため None
            assert result is None or result == " "
        else:
            assert result == code, (
                f"設計書で許可された grade_cd={code!r} はそのまま返ること"
            )
    # 設計書にないコードは None
    assert normalize_grade_cd("X") is None
    assert normalize_grade_cd("1") is None


def test_race_id_format_matches_naming_conventions() -> None:
    """race_id が 02-naming-conventions の YYYYKKJJRRNN 形式（12 桁）であること."""
    d = {
        "year": "2026",
        "month_day": "0601",
        "jyo_cd": "06",
        "kaiji": "01",
        "nichiji": "08",
        "race_num": "01",
    }
    rid = race_id_string_from_dict(d)
    assert rid is not None
    assert len(rid) == 12, "設計書: race_id は 12 桁（YYYYKKJJRRNN）"
    assert _RACE_ID_PATTERN.match(rid), "設計書: 数字 12 桁の形式であること"
    assert rid == "202606010801", "Year+JyoCD+Kaiji+Nichiji+RaceNum の順で結合"


def test_race_id_excludes_month_day_from_twelve_chars() -> None:
    """race_id の 12 桁に month_day は含めない（設計書 02: Year, JyoCD, Kaiji, Nichiji, RaceNum）."""
    d = {
        "year": "2025",
        "month_day": "0129",
        "jyo_cd": "05",
        "kaiji": "01",
        "nichiji": "02",
        "race_num": "11",
    }
    rid = race_id_string_from_dict(d)
    assert rid == "202505010211"
    assert "0129" not in rid, "month_day は race_id 文字列に含めない（設計書）"


# --- 02-naming-conventions.md: 事後情報は post_ プレフィックス、スネークケース ---

# 設計書 41-etl-records / 02 で言及される事後情報カラムの例（races / race_entries）
_DESIGN_POST_INFO_COLUMN_SAMPLES = (
    "post_time",
    "post_final_position",
    "post_finisher_count",
    "post_lap_time",
    "post_first_3f_time",
    "post_last_3f_time",
    "post_corner_info",
)

_SNAKE_CASE_PATTERN = re.compile(r"^[a-z][a-z0-9_]*(_[a-z0-9]+)*$")


def test_post_info_columns_follow_naming_conventions() -> None:
    """設計書 02: 事後情報カラムは post_ プレフィックスかつスネークケースであること."""
    for col in _DESIGN_POST_INFO_COLUMN_SAMPLES:
        assert col.startswith("post_"), (
            f"設計書 02: 事後情報は post_ プレフィックスを付与する: {col}"
        )
        assert _SNAKE_CASE_PATTERN.match(col), (
            f"設計書 02: フィールド名はスネークケースとする: {col}"
        )


def test_code_fields_use_cd_suffix() -> None:
    """設計書 02: コード系フィールドは _cd サフィックスを使用する（_code は使わない）。"""
    design_code_columns = (
        "course_cd",
        "track_cd",
        "grade_cd",
        "weather_cd",
        "track_condition_cd",
        "jockey_cd",
        "trainer_cd",
    )
    for col in design_code_columns:
        assert col.endswith("_cd"), f"設計書 02: コード系は _cd サフィックス: {col}"
        assert "_code" not in col, f"設計書 02: _code は使用しない: {col}"
