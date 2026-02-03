"""データ取得・加工・保存のメインモジュール."""

import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Dict, Iterator, List, Literal, Optional, Tuple

from sqlalchemy import text
from sqlalchemy.engine import Engine

from jvstable.database import (
    create_engine_from_env,
    get_etl_watermark,
    get_max_race_date,
    refresh_pedigree_closure,
    set_etl_watermark,
)
from jvstable.jra_api import JRAVanAPI
from jvstable.jv_data_parser import parse_record
from jvstable.loaders import _common as loaders_common
from jvstable.loaders import masters as loaders_masters
from jvstable.loaders import odds as loaders_odds
from jvstable.loaders import races as loaders_races
from jvstable.orchestration.buffers import (
    CoursesBuffer,
    MasterBuffer,
    MiningBuffer,
    TrainingBuffer,
)
from jvstable.orchestration.metrics import (
    RECORD_SPEC_TO_SAVE_TARGET as _RECORD_SPEC_TO_SAVE_TARGET,
)
from jvstable.orchestration.metrics import (
    emit_phase_metrics as _emit_phase_metrics,
)
from jvstable.orchestration.metrics import (
    format_elapsed as _format_elapsed,
)
from jvstable.orchestration.progress import (
    clear_progress_run as _clear_progress_run,
)
from jvstable.orchestration.progress import (
    get_progress_key as _get_progress_key,
)
from jvstable.orchestration.progress import (
    load_progress as _load_progress,
)
from jvstable.orchestration.progress import (
    save_progress_run as _save_progress_run,
)
from jvstable.retry import with_retry

# ルートロガーの設定は cli で行う。ここでは basicConfig を呼ばない（
# cli がターミナル=INFO・ファイル=DEBUG に振り分けるため、ルートは DEBUG にしておく必要がある）
logger = logging.getLogger(__name__)


class DataLoader:
    """データ取得・加工・保存を管理するクラス."""

    def __init__(
        self,
        db_engine: Optional[Engine] = None,
        jra_api: Optional[JRAVanAPI] = None,
    ) -> None:
        """
        初期化.

        Args:
            db_engine: データベースエンジン（Noneの場合は環境変数から作成）
            jra_api: JV-Link APIインスタンス（Noneの場合は新規作成）
        """
        self.engine = db_engine or create_engine_from_env()
        self.api = jra_api or JRAVanAPI()
        # race_id 存在チェックのキャッシュ（パフォーマンス最適化・並列時は Lock で保護）
        self._race_id_cache: set[str] = set()
        self._race_id_cache_lock = threading.Lock()

    def load_race_data(
        self,
        start_date: date,
        end_date: date,
        courses: Optional[List[str]] = None,
        *,
        phase: Literal["masters", "races", "odds", "mining"] = "races",
        use_setup_for_race: bool = False,
        incremental: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """
        指定期間のレースデータを取得して保存.

        Args:
            start_date: 開始日（incremental 時は RACE 系で無視し、DB の MAX(date) を使用）
            end_date: 終了日（incremental 時も必須）
            courses: 競馬場コードのリスト（Noneの場合は全競馬場）
            phase: "masters"=マスタのみ（DIFF→DIFN）,
                   "races"=レース・出走馬のみ（RACE。既定）,
                   "odds"=オッズ・払戻・票数のみ（RACE）,
                   "mining"=マイニング予想のみ（MING）
            use_setup_for_race: True の場合、RACE およびマスタ（DIFF/DIFN）を option=4（セットアップデータ）で取得する。
                               初回構築時に推奨。1986年以降の中央・地方・海外の全履歴を一括ストリームし、
                               保持期間制限を避けつつ races/race_entries とマスタの整合性を確保できる。
                               False のときは RACE および DIFF/DIFN を option=1（通常データ・増分）で取得する。
            incremental: True の場合、DB の水準（etl_watermarks または races.date MAX）以降のみ取得する。空 DB の場合はエラー。

        Returns:
            phase 完了時のメトリクス辞書（CLI の run サマリ用）。早期終了時も返す。
        """
        started_at = time.monotonic()
        _INCREMENTAL_ERROR_MSG = "初回は --incremental なしで実行してください。"
        if incremental:
            if phase == "masters":
                with self.engine.connect() as conn:
                    last_fetched = get_etl_watermark(conn, "masters")
                if last_fetched is None:
                    raise ValueError(_INCREMENTAL_ERROR_MSG)
                # JV-Link の fromtime は YYYYMMDDhhmmss。JST で渡す。
                jst = timezone(timedelta(hours=9))
                fromtime_masters = last_fetched.astimezone(jst).strftime("%Y%m%d%H%M%S")
            else:
                # races / odds / mining: races.date の MAX を起点とする
                with self.engine.connect() as conn:
                    max_date = get_max_race_date(conn)
                if max_date is None:
                    raise ValueError(_INCREMENTAL_ERROR_MSG)
                start_date = max_date  # 以降は start_date を MAX の日として使用（MAX の日を含めて再取得）
        # 取得対象の説明（ログ用）
        if phase == "masters":
            target_desc = "データ種別 DIFF→DIFN, レコード種別 UM/KS/CH/BN/BR → horses/jockeys/trainers/owners/breeders"
        elif phase == "races":
            target_desc = None  # 取得対象は2行で出力する
        else:
            target_desc = "データ種別 RACE, レコード種別 O1～O4/HR/H1 等 → odds/payouts/ticket_counts"
        logger.info(
            "データ取得開始: %s ～ %s（phase=%s, option=%s%s）",
            start_date,
            end_date,
            phase,
            "4(セットアップ)" if use_setup_for_race else "1(通常)",
            "、増分" if incremental else "",
        )
        if phase == "masters" or phase == "odds" or phase == "mining":
            logger.info("取得対象: %s", target_desc)
        elif phase == "races":
            logger.info(
                "取得対象: データ種別 RACE（RA/SE/CS/HC/WC）→ races/race_entries/courses/training_records"
            )
            logger.info("  続けて COMM/SLOP/WOOD → courses/training_records")
        if phase == "mining":
            target_desc = "データ種別 MING, レコード種別 DM/TM → dm_mining_predictions/tm_mining_predictions"

        try:
            # JV-Link の fromtime は「指定時刻より後」のデータのみ返す（指定日を含まない）解釈のため、
            # 開始日を含めるには前日 00:00:00 を指定する。増分時 phase=masters は上で fromtime_masters を算出済み。
            if incremental and phase == "masters":
                fromtime = fromtime_masters
            else:
                fromtime = (start_date - timedelta(days=1)).strftime(
                    "%Y%m%d"
                ) + "000000"
            # RACE 用: 終了日まで含めるため YYYYMMDDhhmmss-YYYYMMDDhhmmss の範囲形式を使う。
            race_fromtime = fromtime + "-" + end_date.strftime("%Y%m%d") + "235959"
            dataspec = "RACE"
            # 初回構築時は option=4（セットアップ）で全履歴を一括取得。通常更新は option=1 で指定期間のみ。
            option_race = 4 if use_setup_for_race else 1

            if phase == "masters":
                # マスタは DIFF（旧フォーマット）→ DIFN（新フォーマット）の順で取得。option=4 は全件／長期、option=1 は増分（前回提供分からの変更・追加）。
                option_masters = (
                    4 if use_setup_for_race else 1
                )  # 4=ダイアログ無しセットアップ。環境・JV-Link によりダイアログが出る場合がある
                # 第1段階: DIFF（旧フォーマット）で取得（option=4 なら 1986年以降の全履歴、option=1 なら増分）
                return_code_diff, readcount_diff, downloadcount_diff, _ = with_retry(
                    lambda: self.api.jv_open(
                        dataspec="DIFF",
                        fromtime=fromtime,
                        option=option_masters,
                    ),
                    should_retry=lambda r: r[0] != 0,
                    delays=(1.0, 2.0, 4.0),
                )
                if return_code_diff == 0 and readcount_diff > 0:
                    progress_key_masters = _get_progress_key(
                        start_date, end_date, phase="masters", use_setup=False
                    )
                    progress_runs = _load_progress()
                    resume_diff: Optional[int] = None
                    if progress_key_masters in progress_runs:
                        last = progress_runs[progress_key_masters].get(
                            "last_file_index_diff"
                        )
                        if isinstance(last, int) and last > 0:
                            resume_diff = last
                            logger.info(
                                "レジューム: DIFF ファイル %s から再開します（前回 %s ファイルまで処理済み）",
                                last,
                                last,
                            )
                    logger.info(
                        "取得・処理開始: データ種別=DIFF, option=%s, ファイル数=%s",
                        option_masters,
                        readcount_diff,
                    )
                    logger.info(
                        "  → レコード種別 UM/KS/CH/BN/BR → horses/jockeys/trainers/owners/breeders"
                    )
                    if downloadcount_diff > 0:
                        self._wait_for_download(downloadcount_diff)
                    self._read_and_save_data(
                        readcount_diff,
                        courses,
                        phase="masters",
                        masters_format="old",
                        current_dataspec="DIFF",
                        resume_from_file_index=resume_diff,
                        progress_key=progress_key_masters,
                        progress_run_info={
                            "start_date": str(start_date),
                            "end_date": str(end_date),
                            "phase": "masters",
                            "masters_stream": "DIFF",
                        },
                        progress_file_index_key="last_file_index_diff",
                    )
                    elapsed = time.monotonic() - started_at
                    logger.info(
                        "マスタ（DIFF・旧フォーマット）完了（%s）",
                        _format_elapsed(elapsed),
                    )
                else:
                    logger.debug(
                        "DIFF スキップ: データなし (readcount=%s)",
                        readcount_diff,
                    )
                try:
                    self.api.jv_close()
                except Exception as e:
                    logger.debug("JVClose（DIFN 取得前）: %s", e)
                # 第2段階: DIFN（新フォーマット）で 2023年8月以降を取得し、同一キーで UPSERT
                return_code_difn, readcount_difn, downloadcount_difn, _ = with_retry(
                    lambda: self.api.jv_open(
                        dataspec="DIFN",
                        fromtime=fromtime,
                        option=option_masters,
                    ),
                    should_retry=lambda r: r[0] != 0,
                    delays=(1.0, 2.0, 4.0),
                )
                if return_code_difn == 0 and readcount_difn > 0:
                    progress_key_masters = _get_progress_key(
                        start_date, end_date, phase="masters", use_setup=False
                    )
                    progress_runs = _load_progress()
                    resume_difn: Optional[int] = None
                    if progress_key_masters in progress_runs:
                        last = progress_runs[progress_key_masters].get(
                            "last_file_index_difn"
                        )
                        if isinstance(last, int) and last > 0:
                            resume_difn = last
                            logger.info(
                                "レジューム: DIFN ファイル %s から再開します（前回 %s ファイルまで処理済み）",
                                last,
                                last,
                            )
                    logger.info(
                        "取得・処理開始: データ種別=DIFN, option=%s, ファイル数=%s",
                        option_masters,
                        readcount_difn,
                    )
                    logger.info(
                        "  → レコード種別 UM/KS/CH/BN/BR → horses/jockeys/trainers/owners/breeders"
                    )
                    if downloadcount_difn > 0:
                        self._wait_for_download(downloadcount_difn)
                    self._read_and_save_data(
                        readcount_difn,
                        courses,
                        phase="masters",
                        masters_format="new",
                        current_dataspec="DIFN",
                        resume_from_file_index=resume_difn,
                        progress_key=progress_key_masters,
                        progress_run_info={
                            "start_date": str(start_date),
                            "end_date": str(end_date),
                            "phase": "masters",
                            "masters_stream": "DIFN",
                        },
                        progress_file_index_key="last_file_index_difn",
                    )
                    elapsed = time.monotonic() - started_at
                    logger.info(
                        "マスタ（DIFN・新フォーマット）完了（%s）",
                        _format_elapsed(elapsed),
                    )
                else:
                    logger.debug(
                        "DIFN スキップ: データなし (readcount=%s)",
                        readcount_difn,
                    )
                try:
                    self.api.jv_close()
                except Exception as e:
                    logger.debug("JVClose（RACE 取得前）: %s", e)
                if phase == "masters":
                    logger.info("pedigree_closure を再構築しています...")
                    refresh_pedigree_closure(self.engine)
                    logger.info("pedigree_closure の再構築が完了しました")
                    if incremental:
                        with self.engine.begin() as conn:
                            set_etl_watermark(
                                conn, "masters", datetime.now(timezone.utc)
                            )
                        logger.debug("etl_watermarks（phase=masters）を更新しました")
                    elapsed = time.monotonic() - started_at
                    progress_key_masters = _get_progress_key(
                        start_date, end_date, phase="masters", use_setup=False
                    )
                    runs = _load_progress()
                    rcs = (
                        runs.get(progress_key_masters, {}).get("record_count_by_spec")
                        or {}
                    )
                    return _emit_phase_metrics(
                        "masters", elapsed, start_date, end_date, incremental, rcs
                    )

            return_code, readcount, downloadcount, lastfiletimestamp = with_retry(
                lambda: self.api.jv_open(
                    dataspec=dataspec,
                    fromtime=race_fromtime,
                    option=option_race,
                ),
                should_retry=lambda r: r[0] != 0,
                delays=(1.0, 2.0, 4.0),
            )

            if readcount == 0:
                logger.warning("該当するデータがありません（データ種別=RACE）")
                elapsed = time.monotonic() - started_at
                progress_key = _get_progress_key(
                    start_date, end_date, phase=phase, use_setup=use_setup_for_race
                )
                runs = _load_progress()
                rcs = runs.get(progress_key, {}).get("record_count_by_spec") or {}
                return _emit_phase_metrics(
                    phase, elapsed, start_date, end_date, incremental, rcs
                )

            if phase == "races":
                race_target = "レコード種別 RA/SE/CS/HC/WC → races/race_entries/courses/training_records"
            else:
                race_target = (
                    "レコード種別 O1～O4/HR/H1 等 → odds/payouts/ticket_counts"
                )
            logger.info(
                "取得・処理開始: データ種別=RACE, option=%s, ファイル数=%s（ダウンロード=%s）",
                option_race,
                readcount,
                downloadcount,
            )
            logger.info("  → %s", race_target)

            if downloadcount > 0:
                self._wait_for_download(downloadcount)

            if phase == "races":
                progress_key = _get_progress_key(
                    start_date, end_date, phase="races", use_setup=use_setup_for_race
                )
                progress_runs = _load_progress()
                resume_from_file_index: Optional[int] = None
                if progress_key in progress_runs:
                    last = progress_runs[progress_key].get("last_file_index")
                    if isinstance(last, int) and last > 0:
                        resume_from_file_index = last
                        logger.info(
                            "レジューム: ファイル %s から再開します（前回 %s ファイルまで処理済み）",
                            last,
                            last,
                        )
                self._read_and_save_data(
                    readcount,
                    courses,
                    phase="races",
                    current_dataspec="RACE",
                    start_date=start_date,
                    end_date=end_date,
                    resume_from_file_index=resume_from_file_index,
                    progress_key=progress_key,
                    progress_run_info={
                        "start_date": str(start_date),
                        "end_date": str(end_date),
                        "phase": "races",
                        "use_setup": use_setup_for_race,
                    },
                )
                elapsed = time.monotonic() - started_at
                logger.info(
                    "レース・出走馬（データ種別=RACE）処理完了（%s）",
                    _format_elapsed(elapsed),
                )
                try:
                    self.api.jv_close()
                except Exception as e:
                    logger.debug("JVClose（COMM/SLOP/WOOD 取得前）: %s", e)
                logger.info(
                    "取得・処理開始: データ種別=COMM/SLOP/WOOD（レコード種別 CS→courses, HC/WC→training_records）"
                )
                self._load_auxiliary_streams(
                    race_fromtime, option_race, start_date=start_date
                )
                elapsed = time.monotonic() - started_at
                logger.info(
                    "データ取得完了: 最終タイムスタンプ=%s（合計 %s）",
                    lastfiletimestamp,
                    _format_elapsed(elapsed),
                )
                runs = _load_progress()
                rcs = runs.get(progress_key, {}).get("record_count_by_spec") or {}
                return _emit_phase_metrics(
                    "races", elapsed, start_date, end_date, incremental, rcs
                )

            if phase == "odds":
                # オッズは「race_id が races に存在する場合のみ」登録する。
                # 指定期間にレースが1件も無いとオッズが一切入らないため、事前に警告する。
                with self.engine.connect() as conn:
                    race_count = conn.execute(
                        text(
                            "SELECT COUNT(*) FROM races WHERE date >= :start AND date <= :end"
                        ),
                        {"start": start_date, "end": end_date},
                    ).scalar()
                    total_races = conn.execute(
                        text("SELECT COUNT(*) FROM races"),
                    ).scalar()
                if race_count == 0:
                    logger.warning(
                        "指定期間（%s ～ %s）に races テーブルにレースが1件も登録されていません。",
                        start_date,
                        end_date,
                    )
                    logger.warning(
                        "  オッズは「該当 race_id が races に存在する場合のみ」保存されます。"
                        "先に同じ期間で --phase races を実行してから --phase odds を実行してください。"
                    )
                    if total_races and total_races > 0:
                        logger.warning(
                            "ヒント: races には全期間で %s 件ありますが、指定日には0件です。",
                            total_races,
                        )
                progress_key = _get_progress_key(
                    start_date, end_date, phase="odds", use_setup=False
                )
                progress_runs = _load_progress()
                resume_from_file_index: Optional[int] = None
                if progress_key in progress_runs:
                    last = progress_runs[progress_key].get("last_file_index")
                    if isinstance(last, int) and last > 0:
                        resume_from_file_index = last
                        logger.info(
                            "レジューム: ファイル %s から再開します（前回 %s ファイルまで処理済み）",
                            last,
                            last,
                        )
                self._read_and_save_data(
                    readcount,
                    courses,
                    phase="odds",
                    current_dataspec="RACE",
                    resume_from_file_index=resume_from_file_index,
                    progress_key=progress_key,
                    progress_run_info={
                        "start_date": str(start_date),
                        "end_date": str(end_date),
                        "phase": "odds",
                    },
                )
                elapsed = time.monotonic() - started_at
                logger.info(
                    "データ取得完了（phase=odds, データ種別=RACE）: 最終タイムスタンプ=%s（合計 %s）",
                    lastfiletimestamp,
                    _format_elapsed(elapsed),
                )
                runs = _load_progress()
                rcs = runs.get(progress_key, {}).get("record_count_by_spec") or {}
                return _emit_phase_metrics(
                    "odds", elapsed, start_date, end_date, incremental, rcs
                )

            if phase == "mining":
                # マイニング予想（DM/TM）をデータ種別 MING で取得
                progress_key = _get_progress_key(
                    start_date, end_date, phase="mining", use_setup=use_setup_for_race
                )
                progress_runs = _load_progress()
                resume_from_file_index: Optional[int] = None
                if progress_key in progress_runs:
                    last = progress_runs[progress_key].get("last_file_index")
                    if isinstance(last, int) and last > 0:
                        resume_from_file_index = last
                        logger.info(
                            "レジューム: ファイル %s から再開します（前回 %s ファイルまで処理済み）",
                            last,
                            last,
                        )
                try:
                    self.api.jv_close()
                except Exception as e:
                    logger.debug("JVClose（MING 取得前）: %s", e)
                return_code_ming, readcount_ming, downloadcount_ming, _ = with_retry(
                    lambda: self.api.jv_open(
                        dataspec="MING",
                        fromtime=race_fromtime,
                        option=option_race,
                    ),
                    should_retry=lambda r: r[0] != 0,
                    delays=(1.0, 2.0, 4.0),
                )
                if return_code_ming == 0 and readcount_ming > 0:
                    if downloadcount_ming > 0:
                        self._wait_for_download(downloadcount_ming)
                    logger.info(
                        "取得・処理開始: データ種別=MING, option=%s, ファイル数=%s → dm_mining_predictions / tm_mining_predictions",
                        option_race,
                        readcount_ming,
                    )
                    self._read_and_save_data(
                        readcount_ming,
                        courses,
                        phase="mining",
                        current_dataspec="MING",
                        start_date=start_date,
                        end_date=end_date,
                        resume_from_file_index=resume_from_file_index,
                        progress_key=progress_key,
                        progress_run_info={
                            "start_date": str(start_date),
                            "end_date": str(end_date),
                            "phase": "mining",
                            "use_setup": use_setup_for_race,
                        },
                    )
                    elapsed = time.monotonic() - started_at
                    logger.info(
                        "マイニング予想（データ種別=MING）処理完了（%s）",
                        _format_elapsed(elapsed),
                    )
                else:
                    logger.debug(
                        "MING スキップ: データなし (readcount=%s)", readcount_ming
                    )
                try:
                    self.api.jv_close()
                except Exception as e:
                    logger.debug("JVClose（MING 完了後）: %s", e)
                elapsed = time.monotonic() - started_at
                runs = _load_progress()
                rcs = runs.get(progress_key, {}).get("record_count_by_spec") or {}
                return _emit_phase_metrics(
                    "mining", elapsed, start_date, end_date, incremental, rcs
                )

            elapsed = time.monotonic() - started_at
            logger.info(
                "データ取得完了: 最終タイムスタンプ=%s（合計 %s）",
                lastfiletimestamp,
                _format_elapsed(elapsed),
            )
            return None

        except Exception as e:
            logger.error(f"データ取得に失敗: {e}")
            raise
        finally:
            # JVCloseでリソースを解放
            try:
                self.api.jv_close()
            except Exception as e:
                logger.warning(f"JVCloseエラー: {e}")

    def _load_auxiliary_streams(
        self,
        fromtime: str,
        option: int,
        *,
        start_date: Optional[date] = None,
    ) -> None:
        """
        COMM（CS＝コース）・SLOP（HC＝坂路調教）・WOOD（WC＝ウッドチップ調教）を開き、
        courses および training_records に格納する。
        JV-Data のデータ種別 COMM/SLOP/WOOD は RACE とは別ストリームのため、別途開く。
        option=3/4（セットアップ）のときは fromtime に単一点を用いる。
        start_date が指定されていればその日付 00:00:00、なければ 00000000000000。
        範囲形式（YYYYMMDDhhmmss-YYYYMMDDhhmmss）は RACE 用であり、COMM 等では解釈されない場合がある。
        """
        buffer_size = 60000
        # option 3 or 4: セットアップ＝コース情報全件／調教全件。単一点 fromtime を用いる。
        if option in (3, 4):
            fromtime_aux = (
                start_date.strftime("%Y%m%d") + "000000"
                if start_date is not None
                else "00000000000000"
            )
        else:
            fromtime_aux = fromtime
        streams = [
            ("COMM", "CS", "courses（コース）", self._upsert_course),
            ("SLOP", "HC", "坂路調教", self._upsert_training_record),
            ("WOOD", "WC", "ウッドチップ調教", self._upsert_training_record),
        ]
        for dataspec, record_spec, name, handler in streams:
            save_target = "courses" if record_spec == "CS" else "training_records"
            use_training_batch = record_spec in ("HC", "WC")
            use_courses_batch = record_spec == "CS"
            try:
                logger.info(
                    "取得開始: データ種別=%s, レコード種別=%s → 保存先=%s",
                    dataspec,
                    record_spec,
                    save_target,
                )
                return_code, readcount, downloadcount, _ = with_retry(
                    lambda d=dataspec, f=fromtime_aux, o=option: self.api.jv_open(
                        dataspec=d, fromtime=f, option=o
                    ),
                    should_retry=lambda r: r[0] != 0 and r[1] != 0,
                    delays=(1.0, 2.0, 4.0),
                )
                if return_code != 0 or readcount == 0:
                    if return_code != 0:
                        logger.warning(
                            "データ種別=%s スキップ: return_code=%s, readcount=%s（データなしのため）",
                            dataspec,
                            return_code,
                            readcount,
                        )
                    else:
                        logger.warning(
                            "データ種別=%s スキップ: データなし (readcount=%s)",
                            dataspec,
                            readcount,
                        )
                    try:
                        self.api.jv_close()
                    except Exception:
                        pass
                    continue
                logger.info(
                    "読み込み・処理開始: データ種別=%s, ファイル数=%s（ダウンロード=%s）",
                    dataspec,
                    readcount,
                    downloadcount,
                )
                if downloadcount > 0:
                    self._wait_for_download(downloadcount)
                count = 0
                # バッファクラスを使用（TrainingBuffer / CoursesBuffer）
                training_buf: Optional[TrainingBuffer] = None
                courses_buf: Optional[CoursesBuffer] = None
                if use_training_batch:
                    training_buf = TrainingBuffer(self.engine)
                if use_courses_batch:
                    courses_buf = CoursesBuffer(self.engine)
                try:
                    while True:
                        rec = self.api.jv_gets(buffer_size)
                        ret, data, _ = rec
                        if ret <= 0:
                            break
                        if not data:
                            continue
                        parsed = parse_record(data)
                        if parsed and parsed.get("record_spec") == record_spec:
                            if use_training_batch and training_buf is not None:
                                training_buf.add(parsed)
                                count += 1
                            elif use_courses_batch and courses_buf is not None:
                                courses_buf.add(parsed)
                                count += 1
                            else:
                                handler(parsed)
                                count += 1
                finally:
                    if training_buf is not None:
                        try:
                            training_buf.close()
                        except Exception:
                            pass
                    if courses_buf is not None:
                        try:
                            courses_buf.close()
                        except Exception:
                            pass
                logger.info(
                    "保存完了: データ種別=%s, レコード種別=%s → %s, %s件",
                    dataspec,
                    record_spec,
                    save_target,
                    count,
                )
            except Exception as e:
                logger.warning(
                    "取得・保存エラー: データ種別=%s, レコード種別=%s → %s: %s",
                    dataspec,
                    record_spec,
                    save_target,
                    e,
                )
            finally:
                try:
                    self.api.jv_close()
                except Exception:
                    pass

    def _wait_for_download(self, downloadcount: int) -> None:
        """
        ダウンロード完了を待機.

        Args:
            downloadcount: ダウンロード予定ファイル数
        """
        download_started_at = time.monotonic()
        logger.debug("ダウンロード待機開始: %s ファイル", downloadcount)
        logger.info("ダウンロード中: 0/%s ファイル", downloadcount)
        last_log_status = 0  # 初期「0/N」は既にログ済みのため重複防止
        last_log_time = download_started_at  # 0.0 だと (now - 0) >= 1.0 が常に真になり重複ログになる
        while True:
            status = self.api.jv_status()
            if status < 0:
                raise RuntimeError(f"ダウンロードエラー: {status}")
            if status == downloadcount:
                elapsed = time.monotonic() - download_started_at
                logger.debug(
                    "【ボトルネック】ダウンロード待機完了: 経過 %s",
                    _format_elapsed(elapsed),
                )
                logger.info("ダウンロード完了: %s/%s ファイル", status, downloadcount)
                break
            now = time.monotonic()
            # 進捗が変わったとき、または1秒以上経過したときにログ
            if status != last_log_status or (now - last_log_time) >= 1.0:
                logger.info("ダウンロード中: %s/%s ファイル", status, downloadcount)
                last_log_status = status
                last_log_time = now
            time.sleep(0.1)  # 100ms待機

    def _log_bottleneck_summary(
        self,
        phase: str,
        phase_started_at: float,
        jv_gets_total_phase: float,
        *,
        parse_elapsed: Optional[float] = None,
        db_elapsed: Optional[float] = None,
    ) -> None:
        """フェーズ終了時にボトルネック監査サマリを DEBUG で出力する."""
        phase_elapsed = time.monotonic() - phase_started_at
        parse_plus_db_total = max(0.0, phase_elapsed - jv_gets_total_phase)
        if phase_elapsed <= 0:
            pct_jv = 0.0
            pct_parse_db = 0.0
        else:
            pct_jv = 100.0 * jv_gets_total_phase / phase_elapsed
            pct_parse_db = 100.0 * parse_plus_db_total / phase_elapsed
        main_cause = (
            "パース+DB" if parse_plus_db_total >= jv_gets_total_phase else "JV-Link読取"
        )
        logger.debug(
            "【ボトルネック監査サマリ】phase=%s: 合計 %s",
            phase,
            _format_elapsed(phase_elapsed),
        )
        logger.debug(
            "  JV-Link読取 %s (%.1f%%), パース+DB %s (%.1f%%). 主因: %s",
            _format_elapsed(jv_gets_total_phase),
            pct_jv,
            _format_elapsed(parse_plus_db_total),
            pct_parse_db,
            main_cause,
        )
        if (
            phase in ("masters", "races")
            and parse_elapsed is not None
            and db_elapsed is not None
            and parse_plus_db_total > 0
        ):
            pct_parse = 100.0 * parse_elapsed / parse_plus_db_total
            pct_db = 100.0 * db_elapsed / parse_plus_db_total
            logger.info(
                "【パース vs DB】パース %s (%.1f%%), DB %s (%.1f%%)",
                _format_elapsed(parse_elapsed),
                pct_parse,
                _format_elapsed(db_elapsed),
                pct_db,
            )

    def _read_and_save_data(
        self,
        readcount: int,
        courses: Optional[List[str]] = None,
        *,
        phase: Literal["races", "odds", "masters", "mining"] = "races",
        masters_format: Optional[Literal["old", "new"]] = None,
        current_dataspec: Optional[str] = None,
        record_iter: Optional[
            Iterator[Tuple[int, Optional[bytes], Optional[str]]]
        ] = None,
        total_record_count: Optional[int] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        resume_from_file_index: Optional[int] = None,
        progress_key: Optional[str] = None,
        progress_run_info: Optional[Dict[str, Any]] = None,
        progress_file_index_key: Optional[str] = None,
    ) -> None:
        """
        データを読み込んで保存.

        Args:
            readcount: 読み込み予定ファイル数
            courses: 競馬場コードのリスト（Noneの場合は全競馬場）
            phase: "races" = レース・出走馬のみ登録,
                   "odds" = オッズ・払戻・票数のみ登録,
                   "masters" = マスタ（UM, KS, CH, BN, BR）のみ登録（DIFF/DIFN 用）
            masters_format: phase が "masters" のとき "old"（DIFF 用）または "new"（DIFN 用）で UM/BR のパース形式を指定する。
            current_dataspec: 現在読み込んでいるデータ種別（DIFF/DIFN/RACE）。ログ出力用。
            record_iter: 指定時は JVGets の代わりにこのイテレータから読む
            total_record_count: 全体レコード数（指定時は進捗を「処理済み/全体」で表示）
            start_date: 指定時は phase=races で、この日付以降のレースのみ保存する（日付フィルタ）。
            end_date: 指定時は phase=races で、この日付以前のレースのみ保存する（日付フィルタ）。
            resume_from_file_index: 指定時はこのファイル番号から処理を開始する（レジューム用）。1-based。
            progress_key: 指定時はファイル切替ごとに進捗を保存するキー。
            progress_run_info: 進捗保存時に一緒に書き込む run 情報（start_date, end_date 等）。
            progress_file_index_key: 指定時は進捗のファイル番号をこのキーで保存する（masters の last_file_index_diff / last_file_index_difn 用）。省略時は "last_file_index"。
        """
        phase_started_at = time.monotonic()
        last_file_at = phase_started_at
        jv_gets_elapsed_file = 0.0
        jv_gets_total_phase = 0.0
        dataspec_label = current_dataspec or "（不明）"
        logger.info(
            "読み込み・処理開始: データ種別=%s, phase=%s, 予定ファイル数=%s",
            dataspec_label,
            phase,
            readcount,
        )
        reading_count = 0
        record_count = 0
        record_count_in_file = 0
        skip_done = False  # レジューム時、先頭ファイルのスキップが完了したか
        current_read_filename: Optional[str] = (
            None  # jv_gets 直前ログ用（落ちたファイルの特定）
        )
        last_logged_read_filename: Optional[str] = (
            None  # 読取開始ログをファイル切替時のみ出す用
        )
        # phase=odds 時: 1ファイルあたりの投入行数（ボトルネック分析用）
        odds_rows_in_file = 0
        odds_win_history_rows_in_file = 0
        payout_rows_in_file = 0
        ticket_count_rows_in_file = 0
        # レコード種別ごとの保存件数（処理・保存サマリ用）
        record_count_by_spec: Dict[str, int] = {}
        # パース vs DB の内訳（phase=masters/races 時のボトルネック診断用）
        parse_elapsed_total = 0.0
        db_elapsed_total = 0.0
        buffer_race_data: Optional[Dict[str, Any]] = None
        buffer_se_list: List[Dict[str, Any]] = []

        # phase=races 時: 複数レースを1トランザクションにまとめる用
        races_conn_aux: Optional[Any] = None
        races_trans_aux: Optional[Any] = None
        races_flush_count_aux = 0
        _RACES_BATCH_COMMIT_SIZE = 20

        # odds フェーズ用バッチバッファ
        odds_buffer: List[Dict[str, Any]] = []
        odds_timeseries_buffer: List[Dict[str, Any]] = []
        payout_buffer: List[Dict[str, Any]] = []
        ticket_count_buffer: List[Dict[str, Any]] = []
        BATCH_SIZE = 5000
        # phase=odds 時: 1本または複数本（行数に応じて自動変動）の接続でバッチ投入し、N回ごとにコミット
        odds_connections: List[Tuple[Any, Any]] = []  # [(conn, trans), ...]
        odds_batches_since_commit = 0
        _ODDS_COMMIT_EVERY_BATCHES = 25
        _ODDS_PARALLEL_THRESHOLD = 2000  # この行数以上で並列分割
        _ODDS_PARALLEL_MAX_WORKERS = 8

        def _odds_conn(i: int) -> Any:
            """phase=odds の i 番目の接続を返す。未作成なら遅延作成する。"""
            nonlocal odds_connections, odds_batches_since_commit
            if phase != "odds":
                return None
            while len(odds_connections) <= i:
                _c = self.engine.connect()
                _t = _c.begin()
                odds_connections.append((_c, _t))
                if len(odds_connections) == 1:
                    odds_batches_since_commit = 0
            return odds_connections[i][0]

        def _odds_after_batch() -> None:
            """phase=odds でバッチ投入後に呼び、N回ごとに全接続をコミットする。"""
            nonlocal odds_batches_since_commit
            if not odds_connections:
                return
            odds_batches_since_commit += 1
            if odds_batches_since_commit >= _ODDS_COMMIT_EVERY_BATCHES:
                for idx in range(len(odds_connections)):
                    _c, _t = odds_connections[idx]
                    _t.commit()
                    odds_connections[idx] = (_c, _c.begin())
                odds_batches_since_commit = 0

        def _flush_odds_batch_parallel(
            _buf: List[Dict[str, Any]],
            upsert_batch_fn: Callable[..., None],
        ) -> None:
            """行数に応じて1本または複数本で並列フラッシュする。"""
            _n = len(_buf)
            if phase != "odds" or _n < _ODDS_PARALLEL_THRESHOLD:
                n_workers = 1
            else:
                n_workers = min(
                    max(2, _n // _ODDS_PARALLEL_THRESHOLD),
                    _ODDS_PARALLEL_MAX_WORKERS,
                )
            if n_workers == 1:
                upsert_batch_fn(
                    self.engine,
                    _buf,
                    self._race_exists_cached,
                    conn=_odds_conn(0),
                )
            else:
                chunk_size = _n // n_workers
                chunks = [
                    _buf[i * chunk_size : (i + 1) * chunk_size]
                    for i in range(n_workers - 1)
                ]
                chunks.append(_buf[(n_workers - 1) * chunk_size :])
                with ThreadPoolExecutor(max_workers=n_workers) as _exec:
                    futures = [
                        _exec.submit(
                            upsert_batch_fn,
                            self.engine,
                            ch,
                            self._race_exists_cached,
                            _odds_conn(i),
                        )
                        for i, ch in enumerate(chunks)
                    ]
                    for f in futures:
                        f.result()

        # phase=races 時: HC/WC（調教）をバッチUPSERT（TrainingBufferで管理）
        training_buf: Optional[TrainingBuffer] = None

        buffer_size = 60000

        def _close_training_stream() -> None:
            """調教バッファをフラッシュし、コミット・クローズする。"""
            nonlocal training_buf
            if training_buf is None:
                return
            try:
                training_buf.close()
            except Exception:
                pass
            finally:
                training_buf = None

        # phase=races または phase=mining 時: DM/TM（マイニング予想）をバッチUPSERT（MiningBufferで管理）
        mining_buf: Optional[MiningBuffer] = None

        def _close_mining_stream() -> None:
            """マイニングバッファをフラッシュし、コミット・クローズする。"""
            nonlocal mining_buf
            if mining_buf is None:
                return
            try:
                mining_buf.close()
            except Exception:
                pass
            finally:
                mining_buf = None

        # phase=races 時: CS（コース）をバッチUPSERT（CoursesBufferで管理）
        courses_buf: Optional[CoursesBuffer] = None

        def _close_courses_stream() -> None:
            """コースバッファをフラッシュし、コミット・クローズする。"""
            nonlocal courses_buf
            if courses_buf is None:
                return
            try:
                courses_buf.close()
            except Exception:
                pass
            finally:
                courses_buf = None

        def _race_in_date_range(
            race_data: Optional[Dict[str, Any]],
            s: Optional[date],
            e: Optional[date],
        ) -> bool:
            """指定期間内のレースなら True。s/e が None または race_data から日付が取れない場合は True（フィルタしない）。"""
            if s is None or e is None or race_data is None:
                return True
            ctx = loaders_races.build_race_context(race_data)
            if ctx is None:
                return True
            _, race_date_str, *_ = ctx
            try:
                race_date_obj = datetime.strptime(race_date_str, "%Y-%m-%d").date()
                return s <= race_date_obj <= e
            except (ValueError, TypeError):
                return True

        def _flush_race_entries(
            race_data: Dict[str, Any], se_list: List[Dict[str, Any]]
        ) -> None:
            """phase=races 時はバッチトランザクション＋DB計測・スタブキャッシュを使う。"""
            nonlocal \
                races_conn_aux, \
                races_trans_aux, \
                races_flush_count_aux, \
                db_elapsed_total
            if phase != "races":
                loaders_races.flush_race_and_entries(self.engine, race_data, se_list)
                return
            if races_conn_aux is None:
                races_conn_aux = self.engine.connect()
                races_trans_aux = races_conn_aux.begin()
            t_db = time.monotonic()
            loaders_races.flush_race_and_entries(
                self.engine,
                race_data,
                se_list,
                conn=races_conn_aux,
            )
            db_elapsed_total += time.monotonic() - t_db
            races_flush_count_aux += 1
            if races_flush_count_aux % _RACES_BATCH_COMMIT_SIZE == 0:
                assert races_trans_aux is not None
                assert races_conn_aux is not None
                races_trans_aux.commit()
                races_trans_aux = races_conn_aux.begin()

        # phase=masters 時: MasterBuffer でバッチ管理（200件ごと UPSERT, 1000件ごとコミット）
        master_buf: Optional[MasterBuffer] = None

        while True:
            try:
                if record_iter is not None:
                    rec = next(record_iter, (0, None, None))
                    t_after_get = time.monotonic()
                else:
                    # レジューム時: 再開ファイル番号の手前まで読み飛ばす
                    if (
                        resume_from_file_index is not None
                        and resume_from_file_index > 1
                        and not skip_done
                        and reading_count == 0
                    ):
                        while reading_count < resume_from_file_index - 1:
                            rec = self.api.jv_gets(buffer_size)
                            ret_skip, _, _ = rec
                            if ret_skip == -1:
                                reading_count += 1
                            elif ret_skip == 0:
                                logger.warning(
                                    "レジューム: EOF に達したためスキップを打ち切り（%s ファイルまで）",
                                    reading_count,
                                )
                                break
                        skip_done = True
                        logger.info(
                            "レジューム: ファイル %s までスキップ済み。ここから処理を開始します。",
                            reading_count + 1,
                        )
                        continue
                    # ネイティブクラッシュ時に「どのファイルを読もうとしたか」をログに残す（ファイル切替時のみ）
                    _log_filename = current_read_filename or "（初回）"
                    if _log_filename != last_logged_read_filename:
                        logger.info("JV-Link読取開始: %s", _log_filename)
                        last_logged_read_filename = _log_filename
                        for _h in logger.handlers:
                            _h.flush()
                    t_before_get = time.monotonic()
                    rec = self.api.jv_gets(buffer_size)
                    t_after_get = time.monotonic()
                    jv_gets_elapsed_file += t_after_get - t_before_get
                return_code, data, filename = rec
                current_read_filename = filename  # 次回ループの「読取開始」ログ用

                if return_code > 0:
                    # 正常にレコードを読み込み
                    if data:
                        # phase=odds では対象外レコードはパースせず読み飛ばし（O5/O6/H6, BR/BN/KS 等, WF/JG）
                        if phase == "odds" and len(data) >= 2:
                            head = data[:2]
                            if head in (
                                b"O5",
                                b"O6",
                                b"H6",
                                b"BR",
                                b"BN",
                                b"KS",
                                b"CH",
                                b"UM",
                                b"CS",
                                b"HC",
                                b"WC",
                                b"RA",
                                b"SE",
                                b"WF",
                                b"JG",
                            ):
                                continue
                        # レコード種別でパース・ルーティング（マスタ時は DIFF/DIFN に応じてフォーマットを指定）
                        t_parse_start = time.monotonic()
                        parsed = parse_record(
                            data,
                            masters_format=masters_format
                            if phase == "masters"
                            else None,
                        )
                        t_parse_end = time.monotonic()
                        if not parsed:
                            continue
                        record_spec = parsed.get("record_spec", "")
                        if phase == "masters" or phase == "races":
                            parse_elapsed_total += t_parse_end - t_parse_start
                        # phase に応じて処理対象外のレコード種別をスキップ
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
                        # phase "masters": DIFN の UM, KS, CH, BN, BR, RC を処理（RA, SE 等はスキップ）
                        if phase == "masters" and record_spec not in (
                            "UM",
                            "KS",
                            "CH",
                            "BN",
                            "BR",
                            "RC",
                        ):
                            continue
                        # マスタ: UM, KS, CH, BN, BR, RC → MasterBuffer で管理
                        if record_spec == "BR":
                            if phase == "masters":
                                if master_buf is None:
                                    master_buf = MasterBuffer(self.engine)
                                t_db_start = time.monotonic()
                                master_buf.add("BR", parsed)
                                db_elapsed_total += time.monotonic() - t_db_start
                            else:
                                loaders_masters.upsert_breeder(self.engine, parsed)
                            record_count += 1
                            record_count_by_spec["BR"] = (
                                record_count_by_spec.get("BR", 0) + 1
                            )
                            if phase == "masters":
                                record_count_in_file += 1
                        elif record_spec == "BN":
                            if phase == "masters":
                                if master_buf is None:
                                    master_buf = MasterBuffer(self.engine)
                                t_db_start = time.monotonic()
                                master_buf.add("BN", parsed)
                                db_elapsed_total += time.monotonic() - t_db_start
                            else:
                                loaders_masters.upsert_owner(self.engine, parsed)
                            record_count += 1
                            record_count_by_spec["BN"] = (
                                record_count_by_spec.get("BN", 0) + 1
                            )
                            if phase == "masters":
                                record_count_in_file += 1
                        elif record_spec == "KS":
                            if phase == "masters":
                                if master_buf is None:
                                    master_buf = MasterBuffer(self.engine)
                                t_db_start = time.monotonic()
                                master_buf.add("KS", parsed)
                                db_elapsed_total += time.monotonic() - t_db_start
                            else:
                                loaders_masters.upsert_jockey(self.engine, parsed)
                            record_count += 1
                            record_count_by_spec["KS"] = (
                                record_count_by_spec.get("KS", 0) + 1
                            )
                            if phase == "masters":
                                record_count_in_file += 1
                        elif record_spec == "CH":
                            if phase == "masters":
                                if master_buf is None:
                                    master_buf = MasterBuffer(self.engine)
                                t_db_start = time.monotonic()
                                master_buf.add("CH", parsed)
                                db_elapsed_total += time.monotonic() - t_db_start
                            else:
                                loaders_masters.upsert_trainer(self.engine, parsed)
                            record_count += 1
                            record_count_by_spec["CH"] = (
                                record_count_by_spec.get("CH", 0) + 1
                            )
                            if phase == "masters":
                                record_count_in_file += 1
                        elif record_spec == "UM":
                            if phase == "masters":
                                if master_buf is None:
                                    master_buf = MasterBuffer(self.engine)
                                t_db_start = time.monotonic()
                                master_buf.add("UM", parsed)
                                db_elapsed_total += time.monotonic() - t_db_start
                            else:
                                loaders_masters.upsert_horse(self.engine, parsed)
                            record_count += 1
                            record_count_by_spec["UM"] = (
                                record_count_by_spec.get("UM", 0) + 1
                            )
                            if phase == "masters":
                                record_count_in_file += 1
                        elif record_spec == "RC":
                            if phase == "masters":
                                if master_buf is None:
                                    master_buf = MasterBuffer(self.engine)
                                t_db_start = time.monotonic()
                                master_buf.add("RC", parsed)
                                db_elapsed_total += time.monotonic() - t_db_start
                            record_count += 1
                            record_count_by_spec["RC"] = (
                                record_count_by_spec.get("RC", 0) + 1
                            )
                            if phase == "masters":
                                record_count_in_file += 1
                        elif record_spec == "CS":
                            if phase == "races":
                                if courses_buf is None:
                                    courses_buf = CoursesBuffer(self.engine)
                                t_db_start = time.monotonic()
                                courses_buf.add(parsed)
                                db_elapsed_total += time.monotonic() - t_db_start
                            else:
                                self._upsert_course(parsed)
                            record_count += 1
                            record_count_by_spec["CS"] = (
                                record_count_by_spec.get("CS", 0) + 1
                            )
                            if phase == "masters":
                                record_count_in_file += 1
                        elif record_spec == "HC":
                            if phase == "races":
                                if training_buf is None:
                                    training_buf = TrainingBuffer(self.engine)
                                t_db_start = time.monotonic()
                                training_buf.add(parsed)
                                db_elapsed_total += time.monotonic() - t_db_start
                            record_count += 1
                            record_count_by_spec["HC"] = (
                                record_count_by_spec.get("HC", 0) + 1
                            )
                        elif record_spec == "WC":
                            if phase == "races":
                                if training_buf is None:
                                    training_buf = TrainingBuffer(self.engine)
                                t_db_start = time.monotonic()
                                training_buf.add(parsed)
                                db_elapsed_total += time.monotonic() - t_db_start
                            record_count += 1
                            record_count_by_spec["WC"] = (
                                record_count_by_spec.get("WC", 0) + 1
                            )
                        elif record_spec == "DM":
                            if phase == "races" or phase == "mining":
                                entries = parsed.get("entries") or []
                                if entries:
                                    if mining_buf is None:
                                        mining_buf = MiningBuffer(self.engine)
                                    t_db_start = time.monotonic()
                                    mining_buf.extend_dm(entries)
                                    db_elapsed_total += time.monotonic() - t_db_start
                                record_count += 1
                                record_count_by_spec["DM"] = (
                                    record_count_by_spec.get("DM", 0) + 1
                                )
                        elif record_spec == "TM":
                            if phase == "races" or phase == "mining":
                                entries = parsed.get("entries") or []
                                if entries:
                                    if mining_buf is None:
                                        mining_buf = MiningBuffer(self.engine)
                                    t_db_start = time.monotonic()
                                    mining_buf.extend_tm(entries)
                                    db_elapsed_total += time.monotonic() - t_db_start
                                record_count += 1
                                record_count_by_spec["TM"] = (
                                    record_count_by_spec.get("TM", 0) + 1
                                )
                        elif record_spec == "O1":
                            # O1: 単勝・複勝・枠連の確定値は odds に、単勝の履歴は odds_win_history に投入
                            o1_rows = parsed.get("rows") or []
                            for row in o1_rows:
                                if (
                                    row.get("odds_type") == "win"
                                    and row.get("race_date")
                                    and row.get("announcement_time")
                                ):
                                    odds_timeseries_buffer.append(row)
                                    odds_win_history_rows_in_file += 1
                                odds_buffer.append(
                                    row
                                )  # 単複枠の確定値（最後の値が UPSERT で残る）
                                odds_rows_in_file += 1
                            if len(odds_timeseries_buffer) >= BATCH_SIZE:
                                _buf = odds_timeseries_buffer
                                _n = len(_buf)
                                _t0 = time.monotonic()
                                _flush_odds_batch_parallel(
                                    _buf,
                                    loaders_odds.upsert_odds_win_history_batch,
                                )
                                _el = time.monotonic() - _t0
                                if phase == "odds" and _el > 1.0:
                                    logger.debug(
                                        "odds_win_history batch %s rows in %s",
                                        _n,
                                        _format_elapsed(_el),
                                    )
                                odds_timeseries_buffer.clear()
                                _odds_after_batch()
                            if len(odds_buffer) >= BATCH_SIZE:
                                _buf = odds_buffer
                                _n = len(_buf)
                                _t0 = time.monotonic()
                                _flush_odds_batch_parallel(
                                    _buf,
                                    loaders_odds.upsert_odds_batch,
                                )
                                _el = time.monotonic() - _t0
                                if phase == "odds" and _el > 1.0:
                                    logger.debug(
                                        "odds batch %s rows in %s",
                                        _n,
                                        _format_elapsed(_el),
                                    )
                                odds_buffer.clear()
                                _odds_after_batch()
                            record_count += 1
                            record_count_by_spec["O1"] = (
                                record_count_by_spec.get("O1", 0) + 1
                            )
                        elif record_spec in ("O2", "O3", "O4"):
                            # O2〜O4: 馬連・ワイド・馬単の確定値（事後情報）を odds に保存（BATCH_SIZE 到達時のみフラッシュ）
                            o2o4_rows = parsed.get("rows") or []
                            odds_rows_in_file += len(o2o4_rows)
                            for row in o2o4_rows:
                                odds_buffer.append(row)
                            if len(odds_buffer) >= BATCH_SIZE:
                                _buf = odds_buffer
                                _n = len(_buf)
                                _t0 = time.monotonic()
                                _flush_odds_batch_parallel(
                                    _buf,
                                    loaders_odds.upsert_odds_batch,
                                )
                                _el = time.monotonic() - _t0
                                if phase == "odds" and _el > 1.0:
                                    logger.debug(
                                        "odds batch %s rows in %s",
                                        _n,
                                        _format_elapsed(_el),
                                    )
                                odds_buffer.clear()
                                _odds_after_batch()
                            record_count += 1
                            record_count_by_spec[record_spec] = (
                                record_count_by_spec.get(record_spec, 0) + 1
                            )
                        elif record_spec == "HR":
                            # HR: 払戻フル保持 → payouts（的中・回収率シミュレーション）
                            hr_rows = parsed.get("rows") or []
                            payout_rows_in_file += len(hr_rows)
                            for row in hr_rows:
                                payout_buffer.append(row)
                            if len(payout_buffer) >= BATCH_SIZE:
                                loaders_odds.upsert_payout_batch(
                                    self.engine,
                                    payout_buffer,
                                    self._race_exists_cached,
                                    conn=_odds_conn(0),
                                )
                                payout_buffer.clear()
                                _odds_after_batch()
                            record_count += 1
                            record_count_by_spec["HR"] = (
                                record_count_by_spec.get("HR", 0) + 1
                            )
                        elif record_spec == "H1":
                            # H1: 票数 → ticket_counts（大口検知の主役）
                            h1_rows = parsed.get("rows") or []
                            ticket_count_rows_in_file += len(h1_rows)
                            for row in h1_rows:
                                ticket_count_buffer.append(row)
                            if len(ticket_count_buffer) >= BATCH_SIZE:
                                loaders_odds.upsert_ticket_count_batch(
                                    self.engine,
                                    ticket_count_buffer,
                                    self._race_exists_cached,
                                    conn=_odds_conn(0),
                                )
                                ticket_count_buffer.clear()
                                _odds_after_batch()
                            record_count += 1
                            record_count_by_spec["H1"] = (
                                record_count_by_spec.get("H1", 0) + 1
                            )
                        elif record_spec == "RA":
                            # RA バイト長の確認（985 未満だと distance, track_cd 等が null になる）
                            if len(data) < 985:
                                logger.warning(
                                    "RA record length %d < 985, extended fields "
                                    "(distance, track_cd, weather_cd, etc.) will be null",
                                    len(data),
                                )
                            else:
                                logger.debug("RA record length: %d", len(data))
                            if courses:
                                jyo_cd = parsed.get("race_id", {}).get("jyo_cd", "")
                                if jyo_cd not in courses:
                                    buffer_race_data = None
                                    buffer_se_list.clear()
                                    continue
                            # 前のレースがあれば race + race_entries をフラッシュ（races は flush 時のみ書き込む）
                            # 指定期間外のレースは保存しない（end_date を効かせる）
                            if buffer_race_data is not None:
                                if _race_in_date_range(
                                    buffer_race_data, start_date, end_date
                                ):
                                    _flush_race_entries(
                                        buffer_race_data, buffer_se_list
                                    )
                                    record_count += 1 + len(buffer_se_list)
                            buffer_race_data = parsed
                            buffer_se_list.clear()
                            record_count_by_spec["RA"] = (
                                record_count_by_spec.get("RA", 0) + 1
                            )
                        elif record_spec == "SE":
                            se_race_id = loaders_common.race_id_string_from_dict(
                                parsed.get("race_id")
                            )
                            if not se_race_id:
                                continue
                            if buffer_race_data is not None:
                                buf_race_id = loaders_common.race_id_string_from_dict(
                                    buffer_race_data.get("race_id")
                                )
                                if buf_race_id == se_race_id:
                                    buffer_se_list.append(parsed)
                                    record_count_by_spec["SE"] = (
                                        record_count_by_spec.get("SE", 0) + 1
                                    )
                                else:
                                    # 指定期間外のレースは保存しない（end_date を効かせる）
                                    if _race_in_date_range(
                                        buffer_race_data,
                                        start_date,
                                        end_date,
                                    ):
                                        _flush_race_entries(
                                            buffer_race_data,
                                            buffer_se_list,
                                        )
                                        record_count += 1 + len(buffer_se_list)
                                    buffer_race_data = (
                                        loaders_races.minimal_race_data_from_se(parsed)
                                    )
                                    buffer_se_list = [parsed]
                            else:
                                buffer_race_data = (
                                    loaders_races.minimal_race_data_from_se(parsed)
                                )
                                buffer_se_list = [parsed]

                elif return_code == -1:
                    # ファイルの切替（phase=odds 時: 直前ファイルの投入行数をログ）
                    if phase == "odds" and (
                        odds_rows_in_file > 0
                        or odds_win_history_rows_in_file > 0
                        or payout_rows_in_file > 0
                        or ticket_count_rows_in_file > 0
                    ):
                        logger.debug(
                            "  1ファイル内 投入行数: odds=%s, odds_win_history=%s, payouts=%s, ticket_counts=%s",
                            odds_rows_in_file,
                            odds_win_history_rows_in_file,
                            payout_rows_in_file,
                            ticket_count_rows_in_file,
                        )
                    record_count_in_file = 0
                    odds_rows_in_file = 0
                    odds_win_history_rows_in_file = 0
                    payout_rows_in_file = 0
                    ticket_count_rows_in_file = 0
                    reading_count += 1
                    if progress_key and progress_run_info is not None:
                        file_index_key = progress_file_index_key or "last_file_index"
                        _save_progress_run(
                            progress_key,
                            {
                                **progress_run_info,
                                file_index_key: reading_count,
                                "last_filename": filename or "",
                                "updated_at": datetime.now().isoformat(),
                            },
                        )
                    jv_gets_total_phase += jv_gets_elapsed_file
                    elapsed_file = time.monotonic() - last_file_at
                    parse_plus_db_elapsed = max(
                        0.0, elapsed_file - jv_gets_elapsed_file
                    )
                    pct_jv = (
                        100.0 * jv_gets_elapsed_file / elapsed_file
                        if elapsed_file > 0
                        else 0.0
                    )
                    pct_parse_db = (
                        100.0 * parse_plus_db_elapsed / elapsed_file
                        if elapsed_file > 0
                        else 0.0
                    )
                    logger.debug(
                        "（phase=%s）1ファイル分: 合計 %s",
                        phase,
                        _format_elapsed(elapsed_file),
                    )
                    logger.debug(
                        "  JV-Link読取 %s (%.1f%%), パース+DB %s (%.1f%%)",
                        _format_elapsed(jv_gets_elapsed_file),
                        pct_jv,
                        _format_elapsed(parse_plus_db_elapsed),
                        pct_parse_db,
                    )
                    logger.debug(
                        "  累計 %s ファイル %s レコード",
                        reading_count,
                        record_count,
                    )
                    last_file_at = time.monotonic()
                    jv_gets_elapsed_file = 0.0
                    elapsed_sec = time.monotonic() - phase_started_at
                    rate_per_sec = (
                        record_count / elapsed_sec if elapsed_sec > 0 else 0.0
                    )
                    if total_record_count is not None:
                        logger.info(
                            "（phase=%s）進捗: %s/%s ファイル, %s/%s レコード（%.1f 件/秒）",
                            phase,
                            reading_count,
                            readcount,
                            record_count,
                            total_record_count,
                            rate_per_sec,
                        )
                    else:
                        logger.info(
                            "（phase=%s）進捗: %s/%s ファイル, %s レコード処理済み（%.1f 件/秒）",
                            phase,
                            reading_count,
                            readcount,
                            record_count,
                            rate_per_sec,
                        )
                    if filename:
                        logger.debug("ファイル切替: %s", filename)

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
                            _clear_progress_run(progress_key)
                            logger.info("レジューム用進捗をクリアしました（正常完了）")
                    jv_gets_total_phase += jv_gets_elapsed_file
                    elapsed_file = time.monotonic() - last_file_at
                    parse_plus_db_elapsed = max(
                        0.0, elapsed_file - jv_gets_elapsed_file
                    )
                    pct_jv = (
                        100.0 * jv_gets_elapsed_file / elapsed_file
                        if elapsed_file > 0
                        else 0.0
                    )
                    pct_parse_db = (
                        100.0 * parse_plus_db_elapsed / elapsed_file
                        if elapsed_file > 0
                        else 0.0
                    )
                    logger.debug(
                        "（phase=%s）最終ファイル分: 合計 %s",
                        phase,
                        _format_elapsed(elapsed_file),
                    )
                    logger.debug(
                        "  JV-Link読取 %s (%.1f%%), パース+DB %s (%.1f%%)",
                        _format_elapsed(jv_gets_elapsed_file),
                        pct_jv,
                        _format_elapsed(parse_plus_db_elapsed),
                        pct_parse_db,
                    )
                    logger.debug("  累計 %s レコード", record_count)
                    if buffer_race_data is not None:
                        if _race_in_date_range(buffer_race_data, start_date, end_date):
                            _flush_race_entries(
                                buffer_race_data,
                                buffer_se_list,
                            )
                            record_count += 1 + len(buffer_se_list)
                    # phase=races 時: バッチトランザクションをコミット・クローズ
                    if phase == "races" and races_conn_aux is not None:
                        try:
                            if races_trans_aux is not None:
                                races_trans_aux.commit()
                        except Exception:
                            if races_trans_aux is not None:
                                races_trans_aux.rollback()
                            raise
                        finally:
                            races_conn_aux.close()
                            races_conn_aux = None
                            races_trans_aux = None
                    # odds フェーズ: 残りバッファをフラッシュし、接続をコミット・クローズ
                    odds_conn_final = _odds_conn(0) if odds_connections else None
                    if odds_buffer:
                        loaders_odds.upsert_odds_batch(
                            self.engine,
                            odds_buffer,
                            self._race_exists_cached,
                            conn=odds_conn_final,
                        )
                        odds_buffer.clear()
                    if odds_timeseries_buffer:
                        loaders_odds.upsert_odds_win_history_batch(
                            self.engine,
                            odds_timeseries_buffer,
                            self._race_exists_cached,
                            conn=odds_conn_final,
                        )
                        odds_timeseries_buffer.clear()
                    if payout_buffer:
                        loaders_odds.upsert_payout_batch(
                            self.engine,
                            payout_buffer,
                            self._race_exists_cached,
                            conn=odds_conn_final,
                        )
                        payout_buffer.clear()
                    if ticket_count_buffer:
                        loaders_odds.upsert_ticket_count_batch(
                            self.engine,
                            ticket_count_buffer,
                            self._race_exists_cached,
                            conn=odds_conn_final,
                        )
                        ticket_count_buffer.clear()
                    if odds_connections:
                        try:
                            for _c, _t in odds_connections:
                                _t.commit()
                        except Exception:
                            for _c, _t in odds_connections:
                                try:
                                    _t.rollback()
                                except Exception:
                                    pass
                            raise
                        finally:
                            for _c, _t in odds_connections:
                                _c.close()
                            odds_connections.clear()
                    # phase=races 時: 調教・コース・マイニングをフラッシュしてからコミット・クローズ
                    if phase == "races":
                        _close_training_stream()
                        _close_courses_stream()
                        _close_mining_stream()
                        # interval_days（前走からの日数）を一括計算
                        self._update_interval_days()
                        # 派生カラム（4コーナー順位率・スピード指数）を一括計算
                        self._update_post_pace_position_4c_ratio()
                        self._update_post_speed_figure()
                    # phase=mining 時: マイニングのみフラッシュしてからコミット・クローズ
                    elif phase == "mining":
                        _close_mining_stream()
                    # キャッシュクリア
                    self._clear_race_id_cache()
                    self._log_bottleneck_summary(
                        phase,
                        phase_started_at,
                        jv_gets_total_phase,
                        parse_elapsed=parse_elapsed_total
                        if phase in ("masters", "races")
                        else None,
                        db_elapsed=db_elapsed_total
                        if phase in ("masters", "races")
                        else None,
                    )
                    # 処理・保存サマリ: レコード種別ごとの件数と保存先
                    if record_count_by_spec:
                        logger.info(
                            "処理・保存サマリ（データ種別=%s, phase=%s）:",
                            dataspec_label,
                            phase,
                        )
                        for spec in sorted(record_count_by_spec.keys()):
                            n = record_count_by_spec[spec]
                            target = _RECORD_SPEC_TO_SAVE_TARGET.get(spec, "（未対応）")
                            logger.info(
                                "  %s → %s %s件",
                                spec,
                                target,
                                n,
                            )
                    # 監査用: ロード完了時の件数を進捗に保存（Run vs DB 照合に利用）
                    if (
                        progress_key
                        and progress_run_info is not None
                        and record_count_by_spec
                    ):
                        _save_progress_run(
                            progress_key,
                            {
                                **progress_run_info,
                                "record_count_by_spec": record_count_by_spec,
                                "completed_at": datetime.now().isoformat(),
                            },
                        )
                    phase_elapsed = time.monotonic() - phase_started_at
                    if total_record_count is not None:
                        logger.info(
                            "データ読み込み完了（phase=%s）: %s/%s ファイル, %s/%s レコード（%s）",
                            phase,
                            reading_count,
                            readcount,
                            record_count,
                            total_record_count,
                            _format_elapsed(phase_elapsed),
                        )
                    else:
                        logger.info(
                            "データ読み込み完了（phase=%s）: %s/%s ファイル, %s レコード（%s）",
                            phase,
                            reading_count,
                            readcount,
                            record_count,
                            _format_elapsed(phase_elapsed),
                        )
                    # phase=masters: 残りバッファをフラッシュしてからコミット・クローズ
                    if master_buf is not None:
                        try:
                            master_buf.close()
                        except Exception:
                            pass
                        finally:
                            master_buf = None
                    break

                else:
                    # エラー
                    raise RuntimeError(f"JVGetsエラー: {return_code}")

            except Exception as e:
                if master_buf is not None:
                    try:
                        master_buf.close()
                    except Exception:
                        pass
                    finally:
                        master_buf = None
                logger.error(f"データ読み込みエラー: {e}")
                raise

    def _race_exists(self, conn: Any, race_id: str) -> bool:
        """races に race_id が存在するか."""
        row = conn.execute(
            text("SELECT 1 FROM races WHERE race_id = :race_id"),
            {"race_id": race_id},
        ).fetchone()
        return row is not None

    def _race_exists_cached(self, conn: Any, race_id: str) -> bool:
        """races に race_id が存在するか（キャッシュ付き・並列時は Lock で保護）。"""
        with self._race_id_cache_lock:
            if race_id in self._race_id_cache:
                return True
        exists = self._race_exists(conn, race_id)
        if exists:
            with self._race_id_cache_lock:
                self._race_id_cache.add(race_id)
        return exists

    def _clear_race_id_cache(self) -> None:
        """race_id キャッシュをクリア."""
        self._race_id_cache.clear()

    def _update_interval_days(self) -> None:
        """
        race_entries.interval_days（前走からの日数）を一括計算して更新する.

        前走の定義: 同一馬・対象レースより前のレースのうち、
        post_final_position IS NOT NULL または exception_cd IN ('4','5','6') のもの。
        出走取消・除外（exception_cd IN ('1','2','3')）は前走に含めない。
        """
        logger.info("interval_days（前走からの日数）の一括計算を開始しています")
        with self.engine.begin() as conn:
            # 相関サブクエリだと行数分の評価で重いため、
            # ウィンドウ関数で「直前の有効前走日」を一括計算してから UPDATE する
            result = conn.execute(
                text("""
                    WITH with_prev AS (
                        SELECT horse_cd, race_date,
                            MAX(race_date) FILTER (
                                WHERE post_final_position IS NOT NULL
                                   OR exception_cd IN ('4', '5', '6')
                            ) OVER (
                                PARTITION BY horse_cd
                                ORDER BY race_date
                                ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
                            ) AS prev_race_date
                        FROM race_entries
                    )
                    UPDATE race_entries re
                    SET interval_days = (re.race_date - p.prev_race_date)::INTEGER
                    FROM with_prev p
                    WHERE re.horse_cd = p.horse_cd
                      AND re.race_date = p.race_date
                      AND re.interval_days IS NULL
                      AND p.prev_race_date IS NOT NULL
                """)
            )
            if result.rowcount and result.rowcount > 0:
                logger.info("interval_days を %s 件更新しました", result.rowcount)

    def _update_post_pace_position_4c_ratio(self) -> None:
        """
        race_entries.post_pace_position_4c_ratio（4コーナー順位率）を一括計算して更新する.

        定義: docs/database/50-ml-features.md
        """
        logger.info("post_pace_position_4c_ratio の一括計算を開始しています")
        with self.engine.begin() as conn:
            result = conn.execute(
                text("""
                    UPDATE race_entries re
                    SET post_pace_position_4c_ratio =
                        CASE
                            WHEN re.post_position_4c IS NOT NULL AND r.starter_count > 1
                            THEN (re.post_position_4c - 1)::DECIMAL / (r.starter_count - 1)
                            WHEN re.post_position_4c IS NOT NULL AND r.starter_count = 1
                            THEN 0
                            ELSE NULL
                        END
                    FROM races r
                    WHERE re.race_id = r.race_id
                      AND re.post_pace_position_4c_ratio IS NULL
                      AND re.post_position_4c IS NOT NULL
                """)
            )
            if result.rowcount and result.rowcount > 0:
                logger.info(
                    "post_pace_position_4c_ratio を %s 件更新しました", result.rowcount
                )

    def _update_post_speed_figure(self) -> None:
        """
        race_entries.post_speed_figure（スピード指数）を一括計算して更新する.

        定義: docs/database/50-ml-features.md
        """
        logger.info("post_speed_figure の一括計算を開始しています")
        with self.engine.begin() as conn:
            result = conn.execute(
                text("""
                    UPDATE race_entries re
                    SET post_speed_figure = (
                        CASE
                            WHEN r.distance <= 1200 THEN 70.0
                            WHEN r.distance <= 1600 THEN 95.0
                            WHEN r.distance <= 2000 THEN 120.0
                            WHEN r.distance <= 2400 THEN 145.0
                            ELSE 170.0
                        END
                        - re.post_time_sec
                        + (r.distance - 1600) * 0.06
                        + CASE r.track_condition_cd
                            WHEN '1' THEN 0
                            WHEN '2' THEN -1
                            WHEN '3' THEN -2
                            WHEN '4' THEN -3
                            ELSE 0
                          END
                    ) * -1 + 80
                    FROM races r
                    WHERE re.race_id = r.race_id
                      AND re.post_speed_figure IS NULL
                      AND re.post_time_sec IS NOT NULL
                """)
            )
            if result.rowcount and result.rowcount > 0:
                logger.info("post_speed_figure を %s 件更新しました", result.rowcount)

    def _upsert_training_record(self, data: Dict[str, Any]) -> None:
        """training_records を UPSERT（キー: horse_cd, training_date, training_time, course_type）。馬が未登録の場合はゴーストで挿入する。"""
        horse_cd = data.get("horse_cd")
        training_date = data.get("training_date")
        training_time = data.get("training_time")
        course_type = data.get("course_type")
        if not horse_cd or not training_date or not course_type:
            return
        lap_times_raw = data.get("lap_times")
        lap_times_json: Optional[str] = None
        if isinstance(lap_times_raw, list):
            lap_times_json = json.dumps(lap_times_raw)
        training_timestamp = None
        if training_date and training_time and len(training_time) >= 4:
            try:
                h, m = int(training_time[:2]), int(training_time[2:4])
                if 0 <= h <= 23 and 0 <= m <= 59:
                    training_timestamp = datetime.strptime(
                        f"{training_date} {h:02d}:{m:02d}:00", "%Y-%m-%d %H:%M:%S"
                    )
            except (ValueError, TypeError):
                pass
        with self.engine.begin() as conn:
            row = conn.execute(
                text("SELECT 1 FROM horses WHERE horse_cd = :cd"),
                {"cd": horse_cd},
            ).fetchone()
            if not row:
                conn.execute(
                    text("""
                        INSERT INTO horses (horse_cd, horse_name, is_stub)
                        VALUES (:horse_cd, :horse_name, TRUE)
                        ON CONFLICT (horse_cd) DO NOTHING
                    """),
                    {"horse_cd": horse_cd, "horse_name": horse_cd},
                )
            conn.execute(
                text("""
                    INSERT INTO training_records (
                        horse_cd, training_date, training_time, training_timestamp,
                        training_center_type, course_type, track_direction,
                        lap_times, furlong_4_time, lap_1_time, source_type
                    ) VALUES (
                        :horse_cd, :training_date, :training_time, :training_timestamp,
                        :training_center_type, :course_type, :track_direction,
                        CAST(:lap_times AS JSONB), :furlong_4_time, :lap_1_time, :source_type
                    )
                    ON CONFLICT (horse_cd, training_date, training_time, course_type)
                    DO UPDATE SET
                        training_timestamp = EXCLUDED.training_timestamp,
                        training_center_type = EXCLUDED.training_center_type,
                        track_direction = EXCLUDED.track_direction,
                        lap_times = EXCLUDED.lap_times,
                        furlong_4_time = EXCLUDED.furlong_4_time,
                        lap_1_time = EXCLUDED.lap_1_time,
                        source_type = EXCLUDED.source_type,
                        updated_at = CURRENT_TIMESTAMP
                """),
                {
                    "horse_cd": horse_cd,
                    "training_date": training_date,
                    "training_time": training_time,
                    "training_timestamp": training_timestamp,
                    "training_center_type": data.get("training_center_type"),
                    "course_type": course_type,
                    "track_direction": data.get("track_direction"),
                    "lap_times": lap_times_json,
                    "furlong_4_time": data.get("furlong_4_time"),
                    "lap_1_time": data.get("lap_1_time"),
                    "source_type": data.get("source_type"),
                },
            )

    def _upsert_course(self, data: Dict[str, Any]) -> None:
        """courses を UPSERT（キー: course_cd, track_cd, distance）。"""
        course_cd = data.get("course_cd")
        track_cd = data.get("track_cd")
        distance = data.get("distance")
        if not course_cd or not track_cd or distance is None:
            return
        try:
            distance_int = int(distance)
        except (TypeError, ValueError):
            return
        modification_date = data.get("modification_date")
        course_description = data.get("course_description")
        with self.engine.begin() as conn:
            conn.execute(
                text("""
                    INSERT INTO courses (
                        course_cd, track_cd, distance,
                        modification_date, course_description
                    ) VALUES (
                        :course_cd, :track_cd, :distance,
                        :modification_date, :course_description
                    )
                    ON CONFLICT (course_cd, track_cd, distance) DO UPDATE SET
                        modification_date = EXCLUDED.modification_date,
                        course_description = EXCLUDED.course_description,
                        updated_at = CURRENT_TIMESTAMP
                """),
                {
                    "course_cd": course_cd,
                    "track_cd": track_cd,
                    "distance": distance_int,
                    "modification_date": modification_date,
                    "course_description": course_description,
                },
            )
