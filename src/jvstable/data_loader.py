"""データ取得・加工・保存のメインモジュール."""

import logging
import threading
import time
from datetime import date, timedelta, timezone
from typing import Any, Dict, List, Literal, Optional

from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from jvstable.core.models import ReadAndSaveOptions
from jvstable.core.retry import with_retry
from jvstable.exceptions import DatabaseConnectionError
from jvstable.infra import JRAVanAPI
from jvstable.infra.database import (
    create_engine_from_env,
    get_etl_watermark,
)
from jvstable.orchestration.buffers import (
    CoursesBuffer,
    TrainingBuffer,
)
from jvstable.orchestration.constants import JV_GETS_BUFFER_SIZE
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
    load_pedigree_phase,
    load_races_phase,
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
        if jra_api is not None:
            self.api = jra_api
        elif JRAVanAPI is not None:
            self.api = JRAVanAPI()
        else:
            msg = "JRAVanAPI は Windows 環境でのみ利用可能である（32-bit COM 依存）"
            raise RuntimeError(msg)
        # race_id 存在チェックのキャッシュ（パフォーマンス最適化・並列時は Lock で保護）
        self._race_id_cache: set[str] = set()
        self._race_id_cache_lock = threading.Lock()

    def check_db_connection(self) -> None:
        """DB に接続可能か事前確認する.

        Raises:
            DatabaseConnectionError: DB に接続できない場合
        """
        try:
            with self.engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except SQLAlchemyError as e:
            host = getattr(self.engine.url, "host", "?")
            port = getattr(self.engine.url, "port", "?")
            raise DatabaseConnectionError(
                f"データベースに接続できません（{host}:{port}）。"
                "PostgreSQL が起動しているか、接続設定を確認してください。"
            ) from e

    def _compute_fromtime_watermark(self, phase: str) -> str:
        """指定フェーズの watermark から fromtime を計算する.

        watermark が存在すれば差分取得用の fromtime を返し、
        存在しなければ空文字を返す。

        Args:
            phase: フェーズ名（"masters", "pedigree" 等）

        Returns:
            fromtime 文字列（YYYYMMDDhhmmss 形式）、または空文字（初回時）
        """
        with self.engine.connect() as conn:
            last_fetched = get_etl_watermark(conn, phase)
        if last_fetched is None:
            return ""
        # JV-Link の fromtime は YYYYMMDDhhmmss。JST で渡す。
        jst = timezone(timedelta(hours=9))
        return last_fetched.astimezone(jst).strftime("%Y%m%d%H%M%S")

    def _compute_fromtime_pedigree(self) -> str:
        """pedigree フェーズ用の fromtime を計算する.

        watermark が存在すれば差分取得用の fromtime を返し、
        存在しなければ空文字を返す（初回は 1986 年からの全件取得となる）。

        Returns:
            fromtime 文字列（YYYYMMDDhhmmss 形式）、または空文字（初回時）
        """
        return self._compute_fromtime_watermark("pedigree")

    def _prepare_load_config(
        self,
        start_date: date,
        end_date: date,
        phase: Literal["masters", "races", "odds", "mining", "pedigree"],
        courses: Optional[List[str]],
        use_setup_for_race: bool,
    ) -> LoadConfig:
        """ロード設定を準備する.

        Args:
            start_date: 開始日
            end_date: 終了日
            phase: 処理フェーズ
            courses: 競馬場コードのリスト
            use_setup_for_race: セットアップデータを使用するか

        Returns:
            LoadConfig: ロード設定
        """
        fromtime_masters = ""
        fromtime_pedigree = ""

        # masters / pedigree は常に差分取得を試みる（watermark があれば使用、なければ日付ベース）
        if phase == "masters":
            fromtime_masters = self._compute_fromtime_watermark("masters")
        elif phase == "pedigree":
            fromtime_pedigree = self._compute_fromtime_pedigree()

        # JV-Link の fromtime は「指定時刻より後」のデータのみ返す（指定日を含まない）解釈のため、
        # 開始日を含めるには前日 00:00:00 を指定する。
        fromtime = (start_date - timedelta(days=1)).strftime("%Y%m%d") + "000000"

        # RACE 用: 終了日まで含めるため YYYYMMDDhhmmss-YYYYMMDDhhmmss の範囲形式を使う。
        race_fromtime = fromtime + "-" + end_date.strftime("%Y%m%d") + "235959"

        # 初回構築時は option=4（セットアップ）。通常更新は option=1。
        if use_setup_for_race:
            option = 4
        else:
            option = 1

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
            start_date=start_date,
            end_date=end_date,
            phase=phase,
            courses=courses,
            use_setup=use_setup_for_race,
            fromtime=fromtime,
            fromtime_masters=fromtime_masters,
            fromtime_pedigree=fromtime_pedigree,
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
        phase: Literal["masters", "races", "odds", "mining", "pedigree"] = "races",
        use_setup_for_race: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """
        指定期間のレースデータを取得して保存.

        Args:
            start_date: 開始日
            end_date: 終了日
            courses: 競馬場コードのリスト（Noneの場合は全競馬場）
            phase: "masters"=マスタのみ（DIFF→DIFN）,
                   "races"=レース・出走馬のみ（RACE。既定）,
                   "odds"=オッズ・払戻・票数のみ（RACE）,
                   "mining"=マイニング予想のみ（MING）
            use_setup_for_race: True の場合、RACE およびマスタ（DIFF/DIFN）を option=4（セットアップデータ）で取得する。
                               初回構築時に推奨。1986年以降の中央・地方・海外の全履歴を一括ストリームし、
                               保持期間制限を避けつつ races/race_entries とマスタの整合性を確保できる。
                               False のときは RACE および DIFF/DIFN を option=1（通常データ・増分）で取得する。

        Returns:
            phase 完了時のメトリクス辞書（CLI の run サマリ用）。早期終了時も返す。
        """
        started_at = time.monotonic()

        # DB 接続を事前確認（JV-Link 読み込み前に失敗させる）
        self.check_db_connection()

        # 設定の準備（fromtime 計算など）
        config = self._prepare_load_config(
            start_date=start_date,
            end_date=end_date,
            phase=phase,
            courses=courses,
            use_setup_for_race=use_setup_for_race,
        )

        # 取得対象の説明（ログ用）
        if phase == "masters":
            target_desc = "データ種別 DIFF→DIFN, レコード種別 UM/KS/CH/BN/BR → horses/jockeys/trainers/owners/breeders"
        elif phase == "races":
            target_desc = None  # 取得対象は2行で出力する
        elif phase == "mining":
            target_desc = "データ種別 MING, レコード種別 DM/TM → dm_mining_predictions/tm_mining_predictions"
        elif phase == "pedigree":
            target_desc = "データ種別 BLDN, レコード種別 HN → breeding_horses"
        else:
            target_desc = (
                "データ種別 RACE, レコード種別 O1～O4/HR/H1/H6 等 → odds/payouts"
            )
        option_label = {
            4: "4(セットアップ)",
            1: "1(通常)",
        }.get(config.option, str(config.option))
        logger.info(
            "データ取得開始: %s ～ %s (phase=%s, option=%s)",
            config.start_date,
            config.end_date,
            phase,
            option_label,
        )
        logger.info("推奨フェーズ実行順序: masters → pedigree → races → odds → mining")
        if phase in ("masters", "odds", "mining", "pedigree"):
            logger.info("取得対象: %s", target_desc)
        elif phase == "races":
            logger.info(
                "取得対象: データ種別 RACE（RA/SE/CS/HC/WC）→ races/race_entries/courses/training_records"
            )
            logger.info("  続けて COMM/SLOP/WOOD/YSCH → courses/training_records/races")

        try:
            if phase == "masters":
                return load_masters_phase(config, started_at)
            if phase == "pedigree":
                return load_pedigree_phase(config, started_at)

            # JVOpen の戻り値: 0=正常, -1=該当データなし(正常), -2=キャンセル, それ以外=エラー
            # -1 と -2 はリトライ不要なので、-3 以下の場合のみリトライする
            return_code, readcount, downloadcount, lastfiletimestamp = with_retry(
                lambda: self.api.jv_open(
                    dataspec="RACE",
                    fromtime=config.race_fromtime,
                    option=config.option,
                ),
                should_retry=lambda r: r[0] < -2,
                delays=(1.0, 2.0, 4.0),
            )

            if return_code != 0 or readcount == 0:
                if return_code != 0:
                    logger.warning(
                        "JVOpenエラー: return_code=%s, readcount=%s (phase=%s)",
                        return_code,
                        readcount,
                        phase,
                    )
                else:
                    logger.info("該当するデータがありません(phase=%s)", phase)
                elapsed = time.monotonic() - started_at
                # データなしまたはエラーの場合は空の record_count_by_spec を返す
                return _emit_phase_metrics(
                    phase,
                    elapsed,
                    config.start_date,
                    config.end_date,
                    {},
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
                "データ取得完了: 最終タイムスタンプ=%s (合計 %s)",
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
            # JVOpen: 0=正常, -1=データなし, -2=キャンセル, それ以外=エラー
            return_code, readcount, downloadcount, _ = with_retry(
                lambda d=dataspec, f=fromtime_aux, o=option: self.api.jv_open(
                    dataspec=d, fromtime=f, option=o
                ),
                should_retry=lambda r: r[0] < -2 and r[1] != 0,
                delays=(1.0, 2.0, 4.0),
            )
            if return_code != 0 or readcount == 0:
                # データなしは正常動作のためINFOレベル（return_code=-1はJV-Link仕様で「該当なし」を意味）
                logger.info(
                    "該当するデータがありません(データ種別=%s, return_code=%s)",
                    dataspec,
                    return_code,
                )
                return 0
            logger.info(
                "読み込み・処理開始: データ種別=%s, ファイル数=%s (ダウンロード=%s)",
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
                    del rec  # COM 由来タプルを即座に解放
                    if ret == 0:
                        break
                    if ret == -1:
                        continue
                    if ret == -3:
                        # ダウンロード/解凍待ち
                        import pythoncom as _pc

                        _pc.PumpWaitingMessages()
                        time.sleep(0.5)
                        continue
                    if ret < 0:
                        raise RuntimeError(f"JVGetsエラー: {ret}")
                    if not data:
                        continue
                    parsed = parse_record(data)
                    del data  # COM 由来バイト列を即座に解放
                    if parsed and parsed.get("record_spec") == record_spec:
                        if use_training_batch and training_buf is not None:
                            training_buf.add(parsed)
                            count += 1
                        elif use_courses_batch and courses_buf is not None:
                            courses_buf.add(parsed)
                            count += 1
                    del parsed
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
        COMM（CS＝コース）・SLOP（HC＝坂路調教）・WOOD（WC＝ウッドチップ調教）・YSCH（YS＝開催スケジュール）を開き、
        courses, training_records, races に格納する。

        注意: HC/WC（調教データ）はデータ量が莫大なため、現状ではロードをスキップしている。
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
        # HC/WC（調教データ）はデータ量が莫大なため、現状ではロードをスキップ
        # self._process_auxiliary_stream("SLOP", "HC", fromtime_aux, option)
        # self._process_auxiliary_stream("WOOD", "WC", fromtime_aux, option)

        # YSCH (YS: 開催スケジュール) の取得
        self._process_schedule_stream(fromtime_aux, option)

    def _process_schedule_stream(
        self,
        fromtime_aux: str,
        option: int,
    ) -> int:
        """YSCH（YS＝開催スケジュール）を開き、races に反映する.

        Args:
            fromtime_aux: fromtime 文字列
            option: JV-Link オプション

        Returns:
            処理件数。エラー時やデータなし時は 0。
        """
        from jvstable.loaders.schedule import apply_ys_schedule

        count = 0
        try:
            logger.info("取得開始: データ種別=YSCH, レコード種別=YS → 保存先=races")
            return_code, readcount, downloadcount, _ = with_retry(
                lambda f=fromtime_aux, o=option: self.api.jv_open(
                    dataspec="YSCH", fromtime=f, option=o
                ),
                should_retry=lambda r: r[0] < -2 and r[1] != 0,
                delays=(1.0, 2.0, 4.0),
            )
            if return_code != 0 or readcount == 0:
                logger.info(
                    "該当するデータがありません(データ種別=YSCH, return_code=%s)",
                    return_code,
                )
                return 0
            logger.info(
                "読み込み・処理開始: データ種別=YSCH, ファイル数=%s (ダウンロード=%s)",
                readcount,
                downloadcount,
            )
            if downloadcount > 0:
                self._wait_for_download(downloadcount)
            try:
                while True:
                    rec = self.api.jv_gets(JV_GETS_BUFFER_SIZE)
                    ret, data, _ = rec
                    del rec
                    if ret == 0:
                        break
                    if ret == -1:
                        continue
                    if ret == -3:
                        # ダウンロード/解凍待ち
                        import pythoncom as _pc

                        _pc.PumpWaitingMessages()
                        time.sleep(0.5)
                        continue
                    if ret < 0:
                        raise RuntimeError(f"JVGetsエラー: {ret}")
                    if not data:
                        continue
                    parsed = parse_record(data)
                    del data
                    if parsed and parsed.get("record_spec") == "YS":
                        with self.engine.begin() as conn:
                            apply_ys_schedule(conn, parsed)
                        count += 1
                    del parsed
            finally:
                pass
            logger.info(
                "保存完了: データ種別=YSCH, レコード種別=YS → races, %s件",
                count,
            )
        except Exception as e:
            logger.warning(
                "取得・保存エラー: データ種別=YSCH, レコード種別=YS → races: %s",
                e,
            )
        finally:
            try:
                self.api.jv_close()
            except Exception:
                pass
        return count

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
