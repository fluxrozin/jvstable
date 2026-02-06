# アーキテクチャ設計

スクレイピング機能のアーキテクチャ設計を定義する。

---

## 1. 設計方針

### 1.1 基本方針

**スクレイピング専用Dockerコンテナを分離し、JV-Link処理とは独立して実行する。**

| 処理 | 実行環境 | Python | 理由 |
|------|---------|--------|------|
| JV-Link処理 | Windowsホスト | 32bit | JV-Linkは32bit専用COMオブジェクト |
| スクレイピング | Dockerコンテナ | 64bit | Playwrightのパフォーマンス向上、NordVPN対応 |

### 1.2 分離の理由

1. **アーキテクチャの制約**
   - JV-Linkは32bit専用のWindows COMオブジェクト
   - 64bit Pythonからは32bit COMオブジェクトにアクセスできない
   - スクレイピングは64bit Pythonの方がパフォーマンスが良い（Playwright等）

2. **責務の分離**
   - JV-Link処理: Windowsホストで32bit Python（現状維持）
   - スクレイピング: Dockerコンテナで64bit Python（新規）
   - 互いに独立して実行可能

3. **Fail-Soft設計との整合**
   - スクレイピングの失敗がメイン処理（load-data）に影響しない
   - コンテナ分離により、プロセスレベルでの独立性を確保

---

## 2. システム構成

### 2.1 全体構成図

```text
┌─────────────────────────────────────────────────────────┐
│  Windows Host                                           │
│                                                         │
│  ┌──────────────────────────────────────────────────┐  │
│  │ JV-Link処理 (32bit Python)                       │  │
│  │ - load-data (ETL)                                │  │
│  │ - realtime (リアルタイム取得)                    │  │
│  │ - admin-ui (管理UI)                              │  │
│  └──────────────────────────────────────────────────┘  │
│           │                                             │
│           │ PostgreSQL接続                              │
│           ▼                                             │
│  ┌──────────────────────────────────────────────────┐  │
│  │ PostgreSQL (Docker Container)                    │  │
│  │ - ポート: 5432                                    │  │
│  │ - ボリューム: ./pgdata                            │  │
│  └──────────────────────────────────────────────────┘  │
│           ▲                                             │
│           │ PostgreSQL接続                              │
│           │                                             │
│  ┌──────────────────────────────────────────────────┐  │
│  │ スクレイピング (Docker Container)                │  │
│  │ - 64bit Python                                   │  │
│  │ - Playwright                                     │  │
│  │ - NordVPN                                        │  │
│  │ - 定期実行（タスクスケジューラ or cron）         │  │
│  └──────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────┘
```

### 2.2 データフロー

```text
1. JV-Link処理（Windowsホスト）
   └─> PostgreSQLにレースデータを書き込み

2. スクレイピング（Dockerコンテナ）
   └─> PostgreSQLからレースID等を読み取り
   └─> Webサイトからデータを取得
   └─> PostgreSQLに補完データを書き込み

3. データ利用
   └─> JV-Link処理・スクレイピングの両方のデータを参照可能
```

---

## 3. Dockerコンテナ設計

### 3.1 コンテナ構成

| 項目 | 内容 |
|------|------|
| ベースイメージ | `python:3.12-slim`（64bit） |
| 主要パッケージ | Playwright, BeautifulSoup4, psycopg2, NordVPN CLI |
| ボリューム | ログ出力用（`./logs:/app/logs`） |
| ネットワーク | Dockerネットワーク経由でPostgreSQLに接続 |

**注**: プロジェクトコード（`src/jvstable/`配下のPythonソースコード、`pyproject.toml`等）はDockerfileの`COPY`命令でイメージに含める。開発時は必要に応じてボリュームマウントでホストのコードをマウント可能。

**プロジェクトコードが必要な理由**:

スクレイピング機能は以下のプロジェクトコードに依存しているため、コンテナ内に含める必要がある：

| 依存項目 | 用途 | モジュール |
|---------|------|-----------|
| **データベース接続** | PostgreSQLへの接続・クエリ実行 | `infra/database.py`（`create_engine_from_env`等） |
| **SQLAlchemyモデル** | テーブル定義・ORM操作 | `core/models.py`（`courses`, `races`, `race_entries`等） |
| **エラーログ記録** | スクレイピングエラーの記録 | `error_logs`テーブルへの書き込み |
| **設定管理** | 環境変数の読み込み・設定 | `infra/database.py`（`.env`ファイルの読み込み） |
| **CLIコマンド** | スクレイピング実行エントリーポイント | `cli/scrape.py`（`python -m jvstable.cli.scrape`） |

**代替案（非推奨）**:

スタンドアロンスクリプトを作成してプロジェクトコードを除外することも可能だが、以下の理由で推奨しない：

- コードの重複（データベース接続ロジックの再実装が必要）
- 保守性の低下（モデル定義の変更時に2箇所を修正する必要）
- スキーマ変更への追従が困難（プロジェクトのスキーマ変更に自動的に対応できない）

したがって、プロジェクトコード全体を含める設計を採用する。

### 3.2 NordVPN統合

**目的**: IPアドレスの変更により、レート制限やブロックを回避する。

**基本的な方針**:

- **NordVPNは必須機能**: スクレイピング実行時にVPN接続を確立してIP変更を行う
- **レート制限との併用**: 適切な待機時間（1-3秒）を設定し、サーバー負荷に配慮する（[03-rate-errors.md](03-rate-errors.md) 参照）
- **Fail-Soft設計**: VPN接続の失敗時もエラーログに記録して継続（スクレイピング自体は継続）

**実装方針**:

- NordVPN CLIをコンテナ内にインストール（必須）
- 環境変数でNordVPN認証情報を設定（必須）
- スクレイピング実行前にVPN接続を確立
- 実行後にVPN切断（オプション）

**注意事項**:

- NordVPNの利用規約を遵守すること
- VPN接続の失敗時はエラーログに記録して継続（Fail-Soft）
- IP変更の頻度は適切に制御（過度な変更は避ける）
- 認証情報が未設定の場合はエラーとして扱う（必須機能のため）

---

## 4. 実装詳細

### 4.1 Dockerfile

```dockerfile
FROM python:3.12-slim

# システムパッケージのインストール
RUN apt-get update && apt-get install -y \
    curl \
    wget \
    gnupg \
    && rm -rf /var/lib/apt/lists/*

# NordVPN CLIのインストール（必須）
RUN wget -qO - https://repo.nordvpn.com/gpg/nordvpn_public.asc | apt-key add - && \
    echo "deb https://repo.nordvpn.com/deb/nordvpn/debian stable main" | tee /etc/apt/sources.list.d/nordvpn.list && \
    apt-get update && \
    apt-get install -y nordvpn && \
    rm -rf /var/lib/apt/lists/*

# Playwrightの依存関係
RUN apt-get update && apt-get install -y \
    libnss3 \
    libnspr4 \
    libatk1.0-0 \
    libatk-bridge2.0-0 \
    libcups2 \
    libdrm2 \
    libdbus-1-3 \
    libxkbcommon0 \
    libxcomposite1 \
    libxdamage1 \
    libxfixes3 \
    libxrandr2 \
    libgbm1 \
    libasound2 \
    && rm -rf /var/lib/apt/lists/*

# 作業ディレクトリの設定
WORKDIR /app

# プロジェクトコードのコピー（読み取り専用）
COPY pyproject.toml uv.lock ./
COPY src/ ./src/

# Python依存関係のインストール
RUN pip install --no-cache-dir uv && \
    uv pip install --system -e .

# Playwrightブラウザのインストール
RUN playwright install chromium && \
    playwright install-deps chromium

# ログディレクトリの作成
RUN mkdir -p /app/logs

# スクレイピングコマンドのエントリーポイント
ENTRYPOINT ["python", "-m", "jvstable.cli.scrape"]
```

### 4.2 docker-compose.yml への追加

```yaml
services:
  # ... 既存の db, backups, pgadmin ...

  scraper:
    build:
      context: .
      dockerfile: Dockerfile.scraper
    container_name: jvstable-scraper
    restart: "no"  # 手動実行またはタスクスケジューラで起動
    environment:
      # PostgreSQL接続情報
      DB_HOST: db
      DB_PORT: 5432
      DB_NAME: ${DB_NAME:-jvstable_db}
      DB_USER: ${DB_USER:-myuser}
      DB_PASSWORD: ${DB_PASSWORD:-mypassword}
      # NordVPN認証情報（必須）
      NORDVPN_USERNAME: ${NORDVPN_USERNAME}
      NORDVPN_PASSWORD: ${NORDVPN_PASSWORD}
      # スクレイピング設定
      SCRAPE_SOURCE: ${SCRAPE_SOURCE:-all}  # all, jra_course, track_index, external_rating
      SCRAPE_RATE_LIMIT_SEC: ${SCRAPE_RATE_LIMIT_SEC:-2}
    volumes:
      - ./logs:/app/logs  # ログ出力用
      # 開発時のみ: プロジェクトコードをマウント（ホットリロード用）
      # - ./src:/app/src:ro
      # - ./pyproject.toml:/app/pyproject.toml:ro
    depends_on:
      - db
    networks:
      - default
```

**注意**: 本番環境ではプロジェクトコードはイメージに含まれるため、ボリュームマウントは不要。開発時のみコメントアウトを解除してホストのコードをマウント可能。

### 4.3 CLIコマンドの追加

`src/jvstable/cli/scrape.py` を作成し、スクレイピング専用のCLIコマンドを実装する。

```python
"""スクレイピングCLIコマンド."""

import sys
from typing import Optional

def main() -> int:
    """スクレイピングを実行する."""
    # 実装: スクレイピングロジック
    # - NordVPN接続（必須）
    # - PostgreSQLから対象データを取得
    # - Webサイトからデータをスクレイピング
    # - PostgreSQLに結果を書き込み
    # - エラーログの記録
    return 0

if __name__ == "__main__":
    sys.exit(main())
```

---

## 5. 実行方法

### 5.1 手動実行

```powershell
# Dockerコンテナのビルド
docker-compose build scraper

# スクレイピングの実行（1回実行して終了）
docker-compose run --rm scraper

# 特定のソースのみ実行
docker-compose run --rm scraper -e SCRAPE_SOURCE=jra_course
```

### 5.2 定期実行（タスクスケジューラ）

Windowsタスクスケジューラで定期実行する場合：

```powershell
# タスクの作成（例: 毎日8:00に実行）
$action = New-ScheduledTaskAction -Execute "docker-compose" `
    -Argument "run --rm scraper" `
    -WorkingDirectory "C:\Users\aoki\Dropbox\Projects\jvstable"
$trigger = New-ScheduledTaskTrigger -Daily -At 8:00AM
Register-ScheduledTask -TaskName "jvstable-scraper" `
    -Action $action -Trigger $trigger
```

### 5.3 コンテナ内でのcron実行（代替案）

コンテナを常駐させてcronで定期実行する場合：

```dockerfile
# Dockerfileに追加
RUN apt-get update && apt-get install -y cron && \
    rm -rf /var/lib/apt/lists/*

# crontabの設定
RUN echo "0 8 * * * python -m jvstable.cli.scrape" | crontab -

# cronの起動
CMD ["cron", "-f"]
```

**注意**: この方式はコンテナを常駐させる必要があるため、リソース消費が増える。タスクスケジューラでの実行を推奨。

---

## 6. メリット・デメリット

### 6.1 メリット

| 項目 | 説明 |
|------|------|
| **64bit Python** | Playwright等のパフォーマンス向上 |
| **NordVPN統合** | IP変更によるレート制限回避が容易 |
| **環境分離** | スクレイピング専用環境で依存関係を管理 |
| **独立性** | JV-Link処理に影響を与えない |
| **再現性** | Dockerイメージで環境を固定化 |
| **スケーラビリティ** | 必要に応じて複数コンテナで並列実行可能 |

### 6.2 デメリット・注意事項

| 項目 | 説明 | 対策 |
|------|------|------|
| **Docker環境が必要** | Windows上でDocker Desktopが必要 | Docker Desktopのインストール |
| **ネットワーク設定** | Dockerネットワーク経由でPostgreSQLに接続 | docker-compose.ymlで設定 |
| **NordVPN認証情報** | 環境変数で管理が必要（必須） | `.env`ファイルで管理（gitignoreに追加）、未設定時はエラー |
| **ログ管理** | コンテナとホストのログを統合 | ボリュームマウントで統合 |

---

## 7. セキュリティ考慮事項

### 7.1 認証情報の管理

- NordVPN認証情報は環境変数で管理
- `.env`ファイルをgitignoreに追加（既に設定済み）
- `.env.example`にテンプレートを追加（実装時に実施）

**`.env.example`への追加例**:

```bash
# NordVPN (スクレイピング用、必須)
NORDVPN_USERNAME=your_username
NORDVPN_PASSWORD=your_password

# スクレイピング設定
SCRAPE_SOURCE=all  # all, jra_course, track_index, external_rating
SCRAPE_RATE_LIMIT_SEC=2
```

- 本番環境ではシークレット管理サービス（例: Docker Secrets）を使用

### 7.2 ネットワークセキュリティ

- スクレイピングコンテナはPostgreSQLにのみ接続可能
- 外部への接続はNordVPN経由で保護
- 不要なポートは公開しない

---

## 8. 監視・ログ

### 8.1 ログ出力

- コンテナの標準出力・標準エラー出力をログファイルにリダイレクト
- `logs/scraper.log` に統合して管理
- admin-uiでログを参照可能にする

### 8.2 メトリクス

- スクレイピング実行回数・成功/失敗件数
- 実行時間・レート制限発生回数
- PostgreSQLへの書き込み件数

---

## 9. 関連ドキュメント

- 目的・スコープ: [01-policy-scope.md](01-policy-scope.md)
- 対象サイト・取得項目: [02-sources-fields.md](02-sources-fields.md)
- レート制限・エラー: [03-rate-errors.md](03-rate-errors.md)
- 保存先・スキーマ: [04-storage-schema.md](04-storage-schema.md)
- 運用: [05-operations.md](05-operations.md)
- テスト: [06-testing.md](06-testing.md)
- 起動方式・自動化: [../../operations/07-startup-automation.md](../../operations/07-startup-automation.md)
