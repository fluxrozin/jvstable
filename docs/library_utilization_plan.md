# jvstable 依存ライブラリ活用計画書（包括版）

本文書は `pyproject.toml` に定義されたすべての依存ライブラリを体系的に分析し、
現在の使用状況・潜在的な活用機会・実装手順・パフォーマンス最適化・セキュリティ考慮事項を
網羅的にまとめた技術文書である。

---

## 目次

1. [総括：現状分析と方針](#1-総括現状分析と方針)
2. [本番依存ライブラリ詳細](#2-本番依存ライブラリ詳細)
3. [開発依存ライブラリ詳細](#3-開発依存ライブラリ詳細)
4. [統合リファクタリング計画](#4-統合リファクタリング計画)
5. [実装ロードマップ](#5-実装ロードマップ)
6. [メンテナンスガイドライン](#6-メンテナンスガイドライン)

---

## 1. 総括：現状分析と方針

### 1.1 使用状況サマリー

| ライブラリ | 活用度 | 判定 |
|---|---|---|
| sqlalchemy | ★★★★★ | 高度に活用 |
| fastapi | ★★★☆☆ | 中程度 — 拡張余地大 |
| playwright / playwright-stealth | ★★★☆☆ | 中程度 — 安定運用中 |
| psycopg2-binary | ★★★☆☆ | 中程度 — COPY 戦略で活用 |
| alembic | ★★☆☆☆ | 基本のみ |
| beautifulsoup4 / lxml | ★★☆☆☆ | 基本のみ |
| pydantic | ★★☆☆☆ | 基本のみ — 拡張余地大 |
| psutil | ★★☆☆☆ | 基本のみ |
| python-dotenv | ★★☆☆☆ | 基本のみ |
| typing-extensions | ★★☆☆☆ | 基本のみ |
| uvicorn | ★★☆☆☆ | 基本のみ |
| structlog | ☆☆☆☆☆ | **未使用** |
| numpy | ☆☆☆☆☆ | **未使用** |
| pandas | ☆☆☆☆☆ | **未使用** |
| openpyxl | ☆☆☆☆☆ | **未使用** |
| reflex | ☆☆☆☆☆ | **未使用 — 削除候補** |
| flask | ☆☆☆☆☆ | **未使用 — 削除候補** |

### 1.2 基本方針

1. **未使用ライブラリの整理**: 使用予定のないもの（`reflex`, `flask`）は削除する
2. **未使用だが活用すべきもの**: `structlog`, `numpy`, `pandas`, `openpyxl` は明確なユースケースがあるため導入を推進する
3. **既存ライブラリの深掘り**: `pydantic`, `fastapi`, `sqlalchemy` は高度な機能の活用余地が大きい
4. **開発ツールの設定整備**: `pre-commit`, `commitizen`, `mkdocs` 等は設定を追加して有効化する
5. **ETL パイプラインは同期維持**: ETL の中核（`loaders/`, `orchestration/`）は同期処理を維持する。非同期化は FastAPI エンドポイントに限定する

---

## 2. 本番依存ライブラリ詳細

---

### 2.1 SQLAlchemy（`sqlalchemy>=2.0.46`）

#### 現在の使用状況

- **活用度**: 高度
- **使用箇所**: `infra/database.py`, `loaders/**`, `orchestration/**`, `api.py`, `cli/**`
- **使用機能**: Core API（`Table`, `Column`, `MetaData`）、`text()`、`pg_insert().on_conflict_do_update()`、`insertmanyvalues`、トランザクション管理

#### 潜在的な活用機会

**A. コネクションプールの最適化**

現在のエンジン作成は基本的な設定のみである。プール設定を明示的に最適化することで、
同時接続数の制御とリソース効率の向上が可能である。

```python
from sqlalchemy import create_engine, event

engine = create_engine(
    url,
    pool_size=10,            # 通常時のコネクション数
    max_overflow=20,          # ピーク時の追加コネクション
    pool_timeout=30,          # コネクション取得のタイムアウト（秒）
    pool_recycle=1800,        # コネクション再利用の上限（秒）
    pool_pre_ping=True,       # 使用前にコネクションの生存確認
    echo_pool="debug",        # デバッグ時のプールログ
    insertmanyvalues_page_size=1000,  # バッチ挿入のページサイズ
)

# コネクションイベントでタイムゾーン設定
@event.listens_for(engine, "connect")
def set_timezone(dbapi_conn, connection_record):
    cursor = dbapi_conn.cursor()
    cursor.execute("SET timezone = 'Asia/Tokyo'")
    cursor.close()
```

**B. 実行統計・クエリパフォーマンス監視**

```python
from sqlalchemy import event
import time

@event.listens_for(engine, "before_cursor_execute")
def before_execute(conn, cursor, statement, parameters, context, executemany):
    conn.info.setdefault("query_start_time", []).append(time.perf_counter())

@event.listens_for(engine, "after_cursor_execute")
def after_execute(conn, cursor, statement, parameters, context, executemany):
    total = time.perf_counter() - conn.info["query_start_time"].pop()
    if total > 1.0:  # 1秒超のスロークエリを警告
        logger.warning("slow_query", duration=total, statement=statement[:200])
```

**C. バッチ処理の高度化（returning 活用）**

```python
from sqlalchemy.dialects.postgresql import insert as pg_insert

stmt = pg_insert(race_entries_table).values(batch)
stmt = stmt.on_conflict_do_update(
    index_elements=["race_id", "horse_number", "race_date"],
    set_={col: stmt.excluded[col] for col in update_cols},
).returning(race_entries_table.c.id, race_entries_table.c.updated_at)

result = conn.execute(stmt)
affected = result.fetchall()  # 影響を受けた行を取得
```

**D. カスタム型の定義**

```python
from sqlalchemy import TypeDecorator, String

class HorseCd(TypeDecorator):
    """血統登録番号の型。10桁の文字列であることを保証する。"""
    impl = String(10)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None and len(value) != 10:
            raise ValueError(f"horse_cd は10桁である必要がある: {value!r}")
        return value
```

#### テスト戦略

- `insertmanyvalues_page_size` を変更した際のバッチ挿入パフォーマンスを計測する
- `pool_pre_ping=True` による接続復旧テスト（DB再起動後の自動復旧を確認）
- トランザクション分離レベルのテスト（競合更新時の挙動確認）

#### エラーハンドリング

```python
from sqlalchemy.exc import (
    IntegrityError,
    OperationalError,
    DBAPIError,
    DisconnectionError,
)

try:
    with engine.begin() as conn:
        conn.execute(stmt)
except IntegrityError as e:
    logger.error("integrity_error", detail=str(e.orig))
    # ゴーストレコードの作成やリトライ
except OperationalError as e:
    logger.error("operational_error", detail=str(e.orig))
    # DB接続の再試行
except DisconnectionError:
    logger.error("disconnection_error")
    # プール内のコネクションが無効化された
```

---

### 2.2 FastAPI（`fastapi>=0.115.0`）

#### 現在の使用状況

- **活用度**: 中程度
- **使用箇所**: `api.py`（リアルタイム API）、`admin_ui/`（管理 UI）
- **使用機能**: `FastAPI`, `APIRouter`, `Request`, `Query`, `Form`, `Jinja2Templates`, `lifespan`

#### 潜在的な活用機会

**A. 依存性注入（Dependency Injection）の体系化**

```python
from fastapi import Depends
from sqlalchemy import Connection
from typing import Generator

def get_db_connection() -> Generator[Connection, None, None]:
    """DB コネクションの依存性注入。"""
    with engine.connect() as conn:
        yield conn

@app.get("/api/races/{race_id}")
async def get_race(
    race_id: str,
    conn: Connection = Depends(get_db_connection),
):
    result = conn.execute(
        text("SELECT * FROM races WHERE race_id = :id"),
        {"id": race_id},
    )
    return result.mappings().first()
```

**B. ミドルウェアによる横断的関心事**

```python
from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
import time

class RequestTimingMiddleware(BaseHTTPMiddleware):
    """リクエスト処理時間の計測ミドルウェア。"""
    async def dispatch(self, request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        elapsed = time.perf_counter() - start
        response.headers["X-Process-Time"] = f"{elapsed:.4f}"
        if elapsed > 2.0:
            logger.warning("slow_request", path=request.url.path, elapsed=elapsed)
        return response

app.add_middleware(RequestTimingMiddleware)
```

**C. BackgroundTasks の活用**

```python
from fastapi import BackgroundTasks

def log_access(race_id: str, client_ip: str):
    """バックグラウンドでアクセスログを記録する。"""
    # DB書き込みやファイル出力など
    ...

@app.get("/api/races/{race_id}")
async def get_race(
    race_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
):
    background_tasks.add_task(log_access, race_id, request.client.host)
    return {"race_id": race_id, ...}
```

**D. OpenAPI ドキュメントの充実**

```python
app = FastAPI(
    title="JVStable API",
    description="JRA-VAN データ取得・分析 API",
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_tags=[
        {"name": "realtime", "description": "リアルタイムデータ取得"},
        {"name": "admin", "description": "管理操作"},
        {"name": "health", "description": "ヘルスチェック"},
    ],
)
```

**E. 例外ハンドラの統一**

```python
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from jvstable.exceptions import JVStableError

@app.exception_handler(JVStableError)
async def jvstable_exception_handler(request: Request, exc: JVStableError):
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": exc.error_code, "detail": str(exc)},
    )
```

#### セキュリティ考慮事項

- CORS ミドルウェアの適切な設定（`CORSMiddleware` で許可オリジンを限定）
- レート制限の導入（`slowapi` または自前実装）
- API キー認証の導入（`Header` パラメータ + 依存性注入）

#### テスト戦略

```python
from fastapi.testclient import TestClient
# httpx の AsyncClient も使用可能（非同期テスト用）
import httpx

# 同期テスト
def test_health_endpoint(client: TestClient):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"

# 非同期テスト（httpx 活用）
async def test_realtime_async():
    async with httpx.AsyncClient(app=app, base_url="http://test") as ac:
        response = await ac.post("/realtime/race", json={...})
        assert response.status_code == 200
```

---

### 2.3 Pydantic（`pydantic>=2.12.5`）

#### 現在の使用状況

- **活用度**: 基本
- **使用箇所**: `api.py` のみ（リクエスト/レスポンスモデル 5 クラス）

#### 潜在的な活用機会（拡張余地が非常に大きい）

**A. ETL パイプラインでのバリデーションモデル**

パーサーの出力を Pydantic モデルで検証することで、データ品質を大幅に向上できる。

```python
from pydantic import BaseModel, Field, field_validator
from datetime import date

class ParsedRaceEntry(BaseModel):
    """パーサー出力のバリデーションモデル。"""
    race_id: str = Field(min_length=12, max_length=12)
    horse_cd: str = Field(min_length=10, max_length=10)
    horse_number: int = Field(ge=1, le=28)
    race_date: date
    jockey_cd: str = Field(min_length=5, max_length=5)
    post_final_position: int | None = Field(default=None, ge=0, le=28)

    @field_validator("race_id")
    @classmethod
    def validate_race_id_format(cls, v: str) -> str:
        """race_id が YYYYKKJJRRNN 形式であることを検証する。"""
        year = int(v[:4])
        if not (1986 <= year <= 2030):
            raise ValueError(f"race_id の年部分が範囲外: {year}")
        return v

    model_config = {"strict": True}
```

**B. 設定管理（`pydantic-settings` パターン）**

`python-dotenv` と組み合わせた型安全な設定管理。現在は `os.getenv()` を散在的に
使用しているが、集約することで設定ミスを防止できる。

```python
from pydantic import BaseModel, Field

class DatabaseConfig(BaseModel):
    """データベース接続設定。"""
    host: str = "localhost"
    port: int = 5432
    name: str = "jvstable"
    user: str = "postgres"
    password: str = ""
    pool_size: int = Field(default=10, ge=1, le=100)
    max_overflow: int = Field(default=20, ge=0)

    @property
    def url(self) -> str:
        return f"postgresql+psycopg2://{self.user}:{self.password}@{self.host}:{self.port}/{self.name}"

class AppConfig(BaseModel):
    """アプリケーション全体の設定。"""
    database: DatabaseConfig = DatabaseConfig()
    bridge_path: str = "jvlink-bridge/bin/Release/net8.0-windows/win-x86/jvlink-bridge.exe"
    dump_dir: str = "data/dump"
    log_level: str = "INFO"
```

**C. Pydantic v2 の高速シリアライゼーション**

```python
# model_dump() で辞書化（DB 投入用）
entry_dict = parsed_entry.model_dump(exclude_none=True)

# model_validate() で辞書からモデル生成
entry = ParsedRaceEntry.model_validate(parser_output)

# JSON シリアライズ（Rust バックエンドで高速）
json_bytes = parsed_entry.model_dump_json()
```

#### テスト戦略

```python
from pydantic import ValidationError
import pytest

def test_race_id_validation():
    with pytest.raises(ValidationError):
        ParsedRaceEntry(race_id="invalid", ...)

def test_horse_number_range():
    with pytest.raises(ValidationError):
        ParsedRaceEntry(horse_number=0, ...)  # 下限違反
```

---

### 2.4 structlog（`structlog>=25.5.0`）

#### 現在の使用状況

- **活用度**: **未使用**（`pyproject.toml` に含まれているが、コード内にインポートなし）
- 現状は `logging` モジュールの直接使用、または `print()` が混在している

#### 活用計画（優先度：高）

structlog はこのプロジェクトにおいて最も活用すべき未使用ライブラリである。
ETL パイプラインの可観測性（observability）を大幅に向上させる。

**A. 基本設定**

```python
# src/jvstable/infra/logging.py（新規作成）
import structlog

def configure_logging(log_level: str = "INFO", json_output: bool = False) -> None:
    """structlog の初期設定を行う。"""
    processors = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    if json_output:
        # 本番環境: JSON 形式（ログ収集ツールと相性が良い）
        processors.append(structlog.processors.JSONRenderer())
    else:
        # 開発環境: カラー付きコンソール出力
        processors.append(structlog.dev.ConsoleRenderer())

    structlog.configure(
        processors=processors,
        wrapper_class=structlog.make_filtering_bound_logger(log_level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )
```

**B. ETL パイプラインでの活用**

```python
import structlog

logger = structlog.get_logger()

def run_read_loop(record_iter, ...):
    logger.info("read_loop_start", phase=phase, dataspec=dataspec)
    processed = 0
    errors = 0
    for record in record_iter:
        try:
            process_record(record)
            processed += 1
        except Exception:
            errors += 1
            logger.exception("record_process_error",
                             record_type=record.get("type"),
                             processed=processed)
    logger.info("read_loop_complete",
                phase=phase, processed=processed, errors=errors)
```

**C. コンテキスト変数による追跡**

```python
import structlog

# フェーズ開始時にコンテキストをバインド
structlog.contextvars.clear_contextvars()
structlog.contextvars.bind_contextvars(
    phase="masters",
    fromtime="20240101000000",
)

# 以降のすべてのログに自動的に phase, fromtime が付与される
logger.info("processing_record", record_type="JV_UM_UMA")
# => {"event": "processing_record", "phase": "masters",
#     "fromtime": "20240101000000", "record_type": "JV_UM_UMA", ...}
```

**D. メトリクス統合**

```python
# orchestration/metrics.py と連携
logger.info("phase_metrics",
            phase=phase,
            duration_seconds=elapsed,
            records_processed=count,
            records_per_second=count / elapsed if elapsed > 0 else 0)
```

#### 移行手順

1. `infra/logging.py` を作成し、`configure_logging()` を定義する
2. `cli/__init__.py` のエントリポイントで `configure_logging()` を呼び出す
3. 既存の `logging.getLogger()` / `print()` を `structlog.get_logger()` に段階的に置換する
4. ETL の各フェーズにコンテキスト変数を設定する

---

### 2.5 Pandas（`pandas>=3.0.0`）・NumPy（`numpy>=2.4.2`）

#### 現在の使用状況

- **活用度**: **未使用**

#### 活用計画

**A. 管理 UI のデータ分析・集計**

`admin_ui/services/db_stats.py` での統計処理を pandas で高速化・柔軟化する。

```python
import pandas as pd
from sqlalchemy import text

def get_record_count_trends(conn, days: int = 30) -> pd.DataFrame:
    """テーブル別レコード数の推移を取得する。"""
    query = text("""
        SELECT table_name, race_date, COUNT(*) as record_count
        FROM race_entries
        WHERE race_date >= CURRENT_DATE - :days
        GROUP BY table_name, race_date
        ORDER BY race_date
    """)
    df = pd.read_sql(query, conn, params={"days": days})
    return df.pivot_table(index="race_date", columns="table_name", values="record_count")
```

**B. データ品質レポートの生成**

```python
def generate_quality_report(conn) -> dict:
    """データ品質レポートを生成する。"""
    df = pd.read_sql(text("SELECT * FROM race_entries WHERE race_date >= '2024-01-01'"), conn)

    report = {
        "total_records": len(df),
        "null_rates": df.isnull().mean().to_dict(),
        "duplicate_count": df.duplicated(subset=["race_id", "horse_number"]).sum(),
        "date_range": {
            "min": str(df["race_date"].min()),
            "max": str(df["race_date"].max()),
        },
    }
    return report
```

**C. NumPy によるラップタイム分析**

```python
import numpy as np

def analyze_lap_times(lap_times: list[list[float]]) -> dict:
    """ラップタイムの統計分析を行う。"""
    arr = np.array(lap_times)
    return {
        "mean": arr.mean(axis=0).tolist(),
        "std": arr.std(axis=0).tolist(),
        "median": np.median(arr, axis=0).tolist(),
        "percentile_25": np.percentile(arr, 25, axis=0).tolist(),
        "percentile_75": np.percentile(arr, 75, axis=0).tolist(),
    }
```

**D. pandas + SQLAlchemy の連携パターン**

```python
# read_sql で直接 DataFrame 取得
df = pd.read_sql(query, engine)

# to_sql で DataFrame を直接 DB に書き込み（小規模データ向け）
df.to_sql("temp_analysis", engine, if_exists="replace", index=False)

# 大規模データは既存の COPY 戦略を維持する
```

#### 注意事項

- ETL パイプラインの中核（`loaders/`, `parsers/`）には pandas を導入しない。
  既存の bytes パース → dict → SQLAlchemy Core Upsert のパイプラインは
  メモリ効率と処理速度の面で最適化されている
- pandas は分析・レポート・管理 UI 向けの補助ツールとして位置付ける

---

### 2.6 openpyxl（`openpyxl>=3.1.5`）

#### 現在の使用状況

- **活用度**: **未使用**

#### 活用計画

**A. データ品質レポートの Excel 出力**

```python
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment

def export_audit_report(report_data: dict, output_path: str) -> None:
    """監査レポートを Excel ファイルとして出力する。"""
    wb = Workbook()
    ws = wb.active
    ws.title = "データ品質レポート"

    # ヘッダースタイル
    header_font = Font(bold=True, size=12)
    header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")

    # テーブル別レコード数
    ws.append(["テーブル名", "レコード数", "ゴースト数", "NULL率(%)"])
    for cell in ws[1]:
        cell.font = header_font
        cell.fill = header_fill

    for table_name, stats in report_data.items():
        ws.append([table_name, stats["count"], stats["ghost_count"], stats["null_rate"]])

    wb.save(output_path)
```

**B. JV-Data 仕様書（Excel）の読み込み**

`docs/references/JVData_Specifications.xlsx` をプログラム的に読み込み、
パーサーの自動生成や仕様との整合性チェックに活用できる。

```python
from openpyxl import load_workbook

def load_jvdata_spec(path: str) -> list[dict]:
    """JV-Data 仕様書からフィールド定義を読み込む。"""
    wb = load_workbook(path, read_only=True)
    ws = wb["フォーマット"]
    fields = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        fields.append({
            "record_type": row[0],
            "field_name": row[1],
            "offset": int(row[2]),
            "length": int(row[3]),
            "type": row[4],
        })
    return fields
```

---

### 2.7 Playwright・playwright-stealth（`playwright>=1.57.0`, `playwright-stealth>=2.0.1`）

#### 現在の使用状況

- **活用度**: 中程度
- **使用箇所**: `scraping/browser.py`, `scraping/sites/keibabook.py`, `scraping/sites/netkeiba.py`
- **使用機能**: `async_playwright()`, `Browser`, `BrowserContext`, `Page`, `Stealth`

#### 潜在的な活用機会

**A. リトライ・エラー回復の強化**

```python
from playwright.async_api import TimeoutError as PlaywrightTimeout
import asyncio

async def navigate_with_retry(
    page,
    url: str,
    max_retries: int = 3,
    timeout: int = 30_000,
) -> None:
    """リトライ付きのページ遷移。"""
    for attempt in range(max_retries):
        try:
            await page.goto(url, timeout=timeout, wait_until="domcontentloaded")
            return
        except PlaywrightTimeout:
            logger.warning("navigation_timeout",
                           url=url, attempt=attempt + 1, max_retries=max_retries)
            if attempt < max_retries - 1:
                await asyncio.sleep(2 ** attempt)  # 指数バックオフ
            else:
                raise
```

**B. ネットワークインターセプトによる高速化**

```python
async def block_unnecessary_resources(route):
    """不要なリソース（画像・フォント等）をブロックして高速化する。"""
    if route.request.resource_type in ("image", "font", "media", "stylesheet"):
        await route.abort()
    else:
        await route.continue_()

# コンテキスト作成時に設定
await page.route("**/*", block_unnecessary_resources)
```

**C. スクリーンショットによるデバッグ支援**

```python
async def scrape_with_debug(page, url: str) -> str:
    """エラー時にスクリーンショットを保存するスクレイピング。"""
    try:
        await page.goto(url)
        return await page.content()
    except Exception:
        screenshot_path = f"data/debug/error_{int(time.time())}.png"
        await page.screenshot(path=screenshot_path, full_page=True)
        logger.error("scrape_failed", url=url, screenshot=screenshot_path)
        raise
```

#### セキュリティ考慮事項

- `playwright-stealth` でボット検知を回避しているが、過度なアクセスは避けること
- Cookie/セッション情報は `data/` 配下にのみ保存し、Git 管理外とすること
- VPN（`scraping/vpn.py`）との組み合わせで IP ローテーションを行うこと

---

### 2.8 BeautifulSoup4（`beautifulsoup4>=4.14.3`）・lxml（`lxml>=6.0.2`）

#### 現在の使用状況

- **活用度**: 基本
- **使用箇所**: `scraping/sites/keibabook.py`（lxml パーサー指定）

#### 潜在的な活用機会

**A. lxml の直接使用による高速パース**

大量の HTML を処理する場合、BeautifulSoup を介さず lxml を直接使用することで
2〜5 倍の高速化が可能である。

```python
from lxml import html

def parse_race_table_fast(html_content: str) -> list[dict]:
    """lxml を直接使用した高速パース。"""
    tree = html.fromstring(html_content)
    rows = tree.xpath("//table[@class='race_table']//tr")
    results = []
    for row in rows:
        cells = row.xpath(".//td/text()")
        if cells:
            results.append({
                "horse_name": cells[0].strip(),
                "jockey": cells[1].strip(),
            })
    return results
```

**B. CSS セレクタの活用**

```python
# BeautifulSoup の select() メソッド（CSS セレクタ）
soup = BeautifulSoup(html, "lxml")
entries = soup.select("table.race_table > tbody > tr")
```

---

### 2.9 Alembic（`alembic>=1.18.3`）

#### 現在の使用状況

- **活用度**: 基本
- **使用箇所**: `alembic/` ディレクトリ（`env.py`, 1 リビジョン）

#### 潜在的な活用機会

**A. マイグレーションのテスト自動化**

```python
# tests/integration/test_migrations.py
from alembic import command
from alembic.config import Config

def test_migration_upgrade_downgrade(db_engine):
    """全マイグレーションの upgrade/downgrade を検証する。"""
    alembic_cfg = Config("alembic.ini")
    command.upgrade(alembic_cfg, "head")
    command.downgrade(alembic_cfg, "base")
    command.upgrade(alembic_cfg, "head")  # 再度 upgrade で整合性確認
```

**B. データマイグレーション（DML）**

```python
# alembic/versions/002_backfill_race_date.py
def upgrade():
    """race_entries.race_date を races.race_date から埋め戻す。"""
    op.execute("""
        UPDATE race_entries re
        SET race_date = r.race_date
        FROM races r
        WHERE re.race_id = r.race_id AND re.race_date IS NULL
    """)
```

---

### 2.10 psutil（`psutil>=7.2.2`）

#### 現在の使用状況

- **活用度**: 基本
- **使用箇所**: `admin_ui/services/command_runner.py`（プロセス検出）

#### 潜在的な活用機会

**A. システムリソース監視**

```python
import psutil

def get_system_health() -> dict:
    """システムリソースの健全性情報を取得する。"""
    return {
        "cpu_percent": psutil.cpu_percent(interval=1),
        "memory": {
            "total_gb": round(psutil.virtual_memory().total / (1024**3), 1),
            "used_percent": psutil.virtual_memory().percent,
        },
        "disk": {
            "total_gb": round(psutil.disk_usage("/").total / (1024**3), 1),
            "used_percent": psutil.disk_usage("/").percent,
        },
    }
```

**B. ETL プロセスの監視**

```python
def monitor_bridge_process(pid: int) -> dict | None:
    """C# ブリッジプロセスのリソース使用状況を監視する。"""
    try:
        proc = psutil.Process(pid)
        return {
            "status": proc.status(),
            "cpu_percent": proc.cpu_percent(),
            "memory_mb": round(proc.memory_info().rss / (1024**2), 1),
            "elapsed_seconds": time.time() - proc.create_time(),
        }
    except psutil.NoSuchProcess:
        return None
```

---

### 2.11 psycopg2-binary（`psycopg2-binary>=2.9.11`）

#### 現在の使用状況

- **活用度**: 中程度
- **使用箇所**: `infra/database.py`（接続文字列）、`loaders/odds.py`（COPY 戦略）

#### 潜在的な活用機会

**A. COPY 戦略の他テーブルへの展開**

`loaders/odds.py` で実績のある COPY 戦略を、大量データ投入が必要な他テーブルにも展開する。

```python
import io
import csv

def bulk_load_with_copy(conn, table_name: str, rows: list[dict], columns: list[str]) -> int:
    """COPY FROM STDIN による高速バルクロード。"""
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter="\t")
    for row in rows:
        writer.writerow([row.get(col) for col in columns])
    buf.seek(0)

    raw_conn = conn.connection.dbapi_connection
    with raw_conn.cursor() as cur:
        col_list = ", ".join(columns)
        cur.copy_expert(
            f"COPY {table_name} ({col_list}) FROM STDIN WITH (FORMAT csv, DELIMITER E'\\t', NULL '')",
            buf,
        )
    return len(rows)
```

**B. 適用候補テーブル**

| テーブル | 推定レコード数/年 | COPY 効果 |
|---|---|---|
| `race_entries` | 〜80,000 | 中 |
| `odds` | 〜500,000 | 高（実装済み） |
| `odds_win_history` | 〜2,000,000 | 非常に高 |
| `training_records` | 〜300,000 | 高 |
| `payouts` | 〜100,000 | 中 |

---

### 2.12 python-dotenv（`python-dotenv>=1.2.1`）

#### 現在の使用状況

- **活用度**: 基本
- **使用箇所**: `infra/database.py`, `cli/_common.py`, `alembic/env.py`

#### 潜在的な活用機会

**A. 設定の集約**

現在 3 箇所で個別に `load_dotenv()` を呼び出しているが、アプリケーション起動時に
1 回だけ呼び出す形に集約すべきである。

```python
# cli/__init__.py のエントリポイントで 1 回だけ実行
from dotenv import load_dotenv
load_dotenv()  # .env を読み込み

# 以降は os.getenv() で取得（または Pydantic 設定モデル経由）
```

**B. 環境ごとの .env ファイル**

```python
import os
from dotenv import load_dotenv

env = os.getenv("JVSTABLE_ENV", "development")
load_dotenv(f".env.{env}")  # .env.development, .env.production 等
load_dotenv(".env")           # 共通設定（上書きしない）
```

---

### 2.13 typing-extensions（`typing-extensions>=4.15.0`）

#### 現在の使用状況

- **活用度**: 基本
- **使用箇所**: `core/types.py`, `data_loader.py`, `orchestration/**`, `parsers/__init__.py`
- **使用機能**: `Literal`

#### 潜在的な活用機会

Python 3.13 では多くの型が標準ライブラリに含まれるが、以下は `typing-extensions` でのみ
利用可能な高度な機能である。

```python
from typing_extensions import TypedDict, NotRequired, ReadOnly

class RaceEntryRow(TypedDict):
    """race_entries テーブルの行型定義。"""
    race_id: str
    horse_cd: str
    horse_number: int
    race_date: str
    jockey_cd: str
    post_final_position: NotRequired[int | None]

class ImmutableConfig(TypedDict):
    """変更不可の設定型。"""
    database_url: ReadOnly[str]
    pool_size: ReadOnly[int]
```

---

### 2.14 uvicorn（`uvicorn>=0.30.0`）

#### 現在の使用状況

- **活用度**: 基本
- **使用箇所**: `api.py`, `admin_ui/app.py`

#### 潜在的な活用機会

```python
# 本番環境での推奨設定
uvicorn.run(
    "jvstable.api:app",
    host="0.0.0.0",
    port=8000,
    workers=4,               # マルチワーカー（本番向け）
    log_level="info",
    access_log=True,
    timeout_keep_alive=30,
)
```

---

### 2.15 削除候補ライブラリ

#### Flask（`flask>=3.1.2`）

- **理由**: `admin_ui` は FastAPI で実装済み。Flask の使用箇所はコメントのみ
- **アクション**: `uv remove flask` で削除する

#### Reflex（`reflex>=0.8.26`）

- **理由**: コードベースにインポート・使用が一切ない。管理 UI は FastAPI + Jinja2 + HTMX で実装済み
- **アクション**: `uv remove reflex` で削除する

---

## 3. 開発依存ライブラリ詳細 — テスト活用を中心に

---

### 3.0 テストコードベースの現状診断

#### 規模

- ユニットテスト: 56 ファイル（`tests/unit/`）
- 統合テスト: 17 ファイル（`tests/integration/`）
- conftest.py: 3 ファイル（ルート、`integration/`、`unit/buffers/`）
- 共有ヘルパー: `tests/helpers.py`

#### 活用できているもの

| ツール | 状況 |
|---|---|
| pytest 本体 | fixture, parametrize, mark, conftest を標準的に活用している |
| pytest-sugar | 自動有効化済み（インストールするだけで出力が改善される） |
| pytest-randomly | 自動有効化済み（テスト順序のランダム化） |
| ruff | 品質サイクルルールで日常的に使用している |
| ty | 品質サイクルルールで日常的に使用している |

#### 活用できていないもの（問題点）

| ツール | 活用度 | 問題点 |
|---|---|---|
| **pytest-mock** | ☆ 未使用 | 全テストが `unittest.mock` 直接使用。`mocker` fixture を一切使っていない |
| **dirty-equals** | ☆ 未使用 | 全アサーションが素の `assert ==`。辞書比較で「一部だけ検証したい」場合に冗長になっている |
| **polyfactory** | ☆ 未使用 | テストデータはすべて手書き。`bytearray` の手動組み立てが多数のファイルで重複 |
| **httpx** | ☆ 未使用 | FastAPI テストは `TestClient`（同期）のみ。非同期エンドポイントのテストが不十分 |
| **pytest-timeout** | ☆ 設定なし | `pyproject.toml` にタイムアウト未設定。ハングしたテストが CI を止めるリスク |
| **pytest-xdist** | ☆ 設定なし | 並列実行の設定がなく、テスト数増加に伴い実行時間が線形に増加する |
| **pytest-cov** | ☆ 設定なし | カバレッジの計測設定が未定義。計測が習慣化されていない |
| **pytest-watcher** | ☆ 未活用 | TDD サイクル（`uv run ptw`）が文書化されているが、実際の利用形跡がない |
| **jsonschema** | ☆ 未使用 | JSONL ダンプのメタデータ検証が手動。構造の不整合を見逃すリスク |
| **pre-commit** | ☆ 設定なし | `.pre-commit-config.yaml` が存在しない。品質チェックがコミット前に自動実行されない |
| **commitizen** | ☆ 設定なし | `[tool.commitizen]` 未定義。コミットメッセージの規約が仕組みで強制されていない |
| **taskipy** | ☆ 設定なし | `[tool.taskipy.tasks]` 未定義。品質サイクルの一括実行にショートカットがない |
| **deptry** | ☆ 未使用 | 未使用依存の検出が手動。`flask`, `reflex` 等が残留している |
| **radon** | ☆ 未使用 | 循環的複雑度の測定が行われていない |
| **duplifinder** | ☆ 未使用 | コード重複の検出が行われていない |
| **pydeps** | ☆ 未使用 | モジュール依存関係の可視化が行われていない |
| **pip-audit** | ☆ 未使用 | セキュリティ監査が定期実行されていない |
| **py-spy** | ☆ 未使用 | パフォーマンスプロファイリングが体系化されていない |
| **rich** | ☆ 未使用 | CLI 出力が `print()` ベース。テスト結果の可読性改善余地あり |
| **icecream** | ☆ 未使用 | デバッグ出力が `print()` ベース |
| **mkdocs 関連** | ☆ 設定なし | `mkdocs.yml` が存在しない。ドキュメントサイトが構築されていない |
| **sphinx** | ☆ 未使用 | mkdocs と重複。どちらかを選択して他方を削除すべき |

#### 構造的な問題

**問題 1: モックの冗長さ**

`unittest.mock` を直接使用しているため、パッチのスコープ管理が手動である。
テストメソッドが `@patch` デコレータで装飾され、引数が増殖するパターンが散見される。

```python
# tests/unit/test_api.py の現状（典型パターン）
@patch("jvstable.api.create_engine_from_env")
@patch("jvstable.api.get_api")
def test_fetch_race(self, mock_get_api: MagicMock, mock_engine: MagicMock, client: TestClient) -> None:
    # @patch が積み重なるほど引数の順序を間違えやすい
    ...
```

**問題 2: テストデータの手動組み立て**

JV-Data レコードの `bytearray` 組み立てが、統合テストの複数ファイルに重複している。
`_build_ra_fixture()`, `_build_se_fixture()`, `_sjis()` が各ファイルでコピペされている。

```python
# tests/integration/test_upsert_integration.py （典型パターン）
def _build_ra_fixture() -> bytes:
    base = bytearray(620)
    base[0:2] = b"RA"
    base[2:3] = b"1"
    base[3:11] = b"20240101"
    # ... 20 行以上の手動オフセット設定
    return bytes(base)

# 同じ関数が test_data_loader_integration.py, test_data_loader_snapshot.py,
# test_data_quality_integration.py 等にも存在する
```

**問題 3: アサーションの表現力不足**

パーサー出力の検証で、辞書の全フィールドを列挙するか、特定フィールドだけを
個別に `assert` する二択になっている。「構造的に正しい」ことの表現が困難である。

```python
# 現状: 個別フィールドを1つずつ検証（網羅性が不明瞭）
result = parse_record(raw_data)
assert result["race_id"] == "202401010101"
assert result["horse_cd"] == "1234567890"
assert result["horse_number"] == 1
# ... 他のフィールドは検証されているのか？
```

**問題 4: pytest 設定の最小さ**

```toml
# pyproject.toml の現状 — マーカーのみ
[tool.pytest.ini_options]
markers = [
    "integration",
]
```

タイムアウト、カバレッジ、テストパス、並列設定がすべて未定義である。

---

### 3.1 テスト基盤の強化（最優先）

#### A. pytest 設定の拡充

**`pyproject.toml` の `[tool.pytest.ini_options]` を以下に拡充する**:

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
markers = [
    "integration: 結合テスト（PostgreSQL 接続が必要）",
]
# pytest-timeout: ハングしたテストを強制終了
timeout = 30
timeout_method = "thread"
# pytest-cov: カバレッジ計測
addopts = [
    "--strict-markers",        # 未登録マーカーをエラーにする
    "--tb=short",              # トレースバックを短縮表示
    "-q",                      # デフォルトで簡潔出力
]
# pytest-randomly: シード値を表示（再現可能なランダム順序）
# → pytest-randomly はデフォルトでシードを出力するため追加設定不要
```

**カバレッジ計測を習慣化するための設定**:

```toml
# pyproject.toml に追加
[tool.coverage.run]
source = ["src/jvstable"]
omit = ["src/jvstable/admin_ui/templates/*"]

[tool.coverage.report]
show_missing = true
fail_under = 60    # 最低カバレッジ閾値（段階的に引き上げる）
exclude_lines = [
    "pragma: no cover",
    "if TYPE_CHECKING:",
    "if __name__ == .__main__.",
]
```

**効果**: タイムアウトによる CI 安定化、カバレッジの可視化、マーカーの厳格化。

#### B. pytest-mock（`pytest-mock>=3.15.1`）— モックの簡潔化

**現状**: 全テストが `from unittest.mock import MagicMock, patch` を使用。
`mocker` fixture は一切使われていない。

**問題**: `@patch` デコレータの積み重ねで引数順序の誤りが起きやすく、
パッチのクリーンアップも手動管理になっている。

**活用方法と具体的な書き換え例**:

```python
# ──── Before（現在の test_api.py パターン） ────
from unittest.mock import MagicMock, patch

class TestHealthCheck:
    @patch("jvstable.api.get_api")
    def test_health_ok(self, mock_get_api: MagicMock, client: TestClient) -> None:
        mock_get_api.return_value = MagicMock()
        resp = client.get("/health")
        assert resp.status_code == 200

# ──── After（pytest-mock 活用） ────
class TestHealthCheck:
    def test_health_ok(self, client: TestClient, mocker) -> None:
        mocker.patch("jvstable.api.get_api", return_value=MagicMock())
        resp = client.get("/health")
        assert resp.status_code == 200
        # → @patch デコレータ不要、引数順序の問題が消える
        # → mocker はテスト終了時に自動クリーンアップ
```

```python
# ──── Before（test_data_loader.py — 複数パッチ） ────
from unittest.mock import MagicMock, patch

@patch("jvstable.data_loader.DataLoader._clear_race_id_cache")
@patch("jvstable.orchestration.phase_loaders.run_phase")
def test_load_phase(self, mock_run: MagicMock, mock_clear: MagicMock) -> None:
    # mock_run と mock_clear の順序を間違えやすい（デコレータと逆順）
    ...

# ──── After ────
def test_load_phase(self, mocker) -> None:
    mock_run = mocker.patch("jvstable.orchestration.phase_loaders.run_phase")
    mock_clear = mocker.patch("jvstable.data_loader.DataLoader._clear_race_id_cache")
    # 変数名と patch 対象が隣接するため可読性が高い
    ...
```

**`mocker.spy()` による呼び出し追跡（実オブジェクトの動作を保持）**:

```python
def test_upsert_calls_ensure_ghost(self, mocker) -> None:
    """upsert 時にゴーストレコード作成が呼ばれることを検証する。"""
    spy = mocker.spy(stubs_module, "ensure_horse_stub")
    upsert_race_entry(conn, entry_data)
    spy.assert_called_once_with(conn, horse_cd="1234567890")
    # → 実際のゴーストレコード作成も実行される（spy なので動作を変えない）
```

**移行方針**: 新規テストは `mocker` 必須。既存テストは修正時に順次書き換える。

#### C. dirty-equals（`dirty-equals>=0.11`）— アサーションの表現力向上

**現状**: 素の `assert` のみ。辞書の「部分一致」や「型だけ確認」ができない。

**問題**: パーサー出力は 20〜50 フィールドの辞書を返すが、全フィールドを列挙する
テストは保守困難で、一部フィールドだけ検証するテストは網羅性が不明瞭である。

**活用方法**:

```python
from dirty_equals import (
    IsStr,
    IsPositiveInt,
    IsNonNegative,
    IsDatetime,
    IsDict,
    IsPartialDict,
    IsListOrTuple,
    AnyThing,
)

# ──── パーサー出力の構造検証 ────
def test_parse_se_record_structure():
    """SE レコードのパース結果が期待される構造を持つことを検証する。"""
    raw = _build_se_fixture(horse_number=1)
    result = parse_record(raw)

    # 全体構造を「型レベル」で検証 — フィールド追加時にテストが壊れない
    assert result == IsPartialDict(
        race_id=IsStr(regex=r"^\d{12}$"),       # 12桁数字
        horse_cd=IsStr(min_length=10, max_length=10),
        horse_number=IsPositiveInt,              # 1以上の整数
        race_date=IsStr(regex=r"^\d{4}-\d{2}-\d{2}$"),
        jockey_cd=IsStr(min_length=5, max_length=5),
    )

# ──── 統合テストの UPSERT 結果検証 ────
def test_upsert_result():
    """UPSERT 後の DB レコードが期待される値を持つことを検証する。"""
    row = conn.execute(text("SELECT * FROM race_entries WHERE race_id = :id"),
                       {"id": "202401010101"}).mappings().first()
    assert dict(row) == IsPartialDict(
        race_id="202401010101",
        horse_number=1,
        race_date=IsDatetime,                    # date/datetime 互換
        created_at=IsDatetime,                   # 自動設定されたタイムスタンプ
        updated_at=IsDatetime,
    )
```

```python
# ──── API レスポンスの検証 ────
def test_health_response_shape(client: TestClient, mocker) -> None:
    mocker.patch("jvstable.api.get_api", return_value=MagicMock())
    resp = client.get("/health")
    assert resp.json() == IsPartialDict(
        status=IsStr,
        jvlink_available=True | False,  # dirty-equals はブール値もサポート
    )
```

**特に効果的な場面**:
- パーサーテスト: 出力辞書の「構造が正しい」ことを型レベルで検証する
- 統合テスト: DB に INSERT された行の自動生成フィールド（`id`, `created_at`）を無視して検証する
- API テスト: レスポンスの形状を柔軟に検証する

#### D. polyfactory（`polyfactory>=3.2.0`）— テストデータ自動生成

**現状**: テストデータは全て手書き。特に JV-Data レコードの `bytearray` 組み立てが
複数ファイルに重複しており、フォーマット変更時の保守コストが高い。

**前提**: polyfactory は Pydantic モデルや TypedDict からテストデータを自動生成する。
セクション 4 で提案する Pydantic バリデーションモデル導入後に真価を発揮する。

**段階 1: TypedDict ベースのファクトリ（Pydantic 導入前でも可）**

```python
# tests/factories.py（新規作成）
from typing import TypedDict
from polyfactory.factories.typed_dict_factory import TypedDictFactory

class RaceEntryDict(TypedDict):
    race_id: str
    horse_cd: str
    horse_number: int
    race_date: str
    course_cd: str
    jockey_cd: str
    trainer_cd: str

class RaceEntryFactory(TypedDictFactory):
    __model__ = RaceEntryDict

    @classmethod
    def race_id(cls) -> str:
        """12桁のレース ID を生成する。"""
        import random
        year = random.randint(2000, 2025)
        rest = "".join([str(random.randint(0, 9)) for _ in range(8)])
        return f"{year}{rest}"

    @classmethod
    def horse_cd(cls) -> str:
        return f"{cls.__random__.randint(1000000000, 9999999999)}"

    @classmethod
    def horse_number(cls) -> int:
        return cls.__random__.randint(1, 18)

    @classmethod
    def race_date(cls) -> str:
        return "2025-06-15"

    @classmethod
    def course_cd(cls) -> str:
        return cls.__random__.choice(["01", "02", "03", "04", "05",
                                       "06", "07", "08", "09", "10"])

    @classmethod
    def jockey_cd(cls) -> str:
        return f"{cls.__random__.randint(10000, 99999)}"

    @classmethod
    def trainer_cd(cls) -> str:
        return f"{cls.__random__.randint(10000, 99999)}"

# 使用例
entry = RaceEntryFactory.build()          # 1 件
entries = RaceEntryFactory.batch(50)      # 50 件
entry_custom = RaceEntryFactory.build(    # カスタム上書き
    race_id="202506030811",
    horse_number=1,
)
```

**段階 2: Pydantic モデル連携（Pydantic バリデーション導入後）**

```python
from polyfactory.factories.pydantic_factory import ModelFactory
from jvstable.core.schemas import ParsedRaceEntry  # セクション 4 で作成

class RaceEntryModelFactory(ModelFactory):
    __model__ = ParsedRaceEntry
    # Pydantic のバリデーションを通過するデータが自動生成される

def test_bulk_upsert_stress():
    """100 件の一括 UPSERT がエラーなく完了することを検証する。"""
    entries = RaceEntryModelFactory.batch(100)
    rows = [e.model_dump() for e in entries]
    result = upsert_race_entries_batch(conn, rows)
    assert result == 100
```

**段階 3: JV-Data バイト列ファクトリの集約**

現在複数ファイルに散在している `_build_ra_fixture()` / `_build_se_fixture()` を
`tests/factories.py` に集約する。

```python
# tests/factories.py に追加
def build_ra_bytes(
    *,
    race_date: str = "20240101",
    year: str = "2025",
    course_cd: str = "05",
    round_number: str = "01",
    day_number: str = "02",
    race_number: str = "11",
) -> bytes:
    """RA レコードのテスト用バイト列を生成する。"""
    base = bytearray(620)
    base[0:2] = b"RA"
    base[2:3] = b"1"
    base[3:11] = race_date.encode()
    base[11:15] = year.encode()
    base[15:19] = f"{int(course_cd):02d}{int(round_number):02d}".encode()
    base[19:21] = course_cd.encode()
    base[21:23] = round_number.encode()
    base[23:25] = day_number.encode()
    base[25:27] = race_number.encode()
    return bytes(base)

def build_se_bytes(
    *,
    horse_number: int = 1,
    horse_cd: str = "1234567890",
    horse_name: str = "サンプル馬",
    jockey_cd: str = "01234",
    trainer_cd: str = "99999",
) -> bytes:
    """SE レコードのテスト用バイト列を生成する。"""
    base = bytearray(400)
    base[0:2] = b"SE"
    # ... 共通のオフセット設定
    base[28:30] = f"{horse_number:02d}".encode()
    base[30:40] = horse_cd.encode().ljust(10)
    base[40:76] = horse_name.encode("shift_jis").ljust(36)
    base[85:90] = trainer_cd.encode()
    base[296:301] = jockey_cd.encode()
    return bytes(base)
```

**効果**: テストデータの重複を解消し、仕様変更時の修正箇所を 1 箇所に集約する。

#### E. httpx（`httpx>=0.28.1`）— 非同期 API テスト

**現状**: FastAPI テストは `TestClient`（同期ラッパー）のみ。`admin_ui` は
`@pytest.mark.anyio` で非同期テストを行っているが、`httpx.AsyncClient` は使っていない。

**問題**: `TestClient` は内部で `anyio` ループを起動するため、非同期ミドルウェアや
WebSocket のテストに制約がある。

```python
# ──── 非同期テスト用 fixture ────
import httpx
import pytest

@pytest.fixture
async def async_client():
    """FastAPI 非同期テストクライアント。"""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client

# ──── 使用例 ────
@pytest.mark.anyio
async def test_realtime_race_async(async_client: httpx.AsyncClient, mocker) -> None:
    """リアルタイム API の非同期テスト。"""
    mocker.patch("jvstable.api.get_api", return_value=MagicMock())
    mocker.patch("jvstable.api.create_engine_from_env", return_value=MagicMock())

    response = await async_client.post(
        "/realtime/race",
        json={"race_id": "202401010101", "dataspec": "race_unit"},
    )
    assert response.status_code in (200, 503)

@pytest.mark.anyio
async def test_concurrent_requests(async_client: httpx.AsyncClient, mocker) -> None:
    """複数リクエストの同時実行テスト。"""
    import asyncio
    mocker.patch("jvstable.api.get_api", return_value=MagicMock())

    tasks = [async_client.get("/health") for _ in range(10)]
    responses = await asyncio.gather(*tasks)
    assert all(r.status_code == 200 for r in responses)
```

**効果**: 非同期処理のバグ（レースコンディション等）を検出可能になる。

#### F. jsonschema（`jsonschema>=4.26.0`）— JSONL 構造検証

**現状**: ダンプファイル（JSONL）のメタデータ検証が手動。
`tests/helpers.py` の `make_mock_api()` が生成する JSONL の構造が
正しいかどうかのテストがない。

```python
# tests/unit/test_dump_reader.py に追加
from jsonschema import validate

DUMP_LINE_SCHEMA = {
    "oneOf": [
        {  # メタデータ行
            "type": "object",
            "properties": {
                "type": {"const": "meta"},
                "return_code": {"type": "integer"},
                "read_count": {"type": "integer", "minimum": 0},
                "download_count": {"type": "integer", "minimum": 0},
                "timestamp": {"type": "string"},
            },
            "required": ["type", "return_code", "read_count", "download_count"],
        },
        {  # データ行
            "type": "object",
            "properties": {
                "rc": {"type": "integer"},
                "d": {"type": "string"},   # base64
                "f": {"type": "string"},   # ファイル名
            },
            "required": ["rc"],
        },
    ]
}

def test_dump_file_structure(tmp_path) -> None:
    """make_mock_api が生成する JSONL が正しい構造を持つことを検証する。"""
    import json
    api = make_mock_api(_build_ra_fixture(), [_build_se_fixture(1)])
    output = tmp_path / "test.jsonl"
    api.dump_data("RACE", "20240101000000", 1, str(output))

    with open(output) as f:
        for line in f:
            data = json.loads(line)
            validate(instance=data, schema=DUMP_LINE_SCHEMA)
```

---

### 3.2 テスト実行の高速化・安定化

#### A. pytest-timeout（`pytest-timeout>=2.4.0`）

```toml
# pyproject.toml に追加
[tool.pytest.ini_options]
timeout = 30          # ユニットテスト: 30 秒でタイムアウト
```

```python
# 統合テストなど時間のかかるテストには個別設定
@pytest.mark.timeout(120)
@pytest.mark.integration
def test_full_etl_pipeline(db_engine) -> None:
    ...
```

#### B. pytest-xdist（`pytest-xdist>=3.8.0`）— 並列テスト実行

```bash
# ユニットテストを CPU コア数に応じて並列実行
uv run pytest tests/unit/ -n auto

# 統合テストは DB 競合を避けるため逐次実行（または慎重に並列化）
uv run pytest tests/integration/ -n 0
```

**注意**: 統合テストを並列化する場合は、テストごとに独立したスキーマまたは
テーブルプレフィックスを使用する必要がある。現在の `TRUNCATE` ベースの
クリーンアップは並列実行と相性が悪い。

#### C. pytest-cov（`pytest-cov>=7.0.0`）— カバレッジの常時計測

```bash
# カバレッジ付き実行
uv run pytest --cov=src/jvstable --cov-report=term-missing tests/unit/

# HTML レポート生成
uv run pytest --cov=src/jvstable --cov-report=html tests/unit/

# CI 向け: 閾値未達でエラー
uv run pytest --cov=src/jvstable --cov-fail-under=60 tests/unit/
```

**現在のカバレッジ推定**: テストファイル数（73）とソースファイル数（約60モジュール）から、
概ね 50〜70% 程度と推定される。パーサーとローダーのカバレッジが高く、
`admin_ui/` と `scraping/` のカバレッジが低いと思われる。

---

### 3.3 開発ワークフロー強化ツール

#### A. pre-commit（`pre-commit>=4.5.1`）

**現状**: `.pre-commit-config.yaml` が存在しない。品質チェックはコミット前に自動実行されない。

```yaml
# .pre-commit-config.yaml（新規作成）
repos:
  - repo: local
    hooks:
      - id: ruff-check
        name: ruff check
        entry: uv run ruff check --fix
        language: system
        types: [python]
      - id: ruff-format
        name: ruff format
        entry: uv run ruff format --check
        language: system
        types: [python]
      - id: ty-check
        name: ty check
        entry: uv run ty check
        language: system
        types: [python]
        pass_filenames: false
      - id: no-debug-imports
        name: デバッグインポートの検出
        entry: uv run ruff check --select T20,ICN
        language: system
        types: [python]
```

**導入手順**:
1. `.pre-commit-config.yaml` を作成する
2. `uv run pre-commit install` でフック登録する
3. `uv run pre-commit run --all-files` で既存コードを検証する

#### B. taskipy（`taskipy>=1.2.1`）

```toml
# pyproject.toml に追加
[tool.taskipy.tasks]
lint = "ruff check ."
format = "ruff format ."
typecheck = "ty check ."
test = "pytest tests/unit/"
test_all = "pytest"
test_int = "pytest -m integration"
cov = "pytest --cov=src/jvstable --cov-report=term-missing tests/unit/"
quality = "task lint && task format && task typecheck && task test"
audit = "pip-audit"
deps = "deptry ."
```

**使用方法**:
- `uv run task quality` — 品質サイクル一括実行
- `uv run task cov` — カバレッジ付きテスト
- `uv run task audit` — セキュリティ監査

#### C. commitizen（`commitizen>=4.12.1`）

プロジェクトのコミットルール（日本語 Conventional Commits）と
commitizen のデフォルト（英語）が競合するため、**changelog 生成専用ツール**として位置付ける。

```toml
[tool.commitizen]
name = "cz_conventional_commits"
version = "0.1.0"
tag_format = "v$version"
```

コミットメッセージ自体は `.cursor/rules/git-commit.mdc` の日本語ルールに従い、
commitizen は `cz changelog` でのリリースノート生成にのみ使用する。
`cz commit` によるコミットメッセージの強制は行わない。

#### D. pip-audit（`pip-audit>=2.10.0`）

```bash
# 脆弱性スキャン
uv run pip-audit

# JSON 出力（CI 向け）
uv run pip-audit --format json --output audit-report.json

# 修正提案付き
uv run pip-audit --fix --dry-run
```

---

### 3.4 コード品質分析ツール

#### A. deptry（`deptry>=0.24.0`）— 未使用依存の検出

```bash
uv run deptry .
```

**期待される検出結果**: `flask`, `reflex`, `numpy`, `pandas`, `openpyxl`, `structlog` が
「未使用」として報告される。このうち活用計画があるもの（`structlog` 等）は
除外設定で対応する。

```toml
# pyproject.toml に追加（計画的に未使用のものを除外）
[tool.deptry]
ignore_notebooks = true
per_rule_ignores = {DEP002 = ["structlog", "numpy", "pandas", "openpyxl"]}
```

#### B. radon（`radon>=6.0.1`）— 循環的複雑度

```bash
# 複雑度 C 以上（要改善）の関数
uv run radon cc src/jvstable/ -nc

# 保守性インデックス
uv run radon mi src/jvstable/ -s
```

**活用方法**: 複雑度 C 以上の関数を特定し、テスト追加 → リファクタリングの順で改善する。
特に `parsers/` の巨大パース関数が候補になると予想される。

#### C. duplifinder（`duplifinder>=11.0.1`）— コード重複検出

```bash
uv run duplifinder src/jvstable/
uv run duplifinder tests/        # テストコードの重複も検出
```

**期待される検出**: `loaders/masters/` の `breeders.py` / `jockeys.py` / `owners.py` /
`trainers.py` 間の類似パターン、テストの `_build_*_fixture()` の重複。

#### D. pydeps（`pydeps>=3.0.2`）— 依存関係可視化

```bash
uv run pydeps src/jvstable --max-bacon=2 -o docs/dependency_graph.svg
```

---

### 3.5 ドキュメンテーション

#### MkDocs + mkdocs-material + mkdocstrings を採用する

既存ドキュメントが Markdown（`.md`）で統一されており、mkdocs-material のデザインと
機能が現代的であるため、MkDocs を採用する。`sphinx` は `uv remove sphinx` で削除する。

```yaml
# mkdocs.yml（新規作成）
site_name: JVStable Documentation
theme:
  name: material
  language: ja
  palette:
    primary: indigo
    accent: amber
  features:
    - navigation.tabs
    - navigation.sections
    - search.highlight
    - content.code.copy

plugins:
  - search
  - mkdocstrings:
      handlers:
        python:
          options:
            docstring_style: google
            show_source: true
            show_root_heading: true

nav:
  - ホーム: index.md
  - データベース設計:
    - 概要: database/00-index.md
    - 設計原則: database/01-design-principles.md
  - アプリケーション:
    - 概要: app/README.md
  - API リファレンス:
    - パーサー: api/parsers.md
    - ローダー: api/loaders.md
```

---

### 3.6 デバッグ・プロファイリング（必要時に使用）

#### A. icecream（`icecream>=2.1.10`）

```python
from icecream import ic
ic(race_id)       # => ic| race_id: '202401010101'
ic(parsed_data)   # => ic| parsed_data: {'horse_cd': '2020100001', ...}
```

**注意**: 本番コードにコミットしないこと。pre-commit の `no-debug-imports` フックで検出する。

#### B. py-spy（`py-spy>=0.4.1`）

```bash
# ETL プロファイリング（フレームグラフ生成）
uv run py-spy record -o profile.svg -- uv run jvstable load-data --phase masters

# リアルタイム TOP 表示
uv run py-spy top --pid <PID>
```

#### C. rich（`rich>=14.3.1`）

テスト結果の表示改善よりも、CLI コマンド出力の品質向上に活用する。

```python
from rich.console import Console
from rich.table import Table

console = Console()

def print_phase_summary(phases: list[dict]) -> None:
    table = Table(title="ETL フェーズ実行結果")
    table.add_column("フェーズ", style="cyan")
    table.add_column("レコード数", justify="right")
    table.add_column("所要時間", justify="right")
    table.add_column("ステータス", justify="center")
    for p in phases:
        status = "[green]完了[/green]" if p["success"] else "[red]失敗[/red]"
        table.add_row(p["name"], str(p["count"]), f"{p['elapsed']:.1f}s", status)
    console.print(table)
```

#### D. ipdb / ipython

```bash
# ipdb をデフォルトデバッガに設定
$env:PYTHONBREAKPOINT = "ipdb.set_trace"

# コード内で breakpoint() を呼ぶだけで ipdb が起動する
```

---

### 3.7 dev 依存の削除候補

| ライブラリ | 理由 |
|---|---|
| **sphinx** | MkDocs を採用したため不要。`uv remove sphinx` で削除する |

上記以外の dev 依存はすべて活用計画があるため、維持する。

---

## 4. 統合リファクタリング計画

### 4.1 ロギング基盤の統一（structlog 導入）

**影響範囲**: 全モジュール
**優先度**: 最高

| ステップ | 内容 | 影響ファイル |
|---|---|---|
| 1 | `infra/logging.py` を新規作成 | 新規 |
| 2 | CLI エントリポイントで初期化 | `cli/__init__.py` |
| 3 | `orchestration/` のログを置換 | `orchestration/**/*.py` |
| 4 | `loaders/` のログを置換 | `loaders/**/*.py` |
| 5 | `infra/` のログを置換 | `infra/*.py` |
| 6 | `api.py`, `admin_ui/` のログを置換 | `api.py`, `admin_ui/**/*.py` |

### 4.2 バリデーション層の導入（Pydantic 拡張）

**影響範囲**: `parsers/` → `loaders/`
**優先度**: 高

| ステップ | 内容 |
|---|---|
| 1 | `core/schemas.py` に主要レコードの Pydantic モデルを定義 |
| 2 | `parsers/` の出力を Pydantic モデルで検証するオプション層を追加 |
| 3 | バリデーションエラーを structlog で記録 |
| 4 | 段階的に全パーサーに適用 |

### 4.3 設定管理の統一（python-dotenv + Pydantic）

**影響範囲**: `infra/database.py`, `cli/_common.py`, `alembic/env.py`
**優先度**: 中

| ステップ | 内容 |
|---|---|
| 1 | `core/config.py` に `AppConfig` Pydantic モデルを定義 |
| 2 | `load_dotenv()` の呼び出しをエントリポイントに集約 |
| 3 | 各モジュールの `os.getenv()` を `AppConfig` 経由に置換 |

### 4.4 不要依存の削除

```bash
uv remove flask reflex
# sphinx を削除する場合（MkDocs 採用時）
uv remove sphinx
```

### 4.5 COPY 戦略の拡大（psycopg2）

**影響範囲**: `loaders/`
**優先度**: 中（大量データ投入テーブルのみ）

| テーブル | 対象ファイル | 期待効果 |
|---|---|---|
| `training_records` | `loaders/training.py` | 3〜5 倍高速化 |
| `odds_win_history` | `loaders/odds.py`（拡張） | 5〜10 倍高速化 |
| `payouts` | `loaders/races/core.py` | 2〜3 倍高速化 |

---

## 5. 実装ロードマップ

### フェーズ 1: 基盤整備（1〜2 週間）

**目標**: 開発環境の品質基盤を確立し、テストの安定性を保証する

| # | タスク | ライブラリ | 見積 |
|---|---|---|---|
| 1.1 | 不要依存の削除（`flask`, `reflex`） | — | 0.5h |
| 1.2 | `deptry` で未使用依存を再検証 | deptry | 0.5h |
| 1.3 | `.pre-commit-config.yaml` の作成・適用 | pre-commit, ruff, ty | 1h |
| 1.4 | `taskipy` のタスク定義追加 | taskipy | 0.5h |
| 1.5 | pytest 設定の拡充（timeout, strict-markers, coverage 設定） | pytest-timeout, pytest-cov | 1h |
| 1.6 | `ruff` の詳細ルール設定（デバッグインポート検出含む） | ruff | 1h |
| 1.7 | `tests/factories.py` の作成（`_build_*_fixture` の集約） | — | 2h |
| 1.8 | `[tool.coverage.*]` セクションの追加 | pytest-cov | 0.5h |

### フェーズ 2: ロギング統一（1〜2 週間）

**目標**: structlog による構造化ロギングを全面導入する

| # | タスク | ライブラリ | 見積 |
|---|---|---|---|
| 2.1 | `infra/logging.py` の作成 | structlog | 2h |
| 2.2 | CLI エントリポイントへの統合 | structlog | 1h |
| 2.3 | `orchestration/` のログ置換 | structlog | 4h |
| 2.4 | `loaders/` のログ置換 | structlog | 3h |
| 2.5 | `infra/`, `api.py` のログ置換 | structlog | 2h |
| 2.6 | ETL メトリクスとログの統合 | structlog | 2h |

### フェーズ 3: バリデーション・設定管理（2〜3 週間）

**目標**: Pydantic による型安全なデータバリデーションと設定管理を導入する

| # | タスク | ライブラリ | 見積 |
|---|---|---|---|
| 3.1 | `core/config.py` の作成 | pydantic, python-dotenv | 3h |
| 3.2 | 設定参照箇所の書き換え | pydantic | 4h |
| 3.3 | 主要レコードの Pydantic モデル定義 | pydantic | 6h |
| 3.4 | パーサー出力のバリデーション層追加 | pydantic | 4h |
| 3.5 | バリデーションのテスト作成 | pydantic, polyfactory, dirty-equals | 4h |

### フェーズ 4: テスト品質向上（2〜3 週間）

**目標**: テストの信頼性・表現力・効率を全面的に向上させる

| # | タスク | 対象 | ライブラリ | 見積 |
|---|---|---|---|---|
| 4.1 | 新規テストの `mocker` 必須化ルール策定 | 全テスト | pytest-mock | 0.5h |
| 4.2 | `test_api.py` の `@patch` → `mocker` 書き換え（パイロット） | tests/unit/test_api.py | pytest-mock | 2h |
| 4.3 | `test_data_loader*.py` の `@patch` → `mocker` 書き換え | tests/unit/test_data_loader*.py | pytest-mock | 3h |
| 4.4 | パーサーテストに `dirty-equals` 導入（構造検証） | tests/unit/test_parsers*.py | dirty-equals | 3h |
| 4.5 | 統合テストのアサーションに `IsPartialDict` 導入 | tests/integration/ | dirty-equals | 2h |
| 4.6 | `tests/factories.py` に `polyfactory` ファクトリ追加 | tests/factories.py | polyfactory | 3h |
| 4.7 | `httpx.AsyncClient` による非同期 API テスト追加 | tests/unit/test_api.py | httpx | 2h |
| 4.8 | JSONL ダンプの構造検証テスト追加 | tests/unit/test_dump_reader*.py | jsonschema | 1h |
| 4.9 | `pytest-xdist` 並列実行の検証・設定 | pyproject.toml | pytest-xdist | 1h |
| 4.10 | カバレッジ閾値の設定と CI 連携 | pyproject.toml | pytest-cov | 1h |

### フェーズ 5: 分析・レポート機能（2〜3 週間）

**目標**: pandas/numpy/openpyxl によるデータ分析・レポート機能を追加する

| # | タスク | ライブラリ | 見積 |
|---|---|---|---|
| 5.1 | `admin_ui` の統計表示に pandas を導入 | pandas, numpy | 4h |
| 5.2 | データ品質レポート（Excel 出力） | openpyxl | 3h |
| 5.3 | 監査コマンド（`jvstable audit`）の拡張 | pandas | 3h |
| 5.4 | ラップタイム分析ユーティリティ | numpy | 2h |

### フェーズ 6: パフォーマンス最適化（1〜2 週間）

**目標**: COPY 戦略の拡大とプロファイリングによるボトルネック解消

| # | タスク | ライブラリ | 見積 |
|---|---|---|---|
| 6.1 | `py-spy` による ETL ボトルネック特定 | py-spy | 2h |
| 6.2 | COPY 戦略の `training_records` への適用 | psycopg2 | 3h |
| 6.3 | COPY 戦略の `odds_win_history` への適用 | psycopg2 | 3h |
| 6.4 | SQLAlchemy コネクションプール最適化 | sqlalchemy | 2h |
| 6.5 | `radon` による複雑度測定・リファクタリング | radon | 3h |

### フェーズ 7: ドキュメンテーション（1 週間）

**目標**: MkDocs によるドキュメントサイトの構築

| # | タスク | ライブラリ | 見積 |
|---|---|---|---|
| 7.1 | `mkdocs.yml` の作成 | mkdocs, mkdocs-material | 2h |
| 7.2 | API リファレンスの自動生成設定 | mkdocstrings | 2h |
| 7.3 | 既存ドキュメントの MkDocs 統合 | mkdocs | 2h |
| 7.4 | `sphinx` の依存削除 | — | 0.5h |

---

## 6. メンテナンスガイドライン

### 6.1 定期実行タスク

| 頻度 | タスク | コマンド |
|---|---|---|
| コミット毎 | Lint/Format/型チェック | `uv run pre-commit run`（自動） |
| 日次 | ユニットテスト | `uv run pytest -m "not integration"` |
| 週次 | 全テスト（統合含む） | `uv run pytest` |
| 月次 | セキュリティ監査 | `uv run pip-audit` |
| 月次 | 依存関係更新 | `uv lock --upgrade` |
| 月次 | 未使用依存チェック | `uv run deptry .` |
| 四半期 | 複雑度測定 | `uv run radon cc src/jvstable/ -nc` |
| 四半期 | コード重複チェック | `uv run duplifinder src/jvstable/` |

### 6.2 依存関係更新のルール

1. **パッチバージョン**（例: 2.0.45 → 2.0.46）: テスト通過後に即座に適用する
2. **マイナーバージョン**（例: 2.0 → 2.1）: CHANGELOG を確認し、破壊的変更がないことを確認してから適用する
3. **メジャーバージョン**（例: 1.x → 2.x）: 移行ガイドを精読し、段階的に移行する。ブランチを分けて作業する

### 6.3 新規ライブラリ追加時のチェックリスト

- [ ] ライセンスが MIT/BSD/Apache 2.0 等の許容的ライセンスであること
- [ ] PyPI でのダウンロード数・メンテナンス状況を確認すること
- [ ] `pip-audit` で既知の脆弱性がないことを確認すること
- [ ] 本文書に活用計画を追記すること
- [ ] テストで使用方法を示すこと

### 6.4 パフォーマンス監視の指標

| 指標 | 目標値 | 測定方法 |
|---|---|---|
| ETL 全フェーズ完了時間 | < 4 時間 | structlog メトリクス |
| 単一レコード処理時間 | < 1ms | py-spy プロファイリング |
| API レスポンスタイム（P95） | < 500ms | uvicorn アクセスログ |
| DB コネクションプール使用率 | < 80% | SQLAlchemy イベント |
| テスト実行時間（ユニット） | < 60 秒 | pytest-timeout |

---

## 付録: ライブラリバージョン固定方針

`pyproject.toml` では `>=` で下限のみ指定し、`uv.lock` で実際のバージョンを固定する。
これにより、`uv lock --upgrade` で安全にアップグレードしつつ、再現可能なビルドを保証する。

```toml
# 良い例（下限指定 + lock ファイルで固定）
"sqlalchemy>=2.0.46"

# 悪い例（上限固定は互換性問題を先送りにする）
"sqlalchemy>=2.0.46,<3.0"
```
