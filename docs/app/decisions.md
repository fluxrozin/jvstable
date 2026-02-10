# 重要決定の要約

JVStable の設計・実装における重要な決定事項の要約である。詳細は各仕様書・運用ガイドを参照する。

---

## 1. プロダクト・スコープ

| ID | 決定 | 詳細 |
|----|------|------|
| C01 | 初回フルロードは 10 年ずつとする | 10 年を超える期間は分割実行を推奨 |
| C02 | 受け入れ条件をチェックリスト化する | [acceptance-checklist.md](acceptance-checklist.md) 参照 |
| C03 | README + TROUBLESHOOTING で十分 | 運用手順は [operations/](operations/) に記載 |

---

## 2. アーキテクチャ・技術

| ID | 決定 | 詳細 |
|----|------|------|
| C05 | スキーマ DDL は単一 SQL ファイルで管理 | `schemas/init.sql`、init-db で読み込んで実行 |
| C06 | パーサは `parsers` パッケージでサブモジュール化済み | `races`, `masters`, `training`, `courses`, `odds`, `mining`, `breeding`, `schedule`, `speed_report` に分割。`parsers.__init__` の `parse_record` がディスパッチャ |
| C07 | 並列取得は不可 | JV-Link（COM）が並列非対応のため |
| C08 | スキーマは新規作成のみ | データ移行は行わず、初回フルロードで取り直す |
| C09 | グラフ構造は VIEW で提供する | GNN・Embedding（Node2Vec等）向けのエッジリストは分析用 VIEW（`v_graph_*_edges`）で定義し、専用テーブルは作成しない。出力は NetworkX・PyG で読み込みやすい `source_cd`, `target_cd`, `relation_type`, `weight` 形式とする |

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
| C20 | スクレイピングは拡張機能として実装済み | [extension/01-scraping-overview.md](extension/01-scraping-overview.md) 参照 |
| C21 | リトライは 3 回・指数バックオフ | 1s / 2s / 4s |
| C22 | 残留ゴースト検知は CLI サブコマンド | check-stubs で定期実行 |
| C24 | 名称管理は「最新マスタ正」方針（Current Master Policy）とする | 名称変更履歴テーブルは作成しない。一意コード（`jockey_cd` 等）で管理し、マスタの最新名称のみを正とする。ETL では UPSERT で最新化する。理由: (1) 分析・予測では「誰か」の特定が重要であり名称ラベルの履歴は不要、(2) 現在の名称で統一する方がユーザーの認知負荷が低い、(3) 日付範囲 JOIN の強制はパフォーマンスを著しく低下させる（YAGNI） |
| C25 | `code_masters` への FK 制約は設定しない | 速報系・訂正系 ETL で未知コードが出現してもロードを継続する（Fail-Soft 設計）。FK 検証が大量データロードのボトルネックになることも回避する。画面表示や検証はアプリ側の Enum と `code_masters` の同期で担保する |
| C26 | 確定値を速報値で上書きしない | 速報→速報、速報→確定、未登録→速報/確定は許可するが、確定→速報は禁止。現在の運用では過去日付に速報データを適用しないことで保証している。詳細は [../../database/40-etl-overview.md](../../database/40-etl-overview.md) セクション 3 を参照 |
| C27 | 監査証跡は対象外とする | データ更新は ETL 自動更新が主であり手動更新は想定しない。将来必要になった場合は `audit_logs` テーブル（[../../database/13-tables-auxiliary.md](../../database/13-tables-auxiliary.md) に定義済み）を活用する |

---

## 6. 実装との対応

| 決定 | 実装・参照 |
|------|----------|
| C02 | [acceptance-checklist.md](acceptance-checklist.md) |
| C05 | `schemas/init.sql`, `database.init_database_schema` |
| C06 | `parsers` パッケージ（`races`, `masters`, `training`, `courses`, `odds`, `mining`, `breeding`, `schedule`, `speed_report`）、`parsers.parse_record` |
| C09 | `schemas/views.sql`（`v_graph_*_edges`）、[../../database/31-views-graph.md](../../database/31-views-graph.md) |
| C11 | `tests/integration/test_data_loader_integration.py` |
| C12 | `tests/conftest.py`（create_test_database / drop_test_database） |
| C21 | `retry.with_retry`（delays=(1.0, 2.0, 4.0)） |
| C22 | `cli` サブコマンド `check-stubs` |
| C23 | `_build_ra_fixture` / `_build_se_fixture` |
| C24 | マスタ loaders の UPSERT（`INSERT ... ON CONFLICT DO UPDATE`） |
| C25 | [../../database/01-design-principles.md](../../database/01-design-principles.md)「コード値管理ポリシー」 |
| C26 | [../../database/40-etl-overview.md](../../database/40-etl-overview.md) セクション 3 |
| C27 | `audit_logs` テーブル（`schemas/init.sql`） |

---

## 関連ドキュメント

- プロダクト仕様: [spec/01-product.md](spec/01-product.md)
- アーキテクチャ: [spec/02-architecture.md](spec/02-architecture.md)
- 運用: [operations/](operations/)
