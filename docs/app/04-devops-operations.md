# DevOps・運用（DevOpsエンジニア視点）

競馬データ取得〜PostgreSQL保存アプリケーションの環境、CI/CD、デプロイ、監視、バックアップ、運用手順を定義する。[docs/database/60-capacity-operations.md](../database/60-capacity-operations.md) を参照しつつ、アプリケーション側の運用を中心に記載する。手順の詳細は [operations-guide.md](operations-guide.md) を、障害時は [TROUBLESHOOTING.md](../../TROUBLESHOOTING.md) を参照する。

---

## 1. 環境

### 1.1 環境一覧

| 環境 | 用途 | アプリ実行 | DB |
|------|------|------------|-----|
| **開発（Local）** | 開発・単体・結合テスト | Windows（JV-Link 利用時は 32bit Python）、他 OS は DB のみ利用可能 | ローカル PostgreSQL または Docker（`docker-compose up -d`） |
| **CI** | 単体・結合テスト、Lint・型チェック | GitHub Actions 等。JV-Link はモック、DB はサービスコンテナまたは conftest の自動作成（`DB_NAME_test`） | テスト用 PostgreSQL |
| **本番相当（Staging）** | リリース前の E2E・負荷確認 | Windows サーバまたは開発者 PC | NAS 上の PostgreSQL または Staging DB |
| **本番** | 定期データ取得・保存 | Windows（32bit Python）またはタスクスケジューラ | Synology NAS 上の PostgreSQL（Docker）等 |

### 1.2 前提インフラ

- **データベース**: PostgreSQL 18（設計書準拠）。ローカルでは **docker-compose.yml** で `postgres:18.1` を起動可能。接続情報は環境変数（`DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`）で指定する。テンプレートは **.env.example** をコピーして `.env` を作成する（[docs/postgresql-server.md](../postgresql-server.md) 参照）。
- **JV-Link**: Windows に JRA-VAN Data Lab. SDK の JV-Link がインストールされ、32bit Python から COM でアクセスできること。Python 版は **.python-version**（例: any-3.12-any-x86-any）に従う。
- **パッケージ管理**: **uv** を使用し、`uv sync` で依存を導入する。実行は `uv run python -m jvstable.cli` または `uv run pytest` 等で行う。

---

## 2. プロジェクト内ファイル（運用関連）

| ファイル | 用途 |
|----------|------|
| **docker-compose.yml** | PostgreSQL 18 と pgAdmin の起動。`DB_*` / `PGADMIN_*` は .env で補間。データは `./pgdata` に永続化、ログは `./logs` に出力。 |
| **.env.example** | 環境変数テンプレート。`DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `PGADMIN_PORT`, `PGADMIN_EMAIL`, `PGADMIN_PASSWORD`。本番では `.env` をリポジトリに含めない。 |
| **.gitignore** | `.env`, `logs/`, `*.log`, `pgdata/`, `.cache/` 等を除外。機密・実行時生成ファイルを Git に含めない。 |
| **pyproject.toml** | 依存関係・pytest マーカー（`integration`）・ruff/ty 等の dev ツールを定義。 |
| **operations-guide.md** | 初回セットアップ・コマンド一覧・定期実行例・関連ドキュメント。 |
| **TROUBLESHOOTING.md** | ポート重複・horse_number NOT NULL・chk_distance 違反等の対処。 |

---

## 3. CI/CD

### 3.1 継続的インテグレーション（CI）

CI 設定（例: `.github/workflows/*.yml`）はリポジトリに含まれていない場合、以下のジョブを定義することを推奨する。実行は **uv run** 経由とする。

| ジョブ | 内容 | トリガー |
|--------|------|----------|
| Lint | `uv run ruff check .` | プッシュ・PR |
| Format | `uv run ruff format --check .` | プッシュ・PR |
| 型チェック | `uv run ty check .` | プッシュ・PR |
| 単体テスト | `uv run pytest`（integration 以外、または `-m "not integration"`） | プッシュ・PR |
| 結合テスト | `uv run pytest -m integration`（テスト DB は conftest で自動作成・削除。`DB_HOST` 等で接続先を指定） | プッシュ・PR |
| カバレッジ | `uv run pytest --cov=src/jvstable --cov-report=term-missing` で閾値チェック | PR |

結合テストは PostgreSQL が利用可能な環境で実行する。未設定時は conftest の `db_engine` が Skip する。

### 3.2 デプロイ（CD）

- **方式**: 本アプリは「CLI を実行するだけ」のため、デプロイは「実行環境へのコード配置・依存インストール・スケジュール登録」とする。
- **配置**: リポジトリの clone またはアーカイブを配置し、`uv sync` で依存を導入する。
- **スケジュール**: Windows タスクスケジューラまたは cron 相当で、所定時刻に `uv run python -m jvstable.cli load-data --start-date YYYY-MM-DD --end-date YYYY-MM-DD` を実行する。初回は `init-db` を手動またはスクリプトで実行する。
- **ログ**: スケジュール実行時は `--log-file` でファイルに出力する。未指定時は既定で `logs/jvstable.log` に出力する（cli の _DEFAULT_LOG_FILE）。

---

## 4. 設定管理

| 項目 | 管理方法 |
|------|----------|
| **DB 接続** | `.env` ファイル（本番では環境変数で上書き推奨）。`.env` はリポジトリに含めず、**.env.example** をテンプレートとして提供する。`.gitignore` に `.env` を記載済み。 |
| **ログレベル** | 環境変数 **LOG_LEVEL**（DEBUG / INFO / WARNING / ERROR）で切り替え。未指定時は INFO（cli の _LOG_LEVEL）。 |
| **ログファイル** | 各コマンドの **--log-file** で出力先を指定。未指定時は `logs/jvstable.log`。 |
| **pgAdmin** | docker-compose 利用時は `.env` の `PGADMIN_PORT`, `PGADMIN_EMAIL`, `PGADMIN_PASSWORD` で指定。 |

JV-Link の AppID 等は必要に応じて環境変数または .env で指定する。未実装の場合はデフォルトのままとする。

---

## 5. 監視・ログ

| 項目 | 方針 |
|------|------|
| **アプリログ** | 標準出力および `--log-file` で指定したファイル（既定: `logs/jvstable.log`）に、日時・レベル・メッセージを出力する。構造化ログ（race_id 等）は必要に応じて拡張する。 |
| **エラーログ** | 例外・JV-Link の return_code・パース失敗をログに記録する。設計書では Fail-Soft 時に **error_logs** テーブルへ記録する方針（[docs/database/13-tables-auxiliary.md](../database/13-tables-auxiliary.md#4-error_logsエラーログ)）。実装状況に応じてアプリ側で error_logs 投入を検討する。 |
| **メトリクス** | 初版では必須としない。将来的に「取得レコード数」「所要時間」「エラー件数」を Prometheus 等に送ることを検討する。 |
| **DB 監視** | [docs/database/60-capacity-operations.md](../database/60-capacity-operations.md) に従い、接続数・WAL・ディスク使用量を監視する。アプリ側は `with engine.begin()` 等で接続リークを防ぐ。 |

---

## 6. バックアップ・リカバリ

| 項目 | 方針 |
|------|------|
| **DB バックアップ** | 日次 pg_dump および WAL アーカイブ（設計書・[60-capacity-operations.md](../database/60-capacity-operations.md) に準拠）。アプリケーションはバックアップを直接実行しない。docker-compose 利用時は `./pgdata` を別途バックアップする。 |
| **アプリ設定** | `.env` とスケジュール定義を別途バックアップする。 |
| **リカバリ** | DB はリストア後にアプリから再度 `load-data` で再投入可能（冪等・UPSERT）。必要に応じて期間を指定して再実行する。 |

---

## 7. 運用手順

### 7.1 初回セットアップ

1. リポジトリを clone / 配置する。
2. **uv** で環境を用意し、`uv sync` で依存を入れる。JV-Link 利用時は 32bit Python で venv を作成する。
3. **.env** を .env.example を元に作成し、`DB_HOST` / `DB_PORT` / `DB_NAME` / `DB_USER` / `DB_PASSWORD` を設定する。
4. PostgreSQL を起動する（`docker-compose up -d` またはローカルインストール）。[docs/postgresql-server.md](../postgresql-server.md) 参照。
5. `uv run python -m jvstable.cli init-db` を実行し、スキーマ（schemas/init.sql）を作成する。常に完全初期化（既存データは消える）。既定で code_masters のシードを投入する。シードを投入したくない場合は `--no-seed-code-masters` を付ける。
6. （オプション）code_masters.sql を更新したあと、既存DBにだけ反映する場合は `uv run python -m jvstable.cli seed-code-masters` を実行する（冪等）。詳細は [operations-guide.md](operations-guide.md) の「6.5 code_masters のシードだけ更新する」を参照。
7. （オプション）JV-Link がインストールされた Windows で `load-data` をテスト実行する。

詳細は [operations-guide.md](operations-guide.md) の「初回セットアップ」「コマンド一覧」を参照。

### 7.2 コマンド一覧（参照）

| コマンド | 説明 | 主なオプション |
|----------|------|----------------|
| **init-db** | スキーマを初期化する（常に完全初期化） | `--no-seed-code-masters`（シードを投入しない）, `--log-file` |
| **seed-code-masters** | code_masters.sql を更新したあと、既存DBにだけ反映する（冪等） | `--log-file` |
| **load-data** | 指定期間のデータを取得して保存する | `--start-date`, `--end-date`（必須）, `--courses`, `--phase`, `--setup`, `--log-file` |
| **check-stubs** | 残留ゴースト（7 日以上 is_stub=TRUE）を検知する | `--log-file` |

### 7.3 定期実行（例）

- **毎日 1 回**: 前日〜当日分のレースデータを取得する。
  - `uv run python -m jvstable.cli load-data --start-date YYYY-MM-DD --end-date YYYY-MM-DD`
- 開始日・終了日はスクリプトで計算し、タスクスケジューラから呼び出す。ログを残す場合は `--log-file logs/load.log` を付ける。
- 初回構築時は `--setup` を付けて RACE を option=4 で取得する（[operations-guide.md](operations-guide.md) 参照）。

### 7.4 障害時

| 事象 | 対応 |
|------|------|
| **JV-Link エラー** | ログで return_code を確認。ネットワーク・JV-Link 再起動・32bit Python 確認。[TROUBLESHOOTING.md](../../TROUBLESHOOTING.md) 参照。 |
| **DB 接続エラー** | `DB_HOST` / `DB_PORT` / ファイアウォール・PostgreSQL 稼働確認。 |
| **ポート 5432 重複** | `.env` で `DB_PORT=15132` 等に変更。または既存コンテナを停止・削除。[TROUBLESHOOTING.md](../../TROUBLESHOOTING.md) 参照。 |
| **ディスク不足** | DB のバックアップ・ログ削減。容量計画（capacity-operations）に従い拡張。 |
| **データ不整合** | 該当期間で `load-data` を再実行（UPSERT で上書き）。必要なら設計書のデータ品質モニタリング（check-stubs、残留ゴースト等）を実行する。 |
| **スキーマ・制約違反** | `init-db` で完全初期化のうえ `load-data` で再投入。または [TROUBLESHOOTING.md](../../TROUBLESHOOTING.md) の該当項目を参照。 |

---

## 8. セキュリティ

| 項目 | 方針 |
|------|------|
| **認証情報** | `.env` や環境変数に平文で持つ。本番では OS の権限で .env を制限する。Secrets 管理（Vault 等）は将来検討。`.gitignore` で `.env` を除外済み。 |
| **ネットワーク** | DB は NAS 内または VPN 内に限定し、必要最小限のポートのみ開放する。 |
| **依存関係** | uv で uv.lock を利用し、定期的に脆弱性チェック（`uv audit` 等）を実行する。 |

---

## 9. 検討事項（DevOps関連）

- **CI で Windows エージェントを用意するか**: JV-Link 実機テスト用。コストと必要性のトレードオフ。
- **スケジュール実行の手段**: タスクスケジューラ / cron / コンテナ内 cron / 外部スケジューラ。
- **ログの集約**: ファイル出力（`--log-file`）のみか、標準出力を Docker や systemd に渡して集約するか。

詳細は [05-considerations.md](05-considerations.md) に記載する。
