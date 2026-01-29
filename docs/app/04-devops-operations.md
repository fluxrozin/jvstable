# DevOps・運用（DevOpsエンジニア視点）

競馬データ取得〜PostgreSQL保存アプリケーションの環境、CI/CD、デプロイ、監視、バックアップ、運用手順を定義する。`docs/database/capacity-operations.md` を参照しつつ、アプリケーション側の運用を中心に記載する。

---

## 1. 環境

### 1.1 環境一覧

| 環境 | 用途 | アプリ実行 | DB |
|------|------|------------|-----|
| 開発（Local） | 開発・単体・結合テスト | Windows（JV-Link 利用時は 32bit Python）、他OS は DB のみ利用可能 | ローカル PostgreSQL または Docker |
| CI | 単体・結合テスト、Lint・型チェック | GitHub Actions / その他。JV-Link はモック、DB はサービスコンテナ | テスト用 PostgreSQL |
| 本番相当（Staging） | リリース前の E2E・負荷確認 | Windows サーバまたは開発者PC | NAS 上の PostgreSQL または Staging DB |
| 本番 | 定期データ取得・保存 | Windows（32bit Python）またはタスクスケジューラ | Synology NAS 上の PostgreSQL（Docker） |

### 1.2 前提インフラ

- **データベース**: PostgreSQL 18（設計書準拠）。Synology NAS では Docker で稼働。接続情報は環境変数（DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD）で指定する。
- **JV-Link**: Windows に JRA-VAN Data Lab. SDK の JV-Link がインストールされ、32bit Python から COM でアクセスできること。

---

## 2. CI/CD

### 2.1 継続的インテグレーション（CI）

| ジョブ | 内容 | トリガー |
|--------|------|----------|
| Lint | ruff check . | プッシュ・PR |
| Format | ruff format --check . | プッシュ・PR |
| 型チェック | ty check . （または pyright） | プッシュ・PR |
| 単体テスト | pytest でマーク済み unit | プッシュ・PR |
| 結合テスト | pytest でマーク済み integration（テストDB 起動） | プッシュ・PR |
| カバレッジ | pytest --cov で閾値チェック | PR |

### 2.2 デプロイ（CD）

- **方式**: 本アプリは「CLI を実行するだけ」のため、デプロイは「実行環境へのコード配置・依存インストール・スケジュール登録」とする。
- **配置**: リポジトリの clone またはアーカイブを配置し、`uv sync` または `pip install -e .` で依存を導入する。
- **スケジュール**: Windows タスクスケジューラまたは cron 相当で、所定時刻に `uv run python -m jvstable.cli load-data ...` を実行する。初回は init-db を手動またはスクリプトで実行する。

---

## 3. 設定管理

| 項目 | 管理方法 |
|------|----------|
| DB 接続 | .env ファイル（本番では環境変数で上書き推奨）。.env はリポジトリに含めず、.env.example をテンプレートとして提供する。 |
| JV-Link AppID | 環境変数または .env で指定（未指定時は UNKNOWN 等のデフォルト）。 |
| ログレベル | 環境変数（例: LOG_LEVEL=INFO）で切り替え可能とすることが望ましい。 |

---

## 4. 監視・ログ

| 項目 | 方針 |
|------|------|
| アプリログ | 標準出力またはファイルに構造化ログ（日時、レベル、メッセージ、必要に応じて race_id 等）を出力する。 |
| エラーログ | 例外・JV-Link エラーコード・パース失敗を記録し、障害調査に利用できるようにする。 |
| メトリクス | 初版では必須としない。将来的に「取得レコード数」「所要時間」「エラー件数」を Prometheus 等に送ることを検討する。 |
| DB 監視 | docs/database/capacity-operations に従い、接続数・WAL・ディスク使用量を監視する。アプリ側は接続リークを防ぐ（with engine.begin() の適切な使用）。 |

---

## 5. バックアップ・リカバリ

| 項目 | 方針 |
|------|------|
| DB バックアップ | 日次 pg_dump および WAL アーカイブ（設計書・capacity-operations に準拠）。アプリケーションはバックアップを直接実行しない。 |
| アプリ設定 | .env とスケジュール定義を別途バックアップする。 |
| リカバリ | DB はリストア後にアプリから再度 load-data で再投入可能（冪等）とする。必要に応じて期間を指定して再実行する。 |

---

## 6. 運用手順

### 6.1 初回セットアップ

1. リポジトリを clone / 配置する。
2. 32bit Python で venv を作成し、`uv sync` で依存を入れる。
3. .env を .env.example を元に作成し、DB 接続情報を設定する。
4. `uv run python -m jvstable.cli init-db` を実行し、スキーマを作成する。
5. （オプション）JV-Link がインストールされた Windows で `load-data` をテスト実行する。

### 6.2 定期実行（例）

- **毎日 1 回**: 前日〜当日分のレースデータを取得する。
  - `uv run python -m jvstable.cli load-data --start-date YYYY-MM-DD --end-date YYYY-MM-DD`
- 開始日・終了日はスクリプトで計算し、タスクスケジューラから呼び出す。

### 6.3 障害時

| 事象 | 対応 |
|------|------|
| JV-Link エラー | ログで return_code を確認。ネットワーク・JV-Link 再起動・32bit Python 確認。 |
| DB 接続エラー | DB_HOST / DB_PORT / ファイアウォール・PostgreSQL 稼働確認。 |
| ディスク不足 | DB のバックアップ・ログ削減。容量計画に従い拡張。 |
| データ不整合 | 該当期間で load-data を再実行（UPSERT で上書き）。必要なら設計書のデータ品質モニタリング（残留ゴースト等）を実行する。 |

---

## 7. セキュリティ

| 項目 | 方針 |
|------|------|
| 認証情報 | .env や環境変数に平文で持つ。本番では OS の権限で .env を制限する。Secrets 管理（Vault 等）は将来検討。 |
| ネットワーク | DB は NAS 内または VPN 内に限定し、必要最小限のポートのみ開放する。 |
| 依存関係 | uv / pip で固定バージョンを使用し、定期的に脆弱性チェック（uv audit 等）を実行する。 |

---

## 8. 検討事項（DevOps関連）

- CI で Windows エージェントを用意するか（JV-Link 実機テスト用）。コストと必要性のトレードオフ。
- スケジュール実行の手段: タスクスケジューラ / cron / コンテナ内 cron / 外部スケジューラ。
- ログの集約: ファイル出力のみか、標準出力を Docker や systemd に渡して集約するか。

詳細は [05-considerations.md](05-considerations.md) に記載する。
