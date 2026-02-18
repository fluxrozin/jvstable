"""読み取りループの実装.

data_loader から抽出した読み取りループ処理。
"""

from __future__ import annotations

import gc
import logging
import time
from datetime import date, datetime
from typing import TYPE_CHECKING, Any, Callable, Optional

from jvstable.infra.dump_reader import (
    PipelinedDumpReader,
    _EVENT_FILE_SWITCH,
    _EVENT_RECORD,
)
from jvstable.orchestration.constants import JV_READ_BUFFER_SIZE
from jvstable.orchestration.derived_columns import (
    update_interval_days,
    update_post_pace_position_4c_ratio,
    update_post_speed_figure,
)
from jvstable.orchestration.metrics import (
    format_elapsed,
    log_bottleneck_summary,
    log_phase_completion,
    log_processing_summary,
)
from jvstable.orchestration.phases import PhaseContext
from jvstable.orchestration.progress import (
    clear_progress_run,
    save_progress_run,
)
from jvstable.orchestration.record_router import (
    route_record,
    should_skip_parsed,
    should_skip_raw,
)
from jvstable.parsers import parse_record

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine

    from jvstable.core.models import ReadAndSaveOptions

logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────────
#  ファイル進捗ログ
# ──────────────────────────────────────────────────


def log_file_progress(
    phase: str,
    reading_count: int,
    readcount: int,
    record_count: int,
    elapsed_file: float,
    read_elapsed_file: float,
    phase_started_at: float,
    total_record_count: Optional[int] = None,
    filename: Optional[str] = None,
    is_final: bool = False,
    prev_record_count: Optional[int] = None,
) -> None:
    """ファイル切替時または最終ファイルの進捗ログを出力する.

    Args:
        phase: 処理フェーズ
        reading_count: 処理済みファイル数
        readcount: 予定ファイル数
        record_count: 処理済みレコード数
        elapsed_file: 当該ファイルの処理時間
        read_elapsed_file: レコード読取時間（JSONL デコードまたは JVRead）
        phase_started_at: フェーズ開始時刻
        total_record_count: 全体レコード数（指定時のみ）
        filename: ファイル名（指定時のみ）
        is_final: 最終ファイルかどうか
        prev_record_count: 前回の処理済みレコード数（増分がない場合は進捗ログをスキップ）
    """
    if is_final and elapsed_file < 0.01:
        return

    parse_plus_db_elapsed = max(0.0, elapsed_file - read_elapsed_file)

    if is_final:
        logger.debug(
            "(phase=%s) 最終ファイル: %s, 累計 %s レコード",
            phase,
            format_elapsed(elapsed_file),
            record_count,
        )
        return

    if prev_record_count is not None and record_count == prev_record_count:
        if filename:
            logger.debug(
                "(phase=%s) %s/%s %s (対象レコードなし, %s)",
                phase,
                reading_count,
                readcount,
                filename,
                format_elapsed(elapsed_file),
            )
        return

    logger.debug(
        "(phase=%s) %s/%s %s: %s (読取 %s, パース+DB %s)",
        phase,
        reading_count,
        readcount,
        filename or "?",
        format_elapsed(elapsed_file),
        format_elapsed(read_elapsed_file),
        format_elapsed(parse_plus_db_elapsed),
    )

    elapsed_sec = time.monotonic() - phase_started_at
    rate_per_sec = record_count / elapsed_sec if elapsed_sec > 0 else 0.0
    if total_record_count is not None:
        logger.info(
            "(phase=%s) 進捗: %s/%s ファイル, %s/%s レコード (%.1f 件/秒)",
            phase,
            reading_count,
            readcount,
            record_count,
            total_record_count,
            rate_per_sec,
        )
    else:
        logger.info(
            "(phase=%s) 進捗: %s/%s ファイル, %s レコード処理済み (%.1f 件/秒)",
            phase,
            reading_count,
            readcount,
            record_count,
            rate_per_sec,
        )


# ──────────────────────────────────────────────────
#  レジューム
# ──────────────────────────────────────────────────


def skip_to_resume_point(
    api: Any,
    resume_from_file_index: Optional[int],
) -> int:
    """レジューム位置までスキップする.

    Args:
        api: JV-Link API インスタンス
        resume_from_file_index: 再開ファイル番号（1-based）。None または 1 以下の場合はスキップしない。

    Returns:
        スキップ完了後のファイル数（0-based）。スキップしなかった場合は 0。
    """
    if resume_from_file_index is None or resume_from_file_index <= 1:
        return 0

    reading_count = 0
    while reading_count < resume_from_file_index - 1:
        rec = api.jv_read(JV_READ_BUFFER_SIZE)
        ret_skip, _, _ = rec
        if ret_skip == -1:
            reading_count += 1
        elif ret_skip == -3:
            time.sleep(0.5)
        elif ret_skip == 0:
            logger.warning(
                "レジューム: EOF に達したためスキップを打ち切り(%s ファイルまで)",
                reading_count,
            )
            break

    logger.info(
        "レジューム: ファイル %s までスキップ済み。ここから処理を開始します。",
        reading_count + 1,
    )
    return reading_count


# ──────────────────────────────────────────────────
#  ユーティリティ
# ──────────────────────────────────────────────────


def _extract_head(data: Any) -> str:
    """生データの先頭2バイトを文字列として取得する."""
    if len(data) < 2:
        return ""
    if isinstance(data, str):
        return data[:2]
    return data[:2].decode("shift_jis", errors="replace")


def _log_empty_stream_diagnostics(
    phase: str,
    start_date: Optional[date],
    end_date: Optional[date],
    raw_records_from_stream: int,
    record_count: int,
    raw_record_count_by_spec: dict[str, int],
    raw_record_count_by_head: dict[str, int],
) -> None:
    """ストリームが空または対象レコード0件のときの診断ログを出力する."""
    if phase not in ("races", "odds"):
        return
    if start_date is None or end_date is None:
        return

    if raw_records_from_stream == 0:
        logger.warning(
            "ストリームからレコードが1件も返っていません(JV-Link が空のファイルを返した可能性)。"
            "指定期間: %s ～ %s",
            start_date,
            end_date,
        )
    elif record_count == 0:
        spec_summary = dict(sorted(raw_record_count_by_spec.items()))
        if spec_summary:
            detail = "ストリーム内のレコード種別: %s" % (spec_summary,)
        else:
            detail = "ストリーム内の先頭2バイト別(パース未実施/失敗): %s" % (
                dict(sorted(raw_record_count_by_head.items())),
            )
        logger.warning(
            "ストリームから %s 件のレコードを受信しましたが、対象期間(%s ～ %s)に含まれるレースが0件でした。"
            "レース日が指定範囲外か、レコード種別が対象外の可能性があります。%s",
            raw_records_from_stream,
            start_date,
            end_date,
            detail,
        )


# ──────────────────────────────────────────────────
#  メインループ
# ──────────────────────────────────────────────────


def run_read_loop(
    engine: "Engine",
    api: Any,
    options: "ReadAndSaveOptions",
    race_exists_cached: Callable[[Any, str], bool],
    post_eof_callback: Optional[Callable[[], None]] = None,
) -> None:
    """読み取りループを実行する.

    Args:
        engine: データベースエンジン
        api: JV-Link API インスタンス
        options: 読み込み・保存オプション
        race_exists_cached: レース存在チェック関数
        post_eof_callback: EOF 処理後に呼び出すコールバック（キャッシュクリア等）
    """
    # options から展開
    readcount = options.readcount
    courses = options.courses
    phase = options.phase
    option = getattr(options, "option", None)
    masters_format = options.masters_format
    current_dataspec = options.current_dataspec
    record_iter = options.record_iter
    total_record_count = options.total_record_count
    start_date = options.start_date
    end_date = options.end_date
    resume_from_file_index = options.resume_from_file_index
    progress_key = options.progress_key
    progress_run_info = options.progress_run_info
    progress_file_index_key = options.progress_file_index_key

    phase_started_at = time.monotonic()
    last_file_at = phase_started_at
    read_elapsed_file = 0.0
    read_total_phase = 0.0
    dataspec_label = current_dataspec or "(不明)"
    logger.info(
        "読み込み・処理開始: データ種別=%s, phase=%s, 予定ファイル数=%s",
        dataspec_label,
        phase,
        readcount,
    )
    current_read_filename: Optional[str] = None
    last_logged_read_filename: Optional[str] = None

    # PhaseContext でバッファと状態を管理
    ctx = PhaseContext(
        engine=engine,
        phase=phase,
        start_date=start_date,
        end_date=end_date,
        courses=courses,
        current_dataspec=current_dataspec,
        masters_format=masters_format,
        option=option,
    )
    ctx.race_exists_cached = race_exists_cached

    # レジューム処理
    if record_iter is None:
        reading_count = skip_to_resume_point(api, resume_from_file_index)
    else:
        reading_count = 0

    # 診断用カウンタ
    raw_records_from_stream = 0
    raw_record_count_by_spec: dict[str, int] = {}
    raw_record_count_by_head: dict[str, int] = {}
    prev_record_count_for_log = 0

    # パイプラインモード判定
    is_pipelined = isinstance(record_iter, PipelinedDumpReader)

    while True:
        try:
            # ── レコード取得 ──
            if is_pipelined:
                # パイプラインモード: パース済みレコードをキューから取得
                t_before_get = time.monotonic()
                try:
                    pitem = next(record_iter)  # type: ignore[arg-type]
                except StopIteration:
                    # EOF: プロデューサが完了
                    read_elapsed_file += time.monotonic() - t_before_get
                    return_code = 0
                    filename = None
                else:
                    read_elapsed_file += time.monotonic() - t_before_get
                    event = pitem[0]
                    if event == _EVENT_RECORD:
                        _, record_spec, parsed, data, filename = pitem
                        current_read_filename = filename
                        raw_records_from_stream += 1
                        raw_record_count_by_spec[record_spec] = (
                            raw_record_count_by_spec.get(record_spec, 0) + 1
                        )
                        route_record(ctx, record_spec, parsed, raw_data=data)
                        if raw_records_from_stream % 5000 == 0:
                            gc.collect()
                        continue
                    elif event == _EVENT_FILE_SWITCH:
                        return_code = -1
                        filename = pitem[4]
                        current_read_filename = filename
                    else:
                        return_code = 0
                        filename = None
            elif record_iter is not None:
                t_before_get = time.monotonic()
                rec = next(record_iter, (0, None, None))
                read_elapsed_file += time.monotonic() - t_before_get
                return_code, data, filename = rec
                del rec
                current_read_filename = filename
            else:
                _log_filename = current_read_filename or "(初回)"
                if _log_filename != last_logged_read_filename:
                    logger.info("JV-Link読取開始: %s", _log_filename)
                    last_logged_read_filename = _log_filename
                    for _h in logger.handlers:
                        _h.flush()
                t_before_get = time.monotonic()
                rec = api.jv_read(JV_READ_BUFFER_SIZE)
                read_elapsed_file += time.monotonic() - t_before_get
                return_code, data, filename = rec
                del rec
                current_read_filename = filename

            # ── 正常レコード（非パイプラインのみ） ──
            if return_code > 0:
                if data:
                    raw_records_from_stream += 1
                    head = _extract_head(data)
                    if head:
                        raw_record_count_by_head[head] = (
                            raw_record_count_by_head.get(head, 0) + 1
                        )
                        # パース前スキップ（JVSkip でファイル単位スキップ）
                        if should_skip_raw(head, phase, current_dataspec):
                            if record_iter is None:
                                api.jv_skip()
                                reading_count += 1
                                logger.debug(
                                    "JVSkip: レコード種別 %s をファイル単位でスキップ（%s/%s）",
                                    head,
                                    reading_count,
                                    readcount,
                                )
                            continue

                    # パース
                    t_parse_start = time.monotonic()
                    parsed = parse_record(
                        data,
                        masters_format=masters_format if phase == "masters" else None,
                    )
                    t_parse_end = time.monotonic()
                    if not parsed:
                        continue

                    record_spec = parsed.get("record_spec", "")
                    raw_record_count_by_spec[record_spec] = (
                        raw_record_count_by_spec.get(record_spec, 0) + 1
                    )
                    ctx.add_parse_elapsed(t_parse_end - t_parse_start)

                    # パース後スキップ（record_iter 使用時のフォールバック）
                    if should_skip_parsed(record_spec, phase, current_dataspec):
                        continue

                    # ハンドラにディスパッチ
                    route_record(ctx, record_spec, parsed, raw_data=data)
                    del parsed
                del data

                if raw_records_from_stream % 5000 == 0:
                    gc.collect()

            # ── ファイル切替 ──
            elif return_code == -1:
                if phase == "odds" and (
                    ctx.odds_rows_in_file > 0
                    or ctx.odds_win_history_rows_in_file > 0
                    or ctx.payout_rows_in_file > 0
                ):
                    logger.debug(
                        "  1ファイル内 投入行数: odds=%s, odds_win_history=%s, payouts=%s",
                        ctx.odds_rows_in_file,
                        ctx.odds_win_history_rows_in_file,
                        ctx.payout_rows_in_file,
                    )
                ctx.reset_file_counters()
                reading_count += 1
                if progress_key and progress_run_info is not None:
                    file_index_key = progress_file_index_key or "last_file_index"
                    save_progress_run(
                        progress_key,
                        {
                            **progress_run_info,
                            file_index_key: reading_count,
                            "last_filename": filename or "",
                            "updated_at": datetime.now().isoformat(),
                        },
                    )
                read_total_phase += read_elapsed_file
                elapsed_file = time.monotonic() - last_file_at
                log_file_progress(
                    phase=phase,
                    reading_count=reading_count,
                    readcount=readcount,
                    record_count=ctx.record_count,
                    elapsed_file=elapsed_file,
                    read_elapsed_file=read_elapsed_file,
                    phase_started_at=phase_started_at,
                    total_record_count=total_record_count,
                    filename=filename,
                    is_final=False,
                    prev_record_count=prev_record_count_for_log,
                )
                prev_record_count_for_log = ctx.record_count
                last_file_at = time.monotonic()
                read_elapsed_file = 0.0
                gc.collect()

            # ── EOF ──
            elif return_code == 0:
                # パイプラインモード: プロデューサの計測値を反映
                if is_pipelined and isinstance(record_iter, PipelinedDumpReader):
                    ctx.add_parse_elapsed(record_iter.parse_elapsed_total)
                    raw_records_from_stream = record_iter.raw_records_from_stream
                    raw_record_count_by_head = record_iter.raw_record_count_by_head

                _handle_eof(
                    engine=engine,
                    ctx=ctx,
                    phase=phase,
                    readcount=readcount,
                    reading_count=reading_count,
                    phase_started_at=phase_started_at,
                    last_file_at=last_file_at,
                    read_elapsed_file=read_elapsed_file,
                    read_total_phase=read_total_phase,
                    total_record_count=total_record_count,
                    dataspec_label=dataspec_label,
                    current_dataspec=current_dataspec,
                    start_date=start_date,
                    end_date=end_date,
                    raw_records_from_stream=raw_records_from_stream,
                    raw_record_count_by_spec=raw_record_count_by_spec,
                    raw_record_count_by_head=raw_record_count_by_head,
                    progress_key=progress_key,
                    progress_run_info=progress_run_info,
                    post_eof_callback=post_eof_callback,
                )
                break

            elif return_code == -3:
                time.sleep(0.5)

            else:
                raise RuntimeError(f"JVReadエラー: {return_code}")

        except Exception as e:
            try:
                ctx.close_all_streams()
            except Exception:
                logger.exception(
                    "ストリームクローズ中に追加エラーが発生（元エラー: %s）", e
                )
            logger.error("データ読み込みエラー: %s", e)
            raise


# ──────────────────────────────────────────────────
#  EOF 処理
# ──────────────────────────────────────────────────


def _handle_eof(
    *,
    engine: "Engine",
    ctx: PhaseContext,
    phase: str,
    readcount: int,
    reading_count: int,
    phase_started_at: float,
    last_file_at: float,
    read_elapsed_file: float,
    read_total_phase: float,
    total_record_count: Optional[int],
    dataspec_label: str,
    current_dataspec: Optional[str],
    start_date: Optional[date],
    end_date: Optional[date],
    raw_records_from_stream: int,
    raw_record_count_by_spec: dict[str, int],
    raw_record_count_by_head: dict[str, int],
    progress_key: Optional[str],
    progress_run_info: Optional[dict[str, Any]],
    post_eof_callback: Optional[Callable[[], None]],
) -> None:
    """EOF（return_code == 0）時の完了処理を行う."""
    # 進捗クリア
    if progress_key:
        if phase == "masters" and current_dataspec != "DIFN":
            pass
        elif phase == "pedigree" and current_dataspec != "BLDN":
            # BLOD 完了時はクリアしない（BLDN 完了後にクリア）
            pass
        elif phase == "races" and current_dataspec == "RACE":
            pass
        else:
            clear_progress_run(progress_key)
            logger.info(
                "レジューム用進捗をクリアしました(正常完了): %s",
                progress_key,
            )

    read_total_phase += read_elapsed_file
    elapsed_file = time.monotonic() - last_file_at
    log_file_progress(
        phase=phase,
        reading_count=reading_count,
        readcount=readcount,
        record_count=ctx.record_count,
        elapsed_file=elapsed_file,
        read_elapsed_file=read_elapsed_file,
        phase_started_at=phase_started_at,
        is_final=True,
    )

    # RaceBuffer フラッシュ用コールバック（日付範囲チェック付き）
    def _flush_race_buffer() -> int:
        from jvstable.orchestration.phases._handlers import (
            _race_in_date_range,
        )

        if ctx.race_buf and _race_in_date_range(ctx, ctx.race_buf.buffered_race_data):
            se_count = ctx.race_buf.buffered_se_count
            ctx.race_buf.flush()
            return 1 + se_count
        return 0

    ctx.finalize(flush_race_buffer_callback=_flush_race_buffer)

    # phase=races 時: 派生カラムを一括計算（日付範囲があれば限定更新）
    if phase == "races":
        update_interval_days(engine, since_date=start_date)
        update_post_pace_position_4c_ratio(engine, since_date=start_date)
        update_post_speed_figure(engine, since_date=start_date)

    if post_eof_callback:
        post_eof_callback()

    # 完了ログ
    phase_elapsed = time.monotonic() - phase_started_at
    log_phase_completion(
        phase,
        reading_count,
        readcount,
        ctx.record_count,
        phase_elapsed,
        total_record_count,
    )
    log_bottleneck_summary(
        phase,
        phase_elapsed,
        read_total_phase,
        parse_elapsed=ctx.parse_elapsed_total,
        db_elapsed=ctx.db_elapsed_total,
    )
    log_processing_summary(dataspec_label, phase, ctx.record_count_by_spec)

    # 診断ログ
    _log_empty_stream_diagnostics(
        phase,
        start_date,
        end_date,
        raw_records_from_stream,
        ctx.record_count,
        raw_record_count_by_spec,
        raw_record_count_by_head,
    )

    # 監査用: ロード完了時の件数を進捗に保存
    if progress_key and progress_run_info is not None and ctx.record_count_by_spec:
        save_progress_run(
            progress_key,
            {
                **progress_run_info,
                "record_count_by_spec": ctx.record_count_by_spec,
                "elapsed_sec": round(phase_elapsed, 2),
                "completed_at": datetime.now().isoformat(),
            },
            replace=True,
        )
