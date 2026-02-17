# 容量計画と運用

システムの非機能要件、容量計画、リスク管理、運用手順を定義する。Synology NAS 上の Docker 環境での運用を前提とする。パーティショニング戦略は [partitions.md](partitions.md) を参照。

---

## 目次

1. [非機能要件](#1-非機能要件)
2. [容量計画](#2-容量計画)
3. [データロードのパフォーマンス](#3-データロードのパフォーマンス)
4. [リスク管理](#4-リスク管理)
5. [セキュリティとアクセス制御](#5-セキュリティとアクセス制御)
6. [監視とメトリクス](#6-監視とメトリクス)
7. [運用手順詳細](#7-運用手順詳細)
8. [スキーマ変更のマイグレーション手順](#8-スキーマ変更のマイグレーション手順)

---

## 1. 非機能要件

| 項目                 | 設定値 / 方針                                          | 理由・対策                                                                                                                                       |
| -------------------- | ------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| **対象DB**           | **PostgreSQL 18.2** (Docker)                           | `jvstable-postgres:18.2` カスタムイメージ（`Dockerfile.postgres`）で運用。`pg_partman`, `pg_cron`, `pgvector` を含む                             |
| **想定同時接続数**   | **最大 100**                                           | アプリの並列接続を考慮しても、PostgreSQL デフォルトの 100 で十分                                                                                 |
| **レスポンス目標**   | 出馬表取得: **1.0 秒以内**、更新処理: **0.5 秒以内**   | レース 10 分前の利用時、バックグラウンドで「オッズ更新（書き込み）」が走っていても、予想画面の「出馬表（読み込み）」がブロックされないことが重要 |
| **ハードウェア資源** | メモリ: **1GB〜2GB** 割り当て                          | NAS は他のタスクも動くため、Docker コンテナへのメモリ割り当て制限を設定                                                                          |
| **バックアップ方針** | **週次自動ダンプ**（Docker サービス）                  | `prodrigestivill/postgres-backup-local:18` コンテナで `./pgdumps/` に `.sql.gz` を自動保存                                                       |
| **リカバリ要件**     | RTO: **1 時間以内**、RPO: **1 週間以内**（デフォルト） | 週次バックアップからのリストア。RPO をさらに短縮する場合は WAL アーカイブを追加で有効化する                                                      |
| **データ永続化**     | **Bind Mount**                                         | `./pgdata` を PostgreSQL データディレクトリにマウント                                                                                            |
| **オッズ更新頻度**   | **10 分間隔**                                          | I/O 負荷と WAL 肥大化防止のため、リアルタイム更新は行わない                                                                                      |

---

## 2. 容量計画

### 2.1 前提条件とパラメータ

| 項目             | 値         | 備考                     |
| ---------------- | ---------- | ------------------------ |
| 年間レース数     | **3,500**  | JRA 年間開催実績に基づく |
| 平均出走頭数     | **14**     |                          |
| 年間出走延べ頭数 | **49,000** | 3,500 レース × 14 頭     |
| 年間生産頭数     | **8,000**  | 新規登録馬数             |
| 運用期間         | **10 年**  |                          |

### 2.2 総容量見積もり

**純粋データ合計 (10 年)**:

| カテゴリ               | 10 年データ量(GB) |     割合 |
| ---------------------- | ----------------: | -------: |
| コアテーブル           |              0.39 |     5.8% |
| マスタテーブル         |              0.06 |     0.9% |
| オッズ・払戻金         |              5.43 |    81.0% |
| 補助テーブル           |              0.78 |    11.6% |
| マテリアライズドビュー |              0.04 |     0.6% |
| **合計**               |     **約 6.7 GB** | **100%** |

**インデックス・管理オーバーヘッド込み (x2.5)**: **約 16.8 GB**

**注**: オッズ・払戻金テーブルが全体の約 80% を占める。特に `odds_win_history` が最大の容量を消費する。

### 2.3 分析

1. **全体規模**: 10 年運用時の純粋データ合計約 6.7 GB。Synology NAS のストレージ容量に対しては極めて軽微
2. **ボトルネック候補**: `odds_win_history` が全体の約 80% を占める
3. **容量増加の見通し**: 年間データ量約 0.67 GB/年。容量圧迫の懸念はほぼない

---

## 3. データロードのパフォーマンス

### 3.1 バッファ・バッチ設計

データロード時の DB 書き込みを効率化するため、データ種別ごとにバッファクラスを実装し、バッチ UPSERT とバッチコミットを行う。定数は `src/jvstable/orchestration/constants.py` で一元管理している。

| バッファ           | 対象データ              | バッチUPSERTサイズ | コミット間隔                    | 並列処理                                |
| ------------------ | ----------------------- | ------------------ | ------------------------------- | --------------------------------------- |
| **RaceBuffer**     | RA/SE（レース・出走馬） | レース単位         | **20 レースごと**               | なし                                    |
| **MasterBuffer**   | UM/KS/CH/BN/BR/RC       | **500 件ごと**     | **1,000 件ごと**                | なし                                    |
| **OddsBuffer**     | O1〜O4/HR/H1/H6         | **10,000 件ごと**  | **10 バッチごと（100,000 件）** | `ThreadPoolExecutor`（最大 4 ワーカー） |
| **MiningBuffer**   | DM/TM                   | **500 件ごと**     | **1,000 件ごと**                | なし                                    |
| **BreedingBuffer** | HN（繁殖馬）            | **200 件ごと**     | **1,000 件ごと**                | なし                                    |
| **TrainingBuffer** | HC/WC（調教記録）       | **500 件ごと**     | **1,000 件ごと**                | なし                                    |
| **CoursesBuffer**  | CS（コース）            | **500 件ごと**     | **1,000 件ごと**                | なし                                    |

### 3.2 バルクロード時のインデックス管理

`race_entries` は 17 個のインデックスを持つため、初回バルクロード時はインデックスなしでデータを投入し、完了後に一括作成する運用を推奨する。詳細は [インデックス戦略](indexes.md) を参照。

```bash
# 初回バルクロード: テーブルのみ → データ投入 → インデックス一括作成
jvstable init-db
jvstable load-data --phase masters
jvstable load-data --phase races
jvstable load-data --phase odds
jvstable apply-indexes    # indexes.sql を実行
jvstable apply-views      # views.sql を実行
```

### 3.3 パフォーマンス計測（手動）

CI にはパフォーマンス閾値を設けず、必要に応じて**手動**で 1 年分（または 1 ヶ月分）の load-data の所要時間・メモリ使用量を計測する。

**所要時間の目安**（環境により変動）:

| 対象                                      | 目安                   | 備考                                                       |
| ----------------------------------------- | ---------------------- | ---------------------------------------------------------- |
| **1 年分フルロード**（races → odds 一連） | **数時間〜十数時間**   | 1 年あたりの目安                                           |
| **phase=odds**（1 年分）                  | **おおむね 3〜4 時間** | O3（ワイド等）・O2（馬連等）・O1（単複枠＋履歴）の順に重い |
| **phase=masters**（初回 --setup）         | 環境による             | DIFF/DIFN の取得量と JV-Link 応答に依存                    |

**メモリ**: 数百 MB〜1 GB 程度を想定し、実測値が得られたら本項に追記する。

**計測手順**:

1. **対象期間を決める**: 例: 1 年（`--start-date YYYY-01-01 --end-date YYYY-12-31`）または 1 ヶ月。phase 別に計測する場合は `--phase masters` / `--phase races` / `--phase odds` を個別に実行する。
2. **事前準備**: `init-db` 済みであること。races / odds の計測前にマスタ（`--phase masters`）を実行しておく。
3. **所要時間の計測**: load-data 実行後、ログに出力される **METRICS**（`run_summary` の `elapsed_sec`）で計測する。`--log-file` でログを保存し、`grep "METRICS " logs/jvstable.log` で該当行を抽出する。Windows の場合は `Measure-Command { uv run jvstable load-data ... }` でラップすることも可能である。
4. **メモリ使用量の計測**: タスクマネージャーで「python」プロセスのメモリを確認する。または `Get-Process -Name python | Select-Object WorkingSet64` で取得する。
5. **結果の記録**: 実測値が得られた場合は、本項の「目安」に追記する。

**環境差の注記**: 所要時間・メモリは CPU・メモリ・ディスク I/O・PostgreSQL の応答・JV-Link の応答により大きく変動する。同一マシンでも DB がリモートかローカルか、インデックスをロード前につけるかロード後にまとめてつけるかでも差が出る。目安は「計画時の参考」とし、実運用では実測を優先する。

---

## 4. リスク管理

### 4.1 技術的リスク

| リスク項目                 | 影響度 | 発生確率 | 対策                                                 |
| -------------------------- | ------ | -------- | ---------------------------------------------------- |
| **JV-Data 仕様変更**       | 高     | 低       | マッピング層による抽象化で影響範囲を局所化           |
| **データ量増大による遅延** | 中     | 中       | パーティショニングの適用、定期的なインデックス再構築 |
| **Docker リソース不足**    | 中     | 中       | メモリ増設検討、リソース制限設定                     |

### 4.2 ビジネス継続性計画（BCP）

- **RTO (Recovery Time Objective)**: 1 時間以内
- **RPO (Recovery Point Objective)**: 1 週間以内（デフォルトの週次バックアップ時）

**実現方法**: Docker バックアップサービス（週次自動ダンプ）、Admin UI によるシステム異常の検知、`error_logs` テーブルへの記録。

---

## 5. セキュリティとアクセス制御

> **設計判断**: 本システムは個人利用（単一ユーザー環境）を前提としているため、行レベルセキュリティ（RLS）やデータマスキングは現時点では不要である。

現在の実装では Docker 環境変数（`DB_USER` / `DB_PASSWORD`）で指定した単一ユーザーを使用している。将来的にロールを分離する場合の設計は以下のとおりである。

| ロール名     | 権限                                                | 用途                             |
| :----------- | :-------------------------------------------------- | :------------------------------- |
| **db_owner** | 全権限 (DDL, DML, DCL)                              | スキーマ変更、管理者用           |
| **etl_user** | 読み書き (SELECT, INSERT, UPDATE, DELETE, TRUNCATE) | ETL プロセス、バッチ処理用       |
| **app_user** | 読み取り専用 (SELECT), ログ書き込み                 | アプリケーション、API サーバー用 |
| **analyst**  | 読み取り専用 (SELECT)                               | データ分析、アドホッククエリ用   |

---

## 6. 監視とメトリクス

### 6.1 ETL メトリクス（実装済み）

`src/jvstable/orchestration/metrics.py` で、フェーズ実行ごとに以下のメトリクスを JSON 形式でログ出力する。

| メトリクス             | 説明                                             |
| ---------------------- | ------------------------------------------------ |
| `record_count_by_spec` | レコード種別（RA/SE/O1 等）ごとの処理件数        |
| `elapsed_sec`          | フェーズ全体の所要時間                           |
| 処理レート             | 秒あたりのレコード処理数                         |
| ボトルネック分析       | JV-Link 読み取り時間 vs パース + DB 書き込み時間 |

### 6.2 エラーログテーブル（実装済み）

`error_logs` テーブル（`init.sql` で定義）に、Fail-Soft エラー・監査結果を記録する。

```sql
CREATE TABLE IF NOT EXISTS error_logs (
    id BIGSERIAL PRIMARY KEY,
    process_name VARCHAR(50) NOT NULL,
    error_type VARCHAR(50) NOT NULL,
    severity_level VARCHAR(10) DEFAULT 'ERROR',
    error_message TEXT NOT NULL,
    stack_trace TEXT,
    source_table VARCHAR(50),
    source_record_id VARCHAR(100),
    error_data JSONB,
    occurred_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    resolved_at TIMESTAMP WITH TIME ZONE,
    resolution_note TEXT
);
```

- **Fail-Soft エラー**: パース失敗・未知レコード等をスキップしつつ記録する
- **監査結果**: `check-integrity` / `check-stubs` の結果を WARNING として記録する
- **DB 書き込み不可時のフォールバック**: Python ロガーに出力する（例外を発生させない）

### 6.3 Admin UI ダッシュボード（実装済み）

`src/jvstable/admin_ui/` で FastAPI ベースの管理画面を提供する（デフォルト: ポート 8080）。

| 画面                 | パス          | 機能                                                                |
| -------------------- | ------------- | ------------------------------------------------------------------- |
| ダッシュボード       | `/`           | テーブル統計（行数・サイズ・デッドタプル）、DB サマリ、ゴースト件数 |
| エラーログ           | `/error-logs` | `error_logs` テーブルの閲覧・解決マーク                             |
| アプリケーションログ | `/logs`       | ファイルログの閲覧                                                  |
| オペレーション       | `/operations` | CLI コマンドの Web 実行                                             |

### 6.4 監視メトリクス閾値

| カテゴリ     | メトリクス        | 閾値 (Alert)        | 対応                        |
| :----------- | :---------------- | :------------------ | :-------------------------- |
| **リソース** | CPU 使用率        | > 80% (5 分継続)    | クエリチューニング          |
|              | メモリ使用率      | > 90%               | メモリ割り当て増加          |
|              | ディスク使用率    | > 85%               | 不要ファイル削除、容量拡張  |
| **DB 性能**  | アクティブ接続数  | > 80                | 接続プール設定見直し        |
|              | 長時間クエリ      | > 30 秒             | クエリ最適化                |
| **ETL**      | `error_logs` 件数 | > 0 件 (ERROR 以上) | Admin UI で確認、データ修正 |

### 6.5 データ品質監査（実装済み）

| コマンド          | 検査内容                                                               | 推奨頻度             |
| ----------------- | ---------------------------------------------------------------------- | -------------------- |
| `check-integrity` | `race_entries.race_date` と `races.race_date` の一致、重複レコード検出 | 日次（夜間バッチ後） |
| `check-stubs`     | 7 日以上残留するゴーストレコード（`is_stub=TRUE`）の検出               | 日次（夜間バッチ後） |

**自動化**: Windows タスクスケジューラで毎日 21:00 に `check-integrity && check-stubs` を実行する構成が推奨される（[07-startup-automation.md](../app/operations/07-startup-automation.md) 参照）。

---

## 7. 運用手順詳細

### 7.1 Docker 構成

`docker-compose.yml` で以下の 4 サービスを定義している。

| サービス  | イメージ                                   | 用途                                                        |
| --------- | ------------------------------------------ | ----------------------------------------------------------- |
| `db`      | `jvstable-postgres:18.2`（カスタムビルド） | PostgreSQL 本体。`pg_partman`, `pg_cron`, `pgvector` を含む |
| `backups` | `prodrigestivill/postgres-backup-local:18` | 自動バックアップ（週次、60 日保持）                         |
| `pgadmin` | `dpage/pgadmin4:latest`                    | DB 管理 UI（ポート 5050）                                   |
| `scraper` | `jvstable-scraper`（カスタムビルド）       | Web スクレイピング（NordVPN 対応）                          |

**PostgreSQL の起動パラメータ**: `work_mem=32MB`, `shared_preload_libraries=pg_stat_statements,pg_cron`, `cron.database_name=${DB_NAME:-jvstable_db}`, `logging_collector=on`

### 7.2 バックアップとリカバリ

**自動バックアップ（Docker サービス）**:

`backups` サービスが自動的に `./pgdumps/` に `.sql.gz` ファイルを保存する。

| 設定         | 環境変数           | デフォルト値 |
| ------------ | ------------------ | ------------ |
| スケジュール | `BACKUP_SCHEDULE`  | `@weekly`    |
| 保持日数     | `BACKUP_KEEP_DAYS` | `60`         |
| 保存先       | —                  | `./pgdumps/` |

**手動バックアップ**:

```bash
# backups コンテナ経由（推奨）: ./pgdumps/ に自動保存・ローテーションされる
docker exec jvstable-backups /backup.sh

# PostgreSQL コンテナから直接取得する場合
docker exec jvstable-postgres pg_dump -U ${DB_USER} ${DB_NAME} | gzip > backup_$(date +%Y%m%d_%H%M%S).sql.gz
```

**リカバリ手順**:

1. **サービス停止**: アプリケーションおよび ETL プロセスを停止
2. **DB 初期化**: 既存スキーマを削除して空にする

   ```bash
   docker exec -i jvstable-postgres psql -U myuser -d jvstable_db -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"
   ```

3. **リストア**: `./pgdumps/` 内のバックアップファイルからリストア

   ```bash
   # 最新のバックアップからリストア
   zcat ./pgdumps/last/jvstable_db-latest.sql.gz | docker exec -i jvstable-postgres psql -U myuser -d jvstable_db

   # 特定日時のバックアップを指定する場合
   zcat ./pgdumps/daily/jvstable_db-20260208.sql.gz | docker exec -i jvstable-postgres psql -U myuser -d jvstable_db
   ```

4. **サービス再開**: 動作確認後、アプリを再開

### 7.3 バックアップ検証（リストアテスト）

**実施頻度**: 四半期に1回（推奨）

**手順**:

1. テスト用コンテナを起動（`docker run --name jvstable-restore-test -e POSTGRES_USER=myuser -e POSTGRES_DB=jvstable_test -d postgres:18`）
2. バックアップをリストア
3. 検証クエリの実行:

   ```sql
   -- テーブル数の確認
   SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'public' AND table_type = 'BASE TABLE';

   -- 主要テーブルのレコード数確認
   SELECT 'races' AS tbl, COUNT(*) FROM races
   UNION ALL SELECT 'race_entries', COUNT(*) FROM race_entries
   UNION ALL SELECT 'horses', COUNT(*) FROM horses;

   -- パーティションの確認
   SELECT parent_table, count(*) AS partition_count FROM partman.part_config GROUP BY parent_table;

   -- ゴーストレコードの確認
   SELECT 'horses' AS tbl, COUNT(*) FILTER (WHERE is_stub) FROM horses
   UNION ALL SELECT 'jockeys', COUNT(*) FILTER (WHERE is_stub) FROM jockeys;
   ```

4. テスト用コンテナを削除（`docker rm -f jvstable-restore-test`）

**判定基準**: テーブル数・レコード数が本番と一致し、クエリがエラーなく実行できればリストア成功とする。

### 7.4 インデックスメンテナンス

- **REINDEX**: 月次メンテナンスウィンドウ等で実行（ロックがかかるため注意）
- **VACUUM FULL**: 基本的には自動 VACUUM に任せるが、著しい肥大化時は手動実行

### 7.5 ストアドプロシージャ（init.sql で定義）

| プロシージャ / 関数                          | 用途                                                     |
| -------------------------------------------- | -------------------------------------------------------- |
| `refresh_pedigree_closure(p_max_generation)` | 血統クロージャテーブルの再構築（3〜5 世代）              |
| `refresh_training_record_race_ids()`         | `training_records.race_id` の紐付け更新（10 万件バッチ） |
| `update_updated_at_column()`                 | `updated_at` カラム自動更新トリガー関数                  |
| `update_descendant_pedigree()`               | 馬名変更時に子孫の血統名を伝播するトリガー関数           |
| `ensure_jockey_exists()` 等                  | ゴーストレコード自動作成トリガー関数（4 種）             |

### 7.6 ETL ウォーターマーク

`etl_watermarks` テーブルでフェーズごとの最終取得時刻を管理し、差分更新を実現する。詳細は [tables-auxiliary.md §9](tables-auxiliary.md#9-etl_watermarks増分取得用水準) を参照。

---

## 8. スキーマ変更のマイグレーション手順

**方針**: 設計ルール（database-design.mdc §16）では、**新規環境は init.sql（init-db）、既存 DB は Alembic** で役割を分けている。既存 DB にデータを残したままカラム追加等を行う場合は **Alembic** を使用する。初回適用手順・日常の適用は [operations/04-migration.md](../app/operations/04-migration.md) を参照すること。

### 8.1 マイグレーション前の準備

1. **バックアップの取得**:

   ```bash
   docker exec jvstable-backups /backup.sh
   ```

2. **現行スキーマの記録**:

   ```bash
   docker exec jvstable-postgres pg_dump -U ${DB_USER} -d ${DB_NAME} --schema-only > schema_before_migration.sql
   ```

3. **影響範囲の確認**

### 8.2 マイグレーション手順（具体例: カラム追加）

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

### 8.3 ロールバック手順

- **トランザクション内**: `ROLLBACK;`
- **バックアップから**: `DROP SCHEMA public CASCADE; CREATE SCHEMA public;` → バックアップからリストア

---

## 関連ドキュメント

- [partitions.md](partitions.md): パーティショニング詳細設計
- [indexes.md](indexes.md): インデックス戦略
- [tables-races.md](tables-races.md): レース系テーブル定義
- [ETL概要](../etl/README.md): ETL データルール・SQL パターン
- [operations/02-commands.md](../app/operations/02-commands.md): CLI コマンド一覧
- [operations/07-startup-automation.md](../app/operations/07-startup-automation.md): 自動化構成
- [operations/08-data-quality-audit.md](../app/operations/08-data-quality-audit.md): データ品質監査
