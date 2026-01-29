# PostgreSQL サーバーの用意

JVStable が接続する PostgreSQL サーバーを用意する手順である。docker-compose または NAS 上で運用する。

## 前提

- 接続情報（ホスト・ポート・DB名・ユーザ・パスワード）は `.env` で管理する（[環境変数の設定](#環境変数の設定) 参照）。
- クライアント（Python スクリプト・psql・DBeaver 等）は同じ `.env` の値で接続する。

## 1. docker-compose で起動（推奨）

プロジェクトルートの `docker-compose.yml` を使う。`.env` の値がそのままコンテナの接続情報になる。

### 1.1 環境変数の設定

`.env.example` をコピーして `.env` を作成し、接続情報を設定する：

```bash
cp .env.example .env
```

`.env` の例：

```env
DB_HOST=localhost          # ローカルなら localhost、NAS なら NAS の IP またはホスト名
DB_PORT=5432              # ホスト側のポート（競合時は 15132 等に変更）
DB_NAME=jvstable_db
DB_USER=myuser
DB_PASSWORD=mypassword
```

- **新規にコンテナを作成する場合**: `DB_NAME` / `DB_USER` / `DB_PASSWORD` は任意でよい。
- **既存のコンテナを使う場合**: 既存の設定と一致させる。
- **ポート**: ホストの 5432 が使えない場合は `.env` で `DB_PORT=15132` などに変更する。`docker-compose.yml` のポートマッピングは `${DB_PORT:-5432}:5432` のため、`.env` の `DB_PORT` が使われる。

**仕組み**: docker-compose は `docker-compose.yml` と同じディレクトリの `.env` を自動で読み込み、変数補間（`${DB_USER}` 等）に使う。Python スクリプトも同じ `.env` を読み、同じ接続情報で DB に接続する。

### 1.2 コンテナの起動

```bash
# プロジェクトルートで
docker-compose up -d
```

### 1.3 データの永続化（pgdata）

`docker-compose.yml` ではホストの `./pgdata` をコンテナの `/var/lib/postgresql/data` にマウントしている：

- **データベースファイル**: テーブル・インデックス・WAL 等は `./pgdata` に保存される。
- **コンテナ削除後**: `./pgdata` を残しておけば、再び `docker-compose up -d` すれば同じデータに接続できる。
- **注意**: `./pgdata` を削除するとデータは失われる。バックアップが必要な場合は `pgdata` ディレクトリをコピーする。
- `.gitignore` に `pgdata/` が含まれており、Git にはコミットされない。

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

### 2.3 .env を使わない場合

NAS 上で環境変数を直接指定して起動する例：

```bash
export DB_USER=myuser
export DB_PASSWORD=mypassword
export DB_NAME=jvstable_db
export DB_PORT=5432
docker-compose up -d
```

## 3. 接続確認

クライアント（`psql` や DBeaver 等）で、`.env` の `DB_HOST` / `DB_PORT` / `DB_NAME` / `DB_USER` / `DB_PASSWORD` を使って接続できることを確認する。接続できない場合は [TROUBLESHOOTING.md](../TROUBLESHOOTING.md) の DB 接続まわりを参照する。
