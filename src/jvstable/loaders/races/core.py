"""レース（races）UPSERT."""

import json
import logging
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import text
from sqlalchemy.engine import Engine

from jvstable.infra.error_logging import log_etl_error
from jvstable.loaders import _common as loaders_common
from jvstable.loaders import masters as loaders_masters
from jvstable.loaders.races._common import _hhmm_to_time
from jvstable.loaders.races.entries import (
    _fetch_jockey_trainer_names_batch,
    sync_race_entries_redundant,
    upsert_race_entries_batch,
)

logger = logging.getLogger(__name__)

# JRA 中央競馬の競馬場コード (01:札幌 〜 10:小倉)
JRA_COURSE_CDS: frozenset[str] = frozenset(f"{i:02d}" for i in range(1, 11))

Conn = Any


def minimal_race_data_from_se(se: Dict[str, Any]) -> Dict[str, Any]:
    """SE の race_id 辞書から build_race_context で扱える最小の race_data を返す（RA が先に来ない場合用）。"""
    race_id_dict = se.get("race_id")
    if not race_id_dict:
        return {}
    return {"race_id": dict(race_id_dict), "race_info": {}}


def build_race_context(
    race_data: Dict[str, Any],
) -> Optional[
    tuple[
        str,
        str,
        str,
        int,
        Optional[str],
        Optional[str],
        Optional[str],
        Optional[str],
        Optional[str],
    ]
]:
    """
    RA パース結果から race_id, race_date, course_cd, race_number と race 用フィールドを組み立てる.

    Returns:
        (race_id, race_date, course_cd, race_number, weekday_cd, race_name, race_name_sub, race_name_short_10, race_name_short_6) または None
    """
    race_id_data = race_data.get("race_id", {})
    year = race_id_data.get("year", "")
    month_day = race_id_data.get("month_day", "")
    jyo_cd = race_id_data.get("jyo_cd", "")
    kaiji = race_id_data.get("kaiji", "").zfill(2)
    nichiji = race_id_data.get("nichiji", "").zfill(2)
    race_num = race_id_data.get("race_num", "").zfill(2)
    if not all([year, month_day, jyo_cd, kaiji, nichiji, race_num]):
        missing = [
            k
            for k, v in [
                ("year", year),
                ("month_day", month_day),
                ("jyo_cd", jyo_cd),
                ("kaiji", kaiji),
                ("nichiji", nichiji),
                ("race_num", race_num),
            ]
            if not v
        ]
        log_etl_error(
            None,
            process_name="build_race_context",
            error_type="ValidationFailure",
            error_message=f"race_id 必須要素が空: 不足キー={missing}",
            source_table="races",
            error_data={
                "year": year,
                "month_day": month_day,
                "jyo_cd": jyo_cd,
                "kaiji": kaiji,
                "nichiji": nichiji,
                "race_num": race_num,
            },
        )
        return None
    race_id = f"{year}{month_day}{jyo_cd}{race_num}"
    if len(race_id) != 12:
        log_etl_error(
            None,
            process_name="build_race_context",
            error_type="ValidationFailure",
            error_message=f"race_id 長さが12でない: len={len(race_id)}",
            source_table="races",
            source_record_id=race_id,
        )
        return None
    date_str = f"{year}{month_day}"
    if len(date_str) != 8:
        log_etl_error(
            None,
            process_name="build_race_context",
            error_type="ValidationFailure",
            error_message=f"日付文字列が8桁でない: len={len(date_str)}",
            source_table="races",
            source_record_id=race_id,
            error_data={"date_str": date_str},
        )
        return None
    race_date = f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:8]}"
    try:
        race_number = int(race_num) if race_num.isdigit() else 0
    except (ValueError, TypeError):
        race_number = 0
    is_domestic = jyo_cd in JRA_COURSE_CDS
    if is_domestic and not (1 <= race_number <= 14):
        log_etl_error(
            None,
            process_name="build_race_context",
            error_type="ValidationFailure",
            error_message=f"レース番号が1～14の範囲外: race_number={race_number}",
            source_table="races",
            source_record_id=race_id,
        )
        return None
    if not is_domestic and race_number < 0:
        log_etl_error(
            None,
            process_name="build_race_context",
            error_type="ValidationFailure",
            error_message=f"レース番号が負値: race_number={race_number}",
            source_table="races",
            source_record_id=race_id,
        )
        return None
    race_info_data = race_data.get("race_info", {})
    weekday_cd = race_info_data.get("youbi_cd") or None
    race_name = (race_info_data.get("hondai") or "").strip() or None
    race_name_sub = (race_info_data.get("fukudai") or "").strip() or None
    race_name_short_10 = (race_info_data.get("ryakusyo10") or "").strip() or None
    race_name_short_6 = (race_info_data.get("ryakusyo6") or "").strip() or None
    return (
        race_id,
        race_date,
        jyo_cd,
        race_number,
        weekday_cd,
        race_name,
        race_name_sub,
        race_name_short_10,
        race_name_short_6,
    )


# course_records キャッシュ（セッション中にメモリ上で保持）
_course_records_cache: Dict[Tuple[str, str, int], Tuple[str, str]] = {}
_course_records_cache_loaded: bool = False


def load_course_records_cache(conn: Conn) -> None:
    """course_records テーブルを一括読み込みしてキャッシュに格納する。

    record_category='2'（コースレコード）のみを対象とする。
    """
    global _course_records_cache, _course_records_cache_loaded
    if _course_records_cache_loaded:
        return
    rows = conn.execute(
        text("""
            SELECT course_cd, track_cd, distance, record_category, record_time
            FROM course_records
            WHERE record_category = '2'
        """)
    ).fetchall()
    _course_records_cache.clear()
    for row in rows:
        course_cd = (str(row[0]).strip() if row[0] else "").zfill(2)
        track_cd = (str(row[1]).strip() if row[1] else "").zfill(2)
        distance = row[2]
        record_category = row[3]
        record_time = row[4]
        if distance is not None:
            # (course_cd, track_cd, distance) でキャッシュ
            key = (course_cd, track_cd, int(distance))
            _course_records_cache[key] = (record_category, record_time)
            # track_cd なしのフォールバック用キーも追加
            fallback_key = (course_cd, "", int(distance))
            if fallback_key not in _course_records_cache:
                _course_records_cache[fallback_key] = (record_category, record_time)
    _course_records_cache_loaded = True
    logger.debug("course_records キャッシュをロード: %d 件", len(_course_records_cache))


def clear_course_records_cache() -> None:
    """course_records キャッシュをクリアする。"""
    global _course_records_cache, _course_records_cache_loaded
    _course_records_cache.clear()
    _course_records_cache_loaded = False


def _lookup_course_record_for_race(
    conn: Conn,
    course_cd: str,
    track_cd: Optional[str],
    distance: Optional[int],
) -> Tuple[Optional[str], Optional[str]]:
    """
    course_records からそのコースの現在のコースレコード（参照用）を取得する。

    キャッシュがロード済みの場合はキャッシュから取得する（高速）。
    post_record_type / post_record_time は「そのコースの現在のレコード」として
    全レースで投入する。record_category = '2'（コースレコード）の行を参照する。
    """
    if not course_cd or distance is None:
        return (None, None)
    # course_cd / track_cd: JV は2桁コード。RA が "1"/"1 " 等で渡る場合に備え zfill(2) で正規化
    course_cd_norm = (str(course_cd).strip() if course_cd is not None else "").zfill(2)
    track_cd_norm = (str(track_cd).strip() if track_cd is not None else "").zfill(2)
    if not course_cd_norm:
        return (None, None)

    # キャッシュがロード済みならキャッシュからルックアップ
    if _course_records_cache_loaded:
        # 1) (course_cd, track_cd, distance) で検索
        key = (course_cd_norm, track_cd_norm, int(distance))
        if key in _course_records_cache:
            return _course_records_cache[key]
        # 2) course_cd のゼロなしバージョンで検索
        course_cd_alt = course_cd_norm.lstrip("0") or "0"
        if course_cd_alt != course_cd_norm:
            key_alt = (course_cd_alt.zfill(2), track_cd_norm, int(distance))
            if key_alt in _course_records_cache:
                return _course_records_cache[key_alt]
        # 3) track_cd なしのフォールバック
        fallback_key = (course_cd_norm, "", int(distance))
        if fallback_key in _course_records_cache:
            return _course_records_cache[fallback_key]
        return (None, None)

    # キャッシュ未ロード時は従来の DB クエリ（フォールバック）
    params = {
        "course_cd": course_cd_norm,
        "track_cd": track_cd_norm,
        "distance": distance,
        "record_category": "2",  # コースレコードを参照
    }
    # 1) (course_cd, track_cd, distance, record_category='2') の現在行
    row = conn.execute(
        text("""
            SELECT record_category, record_time
            FROM course_records
            WHERE course_cd = :course_cd AND track_cd = :track_cd
              AND distance = :distance AND record_category = :record_category
        """),
        params,
    ).fetchone()
    if row is not None:
        return (row[0], row[1])
    # 2) course_cd が DB で "1" のようにゼロなしで保存されている場合（RC 投入時の strip のみ）
    course_cd_alt = course_cd_norm.lstrip("0") or "0"
    if course_cd_alt != course_cd_norm:
        params_alt = {**params, "course_cd": course_cd_alt}
        row = conn.execute(
            text("""
                SELECT record_category, record_time
                FROM course_records
                WHERE course_cd = :course_cd AND track_cd = :track_cd
                  AND distance = :distance AND record_category = :record_category
            """),
            params_alt,
        ).fetchone()
        if row is not None:
            return (row[0], row[1])
    # 3) track_cd を無視して (course_cd, distance, record_category='2') のみで検索
    row = conn.execute(
        text("""
            SELECT record_category, record_time
            FROM course_records
            WHERE course_cd = :course_cd AND distance = :distance AND record_category = :record_category
            LIMIT 1
        """),
        params,
    ).fetchone()
    if row is None:
        return (None, None)
    return (row[0], row[1])


# races 一括 INSERT/UPDATE で unnest に渡すカラム順
_RACE_BULK_COLUMNS = (
    "race_id",
    "race_date",
    "course_cd",
    "round_number",
    "day_number",
    "race_number",
    "data_division",
    "status",
    "weekday_cd",
    "race_name",
    "race_name_sub",
    "race_name_bracket",
    "race_name_eng",
    "race_name_sub_eng",
    "race_name_bracket_eng",
    "race_name_short_10",
    "race_name_short_6",
    "race_name_short_3",
    "race_type",
    "qualification_cd",
    "weight_class_cd",
    "eligibility_codes",
    "graded_race_info",
    "grade_cd",
    "grade_cd_before",
    "race_type_cd",
    "distance",
    "track_cd",
    "course_type_cd",
    "eligibility_name",
    "distance_before",
    "track_cd_before",
    "course_type_cd_before",
    "start_time",
    "start_time_value",
    "start_time_before",
    "entry_count",
    "starter_count",
    "weather_cd",
    "track_condition_cd",
    "track_moisture",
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
    "jv_created_date",
)


def _race_params_to_arrays(
    params_list: List[Dict[str, Any]],
) -> Dict[str, List[Optional[str]]]:
    """params_list を unnest 用のカラム別リストに変換する。"""

    def _to_str(v: Any) -> Optional[str]:
        if v is None:
            return None
        if isinstance(v, bool):
            return "t" if v else "f"
        return str(v)

    if not params_list:
        return {col: [] for col in _RACE_BULK_COLUMNS}
    return {
        col: [_to_str(p.get(col)) for p in params_list] for col in _RACE_BULK_COLUMNS
    }


def upsert_races_batch(conn: Conn, race_params_list: List[Dict[str, Any]]) -> None:
    """複数レースを unnest() で一括 UPSERT する（バッチ最適化）。"""
    if not race_params_list:
        return
    arrays = _race_params_to_arrays(race_params_list)
    unnest_args = ", ".join(f"CAST(:{col} AS text[])" for col in _RACE_BULK_COLUMNS)
    unnest_cols = ", ".join(_RACE_BULK_COLUMNS)
    # SELECT 句: 型キャストを追加
    select_cols = []
    for col in _RACE_BULK_COLUMNS:
        if col == "race_date":
            select_cols.append("t.race_date::date")
        elif col == "jv_created_date":
            select_cols.append("NULLIF(TRIM(t.jv_created_date), '')::date")
        elif col in (
            "race_number",
            "distance",
            "distance_before",
            "entry_count",
            "starter_count",
            "post_finisher_count",
        ):
            select_cols.append(f"NULLIF(TRIM(t.{col}), '')::integer")
        elif col in (
            "eligibility_codes",
            "graded_race_info",
            "post_prize_money",
            "post_prize_money_before",
            "post_prize_money_additional",
            "post_prize_money_additional_before",
            "post_corner_info",
        ):
            select_cols.append(f"CAST(NULLIF(TRIM(t.{col}), '') AS jsonb)")
        elif col == "post_lap_time":
            select_cols.append("CAST(NULLIF(TRIM(t.post_lap_time), '') AS numeric[])")
        elif col == "start_time_value":
            select_cols.append("NULLIF(TRIM(t.start_time_value), '')::time")
        else:
            select_cols.append(f"NULLIF(TRIM(t.{col}), '')")
    select_list = ", ".join(select_cols)
    cols = ", ".join(_RACE_BULK_COLUMNS)
    conn.execute(
        text(f"""
            INSERT INTO races ({cols})
            SELECT {select_list}
            FROM (
                SELECT * FROM unnest({unnest_args})
                AS t({unnest_cols})
            ) t
            ON CONFLICT (race_id) DO UPDATE SET
                race_date = EXCLUDED.race_date,
                data_division = COALESCE(EXCLUDED.data_division, races.data_division),
                status = CASE
                    WHEN EXCLUDED.status = 'CANCELLED' OR races.status = 'CANCELLED'
                        THEN 'CANCELLED'
                    WHEN EXCLUDED.status = 'COMPLETED' OR races.status = 'COMPLETED'
                        THEN 'COMPLETED'
                    ELSE COALESCE(EXCLUDED.status, races.status)
                END,
                weekday_cd = COALESCE(EXCLUDED.weekday_cd, races.weekday_cd),
                race_name = COALESCE(EXCLUDED.race_name, races.race_name),
                race_name_sub = COALESCE(EXCLUDED.race_name_sub, races.race_name_sub),
                race_name_bracket = COALESCE(EXCLUDED.race_name_bracket, races.race_name_bracket),
                race_name_eng = COALESCE(EXCLUDED.race_name_eng, races.race_name_eng),
                race_name_sub_eng = COALESCE(EXCLUDED.race_name_sub_eng, races.race_name_sub_eng),
                race_name_bracket_eng = COALESCE(EXCLUDED.race_name_bracket_eng, races.race_name_bracket_eng),
                race_name_short_10 = COALESCE(EXCLUDED.race_name_short_10, races.race_name_short_10),
                race_name_short_6 = COALESCE(EXCLUDED.race_name_short_6, races.race_name_short_6),
                race_name_short_3 = COALESCE(EXCLUDED.race_name_short_3, races.race_name_short_3),
                race_type = COALESCE(EXCLUDED.race_type, races.race_type),
                qualification_cd = COALESCE(EXCLUDED.qualification_cd, races.qualification_cd),
                weight_class_cd = COALESCE(EXCLUDED.weight_class_cd, races.weight_class_cd),
                eligibility_codes = COALESCE(EXCLUDED.eligibility_codes, races.eligibility_codes),
                graded_race_info = COALESCE(EXCLUDED.graded_race_info, races.graded_race_info),
                grade_cd = COALESCE(EXCLUDED.grade_cd, races.grade_cd),
                grade_cd_before = COALESCE(EXCLUDED.grade_cd_before, races.grade_cd_before),
                race_type_cd = COALESCE(EXCLUDED.race_type_cd, races.race_type_cd),
                distance = COALESCE(EXCLUDED.distance, races.distance),
                track_cd = COALESCE(EXCLUDED.track_cd, races.track_cd),
                course_type_cd = COALESCE(EXCLUDED.course_type_cd, races.course_type_cd),
                eligibility_name = COALESCE(EXCLUDED.eligibility_name, races.eligibility_name),
                distance_before = COALESCE(EXCLUDED.distance_before, races.distance_before),
                track_cd_before = COALESCE(EXCLUDED.track_cd_before, races.track_cd_before),
                course_type_cd_before = COALESCE(EXCLUDED.course_type_cd_before, races.course_type_cd_before),
                start_time = COALESCE(EXCLUDED.start_time, races.start_time),
                start_time_value = COALESCE(EXCLUDED.start_time_value, races.start_time_value),
                start_time_before = COALESCE(EXCLUDED.start_time_before, races.start_time_before),
                entry_count = COALESCE(EXCLUDED.entry_count, races.entry_count),
                starter_count = COALESCE(EXCLUDED.starter_count, races.starter_count),
                weather_cd = COALESCE(EXCLUDED.weather_cd, races.weather_cd),
                track_condition_cd = COALESCE(EXCLUDED.track_condition_cd, races.track_condition_cd),
                track_moisture = COALESCE(EXCLUDED.track_moisture, races.track_moisture),
                post_finisher_count = COALESCE(EXCLUDED.post_finisher_count, races.post_finisher_count),
                post_lap_time = COALESCE(EXCLUDED.post_lap_time, races.post_lap_time),
                post_steeplechase_mile_time = COALESCE(EXCLUDED.post_steeplechase_mile_time, races.post_steeplechase_mile_time),
                post_first_3f_time = COALESCE(EXCLUDED.post_first_3f_time, races.post_first_3f_time),
                post_first_4f_time = COALESCE(EXCLUDED.post_first_4f_time, races.post_first_4f_time),
                post_last_3f_time = COALESCE(EXCLUDED.post_last_3f_time, races.post_last_3f_time),
                post_last_4f_time = COALESCE(EXCLUDED.post_last_4f_time, races.post_last_4f_time),
                post_prize_money = COALESCE(EXCLUDED.post_prize_money, races.post_prize_money),
                post_prize_money_before = COALESCE(EXCLUDED.post_prize_money_before, races.post_prize_money_before),
                post_prize_money_additional = COALESCE(EXCLUDED.post_prize_money_additional, races.post_prize_money_additional),
                post_prize_money_additional_before = COALESCE(EXCLUDED.post_prize_money_additional_before, races.post_prize_money_additional_before),
                post_corner_info = COALESCE(EXCLUDED.post_corner_info, races.post_corner_info),
                post_record_update_type = COALESCE(EXCLUDED.post_record_update_type, races.post_record_update_type),
                post_record_type = COALESCE(EXCLUDED.post_record_type, races.post_record_type),
                post_record_time = COALESCE(EXCLUDED.post_record_time, races.post_record_time),
                jv_created_date = COALESCE(EXCLUDED.jv_created_date, races.jv_created_date)
        """),
        arrays,
    )


def upsert_race(
    conn: Conn,
    *,
    race_id: str,
    race_date: str,
    course_cd: str,
    round_number: str,
    day_number: str,
    race_number: int,
    data_division: Optional[str] = None,
    status: Optional[str] = None,
    weekday_cd: Optional[str] = None,
    race_name: Optional[str] = None,
    race_name_sub: Optional[str] = None,
    race_name_bracket: Optional[str] = None,
    race_name_eng: Optional[str] = None,
    race_name_sub_eng: Optional[str] = None,
    race_name_bracket_eng: Optional[str] = None,
    race_name_short_10: Optional[str] = None,
    race_name_short_6: Optional[str] = None,
    race_name_short_3: Optional[str] = None,
    race_type: Optional[str] = None,
    qualification_cd: Optional[str] = None,
    weight_class_cd: Optional[str] = None,
    eligibility_codes: Optional[Any] = None,
    graded_race_info: Optional[Any] = None,
    grade_cd: Optional[str] = None,
    grade_cd_before: Optional[str] = None,
    race_type_cd: Optional[str] = None,
    distance: Optional[int] = None,
    track_cd: Optional[str] = None,
    course_type_cd: Optional[str] = None,
    eligibility_name: Optional[str] = None,
    distance_before: Optional[int] = None,
    track_cd_before: Optional[str] = None,
    course_type_cd_before: Optional[str] = None,
    start_time: Optional[str] = None,
    start_time_before: Optional[str] = None,
    entry_count: Optional[int] = None,
    starter_count: Optional[int] = None,
    weather_cd: Optional[str] = None,
    track_condition_cd: Optional[str] = None,
    track_moisture: Optional[str] = None,
    post_finisher_count: Optional[int] = None,
    post_lap_time: Optional[Any] = None,
    post_steeplechase_mile_time: Optional[str] = None,
    post_first_3f_time: Optional[str] = None,
    post_first_4f_time: Optional[str] = None,
    post_last_3f_time: Optional[str] = None,
    post_last_4f_time: Optional[str] = None,
    post_prize_money: Optional[Any] = None,
    post_prize_money_before: Optional[Any] = None,
    post_prize_money_additional: Optional[Any] = None,
    post_prize_money_additional_before: Optional[Any] = None,
    post_corner_info: Optional[Any] = None,
    post_record_update_type: Optional[str] = None,
    post_record_type: Optional[str] = None,
    post_record_time: Optional[str] = None,
    jv_created_date: Optional[str] = None,
) -> None:
    """races テーブルに UPSERT（設計書スキーマに準拠）。JV-Data RA から取得可能な全カラムを投入する。"""
    graded_json = json.dumps(graded_race_info) if graded_race_info is not None else None
    eligibility_codes_json = (
        json.dumps(eligibility_codes) if eligibility_codes is not None else None
    )
    prize_json = json.dumps(post_prize_money) if post_prize_money is not None else None
    prize_before_json = (
        json.dumps(post_prize_money_before)
        if post_prize_money_before is not None
        else None
    )
    prize_add_json = (
        json.dumps(post_prize_money_additional)
        if post_prize_money_additional is not None
        else None
    )
    prize_add_before_json = (
        json.dumps(post_prize_money_additional_before)
        if post_prize_money_additional_before is not None
        else None
    )
    corner_json = json.dumps(post_corner_info) if post_corner_info is not None else None
    post_lap_time_arr: Optional[str] = None
    if post_lap_time is not None and isinstance(post_lap_time, list):
        valid = [x for x in post_lap_time if x is not None]
        if valid:
            post_lap_time_arr = "{" + ",".join(str(x) for x in valid) + "}"
    start_time_value = _hhmm_to_time(start_time)
    conn.execute(
        text("""
            INSERT INTO races (
                race_id, race_date, course_cd, round_number, day_number, race_number,
                data_division, status, weekday_cd, race_name, race_name_sub, race_name_bracket,
                race_name_eng, race_name_sub_eng, race_name_bracket_eng,
                race_name_short_10, race_name_short_6, race_name_short_3, race_type,
                qualification_cd, weight_class_cd, eligibility_codes, graded_race_info,
                grade_cd, grade_cd_before, race_type_cd,
                distance, track_cd, course_type_cd, eligibility_name,
                distance_before, track_cd_before, course_type_cd_before,
                start_time, start_time_value, start_time_before,
                entry_count, starter_count, weather_cd, track_condition_cd, track_moisture,
                post_finisher_count, post_lap_time, post_steeplechase_mile_time,
                post_first_3f_time, post_first_4f_time, post_last_3f_time, post_last_4f_time,
                post_prize_money, post_prize_money_before, post_prize_money_additional, post_prize_money_additional_before,
                post_corner_info, post_record_update_type, post_record_type, post_record_time,
                jv_created_date
            ) VALUES (
                :race_id, :race_date, :course_cd, :round_number, :day_number, :race_number,
                :data_division, :status, :weekday_cd, :race_name, :race_name_sub, :race_name_bracket,
                :race_name_eng, :race_name_sub_eng, :race_name_bracket_eng,
                :race_name_short_10, :race_name_short_6, :race_name_short_3, :race_type,
                :qualification_cd, :weight_class_cd, CAST(:eligibility_codes AS jsonb), CAST(:graded_race_info AS jsonb),
                :grade_cd, :grade_cd_before, :race_type_cd,
                :distance, :track_cd, :course_type_cd, :eligibility_name,
                :distance_before, :track_cd_before, :course_type_cd_before,
                :start_time, :start_time_value, :start_time_before,
                :entry_count, :starter_count, :weather_cd, :track_condition_cd, :track_moisture,
                :post_finisher_count, CAST(:post_lap_time AS numeric[]), :post_steeplechase_mile_time,
                :post_first_3f_time, :post_first_4f_time, :post_last_3f_time, :post_last_4f_time,
                CAST(:post_prize_money AS jsonb), CAST(:post_prize_money_before AS jsonb),
                CAST(:post_prize_money_additional AS jsonb), CAST(:post_prize_money_additional_before AS jsonb),
                CAST(:post_corner_info AS jsonb), :post_record_update_type, :post_record_type, :post_record_time,
                :jv_created_date
            )
            ON CONFLICT (race_id) DO UPDATE SET
                race_date = EXCLUDED.race_date,
                data_division = COALESCE(EXCLUDED.data_division, races.data_division),
                status = CASE
                    WHEN EXCLUDED.status = 'CANCELLED' OR races.status = 'CANCELLED'
                        THEN 'CANCELLED'
                    WHEN EXCLUDED.status = 'COMPLETED' OR races.status = 'COMPLETED'
                        THEN 'COMPLETED'
                    ELSE COALESCE(EXCLUDED.status, races.status)
                END,
                weekday_cd = COALESCE(EXCLUDED.weekday_cd, races.weekday_cd),
                race_name = COALESCE(EXCLUDED.race_name, races.race_name),
                race_name_sub = COALESCE(EXCLUDED.race_name_sub, races.race_name_sub),
                race_name_bracket = COALESCE(EXCLUDED.race_name_bracket, races.race_name_bracket),
                race_name_eng = COALESCE(EXCLUDED.race_name_eng, races.race_name_eng),
                race_name_sub_eng = COALESCE(EXCLUDED.race_name_sub_eng, races.race_name_sub_eng),
                race_name_bracket_eng = COALESCE(EXCLUDED.race_name_bracket_eng, races.race_name_bracket_eng),
                race_name_short_10 = COALESCE(EXCLUDED.race_name_short_10, races.race_name_short_10),
                race_name_short_6 = COALESCE(EXCLUDED.race_name_short_6, races.race_name_short_6),
                race_name_short_3 = COALESCE(EXCLUDED.race_name_short_3, races.race_name_short_3),
                race_type = COALESCE(EXCLUDED.race_type, races.race_type),
                qualification_cd = COALESCE(EXCLUDED.qualification_cd, races.qualification_cd),
                weight_class_cd = COALESCE(EXCLUDED.weight_class_cd, races.weight_class_cd),
                eligibility_codes = COALESCE(EXCLUDED.eligibility_codes, races.eligibility_codes),
                graded_race_info = COALESCE(EXCLUDED.graded_race_info, races.graded_race_info),
                grade_cd = COALESCE(EXCLUDED.grade_cd, races.grade_cd),
                grade_cd_before = COALESCE(EXCLUDED.grade_cd_before, races.grade_cd_before),
                race_type_cd = COALESCE(EXCLUDED.race_type_cd, races.race_type_cd),
                distance = COALESCE(EXCLUDED.distance, races.distance),
                track_cd = COALESCE(EXCLUDED.track_cd, races.track_cd),
                course_type_cd = COALESCE(EXCLUDED.course_type_cd, races.course_type_cd),
                eligibility_name = COALESCE(EXCLUDED.eligibility_name, races.eligibility_name),
                distance_before = COALESCE(EXCLUDED.distance_before, races.distance_before),
                track_cd_before = COALESCE(EXCLUDED.track_cd_before, races.track_cd_before),
                course_type_cd_before = COALESCE(EXCLUDED.course_type_cd_before, races.course_type_cd_before),
                start_time = COALESCE(EXCLUDED.start_time, races.start_time),
                start_time_value = COALESCE(EXCLUDED.start_time_value, races.start_time_value),
                start_time_before = COALESCE(EXCLUDED.start_time_before, races.start_time_before),
                entry_count = COALESCE(EXCLUDED.entry_count, races.entry_count),
                starter_count = COALESCE(EXCLUDED.starter_count, races.starter_count),
                weather_cd = COALESCE(EXCLUDED.weather_cd, races.weather_cd),
                track_condition_cd = COALESCE(EXCLUDED.track_condition_cd, races.track_condition_cd),
                track_moisture = COALESCE(EXCLUDED.track_moisture, races.track_moisture),
                post_finisher_count = COALESCE(EXCLUDED.post_finisher_count, races.post_finisher_count),
                post_lap_time = COALESCE(EXCLUDED.post_lap_time, races.post_lap_time),
                post_steeplechase_mile_time = COALESCE(EXCLUDED.post_steeplechase_mile_time, races.post_steeplechase_mile_time),
                post_first_3f_time = COALESCE(EXCLUDED.post_first_3f_time, races.post_first_3f_time),
                post_first_4f_time = COALESCE(EXCLUDED.post_first_4f_time, races.post_first_4f_time),
                post_last_3f_time = COALESCE(EXCLUDED.post_last_3f_time, races.post_last_3f_time),
                post_last_4f_time = COALESCE(EXCLUDED.post_last_4f_time, races.post_last_4f_time),
                post_prize_money = COALESCE(EXCLUDED.post_prize_money, races.post_prize_money),
                post_prize_money_before = COALESCE(EXCLUDED.post_prize_money_before, races.post_prize_money_before),
                post_prize_money_additional = COALESCE(EXCLUDED.post_prize_money_additional, races.post_prize_money_additional),
                post_prize_money_additional_before = COALESCE(EXCLUDED.post_prize_money_additional_before, races.post_prize_money_additional_before),
                post_corner_info = COALESCE(EXCLUDED.post_corner_info, races.post_corner_info),
                post_record_update_type = COALESCE(EXCLUDED.post_record_update_type, races.post_record_update_type),
                post_record_type = COALESCE(EXCLUDED.post_record_type, races.post_record_type),
                post_record_time = COALESCE(EXCLUDED.post_record_time, races.post_record_time),
                jv_created_date = COALESCE(EXCLUDED.jv_created_date, races.jv_created_date)
        """),
        {
            "race_id": race_id,
            "race_date": race_date,
            "course_cd": course_cd,
            "round_number": round_number,
            "day_number": day_number,
            "race_number": race_number,
            "data_division": data_division,
            "status": status,
            "weekday_cd": weekday_cd,
            "race_name": race_name,
            "race_name_sub": race_name_sub,
            "race_name_bracket": race_name_bracket,
            "race_name_eng": race_name_eng,
            "race_name_sub_eng": race_name_sub_eng,
            "race_name_bracket_eng": race_name_bracket_eng,
            "race_name_short_10": race_name_short_10,
            "race_name_short_6": race_name_short_6,
            "race_name_short_3": race_name_short_3,
            "race_type": race_type,
            "qualification_cd": qualification_cd,
            "weight_class_cd": weight_class_cd,
            "eligibility_codes": eligibility_codes_json,
            "graded_race_info": graded_json,
            "grade_cd": grade_cd,
            "grade_cd_before": grade_cd_before,
            "race_type_cd": race_type_cd,
            "distance": distance,
            "track_cd": track_cd,
            "course_type_cd": course_type_cd,
            "eligibility_name": eligibility_name,
            "distance_before": distance_before,
            "track_cd_before": track_cd_before,
            "course_type_cd_before": course_type_cd_before,
            "start_time": start_time,
            "start_time_value": start_time_value,
            "start_time_before": start_time_before,
            "entry_count": entry_count,
            "starter_count": starter_count,
            "weather_cd": weather_cd,
            "track_condition_cd": track_condition_cd,
            "track_moisture": track_moisture,
            "post_finisher_count": post_finisher_count,
            "post_lap_time": post_lap_time_arr,
            "post_steeplechase_mile_time": post_steeplechase_mile_time,
            "post_first_3f_time": post_first_3f_time,
            "post_first_4f_time": post_first_4f_time,
            "post_last_3f_time": post_last_3f_time,
            "post_last_4f_time": post_last_4f_time,
            "post_prize_money": prize_json,
            "post_prize_money_before": prize_before_json,
            "post_prize_money_additional": prize_add_json,
            "post_prize_money_additional_before": prize_add_before_json,
            "post_corner_info": corner_json,
            "post_record_update_type": post_record_update_type,
            "post_record_type": post_record_type,
            "post_record_time": post_record_time,
            "jv_created_date": jv_created_date,
        },
    )


def _race_info_strip(v: Any) -> Optional[str]:
    """race_info の文字列を strip して None 化。"""
    if v is None or not isinstance(v, str):
        return None
    s = v.strip()
    return s if s else None


def build_race_params(
    conn: Conn,
    race_data: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    """RA パース結果から races UPSERT 用の params 辞書を組み立てる。

    Returns:
        params 辞書。race_id 生成に失敗した場合は None。
    """
    ctx = build_race_context(race_data)
    if ctx is None:
        return None
    (
        race_id,
        race_date,
        course_cd,
        race_number,
        weekday_cd,
        race_name,
        race_name_sub,
        race_name_short_10,
        race_name_short_6,
    ) = ctx
    round_number = race_data.get("race_id", {}).get("kaiji", "").zfill(2)
    day_number = race_data.get("race_id", {}).get("nichiji", "").zfill(2)
    ri = race_data.get("race_info", {})
    post_record_update_type = race_data.get("post_record_update_type")
    post_record_type, post_record_time = _lookup_course_record_for_race(
        conn,
        course_cd,
        race_data.get("track_cd"),
        race_data.get("distance"),
    )
    # JSONB のシリアライズ
    graded_race_info = race_data.get("graded_race_info")
    graded_json = json.dumps(graded_race_info) if graded_race_info is not None else None
    eligibility_codes = race_data.get("eligibility_codes")
    eligibility_codes_json = (
        json.dumps(eligibility_codes) if eligibility_codes is not None else None
    )
    post_prize_money = race_data.get("post_prize_money")
    prize_json = json.dumps(post_prize_money) if post_prize_money is not None else None
    post_prize_money_before = race_data.get("post_prize_money_before")
    prize_before_json = (
        json.dumps(post_prize_money_before)
        if post_prize_money_before is not None
        else None
    )
    post_prize_money_additional = race_data.get("post_prize_money_additional")
    prize_add_json = (
        json.dumps(post_prize_money_additional)
        if post_prize_money_additional is not None
        else None
    )
    post_prize_money_additional_before = race_data.get(
        "post_prize_money_additional_before"
    )
    prize_add_before_json = (
        json.dumps(post_prize_money_additional_before)
        if post_prize_money_additional_before is not None
        else None
    )
    post_corner_info = race_data.get("post_corner_info")
    corner_json = json.dumps(post_corner_info) if post_corner_info is not None else None
    post_lap_time = race_data.get("post_lap_time")
    post_lap_time_arr: Optional[str] = None
    if post_lap_time is not None and isinstance(post_lap_time, list):
        valid = [x for x in post_lap_time if x is not None]
        if valid:
            post_lap_time_arr = "{" + ",".join(str(x) for x in valid) + "}"
    start_time = race_data.get("start_time")
    start_time_value = _hhmm_to_time(start_time)
    return {
        "race_id": race_id,
        "race_date": race_date,
        "course_cd": course_cd,
        "round_number": round_number,
        "day_number": day_number,
        "race_number": race_number,
        "data_division": race_data.get("data_division") or None,
        "status": data_division_to_status(race_data.get("data_division")),
        "weekday_cd": weekday_cd,
        "race_name": race_name,
        "race_name_sub": race_name_sub,
        "race_name_bracket": _race_info_strip(ri.get("kakko")),
        "race_name_eng": _race_info_strip(ri.get("hondai_eng")),
        "race_name_sub_eng": _race_info_strip(ri.get("fukudai_eng")),
        "race_name_bracket_eng": _race_info_strip(ri.get("kakko_eng")),
        "race_name_short_10": race_name_short_10,
        "race_name_short_6": race_name_short_6,
        "race_name_short_3": _race_info_strip(ri.get("ryakusyo3")),
        "race_type": _race_info_strip(ri.get("kubun")),
        "qualification_cd": race_data.get("qualification_cd"),
        "weight_class_cd": race_data.get("weight_class_cd"),
        "eligibility_codes": eligibility_codes_json,
        "graded_race_info": graded_json,
        "grade_cd": loaders_common.normalize_grade_cd(race_data.get("grade_cd")),
        "grade_cd_before": loaders_common.normalize_grade_cd(
            race_data.get("grade_cd_before")
        ),
        "race_type_cd": race_data.get("race_type_cd"),
        "distance": race_data.get("distance"),
        "track_cd": race_data.get("track_cd"),
        "course_type_cd": race_data.get("course_type_cd"),
        "eligibility_name": race_data.get("eligibility_name"),
        "distance_before": race_data.get("distance_before"),
        "track_cd_before": race_data.get("track_cd_before"),
        "course_type_cd_before": race_data.get("course_type_cd_before"),
        "start_time": start_time,
        "start_time_value": start_time_value,
        "start_time_before": race_data.get("start_time_before"),
        "entry_count": race_data.get("entry_count"),
        "starter_count": race_data.get("starter_count"),
        "weather_cd": race_data.get("weather_cd"),
        "track_condition_cd": race_data.get("track_condition_cd"),
        "track_moisture": race_data.get("track_moisture"),
        "post_finisher_count": race_data.get("post_finisher_count"),
        "post_lap_time": post_lap_time_arr,
        "post_steeplechase_mile_time": race_data.get("post_steeplechase_mile_time"),
        "post_first_3f_time": race_data.get("post_first_3f_time"),
        "post_first_4f_time": race_data.get("post_first_4f_time"),
        "post_last_3f_time": race_data.get("post_last_3f_time"),
        "post_last_4f_time": race_data.get("post_last_4f_time"),
        "post_prize_money": prize_json,
        "post_prize_money_before": prize_before_json,
        "post_prize_money_additional": prize_add_json,
        "post_prize_money_additional_before": prize_add_before_json,
        "post_corner_info": corner_json,
        "post_record_update_type": post_record_update_type,
        "post_record_type": post_record_type,
        "post_record_time": post_record_time,
        "jv_created_date": race_data.get("jv_created_date"),
    }


def upsert_race_from_ra(engine: Engine, race_data: Dict[str, Any]) -> None:
    """RA パース結果で races を即時 UPSERT する。

    SE が先に来て minimal で races が作られた場合も、後から RA が来たときに
    full データに上書きされる。upsert 後に race_entries の冗長フィールド
    （track_cd, distance, track_condition_cd）を再同期する。
    """
    ctx = build_race_context(race_data)
    if ctx is None:
        return
    (
        race_id,
        race_date,
        course_cd,
        race_number,
        weekday_cd,
        race_name,
        race_name_sub,
        race_name_short_10,
        race_name_short_6,
    ) = ctx
    round_number = race_data.get("race_id", {}).get("kaiji", "").zfill(2)
    day_number = race_data.get("race_id", {}).get("nichiji", "").zfill(2)
    ri = race_data.get("race_info", {})
    with engine.begin() as conn:
        post_record_update_type = race_data.get("post_record_update_type")
        post_record_type, post_record_time = _lookup_course_record_for_race(
            conn,
            course_cd,
            race_data.get("track_cd"),
            race_data.get("distance"),
        )
        upsert_race(
            conn,
            race_id=race_id,
            race_date=race_date,
            course_cd=course_cd,
            round_number=round_number,
            day_number=day_number,
            race_number=race_number,
            data_division=race_data.get("data_division") or None,
            status=data_division_to_status(race_data.get("data_division")),
            weekday_cd=weekday_cd,
            race_name=race_name,
            race_name_sub=race_name_sub,
            race_name_bracket=_race_info_strip(ri.get("kakko")),
            race_name_eng=_race_info_strip(ri.get("hondai_eng")),
            race_name_sub_eng=_race_info_strip(ri.get("fukudai_eng")),
            race_name_bracket_eng=_race_info_strip(ri.get("kakko_eng")),
            race_name_short_10=race_name_short_10,
            race_name_short_6=race_name_short_6,
            race_name_short_3=_race_info_strip(ri.get("ryakusyo3")),
            race_type=_race_info_strip(ri.get("kubun")),
            qualification_cd=race_data.get("qualification_cd"),
            weight_class_cd=race_data.get("weight_class_cd"),
            eligibility_codes=race_data.get("eligibility_codes"),
            graded_race_info=race_data.get("graded_race_info"),
            grade_cd=loaders_common.normalize_grade_cd(race_data.get("grade_cd")),
            grade_cd_before=loaders_common.normalize_grade_cd(
                race_data.get("grade_cd_before")
            ),
            race_type_cd=race_data.get("race_type_cd"),
            distance=race_data.get("distance"),
            track_cd=race_data.get("track_cd"),
            course_type_cd=race_data.get("course_type_cd"),
            eligibility_name=race_data.get("eligibility_name"),
            distance_before=race_data.get("distance_before"),
            track_cd_before=race_data.get("track_cd_before"),
            course_type_cd_before=race_data.get("course_type_cd_before"),
            start_time=race_data.get("start_time"),
            start_time_before=race_data.get("start_time_before"),
            entry_count=race_data.get("entry_count"),
            starter_count=race_data.get("starter_count"),
            weather_cd=race_data.get("weather_cd"),
            track_condition_cd=race_data.get("track_condition_cd"),
            track_moisture=race_data.get("track_moisture"),
            post_finisher_count=race_data.get("post_finisher_count"),
            post_lap_time=race_data.get("post_lap_time"),
            post_steeplechase_mile_time=race_data.get("post_steeplechase_mile_time"),
            post_first_3f_time=race_data.get("post_first_3f_time"),
            post_first_4f_time=race_data.get("post_first_4f_time"),
            post_last_3f_time=race_data.get("post_last_3f_time"),
            post_last_4f_time=race_data.get("post_last_4f_time"),
            post_prize_money=race_data.get("post_prize_money"),
            post_prize_money_before=race_data.get("post_prize_money_before"),
            post_prize_money_additional=race_data.get("post_prize_money_additional"),
            post_prize_money_additional_before=race_data.get(
                "post_prize_money_additional_before"
            ),
            post_corner_info=race_data.get("post_corner_info"),
            post_record_update_type=post_record_update_type,
            post_record_type=post_record_type,
            post_record_time=post_record_time,
            jv_created_date=race_data.get("jv_created_date"),
        )
        # P2: races 更新後に race_entries の冗長フィールドを再同期
        sync_race_entries_redundant(conn, race_id)


def flush_race_and_entries(
    engine: Optional[Engine],
    race_data: Dict[str, Any],
    se_list: List[Dict[str, Any]],
    *,
    conn: Optional[Conn] = None,
    skip_redundant_sync: bool = False,
) -> Optional[str]:
    """
    1 race_id につき races と当該 race_entries を保存する。

    conn が None のときは engine.begin() で新規トランザクションを張り、処理後にコミットする。
    conn が渡されたときは既存トランザクション内で実行し、コミットは呼び出し側が行う（複数レースのバッチ用）。

    Args:
        engine: SQLAlchemy エンジン。conn を渡す場合は None でも構わない。
        skip_redundant_sync: True の場合、sync_race_entries_redundant をスキップする（バッチ化用）

    Returns:
        処理された race_id（バッチ用）。処理されなかった場合は None。
    """
    ctx = build_race_context(race_data)
    if ctx is None:
        logger.warning("レースコンテキストが組み立てられませんでした（RA スキップ）")
        return None
    (
        race_id,
        race_date,
        course_cd,
        race_number,
        weekday_cd,
        race_name,
        race_name_sub,
        race_name_short_10,
        race_name_short_6,
    ) = ctx
    round_number = race_data.get("race_id", {}).get("kaiji", "").zfill(2)
    day_number = race_data.get("race_id", {}).get("nichiji", "").zfill(2)
    ri = race_data.get("race_info", {})

    def _do_flush(c: Conn) -> None:
        post_record_update_type = race_data.get("post_record_update_type")
        post_record_type, post_record_time = _lookup_course_record_for_race(
            c,
            course_cd,
            race_data.get("track_cd"),
            race_data.get("distance"),
        )
        upsert_race(
            c,
            race_id=race_id,
            race_date=race_date,
            course_cd=course_cd,
            round_number=round_number,
            day_number=day_number,
            race_number=race_number,
            data_division=race_data.get("data_division") or None,
            status=data_division_to_status(race_data.get("data_division")),
            weekday_cd=weekday_cd,
            race_name=race_name,
            race_name_sub=race_name_sub,
            race_name_bracket=_race_info_strip(ri.get("kakko")),
            race_name_eng=_race_info_strip(ri.get("hondai_eng")),
            race_name_sub_eng=_race_info_strip(ri.get("fukudai_eng")),
            race_name_bracket_eng=_race_info_strip(ri.get("kakko_eng")),
            race_name_short_10=race_name_short_10,
            race_name_short_6=race_name_short_6,
            race_name_short_3=_race_info_strip(ri.get("ryakusyo3")),
            race_type=_race_info_strip(ri.get("kubun")),
            qualification_cd=race_data.get("qualification_cd"),
            weight_class_cd=race_data.get("weight_class_cd"),
            eligibility_codes=race_data.get("eligibility_codes"),
            graded_race_info=race_data.get("graded_race_info"),
            grade_cd=loaders_common.normalize_grade_cd(race_data.get("grade_cd")),
            grade_cd_before=loaders_common.normalize_grade_cd(
                race_data.get("grade_cd_before")
            ),
            race_type_cd=race_data.get("race_type_cd"),
            distance=race_data.get("distance"),
            track_cd=race_data.get("track_cd"),
            course_type_cd=race_data.get("course_type_cd"),
            eligibility_name=race_data.get("eligibility_name"),
            distance_before=race_data.get("distance_before"),
            track_cd_before=race_data.get("track_cd_before"),
            course_type_cd_before=race_data.get("course_type_cd_before"),
            start_time=race_data.get("start_time"),
            start_time_before=race_data.get("start_time_before"),
            entry_count=race_data.get("entry_count"),
            starter_count=race_data.get("starter_count"),
            weather_cd=race_data.get("weather_cd"),
            track_condition_cd=race_data.get("track_condition_cd"),
            track_moisture=race_data.get("track_moisture"),
            post_finisher_count=race_data.get("post_finisher_count"),
            post_lap_time=race_data.get("post_lap_time"),
            post_steeplechase_mile_time=race_data.get("post_steeplechase_mile_time"),
            post_first_3f_time=race_data.get("post_first_3f_time"),
            post_first_4f_time=race_data.get("post_first_4f_time"),
            post_last_3f_time=race_data.get("post_last_3f_time"),
            post_last_4f_time=race_data.get("post_last_4f_time"),
            post_prize_money=race_data.get("post_prize_money"),
            post_prize_money_before=race_data.get("post_prize_money_before"),
            post_prize_money_additional=race_data.get("post_prize_money_additional"),
            post_prize_money_additional_before=race_data.get(
                "post_prize_money_additional_before"
            ),
            post_corner_info=race_data.get("post_corner_info"),
            post_record_update_type=post_record_update_type,
            post_record_type=post_record_type,
            post_record_time=post_record_time,
            jv_created_date=race_data.get("jv_created_date"),
        )
        loaders_masters.ensure_stub_masters_for_race_entries(c, se_list)
        jockey_name_map, trainer_name_map = _fetch_jockey_trainer_names_batch(
            c, se_list
        )
        upsert_race_entries_batch(
            c,
            race_id,
            race_date,
            course_cd,
            se_list,
            jockey_name_map=jockey_name_map,
            trainer_name_map=trainer_name_map,
        )
        if not skip_redundant_sync:
            sync_race_entries_redundant(c, race_id)

    try:
        if conn is not None:
            _do_flush(conn)
        else:
            if engine is None:
                raise ValueError("engine か conn のいずれかが必要である")
            with engine.begin() as c:
                _do_flush(c)
    except Exception as e:
        logger.error("レース+出走馬の保存に失敗: %s - %s", race_id, e)
        raise
    return race_id


def data_division_to_status(data_division: Optional[str]) -> str:
    """data_division からレースステータスを導出する."""
    if data_division in ("3", "4", "5", "6", "7", "A", "B"):
        return "COMPLETED"
    if data_division == "9":
        return "CANCELLED"
    return "SCHEDULED"


def link_postponed_races(conn: Conn, race_ids: Optional[List[str]] = None) -> int:
    """順延レースのリンク（postponed_to_date / original_date）を設定する.

    同一「論理レース枠」（course_cd + round_number + day_number + race_number）を
    共有するが race_id が異なるレース同士を検出し、双方向にリンクする。

    Args:
        conn: DB 接続
        race_ids: 対象を限定する場合の race_id リスト（None で全件）

    Returns:
        リンクを設定したペア数
    """
    where_clause = ""
    params: Dict[str, Any] = {}
    if race_ids:
        where_clause = " AND (c.race_id = ANY(:race_ids) OR r.race_id = ANY(:race_ids))"
        params["race_ids"] = race_ids

    # CANCELLED ↔ SCHEDULED/COMPLETED のペアを検出
    rows = conn.execute(
        text(f"""
            SELECT c.race_id AS cancelled_id, r.race_date AS replacement_date,
                   r.race_id AS replacement_id, c.race_date AS cancelled_date
            FROM races c
            JOIN races r ON c.course_cd = r.course_cd
                        AND c.round_number = r.round_number
                        AND c.day_number = r.day_number
                        AND c.race_number = r.race_number
                        AND c.race_id != r.race_id
            WHERE c.status = 'CANCELLED'
              AND r.status IN ('SCHEDULED', 'COMPLETED')
              AND (c.postponed_to_date IS NULL OR r.original_date IS NULL)
              {where_clause}
        """),
        params,
    ).fetchall()

    if not rows:
        return 0

    for row in rows:
        cancelled_id = row[0]
        replacement_date = row[1]
        replacement_id = row[2]
        cancelled_date = row[3]
        # 中止側に順延先日付を設定
        conn.execute(
            text(
                "UPDATE races SET postponed_to_date = :to_date"
                " WHERE race_id = :race_id AND postponed_to_date IS NULL"
            ),
            {"to_date": replacement_date, "race_id": cancelled_id},
        )
        # 順延先に元の日付を設定
        conn.execute(
            text(
                "UPDATE races SET original_date = :orig_date"
                " WHERE race_id = :race_id AND original_date IS NULL"
            ),
            {"orig_date": cancelled_date, "race_id": replacement_id},
        )

    count = len(rows)
    if count > 0:
        logger.info("順延リンクを %d ペア設定", count)
    return count
