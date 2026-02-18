"""調教記録（training_records）の UPSERT — insertmanyvalues 最適化版."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Column, Date, DateTime, MetaData, String, Table, text
from sqlalchemy.dialects.postgresql import JSONB, insert as pg_insert

Conn = Any

# ---------------------------------------------------------------------------
# テーブル定義（insertmanyvalues 用）
# ---------------------------------------------------------------------------
_metadata = MetaData()
_training_records_table = Table(
    "training_records",
    _metadata,
    Column("horse_cd", String(10), nullable=False),
    Column("training_date", Date, nullable=False),
    Column("training_time", String(4)),
    Column("training_timestamp", DateTime),
    Column("training_center_type", String(1)),
    Column("course_type", String(1), nullable=False),
    Column("training_course_cd", String(2)),
    Column("track_direction", String(1)),
    Column("lap_times", JSONB),
    Column("furlong_4_time", String(4)),
    Column("lap_1_time", String(4)),
    Column("source_type", String(1)),
    Column("track_condition", String(1)),
    Column("evaluation_rank", String(1)),
    Column("training_comment", String(200)),
    Column("race_id", String(12)),
    Column("jv_created_date", Date),
)

_CONFLICT_KEYS = [
    "horse_cd",
    "training_date",
    "training_time",
    "course_type",
    "training_course_cd",
]

_UPDATE_COLS = [
    "training_timestamp",
    "training_center_type",
    "track_direction",
    "lap_times",
    "furlong_4_time",
    "lap_1_time",
    "source_type",
    "track_condition",
    "evaluation_rank",
    "training_comment",
    "race_id",
    "jv_created_date",
]


def _prepare_row(data: dict[str, Any]) -> dict[str, Any] | None:
    """1件分の training_records 用パラメータを組み立てる。"""
    horse_cd = data.get("horse_cd")
    training_date = data.get("training_date")
    course_type = data.get("course_type")
    if not horse_cd or not training_date or not course_type:
        return None

    training_time = data.get("training_time")
    lap_times_raw = data.get("lap_times")
    lap_times_val: list | None = None
    if isinstance(lap_times_raw, list):
        lap_times_val = lap_times_raw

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
        "horse_cd": horse_cd,
        "training_date": training_date,
        "training_time": training_time,
        "training_timestamp": training_timestamp,
        "training_center_type": data.get("training_center_type"),
        "course_type": course_type,
        "training_course_cd": data.get("training_course_cd"),
        "track_direction": data.get("track_direction"),
        "lap_times": lap_times_val,
        "furlong_4_time": data.get("furlong_4_time"),
        "lap_1_time": data.get("lap_1_time"),
        "source_type": data.get("source_type"),
        "track_condition": data.get("track_condition"),
        "evaluation_rank": data.get("evaluation_rank"),
        "training_comment": data.get("training_comment"),
        "race_id": data.get("race_id"),
        "jv_created_date": data.get("jv_created_date"),
    }


def _dedupe_rows_by_key(
    rows: list[dict[str, Any]],
    key_fields: list[str],
) -> list[dict[str, Any]]:
    """キーで重複を除き、最後の出現を残す。"""
    seen: dict[tuple, dict[str, Any]] = {}
    for r in rows:
        key = tuple(r.get(f) for f in key_fields)
        if None not in key:
            seen[key] = r
    return list(seen.values())


def ensure_stub_horses_for_training_batch(conn: Conn, horse_cds: list[str]) -> None:
    """バッチ内の horse_cd のうち、horses に存在しないものをゴーストで一括挿入する。"""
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
    conn.execute(
        text("""
            INSERT INTO horses (horse_cd, horse_name, is_stub)
            SELECT unnest(:cds), unnest(:cds), TRUE
            ON CONFLICT (horse_cd) DO NOTHING
        """),
        {"cds": missing},
    )


def upsert_training_records_batch(conn: Conn, rows: list[dict[str, Any]]) -> None:
    """training_records を insertmanyvalues で UPSERT する。conn 必須。"""
    if not rows:
        return

    valid_rows: list[dict[str, Any]] = []
    for data in rows:
        row = _prepare_row(data)
        if row is not None:
            valid_rows.append(row)
    if not valid_rows:
        return

    valid_rows = _dedupe_rows_by_key(valid_rows, _CONFLICT_KEYS)
    if not valid_rows:
        return

    # デッドロック予防: パーティションキー (training_date) 順にソート
    valid_rows.sort(
        key=lambda r: (str(r.get("training_date", "")), str(r.get("horse_cd", "")))
    )

    horse_cds = [r["horse_cd"] for r in valid_rows]
    ensure_stub_horses_for_training_batch(conn, horse_cds)

    stmt = pg_insert(_training_records_table).values(valid_rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=_CONFLICT_KEYS,
        set_={col: stmt.excluded[col] for col in _UPDATE_COLS},
    )
    conn.execute(stmt)
