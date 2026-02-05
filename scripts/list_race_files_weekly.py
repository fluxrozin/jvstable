"""JVOpen で option=2（今週データ）を指定して RACE データを開いたときの
ファイル一覧を出力するテストプログラム.

option=2は「今週データ」モードで、先週のレース結果情報と
次週のレース関連情報を含んだ約1週間分のデータを取得する。

使用方法:
    32bit Python環境で実行すること。
    py -3.12-32 scripts/list_race_files_weekly.py [fromtime]

    fromtime: 読み出し開始ポイント時刻（YYYYMMDDhhmmss形式）
              省略時は1週間前からのデータを取得

例:
    py -3.12-32 scripts/list_race_files_weekly.py 20260101000000
"""

from __future__ import annotations

import platform
import sys
from datetime import datetime, timedelta


def main() -> int:
    """メイン処理."""
    # アーキテクチャチェック
    arch = platform.architecture()[0]
    if arch == "64bit":
        print(
            "エラー: JV-Linkは32bit専用のCOMオブジェクトである。\n"
            "32bit Pythonで実行すること。\n"
            "例: py -3.12-32 scripts/list_race_files_weekly.py",
            file=sys.stderr,
        )
        return 1

    # Windows以外はサポート外
    if platform.system() != "Windows":
        print("エラー: JV-LinkはWindows環境でのみ動作する。", file=sys.stderr)
        return 1

    try:
        import pythoncom
        import win32com.client
        import win32com.client.dynamic
    except ImportError:
        print(
            "エラー: pywin32がインストールされていない。\n"
            "pip install pywin32 でインストールすること。",
            file=sys.stderr,
        )
        return 1

    # fromtimeの設定
    if len(sys.argv) > 1:
        fromtime = sys.argv[1]
    else:
        # デフォルト: 1週間前から
        one_week_ago = datetime.now() - timedelta(days=7)
        fromtime = one_week_ago.strftime("%Y%m%d000000")

    print("=== JVOpen RACE ファイル一覧テスト（option=2: 今週データ）===")
    print("dataspec: RACE")
    print("option: 2（今週データ）")
    print(f"fromtime: {fromtime}")
    print()
    print("※ option=2は先週のレース結果と次週のレース関連情報（約1週間分）を取得")
    print()

    # JV-Link COMオブジェクトの初期化
    progids = ["JVDTLab.JVLink", "JVDTLabLib.JVLink", "JRAVAN.JRAVAN"]
    api = None
    last_error = None

    for progid in progids:
        try:
            api = win32com.client.dynamic.DumbDispatch(progid)
            return_code = api.JVInit("UNKNOWN")
            if return_code != 0:
                print(
                    f"警告: JVInit失敗（ProgID: {progid}）: return_code={return_code}"
                )
                continue
            print(f"JV-Link初期化成功（ProgID: {progid}）")
            break
        except Exception as e:
            last_error = e
            error_code = getattr(e, "args", [None])[0] if hasattr(e, "args") else None
            if error_code in (-2147221005, -2147221164):
                continue
            print(f"エラー: JV-Link初期化失敗: {e}", file=sys.stderr)
            return 1

    if api is None:
        print(
            f"エラー: JV-Linkが見つからない。\n"
            f"JV-Linkがインストールされているか確認すること。\n"
            f"試行したProgID: {', '.join(progids)}\n"
            f"詳細: {last_error}",
            file=sys.stderr,
        )
        return 1

    # JVOpen呼び出し（option=2: 今週データ）
    try:
        readcount = win32com.client.VARIANT(
            pythoncom.VT_BYREF | pythoncom.VT_I4,  # type: ignore[attr-defined]
            0,
        )
        downloadcount = win32com.client.VARIANT(
            pythoncom.VT_BYREF | pythoncom.VT_I4,  # type: ignore[attr-defined]
            0,
        )
        lastfiletimestamp = win32com.client.VARIANT(
            pythoncom.VT_BYREF | pythoncom.VT_BSTR,  # type: ignore[attr-defined]
            "",
        )

        return_code = api.JVOpen(
            "RACE",  # dataspec
            fromtime,  # fromtime
            2,  # option=2（今週データ）
            readcount,
            downloadcount,
            lastfiletimestamp,
        )

        rc = readcount.value if hasattr(readcount, "value") else 0
        dc = downloadcount.value if hasattr(downloadcount, "value") else 0
        lft = lastfiletimestamp.value if hasattr(lastfiletimestamp, "value") else ""

        print("JVOpen結果:")
        print(f"  return_code: {return_code}")
        print(f"  readcount（該当ファイル数）: {rc}")
        print(f"  downloadcount（ダウンロード必要数）: {dc}")
        print(f"  lastfiletimestamp: {lft}")
        print()

        if return_code < 0:
            error_messages = {
                -1: "該当データなし",
                -2: "セットアップダイアログでキャンセル",
                -111: "dataspecパラメータが不正",
                -112: "fromtimeパラメータが不正",
                -115: "optionパラメータが不正",
                -116: "dataspecとoptionの組み合わせが不正",
                -201: "JVInitが行われていない",
                -202: "前回のJVOpenに対してJVCloseが呼ばれていない",
                -301: "認証エラー",
                -302: "利用キーの有効期限切れ",
                -303: "利用キーが設定されていない",
            }
            msg = error_messages.get(return_code, "不明なエラー")
            print(f"JVOpenエラー: {msg}")
            api.JVClose()
            return 1

        # ダウンロード完了を待機
        if dc > 0:
            print("ダウンロード待機中...")
            import time

            while True:
                status = api.JVStatus()
                if status < 0:
                    print(f"JVStatusエラー: {status}", file=sys.stderr)
                    api.JVClose()
                    return 1
                if status >= dc:
                    print(f"ダウンロード完了: {status}/{dc}")
                    break
                print(f"  進捗: {status}/{dc}")
                time.sleep(1)
            print()

        # JVReadでファイル一覧を取得
        print("=" * 60)
        print("ファイル一覧:")
        print("=" * 60)

        file_count = 0
        record_count = 0
        current_file = None
        file_records: dict[str, int] = {}
        record_types: dict[str, int] = {}

        while True:
            buff = win32com.client.VARIANT(
                pythoncom.VT_BYREF | pythoncom.VT_BSTR,  # type: ignore[attr-defined]
                "",
            )
            filename = win32com.client.VARIANT(
                pythoncom.VT_BYREF | pythoncom.VT_BSTR,  # type: ignore[attr-defined]
                "",
            )

            ret = api.JVRead(buff, 60000, filename)

            if ret == 0:
                # EOF
                if current_file:
                    print(f"  レコード数: {file_records.get(current_file, 0)}")
                break
            elif ret == -1:
                # ファイル切り替わり
                if current_file:
                    print(f"  レコード数: {file_records.get(current_file, 0)}")
                continue
            elif ret == -3:
                # ダウンロード中
                import time

                time.sleep(0.5)
                continue
            elif ret < 0:
                print(f"JVReadエラー: {ret}", file=sys.stderr)
                break

            # レコード読み込み成功
            fn = filename.value if hasattr(filename, "value") and filename.value else ""
            data = buff.value if hasattr(buff, "value") and buff.value else ""

            # 新しいファイルの場合
            if fn and fn != current_file:
                if current_file:
                    print(f"  レコード数: {file_records.get(current_file, 0)}")
                current_file = fn
                file_count += 1
                file_records[fn] = 0
                print(f"\n[{file_count}] {fn}")

            # レコードカウント
            if current_file:
                file_records[current_file] = file_records.get(current_file, 0) + 1
            record_count += 1

            # レコード種別を取得（先頭2バイト）
            if data and len(data) >= 2:
                record_type = data[:2]
                record_types[record_type] = record_types.get(record_type, 0) + 1

        # JVClose
        api.JVClose()

        # サマリー
        print()
        print("=" * 60)
        print("サマリー:")
        print("=" * 60)
        print(f"総ファイル数: {file_count}")
        print(f"総レコード数: {record_count}")
        print()
        print("レコード種別ごとの件数:")
        for rt, count in sorted(record_types.items()):
            print(f"  {rt}: {count}件")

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
