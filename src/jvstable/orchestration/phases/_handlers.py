"""レコード種別ごとのハンドラ関数.

ETL 処理の _read_and_save_data から各レコード種別の処理ロジックを抽出したもの。
"""

from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import Any, Dict, Optional

from jvstable.loaders import _common as loaders_common
from jvstable.loaders import masters as loaders_masters
from jvstable.loaders import races as loaders_races
from jvstable.loaders.courses import upsert_course
from jvstable.orchestration.phases._context import PhaseContext

logger = logging.getLogger(__name__)


def _race_in_date_range(
    ctx: PhaseContext,
    race_data: Optional[Dict[str, Any]],
) -> bool:
    """指定期間内のレースなら True.

    start_date/end_date が None または race_data から日付が取れない場合は True（フィルタしない）。
    """
    if ctx.start_date is None or ctx.end_date is None or race_data is None:
        return True
    race_ctx = loaders_races.build_race_context(race_data)
    if race_ctx is None:
        return True
    _, race_date_str, *_ = race_ctx
    try:
        race_date_obj = datetime.strptime(race_date_str, "%Y-%m-%d").date()
        return ctx.start_date <= race_date_obj <= ctx.end_date
    except (ValueError, TypeError):
        return True


def handle_master_record(
    ctx: PhaseContext,
    record_spec: str,
    parsed: Dict[str, Any],
) -> bool:
    """マスタレコード（BR/BN/KS/CH/UM/RC）を処理する.

    Args:
        ctx: フェーズコンテキスト
        record_spec: レコード種別（BR/BN/KS/CH/UM/RC）
        parsed: パース済みレコード

    Returns:
        処理した場合 True、スキップした場合 False
    """
    if record_spec not in ("BR", "BN", "KS", "CH", "UM", "RC"):
        return False

    if ctx.phase == "masters":
        master_buf = ctx.ensure_master_buffer()
        t_db_start = time.monotonic()
        master_buf.add(record_spec, parsed)
        ctx.add_db_elapsed(time.monotonic() - t_db_start)
    else:
        # phase != masters の場合は個別 upsert（通常は使われない）
        if record_spec == "BR":
            loaders_masters.upsert_breeder(ctx.engine, parsed)
        elif record_spec == "BN":
            loaders_masters.upsert_owner(ctx.engine, parsed)
        elif record_spec == "KS":
            loaders_masters.upsert_jockey(ctx.engine, parsed)
        elif record_spec == "CH":
            loaders_masters.upsert_trainer(ctx.engine, parsed)
        elif record_spec == "UM":
            loaders_masters.upsert_horse(ctx.engine, parsed)
        # RC は phase=masters のときのみ処理

    ctx.increment_record_count(record_spec)
    return True


def handle_race_record(
    ctx: PhaseContext,
    record_spec: str,
    parsed: Dict[str, Any],
    data: bytes,
) -> bool:
    """レースレコード（RA/SE）を処理する.

    Args:
        ctx: フェーズコンテキスト
        record_spec: レコード種別（RA/SE）
        parsed: パース済みレコード
        data: 生データ（バイト長チェック用）

    Returns:
        処理した場合 True、スキップした場合 False
    """
    if record_spec not in ("RA", "SE"):
        return False

    if record_spec == "RA":
        # RA バイト長の確認（985 未満だと distance, track_cd 等が null になる）
        if len(data) < 985:
            logger.warning(
                "RA record length %d < 985, extended fields "
                "(distance, track_cd, weather_cd, etc.) will be null",
                len(data),
            )
        else:
            logger.debug("RA record length: %d", len(data))

        # 競馬場フィルタ
        if ctx.courses:
            jyo_cd = parsed.get("race_id", {}).get("jyo_cd", "")
            if jyo_cd not in ctx.courses:
                ctx.ensure_race_buffer().clear_buffer()
                return False

        # 前のレースがあれば race + race_entries をフラッシュ
        rbuf = ctx.ensure_race_buffer()
        if rbuf.has_buffered_race:
            if _race_in_date_range(ctx, rbuf.buffered_race_data):
                se_count = rbuf.buffered_se_count
                rbuf.flush()
                ctx.record_count += 1 + se_count
            else:
                rbuf.clear_buffer()

        rbuf.buffer_race(parsed)
        ctx.increment_record_count("RA", count=0)  # RA はフラッシュ時にカウント
        ctx.record_count_by_spec["RA"] = ctx.record_count_by_spec.get("RA", 0) + 1
        return True

    elif record_spec == "SE":
        se_race_id = loaders_common.race_id_string_from_dict(parsed.get("race_id"))
        if not se_race_id:
            return False

        rbuf = ctx.ensure_race_buffer()
        if rbuf.has_buffered_race:
            buf_race_id = rbuf.current_race_id
            if buf_race_id == se_race_id:
                rbuf.add_entry(parsed)
                ctx.record_count_by_spec["SE"] = (
                    ctx.record_count_by_spec.get("SE", 0) + 1
                )
            else:
                # 指定期間外のレースは保存しない
                if _race_in_date_range(ctx, rbuf.buffered_race_data):
                    se_count = rbuf.buffered_se_count
                    rbuf.flush()
                    ctx.record_count += 1 + se_count
                else:
                    rbuf.clear_buffer()
                rbuf.buffer_race(loaders_races.minimal_race_data_from_se(parsed))
                rbuf.add_entry(parsed)
        else:
            rbuf.buffer_race(loaders_races.minimal_race_data_from_se(parsed))
            rbuf.add_entry(parsed)
        return True

    return False


def handle_training_record(
    ctx: PhaseContext,
    record_spec: str,
    parsed: Dict[str, Any],
) -> bool:
    """調教レコード（HC/WC）を処理する.

    Args:
        ctx: フェーズコンテキスト
        record_spec: レコード種別（HC/WC）
        parsed: パース済みレコード

    Returns:
        処理した場合 True、スキップした場合 False
    """
    if record_spec not in ("HC", "WC"):
        return False

    if ctx.phase == "races":
        training_buf = ctx.ensure_training_buffer()
        t_db_start = time.monotonic()
        training_buf.add(parsed)
        ctx.add_db_elapsed(time.monotonic() - t_db_start)

    ctx.increment_record_count(record_spec)
    return True


def handle_courses_record(
    ctx: PhaseContext,
    record_spec: str,
    parsed: Dict[str, Any],
) -> bool:
    """コースレコード（CS）を処理する.

    Args:
        ctx: フェーズコンテキスト
        record_spec: レコード種別（CS）
        parsed: パース済みレコード

    Returns:
        処理した場合 True、スキップした場合 False
    """
    if record_spec != "CS":
        return False

    if ctx.phase == "races":
        courses_buf = ctx.ensure_courses_buffer()
        t_db_start = time.monotonic()
        courses_buf.add(parsed)
        ctx.add_db_elapsed(time.monotonic() - t_db_start)
    else:
        upsert_course(ctx.engine, parsed)

    ctx.increment_record_count("CS")
    return True


def handle_mining_record(
    ctx: PhaseContext,
    record_spec: str,
    parsed: Dict[str, Any],
) -> bool:
    """マイニングレコード（DM/TM）を処理する.

    Args:
        ctx: フェーズコンテキスト
        record_spec: レコード種別（DM/TM）
        parsed: パース済みレコード

    Returns:
        処理した場合 True、スキップした場合 False
    """
    if record_spec not in ("DM", "TM"):
        return False

    if ctx.phase not in ("races", "mining"):
        return False

    entries = parsed.get("entries") or []
    if not entries:
        ctx.increment_record_count(record_spec)
        return True

    mining_buf = ctx.ensure_mining_buffer()
    t_db_start = time.monotonic()
    if record_spec == "DM":
        mining_buf.extend_dm(entries)
    else:  # TM
        mining_buf.extend_tm(entries)
    ctx.add_db_elapsed(time.monotonic() - t_db_start)

    ctx.increment_record_count(record_spec)
    return True


def handle_odds_record(
    ctx: PhaseContext,
    record_spec: str,
    parsed: Dict[str, Any],
    flush_odds_batch_fn: Any,
    odds_after_batch_fn: Any,
    get_odds_conn_fn: Any,
    upsert_odds_batch_fn: Any,
    upsert_odds_win_history_batch_fn: Any,
    upsert_payout_batch_fn: Any,
    upsert_ticket_count_batch_fn: Any,
    odds_batch_size: int,
) -> bool:
    """オッズレコード（O1〜O4, HR, H1）を処理する.

    Args:
        ctx: フェーズコンテキスト
        record_spec: レコード種別（O1/O2/O3/O4/HR/H1）
        parsed: パース済みレコード
        flush_odds_batch_fn: バッチフラッシュ関数
        odds_after_batch_fn: バッチ後処理関数
        get_odds_conn_fn: オッズ接続取得関数
        upsert_odds_batch_fn: オッズバッチ upsert 関数
        upsert_odds_win_history_batch_fn: 単勝履歴バッチ upsert 関数
        upsert_payout_batch_fn: 払戻バッチ upsert 関数
        upsert_ticket_count_batch_fn: 票数バッチ upsert 関数
        odds_batch_size: バッチサイズ

    Returns:
        処理した場合 True、スキップした場合 False
    """
    if record_spec not in ("O1", "O2", "O3", "O4", "HR", "H1"):
        return False

    if record_spec == "O1":
        # O1: 単勝・複勝・枠連の確定値は odds に、単勝の履歴は odds_win_history に投入
        o1_rows = parsed.get("rows") or []
        for row in o1_rows:
            if (
                row.get("odds_type") == "win"
                and row.get("race_date")
                and row.get("announcement_time")
            ):
                ctx.odds_timeseries_buffer.append(row)
                ctx.odds_win_history_rows_in_file += 1
            ctx.odds_buffer.append(row)
            ctx.odds_rows_in_file += 1

        if len(ctx.odds_timeseries_buffer) >= odds_batch_size:
            flush_odds_batch_fn(
                ctx.odds_timeseries_buffer,
                upsert_odds_win_history_batch_fn,
            )
            ctx.odds_timeseries_buffer.clear()
            odds_after_batch_fn()

        if len(ctx.odds_buffer) >= odds_batch_size:
            flush_odds_batch_fn(
                ctx.odds_buffer,
                upsert_odds_batch_fn,
            )
            ctx.odds_buffer.clear()
            odds_after_batch_fn()

        ctx.increment_record_count("O1")
        return True

    elif record_spec in ("O2", "O3", "O4"):
        # O2〜O4: 馬連・ワイド・馬単の確定値（事後情報）を odds に保存
        o2o4_rows = parsed.get("rows") or []
        ctx.odds_rows_in_file += len(o2o4_rows)
        for row in o2o4_rows:
            ctx.odds_buffer.append(row)

        if len(ctx.odds_buffer) >= odds_batch_size:
            flush_odds_batch_fn(
                ctx.odds_buffer,
                upsert_odds_batch_fn,
            )
            ctx.odds_buffer.clear()
            odds_after_batch_fn()

        ctx.increment_record_count(record_spec)
        return True

    elif record_spec == "HR":
        # HR: 払戻フル保持 → payouts
        hr_rows = parsed.get("rows") or []
        ctx.payout_rows_in_file += len(hr_rows)
        for row in hr_rows:
            ctx.payout_buffer.append(row)

        if len(ctx.payout_buffer) >= odds_batch_size:
            upsert_payout_batch_fn(
                ctx.engine,
                ctx.payout_buffer,
                ctx.race_exists_cached,
                conn=get_odds_conn_fn(0),
            )
            ctx.payout_buffer.clear()
            odds_after_batch_fn()

        ctx.increment_record_count("HR")
        return True

    elif record_spec == "H1":
        # H1: 票数 → ticket_counts
        h1_rows = parsed.get("rows") or []
        ctx.ticket_count_rows_in_file += len(h1_rows)
        for row in h1_rows:
            ctx.ticket_count_buffer.append(row)

        if len(ctx.ticket_count_buffer) >= odds_batch_size:
            upsert_ticket_count_batch_fn(
                ctx.engine,
                ctx.ticket_count_buffer,
                ctx.race_exists_cached,
                conn=get_odds_conn_fn(0),
            )
            ctx.ticket_count_buffer.clear()
            odds_after_batch_fn()

        ctx.increment_record_count("H1")
        return True

    return False
