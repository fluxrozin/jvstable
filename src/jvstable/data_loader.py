"""データ取得・加工・保存のメインモジュール."""

import os
import structlog
import threading
import time
from datetime import date, timedelta, timezone
from typing import Any, Dict, List, Literal, Optional

from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from jvstable.core.models import ReadAndSaveOptions
from jvstable.exceptions import DatabaseConnectionError
from jvstable.infra import JRAVanAPI
from jvstable.infra.database import (
    create_engine_from_env,
    get_etl_watermark,
)
from jvstable.infra.dump_manager import (
    cleanup_dump,
    dump_with_retry,
    is_dump_loaded,
    make_dump_path,
    mark_dump_loaded,
)
from jvstable.infra.dump_reader import (
    DumpFileIterator,
    DumpResult,
    PipelinedDumpReader,
    is_dump_complete,
    is_dump_partial,
    result_from_dump_file,
)
from jvstable.orchestration.buffers import (
    CoursesBuffer,
    TrainingBuffer,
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
    load_pedigree_phase,
    load_races_phase,
    load_stats_phase,
)
from jvstable.orchestration.progress import (
    get_progress_key,
    load_progress,
    purge_stale_entries,
    save_progress_run,
)
from jvstable.parsers import parse_record

# ルートロガーの設定は cli で行う。ここでは basicConfig を呼ばない（
# cli がターミナル=INFO・ファイル=DEBUG に振り分けるため、ルートは DEBUG にしておく必要がある）
logger = structlog.get_logger(__name__)


def _file_size_mb(path: str) -> str:
    """ファイルサイズを MB 単位の文字列で返す（ログ表示用）."""
    try:
        size = os.path.getsize(path)
        return f"{size / (1024 * 1024):.1f}"
    except OSError:
        return "?"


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
        self._phase_order_logged: bool = False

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
        phase: Literal["masters", "races", "stats", "odds", "mining", "pedigree"],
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
        fromtime_stats = ""

        # masters / pedigree / stats は常に差分取得を試みる（watermark があれば使用、なければ日付ベース）
        if phase == "masters":
            fromtime_masters = self._compute_fromtime_watermark("masters")
        elif phase == "pedigree":
            fromtime_pedigree = self._compute_fromtime_pedigree()
        elif phase == "stats":
            fromtime_stats = self._compute_fromtime_watermark("stats")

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
            fromtime_stats=fromtime_stats,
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
        phase: Literal[
            "masters", "races", "stats", "odds", "mining", "pedigree"
        ] = "races",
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

        # 孤立した進捗エントリをクリーンアップ
        purge_stale_entries()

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

        option_label = {
            4: "セットアップ",
            1: "通常(増分)",
        }.get(config.option, str(config.option))
        logger.info(
            "データ取得開始",
            phase=phase,
            start=str(config.start_date),
            end=str(config.end_date),
            option=option_label,
        )
        if not self._phase_order_logged:
            logger.info(
                "推奨フェーズ実行順序: masters → pedigree → races → stats → odds → mining"
            )
            self._phase_order_logged = True

        dump_path: Optional[str] = None
        try:
            if phase == "masters":
                return load_masters_phase(config, started_at)
            if phase == "pedigree":
                return load_pedigree_phase(config, started_at)
            if phase == "stats":
                return load_stats_phase(config, started_at)
            if phase == "mining":
                return load_mining_phase(config, started_at)

            # races / odds: RACE データをダンプ（ダンプファイル再利用対応）
            progress_key = get_progress_key(
                config.start_date, config.end_date, phase, config.use_setup
            )
            dump_path, dump_result, is_live = self._get_or_create_dump(
                progress_key=progress_key,
                dump_label=f"RACE_{phase}",
                dataspec="RACE",
                fromtime=config.race_fromtime,
                option=config.option,
            )

            return_code = dump_result.return_code
            readcount = dump_result.read_count
            lastfiletimestamp = dump_result.timestamp

            if return_code != 0 or readcount == 0:
                if return_code != 0:
                    logger.warning(
                        "JVOpenエラー",
                        return_code=return_code,
                        readcount=readcount,
                        phase=phase,
                    )
                else:
                    logger.info("該当データなし", phase=phase)
                self._cleanup_dump(dump_path)
                elapsed = time.monotonic() - started_at
                return _emit_phase_metrics(
                    phase,
                    elapsed,
                    config.start_date,
                    config.end_date,
                    {},
                )

            # dump_file を LoadConfig に保存（phase loaders が参照する）
            config.dump_file = dump_path
            # is_live=True の場合、C# が書き込み中のため tail-f で並列読み取り
            config.tail_mode = is_live
            config.writer_pid = self.api.dump_process_pid if is_live else None

            if phase == "races":
                result = load_races_phase(
                    config,
                    started_at,
                    readcount,
                    dump_result.download_count,
                    lastfiletimestamp,
                )
            elif phase == "odds":
                result = load_odds_phase(
                    config,
                    started_at,
                    readcount,
                    dump_result.download_count,
                    lastfiletimestamp,
                )
            else:
                # 未知のフェーズ（到達しないはず）
                elapsed = time.monotonic() - started_at
                logger.info(
                    f"データ取得完了: 最終タイムスタンプ={lastfiletimestamp} (合計 {_format_elapsed(elapsed)})",
                )
                result = None

            if result and result.get("has_read_error"):
                logger.warning(
                    "ダンプ後処理: エラーあり → ダンプ保持（次回レジューム用）",
                    file=dump_path,
                )
            elif (
                dump_path
                and is_dump_partial(dump_path)
                and not result.get("record_count_by_spec")
            ):
                logger.warning(
                    "ダンプ後処理: 不完全ダンプから0件処理 → ダンプ削除"
                    "（次回は新規ダンプを生成する）",
                    file=dump_path,
                )
                self._cleanup_dump(dump_path)
            else:
                mark_dump_loaded(dump_path)
                self._cleanup_dump(dump_path)
                logger.info("ダンプ後処理: 正常完了 → ダンプ削除済み")
            return result

        except Exception as e:
            logger.error(
                "ダンプ後処理: 例外発生 → ダンプ保持（次回レジューム用）",
                error=str(e),
                file=dump_path,
            )
            raise

    # ──────────────────────────────────────────────────
    #  ダンプモード: ヘルパーメソッド
    # ──────────────────────────────────────────────────

    def _get_or_create_dump(
        self,
        *,
        progress_key: str,
        dump_label: str,
        dataspec: str,
        fromtime: str,
        option: int,
        dump_file_key: str = "dump_file",
    ) -> tuple[str, DumpResult, bool]:
        """既存ダンプファイルの再利用を試み、なければ新規ダンプを作成する.

        レジューム時にダンプ済みファイルが残っていれば再利用し、
        JV-Link からの再ダンプをスキップする。
        .loaded サイドカーが存在する場合はロード済みと判定し、
        ダンプファイルを削除してから新規ダンプを作成する。

        Returns:
            (dump_path, dump_result, is_live) — is_live=True の場合、
            C# が JSONL に書き込み中であり、read 完了後に
            wait_dump_completion() の呼び出しが必要である。
        """
        progress_data = load_progress().get(progress_key, {})
        existing_dump = progress_data.get(dump_file_key)

        if existing_dump and is_dump_complete(existing_dump):
            if is_dump_loaded(existing_dump):
                logger.info(
                    "ダンプ判定: 完全+ロード済み → 削除して新規ダンプ",
                    dataspec=dataspec,
                    file=existing_dump,
                )
                self._cleanup_dump(existing_dump)
            else:
                dump_size = _file_size_mb(existing_dump)
                logger.info(
                    "ダンプ判定: 完全（EOF あり） → 再利用（C# スキップ）",
                    dataspec=dataspec,
                    file=existing_dump,
                    size_mb=dump_size,
                )
                return existing_dump, result_from_dump_file(existing_dump), False

        if existing_dump and is_dump_partial(existing_dump):
            checkpoint = progress_data.get("checkpoint_byte_offset")
            file_size = (
                os.path.getsize(existing_dump) if os.path.exists(existing_dump) else 0
            )
            exhausted = (
                checkpoint is not None
                and isinstance(checkpoint, int)
                and checkpoint > 0
                and file_size > 0
                and (file_size - checkpoint) / file_size < 0.01
            )
            if exhausted:
                logger.info(
                    "ダンプ判定: 不完全かつチェックポイント到達済み → 削除して新規ダンプ",
                    dataspec=dataspec,
                    file=existing_dump,
                    checkpoint=checkpoint,
                    file_size=file_size,
                )
                self._cleanup_dump(existing_dump)
            else:
                dump_size = _file_size_mb(existing_dump)
                logger.info(
                    "ダンプ判定: 不完全（EOF なし） → 部分再利用（C# スキップ）",
                    dataspec=dataspec,
                    file=existing_dump,
                    size_mb=dump_size,
                )
                return existing_dump, result_from_dump_file(existing_dump), False

        if existing_dump:
            logger.info(
                "ダンプ判定: 再利用不可 → 削除して新規ダンプ",
                dataspec=dataspec,
                file=existing_dump,
            )
            self._cleanup_dump(existing_dump)
        else:
            logger.info(
                "ダンプ判定: 前回ダンプなし → 新規ダンプ",
                dataspec=dataspec,
            )

        dump_path = self._make_dump_path(dump_label)
        from jvstable.core.retry import with_retry

        dump_result = with_retry(
            lambda: self.api.start_dump(
                dataspec=dataspec,
                fromtime=fromtime,
                option=option,
                output_path=dump_path,
            ),
            should_retry=lambda r: r.return_code < -2,
            delays=(1.0, 2.0, 4.0),
        )
        # ダンプ成功 → パスを進捗に保存（レジュームで再利用可能にする）
        save_progress_run(progress_key, {dump_file_key: dump_path})
        is_live = dump_result.return_code == 0 and dump_result.read_count > 0
        return dump_path, dump_result, is_live

    @staticmethod
    def _make_dump_path(label: str) -> str:
        """一時ダンプファイルのパスを生成する（dump_manager に委譲）."""
        return make_dump_path(label)

    @staticmethod
    def _cleanup_dump(dump_path: Optional[str]) -> None:
        """ダンプファイルを削除する（dump_manager に委譲）."""
        cleanup_dump(dump_path)

    def _dump_with_retry(
        self,
        dataspec: str,
        fromtime: str,
        option: int,
        output_path: str,
    ) -> DumpResult:
        """ダンプ実行（リトライ付き、dump_manager に委譲）."""
        return dump_with_retry(
            self.api,
            dataspec=dataspec,
            fromtime=fromtime,
            option=option,
            output_path=output_path,
        )

    def _process_auxiliary_stream(
        self,
        dataspec: str,
        record_spec: str,
        fromtime_aux: str,
        option: int,
    ) -> int:
        """1 つの補助ストリーム（COMM/SLOP/WOOD）を処理する（ダンプモード）.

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
        dump_path: Optional[str] = None

        try:
            logger.info(
                "補助ストリーム取得開始",
                dataspec=dataspec,
                record_spec=record_spec,
                save_target=save_target,
            )

            # ダンプモード: C# が一括で読み取り → JSONL
            dump_path = self._make_dump_path(f"{dataspec}_{record_spec}")
            dump_result = self._dump_with_retry(
                dataspec=dataspec,
                fromtime=fromtime_aux,
                option=option,
                output_path=dump_path,
            )

            if dump_result.return_code != 0 or dump_result.read_count == 0:
                logger.info("該当データなし", dataspec=dataspec)
                return 0

            buf_target = (
                "TrainingBuffer"
                if use_training_batch
                else ("CoursesBuffer" if use_courses_batch else "direct")
            )
            logger.info(
                f"{record_spec} 読み込み開始: パース → {buf_target} に蓄積 → 一括保存",
                dataspec=dataspec,
                files=dump_result.read_count,
            )

            _AUX_PROGRESS_INTERVAL = 60.0
            started_at = time.monotonic()
            last_progress_at = started_at

            # バッファクラスを使用（TrainingBuffer / CoursesBuffer）
            training_buf: Optional[TrainingBuffer] = None
            courses_buf: Optional[CoursesBuffer] = None
            if use_training_batch:
                training_buf = TrainingBuffer(self.engine)
            if use_courses_batch:
                courses_buf = CoursesBuffer(self.engine)
            try:
                with DumpFileIterator(dump_path) as dump_iter:
                    for ret, data, _ in dump_iter:
                        if ret == 0:
                            break
                        if ret <= 0 or not data:
                            continue
                        parsed = parse_record(data)
                        del data
                        if parsed and parsed.get("record_spec") == record_spec:
                            if use_training_batch and training_buf is not None:
                                training_buf.add(parsed)
                                count += 1
                            elif use_courses_batch and courses_buf is not None:
                                courses_buf.add(parsed)
                                count += 1
                            now = time.monotonic()
                            if now - last_progress_at >= _AUX_PROGRESS_INTERVAL:
                                elapsed = now - started_at
                                rate = count / elapsed if elapsed > 0 else 0
                                logger.info(
                                    f"{record_spec} 処理中",
                                    dataspec=dataspec,
                                    processed=f"{count:,}",
                                    elapsed=_format_elapsed(elapsed),
                                    rate=f"{rate:,.0f}/s",
                                )
                                last_progress_at = now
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
            elapsed = time.monotonic() - started_at
            rate = count / elapsed if elapsed > 0 else 0
            logger.info(
                "補助ストリーム保存完了",
                dataspec=dataspec,
                record_spec=record_spec,
                save_target=save_target,
                count=f"{count:,}",
                elapsed=_format_elapsed(elapsed),
                rate=f"{rate:,.0f}/s",
            )
        except Exception as e:
            logger.warning(
                "補助ストリーム取得・保存エラー",
                dataspec=dataspec,
                record_spec=record_spec,
                error=str(e),
            )
        finally:
            self._cleanup_dump(dump_path)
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
        """YSCH（YS＝開催スケジュール）を開き、races に反映する（ダンプモード）.

        単一コネクションで全レコードを処理し、500件ごとにコミットする。

        Args:
            fromtime_aux: fromtime 文字列
            option: JV-Link オプション

        Returns:
            処理件数。エラー時やデータなし時は 0。
        """
        from jvstable.loaders.schedule import apply_ys_schedule
        from jvstable.orchestration.buffers._base import tune_etl_session

        _YS_COMMIT_INTERVAL = 500
        count = 0
        dump_path: Optional[str] = None
        try:
            logger.info(
                "補助ストリーム取得開始",
                dataspec="YSCH",
                record_spec="YS",
                save_target="races",
            )

            dump_path = self._make_dump_path("YSCH_YS")
            dump_result = self._dump_with_retry(
                dataspec="YSCH",
                fromtime=fromtime_aux,
                option=option,
                output_path=dump_path,
            )

            if dump_result.return_code != 0 or dump_result.read_count == 0:
                logger.info("該当データなし", dataspec="YSCH")
                return 0

            logger.info(
                f"YS 読み込み開始: パース → apply_ys_schedule で races を UPDATE, {_YS_COMMIT_INTERVAL}件毎コミット",
                dataspec="YSCH",
                files=dump_result.read_count,
            )

            _YS_PROGRESS_INTERVAL = 60.0
            started_at = time.monotonic()
            last_progress_at = started_at
            conn = self.engine.connect()
            trans = conn.begin()
            tune_etl_session(conn)
            try:
                with DumpFileIterator(dump_path) as dump_iter:
                    for ret, data, _ in dump_iter:
                        if ret == 0:
                            break
                        if ret <= 0 or not data:
                            continue
                        parsed = parse_record(data)
                        del data
                        if parsed and parsed.get("record_spec") == "YS":
                            apply_ys_schedule(conn, parsed)
                            count += 1
                            if count % _YS_COMMIT_INTERVAL == 0:
                                trans.commit()
                                trans = conn.begin()
                                now = time.monotonic()
                                if now - last_progress_at >= _YS_PROGRESS_INTERVAL:
                                    elapsed = now - started_at
                                    rate = count / elapsed if elapsed > 0 else 0
                                    logger.info(
                                        "YS 処理中",
                                        processed=f"{count:,}",
                                        elapsed=_format_elapsed(elapsed),
                                        rate=f"{rate:,.0f}/s",
                                    )
                                    last_progress_at = now
                        del parsed
                trans.commit()
            except Exception:
                trans.rollback()
                raise
            finally:
                conn.close()

            elapsed = time.monotonic() - started_at
            rate = count / elapsed if elapsed > 0 else 0
            logger.info(
                "補助ストリーム保存完了",
                dataspec="YSCH",
                record_spec="YS",
                save_target="races",
                count=f"{count:,}",
                elapsed=_format_elapsed(elapsed),
                rate=f"{rate:,.0f}/s",
            )
        except Exception as e:
            logger.warning(
                "補助ストリーム取得・保存エラー",
                dataspec="YSCH",
                record_spec="YS",
                error=str(e),
            )
        finally:
            self._cleanup_dump(dump_path)
        return count

    def _wait_for_download(self, downloadcount: int) -> None:
        """
        ダウンロード完了を待機.

        Args:
            downloadcount: ダウンロード予定ファイル数
        """
        download_started_at = time.monotonic()
        logger.debug("ダウンロード待機開始", total=downloadcount)
        logger.info("ダウンロード中", progress=f"0/{downloadcount}")
        last_log_status = 0  # 初期「0/N」は既にログ済みのため重複防止
        last_log_time = download_started_at  # 0.0 だと (now - 0) >= 1.0 が常に真になり重複ログになる
        while True:
            status = self.api.jv_status()
            if status < 0:
                raise RuntimeError(f"ダウンロードエラー: {status}")
            if status == downloadcount:
                elapsed = time.monotonic() - download_started_at
                logger.debug(
                    f"【ボトルネック】ダウンロード待機完了: 経過 {_format_elapsed(elapsed)}",
                )
                logger.info("ダウンロード完了", progress=f"{status}/{downloadcount}")
                break
            now = time.monotonic()
            # 進捗が変わったとき、または1秒以上経過したときにログ
            if status != last_log_status or (now - last_log_time) >= 1.0:
                logger.info("ダウンロード中", progress=f"{status}/{downloadcount}")
                last_log_status = status
                last_log_time = now
            time.sleep(0.1)  # 100ms待機

    def _read_and_save_data(
        self,
        options: "ReadAndSaveOptions",
    ) -> None:
        """
        データを読み込んで保存.

        dump_file が指定されている場合は DumpFileIterator を使用して
        ダンプファイルから読み取る（ダンプモード）。
        指定されていない場合は従来どおり api.jv_read() で読み取る（ブリッジモード）。

        Args:
            options: 読み込み・保存オプション（ReadAndSaveOptions dataclass）
        """
        from jvstable.orchestration.read_loop import run_read_loop
        from jvstable.orchestration.record_router import (
            should_skip_parsed,
            should_skip_raw,
        )
        from jvstable.parsers import parse_record

        reader: PipelinedDumpReader | DumpFileIterator | None = None
        if options.dump_file:
            reader = PipelinedDumpReader(
                options.dump_file,
                phase=options.phase,
                current_dataspec=options.current_dataspec,
                masters_format=options.masters_format,
                parse_fn=parse_record,
                skip_raw_fn=should_skip_raw,
                skip_parsed_fn=should_skip_parsed,
                resume_offset=options.resume_byte_offset,
                tail=options.tail_mode,
                writer_pid=options.writer_pid,
            )
            options.record_iter = reader

        loop_exit_reason = "normal"
        try:
            run_read_loop(
                engine=self.engine,
                api=self.api,
                options=options,
                race_exists_cached=self._race_exists_cached,
                post_eof_callback=self._clear_race_id_cache,
            )
        except KeyboardInterrupt:
            loop_exit_reason = "KeyboardInterrupt"
            raise
        except Exception as exc:
            loop_exit_reason = f"Exception({type(exc).__name__})"
            raise
        finally:
            logger.debug(
                "read_loop 終了",
                exit_reason=loop_exit_reason,
                tail_mode=options.tail_mode,
            )
            if reader:
                reader.close()
            if options.tail_mode:
                proc_pid = self.api.dump_process_pid
                proc = self.api._dump_process
                exit_code = proc.poll() if proc else "no_proc"
                logger.debug(
                    "tail_mode 完了時のプロセス状態",
                    pid=proc_pid,
                    exit_code=exit_code,
                )
                try:
                    done = self.api.wait_dump_completion()
                    if not done.get("ok"):
                        error = done.get("error", "")
                        if error:
                            logger.warning("C# done エラー", error=error)
                except Exception as e:
                    logger.warning("wait_dump_completion エラー", error=str(e))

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
