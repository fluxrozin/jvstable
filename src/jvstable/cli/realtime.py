"""realtime コマンド - リアルタイム速報データの取得."""

from __future__ import annotations

import logging
import time
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import text

from jvstable.cli._common import add_log_file_handler
from jvstable.infra.database import create_engine_from_env
from jvstable.infra.jra_api import JRAVanAPI
from jvstable.orchestration.constants import JV_GETS_BUFFER_SIZE
from jvstable.parsers import parse_record

if TYPE_CHECKING:
    from sqlalchemy.engine import Connection, Engine

logger = logging.getLogger(__name__)

# 定数
POLL_INTERVAL_MIN = 20
ANOMALY_DROP_THRESHOLD = -0.5
ANOMALY_SURGE_THRESHOLD = 1.0
RETRY_COUNT = 3
RETRY_WAIT_SEC = 10

# 取得対象 dataspec
DATASPECS_RACE_UNIT = ["0B31", "0B32", "0B33", "0B34", "0B20", "0B15"]
DATASPEC_BODY_WEIGHT = "0B11"
DATASPEC_KAISAI = "0B14"


def _race_exists_cb(conn: Connection, race_id: str) -> bool:
    """レース存在チェック用コールバック."""
    result = conn.execute(
        text("SELECT 1 FROM races WHERE race_id = :race_id LIMIT 1"),
        {"race_id": race_id},
    )
    return result.fetchone() is not None


def save_realtime_records(
    conn: Connection,
    records: list[bytes],
    fetch_type: str = "second",
) -> dict[str, int]:
    """リアルタイムレコードをパースしてDBに保存する.

    Args:
        conn: DBコネクション
        records: 取得した生レコード（Shift-JISバイト列）
        fetch_type: 取得タイプ（"first" or "second"）

    Returns:
        レコード種別ごとの保存件数
    """
    from jvstable.loaders.odds import upsert_odds_win_history_batch

    counts: dict[str, int] = {}
    odds_rows: list[dict[str, Any]] = []
    wh_rows: list[dict[str, Any]] = []
    we_updates: list[dict[str, Any]] = []
    av_updates: list[dict[str, Any]] = []
    jc_updates: list[dict[str, Any]] = []
    tc_updates: list[dict[str, Any]] = []
    cc_updates: list[dict[str, Any]] = []

    for record in records:
        try:
            # バイト列として処理（後方互換性のため文字列も受け付ける）
            if isinstance(record, str):
                data = record.encode("cp932", errors="replace")
            else:
                data = record

            parsed = parse_record(data)
            if parsed is None:
                continue

            spec = parsed.get("record_spec")
            if spec is None:
                continue
            counts[spec] = counts.get(spec, 0) + 1

            # オッズ系（O1-O6）→ odds_win_history に保存
            if spec in ("O1", "O2", "O3", "O4", "O5", "O6"):
                rows = parsed.get("rows", [])
                for row in rows:
                    if (
                        row.get("odds_type") == "win"
                        and row.get("odds_value") is not None
                    ):
                        odds_rows.append(row)

            # 馬体重（WH）→ race_entries を更新
            elif spec == "WH":
                rows = parsed.get("rows", [])
                for row in rows:
                    if row.get("race_id") and row.get("horse_number"):
                        wh_rows.append(row)

            # 天候馬場（WE）→ races を更新
            elif spec == "WE":
                we_updates.append(parsed)

            # 出走取消（AV）→ race_entries を更新
            elif spec == "AV":
                av_updates.append(parsed)

            # 騎手変更（JC）→ race_entries を更新
            elif spec == "JC":
                jc_updates.append(parsed)

            # 発走時刻変更（TC）→ races を更新
            elif spec == "TC":
                tc_updates.append(parsed)

            # コース変更（CC）→ races を更新
            elif spec == "CC":
                cc_updates.append(parsed)

        except Exception as e:
            logger.warning("レコードのパースに失敗: %s", e)
            continue

    # オッズ履歴を保存（単勝のみ）
    if odds_rows:
        try:
            upsert_odds_win_history_batch(
                engine=None,  # type: ignore
                rows=odds_rows,
                race_exists_cb=_race_exists_cb,
                conn=conn,
            )
            logger.debug("odds_win_history に %d 件保存", len(odds_rows))
        except Exception as e:
            logger.warning("オッズ履歴保存に失敗: %s", e)

    # 馬体重を更新
    if wh_rows:
        _update_body_weight(conn, wh_rows)

    # 天候馬場を更新
    for we in we_updates:
        _update_weather(conn, we)

    # 出走取消を更新
    for av in av_updates:
        _update_exception(conn, av)

    # 騎手変更を更新
    for jc in jc_updates:
        _update_jockey_change(conn, jc)

    # 発走時刻変更を更新
    for tc in tc_updates:
        _update_start_time(conn, tc)

    # コース変更を更新
    for cc in cc_updates:
        _update_course_change(conn, cc)

    return counts


def _update_body_weight(conn: Connection, rows: list[dict[str, Any]]) -> None:
    """馬体重を race_entries に更新する."""
    for row in rows:
        try:
            race_id = row.get("race_id")
            horse_number = row.get("horse_number")
            body_weight = row.get("body_weight")
            weight_diff = row.get("weight_diff")
            weight_diff_sign = row.get("weight_diff_sign")

            if not race_id or not horse_number:
                continue

            # 増減を計算
            if weight_diff is not None and weight_diff_sign:
                if weight_diff_sign == "-":
                    weight_diff = -weight_diff

            conn.execute(
                text("""
                    UPDATE race_entries
                    SET body_weight = :body_weight,
                        weight_diff = :weight_diff,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE race_id = :race_id AND horse_number = :horse_number
                """),
                {
                    "race_id": race_id,
                    "horse_number": horse_number,
                    "body_weight": body_weight,
                    "weight_diff": weight_diff,
                },
            )
        except Exception as e:
            logger.warning("馬体重更新に失敗: %s", e)


def _update_weather(conn: Connection, parsed: dict[str, Any]) -> None:
    """天候馬場を races に更新する."""
    race_id_prefix = parsed.get("race_id_prefix")
    if not race_id_prefix:
        return

    try:
        conn.execute(
            text("""
                UPDATE races
                SET weather_cd = COALESCE(:weather_cd, weather_cd),
                    track_condition_cd = COALESCE(:track_condition_cd, track_condition_cd),
                    updated_at = CURRENT_TIMESTAMP
                WHERE race_id LIKE :race_id_prefix || '%'
            """),
            {
                "race_id_prefix": race_id_prefix,
                "weather_cd": parsed.get("weather_cd"),
                "track_condition_cd": parsed.get("track_condition_cd"),
            },
        )
    except Exception as e:
        logger.warning("天候馬場更新に失敗: %s", e)


def _update_exception(conn: Connection, parsed: dict[str, Any]) -> None:
    """出走取消・競走除外を race_entries に更新する."""
    race_id = parsed.get("race_id")
    horse_number = parsed.get("horse_number")
    exception_cd = parsed.get("exception_cd")

    if not race_id or not horse_number:
        return

    try:
        conn.execute(
            text("""
                UPDATE race_entries
                SET exception_cd = :exception_cd,
                    updated_at = CURRENT_TIMESTAMP
                WHERE race_id = :race_id AND horse_number = :horse_number
            """),
            {
                "race_id": race_id,
                "horse_number": horse_number,
                "exception_cd": exception_cd,
            },
        )
    except Exception as e:
        logger.warning("出走取消更新に失敗: %s", e)


def _update_jockey_change(conn: Connection, parsed: dict[str, Any]) -> None:
    """騎手変更を race_entries に更新する."""
    race_id = parsed.get("race_id")
    horse_number = parsed.get("horse_number")
    jockey_cd = parsed.get("jockey_cd")
    jockey_cd_before = parsed.get("jockey_cd_before")

    if not race_id or not horse_number:
        return

    try:
        conn.execute(
            text("""
                UPDATE race_entries
                SET jockey_cd = COALESCE(:jockey_cd, jockey_cd),
                    jockey_cd_before = COALESCE(:jockey_cd_before, jockey_cd_before),
                    updated_at = CURRENT_TIMESTAMP
                WHERE race_id = :race_id AND horse_number = :horse_number
            """),
            {
                "race_id": race_id,
                "horse_number": horse_number,
                "jockey_cd": jockey_cd,
                "jockey_cd_before": jockey_cd_before,
            },
        )
    except Exception as e:
        logger.warning("騎手変更更新に失敗: %s", e)


def _update_start_time(conn: Connection, parsed: dict[str, Any]) -> None:
    """発走時刻変更を races に更新する."""
    race_id = parsed.get("race_id")
    start_time = parsed.get("start_time")
    start_time_before = parsed.get("start_time_before")

    if not race_id:
        return

    try:
        # start_time を time 型に変換
        start_time_value = None
        if start_time and len(start_time) == 4:
            from datetime import time as dt_time

            hour = int(start_time[:2])
            minute = int(start_time[2:])
            start_time_value = dt_time(hour, minute)

        conn.execute(
            text("""
                UPDATE races
                SET start_time = COALESCE(:start_time, start_time),
                    start_time_value = COALESCE(:start_time_value, start_time_value),
                    start_time_before = COALESCE(:start_time_before, start_time_before),
                    updated_at = CURRENT_TIMESTAMP
                WHERE race_id = :race_id
            """),
            {
                "race_id": race_id,
                "start_time": start_time,
                "start_time_value": start_time_value,
                "start_time_before": start_time_before,
            },
        )
    except Exception as e:
        logger.warning("発走時刻更新に失敗: %s", e)


def _update_course_change(conn: Connection, parsed: dict[str, Any]) -> None:
    """コース変更を races に更新する."""
    race_id = parsed.get("race_id")
    distance = parsed.get("distance")
    track_cd = parsed.get("track_cd")
    distance_before = parsed.get("distance_before")
    track_cd_before = parsed.get("track_cd_before")

    if not race_id:
        return

    try:
        conn.execute(
            text("""
                UPDATE races
                SET distance = COALESCE(:distance, distance),
                    track_cd = COALESCE(:track_cd, track_cd),
                    distance_before = COALESCE(:distance_before, distance_before),
                    track_cd_before = COALESCE(:track_cd_before, track_cd_before),
                    updated_at = CURRENT_TIMESTAMP
                WHERE race_id = :race_id
            """),
            {
                "race_id": race_id,
                "distance": distance,
                "track_cd": track_cd,
                "distance_before": distance_before,
                "track_cd_before": track_cd_before,
            },
        )
    except Exception as e:
        logger.warning("コース変更更新に失敗: %s", e)


def detect_anomaly(odds_old: float, odds_new: float) -> str | None:
    """オッズの異常変動を検知する.

    Args:
        odds_old: 1回目取得時のオッズ
        odds_new: 2回目取得時のオッズ

    Returns:
        "drop": 急落, "surge": 急騰, None: 正常
    """
    if odds_old <= 0:
        return None
    change_rate = (odds_new - odds_old) / odds_old
    if change_rate <= ANOMALY_DROP_THRESHOLD:
        return "drop"
    if change_rate >= ANOMALY_SURGE_THRESHOLD:
        return "surge"
    return None


def _detect_and_save_anomalies(conn: Connection, race_id: str) -> None:
    """オッズ履歴から異常検知を実行し、race_entriesに保存する.

    odds_win_historyから60分前と30分前のオッズを取得し、
    異常変動を検知してrace_entries.odds_anomalyに保存する。
    """
    try:
        # odds_win_historyから時系列オッズを取得（馬番ごと）
        result = conn.execute(
            text("""
                SELECT horse_numbers, odds_value, announcement_timestamp
                FROM odds_win_history
                WHERE race_id = :race_id
                ORDER BY horse_numbers, announcement_timestamp
            """),
            {"race_id": race_id},
        )
        rows = result.fetchall()

        if len(rows) < 2:
            return

        # 馬番ごとに集計
        import json
        from collections import defaultdict

        horse_odds: dict[int, list[tuple[float, Any]]] = defaultdict(list)
        for row in rows:
            horse_numbers = json.loads(row[0]) if isinstance(row[0], str) else row[0]
            if len(horse_numbers) == 1:
                horse_num = horse_numbers[0]
                horse_odds[horse_num].append((float(row[1]), row[2]))

        # 各馬について異常検知
        for horse_num, odds_list in horse_odds.items():
            if len(odds_list) < 2:
                continue

            # 時系列順でソート済み、最初と最後を比較
            odds_old = odds_list[0][0]
            odds_new = odds_list[-1][0]
            anomaly = detect_anomaly(odds_old, odds_new)

            if anomaly:
                logger.info(
                    "異常検知: race_id=%s, horse=%d, %s (%.1f → %.1f)",
                    race_id,
                    horse_num,
                    anomaly,
                    odds_old,
                    odds_new,
                )
                # race_entries.odds_anomaly を更新
                conn.execute(
                    text("""
                        UPDATE race_entries
                        SET odds_anomaly = :anomaly,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE race_id = :race_id AND horse_number = :horse_number
                    """),
                    {
                        "race_id": race_id,
                        "horse_number": horse_num,
                        "anomaly": anomaly,
                    },
                )

    except Exception as e:
        logger.warning("異常検知に失敗: race_id=%s, %s", race_id, e)


def netkeiba_to_jvlink_key(conn: Connection, netkeiba_id: str) -> str | None:
    """netkeiba形式のrace_idをJVRTOpenのkey形式に変換.

    Args:
        conn: DBコネクション
        netkeiba_id: netkeiba形式のrace_id（例: 202605010211）

    Returns:
        JVRTOpenのkey形式（例: 202602010511）、見つからない場合はNone
    """
    result = conn.execute(
        text("""
            SELECT date, course_cd, race_number FROM races
            WHERE race_id = :race_id
        """),
        {"race_id": netkeiba_id},
    )
    row = result.fetchone()
    if row:
        date_str = row[0].strftime("%Y%m%d")
        course_cd = row[1]
        race_num = f"{row[2]:02d}"
        return f"{date_str}{course_cd}{race_num}"
    return None


def get_today_courses(conn: Connection, target_date: date) -> list[str]:
    """当日の開催場コードを取得する.

    1. まず races テーブルから取得を試みる（高速）
    2. データがなければ空リストを返す（フォールバック未実装）
    """
    result = conn.execute(
        text("""
            SELECT DISTINCT course_cd FROM races
            WHERE date = :date AND course_cd IS NOT NULL
        """),
        {"date": target_date},
    )
    return [row[0] for row in result.fetchall()]


def get_races_for_date(
    conn: Connection, target_date: date, courses: list[str] | None = None
) -> list[dict]:
    """当日のレース一覧を取得する.

    Returns:
        レース情報のリスト（race_id, course_cd, race_number, start_time_value）
    """
    query = """
        SELECT race_id, course_cd, race_number, start_time_value, date
        FROM races
        WHERE date = :date
    """
    params: dict = {"date": target_date}

    if courses:
        query += " AND course_cd = ANY(:courses)"
        params["courses"] = courses

    query += " ORDER BY start_time_value, race_number"

    result = conn.execute(text(query), params)
    return [
        {
            "race_id": row[0],
            "course_cd": row[1],
            "race_number": row[2],
            "start_time": row[3],
            "date": row[4],
        }
        for row in result.fetchall()
    ]


def should_fetch(start_time: datetime, now: datetime) -> str | None:
    """取得すべきタイミングか判定.

    Args:
        start_time: レースの発走時刻
        now: 現在時刻

    Returns:
        "first": 1回目（60分前±10分）
        "second": 2回目（30分前±10分）
        None: 対象外
    """
    if start_time is None:
        return None

    # start_time が time型の場合は datetime に変換
    if not isinstance(start_time, datetime):
        start_time = datetime.combine(now.date(), start_time)

    diff = (start_time - now).total_seconds() / 60

    if 50 <= diff < 70:
        return "first"
    if 20 <= diff < 40:
        return "second"
    return None


def fetch_realtime_data(
    api: JRAVanAPI, dataspec: str, key: str
) -> tuple[int, list[bytes]]:
    """リアルタイムデータを取得する.

    Args:
        api: JRAVanAPIインスタンス
        dataspec: データ種別ID
        key: 要求キー（YYYYMMDDJJRR または YYYYMMDD）

    Returns:
        (return_code, records): 戻り値とレコードのリスト
    """
    records = []

    return_code = api.jv_rt_open(dataspec, key)
    if return_code < 0:
        logger.warning(
            "JVRTOpen失敗: dataspec=%s, key=%s, code=%d", dataspec, key, return_code
        )
        return return_code, records

    try:
        while True:
            ret, data, _filename = api.jv_gets(JV_GETS_BUFFER_SIZE)
            if ret == 0:
                # EOF
                break
            elif ret == -1:
                # ファイル切り替わり
                continue
            elif ret == -3:
                # ダウンロード中
                time.sleep(0.5)
                continue
            elif ret < 0:
                logger.warning("JVGets失敗: code=%d", ret)
                break
            else:
                if data:
                    records.append(data)
    finally:
        api.jv_close()

    return return_code, records


def process_race_realtime(
    conn: Connection,
    api: JRAVanAPI,
    race: dict,
    fetch_type: str,
    dataspecs: list[str] | None = None,
) -> bool:
    """1レースのリアルタイムデータを取得・処理する.

    Args:
        conn: DBコネクション
        api: JRAVanAPIインスタンス
        race: レース情報
        fetch_type: "first" または "second"
        dataspecs: 取得するdataspecのリスト（Noneの場合はデフォルト）

    Returns:
        成功した場合True
    """
    race_id = race["race_id"]
    race_date = race["date"]
    course_cd = race["course_cd"]
    race_number = race["race_number"]

    # JVRTOpen用のキーを生成
    jvlink_key = f"{race_date.strftime('%Y%m%d')}{course_cd}{race_number:02d}"

    if dataspecs is None:
        dataspecs = DATASPECS_RACE_UNIT.copy()
        if fetch_type == "second":
            dataspecs.append(DATASPEC_BODY_WEIGHT)

    logger.info(
        "レース取得開始: %s (%s %dR) fetch_type=%s",
        race_id,
        course_cd,
        race_number,
        fetch_type,
    )

    success = True
    for dataspec in dataspecs:
        for attempt in range(RETRY_COUNT):
            try:
                return_code, records = fetch_realtime_data(api, dataspec, jvlink_key)
                if return_code >= 0:
                    logger.info("  dataspec=%s: %d件取得", dataspec, len(records))
                    if records:
                        counts = save_realtime_records(conn, records, fetch_type)
                        for spec, cnt in counts.items():
                            logger.debug("    %s: %d件保存", spec, cnt)
                    break
                elif return_code == -1:
                    # 該当データなし（発売前など）
                    logger.debug("  dataspec=%s: 該当データなし", dataspec)
                    break
                else:
                    logger.warning(
                        "  dataspec=%s: 取得失敗 (code=%d, attempt=%d/%d)",
                        dataspec,
                        return_code,
                        attempt + 1,
                        RETRY_COUNT,
                    )
                    if attempt < RETRY_COUNT - 1:
                        time.sleep(RETRY_WAIT_SEC)
            except Exception as e:
                logger.exception("  dataspec=%s: 例外発生: %s", dataspec, e)
                if attempt < RETRY_COUNT - 1:
                    time.sleep(RETRY_WAIT_SEC)
        else:
            # 全リトライ失敗
            success = False

    return success


def run_polling_loop(
    engine: Engine,
    api: JRAVanAPI,
    target_date: date,
    courses: list[str] | None = None,
    races_filter: list[int] | None = None,
) -> None:
    """ポーリングループを実行する.

    Args:
        engine: DBエンジン
        api: JRAVanAPIインスタンス
        target_date: 対象日
        courses: 競馬場コードのリスト（Noneの場合は全場）
        races_filter: レース番号のリスト（Noneの場合は全レース）
    """
    with engine.connect() as conn:
        # レース一覧を取得
        all_races = get_races_for_date(conn, target_date, courses)
        if races_filter:
            all_races = [r for r in all_races if r["race_number"] in races_filter]

        if not all_races:
            logger.warning("対象レースが見つかりません: date=%s", target_date)
            return

        logger.info("対象レース数: %d", len(all_races))

        # 取得済みフラグ
        fetched_first: set[str] = set()
        fetched_second: set[str] = set()

        while True:
            now = datetime.now()
            logger.info("ポーリング開始: %s", now.strftime("%Y-%m-%d %H:%M:%S"))

            # 開催情報を取得（0B14）
            kaisai_key = target_date.strftime("%Y%m%d")
            return_code, records = fetch_realtime_data(api, DATASPEC_KAISAI, kaisai_key)
            if return_code >= 0:
                logger.info("開催情報取得: %d件", len(records))
                if records:
                    counts = save_realtime_records(conn, records, "second")
                    for spec, cnt in counts.items():
                        logger.debug("  %s: %d件保存", spec, cnt)
                    conn.commit()  # 開催情報をコミット

            # 各レースを判定・取得
            for race in all_races:
                race_id = race["race_id"]
                start_time = race["start_time"]

                if start_time is None:
                    continue

                # datetime型に変換
                if not isinstance(start_time, datetime):
                    start_time = datetime.combine(target_date, start_time)

                fetch_type = should_fetch(start_time, now)

                if fetch_type == "first" and race_id not in fetched_first:
                    if process_race_realtime(conn, api, race, "first"):
                        fetched_first.add(race_id)
                        conn.commit()  # レースごとにコミット
                elif fetch_type == "second" and race_id not in fetched_second:
                    # 異常検知のため、まず現在のオッズを取得してから更新
                    if process_race_realtime(conn, api, race, "second"):
                        fetched_second.add(race_id)
                        # 異常検知を実行
                        _detect_and_save_anomalies(conn, race_id)
                        conn.commit()  # レースごとにコミット

            # 全レース2回目完了チェック
            if len(fetched_second) >= len(all_races):
                logger.info("全レースの2回目取得完了")
                break

            # 最終レースの発走時刻を過ぎているかチェック
            last_race = all_races[-1]
            last_start = last_race["start_time"]
            if last_start:
                if not isinstance(last_start, datetime):
                    last_start = datetime.combine(target_date, last_start)
                if now > last_start + timedelta(minutes=30):
                    logger.info("最終レース発走後30分経過、終了")
                    break

            # 次のポーリングまで待機
            wait_sec = POLL_INTERVAL_MIN * 60
            logger.info("次のポーリングまで %d 分待機", POLL_INTERVAL_MIN)
            time.sleep(wait_sec)

        conn.commit()


def realtime(
    target_date: str | None = None,
    courses: str | None = None,
    races: str | None = None,
    race_id: str | None = None,
    dataspec: str | None = None,
    log_file: str | None = None,
    *,
    once: bool = False,
) -> None:
    """リアルタイム速報データを取得する.

    Args:
        target_date: 取得対象日（YYYY-MM-DD形式。省略時は当日）
        courses: 競馬場コードをカンマ区切り（例: 05,06,09）
        races: レース番号をカンマ区切り（例: 1,11,12）
        race_id: netkeiba形式のレースID（オンデマンド用）
        dataspec: 取得するdataspec（カンマ区切り）
        log_file: ログ出力先ファイルパス
        once: Trueの場合、1回実行して終了
    """
    add_log_file_handler(log_file)

    # 日付のパース
    if target_date is None:
        dt = date.today()
    else:
        try:
            dt = datetime.strptime(target_date, "%Y-%m-%d").date()
        except ValueError as e:
            logger.error("日付の形式が正しくありません: %s", e)
            return

    # courses のパース
    course_list = None
    if courses:
        course_list = [c.strip() for c in courses.split(",")]

    # races のパース
    races_list = None
    if races:
        races_list = [int(r.strip()) for r in races.split(",")]

    # dataspec のパース
    dataspec_list = None
    if dataspec:
        dataspec_list = [d.strip() for d in dataspec.split(",")]

    logger.info("realtime コマンド開始: date=%s, once=%s", dt, once)

    # JV-Link API 初期化
    try:
        api = JRAVanAPI(app_id="JVSTABLE")
    except RuntimeError as e:
        logger.error("JV-Link初期化失敗: %s", e)
        return

    engine = create_engine_from_env()

    try:
        if race_id:
            # オンデマンド: 特定レースを取得
            race_ids = [r.strip() for r in race_id.split(",")]
            with engine.connect() as conn:
                for rid in race_ids:
                    jvlink_key = netkeiba_to_jvlink_key(conn, rid)
                    if jvlink_key is None:
                        logger.warning("レースが見つかりません: %s", rid)
                        continue

                    # レース情報を取得
                    result = conn.execute(
                        text("SELECT * FROM races WHERE race_id = :race_id"),
                        {"race_id": rid},
                    )
                    row = result.fetchone()
                    if row is None:
                        logger.warning("レースが見つかりません: %s", rid)
                        continue

                    race = {
                        "race_id": rid,
                        "course_cd": row.course_cd,
                        "race_number": row.race_number,
                        "start_time": row.start_time_value,
                        "date": row.date,
                    }

                    # dataspecs が指定されている場合はそれを使用
                    process_race_realtime(
                        conn, api, race, "second", dataspecs=dataspec_list
                    )
                conn.commit()

        elif once:
            # 1回実行モード
            with engine.connect() as conn:
                all_races = get_races_for_date(conn, dt, course_list)
                if races_list:
                    all_races = [r for r in all_races if r["race_number"] in races_list]

                for race in all_races:
                    process_race_realtime(
                        conn, api, race, "second", dataspecs=dataspec_list
                    )
                conn.commit()

        else:
            # ポーリングモード
            run_polling_loop(engine, api, dt, course_list, races_list)

    except Exception as e:
        logger.exception("realtime コマンドでエラー発生: %s", e)
    finally:
        logger.info("realtime コマンド終了")
