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

from .prompts import EMBEDDING_COLUMN_FALLBACKS, EMBEDDING_TARGET_COLUMNS

logger = logging.getLogger(__name__)

# SQL に埋め込む target_column の許可リスト
_ALLOWED_COLUMNS = frozenset(EMBEDDING_TARGET_COLUMNS)


def _validate_target_column(target_column: str) -> None:
    """target_column が許可リストに含まれることを検証する.

    f-string で SQL に埋め込むため、想定外の値を拒否する。

    Raises:
        ValueError: 許可されていないカラム名の場合
    """
    if target_column not in _ALLOWED_COLUMNS:
        msg = f"不正な target_column: {target_column!r}（許可: {sorted(_ALLOWED_COLUMNS)}）"
        raise ValueError(msg)


def _column_expr(target_column: str) -> str:
    """SQL のカラム式を返す.

    フォールバック先が定義されている場合は COALESCE で包む。
    例: ``COALESCE(kb_stable_comment_extracted, kb_stable_comment)``
    """
    fallback = EMBEDDING_COLUMN_FALLBACKS.get(target_column)
    if fallback:
        return f"COALESCE({target_column}, {fallback})"
    return target_column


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
        """sentence-transformers モデルを遅延ロードする.

        HF_HUB_OFFLINE=1 でキャッシュが存在しない場合は、一時的に
        オフラインモードを解除してダウンロードを試みる。
        """
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            logger.info("Embedding モデルをロード中: %s", self.embedding_model)
            try:
                self._model = SentenceTransformer(self.embedding_model)
            except OSError:
                if os.getenv("HF_HUB_OFFLINE") == "1":
                    logger.warning(
                        "オフラインモードでキャッシュが見つからないため、"
                        "モデルをダウンロードする: %s",
                        self.embedding_model,
                    )
                    saved = os.environ.pop("HF_HUB_OFFLINE")
                    try:
                        self._model = SentenceTransformer(self.embedding_model)
                    finally:
                        os.environ["HF_HUB_OFFLINE"] = saved
                else:
                    raise
            logger.info("Embedding モデルのロード完了")
        return self._model

    def fetch_target_races(
        self,
        target_column: str,
        *,
        race_id: str | None = None,
        since: date | None = None,
        until: date | None = None,
        force: bool = False,
    ) -> list[str]:
        """処理対象のレース ID を取得する.

        force=False（デフォルト）の場合は race_comments_embeddings に該当
        (target_column, embedding_model) のレコードが存在しないレースのみ返す。
        force=True の場合は処理済みを含む全レースを返す。

        Args:
            target_column: 対象カラム名
            race_id: 特定レースのみ処理する場合に指定
            since: この日付以降のレースのみ対象
            until: この日付以前のレースのみ対象
            force: True の場合は処理済みレースも含めて返す

        Returns:
            対象 race_id リスト（降順）

        Raises:
            ValueError: target_column が許可リスト外の場合
        """
        _validate_target_column(target_column)

        if race_id:
            return [race_id]

        params: dict[str, Any] = {
            "target_column": target_column,
            "embedding_model": self.embedding_model,
        }

        date_filter = ""
        if since:
            date_filter += "AND r.race_date >= :since "
            params["since"] = since
        if until:
            date_filter += "AND r.race_date <= :until "
            params["until"] = until

        not_exists_filter = ""
        if not force:
            not_exists_filter = (
                "AND NOT EXISTS ( "
                "  SELECT 1 FROM race_comments_embeddings ce "
                "  WHERE ce.race_id = r.race_id "
                "  AND ce.target_column = :target_column "
                "  AND ce.embedding_model = :embedding_model "
                ") "
            )

        col_expr = _column_expr(target_column)
        query = (
            "SELECT DISTINCT r.race_id "
            "FROM races r "
            "JOIN race_entries_extra ex ON ex.race_id = r.race_id "
            f"WHERE {col_expr} IS NOT NULL "
            f"AND {col_expr} != '' "
            f"{date_filter}"
            f"{not_exists_filter}"
            "ORDER BY r.race_id DESC"
        )

        with self.engine.connect() as conn:
            rows = conn.execute(text(query), params).fetchall()

        race_ids = [row[0] for row in rows]
        mode = "強制上書き" if force else "未処理のみ"
        logger.info(
            "対象レース（%s, %s, %s）: %d 件",
            target_column,
            self.embedding_model,
            mode,
            len(race_ids),
        )
        return race_ids

    def fetch_comments_for_race(
        self, race_id: str, target_column: str
    ) -> list[dict[str, Any]]:
        """1 レース分のコメントを取得する.

        フォールバックが定義されているカラムの場合、_extracted が NULL なら
        元カラムの値を使用する（COALESCE）。

        Args:
            race_id: レース ID
            target_column: 対象カラム名

        Returns:
            [{"horse_number": int, "comment": str, "race_date": date}, ...]

        Raises:
            ValueError: target_column が許可リスト外の場合
        """
        _validate_target_column(target_column)

        col_expr = _column_expr(target_column)
        query = (
            "SELECT horse_number, "
            f"  {col_expr} AS comment, "
            "  race_date "
            "FROM race_entries_extra "
            "WHERE race_id = :race_id "
            f"AND {col_expr} IS NOT NULL "
            f"AND {col_expr} != '' "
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
        until: date | None = None,
        force: bool = False,
    ) -> int:
        """パイプラインを実行する.

        Args:
            target_column: 対象カラム（省略時は全 5 カラム）
            race_id: 特定レースのみ処理
            since: この日付以降のレースのみ対象
            until: この日付以前のレースのみ対象
            force: 処理済みレースも含めて強制再処理する

        Returns:
            処理した合計行数
        """
        columns = [target_column] if target_column else EMBEDDING_TARGET_COLUMNS
        total = 0

        for col in columns:
            race_ids = self.fetch_target_races(
                col, race_id=race_id, since=since, until=until, force=force
            )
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
