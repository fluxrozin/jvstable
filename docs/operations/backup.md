# バックアップ・リカバリ

PostgreSQL のバックアップとリカバリの手順を説明する。

---

## 1. バックアップ方針

| 項目                | 方針                                                          |
| ------------------- | ------------------------------------------------------------- |
| **DB バックアップ** | docker-compose の `backups` サービスによる pg_dump の定期実行 |
| **アプリ設定**      | `.env` とスケジュール定義を別途バックアップ                   |

本プロジェクトでは、`docker-compose.yml` の `backups` サービス（[prodrigestivill/postgres-backup-local](https://github.com/prodrigestivill/docker-postgres-backup-local)）を用いて、PostgreSQL コンテナ（`db`）に接続し、スケジュールに従って pg_dump を実行する。ホストの cron やタスクスケジューラは不要である。

---

## 2. backups サービスによるバックアップ

### 2.1 構成

- **イメージ**: `prodrigestivill/postgres-backup-local:18`
- **接続先**: 同一 compose 内の `db` サービス（`POSTGRES_HOST=db`）
- **出力**: ホストの `./pgdumps` にマウント（コンテナ内は `/backups`）
- **形式**: pg_dump のプレーン SQL を gzip 圧縮（`.sql.gz`）
- **対象**: データベース全体

### 2.2 環境変数

| 変数               | 説明                | 既定値    |
| ------------------ | ------------------- | --------- |
| `SCHEDULE`         | cron 式（実行間隔） | `@weekly` |
| `BACKUP_KEEP_DAYS` | 保持日数            | `60`      |
| `BACKUP_SUFFIX`    | ファイル拡張子      | `.sql.gz` |

`.env` で `BACKUP_SCHEDULE` を設定すると compose の `SCHEDULE` に渡される（例: `0 4 * * 2` = 毎週火曜 4:00）。

### 2.3 手動で今すぐバックアップする

スケジュールを待たずにバックアップを実行する場合:

```powershell
docker exec jvstable-backups /backup.sh
```

`./pgdumps` フォルダ内に `.sql.gz` ファイルが生成されていれば成功である。

---

## 3. リストア（復元）

バックアップからデータを復元する手順である。

### 3.1 復元するファイルの確認

`./pgdumps/last/` または `./pgdumps` 直下から、復元したいファイル名を確認する。

例: `jvstable_db-20260203-105926.sql.gz`

### 3.2 既存データのクリーンアップ（推奨）

```powershell
# 1. コンテナを停止・削除
docker compose down

# 2. pgdata を削除して作り直す
Remove-Item -Recurse -Force pgdata
New-Item -ItemType Directory pgdata

# 3. まっさらな状態で DB を起動
docker compose up -d
```

### 3.3 リストアの実行

```powershell
# zcat で解凍し、docker 内の psql に流し込む
zcat ./pgdumps/last/jvstable_db-20260203-105926.sql.gz | docker exec -i jvstable-postgres psql -U myuser -d jvstable_db
```

| オプション | 説明                         |
| ---------- | ---------------------------- |
| `-i`       | 標準入力を受け付けるため必須 |
| `-U`       | `.env` の `DB_USER`          |
| `-d`       | `.env` の `DB_NAME`          |

---

## 4. load-data による再投入（最終手段）

pg_dump によるリストアができない場合に限り、init-db と load-data で DB を再構築する方法がある。

**注意**:

- **所要時間**: 全期間の再取得には数日〜数週間かかる
- **時系列データの喪失**: 再取得は「現在取得可能なデータ」の再投入であり、バックアップ時点の状態には戻らない。**通常の復旧はバックアップのリストアで行うこと**

```powershell
uv run jvstable init-db
uv run jvstable load-data --start-date 1986-01-01 --end-date 1986-01-01 --phase masters --setup
uv run jvstable load-data --start-date 1986-01-01 --end-date 2025-12-31 --setup
```

---

## 5. スケジュールとリテンション

- **実行スケジュール**: `backups` コンテナ内の cron が `SCHEDULE` に従って実行する。`.env.example` では `0 4 * * 2`（毎週火曜 4:00）を例示している
- **リテンション**: `BACKUP_KEEP_DAYS` を超えたバックアップは自動削除される（既定 60 日）

---

## 6. 関連ドキュメント

- 運用シナリオ: [scenarios.md](scenarios.md)
- Docker 構成: [docker.md](docker.md)
- 容量計画: [../database/capacity.md](../database/capacity.md)
