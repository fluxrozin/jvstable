# 重要決定の要約

JVStable の設計・実装における重要な決定事項の要約である。詳細は各仕様書・運用ガイドを参照する。

---

## 1. プロダクト・スコープ

| ID | 決定 | 詳細 |
|----|------|------|
| C01 | 初回フルロードは 5 年ずつとする | 5 年を超える期間は分割実行を推奨 |
| C02 | 受け入れ条件をチェックリスト化する | [acceptance-checklist.md](acceptance-checklist.md) 参照 |
| C03 | README + TROUBLESHOOTING で十分 | 運用手順は [operations/](operations/) に記載 |

---

## 2. アーキテクチャ・技術

| ID | 決定 | 詳細 |
|----|------|------|
| C05 | スキーマ DDL は単一 SQL ファイルで管理 | `schemas/init.sql`、init-db で読み込んで実行 |
| C06 | パーサは `parsers` パッケージでサブモジュール化済み | `races`, `masters`, `training`, `courses`, `odds`, `mining` に分割。`jv_data_parser` は `parse_record` ディスパッチャのみ |
| C07 | 並列取得は不可 | JV-Link（COM）が並列非対応のため |
| C08 | スキーマは新規作成のみ | データ移行は行わず、初回フルロードで取り直す |
| C10 | 増分は DB の水準以降のデータのみ取得 | `--incremental` で有効化 |

---

## 3. 品質・テスト

| ID | 決定 | 詳細 |
|----|------|------|
| C11 | JV-Link モックは JRAVanAPI のメソッドのみ | fixture バイト列を返す |
| C12 | 結合テストでは毎回 init-db でクリーンな状態から実行 | トランザクションロールバックは採用しない |
| C13 | CI にパフォーマンス閾値は設けない | 手動計測の目安を README 等に記載 |
| C14 | E2E は手動 | CI での自動化は行わない |
| C23 | ミニマムデータセットを定義 | RA 1 件 + SE 2 件の fixture |

---

## 4. DevOps・運用

| ID | 決定 | 詳細 |
|----|------|------|
| C15 | CI に Windows エージェントは導入しない | 実機 E2E は手動 |
| C16 | スケジュール実行は Windows タスクスケジューラ / Docker 内 cron | 運用環境に応じて選択 |
| C17 | ログはファイル出力のみ | `--log-file`（既定: `logs/jvstable.log`） |
| C18 | Secrets 管理は .env のまま | ファイル権限で保護 |

---

## 5. データ・ETL

| ID | 決定 | 詳細 |
|----|------|------|
| C19 | コース・調教は loaders に移行済み | `loaders.courses`（upsert_course）、`loaders.training`（upsert_training_record）として分離 |
| C20 | スクレイピングは将来拡張 | [extension/scraping/](extension/scraping/) 参照 |
| C21 | リトライは 3 回・指数バックオフ | 1s / 2s / 4s |
| C22 | 残留ゴースト検知は CLI サブコマンド | check-stubs で定期実行 |

---

## 6. 実装との対応

| 決定 | 実装・参照 |
|------|----------|
| C02 | [acceptance-checklist.md](acceptance-checklist.md) |
| C05 | `schemas/init.sql`, `database.init_database_schema` |
| C06 | `parsers` パッケージ（`races`, `masters`, `training`, `courses`, `odds`, `mining`）、`jv_data_parser.parse_record` |
| C11 | `tests/integration/test_data_loader_integration.py` |
| C12 | `tests/conftest.py`（create_test_database / drop_test_database） |
| C21 | `retry.with_retry`（delays=(1.0, 2.0, 4.0)） |
| C22 | `cli` サブコマンド `check-stubs` |
| C23 | `_build_ra_fixture` / `_build_se_fixture` |

---

## 関連ドキュメント

- プロダクト仕様: [spec/01-product.md](spec/01-product.md)
- アーキテクチャ: [spec/02-architecture.md](spec/02-architecture.md)
- 運用: [operations/](operations/)
