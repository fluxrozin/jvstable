"""jiro8.sakura.ne.jp の table.c1 の HTML 構造を解析する一時スクリプト。"""

from __future__ import annotations

import urllib.request
from pathlib import Path

from bs4 import BeautifulSoup, Tag


def main() -> None:
    url = "https://jiro8.sakura.ne.jp/index.php?code=2605010401"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as res:
        raw = res.read()
        charset = res.headers.get_content_charset() or "utf-8"
        try:
            html = raw.decode(charset, errors="replace")
        except (UnicodeDecodeError, LookupError):
            html = raw.decode("utf-8", errors="replace")

    soup = BeautifulSoup(html, "lxml")
    table = soup.find("table", class_="c1")
    if not table:
        print("table.c1 not found")
        return

    if not isinstance(table, Tag):
        print("table.c1 is not a Tag element")
        return

    # 直下の tr のみ
    direct_trs = [c for c in table.children if isinstance(c, Tag) and c.name == "tr"]
    # 子孫の tr すべて（find_all）
    all_trs = table.find_all("tr")

    # ネストした table の有無
    nested_tables = table.find_all("table")
    # table.c1 自身を除く
    nested_inside = [t for t in nested_tables if t != table]

    # 馬番行: ラベル「馬番」を含み、セルに 1,2,...,16 のような馬番
    # スピード指数行: ラベル「スピード指数」を含み、セルに小数
    horse_row_idx_all: int | None = None
    speed_row_idx_all: int | None = None
    horse_row_idx_direct: int | None = None
    speed_row_idx_direct: int | None = None

    for i, tr in enumerate(all_trs):
        text = tr.get_text(separator="|", strip=True)
        cells = tr.find_all(["td", "th"])
        cell_texts = [c.get_text(strip=True) for c in cells]
        if "馬番" in text and any(
            c
            in [
                "1",
                "2",
                "3",
                "4",
                "5",
                "6",
                "7",
                "8",
                "9",
                "10",
                "11",
                "12",
                "13",
                "14",
                "15",
                "16",
            ]
            for c in cell_texts
        ):
            horse_row_idx_all = i
        if "スピード指数" in text:
            # 小数らしいセルがあるか
            has_decimal = any(
                _looks_like_speed(s) for s in cell_texts if s and s != "スピード指数"
            )
            if has_decimal:
                speed_row_idx_all = i

    for i, tr in enumerate(direct_trs):
        text = tr.get_text(separator="|", strip=True)
        cells = tr.find_all(["td", "th"])
        cell_texts = [c.get_text(strip=True) for c in cells]
        if "馬番" in text and any(
            c
            in [
                "1",
                "2",
                "3",
                "4",
                "5",
                "6",
                "7",
                "8",
                "9",
                "10",
                "11",
                "12",
                "13",
                "14",
                "15",
                "16",
            ]
            for c in cell_texts
        ):
            horse_row_idx_direct = i
        if "スピード指数" in text:
            has_decimal = any(
                _looks_like_speed(s) for s in cell_texts if s and s != "スピード指数"
            )
            if has_decimal:
                speed_row_idx_direct = i

    # 出力
    out = Path(__file__).parent / "analyze_jiro8_result.txt"
    lines = [
        "=== table.c1 解析結果 ===",
        "",
        f"直下の子 <tr> の数: {len(direct_trs)}",
        f"find_all('tr') による <tr> の総数: {len(all_trs)}",
        "",
        "ネストした table の有無: " + ("あり" if nested_inside else "なし"),
        f"（table.c1 内の table 要素の数: {len(nested_tables)}、自身を除く子孫の table: {len(nested_inside)}）",
        "",
        "--- find_all('tr') での行インデックス（0-based） ---",
        f"馬番行: {horse_row_idx_all}",
        f"スピード指数行: {speed_row_idx_all}",
        "",
        "--- 直下の子 tr のみでの行インデックス（0-based） ---",
        f"馬番行: {horse_row_idx_direct}",
        f"スピード指数行: {speed_row_idx_direct}",
    ]
    text_out = "\n".join(lines)
    print(text_out)
    out.write_text(text_out, encoding="utf-8")
    print(f"\n結果を {out} に書き出した。")


def _looks_like_speed(s: str) -> bool:
    """スピード指数らしい小数か（負も含む）。"""
    s = s.strip()
    if not s:
        return False
    try:
        float(s)
        return "." in s or s.lstrip("-").isdigit()
    except ValueError:
        return False


if __name__ == "__main__":
    main()
