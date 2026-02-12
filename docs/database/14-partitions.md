# パーティション定義一覧

本ドキュメントでは、年単位パーティションを採用しているテーブルを一覧し、設計方針と参照先を定義する。

**パーティション DDL（CREATE TABLE ... PARTITION OF ...）の実装は `schemas/init.sql` を正本とする。** 本ドキュメントには DDL を記載せず、一覧と参照のみを記述する。

---

## 方針

- **単位**: すべて年単位（RANGE パーティション、1年1パーティション）
- **DEFAULT パーティション**: 各親テーブルに `*_default` を定義し、範囲外の値を許容する
- **管理方式**: `pg_partman` による自動管理。`init.sql` 内で `partman.create_parent()` を呼び出してパーティションセットを登録し、`pg_cron`（毎月1日 02:00 JST）で `run_maintenance_proc()` を実行して新年度パーティションを自動追加する。`pg_partman_bgw`（バックグラウンドワーカー）は使用しない
- **命名規則**: pg_partman の標準形式 `{table}_p{YYYYMMDD}`（例: `race_entries_p20220101`）
- **主キー制約**: PostgreSQL の制約により、パーティションテーブルの主キーにはパーティションキーを含める必要がある（例: `PRIMARY KEY (id, race_date)`）
- **設定詳細**: [60-capacity-operations.md](60-capacity-operations.md) §3 を参照

---

## パーティション対象テーブル一覧

| 親テーブル           | パーティションキー | キー型      | 主キー構成          | UNIQUE 制約                                                               | 定義元                                           |
| -------------------- | ------------------ | ----------- | ------------------- | ------------------------------------------------------------------------- | ------------------------------------------------ |
| race_entries         | race_date          | DATE        | (id, race_date)     | (race_id, horse_number, race_date)                                        | [11-tables-races.md](11-tables-races.md)         |
| race_entries_extra   | race_date          | DATE        | (id, race_date)     | (race_id, horse_number, race_date)                                        | [11-tables-races.md](11-tables-races.md)         |
| odds                 | race_date          | DATE        | (id, race_date)     | (race_id, odds_type, horse_numbers, race_date)                            | [12-tables-odds.md](12-tables-odds.md)           |
| odds_win_history     | race_date          | DATE        | (id, race_date)     | (race_id, horse_number, announcement_timestamp, race_date)                | [12-tables-odds.md](12-tables-odds.md)           |
| training_records     | training_date      | DATE        | (id, training_date) | (horse_cd, training_date, training_time, course_type, training_course_cd) | [13-tables-auxiliary.md](13-tables-auxiliary.md) |
| race_events          | happened_at        | TIMESTAMPTZ | (id, happened_at)   | —                                                                         | [11-tables-races.md](11-tables-races.md)         |
| race_entry_snapshots | snapshot_time      | TIMESTAMPTZ | (id, snapshot_time) | (race_id, horse_number, snapshot_timing, snapshot_time)                   | [11-tables-races.md](11-tables-races.md)         |
| payouts              | race_date          | DATE        | (id, race_date)     | (race_id, payout_type, horse_numbers, race_date)                          | [12-tables-odds.md](12-tables-odds.md)           |

### パーティションキーの型について

8 テーブルのうち 6 テーブルは `DATE` 型、2 テーブル（`race_events`, `race_entry_snapshots`）は `TIMESTAMPTZ` 型をパーティションキーとして使用している。

| キー型      | 対象テーブル                                                                        | 理由                                                                                                                                                                        |
| ----------- | ----------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| DATE        | race_entries, race_entries_extra, odds, odds_win_history, payouts, training_records | レース日付や調教日付は日単位の精度で十分。JV-Data のデータ構造に準拠                                                                                                        |
| TIMESTAMPTZ | race_events, race_entry_snapshots                                                   | イベント発生時刻・スナップショット取得時刻を秒単位で記録する必要がある。同一レースで複数のイベント / スナップショットが同日中に発生するため、タイムスタンプが自然キーとなる |

この型の違いは意図的な設計判断である。pg_partman の年単位パーティション（`p_interval => '1 year'`）は DATE 型・TIMESTAMPTZ 型の両方を同一パラメータで正しく処理するため、運用上の問題はない。

---

## pg_partman 共通パラメータ

8テーブルすべてが同一パラメータで `partman.create_parent()` に登録されている。

| パラメータ        | 値             | 説明                                                                                                                                                  |
| ----------------- | -------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| p_interval        | `'1 year'`     | 年単位パーティション                                                                                                                                  |
| p_premake         | `2`            | 現在年＋2年先までパーティションを事前作成する                                                                                                         |
| p_start_partition | `'1986-01-01'` | JV-Dataセットアップデータの提供開始年（1986年）からパーティションを作成する                                                                           |
| p_default_table   | `true`         | DEFAULT パーティションを作成する                                                                                                                      |
| p_jobmon          | `false`        | pg_jobmon は使用しない（dblink 経由で postgres ロールに再接続するため環境依存の問題がある。メンテナンスの成否は PostgreSQL のサーバーログで確認する） |

---

## 自動メンテナンス

- **pg_cron**: `init.sql` でジョブ `partman-maintenance` を登録し、毎月1日 02:00（`0 2 1 * *`）に `CALL partman.run_maintenance_proc()` を実行する。年単位パーティションの管理には月1回で十分な余裕がある
- **pg_cron の前提**: `shared_preload_libraries` に `pg_cron` を含め、`cron.database_name` でメイン DB を指定する必要がある（`docker-compose.yml` で設定済み）
- **メンテナンス監視**: pg_jobmon は使用しない。メンテナンスの成否は PostgreSQL のサーバーログで確認する

---

## DDL の参照先

- **実装（正本）**: [schemas/init.sql](../../schemas/init.sql)
  - 各親テーブル作成直後に `partman.create_parent()` を呼び出してパーティションセットを登録する
  - pg_partman が年別パーティションと `*_default` を自動作成する
- **テーブル定義（カラム・制約）**: 上表の「定義元」の各ドキュメントに、親テーブルの `PARTITION BY RANGE (...)` まで記載する。パーティション子テーブルの CREATE 文は記載しない
- **pg_partman 設定の確認**: `SELECT * FROM partman.part_config;` で全パーティションセットの設定を確認可能
- **拡張のインストール**: [Dockerfile.postgres](../../Dockerfile.postgres) で `postgresql-18-partman`, `postgresql-18-cron` をインストールしている

---

## 関連ドキュメント

- [21-indexes.md](21-indexes.md): パーティションテーブルのインデックス戦略
- [60-capacity-operations.md](60-capacity-operations.md): パーティション運用・pg_partman の設定例・DEFAULT データの再配置手順
