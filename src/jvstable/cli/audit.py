"""audit-load コマンド."""

import logging

from jvstable.cli._common import add_log_file_handler
from jvstable.infra.database import create_engine_from_env
from jvstable.orchestration.audit import audit_load

logger = logging.getLogger(__name__)


def audit_load_cmd(
    log_file: str | None = None,
    progress_key: str | None = None,
    phase: str = "races",
) -> None:
    """
    直近（または指定キー）の指定 phase ロードの処理件数とDB件数を照合する.

    進捗ファイル（logs/load_progress.json）に record_count_by_spec が保存されている
    run について、同じ期間のDB件数と比較する。phase=races で不一致の場合は終了コード 1。
    """
    add_log_file_handler(log_file)
    engine = create_engine_from_env()
    result = audit_load(engine, progress_key=progress_key, phase=phase)

    if result.get("error"):
        print(result["error"])
        raise SystemExit(1)

    result_phase = result.get("phase", phase)
    key = result.get("key", "")
    start_date = result.get("start_date") or "—"
    end_date = result.get("end_date") or "—"
    all_ok = result.get("all_ok", False)

    print(f"監査対象: phase={result_phase}, key={key}, {start_date} ～ {end_date}")
    if result_phase == "masters":
        print(
            "  （期待＝処理したレコード数、実件数＝DBのユニーク件数。同一キーが複数回送られるため期待＞実件数になり得る）"
        )
        um = result.get("UM", {})
        ks = result.get("KS", {})
        ch = result.get("CH", {})
        bn = result.get("BN", {})
        br = result.get("BR", {})
        print(f"  UM(horses):    期待={um.get('expected')} / 実件数={um.get('actual')}")
        print(f"  KS(jockeys):   期待={ks.get('expected')} / 実件数={ks.get('actual')}")
        print(f"  CH(trainers):  期待={ch.get('expected')} / 実件数={ch.get('actual')}")
        print(f"  BN(owners):    期待={bn.get('expected')} / 実件数={bn.get('actual')}")
        print(f"  BR(breeders):  期待={br.get('expected')} / 実件数={br.get('actual')}")
    elif result_phase == "races":
        ra = result.get("RA", {})
        se = result.get("SE", {})
        print(
            f"  RA(races):     期待={ra.get('expected')} / 実件数={ra.get('actual')}  "
            f"{'OK' if ra.get('ok') else '不一致'}"
        )
        print(
            f"  SE(race_entries): 期待={se.get('expected')} / 実件数={se.get('actual')}  "
            f"{'OK' if se.get('ok') else '不一致'}"
        )
    elif result_phase == "mining":
        dm = result.get("DM", {})
        tm = result.get("TM", {})
        print(
            f"  DM(dm_mining_predictions): 期待={dm.get('expected')} / 実件数={dm.get('actual')}  "
            f"{'OK' if dm.get('ok') else '不一致'}"
        )
        print(
            f"  TM(tm_mining_predictions): 期待={tm.get('expected')} / 実件数={tm.get('actual')}  "
            f"{'OK' if tm.get('ok') else '不一致'}"
        )
    else:
        # phase == "odds": 参考表示（1レコード→複数行のため厳密一致は求めない）
        expected = result.get("expected") or {}
        actual = result.get("actual") or {}
        print(
            "  期待（処理レコード数）: O1=%s, O2=%s, O3=%s, O4=%s, HR=%s, H1=%s"
            % (
                expected.get("O1"),
                expected.get("O2"),
                expected.get("O3"),
                expected.get("O4"),
                expected.get("HR"),
                expected.get("H1"),
            )
        )
        print(
            "  実件数（DB）: odds=%s, odds_win_history=%s, payouts=%s, ticket_counts=%s"
            % (
                actual.get("odds"),
                actual.get("odds_win_history"),
                actual.get("payouts"),
                actual.get("ticket_counts"),
            )
        )
    if result_phase == "masters":
        print(
            "結果: 参考（UPSERTのため期待と実件数は一致しないことがある。終了コード 0）"
        )
    else:
        print("結果:", "一致" if all_ok else "不一致あり")
        if not all_ok:
            raise SystemExit(1)
