# 初回セットアップ

JVStable を初めて使用する際の環境構築手順である。

---

## 1. 前提条件

| 項目 | 要件 |
|------|------|
| **Python** | 3.10 以上（JV-Link でデータ取得する場合は **32bit Python** 必須） |
| **uv** | パッケージ管理・実行（`uv run` でコマンド実行） |
| **PostgreSQL** | 18 推奨（Docker またはローカル） |
| **JV-Link** | データ取得時のみ必要（JRA-VAN Data Lab. SDK に含まれる） |

---

## 2. PostgreSQL の準備

詳細は [../../infrastructure/postgresql-server.md](../../infrastructure/postgresql-server.md) を参照する。

### 2.1 docker-compose で起動（推奨）

```bash
# .env.example をコピーして .env を作成
cp .env.example .env
# .env を編集（DB_PASSWORD 等を必要に応じて変更）

# pgdata, pglogs ディレクトリを作成
mkdir pgdata pglogs

# コンテナ起動
docker-compose up -d
```

### 2.2 環境変数

`.env` に以下を設定する。

| 変数 | 説明 | 例 |
|------|------|-----|
| DB_HOST | ホスト名または IP | `localhost` |
| DB_PORT | ポート番号 | `5432` |
| DB_NAME | データベース名 | `jvstable_db` |
| DB_USER | 接続ユーザ名 | `myuser` |
| DB_PASSWORD | 接続パスワード | `mypassword` |

---

## 3. 依存関係のインストール

```bash
uv sync
```

JV-Link を使用する場合は 32bit Python で venv を作成すること。

---

## 4. スキーマの初期化

```bash
uv run python -m jvstable.cli init-db
```

- `schemas/init.sql` を読み込んで DDL を実行する
- 常に**完全初期化**（既存データは削除される）
- 既定で `schemas/seeds/code_masters.sql` を投入する

**シードを投入しない場合**:

```bash
uv run python -m jvstable.cli init-db --no-seed-code-masters
```

---

## 5. 接続確認

psql や DBeaver 等のクライアントで接続できることを確認する。

```bash
psql -h localhost -p 5432 -U myuser -d jvstable_db
```

接続できない場合は [TROUBLESHOOTING.md](../../../TROUBLESHOOTING.md) を参照する。

---

## 6. 次のステップ

- コマンド一覧: [02-commands.md](02-commands.md)
- 運用シナリオ: [03-scenarios.md](03-scenarios.md)
- 初回フルロード: [03-scenarios.md#初回構築](03-scenarios.md#1-初回構築)
