# PostgreSQL サーバーの用意

JVStable が接続する PostgreSQL サーバーを用意する手順である。docker-compose または NAS 上で運用する。

## 前提

- 接続情報（ホスト・ポート・DB名・ユーザ・パスワード）は `.env` で管理する（[環境変数の設定](#環境変数の設定) 参照）。
- クライアント（Python スクリプト・psql・DBeaver 等）は同じ `.env` の値で接続する。

## 1. docker-compose で起動（推奨）

プロジェクトルートの `docker-compose.yml` を使う。`.env` の値がそのままコンテナの接続情報になる。

### 1.1 環境変数の設定

プロジェクトルートの **`.env.example`** を参考に、`.env` を作成して接続情報を設定する。`.env.example` には PostgreSQL 用と pgAdmin 用の変数が定義されている。

```bash
cp .env.example .env
# .env を編集（DB_PASSWORD 等を必要に応じて変更）
```

**PostgreSQL 用（必須）**

| 変数 | 説明 | 例 |
|------|------|-----|
| DB_HOST | ホスト名または IP。ローカルなら `localhost`、NAS なら NAS の IP またはホスト名 | `localhost` |
| DB_PORT | ホスト側のポート。競合時は 15132 等に変更 | `5432` |
| DB_NAME | データベース名 | `jvstable_db` |
| DB_USER | 接続ユーザ名 | `myuser` |
| DB_PASSWORD | 接続パスワード | `mypassword` |

**pgAdmin 用（任意）**

pgAdmin を使う場合のみ参照する。使わない場合はそのままでよい。docker-compose はこれらをコンテナの環境変数に渡す。

| 変数 | 説明 | 例 |
|------|------|-----|
| PGADMIN_PORT | pgAdmin のホスト側ポート | `5050` |
| PGADMIN_EMAIL | pgAdmin ログイン用メールアドレス | `admin@localhost` |
| PGADMIN_PASSWORD | pgAdmin ログイン用パスワード | `admin` |

- **新規にコンテナを作成する場合**: `DB_NAME` / `DB_USER` / `DB_PASSWORD` は任意でよい。`.env.example` の既定値のままでもよい。
- **既存のコンテナを使う場合**: 既存の設定と一致させる。
- **ポート**: ホストの 5432 が使えない場合は `.env` で `DB_PORT=15132` などに変更する。`docker-compose.yml` のポートマッピングは `${DB_PORT:-5432}:5432` のため、`.env` の `DB_PORT` が使われる。

**仕組み**: docker-compose は `docker-compose.yml` と同じディレクトリの `.env` を自動で読み込み、変数補間（`${DB_USER}` 等）に使う。Python スクリプト（init-db・load-data 等）も同じ `.env` を読み、同じ接続情報で DB に接続する。

### 1.2 コンテナの起動

```bash
# プロジェクトルートで
docker-compose up -d
```

### 1.3 データの永続化とログ（pgdata・pglogs）

`docker-compose.yml` ではホストの `./pgdata` と `./pglogs` をコンテナにマウントしている。

| ホスト | コンテナ内 | 用途 |
|--------|-------------|------|
| `./pgdata` | `/var/lib/postgresql/data` | データベースファイル（テーブル・インデックス・WAL 等） |
| `./pglogs` | `/var/log/postgresql` | PostgreSQL のログファイル |

- **フォルダの事前作成**: **必要**である。初回の `docker-compose up -d` の前に、プロジェクトルートで `./pgdata` と `./pglogs` を作成しておく。作成しないとコンテナ起動に失敗する場合がある。
- **コンテナ削除後**: `./pgdata` を残しておけば、再び `docker-compose up -d` すれば同じデータに接続できる。`./pglogs` はログの履歴として残る。
- **注意**: `./pgdata` を削除するとデータは失われる。バックアップが必要な場合は `pgdata` ディレクトリをコピーする。
- `.gitignore` に `pgdata/` と `pglogs/` が含まれており、Git にはコミットされない。

### 1.4 環境変数・設定の確認（オプション）

```bash
# 補間後の設定を表示
docker-compose config

# ポートのみ確認
docker-compose config | grep -A 3 ports
```

## 2. NAS 上で docker-compose を動かす場合

Synology NAS 等で PostgreSQL を動かし、Windows の JVStable からネットワーク経由で接続する構成。

### 2.1 前提

- NAS 上にこのリポジトリ（または `docker-compose.yml` と `.env`）を配置する。
- **`.env` は NAS 上の `docker-compose.yml` と同じディレクトリに置く。** docker-compose はその `.env` を自動で読み込む。

### 2.2 手順

1. NAS に `docker-compose.yml` と `.env` を用意する（Git でクローンするか、手動でコピー）。
2. `.env` で `DB_HOST` は NAS に接続するときのみ不要（コンテナ内用）。クライアント（Windows）の `.env` では `DB_HOST=NASのIPまたはホスト名`、`DB_PORT` / `DB_NAME` / `DB_USER` / `DB_PASSWORD` を NAS のコンテナと一致させる。
3. NAS 上でコンテナを起動する：

   ```bash
   cd /path/to/jvstable
   ls -la .env   # 存在確認
   docker-compose up -d
   ```

または Synology DSM の Docker アプリから `docker-compose.yml` をインポートして起動する（この場合も同じディレクトリに `.env` が必要）。

## 3. 接続確認

クライアント（`psql` や DBeaver 等）で、`.env` の `DB_HOST` / `DB_PORT` / `DB_NAME` / `DB_USER` / `DB_PASSWORD` を使って接続できることを確認する。接続できない場合は [TROUBLESHOOTING.md](../../../TROUBLESHOOTING.md) の DB 接続まわりを参照する。
