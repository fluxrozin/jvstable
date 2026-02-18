"""データマイニング予想（dm_mining_predictions / tm_mining_predictions）の UPSERT.

insertmanyvalues 最適化版。race_exists_fn によるキャッシュ付き存在チェック対応。
"""

from __future__ import annotations

import logging
from typing import Any, Callable

from sqlalchemy import Column, Date, Integer, MetaData, Numeric, String, Table
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy import text

logger = logging.getLogger(__name__)

Conn = Any
RaceExistsFn = Callable[[Any, str], bool]

# ---------------------------------------------------------------------------
# テーブル定義（insertmanyvalues 用）
# ---------------------------------------------------------------------------
_metadata = MetaData()

_dm_table = Table(
    "dm_mining_predictions",
    _metadata,
    Column("race_id", String(12), nullable=False),
    Column("horse_number", Integer, nullable=False),
    Column("prediction_phase", String(1), nullable=False),
    Column("dm_time", Numeric(6, 1)),
    Column("dm_error_plus", Numeric(6, 1)),
    Column("dm_error_minus", Numeric(6, 1)),
    Column("made_date", Date),
    Column("made_hm", String(4)),
)

_tm_table = Table(
    "tm_mining_predictions",
    _metadata,
    Column("race_id", String(12), nullable=False),
    Column("horse_number", Integer, nullable=False),
    Column("prediction_phase", String(1), nullable=False),
    Column("tm_score", Numeric(6, 1)),
    Column("made_date", Date),
    Column("made_hm", String(4)),
)

# ---------------------------------------------------------------------------
# スキップされた race_id のサマリトラッカー
# ---------------------------------------------------------------------------
_missing_counts: dict[str, int] = {}
_missing_samples: dict[str, set[str]] = {}


def _track_missing_race_ids(
    table_name: str,
    invalid_race_ids: set[str],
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
    """蓄積したスキップ情報をサマリとして警告ログに出力し、カウンタをリセットする."""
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


# ---------------------------------------------------------------------------
# 共通ユーティリティ
# ---------------------------------------------------------------------------


def _get_valid_race_ids(
    conn: Conn,
    race_ids: set[str],
    race_exists_fn: RaceExistsFn | None,
) -> set[str]:
    """races に存在する race_id の集合を返す（キャッシュまたはクエリ）。"""
    if not race_ids:
        return set()
    if race_exists_fn is not None:
        return {rid for rid in race_ids if race_exists_fn(conn, rid)}
    result = conn.execute(
        text("SELECT race_id FROM races WHERE race_id = ANY(:ids)"),
        {"ids": list(race_ids)},
    ).fetchall()
    return {row[0] for row in result}


def _dedupe_mining_rows(
    rows: list[dict[str, Any]],
    key_fields: tuple[str, ...] = ("race_id", "horse_number", "prediction_phase"),
) -> list[dict[str, Any]]:
    """同一キーは最後の行のみ残す。ON CONFLICT で同一コマンド内重複を防ぐ。"""
    seen: dict[tuple, dict[str, Any]] = {}
    for r in rows:
        key = tuple(r.get(f) for f in key_fields)
        if None in key:
            continue
        seen[key] = r
    return list(seen.values())


def _prepare_dm_row(data: dict[str, Any]) -> dict[str, Any] | None:
    """1件分の dm_mining_predictions 用パラメータを組み立てる。"""
    race_id = data.get("race_id")
    horse_number = data.get("horse_number")
    prediction_phase = data.get("prediction_phase")
    if not race_id or horse_number is None or not prediction_phase:
        return None
    return {
        "race_id": race_id,
        "horse_number": horse_number,
        "prediction_phase": prediction_phase,
        "dm_time": data.get("dm_time"),
        "dm_error_plus": data.get("dm_error_plus"),
        "dm_error_minus": data.get("dm_error_minus"),
        "made_date": data.get("made_date"),
        "made_hm": data.get("made_hm"),
    }


def _prepare_tm_row(data: dict[str, Any]) -> dict[str, Any] | None:
    """1件分の tm_mining_predictions 用パラメータを組み立てる。"""
    race_id = data.get("race_id")
    horse_number = data.get("horse_number")
    prediction_phase = data.get("prediction_phase")
    if not race_id or horse_number is None or not prediction_phase:
        return None
    return {
        "race_id": race_id,
        "horse_number": horse_number,
        "prediction_phase": prediction_phase,
        "tm_score": data.get("tm_score"),
        "made_date": data.get("made_date"),
        "made_hm": data.get("made_hm"),
    }


def _filter_and_prepare(
    conn: Conn,
    rows: list[dict[str, Any]],
    table_name: str,
    prepare_fn: Callable[[dict[str, Any]], dict[str, Any] | None],
    race_exists_fn: RaceExistsFn | None,
) -> list[dict[str, Any]]:
    """重複除去 → race_id フィルタ → パラメータ変換 → ソート。"""
    rows = _dedupe_mining_rows(rows)
    if not rows:
        return []

    race_ids: set[str] = {str(r["race_id"]) for r in rows if r.get("race_id")}
    valid_race_ids = _get_valid_race_ids(conn, race_ids, race_exists_fn)
    invalid_race_ids = race_ids - valid_race_ids
    if invalid_race_ids:
        _track_missing_race_ids(table_name, invalid_race_ids)

    valid_rows: list[dict[str, Any]] = []
    for r in rows:
        if r.get("race_id") not in valid_race_ids:
            continue
        prepared = prepare_fn(r)
        if prepared is not None:
            valid_rows.append(prepared)
    if not valid_rows:
        return []

    # デッドロック予防: race_id 順にソートしてロック取得順序を固定する
    valid_rows.sort(key=lambda r: (str(r["race_id"]), int(r["horse_number"])))
    return valid_rows


def upsert_dm_mining_predictions_batch(
    conn: Conn,
    rows: list[dict[str, Any]],
    *,
    race_exists_fn: RaceExistsFn | None = None,
) -> None:
    """dm_mining_predictions を insertmanyvalues で UPSERT する。conn 必須。"""
    valid_rows = _filter_and_prepare(
        conn, rows, "dm_mining_predictions", _prepare_dm_row, race_exists_fn
    )
    if not valid_rows:
        return
    stmt = pg_insert(_dm_table).values(valid_rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["race_id", "horse_number", "prediction_phase"],
        set_={
            "dm_time": stmt.excluded.dm_time,
            "dm_error_plus": stmt.excluded.dm_error_plus,
            "dm_error_minus": stmt.excluded.dm_error_minus,
            "made_date": stmt.excluded.made_date,
            "made_hm": stmt.excluded.made_hm,
        },
    )
    conn.execute(stmt)


def upsert_tm_mining_predictions_batch(
    conn: Conn,
    rows: list[dict[str, Any]],
    *,
    race_exists_fn: RaceExistsFn | None = None,
) -> None:
    """tm_mining_predictions を insertmanyvalues で UPSERT する。conn 必須。"""
    valid_rows = _filter_and_prepare(
        conn, rows, "tm_mining_predictions", _prepare_tm_row, race_exists_fn
    )
    if not valid_rows:
        return
    stmt = pg_insert(_tm_table).values(valid_rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["race_id", "horse_number", "prediction_phase"],
        set_={
            "tm_score": stmt.excluded.tm_score,
            "made_date": stmt.excluded.made_date,
            "made_hm": stmt.excluded.made_hm,
        },
    )
    conn.execute(stmt)
