# JVStable

JRA-VAN API で競馬の過去データを取得し、PostgreSQL に保存するツール。

## クイックスタート

1. PostgreSQL を用意する → [docs/postgresql-server.md](docs/postgresql-server.md)
2. `cp .env.example .env` のうえ、`DB_HOST` / `DB_PORT` / `DB_NAME` / `DB_USER` / `DB_PASSWORD` を設定
3. `uv sync`
4. `uv run python -m jvstable.cli init-db`（code_masters のシードはデフォルトで投入される。不要な場合は `--no-seed-code-masters`）
5. `uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-12-31`
6. **大量ロード時**: ロード完了後に `psql -f schemas/indexes.sql` でインデックスを一括作成すると高速（[schemas/README.md](schemas/README.md)）

**初回フルロード（5 年分以上）**: 5 年を超える期間は **5 年×N 回** の分割実行を推奨する。所要時間の目安・インデックス作成のタイミングは [TROUBLESHOOTING.md](TROUBLESHOOTING.md) の「初回フルロード」を参照。**load-data の所要時間・メモリの計測手順と目安**は [docs/database/60-capacity-operations.md](docs/database/60-capacity-operations.md) §2.5 を参照。**既存DBへのスキーマ変更（マイグレーション）**は [docs/app/operations-guide.md](docs/app/operations-guide.md) の 6.6 を参照。

データ取得には **Windows・32bit Python・JV-Link** が必要。詳細なセットアップ・コマンド一覧は **[docs/app/operations-guide.md](docs/app/operations-guide.md)** を参照。

## 主なコマンド

| コマンド | 説明 |
|----------|------|
| `uv run python -m jvstable.cli init-db` | スキーマ初期化＋code_masters シード（常に完全初期化。シード不要時は `--no-seed-code-masters`） |
| `uv run python -m jvstable.cli seed-code-masters` | code_masters にシード投入（冪等。init-db 後や更新時に単体実行可能） |
| `uv run python -m jvstable.cli load-data --start-date YYYY-MM-DD --end-date YYYY-MM-DD` | 指定期間のデータ取得 |
| `uv run python -m jvstable.cli check-stubs` | 残留ゴースト確認 |

ログは既定で `logs/jvstable.log`。`--log-file` や `LOG_LEVEL` で変更可能。

## ドキュメント

- **[docs/app/operations-guide.md](docs/app/operations-guide.md)** — セットアップ・操作手順・コマンド一覧
- **[docs/app/03-quality-testing.md](docs/app/03-quality-testing.md)** — 品質・テスト戦略。**ミニマムデータセット**（CI・開発用の RA 1 件 + SE 2 件）の定義は §6.1 を参照
- **[docs/postgresql-server.md](docs/postgresql-server.md)** — PostgreSQL の用意（docker-compose / NAS）
- **[docs/database/](docs/database/)** — データベース設計・テーブル定義
- **[TROUBLESHOOTING.md](TROUBLESHOOTING.md)** — トラブル時

## ライセンス

[MIT License](LICENSE)
