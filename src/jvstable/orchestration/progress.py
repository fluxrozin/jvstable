"""レジューム用進捗管理モジュール.

logs/load_progress.json を介して、ETL 処理の進捗を保存・復元する。
途中中断からのレジュームや、audit-load コマンドによる照合に使用する。
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)

# プロジェクトルートの logs ディレクトリ
_PROGRESS_DIR = Path(__file__).resolve().parent.parent.parent.parent / "logs"


def get_progress_key(
    start_date: date,
    end_date: date,
    phase: str,
    use_setup: bool,
) -> str:
    """レジューム用の一意キーを返す."""
    setup_suffix = "_setup" if use_setup else "_normal"
    return f"{phase}{setup_suffix}_{start_date!s}_{end_date!s}"


def load_progress() -> dict[str, Any]:
    """進捗ファイルを読み込む. 存在しなければ空辞書."""
    path = _PROGRESS_DIR / "load_progress.json"
    if not path.exists():
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
            return data.get("runs", {})
    except (json.JSONDecodeError, OSError) as e:
        logger.debug("進捗ファイル読み込みスキップ: %s", e)
        return {}


def save_progress_run(
    key: str,
    run_info: dict[str, Any],
) -> None:
    """指定キーの進捗を1件だけ保存する（runs を key で上書きせずマージ）. 他キーは維持する."""
    path = _PROGRESS_DIR / "load_progress.json"
    _PROGRESS_DIR.mkdir(parents=True, exist_ok=True)
    runs = load_progress()
    # 同一 key 内はマージする（masters の DIFF/DIFN で last_file_index_diff と last_file_index_difn を両方保持するため）
    runs[key] = {**runs.get(key, {}), **run_info}
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"runs": runs}, f, ensure_ascii=False, indent=2)
    except OSError as e:
        logger.warning("進捗ファイルの保存に失敗: %s", e)


def clear_progress_run(key: str) -> None:
    """指定キーの進捗を削除する."""
    path = _PROGRESS_DIR / "load_progress.json"
    if not path.exists():
        return
    try:
        runs = load_progress()
        if key in runs:
            del runs[key]
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"runs": runs}, f, ensure_ascii=False, indent=2)
    except (json.JSONDecodeError, OSError) as e:
        logger.debug("進捗クリアスキップ: %s", e)


class ProgressManager:
    """レジューム用進捗管理クラス.

    進捗ファイル操作を集約し、レジュームインデックスの取得・保存を提供する。
    """

    def __init__(
        self,
        start_date: date,
        end_date: date,
        phase: str,
        use_setup: bool = False,
    ) -> None:
        """初期化."""
        self.start_date = start_date
        self.end_date = end_date
        self.phase = phase
        self.use_setup = use_setup
        self._key = get_progress_key(start_date, end_date, phase, use_setup)

    @property
    def key(self) -> str:
        """進捗キーを返す."""
        return self._key

    def load(self) -> dict[str, Any]:
        """現在のキーの進捗情報を返す。なければ空辞書。"""
        runs = load_progress()
        return runs.get(self._key, {})

    def save(self, run_info: dict[str, Any]) -> None:
        """進捗情報を保存する（マージ）。"""
        save_progress_run(self._key, run_info)

    def clear(self) -> None:
        """進捗情報を削除する。"""
        clear_progress_run(self._key)

    def get_resume_file_index(self, stream: str) -> int | None:
        """レジュームするファイルインデックスを返す.

        Args:
            stream: "DIFF", "DIFN", "RACE", "MING" などのストリーム種別

        Returns:
            前回処理済みのファイルインデックス。レジュームしない場合は None。
        """
        info = self.load()
        key_name = f"last_file_index_{stream.lower()}"
        last = info.get(key_name)
        if isinstance(last, int) and last > 0:
            return last
        return None

    def save_file_index(self, stream: str, file_index: int) -> None:
        """ファイルインデックスを保存する.

        Args:
            stream: "DIFF", "DIFN", "RACE", "MING" などのストリーム種別
            file_index: 処理済みファイルインデックス
        """
        key_name = f"last_file_index_{stream.lower()}"
        self.save({key_name: file_index})

    def mark_completed(
        self,
        record_count_by_spec: dict[str, int] | None = None,
    ) -> None:
        """完了をマークする."""
        info: dict[str, Any] = {
            "phase": self.phase,
            "start_date": str(self.start_date),
            "end_date": str(self.end_date),
            "completed_at": datetime.now().isoformat(),
        }
        if record_count_by_spec:
            info["record_count_by_spec"] = record_count_by_spec
        self.save(info)


def audit_load(
    engine: Engine,
    progress_key: str | None = None,
    phase: str = "races",
) -> dict[str, Any]:
    """直近（または指定キー）の指定 phase ロードの処理件数とDB件数を照合する.

    phase=races: 進捗の start_date/end_date で DB の races/race_entries 件数と RA/SE 期待件数を比較する。
    phase=odds: 進捗の start_date/end_date で DB の odds/odds_win_history/payouts/ticket_counts 件数と O1/O2 等の期待件数を比較する（1レコード→複数行のため参考値）。
    phase=masters: 進捗の record_count_by_spec（処理レコード数）と DB のユニーク件数を参考表示する。同一キーが DIFN で複数回送られるため期待＞実件数になり得る。all_ok は常に True（終了コード 0）。
    phase=mining: 進捗の start_date/end_date で DB の dm_mining_predictions/tm_mining_predictions 件数と DM/TM 期待件数を比較する。

    Args:
        engine: DBエンジン
        progress_key: 進捗のキー（未指定時は直近の指定 phase で record_count_by_spec がある run）
        phase: "races"（既定）, "odds", "masters", "mining"

    Returns:
        phase, key, start_date, end_date, all_ok, error（該当 run がない場合）,
        races 時: RA/SE の expected/actual/ok,
        odds 時: expected (O1,O2,...), actual (odds, odds_win_history, payouts, ticket_counts),
        masters 時: expected (UM,KS,CH,BN,BR), actual (horses, jockeys, trainers, owners, breeders),
        mining 時: DM/TM の expected/actual/ok
    """
    runs = load_progress()
    run_info: dict[str, Any] | None = None
    chosen_key: str | None = None

    if progress_key and progress_key in runs:
        run_info = runs[progress_key]
        chosen_key = progress_key
        if run_info.get("phase") != phase:
            return {
                "phase": phase,
                "all_ok": False,
                "key": chosen_key,
                "error": f"指定 run (key={chosen_key}) の phase は {run_info.get('phase')} です。--phase {phase} と一致しません。",
            }
    else:
        candidates = [
            (k, v)
            for k, v in runs.items()
            if v.get("phase") == phase
            and isinstance(v.get("record_count_by_spec"), dict)
            and v.get("completed_at")
        ]
        candidates.sort(key=lambda x: x[1].get("completed_at", ""), reverse=True)
        if candidates:
            chosen_key, run_info = candidates[0]

    if not run_info or not chosen_key:
        return {
            "phase": phase,
            "all_ok": False,
            "error": f"照合対象の run がありません（load-data --phase {phase} を完了した進捗が logs/load_progress.json に必要です）",
        }

    counts = run_info.get("record_count_by_spec") or {}

    if phase == "masters":
        return _audit_masters(engine, run_info, counts, chosen_key)

    start_s = run_info.get("start_date")
    end_s = run_info.get("end_date")
    if start_s is None or end_s is None:
        return {
            "phase": phase,
            "all_ok": False,
            "key": chosen_key,
            "error": "run に start_date / end_date がありません",
        }

    try:
        start_date = datetime.strptime(str(start_s), "%Y-%m-%d").date()
        end_date = datetime.strptime(str(end_s), "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return {
            "phase": phase,
            "all_ok": False,
            "key": chosen_key,
            "start_date": start_s,
            "end_date": end_s,
            "error": "start_date / end_date の形式が不正です（YYYY-MM-DD）",
        }

    if phase == "races":
        return _audit_races(engine, start_date, end_date, counts, chosen_key)
    if phase == "mining":
        return _audit_mining(engine, start_date, end_date, counts, chosen_key)
    # phase == "odds"
    return _audit_odds(engine, start_date, end_date, counts, chosen_key)


def _audit_masters(
    engine: Engine,
    run_info: dict[str, Any],
    counts: dict[str, Any],
    chosen_key: str,
) -> dict[str, Any]:
    """masters phase の監査."""
    expected_um = counts.get("UM")
    expected_ks = counts.get("KS")
    expected_ch = counts.get("CH")
    expected_bn = counts.get("BN")
    expected_br = counts.get("BR")
    with engine.connect() as conn:
        actual_horses = conn.execute(text("SELECT COUNT(*) FROM horses")).scalar()
        actual_jockeys = conn.execute(text("SELECT COUNT(*) FROM jockeys")).scalar()
        actual_trainers = conn.execute(text("SELECT COUNT(*) FROM trainers")).scalar()
        actual_owners = conn.execute(text("SELECT COUNT(*) FROM owners")).scalar()
        actual_breeders = conn.execute(text("SELECT COUNT(*) FROM breeders")).scalar()
    ok_um = expected_um is None or actual_horses >= expected_um
    ok_ks = expected_ks is None or actual_jockeys >= expected_ks
    ok_ch = expected_ch is None or actual_trainers >= expected_ch
    ok_bn = expected_bn is None or actual_owners >= expected_bn
    ok_br = expected_br is None or actual_breeders >= expected_br
    return {
        "phase": "masters",
        "all_ok": True,
        "key": chosen_key,
        "start_date": run_info.get("start_date"),
        "end_date": run_info.get("end_date"),
        "expected": {
            "UM": expected_um,
            "KS": expected_ks,
            "CH": expected_ch,
            "BN": expected_bn,
            "BR": expected_br,
        },
        "actual": {
            "horses": actual_horses,
            "jockeys": actual_jockeys,
            "trainers": actual_trainers,
            "owners": actual_owners,
            "breeders": actual_breeders,
        },
        "UM": {"expected": expected_um, "actual": actual_horses, "ok": ok_um},
        "KS": {"expected": expected_ks, "actual": actual_jockeys, "ok": ok_ks},
        "CH": {"expected": expected_ch, "actual": actual_trainers, "ok": ok_ch},
        "BN": {"expected": expected_bn, "actual": actual_owners, "ok": ok_bn},
        "BR": {"expected": expected_br, "actual": actual_breeders, "ok": ok_br},
    }


def _audit_races(
    engine: Engine,
    start_date: date,
    end_date: date,
    counts: dict[str, Any],
    chosen_key: str,
) -> dict[str, Any]:
    """races phase の監査."""
    expected_ra = counts.get("RA")
    expected_se = counts.get("SE")
    with engine.connect() as conn:
        actual_ra = conn.execute(
            text("SELECT COUNT(*) FROM races WHERE date >= :start AND date <= :end"),
            {"start": start_date, "end": end_date},
        ).scalar()
        actual_se = conn.execute(
            text(
                "SELECT COUNT(*) FROM race_entries WHERE race_date >= :start AND race_date <= :end"
            ),
            {"start": start_date, "end": end_date},
        ).scalar()
    ok_ra = expected_ra is not None and actual_ra == expected_ra
    ok_se = expected_se is not None and actual_se == expected_se
    all_ok = ok_ra and ok_se
    return {
        "phase": "races",
        "all_ok": all_ok,
        "key": chosen_key,
        "start_date": str(start_date),
        "end_date": str(end_date),
        "RA": {"expected": expected_ra, "actual": actual_ra, "ok": ok_ra},
        "SE": {"expected": expected_se, "actual": actual_se, "ok": ok_se},
    }


def _audit_mining(
    engine: Engine,
    start_date: date,
    end_date: date,
    counts: dict[str, Any],
    chosen_key: str,
) -> dict[str, Any]:
    """mining phase の監査."""
    expected_dm = counts.get("DM")
    expected_tm = counts.get("TM")
    with engine.connect() as conn:
        actual_dm = conn.execute(
            text("""
                SELECT COUNT(*) FROM dm_mining_predictions d
                INNER JOIN races r ON d.race_id = r.race_id
                WHERE r.date >= :start AND r.date <= :end
            """),
            {"start": start_date, "end": end_date},
        ).scalar()
        actual_tm = conn.execute(
            text("""
                SELECT COUNT(*) FROM tm_mining_predictions t
                INNER JOIN races r ON t.race_id = r.race_id
                WHERE r.date >= :start AND r.date <= :end
            """),
            {"start": start_date, "end": end_date},
        ).scalar()
    ok_dm = expected_dm is not None and actual_dm == expected_dm
    ok_tm = expected_tm is not None and actual_tm == expected_tm
    all_ok = ok_dm and ok_tm
    return {
        "phase": "mining",
        "all_ok": all_ok,
        "key": chosen_key,
        "start_date": str(start_date),
        "end_date": str(end_date),
        "DM": {"expected": expected_dm, "actual": actual_dm, "ok": ok_dm},
        "TM": {"expected": expected_tm, "actual": actual_tm, "ok": ok_tm},
    }


def _audit_odds(
    engine: Engine,
    start_date: date,
    end_date: date,
    counts: dict[str, Any],
    chosen_key: str,
) -> dict[str, Any]:
    """odds phase の監査."""
    expected_odds = {k: counts.get(k) for k in ("O1", "O2", "O3", "O4", "HR", "H1")}
    with engine.connect() as conn:
        actual_odds = conn.execute(
            text("""
                SELECT COUNT(*) FROM odds o
                INNER JOIN races r ON o.race_id = r.race_id
                WHERE r.date >= :start AND r.date <= :end
            """),
            {"start": start_date, "end": end_date},
        ).scalar()
        actual_odds_win_history = conn.execute(
            text("""
                SELECT COUNT(*) FROM odds_win_history o
                INNER JOIN races r ON o.race_id = r.race_id
                WHERE r.date >= :start AND r.date <= :end
            """),
            {"start": start_date, "end": end_date},
        ).scalar()
        actual_payouts = conn.execute(
            text("""
                SELECT COUNT(*) FROM payouts p
                INNER JOIN races r ON p.race_id = r.race_id
                WHERE r.date >= :start AND r.date <= :end
            """),
            {"start": start_date, "end": end_date},
        ).scalar()
        actual_ticket_counts = conn.execute(
            text("""
                SELECT COUNT(*) FROM ticket_counts t
                INNER JOIN races r ON t.race_id = r.race_id
                WHERE r.date >= :start AND r.date <= :end
            """),
            {"start": start_date, "end": end_date},
        ).scalar()
    return {
        "phase": "odds",
        "all_ok": True,
        "key": chosen_key,
        "start_date": str(start_date),
        "end_date": str(end_date),
        "expected": expected_odds,
        "actual": {
            "odds": actual_odds,
            "odds_win_history": actual_odds_win_history,
            "payouts": actual_payouts,
            "ticket_counts": actual_ticket_counts,
        },
    }
