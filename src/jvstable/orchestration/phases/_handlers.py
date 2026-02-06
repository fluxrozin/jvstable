"""レコード種別ごとのハンドラ関数.

ETL 処理の _read_and_save_data から各レコード種別の処理ロジックを抽出したもの。
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from jvstable.loaders import _common as loaders_common
from jvstable.loaders import masters as loaders_masters
from jvstable.loaders import races as loaders_races
from jvstable.loaders import speed_report as loaders_speed_report
from jvstable.loaders.courses import upsert_course
from jvstable.orchestration.phases._context import PhaseContext

logger = logging.getLogger(__name__)

JST = timezone(timedelta(hours=9), "JST")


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


def handle_breeding_record(
    ctx: PhaseContext,
    record_spec: str,
    parsed: Dict[str, Any],
) -> bool:
    """繁殖馬マスタ（HN）を breeding_horses に投入する.

    phase=pedigree かつ record_spec=HN のときのみ処理する。
    バッファに追加し、一定件数ごとに一括 UPSERT する。
    """
    if record_spec != "HN" or ctx.phase != "pedigree":
        return False
    t_db_start = time.monotonic()
    ctx.ensure_breeding_buffer().add(parsed)
    ctx.add_db_elapsed(time.monotonic() - t_db_start)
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
                if ctx._out_of_range_skip_log_count < 3:
                    buf_data = rbuf.buffered_race_data
                    if buf_data:
                        race_ctx = loaders_races.build_race_context(buf_data)
                        if race_ctx:
                            rid, rdate, *_ = race_ctx
                            logger.debug(
                                "対象期間外のレースをスキップ: race_id=%s, レース日=%s（指定: %s ～ %s）",
                                rid,
                                rdate,
                                ctx.start_date,
                                ctx.end_date,
                            )
                    ctx._out_of_range_skip_log_count += 1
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
                    if ctx._out_of_range_skip_log_count < 3:
                        buf_data = rbuf.buffered_race_data
                        if buf_data:
                            race_ctx = loaders_races.build_race_context(buf_data)
                            if race_ctx:
                                rid, rdate, *_ = race_ctx
                                logger.debug(
                                    "対象期間外のレースをスキップ: race_id=%s, レース日=%s（指定: %s ～ %s）",
                                    rid,
                                    rdate,
                                    ctx.start_date,
                                    ctx.end_date,
                                )
                        ctx._out_of_range_skip_log_count += 1
                    rbuf.clear_buffer()
                rbuf.buffer_race(loaders_races.minimal_race_data_from_se(parsed))
                rbuf.add_entry(parsed)
        else:
            rbuf.buffer_race(loaders_races.minimal_race_data_from_se(parsed))
            rbuf.add_entry(parsed)
        return True

    return False


# ShussoKubun（出走区分）から exception_cd へのマッピング
# 2: 締切除外馬 → '2'（発走除外）
# 5: 再投票除外馬 → '2'（発走除外）
# 6: 馬番なし出走取消馬 → '1'（出走取消）
# 9: 取消馬 → '1'（出走取消）
_SHUSSO_TO_EXCEPTION: Dict[str, str] = {
    "2": "2",
    "5": "2",
    "6": "1",
    "9": "1",
}


def handle_jg_record(
    ctx: PhaseContext,
    record_spec: str,
    parsed: Dict[str, Any],
) -> bool:
    """競走馬除外情報（JG）を処理する.

    JGレコードは出馬確定時に配信され、除外馬の情報を含む。
    ShussoKubun（出走区分）が除外を示す値（2, 5, 6, 9）の場合、
    race_entries の exception_cd と is_cancelled を更新する。

    Args:
        ctx: フェーズコンテキスト
        record_spec: レコード種別（JG）
        parsed: パース済みレコード

    Returns:
        処理した場合 True、スキップした場合 False
    """
    if record_spec != "JG":
        return False

    race_id = parsed.get("race_id")
    horse_cd = parsed.get("horse_cd")
    entry_status = parsed.get("entry_status")  # ShussoKubun

    if not race_id or not horse_cd:
        return False

    # entry_status が None または文字列でない場合はスキップ
    if not isinstance(entry_status, str):
        ctx.increment_record_count("JG")
        return True

    # 除外を示す値でない場合はスキップ
    exception_cd = _SHUSSO_TO_EXCEPTION.get(entry_status)
    if not exception_cd:
        ctx.increment_record_count("JG")
        return True

    # race_entries を更新
    from sqlalchemy import text

    t_db_start = time.monotonic()
    try:
        with ctx.engine.begin() as conn:
            conn.execute(
                text("""
                    UPDATE race_entries
                    SET exception_cd = :exception_cd,
                        is_cancelled = TRUE,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE race_id = :race_id AND horse_cd = :horse_cd
                """),
                {
                    "race_id": race_id,
                    "horse_cd": horse_cd,
                    "exception_cd": exception_cd,
                },
            )
    except Exception as e:
        logger.warning(
            "JG: 除外情報の更新に失敗 race_id=%s, horse_cd=%s: %s", race_id, horse_cd, e
        )

    ctx.add_db_elapsed(time.monotonic() - t_db_start)
    ctx.increment_record_count("JG")
    return True


def handle_training_record(
    ctx: PhaseContext,
    record_spec: str,
    parsed: Dict[str, Any],
) -> bool:
    """調教レコード（HC/WC）を処理する.

    注意: HC/WC（調教データ）はデータ量が莫大なため、現状ではロードをスキップしている。

    Args:
        ctx: フェーズコンテキスト
        record_spec: レコード種別（HC/WC）
        parsed: パース済みレコード

    Returns:
        処理した場合 True、スキップした場合 False
    """
    if record_spec not in ("HC", "WC"):
        return False

    # HC/WC（調教データ）はデータ量が莫大なため、現状ではロードをスキップ
    logger.debug(
        "調教データ %s はデータ量が莫大なため、ロードをスキップします", record_spec
    )
    return False

    # 以下は将来の実装用にコメントアウト
    # if ctx.phase == "races":
    #     training_buf = ctx.ensure_training_buffer()
    #     t_db_start = time.monotonic()
    #     training_buf.add(parsed)
    #     ctx.add_db_elapsed(time.monotonic() - t_db_start)
    #
    # ctx.increment_record_count(record_spec)
    # return True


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

    # 蓄積系: phase=races または phase=mining（MING ストリーム）。速報系: option=2 で RACE を開いたストリームに DM/TM が含まれるため phase=odds でも処理する。
    if ctx.phase not in ("races", "mining") and not (
        ctx.phase == "odds" and ctx.option == 2
    ):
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


def handle_speed_report_record(
    ctx: PhaseContext,
    record_spec: str,
    parsed: Dict[str, Any],
) -> bool:
    """速報レコード（WH/WE/AV/JC/TC/CC）を races / race_entries に反映する.

    option=2 で RACE ストリームを読んでいる場合にのみ呼ばれる。
    """
    if record_spec not in ("WH", "WE", "AV", "JC", "TC", "CC"):
        return False

    t_db_start = time.monotonic()
    with ctx.engine.begin() as conn:
        if record_spec == "WH":
            rows = parsed.get("rows") or []
            loaders_speed_report.apply_wh_body_weight(conn, rows)
        elif record_spec == "WE":
            loaders_speed_report.apply_we_weather(conn, parsed)
        elif record_spec == "AV":
            loaders_speed_report.apply_av_exception(conn, parsed)
        elif record_spec == "JC":
            loaders_speed_report.apply_jc_jockey_change(conn, parsed)
        elif record_spec == "TC":
            loaders_speed_report.apply_tc_start_time(conn, parsed)
        elif record_spec == "CC":
            loaders_speed_report.apply_cc_course_change(conn, parsed)
    ctx.add_db_elapsed(time.monotonic() - t_db_start)

    ctx.increment_record_count(record_spec)
    return True


def handle_odds_record(
    ctx: PhaseContext,
    record_spec: str,
    parsed: Dict[str, Any],
) -> bool:
    """オッズレコード（O1〜O4, HR, H1, H6）を処理する.

    Args:
        ctx: フェーズコンテキスト
        record_spec: レコード種別（O1/O2/O3/O4/HR/H1/H6）
        parsed: パース済みレコード

    Returns:
        処理した場合 True、スキップした場合 False
    """
    if record_spec not in ("O1", "O2", "O3", "O4", "HR", "H1", "H6"):
        return False

    odds_buf = ctx.ensure_odds_buffer()

    if record_spec == "O1":
        # O1: 単勝・複勝・枠連の確定値は odds に、単勝の履歴は odds_win_history に投入
        o1_rows = parsed.get("rows") or []
        for row in o1_rows:
            if (
                row.get("odds_type") == "win"
                and row.get("race_date")
                and row.get("announcement_time")
            ):
                odds_buf.add_timeseries(row)
                ctx.odds_win_history_rows_in_file += 1
            odds_buf.add_odds(row)
            ctx.odds_rows_in_file += 1

        ctx.increment_record_count("O1")
        return True

    elif record_spec in ("O2", "O3", "O4"):
        # O2〜O4: 馬連・ワイド・馬単の確定値（事後情報）を odds に保存
        o2o4_rows = parsed.get("rows") or []
        ctx.odds_rows_in_file += len(o2o4_rows)
        for row in o2o4_rows:
            odds_buf.add_odds(row)

        ctx.increment_record_count(record_spec)
        return True

    elif record_spec == "HR":
        # HR: 払戻フル保持 → payouts
        hr_rows = parsed.get("rows") or []
        ctx.payout_rows_in_file += len(hr_rows)
        for row in hr_rows:
            odds_buf.add_payout(row)

        ctx.increment_record_count("HR")
        return True

    elif record_spec == "H1":
        # H1: 票数 → ticket_counts。option=2 のときは ticket_sales_history にも取得時刻で積み上げ
        h1_rows = parsed.get("rows") or []
        ctx.ticket_count_rows_in_file += len(h1_rows)
        for row in h1_rows:
            odds_buf.add_ticket_count(row)
        if ctx.option == 2 and parsed.get("race_id"):
            win_total = sum(
                r.get("ticket_count") or 0
                for r in h1_rows
                if r.get("ticket_type") == "win"
            )
            place_total = sum(
                r.get("ticket_count") or 0
                for r in h1_rows
                if r.get("ticket_type") == "place"
            )
            with ctx.engine.begin() as conn:
                loaders_speed_report.insert_ticket_sales_history(
                    conn,
                    race_id=parsed["race_id"],
                    announcement_time=datetime.now(JST),
                    win_total=win_total,
                    place_total=place_total,
                )
            ctx.ticket_sales_history_rows_in_file += 1

        ctx.increment_record_count("H1")
        return True

    elif record_spec == "H6":
        # H6: 3連単票数 → ticket_counts。option=2 のときは ticket_sales_history にも取得時刻で積み上げ
        h6_rows = parsed.get("rows") or []
        ctx.ticket_count_rows_in_file += len(h6_rows)
        for row in h6_rows:
            odds_buf.add_ticket_count(row)
        if ctx.option == 2 and parsed.get("race_id"):
            trifecta_total = sum(r.get("ticket_count") or 0 for r in h6_rows)
            with ctx.engine.begin() as conn:
                loaders_speed_report.insert_ticket_sales_history(
                    conn,
                    race_id=parsed["race_id"],
                    announcement_time=datetime.now(JST),
                    trifecta_total=trifecta_total,
                )
            ctx.ticket_sales_history_rows_in_file += 1

        ctx.increment_record_count("H6")
        return True

    return False
