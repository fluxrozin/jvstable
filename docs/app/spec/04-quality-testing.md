# 品質・テスト戦略

競馬データ取得〜PostgreSQL保存アプリケーションのテスト戦略、品質基準、検証項目、自動化方針を定義する。

---

## 1. 参照リソース

| 種別 | パス | 用途 |
|------|------|------|
| 設計書 | docs/database（00-index, 01-design-principles, 10〜13, 40-etl-overview 等） | スキーマ・命名規則・race_id 形式・ゴーストレコードの検証基準 |
| JV-Data 仕様 | docs/database/materials（JVData_Struct.cs, JVData_Specifications_*.csv） | パーサのバイト位置・フィールド長・型の正本 |

---

## 2. 品質目標

| 観点 | 目標 |
|------|------|
| **正確性** | JV-Data のバイト仕様に基づき、パース結果が設計書のフィールドと一致する。race_id は YYYYKKJJRRNN 形式 |
| **一貫性** | 同一入力で再実行した場合、DB 状態が冪等である（UPSERT） |
| **堅牢性** | 異常データ・欠損・未知コードがあっても、可能な範囲で処理を継続し、エラーを記録する（Fail-Soft） |
| **保守性** | 単体テスト・結合テストが CI で実行可能であり、リグレッションを検知できる |

---

## 3. テストピラミッド

### 3.1 単体テスト（Unit）

| 対象 | 内容 | 場所 |
|------|------|------|
| **jv_data_parser** | RECORD_ID, RA, SE, UM, KS, CH, BN, BR, CS, HC, WC, O1〜O4, HR, H1 のパース | tests/unit/test_jv_data_parser.py |
| **loaders._common** | race_id 文字列化、オッズ値変換、発表日時変換 | tests/unit/test_loaders_common.py |
| **retry** | リトライ付き実行の成功・失敗・待機の挙動 | tests/unit/test_retry.py |
| **check_stubs** | 残留ゴースト検知の出力フォーマット | tests/unit/test_check_stubs.py |
| **database** | get_db_connection_string, create_engine_from_env | tests/unit/test_database.py |
| **cli** | 引数パース、日付バリデーション | tests/unit/test_cli.py |

### 3.2 結合テスト（Integration）

| 対象 | 内容 | 場所 |
|------|------|------|
| **DataLoader + Parser + DB** | モック JV-Link から RA+SE を流し、races / race_entries に保存されることを検証 | tests/integration/test_data_loader_integration.py |
| **init-db + seed_code_masters** | スキーマ初期化後に code_masters シードを投入 | tests/integration/test_seed_code_masters_integration.py |
| **pedigree_closure** | 血統閉包の再構築 | tests/integration/test_refresh_pedigree_integration.py |

結合テストは **@pytest.mark.integration** を付与し、PostgreSQL 未設定時はスキップする。

### 3.3 E2E・手動テスト

| 対象 | 内容 |
|------|------|
| **JV-Link 実機** | Windows・32bit Python 環境で実際にデータが取得・保存されることを確認 |
| **期間指定** | 過去の特定期間で load-data を実行し、件数・代表レースの内容を DB 上で確認 |

---

## 4. 検証項目一覧

### 4.1 機能検証

| ID | 項目 | 期待結果 |
|----|------|----------|
| V01 | init-db 実行後、設計書で定義された全テーブルが存在する | schemas/init.sql のテーブルが作成されている |
| V02 | load-data で RA+SE を取得した場合、races と race_entries にレコードが増える | 冗長化（race_date）が設定されている |
| V03 | race_entries.race_date が races.date と一致する | 冗長フィールドが同期されている |
| V04 | 同一期間で load-data を 2 回実行してもレコード数が増えない | UPSERT で冪等 |
| V05 | 存在しない jockey_cd を参照する SE を投入した場合、ゴーストレコードが作成される | FK エラーにならない |

### 4.2 データ品質検証

| ID | 項目 | 期待結果 |
|----|------|----------|
| V06 | race_id の形式が YYYYKKJJRRNN（12 桁）である | 命名規則に従う |
| V07 | 事後情報フィールド（post_*）がレース確定前は NULL である | 事前・事後の分離 |
| V08 | 必須フィールド（race_id, horse_cd, horse_number）に NULL が入らない | NOT NULL 制約 |

### 4.3 エラー・異常系

| ID | 項目 | 期待結果 |
|----|------|----------|
| V09 | 不正なバイト列をパーサに渡した場合、スキップまたは None を返す | Fail-Soft |
| V10 | DB 接続失敗時、明確なエラーメッセージが表示される | 運用者が原因を特定しやすい |
| V11 | 日付形式が不正な場合、CLI がエラーを返す | バリデーション |

---

## 5. 自動化方針

| 種別 | ツール | コマンド例 |
|------|--------|------------|
| 単体・結合 | pytest | `uv run pytest` / `uv run pytest -m integration` |
| カバレッジ | pytest-cov | `uv run pytest --cov=src/jvstable --cov-report=term-missing` |
| Lint | ruff | `uv run ruff check .` |
| フォーマット | ruff | `uv run ruff format .` |
| 型チェック | ty | `uv run ty check .` |

品質サイクルの順序と推奨コマンドは `.cursor/rules/quality-cycle.mdc` に従う。

---

## 6. ミニマムデータセット

開発・CI 用に「特定 1 日分の最小限データ」を定義する。

| 項目 | 内容 |
|------|------|
| **定義場所** | `tests/integration/test_data_loader_integration.py` の `_build_ra_fixture()` / `_build_se_fixture()` |
| **構成** | RA 1 件 + SE 2 件（race_id=202505010211） |
| **用途** | CI（結合テスト）、開発（DataLoader + モック JV-Link の検証） |
| **マスタ** | SE で参照する horse_cd / jockey_cd 等はマスタに存在しないため、ゴーストレコードが自動作成される |

---

## 7. テスト環境

| 項目 | 方針 |
|------|------|
| **単体テスト** | バイト列・辞書はリポジトリ内の固定 fixture を使用 |
| **結合テスト** | 本番・開発用 DB 名（`DB_NAME`）に `_test` を付けた別 DB に接続。conftest で自動作成・削除 |
| **JV-Link** | 実機は開発環境のみ。CI では JRAVanAPI をモック |

---

## 8. 関連ドキュメント

- プロダクト仕様: [01-product.md](01-product.md)
- アーキテクチャ: [02-architecture.md](02-architecture.md)
- 受け入れチェックリスト: [../acceptance-checklist.md](../acceptance-checklist.md)
- データ品質監査: [../../database/14-data-quality-monitoring.md](../../database/14-data-quality-monitoring.md)
