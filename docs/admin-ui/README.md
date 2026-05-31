# 管理 UI

JVStable の運用状態をブラウザから確認・操作するための管理画面の設計と実装を定義する。

---

## 1. 技術スタック

| 区分              | 技術                    | 用途                                     |
| ----------------- | ----------------------- | ---------------------------------------- |
| バックエンド      | FastAPI                 | API + テンプレートレンダリング           |
| テンプレート      | Jinja2                  | HTML テンプレートエンジン                |
| フロントエンド    | HTMX                    | 部分更新（SPA ライクな UX を軽量に実現） |
| UI フレームワーク | DaisyUI（Tailwind CSS） | スタイリング                             |
| インタラクション  | Alpine.js               | 軽量な UI ロジック                       |

実装は `src/jvstable/admin_ui/` に配置されている。`__init__.py` のモジュール説明: `JVStable 管理UI（FastAPI + HTMX + DaisyUI）`

---

## 2. 起動方法

```powershell
# 起動（既定ポート 8080）
uv run jvstable admin-ui

# ポート指定 + ホットリロード（開発用）
uv run jvstable admin-ui --port 3000 --reload

# NSSM サービスとして起動（本番）
# → operations/automation.md 参照
```

| オプション | 説明                     | 既定値                             |
| ---------- | ------------------------ | ---------------------------------- |
| `--port`   | ポート番号               | 環境変数 `ADMIN_UI_PORT` or `8080` |
| `--reload` | ホットリロード（開発用） | `false`                            |

環境変数 `ADMIN_UI_PORT`, `ADMIN_UI_RELOAD`, `ADMIN_UI_LOG_LEVEL` でも制御可能である。

---

## 3. ディレクトリ構成

```text
src/jvstable/admin_ui/
├── __init__.py               # モジュール定義
├── app.py                    # FastAPI アプリケーション（ルーター登録・ミドルウェア）
├── templates_config.py       # Jinja2Templates 設定・カスタムフィルタ
├── routes/                   # ルート定義（画面 + API）
│   ├── __init__.py
│   ├── dashboard.py          # ダッシュボード
│   ├── entries.py            # 出馬表
│   ├── error_logs.py         # エラーログ
│   ├── logs.py               # ログビューア
│   └── operations.py         # データ運用
├── services/                 # ビジネスロジック層
│   ├── __init__.py
│   ├── db_stats.py           # DB 統計・ヘルスチェック
│   ├── entries.py            # 出馬表データ取得
│   ├── command_runner.py     # CLI コマンド実行管理
│   └── log_reader.py         # ログファイル読み込み
└── templates/                # Jinja2 HTML テンプレート
```

---

## 4. 画面一覧

### 4.1 ダッシュボード（`/`）

DB の健康状態とシステムの概況を一覧表示する画面。

| API エンドポイント     | メソッド | 内容                        |
| ---------------------- | -------- | --------------------------- |
| `/`                    | GET      | ダッシュボード画面          |
| `/api/record-counts`   | GET      | テーブル統計（レコード数）  |
| `/api/ghost-stats`     | GET      | 残留ゴースト件数            |
| `/api/load-progress`   | GET      | 最新ロード進捗情報          |
| `/api/db-status-badge` | GET      | DB 接続ステータスバッジ     |
| `/api/db-health`       | GET      | DB ヘルス情報               |
| `/api/db-metrics`      | GET      | DB パフォーマンスメトリクス |

### 4.2 出馬表（`/entries`）

レース情報と出走馬の一覧を表示する画面。アコーディオンでレースを開くと HTMX で出走馬テーブルを遅延読み込みする。

**出走取消・除外の表示方針**（`services/entries.py` の `get_race_entries`）:

| モード   | 操作                       | 一覧に含める行                                                                                                           |
| -------- | -------------------------- | ------------------------------------------------------------------------------------------------------------------------ |
| 既定     | 「取消・除外馬を表示」オフ | `is_cancelled = false` かつ `exception_cd NOT IN ('1','2','3')` のみ（有効出走想定）                                     |
| 任意表示 | チェック ON                | 上記に加え取消・発走除外・競走除外（`1`〜`3`）も含む。取消行は打ち消し線とバッジ（出走取消 / 発走除外 / 競走除外）で区別 |

- DB の `race_entries` 行は削除しない（[records.md](../etl/records.md) の AV 設計と同じ）。非表示は UI クエリのみ。
- 機械学習の予測対象外とする条件は [views.md](../database/views.md) §1・[ml-features.md](../development/ml-features.md) を参照する。管理 UI の既定フィルタは `v_ml_features` の `is_cancelled` 条件と同趣旨である。
- 取消が一覧に残る場合は `realtime` または `load-data` で `exception_cd` / `is_cancelled` が未反映の可能性がある（[realtime.md](../operations/realtime.md) §4.3）。

| API エンドポイント            | メソッド | 内容                   |
| ----------------------------- | -------- | ---------------------- |
| `/entries`                    | GET      | 出馬表画面             |
| `/api/races-by-date`          | GET      | 指定日のレース一覧     |
| `/api/race-entries/{race_id}` | GET      | 指定レースの出走馬一覧 |

`/api/race-entries/{race_id}` のクエリ:

| パラメータ          | 既定  | 説明                                  |
| ------------------- | ----- | ------------------------------------- |
| `include_cancelled` | false | `1` / `true` のとき取消・除外馬も返す |

### 4.3 エラーログ（`/error-logs`）

`error_logs` テーブルに記録されたエラーの一覧・フィルタ・解決操作を行う画面。

| API エンドポイント                   | メソッド | 内容                                             |
| ------------------------------------ | -------- | ------------------------------------------------ |
| `/error-logs`                        | GET      | エラーログ一覧画面                               |
| `/api/error-logs`                    | GET      | エラーログ一覧（resolved/severity フィルタ対応） |
| `/api/error-logs-summary`            | GET      | 未解決エラーログのサマリ                         |
| `/api/error-logs-nav-badge`          | GET      | ナビゲーション用の未解決エラー件数バッジ         |
| `/api/error-logs/{error_id}/resolve` | POST     | エラーログを解決済みにする                       |

### 4.4 ログビューア（`/logs`）

アプリケーションログファイルをブラウザ上で閲覧する画面。

| API エンドポイント   | メソッド | 内容                                                      |
| -------------------- | -------- | --------------------------------------------------------- |
| `/logs`              | GET      | ログ表示画面                                              |
| `/api/log-files`     | GET      | ログファイル一覧（JSON）                                  |
| `/api/logs`          | GET      | ログエントリ（ページネーション・level/file フィルタ対応） |
| `/api/log-stats`     | GET      | ログ統計                                                  |
| `/api/progress-json` | GET      | 進捗 JSON（load_progress.json の内容）                    |

### 4.5 データ運用（`/operations`）

CLI コマンドを UI から実行する画面。実行中のコマンド状態も確認できる。

| API エンドポイント                      | メソッド | 内容                             |
| --------------------------------------- | -------- | -------------------------------- |
| `/operations`                           | GET      | データ運用画面                   |
| `/api/running-commands`                 | GET      | 実行中コマンド一覧               |
| `/api/latest-run`                       | GET      | 最新ロード情報                   |
| `/operations/load-data`                 | POST     | load-data を実行                 |
| `/operations/check-stubs`               | POST     | check-stubs を実行               |
| `/operations/refresh-statistics`        | POST     | refresh-statistics を実行        |
| `/operations/refresh-derived`           | POST     | refresh-derived を実行           |
| `/operations/refresh-pedigree`          | POST     | refresh-pedigree を実行          |
| `/operations/refresh-training-race-ids` | POST     | refresh-training-race-ids を実行 |
| `/operations/seed-code-masters`         | POST     | seed-code-masters を実行         |
| `/operations/seed-courses`              | POST     | seed-courses を実行              |
| `/operations/check-integrity`           | POST     | check-integrity を実行           |
| `/operations/link-postponed`            | POST     | link-postponed を実行            |
| `/operations/apply-views`               | POST     | apply-views を実行               |
| `/operations/apply-indexes`             | POST     | apply-indexes を実行             |
| `/operations/build-jvlink-bridge`       | POST     | jvlink-bridge を一括ビルド       |

---

## 5. サービス層

### 5.1 db_stats.py

DB 統計情報の取得とエラーログ管理を担当する。

| 関数                       | 説明                                             |
| -------------------------- | ------------------------------------------------ |
| `check_db_connection()`    | DB 接続可否を軽量にチェック                      |
| `get_record_counts()`      | 主要テーブルのレコード数を取得                   |
| `get_all_table_stats()`    | すべてのテーブルの詳細統計（パーティション対応） |
| `get_database_summary()`   | データベース全体のサマリ統計                     |
| `get_ghost_counts()`       | 残留ゴースト（7 日以上 `is_stub=TRUE`）の件数    |
| `get_db_health()`          | DB ヘルス情報                                    |
| `get_db_metrics()`         | DB 健康状態メトリクスを包括的に取得              |
| `get_load_progress()`      | `load_progress.json` の内容                      |
| `get_latest_run()`         | 最新の load-data 実行情報                        |
| `get_error_logs()`         | `error_logs` テーブルからレコードを取得          |
| `get_error_logs_summary()` | 未解決件数サマリ                                 |
| `resolve_error_log()`      | 指定レコードを解決済みにする                     |

### 5.2 entries.py

出馬表データの取得を担当する。

| 関数                    | 説明                                                             |
| ----------------------- | ---------------------------------------------------------------- |
| `get_races_by_date()`   | 指定日のレース一覧を取得                                         |
| `get_race_entries()`    | 指定レースの出走馬一覧。`include_cancelled` で取消行の除外を切替 |
| `get_exception_label()` | `exception_cd` / `is_cancelled` から出馬表用表示ラベルを返す     |
| `get_available_dates()` | レースが存在する直近の日付一覧                                   |
| `get_course_name()`     | 競馬場コード → 名称変換                                          |
| `get_track_name()`      | トラックコード → 表示名変換                                      |
| `get_weather_name()`    | 天候コード → 名称変換                                            |
| `get_condition_name()`  | トラック種別に応じた馬場状態名称                                 |

### 5.3 command_runner.py

CLI コマンドのバックグラウンド実行を管理する。

| 関数                       | 説明                                                     |
| -------------------------- | -------------------------------------------------------- |
| `get_running_commands()`   | 実行中のコマンド一覧（UI / CLI 両方）                    |
| `get_running_count_fast()` | 実行中コマンド数を高速に取得（メモリ内のみ）             |
| `is_command_running()`     | 指定タイプのコマンドが実行中か確認                       |
| `run_load_data()`          | load-data をバックグラウンド実行                         |
| `run_check_stubs()`        | check-stubs をバックグラウンド実行                       |
| （以下同様）               | refresh-statistics, refresh-derived, refresh-pedigree 等 |

コマンドは `subprocess.Popen` でバックグラウンド実行される。UI からの実行状態と CLI からの実行状態の両方を検出する。

### 5.4 log_reader.py

ログファイルの読み込みを担当する。

| 関数                   | 説明                                         |
| ---------------------- | -------------------------------------------- |
| `list_log_files()`     | `logs/` フォルダ内の `.log` ファイル一覧     |
| `read_log_page()`      | ログファイルをページネーション付きで読み込み |
| `read_progress_json()` | `load_progress.json` の内容を読み込み        |
| `get_log_stats()`      | ログファイルの統計情報                       |

---

## 6. ミドルウェア

`app.py` の `inject_global_vars` ミドルウェアにより、全リクエストに `running_commands_count`（実行中コマンド数）が注入される。テンプレート側でナビゲーションバッジ等に使用する。

---

## 7. Windows 環境対応

- `sys.stdout` / `sys.stderr` のエンコーディングを UTF-8 に設定する
- `ProactorEventLoop` のソケットシャットダウンエラー（WinError 10013, 10022）を抑制する

---

## 8. 関連ドキュメント

- 自動化（NSSM サービス）: [../operations/automation.md](../operations/automation.md)
- CLI コマンド（admin-ui）: [../operations/commands.md#20-admin-ui](../operations/commands.md#20-admin-ui)
- データ品質チェック: [../operations/data-quality.md](../operations/data-quality.md)
- リアルタイム（AV・取消反映）: [../operations/realtime.md](../operations/realtime.md) §4.3
- 異常区分コード: [../reference/codes.md](../reference/codes.md) §4.7
- ML 予測対象外: [../database/views.md](../database/views.md) §1
