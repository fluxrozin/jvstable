# JVStable

JRA-VAN API で競馬の過去データを取得し、PostgreSQL に保存するツール。

## クイックスタート

1. PostgreSQL を用意する → [docs/postgresql-server.md](docs/postgresql-server.md)
2. `cp .env.example .env` のうえ、`DB_HOST` / `DB_PORT` / `DB_NAME` / `DB_USER` / `DB_PASSWORD` を設定
3. `uv sync`
4. `uv run python -m jvstable.cli init-db`
5. （任意）コードマスタを投入する場合: `uv run python -m jvstable.cli seed-code-masters` または `init-db --seed-code-masters`
6. `uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-12-31`
7. **大量ロード時**: ロード完了後に `psql -f schemas/indexes.sql` でインデックスを一括作成すると高速（[schemas/README.md](schemas/README.md)）

データ取得には **Windows・32bit Python・JV-Link** が必要。詳細なセットアップ・コマンド一覧は **[docs/app/operations-guide.md](docs/app/operations-guide.md)** を参照。

## 主なコマンド

| コマンド | 説明 |
|----------|------|
| `uv run python -m jvstable.cli init-db` | スキーマ初期化（既存データは DROP される。残す場合は `--preserve-data`） |
| `uv run python -m jvstable.cli seed-code-masters` | code_masters にシード投入（冪等） |
| `uv run python -m jvstable.cli load-data --start-date YYYY-MM-DD --end-date YYYY-MM-DD` | 指定期間のデータ取得 |
| `uv run python -m jvstable.cli check-stubs` | 残留ゴースト確認 |

ログは既定で `logs/jvstable.log`。`--log-file` や `LOG_LEVEL` で変更可能。

## ドキュメント

- **[docs/app/operations-guide.md](docs/app/operations-guide.md)** — セットアップ・操作手順・コマンド一覧
- **[docs/postgresql-server.md](docs/postgresql-server.md)** — PostgreSQL の用意（docker-compose / NAS）
- **[docs/database/](docs/database/)** — データベース設計・テーブル定義
- **[TROUBLESHOOTING.md](TROUBLESHOOTING.md)** — トラブル時

## ライセンス

[MIT License](LICENSE)
