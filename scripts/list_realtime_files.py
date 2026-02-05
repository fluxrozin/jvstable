"""JVRTOpen で dataspec=0B30 を指定してリアルタイム系データを取得し、
ファイル一覧を出力するテストプログラム.

JVRTOpenはリアルタイム系データの取得要求を行う。
dataspecは4桁固定で1つのデータ種別IDのみ指定可能。

keyの形式はdataspecの提供単位によって異なる:
- 0B30（速報オッズ全賭式）: レース単位（YYYYMMDDJJRR）
- 0B11（速報馬体重）: レース単位（YYYYMMDDJJRR）
- 0B12（速報レース情報・成績確定後）: レース単位（YYYYMMDDJJRR）
- 0B14（速報開催情報・一括）: 開催日単位（YYYYMMDD）
- 0B15（速報レース情報・出走馬名表～）: レース単位（YYYYMMDDJJRR）
- 0B16（速報開催情報・指定）: イベントパラメータ

使用方法:
    32bit Python環境で実行すること。
    py -3.12-32 scripts/list_realtime_files.py [key] [dataspec]

    key: 要求キー
         - レース単位: YYYYMMDDJJRR（例: 202602010501 = 2026/2/1 東京1R）
           JJ: 場コード（01=札幌, 02=函館, 03=福島, 04=新潟, 05=東京,
                        06=中山, 07=中京, 08=京都, 09=阪神, 10=小倉）
           RR: レース番号（01-12）
         - 開催日単位: YYYYMMDD（0B14のみ）
         デフォルト: 202602010501（2026/2/1 東京1R）
    dataspec: データ種別ID（4桁）
              デフォルト: 0B30

例:
    py -3.12-32 scripts/list_realtime_files.py 202602010501 0B30  # 東京1R オッズ
    py -3.12-32 scripts/list_realtime_files.py 202602010511 0B30  # 東京11R オッズ
    py -3.12-32 scripts/list_realtime_files.py 202602010501 0B11  # 東京1R 馬体重
    py -3.12-32 scripts/list_realtime_files.py 20260201 0B14      # 開催情報一括
"""

from __future__ import annotations

import platform
import sys


def main() -> int:
    """メイン処理."""
    # アーキテクチャチェック
    arch = platform.architecture()[0]
    if arch == "64bit":
        print(
            "エラー: JV-Linkは32bit専用のCOMオブジェクトである。\n"
            "32bit Pythonで実行すること。\n"
            "例: py -3.12-32 scripts/list_realtime_files.py",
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

    # パラメータの設定
    # 0B30はレース単位なので、デフォルトはYYYYMMDDJJRR形式
    key = sys.argv[1] if len(sys.argv) > 1 else "202602010501"  # 2026/2/1 東京1R
    dataspec = sys.argv[2] if len(sys.argv) > 2 else "0B30"

    print("=== JVRTOpen リアルタイム系データ ファイル一覧テスト ===")
    print(f"dataspec: {dataspec}")
    print(f"key: {key}")
    print()

    # keyの形式を判定
    if len(key) == 8:
        print("keyの形式: 開催日単位（YYYYMMDD）")
        print("  ※ 0B14（速報開催情報・一括）で使用")
    elif len(key) == 10:
        print("keyの形式: 場単位（YYYYMMDDJJ）")
    elif len(key) == 12:
        print("keyの形式: レース単位（YYYYMMDDJJRR）")
        print("  ※ 0B30, 0B11, 0B12, 0B15等で使用")
        # key解析
        date_part = key[:8]
        jj = key[8:10]
        rr = key[10:12]
        course_names = {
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
        course_name = course_names.get(jj, f"不明({jj})")
        print(f"  日付: {date_part[:4]}/{date_part[4:6]}/{date_part[6:8]}")
        print(f"  競馬場: {course_name}")
        print(f"  レース: {int(rr)}R")
    elif len(key) == 16:
        print("keyの形式: レース単位（YYYYMMDDJJKKHHRR）")
    else:
        print(f"keyの形式: 不明（長さ: {len(key)}）")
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

    # JVRTOpen呼び出し
    try:
        return_code = api.JVRTOpen(dataspec, key)

        print("JVRTOpen結果:")
        print(f"  return_code: {return_code}")
        print()

        if return_code < 0:
            error_messages = {
                -1: "該当データなし",
                -111: "dataspecパラメータが不正",
                -114: "keyパラメータが不正",
                -201: "JVInitが行われていない",
                -202: "前回のJVOpen/JVRTOpenに対してJVCloseが呼ばれていない",
                -211: "レジストリ内容が不正",
                -301: "認証エラー",
                -302: "利用キーの有効期限切れ",
                -303: "利用キーが設定されていない",
                -401: "JV-Link内部エラー",
                -411: "サーバーエラー（HTTP 404）",
                -412: "サーバーエラー（HTTP 403）",
                -413: "サーバーエラー（その他）",
                -421: "サーバーエラー（応答不正）",
                -431: "サーバーエラー（アプリケーション内部エラー）",
                -504: "サーバーメンテナンス中",
            }
            msg = error_messages.get(return_code, "不明なエラー")
            print(f"JVRTOpenエラー: {msg}")
            api.JVClose()
            return 1

        # JVReadでデータを取得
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
                # ファイル切り替わり（JVRTOpenでは通常1ファイルのみ）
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

            # 最初の数レコードの内容をサンプル表示
            if record_count <= 3:
                preview = data[:100] if data else ""
                print(f"    サンプル[{record_count}]: {preview}...")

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
