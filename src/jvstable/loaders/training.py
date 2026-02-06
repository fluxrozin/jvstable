"""調教記録（training_records）の UPSERT（単件・バッチ）."""

import json
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import text
from sqlalchemy.engine import Engine

# Connection は begin() の戻り値（Connection 互換）
Conn = Any


def _training_row_params(data: Dict[str, Any], idx: int) -> Dict[str, Any] | None:
    """1件分の training_records 用パラメータを組み立てる。"""
    horse_cd = data.get("horse_cd")
    training_date = data.get("training_date")
    training_time = data.get("training_time")
    course_type = data.get("course_type")
    training_course_cd = data.get("training_course_cd")
    if not horse_cd or not training_date or not course_type:
        return None
    lap_times_raw = data.get("lap_times")
    lap_times_json: str | None = None
    if isinstance(lap_times_raw, list):
        lap_times_json = json.dumps(lap_times_raw)
    training_timestamp = None
    if training_date and training_time and len(training_time) >= 4:
        try:
            h, m = int(training_time[:2]), int(training_time[2:4])
            if 0 <= h <= 23 and 0 <= m <= 59:
                training_timestamp = datetime.strptime(
                    f"{training_date} {h:02d}:{m:02d}:00", "%Y-%m-%d %H:%M:%S"
                )
        except (ValueError, TypeError):
            pass
    return {
        f"horse_cd_{idx}": horse_cd,
        f"training_date_{idx}": training_date,
        f"training_time_{idx}": training_time,
        f"training_timestamp_{idx}": training_timestamp,
        f"training_center_type_{idx}": data.get("training_center_type"),
        f"course_type_{idx}": course_type,
        f"training_course_cd_{idx}": training_course_cd,
        f"track_direction_{idx}": data.get("track_direction"),
        f"lap_times_{idx}": lap_times_json,
        f"furlong_4_time_{idx}": data.get("furlong_4_time"),
        f"lap_1_time_{idx}": data.get("lap_1_time"),
        f"source_type_{idx}": data.get("source_type"),
        f"track_condition_{idx}": data.get("track_condition"),
        f"evaluation_rank_{idx}": data.get("evaluation_rank"),
        f"training_comment_{idx}": data.get("training_comment"),
        f"race_id_{idx}": data.get("race_id"),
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


def ensure_stub_horses_for_training_batch(conn: Conn, horse_cds: List[str]) -> None:
    """バッチ内の horse_cd のうち、horses に存在しないものをゴーストで挿入する。"""
    if not horse_cds:
        return
    unique_cds = list(dict.fromkeys(c for c in horse_cds if c))
    if not unique_cds:
        return
    existing = conn.execute(
        text("SELECT horse_cd FROM horses WHERE horse_cd = ANY(:ids)"),
        {"ids": unique_cds},
    ).fetchall()
    existing_set = {r[0] for r in existing}
    missing = [c for c in unique_cds if c not in existing_set]
    if not missing:
        return
    for horse_cd in missing:
        conn.execute(
            text("""
                INSERT INTO horses (horse_cd, horse_name, is_stub)
                VALUES (:horse_cd, :horse_name, TRUE)
                ON CONFLICT (horse_cd) DO NOTHING
            """),
            {"horse_cd": horse_cd, "horse_name": horse_cd},
        )


def upsert_training_records_batch(conn: Conn, rows: List[Dict[str, Any]]) -> None:
    """training_records を複数行で 1 回の INSERT ON CONFLICT で UPSERT する。conn 必須。"""
    if not rows:
        return
    rows = _dedupe_rows_by_key(
        rows,
        [
            "horse_cd",
            "training_date",
            "training_time",
            "course_type",
            "training_course_cd",
        ],
    )
    if not rows:
        return
    horse_cds: List[str] = [
        c for r in rows for c in [r.get("horse_cd")] if c is not None
    ]
    ensure_stub_horses_for_training_batch(conn, horse_cds)

    params_list: List[Dict[str, Any]] = []
    for idx, data in enumerate(rows):
        p = _training_row_params(data, idx)
        if p:
            params_list.append(p)
    if not params_list:
        return
    n = len(params_list)
    flat: Dict[str, Any] = {}
    for p in params_list:
        flat.update(p)
    placeholders = [
        f"(:horse_cd_{i}, :training_date_{i}, :training_time_{i}, :training_timestamp_{i},"
        f" :training_center_type_{i}, :course_type_{i}, :training_course_cd_{i}, :track_direction_{i},"
        f" CAST(:lap_times_{i} AS JSONB), :furlong_4_time_{i}, :lap_1_time_{i}, :source_type_{i},"
        f" :track_condition_{i}, :evaluation_rank_{i}, :training_comment_{i}, :race_id_{i},"
        f" :jv_created_date_{i})"
        for i in range(n)
    ]
    stmt = text(
        "INSERT INTO training_records ("
        " horse_cd, training_date, training_time, training_timestamp,"
        " training_center_type, course_type, training_course_cd, track_direction,"
        " lap_times, furlong_4_time, lap_1_time, source_type,"
        " track_condition, evaluation_rank, training_comment, race_id, jv_created_date"
        ") VALUES "
        + ", ".join(placeholders)
        + """
        ON CONFLICT (horse_cd, training_date, training_time, course_type, training_course_cd)
        DO UPDATE SET
            training_timestamp = EXCLUDED.training_timestamp,
            training_center_type = EXCLUDED.training_center_type,
            track_direction = EXCLUDED.track_direction,
            lap_times = EXCLUDED.lap_times,
            furlong_4_time = EXCLUDED.furlong_4_time,
            lap_1_time = EXCLUDED.lap_1_time,
            source_type = EXCLUDED.source_type,
            track_condition = EXCLUDED.track_condition,
            evaluation_rank = EXCLUDED.evaluation_rank,
            training_comment = EXCLUDED.training_comment,
            race_id = EXCLUDED.race_id,
            jv_created_date = EXCLUDED.jv_created_date,
            updated_at = CURRENT_TIMESTAMP
        """
    )
    conn.execute(stmt, flat)


# --------------------------------------------------------------------------
# 単件 UPSERT
# --------------------------------------------------------------------------


def upsert_training_record(engine: Engine, data: Dict[str, Any]) -> None:
    """training_records を UPSERT（キー: horse_cd, training_date, training_time, course_type）。

    馬が未登録の場合はゴーストで挿入する。
    """
    horse_cd = data.get("horse_cd")
    training_date = data.get("training_date")
    training_time = data.get("training_time")
    course_type = data.get("course_type")
    if not horse_cd or not training_date or not course_type:
        return
    lap_times_raw = data.get("lap_times")
    lap_times_json: Optional[str] = None
    if isinstance(lap_times_raw, list):
        lap_times_json = json.dumps(lap_times_raw)
    training_timestamp = None
    if training_date and training_time and len(training_time) >= 4:
        try:
            h, m = int(training_time[:2]), int(training_time[2:4])
            if 0 <= h <= 23 and 0 <= m <= 59:
                training_timestamp = datetime.strptime(
                    f"{training_date} {h:02d}:{m:02d}:00", "%Y-%m-%d %H:%M:%S"
                )
        except (ValueError, TypeError):
            pass
    with engine.begin() as conn:
        row = conn.execute(
            text("SELECT 1 FROM horses WHERE horse_cd = :cd"),
            {"cd": horse_cd},
        ).fetchone()
        if not row:
            conn.execute(
                text("""
                    INSERT INTO horses (horse_cd, horse_name, is_stub)
                    VALUES (:horse_cd, :horse_name, TRUE)
                    ON CONFLICT (horse_cd) DO NOTHING
                """),
                {"horse_cd": horse_cd, "horse_name": horse_cd},
            )
        conn.execute(
            text("""
                INSERT INTO training_records (
                    horse_cd, training_date, training_time, training_timestamp,
                    training_center_type, course_type, track_direction,
                    lap_times, furlong_4_time, lap_1_time, source_type, jv_created_date
                ) VALUES (
                    :horse_cd, :training_date, :training_time, :training_timestamp,
                    :training_center_type, :course_type, :track_direction,
                    CAST(:lap_times AS JSONB), :furlong_4_time, :lap_1_time, :source_type, :jv_created_date
                )
                ON CONFLICT (horse_cd, training_date, training_time, course_type)
                DO UPDATE SET
                    training_timestamp = EXCLUDED.training_timestamp,
                    training_center_type = EXCLUDED.training_center_type,
                    track_direction = EXCLUDED.track_direction,
                    lap_times = EXCLUDED.lap_times,
                    furlong_4_time = EXCLUDED.furlong_4_time,
                    lap_1_time = EXCLUDED.lap_1_time,
                    source_type = EXCLUDED.source_type,
                    jv_created_date = EXCLUDED.jv_created_date,
                    updated_at = CURRENT_TIMESTAMP
            """),
            {
                "horse_cd": horse_cd,
                "training_date": training_date,
                "training_time": training_time,
                "training_timestamp": training_timestamp,
                "training_center_type": data.get("training_center_type"),
                "course_type": course_type,
                "track_direction": data.get("track_direction"),
                "lap_times": lap_times_json,
                "furlong_4_time": data.get("furlong_4_time"),
                "lap_1_time": data.get("lap_1_time"),
                "source_type": data.get("source_type"),
                "jv_created_date": data.get("jv_created_date"),
            },
        )
