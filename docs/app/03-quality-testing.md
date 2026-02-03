# 品質・テスト戦略（QAエンジニア視点）

競馬データ取得〜PostgreSQL保存アプリケーションのテスト戦略、品質基準、検証項目、自動化方針を定義する。パース・ETL・スキーマは **docs/database** の設計書および **docs/database/materials**（JV-Data 仕様）に基づいて検証する。

---

## 1. 参照リソース

| 種別 | パス | 用途 |
|------|------|------|
| 設計書 | docs/database（00-index, 01-design-principles, 02-naming-conventions, 10〜13, 20-relationships, 40-etl-overview, 13-tables-auxiliary 等） | スキーマ・命名規則・race_id 形式・事後情報（post_）・ゴーストレコード・Fail-Soft・error_logs の検証基準 |
| JV-Data 仕様 | docs/database/materials（JVData_Struct.cs, JVData_Specifications_*.csv, JVData_IF_Specifications.pdf） | パーサのバイト位置・フィールド長・型の正本。単体テストの期待値はここに準拠する。 |

パーサ実装は **JVData_Struct.cs** の 1-based 開始位置を 0-based オフセット（bSt - 1）に変換して使用する。テスト用バイト列も同仕様に合わせて作成する。

---

## 2. 品質目標

| 観点 | 目標 |
|------|------|
| **正確性** | JV-Data のバイト仕様（docs/database/materials）に基づき、パース結果が設計書のフィールドと一致すること。race_id は YYYYKKJJRRNN 形式（[02-naming-conventions.md](../database/02-naming-conventions.md)）とする。 |
| **一貫性** | 同一入力で再実行した場合、DB 状態が冪等であること（UPSERT）。[01-design-principles.md](../database/01-design-principles.md) の最新マスタ正・UPSERT 方針に準拠する。 |
| **堅牢性** | 異常データ・欠損・未知コードがあっても、可能な範囲で処理を継続し、エラーを記録すること（Fail-Soft）。[40-etl-overview.md](../database/40-etl-overview.md) および [13-tables-auxiliary.md](../database/13-tables-auxiliary.md#4-error_logsエラーログ) の error_logs を参照。マスタ参照先不在時はゴーストレコード（is_stub=TRUE）を作成する（[20-relationships.md](../database/20-relationships.md)）。 |
| **保守性** | 単体テスト・結合テストが CI で実行可能であり、リグレッションを検知できること。品質サイクル（Lint / Format / Type / Test）を `uv run` で反復する。 |

---

## 3. テストピラミッド

### 3.1 単体テスト（Unit）

| 対象 | 内容 | 優先度 | 現状 |
|------|------|--------|------|
| **jv_data_parser** | RECORD_ID, RA, SE, UM, KS, CH, BN, BR, CS, HC, WC, O1, O2, HR, H1, H6 のパース。固定バイト列を入力し、期待辞書と一致することを検証。バイト位置・長さは JVData_Struct.cs に基づく。 | 高 | tests/unit/test_jv_data_parser.py（parse_um, parse_ks, parse_ch, parse_bn, parse_br, parse_cs, parse_hc, parse_wc, parse_se, parse_record, parse_o1, parse_o2, parse_hr, parse_h1, parse_h6） |
| **マッピング・変換** | JV-Data 辞書から DB 行への変換（loaders._common: race_id 文字列化、オッズ値変換、発表日時、grade_cd 正規化）。日付形式、NULL 扱い。 | 高 | 必要に応じて loaders 配下に単体テストを追加。 |
| **retry** | リトライ付き実行の成功・失敗・待機の挙動。 | 中 | tests/unit/test_retry.py |
| **check_stubs** | 残留ゴースト検知の出力フォーマット。 | 中 | tests/unit/test_check_stubs.py |
| **database** | get_db_connection_string, create_engine_from_env（モックまたはテスト用 .env）。init_database_schema は結合テストでテスト DB に対して実行。 | 中 | 結合テストで init_database_schema を使用。 |
| **cli** | 引数パース、日付バリデーション。main の振り分けはモックで検証。 | 中 | 必要に応じて追加。 |

### 3.2 結合テスト（Integration）

| 対象 | 内容 | 優先度 | 現状 |
|------|------|--------|------|
| **DataLoader + Parser + DB** | テスト用 PostgreSQL に対して、モック JV-Link から「RA 1件 + SE 数件」を流し、races / race_entries に期待どおり保存されることを検証。 | 高 | tests/integration/test_data_loader_integration.py（test_load_race_data_ra_se_saves_races_and_race_entries） |
| **ゴーストレコード** | マスタに存在しない horse_cd / jockey_cd を参照する SE を投入し、loaders.masters により is_stub のマスタが作成され、race_entries が保存されることを検証。 | 高 | DataLoader 結合テスト内で TRUNCATE 後のクリーン状態から RA+SE を流して検証可能。明示的テストは必要に応じて追加。 |
| **冗長フィールド** | race_date, jockey_name, trainer_name が races / jockeys / trainers から sync_race_entries_redundant により正しく同期されていることを検証。 | 高 | DataLoader 結合テストで race_entries の件数・race_id 一致を検証。詳細なカラム検証は必要に応じて追加。 |
| **init-db + seed_code_masters** | スキーマ初期化後に code_masters シードを投入すると、テーブルにレコードが入ること。 | 高 | tests/integration/test_seed_code_masters_integration.py |

結合テストは **@pytest.mark.integration** を付与し、PostgreSQL 未設定時はスキップする（conftest の db_engine で Skip）。

### 3.3 E2E・手動テスト

| 対象 | 内容 |
|------|------|
| **JV-Link 実機** | Windows・32bit Python 環境で JVOpen 〜 JVGets 〜 JVClose を実行し、実際にデータが取得・保存されることを確認。 |
| **期間指定** | 過去の特定期間で load-data（--phase masters / races / odds）を実行し、件数・代表レースの内容を DB 上で確認。 |

---

## 4. 検証項目一覧

### 4.1 機能検証

| ID | 項目 | 期待結果 |
|----|------|----------|
| V01 | init-db 実行後、races, race_entries, horses, jockeys, trainers, breeders, owners, odds, code_masters 等が存在する。 | 指定 DB に schemas/init.sql のテーブルが作成されている。 |
| V02 | load-data --phase races で RA+SE を取得した場合、races と race_entries にレコードが増え、race_id が一致する。 | 冗長化（race_date）は [11-tables-races.md](../database/11-tables-races.md) に従う。 |
| V03 | load-data で RA+SE を取得した場合、race_entries.race_date が races.date と一致し、jockey_name / trainer_name が同期される。 | [20-relationships.md](../database/20-relationships.md) および loaders.races.sync_race_entries_redundant に準拠。 |
| V04 | 同一期間で load-data を 2 回実行しても、レコード数が増えず、updated_at 等が更新される（UPSERT）。 | 冪等である。 |
| V05 | 存在しない jockey_cd / horse_cd を参照する SE を投入した場合、jockeys / horses に is_stub=TRUE の行が作成され、FK エラーにならない。 | [20-relationships.md](../database/20-relationships.md) のゴーストレコードパターンに準拠。 |

### 4.2 データ品質検証

| ID | 項目 | 期待結果 |
|----|------|----------|
| V06 | race_id の形式が YYYYKKJJRRNN（netkeiba 互換 12 桁）である。 | [02-naming-conventions.md](../database/02-naming-conventions.md) に従う。 |
| V07 | 事後情報フィールド（post_final_position, post_time 等）が、レース確定前は NULL または未設定である。 | [02-naming-conventions.md](../database/02-naming-conventions.md) の事後情報プレフィックス（post_）に従う。 |
| V08 | 必須フィールド（race_id, horse_cd, horse_number 等）に NULL が入らない。 | 設計書の NOT NULL 制約を満たす。 |

### 4.3 エラー・異常系

| ID | 項目 | 期待結果 |
|----|------|----------|
| V09 | 不正なバイト列をパーサに渡した場合、例外で落ちずにスキップまたは None を返し、必要に応じて error_logs に記録される。 | Fail-Soft。[13-tables-auxiliary.md](../database/13-tables-auxiliary.md#4-error_logsエラーログ) 参照。 |
| V10 | DB 接続失敗時、明確なエラーメッセージが表示される。 | 運用者が原因を特定しやすい。 |
| V11 | 日付形式が不正（--start-date が YYYY-MM-DD でない）場合、CLI がエラーを返す。 | バリデーションが効いている。 |

---

## 5. 自動化方針

| 種別 | ツール | 実行タイミング | コマンド例 |
|------|--------|----------------|------------|
| 単体・結合 | pytest | コミット時・PR 時（CI）。 | `uv run pytest` / `uv run pytest -m integration` |
| カバレッジ | pytest-cov | CI で閾値を設定し、低下を検知。 | `uv run pytest --cov=src/jvstable --cov-report=term-missing` |
| Lint / フォーマット | ruff (check, format) | CI で必須通過。 | `uv run ruff check .` / `uv run ruff format .` |
| 型チェック | ty | CI で必須通過。 | `uv run ty check .` |
| E2E（JV-Link） | 手動または専用ジョブ | リリース前・定期。Windows エージェントが必要。 | - |

品質サイクルの順序と推奨コマンドは `.cursor/rules/quality-cycle.mdc` に従う。実行は **uv run** 経由とする。

---

## 6. テストデータ・環境

### 6.1 ミニマムデータセット（C23）

開発・CI 用に「特定 1 日分の最小限データ」を **ミニマムデータセット** として定義する。結合テストおよびローカルでの動作確認で再利用する。

| 項目 | 内容 |
|------|------|
| **定義場所** | `tests/integration/test_data_loader_integration.py` の `_build_ra_fixture()` / `_build_se_fixture(horse_number, horse_cd)` |
| **構成** | RA 1 件 + SE 2 件（race_id=202505010211） |
| **レコード数** | RA 1、SE 2（出走馬 2 頭分） |
| **日付** | race_id は 2025 年・05 競馬場・01 回・02 日・11R を表す。結合テストでは取得期間を 2025-01-29 に指定して流している。 |
| **用途** | **CI**（結合テスト）、**開発**（DataLoader + モック JV-Link の検証）、**ローカル確認**（init-db / load-data 相当の動作確認） |
| **再利用** | 同一 fixture を JVGets モックの戻り値として返し、races / race_entries に期待どおり保存されることを検証する。 |

**マスタ（UM/KS/CH/BN/BR）**: 本ミニマムではマスタレコードは取得しない。SE で参照する horse_cd / jockey_cd / trainer_cd / owner_cd はマスタに存在しないため、loaders によりゴーストレコード（is_stub=TRUE）が自動作成される。必要に応じて UM/KS/CH/BN/BR の最小 fixture をテスト内で定義し、結合テストで再利用できる。

### 6.2 テスト環境の方針

| 項目 | 方針 |
|------|------|
| **単体テスト** | バイト列・辞書はリポジトリ内の固定 fixture を使用する。パーサ用バイト列は **docs/database/materials/JVData_Struct.cs** のオフセット・長さに合わせて作成する（Shift-JIS）。 |
| **結合テスト** | 本番・開発用 DB 名（`DB_NAME`）に `_test` を付けた **別 DB** に接続する。conftest の db_engine で、テスト開始前に create_test_database()、終了後に drop_test_database() を実行する。環境変数の追加は不要。 |
| **JV-Link** | 実機は開発環境のみ。CI では JRAVanAPI をモックし、返すバイト列をテスト内で _build_ra_fixture /_build_se_fixture 等で用意する。 |

---

## 7. リグレッション防止

- **パーサの変更時**: 既存のバイト列 fixture に対する期待値テストを必ず通す。JVData_Struct.cs または JVData_Specifications_*.csv の変更時は、該当レコード種別の単体テストを更新する。
- **スキーマ変更時**: schemas/init.sql の変更に合わせ、結合テスト（init_database_schema、DataLoader）が通ることを確認する。
- **新規レコード種別追加時**: jv_data_parser に parse_* を追加し、parse_record のルーティングと単体テストを追加する。必要に応じて loaders と結合テストを拡張する。

---

## 8. 検討事項（QA関連）

- **JV-Link モックの粒度**: COM を完全にモックするか、JVGets の戻り値だけを差し替えるか。現状は JVGets の戻り値を差し替える形で DataLoader 結合テストを実装している。
- **テスト用 DB のリセット方法**: 結合テストでは init_database_schema の後に TRUNCATE でクリーンにしている。毎回 create_test_database / drop_test_database で DB 自体を再作成する方式は conftest で採用済み。
- **パフォーマンステスト**: 大量期間の load-data の所要時間・メモリ使用量を計測するか。
- **error_logs 投入**: 現行実装でパース失敗時に error_logs テーブルへ投入しているかは実装に依存する。設計書では Fail-Soft 時に error_logs に記録する方針（[40-etl-overview.md](../database/40-etl-overview.md)、[13-tables-auxiliary.md](../database/13-tables-auxiliary.md)）。

詳細は [05-considerations.md](05-considerations.md) に記載する。
