"""コメントベクトル化パイプライン（Ruri v3-70m）.

race_entries_extra のテキストカラムをローカルの Embedding モデルで
ベクトル化し、race_comments_embeddings に格納する。
"""

from __future__ import annotations

import logging
import os
from datetime import date
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from jvstable.infra.database import create_engine_from_env

from .prompts import EMBEDDING_TARGET_COLUMNS

logger = logging.getLogger(__name__)

# モデル名（環境変数でオーバーライド可能）
DEFAULT_EMBEDDING_MODEL = "cl-nagoya/ruri-v3-70m"


class CommentEmbedder:
    """コメントベクトル化エンジン.

    1 レース分をバッチでエンコードし、race_comments_embeddings に格納する。
    """

    def __init__(
        self,
        *,
        embedding_model: str | None = None,
    ) -> None:
        self.embedding_model = embedding_model or os.getenv(
            "EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL
        )
        self._engine: Engine | None = None
        self._model: Any = None

    @property
    def engine(self) -> Engine:
        if self._engine is None:
            self._engine = create_engine_from_env()
        return self._engine

    def _get_model(self) -> Any:
        """sentence-transformers モデルを遅延ロードする."""
        if self._model is None:
            from sentence_transformers import SentenceTransformer  # type: ignore[unresolved-import]

            logger.info("Embedding モデルをロード中: %s", self.embedding_model)
            self._model = SentenceTransformer(self.embedding_model)
            logger.info("Embedding モデルのロード完了")
        return self._model

    def fetch_unprocessed_races(
        self,
        target_column: str,
        *,
        race_id: str | None = None,
        since: date | None = None,
    ) -> list[str]:
        """未処理のレース ID を取得する.

        race_comments_embeddings に該当 (target_column, embedding_model)
        のレコードが存在しないレースを返す。

        Args:
            target_column: 対象カラム名
            race_id: 特定レースのみ処理する場合に指定
            since: この日付以降のレースのみ対象

        Returns:
            未処理の race_id リスト（降順）
        """
        if race_id:
            return [race_id]

        params: dict[str, Any] = {
            "target_column": target_column,
            "embedding_model": self.embedding_model,
        }

        date_filter = ""
        if since:
            date_filter = "AND r.race_date >= :since "
            params["since"] = since

        query = (
            "SELECT DISTINCT r.race_id "
            "FROM races r "
            "JOIN race_entries_extra ex ON ex.race_id = r.race_id "
            f"WHERE ex.{target_column} IS NOT NULL "
            f"AND ex.{target_column} != '' "
            f"{date_filter}"
            "AND NOT EXISTS ( "
            "  SELECT 1 FROM race_comments_embeddings ce "
            "  WHERE ce.race_id = r.race_id "
            "  AND ce.target_column = :target_column "
            "  AND ce.embedding_model = :embedding_model "
            ") "
            "ORDER BY r.race_id DESC"
        )

        with self.engine.connect() as conn:
            rows = conn.execute(text(query), params).fetchall()

        race_ids = [row[0] for row in rows]
        logger.info(
            "未処理レース（%s, %s）: %d 件",
            target_column,
            self.embedding_model,
            len(race_ids),
        )
        return race_ids

    def fetch_comments_for_race(
        self, race_id: str, target_column: str
    ) -> list[dict[str, Any]]:
        """1 レース分のコメントを取得する.

        Args:
            race_id: レース ID
            target_column: 対象カラム名

        Returns:
            [{"horse_number": int, "comment": str, "race_date": date}, ...]
        """
        query = (
            "SELECT horse_number, "
            f"  {target_column} AS comment, "
            "  race_date "
            "FROM race_entries_extra "
            "WHERE race_id = :race_id "
            f"AND {target_column} IS NOT NULL "
            f"AND {target_column} != '' "
            "ORDER BY horse_number"
        )

        with self.engine.connect() as conn:
            rows = conn.execute(text(query), {"race_id": race_id}).fetchall()

        return [
            {
                "horse_number": row[0],
                "comment": row[1],
                "race_date": row[2],
            }
            for row in rows
        ]

    def encode_texts(self, texts: list[str]) -> list[list[float]]:
        """テキストをベクトル化する.

        Ruri モデルは "query: " プレフィックスを要求する。

        Args:
            texts: エンコードするテキストのリスト

        Returns:
            正規化済みベクトルのリスト
        """
        model = self._get_model()
        prefixed = [f"query: {t}" for t in texts]
        vectors = model.encode(prefixed, normalize_embeddings=True)
        return vectors.tolist()

    def save_results(
        self,
        race_id: str,
        target_column: str,
        comments: list[dict[str, Any]],
        vectors: list[list[float]],
    ) -> int:
        """ベクトル化結果を race_comments_embeddings に保存する.

        Args:
            race_id: レース ID
            target_column: 対象カラム名
            comments: コメント情報（horse_number, comment, race_date）
            vectors: 対応するベクトル

        Returns:
            保存した行数
        """
        upserted = 0
        with self.engine.begin() as conn:
            for comment, vector in zip(comments, vectors):
                vector_str = "[" + ",".join(str(v) for v in vector) + "]"
                conn.execute(
                    text(
                        "INSERT INTO race_comments_embeddings "
                        "  (race_id, horse_number, race_date, target_column, "
                        "   embedding_model, vector_data, source_text) "
                        "VALUES "
                        "  (:race_id, :horse_number, :race_date, :target_column, "
                        "   :embedding_model, :vector_data, :source_text) "
                        "ON CONFLICT (race_id, horse_number, target_column, "
                        "  embedding_model) "
                        "DO UPDATE SET "
                        "  vector_data = EXCLUDED.vector_data, "
                        "  source_text = EXCLUDED.source_text"
                    ),
                    {
                        "race_id": race_id,
                        "horse_number": comment["horse_number"],
                        "race_date": comment["race_date"],
                        "target_column": target_column,
                        "embedding_model": self.embedding_model,
                        "vector_data": vector_str,
                        "source_text": comment["comment"],
                    },
                )
                upserted += 1
        return upserted

    def process_race(self, race_id: str, target_column: str) -> int:
        """1 レース × 1 カラムを処理する.

        Args:
            race_id: レース ID
            target_column: 対象カラム名

        Returns:
            保存した行数
        """
        comments = self.fetch_comments_for_race(race_id, target_column)

        if not comments:
            logger.debug("コメントなし: race_id=%s, column=%s", race_id, target_column)
            return 0

        texts = [c["comment"] for c in comments]
        vectors = self.encode_texts(texts)
        saved = self.save_results(race_id, target_column, comments, vectors)
        logger.info(
            "ベクトル化完了: race_id=%s, column=%s, %d 件保存",
            race_id,
            target_column,
            saved,
        )
        return saved

    def run(
        self,
        *,
        target_column: str | None = None,
        race_id: str | None = None,
        since: date | None = None,
    ) -> int:
        """パイプラインを実行する.

        Args:
            target_column: 対象カラム（省略時は全 5 カラム）
            race_id: 特定レースのみ処理
            since: この日付以降のレースのみ対象（バックフィル用）

        Returns:
            処理した合計行数
        """
        columns = [target_column] if target_column else EMBEDDING_TARGET_COLUMNS
        total = 0

        for col in columns:
            race_ids = self.fetch_unprocessed_races(col, race_id=race_id, since=since)
            for rid in race_ids:
                try:
                    total += self.process_race(rid, col)
                except Exception:
                    logger.exception(
                        "ベクトル化に失敗: race_id=%s, column=%s", rid, col
                    )
                    continue

        logger.info("ベクトル化パイプライン完了: 合計 %d 件", total)
        return total
