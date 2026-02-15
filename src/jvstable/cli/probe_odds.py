"""probe-odds コマンド - JRA 中間オッズ発行間隔の実データ検証.

6点キャプチャ設計の前提検証として、以下を観測する:
- 0B31（速報単勝オッズ）を高頻度で取得し、announcement_time の変化間隔を計測
- 0B41（時系列オッズ）を JVRTOpen で呼び出し、返却される O1 レコード数と内容を確認

DB には書き込まない。結果は JSONL ファイル（data/probe/odds_probe_YYYYMMDD.jsonl）に出力する。
"""

from __future__ import annotations

import json
import logging
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from jvstable.cli._common import add_log_file_handler
from jvstable.infra.database import create_engine_from_env
from jvstable.infra.jra_api import JRAVanAPI
from jvstable.orchestration.constants import JV_READ_BUFFER_SIZE
from jvstable.parsers import parse_record

logger = logging.getLogger(__name__)

# 検証対象の dataspec
DATASPEC_ODDS_SPEED = "0B31"  # 速報オッズ（単複枠）
DATASPEC_ODDS_TIMESERIES = "0B41"  # 時系列オッズ（単複枠）

# デフォルト設定
DEFAULT_INTERVAL_MIN = 10
DEFAULT_OUTPUT_DIR = "data/probe"


def _fetch_and_parse_o1(
    api: JRAVanAPI, dataspec: str, key: str
) -> list[dict[str, Any]]:
    """指定 dataspec で JVRTOpen し、O1 レコードをパースして返す.

    Args:
        api: JRAVanAPI インスタンス
        dataspec: データ種別 ID（0B31 or 0B41）
        key: 要求キー（YYYYMMDDJJRR 形式）

    Returns:
        パース結果のリスト（O1 の parsed dict）
    """
    return_code = api.jv_rt_open(dataspec, key)
    if return_code < 0:
        return [
            {
                "dataspec": dataspec,
                "key": key,
                "return_code": return_code,
                "error": True,
            }
        ]

    records: list[str] = []
    try:
        while True:
            ret, data, _filename = api.jv_read(JV_READ_BUFFER_SIZE)
            if ret == 0:
                break
            elif ret == -1:
                continue
            elif ret == -3:
                time.sleep(0.5)
                continue
            elif ret < 0:
                logger.warning("JVRead 失敗: code=%d", ret)
                break
            else:
                if data:
                    records.append(data)
    finally:
        api.jv_close()

    # O1 のみをパース
    results: list[dict[str, Any]] = []
    for record in records:
        try:
            parsed = parse_record(record)
            if parsed is None:
                continue
            if parsed.get("record_spec") == "O1":
                results.append(parsed)
        except Exception as e:
            logger.debug("パース失敗: %s", e)

    return results


def _extract_win_summary(parsed: dict[str, Any]) -> list[dict[str, Any]]:
    """O1 パース結果から単勝行のサマリを抽出する.

    Args:
        parsed: parse_o1() の返却値

    Returns:
        馬番ごとの {horse_number, odds_value, popularity} リスト
    """
    rows = parsed.get("rows") or []
    summaries: list[dict[str, Any]] = []
    for row in rows:
        if row.get("odds_type") == "win" and row.get("odds_value") is not None:
            summaries.append(
                {
                    "horse_number": row.get("horse_numbers", [None])[0],
                    "odds_value": float(row["odds_value"]),
                    "popularity": row.get("popularity"),
                }
            )
    return summaries


def _probe_single_race(
    api: JRAVanAPI,
    race: dict[str, Any],
    fetch_time: datetime,
) -> list[dict[str, Any]]:
    """1レースについて 0B31 と 0B41 の両方を取得し、観測結果を返す.

    Args:
        api: JRAVanAPI インスタンス
        race: レース情報（race_id, course_cd, race_number, start_time, race_date）
        fetch_time: フェッチ実行時刻

    Returns:
        観測結果レコードのリスト（JSONL 行として出力用）
    """
    race_id: str = race["race_id"]
    race_date: date = race["race_date"]
    course_cd: str = race["course_cd"]
    race_number: int = race["race_number"]
    start_time = race["start_time"]

    # 発走までの残り分数を計算
    if start_time is not None:
        if not isinstance(start_time, datetime):
            start_time_dt = datetime.combine(race_date, start_time)
        else:
            start_time_dt = start_time
        minutes_to_start = (start_time_dt - fetch_time).total_seconds() / 60
    else:
        minutes_to_start = None

    # JVRTOpen 用キーの生成
    jvlink_key = f"{race_date.strftime('%Y%m%d')}{course_cd}{race_number:02d}"

    results: list[dict[str, Any]] = []

    for dataspec in [DATASPEC_ODDS_SPEED, DATASPEC_ODDS_TIMESERIES]:
        o1_list = _fetch_and_parse_o1(api, dataspec, jvlink_key)

        if o1_list and o1_list[0].get("error"):
            # JVRTOpen 失敗
            results.append(
                {
                    "fetch_time": fetch_time.isoformat(),
                    "race_id": race_id,
                    "course_cd": course_cd,
                    "race_number": race_number,
                    "start_time": str(start_time) if start_time else None,
                    "minutes_to_start": (
                        round(minutes_to_start, 1) if minutes_to_start else None
                    ),
                    "dataspec": dataspec,
                    "return_code": o1_list[0]["return_code"],
                    "o1_record_count": 0,
                    "announcement_times": [],
                    "data_kbns": [],
                    "win_rows_count": 0,
                    "sample_odds": [],
                }
            )
            continue

        # O1 レコードごとの情報を収集
        announcement_times: list[str | None] = []
        data_kbns: list[str | None] = []
        all_win_summaries: list[dict[str, Any]] = []

        for o1 in o1_list:
            announcement_times.append(o1.get("announcement_time"))
            data_kbns.append(o1.get("data_kbn"))
            all_win_summaries.extend(_extract_win_summary(o1))

        # 先頭5頭分のオッズをサンプルとして記録
        sample_odds = sorted(all_win_summaries, key=lambda x: x["horse_number"] or 0)[
            :5
        ]

        results.append(
            {
                "fetch_time": fetch_time.isoformat(),
                "race_id": race_id,
                "course_cd": course_cd,
                "race_number": race_number,
                "start_time": str(start_time) if start_time else None,
                "minutes_to_start": (
                    round(minutes_to_start, 1) if minutes_to_start else None
                ),
                "dataspec": dataspec,
                "return_code": 0,
                "o1_record_count": len(o1_list),
                "announcement_times": announcement_times,
                "data_kbns": data_kbns,
                "win_rows_count": len(all_win_summaries),
                "sample_odds": sample_odds,
            }
        )

    return results


def probe_odds(
    target_date: str | None = None,
    interval_min: int = DEFAULT_INTERVAL_MIN,
    output_dir: str = DEFAULT_OUTPUT_DIR,
    log_file: str | None = None,
    *,
    once: bool = False,
) -> None:
    """JRA 中間オッズ発行間隔を観測する.

    0B31（速報オッズ）と 0B41（時系列オッズ）を定期的にフェッチし、
    announcement_time の変化を JSONL ファイルに記録する。
    DB への書き込みは行わない。

    Args:
        target_date: 対象日（YYYY-MM-DD 形式。省略時は当日）
        interval_min: ポーリング間隔（分）
        output_dir: 出力先ディレクトリ
        log_file: ログ出力先ファイルパス
        once: True の場合、1回実行して終了
    """
    add_log_file_handler(log_file)

    # 日付パース
    if target_date is None:
        dt = date.today()
    else:
        try:
            dt = datetime.strptime(target_date, "%Y-%m-%d").date()
        except ValueError as e:
            logger.error("日付の形式が正しくない: %s", e)
            return

    logger.info(
        "probe-odds 開始: date=%s, interval=%d分, once=%s", dt, interval_min, once
    )

    # JV-Link API 初期化
    try:
        api = JRAVanAPI(app_id="JVSTABLE")
    except RuntimeError as e:
        logger.error("JV-Link 初期化失敗: %s", e)
        return

    # DB からレース一覧を取得
    engine = create_engine_from_env()
    with engine.connect() as conn:
        from jvstable.cli.realtime import get_races_for_date

        all_races = get_races_for_date(conn, dt)

    if not all_races:
        logger.warning("対象レースが見つからない: date=%s", dt)
        return

    logger.info("対象レース数: %d", len(all_races))

    # 出力ファイル準備
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    output_file = output_path / f"odds_probe_{dt.strftime('%Y%m%d')}.jsonl"
    logger.info("出力先: %s", output_file)

    # ヘッダ行: レース一覧を記録
    with open(output_file, "a", encoding="utf-8") as f:
        header = {
            "type": "header",
            "probe_start": datetime.now().isoformat(),
            "target_date": dt.isoformat(),
            "interval_min": interval_min,
            "races": [
                {
                    "race_id": r["race_id"],
                    "course_cd": r["course_cd"],
                    "race_number": r["race_number"],
                    "start_time": str(r["start_time"]) if r["start_time"] else None,
                }
                for r in all_races
            ],
        }
        f.write(json.dumps(header, ensure_ascii=False) + "\n")

    poll_count = 0

    while True:
        now = datetime.now()
        poll_count += 1
        logger.info("=== ポーリング #%d: %s ===", poll_count, now.strftime("%H:%M:%S"))

        observations: list[dict[str, Any]] = []

        for race in all_races:
            start_time = race["start_time"]
            if start_time is None:
                continue

            # 発走済み（30分以上経過）のレースはスキップ
            if not isinstance(start_time, datetime):
                start_dt = datetime.combine(dt, start_time)
            else:
                start_dt = start_time
            if now > start_dt + timedelta(minutes=30):
                continue

            try:
                obs = _probe_single_race(api, race, now)
                observations.extend(obs)

                # 結果をログにも出力
                for ob in obs:
                    logger.info(
                        "  %s %dR [%s] rc=%d, O1数=%d, happyo=%s, data_kbn=%s",
                        ob["course_cd"],
                        ob["race_number"],
                        ob["dataspec"],
                        ob["return_code"],
                        ob["o1_record_count"],
                        ob["announcement_times"],
                        ob["data_kbns"],
                    )
            except Exception:
                logger.exception(
                    "  %s %dR: フェッチ失敗",
                    race["course_cd"],
                    race["race_number"],
                )

        # JSONL に追記
        if observations:
            with open(output_file, "a", encoding="utf-8") as f:
                for ob in observations:
                    f.write(json.dumps(ob, ensure_ascii=False) + "\n")
            logger.info("  %d 件の観測を記録", len(observations))

        if once:
            logger.info("--once 指定のため終了")
            break

        # 全レースが発走30分後を過ぎたら終了
        last_start = all_races[-1]["start_time"]
        if last_start:
            if not isinstance(last_start, datetime):
                last_start = datetime.combine(dt, last_start)
            if now > last_start + timedelta(minutes=30):
                logger.info("全レース発走30分後を経過、終了")
                break

        logger.info("次のポーリングまで %d 分待機", interval_min)
        time.sleep(interval_min * 60)

    # フッタ行
    with open(output_file, "a", encoding="utf-8") as f:
        footer = {
            "type": "footer",
            "probe_end": datetime.now().isoformat(),
            "total_polls": poll_count,
        }
        f.write(json.dumps(footer, ensure_ascii=False) + "\n")

    logger.info("probe-odds 終了: %d 回ポーリング実行", poll_count)
