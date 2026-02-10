"""データマイニング予想（dm_mining_predictions / tm_mining_predictions）の UPSERT."""

import logging
from typing import Any, Dict, List, Set

from sqlalchemy import text

logger = logging.getLogger(__name__)

Conn = Any

# ---------------------------------------------------------------------------
# スキップされた race_id のサマリトラッカー
# ---------------------------------------------------------------------------
_missing_counts: Dict[str, int] = {}  # table_name → スキップ race_id 数
_missing_samples: Dict[str, Set[str]] = {}  # table_name → サンプル race_id


def _track_missing_race_ids(
    table_name: str,
    invalid_race_ids: Set[str],
) -> None:
    """スキップされた race_id を蓄積する（バッチごとの大量ログを防止）。"""
    if not invalid_race_ids:
        return
    _missing_counts[table_name] = _missing_counts.get(table_name, 0) + len(
        invalid_race_ids
    )
    if table_name not in _missing_samples:
        _missing_samples[table_name] = set()
    if len(_missing_samples[table_name]) < 10:
        _missing_samples[table_name].update(list(invalid_race_ids)[:10])


def flush_missing_race_id_summary() -> None:
    """蓄積したスキップ情報をサマリとして警告ログに出力し、カウンタをリセットする.

    マイニングフェーズ完了時に呼び出すこと。
    """
    for table_name, count in _missing_counts.items():
        sample = sorted(_missing_samples.get(table_name, set()))[:5]
        logger.warning(
            "%s: races テーブルに存在しない race_id を合計 %d 件スキップ\n"
            "  例: %s\n"
            "  races フェーズを先に実行しているか確認すること",
            table_name,
            count,
            ", ".join(sample),
        )
    _missing_counts.clear()
    _missing_samples.clear()


def _dm_row_params(data: Dict[str, Any], idx: int) -> Dict[str, Any] | None:
    """1件分の dm_mining_predictions 用パラメータを組み立てる。"""
    race_id = data.get("race_id")
    horse_number = data.get("horse_number")
    prediction_phase = data.get("prediction_phase")
    if not race_id or horse_number is None or not prediction_phase:
        return None
    return {
        f"race_id_{idx}": race_id,
        f"horse_number_{idx}": horse_number,
        f"prediction_phase_{idx}": prediction_phase,
        f"dm_time_{idx}": data.get("dm_time"),
        f"dm_error_plus_{idx}": data.get("dm_error_plus"),
        f"dm_error_minus_{idx}": data.get("dm_error_minus"),
        f"made_date_{idx}": data.get("made_date"),
        f"made_hm_{idx}": data.get("made_hm"),
    }


def _tm_row_params(data: Dict[str, Any], idx: int) -> Dict[str, Any] | None:
    """1件分の tm_mining_predictions 用パラメータを組み立てる。"""
    race_id = data.get("race_id")
    horse_number = data.get("horse_number")
    prediction_phase = data.get("prediction_phase")
    if not race_id or horse_number is None or not prediction_phase:
        return None
    return {
        f"race_id_{idx}": race_id,
        f"horse_number_{idx}": horse_number,
        f"prediction_phase_{idx}": prediction_phase,
        f"tm_score_{idx}": data.get("tm_score"),
        f"made_date_{idx}": data.get("made_date"),
        f"made_hm_{idx}": data.get("made_hm"),
    }


def _dedupe_mining_rows(
    rows: List[Dict[str, Any]],
    key_fields: tuple[str, ...] = ("race_id", "horse_number", "prediction_phase"),
) -> List[Dict[str, Any]]:
    """同一キーは最後の行のみ残す。ON CONFLICT で同一コマンド内重複を防ぐ。"""
    seen: Dict[tuple, Dict[str, Any]] = {}
    skipped_none = 0
    duplicates = 0
    for r in rows:
        key = tuple(r.get(f) for f in key_fields)
        if None in key:
            skipped_none += 1
            continue
        if key in seen:
            duplicates += 1
        seen[key] = r
    if skipped_none > 0 or duplicates > 0:
        logger.debug(
            "重複削除: 入力=%s件, 出力=%s件, Noneキー=%s件, 重複=%s件",
            len(rows),
            len(seen),
            skipped_none,
            duplicates,
        )
    return list(seen.values())


def _filter_valid_race_ids(conn: Conn, race_ids: Set[str]) -> Set[str]:
    """
    racesテーブルに存在するrace_idのみを返す.

    Args:
        conn: DB接続
        race_ids: チェック対象のrace_idのセット

    Returns:
        存在するrace_idのセット
    """
    if not race_ids:
        return set()

    # バッチで存在チェック（IN句を使用）
    placeholders = ", ".join(f":race_id_{i}" for i in range(len(race_ids)))
    params = {f"race_id_{i}": rid for i, rid in enumerate(race_ids)}

    result = conn.execute(
        text(f"SELECT race_id FROM races WHERE race_id IN ({placeholders})"),
        params,
    )
    return {row[0] for row in result}


def upsert_dm_mining_predictions_batch(conn: Conn, rows: List[Dict[str, Any]]) -> None:
    """
    dm_mining_predictions を複数行で 1 回の INSERT ON CONFLICT で UPSERT する.

    HC/WC（調教）・CS（コース）と同様のバッチ方式。conn 必須。
    同一 (race_id, horse_number, prediction_phase) はバッチ内で最後の行のみ使う。
    存在しないrace_idのレコードはスキップし、エラーログに記録する（Fail-Soft設計）。

    Args:
        conn: DB 接続（トランザクション内）
        rows: 1件ずつ race_id, horse_number, prediction_phase, dm_time, dm_error_plus,
              dm_error_minus, made_date, made_hm を持つ辞書のリスト
    """
    input_count = len(rows)
    rows = _dedupe_mining_rows(rows)
    dedupe_count = len(rows)
    if not rows:
        return

    # 存在するrace_idのみをフィルタリング
    race_ids: Set[str] = {str(row.get("race_id")) for row in rows if row.get("race_id")}
    valid_race_ids = _filter_valid_race_ids(conn, race_ids)
    invalid_race_ids = race_ids - valid_race_ids

    if invalid_race_ids:
        _track_missing_race_ids("dm_mining_predictions", invalid_race_ids)

    # 存在するrace_idのレコードのみを残す
    rows = [row for row in rows if row.get("race_id") in valid_race_ids]
    filtered_count = len(rows)
    if not rows:
        return

    params_list: List[Dict[str, Any]] = []
    skipped_params = 0
    for idx, data in enumerate(rows):
        p = _dm_row_params(data, idx)
        if p:
            params_list.append(p)
        else:
            skipped_params += 1
    if not params_list:
        return
    n = len(params_list)
    if input_count != n or skipped_params > 0:
        logger.debug(
            "dm_mining_predictions: 入力=%s件, 重複削除後=%s件, race_idフィルタ後=%s件, パラメータ変換後=%s件, パラメータ変換スキップ=%s件",
            input_count,
            dedupe_count,
            filtered_count,
            n,
            skipped_params,
        )
        # 特定のrace_idで何が起きているか確認（全race_idを集計）
        if filtered_count > 0:
            race_id_counts: Dict[str, int] = {}
            for r in rows:
                rid = r.get("race_id")
                if rid:
                    race_id_counts[rid] = race_id_counts.get(rid, 0) + 1
            # 16頭分以上読み込まれているのに10頭分以下しか保存されていないrace_idを特定
            suspicious_race_ids = {
                rid: count
                for rid, count in race_id_counts.items()
                if count <= 10 and count > 0
            }
            if suspicious_race_ids:
                logger.debug(
                    "dm_mining_predictions: 10頭分以下のrace_id別件数（最初の10件）: %s",
                    dict(list(suspicious_race_ids.items())[:10]),
                )
            # 全race_idの件数分布を確認
            if len(race_id_counts) > 0:
                max_count = max(race_id_counts.values())
                min_count = min(race_id_counts.values())
                avg_count = sum(race_id_counts.values()) / len(race_id_counts)
                logger.debug(
                    "dm_mining_predictions: race_id別件数統計: 最大=%s, 最小=%s, 平均=%.1f, race_id数=%s",
                    max_count,
                    min_count,
                    avg_count,
                    len(race_id_counts),
                )
    flat: Dict[str, Any] = {}
    for p in params_list:
        flat.update(p)
    placeholders = [
        f"(:race_id_{i}, :horse_number_{i}, :prediction_phase_{i},"
        f" :dm_time_{i}, :dm_error_plus_{i}, :dm_error_minus_{i},"
        f" :made_date_{i}, :made_hm_{i})"
        for i in range(n)
    ]
    stmt = text(
        "INSERT INTO dm_mining_predictions ("
        " race_id, horse_number, prediction_phase,"
        " dm_time, dm_error_plus, dm_error_minus, made_date, made_hm"
        ") VALUES "
        + ", ".join(placeholders)
        + """
        ON CONFLICT (race_id, horse_number, prediction_phase) DO UPDATE SET
            dm_time = EXCLUDED.dm_time,
            dm_error_plus = EXCLUDED.dm_error_plus,
            dm_error_minus = EXCLUDED.dm_error_minus,
            made_date = EXCLUDED.made_date,
            made_hm = EXCLUDED.made_hm
        """
    )
    conn.execute(stmt, flat)


def upsert_tm_mining_predictions_batch(conn: Conn, rows: List[Dict[str, Any]]) -> None:
    """
    tm_mining_predictions を複数行で 1 回の INSERT ON CONFLICT で UPSERT する.

    HC/WC（調教）・CS（コース）と同様のバッチ方式。conn 必須。
    同一 (race_id, horse_number, prediction_phase) はバッチ内で最後の行のみ使う。
    存在しないrace_idのレコードはスキップし、エラーログに記録する（Fail-Soft設計）。

    Args:
        conn: DB 接続（トランザクション内）
        rows: 1件ずつ race_id, horse_number, prediction_phase, tm_score, made_date, made_hm を持つ辞書のリスト
    """
    input_count = len(rows)
    rows = _dedupe_mining_rows(rows)
    dedupe_count = len(rows)
    if not rows:
        return

    # 存在するrace_idのみをフィルタリング
    race_ids: Set[str] = {str(row.get("race_id")) for row in rows if row.get("race_id")}
    valid_race_ids = _filter_valid_race_ids(conn, race_ids)
    invalid_race_ids = race_ids - valid_race_ids

    if invalid_race_ids:
        _track_missing_race_ids("tm_mining_predictions", invalid_race_ids)

    # 存在するrace_idのレコードのみを残す
    rows = [row for row in rows if row.get("race_id") in valid_race_ids]
    filtered_count = len(rows)
    if not rows:
        return

    params_list: List[Dict[str, Any]] = []
    skipped_params = 0
    for idx, data in enumerate(rows):
        p = _tm_row_params(data, idx)
        if p:
            params_list.append(p)
        else:
            skipped_params += 1
    if not params_list:
        return
    n = len(params_list)
    if input_count != n or skipped_params > 0:
        logger.debug(
            "tm_mining_predictions: 入力=%s件, 重複削除後=%s件, race_idフィルタ後=%s件, パラメータ変換後=%s件, パラメータ変換スキップ=%s件",
            input_count,
            dedupe_count,
            filtered_count,
            n,
            skipped_params,
        )
        # 特定のrace_idで何が起きているか確認（全race_idを集計）
        if filtered_count > 0:
            race_id_counts: Dict[str, int] = {}
            for r in rows:
                rid = r.get("race_id")
                if rid:
                    race_id_counts[rid] = race_id_counts.get(rid, 0) + 1
            # 16頭分以上読み込まれているのに10頭分以下しか保存されていないrace_idを特定
            suspicious_race_ids = {
                rid: count
                for rid, count in race_id_counts.items()
                if count <= 10 and count > 0
            }
            if suspicious_race_ids:
                logger.debug(
                    "tm_mining_predictions: 10頭分以下のrace_id別件数（最初の10件）: %s",
                    dict(list(suspicious_race_ids.items())[:10]),
                )
            # 全race_idの件数分布を確認
            if len(race_id_counts) > 0:
                max_count = max(race_id_counts.values())
                min_count = min(race_id_counts.values())
                avg_count = sum(race_id_counts.values()) / len(race_id_counts)
                logger.debug(
                    "tm_mining_predictions: race_id別件数統計: 最大=%s, 最小=%s, 平均=%.1f, race_id数=%s",
                    max_count,
                    min_count,
                    avg_count,
                    len(race_id_counts),
                )
    flat: Dict[str, Any] = {}
    for p in params_list:
        flat.update(p)
    placeholders = [
        f"(:race_id_{i}, :horse_number_{i}, :prediction_phase_{i},"
        f" :tm_score_{i}, :made_date_{i}, :made_hm_{i})"
        for i in range(n)
    ]
    stmt = text(
        "INSERT INTO tm_mining_predictions ("
        " race_id, horse_number, prediction_phase, tm_score, made_date, made_hm"
        ") VALUES "
        + ", ".join(placeholders)
        + """
        ON CONFLICT (race_id, horse_number, prediction_phase) DO UPDATE SET
            tm_score = EXCLUDED.tm_score,
            made_date = EXCLUDED.made_date,
            made_hm = EXCLUDED.made_hm
        """
    )
    conn.execute(stmt, flat)
