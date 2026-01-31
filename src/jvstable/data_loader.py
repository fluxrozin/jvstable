"""データ取得・加工・保存のメインモジュール."""

import json
import logging
import time
from datetime import date, datetime
from typing import Any, Dict, Iterator, List, Literal, Optional, Tuple

from sqlalchemy import text
from sqlalchemy.engine import Engine

from jvstable.database import create_engine_from_env
from jvstable.jra_api import JRAVanAPI
from jvstable.jv_data_parser import parse_record
from jvstable.loaders import _common as loaders_common
from jvstable.loaders import masters as loaders_masters
from jvstable.loaders import odds as loaders_odds
from jvstable.loaders import races as loaders_races
from jvstable.retry import with_retry

# ルートロガーの設定は cli で行う。ここでは basicConfig を呼ばない（
# cli がターミナル=INFO・ファイル=DEBUG に振り分けるため、ルートは DEBUG にしておく必要がある）
logger = logging.getLogger(__name__)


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
        logger.info(
            "データ取得開始: %s ～ %s（phase=%s, RACE option=%s%s）",
            start_date,
            end_date,
            phase,
            "4(セットアップ)" if use_setup_for_race else "1(通常)",
            dev_note,
        )

        try:
            fromtime = start_date.strftime("%Y%m%d") + "000000"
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
                    if downloadcount_diff > 0:
                        self._wait_for_download(downloadcount_diff)
                    self._read_and_save_data(
                        readcount_diff,
                        courses,
                        phase="masters",
                        masters_format="old",
                        max_files=dev_max_master_files,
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
                    if downloadcount_difn > 0:
                        self._wait_for_download(downloadcount_difn)
                    self._read_and_save_data(
                        readcount_difn,
                        courses,
                        phase="masters",
                        masters_format="new",
                        max_files=dev_max_master_files,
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
                    return

            return_code, readcount, downloadcount, lastfiletimestamp = with_retry(
                lambda: self.api.jv_open(
                    dataspec=dataspec,
                    fromtime=fromtime,
                    option=option_race,
                ),
                should_retry=lambda r: r[0] != 0,
                delays=(1.0, 2.0, 4.0),
            )

            if readcount == 0:
                logger.warning("該当するデータがありません")
                return

            logger.info(
                f"データ取得: 読み込みファイル数={readcount}, "
                f"ダウンロードファイル数={downloadcount}"
            )

            if downloadcount > 0:
                self._wait_for_download(downloadcount)

            if phase == "races":
                self._read_and_save_data(
                    readcount,
                    courses,
                    phase="races",
                    max_races=dev_max_races,
                )
                elapsed = time.monotonic() - started_at
                logger.info("レース・出走馬完了（%s）", _format_elapsed(elapsed))
                elapsed = time.monotonic() - started_at
                logger.info(
                    "データ取得完了: 最終タイムスタンプ=%s（合計 %s）",
                    lastfiletimestamp,
                    _format_elapsed(elapsed),
                )
                return

            if phase == "odds":
                self._read_and_save_data(readcount, courses, phase="odds")
                elapsed = time.monotonic() - started_at
                logger.info(
                    "データ取得完了（phase=odds）: 最終タイムスタンプ=%s（合計 %s）",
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
            "【ボトルネック監査サマリ】phase=%s: 合計 %s, "
            "JV-Link読取 %s (%.1f%%), パース+DB %s (%.1f%%). 主因: %s",
            phase,
            _format_elapsed(phase_elapsed),
            _format_elapsed(jv_gets_total_phase),
            pct_jv,
            _format_elapsed(parse_plus_db_total),
            pct_parse_db,
            main_cause,
        )

    def _read_and_save_data(
        self,
        readcount: int,
        courses: Optional[List[str]] = None,
        *,
        phase: Literal["races", "odds", "masters"] = "races",
        masters_format: Optional[Literal["old", "new"]] = None,
        record_iter: Optional[
            Iterator[Tuple[int, Optional[bytes], Optional[str]]]
        ] = None,
        total_record_count: Optional[int] = None,
        max_files: Optional[int] = None,
        max_races: Optional[int] = None,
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
            record_iter: 指定時は JVGets の代わりにこのイテレータから読む
            total_record_count: 全体レコード数（指定時は進捗を「処理済み/全体」で表示）
            max_files: 開発モード用。このファイル数まで読んだら打ち切り。
            max_races: 開発モード用。phase=races のとき、このレース数まで処理したら打ち切り。
        """
        phase_started_at = time.monotonic()
        last_file_at = phase_started_at
        jv_gets_elapsed_file = 0.0
        jv_gets_total_phase = 0.0
        logger.info(
            "データ読み込み開始（phase=%s, 予定ファイル数=%s）",
            phase,
            readcount,
        )
        reading_count = 0
        record_count = 0
        races_flushed = 0
        buffer_race_data: Optional[Dict[str, Any]] = None
        buffer_se_list: List[Dict[str, Any]] = []

        # odds フェーズ用バッチバッファ
        odds_buffer: List[Dict[str, Any]] = []
        odds_timeseries_buffer: List[Dict[str, Any]] = []
        payout_buffer: List[Dict[str, Any]] = []
        ticket_count_buffer: List[Dict[str, Any]] = []
        BATCH_SIZE = 1000

        buffer_size = 60000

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
                        parsed = parse_record(
                            data,
                            masters_format=masters_format
                            if phase == "masters"
                            else None,
                        )
                        if not parsed:
                            continue
                        record_spec = parsed.get("record_spec", "")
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
                        # マスタ: UM, KS, CH, BN, BR, CS → 先に UPSERT
                        if record_spec == "BR":
                            loaders_masters.upsert_breeder(self.engine, parsed)
                            record_count += 1
                        elif record_spec == "BN":
                            loaders_masters.upsert_owner(self.engine, parsed)
                            record_count += 1
                        elif record_spec == "KS":
                            loaders_masters.upsert_jockey(self.engine, parsed)
                            record_count += 1
                        elif record_spec == "CH":
                            loaders_masters.upsert_trainer(self.engine, parsed)
                            record_count += 1
                        elif record_spec == "UM":
                            loaders_masters.upsert_horse(self.engine, parsed)
                            record_count += 1
                        elif record_spec == "CS":
                            self._upsert_course(parsed)
                            record_count += 1
                        elif record_spec == "HC":
                            self._upsert_training_record(parsed)
                            record_count += 1
                        elif record_spec == "WC":
                            self._upsert_training_record(parsed)
                            record_count += 1
                        elif record_spec == "O1":
                            # O1: 単勝・複勝・枠連の確定値は odds に、単勝の時系列は odds_tansyo_series に投入
                            for row in parsed.get("rows") or []:
                                if (
                                    row.get("odds_type") == "tansyo"
                                    and row.get("race_date")
                                    and row.get("announcement_time")
                                ):
                                    odds_timeseries_buffer.append(row)
                                odds_buffer.append(
                                    row
                                )  # 単複枠の確定値（最後の値が UPSERT で残る）
                            if len(odds_timeseries_buffer) >= BATCH_SIZE:
                                loaders_odds.upsert_odds_tansyo_series_batch(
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
                            if buffer_race_data is not None:
                                loaders_races.flush_race_and_entries(
                                    self.engine,
                                    buffer_race_data,
                                    buffer_se_list,
                                )
                                record_count += 1 + len(buffer_se_list)
                                races_flushed += 1
                                if max_races is not None and races_flushed >= max_races:
                                    self._update_interval_days()
                                    self._clear_race_id_cache()
                                    jv_gets_total_phase += jv_gets_elapsed_file
                                    self._log_bottleneck_summary(
                                        phase, phase_started_at, jv_gets_total_phase
                                    )
                                    phase_elapsed = time.monotonic() - phase_started_at
                                    logger.info(
                                        "データ読み込み完了（phase=races, 開発モード打ち切り）: "
                                        "%s レース処理（%s）",
                                        races_flushed,
                                        _format_elapsed(phase_elapsed),
                                    )
                                    return
                            buffer_race_data = parsed
                            buffer_se_list.clear()
                            # RA 到着時点で races を即時 UPSERT する（SE が先に来て minimal で
                            # 作成された場合も、後から RA で上書きされフル項目が入る）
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
                                else:
                                    loaders_races.flush_race_and_entries(
                                        self.engine,
                                        buffer_race_data,
                                        buffer_se_list,
                                    )
                                    record_count += 1 + len(buffer_se_list)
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
                        "（phase=%s）1ファイル分: 合計 %s "
                        "(JV-Link読取 %s (%.1f%%), パース+DB %s (%.1f%%)), "
                        "累計 %s ファイル %s レコード",
                        phase,
                        _format_elapsed(elapsed_file),
                        _format_elapsed(jv_gets_elapsed_file),
                        pct_jv,
                        _format_elapsed(parse_plus_db_elapsed),
                        pct_parse_db,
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
                        return
                    if total_record_count is not None:
                        logger.info(
                            "（phase=%s）進捗: %s/%s ファイル, %s/%s レコード",
                            phase,
                            reading_count,
                            readcount,
                            record_count,
                            total_record_count,
                        )
                    else:
                        logger.info(
                            "（phase=%s）進捗: %s/%s ファイル, %s レコード処理済み",
                            phase,
                            reading_count,
                            readcount,
                            record_count,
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
                        "（phase=%s）最終ファイル分: 合計 %s "
                        "(JV-Link読取 %s (%.1f%%), パース+DB %s (%.1f%%)), "
                        "累計 %s レコード",
                        phase,
                        _format_elapsed(elapsed_file),
                        _format_elapsed(jv_gets_elapsed_file),
                        pct_jv,
                        _format_elapsed(parse_plus_db_elapsed),
                        pct_parse_db,
                        record_count,
                    )
                    if buffer_race_data is not None:
                        loaders_races.flush_race_and_entries(
                            self.engine, buffer_race_data, buffer_se_list
                        )
                        record_count += 1 + len(buffer_se_list)
                    # odds フェーズ: 残りバッファをフラッシュ
                    if odds_buffer:
                        loaders_odds.upsert_odds_batch(
                            self.engine, odds_buffer, self._race_exists_cached
                        )
                        odds_buffer.clear()
                    if odds_timeseries_buffer:
                        loaders_odds.upsert_odds_tansyo_series_batch(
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
                    # phase=races 時のみ: interval_days（前走からの日数）を一括計算
                    if phase == "races":
                        self._update_interval_days()
                    # キャッシュクリア
                    self._clear_race_id_cache()
                    self._log_bottleneck_summary(
                        phase, phase_started_at, jv_gets_total_phase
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
                    break

                else:
                    # エラー
                    raise RuntimeError(f"JVGetsエラー: {return_code}")

            except Exception as e:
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
