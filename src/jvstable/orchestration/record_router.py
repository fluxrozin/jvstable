"""レコード種別のルーティング（ディスパッチ）.

run_read_loop() 内に埋め込まれていたレコード種別判定・スキップ・ハンドラ呼び出しの
ロジックを分離したモジュール。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional, Union

if TYPE_CHECKING:
    from jvstable.orchestration.phases._context import PhaseContext

# ──────────────────────────────────────────────────
#  フェーズ別スキップテーブル
# ──────────────────────────────────────────────────

# phase=races でスキップする（先頭2バイト / record_spec 両方で使用）
_RACES_SKIP: frozenset[str] = frozenset(
    ("O1", "O2", "O3", "O4", "O5", "O6", "HR", "H1", "H6", "WF")
)

# phase=odds でスキップする（先頭2バイト / record_spec 両方で使用）
_ODDS_SKIP_BASE: frozenset[str] = frozenset(
    ("O5", "O6", "BR", "BN", "KS", "CH", "UM", "CS", "HC", "WC", "RA", "SE", "WF", "JG")
)

# option != 2 の場合は H6 も追加
_ODDS_SKIP_WITH_H6: frozenset[str] = _ODDS_SKIP_BASE | frozenset(("H6",))

# phase=masters で処理するレコード種別
_MASTERS_ACCEPT: frozenset[str] = frozenset(("UM", "KS", "CH", "BN", "BR", "RC"))


def should_skip_raw(
    head: str,
    phase: str,
    option: Optional[int],
    current_dataspec: Optional[str],
) -> bool:
    """パース前の先頭2バイトでスキップ判定する.

    JVSkip でファイル単位スキップする前に呼び出す。
    True を返した場合、呼び出し側は api.jv_skip() を実行する。

    Args:
        head: レコード先頭2バイト（例: "RA", "SE", "O1"）
        phase: 処理フェーズ
        option: JVOpen option パラメータ
        current_dataspec: 現在のデータ種別
    """
    if phase == "races" and head in _RACES_SKIP:
        return True
    if phase == "odds":
        skip_set = _ODDS_SKIP_BASE if option == 2 else _ODDS_SKIP_WITH_H6
        if head in skip_set:
            return True
    if phase == "masters" and current_dataspec == "DIFF" and head in ("BR", "UM"):
        # DIFF の BR/UM は旧フォーマットで互換性がないため JVSkip でスキップ。
        # DIFN で新フォーマット版を処理する。
        return True
    return False


def should_skip_parsed(
    record_spec: str,
    phase: str,
    option: Optional[int],
    current_dataspec: Optional[str],
) -> bool:
    """パース後の record_spec でスキップ判定する.

    record_iter 使用時のフォールバック（通常は should_skip_raw で先にスキップ済み）。

    Args:
        record_spec: パース済みレコード種別
        phase: 処理フェーズ
        option: JVOpen option パラメータ
        current_dataspec: 現在のデータ種別
    """
    if phase == "races" and record_spec in _RACES_SKIP:
        return True
    if phase == "odds" and record_spec in _ODDS_SKIP_BASE:
        return True
    # phase=races かつ RACE ストリーム: CS/HC/WC は COMM/SLOP/WOOD で取り込む
    if (
        phase == "races"
        and current_dataspec == "RACE"
        and record_spec in ("CS", "HC", "WC")
    ):
        return True
    # phase=masters: 処理対象外をスキップ
    if phase == "masters" and record_spec not in _MASTERS_ACCEPT:
        return True
    # DIFF の BR/UM は旧フォーマットで互換性がないためスキップ（DIFN で処理）
    if (
        phase == "masters"
        and current_dataspec == "DIFF"
        and record_spec in ("BR", "UM")
    ):
        return True
    return False


def route_record(
    ctx: "PhaseContext",
    record_spec: str,
    parsed: dict,
    raw_data: Union[bytes, str, None] = None,
) -> None:
    """レコード種別に応じてハンドラにディスパッチする.

    Args:
        ctx: フェーズコンテキスト
        record_spec: レコード種別（例: "RA", "SE", "UM"）
        parsed: パース済みレコードデータ
        raw_data: 生データ（RA/SE でのみ使用）
    """
    from jvstable.orchestration.phases._handlers import (
        handle_breeding_record,
        handle_courses_record,
        handle_jg_record,
        handle_master_record,
        handle_mining_record,
        handle_odds_record,
        handle_race_record,
        handle_schedule_record,
        handle_stats_record,
        handle_training_record,
    )

    phase = ctx.phase

    # phase "pedigree": BLOD/BLDN の HN のみ処理
    if phase == "pedigree":
        if record_spec == "HN":
            handle_breeding_record(ctx, record_spec, parsed)
        return

    # phase "stats": SNAP/SNPN の CK のみ処理
    if phase == "stats":
        if record_spec == "CK":
            handle_stats_record(ctx, record_spec, parsed)
        return

    # ハンドラ関数でレコード種別ごとに処理
    if record_spec in ("BR", "BN", "KS", "CH", "UM", "RC"):
        handle_master_record(ctx, record_spec, parsed)
    elif record_spec == "CS":
        handle_courses_record(ctx, record_spec, parsed)
    elif record_spec in ("HC", "WC"):
        handle_training_record(ctx, record_spec, parsed)
    elif record_spec in ("DM", "TM"):
        handle_mining_record(ctx, record_spec, parsed)
    elif record_spec in ("O1", "O2", "O3", "O4", "HR", "H1", "H6"):
        handle_odds_record(ctx, record_spec, parsed)
    elif record_spec in ("RA", "SE"):
        handle_race_record(ctx, record_spec, parsed, raw_data or b"")
    elif record_spec == "JG":
        handle_jg_record(ctx, record_spec, parsed)
    elif record_spec == "YS":
        handle_schedule_record(ctx, record_spec, parsed)
