"""data_division（JV-Data データ区分）の monotonic merge 用ヘルパー."""

from __future__ import annotations

# JRA 中央: 1 < 2 < ... < 7。地方 A・海外 B は別系列（中央より後）。
_DATA_DIVISION_RANK: dict[str, int] = {
    "1": 1,
    "2": 2,
    "3": 3,
    "4": 4,
    "5": 5,
    "6": 6,
    "7": 7,
    "A": 10,
    "B": 11,
}

# 管理区分（常に反映）
_ADMINISTRATIVE_DIVISIONS = frozenset({"0", "9"})

RACES_POST_COLUMNS: tuple[str, ...] = (
    "post_finisher_count",
    "post_lap_time",
    "post_steeplechase_mile_time",
    "post_first_3f_time",
    "post_first_4f_time",
    "post_last_3f_time",
    "post_last_4f_time",
    "post_prize_money",
    "post_prize_money_before",
    "post_prize_money_additional",
    "post_prize_money_additional_before",
    "post_corner_info",
    "post_record_update_type",
    "post_record_type",
    "post_record_time",
)

RACE_ENTRIES_POST_COLUMNS: tuple[str, ...] = (
    "post_finish_order",
    "post_final_position",
    "post_is_dead_heat",
    "post_dead_heat_type",
    "post_dead_heat_count",
    "post_time",
    "post_time_sec",
    "post_margin_cd",
    "post_margin_plus_cd",
    "post_margin_plus_plus_cd",
    "post_margin_length",
    "post_position_1c",
    "post_position_2c",
    "post_position_3c",
    "post_position_4c",
    "post_prize_money",
    "post_prize_money_additional",
    "post_last_3f_time",
    "post_last_4f_time",
    "post_winner_info",
    "post_winner_horse_cd",
    "post_time_diff_sec",
    "post_record_update_type",
    "post_dm_type",
    "post_dm_time",
    "post_dm_rank",
    "post_dm_error_plus",
    "post_dm_error_minus",
)


def data_division_rank(data_division: str | None) -> int:
    """data_division の monotonic 順位を返す。未知・NULL は 0。"""
    if data_division is None:
        return 0
    return _DATA_DIVISION_RANK.get(data_division.strip(), 0)


def merge_data_division(
    existing: str | None,
    incoming: str | None,
) -> str | None:
    """既存と新規の data_division を monotonic merge する（Python 用）。"""
    if incoming in _ADMINISTRATIVE_DIVISIONS:
        return incoming
    if incoming is None:
        return existing
    if existing is None:
        return incoming
    if existing in _ADMINISTRATIVE_DIVISIONS:
        return existing
    if data_division_rank(incoming) >= data_division_rank(existing):
        return incoming
    return existing


def _sql_rank_case(source: str) -> str:
    """SQL の CASE 式で data_division ランクを返す。source は 'EXCLUDED' や 'races' 等。"""
    when_clauses = "\n  ".join(
        f"WHEN '{code}' THEN {rank}" for code, rank in _DATA_DIVISION_RANK.items()
    )
    return f"""CASE {source}.data_division
  {when_clauses}
  ELSE 0
END"""


def _sql_rank_case_param(param: str) -> str:
    """バインドパラメータ（例: :data_division）向けランク CASE。"""
    when_clauses = "\n  ".join(
        f"WHEN '{code}' THEN {rank}" for code, rank in _DATA_DIVISION_RANK.items()
    )
    return f"""CASE {param}
  {when_clauses}
  ELSE 0
END"""


def sql_merge_data_division(existing_alias: str) -> str:
    """ON CONFLICT UPDATE 向け data_division monotonic merge 式。"""
    ex_rank = _sql_rank_case("EXCLUDED")
    existing_rank = _sql_rank_case(existing_alias)
    return f"""CASE
  WHEN EXCLUDED.data_division IN ('0', '9') THEN EXCLUDED.data_division
  WHEN EXCLUDED.data_division IS NULL THEN {existing_alias}.data_division
  WHEN {existing_alias}.data_division IS NULL THEN EXCLUDED.data_division
  WHEN ({ex_rank}) >= ({existing_rank}) THEN EXCLUDED.data_division
  ELSE {existing_alias}.data_division
END"""


def sql_merge_data_division_param(
    existing_alias: str,
    incoming_param: str = ":data_division",
) -> str:
    """UPDATE 向け data_division monotonic merge 式（バインドパラメータ）。"""
    incoming_rank = _sql_rank_case_param(incoming_param)
    existing_rank = _sql_rank_case(existing_alias)
    return f"""CASE
  WHEN {incoming_param} IN ('0', '9') THEN {incoming_param}
  WHEN {incoming_param} IS NULL THEN {existing_alias}.data_division
  WHEN {existing_alias}.data_division IS NULL THEN {incoming_param}
  WHEN ({incoming_rank}) >= ({existing_rank}) THEN {incoming_param}
  ELSE {existing_alias}.data_division
END"""


def sql_merge_post_column(
    column: str,
    existing_alias: str,
    *,
    excluded_expr: str | None = None,
) -> str:
    """ON CONFLICT UPDATE 向け post_* 列の条件付き merge 式。"""
    excluded_value = excluded_expr or f"EXCLUDED.{column}"
    ex_rank = _sql_rank_case("EXCLUDED")
    existing_rank = _sql_rank_case(existing_alias)
    return f"""CASE
  WHEN EXCLUDED.data_division IN ('0', '9') THEN COALESCE({excluded_value}, {existing_alias}.{column})
  WHEN ({ex_rank}) >= ({existing_rank}) THEN COALESCE({excluded_value}, {existing_alias}.{column})
  ELSE {existing_alias}.{column}
END"""


def sql_merge_post_column_param(
    column: str,
    existing_alias: str,
    *,
    incoming_param: str | None = None,
    incoming_expr: str | None = None,
) -> str:
    """UPDATE 向け post_* 列の条件付き merge 式（バインドパラメータ）。"""
    param = incoming_param or f":{column}"
    incoming_value = incoming_expr or param
    incoming_rank = _sql_rank_case_param(":data_division")
    existing_rank = _sql_rank_case(existing_alias)
    return f"""CASE
  WHEN :data_division IN ('0', '9') THEN COALESCE({incoming_value}, {existing_alias}.{column})
  WHEN ({incoming_rank}) >= ({existing_rank}) THEN COALESCE({incoming_value}, {existing_alias}.{column})
  ELSE {existing_alias}.{column}
END"""


def sql_races_post_update_clauses(existing_alias: str = "races") -> str:
    """races テーブル post_* 列の ON CONFLICT UPDATE SET 句を生成する。"""
    lines = [
        f"{col} = {sql_merge_post_column(col, existing_alias)}"
        for col in RACES_POST_COLUMNS
    ]
    return ",\n                ".join(lines)


def sql_race_entries_post_update_clauses(
    existing_alias: str = "race_entries",
) -> str:
    """race_entries テーブル post_* 列の ON CONFLICT UPDATE SET 句を生成する。"""
    lines = []
    for col in RACE_ENTRIES_POST_COLUMNS:
        if col == "post_winner_info":
            lines.append(
                f"{col} = {sql_merge_post_column(col, existing_alias, excluded_expr='CAST(EXCLUDED.post_winner_info AS jsonb)')}"
            )
        else:
            lines.append(f"{col} = {sql_merge_post_column(col, existing_alias)}")
    return ",\n                ".join(lines)


def sql_race_entries_post_update_params(existing_alias: str = "race_entries") -> str:
    """race_entries UPDATE 向け post_* 列 SET 句を生成する。"""
    lines = []
    for col in RACE_ENTRIES_POST_COLUMNS:
        if col == "post_winner_info":
            lines.append(
                f"{col} = {sql_merge_post_column_param(col, existing_alias, incoming_expr='CAST(:post_winner_info AS jsonb)')}"
            )
        else:
            lines.append(f"{col} = {sql_merge_post_column_param(col, existing_alias)}")
    return ",\n                    ".join(lines)


def sql_race_entries_upsert_set_clause(existing_alias: str = "race_entries") -> str:
    """race_entries ON CONFLICT UPDATE SET 句（pre/post 含む）。"""
    return f"""data_division = {sql_merge_data_division(existing_alias)},
                horse_name = EXCLUDED.horse_name,
                horse_sex_cd = EXCLUDED.horse_sex_cd,
                horse_age = EXCLUDED.horse_age,
                breed_cd = EXCLUDED.breed_cd,
                coat_color_cd = EXCLUDED.coat_color_cd,
                horse_symbol_cd = EXCLUDED.horse_symbol_cd,
                region_cd = EXCLUDED.region_cd,
                jockey_cd = EXCLUDED.jockey_cd,
                jockey_name = EXCLUDED.jockey_name,
                jockey_short_name = EXCLUDED.jockey_short_name,
                apprentice_cd = EXCLUDED.apprentice_cd,
                apprentice_cd_before = COALESCE(EXCLUDED.apprentice_cd_before, {existing_alias}.apprentice_cd_before),
                jockey_cd_before = COALESCE(EXCLUDED.jockey_cd_before, {existing_alias}.jockey_cd_before),
                jockey_name_before = COALESCE(EXCLUDED.jockey_name_before, {existing_alias}.jockey_name_before),
                trainer_cd = EXCLUDED.trainer_cd,
                trainer_name = EXCLUDED.trainer_name,
                trainer_short_name = EXCLUDED.trainer_short_name,
                owner_cd = EXCLUDED.owner_cd,
                owner_name = EXCLUDED.owner_name,
                clothing_info = EXCLUDED.clothing_info,
                blinker = EXCLUDED.blinker,
                impost_weight = EXCLUDED.impost_weight,
                impost_weight_before = EXCLUDED.impost_weight_before,
                body_weight = COALESCE(EXCLUDED.body_weight, {existing_alias}.body_weight),
                weight_diff_sign = COALESCE(EXCLUDED.weight_diff_sign, {existing_alias}.weight_diff_sign),
                weight_diff = COALESCE(EXCLUDED.weight_diff, {existing_alias}.weight_diff),
                odds = COALESCE(EXCLUDED.odds, {existing_alias}.odds),
                popularity = COALESCE(EXCLUDED.popularity, {existing_alias}.popularity),
                exception_cd = CASE WHEN EXCLUDED.exception_cd IN ('1', '2', '3') THEN EXCLUDED.exception_cd ELSE {existing_alias}.exception_cd END,
                is_cancelled = CASE WHEN EXCLUDED.exception_cd IN ('1', '2', '3') THEN EXCLUDED.is_cancelled ELSE {existing_alias}.is_cancelled END,
                {sql_race_entries_post_update_clauses(existing_alias)},
                running_style_type = COALESCE(EXCLUDED.running_style_type, {existing_alias}.running_style_type),
                jv_created_date = EXCLUDED.jv_created_date"""


def sql_race_entries_update_set_clause(existing_alias: str = "race_entries") -> str:
    """race_entries UPDATE 向け SET 句（pre/post 含む）。"""
    return f"""data_division = {sql_merge_data_division_param(existing_alias)},
                    bracket_number = :bracket_number,
                    horse_name = :horse_name,
                    horse_sex_cd = :horse_sex_cd,
                    horse_age = :horse_age,
                    breed_cd = :breed_cd,
                    coat_color_cd = :coat_color_cd,
                    horse_symbol_cd = :horse_symbol_cd,
                    region_cd = :region_cd,
                    jockey_cd = :jockey_cd,
                    jockey_name = :jockey_name,
                    jockey_short_name = :jockey_short_name,
                    apprentice_cd = :apprentice_cd,
                    apprentice_cd_before = COALESCE(:apprentice_cd_before, {existing_alias}.apprentice_cd_before),
                    jockey_cd_before = COALESCE(:jockey_cd_before, {existing_alias}.jockey_cd_before),
                    jockey_name_before = COALESCE(:jockey_name_before, {existing_alias}.jockey_name_before),
                    trainer_cd = :trainer_cd,
                    trainer_name = :trainer_name,
                    trainer_short_name = :trainer_short_name,
                    owner_cd = :owner_cd,
                    owner_name = :owner_name,
                    clothing_info = :clothing_info,
                    blinker = :blinker,
                    impost_weight = :impost_weight,
                    impost_weight_before = :impost_weight_before,
                    body_weight = COALESCE(:body_weight, {existing_alias}.body_weight),
                    weight_diff_sign = COALESCE(:weight_diff_sign, {existing_alias}.weight_diff_sign),
                    weight_diff = COALESCE(:weight_diff, {existing_alias}.weight_diff),
                    odds = COALESCE(:odds, {existing_alias}.odds),
                    popularity = :popularity,
                    exception_cd = CASE WHEN :exception_cd IN ('1', '2', '3') THEN :exception_cd ELSE {existing_alias}.exception_cd END,
                    is_cancelled = CASE WHEN :exception_cd IN ('1', '2', '3') THEN :is_cancelled ELSE {existing_alias}.is_cancelled END,
                    {sql_race_entries_post_update_params(existing_alias)},
                    running_style_type = :running_style_type,
                    jv_created_date = :jv_created_date"""


def sql_race_entries_update_set_clause_with_horse_number(
    existing_alias: str = "race_entries",
) -> str:
    """horse_number を含む race_entries UPDATE SET 句。"""
    return sql_race_entries_update_set_clause(existing_alias).replace(
        "bracket_number = :bracket_number,",
        "bracket_number = :bracket_number,\n                    horse_number = :horse_number,",
        1,
    )


def _sql_rank_case_staging(staging_alias: str, column: str = "data_division") -> str:
    """unnest ステージング（text 列）向け rank CASE。"""
    when_clauses = "\n  ".join(
        f"WHEN '{code}' THEN {rank}" for code, rank in _DATA_DIVISION_RANK.items()
    )
    return f"""CASE NULLIF(TRIM({staging_alias}.{column}), '')
  {when_clauses}
  ELSE 0
END"""


def sql_merge_data_division_from_staging(
    existing_alias: str,
    staging_alias: str,
) -> str:
    """UPDATE ... FROM unnest 向け data_division monotonic merge 式。"""
    incoming = f"NULLIF(TRIM({staging_alias}.data_division), '')"
    incoming_rank = _sql_rank_case_staging(staging_alias)
    existing_rank = _sql_rank_case(existing_alias)
    return f"""CASE
  WHEN {incoming} IN ('0', '9') THEN {incoming}
  WHEN {incoming} IS NULL THEN {existing_alias}.data_division
  WHEN {existing_alias}.data_division IS NULL THEN {incoming}
  WHEN ({incoming_rank}) >= ({existing_rank}) THEN {incoming}
  ELSE {existing_alias}.data_division
END"""


def sql_allow_post_update_from_staging(
    existing_alias: str,
    staging_alias: str,
) -> str:
    """UPDATE ... FROM unnest 向け post_* 更新可否条件。"""
    incoming_rank = _sql_rank_case_staging(staging_alias)
    existing_rank = _sql_rank_case(existing_alias)
    incoming_div = f"NULLIF(TRIM({staging_alias}.data_division), '')"
    return f"""(
  {incoming_div} IN ('0', '9')
  OR ({incoming_rank}) >= ({existing_rank})
)"""


def sql_merge_post_column_from_staging(
    column: str,
    existing_alias: str,
    staging_alias: str,
    *,
    staging_expr: str | None = None,
) -> str:
    """UPDATE ... FROM unnest 向け post_* 条件付き merge 式。"""
    incoming_value = staging_expr or f"NULLIF(TRIM({staging_alias}.{column}), '')"
    allow = sql_allow_post_update_from_staging(existing_alias, staging_alias)
    return f"""CASE
  WHEN {allow} THEN COALESCE({incoming_value}, {existing_alias}.{column})
  ELSE {existing_alias}.{column}
END"""
