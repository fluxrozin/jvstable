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
        "horse_name_kana": (data.get("horse_name_kana") or "").strip() or None,
        "horse_name_eng": (data.get("horse_name_eng") or "").strip() or None,
        "birth_year": (data.get("birth_year") or "").strip() or None,
        "sex_cd": (data.get("sex_cd") or "").strip() or None,
        "coat_color_cd": (data.get("coat_color_cd") or "").strip() or None,
        "broodmare_type": (data.get("broodmare_type") or "").strip() or None,
        "import_year": (data.get("import_year") or "").strip() or None,
        "birthplace_name": (data.get("birthplace_name") or "").strip() or None,
        "sire_breeding_reg_no": (data.get("sire_breeding_reg_no") or "").strip()
        or None,
        "dam_breeding_reg_no": (data.get("dam_breeding_reg_no") or "").strip() or None,
        "jv_created_date": data.get("jv_created_date"),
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
            horse_name_kana, horse_name_eng, birth_year,
            sex_cd, coat_color_cd, broodmare_type, import_year,
            birthplace_name,
            sire_breeding_reg_no, dam_breeding_reg_no, jv_created_date
        )
        VALUES (
            :breeding_reg_no, :horse_cd, :horse_name,
            :horse_name_kana, :horse_name_eng, :birth_year,
            :sex_cd, :coat_color_cd, :broodmare_type, :import_year,
            :birthplace_name,
            :sire_breeding_reg_no, :dam_breeding_reg_no, :jv_created_date
        )
        ON CONFLICT (breeding_reg_no) DO UPDATE SET
            horse_cd = EXCLUDED.horse_cd,
            horse_name = EXCLUDED.horse_name,
            horse_name_kana = EXCLUDED.horse_name_kana,
            horse_name_eng = EXCLUDED.horse_name_eng,
            birth_year = EXCLUDED.birth_year,
            sex_cd = EXCLUDED.sex_cd,
            coat_color_cd = EXCLUDED.coat_color_cd,
            broodmare_type = EXCLUDED.broodmare_type,
            import_year = EXCLUDED.import_year,
            birthplace_name = EXCLUDED.birthplace_name,
            sire_breeding_reg_no = EXCLUDED.sire_breeding_reg_no,
            dam_breeding_reg_no = EXCLUDED.dam_breeding_reg_no,
            jv_created_date = EXCLUDED.jv_created_date,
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
        flat[f"horse_name_kana_{i}"] = row["horse_name_kana"]
        flat[f"horse_name_eng_{i}"] = row["horse_name_eng"]
        flat[f"birth_year_{i}"] = row["birth_year"]
        flat[f"sex_cd_{i}"] = row["sex_cd"]
        flat[f"coat_color_cd_{i}"] = row["coat_color_cd"]
        flat[f"broodmare_type_{i}"] = row["broodmare_type"]
        flat[f"import_year_{i}"] = row["import_year"]
        flat[f"birthplace_name_{i}"] = row["birthplace_name"]
        flat[f"sire_breeding_reg_no_{i}"] = row["sire_breeding_reg_no"]
        flat[f"dam_breeding_reg_no_{i}"] = row["dam_breeding_reg_no"]
        flat[f"jv_created_date_{i}"] = row["jv_created_date"]
    placeholders = [
        f"(:breeding_reg_no_{i}, :horse_cd_{i}, :horse_name_{i},"
        f" :horse_name_kana_{i}, :horse_name_eng_{i}, :birth_year_{i},"
        f" :sex_cd_{i}, :coat_color_cd_{i}, :broodmare_type_{i}, :import_year_{i},"
        f" :birthplace_name_{i},"
        f" :sire_breeding_reg_no_{i}, :dam_breeding_reg_no_{i}, :jv_created_date_{i})"
        for i in range(n)
    ]
    stmt = text(
        "INSERT INTO breeding_horses (breeding_reg_no, horse_cd, horse_name,"
        " horse_name_kana, horse_name_eng, birth_year,"
        " sex_cd, coat_color_cd, broodmare_type, import_year, birthplace_name,"
        " sire_breeding_reg_no, dam_breeding_reg_no, jv_created_date) VALUES "
        + ", ".join(placeholders)
        + """
        ON CONFLICT (breeding_reg_no) DO UPDATE SET
            horse_cd = EXCLUDED.horse_cd,
            horse_name = EXCLUDED.horse_name,
            horse_name_kana = EXCLUDED.horse_name_kana,
            horse_name_eng = EXCLUDED.horse_name_eng,
            birth_year = EXCLUDED.birth_year,
            sex_cd = EXCLUDED.sex_cd,
            coat_color_cd = EXCLUDED.coat_color_cd,
            broodmare_type = EXCLUDED.broodmare_type,
            import_year = EXCLUDED.import_year,
            birthplace_name = EXCLUDED.birthplace_name,
            sire_breeding_reg_no = EXCLUDED.sire_breeding_reg_no,
            dam_breeding_reg_no = EXCLUDED.dam_breeding_reg_no,
            jv_created_date = EXCLUDED.jv_created_date,
            updated_at = CURRENT_TIMESTAMP
        """
    )
    conn.execute(stmt, flat)
