# バックアップ・リカバリ

PostgreSQL のバックアップとリカバリの手順を説明する。

---

## 1. バックアップ方針

| 項目 | 方針 |
|------|------|
| **DB バックアップ** | docker-compose の `backups` サービスによる pg_dump の定期実行 |
| **アプリ設定** | `.env` とスケジュール定義を別途バックアップ |

本プロジェクトでは、**docker-compose.yml の `backups` サービス**（[prodrigestivill/postgres-backup-local](https://github.com/prodrigestivill/docker-postgres-backup-local)）を用いて、Postgres コンテナ（`db`）に接続し、スケジュールに従って pg_dump を実行する。ホストの cron やタスクスケジューラは不要である。

---

## 2. backups サービスによるバックアップ

### 2.1 構成

- **イメージ**: `prodrigestivill/postgres-backup-local:18`
- **接続先**: 同一 compose 内の `db` サービス（`POSTGRES_HOST=db`）
- **出力**: ホストの `./pgdumps` にマウント（コンテナ内は `/backups`）
- **形式**: pg_dump のプレーン SQL を gzip 圧縮（`.sql.gz`）
- **対象**: データベース全体（テーブル・ビュー・マテリアライズドビュー・関数・トリガ・インデックス・制約・シーケンス・計算式など一括）

### 2.2 環境変数（docker-compose / .env）

| 変数 | 説明 | 既定値（compose） | .env.example |
|------|------|-------------------|--------------|
| `POSTGRES_HOST` | DB ホスト | - | 利用せず（compose で db） |
| `POSTGRES_DB` | データベース名 | `${DB_NAME:-jvstable_db}` | - |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` | 接続認証 | `${DB_USER}` / `${DB_PASSWORD}` | - |
| `SCHEDULE` | cron 式（実行間隔） | `@weekly` | `0 4 * * 2`（火曜 4:00） |
| `BACKUP_KEEP_DAYS` | 保持日数（過ぎたバックアップを削除） | `60` | `60` |
| `BACKUP_SUFFIX` | ファイル拡張子 | `.sql.gz` | 未指定時 .sql.gz |

`.env` で `BACKUP_SCHEDULE` を設定すると compose の `SCHEDULE` に渡せる（例: 週次なら `0 4 * * 2`）。

### 2.3 手動で今すぐバックアップする

スケジュールを待たずに、今すぐバックアップが正しく動くか確認したい場合は、**バックアップを実行するサーバ（Docker が動いているホスト）にリモートログインしたターミナル**で以下を実行する。

```bash
docker exec jvstable-backups /backup.sh
```

実行後、**`./pgdumps` フォルダ内に `.sql.gz` ファイルが生成されていれば成功**である。

---

## 3. リストア（復元）

万が一の際にバックアップからデータを復元する手順である。基本的には、pg_dump で作成された `.sql.gz` ファイルを解凍し、psql でデータベースに流し込む流れになる。

### 3.1 復元するファイルの確認

サーバ側の **`./pgdumps/last/`** フォルダ（バックアップイメージが最新を指すシンボリックリンクを置く場合）や **`./pgdumps`** 直下から、復元したいファイル名を確認する。

例: `jvstable_db-20260203-105926.sql.gz`

### 3.2 既存データのクリーンアップ（推奨）

データの競合を避けるため、一度データベースの中身を空にするか、既存のコンテナを停止してボリュームをリセットするのが安全である。

1. **実行中のコンテナを停止・削除する**

   ```bash
   docker compose down
   ```

2. **pgdata ディレクトリを削除し、作り直す**  
   サーバ側にあるデータ実体を削除する。

   ```bash
   sudo rm -rf ./pgdata
   mkdir pgdata
   ```

3. **まっさらな状態で DB を起動する**

   ```bash
   docker compose up -d
   ```

この時点で、`.env` の **`DB_NAME`** で指定した名前（例: `jvstable_db`）の**空のデータベース**が作成される。

### 3.3 リストアの実行

バックアップファイルは `.gz` で圧縮されているため、解凍しながら `db` コンテナ内の psql へ流し込む。**サーバ側のターミナル**で、`pgdumps` がある階層（プロジェクトルート）から以下を実行する。

```bash
# zcat で解凍し、パイプで docker 内の psql に渡す
zcat ./pgdumps/last/対象のファイル名.sql.gz | docker exec -i jvstable-postgres psql -U myuser -d jvstable_db
```

| オプション・引数 | 説明 |
|------------------|------|
| `-i` | インタラクティブモード（標準入力を受け付けるため必須） |
| `-U` | `.env` で設定した **DB_USER**（例: `myuser`） |
| `-d` | `.env` で設定した **DB_NAME**（例: `jvstable_db`） |

実際のファイル名に置き換える例:

```bash
zcat ./pgdumps/last/jvstable_db-20260203-105926.sql.gz | docker exec -i jvstable-postgres psql -U myuser -d jvstable_db
```

リストアが完了すると、バックアップ時点のデータでデータベースが復元されている。

---

## 4. load-data による再投入（最終手段）

pg_dump によるリストアができない場合に限り、init-db と load-data で DB を再構築する方法がある。

**注意**:

- **所要時間**: 全期間の再取得には数日〜数週間かかり、運用負荷が大きい。
- **時系列データの喪失**: 再取得は「現在取得可能なデータ」の再投入であり、バックアップ時点の状態には戻らない。取得元に残っていないデータや、過去にだけ存在した時点のスナップショットは復元されない。**通常の復旧はバックアップのリストアで行うこと。**

```bash
# スキーマを初期化
uv run python -m jvstable.cli init-db

# マスタを取得
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 1986-01-01 --phase masters --setup

# レース・オッズ・マイニングを取得
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 2025-12-31 --setup
```

---

## 5. スケジュールとリテンション

- **実行スケジュール**: `backups` コンテナ内の cron が `SCHEDULE`（または `.env` の `BACKUP_SCHEDULE`）に従って実行する。既定は `@weekly`。`.env.example` では `0 4 * * 2`（毎週火曜 4:00）を例示している。
- **リテンション**: `BACKUP_KEEP_DAYS` を超えたバックアップは自動削除される。既定・例ともに 60 日。

ホスト（Windows 等）のタスクスケジューラで pg_dump を回す運用も可能だが、本構成では **backups コンテナのスケジュール実行を標準**とする。

---

## 6. 関連ドキュメント

- 運用シナリオ: [03-scenarios.md](03-scenarios.md)
- DevOps: [06-devops.md](06-devops.md)
- 容量計画: [../../database/60-capacity-operations.md](../../database/60-capacity-operations.md)
- docker-compose: [../../docker-compose.yml](../../docker-compose.yml)
