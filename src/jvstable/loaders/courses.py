"""コース情報（courses）のバッチ UPSERT."""

from typing import Any, Dict, List

from sqlalchemy import text

# Connection は begin() の戻り値（Connection 互換）
Conn = Any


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
        f" :modification_date_{i}, :course_description_{i})"
        for i in range(n)
    ]
    stmt = text(
        "INSERT INTO courses ("
        " course_cd, track_cd, distance, modification_date, course_description"
        ") VALUES "
        + ", ".join(placeholders)
        + """
        ON CONFLICT (course_cd, track_cd, distance) DO UPDATE SET
            modification_date = EXCLUDED.modification_date,
            course_description = EXCLUDED.course_description,
            updated_at = CURRENT_TIMESTAMP
        """
    )
    conn.execute(stmt, flat)
