# Docker 構成

JVStable の Docker サービス構成を説明する。正本は `docker-compose.yml` である。

---

## 1. サービス一覧

| サービス      | イメージ                                     | コンテナ名              | 用途                                         |
| ------------- | -------------------------------------------- | ----------------------- | -------------------------------------------- |
| `db`          | `jvstable-postgres:18.2`（カスタムビルド）   | `jvstable-postgres`     | PostgreSQL 18 データベース                   |
| `backups`     | `prodrigestivill/postgres-backup-local:18`   | `jvstable-backups`      | pg_dump による定期バックアップ               |
| `pgadmin`     | `dpage/pgadmin4:latest`                      | `jvstable-pgadmin`      | pgAdmin 管理 UI                              |
| `ml-pipeline` | カスタムビルド（`Dockerfile.ml-pipeline`）   | `jvstable-ml-pipeline`  | ML パイプライン（コメント抽出・構造化・埋込）|
| `scraper`     | カスタムビルド（`Dockerfile.scraper`）       | `jvstable-scraper`      | NordVPN 経由のスクレイピング                 |

---

## 2. db サービス

### 2.1 構成

`Dockerfile.postgres` によるカスタムイメージで、以下の拡張が含まれる。

| 拡張                 | 用途                        |
| -------------------- | --------------------------- |
| `pg_partman`         | パーティション自動管理      |
| `pg_cron`            | DB 内ジョブスケジューラ     |
| `pgvector`           | ベクトル類似度検索（ML 用） |
| `pg_stat_statements` | クエリ統計                  |
| `pg_trgm`            | トライグラム類似検索        |

### 2.2 環境変数

| 変数（compose 内）  | 値                           | .env 変数     |
| ------------------- | ---------------------------- | ------------- |
| `POSTGRES_USER`     | `${DB_USER:-myuser}`         | `DB_USER`     |
| `POSTGRES_PASSWORD` | `${DB_PASSWORD:-mypassword}` | `DB_PASSWORD` |
| `POSTGRES_DB`       | `${DB_NAME:-jvstable_db}`    | `DB_NAME`     |

### 2.3 ポートマッピング

```
${DB_PORT:-5432}:5432
```

ホストの 5432 が使えない場合は `.env` で `DB_PORT=15132` 等に変更する。

### 2.4 ボリューム

| ホスト     | コンテナ内                 | 用途                 |
| ---------- | -------------------------- | -------------------- |
| `./pgdata` | `/var/lib/postgresql/data` | データベースファイル |
| `./pglogs` | `/var/log/postgresql`      | PostgreSQL ログ      |

**注意**: 初回起動前に `pgdata` と `pglogs` ディレクトリを作成しておく必要がある。

```powershell
New-Item -ItemType Directory -Force pgdata, pglogs
```

### 2.5 PostgreSQL 設定

`docker-compose.yml` の `command` で以下のパラメータが設定されている。

| パラメータ                  | 値                           | 説明                         |
| --------------------------- | ---------------------------- | ---------------------------- |
| `client_encoding`           | `UTF8`                       | クライアントエンコーディング |
| `shared_buffers`            | `512MB`                      | 共有バッファ                 |
| `work_mem`                  | `32MB`                       | ワークメモリ                 |
| `max_locks_per_transaction` | `2048`                       | パーティション操作用         |
| `shared_preload_libraries`  | `pg_stat_statements,pg_cron` | 事前ロードするライブラリ     |
| `cron.database_name`        | `${DB_NAME:-jvstable_db}`    | pg_cron の対象 DB            |
| `logging_collector`         | `on`                         | ログ収集有効                 |

### 2.6 リソース制限

| 項目       | 値   |
| ---------- | ---- |
| `shm_size` | 512m |
| メモリ制限 | 4g   |

---

## 3. backups サービス

`prodrigestivill/postgres-backup-local:18` を使用し、`db` サービスに接続して pg_dump を定期実行する。

### 3.1 環境変数

| 変数                | 値                            | 説明                   |
| ------------------- | ----------------------------- | ---------------------- |
| `POSTGRES_HOST`     | `db`                          | compose 内のサービス名 |
| `POSTGRES_DB`       | `${DB_NAME:-jvstable_db}`     | バックアップ対象 DB    |
| `POSTGRES_USER`     | `${DB_USER:-myuser}`          | 接続ユーザ             |
| `POSTGRES_PASSWORD` | `${DB_PASSWORD:-mypassword}`  | 接続パスワード         |
| `SCHEDULE`          | `${BACKUP_SCHEDULE:-@weekly}` | バックアップ cron 式   |
| `BACKUP_KEEP_DAYS`  | `${BACKUP_KEEP_DAYS:-60}`     | 保持日数               |
| `BACKUP_SUFFIX`     | `.sql.gz`                     | 出力ファイル拡張子     |

### 3.2 ボリューム

```
./pgdumps:/backups
```

### 3.3 手動バックアップ

```powershell
docker exec jvstable-backups /backup.sh
```

詳細は [backup.md](backup.md) を参照する。

---

## 4. pgadmin サービス

### 4.1 環境変数

| 変数（compose 内）         | .env 変数          | 既定値            |
| -------------------------- | ------------------ | ----------------- |
| `PGADMIN_DEFAULT_EMAIL`    | `PGADMIN_EMAIL`    | `admin@localhost` |
| `PGADMIN_DEFAULT_PASSWORD` | `PGADMIN_PASSWORD` | `admin`           |

### 4.2 ポートマッピング

```
${PGADMIN_PORT:-5050}:80
```

ブラウザで `http://localhost:5050` にアクセスして使用する。

### 4.3 ボリューム

```
pgadmin_data:/var/lib/pgadmin  # Docker named volume
```

---

## 5. ml-pipeline サービス

コメントの抽出・LLM 構造化・ベクトル化を実行するコンテナである。`db` サービスに依存する。

### 5.1 構成

- **ビルド**: `Dockerfile.ml-pipeline`
- **再起動**: `no`（手動実行または NAS タスクスケジューラで起動）

### 5.2 実行

```powershell
# コメント抽出
docker compose run --rm ml-pipeline extract-comments

# LLM 構造化
docker compose run --rm ml-pipeline analyze-comments

# ベクトル化
docker compose run --rm ml-pipeline embed-comments
```

詳細は [commands.md](commands.md) の各コマンド説明を参照する。

---

## 6. scraper サービス

NordVPN 経由でスクレイピングを行う Docker コンテナである。

### 5.1 構成

- **ビルド**: `Dockerfile.scraper`
- **VPN**: `NET_ADMIN`, `NET_RAW`, `SYS_MODULE` capabilities + `/dev/net/tun` デバイス
- **IPv6**: `net.ipv6.conf.all.disable_ipv6=0`
- **再起動**: `no`（手動実行または NAS タスクスケジューラで起動）

### 5.2 環境変数

`.env` ファイルを `env_file` で読み込んだうえ、以下を上書きする。

| 変数                        | 値              | 説明                         |
| --------------------------- | --------------- | ---------------------------- |
| `DB_HOST`                   | `db`            | compose 内部ネットワーク向け |
| `DB_PORT`                   | `5432`          | コンテナ間通信ポート         |
| `BROWSER_STORAGE_STATE_DIR` | `/app/sessions` | コンテナ内のパス             |

### 5.3 ボリューム

| ホスト       | コンテナ内         | 用途                 |
| ------------ | ------------------ | -------------------- |
| `./logs`     | `/app/logs`        | ログ出力             |
| `./sessions` | `/app/sessions`    | ブラウザセッション   |
| `./scrapes`  | `/app/data/scrape` | スクレイピングデータ |

### 5.4 実行

```powershell
# スクレイピング実行（デフォルト: ±3日、強制上書き）
docker-compose run --rm scraper

# シェルに入る（デバッグ用）
docker-compose run --rm scraper bash
```

---

## 7. docker-compose.override.yml（開発用）

`docker-compose.override.yml` は開発時に自動マージされ、以下を追加する。

| 設定                        | 説明                                           |
| --------------------------- | ---------------------------------------------- |
| `./src:/app/src:ro`         | ソースコードをマウント（コンテナ再ビルド不要） |
| `./scripts:/app/scripts:ro` | スクリプトをマウント                           |
| `SCRAPE_SKIP_VPN`           | VPN をスキップ（ローカルデバッグ用）           |
| `BROWSER_HEADLESS`          | ブラウザ表示設定（デバッグ用）                 |
| `LOG_LEVEL`                 | ログレベル（開発時は DEBUG）                   |
| `stdin_open` / `tty`        | インタラクティブモード用                       |

---

## 8. 起動コマンド

```powershell
# 全サービス起動
docker-compose up -d

# DB のみ起動
docker-compose up -d db

# DB + pgAdmin + バックアップ
docker-compose up -d db pgadmin backups

# ログ確認
docker-compose logs -f db

# 停止
docker-compose down
```

---

## 9. NAS 上で運用する場合

Synology NAS 等で PostgreSQL を動かし、Windows の JVStable からネットワーク経由で接続する構成。

1. NAS に `docker-compose.yml` と `.env` を配置する
2. Windows 側の `.env` で `DB_HOST=<NAS の IP>` を設定し、DB_PORT / DB_NAME / DB_USER / DB_PASSWORD を NAS のコンテナと一致させる
3. NAS 上でコンテナを起動する

```powershell
docker-compose up -d
```

---

## 10. 接続確認

```powershell
# psql で接続
psql -h localhost -p 5432 -U myuser -d jvstable_db

# compose の設定を確認
docker-compose config
```

---

## 11. 関連ドキュメント

- 初回セットアップ: [setup.md](setup.md)
- バックアップ・リカバリ: [backup.md](backup.md)
- 容量計画: [../database/capacity.md](../database/capacity.md)
