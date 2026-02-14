# DevOps・環境

CI/CD、監視、ログ、セキュリティに関する運用方針を説明する。

---

## 1. 環境一覧

| 環境 | 用途 | 実行環境 | DB |
|------|------|---------|-----|
| **開発（Local）** | 開発・単体・結合テスト | Windows（JV-Link 利用時は C# ブリッジが必要） | Docker PostgreSQL |
| **CI** | 単体テスト、Lint・型チェック | GitHub Actions 等 | テスト用 PostgreSQL（結合テスト時） |
| **本番** | 定期データ取得・保存・リアルタイム取得 | Windows（Python + C# ブリッジ） | NAS 上の PostgreSQL |
| **NAS（Docker）** | スクレイピング | Synology NAS / Docker | 本番 PostgreSQL に接続 |

---

## 2. CI/CD

### 2.1 継続的インテグレーション（CI）

推奨するジョブ構成:

| ジョブ | コマンド | トリガー |
|--------|---------|---------|
| Lint | `uv run ruff check .` | プッシュ・PR |
| Format | `uv run ruff format --check .` | プッシュ・PR |
| 型チェック | `uv run ty check .` | プッシュ・PR |
| 単体テスト | `uv run pytest -m "not integration"` | プッシュ・PR |
| 結合テスト | `uv run pytest -m integration` | プッシュ・PR（PostgreSQL 必要） |
| カバレッジ | `uv run pytest --cov=src/jvstable` | PR |

### 2.2 デプロイ（CD）

本アプリは「CLI を実行するだけ」のため、デプロイは以下の手順:

1. リポジトリを clone または配置
2. `uv sync` で依存を導入
3. `.env` を作成（`.env.example` を参考）
4. `installer/install.ps1` でサービス・タスクを一括登録（または手動設定）

---

## 3. 設定管理

### 3.1 環境変数（`.env`）

| 項目 | 変数 | 説明 |
|------|------|------|
| DB 接続 | `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` | PostgreSQL 接続情報 |
| ログレベル | `LOG_LEVEL` | `DEBUG` / `INFO` / `WARNING` / `ERROR`（既定: `INFO`） |
| Admin UI | `ADMIN_UI_PORT` | 管理 UI のポート（既定: `8080`） |
| NordVPN | `NORDVPN_TOKEN` | NordVPN アクセストークン（スクレイピング用） |
| netkeiba | `NETKEIBA_USERNAME`, `NETKEIBA_PASSWORD` | netkeiba ログイン認証 |
| 競馬ブック | `KEIBABOOK_USERNAME`, `KEIBABOOK_PASSWORD` | 競馬ブック ログイン認証 |
| スクレイピング | `SCRAPE_SOURCE`, `SCRAPE_RATE_LIMIT_SEC` | 対象サイト、レートリミット |
| ブラウザ | `BROWSER_STORAGE_STATE_DIR` | セッション永続化ディレクトリ |
| バックアップ | `BACKUP_SCHEDULE`, `BACKUP_KEEP_DAYS` | Docker バックアップの cron 式・保持日数 |

### 3.2 CLI オプション

| 項目 | オプション | 説明 |
|------|----------|------|
| ログファイル | `--log-file` | 既定: `logs/jvstable.log` |

詳細は [02-commands.md](02-commands.md) を参照する。

---

## 4. 監視・ログ

### 4.1 アプリログ

- 出力先: 標準出力および `--log-file` で指定したファイル
- 形式: `日時 - モジュール - レベル - メッセージ`
- メトリクス: `METRICS ` プレフィックスの JSON 行（`orchestration/metrics.py`）

```
METRICS {"event": "run_summary", "elapsed_sec": 123.45, "phases": ["races"], "record_count_by_spec": {"RA": 100}}
```

### 4.2 ログの確認

```powershell
# メトリクス行のみ抽出
Select-String -Path logs\jvstable.log -Pattern "METRICS "

# エラーのみ抽出
Select-String -Path logs\jvstable.log -Pattern "ERROR"

# 末尾を表示
Get-Content logs\jvstable.log -Tail 50
```

### 4.3 error_logs テーブル

ETL 中のパースエラー・ロードエラーは `error_logs` テーブルに記録される。admin-ui ダッシュボードの「エラーログ」画面で確認・解決済みマークが可能である。

### 4.4 DB 監視

[../../database/60-capacity-operations.md](../../database/60-capacity-operations.md) に従い、以下を監視する:

- 接続数
- WAL サイズ
- ディスク使用量
- パーティション数（pg_partman 自動管理）

---

## 5. セキュリティ

| 項目 | 方針 |
|------|------|
| **認証情報** | `.env` で管理。ファイル権限で保護。`.gitignore` に記載済み |
| **ネットワーク** | DB は NAS 内または VPN 内に限定 |
| **依存関係** | uv で `uv.lock` を利用し、定期的に脆弱性チェック |
| **スクレイピング認証** | netkeiba / 競馬ブックのパスワードは `.env` に格納 |

---

## 6. ファイル構成

| ファイル / ディレクトリ | 用途 |
|------------------------|------|
| `docker-compose.yml` | PostgreSQL 18 と pgAdmin の起動 |
| `Dockerfile.postgres` | pg_partman / pg_cron 付き PostgreSQL イメージ |
| `.env.example` | 環境変数テンプレート |
| `.gitignore` | `.env`, `logs/`, `pgdata/`, `sessions/` 等を除外 |
| `pyproject.toml` | 依存関係・pytest マーカー・dev ツール |
| `uv.lock` | 依存関係のロックファイル |
| `schemas/` | DDL（`init.sql`）、ビュー（`views.sql`）、インデックス（`indexes.sql`）、シード |
| `alembic/` | マイグレーションリビジョン |
| `installer/` | 一括セットアップ・アンインストール・状態確認の PowerShell スクリプト |
| `jvlink-bridge/` | C# ブリッジ（JV-Link COM ラッパー） |
| `logs/` | アプリログ・進捗ファイル（Git 管理外） |

---

## 7. スケジュール実行・起動方式

| 方式 | 対象 | 説明 |
|------|------|------|
| **Windows サービス（NSSM）** | admin-ui | 常駐プロセス。OS 起動時に自動開始 |
| **Windows タスクスケジューラ** | realtime, morning, night, audit | スケジュールジョブの定期実行 |
| **NAS タスクスケジューラ** | scraper | Synology NAS 上の Docker コンテナでスクレイピング |

タスク一覧:

| タスク名 | 実行時刻 | 内容 |
|---------|---------|------|
| JVStable-Realtime | 毎日 8:00 | リアルタイム速報取得（プロセス内で 5 分間隔ポーリング） |
| JVStable-Morning | 毎日 9:00 | 蓄積系データ（DM/TM 等）の朝取得 |
| JVStable-Night | 毎日 20:25 | 当日の確定データ取得 |
| JVStable-Audit | 毎日 21:00 | 整合性チェック + 残留ゴースト検知 |

詳細な登録手順・PowerShell スクリプト・トラブルシューティングは [07-startup-automation.md](07-startup-automation.md) を参照する。

---

## 8. 関連ドキュメント

- 初回セットアップ: [01-setup.md](01-setup.md)
- コマンド一覧: [02-commands.md](02-commands.md)
- 起動方式・自動化: [07-startup-automation.md](07-startup-automation.md)
- バックアップ・リカバリ: [05-backup-recovery.md](05-backup-recovery.md)
- データ品質監査: [08-data-quality-audit.md](08-data-quality-audit.md)
- 品質・テスト: [../spec/04-quality-testing.md](../spec/04-quality-testing.md)
