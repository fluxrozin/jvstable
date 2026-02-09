"""JRA-VAN Data Lab. SDK JV-Linkラッパーモジュール（Windows COM経由）.

このモジュールは外部システム（JV-Link COM）との接続を担当するため、
infra/ パッケージに配置される。
"""

import platform
from typing import Any, Optional, Tuple

if platform.system() != "Windows":
    raise RuntimeError("JV-LinkはWindows環境でのみ動作します")


try:
    import pythoncom
    import win32com.client
except ImportError:
    raise ImportError(
        "win32com.clientのインポートに失敗しました。"
        "pywin32がインストールされているか確認してください。"
    )


class JRAVanAPI:
    """JV-Linkラッパークラス."""

    def __init__(self, app_id: str = "UNKNOWN") -> None:
        """
        JV-Linkオブジェクトを初期化.

        Args:
            app_id: アプリケーションID（最大64バイト、半角のみ）
        """
        # Pythonのアーキテクチャをチェック（JV-Linkは32bit専用の可能性が高い）
        arch = platform.architecture()[0]
        if arch == "64bit":
            raise RuntimeError(
                "JV-Linkは32bit専用のCOMオブジェクトです。\n"
                "64bit Pythonからは32bit COMオブジェクトにアクセスできません。\n\n"
                "対処方法:\n"
                "1. 32bit Pythonをインストールしてください\n"
                "   → Python公式サイトから32bit版をダウンロード: https://www.python.org/downloads/\n"
                "   → または、`py -3.11-32` などで32bit Pythonを指定して実行\n"
                "2. 32bit Pythonで仮想環境を作成し直してください\n"
                "   → `py -3.11-32 -m venv .venv32`\n"
                "   → `.venv32\\Scripts\\activate`\n"
                "   → `uv pip install -e .`\n\n"
                f"現在のPythonアーキテクチャ: {arch}"
            )

        # COM を明示的に STA（Single-Threaded Apartment）で初期化する。
        # コンソールアプリでは暗黙初期化に頼ると意図しないアパートメントモデルになるリスクがある。
        # 既に同じモデルで初期化済みの場合は S_FALSE が返るだけで安全である。
        try:
            pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)  # type: ignore[attr-defined]
        except Exception:
            # 既に初期化済み（同一アパートメント）の場合は無視する
            pass

        # 複数のProgIDを試行（公式コミュニティで確認済み: JVDTLab.JVLinkが正しいProgID）
        # 参考: https://developer.jra-van.jp/t/topic/107
        progids = ["JVDTLab.JVLink", "JVDTLabLib.JVLink", "JRAVAN.JRAVAN"]
        last_error = None

        for progid in progids:
            try:
                # win32com.client.dynamic.DumbDispatchを使用して、
                # 出力パラメータを正しく処理できるようにする
                import win32com.client.dynamic

                self.api = win32com.client.dynamic.DumbDispatch(progid)
                # JVInitを呼び出して初期化
                return_code = self.api.JVInit(app_id)
                if return_code != 0:
                    raise RuntimeError(f"JVInitエラー: {return_code}")
                # 成功した場合はループを抜ける
                return
            except Exception as e:
                last_error = e
                error_code = (
                    getattr(e, "args", [None])[0] if hasattr(e, "args") else None
                )
                # 以下のエラーコードは「COMオブジェクトが見つからない/登録されていない」なので、次のProgIDを試す
                # -2147221005: クラス文字列が無効です
                # -2147221164: クラスが登録されていません
                if error_code in (-2147221005, -2147221164):
                    continue
                # その他のエラーは即座に再スロー
                raise RuntimeError(
                    f"JV-Linkの初期化に失敗しました (ProgID: {progid}): {e}"
                )

        # すべてのProgIDで失敗した場合
        error_code = (
            getattr(last_error, "args", [None])[0]
            if hasattr(last_error, "args")
            else None
        )
        # COMオブジェクトが見つからない/登録されていないエラーの場合
        if error_code in (-2147221005, -2147221164):
            error_msg_map = {
                -2147221005: "クラス文字列が無効です",
                -2147221164: "クラスが登録されていません",
            }
            error_msg = error_msg_map.get(error_code, "COMオブジェクトが見つかりません")
            raise RuntimeError(
                f"JV-Linkの初期化に失敗しました ({error_msg})。\n"
                "考えられる原因:\n"
                "1. JV-Linkがインストールされていない\n"
                "   → JRA-VAN Data Lab. SDKから `ＪＶ－Ｌｉｎｋ.exe` を実行してインストールしてください\n"
                "   → URL: https://jra-van.jp/dlb/sdv/sdk.html\n"
                "2. JV-LinkのCOMオブジェクトが正しく登録されていない\n"
                "   → 管理者権限でJV-Linkを再インストールしてください\n"
                "   → インストール後、PCを再起動することを推奨します\n"
                "3. Pythonのアーキテクチャが64bitの場合\n"
                "   → JV-Linkは32bit専用のため、32bit Pythonが必要です\n"
                "   → 現在のPythonアーキテクチャを確認してください\n"
                "4. レジストリの確認方法:\n"
                "   → レジストリエディタで `HKEY_CLASSES_ROOT\\JVDTLab.JVLink` が存在するか確認してください\n"
                "   → 参考: https://developer.jra-van.jp/t/topic/107\n\n"
                f"試行したProgID: {', '.join(progids)}\n"
                f"詳細: {last_error}"
            )
        raise RuntimeError(f"JV-Linkの初期化に失敗しました: {last_error}")

    def jv_open(
        self,
        dataspec: str,
        fromtime: str,
        option: int,
    ) -> Tuple[int, int, int, str]:
        """
        蓄積系データの取得要求.

        Args:
            dataspec: データ種別ID（4桁固定、複数指定可能）
            fromtime: 読み出し開始ポイント時刻（YYYYMMDDhhmmss形式）
                     または開始-終了時刻（YYYYMMDDhhmmss-YYYYMMDDhhmmss形式）
            option: オプション（1=通常データ、2=今週データ、3=セットアップデータ、4=ダイアログ無しセットアップ）

        Returns:
            (return_code, readcount, downloadcount, lastfiletimestamp)のタプル
            - return_code: 0=正常、負の値=エラーコード
            - readcount: 該当する全ファイル数
            - downloadcount: ダウンロードが必要なファイル数
            - lastfiletimestamp: 最も新しいファイルのタイムスタンプ（YYYYMMDDhhmmss形式）
        """
        try:
            # win32com.client.dynamic.DumbDispatchを使用している場合、
            # VARIANTオブジェクトを正しく処理できる
            # pyright: ignore[reportAttributeAccessIssue]
            readcount = win32com.client.VARIANT(
                pythoncom.VT_BYREF | pythoncom.VT_I4,  # type: ignore[attr-defined]
                0,
            )
            # pyright: ignore[reportAttributeAccessIssue]
            downloadcount = win32com.client.VARIANT(
                pythoncom.VT_BYREF | pythoncom.VT_I4,  # type: ignore[attr-defined]
                0,
            )
            # pyright: ignore[reportAttributeAccessIssue]
            lastfiletimestamp = win32com.client.VARIANT(
                pythoncom.VT_BYREF | pythoncom.VT_BSTR,  # type: ignore[attr-defined]
                "",
            )

            return_code = self.api.JVOpen(
                dataspec,
                fromtime,
                option,
                readcount,
                downloadcount,
                lastfiletimestamp,
            )

            # Python ネイティブ値を抽出してから VARIANT を即座に解放する
            rc_val = return_code
            read_val = readcount.value if hasattr(readcount, "value") else 0
            dl_val = downloadcount.value if hasattr(downloadcount, "value") else 0
            ts_val = (
                lastfiletimestamp.value if hasattr(lastfiletimestamp, "value") else ""
            )
            del readcount, downloadcount, lastfiletimestamp

            return (rc_val, read_val, dl_val, ts_val)
        except Exception as e:
            raise RuntimeError(f"JVOpenエラー: {e}")

    def jv_status(self) -> int:
        """
        ダウンロード進捗情報の取得.

        Returns:
            ダウンロード完了ファイル数（負の値の場合はエラーコード）
        """
        try:
            return self.api.JVStatus()
        except Exception as e:
            raise RuntimeError(f"JVStatusエラー: {e}")

    def jv_read(
        self, buffer_size: int = 60000
    ) -> Tuple[int, Optional[str], Optional[str]]:
        """
        JV-Dataの読み込み（文字列バッファ版）.

        Args:
            buffer_size: バッファサイズ

        Returns:
            (return_code, data, filename)のタプル
            - return_code: >0=正常（読み込んだバイト数）、-1=ファイル切替、
                          0=EOF、-3=ダウンロード/解凍待ち、その他負の値=エラー
            - data: 読み込んだデータ（文字列、Shift-JISエンコーディング）
            - filename: 現在読み込み中のファイル名
        """
        try:
            # STA COM のメッセージキューを排出し、内部デッドロックを防止する
            pythoncom.PumpWaitingMessages()  # type: ignore[attr-defined]

            # JVRead の第1・第3引数は「書き込み用バッファ」であるため、
            # DLL が書き込めるだけのサイズを事前に確保する必要がある。
            # 空文字列を渡すとヒープ破壊→無言のフリーズが発生する。
            # （C# SDK: new string('\0', bufferSize) / new string('\0', 256)）
            # pyright: ignore[reportAttributeAccessIssue]
            buff = win32com.client.VARIANT(
                pythoncom.VT_BYREF | pythoncom.VT_BSTR,  # type: ignore[attr-defined]
                "\x00" * buffer_size,
            )
            # pyright: ignore[reportAttributeAccessIssue]
            filename = win32com.client.VARIANT(
                pythoncom.VT_BYREF | pythoncom.VT_BSTR,  # type: ignore[attr-defined]
                "\x00" * 256,
            )

            return_code = self.api.JVRead(buff, buffer_size, filename)

            # Python ネイティブ値を抽出してから VARIANT を即座に解放する
            # バッファは NUL パディングされているため strip("\x00") で除去する
            data_raw = buff.value if hasattr(buff, "value") and buff.value else None
            data = data_raw.strip("\x00") if data_raw else None
            file_name_raw = (
                filename.value
                if hasattr(filename, "value") and filename.value
                else None
            )
            file_name = file_name_raw.strip("\x00") if file_name_raw else None
            del buff, filename

            return (return_code, data, file_name)
        except Exception as e:
            raise RuntimeError(f"JVReadエラー: {e}")

    def jv_gets(
        self, buffer_size: int = 60000
    ) -> Tuple[int, Optional[bytes], Optional[str]]:
        """
        JV-Dataの読み込み（bytes 互換）.

        内部では JVRead（BSTR バッファ版）を使用し、戻り値を bytes に変換する。
        JVGets（バイト配列版）はダウンロード/解凍待ち時にブロックする場合があるが、
        JVRead は return_code=-3 を即座に返すため、呼び出し側で適切に待機できる。

        Args:
            buffer_size: バッファサイズ

        Returns:
            (return_code, data, filename)のタプル
            - return_code: >0=正常（読み込んだバイト数）、-1=ファイル切替、
                          0=EOF、-3=ダウンロード/解凍待ち、その他負の値=エラー
            - data: 読み込んだデータ（bytes、Shift-JISエンコーディング）
            - filename: 現在読み込み中のファイル名
        """
        try:
            # STA COM のメッセージキューを排出し、内部デッドロックを防止する
            pythoncom.PumpWaitingMessages()  # type: ignore[attr-defined]

            # JVRead の第1・第3引数は「書き込み用バッファ」であるため、
            # DLL が書き込めるだけのサイズを事前に確保する必要がある。
            # 空文字列を渡すとヒープ破壊→無言のフリーズが発生する。
            # （C# SDK: new string('\0', bufferSize) / new string('\0', 256)）
            # pyright: ignore[reportAttributeAccessIssue]
            buff = win32com.client.VARIANT(
                pythoncom.VT_BYREF | pythoncom.VT_BSTR,  # type: ignore[attr-defined]
                "\x00" * buffer_size,
            )
            # pyright: ignore[reportAttributeAccessIssue]
            filename = win32com.client.VARIANT(
                pythoncom.VT_BYREF | pythoncom.VT_BSTR,  # type: ignore[attr-defined]
                "\x00" * 256,
            )

            return_code = self.api.JVRead(buff, buffer_size, filename)

            # Python ネイティブ値を抽出してから VARIANT を即座に解放する
            # バッファは NUL パディングされているため strip("\x00") で除去する
            data: Optional[bytes] = None
            if return_code > 0 and buff and hasattr(buff, "value") and buff.value:
                buff_val = buff.value
                if isinstance(buff_val, str):
                    # BSTR (str) → bytes: cp932 でエンコードして元の Shift-JIS バイト列に戻す
                    data = buff_val.strip("\x00").encode("cp932", errors="replace")
                elif isinstance(buff_val, (bytes, bytearray)):
                    data = bytes(buff_val).rstrip(b"\x00")
                del buff_val

            file_name_raw = (
                filename.value
                if hasattr(filename, "value") and filename.value
                else None
            )
            file_name = file_name_raw.strip("\x00") if file_name_raw else None
            del buff, filename

            return (return_code, data, file_name)
        except Exception as e:
            raise RuntimeError(f"JVGetsエラー: {e}")

    def jv_close(self) -> int:
        """
        JV-Data読み込み処理の終了.

        Returns:
            0=正常、負の値=エラーコード
        """
        try:
            return self.api.JVClose()
        except Exception as e:
            raise RuntimeError(f"JVCloseエラー: {e}")

    def jv_rt_open(self, dataspec: str, key: str) -> int:
        """
        リアルタイム系データの取得要求.

        Args:
            dataspec: データ種別ID（4桁固定、1つのみ指定可能）
                     例: 0B30=速報オッズ、0B11=馬体重、0B14=開催情報
            key: 要求キー
                 - レース単位: YYYYMMDDJJRR（例: 202602010511 = 2026/2/1 東京11R）
                 - 開催日単位: YYYYMMDD（0B14のみ）

        Returns:
            return_code:
                >= 0: 成功（読み取りファイル数）
                -1: 該当データなし
                -111: dataspecパラメータ不正
                -114: keyパラメータ不正
                -201: JVInit未実行
                -202: 前回のJVClose未実行
                -301〜-303: 認証エラー
                -401〜-431: サーバーエラー
                -504: サーバーメンテナンス中
        """
        try:
            return self.api.JVRTOpen(dataspec, key)
        except Exception as e:
            raise RuntimeError(f"JVRTOpenエラー: {e}")

    def jv_skip(self) -> None:
        """
        JV-Dataの読みとばし.

        現在読み込み中のファイルにレコードが残っていても
        次のファイルの先頭までファイルポインタを進める。

        蓄積系データは1つのファイルにレコード種別は1種類しか収容されていないため、
        不要なレコード種別を検出した場合にJVSkipを呼び出すことで
        そのファイル内の残りのレコードを効率的にスキップできる。
        """
        try:
            self.api.JVSkip()
        except Exception as e:
            raise RuntimeError(f"JVSkipエラー: {e}")

    def jv_cancel(self) -> None:
        """ダウンロードスレッドの停止."""
        try:
            self.api.JVCancel()
        except Exception as e:
            raise RuntimeError(f"JVCancelエラー: {e}")

    def jv_set_ui_properties(self) -> int:
        """
        JV-Linkの設定変更（ダイアログ版）.

        Returns:
            0=正常、-100=エラー
        """
        try:
            return self.api.JVSetUIProperties()
        except Exception as e:
            raise RuntimeError(f"JVSetUIPropertiesエラー: {e}")

    # 後方互換性のためのメソッド（非推奨）
    def get_race_list(
        self,
        year: int,
        month: int,
        course: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """
        レース一覧を取得（非推奨：JVOpen/JVReadを使用してください）.

        Args:
            year: 年
            month: 月
            course: 競馬場コード（省略可）

        Returns:
            レース情報のリスト
        """
        raise NotImplementedError(
            "このメソッドは非推奨です。"
            "JVOpen/JVReadまたはJVGetsを使用してデータを取得してください。"
        )

    def get_race_result(
        self,
        date: str,
        course: str,
        race_number: int,
    ) -> dict[str, Any]:
        """
        レース結果を取得（非推奨：JVOpen/JVReadを使用してください）.

        Args:
            date: 日付（YYYYMMDD形式）
            course: 競馬場コード
            race_number: レース番号

        Returns:
            レース結果情報
        """
        raise NotImplementedError(
            "このメソッドは非推奨です。"
            "JVOpen/JVReadまたはJVGetsを使用してデータを取得してください。"
        )

    def get_odds(
        self,
        date: str,
        course: str,
        race_number: int,
    ) -> dict[str, Any]:
        """
        オッズ情報を取得（非推奨：JVOpen/JVReadを使用してください）.

        Args:
            date: 日付（YYYYMMDD形式）
            course: 競馬場コード
            race_number: レース番号

        Returns:
            オッズ情報
        """
        raise NotImplementedError(
            "このメソッドは非推奨です。"
            "JVOpen/JVReadまたはJVGetsを使用してデータを取得してください。"
        )

    def get_horse_info(self, horse_id: str) -> dict[str, Any]:
        """
        馬情報を取得（非推奨：JVOpen/JVReadを使用してください）.

        Args:
            horse_id: 馬ID

        Returns:
            馬情報
        """
        raise NotImplementedError(
            "このメソッドは非推奨です。"
            "JVOpen/JVReadまたはJVGetsを使用してデータを取得してください。"
        )
