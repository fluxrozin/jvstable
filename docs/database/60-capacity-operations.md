# 容量計画と運用

システムの非機能要件、容量計画、パーティショニング戦略、リスク管理、運用手順を定義する。Synology NAS 上の Docker 環境での運用を前提とする。

---

## 目次

1. [非機能要件](#1-非機能要件)
2. [容量計画](#2-容量計画)（2.5 [load-data のパフォーマンス計測（手動）](#25-load-data-のパフォーマンス計測手動)）
3. [パーティショニング戦略](#3-パーティショニング戦略)
4. [リスク管理](#4-リスク管理)
5. [セキュリティとアクセス制御](#5-セキュリティとアクセス制御)
6. [監視とメトリクス](#6-監視とメトリクス)
7. [運用手順詳細](#7-運用手順詳細)
8. [スキーマ変更のマイグレーション手順](#8-スキーマ変更のマイグレーション手順)

---

## 1. 非機能要件

| 項目 | 設定値 / 方針 | 理由・対策 |
|---|---|---|
| **対象DB** | **PostgreSQL 18.1** (Docker) | `jvstable-postgres:18.1` カスタムイメージ（`Dockerfile.postgres`）で運用。`pg_partman`, `pg_cron`, `pgvector` を含む |
| **想定同時接続数** | **最大 100** | アプリの並列接続を考慮しても、PostgreSQL デフォルトの 100 で十分 |
| **レスポンス目標** | 出馬表取得: **1.0 秒以内**、更新処理: **0.5 秒以内** | レース 10 分前の利用時、バックグラウンドで「オッズ更新（書き込み）」が走っていても、予想画面の「出馬表（読み込み）」がブロックされないことが重要 |
| **ハードウェア資源** | メモリ: **1GB〜2GB** 割り当て | NAS は他のタスクも動くため、Docker コンテナへのメモリ割り当て制限を設定 |
| **バックアップ方針** | **週次自動ダンプ**（Docker サービス） | `prodrigestivill/postgres-backup-local:18` コンテナで `./pgdumps/` に `.sql.gz` を自動保存。スケジュール・保持日数は環境変数で設定可能 |
| **リカバリ要件** | RTO: **1 時間以内**、RPO: **1 週間以内**（デフォルト） | 週次バックアップからのリストア。RPO をさらに短縮する場合は WAL アーカイブを追加で有効化する |
| **データ永続化** | **Bind Mount** | `./pgdata` を PostgreSQL データディレクトリにマウント。コンテナが消えてもデータが残る |
| **オッズ更新頻度** | **10 分間隔** | I/O 負荷と WAL 肥大化防止のため、リアルタイム更新は行わない |

---

## 2. 容量計画

### 2.1 前提条件とパラメータ

| 項目 | 値 | 備考 |
|---|---|---|
| 年間レース数 | **3,500** | JRA 年間開催実績に基づく |
| 平均出走頭数 | **14** | |
| 年間出走延べ頭数 | **49,000** | 3,500 レース × 14 頭 |
| 年間生産頭数 | **8,000** | 新規登録馬数 |
| 運用期間 | **10 年** | |

### 2.2 総容量見積もり

**純粋データ合計 (10 年)**:

| カテゴリ | 10 年データ量(GB) | 割合 |
|---|---:|---:|
| コアテーブル | 0.39 | 5.8% |
| マスタテーブル | 0.06 | 0.9% |
| オッズ・払戻金 | 5.43 | 81.0% |
| 補助テーブル | 0.78 | 11.6% |
| マテリアライズドビュー | 0.04 | 0.6% |
| **合計** | **約 6.7 GB** | **100%** |

**インデックス・管理オーバーヘッド込み (x2.5)**: **約 16.8 GB**

**注**: オッズ・払戻金テーブルが全体の約 80% を占める。特に `odds_win_history` が最大の容量を消費する。

### 2.3 分析

1. **全体規模**: 10 年運用時の純粋データ合計約 6.7 GB。Synology NAS のストレージ容量に対しては極めて軽微
2. **ボトルネック候補**: `odds_win_history` が全体の約 80% を占める
3. **容量増加の見通し**: 年間データ量約 0.67 GB/年。容量圧迫の懸念はほぼない

---

## 2.4 データロードのパフォーマンス（バッファ・バッチ設計）

データロード時の DB 書き込みを効率化するため、データ種別ごとにバッファクラスを実装し、バッチ UPSERT とバッチコミットを行う。定数は `src/jvstable/orchestration/constants.py` で一元管理している。

### バッファ・バッチ方針

| バッファ | 対象データ | バッチUPSERTサイズ | コミット間隔 | 並列処理 |
|---|---|---|---|---|
| **RaceBuffer** | RA/SE（レース・出走馬） | レース単位 | **20 レースごと** | なし |
| **MasterBuffer** | UM/KS/CH/BN/BR/RC | **500 件ごと** | **1,000 件ごと** | なし |
| **OddsBuffer** | O1〜O4/HR/H1/H6 | **10,000 件ごと** | **10 バッチごと（100,000 件）** | `ThreadPoolExecutor`（最大 4 ワーカー） |
| **MiningBuffer** | DM/TM | **500 件ごと** | **1,000 件ごと** | なし |
| **BreedingBuffer** | HN（繁殖馬） | **200 件ごと** | **1,000 件ごと** | なし |
| **TrainingBuffer** | HC/WC（調教記録） | **500 件ごと** | **1,000 件ごと** | なし |
| **CoursesBuffer** | CS（コース） | **500 件ごと** | **1,000 件ごと** | なし |

### 設計方針

1. **RaceBuffer**: 整合性のため「1 レース 1 トランザクション」の原則を維持しつつ、20 レースをまとめてコミットすることで I/O を削減する。`races` と `race_entries` を同一トランザクションで書き込む。
2. **OddsBuffer**: データ量が最大のため、`ThreadPoolExecutor` による並列フラッシュを実装。バッファが `ODDS_PARALLEL_THRESHOLD`（5,000 件）以上の場合にチャンク分割して並列書き込みを行う。
3. **マスタ系バッファ（Master/Training/Courses/Mining）**: 共通のバッチサイズ（500 件 UPSERT / 1,000 件コミット）で統一。1 件ずつのコミットに比べ DB 往復回数を大幅に削減している。
4. **BreedingBuffer**: 繁殖馬データは比較的小さいため、200 件ずつのバッチ UPSERT で十分。

---

## 2.5 バルクロード時のインデックス管理

`race_entries` は 17 個のインデックスを持つため、初回バルクロード時はインデックスなしでデータを投入し、完了後に一括作成する運用を推奨する。詳細は [21-indexes.md §10](21-indexes.md#10-バルクロード時のインデックス管理) を参照。

```bash
# 初回バルクロード: テーブルのみ → データ投入 → インデックス一括作成
jvstable init-db
jvstable load-data --phase masters
jvstable load-data --phase races
jvstable load-data --phase odds
jvstable apply-indexes    # indexes.sql を実行
jvstable apply-views      # views.sql を実行
```

日次の増分ロードではインデックス削除は不要である（差分 UPSERT のコストは小さい）。

---

## 2.6 load-data のパフォーマンス計測（手動）

CI にはパフォーマンス閾値を設けず、必要に応じて**手動**で 1 年分（または 1 ヶ月分）の load-data の所要時間・メモリ使用量を計測する。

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
   実測値が得られた場合は、本項の「目安」に追記する。

### 所要時間・メモリの目安

**所要時間**（環境により変動するためあくまで目安）:

| 対象 | 目安 | 備考 |
|------|------|------|
| **1 年分フルロード**（races → odds 一連） | **数時間〜十数時間** | 1 年あたりの目安。 |
| **phase=races**（1 年分） | 環境による | バッファ設計により 1 レースあたりの DB 往復は十数回程度に削減済み。 |
| **phase=odds**（1 年分） | **おおむね 3〜4 時間** | 環境により変動。O3（ワイド等）・O2（馬連等）・O1（単複枠＋履歴）の順に重い。 |
| **phase=masters**（初回 --setup） | 環境による | DIFF/DIFN の取得量と JV-Link 応答に依存。 |

**メモリ**: プロセス常駐メモリは環境により異なる。数百 MB〜1 GB 程度を想定し、実測値が得られたら本項に追記する。

**環境差の注記**: 所要時間・メモリは **CPU・メモリ・ディスク I/O・PostgreSQL の応答・JV-Link の応答** により大きく変動する。同一マシンでも DB がリモートかローカルか、インデックスをロード前につけるかロード後にまとめてつけるか（[schemas/README.md](../../schemas/README.md) 参照）でも差が出る。目安は「計画時の参考」とし、実運用では実測を優先する。

---

## 3. パーティショニング戦略

### 3.1 推奨構成

| テーブル | パーティション単位 | パーティションキー | 状態 |
|---|---|---|---|
| `race_entries` | 年 (Yearly) | `race_date` (DATE) | **pg_partman 管理中** |
| `odds` | 年 (Yearly) | `race_date` (DATE) | **pg_partman 管理中** |
| `odds_win_history` | 年 (Yearly) | `race_date` (DATE) | **pg_partman 管理中** |
| `training_records` | 年 (Yearly) | `training_date` (DATE) | **pg_partman 管理中** |
| `race_events` | 年 (Yearly) | `happened_at` (TIMESTAMPTZ) | **pg_partman 管理中** |
| `race_entry_snapshots` | 年 (Yearly) | `snapshot_time` (TIMESTAMPTZ) | **pg_partman 管理中** |

**パーティション数上限のガイドライン**:

- **推奨上限**: 50 パーティション以下
- **理由**: パーティション数が増加すると、プランニングオーバーヘッドが増大する
- **対策**: `enable_partition_pruning = on` を設定（PostgreSQL 18 ではデフォルト）

### 3.2 自動化運用 (pg_partman)

`init.sql` で `partman.create_parent()` を呼び出し、7 テーブルのパーティションセットを pg_partman に登録している。`p_start_partition => '1986-01-01'` で JV-Data セットアップデータの提供開始年（1986 年）から、`p_premake => 2` で現在年 + 2 年先までパーティションを自動作成する。`p_jobmon => false` でメンテナンス監視を無効にしている（pg_jobmon は dblink 経由で postgres ロールに再接続するため、POSTGRES_USER が postgres 以外の環境で動作しない。メンテナンスの成否は PostgreSQL のサーバーログで確認できる）。

> **設計判断**: 以前は `p_start_partition = '2020-01-01'` としていたが、JV-Data の初回セットアップ（`fromtime = "19860101000000"`）で 1986 年以降の全データをロードする運用のため、1986〜2019 年の 34 年分のデータが DEFAULT パーティションに集約されるリスクがあった。race_entries だけで約 166 万行（49,000 行/年 × 34 年）になり、partition pruning が効かない。空パーティションのオーバーヘッドは無視できるため、`'1986-01-01'` に変更して全年度を適切にパーティショニングしている。

```sql
-- race_entries（パーティションキー: race_date, DATE）
SELECT partman.create_parent(
    p_parent_table => 'public.race_entries',
    p_control => 'race_date',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '1986-01-01',
    p_default_table => true,
    p_jobmon => false
);

-- odds（パーティションキー: race_date, DATE）
SELECT partman.create_parent(
    p_parent_table => 'public.odds',
    p_control => 'race_date',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '1986-01-01',
    p_default_table => true,
    p_jobmon => false
);

-- odds_win_history（パーティションキー: race_date, DATE）
SELECT partman.create_parent(
    p_parent_table => 'public.odds_win_history',
    p_control => 'race_date',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '1986-01-01',
    p_default_table => true,
    p_jobmon => false
);

-- training_records（パーティションキー: training_date, DATE）
SELECT partman.create_parent(
    p_parent_table => 'public.training_records',
    p_control => 'training_date',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '1986-01-01',
    p_default_table => true,
    p_jobmon => false
);

-- race_events（パーティションキー: happened_at, TIMESTAMPTZ）
SELECT partman.create_parent(
    p_parent_table => 'public.race_events',
    p_control => 'happened_at',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '1986-01-01',
    p_default_table => true,
    p_jobmon => false
);

-- race_entry_snapshots（パーティションキー: snapshot_time, TIMESTAMPTZ）
SELECT partman.create_parent(
    p_parent_table => 'public.race_entry_snapshots',
    p_control => 'snapshot_time',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '1986-01-01',
    p_default_table => true,
    p_jobmon => false
);
```

#### p_start_partition について

`p_start_partition` を**省略した場合**、pg_partman は `CURRENT_TIMESTAMP` を基準にパーティションを作成する。つまり現在年と `premake` 分の未来パーティションのみ作成され、過去のパーティションは作成されない。過去データは DEFAULT パーティションに入る。

過去データを後からパーティションに分割するには `partition_data_proc()` を使用する（後述の「DEFAULT パーティションのデータ再配置」を参照）。

本プロジェクトでは JV-Data セットアップデータ（1986 年〜）の全件ロードが前提のため、`p_start_partition => '1986-01-01'` を明示的に指定して全年度のパーティションを事前作成している。`race_events` や `race_entry_snapshots` のようにアプリケーション運用後に初めてデータが生成されるテーブルでも、空パーティションのオーバーヘッドは無視できるため、統一的に `'1986-01-01'` を使用している。

**自動メンテナンス（pg_cron）**:

`pg_cron`（`init.sql` で設定済み）により、毎月 1 日 02:00 に `run_maintenance_proc()` を実行する。年単位パーティションの管理に毎日の実行は不要であり、`premake=2` で 2 年先まで作成済みのため月 1 回で十分な余裕がある。`pg_partman_bgw`（バックグラウンドワーカー）は使用しない。

```sql
-- pg_cron ジョブの登録（init.sql で自動実行、冪等性を確保）
DO $$
BEGIN
    IF current_database() = current_setting('cron.database_name', TRUE)
       AND EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_cron') THEN
        BEGIN
            PERFORM cron.unschedule('partman-maintenance');
        EXCEPTION WHEN OTHERS THEN
            NULL;
        END;
        PERFORM cron.schedule(
            'partman-maintenance',
            '0 2 1 * *',
            'CALL partman.run_maintenance_proc()'
        );
    ELSE
        RAISE NOTICE 'pg_cron schedule: skipped (not cron.database_name or pg_cron not installed)';
    END IF;
END $$;
```

**設定の確認**:

```sql
-- パーティションセットの設定一覧
SELECT parent_table, control, partition_interval, premake, automatic_maintenance
FROM partman.part_config;

-- 各テーブルのパーティション一覧
SELECT * FROM partman.show_partitions('public.race_entries');

-- pg_cron ジョブの確認
SELECT * FROM cron.job WHERE jobname = 'partman-maintenance';
```

### 3.3 DEFAULT パーティションのデータ再配置

`p_start_partition` を省略してデータをロードした場合や、想定外の日付のデータが DEFAULT パーティションに入った場合、以下の手順で適切なパーティションに再配置できる。

**手順（partition_data_proc）**:

`partition_data_proc()` はデータを DEFAULT から適切な子パーティションに移動するプロシージャである。対象パーティションが存在しない場合は自動作成する。大量データでもバッチ処理＋中間コミットで WAL 肥大化を防ぐ。

```sql
-- race_entries の DEFAULT データを再配置（バッチサイズ: デフォルト）
CALL partman.partition_data_proc('public.race_entries');

-- オプション指定（バッチ間待機1秒、静音モード）
CALL partman.partition_data_proc(
    'public.race_entries',
    p_wait => 1,
    p_quiet => false
);

-- 全6テーブルの DEFAULT データを一括再配置
CALL partman.partition_data_proc('public.race_entries');
CALL partman.partition_data_proc('public.odds');
CALL partman.partition_data_proc('public.odds_win_history');
CALL partman.partition_data_proc('public.training_records');
CALL partman.partition_data_proc('public.race_events');
CALL partman.partition_data_proc('public.race_entry_snapshots');
```

**DEFAULT パーティションの監視**:

```sql
-- DEFAULT にデータが入っていないか定期チェック
SELECT * FROM partman.check_default();
```

`partman.check_default()` は DEFAULT パーティションにデータが存在するテーブルを返す。定期的に手動で確認するか、監視スクリプトに組み込むことを推奨する。

**既存 DB への導入**:

既存の手動パーティション（`race_entries_2022` 等）がある場合は、pg_partman のマイグレーションガイドに従って移行する。詳細は [pgpartman/pg_partman migrate_to_partman.md](https://github.com/pgpartman/pg_partman/blob/master/doc/migrate_to_partman.md) を参照すること。

---

## 4. リスク管理

### 4.1 技術的リスク

| リスク項目 | 影響度 | 発生確率 | 対策 |
|---|---|---|---|
| **JV-Data 仕様変更** | 高 | 低 | マッピング層による抽象化で影響範囲を局所化 |
| **データ量増大による遅延** | 中 | 中 | パーティショニングの適用、定期的なインデックス再構築 |
| **Docker リソース不足** | 中 | 中 | メモリ増設検討、リソース制限設定 |

### 4.2 ビジネス継続性計画（BCP）

**目標**:

- **RTO (Recovery Time Objective)**: 1 時間以内
- **RPO (Recovery Point Objective)**: 1 週間以内（デフォルトの週次バックアップ時）

**実現方法**:

1. **バックアップ戦略**: Docker バックアップサービス（週次自動ダンプ）
2. **監視とアラート**: Admin UI によるシステム異常の検知、`error_logs` テーブルへの記録
3. **リカバリ手順**: 本書 §7.2 に記載

---

## 5. セキュリティとアクセス制御

> **設計判断**: 本システムは個人利用（単一ユーザー環境）を前提としているため、行レベルセキュリティ（RLS）やデータマスキングは現時点では不要である。マルチユーザー環境への移行時に再検討する。

### 5.1 ユーザーとロール設計

現在の実装では Docker 環境変数（`DB_USER` / `DB_PASSWORD`）で指定した単一ユーザーを使用している。将来的にロールを分離する場合の設計は以下のとおりである。

| ロール名 | 権限 | 用途 |
| :--- | :--- | :--- |
| **db_owner** | 全権限 (DDL, DML, DCL) | スキーマ変更、管理者用 |
| **etl_user** | 読み書き (SELECT, INSERT, UPDATE, DELETE, TRUNCATE) | ETL プロセス、バッチ処理用 |
| **app_user** | 読み取り専用 (SELECT), ログ書き込み | アプリケーション、API サーバー用 |
| **analyst** | 読み取り専用 (SELECT) | データ分析、アドホッククエリ用 |

```sql
CREATE ROLE etl_user WITH LOGIN PASSWORD 'secure_password';
GRANT CONNECT ON DATABASE jravan TO etl_user;
GRANT USAGE ON SCHEMA public TO etl_user;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO etl_user;
```

---

## 6. 監視とメトリクス

### 6.1 ETL メトリクス（実装済み）

`src/jvstable/orchestration/metrics.py` で、フェーズ実行ごとに以下のメトリクスを JSON 形式でログ出力する。

| メトリクス | 説明 |
|---|---|
| `record_count_by_spec` | レコード種別（RA/SE/O1 等）ごとの処理件数 |
| `elapsed_sec` | フェーズ全体の所要時間 |
| 処理レート | 秒あたりのレコード処理数 |
| ボトルネック分析 | JV-Link 読み取り時間 vs パース + DB 書き込み時間 |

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

| 画面 | パス | 機能 |
|---|---|---|
| ダッシュボード | `/` | テーブル統計（行数・サイズ・デッドタプル）、DB サマリ、ゴースト件数 |
| エラーログ | `/error-logs` | `error_logs` テーブルの閲覧・解決マーク |
| アプリケーションログ | `/logs` | ファイルログの閲覧 |
| オペレーション | `/operations` | CLI コマンドの Web 実行 |

**DB ヘルスメトリクス**（ダッシュボードで表示）:

| メトリクス | 説明 |
|---|---|
| キャッシュヒット率 | `pg_stat_user_tables` のヒープ読み取り効率 |
| 接続数比率 | 現在の接続数 / `max_connections` |
| クエリ所要時間 | `pg_stat_statements` の平均所要時間 |
| デッドタプル比率 | 各テーブルのデッドタプル割合 |

### 6.4 監視メトリクス閾値

| カテゴリ | メトリクス | 閾値 (Alert) | 対応 |
| :--- | :--- | :--- | :--- |
| **リソース** | CPU 使用率 | > 80% (5 分継続) | クエリチューニング |
| | メモリ使用率 | > 90% | メモリ割り当て増加 |
| | ディスク使用率 | > 85% | 不要ファイル削除、容量拡張 |
| **DB 性能** | アクティブ接続数 | > 80 | 接続プール設定見直し |
| | デッドロック回数 | > 1 回/時 | トランザクション順序見直し |
| | 長時間クエリ | > 30 秒 | クエリ最適化 |
| **ETL** | `error_logs` 件数 | > 0 件 (ERROR 以上) | Admin UI で確認、データ修正 |

### 6.5 データ品質監査（実装済み）

以下の CLI コマンドで定期的にデータ品質を検証する。結果は `error_logs` テーブルに記録される。

| コマンド | 検査内容 | 推奨頻度 |
|---|---|---|
| `check-integrity` | `race_entries.race_date` と `races.race_date` の一致、重複レコード検出 | 日次（夜間バッチ後） |
| `check-stubs` | 7 日以上残留するゴーストレコード（`is_stub=TRUE`）の検出 | 日次（夜間バッチ後） |

**自動化**: Windows タスクスケジューラで毎日 21:00 に `check-integrity && check-stubs` を実行する構成が推奨される（[07-startup-automation.md](../app/operations/07-startup-automation.md) 参照）。

---

## 7. 運用手順詳細

### 7.1 Docker 構成

`docker-compose.yml` で以下の 4 サービスを定義している。

| サービス | イメージ | 用途 |
|---|---|---|
| `db` | `jvstable-postgres:18.1`（カスタムビルド） | PostgreSQL 本体。`pg_partman`, `pg_cron`, `pgvector` を含む |
| `backups` | `prodrigestivill/postgres-backup-local:18` | 自動バックアップ（週次、60 日保持） |
| `pgadmin` | `dpage/pgadmin4:latest` | DB 管理 UI（ポート 5050） |
| `scraper` | `jvstable-scraper`（カスタムビルド） | Web スクレイピング（NordVPN 対応） |

**PostgreSQL の起動パラメータ**:

```
work_mem=32MB
shared_preload_libraries=pg_stat_statements,pg_cron
cron.database_name=${DB_NAME:-jvstable_db}
logging_collector=on
```

### 7.2 バックアップとリカバリ

**自動バックアップ（Docker サービス）**:

`backups` サービスが自動的に `./pgdumps/` に `.sql.gz` ファイルを保存する。

| 設定 | 環境変数 | デフォルト値 |
|---|---|---|
| スケジュール | `BACKUP_SCHEDULE` | `@weekly` |
| 保持日数 | `BACKUP_KEEP_DAYS` | `60` |
| 保存先 | — | `./pgdumps/` |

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

3. **リストア**: `./pgdumps/` 内のバックアップファイルを `zcat` で解凍し、パイプで `psql` に渡す

    ```bash
    # backups コンテナが保存したダンプからリストア
    zcat ./pgdumps/last/jvstable_db-latest.sql.gz | docker exec -i jvstable-postgres psql -U myuser -d jvstable_db

    # 特定日時のバックアップを指定する場合
    zcat ./pgdumps/daily/jvstable_db-20260208.sql.gz | docker exec -i jvstable-postgres psql -U myuser -d jvstable_db
    ```

4. **サービス再開**: 動作確認後、アプリを再開

### 7.3 バックアップ検証（リストアテスト）

バックアップの健全性を保証するため、定期的にリストアテストを実施する。

**実施頻度**: 四半期に1回（推奨）

**手順**:

1. **テスト用コンテナを起動**:

    ```bash
    # 本番とは別のコンテナでリストアテスト
    docker run --name jvstable-restore-test -e POSTGRES_USER=myuser -e POSTGRES_DB=jvstable_test -d postgres:18
    ```

2. **バックアップをリストア**:

    ```bash
    zcat ./pgdumps/last/jvstable_db-latest.sql.gz | docker exec -i jvstable-restore-test psql -U myuser -d jvstable_test
    ```

3. **検証クエリの実行**:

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

4. **テスト用コンテナを削除**:

    ```bash
    docker rm -f jvstable-restore-test
    ```

**判定基準**: テーブル数・レコード数が本番と一致し、クエリがエラーなく実行できればリストア成功とする。

### 7.4 インデックスメンテナンス

- **REINDEX**: 月次メンテナンスウィンドウ等で実行（ロックがかかるため注意）
- **VACUUM FULL**: 基本的には自動 VACUUM に任せるが、著しい肥大化時は手動実行

### 7.5 ストアドプロシージャ（init.sql で定義）

| プロシージャ / 関数 | 用途 |
|---|---|
| `refresh_pedigree_closure(p_max_generation)` | 血統クロージャテーブルの再構築（3〜5 世代） |
| `refresh_training_record_race_ids()` | `training_records.race_id` の紐付け更新（10 万件バッチ） |
| `update_updated_at_column()` | `updated_at` カラム自動更新トリガー関数 |
| `sync_race_date()` | `races.race_date` 更新時に `race_entries.race_date` を同期するトリガー関数 |
| `update_descendant_pedigree()` | 馬名変更時に子孫の血統名を伝播するトリガー関数 |
| `ensure_jockey_exists()` 等 | ゴーストレコード自動作成トリガー関数（4 種） |

### 7.5 ETL ウォーターマーク

`etl_watermarks` テーブルでフェーズごとの最終取得時刻を管理し、差分更新を実現する。

```sql
CREATE TABLE IF NOT EXISTS etl_watermarks (
    phase VARCHAR(20) NOT NULL PRIMARY KEY,
    last_fetched_at TIMESTAMP WITH TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);
```

- 初回実行時: `fromtime = "19860101000000"` で全件取得
- 2 回目以降: `etl_watermarks.last_fetched_at` を起点に差分取得
- フェーズ完了時にウォーターマークを更新

---

## 8. スキーマ変更のマイグレーション手順

**方針**: 設計ルール（database-design.mdc §16）では、**新規環境は init.sql（init-db）、既存 DB は Alembic** で役割を分けている。既存 DB にデータを残したままカラム追加等を行う場合は **Alembic** を使用する。初回適用手順・日常の適用は [operations/04-migration.md](../app/operations/04-migration.md) を参照すること。

### 8.1 マイグレーション前の準備

1. **バックアップの取得**:

   ```bash
   # backups コンテナ経由（推奨）
   docker exec jvstable-backups /backup.sh

   # または直接取得
   docker exec jvstable-postgres pg_dump -U ${DB_USER} ${DB_NAME} | gzip > backup_before_migration_$(date +%Y%m%d_%H%M%S).sql.gz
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

**トランザクション内でのロールバック**:

```sql
ROLLBACK;
```

**バックアップからの復元**:

```bash
# データベースを空の状態にする
docker exec -i jvstable-postgres psql -U myuser -d jvstable_db -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"

# マイグレーション前のバックアップから復元
zcat ./pgdumps/last/jvstable_db-latest.sql.gz | docker exec -i jvstable-postgres psql -U myuser -d jvstable_db
```

---

## 関連ドキュメント

- [14-partitions.md](14-partitions.md): パーティショニング詳細設計
- [21-indexes.md](21-indexes.md): インデックス戦略
- [11-tables-races.md](11-tables-races.md): レース系テーブル定義（パーティショニング）
- [40-etl-overview.md](40-etl-overview.md): ETL データルール・SQL パターン
- [operations/02-commands.md](../app/operations/02-commands.md): CLI コマンド一覧
- [operations/07-startup-automation.md](../app/operations/07-startup-automation.md): 自動化構成（NSSM・タスクスケジューラ）
- [operations/08-data-quality-audit.md](../app/operations/08-data-quality-audit.md): データ品質監査
