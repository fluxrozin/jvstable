"""データ取得・加工・保存のメインモジュール."""

import json
import logging
import time
from datetime import date, datetime, timedelta
from typing import Any, Dict, Iterator, List, Literal, Optional, Tuple

from sqlalchemy import text
from sqlalchemy.engine import Engine

from jvstable.database import create_engine_from_env, refresh_pedigree_closure
from jvstable.jra_api import JRAVanAPI
from jvstable.jv_data_parser import parse_record
from jvstable.loaders import _common as loaders_common
from jvstable.loaders import courses as loaders_courses
from jvstable.loaders import masters as loaders_masters
from jvstable.loaders import odds as loaders_odds
from jvstable.loaders import races as loaders_races
from jvstable.loaders import training as loaders_training
from jvstable.retry import with_retry

# ルートロガーの設定は cli で行う。ここでは basicConfig を呼ばない（
# cli がターミナル=INFO・ファイル=DEBUG に振り分けるため、ルートは DEBUG にしておく必要がある）
logger = logging.getLogger(__name__)

# 開発モード: マスタ1ファイルあたりの処理件数（APIはレコード総数を返さないため「約5％」の目安。1ファイル2000件想定で100件）
_DEV_MASTER_RECORDS_PER_FILE = 100

# マスタフェーズ: この件数ごとにトランザクションをコミットする
_MASTER_BATCH_COMMIT_SIZE = 1000

# マスタフェーズ: バッチ UPSERT の1回あたり件数（loaders.masters.MASTER_BATCH_UPSERT_SIZE と揃える）
_MASTER_BATCH_UPSERT_SIZE = 200

# レコード種別 → 保存先テーブル（ログサマリ用）
_RECORD_SPEC_TO_SAVE_TARGET: Dict[str, str] = {
    "BR": "breeders",
    "BN": "owners",
    "KS": "jockeys",
    "CH": "trainers",
    "UM": "horses",
    "CS": "courses",
    "HC": "training_records",
    "WC": "training_records",
    "RA": "races",
    "SE": "race_entries",
    "O1": "odds/odds_win_history",
    "O2": "odds",
    "O3": "odds",
    "O4": "odds",
    "HR": "payouts",
    "H1": "ticket_counts",
}


def _format_elapsed(seconds: float) -> str:
    """
    経過秒数を「日・時間・分・秒」形式の文字列に変換する.

    Args:
        seconds: 経過秒数（浮動小数）

    Returns:
        「N日 N時間 N分 N秒」形式。0の単位は省略する（秒は常に表示）。
    """
    if seconds < 0:
        return "0秒"
    days = int(seconds // 86400)
    remainder = seconds % 86400
    hours = int(remainder // 3600)
    remainder = remainder % 3600
    minutes = int(remainder // 60)
    secs = remainder % 60
    parts: List[str] = []
    if days > 0:
        parts.append(f"{days}日")
    if hours > 0:
        parts.append(f"{hours}時間")
    if minutes > 0:
        parts.append(f"{minutes}分")
    parts.append(f"{secs:.1f}秒")
    return " ".join(parts)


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
        # race_id 存在チェックのキャッシュ（パフォーマンス最適化）
        self._race_id_cache: set[str] = set()

    def load_race_data(
        self,
        start_date: date,
        end_date: date,
        courses: Optional[List[str]] = None,
        *,
        phase: Literal["masters", "races", "odds"] = "races",
        use_setup_for_race: bool = False,
        dev_max_master_files: Optional[int] = None,
        dev_max_races: Optional[int] = None,
    ) -> None:
        """
        指定期間のレースデータを取得して保存.

        Args:
            start_date: 開始日
            end_date: 終了日
            courses: 競馬場コードのリスト（Noneの場合は全競馬場）
            phase: "masters"=マスタのみ（DIFF→DIFN）,
                   "races"=レース・出走馬のみ（RACE。既定）,
                   "odds"=オッズ・払戻・票数のみ（RACE）
            use_setup_for_race: True の場合、RACE を option=4（セットアップデータ）で取得する。
                               初回構築時に推奨。1986年以降の中央・地方・海外の全履歴を一括ストリームし、
                               保持期間制限を避けつつ races/race_entries とマスタの整合性を確保できる。
            dev_max_master_files: 開発モード用。マスタ（DIFF/DIFN）で読む最大ファイル数。指定時はこの数で打ち切り。
            dev_max_races: 開発モード用。RACE phase=races で処理する最大レース数。指定時はこの数で打ち切り。
        """
        started_at = time.monotonic()
        dev_note = ""
        if dev_max_master_files is not None or dev_max_races is not None:
            dev_note = ", dev=マスタ最大%sファイル/レース最大%s件" % (
                dev_max_master_files if dev_max_master_files is not None else "全",
                dev_max_races if dev_max_races is not None else "全",
            )
        # 取得対象の説明（ログ用）
        if phase == "masters":
            target_desc = "データ種別 DIFF→DIFN, レコード種別 UM/KS/CH/BN/BR → horses/jockeys/trainers/owners/breeders"
        elif phase == "races":
            target_desc = "データ種別 RACE（RA/SE/CS/HC/WC）→ races/race_entries/courses/training_records, 続けて COMM/SLOP/WOOD → courses/training_records"
        else:
            target_desc = "データ種別 RACE, レコード種別 O1～O4/HR/H1 等 → odds/payouts/ticket_counts"
        logger.info(
            "データ取得開始: %s ～ %s（phase=%s, option=%s）",
            start_date,
            end_date,
            phase,
            "4(セットアップ)" if use_setup_for_race else "1(通常)",
        )
        logger.info("取得対象: %s%s", target_desc, dev_note)

        try:
            # JV-Link の fromtime は「指定時刻より後」のデータのみ返す（指定日を含まない）解釈のため、
            # 開始日を含めるには前日 00:00:00 を指定する。
            fromtime = (start_date - timedelta(days=1)).strftime("%Y%m%d") + "000000"
            # RACE 用: 終了日まで含めるため YYYYMMDDhhmmss-YYYYMMDDhhmmss の範囲形式を使う。
            race_fromtime = fromtime + "-" + end_date.strftime("%Y%m%d") + "235959"
            dataspec = "RACE"
            # 初回構築時は option=4（セットアップ）で全履歴を一括取得。通常更新は option=1 で指定期間のみ。
            option_race = 4 if use_setup_for_race else 1

            if phase == "masters":
                # マスタは DIFF（旧フォーマット・1986年以降）→ DIFN（新フォーマット・2023年8月以降）の順で自動取得し、完全なマスタを揃える。
                option_setup = 4  # 4=ダイアログ無しセットアップ（JV-Data 仕様）。環境・JV-Link によりダイアログが出る場合がある
                # 第1段階: DIFF（旧フォーマット）で 1986年以降の全履歴を取得
                return_code_diff, readcount_diff, downloadcount_diff, _ = with_retry(
                    lambda: self.api.jv_open(
                        dataspec="DIFF",
                        fromtime=fromtime,
                        option=option_setup,
                    ),
                    should_retry=lambda r: r[0] != 0,
                    delays=(1.0, 2.0, 4.0),
                )
                if return_code_diff == 0 and readcount_diff > 0:
                    logger.info(
                        "取得・処理開始: データ種別=DIFF, option=4, ファイル数=%s",
                        readcount_diff,
                    )
                    logger.info(
                        "  → レコード種別 UM/KS/CH/BN/BR → horses/jockeys/trainers/owners/breeders"
                    )
                    if downloadcount_diff > 0:
                        self._wait_for_download(downloadcount_diff)
                    # dev 時: 1ファイルあたりの処理件数制限のみ（全ファイル読むが各ファイルは約5％相当のみ処理）
                    self._read_and_save_data(
                        readcount_diff,
                        courses,
                        phase="masters",
                        masters_format="old",
                        current_dataspec="DIFF",
                        max_files=None,
                        max_records_per_file=(
                            _DEV_MASTER_RECORDS_PER_FILE
                            if dev_max_master_files is not None
                            else None
                        ),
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
                        option=option_setup,
                    ),
                    should_retry=lambda r: r[0] != 0,
                    delays=(1.0, 2.0, 4.0),
                )
                if return_code_difn == 0 and readcount_difn > 0:
                    logger.info(
                        "取得・処理開始: データ種別=DIFN, option=4, ファイル数=%s",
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
                        max_files=None,
                        max_records_per_file=(
                            _DEV_MASTER_RECORDS_PER_FILE
                            if dev_max_master_files is not None
                            else None
                        ),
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
                    return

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
                return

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
                self._read_and_save_data(
                    readcount,
                    courses,
                    phase="races",
                    current_dataspec="RACE",
                    max_races=dev_max_races,
                    start_date=start_date,
                    end_date=end_date,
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
                self._load_auxiliary_streams(race_fromtime, option_race)
                elapsed = time.monotonic() - started_at
                logger.info(
                    "データ取得完了: 最終タイムスタンプ=%s（合計 %s）",
                    lastfiletimestamp,
                    _format_elapsed(elapsed),
                )
                return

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
                        logger.warning(
                            "  --setup --dev で「1レースで打ち切り」にした場合、"
                            "ストリーム先頭の1レース（過去の日付）だけが入り、指定日のレースは含まれません。"
                            "指定日のオッズを試す場合は --setup を外して "
                            "--phase races --dev のあと --phase odds --dev を実行してください。"
                        )
                self._read_and_save_data(
                    readcount, courses, phase="odds", current_dataspec="RACE"
                )
                elapsed = time.monotonic() - started_at
                logger.info(
                    "データ取得完了（phase=odds, データ種別=RACE）: 最終タイムスタンプ=%s（合計 %s）",
                    lastfiletimestamp,
                    _format_elapsed(elapsed),
                )

            elapsed = time.monotonic() - started_at
            logger.info(
                "データ取得完了: 最終タイムスタンプ=%s（合計 %s）",
                lastfiletimestamp,
                _format_elapsed(elapsed),
            )

        except Exception as e:
            logger.error(f"データ取得に失敗: {e}")
            raise
        finally:
            # JVCloseでリソースを解放
            try:
                self.api.jv_close()
            except Exception as e:
                logger.warning(f"JVCloseエラー: {e}")

    def _load_auxiliary_streams(self, fromtime: str, option: int) -> None:
        """
        COMM（CS＝コース）・SLOP（HC＝坂路調教）・WOOD（WC＝ウッドチップ調教）を開き、
        courses および training_records に格納する。
        JV-Data のデータ種別 COMM/SLOP/WOOD は RACE とは別ストリームのため、別途開く。
        """
        buffer_size = 60000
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
                    lambda d=dataspec, f=fromtime, o=option: self.api.jv_open(
                        dataspec=d, fromtime=f, option=o
                    ),
                    should_retry=lambda r: r[0] != 0,
                    delays=(1.0, 2.0, 4.0),
                )
                if return_code != 0 or readcount == 0:
                    logger.debug(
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
                training_buffer: List[Dict[str, Any]] = []
                training_conn_aux: Optional[Any] = None
                training_trans_aux: Optional[Any] = None
                training_count_aux = 0
                courses_buffer_aux: List[Dict[str, Any]] = []
                courses_conn_aux: Optional[Any] = None
                courses_trans_aux: Optional[Any] = None
                courses_count_aux = 0
                if use_training_batch:
                    training_conn_aux = self.engine.connect()
                    training_trans_aux = training_conn_aux.begin()
                if use_courses_batch:
                    courses_conn_aux = self.engine.connect()
                    courses_trans_aux = courses_conn_aux.begin()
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
                            if use_training_batch:
                                training_buffer.append(parsed)
                                count += 1
                                if len(training_buffer) >= _MASTER_BATCH_UPSERT_SIZE:
                                    loaders_training.upsert_training_records_batch(
                                        training_conn_aux, training_buffer
                                    )
                                    training_count_aux += len(training_buffer)
                                    training_buffer.clear()
                                    if (
                                        training_count_aux % _MASTER_BATCH_COMMIT_SIZE
                                        == 0
                                    ):
                                        assert training_trans_aux is not None
                                        assert training_conn_aux is not None
                                        training_trans_aux.commit()
                                        training_trans_aux = training_conn_aux.begin()
                            elif use_courses_batch:
                                courses_buffer_aux.append(parsed)
                                count += 1
                                if len(courses_buffer_aux) >= _MASTER_BATCH_UPSERT_SIZE:
                                    loaders_courses.upsert_courses_batch(
                                        courses_conn_aux, courses_buffer_aux
                                    )
                                    courses_count_aux += len(courses_buffer_aux)
                                    courses_buffer_aux.clear()
                                    if (
                                        courses_count_aux % _MASTER_BATCH_COMMIT_SIZE
                                        == 0
                                    ):
                                        assert courses_trans_aux is not None
                                        assert courses_conn_aux is not None
                                        courses_trans_aux.commit()
                                        courses_trans_aux = courses_conn_aux.begin()
                            else:
                                handler(parsed)
                                count += 1
                    if use_training_batch and training_conn_aux is not None:
                        if training_buffer:
                            loaders_training.upsert_training_records_batch(
                                training_conn_aux, training_buffer
                            )
                        if training_trans_aux is not None:
                            try:
                                training_trans_aux.commit()
                            except Exception:
                                training_trans_aux.rollback()
                                raise
                    if use_courses_batch and courses_conn_aux is not None:
                        if courses_buffer_aux:
                            loaders_courses.upsert_courses_batch(
                                courses_conn_aux, courses_buffer_aux
                            )
                        if courses_trans_aux is not None:
                            try:
                                courses_trans_aux.commit()
                            except Exception:
                                courses_trans_aux.rollback()
                                raise
                finally:
                    if training_conn_aux is not None:
                        try:
                            training_conn_aux.close()
                        except Exception:
                            pass
                    if courses_conn_aux is not None:
                        try:
                            courses_conn_aux.close()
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
        last_log_status = -1
        last_log_time = 0.0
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
            phase == "masters"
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
        phase: Literal["races", "odds", "masters"] = "races",
        masters_format: Optional[Literal["old", "new"]] = None,
        current_dataspec: Optional[str] = None,
        record_iter: Optional[
            Iterator[Tuple[int, Optional[bytes], Optional[str]]]
        ] = None,
        total_record_count: Optional[int] = None,
        max_files: Optional[int] = None,
        max_races: Optional[int] = None,
        max_records_per_file: Optional[int] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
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
            max_files: 開発モード用。このファイル数まで読んだら打ち切り。
            max_races: 開発モード用。phase=races のとき、このレース数まで処理したら打ち切り。
            max_records_per_file: 開発モード用。phase=masters のとき、1ファイルあたりこの件数まで処理し、
                                  以降は読み飛ばして次ファイルへ。APIはレコード総数を返さないため厳密な「5％」は不可。
            start_date: 指定時は phase=races かつ max_races 設定時に、この日付以降のレースのみカウントして打ち切りに含める。
            end_date: 指定時は phase=races かつ max_races 設定時に、この日付以前のレースのみカウントして打ち切りに含める。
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
        races_flushed = 0
        # レコード種別ごとの保存件数（処理・保存サマリ用）
        record_count_by_spec: Dict[str, int] = {}
        # パース vs DB の内訳（phase=masters 時のボトルネック診断用）
        parse_elapsed_total = 0.0
        db_elapsed_total = 0.0
        buffer_race_data: Optional[Dict[str, Any]] = None
        buffer_se_list: List[Dict[str, Any]] = []

        # odds フェーズ用バッチバッファ
        odds_buffer: List[Dict[str, Any]] = []
        odds_timeseries_buffer: List[Dict[str, Any]] = []
        payout_buffer: List[Dict[str, Any]] = []
        ticket_count_buffer: List[Dict[str, Any]] = []
        BATCH_SIZE = 1000

        # phase=races 時: HC/WC（調教）をバッチUPSERT（200件ごと）＋コミット（1000件ごと）
        training_records_buffer: List[Dict[str, Any]] = []
        training_conn: Optional[Any] = None
        training_trans: Optional[Any] = None
        training_record_count = 0

        buffer_size = 60000

        def _flush_training_buffers() -> None:
            """調教バッファをすべてフラッシュし、training_record_count を更新する。"""
            nonlocal training_record_count
            if training_conn is None or not training_records_buffer:
                return
            loaders_training.upsert_training_records_batch(
                training_conn, training_records_buffer
            )
            training_record_count += len(training_records_buffer)
            training_records_buffer.clear()

        def _close_training_stream() -> None:
            """調教バッファをフラッシュし、コミット・クローズする。"""
            nonlocal training_conn, training_trans
            if training_conn is None:
                return
            _flush_training_buffers()
            try:
                if training_trans is not None:
                    training_trans.commit()
            except Exception:
                if training_trans is not None:
                    training_trans.rollback()
                raise
            finally:
                training_conn.close()
                training_conn = None
                training_trans = None

        # phase=races 時: CS（コース）をバッチUPSERT（200件ごと）＋コミット（1000件ごと）
        courses_buffer: List[Dict[str, Any]] = []
        courses_conn: Optional[Any] = None
        courses_trans: Optional[Any] = None
        courses_record_count = 0

        def _flush_courses_buffers() -> None:
            """コースバッファをすべてフラッシュし、courses_record_count を更新する。"""
            nonlocal courses_record_count
            if courses_conn is None or not courses_buffer:
                return
            loaders_courses.upsert_courses_batch(courses_conn, courses_buffer)
            courses_record_count += len(courses_buffer)
            courses_buffer.clear()

        def _close_courses_stream() -> None:
            """コースバッファをフラッシュし、コミット・クローズする。"""
            nonlocal courses_conn, courses_trans
            if courses_conn is None:
                return
            _flush_courses_buffers()
            try:
                if courses_trans is not None:
                    courses_trans.commit()
            except Exception:
                if courses_trans is not None:
                    courses_trans.rollback()
                raise
            finally:
                courses_conn.close()
                courses_conn = None
                courses_trans = None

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

        # phase=masters 時: 1コネクションでバッチコミット（1000件ごと）＋バッチUPSERT（200件ごと）
        master_conn: Optional[Any] = None
        master_trans: Optional[Any] = None
        master_record_count = 0
        breeders_buffer: List[Dict[str, Any]] = []
        owners_buffer: List[Dict[str, Any]] = []
        jockeys_buffer: List[Dict[str, Any]] = []
        trainers_buffer: List[Dict[str, Any]] = []
        horses_buffer: List[Dict[str, Any]] = []

        def _flush_master_buffers() -> None:
            """マスタバッファをすべてフラッシュし、master_record_count を更新する。"""
            nonlocal master_record_count
            if master_conn is None:
                return
            if breeders_buffer:
                loaders_masters.upsert_breeders_batch(master_conn, breeders_buffer)
                master_record_count += len(breeders_buffer)
                breeders_buffer.clear()
            if owners_buffer:
                loaders_masters.upsert_owners_batch(master_conn, owners_buffer)
                master_record_count += len(owners_buffer)
                owners_buffer.clear()
            if jockeys_buffer:
                loaders_masters.upsert_jockeys_batch(master_conn, jockeys_buffer)
                master_record_count += len(jockeys_buffer)
                jockeys_buffer.clear()
            if trainers_buffer:
                loaders_masters.upsert_trainers_batch(master_conn, trainers_buffer)
                master_record_count += len(trainers_buffer)
                trainers_buffer.clear()
            if horses_buffer:
                loaders_masters.upsert_horses_batch(master_conn, horses_buffer)
                master_record_count += len(horses_buffer)
                horses_buffer.clear()

        while True:
            try:
                if record_iter is not None:
                    rec = next(record_iter, (0, None, None))
                    t_after_get = time.monotonic()
                else:
                    t_before_get = time.monotonic()
                    rec = self.api.jv_gets(buffer_size)
                    t_after_get = time.monotonic()
                    jv_gets_elapsed_file += t_after_get - t_before_get
                return_code, data, filename = rec

                if return_code > 0:
                    # 正常にレコードを読み込み
                    if data:
                        # O5/O6/H6 は完全スキップ（デコードせず読み飛ばし・高速化）
                        if (
                            phase == "odds"
                            and len(data) >= 2
                            and data[:2] in (b"O5", b"O6", b"H6")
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
                        if phase == "masters":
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
                        ):
                            continue
                        # phase "masters": DIFN の UM, KS, CH, BN, BR のみ処理（RA, SE, RC 等はスキップ）
                        if phase == "masters" and record_spec not in (
                            "UM",
                            "KS",
                            "CH",
                            "BN",
                            "BR",
                        ):
                            continue
                        # 開発モード: 1ファイルあたりの処理件数制限（レコード総数はAPIで取れないため N 件で打ち切り）
                        if (
                            phase == "masters"
                            and max_records_per_file is not None
                            and record_count_in_file >= max_records_per_file
                        ):
                            continue
                        # マスタ: UM, KS, CH, BN, BR, CS → バッファに追加し 200 件でバッチ UPSERT
                        if record_spec == "BR":
                            if phase == "masters":
                                if master_conn is None:
                                    master_conn = self.engine.connect()
                                    master_trans = master_conn.begin()
                                breeders_buffer.append(parsed)
                                if len(breeders_buffer) >= _MASTER_BATCH_UPSERT_SIZE:
                                    t_db_start = time.monotonic()
                                    loaders_masters.upsert_breeders_batch(
                                        master_conn, breeders_buffer
                                    )
                                    master_record_count += len(breeders_buffer)
                                    breeders_buffer.clear()
                                    db_elapsed_total += time.monotonic() - t_db_start
                                    if (
                                        master_record_count % _MASTER_BATCH_COMMIT_SIZE
                                        == 0
                                    ):
                                        master_trans.commit()
                                        master_trans = master_conn.begin()
                                        logger.debug(
                                            "マスタ %s 件コミット（累計 %s 件）",
                                            _MASTER_BATCH_COMMIT_SIZE,
                                            master_record_count,
                                        )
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
                                if master_conn is None:
                                    master_conn = self.engine.connect()
                                    master_trans = master_conn.begin()
                                owners_buffer.append(parsed)
                                if len(owners_buffer) >= _MASTER_BATCH_UPSERT_SIZE:
                                    t_db_start = time.monotonic()
                                    loaders_masters.upsert_owners_batch(
                                        master_conn, owners_buffer
                                    )
                                    master_record_count += len(owners_buffer)
                                    owners_buffer.clear()
                                    db_elapsed_total += time.monotonic() - t_db_start
                                    if (
                                        master_record_count % _MASTER_BATCH_COMMIT_SIZE
                                        == 0
                                    ):
                                        master_trans.commit()
                                        master_trans = master_conn.begin()
                                        logger.debug(
                                            "マスタ %s 件コミット（累計 %s 件）",
                                            _MASTER_BATCH_COMMIT_SIZE,
                                            master_record_count,
                                        )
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
                                if master_conn is None:
                                    master_conn = self.engine.connect()
                                    master_trans = master_conn.begin()
                                jockeys_buffer.append(parsed)
                                if len(jockeys_buffer) >= _MASTER_BATCH_UPSERT_SIZE:
                                    t_db_start = time.monotonic()
                                    loaders_masters.upsert_jockeys_batch(
                                        master_conn, jockeys_buffer
                                    )
                                    master_record_count += len(jockeys_buffer)
                                    jockeys_buffer.clear()
                                    db_elapsed_total += time.monotonic() - t_db_start
                                    if (
                                        master_record_count % _MASTER_BATCH_COMMIT_SIZE
                                        == 0
                                    ):
                                        master_trans.commit()
                                        master_trans = master_conn.begin()
                                        logger.debug(
                                            "マスタ %s 件コミット（累計 %s 件）",
                                            _MASTER_BATCH_COMMIT_SIZE,
                                            master_record_count,
                                        )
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
                                if master_conn is None:
                                    master_conn = self.engine.connect()
                                    master_trans = master_conn.begin()
                                trainers_buffer.append(parsed)
                                if len(trainers_buffer) >= _MASTER_BATCH_UPSERT_SIZE:
                                    t_db_start = time.monotonic()
                                    loaders_masters.upsert_trainers_batch(
                                        master_conn, trainers_buffer
                                    )
                                    master_record_count += len(trainers_buffer)
                                    trainers_buffer.clear()
                                    db_elapsed_total += time.monotonic() - t_db_start
                                    if (
                                        master_record_count % _MASTER_BATCH_COMMIT_SIZE
                                        == 0
                                    ):
                                        master_trans.commit()
                                        master_trans = master_conn.begin()
                                        logger.debug(
                                            "マスタ %s 件コミット（累計 %s 件）",
                                            _MASTER_BATCH_COMMIT_SIZE,
                                            master_record_count,
                                        )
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
                                if master_conn is None:
                                    master_conn = self.engine.connect()
                                    master_trans = master_conn.begin()
                                horses_buffer.append(parsed)
                                if len(horses_buffer) >= _MASTER_BATCH_UPSERT_SIZE:
                                    t_db_start = time.monotonic()
                                    loaders_masters.upsert_horses_batch(
                                        master_conn, horses_buffer
                                    )
                                    master_record_count += len(horses_buffer)
                                    horses_buffer.clear()
                                    db_elapsed_total += time.monotonic() - t_db_start
                                    if (
                                        master_record_count % _MASTER_BATCH_COMMIT_SIZE
                                        == 0
                                    ):
                                        master_trans.commit()
                                        master_trans = master_conn.begin()
                                        logger.debug(
                                            "マスタ %s 件コミット（累計 %s 件）",
                                            _MASTER_BATCH_COMMIT_SIZE,
                                            master_record_count,
                                        )
                            else:
                                loaders_masters.upsert_horse(self.engine, parsed)
                            record_count += 1
                            record_count_by_spec["UM"] = (
                                record_count_by_spec.get("UM", 0) + 1
                            )
                            if phase == "masters":
                                record_count_in_file += 1
                        elif record_spec == "CS":
                            if phase == "races":
                                if courses_conn is None:
                                    courses_conn = self.engine.connect()
                                    courses_trans = courses_conn.begin()
                                courses_buffer.append(parsed)
                                if len(courses_buffer) >= _MASTER_BATCH_UPSERT_SIZE:
                                    t_db_start = time.monotonic()
                                    _flush_courses_buffers()
                                    db_elapsed_total += time.monotonic() - t_db_start
                                    if (
                                        courses_record_count % _MASTER_BATCH_COMMIT_SIZE
                                        == 0
                                        and courses_record_count > 0
                                    ):
                                        assert courses_trans is not None
                                        courses_trans.commit()
                                        courses_trans = courses_conn.begin()
                                        logger.debug(
                                            "コース %s 件コミット（累計 %s 件）",
                                            _MASTER_BATCH_COMMIT_SIZE,
                                            courses_record_count,
                                        )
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
                                if training_conn is None:
                                    training_conn = self.engine.connect()
                                    training_trans = training_conn.begin()
                                training_records_buffer.append(parsed)
                                if (
                                    len(training_records_buffer)
                                    >= _MASTER_BATCH_UPSERT_SIZE
                                ):
                                    t_db_start = time.monotonic()
                                    _flush_training_buffers()
                                    db_elapsed_total += time.monotonic() - t_db_start
                                    if (
                                        training_record_count
                                        % _MASTER_BATCH_COMMIT_SIZE
                                        == 0
                                        and training_record_count > 0
                                    ):
                                        assert training_trans is not None
                                        training_trans.commit()
                                        training_trans = training_conn.begin()
                                        logger.debug(
                                            "調教 %s 件コミット（累計 %s 件）",
                                            _MASTER_BATCH_COMMIT_SIZE,
                                            training_record_count,
                                        )
                            record_count += 1
                            record_count_by_spec["HC"] = (
                                record_count_by_spec.get("HC", 0) + 1
                            )
                        elif record_spec == "WC":
                            if phase == "races":
                                if training_conn is None:
                                    training_conn = self.engine.connect()
                                    training_trans = training_conn.begin()
                                training_records_buffer.append(parsed)
                                if (
                                    len(training_records_buffer)
                                    >= _MASTER_BATCH_UPSERT_SIZE
                                ):
                                    t_db_start = time.monotonic()
                                    _flush_training_buffers()
                                    db_elapsed_total += time.monotonic() - t_db_start
                                    if (
                                        training_record_count
                                        % _MASTER_BATCH_COMMIT_SIZE
                                        == 0
                                        and training_record_count > 0
                                    ):
                                        assert training_trans is not None
                                        training_trans.commit()
                                        training_trans = training_conn.begin()
                                        logger.debug(
                                            "調教 %s 件コミット（累計 %s 件）",
                                            _MASTER_BATCH_COMMIT_SIZE,
                                            training_record_count,
                                        )
                            record_count += 1
                            record_count_by_spec["WC"] = (
                                record_count_by_spec.get("WC", 0) + 1
                            )
                        elif record_spec == "O1":
                            # O1: 単勝・複勝・枠連の確定値は odds に、単勝の履歴は odds_win_history に投入
                            for row in parsed.get("rows") or []:
                                if (
                                    row.get("odds_type") == "win"
                                    and row.get("race_date")
                                    and row.get("announcement_time")
                                ):
                                    odds_timeseries_buffer.append(row)
                                odds_buffer.append(
                                    row
                                )  # 単複枠の確定値（最後の値が UPSERT で残る）
                            if len(odds_timeseries_buffer) >= BATCH_SIZE:
                                loaders_odds.upsert_odds_win_history_batch(
                                    self.engine,
                                    odds_timeseries_buffer,
                                    self._race_exists_cached,
                                )
                                odds_timeseries_buffer.clear()
                            if len(odds_buffer) >= BATCH_SIZE:
                                loaders_odds.upsert_odds_batch(
                                    self.engine, odds_buffer, self._race_exists_cached
                                )
                                odds_buffer.clear()
                            record_count += 1
                            record_count_by_spec["O1"] = (
                                record_count_by_spec.get("O1", 0) + 1
                            )
                        elif record_spec in ("O2", "O3", "O4"):
                            # O2〜O4: 馬連・ワイド・馬単の確定値（事後情報）を odds に保存
                            for row in parsed.get("rows") or []:
                                odds_buffer.append(row)
                            if len(odds_buffer) >= BATCH_SIZE:
                                loaders_odds.upsert_odds_batch(
                                    self.engine, odds_buffer, self._race_exists_cached
                                )
                                odds_buffer.clear()
                            record_count += 1
                            record_count_by_spec[record_spec] = (
                                record_count_by_spec.get(record_spec, 0) + 1
                            )
                        elif record_spec == "HR":
                            # HR: 払戻フル保持 → payouts（的中・回収率シミュレーション）
                            for row in parsed.get("rows") or []:
                                payout_buffer.append(row)
                            if len(payout_buffer) >= BATCH_SIZE:
                                loaders_odds.upsert_payout_batch(
                                    self.engine,
                                    payout_buffer,
                                    self._race_exists_cached,
                                )
                                payout_buffer.clear()
                            record_count += 1
                            record_count_by_spec["HR"] = (
                                record_count_by_spec.get("HR", 0) + 1
                            )
                        elif record_spec == "H1":
                            # H1: 票数 → ticket_counts（大口検知の主役）
                            for row in parsed.get("rows") or []:
                                ticket_count_buffer.append(row)
                            if len(ticket_count_buffer) >= BATCH_SIZE:
                                loaders_odds.upsert_ticket_count_batch(
                                    self.engine,
                                    ticket_count_buffer,
                                    self._race_exists_cached,
                                )
                                ticket_count_buffer.clear()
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
                            # 前のレースがあれば 1 トランザクションで race + race_entries をフラッシュ
                            # 指定期間外のレースは保存しない（end_date を効かせる）
                            if buffer_race_data is not None:
                                if _race_in_date_range(
                                    buffer_race_data, start_date, end_date
                                ):
                                    loaders_races.flush_race_and_entries(
                                        self.engine,
                                        buffer_race_data,
                                        buffer_se_list,
                                    )
                                    record_count += 1 + len(buffer_se_list)
                                # --dev 時: 指定期間外のレースはカウントせず、期間内のレースが max_races に達するまで続ける
                                ctx_prev = loaders_races.build_race_context(
                                    buffer_race_data
                                )
                                if ctx_prev is not None and max_races is not None:
                                    _, race_date_str, *_ = ctx_prev
                                    try:
                                        race_date_obj = datetime.strptime(
                                            race_date_str, "%Y-%m-%d"
                                        ).date()
                                        if (
                                            start_date
                                            and end_date
                                            and (
                                                race_date_obj < start_date
                                                or race_date_obj > end_date
                                            )
                                        ):
                                            pass  # 期間外のため races_flushed は増やさない
                                        else:
                                            races_flushed += 1
                                            if races_flushed >= max_races:
                                                self._update_interval_days()
                                                self._clear_race_id_cache()
                                                jv_gets_total_phase += (
                                                    jv_gets_elapsed_file
                                                )
                                                self._log_bottleneck_summary(
                                                    phase,
                                                    phase_started_at,
                                                    jv_gets_total_phase,
                                                )
                                                phase_elapsed = (
                                                    time.monotonic() - phase_started_at
                                                )
                                                logger.info(
                                                    "データ読み込み完了（phase=races, 開発モード打ち切り）: "
                                                    "%s レース処理（%s）",
                                                    races_flushed,
                                                    _format_elapsed(phase_elapsed),
                                                )
                                                _close_training_stream()
                                                _close_courses_stream()
                                                return
                                    except (ValueError, TypeError):
                                        races_flushed += 1
                                        if races_flushed >= max_races:
                                            self._update_interval_days()
                                            self._clear_race_id_cache()
                                            jv_gets_total_phase += jv_gets_elapsed_file
                                            self._log_bottleneck_summary(
                                                phase,
                                                phase_started_at,
                                                jv_gets_total_phase,
                                            )
                                            phase_elapsed = (
                                                time.monotonic() - phase_started_at
                                            )
                                            logger.info(
                                                "データ読み込み完了（phase=races, 開発モード打ち切り）: "
                                                "%s レース処理（%s）",
                                                races_flushed,
                                                _format_elapsed(phase_elapsed),
                                            )
                                            _close_training_stream()
                                            _close_courses_stream()
                                            return
                                else:
                                    races_flushed += 1
                                    if (
                                        max_races is not None
                                        and races_flushed >= max_races
                                    ):
                                        self._update_interval_days()
                                        self._clear_race_id_cache()
                                        jv_gets_total_phase += jv_gets_elapsed_file
                                        self._log_bottleneck_summary(
                                            phase,
                                            phase_started_at,
                                            jv_gets_total_phase,
                                        )
                                        phase_elapsed = (
                                            time.monotonic() - phase_started_at
                                        )
                                        logger.info(
                                            "データ読み込み完了（phase=races, 開発モード打ち切り）: "
                                            "%s レース処理（%s）",
                                            races_flushed,
                                            _format_elapsed(phase_elapsed),
                                        )
                                        _close_training_stream()
                                        _close_courses_stream()
                                        return
                            buffer_race_data = parsed
                            buffer_se_list.clear()
                            record_count_by_spec["RA"] = (
                                record_count_by_spec.get("RA", 0) + 1
                            )
                            # RA 到着時点で races を即時 UPSERT する（SE が先に来て minimal で
                            # 作成された場合も、後から RA で上書きされフル項目が入る）。
                            # 指定期間外のレースは保存しない（end_date を効かせる）
                            if _race_in_date_range(parsed, start_date, end_date):
                                loaders_races.upsert_race_from_ra(self.engine, parsed)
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
                                        loaders_races.flush_race_and_entries(
                                            self.engine,
                                            buffer_race_data,
                                            buffer_se_list,
                                        )
                                        record_count += 1 + len(buffer_se_list)
                                    ctx_prev = loaders_races.build_race_context(
                                        buffer_race_data
                                    )
                                    count_this = True
                                    if (
                                        ctx_prev is not None
                                        and max_races is not None
                                        and start_date is not None
                                        and end_date is not None
                                    ):
                                        _, race_date_str, *_ = ctx_prev
                                        try:
                                            race_date_obj = datetime.strptime(
                                                race_date_str, "%Y-%m-%d"
                                            ).date()
                                            if (
                                                race_date_obj < start_date
                                                or race_date_obj > end_date
                                            ):
                                                count_this = False
                                        except (ValueError, TypeError):
                                            pass
                                    if count_this:
                                        races_flushed += 1
                                        if (
                                            max_races is not None
                                            and races_flushed >= max_races
                                        ):
                                            self._update_interval_days()
                                            self._clear_race_id_cache()
                                            jv_gets_total_phase += jv_gets_elapsed_file
                                            self._log_bottleneck_summary(
                                                phase,
                                                phase_started_at,
                                                jv_gets_total_phase,
                                            )
                                            phase_elapsed = (
                                                time.monotonic() - phase_started_at
                                            )
                                            logger.info(
                                                "データ読み込み完了（phase=races, 開発モード打ち切り）: "
                                                "%s レース処理（%s）",
                                                races_flushed,
                                                _format_elapsed(phase_elapsed),
                                            )
                                            _close_training_stream()
                                            _close_courses_stream()
                                            return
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
                    # ファイルの切替
                    record_count_in_file = 0
                    reading_count += 1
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
                    if max_files is not None and reading_count >= max_files:
                        self._log_bottleneck_summary(
                            phase, phase_started_at, jv_gets_total_phase
                        )
                        logger.info(
                            "データ読み込み完了（phase=%s, 開発モード打ち切り）: "
                            "%s ファイル, %s レコード（%s）",
                            phase,
                            reading_count,
                            record_count,
                            _format_elapsed(time.monotonic() - phase_started_at),
                        )
                        _close_training_stream()
                        _close_courses_stream()
                        return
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
                            loaders_races.flush_race_and_entries(
                                self.engine,
                                buffer_race_data,
                                buffer_se_list,
                            )
                            record_count += 1 + len(buffer_se_list)
                    # odds フェーズ: 残りバッファをフラッシュ
                    if odds_buffer:
                        loaders_odds.upsert_odds_batch(
                            self.engine, odds_buffer, self._race_exists_cached
                        )
                        odds_buffer.clear()
                    if odds_timeseries_buffer:
                        loaders_odds.upsert_odds_win_history_batch(
                            self.engine,
                            odds_timeseries_buffer,
                            self._race_exists_cached,
                        )
                        odds_timeseries_buffer.clear()
                    if payout_buffer:
                        loaders_odds.upsert_payout_batch(
                            self.engine,
                            payout_buffer,
                            self._race_exists_cached,
                        )
                        payout_buffer.clear()
                    if ticket_count_buffer:
                        loaders_odds.upsert_ticket_count_batch(
                            self.engine,
                            ticket_count_buffer,
                            self._race_exists_cached,
                        )
                        ticket_count_buffer.clear()
                    # phase=races 時: 調教・コースバッファをフラッシュしてからコミット・クローズ
                    _close_training_stream()
                    _close_courses_stream()
                    # phase=races 時のみ: interval_days（前走からの日数）を一括計算
                    if phase == "races":
                        self._update_interval_days()
                    # キャッシュクリア
                    self._clear_race_id_cache()
                    self._log_bottleneck_summary(
                        phase,
                        phase_started_at,
                        jv_gets_total_phase,
                        parse_elapsed=parse_elapsed_total
                        if phase == "masters"
                        else None,
                        db_elapsed=db_elapsed_total if phase == "masters" else None,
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
                    if master_conn is not None:
                        _flush_master_buffers()
                        try:
                            if master_trans is not None:
                                master_trans.commit()
                        except Exception:
                            if master_trans is not None:
                                master_trans.rollback()
                            raise
                        finally:
                            master_conn.close()
                    break

                else:
                    # エラー
                    raise RuntimeError(f"JVGetsエラー: {return_code}")

            except Exception as e:
                if master_conn is not None:
                    try:
                        if master_trans is not None:
                            master_trans.rollback()
                    except Exception:
                        pass
                    finally:
                        try:
                            master_conn.close()
                        except Exception:
                            pass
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
        """races に race_id が存在するか（キャッシュ付き）."""
        if race_id in self._race_id_cache:
            return True
        exists = self._race_exists(conn, race_id)
        if exists:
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
        with self.engine.begin() as conn:
            result = conn.execute(
                text("""
                    UPDATE race_entries re
                    SET interval_days = (
                        SELECT (re.race_date - MAX(re2.race_date))::INTEGER
                        FROM race_entries re2
                        WHERE re2.horse_cd = re.horse_cd
                          AND re2.race_date < re.race_date
                          AND (
                              re2.post_final_position IS NOT NULL
                              OR re2.exception_cd IN ('4', '5', '6')
                          )
                    )
                    WHERE re.interval_days IS NULL
                """)
            )
            if result.rowcount and result.rowcount > 0:
                logger.info("interval_days を %s 件更新しました", result.rowcount)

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
