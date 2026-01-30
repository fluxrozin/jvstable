"""オッズ・払戻・票数の UPSERT（バッチ版）。"""

import json
import logging
from typing import Any, Callable, Dict, List

from sqlalchemy import text
from sqlalchemy.engine import Engine

from jvstable.loaders import _common as loaders_common

logger = logging.getLogger(__name__)

# (conn, race_id) -> bool（レース存在チェック、キャッシュ付き可）
RaceExistsCb = Callable[[Any, str], bool]


def upsert_odds_batch(
    engine: Engine,
    rows: List[Dict[str, Any]],
    race_exists_cb: RaceExistsCb,
) -> None:
    """odds テーブルにバッチ UPSERT。単勝・複勝・枠連・馬連・ワイド・馬単の確定値（事後情報）を投入する。"""
    if not rows:
        return
    valid_rows: List[Dict[str, Any]] = []
    with engine.begin() as conn:
        for row in rows:
            race_id = row.get("race_id")
            odds_type = row.get("odds_type")
            horse_numbers = row.get("horse_numbers")
            if not race_id or not odds_type or not isinstance(horse_numbers, list):
                continue
            if not race_exists_cb(conn, race_id):
                continue
            if odds_type == "umatan":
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


def upsert_odds_tansyo_series_batch(
    engine: Engine,
    rows: List[Dict[str, Any]],
    race_exists_cb: RaceExistsCb,
) -> None:
    """odds_tansyo_series にバッチ UPSERT（パフォーマンス最適化版）。"""
    if not rows:
        return
    valid_rows: List[Dict[str, Any]] = []
    with engine.begin() as conn:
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
            announcement_ts = (
                loaders_common.announcement_timestamp_from_race_date_and_time(
                    race_date, announcement_time
                )
            )
            if announcement_ts is None:
                continue
            if not race_exists_cb(conn, race_id):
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
                    INSERT INTO odds_tansyo_series (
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


def upsert_payout_batch(
    engine: Engine,
    rows: List[Dict[str, Any]],
    race_exists_cb: RaceExistsCb,
) -> None:
    """payouts テーブルにバッチ UPSERT（パフォーマンス最適化版）。"""
    if not rows:
        return
    valid_rows: List[Dict[str, Any]] = []
    with engine.begin() as conn:
        for row in rows:
            race_id = row.get("race_id")
            payout_type = row.get("payout_type")
            horse_numbers = row.get("horse_numbers")
            if not race_id or not payout_type or not isinstance(horse_numbers, list):
                continue
            if not race_exists_cb(conn, race_id):
                continue
            if payout_type in ("umatan", "sanrentan"):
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


def upsert_ticket_count_batch(
    engine: Engine,
    rows: List[Dict[str, Any]],
    race_exists_cb: RaceExistsCb,
) -> None:
    """ticket_counts テーブルにバッチ UPSERT（パフォーマンス最適化版）。"""
    if not rows:
        return
    valid_rows: List[Dict[str, Any]] = []
    with engine.begin() as conn:
        for row in rows:
            race_id = row.get("race_id")
            ticket_type = row.get("ticket_type")
            horse_numbers = row.get("horse_numbers")
            ticket_count = row.get("ticket_count")
            if not race_id or not ticket_type or not isinstance(horse_numbers, list):
                continue
            if ticket_count is None:
                continue
            if not race_exists_cb(conn, race_id):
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
