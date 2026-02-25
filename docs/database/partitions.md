# パーティション定義一覧

本ドキュメントでは、年単位パーティションを採用しているテーブルを一覧し、設計方針・pg_partman 設定・運用手順を定義する。

**パーティション DDL（CREATE TABLE ... PARTITION OF ...）の実装は `schemas/init.sql` を正本とする。** 本ドキュメントには DDL を記載せず、一覧と参照のみを記述する。

---

## 方針

- **単位**: すべて年単位（RANGE パーティション、1年1パーティション）
- **DEFAULT パーティション**: 各親テーブルに `*_default` を定義し、範囲外の値を許容する
- **管理方式**: `pg_partman` による自動管理。`init.sql` 内で `partman.create_parent()` を呼び出してパーティションセットを登録し、`pg_cron`（毎月1日 02:00 JST）で `run_maintenance_proc()` を実行して新年度パーティションを自動追加する。`pg_partman_bgw`（バックグラウンドワーカー）は使用しない
- **命名規則**: pg_partman の標準形式 `{table}_p{YYYYMMDD}`（例: `race_entries_p20220101`）
- **主キー制約**: PostgreSQL の制約により、パーティションテーブルの主キーにはパーティションキーを含める必要がある（例: `PRIMARY KEY (id, race_date)`）

---

## パーティション対象テーブル一覧

| 親テーブル             | パーティションキー | キー型      | 主キー構成          | UNIQUE 制約                                                               | 定義元                                     |
| ---------------------- | ------------------ | ----------- | ------------------- | ------------------------------------------------------------------------- | ------------------------------------------ |
| race_entries           | race_date          | DATE        | (id, race_date)     | (race_id, horse_number, race_date)                                        | [tables-races.md](tables-races.md)         |
| race_entries_extra     | race_date          | DATE        | (id, race_date)     | (race_id, horse_number, race_date)                                        | [tables-races.md](tables-races.md)         |
| odds                   | race_date          | DATE        | (id, race_date)     | (race_id, odds_type, horse_numbers, race_date)                            | [tables-odds.md](tables-odds.md)           |
| odds_win_history       | race_date          | DATE        | (id, race_date)     | (race_id, horse_number, announcement_timestamp, race_date)                | [tables-odds.md](tables-odds.md)           |
| training_records       | training_date      | DATE        | (id, training_date) | (horse_cd, training_date, training_time, course_type, training_course_cd) | [tables-auxiliary.md](tables-auxiliary.md) |
| race_entry_stats       | race_date          | DATE        | (id, race_date)     | (race_id, horse_cd, race_date)                                            | [tables-auxiliary.md](tables-auxiliary.md) |
| race_events            | happened_at        | TIMESTAMPTZ | (id, happened_at)   | —                                                                         | [tables-races.md](tables-races.md)         |
| race_entry_snapshots   | snapshot_time      | TIMESTAMPTZ | (id, snapshot_time) | (race_id, horse_number, snapshot_timing, snapshot_time)                   | [tables-races.md](tables-races.md)         |
| payouts                | race_date          | DATE        | (id, race_date)     | (race_id, payout_type, horse_numbers, race_date)                          | [tables-odds.md](tables-odds.md)           |
| race_comments_features | race_date          | DATE        | (id, race_date)     | (race_id, horse_number, target_column, race_date)                         | [tables-auxiliary.md](tables-auxiliary.md) |

### パーティションキーの型について

10 テーブルのうち 8 テーブルは `DATE` 型、2 テーブル（`race_events`, `race_entry_snapshots`）は `TIMESTAMPTZ` 型をパーティションキーとして使用している。

| キー型      | 対象テーブル                                                                                                                  | 理由                                                                                                   |
| ----------- | ----------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------ |
| DATE        | race_entries, race_entries_extra, odds, odds_win_history, payouts, training_records, race_entry_stats, race_comments_features | レース日付や調教日付は日単位の精度で十分。JV-Data のデータ構造に準拠                                   |
| TIMESTAMPTZ | race_events, race_entry_snapshots                                                                                             | イベント発生時刻・スナップショット取得時刻を秒単位で記録する必要がある。タイムスタンプが自然キーとなる |

pg_partman の年単位パーティション（`p_interval => '1 year'`）は DATE 型・TIMESTAMPTZ 型の両方を同一パラメータで正しく処理するため、運用上の問題はない。

---

## pg_partman 共通パラメータ

10テーブルのうち 9テーブルが以下の共通パラメータで `partman.create_parent()` に登録されている。

| パラメータ        | 値             | 説明                                                                                                                                                  |
| ----------------- | -------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| p_interval        | `'1 year'`     | 年単位パーティション                                                                                                                                  |
| p_premake         | `2`            | 現在年＋2年先までパーティションを事前作成する                                                                                                         |
| p_start_partition | `'1986-01-01'` | JV-Dataセットアップデータの提供開始年（1986年）からパーティションを作成する                                                                           |
| p_default_table   | `true`         | DEFAULT パーティションを作成する                                                                                                                      |
| p_jobmon          | `false`        | pg_jobmon は使用しない（dblink 経由で postgres ロールに再接続するため環境依存の問題がある。メンテナンスの成否は PostgreSQL のサーバーログで確認する） |

**例外**: `race_entry_stats` は `p_start_partition => '2004-01-01'` である。CK データの JV-Data 提供開始が 2004 年であるため。

**代表的な create_parent 呼び出し例**:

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

-- race_entry_stats（CK データ。パーティション開始: 2004年）
SELECT partman.create_parent(
    p_parent_table => 'public.race_entry_stats',
    p_control => 'race_date',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '2004-01-01',
    p_default_table => true,
    p_jobmon => false
);
```

> **設計判断**: 以前は `p_start_partition = '2020-01-01'` としていたが、JV-Data の初回セットアップ（`fromtime = "19860101000000"`）で 1986 年以降の全データをロードする運用のため、1986〜2019 年の 34 年分のデータが DEFAULT パーティションに集約されるリスクがあった。空パーティションのオーバーヘッドは無視できるため、`'1986-01-01'` に変更して全年度を適切にパーティショニングしている。

### パーティション数上限のガイドライン

- **推奨上限**: 50 パーティション以下
- **理由**: パーティション数が増加すると、プランニングオーバーヘッドが増大する
- **対策**: `enable_partition_pruning = on` を設定（PostgreSQL 18 ではデフォルト）

---

## p_start_partition について

`p_start_partition` を**省略した場合**、pg_partman は `CURRENT_TIMESTAMP` を基準にパーティションを作成する。つまり現在年と `premake` 分の未来パーティションのみ作成され、過去のパーティションは作成されない。過去データは DEFAULT パーティションに入る。

本プロジェクトでは JV-Data セットアップデータ（1986 年〜）の全件ロードが前提のため、`p_start_partition => '1986-01-01'` を明示的に指定して全年度のパーティションを事前作成している。`race_events` や `race_entry_snapshots` のようにアプリケーション運用後に初めてデータが生成されるテーブルでも、空パーティションのオーバーヘッドは無視できるため、統一的に `'1986-01-01'` を使用している。

---

## 自動メンテナンス

`pg_cron`（`init.sql` で設定済み）により、毎月 1 日 02:00 に `run_maintenance_proc()` を実行する。年単位パーティションの管理に毎日の実行は不要であり、`premake=2` で 2 年先まで作成済みのため月 1 回で十分な余裕がある。`pg_partman_bgw`（バックグラウンドワーカー）は使用しない。

**pg_cron の前提**: `shared_preload_libraries` に `pg_cron` を含め、`cron.database_name` でメイン DB を指定する必要がある（`docker-compose.yml` で設定済み）。

**メンテナンス監視**: pg_jobmon は使用しない。メンテナンスの成否は PostgreSQL のサーバーログで確認する。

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

---

## DEFAULT パーティションのデータ再配置

`p_start_partition` を省略してデータをロードした場合や、想定外の日付のデータが DEFAULT パーティションに入った場合、以下の手順で適切なパーティションに再配置できる。

**手順（partition_data_proc）**:

`partition_data_proc()` はデータを DEFAULT から適切な子パーティションに移動するプロシージャである。対象パーティションが存在しない場合は自動作成する。大量データでもバッチ処理＋中間コミットで WAL 肥大化を防ぐ。

```sql
-- race_entries の DEFAULT データを再配置
CALL partman.partition_data_proc('public.race_entries');

-- 全テーブルの DEFAULT データを一括再配置
CALL partman.partition_data_proc('public.race_entries');
CALL partman.partition_data_proc('public.race_entries_extra');
CALL partman.partition_data_proc('public.odds');
CALL partman.partition_data_proc('public.odds_win_history');
CALL partman.partition_data_proc('public.training_records');
CALL partman.partition_data_proc('public.race_entry_stats');
CALL partman.partition_data_proc('public.race_events');
CALL partman.partition_data_proc('public.race_entry_snapshots');
CALL partman.partition_data_proc('public.payouts');
CALL partman.partition_data_proc('public.race_comments_features');
```

**DEFAULT パーティションの監視**:

```sql
-- DEFAULT にデータが入っていないか定期チェック
SELECT * FROM partman.check_default();
```

`partman.check_default()` は DEFAULT パーティションにデータが存在するテーブルを返す。定期的に手動で確認するか、監視スクリプトに組み込むことを推奨する。

---

## DDL の参照先

- **実装（正本）**: [schemas/init.sql](../../schemas/init.sql) — 各親テーブル作成直後に `partman.create_parent()` を呼び出す
- **テーブル定義（カラム・制約）**: 上表の「定義元」の各ドキュメントに、親テーブルの `PARTITION BY RANGE (...)` まで記載する。パーティション子テーブルの CREATE 文は記載しない
- **拡張のインストール**: [Dockerfile.postgres](../../Dockerfile.postgres) で `postgresql-18-partman`, `postgresql-18-cron` をインストールしている

---

## 関連ドキュメント

- [indexes.md](indexes.md): パーティションテーブルのインデックス戦略
- [capacity.md](capacity.md): パーティション運用・容量計画・監視
