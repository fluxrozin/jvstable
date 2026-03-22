"""出走馬（race_entries）UPSERT."""

import json
import logging
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import text

from jvstable.loaders import _common as loaders_common

logger = logging.getLogger(__name__)

Conn = Any

# フェーズ全体キャッシュ（騎手名・調教師名）
_jockey_name_cache: Dict[str, Optional[str]] = {}
_trainer_name_cache: Dict[str, Optional[str]] = {}


def update_exception_status(
    conn: Conn,
    race_id: str,
    horse_cd: str,
    exception_cd: str,
) -> None:
    """競走馬除外情報（JG）に基づいて race_entries の除外ステータスを更新する.

    Args:
        conn: SQLAlchemy 接続（トランザクション内）
        race_id: レース ID
        horse_cd: 馬コード
        exception_cd: 除外区分コード（'1'=出走取消, '2'=発走除外）
    """
    conn.execute(
        text("""
            UPDATE race_entries
            SET exception_cd = :exception_cd,
                is_cancelled = TRUE
            WHERE race_id = :race_id AND horse_cd = :horse_cd
        """),
        {
            "race_id": race_id,
            "horse_cd": horse_cd,
            "exception_cd": exception_cd,
        },
    )


def update_exception_status_batch(
    conn: Conn,
    updates: List[Tuple[str, str, str]],
) -> None:
    """競走馬除外情報（JG）をバッチで更新する.

    単一トランザクション内で executemany を使い一括更新する。

    Args:
        conn: SQLAlchemy 接続（トランザクション内）
        updates: (race_id, horse_cd, exception_cd) のリスト
    """
    if not updates:
        return
    conn.execute(
        text("""
            UPDATE race_entries
            SET exception_cd = :exception_cd,
                is_cancelled = TRUE
            WHERE race_id = :race_id AND horse_cd = :horse_cd
        """),
        [
            {"race_id": rid, "horse_cd": hcd, "exception_cd": ecd}
            for rid, hcd, ecd in updates
        ],
    )


def clear_name_caches() -> None:
    """騎手・調教師名キャッシュをクリアする。フェーズ開始時に呼ぶ。"""
    global _jockey_name_cache, _trainer_name_cache
    _jockey_name_cache.clear()
    _trainer_name_cache.clear()


def fetch_jockey_trainer_names_with_cache(
    conn: Conn,
    se_lists: List[List[Dict[str, Any]]],
) -> Tuple[Dict[str, Optional[str]], Dict[str, Optional[str]]]:
    """複数レース分の se_list から騎手・調教師名をキャッシュ併用で一括取得する。

    キャッシュにあるコードはDBアクセスせず、キャッシュにないコードのみDBから取得。
    取得した名前はキャッシュに追加される。

    Returns:
        (jockey_cd -> jockey_name, trainer_cd -> trainer_name) の2つの辞書。
    """
    jockey_cds_needed: set[str] = set()
    trainer_cds_needed: set[str] = set()
    for se_list in se_lists:
        for se in se_list:
            jc = se.get("jockey_cd")
            if jc and jc not in _jockey_name_cache:
                jockey_cds_needed.add(jc)
            tc = se.get("trainer_cd")
            if tc and tc not in _trainer_name_cache:
                trainer_cds_needed.add(tc)
    # キャッシュにないコードのみDBから取得
    if jockey_cds_needed:
        cds_list = list(jockey_cds_needed)
        rows = conn.execute(
            text(
                "SELECT jockey_cd, jockey_name FROM jockeys WHERE jockey_cd = ANY(:cds)"
            ),
            {"cds": cds_list},
        ).fetchall()
        for row in rows:
            _jockey_name_cache[row[0]] = row[1]
        # DBに存在しないコードはNoneでキャッシュ
        for cd in cds_list:
            if cd not in _jockey_name_cache:
                _jockey_name_cache[cd] = None
    if trainer_cds_needed:
        cds_list = list(trainer_cds_needed)
        rows = conn.execute(
            text(
                "SELECT trainer_cd, trainer_name FROM trainers WHERE trainer_cd = ANY(:cds)"
            ),
            {"cds": cds_list},
        ).fetchall()
        for row in rows:
            _trainer_name_cache[row[0]] = row[1]
        # DBに存在しないコードはNoneでキャッシュ
        for cd in cds_list:
            if cd not in _trainer_name_cache:
                _trainer_name_cache[cd] = None
    return _jockey_name_cache.copy(), _trainer_name_cache.copy()


def sync_race_entries_redundant(conn: Conn, race_id: str) -> None:
    """races の track_cd, distance, track_condition_cd を当該 race_entries に冗長同期する。"""
    conn.execute(
        text("""
            UPDATE race_entries e SET
                track_cd = r.track_cd,
                distance = r.distance,
                track_condition_cd = r.track_condition_cd
            FROM races r
            WHERE r.race_id = e.race_id AND e.race_id = :race_id
        """),
        {"race_id": race_id},
    )


def sync_race_entries_redundant_batch(conn: Conn, race_ids: List[str]) -> None:
    """複数レースの race_entries を一括で冗長同期する（バッチ最適化）。"""
    if not race_ids:
        return
    conn.execute(
        text("""
            UPDATE race_entries e SET
                track_cd = r.track_cd,
                distance = r.distance,
                track_condition_cd = r.track_condition_cd
            FROM races r
            WHERE r.race_id = e.race_id AND e.race_id = ANY(:race_ids)
        """),
        {"race_ids": race_ids},
    )


def sync_race_entries_redundant_by_prefix(conn: Conn, race_id_prefix: str) -> int:
    """race_id プレフィックスに一致する race_entries の冗長フィールドを races から再同期する.

    スケジュール更新（YS）など、races テーブルが race_entries 投入後に変更される
    経路で使用する。

    Args:
        conn: SQLAlchemy 接続（トランザクション内）
        race_id_prefix: race_id のプレフィックス（YYYYKKJJRR 10文字）

    Returns:
        更新された行数
    """
    if not race_id_prefix:
        return 0
    r = conn.execute(
        text("""
            UPDATE race_entries e SET
                track_cd = r.track_cd,
                distance = r.distance,
                track_condition_cd = r.track_condition_cd
            FROM races r
            WHERE r.race_id = e.race_id AND e.race_id LIKE :prefix_pattern
        """),
        {"prefix_pattern": race_id_prefix + "%"},
    )
    return r.rowcount


def _fetch_jockey_trainer_names_batch(
    conn: Conn,
    se_list: List[Dict[str, Any]],
) -> Tuple[Dict[str, Optional[str]], Dict[str, Optional[str]]]:
    """
    se_list から jockey_cd / trainer_cd を集め、jockeys / trainers から名前を一括取得する.

    Returns:
        (jockey_cd -> jockey_name, trainer_cd -> trainer_name) の2つの辞書。
        存在しないコードは含まれない（呼び出し側で .get(cd) で None 扱いになる）。
    """
    jockey_cds = list({se.get("jockey_cd") for se in se_list if se.get("jockey_cd")})
    trainer_cds = list({se.get("trainer_cd") for se in se_list if se.get("trainer_cd")})
    jockey_map: Dict[str, Optional[str]] = {}
    trainer_map: Dict[str, Optional[str]] = {}
    if jockey_cds:
        rows = conn.execute(
            text(
                "SELECT jockey_cd, jockey_name FROM jockeys WHERE jockey_cd = ANY(:cds)"
            ),
            {"cds": jockey_cds},
        ).fetchall()
        jockey_map = {row[0]: row[1] for row in rows}
    if trainer_cds:
        rows = conn.execute(
            text(
                "SELECT trainer_cd, trainer_name FROM trainers WHERE trainer_cd = ANY(:cds)"
            ),
            {"cds": trainer_cds},
        ).fetchall()
        trainer_map = {row[0]: row[1] for row in rows}
    return jockey_map, trainer_map


def _post_time_to_sec(post_time: Optional[str]) -> Optional[float]:
    """走破タイム post_time（9分99秒9形式・4桁）を秒単位に変換する。不正・未走時は None。"""
    if not post_time or len(post_time) != 4 or not post_time.isdigit():
        return None
    # JV-Data は未走レース（将来日）の post_time を "0000" で送信する。
    # 走破タイム 0 秒は物理的にあり得ないため None とする。
    if post_time == "0000":
        return None
    try:
        minutes = int(post_time[0])
        seconds = int(post_time[1:3])
        tenths = int(post_time[3])
        return round(minutes * 60 + seconds + tenths * 0.1, 1)
    except (ValueError, IndexError):
        return None


# 着差コード（JV 2102・3桁）→ 馬身（DECIMAL）。code_masters.sql と 50-ml-features に基づく。未設定（___）はマッピングに含めず None。
_POST_MARGIN_CD_TO_LENGTH: Dict[str, float] = {
    "_14": 0.25,
    "_12": 0.50,
    "_34": 0.75,
    "1__": 1.00,
    "112": 1.50,
    "114": 1.25,
    "134": 1.75,
    "2__": 2.00,
    "212": 2.50,
    "214": 2.25,
    "3__": 3.00,
    "312": 3.50,
    "4__": 4.00,
    "5__": 5.00,
    "6__": 6.00,
    "7__": 7.00,
    "734": 7.75,
    "8__": 8.00,
    "9__": 9.00,
    "Z__": 10.00,
    "A__": 0.10,  # アタマ
    "D__": 0.00,  # 同着
    "H__": 0.05,  # ハナ
    "K__": 0.25,  # クビ
    "T__": 20.00,  # 大差
}


def _post_margin_cd_to_length(post_margin_cd: Optional[str]) -> Optional[float]:
    """着差コード post_margin_cd（JV 2102・3桁）を馬身（DECIMAL）に変換する。不正時は None。"""
    if not post_margin_cd:
        return None
    key = post_margin_cd.replace(" ", "_").strip().ljust(3, "_")[:3]
    # 1/2・3/4・1/4 は仕様上 " 12" " 34" " 14"（先頭スペース）。パーサーで strip され "12" "34" "14" になると
    # key が "12_" "34_" "14_" となり辞書の "_12" "_34" "_14" と一致しないため正規化する。
    if key in ("12_", "34_", "14_"):
        key = "_" + key[:2]
    return _POST_MARGIN_CD_TO_LENGTH.get(key)


def _build_race_entry_params(
    se: Dict[str, Any],
    race_id: str,
    race_date: str,
    course_cd: str,
    jockey_name: Optional[str],
    trainer_name: Optional[str],
) -> Optional[Dict[str, Any]]:
    """
    SE パース結果と騎手・調教師名から race_entries 用の params 辞書を組み立てる.

    Returns:
        params 辞書。horse_cd が無い場合は None。
    """
    horse_cd = se.get("horse_cd")
    if not horse_cd:
        return None
    raw_horse_number = se.get("horse_number")
    try:
        hn = int(raw_horse_number) if raw_horse_number is not None else 0
    except (TypeError, ValueError):
        hn = 0
    is_tentative = hn < 1 or hn > 18
    horse_number_for_db: Optional[int] = None if is_tentative else hn
    jockey_cd = se.get("jockey_cd")
    trainer_cd = se.get("trainer_cd")
    impost_weight = se.get("impost_weight")
    if impost_weight is not None and isinstance(impost_weight, str):
        try:
            impost_weight = float(impost_weight)
        except ValueError:
            impost_weight = None
    if impost_weight is not None:
        if impost_weight >= 1000:
            impost_weight = round(impost_weight / 100.0, 1)
        elif impost_weight >= 100:
            impost_weight = round(impost_weight / 10.0, 1)
        if impost_weight < 40.0 or impost_weight > 80.0:
            impost_weight = max(40.0, min(80.0, impost_weight))
    odds = loaders_common.odds_from_jv_data(se.get("odds"))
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
    body_weight = se.get("body_weight")
    # DB制約 chk_body_weight: NULL または 300〜700。JV-Data の未発表(0等)は NULL に正規化する
    if body_weight is not None and (
        not isinstance(body_weight, int) or body_weight < 300 or body_weight > 700
    ):
        body_weight = None
    weight_diff_sign = se.get("weight_diff_sign")
    weight_diff = se.get("weight_diff")
    post_winner_info = se.get("post_winner_info")
    post_winner_info_json = (
        json.dumps(post_winner_info) if post_winner_info is not None else None
    )
    post_winner_horse_cd = se.get("post_winner_horse_cd")
    post_time_diff_sec = se.get("post_time_diff_sec")
    post_record_update_type = se.get("post_record_update_type")
    post_dm_type = se.get("post_dm_type")
    post_dm_time = se.get("post_dm_time")
    post_dm_rank = se.get("post_dm_rank")
    post_dm_error_plus = se.get("post_dm_error_plus")
    post_dm_error_minus = se.get("post_dm_error_minus")
    running_style_type = se.get("running_style_type")
    data_division = se.get("data_division")
    params = {
        "race_id": race_id,
        "horse_cd": horse_cd,
        "race_date": race_date,
        "course_cd": course_cd,
        "data_division": data_division,
        "bracket_number": bracket_number,
        "horse_number": horse_number_for_db,
        "horse_name": se.get("horse_name"),
        "horse_sex_cd": se.get("horse_sex_cd"),
        "horse_age": se.get("horse_age"),
        "breed_cd": se.get("breed_cd"),
        "coat_color_cd": se.get("coat_color_cd"),
        "horse_symbol_cd": se.get("horse_symbol_cd"),
        "region_cd": se.get("region_cd"),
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
        "body_weight": body_weight,
        "weight_diff_sign": weight_diff_sign,
        "weight_diff": weight_diff,
        "odds": odds,
        "popularity": se.get("popularity") or None,
        "exception_cd": se.get("exception_cd") or "0",
        "is_cancelled": (se.get("exception_cd") or "0") in ("1", "2", "3"),
        "post_finish_order": se.get("post_finish_order"),
        "post_final_position": post_final_position,
        "post_is_dead_heat": post_is_dead_heat,
        "post_dead_heat_type": se.get("post_dead_heat_type"),
        "post_dead_heat_count": se.get("post_dead_heat_count"),
        "post_time": se.get("post_time"),
        "post_time_sec": _post_time_to_sec(se.get("post_time")),
        "post_margin_cd": se.get("post_margin_cd"),
        "post_margin_plus_cd": se.get("post_margin_plus_cd"),
        "post_margin_plus_plus_cd": se.get("post_margin_plus_plus_cd"),
        "post_margin_length": _post_margin_cd_to_length(se.get("post_margin_cd")),
        "post_position_1c": se.get("post_position_1c"),
        "post_position_2c": se.get("post_position_2c"),
        "post_position_3c": se.get("post_position_3c"),
        "post_position_4c": se.get("post_position_4c"),
        "post_prize_money": post_prize,
        "post_prize_money_additional": post_prize_add,
        "post_last_3f_time": post_last_3f,
        "post_last_4f_time": post_last_4f,
        "post_winner_info": post_winner_info_json,
        "post_winner_horse_cd": post_winner_horse_cd,
        "post_time_diff_sec": post_time_diff_sec,
        "post_record_update_type": post_record_update_type,
        "post_dm_type": post_dm_type,
        "post_dm_time": post_dm_time,
        "post_dm_rank": post_dm_rank,
        "post_dm_error_plus": post_dm_error_plus,
        "post_dm_error_minus": post_dm_error_minus,
        "running_style_type": running_style_type,
        "jv_created_date": se.get("jv_created_date"),
    }
    return params


def upsert_race_entry(
    conn: Conn,
    race_id: str,
    race_date: str,
    course_cd: str,
    se: Dict[str, Any],
    *,
    jockey_name_map: Optional[Dict[str, Optional[str]]] = None,
    trainer_name_map: Optional[Dict[str, Optional[str]]] = None,
) -> None:
    """race_entries に UPSERT。馬番未定（0）は仮登録（horse_number=NULL）し、確定後に上書きする。"""
    jockey_name: Optional[str] = None
    trainer_name: Optional[str] = None
    jockey_cd_se = se.get("jockey_cd")
    if jockey_name_map is not None:
        jockey_name = (
            jockey_name_map.get(jockey_cd_se) if isinstance(jockey_cd_se, str) else None
        )
    else:
        jockey_cd = se.get("jockey_cd")
        if jockey_cd:
            row = conn.execute(
                text("SELECT jockey_name FROM jockeys WHERE jockey_cd = :cd"),
                {"cd": jockey_cd},
            ).fetchone()
            if row:
                jockey_name = row[0]
    trainer_cd_se = se.get("trainer_cd")
    if trainer_name_map is not None:
        trainer_name = (
            trainer_name_map.get(trainer_cd_se)
            if isinstance(trainer_cd_se, str)
            else None
        )
    else:
        trainer_cd = se.get("trainer_cd")
        if trainer_cd:
            row = conn.execute(
                text("SELECT trainer_name FROM trainers WHERE trainer_cd = :cd"),
                {"cd": trainer_cd},
            ).fetchone()
            if row:
                trainer_name = row[0]
    params = _build_race_entry_params(
        se, race_id, race_date, course_cd, jockey_name, trainer_name
    )
    if not params:
        logger.warning("race_entry: horse_cd が不足")
        return
    is_tentative = params["horse_number"] is None
    if is_tentative:
        result = conn.execute(
            text("""
                UPDATE race_entries SET
                    data_division = :data_division,
                    bracket_number = :bracket_number,
                    horse_name = :horse_name,
                    horse_sex_cd = :horse_sex_cd,
                    horse_age = :horse_age,
                    breed_cd = :breed_cd,
                    coat_color_cd = :coat_color_cd,
                    horse_symbol_cd = :horse_symbol_cd,
                    region_cd = :region_cd,
                    jockey_cd = :jockey_cd,
                    jockey_name = :jockey_name,
                    jockey_short_name = :jockey_short_name,
                    apprentice_cd = :apprentice_cd,
                    apprentice_cd_before = COALESCE(:apprentice_cd_before, race_entries.apprentice_cd_before),
                    jockey_cd_before = COALESCE(:jockey_cd_before, race_entries.jockey_cd_before),
                    jockey_name_before = COALESCE(:jockey_name_before, race_entries.jockey_name_before),
                    trainer_cd = :trainer_cd,
                    trainer_name = :trainer_name,
                    trainer_short_name = :trainer_short_name,
                    owner_cd = :owner_cd,
                    owner_name = :owner_name,
                    clothing_info = :clothing_info,
                    blinker = :blinker,
                    impost_weight = :impost_weight,
                    impost_weight_before = :impost_weight_before,
                    body_weight = COALESCE(:body_weight, race_entries.body_weight),
                    weight_diff_sign = COALESCE(:weight_diff_sign, race_entries.weight_diff_sign),
                    weight_diff = COALESCE(:weight_diff, race_entries.weight_diff),
                    odds = COALESCE(:odds, race_entries.odds),
                    popularity = :popularity,
                    exception_cd = CASE WHEN :exception_cd IN ('1', '2', '3') THEN :exception_cd ELSE race_entries.exception_cd END,
                    is_cancelled = CASE WHEN :exception_cd IN ('1', '2', '3') THEN :is_cancelled ELSE race_entries.is_cancelled END,
                    post_finish_order = :post_finish_order,
                    post_final_position = :post_final_position,
                    post_is_dead_heat = :post_is_dead_heat,
                    post_dead_heat_type = :post_dead_heat_type,
                    post_dead_heat_count = :post_dead_heat_count,
                    post_time = :post_time,
                    post_time_sec = :post_time_sec,
                    post_margin_cd = :post_margin_cd,
                    post_margin_plus_cd = :post_margin_plus_cd,
                    post_margin_plus_plus_cd = :post_margin_plus_plus_cd,
                    post_margin_length = :post_margin_length,
                    post_position_1c = :post_position_1c,
                    post_position_2c = :post_position_2c,
                    post_position_3c = :post_position_3c,
                    post_position_4c = :post_position_4c,
                    post_prize_money = :post_prize_money,
                    post_prize_money_additional = :post_prize_money_additional,
                    post_last_3f_time = :post_last_3f_time,
                    post_last_4f_time = :post_last_4f_time,
                    post_winner_info = CAST(:post_winner_info AS jsonb),
                    post_winner_horse_cd = :post_winner_horse_cd,
                    post_time_diff_sec = :post_time_diff_sec,
                    post_record_update_type = :post_record_update_type,
                    post_dm_type = :post_dm_type,
                    post_dm_time = :post_dm_time,
                    post_dm_rank = :post_dm_rank,
                    post_dm_error_plus = :post_dm_error_plus,
                    post_dm_error_minus = :post_dm_error_minus,
                    running_style_type = :running_style_type,
                    jv_created_date = :jv_created_date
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
                    race_id, horse_cd, race_date, course_cd, data_division, bracket_number, horse_number,
                    horse_name, horse_sex_cd, horse_age, breed_cd, coat_color_cd, horse_symbol_cd, region_cd,
                    jockey_cd, jockey_name, jockey_short_name,
                    apprentice_cd, apprentice_cd_before, jockey_cd_before, jockey_name_before,
                    trainer_cd, trainer_name, trainer_short_name, owner_cd, owner_name,
                    clothing_info, blinker, impost_weight, impost_weight_before,
                    body_weight, weight_diff_sign, weight_diff,
                    odds, popularity, exception_cd, is_cancelled,
                    post_finish_order, post_final_position, post_is_dead_heat, post_dead_heat_type, post_dead_heat_count,
                    post_time, post_time_sec, post_margin_cd, post_margin_plus_cd, post_margin_plus_plus_cd, post_margin_length,
                    post_position_1c, post_position_2c, post_position_3c, post_position_4c,
                    post_prize_money, post_prize_money_additional, post_last_3f_time, post_last_4f_time,
                    post_winner_info, post_winner_horse_cd, post_time_diff_sec, post_record_update_type,
                    post_dm_type, post_dm_time, post_dm_rank, post_dm_error_plus, post_dm_error_minus, running_style_type,
                    jv_created_date
                ) VALUES (
                    :race_id, :horse_cd, :race_date, :course_cd, :data_division, :bracket_number, NULL,
                    :horse_name, :horse_sex_cd, :horse_age, :breed_cd, :coat_color_cd, :horse_symbol_cd, :region_cd,
                    :jockey_cd, :jockey_name, :jockey_short_name,
                    :apprentice_cd, :apprentice_cd_before, :jockey_cd_before, :jockey_name_before,
                    :trainer_cd, :trainer_name, :trainer_short_name, :owner_cd, :owner_name,
                    :clothing_info, :blinker, :impost_weight, :impost_weight_before,
                    :body_weight, :weight_diff_sign, :weight_diff,
                    :odds, :popularity, :exception_cd, :is_cancelled,
                    :post_finish_order, :post_final_position, :post_is_dead_heat, :post_dead_heat_type, :post_dead_heat_count,
                    :post_time, :post_time_sec, :post_margin_cd, :post_margin_plus_cd, :post_margin_plus_plus_cd, :post_margin_length,
                    :post_position_1c, :post_position_2c, :post_position_3c, :post_position_4c,
                    :post_prize_money, :post_prize_money_additional, :post_last_3f_time, :post_last_4f_time,
                    CAST(:post_winner_info AS jsonb), :post_winner_horse_cd, :post_time_diff_sec, :post_record_update_type,
                    :post_dm_type, :post_dm_time, :post_dm_rank, :post_dm_error_plus, :post_dm_error_minus, :running_style_type,
                    :jv_created_date
                )
            """),
            params,
        )
    else:
        result = conn.execute(
            text("""
                UPDATE race_entries SET
                    data_division = :data_division,
                    bracket_number = :bracket_number,
                    horse_number = :horse_number,
                    horse_name = :horse_name,
                    horse_sex_cd = :horse_sex_cd,
                    horse_age = :horse_age,
                    breed_cd = :breed_cd,
                    coat_color_cd = :coat_color_cd,
                    horse_symbol_cd = :horse_symbol_cd,
                    region_cd = :region_cd,
                    jockey_cd = :jockey_cd,
                    jockey_name = :jockey_name,
                    jockey_short_name = :jockey_short_name,
                    apprentice_cd = :apprentice_cd,
                    apprentice_cd_before = COALESCE(:apprentice_cd_before, race_entries.apprentice_cd_before),
                    jockey_cd_before = COALESCE(:jockey_cd_before, race_entries.jockey_cd_before),
                    jockey_name_before = COALESCE(:jockey_name_before, race_entries.jockey_name_before),
                    trainer_cd = :trainer_cd,
                    trainer_name = :trainer_name,
                    trainer_short_name = :trainer_short_name,
                    owner_cd = :owner_cd,
                    owner_name = :owner_name,
                    clothing_info = :clothing_info,
                    blinker = :blinker,
                    impost_weight = :impost_weight,
                    impost_weight_before = :impost_weight_before,
                    body_weight = COALESCE(:body_weight, race_entries.body_weight),
                    weight_diff_sign = COALESCE(:weight_diff_sign, race_entries.weight_diff_sign),
                    weight_diff = COALESCE(:weight_diff, race_entries.weight_diff),
                    odds = COALESCE(:odds, race_entries.odds),
                    popularity = :popularity,
                    exception_cd = CASE WHEN :exception_cd IN ('1', '2', '3') THEN :exception_cd ELSE race_entries.exception_cd END,
                    is_cancelled = CASE WHEN :exception_cd IN ('1', '2', '3') THEN :is_cancelled ELSE race_entries.is_cancelled END,
                    post_finish_order = :post_finish_order,
                    post_final_position = :post_final_position,
                    post_is_dead_heat = :post_is_dead_heat,
                    post_dead_heat_type = :post_dead_heat_type,
                    post_dead_heat_count = :post_dead_heat_count,
                    post_time = :post_time,
                    post_time_sec = :post_time_sec,
                    post_margin_cd = :post_margin_cd,
                    post_margin_plus_cd = :post_margin_plus_cd,
                    post_margin_plus_plus_cd = :post_margin_plus_plus_cd,
                    post_margin_length = :post_margin_length,
                    post_position_1c = :post_position_1c,
                    post_position_2c = :post_position_2c,
                    post_position_3c = :post_position_3c,
                    post_position_4c = :post_position_4c,
                    post_prize_money = :post_prize_money,
                    post_prize_money_additional = :post_prize_money_additional,
                    post_last_3f_time = :post_last_3f_time,
                    post_last_4f_time = :post_last_4f_time,
                    post_winner_info = CAST(:post_winner_info AS jsonb),
                    post_winner_horse_cd = :post_winner_horse_cd,
                    post_time_diff_sec = :post_time_diff_sec,
                    post_record_update_type = :post_record_update_type,
                    post_dm_type = :post_dm_type,
                    post_dm_time = :post_dm_time,
                    post_dm_rank = :post_dm_rank,
                    post_dm_error_plus = :post_dm_error_plus,
                    post_dm_error_minus = :post_dm_error_minus,
                    running_style_type = :running_style_type,
                    jv_created_date = :jv_created_date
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
                    race_id, horse_cd, race_date, course_cd, data_division, bracket_number, horse_number,
                    horse_name, horse_sex_cd, horse_age, breed_cd, coat_color_cd, horse_symbol_cd, region_cd,
                    jockey_cd, jockey_name, jockey_short_name,
                    apprentice_cd, apprentice_cd_before, jockey_cd_before, jockey_name_before,
                    trainer_cd, trainer_name, trainer_short_name, owner_cd, owner_name,
                    clothing_info, blinker, impost_weight, impost_weight_before,
                    body_weight, weight_diff_sign, weight_diff,
                    odds, popularity, exception_cd, is_cancelled,
                    post_finish_order, post_final_position, post_is_dead_heat, post_dead_heat_type, post_dead_heat_count,
                    post_time, post_time_sec, post_margin_cd, post_margin_plus_cd, post_margin_plus_plus_cd, post_margin_length,
                    post_position_1c, post_position_2c, post_position_3c, post_position_4c,
                    post_prize_money, post_prize_money_additional, post_last_3f_time, post_last_4f_time,
                    post_winner_info, post_winner_horse_cd, post_time_diff_sec, post_record_update_type,
                    post_dm_type, post_dm_time, post_dm_rank, post_dm_error_plus, post_dm_error_minus, running_style_type,
                    jv_created_date
                ) VALUES (
                    :race_id, :horse_cd, :race_date, :course_cd, :data_division, :bracket_number, :horse_number,
                    :horse_name, :horse_sex_cd, :horse_age, :breed_cd, :coat_color_cd, :horse_symbol_cd, :region_cd,
                    :jockey_cd, :jockey_name, :jockey_short_name,
                    :apprentice_cd, :apprentice_cd_before, :jockey_cd_before, :jockey_name_before,
                    :trainer_cd, :trainer_name, :trainer_short_name, :owner_cd, :owner_name,
                    :clothing_info, :blinker, :impost_weight, :impost_weight_before,
                    :body_weight, :weight_diff_sign, :weight_diff,
                    :odds, :popularity, :exception_cd, :is_cancelled,
                    :post_finish_order, :post_final_position, :post_is_dead_heat, :post_dead_heat_type, :post_dead_heat_count,
                    :post_time, :post_time_sec, :post_margin_cd, :post_margin_plus_cd, :post_margin_plus_plus_cd, :post_margin_length,
                    :post_position_1c, :post_position_2c, :post_position_3c, :post_position_4c,
                    :post_prize_money, :post_prize_money_additional, :post_last_3f_time, :post_last_4f_time,
                    CAST(:post_winner_info AS jsonb), :post_winner_horse_cd, :post_time_diff_sec, :post_record_update_type,
                    :post_dm_type, :post_dm_time, :post_dm_rank, :post_dm_error_plus, :post_dm_error_minus, :running_style_type,
                    :jv_created_date
                )
                ON CONFLICT (race_id, horse_number, race_date) DO UPDATE SET
                    data_division = EXCLUDED.data_division,
                    horse_name = EXCLUDED.horse_name,
                    horse_sex_cd = EXCLUDED.horse_sex_cd,
                    horse_age = EXCLUDED.horse_age,
                    breed_cd = EXCLUDED.breed_cd,
                    coat_color_cd = EXCLUDED.coat_color_cd,
                    horse_symbol_cd = EXCLUDED.horse_symbol_cd,
                    region_cd = EXCLUDED.region_cd,
                    jockey_cd = EXCLUDED.jockey_cd,
                    jockey_name = EXCLUDED.jockey_name,
                    jockey_short_name = EXCLUDED.jockey_short_name,
                    apprentice_cd = EXCLUDED.apprentice_cd,
                    apprentice_cd_before = COALESCE(EXCLUDED.apprentice_cd_before, race_entries.apprentice_cd_before),
                    jockey_cd_before = COALESCE(EXCLUDED.jockey_cd_before, race_entries.jockey_cd_before),
                    jockey_name_before = COALESCE(EXCLUDED.jockey_name_before, race_entries.jockey_name_before),
                    trainer_cd = EXCLUDED.trainer_cd,
                    trainer_name = EXCLUDED.trainer_name,
                    trainer_short_name = EXCLUDED.trainer_short_name,
                    owner_cd = EXCLUDED.owner_cd,
                    owner_name = EXCLUDED.owner_name,
                    clothing_info = EXCLUDED.clothing_info,
                    blinker = EXCLUDED.blinker,
                    impost_weight = EXCLUDED.impost_weight,
                    impost_weight_before = EXCLUDED.impost_weight_before,
                    body_weight = COALESCE(EXCLUDED.body_weight, race_entries.body_weight),
                    weight_diff_sign = COALESCE(EXCLUDED.weight_diff_sign, race_entries.weight_diff_sign),
                    weight_diff = COALESCE(EXCLUDED.weight_diff, race_entries.weight_diff),
                    odds = COALESCE(EXCLUDED.odds, race_entries.odds),
                    popularity = EXCLUDED.popularity,
                    exception_cd = CASE WHEN EXCLUDED.exception_cd IN ('1', '2', '3') THEN EXCLUDED.exception_cd ELSE race_entries.exception_cd END,
                    is_cancelled = CASE WHEN EXCLUDED.exception_cd IN ('1', '2', '3') THEN EXCLUDED.is_cancelled ELSE race_entries.is_cancelled END,
                    post_finish_order = EXCLUDED.post_finish_order,
                    post_final_position = EXCLUDED.post_final_position,
                    post_is_dead_heat = EXCLUDED.post_is_dead_heat,
                    post_dead_heat_type = EXCLUDED.post_dead_heat_type,
                    post_dead_heat_count = EXCLUDED.post_dead_heat_count,
                    post_time = EXCLUDED.post_time,
                    post_time_sec = EXCLUDED.post_time_sec,
                    post_margin_cd = EXCLUDED.post_margin_cd,
                    post_margin_plus_cd = EXCLUDED.post_margin_plus_cd,
                    post_margin_plus_plus_cd = EXCLUDED.post_margin_plus_plus_cd,
                    post_margin_length = EXCLUDED.post_margin_length,
                    post_position_1c = EXCLUDED.post_position_1c,
                    post_position_2c = EXCLUDED.post_position_2c,
                    post_position_3c = EXCLUDED.post_position_3c,
                    post_position_4c = EXCLUDED.post_position_4c,
                    post_prize_money = EXCLUDED.post_prize_money,
                    post_prize_money_additional = EXCLUDED.post_prize_money_additional,
                    post_last_3f_time = EXCLUDED.post_last_3f_time,
                    post_last_4f_time = EXCLUDED.post_last_4f_time,
                    post_winner_info = EXCLUDED.post_winner_info,
                    post_winner_horse_cd = EXCLUDED.post_winner_horse_cd,
                    post_time_diff_sec = EXCLUDED.post_time_diff_sec,
                    post_record_update_type = EXCLUDED.post_record_update_type,
                    post_dm_type = EXCLUDED.post_dm_type,
                    post_dm_time = EXCLUDED.post_dm_time,
                    post_dm_rank = EXCLUDED.post_dm_rank,
                    post_dm_error_plus = EXCLUDED.post_dm_error_plus,
                    post_dm_error_minus = EXCLUDED.post_dm_error_minus,
                    running_style_type = EXCLUDED.running_style_type
            """),
            params,
        )


# race_entries 一括 INSERT/UPDATE で unnest に渡すカラム順（params のキーと一致）
_RACE_ENTRY_BULK_COLUMNS = (
    "race_id",
    "horse_cd",
    "race_date",
    "course_cd",
    "data_division",
    "bracket_number",
    "horse_number",
    "horse_name",
    "horse_sex_cd",
    "horse_age",
    "breed_cd",
    "coat_color_cd",
    "horse_symbol_cd",
    "region_cd",
    "jockey_cd",
    "jockey_name",
    "jockey_short_name",
    "apprentice_cd",
    "apprentice_cd_before",
    "jockey_cd_before",
    "jockey_name_before",
    "trainer_cd",
    "trainer_name",
    "trainer_short_name",
    "owner_cd",
    "owner_name",
    "clothing_info",
    "blinker",
    "impost_weight",
    "impost_weight_before",
    "body_weight",
    "weight_diff_sign",
    "weight_diff",
    "odds",
    "popularity",
    "exception_cd",
    "is_cancelled",
    "post_finish_order",
    "post_final_position",
    "post_is_dead_heat",
    "post_dead_heat_type",
    "post_dead_heat_count",
    "post_time",
    "post_time_sec",
    "post_margin_cd",
    "post_margin_plus_cd",
    "post_margin_plus_plus_cd",
    "post_margin_length",
    "post_position_1c",
    "post_position_2c",
    "post_position_3c",
    "post_position_4c",
    "post_prize_money",
    "post_prize_money_additional",
    "post_last_3f_time",
    "post_last_4f_time",
    "post_winner_info",
    "post_winner_horse_cd",
    "post_time_diff_sec",
    "post_record_update_type",
    "post_dm_type",
    "post_dm_time",
    "post_dm_rank",
    "post_dm_error_plus",
    "post_dm_error_minus",
    "running_style_type",
    "jv_created_date",
)


def _params_to_arrays(
    params_list: List[Dict[str, Any]],
) -> Dict[str, List[Optional[str]]]:
    """params_list を unnest 用のカラム別リストに変換する。値は text[] 用に str 化（None はそのまま）。"""

    def _to_str(v: Any) -> Optional[str]:
        if v is None:
            return None
        if isinstance(v, bool):
            return "t" if v else "f"
        return str(v)

    if not params_list:
        return {col: [] for col in _RACE_ENTRY_BULK_COLUMNS}
    return {
        col: [_to_str(p.get(col)) for p in params_list]
        for col in _RACE_ENTRY_BULK_COLUMNS
    }


def upsert_race_entries_batch(
    conn: Conn,
    race_id: str,
    race_date: str,
    course_cd: str,
    se_list: List[Dict[str, Any]],
    *,
    jockey_name_map: Dict[str, Optional[str]],
    trainer_name_map: Dict[str, Optional[str]],
) -> None:
    """
    1 レース分の se_list について race_entries を一括 UPSERT する。

    非 tentative（馬番確定）の既存 tentative 行を 1 回の UPDATE で一括更新したあと、
    全件を 1 回の INSERT ... ON CONFLICT DO UPDATE で投入する。
    """
    params_list: List[Dict[str, Any]] = []
    for se in se_list:
        jc = se.get("jockey_cd")
        tc = se.get("trainer_cd")
        jockey_name = jockey_name_map.get(jc) if isinstance(jc, str) else None
        trainer_name = trainer_name_map.get(tc) if isinstance(tc, str) else None
        params = _build_race_entry_params(
            se, race_id, race_date, course_cd, jockey_name, trainer_name
        )
        if params is not None:
            params_list.append(params)
    if not params_list:
        return
    non_tentative = [p for p in params_list if p.get("horse_number") is not None]
    if non_tentative:
        nt_arrays = _params_to_arrays(non_tentative)
        unnest_args = ", ".join(
            f"CAST(:{col} AS text[])" for col in _RACE_ENTRY_BULK_COLUMNS
        )
        unnest_cols = ", ".join(_RACE_ENTRY_BULK_COLUMNS)
        set_parts = []
        # realtime 速報データとの競合を防ぐ COALESCE 保護カラム
        _coalesce_int = {"body_weight", "weight_diff", "popularity"}
        _coalesce_num = {"odds"}
        _coalesce_str = {
            "weight_diff_sign",
            "jockey_cd_before",
            "jockey_name_before",
            "apprentice_cd_before",
        }
        for col in _RACE_ENTRY_BULK_COLUMNS:
            if col == "race_id" or col == "horse_cd" or col == "race_date":
                continue
            if col in _coalesce_int:
                set_parts.append(
                    f"{col} = COALESCE(NULLIF(TRIM(t.{col}), '')::integer, e.{col})"
                )
            elif col in _coalesce_num:
                set_parts.append(
                    f"{col} = COALESCE(NULLIF(TRIM(t.{col}), '')::numeric, e.{col})"
                )
            elif col in _coalesce_str:
                set_parts.append(
                    f"{col} = COALESCE(NULLIF(TRIM(t.{col}), ''), e.{col})"
                )
            elif col == "exception_cd":
                set_parts.append(
                    f"{col} = CASE WHEN NULLIF(TRIM(t.{col}), '') IN ('1', '2', '3')"
                    f" THEN NULLIF(TRIM(t.{col}), '') ELSE e.{col} END"
                )
            elif col == "is_cancelled":
                set_parts.append(
                    f"{col} = CASE WHEN NULLIF(TRIM(t.exception_cd), '')"
                    f" IN ('1', '2', '3') THEN"
                    f" (NULLIF(TRIM(t.{col}), '') = 't'"
                    f" OR NULLIF(TRIM(t.{col}), '') = 'true')"
                    f" ELSE e.{col} END"
                )
            elif col in (
                "bracket_number",
                "horse_number",
                "horse_age",
                "popularity",
                "post_finish_order",
                "post_final_position",
                "post_dead_heat_count",
                "post_position_1c",
                "post_position_2c",
                "post_position_3c",
                "post_position_4c",
                "post_prize_money",
                "post_prize_money_additional",
                "post_dm_rank",
            ):
                set_parts.append(f"{col} = NULLIF(TRIM(t.{col}), '')::integer")
            elif col in (
                "impost_weight",
                "impost_weight_before",
                "post_last_3f_time",
                "post_last_4f_time",
                "post_time_sec",
                "post_margin_length",
                "post_time_diff_sec",
            ):
                set_parts.append(f"{col} = NULLIF(TRIM(t.{col}), '')::numeric")
            elif col == "post_is_dead_heat":
                set_parts.append(
                    f"{col} = (NULLIF(TRIM(t.{col}), '') = 't' OR NULLIF(TRIM(t.{col}), '') = 'true')"
                )
            elif col == "post_winner_info":
                set_parts.append(
                    f"{col} = CASE WHEN NULLIF(TRIM(t.{col}), '') IS NOT NULL AND NULLIF(TRIM(t.{col}), '') != '' THEN CAST(NULLIF(TRIM(t.{col}), '') AS jsonb) ELSE NULL END"
                )
            elif col == "jv_created_date":
                set_parts.append(f"{col} = NULLIF(TRIM(t.{col}), '')::date")
            else:
                set_parts.append(f"{col} = NULLIF(TRIM(t.{col}), '')")
        set_clause = ", ".join(set_parts)
        conn.execute(
            text(
                f"""
                UPDATE race_entries e SET
                    {set_clause}
                FROM (
                    SELECT * FROM unnest({unnest_args})
                    AS t({unnest_cols})
                ) t
                WHERE e.race_id = t.race_id AND e.horse_cd = t.horse_cd AND e.race_date = t.race_date::date
                  AND e.horse_number IS NULL
                  AND NOT EXISTS (
                    SELECT 1 FROM race_entries o
                    WHERE o.race_id = t.race_id
                      AND o.race_date = t.race_date::date
                      AND o.horse_number IS NOT NULL
                      AND o.horse_number = NULLIF(TRIM(t.horse_number), '')::integer
                      AND (o.id, o.race_date) IS DISTINCT FROM (e.id, e.race_date)
                  )
                """
            ),
            nt_arrays,
        )
    # horse_number の有無で分離:
    # - 確定済み (horse_number IS NOT NULL): ON CONFLICT (race_id, horse_number, race_date) で upsert
    # - 暫定/海外 (horse_number IS NULL): ON CONFLICT (race_id, horse_cd, race_date) WHERE ... で upsert
    #   （NULL は SQL の等価比較で一致しないため、別の conflict target が必要）
    by_key_normal: Dict[Tuple[Any, Any, Any], Dict[str, Any]] = {}
    by_key_tentative: Dict[Tuple[Any, Any, Any], Dict[str, Any]] = {}
    for p in params_list:
        if p.get("horse_number") is None:
            key = (p.get("race_id"), p.get("horse_cd"), p.get("race_date"))
            by_key_tentative[key] = p
        else:
            key = (p.get("race_id"), p.get("horse_number"), p.get("race_date"))
            by_key_normal[key] = p
    cols = ", ".join(_RACE_ENTRY_BULK_COLUMNS)
    unnest_args = ", ".join(
        f"CAST(:{col} AS text[])" for col in _RACE_ENTRY_BULK_COLUMNS
    )
    unnest_cols = ", ".join(_RACE_ENTRY_BULK_COLUMNS)
    select_cols = []
    for col in _RACE_ENTRY_BULK_COLUMNS:
        if col in (
            "bracket_number",
            "horse_number",
            "horse_age",
            "body_weight",
            "weight_diff",
            "popularity",
            "post_finish_order",
            "post_final_position",
            "post_dead_heat_count",
            "post_position_1c",
            "post_position_2c",
            "post_position_3c",
            "post_position_4c",
            "post_prize_money",
            "post_prize_money_additional",
            "post_dm_rank",
        ):
            select_cols.append(f"NULLIF(TRIM(t.{col}), '')::integer")
        elif col in (
            "impost_weight",
            "impost_weight_before",
            "odds",
            "post_last_3f_time",
            "post_last_4f_time",
            "post_time_sec",
            "post_margin_length",
            "post_time_diff_sec",
        ):
            select_cols.append(f"NULLIF(TRIM(t.{col}), '')::numeric")
        elif col == "post_is_dead_heat" or col == "is_cancelled":
            select_cols.append(
                f"(NULLIF(TRIM(t.{col}), '') = 't' OR NULLIF(TRIM(t.{col}), '') = 'true')"
            )
        elif col == "post_winner_info":
            select_cols.append(
                "CASE WHEN NULLIF(TRIM(t.post_winner_info), '') IS NOT NULL AND NULLIF(TRIM(t.post_winner_info), '') != '' THEN CAST(NULLIF(TRIM(t.post_winner_info), '') AS jsonb) ELSE NULL END"
            )
        elif col == "race_date":
            select_cols.append("t.race_date::date")
        elif col == "jv_created_date":
            select_cols.append("NULLIF(TRIM(t.jv_created_date), '')::date")
        else:
            select_cols.append(f"NULLIF(TRIM(t.{col}), '')")
    select_list = ", ".join(select_cols)
    upsert_set_clause = """\
                data_division = EXCLUDED.data_division,
                horse_name = EXCLUDED.horse_name,
                horse_sex_cd = EXCLUDED.horse_sex_cd,
                horse_age = EXCLUDED.horse_age,
                breed_cd = EXCLUDED.breed_cd,
                coat_color_cd = EXCLUDED.coat_color_cd,
                horse_symbol_cd = EXCLUDED.horse_symbol_cd,
                region_cd = EXCLUDED.region_cd,
                jockey_cd = EXCLUDED.jockey_cd,
                jockey_name = EXCLUDED.jockey_name,
                jockey_short_name = EXCLUDED.jockey_short_name,
                apprentice_cd = EXCLUDED.apprentice_cd,
                apprentice_cd_before = COALESCE(EXCLUDED.apprentice_cd_before, race_entries.apprentice_cd_before),
                jockey_cd_before = COALESCE(EXCLUDED.jockey_cd_before, race_entries.jockey_cd_before),
                jockey_name_before = COALESCE(EXCLUDED.jockey_name_before, race_entries.jockey_name_before),
                trainer_cd = EXCLUDED.trainer_cd,
                trainer_name = EXCLUDED.trainer_name,
                trainer_short_name = EXCLUDED.trainer_short_name,
                owner_cd = EXCLUDED.owner_cd,
                owner_name = EXCLUDED.owner_name,
                clothing_info = EXCLUDED.clothing_info,
                blinker = EXCLUDED.blinker,
                impost_weight = EXCLUDED.impost_weight,
                impost_weight_before = EXCLUDED.impost_weight_before,
                body_weight = COALESCE(EXCLUDED.body_weight, race_entries.body_weight),
                weight_diff_sign = COALESCE(EXCLUDED.weight_diff_sign, race_entries.weight_diff_sign),
                weight_diff = COALESCE(EXCLUDED.weight_diff, race_entries.weight_diff),
                odds = COALESCE(EXCLUDED.odds, race_entries.odds),
                popularity = COALESCE(EXCLUDED.popularity, race_entries.popularity),
                exception_cd = CASE WHEN EXCLUDED.exception_cd IN ('1', '2', '3') THEN EXCLUDED.exception_cd ELSE race_entries.exception_cd END,
                is_cancelled = CASE WHEN EXCLUDED.exception_cd IN ('1', '2', '3') THEN EXCLUDED.is_cancelled ELSE race_entries.is_cancelled END,
                post_finish_order = COALESCE(EXCLUDED.post_finish_order, race_entries.post_finish_order),
                post_final_position = COALESCE(EXCLUDED.post_final_position, race_entries.post_final_position),
                post_is_dead_heat = COALESCE(EXCLUDED.post_is_dead_heat, race_entries.post_is_dead_heat),
                post_dead_heat_type = COALESCE(EXCLUDED.post_dead_heat_type, race_entries.post_dead_heat_type),
                post_dead_heat_count = COALESCE(EXCLUDED.post_dead_heat_count, race_entries.post_dead_heat_count),
                post_time = COALESCE(EXCLUDED.post_time, race_entries.post_time),
                post_time_sec = COALESCE(EXCLUDED.post_time_sec, race_entries.post_time_sec),
                post_margin_cd = COALESCE(EXCLUDED.post_margin_cd, race_entries.post_margin_cd),
                post_margin_plus_cd = COALESCE(EXCLUDED.post_margin_plus_cd, race_entries.post_margin_plus_cd),
                post_margin_plus_plus_cd = COALESCE(EXCLUDED.post_margin_plus_plus_cd, race_entries.post_margin_plus_plus_cd),
                post_margin_length = COALESCE(EXCLUDED.post_margin_length, race_entries.post_margin_length),
                post_position_1c = COALESCE(EXCLUDED.post_position_1c, race_entries.post_position_1c),
                post_position_2c = COALESCE(EXCLUDED.post_position_2c, race_entries.post_position_2c),
                post_position_3c = COALESCE(EXCLUDED.post_position_3c, race_entries.post_position_3c),
                post_position_4c = COALESCE(EXCLUDED.post_position_4c, race_entries.post_position_4c),
                post_prize_money = COALESCE(EXCLUDED.post_prize_money, race_entries.post_prize_money),
                post_prize_money_additional = COALESCE(EXCLUDED.post_prize_money_additional, race_entries.post_prize_money_additional),
                post_last_3f_time = COALESCE(EXCLUDED.post_last_3f_time, race_entries.post_last_3f_time),
                post_last_4f_time = COALESCE(EXCLUDED.post_last_4f_time, race_entries.post_last_4f_time),
                post_winner_info = COALESCE(EXCLUDED.post_winner_info, race_entries.post_winner_info),
                post_winner_horse_cd = COALESCE(EXCLUDED.post_winner_horse_cd, race_entries.post_winner_horse_cd),
                post_time_diff_sec = COALESCE(EXCLUDED.post_time_diff_sec, race_entries.post_time_diff_sec),
                post_record_update_type = COALESCE(EXCLUDED.post_record_update_type, race_entries.post_record_update_type),
                post_dm_type = COALESCE(EXCLUDED.post_dm_type, race_entries.post_dm_type),
                post_dm_time = COALESCE(EXCLUDED.post_dm_time, race_entries.post_dm_time),
                post_dm_rank = COALESCE(EXCLUDED.post_dm_rank, race_entries.post_dm_rank),
                post_dm_error_plus = COALESCE(EXCLUDED.post_dm_error_plus, race_entries.post_dm_error_plus),
                post_dm_error_minus = COALESCE(EXCLUDED.post_dm_error_minus, race_entries.post_dm_error_minus),
                running_style_type = COALESCE(EXCLUDED.running_style_type, race_entries.running_style_type),
                jv_created_date = EXCLUDED.jv_created_date"""
    insert_base = f"""
            INSERT INTO race_entries (
                {cols}
            )
            SELECT {select_list}
            FROM (
                SELECT * FROM unnest({unnest_args})
                AS t({unnest_cols})
            ) t"""
    normal_list = list(by_key_normal.values())
    if normal_list:
        arrays = _params_to_arrays(normal_list)
        conn.execute(
            text(
                f"""{insert_base}
            ON CONFLICT (race_id, horse_number, race_date) DO UPDATE SET
{upsert_set_clause}
            """
            ),
            arrays,
        )
    tentative_list = list(by_key_tentative.values())
    if tentative_list:
        race_ids = [p["race_id"] for p in tentative_list]
        horse_cds = [p["horse_cd"] for p in tentative_list]
        race_dates = [p["race_date"] for p in tentative_list]
        conn.execute(
            text(
                "DELETE FROM race_entries "
                "WHERE (race_id, horse_cd, race_date) IN ("
                "  SELECT unnest(CAST(:race_ids AS text[])), "
                "         unnest(CAST(:horse_cds AS text[])), "
                "         unnest(CAST(:race_dates AS date[]))"
                ") AND horse_number IS NULL"
            ),
            {"race_ids": race_ids, "horse_cds": horse_cds, "race_dates": race_dates},
        )
        arrays = _params_to_arrays(tentative_list)
        conn.execute(
            text(
                f"""{insert_base}
            ON CONFLICT DO NOTHING
            """
            ),
            arrays,
        )
