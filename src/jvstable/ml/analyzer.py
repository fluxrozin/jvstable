"""コメント構造化パイプライン（OpenAI Responses API）.

race_entries_extra のテキストカラムを LLM で分析し、
構造化した JSON を race_comments_features に格納する。

通常モード（日次更新）と Batch API モード（初回バックフィル / 再生成）
の 2 つの動作モードを持つ。
"""

from __future__ import annotations

import json
import logging
import os
import time
from datetime import date
from pathlib import Path
from typing import Any

from openai.lib._parsing._responses import (
    type_to_text_format_param as _type_to_text_format_param,
)
from pydantic import BaseModel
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

# SQL に埋め込む target_column の許可リスト
_ALLOWED_COLUMNS = frozenset(ANALYSIS_TARGET_COLUMNS)


def _validate_target_column(target_column: str) -> None:
    """target_column が許可リストに含まれることを検証する.

    f-string で SQL に埋め込むため、想定外の値を拒否する。

    Raises:
        ValueError: 許可されていないカラム名の場合
    """
    if target_column not in _ALLOWED_COLUMNS:
        msg = f"不正な target_column: {target_column!r}（許可: {sorted(_ALLOWED_COLUMNS)}）"
        raise ValueError(msg)


# OpenAI モデル名（環境変数でオーバーライド可能）
DEFAULT_LLM_MODEL = "gpt-5-nano-2025-08-07"

# デフォルトの reasoning effort
DEFAULT_REASONING_EFFORT = "medium"

# バッチ API のポーリング間隔（秒）
_BATCH_POLL_INTERVAL = 60
# バッチ API のタイムアウト（秒）= 24 時間
_BATCH_TIMEOUT = 86400
# バッチ用 JSONL の出力先
_BATCH_DIR = Path("data/batch")


def _extract_text_from_response_body(response_body: dict[str, Any]) -> str | None:
    """Responses API のバッチ結果からテキストコンテンツを抽出する."""
    for item in response_body.get("output", []):
        if item.get("type") == "message":
            for part in item.get("content", []):
                if part.get("type") == "output_text":
                    return part.get("text")
    return None


def _is_insufficient_quota_error(exc: Exception) -> bool:
    """OpenAI の quota 超過エラーかどうかを判定する."""
    code = getattr(exc, "code", None)
    if code == "insufficient_quota":
        return True
    return "insufficient_quota" in str(exc).lower()


class CommentAnalyzer:
    """コメント構造化エンジン.

    1 レース × 1 カラム = 1 API コールで処理する。
    OpenAI Responses API を使用する。
    """

    def __init__(
        self,
        *,
        llm_model: str | None = None,
        prompt_version: str | None = None,
        dry_run: bool = False,
        batch_mode: bool = False,
        reasoning_effort: str = DEFAULT_REASONING_EFFORT,
        store: bool = False,
    ) -> None:
        self.llm_model = llm_model or os.getenv("OPENAI_MODEL", DEFAULT_LLM_MODEL)
        self.prompt_version = prompt_version or PROMPT_VERSION
        self.dry_run = dry_run
        self.batch_mode = batch_mode
        self.reasoning_effort = reasoning_effort
        self.store = store
        self._engine: Engine | None = None
        self._openai_client: Any = None

    @property
    def engine(self) -> Engine:
        if self._engine is None:
            self._engine = create_engine_from_env()
        return self._engine

    def _get_openai_client(self) -> Any:
        """OpenAI クライアントを遅延生成する."""
        if self._openai_client is None:
            from openai import OpenAI

            api_key = os.environ.get("OPENAI_API_KEY", "")
            if not api_key:
                msg = "OPENAI_API_KEY が設定されていない"
                raise RuntimeError(msg)
            self._openai_client = OpenAI(api_key=api_key)
        return self._openai_client

    # ── DB 操作 ──────────────────────────────────────────────────────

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

        force=False（デフォルト）の場合は race_comments_features に該当
        (target_column, llm_model, prompt_version) のレコードが存在しない
        レースのみ返す。force=True の場合は処理済みを含む全レースを返す。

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
            "llm_model": self.llm_model,
            "prompt_version": self.prompt_version,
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
                "  SELECT 1 FROM race_comments_features cf "
                "  WHERE cf.race_id = r.race_id "
                "  AND cf.target_column = :target_column "
                "  AND cf.llm_model = :llm_model "
                "  AND cf.prompt_version = :prompt_version "
                ") "
            )

        query = (
            "SELECT DISTINCT r.race_id "
            "FROM races r "
            "JOIN race_entries_extra ex ON ex.race_id = r.race_id "
            f"WHERE ex.{target_column} IS NOT NULL "
            f"AND ex.{target_column} != '' "
            f"{date_filter}"
            f"{not_exists_filter}"
            "ORDER BY r.race_id DESC"
        )

        with self.engine.connect() as conn:
            rows = conn.execute(text(query), params).fetchall()

        race_ids = [row[0] for row in rows]
        mode = "強制上書き" if force else "未処理のみ"
        logger.info(
            "対象レース（%s, %s, %s, %s）: %d 件",
            target_column,
            self.llm_model,
            self.prompt_version,
            mode,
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

        Raises:
            ValueError: target_column が許可リスト外の場合
        """
        _validate_target_column(target_column)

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

    # ── プロンプト構築 ────────────────────────────────────────────────

    def build_user_prompt(self, comments: list[dict[str, Any]]) -> str:
        """ユーザープロンプト（コメント一覧）を構築する."""
        lines: list[str] = []
        for c in comments:
            lines.append(f"[{c['horse_number']}] {c['comment']}")
        return "\n".join(lines)

    # ── リクエスト構築（通常 API / Batch API 共通） ──────────────────────

    def _build_request_body(
        self,
        system_prompt: str,
        user_prompt: str,
        target_column: str,
    ) -> dict[str, Any]:
        """Responses API リクエストボディの共通パラメータを構築する.

        通常 API (``call_llm``) と Batch API (``_build_batch_request``) の
        双方で同一のボディを生成し、リクエスト差異をなくす。

        ``text.format`` は SDK 内部関数 ``type_to_text_format_param()`` で
        生成するため、``responses.parse(text_format=...)`` と完全に同一の
        strict JSON Schema が適用される。
        """
        schema_type: type[BaseModel] = RESPONSE_SCHEMA_MAP[target_column]
        text_format = _type_to_text_format_param(schema_type)

        return {
            "model": self.llm_model,
            "instructions": system_prompt,
            "input": [{"role": "user", "content": user_prompt}],
            "text": {"format": text_format},
            "reasoning": {"effort": self.reasoning_effort},
            "store": self.store,
        }

    # ── 通常 API 呼び出し ─────────────────────────────────────────────

    def call_llm(
        self, system_prompt: str, user_prompt: str, target_column: str
    ) -> list[dict[str, Any]]:
        """OpenAI Responses API を呼び出し、構造化 JSON を取得する.

        responses.parse() を使用し、Pydantic モデルで
        出力スキーマを強制する（Structured Outputs）。

        Args:
            system_prompt: システムプロンプト（ルーブリック + Few-Shot）
            user_prompt: ユーザープロンプト（コメント一覧）
            target_column: 対象カラム名（スキーマ選択に使用）

        Returns:
            馬ごとの構造化結果のリスト
        """
        client = self._get_openai_client()
        schema_type = RESPONSE_SCHEMA_MAP[target_column]
        body = self._build_request_body(system_prompt, user_prompt, target_column)

        response = client.responses.parse(
            model=body["model"],
            instructions=body["instructions"],
            input=body["input"],
            text_format=schema_type,
            reasoning=body["reasoning"],
            store=body["store"],
        )

        parsed = response.output_parsed
        if parsed is None:
            logger.warning("LLM 応答のパースに失敗: refusal の可能性")
            return []
        return [item.model_dump() for item in parsed.comments]

    # ── DB 保存 ────────────────────────────────────────────────────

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

    # ── 通常モード（1レースずつ処理） ─────────────────────────────────

    def process_race(self, race_id: str, target_column: str) -> int:
        """1 レース × 1 カラムを処理する（通常モード）.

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

    # ── Batch API モード ──────────────────────────────────────────────

    def _build_batch_request(
        self,
        race_id: str,
        target_column: str,
        system_prompt: str,
        user_prompt: str,
    ) -> dict[str, Any]:
        """Batch API 用の JSONL 1 行分のリクエストを構築する（Responses API 形式）.

        ``_build_request_body()`` で同期 API と共通のボディを生成し、
        Batch API のエンベロープ（``custom_id``, ``method``, ``url``）で包む。
        """
        return {
            "custom_id": f"{race_id}-{target_column}",
            "method": "POST",
            "url": "/v1/responses",
            "body": self._build_request_body(system_prompt, user_prompt, target_column),
        }

    def _write_batch_jsonl(
        self,
        requests: list[dict[str, Any]],
    ) -> Path:
        """バッチリクエストを JSONL ファイルに書き出す.

        Returns:
            書き出したファイルパス
        """
        _BATCH_DIR.mkdir(parents=True, exist_ok=True)
        timestamp = time.strftime("%Y%m%d_%H%M%S")
        path = _BATCH_DIR / f"batch_{timestamp}.jsonl"

        with path.open("w", encoding="utf-8") as f:
            for req in requests:
                f.write(json.dumps(req, ensure_ascii=False) + "\n")

        logger.info("バッチ JSONL 書き出し: %s（%d 件）", path, len(requests))
        return path

    def _submit_batch(self, jsonl_path: Path) -> str:
        """JSONL をアップロードしてバッチジョブを送信する.

        Returns:
            バッチ ID
        """
        client = self._get_openai_client()

        with jsonl_path.open("rb") as f:
            uploaded = client.files.create(file=f, purpose="batch")
        logger.info("ファイルアップロード完了: file_id=%s", uploaded.id)

        batch = client.batches.create(
            input_file_id=uploaded.id,
            endpoint="/v1/responses",
            completion_window="24h",
        )
        logger.info("バッチジョブ送信: batch_id=%s", batch.id)
        return batch.id

    def _poll_batch(self, batch_id: str) -> Any:
        """バッチの完了をポーリングで待機する.

        Returns:
            完了したバッチオブジェクト

        Raises:
            RuntimeError: タイムアウトまたはバッチ失敗時
        """
        client = self._get_openai_client()
        elapsed = 0

        while elapsed < _BATCH_TIMEOUT:
            batch = client.batches.retrieve(batch_id)
            status = batch.status
            logger.info(
                "バッチ状態: %s（%d 秒経過、completed=%s, failed=%s, total=%s）",
                status,
                elapsed,
                batch.request_counts.completed,
                batch.request_counts.failed,
                batch.request_counts.total,
            )

            if status == "completed":
                return batch
            if status in ("failed", "expired", "cancelled"):
                msg = f"バッチが {status} で終了: {batch.errors}"
                raise RuntimeError(msg)

            time.sleep(_BATCH_POLL_INTERVAL)
            elapsed += _BATCH_POLL_INTERVAL

        msg = f"バッチがタイムアウト（{_BATCH_TIMEOUT}秒）: batch_id={batch_id}"
        raise RuntimeError(msg)

    def _process_batch_results(
        self,
        batch: Any,
        race_date_map: dict[str, date],
    ) -> tuple[int, list[str]]:
        """バッチ結果を DB に保存し、失敗分の custom_id を返す.

        Args:
            batch: 完了したバッチオブジェクト
            race_date_map: custom_id → race_date のマッピング

        Returns:
            (保存件数, 失敗した custom_id のリスト)
        """
        client = self._get_openai_client()
        total_saved = 0
        failed_ids: list[str] = []

        # 成功結果の処理
        if batch.output_file_id:
            content = client.files.content(batch.output_file_id)
            for line in content.text.strip().split("\n"):
                if not line:
                    continue
                result_obj = json.loads(line)
                custom_id: str = result_obj["custom_id"]
                response_body = result_obj.get("response", {}).get("body", {})

                race_id, target_column = custom_id.rsplit("-", 1)
                race_date = race_date_map.get(custom_id)
                if race_date is None:
                    logger.warning("race_date が見つからない: custom_id=%s", custom_id)
                    failed_ids.append(custom_id)
                    continue

                try:
                    content_str = _extract_text_from_response_body(response_body)
                    if content_str is None:
                        failed_ids.append(custom_id)
                        continue

                    parsed = json.loads(content_str)
                    comments = parsed.get("comments", [])

                    saved = self.save_results(
                        race_id, target_column, race_date, comments
                    )
                    total_saved += saved
                except Exception:
                    logger.exception("バッチ結果の処理に失敗: custom_id=%s", custom_id)
                    failed_ids.append(custom_id)

        # エラーファイルの処理（部分失敗の検出）
        if batch.error_file_id:
            error_content = client.files.content(batch.error_file_id)
            for line in error_content.text.strip().split("\n"):
                if not line:
                    continue
                error_obj = json.loads(line)
                cid = error_obj.get("custom_id", "")
                error_detail = error_obj.get("error", {})
                logger.warning(
                    "バッチ個別エラー: custom_id=%s, error=%s",
                    cid,
                    error_detail,
                )
                if cid and cid not in failed_ids:
                    failed_ids.append(cid)

        return total_saved, failed_ids

    def _retry_failed_online(
        self,
        failed_ids: list[str],
        race_date_map: dict[str, date],
    ) -> int:
        """バッチで失敗したリクエストを通常 API でリトライする.

        Args:
            failed_ids: 失敗した custom_id のリスト（{race_id}-{target_column}）
            race_date_map: custom_id → race_date のマッピング

        Returns:
            リトライで保存した件数
        """
        if not failed_ids:
            return 0

        logger.info("バッチ失敗分を通常 API でリトライ: %d 件", len(failed_ids))
        total = 0
        for cid in failed_ids:
            race_id, target_column = cid.rsplit("-", 1)
            try:
                total += self.process_race(race_id, target_column)
            except Exception as exc:
                if _is_insufficient_quota_error(exc):
                    logger.error(
                        "OpenAI API の quota 不足を検知したため、"
                        "バッチ失敗分の通常 API リトライを中断: race_id=%s, column=%s",
                        race_id,
                        target_column,
                    )
                    break
                logger.exception(
                    "リトライ失敗: race_id=%s, column=%s", race_id, target_column
                )
        return total

    def _run_batch(
        self,
        *,
        target_column: str | None = None,
        since: date | None = None,
        until: date | None = None,
        force: bool = False,
    ) -> int:
        """Batch API で一括処理する.

        Args:
            target_column: 対象カラム（省略時は全カラム）
            since: この日付以降のレースのみ対象
            until: この日付以前のレースのみ対象
            force: 処理済みレースも含めて強制再処理する

        Returns:
            処理した合計行数
        """
        columns = [target_column] if target_column else ANALYSIS_TARGET_COLUMNS
        all_requests: list[dict[str, Any]] = []
        race_date_map: dict[str, date] = {}

        # 対象レースのリクエストを収集
        for col in columns:
            system_prompt = PROMPT_MAP[col]
            race_ids = self.fetch_target_races(
                col, since=since, until=until, force=force
            )

            for rid in race_ids:
                comments = self.fetch_comments_for_race(rid, col)
                if not comments:
                    continue

                user_prompt = self.build_user_prompt(comments)
                race_dt = comments[0]["race_date"]
                custom_id = f"{rid}-{col}"
                race_date_map[custom_id] = race_dt

                req = self._build_batch_request(rid, col, system_prompt, user_prompt)
                all_requests.append(req)

        if not all_requests:
            logger.info("バッチ処理対象なし")
            return 0

        logger.info("バッチリクエスト: %d 件", len(all_requests))

        if self.dry_run:
            logger.info("[dry-run] バッチ JSONL を書き出し（送信しない）")
            self._write_batch_jsonl(all_requests)
            return 0

        # JSONL 書き出し → アップロード → バッチ送信 → ポーリング
        jsonl_path = self._write_batch_jsonl(all_requests)
        batch_id = self._submit_batch(jsonl_path)
        batch = self._poll_batch(batch_id)

        # 結果処理
        total_saved, failed_ids = self._process_batch_results(batch, race_date_map)
        logger.info("バッチ結果: %d 件保存、%d 件失敗", total_saved, len(failed_ids))

        # 失敗分を通常 API でリトライ
        retry_saved = self._retry_failed_online(failed_ids, race_date_map)
        total_saved += retry_saved

        # JSONL ファイルの後始末
        try:
            jsonl_path.unlink()
            logger.info("バッチ JSONL 削除: %s", jsonl_path)
        except OSError:
            logger.warning("バッチ JSONL の削除に失敗: %s", jsonl_path)

        return total_saved

    # ── メインエントリポイント ─────────────────────────────────────────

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

        batch_mode が True の場合は Batch API で一括処理する。
        False の場合は通常 API で 1 レースずつ処理する。

        Args:
            target_column: 対象カラム（省略時は全カラム）
            race_id: 特定レースのみ処理（batch_mode 時は無視される）
            since: この日付以降のレースのみ対象
            until: この日付以前のレースのみ対象
            force: 処理済みレースも含めて強制再処理する

        Returns:
            処理した合計行数
        """
        if self.batch_mode:
            if race_id:
                logger.warning("batch_mode では race_id は無視される")
            total = self._run_batch(
                target_column=target_column,
                since=since,
                until=until,
                force=force,
            )
        else:
            columns = [target_column] if target_column else ANALYSIS_TARGET_COLUMNS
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
                            "構造化に失敗: race_id=%s, column=%s", rid, col
                        )
                        continue

        logger.info("構造化パイプライン完了: 合計 %d 件", total)
        return total
