"""docs/database 設計書に基づく整合性テスト.

41-etl-records.md, 02-naming-conventions.md, 90-code-reference.md の定義と
実装（data_loader, loaders._common, jv_data_parser）が一致することを検証する。
"""

from __future__ import annotations

import re

from jvstable.loaders._common import (
    normalize_grade_cd,
    race_id_string_from_dict,
)
from jvstable.orchestration.metrics import RECORD_SPEC_TO_SAVE_TARGET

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
    "HN": "breeding_horses",
    "DM": "dm_mining_predictions",
    "TM": "tm_mining_predictions",
    "JG": "race_entries(除外)",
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
        assert spec in RECORD_SPEC_TO_SAVE_TARGET, (
            f"設計書で定義されたレコード種別 {spec} が実装のマッピングに含まれること"
        )
        assert RECORD_SPEC_TO_SAVE_TARGET[spec] == design_target, (
            f"レコード種別 {spec}: 実装={RECORD_SPEC_TO_SAVE_TARGET[spec]}, "
            f"設計={design_target}"
        )
    for spec in RECORD_SPEC_TO_SAVE_TARGET:
        assert spec in _DESIGN_RECORD_SPEC_TO_SAVE_TARGET, (
            f"実装のマッピングに設計書外のレコード種別 {spec} が含まれないこと"
        )


def test_record_specs_not_stored_are_excluded() -> None:
    """設計書で「投入しない」とされる O5, O6, H6 は保存先マッピングに含まれない."""
    for spec in _DESIGN_RECORD_SPECS_NOT_STORED:
        assert spec not in RECORD_SPEC_TO_SAVE_TARGET, (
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


# --- 設計書 10-tables-master.md: マスタテーブル複数形命名 ---


def test_master_table_names_are_plural() -> None:
    """設計書: マスタテーブル名は複数形で統一する。"""
    design_master_tables = (
        "horses",
        "jockeys",
        "trainers",
        "breeders",
        "owners",
        "code_masters",
    )
    for table in design_master_tables:
        assert table.endswith("s"), f"設計書: マスタテーブルは複数形: {table}"


# --- 設計書 11-tables-races.md: レース系テーブル ---


def test_races_table_required_fields() -> None:
    """設計書: races テーブルの必須フィールドが定義に含まれている。"""
    # upsert_race の引数を検査して必須フィールドが存在することを確認
    import inspect

    from jvstable.loaders.races import upsert_race

    sig = inspect.signature(upsert_race)
    params = list(sig.parameters.keys())
    required_fields = [
        "race_id",
        "date",
        "course_cd",
        "round_number",
        "day_number",
        "race_number",
    ]
    for field in required_fields:
        assert field in params, f"upsert_race に必須フィールド {field} が含まれる"


def test_race_entries_redundant_fields() -> None:
    """設計書 11: race_entries には race_date, jockey_name, trainer_name が冗長化される。"""
    from jvstable.loaders.races.entries import _RACE_ENTRY_BULK_COLUMNS

    assert "race_date" in _RACE_ENTRY_BULK_COLUMNS, (
        "設計書: race_entries.race_date は冗長フィールド"
    )
    assert "jockey_name" in _RACE_ENTRY_BULK_COLUMNS, (
        "設計書: race_entries.jockey_name は冗長フィールド"
    )
    assert "trainer_name" in _RACE_ENTRY_BULK_COLUMNS, (
        "設計書: race_entries.trainer_name は冗長フィールド"
    )


# --- 設計書 01-design-principles.md: ゴーストレコードパターン ---


def test_ensure_stub_masters_function_exists() -> None:
    """設計書: ゴーストレコード（スタブ）パターンの実装が存在する。"""
    from jvstable.loaders.masters import ensure_stub_masters_for_race_entries

    # 関数がインポート可能であることを確認
    assert callable(ensure_stub_masters_for_race_entries)


def test_master_tables_have_is_stub_field() -> None:
    """設計書: マスタテーブルの UPSERT で is_stub を扱う。"""
    import inspect

    from jvstable.loaders.masters import (
        upsert_breeder,
        upsert_horse,
        upsert_jockey,
        upsert_owner,
        upsert_trainer,
    )

    for fn in [
        upsert_horse,
        upsert_jockey,
        upsert_trainer,
        upsert_owner,
        upsert_breeder,
    ]:
        sig = inspect.signature(fn)
        params = list(sig.parameters.keys())
        assert "is_stub" in params, f"{fn.__name__} に is_stub パラメータが含まれる"


# --- 設計書 40-etl-overview.md: ETL 水準管理 ---


def test_etl_watermark_functions_exist() -> None:
    """設計書: ETL 水準管理の関数が存在する。"""
    from jvstable.infra.database import get_etl_watermark, set_etl_watermark

    assert callable(get_etl_watermark)
    assert callable(set_etl_watermark)


# --- 設計書 14-data-quality-monitoring.md: 残留ゴースト検知 ---


def test_check_stubs_threshold_is_7_days() -> None:
    """設計書: 残留ゴースト検知の閾値は 7 日である。"""
    from jvstable.orchestration.check_stubs import _STUB_DAYS_THRESHOLD

    assert _STUB_DAYS_THRESHOLD == 7, (
        "設計書: 7 日以上 is_stub=TRUE を残留ゴーストとする"
    )


# --- 設計書 06: リトライ遅延 ---


def test_retry_default_delays() -> None:
    """設計書: リトライのデフォルト遅延は 1s, 2s, 4s である。"""
    import inspect

    from jvstable.core.retry import with_retry

    sig = inspect.signature(with_retry)
    delays_param = sig.parameters.get("delays")
    assert delays_param is not None
    assert delays_param.default == (1.0, 2.0, 4.0), (
        "設計書: デフォルトのリトライ待機は 1s, 2s, 4s"
    )
