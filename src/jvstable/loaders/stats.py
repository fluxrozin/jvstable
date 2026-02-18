"""出走別着度数（race_entry_stats）UPSERT.

CK レコード（出走別着度数）を race_entry_stats テーブルに投入する。

パフォーマンス最適化:
- COPY FROM STDIN → ステージングテーブル → INSERT ON CONFLICT 方式を使用
- psycopg2 の copy_expert を利用し、text() executemany より 3〜10 倍高速
- COPY 非対応環境では text() ベースの executemany にフォールバック
"""

from __future__ import annotations

import io
import logging
from datetime import date
from typing import Any, Dict, List, Optional

import orjson
from sqlalchemy import text

from jvstable.loaders._common import race_id_string_from_dict

logger = logging.getLogger(__name__)

Conn = Any


def _race_date_from_parsed(parsed: Dict[str, Any]) -> Optional[date]:
    """パース済み CK レコードからレース日付を取得する."""
    race_id_dict = parsed.get("race_id")
    if not race_id_dict:
        return None
    year = race_id_dict.get("year", "")
    month_day = race_id_dict.get("month_day", "")
    if not year or not month_day or len(year) != 4 or len(month_day) != 4:
        return None
    try:
        return date(int(year), int(month_day[:2]), int(month_day[2:4]))
    except (ValueError, TypeError):
        return None


def _jsonb(val: Any) -> Optional[str]:
    """リストを JSON 文字列に変換する（JSONB カラム用）.

    orjson は bytes を返すため decode する。
    CK の JSONB 値は単純な整数リスト（例: [0,0,0,0,0,0]）なので
    orjson の C 実装が stdlib json.dumps の 5〜10 倍高速に処理する。
    """
    if val is None:
        return None
    return orjson.dumps(val).decode("utf-8")


# CK → race_entry_stats に直接マッピングされるスカラーカラム
_SCALAR_COLUMNS = [
    "horse_prize_flat",
    "horse_prize_steeple",
    "horse_prize_flat_added",
    "horse_prize_steeple_added",
    "horse_prize_flat_obtained",
    "horse_prize_steeple_obtained",
    "horse_running_style_front",
    "horse_running_style_stalker",
    "horse_running_style_closer",
    "horse_running_style_finisher",
    "horse_race_count",
    "jockey_year_set_year",
    "jockey_year_prize_flat",
    "jockey_year_prize_steeple",
    "jockey_year_prize_flat_added",
    "jockey_year_prize_steeple_added",
    "jockey_career_set_year",
    "jockey_career_prize_flat",
    "jockey_career_prize_steeple",
    "jockey_career_prize_flat_added",
    "jockey_career_prize_steeple_added",
    "trainer_year_set_year",
    "trainer_year_prize_flat",
    "trainer_year_prize_steeple",
    "trainer_year_prize_flat_added",
    "trainer_year_prize_steeple_added",
    "trainer_career_set_year",
    "trainer_career_prize_flat",
    "trainer_career_prize_steeple",
    "trainer_career_prize_flat_added",
    "trainer_career_prize_steeple_added",
    "owner_year_set_year",
    "owner_year_prize_main",
    "owner_year_prize_added",
    "owner_career_set_year",
    "owner_career_prize_main",
    "owner_career_prize_added",
    "breeder_year_set_year",
    "breeder_year_prize_main",
    "breeder_year_prize_added",
    "breeder_career_set_year",
    "breeder_career_prize_main",
    "breeder_career_prize_added",
]

# JSONB カラム（着回数配列を格納するカラム）
_VENUE_NAMES = [
    "sapporo",
    "hakodate",
    "fukushima",
    "niigata",
    "tokyo",
    "nakayama",
    "chukyo",
    "kyoto",
    "hanshin",
    "kokura",
]
_DISTANCE_BANDS = [
    "d1200",
    "d1400",
    "d1600",
    "d1800",
    "d2000",
    "d2200",
    "d2400",
    "d2800",
    "d2801",
]


def _build_jsonb_columns() -> list[str]:
    """JSONB カラム名のリストを構築する."""
    cols: list[str] = []

    # 馬セクション
    cols.extend(["horse_finish_total", "horse_finish_jra"])
    for t in [
        "turf_straight",
        "turf_right",
        "turf_left",
        "dirt_straight",
        "dirt_right",
        "dirt_left",
        "steeple",
    ]:
        cols.append(f"horse_finish_{t}")
    for c in [
        "turf_good",
        "turf_yielding",
        "turf_heavy",
        "turf_soft",
        "dirt_good",
        "dirt_yielding",
        "dirt_heavy",
        "dirt_soft",
        "steeple_good",
        "steeple_yielding",
        "steeple_heavy",
        "steeple_soft",
    ]:
        cols.append(f"horse_finish_{c}")
    for surface in ["turf", "dirt"]:
        for d in _DISTANCE_BANDS:
            cols.append(f"horse_finish_{surface}_{d}")
    for venue in _VENUE_NAMES:
        for surface in ["turf", "dirt", "steeple"]:
            cols.append(f"horse_finish_{venue}_{surface}")

    # 騎手セクション
    for period in ["year", "career"]:
        for surface in ["turf", "dirt", "steeple"]:
            cols.append(f"jockey_{period}_finish_{surface}")
        for surface in ["turf", "dirt"]:
            for d in _DISTANCE_BANDS:
                cols.append(f"jockey_{period}_finish_{surface}_{d}")
        for venue in _VENUE_NAMES:
            for surface in ["turf", "dirt", "steeple"]:
                cols.append(f"jockey_{period}_finish_{venue}_{surface}")

    # 調教師セクション
    for period in ["year", "career"]:
        for surface in ["turf", "dirt", "steeple"]:
            cols.append(f"trainer_{period}_finish_{surface}")
        for surface in ["turf", "dirt"]:
            for d in _DISTANCE_BANDS:
                cols.append(f"trainer_{period}_finish_{surface}_{d}")
        for venue in _VENUE_NAMES:
            for surface in ["turf", "dirt", "steeple"]:
                cols.append(f"trainer_{period}_finish_{venue}_{surface}")

    # 馬主・生産者
    for entity in ["owner", "breeder"]:
        for period in ["year", "career"]:
            cols.append(f"{entity}_{period}_finish")

    return cols


_JSONB_COLUMNS = _build_jsonb_columns()

# VARCHAR カラム
_VARCHAR_COLUMNS = ["jockey_cd", "trainer_cd", "owner_cd", "breeder_cd"]

# 全カラム（INSERT 文用）
_ALL_DATA_COLUMNS = (
    ["race_id", "horse_cd", "race_date"]
    + _SCALAR_COLUMNS
    + _VARCHAR_COLUMNS
    + _JSONB_COLUMNS
)


def _normalize_row(parsed: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """CK パース結果を race_entry_stats のカラムに正規化する."""
    race_id_str = race_id_string_from_dict(parsed.get("race_id"))
    race_date_val = _race_date_from_parsed(parsed)
    horse_cd = (parsed.get("horse_cd") or "").strip()

    if not race_id_str or not horse_cd or race_date_val is None:
        return None

    row: Dict[str, Any] = {
        "race_id": race_id_str,
        "horse_cd": horse_cd,
        "race_date": race_date_val,
    }

    # スカラー値
    for col in _SCALAR_COLUMNS:
        row[col] = parsed.get(col)

    # VARCHAR 値
    for col in _VARCHAR_COLUMNS:
        val = parsed.get(col)
        row[col] = val.strip() if isinstance(val, str) else val

    # JSONB 値（リスト → JSON 文字列）
    for col in _JSONB_COLUMNS:
        row[col] = _jsonb(parsed.get(col))

    return row


def _build_upsert_sql() -> str:
    """race_entry_stats の INSERT ... ON CONFLICT DO UPDATE 文を構築する."""
    cols = _ALL_DATA_COLUMNS
    col_list = ", ".join(cols)
    param_list = ", ".join(f":{c}" for c in cols)

    # JSONB カラムはキャスト付き
    update_parts: list[str] = []
    for col in cols:
        if col in ("race_id", "horse_cd", "race_date"):
            continue
        if col in _JSONB_COLUMNS:
            update_parts.append(f"{col} = EXCLUDED.{col}::jsonb")
        else:
            update_parts.append(f"{col} = EXCLUDED.{col}")
    update_parts.append("updated_at = CURRENT_TIMESTAMP")

    update_clause = ", ".join(update_parts)

    return f"""
        INSERT INTO race_entry_stats ({col_list})
        VALUES ({param_list})
        ON CONFLICT (race_id, horse_cd, race_date) DO UPDATE SET
            {update_clause}
    """


_UPSERT_SQL = _build_upsert_sql()


# ------------------------------------------------------------------
# COPY 戦略（高速バッチ UPSERT）
# ------------------------------------------------------------------

_JSONB_SET = set(_JSONB_COLUMNS)
_SCALAR_SET = set(_SCALAR_COLUMNS)


def _build_staging_ddl() -> str:
    """型付きステージングテーブル DDL を構築する.

    全カラムを TEXT にするのではなく、実際の型（BIGINT, JSONB, DATE）を使用する。
    これにより INSERT SELECT 時の型キャスト（毎行 322 回）が不要になり、
    COPY 段階で PostgreSQL の最適化されたバルクパーサーが型変換を処理する。
    """
    parts: list[str] = []
    for col in _ALL_DATA_COLUMNS:
        if col == "race_date":
            parts.append(f"{col} DATE")
        elif col in _JSONB_SET:
            parts.append(f"{col} JSONB")
        elif col in _SCALAR_SET:
            parts.append(f"{col} BIGINT")
        else:
            # race_id, horse_cd, jockey_cd, trainer_cd, owner_cd, breeder_cd
            parts.append(f"{col} TEXT")
    return (
        "CREATE TEMP TABLE IF NOT EXISTS _stats_staging ("
        + ", ".join(parts)
        + ") ON COMMIT DROP"
    )


_STAGING_DDL = _build_staging_ddl()


def _build_copy_upsert_sql() -> str:
    """COPY ステージングから race_entry_stats への INSERT ON CONFLICT SQL を構築する.

    ステージングテーブルが型付きのため、SELECT 句での型キャストは不要。
    FK フィルタはステージング上の DELETE で事前に行うため、
    INSERT SELECT は WHERE 句なしで実行する。
    Python 側で事前ソート済みのため ORDER BY も不要。
    """
    insert_cols = ", ".join(_ALL_DATA_COLUMNS)
    select_list = ", ".join(f"s.{col}" for col in _ALL_DATA_COLUMNS)

    update_parts: list[str] = []
    for col in _ALL_DATA_COLUMNS:
        if col in ("race_id", "horse_cd", "race_date"):
            continue
        update_parts.append(f"{col} = EXCLUDED.{col}")
    update_parts.append("updated_at = CURRENT_TIMESTAMP")
    update_clause = ", ".join(update_parts)

    return f"""
        INSERT INTO race_entry_stats ({insert_cols})
        SELECT {select_list}
        FROM _stats_staging s
        ON CONFLICT (race_id, horse_cd, race_date) DO UPDATE SET
            {update_clause}
    """


_COPY_UPSERT_SQL = _build_copy_upsert_sql()

# FK フィルタ: races に存在しない race_id をステージングから削除する。
# INSERT SELECT 内の相関サブクエリ（WHERE EXISTS）より高速。
# - temp テーブルの DELETE は WAL 不要
# - races.race_id は PK インデックスがあるため anti-join は高速
_FK_FILTER_SQL = """
    DELETE FROM _stats_staging s
    WHERE NOT EXISTS (SELECT 1 FROM races r WHERE r.race_id = s.race_id)
"""


def _escape_copy_val(val: str) -> str:
    """COPY text 形式のエスケープ（バックスラッシュ・タブ・改行）."""
    return (
        val.replace("\\", "\\\\")
        .replace("\t", "\\t")
        .replace("\n", "\\n")
        .replace("\r", "\\r")
    )


def _upsert_copy(
    conn: Conn,
    rows: List[Dict[str, Any]],
    *,
    skip_fk_filter: bool = False,
) -> tuple[int, int]:
    """COPY FROM STDIN → ステージング → DELETE（FK フィルタ） → INSERT ON CONFLICT.

    最適化ポイント:
    - 型付きステージング: COPY 段階で型変換を完了し、INSERT SELECT のキャストを排除
    - FK フィルタ分離: ステージング上の DELETE で races 非存在行を除去（temp WAL 不要）
    - ORDER BY 不要: Python 側でソート済み
    - psycopg2 の copy_expert を使用。COPY 非対応ドライバは text() にフォールバック

    Args:
        conn: SQLAlchemy 接続
        rows: 正規化済みの行データリスト
        skip_fk_filter: True の場合、Python 側で事前フィルタ済みとみなし FK フィルタをスキップ

    Returns:
        (inserted_count, fk_skipped_count) のタプル
    """
    if not rows:
        return (0, 0)

    # デッドロック防止: パーティションキー順にソートしてロック取得順序を固定する
    rows = sorted(
        rows,
        key=lambda r: (
            str(r.get("race_date", "")),
            str(r.get("race_id", "")),
            str(r.get("horse_cd", "")),
        ),
    )

    # 重複排除: 同一キー (race_id, horse_cd, race_date) が複数存在する場合、
    # 後勝ち（最後の値）を採用する。ON CONFLICT DO UPDATE は同一コマンド内で
    # 同じ行を2回更新できないため、事前にPython側で排除する。
    seen: dict[tuple[str, str, str], int] = {}
    for idx, r in enumerate(rows):
        key = (
            str(r.get("race_id", "")),
            str(r.get("horse_cd", "")),
            str(r.get("race_date", "")),
        )
        seen[key] = idx
    if len(seen) < len(rows):
        dedup_indices = sorted(seen.values())
        rows = [rows[i] for i in dedup_indices]

    # ステージングテーブル作成・クリア
    conn.execute(text(_STAGING_DDL))
    conn.execute(text("TRUNCATE _stats_staging"))

    # TSV データ構築
    buf = io.StringIO()
    for row in rows:
        values: list[str] = []
        for col in _ALL_DATA_COLUMNS:
            val = row.get(col)
            if val is None:
                values.append("\\N")
            elif col == "race_date":
                values.append(val.isoformat() if isinstance(val, date) else str(val))
            else:
                values.append(_escape_copy_val(str(val)))
        buf.write("\t".join(values) + "\n")
    buf.seek(0)

    # psycopg2 の copy_expert で COPY FROM STDIN
    raw_conn = conn.connection.dbapi_connection
    if hasattr(raw_conn, "cursor"):
        raw_cur = raw_conn.cursor()
        try:
            if hasattr(raw_cur, "copy_expert"):
                raw_cur.copy_expert(
                    "COPY _stats_staging FROM STDIN WITH (FORMAT text, NULL '\\N')",
                    buf,
                )
            else:
                logger.warning("COPY 非対応ドライバのため text() にフォールバック")
                n = _upsert_text(conn, rows)
                return (n, 0)
        finally:
            raw_cur.close()
    else:
        logger.warning("COPY 非対応ドライバのため text() にフォールバック")
        n = _upsert_text(conn, rows)
        return (n, 0)

    # FK フィルタ: races に存在しない race_id をステージングから削除
    fk_skipped = 0
    if not skip_fk_filter:
        del_result = conn.execute(text(_FK_FILTER_SQL))
        fk_skipped = del_result.rowcount

    # ステージング → 本テーブルに INSERT ON CONFLICT
    result = conn.execute(text(_COPY_UPSERT_SQL))
    inserted = result.rowcount
    return (inserted, fk_skipped)


def _upsert_text(conn: Conn, rows: List[Dict[str, Any]]) -> int:
    """text() ベースの UPSERT（フォールバック・単件リトライ用）."""
    if not rows:
        return 0
    conn.execute(text(_UPSERT_SQL), rows)
    return len(rows)


# ------------------------------------------------------------------
# 公開 API
# ------------------------------------------------------------------


def upsert_race_entry_stats(
    conn: Conn,
    parsed: Dict[str, Any],
) -> bool:
    """CK パース結果を race_entry_stats に UPSERT する.

    Args:
        conn: SQLAlchemy Connection（トランザクション内で呼ばれることを想定）
        parsed: parse_ck() の戻り値

    Returns:
        成功した場合 True、スキップした場合 False
    """
    row = _normalize_row(parsed)
    if row is None:
        return False
    conn.execute(text(_UPSERT_SQL), row)
    return True


def upsert_race_entry_stats_batch(
    conn: Conn,
    records: List[Dict[str, Any]],
    *,
    use_copy: bool = True,
    skip_fk_filter: bool = False,
) -> tuple[int, int]:
    """CK パース結果をバッチで race_entry_stats に UPSERT する.

    COPY 戦略（デフォルト）を使用して高速にバッチ処理する。
    ステージング上の FK フィルタにより races テーブルに存在しない race_id は
    SQL レベルで除外される（skip_fk_filter=True の場合はスキップ）。
    単件リトライ時は use_copy=False で text() ベースにフォールバックする。

    Args:
        conn: SQLAlchemy Connection（トランザクション内で呼ばれることを想定）
        records: parse_ck() の戻り値のリスト
        use_copy: True で COPY 戦略を使用、False で text() ベース
        skip_fk_filter: True の場合、Python 側で事前フィルタ済みとみなし FK フィルタをスキップ

    Returns:
        (inserted_count, fk_skipped_count) のタプル
    """
    rows: List[Dict[str, Any]] = []
    for parsed in records:
        row = _normalize_row(parsed)
        if row is not None:
            rows.append(row)

    if not rows:
        return (0, 0)

    if use_copy and len(rows) > 1:
        return _upsert_copy(conn, rows, skip_fk_filter=skip_fk_filter)
    n = _upsert_text(conn, rows)
    return (n, 0)
