"""コース情報（courses）とコースレコード（course_records）の UPSERT — insertmanyvalues 最適化版."""

from __future__ import annotations

import csv
import logging
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from sqlalchemy import Column, Date, Integer, MetaData, Numeric, String, Table, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Engine

Conn = Any

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------
# テーブル定義（insertmanyvalues 用）
# --------------------------------------------------------------------------
_metadata = MetaData()

_courses_table = Table(
    "courses",
    _metadata,
    Column("course_cd", String(2), nullable=False),
    Column("track_cd", String(2), nullable=False),
    Column("distance", Integer, nullable=False),
    Column("modification_date", Date),
    Column("course_description", String),
    Column("jv_created_date", Date),
)

_course_records_table = Table(
    "course_records",
    _metadata,
    Column("course_cd", String(2), nullable=False),
    Column("track_cd", String(2), nullable=False),
    Column("distance", Integer, nullable=False),
    Column("record_category", String(1), nullable=False),
    Column("record_time", String(4)),
    Column("record_time_sec", Numeric(6, 2)),
    Column("set_race_id", String(12)),
    Column("set_date", Date),
)


# --------------------------------------------------------------------------
# courses UPSERT
# --------------------------------------------------------------------------


def _prepare_course_row(data: dict[str, Any]) -> dict[str, Any] | None:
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
        "course_cd": course_cd,
        "track_cd": track_cd,
        "distance": distance_int,
        "modification_date": data.get("modification_date"),
        "course_description": data.get("course_description"),
        "jv_created_date": data.get("jv_created_date"),
    }


def _dedupe_rows_by_composite_key(
    rows: list[dict[str, Any]],
    key_fields: list[str],
) -> list[dict[str, Any]]:
    """複合キーで重複を除き、最後の出現を残す。"""
    seen: dict[tuple, dict[str, Any]] = {}
    for r in rows:
        key = tuple(r.get(f) for f in key_fields)
        if None not in key:
            seen[key] = r
    return list(seen.values())


def upsert_courses_batch(conn: Conn, rows: list[dict[str, Any]]) -> None:
    """courses を insertmanyvalues で UPSERT する。conn 必須。"""
    if not rows:
        return
    valid_rows: list[dict[str, Any]] = []
    for data in rows:
        row = _prepare_course_row(data)
        if row is not None:
            valid_rows.append(row)
    if not valid_rows:
        return
    valid_rows = _dedupe_rows_by_composite_key(
        valid_rows, ["course_cd", "track_cd", "distance"]
    )
    if not valid_rows:
        return
    stmt = pg_insert(_courses_table).values(valid_rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["course_cd", "track_cd", "distance"],
        set_={
            "modification_date": stmt.excluded.modification_date,
            "course_description": stmt.excluded.course_description,
            "jv_created_date": stmt.excluded.jv_created_date,
        },
    )
    conn.execute(stmt)


def upsert_course(engine: Engine, data: dict[str, Any]) -> None:
    """courses を UPSERT（キー: course_cd, track_cd, distance）。"""
    row = _prepare_course_row(data)
    if row is None:
        return
    stmt = pg_insert(_courses_table).values([row])
    stmt = stmt.on_conflict_do_update(
        index_elements=["course_cd", "track_cd", "distance"],
        set_={
            "modification_date": stmt.excluded.modification_date,
            "course_description": stmt.excluded.course_description,
            "jv_created_date": stmt.excluded.jv_created_date,
        },
    )
    with engine.begin() as conn:
        conn.execute(stmt)


# --------------------------------------------------------------------------
# course_records UPSERT
# --------------------------------------------------------------------------


def _record_time_to_seconds(record_time: str | None) -> float | None:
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


def _prepare_course_record_row(data: dict[str, Any]) -> dict[str, Any] | None:
    """1件分の course_records 用パラメータを組み立てる。"""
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
        "course_cd": course_cd,
        "track_cd": track_cd,
        "distance": distance,
        "record_category": record_category,
        "record_time": record_time,
        "record_time_sec": record_time_sec,
        "set_race_id": set_race_id,
        "set_date": set_date,
    }


def upsert_course_records_batch(conn: Conn, rows: list[dict[str, Any]]) -> None:
    """course_records を insertmanyvalues で UPSERT する。conn 必須。"""
    if not rows:
        return
    valid_rows: list[dict[str, Any]] = []
    for data in rows:
        row = _prepare_course_record_row(data)
        if row is not None:
            valid_rows.append(row)
    if not valid_rows:
        return
    valid_rows = _dedupe_rows_by_composite_key(
        valid_rows, ["course_cd", "track_cd", "distance", "record_category"]
    )
    if not valid_rows:
        return
    stmt = pg_insert(_course_records_table).values(valid_rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["course_cd", "track_cd", "distance", "record_category"],
        set_={
            "record_time": stmt.excluded.record_time,
            "record_time_sec": stmt.excluded.record_time_sec,
            "set_race_id": stmt.excluded.set_race_id,
            "set_date": stmt.excluded.set_date,
        },
    )
    conn.execute(stmt)


# --------------------------------------------------------------------------
# 手入力データ（straight_distance, elevation_diff, rotation_direction, full_gate）
# の CSV 一括更新
# --------------------------------------------------------------------------


def _parse_manual_row(
    row: dict[str, str],
) -> dict[str, Any] | None:
    """CSV の 1 行を手入力カラム更新用のパラメータ辞書に変換する。"""
    course_cd = (row.get("course_cd") or "").strip()
    track_cd = (row.get("track_cd") or "").strip()
    distance_raw = (row.get("distance") or "").strip()
    if not course_cd or not track_cd or not distance_raw:
        return None
    try:
        distance = int(distance_raw)
    except (TypeError, ValueError):
        return None

    straight_raw = (row.get("straight_distance") or "").strip()
    elevation_raw = (row.get("elevation_diff") or "").strip()
    rotation_raw = (row.get("rotation_direction") or "").strip()
    full_gate_raw = (row.get("full_gate") or "").strip()

    if (
        not straight_raw
        and not elevation_raw
        and not rotation_raw
        and not full_gate_raw
    ):
        return None

    straight_distance: Decimal | None = None
    if straight_raw:
        try:
            straight_distance = Decimal(straight_raw)
        except InvalidOperation:
            pass

    elevation_diff: Decimal | None = None
    if elevation_raw:
        try:
            elevation_diff = Decimal(elevation_raw)
        except InvalidOperation:
            pass

    rotation_direction: str | None = rotation_raw or None

    full_gate: int | None = None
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

    Returns:
        更新した行数。
    """
    csv_path = Path(csv_path)
    if not csv_path.exists():
        msg = f"CSV ファイルが見つからない: {csv_path}"
        raise FileNotFoundError(msg)

    rows: list[dict[str, Any]] = []
    with open(csv_path, encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for raw_row in reader:
            parsed = _parse_manual_row(raw_row)
            if parsed is not None:
                rows.append(parsed)

    if not rows:
        logger.info("手入力データが 0 件であるため更新をスキップする")
        return 0

    rows = _dedupe_rows_by_composite_key(rows, ["course_cd", "track_cd", "distance"])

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
