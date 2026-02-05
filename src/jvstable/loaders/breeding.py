"""繁殖馬マスタ（breeding_horses）UPSERT.

BLDN ストリームの HN レコードを breeding_horses に投入する。
"""

from typing import Any, Dict, List, Optional

from sqlalchemy import text
from sqlalchemy.engine import Engine

Conn = Any


def _normalize_row(data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """1件のHNパース結果をカラム用に正規化する。breeding_reg_no が空なら None."""
    breeding_reg_no = (data.get("breeding_reg_no") or "").strip()
    if not breeding_reg_no:
        return None
    return {
        "breeding_reg_no": breeding_reg_no,
        "horse_cd": (data.get("horse_cd") or "").strip() or None,
        "horse_name": (data.get("horse_name") or "").strip() or None,
        "sire_breeding_reg_no": (data.get("sire_breeding_reg_no") or "").strip()
        or None,
        "dam_breeding_reg_no": (data.get("dam_breeding_reg_no") or "").strip() or None,
    }


def upsert_breeding_horse(
    engine: Engine,
    data: Dict[str, Any],
    *,
    conn: Optional[Conn] = None,
) -> None:
    """breeding_horses を UPSERT。HN パース結果を投入する."""
    params = _normalize_row(data)
    if params is None:
        return
    stmt = text("""
        INSERT INTO breeding_horses (
            breeding_reg_no, horse_cd, horse_name,
            sire_breeding_reg_no, dam_breeding_reg_no
        )
        VALUES (
            :breeding_reg_no, :horse_cd, :horse_name,
            :sire_breeding_reg_no, :dam_breeding_reg_no
        )
        ON CONFLICT (breeding_reg_no) DO UPDATE SET
            horse_cd = EXCLUDED.horse_cd,
            horse_name = EXCLUDED.horse_name,
            sire_breeding_reg_no = EXCLUDED.sire_breeding_reg_no,
            dam_breeding_reg_no = EXCLUDED.dam_breeding_reg_no,
            updated_at = CURRENT_TIMESTAMP
    """)
    if conn is not None:
        conn.execute(stmt, params)
    else:
        with engine.begin() as c:
            c.execute(stmt, params)


def upsert_breeding_horses_batch(conn: Conn, rows: List[Dict[str, Any]]) -> None:
    """breeding_horses を複数行で1回の INSERT ON CONFLICT で UPSERT する。conn 必須."""
    if not rows:
        return
    # 正規化し、breeding_reg_no で重複除去（後勝ち）
    seen: Dict[str, int] = {}
    normalized: List[Dict[str, Any]] = []
    for data in rows:
        row = _normalize_row(data)
        if row is None:
            continue
        key = row["breeding_reg_no"]
        if key in seen:
            normalized[seen[key]] = row
        else:
            seen[key] = len(normalized)
            normalized.append(row)
    if not normalized:
        return
    n = len(normalized)
    flat: Dict[str, Any] = {}
    for i, row in enumerate(normalized):
        flat[f"breeding_reg_no_{i}"] = row["breeding_reg_no"]
        flat[f"horse_cd_{i}"] = row["horse_cd"]
        flat[f"horse_name_{i}"] = row["horse_name"]
        flat[f"sire_breeding_reg_no_{i}"] = row["sire_breeding_reg_no"]
        flat[f"dam_breeding_reg_no_{i}"] = row["dam_breeding_reg_no"]
    placeholders = [
        f"(:breeding_reg_no_{i}, :horse_cd_{i}, :horse_name_{i},"
        f" :sire_breeding_reg_no_{i}, :dam_breeding_reg_no_{i})"
        for i in range(n)
    ]
    stmt = text(
        "INSERT INTO breeding_horses (breeding_reg_no, horse_cd, horse_name,"
        " sire_breeding_reg_no, dam_breeding_reg_no) VALUES "
        + ", ".join(placeholders)
        + """
        ON CONFLICT (breeding_reg_no) DO UPDATE SET
            horse_cd = EXCLUDED.horse_cd,
            horse_name = EXCLUDED.horse_name,
            sire_breeding_reg_no = EXCLUDED.sire_breeding_reg_no,
            dam_breeding_reg_no = EXCLUDED.dam_breeding_reg_no,
            updated_at = CURRENT_TIMESTAMP
        """
    )
    conn.execute(stmt, flat)
