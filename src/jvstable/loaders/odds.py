"""オッズ・払戻・票数の UPSERT（バッチ版）。"""

import json
import logging
from typing import Any, Callable, Dict, List, Optional, Set

from sqlalchemy import text
from sqlalchemy.engine import Engine

from jvstable.loaders import _common as loaders_common

logger = logging.getLogger(__name__)

# (conn, race_id) -> bool（レース存在チェック、キャッシュ付き可）
RaceExistsCb = Callable[[Any, str], bool]


def _collect_race_ids(rows: List[Dict[str, Any]]) -> Set[str]:
    """行リストから race_id の集合を返す（str のみ）。"""
    out: Set[str] = set()
    for r in rows:
        rid = r.get("race_id")
        if isinstance(rid, str):
            out.add(rid)
    return out


def _existing_race_ids(conn: Any, race_ids: Set[str]) -> Set[str]:
    """races に存在する race_id の集合を1クエリで返す（バッチ用）。"""
    if not race_ids:
        return set()
    r = conn.execute(
        text("SELECT race_id FROM races WHERE race_id = ANY(:ids)"),
        {"ids": list(race_ids)},
    ).fetchall()
    return {row[0] for row in r}


def _existing_race_ids_via_cb(
    conn: Any, race_ids: Set[str], race_exists_cb: RaceExistsCb
) -> Set[str]:
    """race_exists_cb で存在する race_id の集合を返す（キャッシュ利用で SELECT 削減）。"""
    return {rid for rid in race_ids if race_exists_cb(conn, rid)}


def _upsert_odds_impl(
    conn: Any,
    rows: List[Dict[str, Any]],
    race_exists_cb: Optional[RaceExistsCb] = None,
) -> None:
    """odds への投入実装（conn は呼び出し元が管理）。race_exists_cb があればそれで存在チェック（SELECT 削減）。"""
    if not rows:
        return
    valid_rows: List[Dict[str, Any]] = []
    race_ids = _collect_race_ids(rows)
    existing = (
        _existing_race_ids_via_cb(conn, race_ids, race_exists_cb)
        if race_exists_cb is not None
        else _existing_race_ids(conn, race_ids)
    )
    for row in rows:
        race_id = row.get("race_id")
        odds_type = row.get("odds_type")
        horse_numbers = row.get("horse_numbers")
        if not race_id or not odds_type or not isinstance(horse_numbers, list):
            continue
        if race_id not in existing:
            continue
        if odds_type == "exacta":
            horse_numbers_json = json.dumps(horse_numbers)
        else:
            horse_numbers_json = json.dumps(sorted(horse_numbers))
        n1 = horse_numbers[0] if len(horse_numbers) > 0 else None
        n2 = horse_numbers[1] if len(horse_numbers) > 1 else None
        n3 = horse_numbers[2] if len(horse_numbers) > 2 else None
        valid_rows.append(
            {
                "race_id": race_id,
                "odds_type": odds_type,
                "horse_number_1": n1,
                "horse_number_2": n2,
                "horse_number_3": n3,
                "horse_numbers": horse_numbers_json,
                "odds_value": row.get("odds_value"),
                "odds_low": row.get("odds_low"),
                "odds_high": row.get("odds_high"),
                "popularity": row.get("popularity"),
            }
        )
    if valid_rows:
        conn.execute(
            text("""
                INSERT INTO odds (
                    race_id, odds_type,
                    horse_number_1, horse_number_2, horse_number_3, horse_numbers,
                    odds_value, odds_low, odds_high, popularity
                ) VALUES (
                    :race_id, :odds_type,
                    :horse_number_1, :horse_number_2, :horse_number_3,
                    CAST(:horse_numbers AS jsonb),
                    :odds_value, :odds_low, :odds_high, :popularity
                )
                ON CONFLICT (race_id, odds_type, horse_numbers) DO UPDATE SET
                    odds_value = EXCLUDED.odds_value,
                    odds_low = EXCLUDED.odds_low,
                    odds_high = EXCLUDED.odds_high,
                    popularity = EXCLUDED.popularity,
                    updated_at = CURRENT_TIMESTAMP
            """),
            valid_rows,
        )


def upsert_odds_batch(
    engine: Engine,
    rows: List[Dict[str, Any]],
    race_exists_cb: RaceExistsCb,
    conn: Optional[Any] = None,
) -> None:
    """odds テーブルにバッチ UPSERT。conn を渡すと同一トランザクションで投入（コミットは呼び出し元）。"""
    if not rows:
        return
    if conn is not None:
        _upsert_odds_impl(conn, rows, race_exists_cb=race_exists_cb)
        return
    with engine.begin() as c:
        _upsert_odds_impl(c, rows, race_exists_cb=race_exists_cb)


def _upsert_odds_win_history_impl(
    conn: Any,
    rows: List[Dict[str, Any]],
    race_exists_cb: Optional[RaceExistsCb] = None,
) -> None:
    """odds_win_history への投入実装（conn は呼び出し元が管理）。race_exists_cb があればそれで存在チェック。"""
    if not rows:
        return
    valid_rows: List[Dict[str, Any]] = []
    race_ids = _collect_race_ids(rows)
    existing = (
        _existing_race_ids_via_cb(conn, race_ids, race_exists_cb)
        if race_exists_cb is not None
        else _existing_race_ids(conn, race_ids)
    )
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
        announcement_ts = loaders_common.announcement_timestamp_from_race_date_and_time(
            race_date, announcement_time
        )
        if announcement_ts is None:
            continue
        if race_id not in existing:
            continue
        horse_numbers_json = json.dumps(sorted(horse_numbers))
        valid_rows.append(
            {
                "race_id": race_id,
                "horse_numbers": horse_numbers_json,
                "odds_value": float(odds_value),
                "popularity": row.get("popularity"),
                "announcement_time": announcement_time,
                "announcement_timestamp": announcement_ts,
                "race_date": race_date,
            }
        )
    if valid_rows:
        conn.execute(
            text("""
                INSERT INTO odds_win_history (
                    race_id, horse_numbers, odds_value, popularity,
                    announcement_time, announcement_timestamp, race_date
                ) VALUES (
                    :race_id, CAST(:horse_numbers AS jsonb), :odds_value, :popularity,
                    :announcement_time, :announcement_timestamp, CAST(:race_date AS date)
                )
                ON CONFLICT (race_id, horse_numbers, announcement_timestamp, race_date)
                DO UPDATE SET
                    odds_value = EXCLUDED.odds_value,
                    popularity = EXCLUDED.popularity,
                    updated_at = CURRENT_TIMESTAMP
            """),
            valid_rows,
        )


def upsert_odds_win_history_batch(
    engine: Engine,
    rows: List[Dict[str, Any]],
    race_exists_cb: RaceExistsCb,
    conn: Optional[Any] = None,
) -> None:
    """odds_win_history にバッチ UPSERT。conn を渡すと同一トランザクションで投入。"""
    if not rows:
        return
    if conn is not None:
        _upsert_odds_win_history_impl(conn, rows, race_exists_cb=race_exists_cb)
        return
    with engine.begin() as c:
        _upsert_odds_win_history_impl(c, rows, race_exists_cb=race_exists_cb)


def _upsert_payout_impl(
    conn: Any,
    rows: List[Dict[str, Any]],
    race_exists_cb: Optional[RaceExistsCb] = None,
) -> None:
    """payouts への投入実装（conn は呼び出し元が管理）。race_exists_cb があればそれで存在チェック。"""
    if not rows:
        return
    valid_rows: List[Dict[str, Any]] = []
    race_ids = _collect_race_ids(rows)
    existing = (
        _existing_race_ids_via_cb(conn, race_ids, race_exists_cb)
        if race_exists_cb is not None
        else _existing_race_ids(conn, race_ids)
    )
    for row in rows:
        race_id = row.get("race_id")
        payout_type = row.get("payout_type")
        horse_numbers = row.get("horse_numbers")
        if not race_id or not payout_type or not isinstance(horse_numbers, list):
            continue
        if race_id not in existing:
            continue
        if payout_type in ("exacta", "trifecta"):
            horse_numbers_json = json.dumps(horse_numbers)
        else:
            horse_numbers_json = json.dumps(sorted(horse_numbers))
        valid_rows.append(
            {
                "race_id": race_id,
                "payout_type": payout_type,
                "horse_numbers": horse_numbers_json,
                "payout_amount": row.get("payout_amount"),
                "popularity": row.get("popularity"),
            }
        )
    if valid_rows:
        conn.execute(
            text("""
                INSERT INTO payouts (
                    race_id, payout_type, horse_numbers,
                    payout_amount, popularity
                ) VALUES (
                    :race_id, :payout_type, CAST(:horse_numbers AS jsonb),
                    :payout_amount, :popularity
                )
                ON CONFLICT (race_id, payout_type, horse_numbers) DO UPDATE SET
                    payout_amount = EXCLUDED.payout_amount,
                    popularity = EXCLUDED.popularity,
                    updated_at = CURRENT_TIMESTAMP
            """),
            valid_rows,
        )


def upsert_payout_batch(
    engine: Engine,
    rows: List[Dict[str, Any]],
    race_exists_cb: RaceExistsCb,
    conn: Optional[Any] = None,
) -> None:
    """payouts にバッチ UPSERT。conn を渡すと同一トランザクションで投入。"""
    if not rows:
        return
    if conn is not None:
        _upsert_payout_impl(conn, rows, race_exists_cb=race_exists_cb)
        return
    with engine.begin() as c:
        _upsert_payout_impl(c, rows, race_exists_cb=race_exists_cb)


def _upsert_ticket_count_impl(
    conn: Any,
    rows: List[Dict[str, Any]],
    race_exists_cb: Optional[RaceExistsCb] = None,
) -> None:
    """ticket_counts への投入実装（conn は呼び出し元が管理）。race_exists_cb があればそれで存在チェック。"""
    if not rows:
        return
    valid_rows: List[Dict[str, Any]] = []
    race_ids = _collect_race_ids(rows)
    existing = (
        _existing_race_ids_via_cb(conn, race_ids, race_exists_cb)
        if race_exists_cb is not None
        else _existing_race_ids(conn, race_ids)
    )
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
        horse_numbers_json = json.dumps(sorted(horse_numbers))
        valid_rows.append(
            {
                "race_id": race_id,
                "ticket_type": ticket_type,
                "horse_numbers": horse_numbers_json,
                "ticket_count": int(ticket_count),
            }
        )
    if valid_rows:
        conn.execute(
            text("""
                INSERT INTO ticket_counts (
                    race_id, ticket_type, horse_numbers, ticket_count
                ) VALUES (
                    :race_id, :ticket_type, CAST(:horse_numbers AS jsonb), :ticket_count
                )
                ON CONFLICT (race_id, ticket_type, horse_numbers) DO UPDATE SET
                    ticket_count = EXCLUDED.ticket_count,
                    updated_at = CURRENT_TIMESTAMP
            """),
            valid_rows,
        )


def upsert_ticket_count_batch(
    engine: Engine,
    rows: List[Dict[str, Any]],
    race_exists_cb: RaceExistsCb,
    conn: Optional[Any] = None,
) -> None:
    """ticket_counts にバッチ UPSERT。conn を渡すと同一トランザクションで投入。"""
    if not rows:
        return
    if conn is not None:
        _upsert_ticket_count_impl(conn, rows, race_exists_cb=race_exists_cb)
        return
    with engine.begin() as c:
        _upsert_ticket_count_impl(c, rows, race_exists_cb=race_exists_cb)
