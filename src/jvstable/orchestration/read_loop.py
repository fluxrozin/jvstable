"""読み取りループの実装.

data_loader から抽出した読み取りループ処理。
"""

from __future__ import annotations

import gc
import logging
import time
from datetime import datetime
from typing import TYPE_CHECKING, Any, Callable, Optional

from jvstable.orchestration.constants import COM_GC_INTERVAL, JV_READ_BUFFER_SIZE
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
from jvstable.orchestration.phases._handlers import (
    handle_breeding_record,
    handle_courses_record,
    handle_jg_record,
    handle_master_record,
    handle_mining_record,
    handle_odds_record,
    handle_race_record,
    handle_schedule_record,
    handle_training_record,
)
from jvstable.orchestration.progress import (
    clear_progress_run,
    save_progress_run,
)
from jvstable.parsers import parse_record

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine

    from jvstable.core.models import ReadAndSaveOptions

logger = logging.getLogger(__name__)

# Windows 環境でのみ pythoncom をインポート（COM メッセージポンプ・ライブラリ解放用）
try:
    import pythoncom as _pythoncom
except ImportError:
    _pythoncom = None  # type: ignore[assignment]


def log_file_progress(
    phase: str,
    reading_count: int,
    readcount: int,
    record_count: int,
    elapsed_file: float,
    jv_read_elapsed_file: float,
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
        jv_read_elapsed_file: JVRead呼び出し時間
        phase_started_at: フェーズ開始時刻
        total_record_count: 全体レコード数（指定時のみ）
        filename: ファイル名（指定時のみ）
        is_final: 最終ファイルかどうか
        prev_record_count: 前回の処理済みレコード数（増分がない場合は進捗ログをスキップ）
    """
    # 最終ファイル分で処理時間がほぼ0の場合はログ出力をスキップ（冗長なため）
    if is_final and elapsed_file < 0.01:
        return

    parse_plus_db_elapsed = max(0.0, elapsed_file - jv_read_elapsed_file)
    pct_jv = 100.0 * jv_read_elapsed_file / elapsed_file if elapsed_file > 0 else 0.0
    pct_parse_db = (
        100.0 * parse_plus_db_elapsed / elapsed_file if elapsed_file > 0 else 0.0
    )

    file_label = "最終ファイル分" if is_final else "1ファイル分"
    logger.debug(
        "(phase=%s) %s: 合計 %s",
        phase,
        file_label,
        format_elapsed(elapsed_file),
    )
    logger.debug(
        "  JV-Link読取 %s (%.1f%%), パース+DB %s (%.1f%%)",
        format_elapsed(jv_read_elapsed_file),
        pct_jv,
        format_elapsed(parse_plus_db_elapsed),
        pct_parse_db,
    )
    if is_final:
        logger.debug("  累計 %s レコード", record_count)
    else:
        logger.debug(
            "  累計 %s ファイル %s レコード",
            reading_count,
            record_count,
        )
        # レコード数が前回から増えていない場合は進捗ログをスキップ（ノイズ軽減）
        if prev_record_count is not None and record_count == prev_record_count:
            if filename:
                logger.debug("ファイル切替: %s (対象レコードなし)", filename)
            return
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
        if filename:
            logger.debug("ファイル切替: %s", filename)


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
            # ダウンロード/解凍待ち: メッセージポンプを回してから待機
            if _pythoncom is not None:
                _pythoncom.PumpWaitingMessages()  # type: ignore[attr-defined]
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
    jv_read_elapsed_file = 0.0
    jv_read_total_phase = 0.0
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

    # レジューム処理: 再開ファイル番号の手前まで読み飛ばす（record_iter 使用時はスキップしない）
    if record_iter is None:
        reading_count = skip_to_resume_point(api, resume_from_file_index)
    else:
        reading_count = 0

    # 診断用: ストリームから受信したレコード数と種別内訳（return_code>0 かつ data あり）
    raw_records_from_stream = 0
    raw_record_count_by_spec: dict[str, int] = {}
    raw_record_count_by_head: dict[str, int] = {}  # パース失敗時用（先頭2バイト）
    # 進捗ログ用: 前回のレコード数（増分がない場合は進捗ログをスキップ）
    prev_record_count_for_log = 0

    while True:
        try:
            if record_iter is not None:
                rec = next(record_iter, (0, None, None))
                t_after_get = time.monotonic()
            else:
                # ネイティブクラッシュ時に「どのファイルを読もうとしたか」をログに残す（ファイル切替時のみ）
                _log_filename = current_read_filename or "(初回)"
                if _log_filename != last_logged_read_filename:
                    logger.info("JV-Link読取開始: %s", _log_filename)
                    last_logged_read_filename = _log_filename
                    for _h in logger.handlers:
                        _h.flush()
                t_before_get = time.monotonic()
                rec = api.jv_read(JV_READ_BUFFER_SIZE)
                t_after_get = time.monotonic()
                jv_read_elapsed_file += t_after_get - t_before_get
            return_code, data, filename = rec
            del rec  # COM 由来タプルを即座に解放
            current_read_filename = filename

            if return_code > 0:
                # 正常にレコードを読み込み
                if data:
                    raw_records_from_stream += 1
                    if len(data) >= 2:
                        head_key = (
                            data[:2]
                            if isinstance(data, str)
                            else data[:2].decode("shift_jis", errors="replace")
                        )
                        raw_record_count_by_head[head_key] = (
                            raw_record_count_by_head.get(head_key, 0) + 1
                        )
                    # phase に応じて対象外レコードは JVSkip で効率的にスキップ
                    # JVSkip は現在のファイル内の残りレコードを全てスキップし、
                    # 次のファイルの先頭にポインタを進める
                    # （蓄積系データは1ファイルに1レコード種別のみ収容されているため有効）
                    if len(data) >= 2:
                        head = (
                            data[:2]
                            if isinstance(data, str)
                            else data[:2].decode("shift_jis", errors="replace")
                        )
                        # phase=races でスキップ対象のレコード種別
                        races_skip = (
                            "O1",
                            "O2",
                            "O3",
                            "O4",
                            "O5",
                            "O6",
                            "HR",
                            "H1",
                            "H6",
                            "WF",
                        )
                        # phase=odds でスキップ対象のレコード種別
                        odds_skip = (
                            "O5",
                            "O6",
                            "BR",
                            "BN",
                            "KS",
                            "CH",
                            "UM",
                            "CS",
                            "HC",
                            "WC",
                            "RA",
                            "SE",
                            "WF",
                            "JG",
                        )
                        if option != 2:
                            odds_skip = odds_skip + ("H6",)

                        should_skip = False
                        if phase == "races" and head in races_skip:
                            should_skip = True
                        elif phase == "odds" and head in odds_skip:
                            should_skip = True

                        if should_skip:
                            # JVSkip で残りのレコードをスキップ（record_iter 使用時は不可）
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
                    # レコード種別でパース・ルーティング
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
                    if phase == "masters" or phase == "races":
                        ctx.add_parse_elapsed(t_parse_end - t_parse_start)
                    # phase に応じて処理対象外のレコード種別をスキップ
                    # （record_iter 使用時のフォールバック。通常は JVSkip で先にスキップ済み）
                    if phase == "races" and record_spec in (
                        "O1",
                        "O2",
                        "O3",
                        "O4",
                        "O5",
                        "O6",
                        "HR",
                        "H1",
                        "H6",
                        "WF",
                    ):
                        continue
                    if phase == "odds" and record_spec in (
                        "BR",
                        "BN",
                        "KS",
                        "CH",
                        "UM",
                        "CS",
                        "HC",
                        "WC",
                        "RA",
                        "SE",
                        "WF",
                        "JG",
                    ):
                        continue
                    # phase=races かつ RACE ストリーム: CS/HC/WC は COMM/SLOP/WOOD で取り込むためここではスキップ
                    if (
                        phase == "races"
                        and current_dataspec == "RACE"
                        and record_spec in ("CS", "HC", "WC")
                    ):
                        continue
                    # phase "pedigree": BLDN の HN のみ処理
                    if phase == "pedigree":
                        if record_spec == "HN":
                            handle_breeding_record(ctx, record_spec, parsed)
                        continue
                    # phase "masters": UM, KS, CH, BN, BR, RC を処理（RA, SE 等はスキップ）
                    if phase == "masters" and record_spec not in (
                        "UM",
                        "KS",
                        "CH",
                        "BN",
                        "BR",
                        "RC",
                    ):
                        continue
                    # DIFF ストリームの BR/UM は旧フォーマット（生産者コード非8バイト）で
                    # 現行 JVData_Struct.cs と互換性がないためスキップし、DIFN のみ処理する
                    if (
                        phase == "masters"
                        and current_dataspec == "DIFF"
                        and record_spec in ("BR", "UM")
                    ):
                        continue
                    # ハンドラ関数でレコード種別ごとに処理
                    if record_spec in ("BR", "BN", "KS", "CH", "UM", "RC"):
                        handle_master_record(ctx, record_spec, parsed)
                    elif record_spec == "CS":
                        handle_courses_record(ctx, record_spec, parsed)
                    elif record_spec in ("HC", "WC"):
                        handle_training_record(ctx, record_spec, parsed)
                    elif record_spec in ("DM", "TM"):
                        handle_mining_record(ctx, record_spec, parsed)
                    elif record_spec in ("O1", "O2", "O3", "O4", "HR", "H1", "H6"):
                        handle_odds_record(ctx, record_spec, parsed)
                    elif record_spec in ("RA", "SE"):
                        handle_race_record(ctx, record_spec, parsed, data)
                    elif record_spec == "JG":
                        handle_jg_record(ctx, record_spec, parsed)
                    elif record_spec == "YS":
                        handle_schedule_record(ctx, record_spec, parsed)

                    # 処理済みデータを即座に解放（COM メモリ圧迫防止）
                    del parsed
                del data

                # COM_GC_INTERVAL レコードごとに GC を強制実行し
                # COM VARIANT バッファの残留を回収する
                if raw_records_from_stream % COM_GC_INTERVAL == 0:
                    gc.collect()

            elif return_code == -1:
                # ファイルの切替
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
                jv_read_total_phase += jv_read_elapsed_file
                elapsed_file = time.monotonic() - last_file_at
                log_file_progress(
                    phase=phase,
                    reading_count=reading_count,
                    readcount=readcount,
                    record_count=ctx.record_count,
                    elapsed_file=elapsed_file,
                    jv_read_elapsed_file=jv_read_elapsed_file,
                    phase_started_at=phase_started_at,
                    total_record_count=total_record_count,
                    filename=filename,
                    is_final=False,
                    prev_record_count=prev_record_count_for_log,
                )
                prev_record_count_for_log = ctx.record_count
                last_file_at = time.monotonic()
                jv_read_elapsed_file = 0.0

                # ファイル切替の節目で COM リソースを解放し、
                # メッセージキューを排出して内部デッドロックを防止する
                gc.collect()
                if _pythoncom is not None:
                    _pythoncom.PumpWaitingMessages()  # type: ignore[attr-defined]
                    _pythoncom.CoFreeUnusedLibraries()  # type: ignore[attr-defined]

            elif return_code == 0:
                # 全レコード読み込み終了（EOF）
                if progress_key:
                    # masters は DIFN まで完了してからクリア（DIFF のみ完了のときは進捗を残す）
                    if phase == "masters" and current_dataspec != "DIFN":
                        pass
                    elif phase == "races" and current_dataspec == "RACE":
                        # RACE完了時は進捗をクリアしない（MINGの進捗を保持するため）
                        pass
                    else:
                        clear_progress_run(progress_key)
                        logger.info(
                            "レジューム用進捗をクリアしました(正常完了): %s",
                            progress_key,
                        )
                jv_read_total_phase += jv_read_elapsed_file
                elapsed_file = time.monotonic() - last_file_at
                log_file_progress(
                    phase=phase,
                    reading_count=reading_count,
                    readcount=readcount,
                    record_count=ctx.record_count,
                    elapsed_file=elapsed_file,
                    jv_read_elapsed_file=jv_read_elapsed_file,
                    phase_started_at=phase_started_at,
                    is_final=True,
                )

                # RaceBuffer フラッシュ用コールバック（日付範囲チェック付き）
                def _flush_race_buffer() -> int:
                    from jvstable.orchestration.phases._handlers import (
                        _race_in_date_range,
                    )

                    if ctx.race_buf and _race_in_date_range(
                        ctx, ctx.race_buf.buffered_race_data
                    ):
                        se_count = ctx.race_buf.buffered_se_count
                        ctx.race_buf.flush()
                        return 1 + se_count
                    return 0

                # ストリームのクローズとフラッシュを PhaseContext.finalize() に委譲
                ctx.finalize(flush_race_buffer_callback=_flush_race_buffer)

                # phase=races 時: 派生カラム（前走からの日数・4コーナー順位率・スピード指数）を一括計算
                if phase == "races":
                    update_interval_days(engine)
                    update_post_pace_position_4c_ratio(engine)
                    update_post_speed_figure(engine)

                # EOF 後処理コールバック（キャッシュクリア等）
                if post_eof_callback:
                    post_eof_callback()

                # 完了ログを最初に出力（区切りとして）
                phase_elapsed = time.monotonic() - phase_started_at
                log_phase_completion(
                    phase,
                    reading_count,
                    readcount,
                    ctx.record_count,
                    phase_elapsed,
                    total_record_count,
                )

                # 詳細サマリ
                log_bottleneck_summary(
                    phase,
                    phase_elapsed,
                    jv_read_total_phase,
                    parse_elapsed=ctx.parse_elapsed_total
                    if phase in ("masters", "races")
                    else None,
                    db_elapsed=ctx.db_elapsed_total
                    if phase in ("masters", "races")
                    else None,
                )
                # 処理・保存サマリ
                log_processing_summary(dataspec_label, phase, ctx.record_count_by_spec)
                # 診断: 7日以内の日付なのに0件のときの切り分け
                if (
                    phase in ("races", "odds")
                    and start_date is not None
                    and end_date is not None
                ):
                    if raw_records_from_stream == 0:
                        logger.warning(
                            "ストリームからレコードが1件も返っていません(JV-Link が空のファイルを返した可能性)。"
                            "指定期間: %s ～ %s",
                            start_date,
                            end_date,
                        )
                    elif ctx.record_count == 0:
                        spec_summary = dict(sorted(raw_record_count_by_spec.items()))
                        if spec_summary:
                            detail = "ストリーム内のレコード種別: %s" % (spec_summary,)
                        else:
                            detail = (
                                "ストリーム内の先頭2バイト別(パース未実施/失敗): %s"
                                % (dict(sorted(raw_record_count_by_head.items())),)
                            )
                        logger.warning(
                            "ストリームから %s 件のレコードを受信しましたが、対象期間(%s ～ %s)に含まれるレースが0件でした。"
                            "レース日が指定範囲外か、レコード種別が対象外の可能性があります。%s",
                            raw_records_from_stream,
                            start_date,
                            end_date,
                            detail,
                        )
                # 監査用: ロード完了時の件数を進捗に保存（Run vs DB 照合に利用）
                # replace=True で途中経過フィールド(last_file_index等)をクリア
                if (
                    progress_key
                    and progress_run_info is not None
                    and ctx.record_count_by_spec
                ):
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
                break

            elif return_code == -3:
                # ダウンロード/解凍待ち: メッセージポンプを回してから待機
                # JV-Link がバックグラウンドで処理中のため、ビジーループを避けて
                # 適切な間隔でリトライする
                if _pythoncom is not None:
                    _pythoncom.PumpWaitingMessages()  # type: ignore[attr-defined]
                time.sleep(0.5)

            else:
                # エラー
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
