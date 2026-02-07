"""オッズ・払戻・票数の UPSERT（バッチ版・高速化対応）.

SQLAlchemy insertmanyvalues（デフォルト）または COPY 戦略（オプション）で高速化。
"""

from __future__ import annotations

import io
import json
import logging
from datetime import date as date_type
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Set

from sqlalchemy import (
    Column,
    Date,
    DateTime,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Engine

from jvstable.loaders import _common as loaders_common
from jvstable.orchestration.constants import ODDS_USE_COPY_STRATEGY

logger = logging.getLogger(__name__)

# (conn, race_id) -> bool（レース存在チェック、キャッシュ付き可）
RaceExistsCb = Callable[[Any, str], bool]

# ------------------------------------------------------------------
# テーブル定義（SQLAlchemy Core用、insertmanyvalues対応）
# ------------------------------------------------------------------
_metadata = MetaData()

_odds_table = Table(
    "odds",
    _metadata,
    Column("id", Integer, primary_key=True),
    Column("race_id", String(12), nullable=False),
    Column("odds_type", String(20), nullable=False),
    Column("horse_number_1", Integer),
    Column("horse_number_2", Integer),
    Column("horse_number_3", Integer),
    Column("horse_numbers", JSONB),
    Column("odds_value", Numeric(12, 2)),
    Column("odds_low", Numeric(12, 2)),
    Column("odds_high", Numeric(12, 2)),
    Column("popularity", Integer),
    Column("announcement_time", String(8)),
    Column("jv_created_date", Date),
)

_odds_win_history_table = Table(
    "odds_win_history",
    _metadata,
    Column("id", Integer, primary_key=True),
    Column("race_id", String(12), nullable=False),
    Column("horse_numbers", JSONB, nullable=False),
    Column("odds_value", Numeric(12, 2), nullable=False),
    Column("popularity", Integer),
    Column("announcement_time", String(8)),
    Column("announcement_timestamp", DateTime(timezone=True)),
    Column("race_date", Date),
    Column("jv_created_date", Date),
)

_payouts_table = Table(
    "payouts",
    _metadata,
    Column("id", Integer, primary_key=True),
    Column("race_id", String(12), nullable=False),
    Column("payout_type", String(20), nullable=False),
    Column("horse_numbers", JSONB, nullable=False),
    Column("payout_amount", Integer),  # BIGINT
    Column("popularity", Integer),
    Column("jv_created_date", Date),
)

_ticket_counts_table = Table(
    "ticket_counts",
    _metadata,
    Column("id", Integer, primary_key=True),
    Column("race_id", String(12), nullable=False),
    Column("ticket_type", String(20), nullable=False),
    Column("horse_numbers", JSONB, nullable=False),
    Column("ticket_count", Integer),
    Column("jv_created_date", Date),
)


# ------------------------------------------------------------------
# 共通ユーティリティ
# ------------------------------------------------------------------
def _collect_race_ids(rows: List[Dict[str, Any]]) -> Set[str]:
    """行リストから race_id の集合を返す（str のみ）。"""
    return {r["race_id"] for r in rows if isinstance(r.get("race_id"), str)}


def _existing_race_ids(conn: Any, race_ids: Set[str]) -> Set[str]:
    """races に存在する race_id の集合を1クエリで返す（バッチ用）。"""
    if not race_ids:
        return set()
    result = conn.execute(
        text("SELECT race_id FROM races WHERE race_id = ANY(:ids)"),
        {"ids": list(race_ids)},
    ).fetchall()
    return {row[0] for row in result}


def _existing_race_ids_via_cb(
    conn: Any, race_ids: Set[str], race_exists_cb: RaceExistsCb
) -> Set[str]:
    """race_exists_cb で存在する race_id の集合を返す（キャッシュ利用）。"""
    return {rid for rid in race_ids if race_exists_cb(conn, rid)}


def _get_existing_race_ids(
    conn: Any,
    rows: List[Dict[str, Any]],
    race_exists_cb: Optional[RaceExistsCb],
) -> Set[str]:
    """存在する race_id の集合を取得（キャッシュまたはクエリ）。"""
    race_ids = _collect_race_ids(rows)
    if race_exists_cb is not None:
        return _existing_race_ids_via_cb(conn, race_ids, race_exists_cb)
    return _existing_race_ids(conn, race_ids)


# ------------------------------------------------------------------
# odds テーブル
# ------------------------------------------------------------------
def _prepare_odds_rows(
    rows: List[Dict[str, Any]],
    existing: Set[str],
) -> List[Dict[str, Any]]:
    """odds 用の有効な行を準備する（フィルタ＋変換）。"""
    valid_rows: List[Dict[str, Any]] = []
    for row in rows:
        race_id = row.get("race_id")
        odds_type = row.get("odds_type")
        horse_numbers = row.get("horse_numbers")
        if not race_id or not odds_type or not isinstance(horse_numbers, list):
            continue
        if race_id not in existing:
            continue
        # exacta は順序を保持、それ以外はソート
        if odds_type == "exacta":
            hn_sorted = horse_numbers
        else:
            hn_sorted = sorted(horse_numbers)
        valid_rows.append(
            {
                "race_id": race_id,
                "odds_type": odds_type,
                "horse_number_1": hn_sorted[0] if len(hn_sorted) > 0 else None,
                "horse_number_2": hn_sorted[1] if len(hn_sorted) > 1 else None,
                "horse_number_3": hn_sorted[2] if len(hn_sorted) > 2 else None,
                "horse_numbers": hn_sorted,  # JSONB として自動変換
                "odds_value": row.get("odds_value"),
                "odds_low": row.get("odds_low"),
                "odds_high": row.get("odds_high"),
                "popularity": row.get("popularity"),
                "announcement_time": row.get("announcement_time"),
                "jv_created_date": row.get("jv_created_date"),
            }
        )
    return valid_rows


def _upsert_odds_insertmanyvalues(
    conn: Any,
    valid_rows: List[Dict[str, Any]],
) -> None:
    """insertmanyvalues を使用した odds UPSERT。"""
    if not valid_rows:
        return
    stmt = pg_insert(_odds_table).values(valid_rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["race_id", "odds_type", "horse_numbers"],
        set_={
            "horse_number_1": stmt.excluded.horse_number_1,
            "horse_number_2": stmt.excluded.horse_number_2,
            "horse_number_3": stmt.excluded.horse_number_3,
            "odds_value": stmt.excluded.odds_value,
            "odds_low": stmt.excluded.odds_low,
            "odds_high": stmt.excluded.odds_high,
            "popularity": stmt.excluded.popularity,
            "announcement_time": stmt.excluded.announcement_time,
            "jv_created_date": stmt.excluded.jv_created_date,
        },
    )
    conn.execute(stmt)


def _upsert_odds_copy(
    conn: Any,
    valid_rows: List[Dict[str, Any]],
) -> None:
    """COPY + UPSERT 戦略での odds 投入。"""
    if not valid_rows:
        return
    # 一時テーブル作成
    conn.execute(
        text("""
        CREATE TEMP TABLE IF NOT EXISTS _odds_staging (
            race_id VARCHAR(12),
            odds_type VARCHAR(20),
            horse_number_1 INTEGER,
            horse_number_2 INTEGER,
            horse_number_3 INTEGER,
            horse_numbers JSONB,
            odds_value DECIMAL(12, 2),
            odds_low DECIMAL(12, 2),
            odds_high DECIMAL(12, 2),
            popularity INTEGER,
            announcement_time VARCHAR(8),
            jv_created_date DATE
        ) ON COMMIT DROP
    """)
    )
    conn.execute(text("TRUNCATE _odds_staging"))

    # COPY用 CSV データ作成
    buf = io.StringIO()
    for r in valid_rows:
        # CSV 形式でエスケープ
        hn_json = json.dumps(r["horse_numbers"])
        line = "\t".join(
            [
                r["race_id"],
                r["odds_type"],
                str(r["horse_number_1"]) if r["horse_number_1"] is not None else "\\N",
                str(r["horse_number_2"]) if r["horse_number_2"] is not None else "\\N",
                str(r["horse_number_3"]) if r["horse_number_3"] is not None else "\\N",
                hn_json,
                str(r["odds_value"]) if r["odds_value"] is not None else "\\N",
                str(r["odds_low"]) if r["odds_low"] is not None else "\\N",
                str(r["odds_high"]) if r["odds_high"] is not None else "\\N",
                str(r["popularity"]) if r["popularity"] is not None else "\\N",
                r["announcement_time"] if r["announcement_time"] else "\\N",
                r["jv_created_date"] if r.get("jv_created_date") else "\\N",
            ]
        )
        buf.write(line + "\n")
    buf.seek(0)

    # pg8000 の場合は COPY FROM STDIN が使えないため、通常の INSERT を使用
    # psycopg2 の場合は copy_expert を使用可能
    raw_conn = conn.connection.dbapi_connection
    if hasattr(raw_conn, "cursor") and hasattr(
        getattr(raw_conn, "cursor", lambda: None)(), "copy_expert"
    ):
        # psycopg2
        with raw_conn.cursor() as cur:
            cur.copy_expert(
                "COPY _odds_staging FROM STDIN WITH (FORMAT text, NULL '\\N')",
                buf,
            )
    else:
        # pg8000 などは COPY 非対応のため insertmanyvalues にフォールバック
        logger.debug("COPY 非対応ドライバのため insertmanyvalues にフォールバック")
        _upsert_odds_insertmanyvalues(conn, valid_rows)
        return

    # UPSERT 実行
    conn.execute(
        text("""
        INSERT INTO odds (
            race_id, odds_type, horse_number_1, horse_number_2, horse_number_3,
            horse_numbers, odds_value, odds_low, odds_high, popularity, announcement_time,
            jv_created_date
        )
        SELECT race_id, odds_type, horse_number_1, horse_number_2, horse_number_3,
               horse_numbers, odds_value, odds_low, odds_high, popularity, announcement_time,
               jv_created_date
        FROM _odds_staging
        ON CONFLICT (race_id, odds_type, horse_numbers) DO UPDATE SET
            horse_number_1 = EXCLUDED.horse_number_1,
            horse_number_2 = EXCLUDED.horse_number_2,
            horse_number_3 = EXCLUDED.horse_number_3,
            odds_value = EXCLUDED.odds_value,
            odds_low = EXCLUDED.odds_low,
            odds_high = EXCLUDED.odds_high,
            popularity = EXCLUDED.popularity,
            announcement_time = EXCLUDED.announcement_time,
            jv_created_date = EXCLUDED.jv_created_date,
            updated_at = CURRENT_TIMESTAMP
    """)
    )


def _upsert_odds_impl(
    conn: Any,
    rows: List[Dict[str, Any]],
    race_exists_cb: Optional[RaceExistsCb] = None,
    use_copy: bool = False,
) -> None:
    """odds への投入実装（conn は呼び出し元が管理）。"""
    if not rows:
        return
    existing = _get_existing_race_ids(conn, rows, race_exists_cb)
    valid_rows = _prepare_odds_rows(rows, existing)
    if not valid_rows:
        return
    if use_copy:
        _upsert_odds_copy(conn, valid_rows)
    else:
        _upsert_odds_insertmanyvalues(conn, valid_rows)


def upsert_odds_batch(
    engine: Engine,
    rows: List[Dict[str, Any]],
    race_exists_cb: RaceExistsCb,
    conn: Optional[Any] = None,
) -> None:
    """odds テーブルにバッチ UPSERT。"""
    if not rows:
        return
    use_copy = ODDS_USE_COPY_STRATEGY
    if conn is not None:
        _upsert_odds_impl(conn, rows, race_exists_cb=race_exists_cb, use_copy=use_copy)
        return
    with engine.begin() as c:
        _upsert_odds_impl(c, rows, race_exists_cb=race_exists_cb, use_copy=use_copy)


# ------------------------------------------------------------------
# odds_win_history テーブル
# ------------------------------------------------------------------
def _prepare_odds_win_history_rows(
    rows: List[Dict[str, Any]],
    existing: Set[str],
) -> List[Dict[str, Any]]:
    """odds_win_history 用の有効な行を準備する。"""
    valid_rows: List[Dict[str, Any]] = []
    for row in rows:
        race_id = row.get("race_id")
        race_date = row.get("race_date")
        announcement_time = row.get("announcement_time")
        horse_numbers = row.get("horse_numbers")
        odds_value = row.get("odds_value")
        if (
            not race_id
            or not race_date
            or not announcement_time
            or not isinstance(horse_numbers, list)
            or odds_value is None
        ):
            continue
        if race_id not in existing:
            continue
        announcement_ts = loaders_common.announcement_timestamp_from_race_date_and_time(
            race_date, announcement_time
        )
        if announcement_ts is None:
            continue
        # race_date を date 型に変換（文字列の場合）
        if isinstance(race_date, str):
            try:
                race_date_val = datetime.strptime(race_date, "%Y-%m-%d").date()
            except ValueError:
                continue
        elif isinstance(race_date, date_type):
            race_date_val = race_date
        else:
            continue
        valid_rows.append(
            {
                "race_id": race_id,
                "horse_numbers": sorted(horse_numbers),
                "odds_value": float(odds_value),
                "popularity": row.get("popularity"),
                "announcement_time": announcement_time,
                "announcement_timestamp": announcement_ts,
                "race_date": race_date_val,
                "jv_created_date": row.get("jv_created_date"),
            }
        )
    return valid_rows


def _upsert_odds_win_history_impl(
    conn: Any,
    rows: List[Dict[str, Any]],
    race_exists_cb: Optional[RaceExistsCb] = None,
) -> None:
    """odds_win_history への投入実装。"""
    if not rows:
        return
    existing = _get_existing_race_ids(conn, rows, race_exists_cb)
    valid_rows = _prepare_odds_win_history_rows(rows, existing)
    if not valid_rows:
        return
    stmt = pg_insert(_odds_win_history_table).values(valid_rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=[
            "race_id",
            "horse_numbers",
            "announcement_timestamp",
            "race_date",
        ],
        set_={
            "odds_value": stmt.excluded.odds_value,
            "popularity": stmt.excluded.popularity,
            "jv_created_date": stmt.excluded.jv_created_date,
        },
    )
    conn.execute(stmt)


def upsert_odds_win_history_batch(
    engine: Engine,
    rows: List[Dict[str, Any]],
    race_exists_cb: RaceExistsCb,
    conn: Optional[Any] = None,
) -> None:
    """odds_win_history にバッチ UPSERT。"""
    if not rows:
        return
    if conn is not None:
        _upsert_odds_win_history_impl(conn, rows, race_exists_cb=race_exists_cb)
        return
    with engine.begin() as c:
        _upsert_odds_win_history_impl(c, rows, race_exists_cb=race_exists_cb)


# ------------------------------------------------------------------
# payouts テーブル
# ------------------------------------------------------------------
def _prepare_payout_rows(
    rows: List[Dict[str, Any]],
    existing: Set[str],
) -> List[Dict[str, Any]]:
    """payouts 用の有効な行を準備する。"""
    valid_rows: List[Dict[str, Any]] = []
    for row in rows:
        race_id = row.get("race_id")
        payout_type = row.get("payout_type")
        horse_numbers = row.get("horse_numbers")
        if not race_id or not payout_type or not isinstance(horse_numbers, list):
            continue
        if race_id not in existing:
            continue
        # exacta, trifecta は順序を保持、それ以外はソート
        if payout_type in ("exacta", "trifecta"):
            hn_sorted = horse_numbers
        else:
            hn_sorted = sorted(horse_numbers)
        valid_rows.append(
            {
                "race_id": race_id,
                "payout_type": payout_type,
                "horse_numbers": hn_sorted,
                "payout_amount": row.get("payout_amount"),
                "popularity": row.get("popularity"),
                "jv_created_date": row.get("jv_created_date"),
            }
        )
    return valid_rows


def _upsert_payout_impl(
    conn: Any,
    rows: List[Dict[str, Any]],
    race_exists_cb: Optional[RaceExistsCb] = None,
) -> None:
    """payouts への投入実装。"""
    if not rows:
        return
    existing = _get_existing_race_ids(conn, rows, race_exists_cb)
    valid_rows = _prepare_payout_rows(rows, existing)
    if not valid_rows:
        return
    stmt = pg_insert(_payouts_table).values(valid_rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["race_id", "payout_type", "horse_numbers"],
        set_={
            "payout_amount": stmt.excluded.payout_amount,
            "popularity": stmt.excluded.popularity,
            "jv_created_date": stmt.excluded.jv_created_date,
        },
    )
    conn.execute(stmt)


def upsert_payout_batch(
    engine: Engine,
    rows: List[Dict[str, Any]],
    race_exists_cb: RaceExistsCb,
    conn: Optional[Any] = None,
) -> None:
    """payouts にバッチ UPSERT。"""
    if not rows:
        return
    if conn is not None:
        _upsert_payout_impl(conn, rows, race_exists_cb=race_exists_cb)
        return
    with engine.begin() as c:
        _upsert_payout_impl(c, rows, race_exists_cb=race_exists_cb)


# ------------------------------------------------------------------
# ticket_counts テーブル
# ------------------------------------------------------------------
def _prepare_ticket_count_rows(
    rows: List[Dict[str, Any]],
    existing: Set[str],
) -> List[Dict[str, Any]]:
    """ticket_counts 用の有効な行を準備する。

    exacta/trifecta は順序を保持し、それ以外はソートする。
    同一バッチ内の重複キーは最後の値で上書きする（ON CONFLICT エラー回避）。
    """
    # 重複排除用: (race_id, ticket_type, horse_numbers_tuple) → row
    dedup: Dict[tuple, Dict[str, Any]] = {}
    for row in rows:
        race_id = row.get("race_id")
        ticket_type = row.get("ticket_type")
        horse_numbers = row.get("horse_numbers")
        ticket_count = row.get("ticket_count")
        if not race_id or not ticket_type or not isinstance(horse_numbers, list):
            continue
        if ticket_count is None:
            continue
        if race_id not in existing:
            continue
        # exacta/trifecta は順序を保持、それ以外はソート
        if ticket_type in ("exacta", "trifecta"):
            hn = horse_numbers
        else:
            hn = sorted(horse_numbers)
        key = (race_id, ticket_type, tuple(hn))
        dedup[key] = {
            "race_id": race_id,
            "ticket_type": ticket_type,
            "horse_numbers": hn,
            "ticket_count": int(ticket_count),
            "jv_created_date": row.get("jv_created_date"),
        }
    return list(dedup.values())


def _upsert_ticket_count_impl(
    conn: Any,
    rows: List[Dict[str, Any]],
    race_exists_cb: Optional[RaceExistsCb] = None,
) -> None:
    """ticket_counts への投入実装。"""
    if not rows:
        return
    existing = _get_existing_race_ids(conn, rows, race_exists_cb)
    valid_rows = _prepare_ticket_count_rows(rows, existing)
    if not valid_rows:
        return
    stmt = pg_insert(_ticket_counts_table).values(valid_rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["race_id", "ticket_type", "horse_numbers"],
        set_={
            "ticket_count": stmt.excluded.ticket_count,
            "jv_created_date": stmt.excluded.jv_created_date,
        },
    )
    conn.execute(stmt)


def upsert_ticket_count_batch(
    engine: Engine,
    rows: List[Dict[str, Any]],
    race_exists_cb: RaceExistsCb,
    conn: Optional[Any] = None,
) -> None:
    """ticket_counts にバッチ UPSERT。"""
    if not rows:
        return
    if conn is not None:
        _upsert_ticket_count_impl(conn, rows, race_exists_cb=race_exists_cb)
        return
    with engine.begin() as c:
        _upsert_ticket_count_impl(c, rows, race_exists_cb=race_exists_cb)
