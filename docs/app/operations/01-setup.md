# 初回セットアップ

JVStable を初めて使用する際の環境構築手順である。

---

## 1. 前提条件

| 項目 | 要件 |
|------|------|
| **Python** | 3.13（64bit）。JV-Link COM は C# ブリッジ（32bit）が処理するため、Python は 64bit で動作する |
| **uv** | パッケージ管理・実行（`uv run` でコマンド実行） |
| **PostgreSQL** | 18（Docker で稼働） |
| **JV-Link** | データ取得時のみ必要（JRA-VAN Data Lab. SDK に含まれる） |
| **.NET SDK** | 10.0 以上（C# ブリッジのビルドに必要。データ取得時のみ） |

---

## 2. PostgreSQL の準備

詳細は [09-postgresql-server.md](09-postgresql-server.md) を参照する。

### 2.1 docker-compose で起動（推奨）

```bash
# .env.example をコピーして .env を作成
cp .env.example .env
# .env を編集（DB_PASSWORD 等を必要に応じて変更）

# pgdata, pglogs ディレクトリを作成
mkdir pgdata pglogs

# コンテナ起動
docker-compose up -d
```

### 2.2 環境変数

`.env` に以下を設定する。

| 変数 | 説明 | 例 |
|------|------|-----|
| DB_HOST | ホスト名または IP | `localhost` |
| DB_PORT | ポート番号 | `5432` |
| DB_NAME | データベース名 | `jvstable_db` |
| DB_USER | 接続ユーザ名 | `myuser` |
| DB_PASSWORD | 接続パスワード | `mypassword` |

---

## 3. 依存関係のインストール

```bash
uv sync
```

JV-Link の COM 呼び出しは C# ブリッジ（32bit）が担当するため、Python は 64bit でも動作する。

---

## 4. C# ブリッジのビルド（JV-Link 利用時のみ）

JV-Link からデータを取得する場合、C# ブリッジ（`jvlink-bridge/`）のビルドが必要である。

### 4.1 前提

- .NET SDK 10.0 以上がインストールされていること
- JV-Link（JRA-VAN Data Lab. SDK）がインストールされていること

### 4.2 ビルドコマンド

```powershell
# Debug 版と Release/publish 版を一括ビルド
dotnet build jvlink-bridge -c Debug && dotnet publish jvlink-bridge -c Release
```

| 構成 | 出力先 | 用途 |
|------|--------|------|
| Debug | `jvlink-bridge/bin/Debug/net10.0-windows/win-x86/` | 開発・デバッグ |
| Release (publish) | `jvlink-bridge/bin/Release/net10.0-windows/win-x86/publish/` | 本番実行（self-contained 単一ファイル） |

**重要**: `load-data` コマンドは Release/publish 版の `jvlink-bridge.exe` を優先して使用する。ソースを変更した場合は `dotnet publish jvlink-bridge -c Release` を忘れずに実行すること。

### 4.3 実行ファイルの探索順序

Python 側（`infra/jra_api.py`）は以下の優先順位で `jvlink-bridge.exe` を探索する:

1. 環境変数 `JVLINK_BRIDGE_PATH`（明示指定）
2. `jvlink-bridge/bin/` 配下（逆順ソートのため Release が優先される）
3. `jvlink-bridge/publish/` 配下
4. PATH 上の `jvlink-bridge.exe`

### 4.4 動作確認

ビルド後、以下のコマンドで JV-Link への接続を確認できる:

```powershell
uv run python -m jvstable.cli load-data --phase masters --setup --start-date 1986-01-01 --end-date 1986-01-01
```

ログに `JV-Link 初期化完了 (via C# bridge)` と表示されればビルドおよび接続は正常である。

---

## 5. スキーマの初期化

```bash
uv run python -m jvstable.cli init-db
```

- `schemas/init.sql` を読み込んで DDL を実行する
- 常に**完全初期化**（既存データは削除される）
- 既定で `schemas/seeds/code_masters.sql` を投入する

**シードを投入しない場合**:

```bash
uv run python -m jvstable.cli init-db --no-seed-code-masters
```

---

## 6. 接続確認

psql や DBeaver 等のクライアントで接続できることを確認する。

```bash
psql -h localhost -p 5432 -U myuser -d jvstable_db
```

接続できない場合は [TROUBLESHOOTING.md](../../../TROUBLESHOOTING.md) を参照する。

---

## 7. 次のステップ

- コマンド一覧: [02-commands.md](02-commands.md)
- 運用シナリオ: [03-scenarios.md](03-scenarios.md)
- 初回フルロード: [03-scenarios.md#初回構築](03-scenarios.md#1-初回構築)
