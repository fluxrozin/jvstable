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
from jvstable.retry import with_retry

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

# races.chk_grade_cd で許可されている値（JV-Data コード表 2003.グレードコード: A〜L, スペース）
_ALLOWED_GRADE_CD = frozenset(("A", "B", "C", "D", "E", "F", "G", "H", "L", " "))


def _normalize_grade_cd(grade_cd: Optional[str]) -> Optional[str]:
    """DB 制約 chk_grade_cd に合うよう grade_cd を正規化する。未知コードは NULL とする（Fail-Soft）。"""
    if grade_cd is None:
        return None
    v = grade_cd.strip()
    return v if v in _ALLOWED_GRADE_CD else None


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
        phase: Literal["masters", "races", "odds", "all"] = "all",
        odds_minimal: bool = False,
    ) -> None:
        """
        指定期間のレースデータを取得して保存.

        Args:
            start_date: 開始日
            end_date: 終了日
            courses: 競馬場コードのリスト（Noneの場合は全競馬場）
            phase: "masters"=マスタのみ（DIFN）,
                   "races"=レース・出走馬のみ（RACE、DIFNは開かない）,
                   "odds"=オッズ・払戻・票数のみ（RACE）,
                   "all"=マスタ→レース・出走馬→オッズの順に実行（既定）
            odds_minimal: True のときオッズを最小限にする（単複のみ・時系列なし・キャッシュ事前投入）
        """
        started_at = time.monotonic()
        logger.info(
            "データ取得開始: %s ～ %s（phase=%s, odds_minimal=%s）",
            start_date,
            end_date,
            phase,
            odds_minimal,
        )

        try:
            fromtime = start_date.strftime("%Y%m%d") + "000000"
            dataspec = "RACE"
            # RACE は option=1（通常データ）で指定期間のレース・出走馬・オッズ等を取得。option=3,4 はセットアップ用で用途が異なる
            option_race = 1

            if phase in ("masters", "all"):
                # マスタのみ、または all のときマスタを先に取得（SE 処理時にスタブが減る）。option=4（ダイアログ無しセットアップ）で DIFN
                option_difn = 4  # 4=ダイアログ無しセットアップ（JV-Data 仕様）。環境・JV-Link によりダイアログが出る場合がある
                return_code_difn, readcount_difn, downloadcount_difn, _ = with_retry(
                    lambda: self.api.jv_open(
                        dataspec="DIFN",
                        fromtime=fromtime,
                        option=option_difn,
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
                    )
                    elapsed = time.monotonic() - started_at
                    logger.info(
                        "マスタ（UM/KS/CH/BN/BR）完了（%.1f 秒）",
                        elapsed,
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

            if phase in ("races", "all"):
                self._read_and_save_data(
                    readcount,
                    courses,
                    phase="races",
                    odds_minimal=odds_minimal,
                )
                elapsed = time.monotonic() - started_at
                logger.info("第1段階（レース・出走馬）完了（%.1f 秒）", elapsed)
            if phase == "races":
                elapsed = time.monotonic() - started_at
                logger.info(
                    "データ取得完了: 最終タイムスタンプ=%s（合計 %.1f 秒）",
                    lastfiletimestamp,
                    elapsed,
                )
                return

            if phase == "odds":
                if odds_minimal:
                    self._prewarm_race_id_cache(start_date, end_date)
                self._read_and_save_data(
                    readcount, courses, phase="odds", odds_minimal=odds_minimal
                )
                elapsed = time.monotonic() - started_at
                logger.info(
                    "データ取得完了（phase=odds）: 最終タイムスタンプ=%s（合計 %.1f 秒）",
                    lastfiletimestamp,
                    elapsed,
                )
                return

            # phase == "all": 第2段階へ
            # 一度クローズして同一条件で再オープンし、オッズ・払戻・票数のみ登録
            try:
                self.api.jv_close()
            except Exception as e:
                logger.debug("JVClose（再オープン前）: %s", e)
            return_code2, readcount2, downloadcount2, _ = with_retry(
                lambda: self.api.jv_open(
                    dataspec=dataspec,
                    fromtime=fromtime,
                    option=option_race,
                ),
                should_retry=lambda r: r[0] != 0,
                delays=(1.0, 2.0, 4.0),
            )
            if return_code2 == 0 and readcount2 > 0:
                if downloadcount2 > 0:
                    self._wait_for_download(downloadcount2)
                if odds_minimal:
                    self._prewarm_race_id_cache(start_date, end_date)
                self._read_and_save_data(
                    readcount2, courses, phase="odds", odds_minimal=odds_minimal
                )
                elapsed = time.monotonic() - started_at
                logger.info("第2段階（オッズ・払戻・票数）完了（%.1f 秒）", elapsed)
            else:
                logger.debug(
                    "第2段階スキップ: 再オープンでデータなし (readcount=%s)",
                    readcount2,
                )

            elapsed = time.monotonic() - started_at
            logger.info(
                "データ取得完了: 最終タイムスタンプ=%s（合計 %.1f 秒）",
                lastfiletimestamp,
                elapsed,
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
        logger.info("ダウンロード中: 0/%s ファイル", downloadcount)
        last_log_status = -1
        last_log_time = 0.0
        while True:
            status = self.api.jv_status()
            if status < 0:
                raise RuntimeError(f"ダウンロードエラー: {status}")
            if status == downloadcount:
                logger.info("ダウンロード完了: %s/%s ファイル", status, downloadcount)
                break
            now = time.monotonic()
            # 進捗が変わったとき、または1秒以上経過したときにログ
            if status != last_log_status or (now - last_log_time) >= 1.0:
                logger.info("ダウンロード中: %s/%s ファイル", status, downloadcount)
                last_log_status = status
                last_log_time = now
            time.sleep(0.1)  # 100ms待機

    # odds_minimal 時は単勝・複勝のみ登録するオッズ種別
    _ODDS_MINIMAL_TYPES: frozenset[str] = frozenset(("tansyo", "fukusyo"))

    def _read_and_save_data(
        self,
        readcount: int,
        courses: Optional[List[str]] = None,
        *,
        phase: Literal["races", "odds", "masters"] = "races",
        odds_minimal: bool = False,
        record_iter: Optional[
            Iterator[Tuple[int, Optional[bytes], Optional[str]]]
        ] = None,
        total_record_count: Optional[int] = None,
    ) -> None:
        """
        データを読み込んで保存.

        Args:
            readcount: 読み込み予定ファイル数
            courses: 競馬場コードのリスト（Noneの場合は全競馬場）
            phase: "races" = レース・出走馬のみ登録,
                   "odds" = オッズ・払戻・票数のみ登録,
                   "masters" = マスタ（UM, KS, CH, BN, BR）のみ登録（DIFN 用）
            odds_minimal: True のときオッズは単複のみ・時系列なし・バッチ大
            record_iter: 指定時は JVGets の代わりにこのイテレータから読む
            total_record_count: 全体レコード数（指定時は進捗を「処理済み/全体」で表示）
        """
        phase_started_at = time.monotonic()
        logger.info(
            "データ読み込み開始（phase=%s, 予定ファイル数=%s, odds_minimal=%s）",
            phase,
            readcount,
            odds_minimal,
        )
        reading_count = 0
        record_count = 0
        buffer_race_data: Optional[Dict[str, Any]] = None
        buffer_se_list: List[Dict[str, Any]] = []

        # odds フェーズ用バッチバッファ
        odds_buffer: List[Dict[str, Any]] = []
        odds_timeseries_buffer: List[Dict[str, Any]] = []
        payout_buffer: List[Dict[str, Any]] = []
        ticket_count_buffer: List[Dict[str, Any]] = []
        BATCH_SIZE = 5000 if odds_minimal else 1000

        buffer_size = 60000

        while True:
            try:
                if record_iter is not None:
                    rec = next(record_iter, (0, None, None))
                else:
                    rec = self.api.jv_gets(buffer_size)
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
                        # レコード種別でパース・ルーティング
                        parsed = parse_record(data)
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
                            self._upsert_breeder(parsed)
                            record_count += 1
                        elif record_spec == "BN":
                            self._upsert_owner(parsed)
                            record_count += 1
                        elif record_spec == "KS":
                            self._upsert_jockey(parsed)
                            record_count += 1
                        elif record_spec == "CH":
                            self._upsert_trainer(parsed)
                            record_count += 1
                        elif record_spec == "UM":
                            self._upsert_horse(parsed)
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
                                self._upsert_odds_tansyo_series_batch(
                                    odds_timeseries_buffer
                                )
                                odds_timeseries_buffer.clear()
                            if len(odds_buffer) >= BATCH_SIZE:
                                self._upsert_odds_batch(odds_buffer)
                                odds_buffer.clear()
                            record_count += 1
                        elif record_spec in ("O2", "O3", "O4"):
                            # O2〜O4: 馬連・ワイド・馬単の確定値（事後情報）を odds に保存
                            if odds_minimal:
                                record_count += 1
                                continue
                            for row in parsed.get("rows") or []:
                                odds_buffer.append(row)
                            if len(odds_buffer) >= BATCH_SIZE:
                                self._upsert_odds_batch(odds_buffer)
                                odds_buffer.clear()
                            record_count += 1
                        elif record_spec == "HR":
                            # HR: 払戻フル保持 → payouts（的中・回収率シミュレーション）
                            for row in parsed.get("rows") or []:
                                payout_buffer.append(row)
                            if len(payout_buffer) >= BATCH_SIZE:
                                self._upsert_payout_batch(payout_buffer)
                                payout_buffer.clear()
                            record_count += 1
                        elif record_spec == "H1":
                            # H1: 票数 → ticket_counts（大口検知の主役）
                            for row in parsed.get("rows") or []:
                                ticket_count_buffer.append(row)
                            if len(ticket_count_buffer) >= BATCH_SIZE:
                                self._upsert_ticket_count_batch(ticket_count_buffer)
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
                                self._flush_race_and_entries(
                                    buffer_race_data, buffer_se_list
                                )
                                record_count += 1 + len(buffer_se_list)
                            buffer_race_data = parsed
                            buffer_se_list.clear()
                            # RA 到着時点で races を即時 UPSERT する（SE が先に来て minimal で
                            # 作成された場合も、後から RA で上書きされフル項目が入る）
                            self._upsert_race_from_ra(parsed)
                        elif record_spec == "SE":
                            se_race_id = self._race_id_string_from_dict(
                                parsed.get("race_id")
                            )
                            if not se_race_id:
                                continue
                            if buffer_race_data is not None:
                                buf_race_id = self._race_id_string_from_dict(
                                    buffer_race_data.get("race_id")
                                )
                                if buf_race_id == se_race_id:
                                    buffer_se_list.append(parsed)
                                else:
                                    self._flush_race_and_entries(
                                        buffer_race_data, buffer_se_list
                                    )
                                    record_count += 1 + len(buffer_se_list)
                                    buffer_race_data = self._minimal_race_data_from_se(
                                        parsed
                                    )
                                    buffer_se_list = [parsed]
                            else:
                                buffer_race_data = self._minimal_race_data_from_se(
                                    parsed
                                )
                                buffer_se_list = [parsed]

                elif return_code == -1:
                    # ファイルの切替
                    reading_count += 1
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
                    if buffer_race_data is not None:
                        self._flush_race_and_entries(buffer_race_data, buffer_se_list)
                        record_count += 1 + len(buffer_se_list)
                    # odds フェーズ: 残りバッファをフラッシュ
                    if odds_buffer:
                        self._upsert_odds_batch(odds_buffer)
                        odds_buffer.clear()
                    if odds_timeseries_buffer:
                        self._upsert_odds_tansyo_series_batch(odds_timeseries_buffer)
                        odds_timeseries_buffer.clear()
                    if payout_buffer:
                        self._upsert_payout_batch(payout_buffer)
                        payout_buffer.clear()
                    if ticket_count_buffer:
                        self._upsert_ticket_count_batch(ticket_count_buffer)
                        ticket_count_buffer.clear()
                    # phase=races 時のみ: interval_days（前走からの日数）を一括計算
                    if phase == "races":
                        self._update_interval_days()
                    # キャッシュクリア
                    self._clear_race_id_cache()
                    phase_elapsed = time.monotonic() - phase_started_at
                    if total_record_count is not None:
                        logger.info(
                            "データ読み込み完了（phase=%s）: %s/%s ファイル, %s/%s レコード（%.1f 秒）",
                            phase,
                            reading_count,
                            readcount,
                            record_count,
                            total_record_count,
                            phase_elapsed,
                        )
                    else:
                        logger.info(
                            "データ読み込み完了（phase=%s）: %s/%s ファイル, %s レコード（%.1f 秒）",
                            phase,
                            reading_count,
                            readcount,
                            record_count,
                            phase_elapsed,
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

    def _prewarm_race_id_cache(self, start_date: date, end_date: date) -> None:
        """指定期間の race_id を races から一括取得してキャッシュに投入する."""
        self._race_id_cache.clear()
        with self.engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT race_id FROM races WHERE date >= :start_date AND date <= :end_date"
                ),
                {"start_date": start_date, "end_date": end_date},
            ).fetchall()
        for (rid,) in rows:
            self._race_id_cache.add(rid)
        logger.info(
            "race_id キャッシュを事前投入しました: %s 件（%s ～ %s）",
            len(self._race_id_cache),
            start_date,
            end_date,
        )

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

    @staticmethod
    def _race_id_string_from_dict(
        race_id_dict: Optional[Dict[str, Any]],
    ) -> Optional[str]:
        """race_id 辞書（year, month_day, jyo_cd, kaiji, nichiji, race_num）から 12 文字の race_id を返す."""
        if not race_id_dict:
            return None
        year = race_id_dict.get("year", "")
        month_day = race_id_dict.get("month_day", "")
        jyo_cd = race_id_dict.get("jyo_cd", "")
        kaiji = race_id_dict.get("kaiji", "").zfill(2)
        nichiji = race_id_dict.get("nichiji", "").zfill(2)
        race_num = race_id_dict.get("race_num", "").zfill(2)
        if not all([year, month_day, jyo_cd, kaiji, nichiji, race_num]):
            return None
        race_id = f"{year}{jyo_cd}{kaiji}{nichiji}{race_num}"
        return race_id if len(race_id) == 12 else None

    @staticmethod
    def _minimal_race_data_from_se(se: Dict[str, Any]) -> Dict[str, Any]:
        """SE の race_id 辞書から _build_race_context で扱える最小の race_data を返す（RA が先に来ない場合用）."""
        race_id_dict = se.get("race_id")
        if not race_id_dict:
            return {}
        return {"race_id": dict(race_id_dict), "race_info": {}}

    @staticmethod
    def _odds_from_jv_data(raw: Any) -> Optional[float]:
        """JV-Data のオッズ（整数で小数第1位まで保持、例: 3521=352.1）を倍率に変換する。÷10 時にエラーは None を返す。"""
        if raw is None:
            return None
        try:
            if isinstance(raw, str):
                s = raw.strip()
                if not s:
                    return None
                # 整数として解釈（小数ポイントなし）してから ÷10
                if "." in s:
                    num = float(s)
                else:
                    num = int(s)
            elif isinstance(raw, (int, float)):
                num = raw
            else:
                return None
            result = round(float(num) / 10.0, 2)
            if result < 0 or not float("-inf") < result < float("inf"):
                return None
            return result
        except (ValueError, TypeError, OverflowError):
            return None

    def _build_race_context(
        self, race_data: Dict[str, Any]
    ) -> Optional[
        tuple[
            str,
            str,
            str,
            int,
            Optional[str],
            Optional[str],
            Optional[str],
            Optional[str],
            Optional[str],
        ]
    ]:
        """
        RA パース結果から race_id, race_date, course_cd, race_number と race 用フィールドを組み立てる.

        Returns:
            (race_id, race_date, course_cd, race_number, weekday_cd, race_name, race_name_sub, race_name_short_10, race_name_short_6) または None
        """
        race_id_data = race_data.get("race_id", {})
        year = race_id_data.get("year", "")
        month_day = race_id_data.get("month_day", "")
        jyo_cd = race_id_data.get("jyo_cd", "")
        kaiji = race_id_data.get("kaiji", "").zfill(2)
        nichiji = race_id_data.get("nichiji", "").zfill(2)
        race_num = race_id_data.get("race_num", "").zfill(2)
        if not all([year, month_day, jyo_cd, kaiji, nichiji, race_num]):
            return None
        race_id = f"{year}{jyo_cd}{kaiji}{nichiji}{race_num}"
        if len(race_id) != 12:
            return None
        date_str = f"{year}{month_day}"
        if len(date_str) != 8:
            return None
        race_date = f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:8]}"
        try:
            race_number = int(race_num) if race_num.isdigit() else 0
        except (ValueError, TypeError):
            race_number = 0
        if race_number < 1 or race_number > 12:
            return None
        race_info_data = race_data.get("race_info", {})
        weekday_cd = race_info_data.get("youbi_cd") or None
        race_name = (race_info_data.get("hondai") or "").strip() or None
        race_name_sub = (race_info_data.get("fukudai") or "").strip() or None
        race_name_short_10 = (race_info_data.get("ryakusyo10") or "").strip() or None
        race_name_short_6 = (race_info_data.get("ryakusyo6") or "").strip() or None
        return (
            race_id,
            race_date,
            jyo_cd,
            race_number,
            weekday_cd,
            race_name,
            race_name_sub,
            race_name_short_10,
            race_name_short_6,
        )

    def _upsert_race_from_ra(self, race_data: Dict[str, Any]) -> None:
        """
        RA パース結果で races を即時 UPSERT する.

        SE が先に来て minimal で races が作られた場合も、後から RA が来たときに
        このメソッドで full データに上書きされる。
        """
        ctx = self._build_race_context(race_data)
        if ctx is None:
            return
        (
            race_id,
            race_date,
            course_cd,
            race_number,
            weekday_cd,
            race_name,
            race_name_sub,
            race_name_short_10,
            race_name_short_6,
        ) = ctx
        kai = race_data.get("race_id", {}).get("kaiji", "").zfill(2)
        nichi = race_data.get("race_id", {}).get("nichiji", "").zfill(2)
        with self.engine.begin() as conn:
            self._upsert_race(
                conn,
                race_id=race_id,
                date=race_date,
                course_cd=course_cd,
                kai=kai,
                nichi=nichi,
                race_number=race_number,
                weekday_cd=weekday_cd,
                race_name=race_name,
                race_name_sub=race_name_sub,
                race_name_short_10=race_name_short_10,
                race_name_short_6=race_name_short_6,
                qualification_cd=race_data.get("qualification_cd"),
                weight_class_cd=race_data.get("weight_class_cd"),
                graded_race_info=race_data.get("graded_race_info"),
                grade_cd=_normalize_grade_cd(race_data.get("grade_cd")),
                race_class_cd=race_data.get("race_class_cd"),
                distance=race_data.get("distance"),
                track_cd=race_data.get("track_cd"),
                course_type_cd=race_data.get("course_type_cd"),
                condition_name=race_data.get("condition_name"),
                distance_before=race_data.get("distance_before"),
                track_cd_before=race_data.get("track_cd_before"),
                course_type_cd_before=race_data.get("course_type_cd_before"),
                start_time=race_data.get("start_time"),
                start_time_before=race_data.get("start_time_before"),
                entry_count=race_data.get("entry_count"),
                starter_count=race_data.get("starter_count"),
                weather_cd=race_data.get("weather_cd"),
                track_condition_cd=race_data.get("track_condition_cd"),
                track_moisture=race_data.get("track_moisture"),
                post_finisher_count=race_data.get("post_finisher_count"),
                post_lap_time=race_data.get("post_lap_time"),
                post_first_3f_time=race_data.get("post_first_3f_time"),
                post_last_3f_time=race_data.get("post_last_3f_time"),
                post_prize_money=race_data.get("post_prize_money"),
            )

    def _flush_race_and_entries(
        self,
        race_data: Dict[str, Any],
        se_list: List[Dict[str, Any]],
    ) -> None:
        """
        1 race_id につき 1 トランザクションで races と当該 race_entries をまとめてコミットする.
        """
        ctx = self._build_race_context(race_data)
        if ctx is None:
            logger.warning(
                "レースコンテキストが組み立てられませんでした（RA スキップ）"
            )
            return
        (
            race_id,
            race_date,
            course_cd,
            race_number,
            weekday_cd,
            race_name,
            race_name_sub,
            race_name_short_10,
            race_name_short_6,
        ) = ctx
        try:
            kai = race_data.get("race_id", {}).get("kaiji", "").zfill(2)
            nichi = race_data.get("race_id", {}).get("nichiji", "").zfill(2)
            with self.engine.begin() as conn:
                self._upsert_race(
                    conn,
                    race_id=race_id,
                    date=race_date,
                    course_cd=course_cd,
                    kai=kai,
                    nichi=nichi,
                    race_number=race_number,
                    weekday_cd=weekday_cd,
                    race_name=race_name,
                    race_name_sub=race_name_sub,
                    race_name_short_10=race_name_short_10,
                    race_name_short_6=race_name_short_6,
                    qualification_cd=race_data.get("qualification_cd"),
                    weight_class_cd=race_data.get("weight_class_cd"),
                    graded_race_info=race_data.get("graded_race_info"),
                    grade_cd=_normalize_grade_cd(race_data.get("grade_cd")),
                    race_class_cd=race_data.get("race_class_cd"),
                    distance=race_data.get("distance"),
                    track_cd=race_data.get("track_cd"),
                    course_type_cd=race_data.get("course_type_cd"),
                    condition_name=race_data.get("condition_name"),
                    distance_before=race_data.get("distance_before"),
                    track_cd_before=race_data.get("track_cd_before"),
                    course_type_cd_before=race_data.get("course_type_cd_before"),
                    start_time=race_data.get("start_time"),
                    start_time_before=race_data.get("start_time_before"),
                    entry_count=race_data.get("entry_count"),
                    starter_count=race_data.get("starter_count"),
                    weather_cd=race_data.get("weather_cd"),
                    track_condition_cd=race_data.get("track_condition_cd"),
                    track_moisture=race_data.get("track_moisture"),
                    post_finisher_count=race_data.get("post_finisher_count"),
                    post_lap_time=race_data.get("post_lap_time"),
                    post_first_3f_time=race_data.get("post_first_3f_time"),
                    post_last_3f_time=race_data.get("post_last_3f_time"),
                    post_prize_money=race_data.get("post_prize_money"),
                )
                for se in se_list:
                    self._ensure_stub_masters(conn, se)
                    self._upsert_race_entry(conn, race_id, race_date, course_cd, se)
                self._sync_race_entries_redundant(conn, race_id)
            logger.debug(f"レース+出走馬を保存: {race_id} ({len(se_list)} 頭)")
        except Exception as e:
            logger.error(f"レース+出走馬の保存に失敗: {race_id} - {e}")
            raise

    def _sync_race_entries_redundant(self, conn: Any, race_id: str) -> None:
        """races の track_cd, distance, track_condition_cd を当該 race_entries に冗長同期する."""
        conn.execute(
            text("""
                UPDATE race_entries e SET
                    track_cd = r.track_cd,
                    distance = r.distance,
                    track_condition_cd = r.track_condition_cd,
                    updated_at = CURRENT_TIMESTAMP
                FROM races r
                WHERE r.race_id = e.race_id AND e.race_id = :race_id
            """),
            {"race_id": race_id},
        )

    def _ensure_stub_masters(self, conn: Any, se: Dict[str, Any]) -> None:
        """race_entry の FK 参照先がなければ is_stub=TRUE でマスタに挿入する."""
        horse_cd = se.get("horse_cd")
        if horse_cd:
            row = conn.execute(
                text("SELECT 1 FROM horses WHERE horse_cd = :cd"),
                {"cd": horse_cd},
            ).fetchone()
            if not row:
                name = (se.get("horse_name") or "").strip() or horse_cd
                conn.execute(
                    text("""
                        INSERT INTO horses (horse_cd, horse_name, is_stub)
                        VALUES (:horse_cd, :horse_name, TRUE)
                        ON CONFLICT (horse_cd) DO NOTHING
                    """),
                    {"horse_cd": horse_cd, "horse_name": name},
                )
        jockey_cd = se.get("jockey_cd")
        if jockey_cd:
            row = conn.execute(
                text("SELECT 1 FROM jockeys WHERE jockey_cd = :cd"),
                {"cd": jockey_cd},
            ).fetchone()
            if not row:
                name = (se.get("jockey_short_name") or "").strip() or jockey_cd
                conn.execute(
                    text("""
                        INSERT INTO jockeys (jockey_cd, jockey_name, is_stub)
                        VALUES (:cd, :name, TRUE)
                        ON CONFLICT (jockey_cd) DO NOTHING
                    """),
                    {"cd": jockey_cd, "name": name},
                )
        trainer_cd = se.get("trainer_cd")
        if trainer_cd:
            row = conn.execute(
                text("SELECT 1 FROM trainers WHERE trainer_cd = :cd"),
                {"cd": trainer_cd},
            ).fetchone()
            if not row:
                name = (se.get("trainer_short_name") or "").strip() or trainer_cd
                conn.execute(
                    text("""
                        INSERT INTO trainers (trainer_cd, trainer_name, is_stub)
                        VALUES (:cd, :name, TRUE)
                        ON CONFLICT (trainer_cd) DO NOTHING
                    """),
                    {"cd": trainer_cd, "name": name},
                )
        owner_cd = se.get("owner_cd")
        if owner_cd:
            row = conn.execute(
                text("SELECT 1 FROM owners WHERE owner_cd = :cd"),
                {"cd": owner_cd},
            ).fetchone()
            if not row:
                name = (se.get("owner_name") or "").strip() or owner_cd
                conn.execute(
                    text("""
                        INSERT INTO owners (owner_cd, owner_name, is_stub)
                        VALUES (:cd, :name, TRUE)
                        ON CONFLICT (owner_cd) DO NOTHING
                    """),
                    {"cd": owner_cd, "name": name},
                )

    def _upsert_race_entry(
        self,
        conn: Any,
        race_id: str,
        race_date: str,
        course_cd: str,
        se: Dict[str, Any],
    ) -> None:
        """race_entries に UPSERT。馬番未定（0）は仮登録（horse_number=NULL）し、確定後に上書きする."""
        horse_cd = se.get("horse_cd")
        if not horse_cd:
            logger.warning("race_entry: horse_cd が不足")
            return
        raw_horse_number = se.get("horse_number")
        try:
            hn = int(raw_horse_number) if raw_horse_number is not None else 0
        except (TypeError, ValueError):
            hn = 0
        # 馬番 1〜18 = 確定、0 または範囲外 = 未定（仮登録）
        is_tentative = hn < 1 or hn > 18
        horse_number_for_db: Optional[int] = None if is_tentative else hn
        jockey_cd = se.get("jockey_cd")
        trainer_cd = se.get("trainer_cd")
        jockey_name = None
        if jockey_cd:
            row = conn.execute(
                text("SELECT jockey_name FROM jockeys WHERE jockey_cd = :cd"),
                {"cd": jockey_cd},
            ).fetchone()
            if row:
                jockey_name = row[0]
        trainer_name = None
        if trainer_cd:
            row = conn.execute(
                text("SELECT trainer_name FROM trainers WHERE trainer_cd = :cd"),
                {"cd": trainer_cd},
            ).fetchone()
            if row:
                trainer_name = row[0]
        impost_weight = se.get("impost_weight")
        if impost_weight is not None and isinstance(impost_weight, str):
            try:
                impost_weight = float(impost_weight)
            except ValueError:
                impost_weight = None
        if impost_weight is not None:
            # JV-Data: 斤量が 100 倍/10 倍で渡る場合がある（5700→57.0kg, 570→57.0kg）
            if impost_weight >= 1000:
                impost_weight = round(impost_weight / 100.0, 1)
            elif impost_weight >= 100:
                impost_weight = round(impost_weight / 10.0, 1)
            if impost_weight < 40.0 or impost_weight > 80.0:
                impost_weight = max(40.0, min(80.0, impost_weight))
        odds = self._odds_from_jv_data(se.get("odds"))
        post_prize = se.get("post_prize_money")
        if post_prize is not None and isinstance(post_prize, str):
            try:
                post_prize = int(post_prize) * 100
            except ValueError:
                post_prize = None
        elif post_prize is not None and isinstance(post_prize, int):
            post_prize = post_prize * 100
        post_final_position = se.get("post_final_position")
        if post_final_position is not None:
            try:
                p = int(post_final_position)
                if p < 1 or p > 18:
                    post_final_position = None
                else:
                    post_final_position = p
            except (TypeError, ValueError):
                post_final_position = None
        # chk_bracket_number: 1〜8 または NULL のみ。0 は NULL に正規化
        bracket_number = se.get("bracket_number")
        if bracket_number is not None:
            try:
                bn = int(bracket_number)
                if bn < 1 or bn > 8:
                    bracket_number = None
                else:
                    bracket_number = bn
            except (TypeError, ValueError):
                bracket_number = None
        # SE 由来: 斤量変更前・付加賞金・ラップ・同着
        impost_weight_before_raw = se.get("impost_weight_before")
        impost_weight_before_val: Optional[float] = None
        if impost_weight_before_raw is not None:
            try:
                v = (
                    float(impost_weight_before_raw)
                    if isinstance(impost_weight_before_raw, str)
                    else float(impost_weight_before_raw)
                )
                if v >= 1000:
                    v = round(v / 100.0, 1)
                elif v >= 100:
                    v = round(v / 10.0, 1)
                if 40.0 <= v <= 80.0:
                    impost_weight_before_val = v
            except (TypeError, ValueError):
                pass
        post_prize_add = se.get("post_prize_money_additional")
        if post_prize_add is not None and isinstance(post_prize_add, str):
            try:
                post_prize_add = int(post_prize_add) * 100
            except ValueError:
                post_prize_add = None
        elif post_prize_add is not None and isinstance(post_prize_add, int):
            post_prize_add = post_prize_add * 100
        post_last_3f = se.get("post_last_3f_time")
        if post_last_3f is not None and isinstance(post_last_3f, str):
            try:
                post_last_3f = round(float(post_last_3f), 1)
            except ValueError:
                post_last_3f = None
        post_last_4f = se.get("post_last_4f_time")
        if post_last_4f is not None and isinstance(post_last_4f, str):
            try:
                post_last_4f = round(float(post_last_4f), 1)
            except ValueError:
                post_last_4f = None
        post_dead_count = se.get("post_dead_heat_count")
        post_is_dead_heat = (
            post_dead_count is not None
            and isinstance(post_dead_count, int)
            and post_dead_count > 0
        )
        params = {
            "race_id": race_id,
            "horse_cd": horse_cd,
            "race_date": race_date,
            "course_cd": course_cd,
            "bracket_number": bracket_number,
            "horse_number": horse_number_for_db,
            "horse_name": se.get("horse_name"),
            "horse_sex_cd": se.get("horse_sex_cd"),
            "horse_age": se.get("horse_age"),
            "breed_cd": se.get("breed_cd"),
            "coat_color_cd": se.get("coat_color_cd"),
            "horse_sign_cd": se.get("horse_sign_cd"),
            "belonging_cd": se.get("belonging_cd"),
            "jockey_cd": jockey_cd,
            "jockey_name": jockey_name,
            "jockey_short_name": se.get("jockey_short_name"),
            "apprentice_cd": se.get("apprentice_cd"),
            "apprentice_cd_before": se.get("apprentice_cd_before"),
            "jockey_cd_before": se.get("jockey_cd_before"),
            "jockey_name_before": se.get("jockey_name_before"),
            "trainer_cd": trainer_cd,
            "trainer_name": trainer_name,
            "trainer_short_name": se.get("trainer_short_name"),
            "owner_cd": se.get("owner_cd"),
            "owner_name": se.get("owner_name"),
            "clothing_info": se.get("clothing_info"),
            "blinker": se.get("blinker"),
            "impost_weight": impost_weight,
            "impost_weight_before": impost_weight_before_val,
            "odds": odds,
            "popularity": se.get("popularity"),
            "exception_cd": se.get("exception_cd") or "0",
            "post_finish_order": se.get("post_finish_order"),
            "post_final_position": post_final_position,
            "post_is_dead_heat": post_is_dead_heat,
            "post_dead_heat_type": se.get("post_dead_heat_type"),
            "post_dead_heat_count": se.get("post_dead_heat_count"),
            "post_time": se.get("post_time"),
            "post_margin_cd": se.get("post_margin_cd"),
            "post_margin_plus_cd": se.get("post_margin_plus_cd"),
            "post_margin_plus_plus_cd": se.get("post_margin_plus_plus_cd"),
            "post_position_1c": se.get("post_position_1c"),
            "post_position_2c": se.get("post_position_2c"),
            "post_position_3c": se.get("post_position_3c"),
            "post_position_4c": se.get("post_position_4c"),
            "post_prize_money": post_prize,
            "post_prize_money_additional": post_prize_add,
            "post_last_3f_time": post_last_3f,
            "post_last_4f_time": post_last_4f,
        }
        if is_tentative:
            # 仮登録: 同一 (race_id, horse_cd, race_date) の既存行があれば UPDATE、なければ INSERT
            # （パーティション表では部分ユニークインデックスを ON CONFLICT に使えないため SELECT/UPDATE/INSERT で実装）
            result = conn.execute(
                text("""
                    UPDATE race_entries SET
                        bracket_number = :bracket_number,
                        horse_name = :horse_name,
                        horse_sex_cd = :horse_sex_cd,
                        horse_age = :horse_age,
                        breed_cd = :breed_cd,
                        coat_color_cd = :coat_color_cd,
                        horse_sign_cd = :horse_sign_cd,
                        belonging_cd = :belonging_cd,
                        jockey_cd = :jockey_cd,
                        jockey_name = :jockey_name,
                        jockey_short_name = :jockey_short_name,
                        apprentice_cd = :apprentice_cd,
                        apprentice_cd_before = :apprentice_cd_before,
                        jockey_cd_before = :jockey_cd_before,
                        jockey_name_before = :jockey_name_before,
                        trainer_cd = :trainer_cd,
                        trainer_name = :trainer_name,
                        trainer_short_name = :trainer_short_name,
                        owner_cd = :owner_cd,
                        owner_name = :owner_name,
                        clothing_info = :clothing_info,
                        blinker = :blinker,
                        impost_weight = :impost_weight,
                        impost_weight_before = :impost_weight_before,
                        odds = :odds,
                        popularity = :popularity,
                        exception_cd = :exception_cd,
                        post_finish_order = :post_finish_order,
                        post_final_position = :post_final_position,
                        post_is_dead_heat = :post_is_dead_heat,
                        post_dead_heat_type = :post_dead_heat_type,
                        post_dead_heat_count = :post_dead_heat_count,
                        post_time = :post_time,
                        post_margin_cd = :post_margin_cd,
                        post_margin_plus_cd = :post_margin_plus_cd,
                        post_margin_plus_plus_cd = :post_margin_plus_plus_cd,
                        post_position_1c = :post_position_1c,
                        post_position_2c = :post_position_2c,
                        post_position_3c = :post_position_3c,
                        post_position_4c = :post_position_4c,
                        post_prize_money = :post_prize_money,
                        post_prize_money_additional = :post_prize_money_additional,
                        post_last_3f_time = :post_last_3f_time,
                        post_last_4f_time = :post_last_4f_time,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE race_id = :race_id AND horse_cd = :horse_cd AND race_date = :race_date
                      AND horse_number IS NULL
                """),
                params,
            )
            if result.rowcount and result.rowcount > 0:
                return
            conn.execute(
                text("""
                    INSERT INTO race_entries (
                        race_id, horse_cd, race_date, course_cd, bracket_number, horse_number,
                        horse_name, horse_sex_cd, horse_age, breed_cd, coat_color_cd, horse_sign_cd, belonging_cd,
                        jockey_cd, jockey_name, jockey_short_name,
                        apprentice_cd, apprentice_cd_before, jockey_cd_before, jockey_name_before,
                        trainer_cd, trainer_name, trainer_short_name, owner_cd, owner_name,
                        clothing_info, blinker, impost_weight, impost_weight_before,
                        odds, popularity, exception_cd,
                        post_finish_order, post_final_position, post_is_dead_heat, post_dead_heat_type, post_dead_heat_count,
                        post_time, post_margin_cd, post_margin_plus_cd, post_margin_plus_plus_cd,
                        post_position_1c, post_position_2c, post_position_3c, post_position_4c,
                        post_prize_money, post_prize_money_additional, post_last_3f_time, post_last_4f_time
                    ) VALUES (
                        :race_id, :horse_cd, :race_date, :course_cd, :bracket_number, NULL,
                        :horse_name, :horse_sex_cd, :horse_age, :breed_cd, :coat_color_cd, :horse_sign_cd, :belonging_cd,
                        :jockey_cd, :jockey_name, :jockey_short_name,
                        :apprentice_cd, :apprentice_cd_before, :jockey_cd_before, :jockey_name_before,
                        :trainer_cd, :trainer_name, :trainer_short_name, :owner_cd, :owner_name,
                        :clothing_info, :blinker, :impost_weight, :impost_weight_before,
                        :odds, :popularity, :exception_cd,
                        :post_finish_order, :post_final_position, :post_is_dead_heat, :post_dead_heat_type, :post_dead_heat_count,
                        :post_time, :post_margin_cd, :post_margin_plus_cd, :post_margin_plus_plus_cd,
                        :post_position_1c, :post_position_2c, :post_position_3c, :post_position_4c,
                        :post_prize_money, :post_prize_money_additional, :post_last_3f_time, :post_last_4f_time
                    )
                """),
                params,
            )
        else:
            # 確定: 既存の仮登録があれば上書き、なければ通常の UPSERT
            result = conn.execute(
                text("""
                    UPDATE race_entries SET
                        bracket_number = :bracket_number,
                        horse_number = :horse_number,
                        horse_name = :horse_name,
                        horse_sex_cd = :horse_sex_cd,
                        horse_age = :horse_age,
                        breed_cd = :breed_cd,
                        coat_color_cd = :coat_color_cd,
                        horse_sign_cd = :horse_sign_cd,
                        belonging_cd = :belonging_cd,
                        jockey_cd = :jockey_cd,
                        jockey_name = :jockey_name,
                        jockey_short_name = :jockey_short_name,
                        apprentice_cd = :apprentice_cd,
                        apprentice_cd_before = :apprentice_cd_before,
                        jockey_cd_before = :jockey_cd_before,
                        jockey_name_before = :jockey_name_before,
                        trainer_cd = :trainer_cd,
                        trainer_name = :trainer_name,
                        trainer_short_name = :trainer_short_name,
                        owner_cd = :owner_cd,
                        owner_name = :owner_name,
                        clothing_info = :clothing_info,
                        blinker = :blinker,
                        impost_weight = :impost_weight,
                        impost_weight_before = :impost_weight_before,
                        odds = :odds,
                        popularity = :popularity,
                        exception_cd = :exception_cd,
                        post_finish_order = :post_finish_order,
                        post_final_position = :post_final_position,
                        post_is_dead_heat = :post_is_dead_heat,
                        post_dead_heat_type = :post_dead_heat_type,
                        post_dead_heat_count = :post_dead_heat_count,
                        post_time = :post_time,
                        post_margin_cd = :post_margin_cd,
                        post_margin_plus_cd = :post_margin_plus_cd,
                        post_margin_plus_plus_cd = :post_margin_plus_plus_cd,
                        post_position_1c = :post_position_1c,
                        post_position_2c = :post_position_2c,
                        post_position_3c = :post_position_3c,
                        post_position_4c = :post_position_4c,
                        post_prize_money = :post_prize_money,
                        post_prize_money_additional = :post_prize_money_additional,
                        post_last_3f_time = :post_last_3f_time,
                        post_last_4f_time = :post_last_4f_time,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE race_id = :race_id AND horse_cd = :horse_cd AND race_date = :race_date
                      AND horse_number IS NULL
                """),
                params,
            )
            if result.rowcount and result.rowcount > 0:
                return
            conn.execute(
                text("""
                    INSERT INTO race_entries (
                        race_id, horse_cd, race_date, course_cd, bracket_number, horse_number,
                        horse_name, horse_sex_cd, horse_age, breed_cd, coat_color_cd, horse_sign_cd, belonging_cd,
                        jockey_cd, jockey_name, jockey_short_name,
                        apprentice_cd, apprentice_cd_before, jockey_cd_before, jockey_name_before,
                        trainer_cd, trainer_name, trainer_short_name, owner_cd, owner_name,
                        clothing_info, blinker, impost_weight, impost_weight_before,
                        odds, popularity, exception_cd,
                        post_finish_order, post_final_position, post_is_dead_heat, post_dead_heat_type, post_dead_heat_count,
                        post_time, post_margin_cd, post_margin_plus_cd, post_margin_plus_plus_cd,
                        post_position_1c, post_position_2c, post_position_3c, post_position_4c,
                        post_prize_money, post_prize_money_additional, post_last_3f_time, post_last_4f_time
                    ) VALUES (
                        :race_id, :horse_cd, :race_date, :course_cd, :bracket_number, :horse_number,
                        :horse_name, :horse_sex_cd, :horse_age, :breed_cd, :coat_color_cd, :horse_sign_cd, :belonging_cd,
                        :jockey_cd, :jockey_name, :jockey_short_name,
                        :apprentice_cd, :apprentice_cd_before, :jockey_cd_before, :jockey_name_before,
                        :trainer_cd, :trainer_name, :trainer_short_name, :owner_cd, :owner_name,
                        :clothing_info, :blinker, :impost_weight, :impost_weight_before,
                        :odds, :popularity, :exception_cd,
                        :post_finish_order, :post_final_position, :post_is_dead_heat, :post_dead_heat_type, :post_dead_heat_count,
                        :post_time, :post_margin_cd, :post_margin_plus_cd, :post_margin_plus_plus_cd,
                        :post_position_1c, :post_position_2c, :post_position_3c, :post_position_4c,
                        :post_prize_money, :post_prize_money_additional, :post_last_3f_time, :post_last_4f_time
                    )
                    ON CONFLICT (race_id, horse_number, race_date) DO UPDATE SET
                        horse_name = EXCLUDED.horse_name,
                        horse_sex_cd = EXCLUDED.horse_sex_cd,
                        horse_age = EXCLUDED.horse_age,
                        breed_cd = EXCLUDED.breed_cd,
                        coat_color_cd = EXCLUDED.coat_color_cd,
                        horse_sign_cd = EXCLUDED.horse_sign_cd,
                        belonging_cd = EXCLUDED.belonging_cd,
                        jockey_cd = EXCLUDED.jockey_cd,
                        jockey_name = EXCLUDED.jockey_name,
                        jockey_short_name = EXCLUDED.jockey_short_name,
                        apprentice_cd = EXCLUDED.apprentice_cd,
                        apprentice_cd_before = EXCLUDED.apprentice_cd_before,
                        jockey_cd_before = EXCLUDED.jockey_cd_before,
                        jockey_name_before = EXCLUDED.jockey_name_before,
                        trainer_cd = EXCLUDED.trainer_cd,
                        trainer_name = EXCLUDED.trainer_name,
                        trainer_short_name = EXCLUDED.trainer_short_name,
                        owner_cd = EXCLUDED.owner_cd,
                        owner_name = EXCLUDED.owner_name,
                        clothing_info = EXCLUDED.clothing_info,
                        blinker = EXCLUDED.blinker,
                        impost_weight = EXCLUDED.impost_weight,
                        impost_weight_before = EXCLUDED.impost_weight_before,
                        odds = EXCLUDED.odds,
                        popularity = EXCLUDED.popularity,
                        exception_cd = EXCLUDED.exception_cd,
                        post_finish_order = EXCLUDED.post_finish_order,
                        post_final_position = EXCLUDED.post_final_position,
                        post_is_dead_heat = EXCLUDED.post_is_dead_heat,
                        post_dead_heat_type = EXCLUDED.post_dead_heat_type,
                        post_dead_heat_count = EXCLUDED.post_dead_heat_count,
                        post_time = EXCLUDED.post_time,
                        post_margin_cd = EXCLUDED.post_margin_cd,
                        post_margin_plus_cd = EXCLUDED.post_margin_plus_cd,
                        post_margin_plus_plus_cd = EXCLUDED.post_margin_plus_plus_cd,
                        post_position_1c = EXCLUDED.post_position_1c,
                        post_position_2c = EXCLUDED.post_position_2c,
                        post_position_3c = EXCLUDED.post_position_3c,
                        post_position_4c = EXCLUDED.post_position_4c,
                        post_prize_money = EXCLUDED.post_prize_money,
                        post_prize_money_additional = EXCLUDED.post_prize_money_additional,
                        post_last_3f_time = EXCLUDED.post_last_3f_time,
                        post_last_4f_time = EXCLUDED.post_last_4f_time,
                        updated_at = CURRENT_TIMESTAMP
                """),
                params,
            )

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

    def _upsert_odds(self, row: Dict[str, Any]) -> None:
        """odds テーブルに UPSERT。単勝・複勝・枠連・馬連・ワイド・馬単の確定値（事後情報）。row は O1〜O4 の rows 要素（O5/O6 は投入しない）。"""
        race_id = row.get("race_id")
        odds_type = row.get("odds_type")
        horse_numbers = row.get("horse_numbers")
        if not race_id or not odds_type or not isinstance(horse_numbers, list):
            return
        # 馬単は着順の意味があるため順序を保持。それ以外は一意化のため昇順にする
        if odds_type == "umatan":
            horse_numbers_json = json.dumps(horse_numbers)
        else:
            horse_numbers_json = json.dumps(sorted(horse_numbers))
        n1 = horse_numbers[0] if len(horse_numbers) > 0 else None
        n2 = horse_numbers[1] if len(horse_numbers) > 1 else None
        n3 = horse_numbers[2] if len(horse_numbers) > 2 else None
        odds_value = row.get("odds_value")
        odds_low = row.get("odds_low")
        odds_high = row.get("odds_high")
        popularity = row.get("popularity")
        with self.engine.begin() as conn:
            if not self._race_exists(conn, race_id):
                logger.debug("スキップ: race_id=%s は races に未登録 (odds)", race_id)
                return
            conn.execute(
                text("""
                    INSERT INTO odds (
                        race_id, odds_type,
                        horse_number_1, horse_number_2, horse_number_3, horse_numbers,
                        odds_value, odds_low, odds_high, popularity
                    ) VALUES (
                        :race_id, :odds_type,
                        :horse_number_1, :horse_number_2, :horse_number_3,
                        CAST(:horse_numbers AS jsonb),
                        :odds_value, :odds_low, :odds_high, :popularity
                    )
                    ON CONFLICT (race_id, odds_type, horse_numbers) DO UPDATE SET
                        odds_value = EXCLUDED.odds_value,
                        odds_low = EXCLUDED.odds_low,
                        odds_high = EXCLUDED.odds_high,
                        popularity = EXCLUDED.popularity,
                        updated_at = CURRENT_TIMESTAMP
                """),
                {
                    "race_id": race_id,
                    "odds_type": odds_type,
                    "horse_number_1": n1,
                    "horse_number_2": n2,
                    "horse_number_3": n3,
                    "horse_numbers": horse_numbers_json,
                    "odds_value": odds_value,
                    "odds_low": odds_low,
                    "odds_high": odds_high,
                    "popularity": popularity,
                },
            )

    def _upsert_odds_batch(self, rows: List[Dict[str, Any]]) -> None:
        """odds テーブルにバッチ UPSERT。単勝・複勝・枠連・馬連・ワイド・馬単の確定値（事後情報）を投入する（パフォーマンス最適化版）。"""
        if not rows:
            return
        # race_id ごとにグループ化して存在チェックを最小化
        valid_rows: List[Dict[str, Any]] = []
        with self.engine.begin() as conn:
            for row in rows:
                race_id = row.get("race_id")
                odds_type = row.get("odds_type")
                horse_numbers = row.get("horse_numbers")
                if not race_id or not odds_type or not isinstance(horse_numbers, list):
                    continue
                # キャッシュ付き存在チェック
                if not self._race_exists_cached(conn, race_id):
                    continue
                # 馬単は着順の意味があるため順序を保持。それ以外は一意化のため昇順にする
                if odds_type == "umatan":
                    horse_numbers_json = json.dumps(horse_numbers)
                else:
                    horse_numbers_json = json.dumps(sorted(horse_numbers))
                n1 = horse_numbers[0] if len(horse_numbers) > 0 else None
                n2 = horse_numbers[1] if len(horse_numbers) > 1 else None
                n3 = horse_numbers[2] if len(horse_numbers) > 2 else None
                valid_rows.append(
                    {
                        "race_id": race_id,
                        "odds_type": odds_type,
                        "horse_number_1": n1,
                        "horse_number_2": n2,
                        "horse_number_3": n3,
                        "horse_numbers": horse_numbers_json,
                        "odds_value": row.get("odds_value"),
                        "odds_low": row.get("odds_low"),
                        "odds_high": row.get("odds_high"),
                        "popularity": row.get("popularity"),
                    }
                )
            # バッチ INSERT（executemany相当）
            if valid_rows:
                conn.execute(
                    text("""
                        INSERT INTO odds (
                            race_id, odds_type,
                            horse_number_1, horse_number_2, horse_number_3, horse_numbers,
                            odds_value, odds_low, odds_high, popularity
                        ) VALUES (
                            :race_id, :odds_type,
                            :horse_number_1, :horse_number_2, :horse_number_3,
                            CAST(:horse_numbers AS jsonb),
                            :odds_value, :odds_low, :odds_high, :popularity
                        )
                        ON CONFLICT (race_id, odds_type, horse_numbers) DO UPDATE SET
                            odds_value = EXCLUDED.odds_value,
                            odds_low = EXCLUDED.odds_low,
                            odds_high = EXCLUDED.odds_high,
                            popularity = EXCLUDED.popularity,
                            updated_at = CURRENT_TIMESTAMP
                    """),
                    valid_rows,
                )

    def _announcement_timestamp_from_race_date_and_time(
        self, race_date: str, announcement_time: str
    ) -> Optional[datetime]:
        """race_date (YYYY-MM-DD) と announcement_time (MMDDHHMM) から TIMESTAMP を返す."""
        if (
            not race_date
            or not announcement_time
            or len(race_date) < 10
            or len(announcement_time) < 8
        ):
            return None
        try:
            year = int(race_date[:4])
            month = int(announcement_time[0:2])
            day = int(announcement_time[2:4])
            hour = int(announcement_time[4:6])
            minute = int(announcement_time[6:8])
            return datetime(year, month, day, hour, minute, 0)
        except (ValueError, TypeError):
            return None

    def _upsert_odds_tansyo_series(self, row: Dict[str, Any]) -> None:
        """odds_tansyo_series に UPSERT。row は O1 の tansyo 行（race_date, announcement_time あり）."""
        race_id = row.get("race_id")
        race_date = row.get("race_date")
        announcement_time = row.get("announcement_time")  # JV-Data 発表時刻
        horse_numbers = row.get("horse_numbers")
        odds_value = row.get("odds_value")
        if (
            not race_id
            or not race_date
            or not announcement_time
            or not isinstance(horse_numbers, list)
            or odds_value is None
        ):
            return
        announcement_ts = self._announcement_timestamp_from_race_date_and_time(
            race_date, announcement_time
        )
        if announcement_ts is None:
            return
        horse_numbers_json = json.dumps(sorted(horse_numbers))
        popularity = row.get("popularity")
        with self.engine.begin() as conn:
            if not self._race_exists(conn, race_id):
                logger.debug(
                    "スキップ: race_id=%s は races に未登録 (odds_tansyo_series)",
                    race_id,
                )
                return
            conn.execute(
                text("""
                    INSERT INTO odds_tansyo_series (
                        race_id, horse_numbers, odds_value, popularity,
                        announcement_time, announcement_timestamp, race_date
                    ) VALUES (
                        :race_id, CAST(:horse_numbers AS jsonb), :odds_value, :popularity,
                        :announcement_time, :announcement_timestamp, CAST(:race_date AS date)
                    )
                    ON CONFLICT (race_id, horse_numbers, announcement_timestamp, race_date)
                    DO UPDATE SET
                        odds_value = EXCLUDED.odds_value,
                        popularity = EXCLUDED.popularity,
                        updated_at = CURRENT_TIMESTAMP
                """),
                {
                    "race_id": race_id,
                    "horse_numbers": horse_numbers_json,
                    "odds_value": float(odds_value),
                    "popularity": popularity,
                    "announcement_time": announcement_time,
                    "announcement_timestamp": announcement_ts,
                    "race_date": race_date,
                },
            )

    def _upsert_odds_tansyo_series_batch(self, rows: List[Dict[str, Any]]) -> None:
        """odds_tansyo_series にバッチ UPSERT（パフォーマンス最適化版）."""
        if not rows:
            return
        valid_rows: List[Dict[str, Any]] = []
        with self.engine.begin() as conn:
            for row in rows:
                race_id = row.get("race_id")
                race_date = row.get("race_date")
                announcement_time = row.get("announcement_time")  # JV-Data 発表時刻
                horse_numbers = row.get("horse_numbers")
                odds_value = row.get("odds_value")
                if (
                    not race_id
                    or not race_date
                    or not announcement_time
                    or not isinstance(horse_numbers, list)
                    or odds_value is None
                ):
                    continue
                announcement_ts = self._announcement_timestamp_from_race_date_and_time(
                    race_date, announcement_time
                )
                if announcement_ts is None:
                    continue
                # キャッシュ付き存在チェック
                if not self._race_exists_cached(conn, race_id):
                    continue
                horse_numbers_json = json.dumps(sorted(horse_numbers))
                valid_rows.append(
                    {
                        "race_id": race_id,
                        "horse_numbers": horse_numbers_json,
                        "odds_value": float(odds_value),
                        "popularity": row.get("popularity"),
                        "announcement_time": announcement_time,
                        "announcement_timestamp": announcement_ts,
                        "race_date": race_date,
                    }
                )
            if valid_rows:
                conn.execute(
                    text("""
                        INSERT INTO odds_tansyo_series (
                            race_id, horse_numbers, odds_value, popularity,
                            announcement_time, announcement_timestamp, race_date
                        ) VALUES (
                            :race_id, CAST(:horse_numbers AS jsonb), :odds_value, :popularity,
                            :announcement_time, :announcement_timestamp, CAST(:race_date AS date)
                        )
                        ON CONFLICT (race_id, horse_numbers, announcement_timestamp, race_date)
                        DO UPDATE SET
                            odds_value = EXCLUDED.odds_value,
                            popularity = EXCLUDED.popularity,
                            updated_at = CURRENT_TIMESTAMP
                    """),
                    valid_rows,
                )

    def _upsert_payout(self, row: Dict[str, Any]) -> None:
        """payouts テーブルに UPSERT。row はパーサの HR の rows 要素."""
        race_id = row.get("race_id")
        payout_type = row.get("payout_type")
        horse_numbers = row.get("horse_numbers")
        if not race_id or not payout_type or not isinstance(horse_numbers, list):
            return
        # 馬単・三連単は着順の意味があるため順序を保持。それ以外は一意化のため昇順にする
        if payout_type in ("umatan", "sanrentan"):
            horse_numbers_json = json.dumps(horse_numbers)
        else:
            horse_numbers_json = json.dumps(sorted(horse_numbers))
        payout_amount = row.get("payout_amount")
        popularity = row.get("popularity")
        with self.engine.begin() as conn:
            if not self._race_exists(conn, race_id):
                logger.debug(
                    "スキップ: race_id=%s は races に未登録 (payouts)", race_id
                )
                return
            conn.execute(
                text("""
                    INSERT INTO payouts (
                        race_id, payout_type, horse_numbers,
                        payout_amount, popularity
                    ) VALUES (
                        :race_id, :payout_type, CAST(:horse_numbers AS jsonb),
                        :payout_amount, :popularity
                    )
                    ON CONFLICT (race_id, payout_type, horse_numbers) DO UPDATE SET
                        payout_amount = EXCLUDED.payout_amount,
                        popularity = EXCLUDED.popularity,
                        updated_at = CURRENT_TIMESTAMP
                """),
                {
                    "race_id": race_id,
                    "payout_type": payout_type,
                    "horse_numbers": horse_numbers_json,
                    "payout_amount": payout_amount,
                    "popularity": popularity,
                },
            )

    def _upsert_payout_batch(self, rows: List[Dict[str, Any]]) -> None:
        """payouts テーブルにバッチ UPSERT（パフォーマンス最適化版）."""
        if not rows:
            return
        valid_rows: List[Dict[str, Any]] = []
        with self.engine.begin() as conn:
            for row in rows:
                race_id = row.get("race_id")
                payout_type = row.get("payout_type")
                horse_numbers = row.get("horse_numbers")
                if (
                    not race_id
                    or not payout_type
                    or not isinstance(horse_numbers, list)
                ):
                    continue
                # キャッシュ付き存在チェック
                if not self._race_exists_cached(conn, race_id):
                    continue
                # 馬単・三連単は着順の意味があるため順序を保持。それ以外は一意化のため昇順にする
                if payout_type in ("umatan", "sanrentan"):
                    horse_numbers_json = json.dumps(horse_numbers)
                else:
                    horse_numbers_json = json.dumps(sorted(horse_numbers))
                valid_rows.append(
                    {
                        "race_id": race_id,
                        "payout_type": payout_type,
                        "horse_numbers": horse_numbers_json,
                        "payout_amount": row.get("payout_amount"),
                        "popularity": row.get("popularity"),
                    }
                )
            if valid_rows:
                conn.execute(
                    text("""
                        INSERT INTO payouts (
                            race_id, payout_type, horse_numbers,
                            payout_amount, popularity
                        ) VALUES (
                            :race_id, :payout_type, CAST(:horse_numbers AS jsonb),
                            :payout_amount, :popularity
                        )
                        ON CONFLICT (race_id, payout_type, horse_numbers) DO UPDATE SET
                            payout_amount = EXCLUDED.payout_amount,
                            popularity = EXCLUDED.popularity,
                            updated_at = CURRENT_TIMESTAMP
                    """),
                    valid_rows,
                )

    def _upsert_ticket_count(self, row: Dict[str, Any]) -> None:
        """ticket_counts テーブルに UPSERT。row はパーサの H1 の rows 要素."""
        race_id = row.get("race_id")
        ticket_type = row.get("ticket_type")
        horse_numbers = row.get("horse_numbers")
        ticket_count = row.get("ticket_count")
        if not race_id or not ticket_type or not isinstance(horse_numbers, list):
            return
        if ticket_count is None:
            return
        horse_numbers_json = json.dumps(sorted(horse_numbers))
        with self.engine.begin() as conn:
            if not self._race_exists(conn, race_id):
                logger.debug(
                    "スキップ: race_id=%s は races に未登録 (ticket_counts)", race_id
                )
                return
            conn.execute(
                text("""
                    INSERT INTO ticket_counts (
                        race_id, ticket_type, horse_numbers, ticket_count
                    ) VALUES (
                        :race_id, :ticket_type, CAST(:horse_numbers AS jsonb), :ticket_count
                    )
                    ON CONFLICT (race_id, ticket_type, horse_numbers) DO UPDATE SET
                        ticket_count = EXCLUDED.ticket_count,
                        updated_at = CURRENT_TIMESTAMP
                """),
                {
                    "race_id": race_id,
                    "ticket_type": ticket_type,
                    "horse_numbers": horse_numbers_json,
                    "ticket_count": int(ticket_count),
                },
            )

    def _upsert_ticket_count_batch(self, rows: List[Dict[str, Any]]) -> None:
        """ticket_counts テーブルにバッチ UPSERT（パフォーマンス最適化版）."""
        if not rows:
            return
        valid_rows: List[Dict[str, Any]] = []
        with self.engine.begin() as conn:
            for row in rows:
                race_id = row.get("race_id")
                ticket_type = row.get("ticket_type")
                horse_numbers = row.get("horse_numbers")
                ticket_count = row.get("ticket_count")
                if (
                    not race_id
                    or not ticket_type
                    or not isinstance(horse_numbers, list)
                ):
                    continue
                if ticket_count is None:
                    continue
                # キャッシュ付き存在チェック
                if not self._race_exists_cached(conn, race_id):
                    continue
                horse_numbers_json = json.dumps(sorted(horse_numbers))
                valid_rows.append(
                    {
                        "race_id": race_id,
                        "ticket_type": ticket_type,
                        "horse_numbers": horse_numbers_json,
                        "ticket_count": int(ticket_count),
                    }
                )
            if valid_rows:
                conn.execute(
                    text("""
                        INSERT INTO ticket_counts (
                            race_id, ticket_type, horse_numbers, ticket_count
                        ) VALUES (
                            :race_id, :ticket_type, CAST(:horse_numbers AS jsonb), :ticket_count
                        )
                        ON CONFLICT (race_id, ticket_type, horse_numbers) DO UPDATE SET
                            ticket_count = EXCLUDED.ticket_count,
                            updated_at = CURRENT_TIMESTAMP
                    """),
                    valid_rows,
                )

    def _save_parsed_race_data(self, race_data: Dict[str, Any]) -> None:
        """
        パースされたレースデータを保存.

        race_id は YYYYKKJJRRNN（年4+競馬場2+回次2+日次2+レース番号2）の12文字とする。

        Args:
            race_data: パースされたレースデータ（RA）
        """
        try:
            race_id_data = race_data.get("race_id", {})
            year = race_id_data.get("year", "")
            month_day = race_id_data.get("month_day", "")
            jyo_cd = race_id_data.get("jyo_cd", "")
            kaiji = race_id_data.get("kaiji", "").zfill(2)
            nichiji = race_id_data.get("nichiji", "").zfill(2)
            race_num = race_id_data.get("race_num", "").zfill(2)

            if not all([year, month_day, jyo_cd, kaiji, nichiji, race_num]):
                logger.warning(f"レースID情報が不完全です: {race_id_data}")
                return

            # race_id: YYYYKKJJRRNN（12文字）
            race_id = f"{year}{jyo_cd}{kaiji}{nichiji}{race_num}"
            if len(race_id) != 12:
                logger.warning(f"race_id 長さ不正: {race_id}")
                return

            # 日付 YYYY-MM-DD
            date_str = f"{year}{month_day}"
            if len(date_str) != 8:
                logger.warning(f"日付不正: {date_str}")
                return
            race_date = f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:8]}"

            try:
                race_number = int(race_num) if race_num.isdigit() else 0
            except (ValueError, TypeError):
                race_number = 0
            if race_number < 1 or race_number > 12:
                logger.warning(
                    f"レース番号が無効です: {race_num} (1-12): {race_number}"
                )
                return

            race_info_data = race_data.get("race_info", {})

            with self.engine.begin() as conn:
                self._upsert_race(
                    conn,
                    race_id=race_id,
                    date=race_date,
                    course_cd=jyo_cd,
                    kai=kaiji,
                    nichi=nichiji,
                    race_number=race_number,
                    weekday_cd=race_info_data.get("youbi_cd") or None,
                    race_name=race_info_data.get("hondai", "").strip() or None,
                    race_name_sub=race_info_data.get("fukudai", "").strip() or None,
                    race_name_short_10=race_info_data.get("ryakusyo10", "").strip()
                    or None,
                    race_name_short_6=race_info_data.get("ryakusyo6", "").strip()
                    or None,
                    qualification_cd=race_data.get("qualification_cd"),
                    weight_class_cd=race_data.get("weight_class_cd"),
                    graded_race_info=race_data.get("graded_race_info"),
                    grade_cd=_normalize_grade_cd(race_data.get("grade_cd")),
                    race_class_cd=race_data.get("race_class_cd"),
                    distance=race_data.get("distance"),
                    track_cd=race_data.get("track_cd"),
                    course_type_cd=race_data.get("course_type_cd"),
                    condition_name=race_data.get("condition_name"),
                    distance_before=race_data.get("distance_before"),
                    track_cd_before=race_data.get("track_cd_before"),
                    course_type_cd_before=race_data.get("course_type_cd_before"),
                    start_time=race_data.get("start_time"),
                    start_time_before=race_data.get("start_time_before"),
                    entry_count=race_data.get("entry_count"),
                    starter_count=race_data.get("starter_count"),
                    weather_cd=race_data.get("weather_cd"),
                    track_condition_cd=race_data.get("track_condition_cd"),
                    track_moisture=race_data.get("track_moisture"),
                    post_finisher_count=race_data.get("post_finisher_count"),
                    post_lap_time=race_data.get("post_lap_time"),
                    post_first_3f_time=race_data.get("post_first_3f_time"),
                    post_last_3f_time=race_data.get("post_last_3f_time"),
                    post_prize_money=race_data.get("post_prize_money"),
                )

            logger.debug(f"レースデータを保存しました: {race_id}")

        except Exception as e:
            logger.error(f"レースデータの保存に失敗: {e}")

    def _upsert_race(
        self,
        conn: Any,
        *,
        race_id: str,
        date: str,
        course_cd: str,
        kai: str,
        nichi: str,
        race_number: int,
        weekday_cd: Optional[str] = None,
        race_name: Optional[str] = None,
        race_name_sub: Optional[str] = None,
        race_name_short_10: Optional[str] = None,
        race_name_short_6: Optional[str] = None,
        qualification_cd: Optional[str] = None,
        weight_class_cd: Optional[str] = None,
        graded_race_info: Optional[Any] = None,
        grade_cd: Optional[str] = None,
        race_class_cd: Optional[str] = None,
        distance: Optional[int] = None,
        track_cd: Optional[str] = None,
        course_type_cd: Optional[str] = None,
        condition_name: Optional[str] = None,
        distance_before: Optional[int] = None,
        track_cd_before: Optional[str] = None,
        course_type_cd_before: Optional[str] = None,
        start_time: Optional[str] = None,
        start_time_before: Optional[str] = None,
        entry_count: Optional[int] = None,
        starter_count: Optional[int] = None,
        weather_cd: Optional[str] = None,
        track_condition_cd: Optional[str] = None,
        track_moisture: Optional[str] = None,
        post_finisher_count: Optional[int] = None,
        post_lap_time: Optional[Any] = None,
        post_first_3f_time: Optional[str] = None,
        post_last_3f_time: Optional[str] = None,
        post_prize_money: Optional[Any] = None,
    ) -> None:
        """races テーブルに UPSERT（設計書スキーマに準拠）。JV-Data RA から取得可能な全カラムを投入する."""
        graded_json = (
            json.dumps(graded_race_info) if graded_race_info is not None else None
        )
        prize_json = (
            json.dumps(post_prize_money) if post_prize_money is not None else None
        )
        # NUMERIC[] 用: Python list を PostgreSQL 配列リテラル文字列に変換
        post_lap_time_arr: Optional[str] = None
        if post_lap_time is not None and isinstance(post_lap_time, list):
            valid = [x for x in post_lap_time if x is not None]
            if valid:
                post_lap_time_arr = "{" + ",".join(str(x) for x in valid) + "}"
        sql_text = text("""
            INSERT INTO races (
                race_id, date, course_cd, kai, nichi, race_number,
                weekday_cd, race_name, race_name_sub, race_name_short_10, race_name_short_6,
                qualification_cd, weight_class_cd, graded_race_info, grade_cd, race_class_cd,
                distance, track_cd, course_type_cd, condition_name,
                distance_before, track_cd_before, course_type_cd_before,
                start_time, start_time_before,
                entry_count, starter_count, weather_cd, track_condition_cd, track_moisture,
                post_finisher_count, post_lap_time, post_first_3f_time, post_last_3f_time, post_prize_money
            ) VALUES (
                :race_id, :date, :course_cd, :kai, :nichi, :race_number,
                :weekday_cd, :race_name, :race_name_sub, :race_name_short_10, :race_name_short_6,
                :qualification_cd, :weight_class_cd, CAST(:graded_race_info AS jsonb), :grade_cd, :race_class_cd,
                :distance, :track_cd, :course_type_cd, :condition_name,
                :distance_before, :track_cd_before, :course_type_cd_before,
                :start_time, :start_time_before,
                :entry_count, :starter_count, :weather_cd, :track_condition_cd, :track_moisture,
                :post_finisher_count, CAST(:post_lap_time AS numeric[]), :post_first_3f_time, :post_last_3f_time, CAST(:post_prize_money AS jsonb)
            )
            ON CONFLICT (race_id) DO UPDATE SET
                weekday_cd = COALESCE(EXCLUDED.weekday_cd, races.weekday_cd),
                race_name = COALESCE(EXCLUDED.race_name, races.race_name),
                race_name_sub = COALESCE(EXCLUDED.race_name_sub, races.race_name_sub),
                race_name_short_10 = COALESCE(EXCLUDED.race_name_short_10, races.race_name_short_10),
                race_name_short_6 = COALESCE(EXCLUDED.race_name_short_6, races.race_name_short_6),
                qualification_cd = COALESCE(EXCLUDED.qualification_cd, races.qualification_cd),
                weight_class_cd = COALESCE(EXCLUDED.weight_class_cd, races.weight_class_cd),
                graded_race_info = COALESCE(EXCLUDED.graded_race_info, races.graded_race_info),
                grade_cd = COALESCE(EXCLUDED.grade_cd, races.grade_cd),
                race_class_cd = COALESCE(EXCLUDED.race_class_cd, races.race_class_cd),
                distance = COALESCE(EXCLUDED.distance, races.distance),
                track_cd = COALESCE(EXCLUDED.track_cd, races.track_cd),
                course_type_cd = COALESCE(EXCLUDED.course_type_cd, races.course_type_cd),
                condition_name = COALESCE(EXCLUDED.condition_name, races.condition_name),
                distance_before = COALESCE(EXCLUDED.distance_before, races.distance_before),
                track_cd_before = COALESCE(EXCLUDED.track_cd_before, races.track_cd_before),
                course_type_cd_before = COALESCE(EXCLUDED.course_type_cd_before, races.course_type_cd_before),
                start_time = COALESCE(EXCLUDED.start_time, races.start_time),
                start_time_before = COALESCE(EXCLUDED.start_time_before, races.start_time_before),
                entry_count = COALESCE(EXCLUDED.entry_count, races.entry_count),
                starter_count = COALESCE(EXCLUDED.starter_count, races.starter_count),
                weather_cd = COALESCE(EXCLUDED.weather_cd, races.weather_cd),
                track_condition_cd = COALESCE(EXCLUDED.track_condition_cd, races.track_condition_cd),
                track_moisture = COALESCE(EXCLUDED.track_moisture, races.track_moisture),
                post_finisher_count = COALESCE(EXCLUDED.post_finisher_count, races.post_finisher_count),
                post_lap_time = COALESCE(EXCLUDED.post_lap_time, races.post_lap_time),
                post_first_3f_time = COALESCE(EXCLUDED.post_first_3f_time, races.post_first_3f_time),
                post_last_3f_time = COALESCE(EXCLUDED.post_last_3f_time, races.post_last_3f_time),
                post_prize_money = COALESCE(EXCLUDED.post_prize_money, races.post_prize_money),
                updated_at = CURRENT_TIMESTAMP
        """)
        conn.execute(
            sql_text,
            {
                "race_id": race_id,
                "date": date,
                "course_cd": course_cd,
                "kai": kai,
                "nichi": nichi,
                "race_number": race_number,
                "weekday_cd": weekday_cd,
                "race_name": race_name,
                "race_name_sub": race_name_sub,
                "race_name_short_10": race_name_short_10,
                "race_name_short_6": race_name_short_6,
                "qualification_cd": qualification_cd,
                "weight_class_cd": weight_class_cd,
                "graded_race_info": graded_json,
                "grade_cd": grade_cd,
                "race_class_cd": race_class_cd,
                "distance": distance,
                "track_cd": track_cd,
                "course_type_cd": course_type_cd,
                "condition_name": condition_name,
                "distance_before": distance_before,
                "track_cd_before": track_cd_before,
                "course_type_cd_before": course_type_cd_before,
                "start_time": start_time,
                "start_time_before": start_time_before,
                "entry_count": entry_count,
                "starter_count": starter_count,
                "weather_cd": weather_cd,
                "track_condition_cd": track_condition_cd,
                "track_moisture": track_moisture,
                "post_finisher_count": post_finisher_count,
                "post_lap_time": post_lap_time_arr,
                "post_first_3f_time": post_first_3f_time,
                "post_last_3f_time": post_last_3f_time,
                "post_prize_money": prize_json,
            },
        )

    def _upsert_breeder(self, data: Dict[str, Any], *, is_stub: bool = False) -> None:
        """breeders を UPSERT。参照先不在時は is_stub=TRUE で挿入する用."""
        breeder_cd = data.get("breeder_cd")
        if not breeder_cd:
            return
        breeder_name = (data.get("breeder_name") or "").strip() or str(breeder_cd)
        with self.engine.begin() as conn:
            conn.execute(
                text("""
                    INSERT INTO breeders (breeder_cd, breeder_name, is_stub)
                    VALUES (:breeder_cd, :breeder_name, :is_stub)
                    ON CONFLICT (breeder_cd) DO UPDATE SET
                        breeder_name = EXCLUDED.breeder_name,
                        is_stub = EXCLUDED.is_stub,
                        updated_at = CURRENT_TIMESTAMP
                """),
                {
                    "breeder_cd": breeder_cd,
                    "breeder_name": breeder_name,
                    "is_stub": is_stub,
                },
            )

    def _upsert_owner(self, data: Dict[str, Any], *, is_stub: bool = False) -> None:
        """owners を UPSERT."""
        owner_cd = data.get("owner_cd")
        if not owner_cd:
            return
        owner_name = (data.get("owner_name") or "").strip() or str(owner_cd)
        with self.engine.begin() as conn:
            conn.execute(
                text("""
                    INSERT INTO owners (owner_cd, owner_name, is_stub)
                    VALUES (:owner_cd, :owner_name, :is_stub)
                    ON CONFLICT (owner_cd) DO UPDATE SET
                        owner_name = EXCLUDED.owner_name,
                        is_stub = EXCLUDED.is_stub,
                        updated_at = CURRENT_TIMESTAMP
                """),
                {"owner_cd": owner_cd, "owner_name": owner_name, "is_stub": is_stub},
            )

    def _upsert_jockey(self, data: Dict[str, Any], *, is_stub: bool = False) -> None:
        """jockeys を UPSERT."""
        jockey_cd = data.get("jockey_cd")
        if not jockey_cd:
            return
        jockey_name = (data.get("jockey_name") or "").strip() or str(jockey_cd)
        with self.engine.begin() as conn:
            conn.execute(
                text("""
                    INSERT INTO jockeys (
                        jockey_cd, jockey_name, jockey_name_kana, jockey_name_eng,
                        jockey_short_name, birth_date, gender_cd, license_cd, apprentice_cd,
                        region_cd, belonging_cd, invitation_area, trainer_cd, trainer_short_name,
                        issue_date, deletion_date, deletion_type, is_stub
                    ) VALUES (
                        :jockey_cd, :jockey_name, :jockey_name_kana, :jockey_name_eng,
                        :jockey_short_name, :birth_date, :gender_cd, :license_cd, :apprentice_cd,
                        :region_cd, :belonging_cd, :invitation_area, :trainer_cd, :trainer_short_name,
                        :issue_date, :deletion_date, :deletion_type, :is_stub
                    )
                    ON CONFLICT (jockey_cd) DO UPDATE SET
                        jockey_name = EXCLUDED.jockey_name,
                        jockey_name_kana = EXCLUDED.jockey_name_kana,
                        jockey_name_eng = EXCLUDED.jockey_name_eng,
                        jockey_short_name = EXCLUDED.jockey_short_name,
                        birth_date = EXCLUDED.birth_date,
                        gender_cd = EXCLUDED.gender_cd,
                        license_cd = EXCLUDED.license_cd,
                        apprentice_cd = EXCLUDED.apprentice_cd,
                        region_cd = EXCLUDED.region_cd,
                        belonging_cd = EXCLUDED.belonging_cd,
                        invitation_area = EXCLUDED.invitation_area,
                        trainer_cd = EXCLUDED.trainer_cd,
                        trainer_short_name = EXCLUDED.trainer_short_name,
                        issue_date = EXCLUDED.issue_date,
                        deletion_date = EXCLUDED.deletion_date,
                        deletion_type = EXCLUDED.deletion_type,
                        is_stub = EXCLUDED.is_stub,
                        updated_at = CURRENT_TIMESTAMP
                """),
                {
                    "jockey_cd": jockey_cd,
                    "jockey_name": jockey_name,
                    "jockey_name_kana": data.get("jockey_name_kana"),
                    "jockey_name_eng": data.get("jockey_name_eng"),
                    "jockey_short_name": data.get("jockey_short_name"),
                    "birth_date": data.get("birth_date"),
                    "gender_cd": data.get("gender_cd"),
                    "license_cd": data.get("license_cd"),
                    "apprentice_cd": data.get("apprentice_cd"),
                    "region_cd": data.get("region_cd"),
                    "belonging_cd": data.get("belonging_cd"),
                    "invitation_area": data.get("invitation_area"),
                    "trainer_cd": data.get("trainer_cd"),
                    "trainer_short_name": data.get("trainer_short_name"),
                    "issue_date": data.get("issue_date"),
                    "deletion_date": data.get("deletion_date"),
                    "deletion_type": data.get("deletion_type"),
                    "is_stub": is_stub,
                },
            )

    def _upsert_trainer(self, data: Dict[str, Any], *, is_stub: bool = False) -> None:
        """trainers を UPSERT."""
        trainer_cd = data.get("trainer_cd")
        if not trainer_cd:
            return
        trainer_name = (data.get("trainer_name") or "").strip() or str(trainer_cd)
        with self.engine.begin() as conn:
            conn.execute(
                text("""
                    INSERT INTO trainers (
                        trainer_cd, trainer_name, trainer_name_kana, trainer_name_eng,
                        trainer_short_name, birth_date, region_cd, belonging_cd,
                        issue_date, deletion_date, deletion_type, is_stub
                    ) VALUES (
                        :trainer_cd, :trainer_name, :trainer_name_kana, :trainer_name_eng,
                        :trainer_short_name, :birth_date, :region_cd, :belonging_cd,
                        :issue_date, :deletion_date, :deletion_type, :is_stub
                    )
                    ON CONFLICT (trainer_cd) DO UPDATE SET
                        trainer_name = EXCLUDED.trainer_name,
                        trainer_name_kana = EXCLUDED.trainer_name_kana,
                        trainer_name_eng = EXCLUDED.trainer_name_eng,
                        trainer_short_name = EXCLUDED.trainer_short_name,
                        birth_date = EXCLUDED.birth_date,
                        region_cd = EXCLUDED.region_cd,
                        belonging_cd = EXCLUDED.belonging_cd,
                        issue_date = EXCLUDED.issue_date,
                        deletion_date = EXCLUDED.deletion_date,
                        deletion_type = EXCLUDED.deletion_type,
                        is_stub = EXCLUDED.is_stub,
                        updated_at = CURRENT_TIMESTAMP
                """),
                {
                    "trainer_cd": trainer_cd,
                    "trainer_name": trainer_name,
                    "trainer_name_kana": data.get("trainer_name_kana"),
                    "trainer_name_eng": data.get("trainer_name_eng"),
                    "trainer_short_name": data.get("trainer_short_name"),
                    "birth_date": data.get("birth_date"),
                    "region_cd": data.get("region_cd"),
                    "belonging_cd": data.get("belonging_cd"),
                    "issue_date": data.get("issue_date"),
                    "deletion_date": data.get("deletion_date"),
                    "deletion_type": data.get("deletion_type"),
                    "is_stub": is_stub,
                },
            )

    def _upsert_horse(self, data: Dict[str, Any], *, is_stub: bool = False) -> None:
        """horses を UPSERT（血統3代非正規化含む）。参照先不在時は is_stub=TRUE で挿入する用."""
        horse_cd = data.get("horse_cd")
        if not horse_cd:
            return
        horse_name = (data.get("horse_name") or "").strip() or str(horse_cd)
        # UM の抹消区分 0:現役→active, 1:抹消→retired。スタブ時は None のまま
        deletion_type = data.get("deletion_type")
        status = (
            "retired"
            if deletion_type == "1"
            else "active"
            if deletion_type == "0"
            else None
        )
        with self.engine.begin() as conn:
            conn.execute(
                text("""
                    INSERT INTO horses (
                        horse_cd, horse_name, horse_name_kana, horse_name_eng,
                        birth_date, horse_sex_cd, breed_cd, coat_color_cd, belonging_cd,
                        breeder_cd, breeding_num, birthplace_name,
                        sire_cd, sire_name, dam_cd, dam_name,
                        sire_sire_cd, sire_sire_name, sire_dam_cd, sire_dam_name,
                        dam_sire_cd, dam_sire_name, dam_dam_cd, dam_dam_name,
                        sire_sire_sire_cd, sire_sire_sire_name, sire_sire_dam_cd, sire_sire_dam_name,
                        sire_dam_sire_cd, sire_dam_sire_name, sire_dam_dam_cd, sire_dam_dam_name,
                        dam_sire_sire_cd, dam_sire_sire_name, dam_sire_dam_cd, dam_sire_dam_name,
                        dam_dam_sire_cd, dam_dam_sire_name, dam_dam_dam_cd, dam_dam_dam_name,
                        status, is_stub
                    ) VALUES (
                        :horse_cd, :horse_name, :horse_name_kana, :horse_name_eng,
                        :birth_date, :horse_sex_cd, :breed_cd, :coat_color_cd, :belonging_cd,
                        :breeder_cd, :breeding_num, :birthplace_name,
                        :sire_cd, :sire_name, :dam_cd, :dam_name,
                        :sire_sire_cd, :sire_sire_name, :sire_dam_cd, :sire_dam_name,
                        :dam_sire_cd, :dam_sire_name, :dam_dam_cd, :dam_dam_name,
                        :sire_sire_sire_cd, :sire_sire_sire_name, :sire_sire_dam_cd, :sire_sire_dam_name,
                        :sire_dam_sire_cd, :sire_dam_sire_name, :sire_dam_dam_cd, :sire_dam_dam_name,
                        :dam_sire_sire_cd, :dam_sire_sire_name, :dam_sire_dam_cd, :dam_sire_dam_name,
                        :dam_dam_sire_cd, :dam_dam_sire_name, :dam_dam_dam_cd, :dam_dam_dam_name,
                        :status, :is_stub
                    )
                    ON CONFLICT (horse_cd) DO UPDATE SET
                        horse_name = EXCLUDED.horse_name,
                        horse_name_kana = EXCLUDED.horse_name_kana,
                        horse_name_eng = EXCLUDED.horse_name_eng,
                        birth_date = EXCLUDED.birth_date,
                        horse_sex_cd = EXCLUDED.horse_sex_cd,
                        breed_cd = EXCLUDED.breed_cd,
                        coat_color_cd = EXCLUDED.coat_color_cd,
                        belonging_cd = EXCLUDED.belonging_cd,
                        breeder_cd = EXCLUDED.breeder_cd,
                        breeding_num = EXCLUDED.breeding_num,
                        birthplace_name = EXCLUDED.birthplace_name,
                        sire_cd = EXCLUDED.sire_cd, sire_name = EXCLUDED.sire_name,
                        dam_cd = EXCLUDED.dam_cd, dam_name = EXCLUDED.dam_name,
                        sire_sire_cd = EXCLUDED.sire_sire_cd, sire_sire_name = EXCLUDED.sire_sire_name,
                        sire_dam_cd = EXCLUDED.sire_dam_cd, sire_dam_name = EXCLUDED.sire_dam_name,
                        dam_sire_cd = EXCLUDED.dam_sire_cd, dam_sire_name = EXCLUDED.dam_sire_name,
                        dam_dam_cd = EXCLUDED.dam_dam_cd, dam_dam_name = EXCLUDED.dam_dam_name,
                        sire_sire_sire_cd = EXCLUDED.sire_sire_sire_cd, sire_sire_sire_name = EXCLUDED.sire_sire_sire_name,
                        sire_sire_dam_cd = EXCLUDED.sire_sire_dam_cd, sire_sire_dam_name = EXCLUDED.sire_sire_dam_name,
                        sire_dam_sire_cd = EXCLUDED.sire_dam_sire_cd, sire_dam_sire_name = EXCLUDED.sire_dam_sire_name,
                        sire_dam_dam_cd = EXCLUDED.sire_dam_dam_cd, sire_dam_dam_name = EXCLUDED.sire_dam_dam_name,
                        dam_sire_sire_cd = EXCLUDED.dam_sire_sire_cd, dam_sire_sire_name = EXCLUDED.dam_sire_sire_name,
                        dam_sire_dam_cd = EXCLUDED.dam_sire_dam_cd, dam_sire_dam_name = EXCLUDED.dam_sire_dam_name,
                        dam_dam_sire_cd = EXCLUDED.dam_dam_sire_cd, dam_dam_sire_name = EXCLUDED.dam_dam_sire_name,
                        dam_dam_dam_cd = EXCLUDED.dam_dam_dam_cd, dam_dam_dam_name = EXCLUDED.dam_dam_dam_name,
                        status = EXCLUDED.status,
                        is_stub = EXCLUDED.is_stub,
                        updated_at = CURRENT_TIMESTAMP
                """),
                {
                    "horse_cd": horse_cd,
                    "horse_name": horse_name,
                    "horse_name_kana": data.get("horse_name_kana"),
                    "horse_name_eng": data.get("horse_name_eng"),
                    "birth_date": data.get("birth_date"),
                    "horse_sex_cd": data.get("horse_sex_cd"),
                    "breed_cd": data.get("breed_cd"),
                    "coat_color_cd": data.get("coat_color_cd"),
                    "belonging_cd": data.get("belonging_cd"),
                    "breeder_cd": data.get("breeder_cd"),
                    "breeding_num": data.get("breeding_num"),
                    "birthplace_name": data.get("birthplace_name"),
                    "sire_cd": data.get("sire_cd"),
                    "sire_name": data.get("sire_name"),
                    "dam_cd": data.get("dam_cd"),
                    "dam_name": data.get("dam_name"),
                    "sire_sire_cd": data.get("sire_sire_cd"),
                    "sire_sire_name": data.get("sire_sire_name"),
                    "sire_dam_cd": data.get("sire_dam_cd"),
                    "sire_dam_name": data.get("sire_dam_name"),
                    "dam_sire_cd": data.get("dam_sire_cd"),
                    "dam_sire_name": data.get("dam_sire_name"),
                    "dam_dam_cd": data.get("dam_dam_cd"),
                    "dam_dam_name": data.get("dam_dam_name"),
                    "sire_sire_sire_cd": data.get("sire_sire_sire_cd"),
                    "sire_sire_sire_name": data.get("sire_sire_sire_name"),
                    "sire_sire_dam_cd": data.get("sire_sire_dam_cd"),
                    "sire_sire_dam_name": data.get("sire_sire_dam_name"),
                    "sire_dam_sire_cd": data.get("sire_dam_sire_cd"),
                    "sire_dam_sire_name": data.get("sire_dam_sire_name"),
                    "sire_dam_dam_cd": data.get("sire_dam_dam_cd"),
                    "sire_dam_dam_name": data.get("sire_dam_dam_name"),
                    "dam_sire_sire_cd": data.get("dam_sire_sire_cd"),
                    "dam_sire_sire_name": data.get("dam_sire_sire_name"),
                    "dam_sire_dam_cd": data.get("dam_sire_dam_cd"),
                    "dam_sire_dam_name": data.get("dam_sire_dam_name"),
                    "dam_dam_sire_cd": data.get("dam_dam_sire_cd"),
                    "dam_dam_sire_name": data.get("dam_dam_sire_name"),
                    "dam_dam_dam_cd": data.get("dam_dam_dam_cd"),
                    "dam_dam_dam_name": data.get("dam_dam_dam_name"),
                    "status": status,
                    "is_stub": is_stub,
                },
            )
