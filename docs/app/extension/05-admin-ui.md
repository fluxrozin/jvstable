# 管理 UI

FastAPI + HTMX + Alpine.js による管理 UI の設計と実装を定義する。

---

## 1. 概要

### 1.1 技術スタック

| 項目                | 選定                   | 理由                                                   |
| ------------------- | ---------------------- | ------------------------------------------------------ |
| バックエンド        | FastAPI                | 型安全性、自動ドキュメント、既に依存関係に含まれている |
| インタラクティブ UI | HTMX + Alpine.js       | HTMX の軽量さを維持しつつ、Alpine.js でより柔軟な UI   |
| スタイル            | Bootstrap 5 + Bootswatch | CDN 対応、追加ビルド不要。テーマ切替で 24 種対応       |
| テンプレート        | Jinja2                 | FastAPI でも使用可能                                   |
| 本番サーバー        | uvicorn                | FastAPI 標準、既に依存関係に含まれている               |
| レイアウト          | サイドナビゲーション   | 固定サイドバー + メインコンテンツ                      |

### 1.2 技術選定の背景

Streamlit は pyarrow 依存が重く環境構築が煩雑になるため採用しなかった。FastAPI + HTMX + Alpine.js は依存が軽量で、どの Python 環境でも問題なく動作する。CSS フレームワークには Bootstrap 5（Bootswatch テーマ）を採用し、レイアウトからコンポーネントまで単一体系で管理している。

---

## 2. 機能一覧

### 2.1 ダッシュボード（/）

| 機能             | 説明                                                                 | データソース              |
| ---------------- | -------------------------------------------------------------------- | ------------------------- |
| DB 接続ステータス | 接続可否をナビゲーションバーにバッジ表示                             | DB 接続チェック           |
| DB 健康状態      | キャッシュヒット率・接続率・クエリ時間・デッドタプル率をメーター表示 | DB 統計ビュー             |
| レコード数サマリ | 主要テーブルのレコード数・サイズ・カラム数・パーティション状態       | DB クエリ                 |
| 残留ゴースト     | 7 日以上 is_stub=TRUE の件数                                         | DB クエリ                 |
| 最新ロード情報   | 直近の load-data 実行情報                                            | `logs/load_progress.json` |
| DB ヘルス        | 接続状態・テーブルサイズ Top10                                       | DB クエリ                 |

#### DB 健康状態メトリクス

3 段階のレベルに分類して表示する。

| 指標               | レベル | 説明                               | データソース            | 目安           |
| ------------------ | ------ | ---------------------------------- | ----------------------- | -------------- |
| キャッシュヒット率 | 1      | RAM をどれだけ有効活用できているか | `pg_statio_user_tables` | 95% 以上が理想 |
| 接続使用率         | 1      | 最大接続数に対する現在の接続数割合 | `pg_stat_activity`      | 70% 以下が理想 |
| デッドタプル率     | 2      | 不要データ（ゴミ）の割合           | `pg_stat_user_tables`   | 20% 以下が理想 |
| TXID Age           | 2      | トランザクション ID の消費状況     | `pg_database`           | —              |
| デッドタプル Top5  | 3      | デッドタプルが多いテーブル上位 5   | `pg_stat_user_tables`   | —              |
| 最近のオートバキューム | 3  | 直近の VACUUM 実行状況             | `pg_stat_user_tables`   | —              |

### 2.2 出馬表（/entries）

| 機能             | 説明                                                       |
| ---------------- | ---------------------------------------------------------- |
| 日付選択         | カレンダーから日付を選択（直近 30 日のレース開催日を表示） |
| レース一覧       | 指定日のレースを競馬場ごとにグループ化して表示             |
| 出走馬一覧       | レース選択で出走馬の詳細（馬名・騎手・オッズ等）を表示     |

### 2.3 データ運用（/operations）

| 機能                          | 説明                                               | オプション                                                                         |
| ----------------------------- | -------------------------------------------------- | ---------------------------------------------------------------------------------- |
| load-data 実行                | JV-Data ロードを実行                               | 期間・phase・--setup                                                               |
| check-stubs 実行              | ゴースト検知を実行                                 | —                                                                                  |
| check-integrity 実行          | DB 整合性チェックを実行                            | 期間（start_date / end_date）                                                      |
| refresh-statistics 実行       | MV 更新を実行                                      | —                                                                                  |
| refresh-derived 実行          | 派生カラム更新を実行                               | target（all/interval_days/post_pace_position_4c_ratio/post_speed_figure）・--force |
| refresh-pedigree 実行         | pedigree_closure テーブルを再構築                   | generations（3/4/5）                                                               |
| refresh-training-race-ids 実行 | training_records.race_id を推定で更新              | —                                                                                  |
| seed-code-masters 実行        | code_masters シードを投入                          | —                                                                                  |
| seed-courses 実行             | コース手入力データを反映                           | —                                                                                  |
| link-postponed 実行           | 順延レースのリンクを一括設定                       | —                                                                                  |
| apply-views 実行              | ビュー・MV 定義を作成/更新                         | —                                                                                  |
| apply-indexes 実行            | 検索用インデックスを作成                           | —                                                                                  |
| build-jvlink-bridge 実行      | C# ブリッジをビルド（Debug + Release/publish）     | —                                                                                  |
| 実行中コマンド                | 実行状態を 5 秒ごとに自動更新（UI/CLI 両方を検出） | unique/all モード切替                                                              |
| 最新ロード情報                | load_progress.json を 10 秒ごとに自動更新          | —                                                                                  |

### 2.4 ログ（/logs）

| 機能               | 説明                                                                  |
| ------------------ | --------------------------------------------------------------------- |
| ログ統計           | ログレベル別の件数（選択中のファイルに対応）                         |
| load_progress.json | 進捗ファイルの JSON 表示                                              |
| ログビューワ       | ファイル選択・レベルフィルタ・ページネーション対応、10 秒ごとに自動更新 |

### 2.5 エラーログ（/error-logs）

| 機能           | 説明                                                      |
| -------------- | --------------------------------------------------------- |
| エラーログ一覧 | error_logs テーブルの未解決・解決済み・全件をフィルタ表示 |
| 重要度フィルタ | ERROR / WARNING 等でフィルタ可能                          |
| 解決操作       | 個別のエラーログを「解決済み」に更新                      |
| サマリ         | 未解決エラーの重要度別件数                                |
| ナビバッジ     | 未解決エラー件数をナビゲーションにバッジ表示（5 秒ごと自動更新） |

### 2.6 共通機能

| 機能         | 説明                                                                          |
| ------------ | ----------------------------------------------------------------------------- |
| テーマ切替   | 24 種の Bootswatch テーマに対応。localStorage に保存し、FOUC 防止の即時適用   |
| ナビゲーション | 固定サイドバー。実行中コマンド数・未解決エラー件数をバッジ表示               |
| DB ステータス | ナビゲーションバーに DB 接続可否をリアルタイム表示                            |

---

## 3. API エンドポイント

HTMX による部分更新用の内部 API。

### 3.1 ダッシュボード

| エンドポイント          | メソッド | 説明                                          |
| ----------------------- | -------- | --------------------------------------------- |
| `/api/db-metrics`       | GET      | DB パフォーマンスメトリクス（メーター表示用） |
| `/api/record-counts`    | GET      | レコード数サマリ                              |
| `/api/ghost-stats`      | GET      | 残留ゴースト件数                              |
| `/api/load-progress`    | GET      | 最新ロード情報                                |
| `/api/db-health`        | GET      | DB ヘルス情報                                 |
| `/api/db-status-badge`  | GET      | DB 接続ステータスバッジ                       |

### 3.2 出馬表

| エンドポイント                 | メソッド | パラメータ       | 説明                   |
| ------------------------------ | -------- | ---------------- | ---------------------- |
| `/api/races-by-date`           | GET      | `date`           | 指定日のレース一覧     |
| `/api/race-entries/{race_id}`  | GET      | —                | 指定レースの出走馬一覧 |

### 3.3 データ運用

| エンドポイント                           | メソッド | パラメータ                              | 説明                          |
| ---------------------------------------- | -------- | --------------------------------------- | ----------------------------- |
| `/api/running-commands`                  | GET      | `mode`（unique/all）                    | 実行中コマンド一覧            |
| `/api/latest-run`                        | GET      | —                                       | 最新ロード情報                |
| `/operations/load-data`                  | POST     | start_date, end_date, phase, use_setup  | load-data 実行                |
| `/operations/check-stubs`                | POST     | —                                       | check-stubs 実行              |
| `/operations/check-integrity`            | POST     | integrity_start_date, integrity_end_date | check-integrity 実行          |
| `/operations/refresh-statistics`         | POST     | —                                       | refresh-statistics 実行       |
| `/operations/refresh-derived`            | POST     | target, force                           | refresh-derived 実行          |
| `/operations/refresh-pedigree`           | POST     | generations                             | refresh-pedigree 実行         |
| `/operations/refresh-training-race-ids`  | POST     | —                                       | refresh-training-race-ids 実行 |
| `/operations/seed-code-masters`          | POST     | —                                       | seed-code-masters 実行        |
| `/operations/seed-courses`               | POST     | —                                       | seed-courses 実行             |
| `/operations/link-postponed`             | POST     | —                                       | link-postponed 実行           |
| `/operations/apply-views`                | POST     | —                                       | apply-views 実行              |
| `/operations/apply-indexes`              | POST     | —                                       | apply-indexes 実行            |
| `/operations/build-jvlink-bridge`        | POST     | —                                       | jvlink-bridge ビルド実行      |

### 3.4 ログ

| エンドポイント       | メソッド | パラメータ                    | 説明                           |
| -------------------- | -------- | ----------------------------- | ------------------------------ |
| `/api/log-files`     | GET      | —                             | ログファイル一覧（JSON）       |
| `/api/logs`          | GET      | `level`, `file`, `page`, `lines` | ログエントリ（ページネーション対応） |
| `/api/log-stats`     | GET      | `file`                        | ログ統計                       |
| `/api/progress-json` | GET      | —                             | 進捗 JSON                      |

### 3.5 エラーログ

| エンドポイント                 | メソッド | パラメータ              | 説明                                 |
| ------------------------------ | -------- | ----------------------- | ------------------------------------ |
| `/api/error-logs`              | GET      | `resolved`, `severity`  | エラーログ一覧                       |
| `/api/error-logs-summary`      | GET      | —                       | 未解決エラーの重要度別サマリ         |
| `/api/error-logs-nav-badge`    | GET      | —                       | ナビゲーション用の未解決エラー件数バッジ |
| `/api/error-logs/{id}/resolve` | POST     | —                       | 指定エラーログを解決済みに更新       |

---

## 4. ディレクトリ構成

```
src/jvstable/admin_ui/
├── __init__.py
├── app.py                  # FastAPI アプリケーション
├── templates_config.py     # Jinja2 テンプレート設定
├── routes/
│   ├── __init__.py
│   ├── dashboard.py        # ダッシュボード
│   ├── entries.py          # 出馬表
│   ├── error_logs.py       # エラーログ表示・解決
│   ├── logs.py             # ログ表示
│   └── operations.py       # データ運用
├── services/
│   ├── __init__.py
│   ├── command_runner.py   # コマンド実行
│   ├── db_stats.py         # DB 統計取得
│   ├── entries.py          # 出馬表データ取得
│   └── log_reader.py       # ログファイル読み込み
└── templates/
    ├── base.html           # ベーステンプレート（テーマ切替対応）
    ├── dashboard.html
    ├── entries.html
    ├── error_logs.html
    ├── logs.html
    ├── operations.html
    └── partials/           # HTMX 部分更新用
        ├── command_result.html
        ├── db_health.html
        ├── db_metrics.html
        ├── db_status_badge.html
        ├── error_log_entries.html
        ├── error_log_summary.html
        ├── ghost_stats.html
        ├── load_progress.html
        ├── log_entries.html
        ├── log_stats.html
        ├── progress_json.html
        ├── race_entries.html
        ├── race_list.html
        ├── record_counts.html
        └── running_commands.html
```

---

## 5. 起動方法

### 5.1 環境変数

| 変数名          | デフォルト | 説明                 |
| --------------- | ---------- | -------------------- |
| `ADMIN_UI_PORT` | 8080       | 管理 UI のポート番号 |

`.env` ファイルで設定可能（`.env.example` を参照）。

### 5.2 手動起動

```powershell
uv run python -m jvstable.admin_ui.app
```

### 5.3 アクセス

ブラウザで **http://127.0.0.1:8080** にアクセスする。

---

## 6. Windows サービスによる常駐

NSSM（Non-Sucking Service Manager）によるサービス化設定は [07-startup-automation.md](../operations/07-startup-automation.md) を参照。OS 起動時に自動開始し、異常終了時は自動再起動する。`installer/install.ps1` で一括登録可能である。

---

## 7. コマンド実行の仕組み

### 7.1 バックグラウンド実行

コマンドは `subprocess.Popen` でバックグラウンド実行される。

- 同一タイプのコマンドは同時実行不可（排他制御）
- 実行状態は以下の 2 つのソースから取得:
  - **UI 起動**: メモリ上で管理（`_running_processes` 辞書）
  - **CLI 起動**: `psutil` による OS プロセス検索
- 5 秒ごとにポーリングで状態更新
- CLI から直接実行したコマンドも UI で検出可能
- `unique` モードで重複表示を抑制可能
- ナビゲーションの実行中コマンド数はメモリ内カウント（高速）で取得

### 7.2 検出対象コマンドタイプ

| タイプ                       | 説明                       |
| ---------------------------- | -------------------------- |
| `load-data`                  | JV-Data ロード             |
| `night (load-data)`          | Night タスク（ログファイル名で判別） |
| `realtime`                   | リアルタイム速報取得       |
| `check-stubs`                | ゴースト検知               |
| `check-integrity`            | DB 整合性チェック          |
| `refresh-statistics`         | MV 更新                    |
| `refresh-derived`            | 派生カラム更新             |
| `refresh-pedigree`           | 血統データ更新             |
| `refresh-training-race-ids`  | 調教レコード race_id 更新  |
| `seed-code-masters`          | code_masters シード投入    |
| `seed-courses`               | コースデータ投入           |
| `link-postponed`             | 順延レースリンク設定       |
| `scrape`                     | Web スクレイピング         |
| `build-jvlink-bridge`        | C# ブリッジビルド（UI 経由のみ） |

---

## 8. セキュリティ

| 項目         | 対策                                         |
| ------------ | -------------------------------------------- |
| ネットワーク | localhost 限定（外部からのアクセス不可）     |
| 認証         | 未実装（必要に応じてリバースプロキシで対応） |
| DB 接続      | 既存の接続情報（.env）を使用                 |

---

## 9. 依存関係

`pyproject.toml` の `dependencies` で管理。管理 UI が使用する主要パッケージは以下の通り。

| パッケージ          | 用途                                           |
| ------------------- | ---------------------------------------------- |
| `fastapi`           | Web フレームワーク                             |
| `uvicorn`           | ASGI サーバー                                  |
| `jinja2`            | テンプレートエンジン（FastAPI の Jinja2Templates で使用） |
| `psutil`            | OS プロセス検索（CLI 起動コマンドの検出）      |
| `sqlalchemy`        | DB 統計クエリ（サービス層で使用）              |

フロントエンドの CSS / JS は CDN から読み込むため、Node.js やビルドツールは不要である。

| CDN パッケージ       | バージョン | 用途                                     |
| -------------------- | ---------- | ---------------------------------------- |
| Bootstrap            | 5.x        | CSS フレームワーク（レイアウト + コンポーネント） |
| Bootswatch           | 5.x        | Bootstrap テーマ（24 種、動的切替対応）  |
| Bootstrap JS Bundle  | 5.x        | モーダル等のインタラクティブ機能         |
| HTMX                 | 1.9.10     | 部分更新                                 |
| Alpine.js            | 3.x        | クライアントサイドの軽量インタラクション |

---

## 10. スコープ外

以下の機能は管理 UI のスコープ外とし、別アプリとして分離する。

| 機能                               | 理由                                 |
| ---------------------------------- | ------------------------------------ |
| 統計分析・可視化                   | Jupyter / DBeaver / 独自アプリで実施 |
| 馬・騎手・レース検索               | DB クライアントで代替可能            |

---

## 11. 実装 SQL パターン

管理 UI のダッシュボード・統計画面で使用されている DB クエリパターンを示す。実装は `admin_ui/services/db_stats.py` にある。

### 11.1 テーブル詳細統計

`pg_class`, `pg_stat_user_tables`, `pg_attribute` を結合して1クエリで取得する。パーティション子テーブルも含めて表示する。

```sql
WITH base_tables AS (
    SELECT
        c.oid, c.relname,
        c.reltuples::bigint AS row_count,
        c.relkind = 'p' AS is_partitioned,
        pg_total_relation_size(c.oid) AS size_bytes
    FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
),
column_counts AS (
    SELECT attrelid, COUNT(*) AS cnt
    FROM pg_attribute
    WHERE attnum > 0 AND NOT attisdropped
    GROUP BY attrelid
)
SELECT
    t.relname AS table_name, t.row_count,
    COALESCE(cc.cnt, 0) AS column_count,
    pg_size_pretty(t.size_bytes) AS table_size,
    COALESCE(s.n_dead_tup, 0) AS dead_tuples,
    COALESCE(s.seq_scan, 0) AS seq_scan,
    COALESCE(s.idx_scan, 0) AS idx_scan,
    s.last_analyze, s.last_autovacuum AS last_vacuum,
    t.is_partitioned
FROM base_tables t
LEFT JOIN pg_stat_user_tables s ON s.relid = t.oid
LEFT JOIN column_counts cc ON cc.attrelid = t.oid
ORDER BY t.size_bytes DESC;
```

### 11.2 データベースサマリ

パーティション子テーブルを除外してレコード数の二重カウントを防ぐ。

```sql
WITH all_tables AS (
    SELECT c.oid, c.relname, c.reltuples, c.relkind,
        pg_total_relation_size(c.oid) AS size_bytes,
        EXISTS (SELECT 1 FROM pg_inherits i WHERE i.inhrelid = c.oid) AS is_partition_child
    FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
),
non_partition_tables AS (SELECT * FROM all_tables WHERE NOT is_partition_child),
largest AS (SELECT relname, size_bytes FROM non_partition_tables ORDER BY size_bytes DESC LIMIT 1)
SELECT
    (SELECT COUNT(*) FROM non_partition_tables) AS table_count,
    (SELECT SUM(GREATEST(reltuples, 0))::bigint FROM non_partition_tables) AS total_rows,
    (SELECT COUNT(*) FROM information_schema.columns WHERE table_schema = 'public') AS column_count,
    (SELECT COUNT(*) FROM pg_indexes WHERE schemaname = 'public') AS index_count,
    pg_size_pretty(pg_database_size(current_database())) AS db_size,
    (SELECT relname FROM largest) AS largest_table,
    (SELECT pg_size_pretty(size_bytes) FROM largest) AS largest_size;
```

### 11.3 DB パフォーマンスメトリクス

```sql
-- キャッシュヒット率
SELECT CASE WHEN sum(heap_blks_hit) + sum(heap_blks_read) = 0 THEN 100
       ELSE sum(heap_blks_hit)::numeric / (sum(heap_blks_hit) + sum(heap_blks_read)) * 100 END
FROM pg_statio_user_tables;

-- 接続率
SELECT count(*)::float / current_setting('max_connections')::float * 100,
       count(*), current_setting('max_connections')::int
FROM pg_stat_activity;

-- デッドタプル率
SELECT sum(n_dead_tup)::float / (sum(n_live_tup) + sum(n_dead_tup) + 1) * 100,
       sum(n_dead_tup), sum(n_live_tup)
FROM pg_stat_user_tables;
```

### 11.4 エラーログの取得・解決

```sql
-- 未解決エラーログの取得（フィルタリング対応）
SELECT id, process_name, error_type, severity_level,
       error_message, source_table, source_record_id,
       error_data, occurred_at, resolved_at
FROM error_logs
WHERE resolved_at IS NULL AND severity_level = :severity
ORDER BY occurred_at DESC LIMIT :limit;

-- エラーログの解決
UPDATE error_logs SET resolved_at = NOW()
WHERE id = :id AND resolved_at IS NULL;

-- 未解決件数サマリ
SELECT severity_level, COUNT(*)
FROM error_logs WHERE resolved_at IS NULL
GROUP BY severity_level;
```

---

## 12. 関連ドキュメント

- コマンド一覧: [../operations/02-commands.md](../operations/02-commands.md)
- 起動方式・自動化: [../operations/07-startup-automation.md](../operations/07-startup-automation.md)
- DevOps: [../operations/06-devops.md](../operations/06-devops.md)
- データ品質監査: [../operations/08-data-quality-audit.md](../operations/08-data-quality-audit.md)
- ETL SQL パターン: [../../database/40-etl-overview.md](../../database/40-etl-overview.md)（§7）
