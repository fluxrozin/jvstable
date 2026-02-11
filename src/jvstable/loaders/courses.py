"""コース情報（courses）とコースレコード（course_records）の UPSERT（単件・バッチ）."""

import csv
import logging
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy import text
from sqlalchemy.engine import Engine

# Connection は begin() の戻り値（Connection 互換）
Conn = Any

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------
# courses UPSERT
# --------------------------------------------------------------------------


def _course_row_params(data: Dict[str, Any], idx: int) -> Dict[str, Any] | None:
    """1件分の courses 用パラメータを組み立てる。"""
    course_cd = data.get("course_cd")
    track_cd = data.get("track_cd")
    distance = data.get("distance")
    if not course_cd or not track_cd or distance is None:
        return None
    try:
        distance_int = int(distance)
    except (TypeError, ValueError):
        return None
    return {
        f"course_cd_{idx}": course_cd,
        f"track_cd_{idx}": track_cd,
        f"distance_{idx}": distance_int,
        f"modification_date_{idx}": data.get("modification_date"),
        f"course_description_{idx}": data.get("course_description"),
        f"jv_created_date_{idx}": data.get("jv_created_date"),
    }


def _dedupe_rows_by_key(
    rows: List[Dict[str, Any]],
    key_fields: List[str],
) -> List[Dict[str, Any]]:
    """キーで重複を除き、最後の出現を残す。"""
    seen: Dict[tuple, Dict[str, Any]] = {}
    for r in rows:
        key = tuple(r.get(f) for f in key_fields)
        if key is not None and len(key) == len(key_fields):
            seen[key] = r
    return list(seen.values())


def upsert_courses_batch(conn: Conn, rows: List[Dict[str, Any]]) -> None:
    """courses を複数行で 1 回の INSERT ON CONFLICT で UPSERT する。conn 必須。"""
    if not rows:
        return
    rows = _dedupe_rows_by_key(rows, ["course_cd", "track_cd", "distance"])
    if not rows:
        return
    params_list: List[Dict[str, Any]] = []
    for idx, data in enumerate(rows):
        p = _course_row_params(data, idx)
        if p:
            params_list.append(p)
    if not params_list:
        return
    n = len(params_list)
    flat: Dict[str, Any] = {}
    for p in params_list:
        flat.update(p)
    placeholders = [
        f"(:course_cd_{i}, :track_cd_{i}, :distance_{i},"
        f" :modification_date_{i}, :course_description_{i}, :jv_created_date_{i})"
        for i in range(n)
    ]
    stmt = text(
        "INSERT INTO courses ("
        " course_cd, track_cd, distance, modification_date, course_description, jv_created_date"
        ") VALUES "
        + ", ".join(placeholders)
        + """
        ON CONFLICT (course_cd, track_cd, distance) DO UPDATE SET
            modification_date = EXCLUDED.modification_date,
            course_description = EXCLUDED.course_description,
            jv_created_date = EXCLUDED.jv_created_date
        """
    )
    conn.execute(stmt, flat)


def upsert_course(engine: Engine, data: Dict[str, Any]) -> None:
    """courses を UPSERT（キー: course_cd, track_cd, distance）。"""
    course_cd = data.get("course_cd")
    track_cd = data.get("track_cd")
    distance = data.get("distance")
    if not course_cd or not track_cd or distance is None:
        return
    try:
        distance_int = int(distance)
    except (TypeError, ValueError):
        return
    modification_date = data.get("modification_date")
    course_description = data.get("course_description")
    jv_created_date = data.get("jv_created_date")
    with engine.begin() as conn:
        conn.execute(
            text("""
                INSERT INTO courses (
                    course_cd, track_cd, distance,
                    modification_date, course_description, jv_created_date
                ) VALUES (
                    :course_cd, :track_cd, :distance,
                    :modification_date, :course_description, :jv_created_date
                )
                ON CONFLICT (course_cd, track_cd, distance) DO UPDATE SET
                    modification_date = EXCLUDED.modification_date,
                    course_description = EXCLUDED.course_description,
                    jv_created_date = EXCLUDED.jv_created_date
            """),
            {
                "course_cd": course_cd,
                "track_cd": track_cd,
                "distance": distance_int,
                "modification_date": modification_date,
                "course_description": course_description,
                "jv_created_date": jv_created_date,
            },
        )


# --------------------------------------------------------------------------
# course_records UPSERT
# --------------------------------------------------------------------------


def _record_time_to_seconds(record_time: Optional[str]) -> Optional[float]:
    """JV-Data のレコードタイム（4桁: 分1桁・秒2桁・1/10秒1桁）を秒数に変換する。"""
    if not record_time or len(record_time) != 4:
        return None
    try:
        minutes = int(record_time[0:1])
        seconds = int(record_time[1:3])
        tenths = int(record_time[3:4]) / 10.0
        return round(minutes * 60 + seconds + tenths, 2)
    except (ValueError, TypeError):
        return None


def _dedupe_course_records_rows(
    rows: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """course_records を (course_cd, track_cd, distance, record_category) で重複除去。"""
    seen: Dict[tuple, Dict[str, Any]] = {}
    for data in rows:
        k = (
            data.get("course_cd"),
            data.get("track_cd"),
            data.get("distance"),
            data.get("record_category"),
        )
        if all(x is not None for x in k):
            seen[k] = data
    return list(seen.values())


def _course_record_row_params(data: Dict[str, Any], i: int) -> Optional[Dict[str, Any]]:
    """1件分の course_records 用パラメータを接尾辞 _i 付きで返す。"""
    course_cd_raw = data.get("course_cd")
    track_cd_raw = data.get("track_cd")
    distance = data.get("distance")
    record_category = data.get("record_category")
    if (
        course_cd_raw is None
        or track_cd_raw is None
        or distance is None
        or record_category is None
    ):
        return None
    course_cd = (
        (str(course_cd_raw).strip().zfill(2)) if str(course_cd_raw).strip() else ""
    )
    track_cd = (str(track_cd_raw).strip().zfill(2)) if str(track_cd_raw).strip() else ""
    record_time = (data.get("record_time") or "").strip() or None
    record_time_sec = _record_time_to_seconds(record_time)
    set_race_id = (data.get("set_race_id") or "").strip() or None
    set_date = (data.get("set_date") or "").strip() or None
    return {
        f"course_cd_{i}": course_cd,
        f"track_cd_{i}": track_cd,
        f"distance_{i}": distance,
        f"record_category_{i}": record_category,
        f"record_time_{i}": record_time,
        f"record_time_sec_{i}": record_time_sec,
        f"set_race_id_{i}": set_race_id,
        f"set_date_{i}": set_date,
    }


def upsert_course_records_batch(conn: Conn, rows: List[Dict[str, Any]]) -> None:
    """course_records を複数行で 1 回の INSERT ON CONFLICT で UPSERT する。conn 必須。"""
    if not rows:
        return
    rows = _dedupe_course_records_rows(rows)
    if not rows:
        return
    params_list: List[Dict[str, Any]] = []
    for idx, data in enumerate(rows):
        p = _course_record_row_params(data, idx)
        if p:
            params_list.append(p)
    if not params_list:
        return
    n = len(params_list)
    flat: Dict[str, Any] = {}
    for p in params_list:
        flat.update(p)
    placeholders = [
        f"(:course_cd_{i}, :track_cd_{i}, :distance_{i}, :record_category_{i},"
        f" :record_time_{i}, :record_time_sec_{i}, :set_race_id_{i}, CAST(:set_date_{i} AS date))"
        for i in range(n)
    ]
    stmt = text(
        "INSERT INTO course_records (course_cd, track_cd, distance, record_category,"
        " record_time, record_time_sec, set_race_id, set_date) VALUES "
        + ", ".join(placeholders)
        + """
        ON CONFLICT (course_cd, track_cd, distance, record_category) DO UPDATE SET
            record_time = EXCLUDED.record_time,
            record_time_sec = EXCLUDED.record_time_sec,
            set_race_id = EXCLUDED.set_race_id,
            set_date = EXCLUDED.set_date
        """
    )
    conn.execute(stmt, flat)


# --------------------------------------------------------------------------
# 手入力データ（straight_distance, elevation_diff, rotation_direction, full_gate）
# の CSV 一括更新
# --------------------------------------------------------------------------


def _parse_manual_row(
    row: Dict[str, str],
) -> Optional[Dict[str, Any]]:
    """CSV の 1 行を手入力カラム更新用のパラメータ辞書に変換する。

    必須キー (course_cd, track_cd, distance) が不足、または
    手入力カラムが 4 つとも空の場合は None を返す。
    """
    course_cd = (row.get("course_cd") or "").strip()
    track_cd = (row.get("track_cd") or "").strip()
    distance_raw = (row.get("distance") or "").strip()
    if not course_cd or not track_cd or not distance_raw:
        return None
    try:
        distance = int(distance_raw)
    except (TypeError, ValueError):
        return None

    # 手入力 4 カラムのパース
    straight_raw = (row.get("straight_distance") or "").strip()
    elevation_raw = (row.get("elevation_diff") or "").strip()
    rotation_raw = (row.get("rotation_direction") or "").strip()
    full_gate_raw = (row.get("full_gate") or "").strip()

    # 4 カラムすべて空なら更新不要
    if (
        not straight_raw
        and not elevation_raw
        and not rotation_raw
        and not full_gate_raw
    ):
        return None

    straight_distance: Optional[Decimal] = None
    if straight_raw:
        try:
            straight_distance = Decimal(straight_raw)
        except InvalidOperation:
            pass

    elevation_diff: Optional[Decimal] = None
    if elevation_raw:
        try:
            elevation_diff = Decimal(elevation_raw)
        except InvalidOperation:
            pass

    rotation_direction: Optional[str] = rotation_raw or None

    full_gate: Optional[int] = None
    if full_gate_raw:
        try:
            full_gate = int(full_gate_raw)
        except (TypeError, ValueError):
            pass

    return {
        "course_cd": course_cd,
        "track_cd": track_cd,
        "distance": distance,
        "straight_distance": straight_distance,
        "elevation_diff": elevation_diff,
        "rotation_direction": rotation_direction,
        "full_gate": full_gate,
    }


def update_courses_manual_columns(engine: Engine, csv_path: str | Path) -> int:
    """CSV ファイルから手入力カラムを読み込み、courses テーブルを UPDATE する。

    CSV は (course_cd, track_cd, distance) をキーとして既存レコードにマッチさせ、
    straight_distance, elevation_diff, rotation_direction, full_gate を更新する。
    対象行が courses テーブルに存在しない場合はスキップする（INSERT しない）。

    Returns:
        更新した行数。
    """
    csv_path = Path(csv_path)
    if not csv_path.exists():
        msg = f"CSV ファイルが見つからない: {csv_path}"
        raise FileNotFoundError(msg)

    rows: list[Dict[str, Any]] = []
    with open(csv_path, encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for raw_row in reader:
            parsed = _parse_manual_row(raw_row)
            if parsed is not None:
                rows.append(parsed)

    if not rows:
        logger.info("手入力データが 0 件であるため更新をスキップする")
        return 0

    # キーで重複除去（最後の出現を優先）
    rows = _dedupe_rows_by_key(rows, ["course_cd", "track_cd", "distance"])

    updated = 0
    with engine.begin() as conn:
        for row in rows:
            result = conn.execute(
                text("""
                    UPDATE courses
                    SET straight_distance = :straight_distance,
                        elevation_diff    = :elevation_diff,
                        rotation_direction = :rotation_direction,
                        full_gate         = :full_gate,
                        updated_at        = CURRENT_TIMESTAMP
                    WHERE course_cd = :course_cd
                      AND track_cd  = :track_cd
                      AND distance  = :distance
                """),
                row,
            )
            updated += result.rowcount

    logger.info(
        "courses 手入力データ更新完了: CSV %d 件中 %d 件を更新",
        len(rows),
        updated,
    )
    return updated
