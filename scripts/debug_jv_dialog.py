"""
JV-Link ダイアログのデバッグ用スクリプト（Windows 専用）.

load-data 実行中に DIFN 取得で出るダイアログの「タイトル・クラス名・子コントロール」を
確認し、必要なら OK をプログラムから送信してダイアログを閉じる試行ができる。

使い方:
  uv run python scripts/debug_jv_dialog.py list
      → 現在表示されているトップレベルウィンドウのタイトル・クラス名を一覧表示。
         ダイアログが出ている状態で実行すると、そのウィンドウが一覧に含まれる。

  uv run python scripts/debug_jv_dialog.py inspect --title "部分タイトル"
      → タイトルに「部分タイトル」を含むウィンドウの子コントロール（ボタン等）の
         テキスト・クラス名を表示。ダイアログの「どんな値」が送られるか確認用。

  uv run python scripts/debug_jv_dialog.py send-ok --title "部分タイトル"
      → タイトルに「部分タイトル」を含むウィンドウ内の「OK」「確定」等のボタンを
         探して BM_CLICK を送信。ダイアログを自動で閉じる試行。

  uv run python scripts/debug_jv_dialog.py send-setup-no-kit [--dry-run]
      → 「セットアップ」ダイアログで「スタートキットを持っていない」を選択してから
         OK を送信。--dry-run で送信せず「どのコントロールにどんな値が送られるか」だけ表示。
"""

from __future__ import annotations

import argparse
import sys

if sys.platform != "win32":
    print("このスクリプトは Windows 専用です。")
    sys.exit(1)

import win32api  # noqa: E402  # type: ignore[import-untyped]
import win32con  # noqa: E402
import win32gui  # noqa: E402  # type: ignore[import-untyped]


def _enum_callback(hwnd: int, results: list[tuple[int, str, str]]) -> bool:
    if win32gui.IsWindowVisible(hwnd):
        title = win32gui.GetWindowText(hwnd) or "(無題)"
        try:
            class_name = win32gui.GetClassName(hwnd)
        except Exception:
            class_name = "(取得失敗)"
        results.append((hwnd, title, class_name))
    return True


def _safe_print(s: str) -> None:
    """コンソールで表示可能な形にエスケープして出力する."""
    try:
        print(s)
    except UnicodeEncodeError:
        print(s.encode("utf-8", errors="replace").decode("utf-8"))


def list_windows() -> None:
    """表示中のトップレベルウィンドウを一覧表示する."""
    results: list[tuple[int, str, str]] = []
    win32gui.EnumWindows(_enum_callback, results)
    _safe_print(f"トップレベルウィンドウ数: {len(results)}\n")
    _safe_print("HWND      | タイトル (先頭60文字)                    | クラス名")
    _safe_print("-" * 90)
    for hwnd, title, class_name in results:
        title_short = (title[:60] + "…") if len(title) > 60 else title
        # コンソールで表示できない文字を置換
        safe_title = title_short.encode("cp932", errors="replace").decode("cp932")
        safe_class = class_name.encode("cp932", errors="replace").decode("cp932")
        print(f"{hwnd:<9} | {safe_title:<40} | {safe_class}")


def _enum_children_callback(
    hwnd: int,
    results: list[tuple[int, str, str]],
) -> bool:
    try:
        text = win32gui.GetWindowText(hwnd) or "(無題)"
        class_name = win32gui.GetClassName(hwnd)
        results.append((hwnd, text, class_name))
    except Exception:
        pass
    return True


def inspect_window(title_part: str) -> None:
    """タイトルに title_part を含むウィンドウの子コントロールを表示する."""
    found_hwnds: list[int] = []

    def find_callback(hwnd: int, _: None) -> bool:
        try:
            if not win32gui.IsWindowVisible(hwnd):
                return True
            title = win32gui.GetWindowText(hwnd) or ""
            if title_part in title:
                found_hwnds.append(hwnd)
        except Exception:
            pass
        return True  # 列挙は続行（False で止めると pywin32 でエラーになることがある）

    win32gui.EnumWindows(find_callback, None)
    found_hwnd = found_hwnds[0] if found_hwnds else None
    if found_hwnd is None:
        print(f"タイトルに「{title_part}」を含むウィンドウは見つかりませんでした。")
        return
    children: list[tuple[int, str, str]] = []
    win32gui.EnumChildWindows(found_hwnd, _enum_children_callback, children)
    title = win32gui.GetWindowText(found_hwnd)
    cls = win32gui.GetClassName(found_hwnd)
    print(f"ウィンドウ: HWND={found_hwnd}, タイトル={title!r}, クラス={cls!r}")
    print(f"子コントロール数: {len(children)}\n")
    print("HWND      | テキスト (先頭40文字)           | クラス名")
    print("-" * 75)
    for hwnd, text, class_name in children:
        text_short = (text[:40] + "…") if len(text) > 40 else text
        print(f"{hwnd:<9} | {text_short:<35} | {class_name}")


def send_ok_to_window(title_part: str) -> None:
    """タイトルに title_part を含むウィンドウ内の OK/確定ボタンを探して BM_CLICK を送る."""
    found_hwnds: list[int] = []

    def find_callback(hwnd: int, _: None) -> bool:
        try:
            if not win32gui.IsWindowVisible(hwnd):
                return True
            title = win32gui.GetWindowText(hwnd) or ""
            if title_part in title:
                found_hwnds.append(hwnd)
        except Exception:
            pass
        return True

    win32gui.EnumWindows(find_callback, None)
    found_hwnd = found_hwnds[0] if found_hwnds else None
    if found_hwnd is None:
        print(f"タイトルに「{title_part}」を含むウィンドウは見つかりませんでした。")
        return
    # 子のうちボタン系でテキストが OK/確定/はい 等のものを探す
    ok_texts = ("OK", "ok", "確定", "はい", "Yes", "ＯＫ")
    button_hwnd: int | None = None

    def find_button_callback(hwnd: int, _: None) -> bool:
        nonlocal button_hwnd
        try:
            text = (win32gui.GetWindowText(hwnd) or "").strip()
            if text in ok_texts or text == "ＯＫ":
                button_hwnd = hwnd
                return False
        except Exception:
            pass
        return True

    win32gui.EnumChildWindows(found_hwnd, find_button_callback, None)
    if button_hwnd is None:
        print("OK/確定ボタンに相当する子コントロールが見つかりませんでした。")
        print("list でウィンドウを確認し、inspect で子のテキストを確認してください。")
        return
    # BM_CLICK = 0x00F5
    win32api.SendMessage(button_hwnd, win32con.BM_CLICK, 0, 0)
    print("BM_CLICK を送信しました。")


def _find_window_by_title(title_part: str) -> int | None:
    """タイトルに title_part を含む表示中ウィンドウの HWND を返す。複数ある場合は先頭。"""
    found_hwnds: list[int] = []

    def find_callback(hwnd: int, _: None) -> bool:
        try:
            if not win32gui.IsWindowVisible(hwnd):
                return True
            title = win32gui.GetWindowText(hwnd) or ""
            if title_part in title:
                found_hwnds.append(hwnd)
        except Exception:
            pass
        return True

    win32gui.EnumWindows(find_callback, None)
    return found_hwnds[0] if found_hwnds else None


def _get_children(hwnd: int) -> list[tuple[int, str, str]]:
    """ウィンドウの子コントロールを (hwnd, text, class_name) のリストで返す。"""
    children: list[tuple[int, str, str]] = []
    win32gui.EnumChildWindows(hwnd, _enum_children_callback, children)
    return children


def _print_send_value(
    label: str, hwnd: int, text: str, msg: int = win32con.BM_CLICK
) -> None:
    """送信する値（HWND・コントロールID・テキスト・メッセージ）を表示する。"""
    try:
        ctrl_id = win32gui.GetDlgCtrlID(hwnd)
        ctrl_id_str = str(ctrl_id)
    except Exception:
        ctrl_id_str = "(取得失敗)"
    msg_hex = f"0x{msg:04X}" if msg else "0"
    print(f"  {label}: HWND={hwnd}, コントロールID={ctrl_id_str}, テキスト={text!r}")
    print(f"     → 送信: メッセージ=BM_CLICK ({msg_hex}), wParam=0, lParam=0")


def send_setup_no_kit(dry_run: bool = False) -> None:
    """「セットアップ」ダイアログで「スタートキットを持っていない」を選び OK を送る。"""
    parent = _find_window_by_title("セットアップ")
    if parent is None:
        print("タイトルに「セットアップ」を含むウィンドウは見つかりませんでした。")
        return
    children = _get_children(parent)
    no_kit_text = "持っていない"
    no_kit_hwnd: int | None = None
    no_kit_label: str = ""
    ok_hwnd: int | None = None
    for ch_hwnd, text, class_name in children:
        if class_name != "Button":
            continue
        t = (text or "").strip()
        if no_kit_text in text and no_kit_hwnd is None:
            no_kit_hwnd = ch_hwnd
            no_kit_label = text or "(無題)"
        if t == "OK":
            ok_hwnd = ch_hwnd
    if no_kit_hwnd is None:
        print("「スタートキットを持っていない」ボタンが見つかりませんでした。")
        return
    if ok_hwnd is None:
        print("OK ボタンが見つかりませんでした。")
        return
    print("送信する値（アプリが受信するメッセージ）:")
    _print_send_value("1. スタートキットを持っていない", no_kit_hwnd, no_kit_label)
    _print_send_value("2. OK", ok_hwnd, "OK")
    if dry_run:
        print("(--dry-run のため送信は行いません)")
        return
    win32api.SendMessage(no_kit_hwnd, win32con.BM_CLICK, 0, 0)
    win32api.SendMessage(ok_hwnd, win32con.BM_CLICK, 0, 0)
    print("送信しました。")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="JV-Link ダイアログのデバッグ（一覧・子コントロール確認・OK送信）"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="表示中のトップレベルウィンドウを一覧表示")
    insp = sub.add_parser(
        "inspect", help="指定タイトルを含むウィンドウの子コントロールを表示"
    )
    insp.add_argument("--title", "-t", required=True, help="ウィンドウタイトルの一部")
    send = sub.add_parser(
        "send-ok", help="指定タイトルを含むウィンドウの OK ボタンを送信"
    )
    send.add_argument("--title", "-t", required=True, help="ウィンドウタイトルの一部")
    setup_parser = sub.add_parser(
        "send-setup-no-kit",
        help="セットアップダイアログで「スタートキットを持っていない」を選んで OK 送信",
    )
    setup_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="送信せず、どのコントロールにどんな値が送られるかだけ表示する",
    )
    args = parser.parse_args()

    if args.command == "list":
        list_windows()
    elif args.command == "inspect":
        inspect_window(args.title)
    elif args.command == "send-ok":
        send_ok_to_window(args.title)
    elif args.command == "send-setup-no-kit":
        send_setup_no_kit(dry_run=getattr(args, "dry_run", False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
