"""JV-Link リアルタイムデータ API サーバー.

C# ブリッジ経由で JV-Link COM からリアルタイムデータを取得し、
HTTP API として提供するサーバー。

使用方法:
    uv run python -m jvstable.api  # 開発サーバー起動
    uv run uvicorn jvstable.api:app --host 0.0.0.0 --port 8032  # 本番起動
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from jvstable.cli.realtime import (
    DATASPEC_BODY_WEIGHT,
    DATASPEC_KAISAI,
    DATASPECS_RACE_UNIT,
    fetch_realtime_data,
    netkeiba_to_jvlink_key,
    save_realtime_records,
)
from jvstable.infra.database import create_engine_from_env
from jvstable.infra.jra_api import JRAVanAPI

logger = logging.getLogger(__name__)

app = FastAPI(
    title="JV-Link Realtime API",
    description="JV-Link COM リアルタイムデータ API（C# ブリッジ経由）",
    version="0.1.0",
)

# グローバルな JV-Link API インスタンス（サーバー起動時に初期化）
_api: JRAVanAPI | None = None


class RealtimeRequest(BaseModel):
    """リアルタイムデータ取得リクエスト."""

    race_id: str = Field(..., description="レースID（netkeiba形式 or JVLink形式）")
    dataspecs: list[str] | None = Field(
        None, description="取得するdataspecのリスト（省略時はデフォルト）"
    )
    include_body_weight: bool = Field(True, description="馬体重を取得するか")
    save_to_db: bool = Field(True, description="DBに保存するか")


class KaisaiRequest(BaseModel):
    """開催情報取得リクエスト."""

    target_date: str = Field(..., description="対象日（YYYY-MM-DD形式）")
    save_to_db: bool = Field(True, description="DBに保存するか")


class RealtimeResponse(BaseModel):
    """リアルタイムデータ取得レスポンス."""

    success: bool
    race_id: str
    records_count: int
    saved_counts: dict[str, int] | None = None
    error: str | None = None


class KaisaiResponse(BaseModel):
    """開催情報取得レスポンス."""

    success: bool
    target_date: str
    records_count: int
    saved_counts: dict[str, int] | None = None
    error: str | None = None


class HealthResponse(BaseModel):
    """ヘルスチェックレスポンス."""

    status: str
    jvlink_available: bool
    timestamp: str


def get_api() -> JRAVanAPI:
    """JV-Link API インスタンスを取得する."""
    global _api
    if _api is None:
        try:
            _api = JRAVanAPI(app_id="JVSTABLE")
        except RuntimeError as e:
            logger.error("JV-Link初期化失敗: %s", e)
            raise HTTPException(status_code=503, detail=f"JV-Link初期化失敗: {e}")
    return _api


@app.get("/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    """ヘルスチェック."""
    jvlink_available = False
    try:
        get_api()
        jvlink_available = True
    except HTTPException:
        pass

    return HealthResponse(
        status="ok" if jvlink_available else "degraded",
        jvlink_available=jvlink_available,
        timestamp=datetime.now().isoformat(),
    )


@app.post("/realtime/race", response_model=RealtimeResponse)
def fetch_race_realtime(request: RealtimeRequest) -> RealtimeResponse:
    """指定レースのリアルタイムデータを取得する."""
    api = get_api()
    engine = create_engine_from_env()

    race_id = request.race_id
    jvlink_key: str | None = None

    # race_id の形式を判定（12桁で5-8桁目がMMDD形式なら JVLink形式）
    if len(race_id) == 12:
        # JVLink形式: YYYYMMDDJJRR（年+月日+場コード+レース番号）
        # netkeiba形式の場合は DB から変換が必要
        middle = race_id[4:8]
        try:
            month = int(middle[:2])
            day = int(middle[2:])
            if 1 <= month <= 12 and 1 <= day <= 31:
                jvlink_key = race_id
        except ValueError:
            pass

    # JVLink形式でなければ netkeiba形式として変換
    if jvlink_key is None:
        with engine.connect() as conn:
            jvlink_key = netkeiba_to_jvlink_key(conn, race_id)
            if jvlink_key is None:
                return RealtimeResponse(
                    success=False,
                    race_id=race_id,
                    records_count=0,
                    error=f"レースが見つかりません: {race_id}",
                )

    # dataspecs を決定
    dataspecs = request.dataspecs
    if dataspecs is None:
        dataspecs = DATASPECS_RACE_UNIT.copy()
        if request.include_body_weight:
            dataspecs.append(DATASPEC_BODY_WEIGHT)

    # データ取得
    all_records: list[str] = []
    for dataspec in dataspecs:
        return_code, records = fetch_realtime_data(api, dataspec, jvlink_key)
        if return_code >= 0:
            all_records.extend(records)
        elif return_code != -1:  # -1 は該当データなし（正常）
            logger.warning("dataspec=%s 取得失敗: code=%d", dataspec, return_code)

    # DB保存
    saved_counts: dict[str, int] | None = None
    if request.save_to_db and all_records:
        with engine.connect() as conn:
            saved_counts = save_realtime_records(conn, all_records, "second")
            conn.commit()

    return RealtimeResponse(
        success=True,
        race_id=race_id,
        records_count=len(all_records),
        saved_counts=saved_counts,
    )


@app.post("/realtime/kaisai", response_model=KaisaiResponse)
def fetch_kaisai_realtime(request: KaisaiRequest) -> KaisaiResponse:
    """指定日の開催情報を取得する."""
    api = get_api()
    engine = create_engine_from_env()

    try:
        target_date = datetime.strptime(request.target_date, "%Y-%m-%d").date()
    except ValueError:
        return KaisaiResponse(
            success=False,
            target_date=request.target_date,
            records_count=0,
            error="日付形式が不正です（YYYY-MM-DD）",
        )

    # 開催情報を取得
    kaisai_key = target_date.strftime("%Y%m%d")
    return_code, records = fetch_realtime_data(api, DATASPEC_KAISAI, kaisai_key)

    if return_code < 0 and return_code != -1:
        return KaisaiResponse(
            success=False,
            target_date=request.target_date,
            records_count=0,
            error=f"開催情報取得失敗: code={return_code}",
        )

    # DB保存
    saved_counts: dict[str, int] | None = None
    if request.save_to_db and records:
        with engine.connect() as conn:
            saved_counts = save_realtime_records(conn, records, "second")
            conn.commit()

    return KaisaiResponse(
        success=True,
        target_date=request.target_date,
        records_count=len(records),
        saved_counts=saved_counts,
    )


@app.get("/realtime/dataspecs")
def get_available_dataspecs() -> dict[str, Any]:
    """利用可能なdataspecの一覧を取得する."""
    return {
        "race_unit": DATASPECS_RACE_UNIT,
        "body_weight": DATASPEC_BODY_WEIGHT,
        "kaisai": DATASPEC_KAISAI,
        "descriptions": {
            "0B31": "速報単勝オッズ",
            "0B32": "速報馬連オッズ",
            "0B33": "速報ワイドオッズ",
            "0B34": "速報馬単オッズ",
            "0B20": "速報3連複オッズ",
            "0B15": "速報3連単オッズ",
            "0B11": "馬体重",
            "0B14": "開催情報（天候・馬場・変更等）",
        },
    }


def main() -> None:
    """リアルタイム API サーバーを起動する."""
    import os

    import uvicorn

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )

    port = int(os.getenv("API_PORT", "8032"))
    log_level = os.getenv("API_LOG_LEVEL", "info").lower()
    reload = os.getenv("API_RELOAD", "true").lower() == "true"

    uvicorn.run(
        "jvstable.api:app",
        host="127.0.0.1",
        port=port,
        reload=reload,
        log_level=log_level,
        access_log=True,
        timeout_keep_alive=30,
    )


if __name__ == "__main__":
    main()
