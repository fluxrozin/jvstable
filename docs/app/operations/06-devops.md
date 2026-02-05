# DevOps・環境

CI/CD、監視、ログ、セキュリティに関する運用方針を説明する。

---

## 1. 環境一覧

| 環境 | 用途 | 実行環境 | DB |
|------|------|---------|-----|
| **開発（Local）** | 開発・単体・結合テスト | Windows（JV-Link 利用時は 32bit Python） | ローカル PostgreSQL または Docker |
| **CI** | 単体・結合テスト、Lint・型チェック | GitHub Actions 等 | テスト用 PostgreSQL |
| **本番** | 定期データ取得・保存 | Windows（32bit Python） | NAS 上の PostgreSQL 等 |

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
| 結合テスト | `uv run pytest -m integration` | プッシュ・PR |
| カバレッジ | `uv run pytest --cov=src/jvstable` | PR |

### 2.2 デプロイ（CD）

本アプリは「CLI を実行するだけ」のため、デプロイは以下の手順:

1. リポジトリを clone または配置
2. `uv sync` で依存を導入
3. タスクスケジューラにコマンドを登録

---

## 3. 設定管理

| 項目 | 管理方法 |
|------|---------|
| **DB 接続** | `.env` ファイル（リポジトリに含めない） |
| **ログレベル** | 環境変数 `LOG_LEVEL`（DEBUG / INFO / WARNING / ERROR） |
| **ログファイル** | `--log-file` オプション（既定: `logs/jvstable.log`） |

---

## 4. 監視・ログ

### 4.1 アプリログ

- 出力先: 標準出力および `--log-file` で指定したファイル
- 形式: 日時・レベル・メッセージ
- メトリクス: `METRICS` プレフィックスの JSON 行

```
METRICS {"event": "run_summary", "elapsed_sec": 123.45, "phases": ["races"], "record_count_by_spec": {"RA": 100}}
```

### 4.2 ログの確認

```bash
# メトリクス行のみ抽出
grep "METRICS " logs/jvstable.log

# エラーのみ抽出
grep "ERROR" logs/jvstable.log
```

### 4.3 DB 監視

[../../database/60-capacity-operations.md](../../database/60-capacity-operations.md) に従い、以下を監視する:

- 接続数
- WAL サイズ
- ディスク使用量

---

## 5. セキュリティ

| 項目 | 方針 |
|------|------|
| **認証情報** | `.env` で管理。ファイル権限で保護 |
| **ネットワーク** | DB は NAS 内または VPN 内に限定 |
| **依存関係** | uv で uv.lock を利用し、定期的に脆弱性チェック |

`.gitignore` に `.env` を記載済み。

---

## 6. ファイル構成

| ファイル | 用途 |
|----------|------|
| **docker-compose.yml** | PostgreSQL 18 と pgAdmin の起動 |
| **.env.example** | 環境変数テンプレート |
| **.gitignore** | `.env`, `logs/`, `pgdata/` 等を除外 |
| **pyproject.toml** | 依存関係・pytest マーカー・dev ツール |

---

## 7. スケジュール実行・起動方式

| 方式 | 説明 |
|------|------|
| **Windows タスクスケジューラ** | 毎日 1 回だけ実行する場合は、下記の例で登録する。 |
| **常駐方式（PM2 + schedule）** | 日次・複数時刻・ダッシュボード常駐・落ちても復帰・PC 再起動後も自動復帰が必要な場合は [07-startup-automation.md](07-startup-automation.md) を参照する。 |

Windows タスクスケジューラで定期実行する例:

| 項目 | 設定 |
|------|------|
| プログラム | `C:\path\to\.venv\Scripts\python.exe` |
| 引数 | `-m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-12-31 --log-file C:\path\to\logs\daily.log` |
| 開始 | `C:\path\to\jvstable` |
| トリガー | 毎日 AM 6:00 |

---

## 8. 関連ドキュメント

- 初回セットアップ: [01-setup.md](01-setup.md)
- コマンド一覧: [02-commands.md](02-commands.md)
- 起動方式・自動化: [07-startup-automation.md](07-startup-automation.md)
- バックアップ・リカバリ: [05-backup-recovery.md](05-backup-recovery.md)
- 品質・テスト: [../spec/04-quality-testing.md](../spec/04-quality-testing.md)
