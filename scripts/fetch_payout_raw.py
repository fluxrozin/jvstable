"""
指定レースIDの払戻（HR）データを JRA-VAN (JV-Link) から取得し、生データをコンソールに表示する.

実行: Windows 32bit Python で JV-Link が利用可能な環境で
  uv run python scripts/fetch_payout_raw.py
  または
  uv run python scripts/fetch_payout_raw.py 202606010801

レースIDは12桁（年4+競馬場2+回次2+日次2+レース2）。fromtime は先頭8桁を YYYYMMDD とみなし 000000 を付与する。
未来日や該当データが無い日だと JVOpen がエラー（return_code≠0）を返す。過去のレースIDで試すこと。
"""

import sys
import time

from jvstable.jra_api import JRAVanAPI
from jvstable.jv_data_parser import parse_record


def _wait_for_download(api: JRAVanAPI, downloadcount: int) -> None:
    """ダウンロード完了を待機."""
    while True:
        status = api.jv_status()
        if status < 0:
            raise RuntimeError(f"ダウンロードエラー: {status}")
        if status == downloadcount:
            break
        time.sleep(0.1)


def fetch_payout_raw(race_id: str) -> None:
    """
    指定 race_id の払戻（HR）レコードを JV-Link から取得し、生データとパース結果をコンソールに表示する.
    """
    # race_id 先頭8桁を YYYYMMDD とみなし fromtime を生成
    if len(race_id) < 8:
        print(f"race_id は8桁以上必要です: {race_id}")
        return
    fromtime = race_id[:8] + "000000"

    api = JRAVanAPI()
    try:
        return_code, readcount, downloadcount, _ = api.jv_open(
            dataspec="RACE",
            fromtime=fromtime,
            option=1,
        )
        if return_code != 0:
            print(f"JVOpen エラー: return_code={return_code}")
            print(
                "  （例: 負の値=エラー。該当データなし・未来日・認証エラー(-301/-303)等の可能性。"
            )
            print(f"  fromtime={fromtime} は race_id 先頭8桁から生成しています。")
            return
        if readcount == 0:
            print(
                "該当するデータがありません（readcount=0）。fromtime を調整してください。"
            )
            return
        if downloadcount > 0:
            _wait_for_download(api, downloadcount)

        buffer_size = 60000
        found = False
        while True:
            rc, data, _ = api.jv_gets(buffer_size)
            if rc == 0:
                break
            if rc < 0:
                if rc == -1:
                    continue  # ファイル切替
                print(f"JVGets エラー: return_code={rc}")
                break
            if not data:
                continue
            parsed = parse_record(data)
            if not parsed:
                continue
            if parsed.get("record_spec") != "HR":
                continue
            if parsed.get("race_id") != race_id:
                continue
            found = True
            print("=== 生データ（hex） ===")
            print(data.hex())
            print("\n=== 生データ（repr, Shift-JIS 解釈） ===")
            try:
                print(repr(data.decode("cp932", errors="replace")))
            except Exception:
                print(repr(data))
            print("\n=== パース結果 ===")
            for k, v in parsed.items():
                print(f"  {k}: {v}")
        if not found:
            print(f"race_id={race_id} の HR レコードは見つかりませんでした。")
    finally:
        try:
            api.jv_close()
        except Exception as e:
            print(f"JVClose: {e}")


def main() -> None:
    race_id = "202606010801"
    if len(sys.argv) > 1:
        race_id = sys.argv[1].strip()
    if len(race_id) != 12:
        print(f"race_id は12桁で指定してください: {race_id}")
        return
    fetch_payout_raw(race_id)


if __name__ == "__main__":
    main()
