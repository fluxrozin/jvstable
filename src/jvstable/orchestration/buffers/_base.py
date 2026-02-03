"""バッファクラスの共通定義.

ETL 処理で使用する各種バッファの基盤となる型やユーティリティを提供する。
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

# 型エイリアス
Conn = Any
