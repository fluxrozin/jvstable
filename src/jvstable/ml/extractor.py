"""kb_stable_comment からコメント本文を抽出する.

競馬ブックの厩舎コメント（kb_stable_comment）には馬名・評価記号・
出典などのプレフィックスが含まれている。これを正規表現で除去し、
ピュアなコメント本文を kb_stable_comment_extracted に格納する。

フォーマット A（【】形式）::

    ○オロパタジン【相沢師】前走はオーバーペース。…
    → 前走はオーバーペース。…

フォーマット B（師名―― 形式）::

    ○プルパレイ(ワンパンチを)
    北村助手――７歳馬だけに上積みはどうかと思いますが、…
    → ７歳馬だけに上積みはどうかと思いますが、…
"""

from __future__ import annotations

import logging
import re
from datetime import date
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from jvstable.infra.database import create_engine_from_env

logger = logging.getLogger(__name__)

# ── 抽出用正規表現 ────────────────────────────────────────────────
#
# 形式 A: [評価記号][馬名]【[出典]】[コメント]
_RE_FORMAT_A = re.compile(r"^[^【]*【[^】]+】\s*(.+)", re.DOTALL)

# 形式 B: [評価記号][馬名]([見出し])\n　[出典]――[コメント]
# ダッシュは ―（U+2015）、─（U+2500）、—（U+2014）、–（U+2013）等の
# バリアントに対応する。
_RE_FORMAT_B = re.compile(
    r"^.+?[（(][^)）]*[）)]\s*\n\s*\S+?[―─—–]{1,2}\s*(.+)",
    re.DOTALL,
)


def extract_kb_comment(raw: str) -> str:
    """kb_stable_comment からプレフィックスを除去してコメント本文を返す.

    形式 A（【】区切り）と形式 B（師名―― 区切り）の 2 パターンを
    順に試行する。いずれにも一致しない場合は元テキストをそのまま返す。

    Args:
        raw: kb_stable_comment の生テキスト

    Returns:
        抽出済みコメント本文
    """
    if not raw:
        return raw

    # 形式 A: 【出典】以降を取得
    m = _RE_FORMAT_A.match(raw)
    if m:
        return m.group(1).strip()

    # 形式 B: ―― 以降を取得
    m = _RE_FORMAT_B.match(raw)
    if m:
        return m.group(1).strip()

    # パターン不一致: 元テキストを返す
    return raw.strip()


class CommentExtractor:
    """kb_stable_comment の抽出エンジン.

    race_entries_extra の kb_stable_comment を正規表現で処理し、
    kb_stable_comment_extracted に保存する。
    """

    def __init__(self) -> None:
        self._engine: Engine | None = None

    @property
    def engine(self) -> Engine:
        if self._engine is None:
            self._engine = create_engine_from_env()
        return self._engine

    def fetch_target_rows(
        self,
        *,
        race_id: str | None = None,
        since: date | None = None,
        until: date | None = None,
        force: bool = False,
    ) -> list[dict[str, Any]]:
        """処理対象の行を取得する.

        force=False（デフォルト）の場合は kb_stable_comment_extracted が
        NULL の行のみ返す。force=True の場合は処理済みを含む全行を返す。

        Args:
            race_id: 特定レースのみ処理する場合に指定
            since: この日付以降のレースのみ対象
            until: この日付以前のレースのみ対象
            force: True の場合は処理済みも含めて返す

        Returns:
            [{"id": int, "race_id": str, "horse_number": int,
              "race_date": date, "kb_stable_comment": str}, ...]
        """
        params: dict[str, Any] = {}
        filters: list[str] = [
            "kb_stable_comment IS NOT NULL",
            "kb_stable_comment != ''",
        ]

        if race_id:
            filters.append("race_id = :race_id")
            params["race_id"] = race_id

        if since:
            filters.append("race_date >= :since")
            params["since"] = since

        if until:
            filters.append("race_date <= :until")
            params["until"] = until

        if not force:
            filters.append("kb_stable_comment_extracted IS NULL")

        where = " AND ".join(filters)
        query = (
            "SELECT id, race_id, horse_number, race_date, kb_stable_comment "
            f"FROM race_entries_extra WHERE {where} "
            "ORDER BY race_date DESC, race_id, horse_number"
        )

        with self.engine.connect() as conn:
            rows = conn.execute(text(query), params).fetchall()

        result = [
            {
                "id": row[0],
                "race_id": row[1],
                "horse_number": row[2],
                "race_date": row[3],
                "kb_stable_comment": row[4],
            }
            for row in rows
        ]
        mode = "強制上書き" if force else "未処理のみ"
        logger.info("抽出対象（%s）: %d 件", mode, len(result))
        return result

    def save_extracted(
        self,
        rows: list[dict[str, Any]],
    ) -> int:
        """抽出結果を kb_stable_comment_extracted に保存する.

        Args:
            rows: fetch_target_rows で取得した行に "extracted" キーを追加したもの

        Returns:
            更新した行数
        """
        updated = 0
        with self.engine.begin() as conn:
            for row in rows:
                conn.execute(
                    text(
                        "UPDATE race_entries_extra "
                        "SET kb_stable_comment_extracted = :extracted, "
                        "    updated_at = CURRENT_TIMESTAMP "
                        "WHERE id = :id AND race_date = :race_date"
                    ),
                    {
                        "id": row["id"],
                        "race_date": row["race_date"],
                        "extracted": row["extracted"],
                    },
                )
                updated += 1
        return updated

    def run(
        self,
        *,
        race_id: str | None = None,
        since: date | None = None,
        until: date | None = None,
        force: bool = False,
        batch_size: int = 1000,
    ) -> int:
        """抽出パイプラインを実行する.

        Args:
            race_id: 特定レースのみ処理
            since: この日付以降のレースのみ対象
            until: この日付以前のレースのみ対象
            force: 処理済みも含めて強制再処理する
            batch_size: DB 保存のバッチサイズ

        Returns:
            処理した合計行数
        """
        rows = self.fetch_target_rows(
            race_id=race_id, since=since, until=until, force=force
        )

        if not rows:
            logger.info("抽出対象なし")
            return 0

        # 抽出処理
        for row in rows:
            row["extracted"] = extract_kb_comment(row["kb_stable_comment"])

        # バッチ保存
        total = 0
        for i in range(0, len(rows), batch_size):
            batch = rows[i : i + batch_size]
            saved = self.save_extracted(batch)
            total += saved
            logger.info("保存: %d/%d 件", total, len(rows))

        logger.info("抽出パイプライン完了: %d 件", total)
        return total
