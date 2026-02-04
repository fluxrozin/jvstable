# バックアップ高度化

より高度なバックアップ戦略（PITR、WAL アーカイブ、リテンション、自動化）の設計を定義する。

**現状の実装**: リポジトリルートの [`docker-compose.yml`](../../../docker-compose.yml) の `backups` サービス。

---

## 1. 現状

現在のバックアップ実装は **`docker-compose.yml`** の `backups` サービスで行っている。

- **イメージ**: `prodrigestivill/postgres-backup-local:18`
- **方式**: pg_dump による SQL ダンプを gzip 圧縮（`BACKUP_SUFFIX=.sql.gz`）
- **出力先**: `./pgdumps`（コンテナ内 `/backups` にマウント）
- **スケジュール**: 環境変数 `BACKUP_SCHEDULE`（既定: `@weekly`）
- **保持期間**: 環境変数 `BACKUP_KEEP_DAYS`（既定: 60 日）
- **接続先**: 同一 compose 内の `db` サービス（POSTGRES_HOST=db）

手動運用や `./pgdata` のコピー、および詳細な手順は [../operations/05-backup-recovery.md](../operations/05-backup-recovery.md) を参照する。

---

## 2. 高度化の候補

### 2.1 PITR（Point-in-Time Recovery）

任意の時点にリカバリできる機能。

| 項目 | 内容 |
|------|------|
| 方式 | ベースバックアップ + WAL アーカイブ |
| メリット | データ損失を最小化（秒単位でのリカバリ） |
| 要件 | WAL アーカイブの設定、ストレージ確保 |

### 2.2 WAL アーカイブ

```
# postgresql.conf
archive_mode = on
archive_command = 'cp %p /path/to/wal_archive/%f'
```

### 2.3 pg_basebackup

```bash
pg_basebackup -h localhost -p 5432 -U myuser -D /path/to/backup -Ft -z -Xs
```

---

## 3. リテンションポリシー

| 種別 | 保持期間 | 方式 |
|------|---------|------|
| 日次 | 7 日 | pg_dump |
| 週次 | 4 週 | pg_dump（日曜分を保持） |
| 月次 | 12 ヶ月 | pg_dump（月初分を保持） |
| WAL | 7 日 | WAL アーカイブ |

---

## 4. 自動化

### 4.1 バックアップスクリプト

```bash
#!/bin/bash
set -e

BACKUP_DIR=/path/to/backups
DATE=$(date +%Y%m%d)
RETENTION_DAYS=7

# バックアップ実行
pg_dump -h localhost -p 5432 -U myuser -d jvstable_db -Fc -f $BACKUP_DIR/jvstable_$DATE.dump

# 古いバックアップを削除
find $BACKUP_DIR -name "jvstable_*.dump" -mtime +$RETENTION_DAYS -delete

# WAL のクリーンアップ（オプション）
pg_archivecleanup /path/to/wal_archive $(pg_controldata | grep "Latest checkpoint's REDO WAL file" | awk '{print $NF}')
```

### 4.2 スケジュール

| タスク | スケジュール |
|--------|-------------|
| 日次バックアップ | 毎日 AM 3:00 |
| WAL クリーンアップ | 毎日 AM 4:00 |
| 週次バックアップ（保持） | 毎週日曜 AM 3:00 |

---

## 5. リモートバックアップ

### 5.1 候補

- NAS へのコピー
- クラウドストレージ（S3、GCS）
- リモートサーバーへの rsync

### 5.2 暗号化

```bash
pg_dump ... | gpg --encrypt --recipient backup@example.com > backup.dump.gpg
```

---

## 6. 関連ドキュメント

- バックアップ・リカバリ: [../operations/05-backup-recovery.md](../operations/05-backup-recovery.md)
- 容量計画: [../../database/60-capacity-operations.md](../../database/60-capacity-operations.md)
