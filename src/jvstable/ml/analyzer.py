"""コメント構造化パイプライン（Gemini API）.

race_entries_extra のテキストカラムを LLM で分析し、
構造化した JSON を race_comments_features に格納する。
"""

from __future__ import annotations

import json
import logging
import os
from datetime import date
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from jvstable.infra.database import create_engine_from_env

from .prompts import (
    ANALYSIS_TARGET_COLUMNS,
    PROMPT_MAP,
    PROMPT_VERSION,
    RESPONSE_SCHEMA_MAP,
)

logger = logging.getLogger(__name__)

# Gemini モデル名（環境変数でオーバーライド可能）
DEFAULT_LLM_MODEL = "gemini-2.5-flash"


class CommentAnalyzer:
    """コメント構造化エンジン.

    1 レース × 1 カラム = 1 API コールで処理する。
    """

    def __init__(
        self,
        *,
        llm_model: str | None = None,
        prompt_version: str | None = None,
        dry_run: bool = False,
    ) -> None:
        self.llm_model = llm_model or os.getenv("GEMINI_MODEL", DEFAULT_LLM_MODEL)
        self.prompt_version = prompt_version or PROMPT_VERSION
        self.dry_run = dry_run
        self._engine: Engine | None = None
        self._genai_model: Any = None

    @property
    def engine(self) -> Engine:
        if self._engine is None:
            self._engine = create_engine_from_env()
        return self._engine

    def _get_genai_model(self) -> Any:
        """Gemini モデルのインスタンスを遅延生成する."""
        if self._genai_model is None:
            from google import genai  # type: ignore[unresolved-import]

            api_key = os.environ.get("GEMINI_API_KEY", "")
            if not api_key:
                msg = "GEMINI_API_KEY が設定されていない"
                raise RuntimeError(msg)
            client = genai.Client(api_key=api_key)
            self._genai_model = client
        return self._genai_model

    def fetch_unprocessed_races(
        self,
        target_column: str,
        *,
        race_id: str | None = None,
        since: date | None = None,
    ) -> list[str]:
        """未処理のレース ID を取得する.

        race_comments_features に該当 (target_column, llm_model, prompt_version)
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
            "llm_model": self.llm_model,
            "prompt_version": self.prompt_version,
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
            "  SELECT 1 FROM race_comments_features cf "
            "  WHERE cf.race_id = r.race_id "
            "  AND cf.target_column = :target_column "
            "  AND cf.llm_model = :llm_model "
            "  AND cf.prompt_version = :prompt_version "
            ") "
            "ORDER BY r.race_id DESC"
        )

        with self.engine.connect() as conn:
            rows = conn.execute(text(query), params).fetchall()

        race_ids = [row[0] for row in rows]
        logger.info(
            "未処理レース（%s, %s, %s）: %d 件",
            target_column,
            self.llm_model,
            self.prompt_version,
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

    def build_user_prompt(self, comments: list[dict[str, Any]]) -> str:
        """ユーザープロンプト（コメント一覧）を構築する."""
        lines: list[str] = []
        for c in comments:
            lines.append(f"[{c['horse_number']}] {c['comment']}")
        return "\n".join(lines)

    def call_llm(
        self, system_prompt: str, user_prompt: str, target_column: str
    ) -> list[dict[str, Any]]:
        """Gemini API を呼び出し、構造化 JSON を取得する.

        response_schema に Pydantic モデルを渡し、出力スキーマを強制する。

        Args:
            system_prompt: システムプロンプト（ルーブリック + Few-Shot）
            user_prompt: ユーザープロンプト（コメント一覧）
            target_column: 対象カラム名（スキーマ選択に使用）

        Returns:
            馬ごとの構造化結果のリスト
        """
        client = self._get_genai_model()
        schema_type = RESPONSE_SCHEMA_MAP[target_column]

        response = client.models.generate_content(
            model=self.llm_model,
            contents=[
                {
                    "role": "user",
                    "parts": [{"text": system_prompt + "\n\n" + user_prompt}],
                },
            ],
            config={
                "response_mime_type": "application/json",
                "response_schema": list[schema_type],
                "temperature": 0.0,
            },
        )

        result_text = response.text
        return json.loads(result_text)

    def save_results(
        self,
        race_id: str,
        target_column: str,
        race_date: date,
        results: list[dict[str, Any]],
    ) -> int:
        """構造化結果を race_comments_features に保存する.

        Args:
            race_id: レース ID
            target_column: 対象カラム名
            race_date: レース日付
            results: LLM の出力（馬ごとの JSON 配列）

        Returns:
            保存した行数
        """
        upserted = 0
        with self.engine.begin() as conn:
            for result in results:
                horse_number = result.pop("horse_number", None)
                if horse_number is None:
                    logger.warning("horse_number が欠落: race_id=%s", race_id)
                    continue
                conn.execute(
                    text(
                        "INSERT INTO race_comments_features "
                        "  (race_id, horse_number, race_date, target_column, "
                        "   llm_model, prompt_version, analysis_result) "
                        "VALUES "
                        "  (:race_id, :horse_number, :race_date, :target_column, "
                        "   :llm_model, :prompt_version, :analysis_result) "
                        "ON CONFLICT (race_id, horse_number, target_column, "
                        "  llm_model, prompt_version, race_date) "
                        "DO UPDATE SET "
                        "  analysis_result = EXCLUDED.analysis_result, "
                        "  updated_at = CURRENT_TIMESTAMP"
                    ),
                    {
                        "race_id": race_id,
                        "horse_number": horse_number,
                        "race_date": race_date,
                        "target_column": target_column,
                        "llm_model": self.llm_model,
                        "prompt_version": self.prompt_version,
                        "analysis_result": json.dumps(result, ensure_ascii=False),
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
            保存した行数（dry_run 時は 0）
        """
        system_prompt = PROMPT_MAP[target_column]
        comments = self.fetch_comments_for_race(race_id, target_column)

        if not comments:
            logger.debug("コメントなし: race_id=%s, column=%s", race_id, target_column)
            return 0

        user_prompt = self.build_user_prompt(comments)
        race_date = comments[0]["race_date"]

        if self.dry_run:
            logger.info(
                "[dry-run] race_id=%s, column=%s, 馬数=%d",
                race_id,
                target_column,
                len(comments),
            )
            logger.info(
                "[dry-run] プロンプト:\n%s\n---\n%s", system_prompt[:200], user_prompt
            )
            return 0

        results = self.call_llm(system_prompt, user_prompt, target_column)
        saved = self.save_results(race_id, target_column, race_date, results)
        logger.info(
            "構造化完了: race_id=%s, column=%s, %d 件保存",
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
            target_column: 対象カラム（省略時は全カラム）
            race_id: 特定レースのみ処理
            since: この日付以降のレースのみ対象（バックフィル用）

        Returns:
            処理した合計行数
        """
        columns = [target_column] if target_column else ANALYSIS_TARGET_COLUMNS
        total = 0

        for col in columns:
            race_ids = self.fetch_unprocessed_races(col, race_id=race_id, since=since)
            for rid in race_ids:
                try:
                    total += self.process_race(rid, col)
                except Exception:
                    logger.exception("構造化に失敗: race_id=%s, column=%s", rid, col)
                    continue

        logger.info("構造化パイプライン完了: 合計 %d 件", total)
        return total
