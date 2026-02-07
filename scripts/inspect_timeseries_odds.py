"""0B41（時系列オッズ）のデータ内容をコンソールに表示する調査スクリプト.

JVRTOpen で dataspec=0B41 を指定し、取得した O1 レコードを
パースしてテーブル形式でコンソールに出力する。
外部ライブラリ不要（pandas/numpy 不要）。

引数には netkeiba 形式の race_id（YYYYKKJJRRNN）を指定する。
DB に接続して開催日を取得し、JVRTOpen key（YYYYMMDDJJRR）に自動変換する。

使用方法:
    32bit Python 環境で実行すること。
    py -3.12-32 scripts/inspect_timeseries_odds.py <race_id>

    race_id: netkeiba 形式（YYYYKKJJRRNN、12桁）
             YYYY=年, KK=場コード, JJ=回次, RR=日次, NN=レース番号

例:
    py -3.12-32 scripts/inspect_timeseries_odds.py 202605010312  # 2026年 東京 1回3日 12R
    py -3.12-32 scripts/inspect_timeseries_odds.py 202609020111  # 2026年 阪神 2回1日 11R
"""

from __future__ import annotations

import os
import platform
import sys
from collections import defaultdict

COURSE_NAMES = {
    "01": "札幌",
    "02": "函館",
    "03": "福島",
    "04": "新潟",
    "05": "東京",
    "06": "中山",
    "07": "中京",
    "08": "京都",
    "09": "阪神",
    "10": "小倉",
}


def _print_table(
    headers: list[str], rows: list[list[str]], *, max_col_width: int = 30
) -> None:
    """簡易テーブル表示（標準ライブラリのみ）."""
    if not rows:
        print("  (データなし)")
        return

    # 各カラムの最大幅を計算
    col_widths = [len(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            if i < len(col_widths):
                col_widths[i] = max(col_widths[i], min(len(cell), max_col_width))

    # ヘッダ出力
    header_line = " | ".join(h.ljust(col_widths[i]) for i, h in enumerate(headers))
    separator = "-+-".join("-" * col_widths[i] for i in range(len(headers)))
    print(f"  {header_line}")
    print(f"  {separator}")

    # データ行出力
    for row in rows:
        cells = []
        for i, cell in enumerate(row):
            w = col_widths[i] if i < len(col_widths) else 10
            truncated = cell[:max_col_width] if len(cell) > max_col_width else cell
            cells.append(truncated.ljust(w))
        print(f"  {' | '.join(cells)}")


def _race_id_to_jvlink_key(race_id: str) -> str | None:
    """netkeiba 形式 race_id を JVRTOpen key に変換する（DB 参照）.

    race_id (YYYYKKJJRRNN) → JVRTOpen key (YYYYMMDDJJRR)
    pg8000 で接続する。
    """
    try:
        import pg8000
    except ImportError:
        print(
            "エラー: pg8000 がインストールされていない。\n"
            "pip install pg8000 でインストールすること。",
            file=sys.stderr,
        )
        return None

    from dotenv import load_dotenv

    load_dotenv()

    db_host = os.getenv("DB_HOST", "localhost")
    db_port = int(os.getenv("DB_PORT", "5432"))
    db_name = os.getenv("DB_NAME", "jvstable_db")
    db_user = os.getenv("DB_USER", "postgres")
    db_password = os.getenv("DB_PASSWORD", "")

    try:
        conn = pg8000.connect(
            host=db_host,
            port=db_port,
            database=db_name,
            user=db_user,
            password=db_password,
        )
        cur = conn.cursor()
        cur.execute(
            "SELECT date, course_cd, race_number FROM races WHERE race_id = %s",
            (race_id,),
        )
        row = cur.fetchone()
        cur.close()
        conn.close()

        if row is None:
            return None

        race_date, course_cd, race_number = row
        date_str = race_date.strftime("%Y%m%d")
        return f"{date_str}{course_cd}{race_number:02d}"

    except Exception as e:
        print(f"DB 接続エラー: {e}", file=sys.stderr)
        return None


def main() -> int:
    """メイン処理."""
    arch = platform.architecture()[0]
    if arch == "64bit":
        print(
            "エラー: JV-Link は 32bit 専用の COM オブジェクトである。\n"
            "32bit Python で実行すること。\n"
            "例: py -3.12-32 scripts/inspect_timeseries_odds.py",
            file=sys.stderr,
        )
        return 1

    if platform.system() != "Windows":
        print("エラー: JV-Link は Windows 環境でのみ動作する。", file=sys.stderr)
        return 1

    try:
        import pythoncom
        import win32com.client
        import win32com.client.dynamic
    except ImportError:
        print(
            "エラー: pywin32 がインストールされていない。\n"
            "pip install pywin32 でインストールすること。",
            file=sys.stderr,
        )
        return 1

    if len(sys.argv) < 2:
        print(
            "使用方法: py -3.12-32 scripts/inspect_timeseries_odds.py <race_id>\n"
            "  race_id: netkeiba 形式（YYYYKKJJRRNN、12桁）\n"
            "  例: 202605010312 = 2026年 東京(05) 1回(01) 3日(03) 12R",
            file=sys.stderr,
        )
        return 1

    race_id = sys.argv[1]
    dataspec = "0B41"

    print("=== 0B41 時系列オッズ 調査 ===")
    print(f"dataspec: {dataspec}")
    print(f"race_id (netkeiba形式): {race_id}")

    # race_id を解析して表示
    if len(race_id) == 12:
        year = race_id[:4]
        kk = race_id[4:6]
        jj = race_id[6:8]
        rr = race_id[8:10]
        nn = race_id[10:12]
        course_name = COURSE_NAMES.get(kk, f"不明({kk})")
        print(f"  → {year}年 {course_name} {int(jj)}回{int(rr)}日 {int(nn)}R")
    else:
        print(
            f"警告: race_id の長さが12桁でない（{len(race_id)}桁）。"
            "YYYYKKJJRRNN 形式か確認すること。",
            file=sys.stderr,
        )
        return 1
    print()

    # DB から JVRTOpen key に変換
    print("DB に接続して JVRTOpen key を取得中...")
    jvlink_key = _race_id_to_jvlink_key(race_id)
    if jvlink_key is None:
        print(
            f"エラー: race_id={race_id} が races テーブルに見つからない。",
            file=sys.stderr,
        )
        return 1

    # JVRTOpen key を解析して表示
    date_part = jvlink_key[:8]
    jj_code = jvlink_key[8:10]
    rr_code = jvlink_key[10:12]
    course_disp = COURSE_NAMES.get(jj_code, f"不明({jj_code})")
    print(
        f"JVRTOpen key: {jvlink_key} "
        f"({date_part[:4]}/{date_part[4:6]}/{date_part[6:8]} "
        f"{course_disp} {int(rr_code)}R)"
    )
    print()

    # JV-Link 初期化
    progids = ["JVDTLab.JVLink", "JVDTLabLib.JVLink", "JRAVAN.JRAVAN"]
    api = None
    last_error = None

    for progid in progids:
        try:
            api = win32com.client.dynamic.DumbDispatch(progid)
            return_code = api.JVInit("UNKNOWN")
            if return_code != 0:
                print(f"警告: JVInit 失敗（ProgID: {progid}）: code={return_code}")
                continue
            print(f"JV-Link 初期化成功（ProgID: {progid}）")
            break
        except Exception as e:
            last_error = e
            error_code = getattr(e, "args", [None])[0] if hasattr(e, "args") else None
            if error_code in (-2147221005, -2147221164):
                continue
            print(f"エラー: JV-Link 初期化失敗: {e}", file=sys.stderr)
            return 1

    if api is None:
        print(
            f"エラー: JV-Link が見つからない。\n"
            f"試行した ProgID: {', '.join(progids)}\n"
            f"詳細: {last_error}",
            file=sys.stderr,
        )
        return 1

    # JVRTOpen で取得
    try:
        return_code = api.JVRTOpen(dataspec, jvlink_key)
        print(f"JVRTOpen return_code: {return_code}")

        if return_code < 0:
            error_messages = {
                -1: "該当データなし（発売前、または時系列未提供）",
                -111: "dataspec パラメータが不正",
                -114: "key パラメータが不正",
                -201: "JVInit が行われていない",
                -202: "前回の JVClose が呼ばれていない",
            }
            msg = error_messages.get(return_code, f"不明なエラー (code={return_code})")
            print(f"JVRTOpen エラー: {msg}")
            api.JVClose()
            return 1

        # レコード読み込み
        raw_records: list[bytes] = []
        while True:
            buff = win32com.client.VARIANT(
                pythoncom.VT_BYREF | pythoncom.VT_BSTR,  # ty: ignore[unresolved-attribute]
                "",
            )
            filename = win32com.client.VARIANT(
                pythoncom.VT_BYREF | pythoncom.VT_BSTR,  # ty: ignore[unresolved-attribute]
                "",
            )
            ret = api.JVRead(buff, 60000, filename)

            if ret == 0:
                break
            elif ret == -1:
                continue
            elif ret == -3:
                import time

                time.sleep(0.5)
                continue
            elif ret < 0:
                print(f"JVRead エラー: {ret}", file=sys.stderr)
                break
            else:
                data = buff.value if hasattr(buff, "value") and buff.value else ""
                if data:
                    if isinstance(data, str):
                        raw_records.append(data.encode("cp932", errors="replace"))
                    else:
                        raw_records.append(data)

        api.JVClose()
        print(f"取得レコード数: {len(raw_records)}")
        print()

        if not raw_records:
            print(
                "データなし。発売前またはこのレースには時系列オッズが提供されていない可能性がある。"
            )
            return 0

        # ── 生データサンプル ──
        print("=" * 70)
        print("生データサンプル（先頭3件）:")
        print("=" * 70)
        for i, rec in enumerate(raw_records[:3]):
            preview = rec[:200]
            print(f"[{i + 1}] len={len(rec)}B")
            print(f"    先頭2B (record_spec): {preview[:2]}")
            print(f"    hex (先頭40B): {preview[:40].hex()}")
            try:
                text_preview = preview.decode("cp932", errors="replace")
                print(f"    text: {text_preview[:120]}")
            except Exception:
                pass
            print()

        # ── parse_record でパース ──
        try:
            from jvstable.parsers import parse_record
        except ImportError:
            print("警告: jvstable パーサをインポートできないため、生データ表示のみ。")
            return 0

        all_rows: list[dict] = []
        record_specs: dict[str, int] = {}

        for rec in raw_records:
            parsed = parse_record(rec)
            if parsed is None:
                spec_bytes = (
                    rec[:2].decode("cp932", errors="replace") if len(rec) >= 2 else "??"
                )
                label = f"UNPARSED({spec_bytes})"
                record_specs[label] = record_specs.get(label, 0) + 1
                continue

            spec = parsed.get("record_spec", "??")
            record_specs[spec] = record_specs.get(spec, 0) + 1

            rows = parsed.get("rows", [])
            if rows:
                for row in rows:
                    row["_record_spec"] = spec
                    row["_announcement_time"] = parsed.get("announcement_time")
                    all_rows.append(row)
            else:
                parsed["_record_spec"] = spec
                all_rows.append(parsed)

        # ── レコード種別の集計 ──
        print("=" * 70)
        print("レコード種別の集計:")
        print("=" * 70)
        for spec, count in sorted(record_specs.items()):
            print(f"  {spec}: {count} 件")
        print()

        if not all_rows:
            print("パース結果が空である。")
            return 0

        # ── カラム一覧 ──
        all_keys: list[str] = []
        seen_keys: set[str] = set()
        for row in all_rows:
            for k in row:
                if k not in seen_keys:
                    all_keys.append(k)
                    seen_keys.add(k)

        print("=" * 70)
        print(f"パース結果: {len(all_rows)} 行 × {len(all_keys)} カラム")
        print("=" * 70)
        print()
        print("--- カラム一覧 ---")
        for k in all_keys:
            # サンプル値
            sample = next(
                (str(r.get(k)) for r in all_rows if r.get(k) is not None), "N/A"
            )
            if len(sample) > 40:
                sample = sample[:40] + "..."
            print(f"  {k:30s}  例: {sample}")
        print()

        # ── 先頭20行をテーブル表示 ──
        display_cols = [k for k in all_keys if not k.startswith("_")]
        # _announcement_time は重要なので含める
        if "_announcement_time" in all_keys:
            display_cols.insert(0, "_announcement_time")
        if "_record_spec" in all_keys:
            display_cols.insert(0, "_record_spec")

        print("--- 先頭20行 ---")
        table_rows = []
        for row in all_rows[:20]:
            table_rows.append([str(row.get(c, "")) for c in display_cols])
        _print_table(display_cols, table_rows)
        print()

        if len(all_rows) > 40:
            print(f"--- 末尾20行（{len(all_rows) - 19}～{len(all_rows)} 行目）---")
            table_rows_tail = []
            for row in all_rows[-20:]:
                table_rows_tail.append([str(row.get(c, "")) for c in display_cols])
            _print_table(display_cols, table_rows_tail)
            print()

        # ── odds_type の分布 ──
        odds_type_counts: dict[str, int] = defaultdict(int)
        for row in all_rows:
            ot = row.get("odds_type")
            if ot is not None:
                odds_type_counts[str(ot)] += 1

        if odds_type_counts:
            print("--- odds_type の分布 ---")
            for ot, count in sorted(odds_type_counts.items(), key=lambda x: -x[1]):
                print(f"  {ot}: {count} 件")
            print()

        # ── 単勝オッズ時系列ピボット ──
        win_rows = [r for r in all_rows if r.get("odds_type") == "win"]
        if win_rows:
            # 馬番を抽出
            def _horse_num(row: dict) -> int | None:
                hn = row.get("horse_numbers")
                if isinstance(hn, list) and len(hn) == 1:
                    return hn[0]
                return None

            # 発表時刻 → {馬番: オッズ}
            time_horse_odds: dict[str, dict[int, str]] = defaultdict(dict)
            horse_nums_set: set[int] = set()

            for row in win_rows:
                t = str(row.get("_announcement_time", ""))
                hn = _horse_num(row)
                odds_val = row.get("odds_value")
                if hn is not None and odds_val is not None:
                    time_horse_odds[t][hn] = str(odds_val)
                    horse_nums_set.add(hn)

            if time_horse_odds and horse_nums_set:
                sorted_times = sorted(time_horse_odds.keys())
                sorted_horses = sorted(horse_nums_set)

                print(
                    f"--- 単勝オッズ時系列ピボット "
                    f"（{len(sorted_times)} 時点 × {len(sorted_horses)} 頭）---"
                )

                headers = ["発表時刻"] + [str(h) for h in sorted_horses]
                pivot_rows = []
                for t in sorted_times:
                    row_data = [t]
                    for h in sorted_horses:
                        row_data.append(time_horse_odds[t].get(h, ""))
                    pivot_rows.append(row_data)

                _print_table(headers, pivot_rows)
                print()

                # 発表時刻の範囲を表示
                print(f"  最初の発表時刻: {sorted_times[0]}")
                print(f"  最後の発表時刻: {sorted_times[-1]}")
                print(f"  発表回数: {len(sorted_times)} 回")
                print()

        # ── 基本統計（数値カラム） ──
        numeric_cols = ["odds_value", "odds_low", "odds_high", "popularity"]
        existing_numeric = [c for c in numeric_cols if c in all_keys]
        if existing_numeric:
            print("--- 数値カラムの統計 ---")
            for col in existing_numeric:
                values = [
                    float(r[col])
                    for r in all_rows
                    if r.get(col) is not None
                    and str(r[col]).replace(".", "").replace("-", "").isdigit()
                ]
                if values:
                    print(
                        f"  {col}: count={len(values)}, "
                        f"min={min(values):.1f}, max={max(values):.1f}, "
                        f"mean={sum(values) / len(values):.2f}"
                    )
                else:
                    print(f"  {col}: (数値データなし)")
            print()

    except Exception as e:
        print(f"エラー: {e}", file=sys.stderr)
        import traceback

        traceback.print_exc()
        try:
            api.JVClose()
        except Exception:
            pass
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
