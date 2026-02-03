# 容量計画と運用

システムの非機能要件、容量計画、パーティショニング戦略、実装優先順位、リスク管理、運用手順を定義する。Synology NAS上のDocker環境での運用を前提とする。

---

## 目次

1. [非機能要件](#1-非機能要件)
2. [容量計画](#2-容量計画)（2.5 [load-data のパフォーマンス計測（手動）](#25-load-data-のパフォーマンス計測手動)）
3. [パーティショニング戦略](#3-パーティショニング戦略)
4. [実装の優先順位](#4-実装の優先順位)
5. [リスク管理](#5-リスク管理)
6. [セキュリティとアクセス制御](#6-セキュリティとアクセス制御)
7. [監視とメトリクス](#7-監視とメトリクス)
8. [運用手順詳細](#8-運用手順詳細)
9. [スキーマ変更のマイグレーション手順](#9-スキーマ変更のマイグレーション手順)

---

## 1. 非機能要件

| 項目 | 設定値 / 方針 | 理由・対策 |
|---|---|---|
| **対象DB** | **PostgreSQL 18** (Docker) | Synology Container Managerで運用。最新機能を活用しつつ、Dockerによるポータビリティを確保する |
| **想定同時接続数** | **最大 100** | アプリの並列接続を考慮しても、PostgreSQLデフォルトの100で十分 |
| **レスポンス目標** | 出馬表取得: **1.0秒以内**、更新処理: **0.5秒以内** | レース10分前の利用時、バックグラウンドで「オッズ更新（書き込み）」が走っていても、予想画面の「出馬表（読み込み）」がブロックされないことが重要 |
| **ハードウェア資源** | メモリ: **1GB～2GB** 割り当て | NASは他のタスクも動くため、Dockerコンテナへのメモリ割り当て制限を設定 |
| **バックアップ方針** | **日次ダンプ (pg_dump)** + **WALアーカイブ** | 日次ダンプで運用。障害発生直前までの復旧（PITR）を可能にするため、WALアーカイブ機能を有効化 |
| **リカバリ要件** | RTO: **1時間以内**、RPO: **直前（数分以内）** | バックアップにWALアーカイブを適用することで、障害発生直前まで復旧可能 |
| **データ永続化** | **Bind Mount** | Dockerコンテナが消えてもデータが残るよう、NASのフォルダをマウントする |
| **オッズ更新頻度** | **最短5分間隔** | I/O負荷とWAL肥大化防止のため、リアルタイム更新は行わない |

---

## 2. 容量計画

### 2.1 前提条件とパラメータ

| 項目 | 値 | 備考 |
|---|---|---|
| 年間レース数 | **3,500** | JRA年間開催実績に基づく |
| 平均出走頭数 | **14** | |
| 年間出走延べ頭数 | **49,000** | 3,500レース × 14頭 |
| 年間生産頭数 | **8,000** | 新規登録馬数 |
| 運用期間 | **10年** | |

### 2.2 総容量見積もり

**純粋データ合計 (10年)**:

| カテゴリ | 10年データ量(GB) | 割合 |
|---|---:|---:|
| コアテーブル | 0.39 | 7.8% |
| マスタテーブル | 0.06 | 1.2% |
| オッズ・払戻金 | 5.43 | 108.6% |
| 補助テーブル | 0.78 | 15.6% |
| マテリアライズドビュー | 0.04 | 0.8% |
| **合計** | **約 6.7 GB** | **100%** |

**インデックス・管理オーバーヘッド込み (x2.5)**: **約 16.8 GB**

**注**: オッズ・払戻金テーブルが全体の約80%を占める。特に`odds_win_history`が最大の容量を消費する。

### 2.3 分析

1. **全体規模**: 10年運用時の純粋データ合計約6.7 GB。Synology NASのストレージ容量に対しては極めて軽微
2. **ボトルネック候補**: `odds_win_history`が全体の約80%を占める
3. **容量増加の見通し**: 年間データ量約0.67 GB/年。容量圧迫の懸念はほぼない

---

## 2.4 データロードのパフォーマンス（DBボトルネック対策）

データロード時のDB書き込みを効率化するため、以下の方針をとる。

### 現状のコミット・バッチ方針

| データ種別 | バッチUPSERT | コミット単位 | 備考 |
|---|---|---|---|
| **マスタ** (BR/BN/KS/CH/UM) | 200件ごと | **1000件ごと** | `_MASTER_BATCH_UPSERT_SIZE=200`, `_MASTER_BATCH_COMMIT_SIZE=1000` |
| オッズ (O1〜O4/HR/H1) | 1000件ごと | バッチと同時 | `BATCH_SIZE=1000` |
| **HC/WC（調教）** | 200件ごと | **1000件ごと** | 改善済み |
| **CS（コース）** | 200件ごと（改善後） | **1000件ごと**（改善後） | 改善済み（RACEストリーム・補助ストリーム COMM の両方） |
| RA/SE（レース・出走馬） | 1レース単位 | 1レース1コミット | 設計方針「1レース1トランザクション」のため変更しない |

### 改善案（実施済み・検討）

1. **HC/WC（training_records）のバッチ化**  
   1件ごとの `engine.begin()` をやめ、マスタと同様に「200件バッファでバッチUPSERT ＋ 1000件ごとにコミット」に変更する。RACEストリーム内のHC/WCと、補助ストリーム（SLOP/WOOD）の両方に適用する。
2. **CS（courses）のバッチ化**  
   実施済み。RACEストリーム内のCSと補助ストリーム（COMM）の両方で、200件バッファ＋1000件ごとコミットに変更した。
3. **RA/SE**  
   整合性のため「1レース1トランザクション」を維持し、コミット回数は減らさない。

---

## 2.5 load-data のパフォーマンス計測（手動）

**参照**: [05-considerations.md](../app/05-considerations.md) C13。CI にはパフォーマンス閾値を設けず、必要に応じて **手動** で 1 年分（または 1 ヶ月分）の load-data の所要時間・メモリ使用量を計測する。

### 計測手順

1. **対象期間を決める**  
   例: 1 年（`--start-date YYYY-01-01 --end-date YYYY-12-31`）または 1 ヶ月。phase 別に計測する場合は `--phase masters` / `--phase races` / `--phase odds` を個別に実行する。

2. **事前準備**  
   - `init-db` 済みであること。計測対象が races / odds の場合は、必要に応じてマスタ（`--phase masters`）を先に 1 回実行しておく。
   - 計測中は他負荷を抑え、同一条件で複数回計測する場合は DB を初期化してから再実行する。

3. **所要時間の計測**  
   - **推奨**: load-data 実行後、ログに出力される **METRICS**（`run_summary` の `elapsed_sec`）で計測する。`--log-file` でログを保存し、`grep "METRICS " logs/jvstable.log` で該当行を抽出する。
   - **代替**: OS のコマンドでラップする。Windows の例: `Measure-Command { uv run python -m jvstable.cli load-data --start-date 2024-01-01 --end-date 2024-12-31 }`。Linux/macOS の例: `time uv run python -m jvstable.cli load-data ...`。

4. **メモリ使用量の計測**  
   - **Windows**: タスクマネージャーで「python」プロセスのメモリを確認する。または PowerShell: `Get-Process -Name python | Select-Object WorkingSet64`（実行中に複数回取得して最大値を記録）。
   - **Linux**: `top` で PID を特定し、RES や `ps -o rss= -p <pid>` で RSS を記録。または `/proc/<pid>/status` の VmRSS を参照。
   - 計測は「処理のピーク時」と「run 終了直前」の両方を記録するとよい。

5. **結果の記録**  
   実測値が得られた場合は、本項の「目安」に追記するか、[TROUBLESHOOTING.md](../../TROUBLESHOOTING.md) の「初回フルロード」・[README.md](../../README.md) に目安として記載する。

### 所要時間・メモリの目安

**所要時間**（環境により変動するためあくまで目安）:

| 対象 | 目安 | 備考 |
|------|------|------|
| **1 年分フルロード**（races → odds 一連） | **数時間〜十数時間** | 1 年あたりの目安。5 年分は 5 年×N 回の分割実行を推奨。 |
| **phase=races**（1 年分） | 環境による | M3-1 により 1 レースあたりの DB 往復は十数回程度に削減済み。 |
| **phase=odds**（1 年分） | **おおむね 3〜4 時間** | 環境により変動。O3（ワイド等）・O2（馬連等）・O1（単複枠＋履歴）の順に重い。 |
| **phase=masters**（初回 --setup） | 環境による | DIFF/DIFN の取得量と JV-Link 応答に依存。 |

**メモリ**: プロセス常駐メモリは環境により異なる。数百 MB〜1 GB 程度を想定し、実測値が得られたら本項に追記する。

**環境差の注記**: 所要時間・メモリは **CPU・メモリ・ディスク I/O・PostgreSQL の応答・JV-Link の応答** により大きく変動する。同一マシンでも DB がリモートかローカルか、インデックスをロード前につけるかロード後にまとめてつけるか（[schemas/README.md](../schemas/README.md) 参照）でも差が出る。目安は「計画時の参考」とし、実運用では実測を優先する。

---

## 3. パーティショニング戦略

### 3.1 推奨構成

| テーブル | パーティション単位 | 理由 |
|---|---|---|
| `races` | 年 (Yearly) | 検索の基本単位が「年」であるため |
| `race_entries` | 年 (Yearly) | `races` と合わせることでJOIN効率を維持 |
| `odds_win_history` | **年 (Yearly)** | レコード数が多いため必須 |
| `training_records` | 年 (Yearly) | 時系列分析用 |

**パーティション数上限のガイドライン**:

- **推奨上限**: 50パーティション以下
- **理由**: パーティション数が増加すると、プランニングオーバーヘッドが増大する
- **対策**: `enable_partition_pruning = on`を設定（PostgreSQL 18ではデフォルト）

### 3.2 自動化運用 (pg_partman)

```sql
-- racesテーブル
SELECT partman.create_parent(
    p_parent_table => 'public.races',
    p_control => 'date',
    p_type => 'range',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '2020-01-01'::date,
    p_jobmon => true
);

-- race_entriesテーブル
SELECT partman.create_parent(
    p_parent_table => 'public.race_entries',
    p_control => 'race_date',
    p_type => 'range',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '2020-01-01'::date,
    p_jobmon => true
);
```

**メンテナンス手順（pg_cron）**:

```sql
SELECT cron.schedule(
    'partman-maintenance',
    '0 2 * * *',
    $$SELECT partman.run_maintenance()$$
);
```

---

## 4. 実装の優先順位

### フェーズ0: 初期データ構築

- **対象期間**: 過去5年分（5年ずつ分割実行を推奨）
- **見積もり工数**: 数日 ～ 数週間

### フェーズ1: コアテーブル

- **見積もり工数**: 1週間 ～ 2週間
- **内容**: `races`, `horses`, `jockeys`, `trainers`, `race_entries`, `race_entries_extra`

### フェーズ2: オッズ・払戻金・血統分析

- **見積もり工数**: 1週間 ～ 2週間
- **内容**: `odds`, `odds_win_history`, `payouts`, `ticket_counts`, `pedigree_closure`

### フェーズ3-6: 追加テーブル、インデックス、VIEW、アーカイブ

---

## 5. リスク管理

### 5.1 技術的リスク

| リスク項目 | 影響度 | 発生確率 | 対策 |
|---|---|---|---|
| **JV-Data仕様変更** | 高 | 低 | マッピング層による抽象化で影響範囲を局所化 |
| **データ量増大による遅延** | 中 | 中 | パーティショニングの適用、定期的なインデックス再構築 |
| **Dockerリソース不足** | 中 | 中 | メモリ増設検討、リソース制限設定 |

### 5.2 ビジネス継続性計画（BCP）

**目標**:

- **RTO (Recovery Time Objective)**: 1時間以内
- **RPO (Recovery Point Objective)**: 数分以内

**実現方法**:

1. **バックアップ戦略**: 日次ダンプ + WALアーカイブ
2. **監視とアラート**: システム異常の即座の検知
3. **リカバリ手順**: ドキュメント化と定期的な訓練

---

## 6. セキュリティとアクセス制御

### 6.1 ユーザーとロール設計

| ロール名 | 権限 | 用途 |
| :--- | :--- | :--- |
| **db_owner** | 全権限 (DDL, DML, DCL) | スキーマ変更、管理者用 |
| **etl_user** | 読み書き (SELECT, INSERT, UPDATE, DELETE, TRUNCATE) | ETLプロセス、バッチ処理用 |
| **app_user** | 読み取り専用 (SELECT), ログ書き込み | アプリケーション、APIサーバー用 |
| **analyst** | 読み取り専用 (SELECT) | データ分析、アドホッククエリ用 |

```sql
CREATE ROLE etl_user WITH LOGIN PASSWORD 'secure_password';
GRANT CONNECT ON DATABASE jravan TO etl_user;
GRANT USAGE ON SCHEMA public TO etl_user;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO etl_user;
```

---

## 7. 監視とメトリクス

### 7.1 監視メトリクス

| カテゴリ | メトリクス | 閾値 (Alert) | 対応 |
| :--- | :--- | :--- | :--- |
| **リソース** | CPU使用率 | > 80% (5分継続) | クエリチューニング |
| | メモリ使用率 | > 90% | メモリ割り当て増加 |
| | ディスク使用率 | > 85% | 不要ファイル削除、容量拡張 |
| **DB性能** | アクティブ接続数 | > 80 | 接続プール設定見直し |
| | デッドロック回数 | > 1回/時 | トランザクション順序見直し |
| | 長時間クエリ | > 30秒 | クエリ最適化 |
| **ETL** | エラーログ件数 | > 0件 (ERROR以上) | ログ確認、データ修正 |

---

## 8. 運用手順詳細

### 8.1 バックアップ手順

```bash
#!/bin/bash
BACKUP_DIR="/volume1/docker/postgres/backups"
FILENAME="jravan_backup_$(date +%Y%m%d).sql.gz"

# 1. pg_dump実行
docker exec postgres_container pg_dump -U postgres jravan | gzip > "$BACKUP_DIR/$FILENAME"

# 2. 古いバックアップの削除 (30日経過分)
find "$BACKUP_DIR" -name "jravan_backup_*.sql.gz" -mtime +30 -delete
```

### 8.2 リカバリ手順

1. **サービス停止**: アプリケーションおよびETLプロセスを停止
2. **DB初期化**: データディレクトリをクリーンアップ
3. **リストア**:

    ```bash
    gunzip -c jravan_backup_20260101.sql.gz | docker exec -i postgres_container psql -U postgres jravan
    ```

4. **WAL適用 (PITR)**: `restore_command` を設定し、障害直前までのWALを適用
5. **サービス再開**: 動作確認後、アプリを再開

### 8.3 インデックスメンテナンス

- **REINDEX**: 月次メンテナンスウィンドウ等で実行（ロックがかかるため注意）
- **VACUUM FULL**: 基本的には自動VACUUMに任せるが、著しい肥大化時は手動実行

---

## 9. スキーマ変更のマイグレーション手順

**方針（M3-5 導入後）**: 設計ルール（database-design.mdc §16）では、**新規環境は init.sql（init-db）、既存DBは Alembic** で役割を分けている。既存DBにデータを残したままカラム追加等を行う場合は **Alembic** を使用する。初回適用手順・日常の適用は [operations-guide.md](../app/operations-guide.md) の 6.6 を参照すること。本節の手順は、バックアップ・ロールバック・別環境での再適用時の参考として記載している。

### 9.1 マイグレーション前の準備

1. **バックアップの取得**:

   ```bash
   docker exec postgres_container pg_dump -U postgres jravan | gzip > backup_before_migration_$(date +%Y%m%d_%H%M%S).sql.gz
   ```

2. **現行スキーマの記録**:

   ```sql
   pg_dump -U postgres -d jravan --schema-only > schema_before_migration_$(date +%Y%m%d).sql
   ```

3. **影響範囲の確認**

### 9.2 マイグレーション手順（具体例: カラム追加）

```sql
BEGIN;

-- 1. カラム追加
ALTER TABLE race_entries
ADD COLUMN new_field VARCHAR(50);

-- 2. デフォルト値の設定（既存レコード用）
UPDATE race_entries
SET new_field = 'default_value'
WHERE new_field IS NULL;

-- 3. 整合性チェック
DO $$
DECLARE
    null_count INTEGER;
BEGIN
    SELECT COUNT(*) INTO null_count
    FROM race_entries
    WHERE new_field IS NULL;
    
    IF null_count > 0 THEN
        RAISE EXCEPTION 'Integrity check failed: % NULL values found', null_count;
    END IF;
END $$;

COMMIT;
```

### 9.3 ロールバック手順

**トランザクション内でのロールバック**:

```sql
ROLLBACK;
```

**バックアップからの復元**:

```bash
# データベースを空の状態にする
docker exec -it postgres_container psql -U postgres -d jravan -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"

# マイグレーション前のバックアップから復元
gunzip -c backup_before_migration_YYYYMMDD_HHMMSS.sql.gz | docker exec -i postgres_container psql -U postgres -d jravan
```

### 9.4 マイグレーション履歴の記録

```sql
CREATE TABLE schema_migrations (
    id SERIAL PRIMARY KEY,
    migration_name VARCHAR(200) NOT NULL,
    migration_type VARCHAR(50) NOT NULL,
    target_table VARCHAR(100),
    migration_sql TEXT NOT NULL,
    executed_by VARCHAR(50),
    executed_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    rollback_sql TEXT,
    status VARCHAR(20) DEFAULT 'PENDING',
    error_message TEXT,
    execution_time_ms INTEGER
);
```

---

## 関連ドキュメント

- [21-indexes.md](21-indexes.md): インデックス戦略
- [11-tables-races.md](11-tables-races.md): レース系テーブル定義（パーティショニング）
- [40-etl-overview.md](40-etl-overview.md): ETL概要
