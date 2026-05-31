"""realtime コマンド - リアルタイム速報データの取得."""

from __future__ import annotations

import json
import logging
import time
from collections import defaultdict
from collections.abc import Sequence
from datetime import date, datetime, timedelta, timezone
from datetime import time as datetime_time
from typing import TYPE_CHECKING, Any

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from jvstable.cli._common import add_log_file_handler
from jvstable.exceptions import DatabaseConnectionError
from jvstable.infra.database import create_engine_from_env
from jvstable.infra.jra_api import JRAVanAPI
from jvstable.orchestration.constants import JV_READ_BUFFER_SIZE
from jvstable.parsers import parse_record

if TYPE_CHECKING:
    from sqlalchemy.engine import Connection, Engine

logger = logging.getLogger(__name__)

# 定数
POLL_INTERVAL_MIN = 5
# ポーリングの壁時計終了（JST）。17:00 の OnceNextDay と COM を共有しないため 16:45 で打ち切る。
POLL_END_TIME_DEFAULT = datetime_time(16, 45)
ANOMALY_DROP_THRESHOLD = -0.5
ANOMALY_SURGE_THRESHOLD = 1.0
RETRY_COUNT = 3
RETRY_WAIT_SEC = 10

# 取得対象 dataspec
DATASPECS_RACE_UNIT = ["0B31", "0B32", "0B33", "0B34", "0B20", "0B15", "0B13", "0B17"]
DATASPEC_BODY_WEIGHT = "0B11"
DATASPEC_KAISAI = "0B14"
DATASPEC_TIMESERIES_ODDS = "0B41"

# JV-Data の時刻は日本標準時（JST = UTC+9）
_JST = timezone(timedelta(hours=9))


def _insert_race_event(
    conn: Connection,
    race_id: str,
    event_type: str,
    payload: dict[str, Any],
) -> None:
    """race_events テーブルにイベントを記録する.

    Args:
        conn: DB コネクション
        race_id: レース識別子（YYYYMMDDJJRR 形式）
        event_type: イベント種別（WEATHER, JOCKEY_CHANGE, CANCEL, WEIGHT, COURSE_CHANGE）
        payload: イベント内容（JSONB として格納）
    """
    try:
        conn.execute(
            text("""
                INSERT INTO race_events (race_id, event_type, happened_at, payload)
                VALUES (:race_id, :event_type, CURRENT_TIMESTAMP, :payload)
            """),
            {
                "race_id": race_id,
                "event_type": event_type,
                "payload": json.dumps(payload, ensure_ascii=False),
            },
        )
    except Exception as e:
        logger.warning(
            "race_events への記録に失敗: race_id=%s, event_type=%s, %s",
            race_id,
            event_type,
            e,
        )


def _save_snapshot(
    conn: Connection,
    race_id: str,
    snapshot_timing: str,
) -> int:
    """race_entry_snapshots に race_entries のスナップショットを保存する.

    対象レースの全出走馬について、現時点の race_entries 行を
    JSONB として race_entry_snapshots に INSERT する。

    Args:
        conn: DB コネクション
        race_id: レース識別子（YYYYMMDDJJRR 形式）
        snapshot_timing: 'pre_race' または 'post_race'

    Returns:
        挿入した行数
    """
    try:
        result = conn.execute(
            text("""
                INSERT INTO race_entry_snapshots
                    (race_id, horse_number, snapshot_timing, snapshot_time, payload)
                SELECT
                    re.race_id,
                    re.horse_number,
                    :snapshot_timing,
                    CURRENT_TIMESTAMP,
                    CAST(row_to_json(re.*) AS jsonb)
                FROM race_entries re
                WHERE re.race_id = :race_id
                  AND re.horse_number IS NOT NULL
            """),
            {"race_id": race_id, "snapshot_timing": snapshot_timing},
        )
        rowcount = result.rowcount or 0
        if rowcount > 0:
            logger.info(
                "スナップショット保存: race_id=%s, timing=%s, %d 頭",
                race_id,
                snapshot_timing,
                rowcount,
            )
        return rowcount
    except Exception as e:
        logger.warning(
            "スナップショット保存に失敗: race_id=%s, timing=%s, %s",
            race_id,
            snapshot_timing,
            e,
        )
        return 0


def _check_db_connection(engine: Engine) -> None:
    """DB に接続可能か事前確認する.

    Raises:
        DatabaseConnectionError: DB に接続できない場合
    """
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except SQLAlchemyError as e:
        host = getattr(engine.url, "host", "?")
        port = getattr(engine.url, "port", "?")
        raise DatabaseConnectionError(
            f"データベースに接続できません（{host}:{port}）。"
            "PostgreSQL が起動しているか、接続設定を確認してください。"
        ) from e


def _race_exists_cb(conn: Connection, race_id: str) -> bool:
    """レース存在チェック用コールバック."""
    result = conn.execute(
        text("SELECT 1 FROM races WHERE race_id = :race_id LIMIT 1"),
        {"race_id": race_id},
    )
    return result.fetchone() is not None


def save_realtime_records(
    conn: Connection,
    records: Sequence[str | bytes],
    fetch_type: str = "second",
) -> dict[str, int]:
    """リアルタイムレコードをパースしてDBに保存する.

    設計書 docs/operations/realtime.md §4.1 に基づき、
    各レコード種別を対応するテーブルへ UPSERT する。

    Args:
        conn: DBコネクション
        records: 取得した生レコード（JVRead 由来の str または Shift-JIS バイト列）
        fetch_type: 取得タイプ（"first" or "second"）

    Returns:
        レコード種別ごとの保存件数
    """
    from jvstable.loaders.mining import (
        upsert_dm_mining_predictions_batch,
        upsert_tm_mining_predictions_batch,
    )
    from jvstable.loaders.odds import (
        update_race_ticket_pools,
        upsert_odds_batch,
        upsert_odds_win_history_batch,
        upsert_payout_batch,
    )
    from jvstable.loaders.races.core import (
        build_race_context,
        flush_race_and_entries,
        minimal_race_data_from_se,
    )

    counts: dict[str, int] = {}

    # RA/SE をレースIDごとにグルーピング
    ra_data_map: dict[str, dict[str, Any]] = {}
    se_list_map: dict[str, list[dict[str, Any]]] = {}

    # オッズ系
    odds_win_history_rows: list[dict[str, Any]] = []  # O1 win → odds_win_history
    all_odds_rows: list[dict[str, Any]] = []  # O1-O4 全種 → odds
    win_odds_updates: list[dict[str, Any]] = []  # O1 win → race_entries.odds

    # 払戻
    payout_rows: list[dict[str, Any]] = []  # HR → payouts

    # マイニング予想
    dm_rows: list[dict[str, Any]] = []  # DM → dm_mining_predictions
    tm_rows: list[dict[str, Any]] = []  # TM → tm_mining_predictions

    # 速報系
    wh_rows: list[dict[str, Any]] = []
    we_updates: list[dict[str, Any]] = []
    av_updates: list[dict[str, Any]] = []
    jc_updates: list[dict[str, Any]] = []
    tc_updates: list[dict[str, Any]] = []
    cc_updates: list[dict[str, Any]] = []

    for record in records:
        try:
            # parse_record は str / bytes どちらも受け付ける
            parsed = parse_record(record)
            if parsed is None:
                continue

            spec = parsed.get("record_spec")
            if spec is None:
                continue
            counts[spec] = counts.get(spec, 0) + 1

            # RA（レース詳細）→ races テーブル UPSERT
            if spec == "RA":
                ctx = build_race_context(parsed)
                if ctx:
                    race_id = ctx[0]
                    ra_data_map[race_id] = parsed
                    se_list_map.setdefault(race_id, [])

            # SE（馬毎レース情報）→ race_entries テーブル UPSERT
            elif spec == "SE":
                minimal = minimal_race_data_from_se(parsed)
                ctx = build_race_context(minimal) if minimal else None
                if ctx:
                    race_id = ctx[0]
                    se_list_map.setdefault(race_id, []).append(parsed)
                    # RA が先に来ていない場合は minimal で仮登録
                    if race_id not in ra_data_map:
                        ra_data_map[race_id] = minimal

            # HR（払戻）→ payouts テーブル UPSERT
            elif spec == "HR":
                rows = parsed.get("rows", [])
                payout_rows.extend(rows)

            # O1-O4（オッズ）→ odds テーブル UPSERT
            # O5/O6 は組み合わせ数膨大のため対象外（設計書 §4.2）
            elif spec in ("O1", "O2", "O3", "O4"):
                rows = parsed.get("rows", [])
                data_kbn = parsed.get("data_kbn")
                for row in rows:
                    if row.get("odds_value") is not None:
                        all_odds_rows.append(row)
                    # O1 の単勝のみ odds_win_history + race_entries.odds にも保存
                    if (
                        spec == "O1"
                        and row.get("odds_type") == "win"
                        and row.get("odds_value") is not None
                    ):
                        row["data_kbn"] = data_kbn
                        odds_win_history_rows.append(row)
                        # horse_numbers=[n] → race_entries.odds 更新用
                        hn = row.get("horse_numbers")
                        if isinstance(hn, list) and len(hn) == 1:
                            win_odds_updates.append(row)

            # H1/H6（票数プール合計）→ races.post_ticket_pools UPDATE
            elif spec in ("H1", "H6"):
                race_id = parsed.get("race_id")
                totals = parsed.get("totals") or {}
                refunds = parsed.get("refunds") or {}
                if race_id and totals:
                    try:
                        with conn.begin_nested():
                            update_race_ticket_pools(conn, race_id, totals, refunds)
                        logger.debug("post_ticket_pools を更新（race_id=%s）", race_id)
                    except Exception as e:
                        logger.warning("post_ticket_pools 更新に失敗: %s", e)

            # DM（タイム型マイニング予想）→ dm_mining_predictions UPSERT
            elif spec == "DM":
                entries = parsed.get("entries", [])
                dm_rows.extend(entries)

            # TM（対戦型マイニング予想）→ tm_mining_predictions UPSERT
            elif spec == "TM":
                entries = parsed.get("entries", [])
                tm_rows.extend(entries)

            # 馬体重（WH）→ race_entries を更新
            elif spec == "WH":
                rows = parsed.get("rows", [])
                for row in rows:
                    if row.get("race_id") and row.get("horse_number"):
                        wh_rows.append(row)

            # 天候馬場（WE）→ races を更新
            elif spec == "WE":
                we_updates.append(parsed)

            # 出走取消（AV）→ race_entries を更新
            elif spec == "AV":
                av_updates.append(parsed)

            # 騎手変更（JC）→ race_entries を更新
            elif spec == "JC":
                jc_updates.append(parsed)

            # 発走時刻変更（TC）→ races を更新
            elif spec == "TC":
                tc_updates.append(parsed)

            # コース変更（CC）→ races を更新
            elif spec == "CC":
                cc_updates.append(parsed)

        except Exception as e:
            logger.warning("レコードのパースに失敗: %s", e)
            continue

    # ── RA/SE → races + race_entries UPSERT ──
    post_race_snapshot_ids: list[str] = []
    for race_id, race_data in ra_data_map.items():
        se_list = se_list_map.get(race_id, [])
        if not se_list and not race_data.get("race_info"):
            # SE もなく RA 本体もない（minimal のみ）場合はスキップ
            continue
        try:
            with conn.begin_nested():
                flush_race_and_entries(
                    engine=None,
                    race_data=race_data,
                    se_list=se_list,
                    conn=conn,
                )
            logger.debug(
                "races/race_entries 保存: race_id=%s, SE %d件",
                race_id,
                len(se_list),
            )
            # 成績確定（data_division='7'）のSEが含まれていれば post_race 対象
            if any(se.get("data_division") == "7" for se in se_list):
                post_race_snapshot_ids.append(race_id)
        except Exception as e:
            logger.warning("races/race_entries 保存に失敗: race_id=%s, %s", race_id, e)

    # ── 成績確定レースの post_race スナップショット ──
    for rid in post_race_snapshot_ids:
        _save_snapshot(conn, rid, "post_race")

    # ── O1-O4 → odds テーブル UPSERT ──
    if all_odds_rows:
        try:
            with conn.begin_nested():
                upsert_odds_batch(
                    engine=None,
                    rows=all_odds_rows,
                    race_exists_cb=_race_exists_cb,
                    conn=conn,
                )
            logger.debug("odds に %d 件保存", len(all_odds_rows))
        except Exception as e:
            logger.warning("odds 保存に失敗: %s", e)

    # ── O1 win → odds_win_history INSERT ──
    if odds_win_history_rows:
        try:
            with conn.begin_nested():
                upsert_odds_win_history_batch(
                    engine=None,
                    rows=odds_win_history_rows,
                    race_exists_cb=_race_exists_cb,
                    conn=conn,
                )
            logger.debug("odds_win_history に %d 件保存", len(odds_win_history_rows))
        except Exception as e:
            logger.warning("オッズ履歴保存に失敗: %s", e)

    # ── O1 win → race_entries.odds UPDATE ──
    if win_odds_updates:
        try:
            with conn.begin_nested():
                _update_race_entries_odds(conn, win_odds_updates)
            logger.debug("race_entries.odds を %d 件更新", len(win_odds_updates))
        except Exception as e:
            logger.warning("race_entries.odds 更新に失敗: %s", e)

    # ── HR → payouts テーブル UPSERT ──
    if payout_rows:
        try:
            with conn.begin_nested():
                upsert_payout_batch(
                    engine=None,
                    rows=payout_rows,
                    race_exists_cb=_race_exists_cb,
                    conn=conn,
                )
            logger.debug("payouts に %d 件保存", len(payout_rows))
        except Exception as e:
            logger.warning("payouts 保存に失敗: %s", e)

    # ── DM → dm_mining_predictions UPSERT ──
    if dm_rows:
        try:
            with conn.begin_nested():
                upsert_dm_mining_predictions_batch(conn, dm_rows)
            logger.debug("dm_mining_predictions に %d 件保存", len(dm_rows))
        except Exception as e:
            logger.warning("dm_mining_predictions 保存に失敗: %s", e)

    # ── TM → tm_mining_predictions UPSERT ──
    if tm_rows:
        try:
            with conn.begin_nested():
                upsert_tm_mining_predictions_batch(conn, tm_rows)
            logger.debug("tm_mining_predictions に %d 件保存", len(tm_rows))
        except Exception as e:
            logger.warning("tm_mining_predictions 保存に失敗: %s", e)

    # ── 馬体重を更新 ──
    if wh_rows:
        try:
            with conn.begin_nested():
                _update_body_weight(conn, wh_rows)
        except Exception as e:
            logger.warning("馬体重一括更新に失敗: %s", e)

    # 天候馬場を更新
    for we in we_updates:
        _update_weather(conn, we)

    # 出走取消を更新
    for av in av_updates:
        _update_exception(conn, av)

    # 騎手変更を更新
    for jc in jc_updates:
        _update_jockey_change(conn, jc)

    # 発走時刻変更を更新
    for tc in tc_updates:
        _update_start_time(conn, tc)

    # コース変更を更新
    for cc in cc_updates:
        _update_course_change(conn, cc)

    return counts


def _update_race_entries_odds(conn: Connection, rows: list[dict[str, Any]]) -> None:
    """O1 単勝オッズ・人気を race_entries.odds / popularity にバルク反映する.

    Args:
        conn: DBコネクション
        rows: O1 win の行リスト（race_id, horse_numbers=[n], odds_value, popularity）
    """
    updates: list[tuple[str, int, float, int | None]] = []
    for row in rows:
        race_id = row.get("race_id")
        horse_numbers = row.get("horse_numbers")
        odds_value = row.get("odds_value")
        popularity = row.get("popularity")

        if not race_id or not horse_numbers or odds_value is None:
            continue

        pop = int(popularity) if popularity is not None and popularity > 0 else None
        updates.append((race_id, horse_numbers[0], float(odds_value), pop))

    if not updates:
        return

    conn.execute(
        text("""
            UPDATE race_entries re
            SET odds = v.odds_value,
                popularity = COALESCE(v.popularity, re.popularity)
            FROM (
                SELECT
                    unnest(CAST(:race_ids AS varchar[])) AS race_id,
                    unnest(CAST(:horse_numbers AS integer[])) AS horse_number,
                    unnest(CAST(:odds_values AS double precision[])) AS odds_value,
                    unnest(CAST(:popularities AS integer[])) AS popularity
            ) v
            WHERE re.race_id = v.race_id AND re.horse_number = v.horse_number
        """),
        {
            "race_ids": [u[0] for u in updates],
            "horse_numbers": [u[1] for u in updates],
            "odds_values": [u[2] for u in updates],
            "popularities": [u[3] for u in updates],
        },
    )


def _update_body_weight(conn: Connection, rows: list[dict[str, Any]]) -> None:
    """馬体重を race_entries にバルク更新する."""
    # バリデーション・正規化済みの更新対象を収集
    updates: list[tuple[str, int, int | None, int | None]] = []
    for row in rows:
        race_id = row.get("race_id")
        horse_number = row.get("horse_number")
        body_weight = row.get("body_weight")
        weight_diff = row.get("weight_diff")
        weight_diff_sign = row.get("weight_diff_sign")

        if not race_id or not horse_number:
            continue

        # DB制約 chk_body_weight: NULL または 300〜700
        # JV-Data の未発表(0等)は NULL に正規化する
        if body_weight is not None and (
            not isinstance(body_weight, int) or body_weight < 300 or body_weight > 700
        ):
            body_weight = None
            weight_diff = None

        # 増減を計算
        if weight_diff is not None and weight_diff_sign:
            if weight_diff_sign == "-":
                weight_diff = -weight_diff

        updates.append((race_id, horse_number, body_weight, weight_diff))

    if not updates:
        return

    conn.execute(
        text("""
            UPDATE race_entries re
            SET body_weight = v.body_weight,
                weight_diff = v.weight_diff
            FROM (
                SELECT
                    unnest(CAST(:race_ids AS varchar[])) AS race_id,
                    unnest(CAST(:horse_numbers AS integer[])) AS horse_number,
                    unnest(CAST(:body_weights AS integer[])) AS body_weight,
                    unnest(CAST(:weight_diffs AS integer[])) AS weight_diff
            ) v
            WHERE re.race_id = v.race_id AND re.horse_number = v.horse_number
        """),
        {
            "race_ids": [u[0] for u in updates],
            "horse_numbers": [u[1] for u in updates],
            "body_weights": [u[2] for u in updates],
            "weight_diffs": [u[3] for u in updates],
        },
    )


def _update_weather(conn: Connection, parsed: dict[str, Any]) -> None:
    """天候馬場を races に更新し、race_events にイベントを記録する."""
    race_id_prefix = parsed.get("race_id_prefix")
    if not race_id_prefix:
        return

    payload = {
        "weather_cd": parsed.get("weather_cd"),
        "track_condition_cd": parsed.get("track_condition_cd"),
        "track_moisture": parsed.get("track_moisture"),
    }

    try:
        result = conn.execute(
            text("""
                UPDATE races
                SET weather_cd = COALESCE(:weather_cd, weather_cd),
                    track_condition_cd = COALESCE(:track_condition_cd, track_condition_cd),
                    track_moisture = COALESCE(:track_moisture, track_moisture),
                    weather_cd_before = COALESCE(:weather_cd_before, weather_cd_before),
                    track_condition_cd_before = COALESCE(:track_condition_cd_before, track_condition_cd_before),
                    track_moisture_before = COALESCE(:track_moisture_before, track_moisture_before)
                WHERE race_id LIKE :race_id_prefix || '%'
                RETURNING race_id
            """),
            {
                "race_id_prefix": race_id_prefix,
                "weather_cd": parsed.get("weather_cd"),
                "track_condition_cd": parsed.get("track_condition_cd"),
                "track_moisture": parsed.get("track_moisture"),
                "weather_cd_before": parsed.get("weather_cd_before"),
                "track_condition_cd_before": parsed.get("track_condition_cd_before"),
                "track_moisture_before": parsed.get("track_moisture_before"),
            },
        )

        # 更新された全レースに対してイベントを記録
        for row in result.fetchall():
            _insert_race_event(conn, row[0], "WEATHER", payload)

    except Exception as e:
        logger.warning("天候馬場更新に失敗: %s", e)


def _update_exception(conn: Connection, parsed: dict[str, Any]) -> None:
    """出走取消・競走除外を race_entries に更新し、race_events にイベントを記録する."""
    race_id = parsed.get("race_id")
    horse_number = parsed.get("horse_number")
    exception_cd = parsed.get("exception_cd")

    if not race_id or not horse_number:
        return

    try:
        conn.execute(
            text("""
                UPDATE race_entries
                SET exception_cd = :exception_cd,
                    is_cancelled = :exception_cd IN ('1', '2', '3')
                WHERE race_id = :race_id AND horse_number = :horse_number
            """),
            {
                "race_id": race_id,
                "horse_number": horse_number,
                "exception_cd": exception_cd,
            },
        )
        _insert_race_event(
            conn,
            race_id,
            "CANCEL",
            {
                "horse_no": horse_number,
                "exception_cd": exception_cd,
            },
        )
    except Exception as e:
        logger.warning("出走取消更新に失敗: %s", e)


def _update_jockey_change(conn: Connection, parsed: dict[str, Any]) -> None:
    """騎手変更を race_entries に更新し、race_events にイベントを記録する."""
    race_id = parsed.get("race_id")
    horse_number = parsed.get("horse_number")
    jockey_cd = parsed.get("jockey_cd")
    jockey_cd_before = parsed.get("jockey_cd_before")

    if not race_id or not horse_number:
        return

    try:
        conn.execute(
            text("""
                UPDATE race_entries
                SET jockey_cd = COALESCE(:jockey_cd, jockey_cd),
                    jockey_name = COALESCE(:jockey_name, jockey_name),
                    apprentice_cd = COALESCE(:apprentice_cd, apprentice_cd),
                    jockey_cd_before = COALESCE(:jockey_cd_before, jockey_cd_before),
                    jockey_name_before = COALESCE(:jockey_name_before, jockey_name_before),
                    apprentice_cd_before = COALESCE(:apprentice_cd_before, apprentice_cd_before)
                WHERE race_id = :race_id AND horse_number = :horse_number
            """),
            {
                "race_id": race_id,
                "horse_number": horse_number,
                "jockey_cd": jockey_cd,
                "jockey_name": parsed.get("jockey_name"),
                "apprentice_cd": parsed.get("apprentice_cd"),
                "jockey_cd_before": jockey_cd_before,
                "jockey_name_before": parsed.get("jockey_name_before"),
                "apprentice_cd_before": parsed.get("apprentice_cd_before"),
            },
        )
        _insert_race_event(
            conn,
            race_id,
            "JOCKEY_CHANGE",
            {
                "horse_no": horse_number,
                "old": jockey_cd_before,
                "new": jockey_cd,
            },
        )
    except Exception as e:
        logger.warning("騎手変更更新に失敗: %s", e)


def _update_start_time(conn: Connection, parsed: dict[str, Any]) -> None:
    """発走時刻変更を races に更新し、race_events にイベントを記録する."""
    race_id = parsed.get("race_id")
    start_time = parsed.get("start_time")
    start_time_before = parsed.get("start_time_before")

    if not race_id:
        return

    try:
        # start_time を time 型に変換
        start_time_value = None
        if start_time and len(start_time) == 4:
            from datetime import time as dt_time

            hour = int(start_time[:2])
            minute = int(start_time[2:])
            start_time_value = dt_time(hour, minute)

        conn.execute(
            text("""
                UPDATE races
                SET start_time = COALESCE(:start_time, start_time),
                    start_time_value = COALESCE(:start_time_value, start_time_value),
                    start_time_before = COALESCE(:start_time_before, start_time_before)
                WHERE race_id = :race_id
            """),
            {
                "race_id": race_id,
                "start_time": start_time,
                "start_time_value": start_time_value,
                "start_time_before": start_time_before,
            },
        )
        _insert_race_event(
            conn,
            race_id,
            "START_TIME_CHANGE",
            {
                "old": start_time_before,
                "new": start_time,
            },
        )
    except Exception as e:
        logger.warning("発走時刻更新に失敗: %s", e)


def _update_course_change(conn: Connection, parsed: dict[str, Any]) -> None:
    """コース変更を races に更新し、race_events にイベントを記録する."""
    race_id = parsed.get("race_id")
    distance = parsed.get("distance")
    track_cd = parsed.get("track_cd")
    distance_before = parsed.get("distance_before")
    track_cd_before = parsed.get("track_cd_before")

    if not race_id:
        return

    try:
        conn.execute(
            text("""
                UPDATE races
                SET distance = COALESCE(:distance, distance),
                    track_cd = COALESCE(:track_cd, track_cd),
                    distance_before = COALESCE(:distance_before, distance_before),
                    track_cd_before = COALESCE(:track_cd_before, track_cd_before)
                WHERE race_id = :race_id
            """),
            {
                "race_id": race_id,
                "distance": distance,
                "track_cd": track_cd,
                "distance_before": distance_before,
                "track_cd_before": track_cd_before,
            },
        )
        _insert_race_event(
            conn,
            race_id,
            "COURSE_CHANGE",
            {
                "type": "COURSE",
                "distance_before": distance_before,
                "distance": distance,
                "track_cd_before": track_cd_before,
                "track_cd": track_cd,
            },
        )
    except Exception as e:
        logger.warning("コース変更更新に失敗: %s", e)


def detect_anomaly(odds_old: float, odds_new: float) -> str | None:
    """オッズの異常変動を検知する.

    Args:
        odds_old: 1回目取得時のオッズ
        odds_new: 2回目取得時のオッズ

    Returns:
        "drop": 急落, "surge": 急騰, None: 正常
    """
    if odds_old <= 0:
        return None
    change_rate = (odds_new - odds_old) / odds_old
    if change_rate <= ANOMALY_DROP_THRESHOLD:
        return "drop"
    if change_rate >= ANOMALY_SURGE_THRESHOLD:
        return "surge"
    return None


def _detect_and_save_anomalies(conn: Connection, race_id: str) -> None:
    """オッズ履歴から簡易異常検知を実行し、race_entries に保存する.

    0B41 が取得できなかった場合のフォールバックとして使用する。
    odds_win_history から60分前と30分前のオッズを取得し、
    異常変動を検知して race_entries.odds_anomaly に JSONB で保存する。
    通常は process_race_realtime() 内で _detect_and_save_anomalies_v2() が
    フル特徴量を算出・保存するため、この関数は呼ばれない。
    """
    try:
        # odds_win_historyから時系列オッズを取得（馬番ごと）
        result = conn.execute(
            text("""
                SELECT horse_number, odds_value, announcement_timestamp
                FROM odds_win_history
                WHERE race_id = :race_id
                ORDER BY horse_number, announcement_timestamp
            """),
            {"race_id": race_id},
        )
        rows = result.fetchall()

        if len(rows) < 2:
            return

        # 馬番ごとに集計
        horse_odds: dict[int, list[tuple[float, Any]]] = defaultdict(list)
        for row in rows:
            horse_num = row[0]
            horse_odds[horse_num].append((float(row[1]), row[2]))

        # 各馬について異常検知
        for horse_num, odds_list in horse_odds.items():
            if len(odds_list) < 2:
                continue

            # 時系列順でソート済み、最初と最後を比較
            odds_old = odds_list[0][0]
            odds_new = odds_list[-1][0]
            anomaly = detect_anomaly(odds_old, odds_new)

            if anomaly:
                change_rate = (odds_new - odds_old) / odds_old if odds_old > 0 else None
                anomaly_json = {
                    "type": anomaly,
                    "change_rate_60_30": (
                        round(change_rate, 4) if change_rate is not None else None
                    ),
                    "data_points": len(odds_list),
                }
                logger.info(
                    "異常検知: race_id=%s, horse=%d, %s (%.1f → %.1f)",
                    race_id,
                    horse_num,
                    anomaly,
                    odds_old,
                    odds_new,
                )
                # race_entries.odds_anomaly を JSONB で更新
                conn.execute(
                    text("""
                        UPDATE race_entries
                        SET odds_anomaly = CAST(:anomaly_json AS jsonb)
                        WHERE race_id = :race_id AND horse_number = :horse_number
                    """),
                    {
                        "race_id": race_id,
                        "horse_number": horse_num,
                        "anomaly_json": json.dumps(anomaly_json, ensure_ascii=False),
                    },
                )

    except Exception as e:
        logger.warning("異常検知に失敗: race_id=%s, %s", race_id, e)


def _find_nearest_odds(
    odds_series: Sequence[tuple[float, datetime, int | None]],
    target_time: datetime,
    max_delta: timedelta | None = None,
) -> tuple[float, int | None, datetime] | None:
    """時系列オッズから target_time に最も近い時点のオッズを返す.

    Args:
        odds_series: (odds_value, timestamp, popularity) のリスト（時系列順）
        target_time: 取得したい時点
        max_delta: 許容する最大乖離。超過時は None を返す

    Returns:
        (odds_value, popularity, actual_timestamp) または該当なし時 None
    """
    if not odds_series:
        return None
    best = min(odds_series, key=lambda x: abs((x[1] - target_time).total_seconds()))
    if max_delta is not None:
        if abs((best[1] - target_time).total_seconds()) > max_delta.total_seconds():
            return None
    return (best[0], best[2], best[1])


def _compute_odds_features(
    odds_series: list[tuple[float, datetime, int | None]],
    race_start: datetime,
) -> dict[str, Any]:
    """時系列オッズから T1-T6 の6点を特定し、8つの特徴量を算出する.

    T1: 最古の時点（前日最終 or 発売開始直後）
    T2: 240分前
    T3: 120分前
    T4: 90分前
    T5: 60分前
    T6: 30分前

    Args:
        odds_series: (odds_value, timestamp, popularity) のリスト（時系列順）
        race_start: 発走時刻

    Returns:
        特徴量の辞書
    """
    features: dict[str, Any] = {"data_points": len(odds_series)}

    # T2-T6: (目標時刻, 許容乖離) — 隣接時点との最小間隔の 1/2
    t_config: dict[str, tuple[datetime, timedelta]] = {
        "T2": (race_start - timedelta(minutes=240), timedelta(minutes=60)),
        "T3": (race_start - timedelta(minutes=120), timedelta(minutes=15)),
        "T4": (race_start - timedelta(minutes=90), timedelta(minutes=15)),
        "T5": (race_start - timedelta(minutes=60), timedelta(minutes=15)),
        "T6": (race_start - timedelta(minutes=30), timedelta(minutes=15)),
    }

    # T1 は最古の時点を直接使用
    t_values: dict[str, tuple[float, int | None, datetime] | None] = {
        "T1": (odds_series[0][0], odds_series[0][2], odds_series[0][1]),
    }

    # T2-T6 は最近傍選択（許容乖離を超えたら None）
    for label, (target, max_delta) in t_config.items():
        t_values[label] = _find_nearest_odds(odds_series, target, max_delta=max_delta)

    # 各時点のオッズ値を取得
    def _odds(label: str) -> float | None:
        v = t_values.get(label)
        return v[0] if v else None

    def _pop(label: str) -> int | None:
        v = t_values.get(label)
        return v[1] if v else None

    t1 = _odds("T1")
    t2 = _odds("T2")
    t3 = _odds("T3")
    t4 = _odds("T4")
    t5 = _odds("T5")
    t6 = _odds("T6")

    # -- change_rate_60_30: T5→T6 変化率 --
    if t5 and t5 > 0 and t6 is not None:
        features["change_rate_60_30"] = round((t6 - t5) / t5, 4)

    # -- overall_trend: 全データ点の線形回帰の傾き --
    if len(odds_series) >= 3:
        # 時間を分単位に変換して線形回帰
        base_time = odds_series[0][1]
        x_vals = [(ts - base_time).total_seconds() / 60.0 for _, ts, _ in odds_series]
        y_vals = [o for o, _, _ in odds_series]
        n = len(x_vals)
        sum_x = sum(x_vals)
        sum_y = sum(y_vals)
        sum_xy = sum(x * y for x, y in zip(x_vals, y_vals))
        sum_x2 = sum(x * x for x in x_vals)
        denom = n * sum_x2 - sum_x * sum_x
        if denom != 0:
            slope = (n * sum_xy - sum_x * sum_y) / denom
            features["overall_trend"] = round(slope, 6)

    # -- day_change: T1→T2 変化率（前日→当日朝） --
    if t1 and t1 > 0 and t2 is not None:
        features["day_change"] = round((t2 - t1) / t1, 4)

    # -- acceleration: Δrate(T4→T5) - Δrate(T3→T4) --
    if t3 and t3 > 0 and t4 and t4 > 0 and t5 is not None:
        rate_34 = (t4 - t3) / t3
        rate_45 = (t5 - t4) / t4
        features["acceleration"] = round(rate_45 - rate_34, 4)

    # -- max_segment_change: T2-T3, T3-T4, T4-T5, T5-T6 の最大変動率 --
    segments: list[float] = []
    pairs = [(t2, t3), (t3, t4), (t4, t5), (t5, t6)]
    for prev, curr in pairs:
        if prev and prev > 0 and curr is not None:
            segments.append(abs((curr - prev) / prev))
    if segments:
        features["max_segment_change"] = round(max(segments), 4)

    # -- timing_ratio: (T5→T6変動)/(T3→T4変動) --
    if t5 and t5 > 0 and t6 is not None and t3 and t3 > 0 and t4 is not None:
        change_56 = abs((t6 - t5) / t5)
        change_34 = abs((t4 - t3) / t3)
        if change_34 > 0.001:  # ゼロ除算回避
            features["timing_ratio"] = round(change_56 / change_34, 4)

    # -- direction_reversals: T3-T6 間の符号反転回数 --
    t_seq = [t3, t4, t5, t6]
    valid_seq = [v for v in t_seq if v is not None]
    if len(valid_seq) >= 3:
        diffs = [valid_seq[i + 1] - valid_seq[i] for i in range(len(valid_seq) - 1)]
        reversals = 0
        for i in range(len(diffs) - 1):
            if diffs[i] * diffs[i + 1] < 0:
                reversals += 1
        features["direction_reversals"] = reversals

    # -- popularity_shift: T6 人気順位 - T1 人気順位 --
    pop_t1 = _pop("T1")
    pop_t6 = _pop("T6")
    if pop_t1 is not None and pop_t6 is not None:
        features["popularity_shift"] = pop_t6 - pop_t1

    # -- snapshots: T1-T6 の単勝オッズ値 --
    snapshots: dict[str, float] = {}
    for label, val in [
        ("t1", t1),
        ("t2", t2),
        ("t3", t3),
        ("t4", t4),
        ("t5", t5),
        ("t6", t6),
    ]:
        if val is not None:
            snapshots[label] = val
    if snapshots:
        features["snapshots"] = snapshots

    # -- snapshot_minutes_before: 各スナップショットの実際の発走前分数 --
    labels = ["t1", "t2", "t3", "t4", "t5", "t6"]
    upper_labels = ["T1", "T2", "T3", "T4", "T5", "T6"]
    minutes_before: dict[str, int] = {}
    for lower, upper in zip(labels, upper_labels):
        tv = t_values.get(upper)
        if tv is not None:
            diff_seconds = (race_start - tv[2]).total_seconds()
            minutes_before[lower] = int(diff_seconds / 60)
    if minutes_before:
        features["snapshot_minutes_before"] = minutes_before

    return features


def _detect_and_save_anomalies_v2(conn: Connection, race_id: str) -> None:
    """0B41 の全時系列データから多次元特徴量を算出し race_entries に保存する.

    second フェーズで 0B41 データ保存後に呼び出される。
    T6（発走30分前）が最も遅い時点であり、second フェーズの時点で
    データが揃っているため、レース前に算出を完了する。
    odds_win_history の全レコードから T1-T6 相当の時点を特定し、
    8つの特徴量を算出して race_entries.odds_anomaly（JSONB）に保存する。
    """
    try:
        # odds_win_history から全時系列データを取得
        result = conn.execute(
            text("""
                SELECT horse_number, odds_value, announcement_timestamp, popularity
                FROM odds_win_history
                WHERE race_id = :race_id
                ORDER BY horse_number, announcement_timestamp
            """),
            {"race_id": race_id},
        )
        rows = result.fetchall()

        if not rows:
            return

        # 発走時刻を取得
        race_row = conn.execute(
            text("""
                SELECT start_time_value, race_date
                FROM races WHERE race_id = :race_id
            """),
            {"race_id": race_id},
        ).fetchone()

        if race_row is None or race_row[0] is None:
            logger.debug(
                "発走時刻が取得できないため異常検知 v2 をスキップ: %s", race_id
            )
            return

        race_start = datetime.combine(race_row[1], race_row[0], tzinfo=_JST)

        # 馬番ごとに集計
        horse_data: dict[int, list[tuple[float, datetime, int | None]]] = defaultdict(
            list
        )
        for row in rows:
            horse_num: int = row[0]
            odds_val = float(row[1])
            timestamp: datetime = row[2]
            popularity: int | None = row[3]
            horse_data[horse_num].append((odds_val, timestamp, popularity))

        # 各馬について特徴量を算出し、バルク更新用に収集
        bulk_horse_numbers: list[int] = []
        bulk_anomaly_jsons: list[str] = []
        for horse_num, odds_series in horse_data.items():
            features = _compute_odds_features(odds_series, race_start)

            # 既存互換: type フィールドを算出
            change_rate = features.get("change_rate_60_30")
            anomaly_type: str | None = None
            if change_rate is not None:
                if change_rate <= ANOMALY_DROP_THRESHOLD:
                    anomaly_type = "drop"
                elif change_rate >= ANOMALY_SURGE_THRESHOLD:
                    anomaly_type = "surge"
            features["type"] = anomaly_type

            if anomaly_type:
                logger.info(
                    "拡張異常検知: race_id=%s, horse=%d, %s (data_points=%d)",
                    race_id,
                    horse_num,
                    anomaly_type,
                    features.get("data_points", 0),
                )

            bulk_horse_numbers.append(horse_num)
            bulk_anomaly_jsons.append(json.dumps(features, ensure_ascii=False))

        # race_entries.odds_anomaly にバルク保存
        if bulk_horse_numbers:
            conn.execute(
                text("""
                    UPDATE race_entries re
                    SET odds_anomaly = CAST(v.anomaly_json AS jsonb)
                    FROM (
                        SELECT
                            unnest(:horse_numbers) AS horse_number,
                            unnest(:anomaly_jsons) AS anomaly_json
                    ) v
                    WHERE re.race_id = :race_id AND re.horse_number = v.horse_number
                """),
                {
                    "race_id": race_id,
                    "horse_numbers": bulk_horse_numbers,
                    "anomaly_jsons": bulk_anomaly_jsons,
                },
            )

    except Exception as e:
        logger.warning("拡張異常検知に失敗: race_id=%s, %s", race_id, e)


def _is_result_reflected(conn: Connection, race_id: str) -> bool:
    """result フェーズの反映完了判定を行う.

    result タイミングで取得自体は成功しても、JV 側の確定更新が遅延して
    race_entries にオッズ/着順がまだ反映されないケースがある。
    その場合は fetched_result に登録せず、次のポーリングで再試行する。
    """
    row = conn.execute(
        text("""
            SELECT
                COUNT(*) AS entry_count,
                COUNT(*) FILTER (WHERE odds IS NOT NULL) AS odds_count,
                COUNT(*) FILTER (WHERE post_final_position IS NOT NULL) AS final_pos_count,
                COUNT(*) FILTER (
                    WHERE exception_cd IN ('1', '2', '3') OR is_cancelled = TRUE
                ) AS cancelled_count
            FROM race_entries
            WHERE race_id = :race_id
        """),
        {"race_id": race_id},
    ).fetchone()
    if row is None:
        return False

    entry_count = int(row[0] or 0)
    odds_count = int(row[1] or 0)
    final_pos_count = int(row[2] or 0)
    cancelled_count = int(row[3] or 0)

    if entry_count <= 0 or odds_count <= 0:
        return False
    if final_pos_count > 0:
        return True
    # 全頭取消レースは着順が入らないため、取消完了を反映完了とみなす。
    return cancelled_count == entry_count


def netkeiba_to_jvlink_key(conn: Connection, netkeiba_id: str) -> str | None:
    """netkeiba形式のrace_idをJVRTOpenのkey形式（= JV-Data race_id）に変換.

    v_race_external_ids ビューを使用して netkeiba 形式から
    JV-Data の race_id（YYYYMMDDJJRR）を取得する。
    JVRTOpen の key は race_id と同一形式である。

    Args:
        conn: DBコネクション
        netkeiba_id: netkeiba形式のrace_id（例: 202605010211）

    Returns:
        JVRTOpenのkey形式（= race_id、例: 202602010511）、見つからない場合はNone
    """
    result = conn.execute(
        text(
            "SELECT race_id FROM v_race_external_ids "
            "WHERE netkeiba_race_id = :netkeiba_id"
        ),
        {"netkeiba_id": netkeiba_id},
    )
    row = result.fetchone()
    return row[0] if row else None


def get_today_courses(conn: Connection, target_date: date) -> list[str]:
    """当日の開催場コードを取得する.

    1. まず races テーブルから取得を試みる（高速）
    2. データがなければ空リストを返す（フォールバック未実装）
    """
    result = conn.execute(
        text("""
            SELECT DISTINCT course_cd FROM races
            WHERE race_date = :race_date AND course_cd IS NOT NULL
        """),
        {"race_date": target_date},
    )
    return [row[0] for row in result.fetchall()]


def get_races_for_date(conn: Connection, target_date: date) -> list[dict]:
    """当日のレース一覧を取得する.

    Returns:
        レース情報のリスト（race_id, course_cd, race_number, start_time_value）
    """
    query = """
        SELECT race_id, course_cd, race_number, start_time_value, race_date
        FROM races
        WHERE race_date = :race_date
        ORDER BY start_time_value, race_number
    """

    result = conn.execute(text(query), {"race_date": target_date})
    return [
        {
            "race_id": row[0],
            "course_cd": row[1],
            "race_number": row[2],
            "start_time": row[3],
            "race_date": row[4],
        }
        for row in result.fetchall()
    ]


def should_fetch(
    start_time: datetime | datetime_time | None, now: datetime
) -> str | None:
    """取得すべきタイミングか判定.

    Args:
        start_time: レースの発走時刻（datetime / time / None を許容）
        now: 現在時刻

    Returns:
        "first": 1回目（発走60分前±5分）
        "second": 2回目（発走30分前±5分）
        "result": 確定値（発走後35〜45分）
        None: 対象外
    """
    if start_time is None:
        return None

    # start_time が time型の場合は datetime に変換
    if isinstance(start_time, datetime):
        if start_time.tzinfo is None:
            start_time = start_time.replace(tzinfo=_JST)
    else:
        start_time = datetime.combine(now.date(), start_time, tzinfo=_JST)

    diff = (start_time - now).total_seconds() / 60

    if 55 <= diff < 65:
        return "first"
    if 25 <= diff < 35:
        return "second"
    if -45 <= diff < -35:
        return "result"
    return None


def fetch_realtime_data(
    api: JRAVanAPI, dataspec: str, key: str
) -> tuple[int, list[str]]:
    """リアルタイムデータを取得する.

    Args:
        api: JRAVanAPIインスタンス
        dataspec: データ種別ID
        key: 要求キー（YYYYMMDDJJRR または YYYYMMDD）

    Returns:
        (return_code, records): 戻り値とレコード（JVRead 由来の str）のリスト
    """
    records: list[str] = []

    return_code = api.jv_rt_open(dataspec, key)
    if return_code < 0:
        if return_code == -1:
            # 該当データなし（発売前・成績未確定など）— 想定内
            logger.debug("JVRTOpen: 該当データなし: dataspec=%s, key=%s", dataspec, key)
        else:
            logger.warning(
                "JVRTOpen失敗: dataspec=%s, key=%s, code=%d",
                dataspec,
                key,
                return_code,
            )
        return return_code, records

    try:
        while True:
            ret, data, _filename = api.jv_read(JV_READ_BUFFER_SIZE)
            if ret == 0:
                # EOF
                break
            elif ret == -1:
                # ファイル切り替わり
                continue
            elif ret == -3:
                # ダウンロード中
                time.sleep(0.5)
                continue
            elif ret < 0:
                logger.warning("JVRead失敗: code=%d", ret)
                break
            else:
                if data:
                    records.append(data)
    finally:
        api.jv_close()

    return return_code, records


def _fetch_and_save_timeseries_odds(
    conn: Connection,
    api: JRAVanAPI,
    race: dict[str, Any],
) -> int:
    """0B41（時系列オッズ）を取得し odds_win_history に保存する.

    0B31 と異なり、0B41 は完全な中間オッズ履歴（150+ 件の O1 レコード）を
    一括で返す。odds テーブルや race_entries への反映は行わない（専用パス）。

    Args:
        conn: DB コネクション
        api: JRAVanAPI インスタンス
        race: レース情報（race_id, course_cd, race_number, race_date）

    Returns:
        保存した行数
    """
    from jvstable.loaders.odds import upsert_odds_win_history_batch

    race_date = race["race_date"]
    course_cd = race["course_cd"]
    race_number: int = race["race_number"]

    jvlink_key = f"{race_date.strftime('%Y%m%d')}{course_cd}{race_number:02d}"

    # 0B41 から全 O1 レコードを取得
    for attempt in range(RETRY_COUNT):
        try:
            return_code, records = fetch_realtime_data(
                api, DATASPEC_TIMESERIES_ODDS, jvlink_key
            )
            if return_code >= 0:
                break
            if return_code == -1:
                logger.info("  0B41: 該当データなし（race=%s）", race["race_id"])
                return 0
            logger.warning(
                "  0B41: 取得失敗 (code=%d, attempt=%d/%d)",
                return_code,
                attempt + 1,
                RETRY_COUNT,
            )
            if attempt < RETRY_COUNT - 1:
                time.sleep(RETRY_WAIT_SEC)
        except Exception as e:
            logger.exception("  0B41: 例外発生: %s", e)
            if attempt < RETRY_COUNT - 1:
                time.sleep(RETRY_WAIT_SEC)
    else:
        logger.warning("  0B41: 全リトライ失敗（race=%s）", race["race_id"])
        return 0

    if not records:
        return 0

    # O1 レコードをパースし、単勝 win 行のみ抽出
    win_history_rows: list[dict[str, Any]] = []
    for record in records:
        try:
            parsed = parse_record(record)
            if parsed is None:
                continue
            if parsed.get("record_spec") != "O1":
                continue

            data_kbn = parsed.get("data_kbn")
            for row in parsed.get("rows", []):
                if (
                    row.get("odds_type") == "win"
                    and row.get("odds_value") is not None
                    and row.get("announcement_time")
                ):
                    row["data_kbn"] = data_kbn
                    win_history_rows.append(row)
        except Exception as e:
            logger.warning("0B41 レコードのパースに失敗: %s", e)
            continue

    if not win_history_rows:
        logger.info("  0B41: 単勝 win 行なし（race=%s）", race["race_id"])
        return 0

    # odds_win_history に一括 UPSERT
    try:
        with conn.begin_nested():
            upsert_odds_win_history_batch(
                engine=None,
                rows=win_history_rows,
                race_exists_cb=_race_exists_cb,
                conn=conn,
            )
        logger.info(
            "  0B41 時系列オッズ: %d 行保存（race=%s）",
            len(win_history_rows),
            race["race_id"],
        )
    except Exception as e:
        logger.warning("0B41 オッズ履歴保存に失敗: race=%s, %s", race["race_id"], e)
        return 0

    return len(win_history_rows)


def process_race_realtime(
    conn: Connection,
    api: JRAVanAPI,
    race: dict,
    fetch_type: str,
    *,
    fetch_all: bool = False,
) -> bool:
    """1レースのリアルタイムデータを取得・処理する.

    Args:
        conn: DBコネクション
        api: JRAVanAPIインスタンス
        race: レース情報
        fetch_type: "first", "second", または "result"
        fetch_all: Trueの場合、取得可能な全 dataspec + 時系列オッズを取得する
                   （once / オンデマンドモード用）

    Returns:
        成功した場合True
    """
    race_id = race["race_id"]
    race_date = race["race_date"]
    course_cd = race["course_cd"]
    race_number = race["race_number"]

    # JVRTOpen用のキーを生成
    jvlink_key = f"{race_date.strftime('%Y%m%d')}{course_cd}{race_number:02d}"

    # fetch_type に応じて取得する dataspec を決定
    if fetch_all:
        # once / オンデマンド: 取得可能な全 dataspec を取得
        dataspecs = DATASPECS_RACE_UNIT.copy()
        if DATASPEC_BODY_WEIGHT not in dataspecs:
            dataspecs.append(DATASPEC_BODY_WEIGHT)
    elif fetch_type == "result":
        # 確定値: レース情報（着順・タイム・払戻）+ 確定オッズ・票数 + 馬体重
        dataspecs = ["0B15", "0B31", "0B20", DATASPEC_BODY_WEIGHT]
    else:
        dataspecs = DATASPECS_RACE_UNIT.copy()
        if fetch_type == "second":
            dataspecs.append(DATASPEC_BODY_WEIGHT)

    logger.info(
        "レース取得開始: %s (%s %dR) fetch_type=%s",
        race_id,
        course_cd,
        race_number,
        fetch_type,
    )

    success = True
    for dataspec in dataspecs:
        for attempt in range(RETRY_COUNT):
            try:
                return_code, records = fetch_realtime_data(api, dataspec, jvlink_key)
                if return_code >= 0:
                    logger.info("  dataspec=%s: %d件取得", dataspec, len(records))
                    if records:
                        counts = save_realtime_records(conn, records, fetch_type)
                        for spec, cnt in counts.items():
                            logger.debug("    %s: %d件保存", spec, cnt)
                    break
                elif return_code == -1:
                    # 該当データなし（発売前など）
                    logger.info("  dataspec=%s: 該当データなし", dataspec)
                    break
                else:
                    logger.warning(
                        "  dataspec=%s: 取得失敗 (code=%d, attempt=%d/%d)",
                        dataspec,
                        return_code,
                        attempt + 1,
                        RETRY_COUNT,
                    )
                    if attempt < RETRY_COUNT - 1:
                        time.sleep(RETRY_WAIT_SEC)
            except Exception as e:
                logger.exception("  dataspec=%s: 例外発生: %s", dataspec, e)
                if attempt < RETRY_COUNT - 1:
                    time.sleep(RETRY_WAIT_SEC)
        else:
            # 全リトライ失敗
            success = False

    if fetch_type == "first" and success:
        # first（発走60分前）時点でも、O1 履歴から算出可能な特徴量（例: t5）を即時反映する。
        _detect_and_save_anomalies_v2(conn, race_id)

    # second フェーズ、または fetch_all の場合は 0B41（時系列オッズ）を
    # 専用パスで取得し、拡張異常検知（8特徴量）を実行する。
    # T6（発走30分前）が最も遅い時点であり、second フェーズ（発走25〜35分前）
    # の時点でデータが揃っているため、レース前に算出を完了する。
    # 0B41 が取得できなかった場合は、0B31 由来の2点比較（簡易検知）にフォールバックする。
    if fetch_type == "second" or fetch_all:
        ts_count = _fetch_and_save_timeseries_odds(conn, api, race)
        if ts_count > 0:
            _detect_and_save_anomalies_v2(conn, race_id)
        else:
            _detect_and_save_anomalies(conn, race_id)

    return success


def parse_poll_end_time(value: str | None) -> datetime_time:
    """ポーリング終了時刻（HH:MM・ローカル/JST 想定）をパースする."""
    if value is None:
        return POLL_END_TIME_DEFAULT
    try:
        parsed = datetime.strptime(value.strip(), "%H:%M")
    except ValueError as exc:
        raise ValueError(
            f"poll-end-time の形式が正しくない: {value!r}（HH:MM を指定すること）"
        ) from exc
    return parsed.time()


def _poll_end_cutoff(now: datetime, poll_end: datetime_time) -> datetime:
    """対象日の poll_end 時刻（JST aware）を返す."""
    return datetime.combine(now.date(), poll_end, tzinfo=now.tzinfo)


def is_at_or_past_poll_end(now: datetime, poll_end: datetime_time) -> bool:
    """壁時計が poll_end 以降かどうかを判定する."""
    return now >= _poll_end_cutoff(now, poll_end)


def should_stop_polling_before_sleep(now: datetime, poll_end: datetime_time) -> bool:
    """次の sleep 前にポーリングを止めるべきか（5 分待機で 17:00 以降に跨がない）."""
    cutoff = _poll_end_cutoff(now, poll_end)
    if now >= cutoff:
        return True
    return now + timedelta(minutes=POLL_INTERVAL_MIN) >= cutoff


def run_polling_loop(
    engine: Engine,
    api: JRAVanAPI,
    target_date: date,
    *,
    poll_end_time: datetime_time | None = None,
) -> None:
    """ポーリングループを実行する.

    Args:
        engine: DBエンジン
        api: JRAVanAPIインスタンス
        target_date: 対象日
        poll_end_time: 壁時計の終了時刻（JST）。省略時は 16:45。
    """
    poll_end = poll_end_time or POLL_END_TIME_DEFAULT
    logger.info(
        "ポーリング終了時刻: %s JST（待機前チェックあり）",
        poll_end.strftime("%H:%M"),
    )
    # レース一覧を取得（短命コネクション）
    with engine.connect() as conn:
        all_races = get_races_for_date(conn, target_date)

    if not all_races:
        logger.warning("対象レースが見つかりません: date=%s", target_date)
        return

    logger.info("対象レース数: %d", len(all_races))

    # 取得済みフラグ
    fetched_first: set[str] = set()
    fetched_second: set[str] = set()
    fetched_result: set[str] = set()

    while True:
        now = datetime.now(_JST)
        if is_at_or_past_poll_end(now, poll_end):
            logger.info(
                "ポーリング終了時刻（%s JST）に達したため終了",
                poll_end.strftime("%H:%M"),
            )
            break

        logger.info("ポーリング開始: %s", now.strftime("%Y-%m-%d %H:%M:%S"))

        # イテレーションごとにコネクションを取得（長時間保持を避ける）
        try:
            with engine.connect() as conn:
                # 開催情報を取得（0B14）
                kaisai_key = target_date.strftime("%Y%m%d")
                return_code, records = fetch_realtime_data(
                    api, DATASPEC_KAISAI, kaisai_key
                )
                if return_code >= 0:
                    logger.info("開催情報取得: %d件", len(records))
                    if records:
                        counts = save_realtime_records(conn, records, "second")
                        for spec, cnt in counts.items():
                            logger.debug("  %s: %d件保存", spec, cnt)
                        conn.commit()  # 開催情報をコミット

                # 各レースを判定・取得
                for race in all_races:
                    race_id = race["race_id"]
                    start_time = race["start_time"]

                    if start_time is None:
                        continue

                    # datetime型に変換（JST aware にする）
                    if not isinstance(start_time, datetime):
                        start_time = datetime.combine(
                            target_date, start_time, tzinfo=_JST
                        )
                    elif start_time.tzinfo is None:
                        start_time = start_time.replace(tzinfo=_JST)

                    fetch_type = should_fetch(start_time, now)

                    if fetch_type == "first" and race_id not in fetched_first:
                        if process_race_realtime(conn, api, race, "first"):
                            fetched_first.add(race_id)
                            conn.commit()  # レースごとにコミット
                    elif fetch_type == "second" and race_id not in fetched_second:
                        # second フェーズ: オッズ・馬体重取得 + 0B41 時系列取得
                        # + 拡張異常検知（8特徴量）は process_race_realtime 内で実行
                        if process_race_realtime(conn, api, race, "second"):
                            fetched_second.add(race_id)
                            # pre_race スナップショットを保存
                            _save_snapshot(conn, race_id, "pre_race")
                            conn.commit()  # レースごとにコミット
                    elif fetch_type == "result" and race_id not in fetched_result:
                        if process_race_realtime(conn, api, race, "result"):
                            if _is_result_reflected(conn, race_id):
                                fetched_result.add(race_id)
                                conn.commit()  # レースごとにコミット
                            else:
                                logger.info(
                                    "result反映待ちのため再試行対象に維持: race_id=%s",
                                    race_id,
                                )

                conn.commit()
        except SQLAlchemyError:
            logger.warning(
                "DB 接続エラーが発生しました。次のポーリングで再試行します。",
                exc_info=True,
            )

        # 全レース確定値取得完了チェック
        if len(fetched_result) >= len(all_races):
            logger.info("全レースの確定値取得完了")
            break

        # 最終レースの発走時刻から60分経過で打ち切り
        last_race = all_races[-1]
        last_start = last_race["start_time"]
        if last_start:
            if not isinstance(last_start, datetime):
                last_start = datetime.combine(target_date, last_start, tzinfo=_JST)
            elif last_start.tzinfo is None:
                last_start = last_start.replace(tzinfo=_JST)
            else:
                last_start = last_start.astimezone(_JST)
            if now > last_start + timedelta(minutes=60):
                logger.info("最終レース発走後60分経過、終了")
                break

        # 次のポーリングまで待機（5 分 sleep で 17:00 以降に跨る場合は待たず終了）
        if should_stop_polling_before_sleep(now, poll_end):
            logger.info(
                "ポーリング終了時刻（%s JST）前のため待機せず終了",
                poll_end.strftime("%H:%M"),
            )
            break

        wait_sec = POLL_INTERVAL_MIN * 60
        logger.info("次のポーリングまで %d 分待機", POLL_INTERVAL_MIN)
        time.sleep(wait_sec)


def realtime(
    target_date: str | None = None,
    race_id: str | None = None,
    log_file: str | None = None,
    *,
    once: bool = False,
    poll_end_time: str | None = None,
) -> None:
    """リアルタイム速報データを取得する.

    Args:
        target_date: 取得対象日（YYYY-MM-DD形式。省略時は当日）
        race_id: レースID（YYYYMMDDJJRR形式、カンマ区切りで複数指定可）
        log_file: ログ出力先ファイルパス
        once: Trueの場合、1回実行して終了
        poll_end_time: ポーリング終了時刻（HH:MM、JST）。省略時は 16:45。--once 時は無視
    """
    add_log_file_handler(log_file)

    # 日付のパース
    if target_date is None:
        dt = date.today()
    else:
        try:
            dt = datetime.strptime(target_date, "%Y-%m-%d").date()
        except ValueError as e:
            logger.error("日付の形式が正しくありません: %s", e)
            return

    parsed_poll_end: datetime_time | None = None
    if not once and race_id is None:
        try:
            parsed_poll_end = parse_poll_end_time(poll_end_time)
        except ValueError as e:
            logger.error("%s", e)
            return

    logger.info(
        "realtime コマンド開始: date=%s, once=%s, poll_end=%s",
        dt,
        once,
        parsed_poll_end.strftime("%H:%M") if parsed_poll_end else "-",
    )

    # JV-Link API 初期化
    try:
        api = JRAVanAPI(app_id="JVSTABLE")
    except RuntimeError as e:
        logger.error("JV-Link初期化失敗: %s", e)
        return

    engine = create_engine_from_env()
    _check_db_connection(engine)

    try:
        if race_id:
            # オンデマンド: 特定レースを取得
            race_ids = [r.strip() for r in race_id.split(",")]
            with engine.connect() as conn:
                # 開催情報を取得（0B14: 天候・馬場・騎手変更等）
                kaisai_key = dt.strftime("%Y%m%d")
                return_code, records = fetch_realtime_data(
                    api, DATASPEC_KAISAI, kaisai_key
                )
                if return_code >= 0:
                    logger.info("開催情報取得: %d件", len(records))
                    if records:
                        counts = save_realtime_records(conn, records, "second")
                        for spec, cnt in counts.items():
                            logger.debug("  %s: %d件保存", spec, cnt)
                        conn.commit()
                else:
                    logger.info("開催情報: 該当データなし")

                for rid in race_ids:
                    # races テーブルから直接検索（race_id は YYYYMMDDJJRR 形式）
                    result = conn.execute(
                        text("SELECT * FROM races WHERE race_id = :race_id"),
                        {"race_id": rid},
                    )
                    row = result.fetchone()
                    if row is None:
                        logger.warning("レースが見つかりません: %s", rid)
                        continue

                    race = {
                        "race_id": rid,
                        "course_cd": row.course_cd,
                        "race_number": row.race_number,
                        "start_time": row.start_time_value,
                        "race_date": row.race_date,
                    }

                    process_race_realtime(conn, api, race, "second", fetch_all=True)
                conn.commit()

        elif once:
            # 1回実行モード
            with engine.connect() as conn:
                # 開催情報を取得（0B14: 天候・馬場・騎手変更等）
                kaisai_key = dt.strftime("%Y%m%d")
                return_code, records = fetch_realtime_data(
                    api, DATASPEC_KAISAI, kaisai_key
                )
                if return_code >= 0:
                    logger.info("開催情報取得: %d件", len(records))
                    if records:
                        counts = save_realtime_records(conn, records, "second")
                        for spec, cnt in counts.items():
                            logger.debug("  %s: %d件保存", spec, cnt)
                        conn.commit()
                else:
                    logger.info("開催情報: 該当データなし")

                # レース単位の取得
                all_races = get_races_for_date(conn, dt)
                if not all_races:
                    logger.warning(
                        "当日のレースが見つかりません（race_date=%s）。"
                        "蓄積系データ（load-data）が未実行の可能性がある",
                        dt,
                    )

                for race in all_races:
                    process_race_realtime(conn, api, race, "second", fetch_all=True)
                conn.commit()

        else:
            # ポーリングモード
            run_polling_loop(
                engine,
                api,
                dt,
                poll_end_time=parsed_poll_end,
            )

    except DatabaseConnectionError as e:
        logger.error("%s", e)
        raise SystemExit(1) from e
    except Exception:
        logger.exception("realtime コマンドで未処理の例外が発生したため終了する")
        raise
    finally:
        logger.info("realtime コマンド終了")
