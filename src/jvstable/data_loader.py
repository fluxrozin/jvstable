"""データ取得・加工・保存のメインモジュール."""

import logging
import threading
import time
from datetime import date, timedelta, timezone
from typing import Any, Dict, List, Literal, Optional

from sqlalchemy import text
from sqlalchemy.engine import Engine

from jvstable.core.models import ReadAndSaveOptions
from jvstable.core.retry import with_retry
from jvstable.infra import JRAVanAPI
from jvstable.infra.database import (
    create_engine_from_env,
    get_etl_watermark,
    get_max_race_date,
)
from jvstable.orchestration.buffers import (
    CoursesBuffer,
    TrainingBuffer,
)
from jvstable.orchestration.constants import (
    JV_GETS_BUFFER_SIZE,
)
from jvstable.orchestration.metrics import (
    emit_phase_metrics as _emit_phase_metrics,
)
from jvstable.orchestration.metrics import (
    format_elapsed as _format_elapsed,
)
from jvstable.orchestration.phase_loaders import (
    ExecutionContext,
    LoadConfig,
    load_masters_phase,
    load_mining_phase,
    load_odds_phase,
    load_races_phase,
)
from jvstable.orchestration.progress import (
    get_progress_key as _get_progress_key,
)
from jvstable.orchestration.progress import (
    load_progress as _load_progress,
)
from jvstable.parsers import parse_record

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

    def _compute_fromtime_masters(self) -> str:
        """増分取得時に masters フェーズ用の fromtime を計算する.

        Returns:
            fromtime 文字列（YYYYMMDDhhmmss 形式）

        Raises:
            ValueError: DB に etl_watermark がない場合
        """
        with self.engine.connect() as conn:
            last_fetched = get_etl_watermark(conn, "masters")
        if last_fetched is None:
            raise ValueError("初回は --incremental なしで実行してください。")
        # JV-Link の fromtime は YYYYMMDDhhmmss。JST で渡す。
        jst = timezone(timedelta(hours=9))
        return last_fetched.astimezone(jst).strftime("%Y%m%d%H%M%S")

    def _resolve_incremental_start_date(self, start_date: date) -> date:
        """増分取得時に races/odds/mining フェーズの開始日を解決する.

        Args:
            start_date: 元の開始日（フォールバック用、実際には使われない）

        Returns:
            解決された開始日（races.date の MAX）

        Raises:
            ValueError: DB にレースデータがない場合
        """
        with self.engine.connect() as conn:
            max_date = get_max_race_date(conn)
        if max_date is None:
            raise ValueError("初回は --incremental なしで実行してください。")
        return max_date  # MAX の日を含めて再取得

    def _prepare_load_config(
        self,
        start_date: date,
        end_date: date,
        phase: Literal["masters", "races", "odds", "mining"],
        courses: Optional[List[str]],
        use_setup_for_race: bool,
        incremental: bool,
    ) -> LoadConfig:
        """ロード設定を準備する.

        Args:
            start_date: 開始日
            end_date: 終了日
            phase: 処理フェーズ
            courses: 競馬場コードのリスト
            use_setup_for_race: セットアップデータを使用するか
            incremental: 増分取得か

        Returns:
            LoadConfig: ロード設定

        Raises:
            ValueError: incremental 指定時に DB にデータがない場合
        """
        actual_start_date = start_date
        fromtime_masters = ""

        if incremental:
            if phase == "masters":
                fromtime_masters = self._compute_fromtime_masters()
            else:
                actual_start_date = self._resolve_incremental_start_date(start_date)

        # JV-Link の fromtime は「指定時刻より後」のデータのみ返す（指定日を含まない）解釈のため、
        # 開始日を含めるには前日 00:00:00 を指定する。増分時 phase=masters は上で fromtime_masters を算出済み。
        if incremental and phase == "masters":
            fromtime = fromtime_masters
        else:
            fromtime = (actual_start_date - timedelta(days=1)).strftime(
                "%Y%m%d"
            ) + "000000"

        # RACE 用: 終了日まで含めるため YYYYMMDDhhmmss-YYYYMMDDhhmmss の範囲形式を使う。
        race_fromtime = fromtime + "-" + end_date.strftime("%Y%m%d") + "235959"

        # 初回構築時は option=4（セットアップ）で全履歴を一括取得。通常更新は option=1 で指定期間のみ。
        option = 4 if use_setup_for_race else 1

        # 実行時コンテキスト（コールバック群）を作成
        ctx = ExecutionContext(
            read_and_save_data=self._read_and_save_data,
            wait_for_download=self._wait_for_download,
            load_auxiliary_streams=self._load_auxiliary_streams,
            race_exists_cached=self._race_exists_cached,
        )

        return LoadConfig(
            engine=self.engine,
            api=self.api,
            start_date=actual_start_date,
            end_date=end_date,
            phase=phase,
            courses=courses,
            use_setup=use_setup_for_race,
            incremental=incremental,
            fromtime=fromtime,
            fromtime_masters=fromtime_masters,
            race_fromtime=race_fromtime,
            option=option,
            ctx=ctx,
        )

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

        # 設定の準備（incremental チェック、fromtime 計算など）
        config = self._prepare_load_config(
            start_date=start_date,
            end_date=end_date,
            phase=phase,
            courses=courses,
            use_setup_for_race=use_setup_for_race,
            incremental=incremental,
        )

        # 取得対象の説明（ログ用）
        if phase == "masters":
            target_desc = "データ種別 DIFF→DIFN, レコード種別 UM/KS/CH/BN/BR → horses/jockeys/trainers/owners/breeders"
        elif phase == "races":
            target_desc = None  # 取得対象は2行で出力する
        else:
            target_desc = "データ種別 RACE, レコード種別 O1～O4/HR/H1 等 → odds/payouts/ticket_counts"
        logger.info(
            "データ取得開始: %s ～ %s（phase=%s, option=%s%s）",
            config.start_date,
            config.end_date,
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
            if phase == "masters":
                return load_masters_phase(config, started_at)

            return_code, readcount, downloadcount, lastfiletimestamp = with_retry(
                lambda: self.api.jv_open(
                    dataspec="RACE",
                    fromtime=config.race_fromtime,
                    option=config.option,
                ),
                should_retry=lambda r: r[0] != 0,
                delays=(1.0, 2.0, 4.0),
            )

            if readcount == 0:
                logger.warning("該当するデータがありません（データ種別=RACE）")
                elapsed = time.monotonic() - started_at
                progress_key = _get_progress_key(
                    config.start_date,
                    config.end_date,
                    phase=phase,
                    use_setup=config.use_setup,
                )
                runs = _load_progress()
                rcs = runs.get(progress_key, {}).get("record_count_by_spec") or {}
                return _emit_phase_metrics(
                    phase,
                    elapsed,
                    config.start_date,
                    config.end_date,
                    config.incremental,
                    rcs,
                )

            if phase == "races":
                return load_races_phase(
                    config, started_at, readcount, downloadcount, lastfiletimestamp
                )

            if phase == "odds":
                return load_odds_phase(
                    config, started_at, readcount, downloadcount, lastfiletimestamp
                )

            if phase == "mining":
                return load_mining_phase(config, started_at)

            # 未知のフェーズ（到達しないはず）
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

    def _process_auxiliary_stream(
        self,
        dataspec: str,
        record_spec: str,
        fromtime_aux: str,
        option: int,
    ) -> int:
        """1 つの補助ストリーム（COMM/SLOP/WOOD）を処理する.

        Args:
            dataspec: データ種別（COMM, SLOP, WOOD）
            record_spec: レコード種別（CS, HC, WC）
            fromtime_aux: fromtime 文字列
            option: JV-Link オプション

        Returns:
            処理件数。エラー時やデータなし時は 0。
        """
        save_target = "courses" if record_spec == "CS" else "training_records"
        use_training_batch = record_spec in ("HC", "WC")
        use_courses_batch = record_spec == "CS"
        count = 0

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
                return 0
            logger.info(
                "読み込み・処理開始: データ種別=%s, ファイル数=%s（ダウンロード=%s）",
                dataspec,
                readcount,
                downloadcount,
            )
            if downloadcount > 0:
                self._wait_for_download(downloadcount)
            # バッファクラスを使用（TrainingBuffer / CoursesBuffer）
            training_buf: Optional[TrainingBuffer] = None
            courses_buf: Optional[CoursesBuffer] = None
            if use_training_batch:
                training_buf = TrainingBuffer(self.engine)
            if use_courses_batch:
                courses_buf = CoursesBuffer(self.engine)
            try:
                while True:
                    rec = self.api.jv_gets(JV_GETS_BUFFER_SIZE)
                    ret, data, _ = rec
                    if ret == 0:
                        break
                    if ret == -1:
                        continue
                    if ret < 0:
                        raise RuntimeError(f"JVGetsエラー: {ret}")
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
        return count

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
        """
        # option 3 or 4: セットアップ＝コース情報全件／調教全件。単一点 fromtime を用いる。
        if option in (3, 4):
            fromtime_aux = (
                start_date.strftime("%Y%m%d") + "000000"
                if start_date is not None
                else "00000000000000"
            )
        else:
            fromtime_aux = fromtime

        # COMM (CS), SLOP (HC), WOOD (WC) の順に処理
        self._process_auxiliary_stream("COMM", "CS", fromtime_aux, option)
        self._process_auxiliary_stream("SLOP", "HC", fromtime_aux, option)
        self._process_auxiliary_stream("WOOD", "WC", fromtime_aux, option)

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

    def _read_and_save_data(
        self,
        options: "ReadAndSaveOptions",
    ) -> None:
        """
        データを読み込んで保存.

        Args:
            options: 読み込み・保存オプション（ReadAndSaveOptions dataclass）
        """
        from jvstable.orchestration.read_loop import run_read_loop

        run_read_loop(
            engine=self.engine,
            api=self.api,
            options=options,
            race_exists_cached=self._race_exists_cached,
            post_eof_callback=self._clear_race_id_cache,
        )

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
        with self._race_id_cache_lock:
            self._race_id_cache.clear()
