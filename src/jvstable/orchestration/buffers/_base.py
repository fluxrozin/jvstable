"""バッファクラスの共通定義.

ETL 処理で使用する各種バッファの基盤となる型やユーティリティを提供する。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import text

logger = logging.getLogger(__name__)

# 型エイリアス
Conn = Any


def tune_etl_session(conn: Any) -> None:
    """ETL バルクロード用にセッションパラメータをチューニングする.

    - synchronous_commit=off: WAL の同期書き込みを省略（2〜5 倍高速化）。
      クラッシュ時に直近の数百ミリ秒のコミットが失われる可能性があるが、
      ETL はウォーターマークで再実行可能なため許容する。
    - work_mem=128MB: ソート・ハッシュ操作のメモリを増やす。
      バッチ INSERT ON CONFLICT のハッシュ結合やインデックス検索に効果がある。
    - jit=off: 短い UPSERT クエリでは JIT コンパイルのオーバーヘッドの方が
      大きいため無効化する。
    """
    conn.execute(text("SET synchronous_commit = off"))
    conn.execute(text("SET work_mem = '128MB'"))
    conn.execute(text("SET jit = off"))
