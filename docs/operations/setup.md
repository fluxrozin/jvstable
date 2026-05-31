# 初回セットアップ

JVStable を初めて使用する際の環境構築手順を説明する。

---

## 1. 前提条件

| 項目         | 要件                                                                                         |
| ------------ | -------------------------------------------------------------------------------------------- |
| **OS**       | Windows（JV-Link COM が Windows 専用のため）                                                 |
| **Python**   | 3.13（64bit）。JV-Link COM は C# ブリッジ（32bit）が処理するため、Python は 64bit で動作する |
| **uv**       | パッケージ管理・実行（`uv run` でコマンド実行）                                              |
| **Docker**   | PostgreSQL・pgAdmin・バックアップ・スクレイパーのコンテナ実行に必要                          |
| **JV-Link**  | データ取得時のみ必要（JRA-VAN Data Lab. SDK に含まれる）                                     |
| **.NET SDK** | 10.0 以上（C# ブリッジのビルドに必要。データ取得時のみ）                                     |

---

## 2. 依存関係のインストール

```powershell
uv sync
```

---

## 3. 環境変数の設定

`.env.example` をコピーして `.env` を作成し、必要に応じて値を変更する。

```powershell
Copy-Item .env.example .env
```

### 3.1 必須設定

| 変数          | 説明                         | 例            |
| ------------- | ---------------------------- | ------------- |
| `DB_HOST`     | PostgreSQL ホスト名または IP | `localhost`   |
| `DB_PORT`     | ポート番号                   | `5432`        |
| `DB_NAME`     | データベース名               | `jvstable_db` |
| `DB_USER`     | 接続ユーザ名                 | `myuser`      |
| `DB_PASSWORD` | 接続パスワード               | `mypassword`  |

### 3.2 オプション設定

| 変数                                        | 説明                                              | 既定値            |
| ------------------------------------------- | ------------------------------------------------- | ----------------- |
| `LOG_LEVEL`                                 | コンソール出力のログレベル                        | `INFO`            |
| `LOG_FILE_LEVEL`                            | ファイル出力のログレベル                          | `DEBUG`           |
| `JVLINK_BRIDGE_PATH`                        | C# ブリッジの実行ファイルパス（省略時は自動探索） | —                 |
| `ADMIN_UI_PORT`                             | 管理 UI のポート                                  | `8080`            |
| `PGADMIN_PORT`                              | pgAdmin のポート                                  | `5050`            |
| `PGADMIN_EMAIL`                             | pgAdmin ログイン用メール                          | `admin@localhost` |
| `PGADMIN_PASSWORD`                          | pgAdmin ログイン用パスワード                      | `admin`           |
| `BACKUP_SCHEDULE`                           | バックアップの cron 式                            | `0 4 * * 2`       |
| `BACKUP_KEEP_DAYS`                          | バックアップの保持日数                            | `60`              |
| `NORDVPN_TOKEN`                             | NordVPN アクセストークン（スクレイピング用）      | —                 |
| `NETKEIBA_USERNAME` / `NETKEIBA_PASSWORD`   | netkeiba 認証情報                                 | —                 |
| `KEIBABOOK_USERNAME` / `KEIBABOOK_PASSWORD` | 競馬ブック認証情報                                | —                 |
| `SCRAPE_SOURCE`                             | スクレイピング対象サイト                          | `all`             |
| `SCRAPE_RATE_LIMIT_SEC`                     | スクレイピングのレートリミット（秒）              | `2`               |
| `BROWSER_STORAGE_STATE_DIR`                 | ブラウザセッション永続化ディレクトリ              | `./sessions`      |

全変数の一覧は `.env.example` を参照する。

---

## 4. PostgreSQL の準備

### 4.1 Docker Compose で起動（推奨）

```powershell
# データ・ログディレクトリを作成
New-Item -ItemType Directory -Force pgdata, pglogs

# コンテナ起動（PostgreSQL + pgAdmin + バックアップ）
docker-compose up -d db pgadmin backups
```

`Dockerfile.postgres` によりカスタムイメージ（`jvstable-postgres:18.2`）がビルドされ、以下の拡張が含まれる。

| 拡張                 | 用途                        |
| -------------------- | --------------------------- |
| `pg_partman`         | パーティション自動管理      |
| `pg_cron`            | DB 内ジョブスケジューラ     |
| `pgvector`           | ベクトル類似度検索（ML 用） |
| `pg_stat_statements` | クエリ統計                  |
| `pg_trgm`            | トライグラム類似検索        |

詳細は [docker.md](docker.md) を参照する。

### 4.2 接続確認

psql や pgAdmin 等のクライアントで接続できることを確認する。

```powershell
psql -h localhost -p 5432 -U myuser -d jvstable_db
```

---

## 5. スキーマの初期化

```powershell
uv run jvstable init-db
```

- `schemas/init.sql` を読み込んで DDL を実行する
- 常に**完全初期化**（既存データは削除される）
- 既定で `schemas/seeds/code_masters.sql` を投入する
- 確認プロンプトが表示される（`-y` でスキップ可）

**オプション**:

| オプション               | 説明                                                                               |
| ------------------------ | ---------------------------------------------------------------------------------- |
| `--no-recreate-database` | DB を再作成せず、既存 DB 内の MV/VIEW/TABLE を DROP してから `init.sql` を実行する |
| `--no-seed-code-masters` | `code_masters` のシード投入をスキップする                                          |
| `-y` / `--yes`           | 確認プロンプトをスキップする                                                       |

詳細は [commands.md#1-init-db](commands.md#1-init-db) を参照する。

---

## 6. C# ブリッジのビルド（JV-Link 利用時のみ）

JV-Link からデータを取得する場合、C# ブリッジ（`jvlink-bridge/`）のビルドが必要である。

### 6.1 前提

- .NET SDK 10.0 以上がインストールされていること
- JV-Link（JRA-VAN Data Lab. SDK）がインストールされていること

### 6.2 ビルドコマンド

```powershell
# Debug 版と Release/publish 版を一括ビルド
dotnet build jvlink-bridge -c Debug && dotnet publish jvlink-bridge -c Release
```

| 構成              | 出力先                                                       | 用途                                    |
| ----------------- | ------------------------------------------------------------ | --------------------------------------- |
| Debug             | `jvlink-bridge/bin/Debug/net10.0-windows/win-x86/`           | 開発・デバッグ                          |
| Release (publish) | `jvlink-bridge/bin/Release/net10.0-windows/win-x86/publish/` | 本番実行（self-contained 単一ファイル） |

**重要**: `load-data` コマンドは Release/publish 版の `jvlink-bridge.exe` を優先して使用する。ソースを変更した場合は `dotnet publish jvlink-bridge -c Release` を忘れずに実行すること。

### 6.3 実行ファイルの探索順序

Python 側（`infra/jra_api.py`）は以下の優先順位で `jvlink-bridge.exe` を探索する。

1. 環境変数 `JVLINK_BRIDGE_PATH`（明示指定）
2. `jvlink-bridge/bin/` 配下の開発ビルド（最新を優先）
3. `jvlink-bridge/publish/` 配下の公開ビルド
4. PATH 上の `jvlink-bridge.exe`

### 6.4 動作確認

ビルド後、以下のコマンドで JV-Link への接続を確認できる。

```powershell
uv run jvstable load-data --phase masters --setup --start-date 1986-01-01 --end-date 1986-01-01
```

ログに `JV-Link 初期化完了 (via C# bridge)` と表示されればビルドおよび接続は正常である。

C# ブリッジの詳細な設計は [../etl/jvlink-bridge.md](../etl/jvlink-bridge.md) を参照する。

---

## 7. 自動化の設定（任意）

日次更新・リアルタイム取得・管理 UI を自動化するには、`installer/install.ps1` を管理者権限で実行する。

```powershell
# 管理者権限の PowerShell で実行
.\installer\install.ps1
```

以下が一括登録される（[automation.md §1.1](automation.md#11-構成推奨運用スケジュール) と同一。NAS タスクは DSM で別途設定）。

| 対象                         | 方式               | `install.ps1` 登録時刻        | 内容                          |
| ---------------------------- | ------------------ | ----------------------------- | ----------------------------- |
| admin-ui                     | NSSM サービス      | 常駐                          | 管理 UI の常駐実行            |
| JVStable-RealtimeOncePrevDay | タスクスケジューラ | 毎日 1:00                     | 前日向け `realtime --once`    |
| JVStable-RealtimeOnce        | タスクスケジューラ | 毎日 3:00, 19:30              | 当日向け `realtime --once`    |
| JVStable-Morning             | タスクスケジューラ | 毎日 7:00                     | 蓄積系データ取得              |
| JVStable-Realtime            | タスクスケジューラ | 毎日 8:00（16:45 JST で終了） | リアルタイム速報取得          |
| JVStable-RealtimeOnceNextDay | タスクスケジューラ | 毎日 17:00, 20:00, 23:20      | 翌日向け `realtime --once`    |
| JVStable-Night               | タスクスケジューラ | 毎日 20:30                    | 確定データ取得                |
| JVStable-Audit               | タスクスケジューラ | 毎日 21:30                    | 整合性チェック + ゴースト検知 |

タスクログは実行月ごとに `logs/*-month{MM}.log` へ出力する（例: `logs/load-data-month10.log`）。詳細は [automation.md §5.1](automation.md#51-ログファイル) を参照する。

---

## 8. 次のステップ

- コマンド一覧: [commands.md](commands.md)
- 運用シナリオ（初回フルロード）: [scenarios.md#1-初回構築](scenarios.md#1-初回構築)
- 自動化: [automation.md](automation.md)
- Docker 構成: [docker.md](docker.md)
