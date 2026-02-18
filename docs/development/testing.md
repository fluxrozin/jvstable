# テスト戦略

JVStable のテスト戦略、品質基準、テストの分類、実行方法を定義する。

---

## 1. 品質目標

| 観点       | 目標                                                                              |
| ---------- | --------------------------------------------------------------------------------- |
| **正確性** | JV-Data のバイト仕様に基づき、パース結果が設計書のフィールドと一致する            |
| **一貫性** | 同一入力で再実行した場合、DB 状態が冪等である（UPSERT）                           |
| **堅牢性** | 異常データ・欠損・未知コードがあっても処理を継続し、エラーを記録する（Fail-Soft） |
| **保守性** | 単体テスト・結合テストが CI で実行可能であり、リグレッションを検知できる          |

---

## 2. テストピラミッド

### 2.1 単体テスト（`tests/unit/`）

DB 接続を必要とせず、設計書と実装コードの整合性を検証する。

#### パーサー

| 対象                                                                          | 場所                                                    |
| ----------------------------------------------------------------------------- | ------------------------------------------------------- |
| RA, SE, UM, KS, CH, BN, BR, CS, HC, WC, O1〜O6, HR, H1, H6 等のパース         | `test_jv_data_parser.py`                                |
| parse_um, parse_record, parse_se, parse_ra 等                                 | `test_parsers.py`                                       |
| CK パーサー（脚質・本賞金・着回数等）                                         | `test_parsers_stats.py`                                 |
| \_common, breeding, courses, mining, races, speed_report, training の分岐網羅 | `test_parsers_coverage.py`, `test_parsers_coverage2.py` |
| UM, KS, CH, BN, BR のエッジケース                                             | `test_parsers_masters_extended.py`                      |
| YS 開催スケジュールパーサー                                                   | `test_schedule_parsers.py`                              |
| WH/WE/AV/JC/TC/CC 速報系パーサー                                              | `test_speed_report_parsers.py`                          |

#### ローダー

| 対象                                                                   | 場所                                                                                                                   |
| ---------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------- |
| race_id 文字列化、オッズ値変換、発表日時変換                           | `test_loaders_common.py`                                                                                               |
| build_race_context, upsert_races_batch, sync_race_entries_redundant 等 | `test_loaders_races.py`, `test_loaders_races_extended.py`                                                              |
| \_prepare_odds_rows, upsert_odds_batch, upsert_payout_batch 等         | `test_loaders_odds.py`, `test_loaders_odds_extended.py`, `test_loaders_odds_prepare.py`, `test_loaders_odds_upsert.py` |
| race_entry_stats への CK レコード UPSERT                               | `test_loaders_stats.py`                                                                                                |
| upsert_course, update_courses_manual_columns                           | `test_loaders_courses.py`                                                                                              |
| 速報系ローダー                                                         | `test_loaders_speed_report.py`                                                                                         |
| 調教ローダー                                                           | `test_loaders_training.py`                                                                                             |
| DM/TM マイニングローダー                                               | `test_loaders_mining.py`                                                                                               |
| 繁殖馬ローダー                                                         | `test_loaders_breeding.py`                                                                                             |
| マスタローダー（horses, jockeys, trainers, owners, breeders）          | `test_loaders_masters.py`                                                                                              |
| ゴーストレコード作成                                                   | `test_loaders_stubs.py`                                                                                                |
| スケジュールローダー                                                   | `test_loaders_schedule.py`                                                                                             |

#### オーケストレーション

| 対象                                                                                  | 場所                                                                      |
| ------------------------------------------------------------------------------------- | ------------------------------------------------------------------------- |
| バッファ（race, master, odds, training, mining, breeding, courses, stats）            | `tests/unit/buffers/test_*.py`, `test_buffers_stats.py`                   |
| phase_loaders（ダンプモード）                                                         | `test_orchestration_loaders.py`, `test_orchestration_loaders_extended.py` |
| phase_loaders.stats, masters                                                          | `test_phase_loaders_stats.py`, `test_phase_loaders_masters_extended.py`   |
| ハンドラー（handle_race_record, handle_odds_record 等）                               | `test_orchestration_phases.py`, `test_orchestration_phases_extended.py`   |
| ハンドラーモジュール（breeding/course/jg/masters/mining/odds/race/schedule/training） | `test_phase_handlers_modules.py`                                          |
| record_router（should_skip_raw, route_record）                                        | `test_record_router.py`                                                   |
| ProgressManager                                                                       | `test_orchestration_progress.py`                                          |
| 整合性チェック（check_integrity）                                                     | `test_orchestration_audit.py`                                             |
| メトリクス                                                                            | `test_orchestration_metrics.py`                                           |
| 派生カラム                                                                            | `test_derived_columns.py`                                                 |
| check-stubs                                                                           | `test_check_stubs.py`                                                     |
| read_loop                                                                             | `test_read_loop_extended.py`                                              |

#### CLI・スクレイピング・インフラ・API

| 対象                                                                               | 場所                                                                                                |
| ---------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------- |
| CLI 引数パース、各サブコマンド                                                     | `test_cli.py`, `test_cli_realtime.py`, `test_cli_load_data_extended.py`, `test_cli_scrape.py`       |
| リアルタイム時系列オッズ                                                           | `test_realtime_timeseries.py`                                                                       |
| 拡張異常検知                                                                       | `test_anomaly_v2.py`                                                                                |
| スクレイピング（keibabook, netkeiba, nishida, vpn, browser, profiles, checkpoint） | `test_scraping_*.py`, `test_scraping_sites.py`, `test_profiles.py`, `test_scrape_checkpoint.py`     |
| DB 接続・エラー                                                                    | `test_database.py`, `test_database_extended.py`, `test_database_errors.py`                          |
| エラーログ記録                                                                     | `test_error_logging.py`                                                                             |
| JRA API・ダンプリーダー                                                            | `test_jra_api.py`, `test_jra_api_extended.py`, `test_dump_reader_extended.py`, `test_dump_reuse.py` |
| 設計書整合性                                                                       | `test_database_design.py`                                                                           |
| Admin UI                                                                           | `tests/unit/admin_ui/test_*.py`, `test_admin_ui.py`                                                 |
| FastAPI（realtime API）                                                            | `test_api.py`                                                                                       |
| データローダー                                                                     | `test_data_loader.py`, `test_data_loader_phases.py`, `test_data_loader_extended.py`                 |
| リトライ                                                                           | `test_retry.py`                                                                                     |

### 2.2 結合テスト（`tests/integration/`）

PostgreSQL に接続し、スキーマ・制約・トリガーの動作を検証する。すべて `@pytest.mark.integration` を付与する。

| 対象                                                   | 場所                                            |
| ------------------------------------------------------ | ----------------------------------------------- |
| スキーマ初期化（テーブル・FK・パーティション存在確認） | `test_schema_integration.py`                    |
| DataLoader + Parser + DB                               | `test_data_loader_integration.py`               |
| DataLoader スナップショット                            | `test_data_loader_snapshot.py`                  |
| UPSERT 冪等性                                          | `test_upsert_integration.py`                    |
| ゴーストレコード                                       | `test_ghost_record_integration.py`              |
| 冗長フィールド同期                                     | `test_redundant_fields_integration.py`          |
| データ品質                                             | `test_data_quality_integration.py`              |
| パース → DB                                            | `test_parse_to_db_integration.py`               |
| マスタ（UM/KS/CH/BN/BR）                               | `test_masters_integration.py`                   |
| オッズ・払戻・コースレコード                           | `test_odds_extra_integration.py`                |
| ローダー統合                                           | `test_loaders_integration.py`                   |
| 速報系（WH/WE/AV/JC/TC/CC）                            | `test_speed_report_integration.py`              |
| スケジュール・繁殖馬                                   | `test_schedule_breeding_integration.py`         |
| 調教 race_id 推定                                      | `test_refresh_training_race_ids_integration.py` |
| code_masters シード                                    | `test_seed_code_masters_integration.py`         |
| 血統閉包                                               | `test_refresh_pedigree_integration.py`          |
| check-stubs                                            | `test_check_stubs_integration.py`               |

### 2.3 E2E・手動テスト

| 対象         | 内容                                                                      |
| ------------ | ------------------------------------------------------------------------- |
| JV-Link 実機 | Windows 環境で実際にデータが取得・保存されることを確認（C# ブリッジ経由） |
| 期間指定     | 過去の特定期間で load-data を実行し、件数・代表レースの内容を DB 上で確認 |

---

## 3. データベーステスト

### 3.1 設計書駆動テスト（Design-Driven Testing）

テストコードに設計書の期待値をハードコードし、実装との乖離を自動検出する方式である。

```python
# 例: test_database_design.py
# 設計書 records.md に基づく期待値
_DESIGN_RECORD_SPEC_TO_SAVE_TARGET = {
    "RA": "races",
    "SE": "race_entries",
    ...
}
```

**原則**:

- テストの期待値には設計書のセクション番号をコメントで記載する
- 設計変更時はテストを先に更新し（テスト先行）、その後実装を修正する
- テストを黙らせる対症療法（過剰な skip/xfail）は禁止する

### 3.2 統合テストの検証対象

| 対象                                              | 参照設計書                      |
| ------------------------------------------------- | ------------------------------- |
| `init.sql` の適用、テーブル・カラムの存在確認     | `database/tables-*.md`          |
| ゴーストレコードトリガーの動作、`is_stub` フラグ  | `database/relationships.md`     |
| Upsert の動作、冗長カラム同期                     | `database/design-principles.md` |
| `refresh_training_record_race_ids()` プロシージャ | `etl/column-gap.md`             |
| 血統閉包プロシージャ                              | `database/tables-auxiliary.md`  |
| `code_masters` シードデータの投入                 | `reference/codes.md`            |
| データ品質監査クエリ                              | `operations/data-quality.md`    |
| 残留ゴースト検知                                  | `database/relationships.md`     |

---

## 4. 検証項目一覧

### 4.1 機能検証

| ID  | 項目                                                                            | 期待結果                                      |
| --- | ------------------------------------------------------------------------------- | --------------------------------------------- |
| V01 | init-db 実行後、設計書で定義された全テーブルが存在する                          | `schemas/init.sql` のテーブルが作成されている |
| V02 | load-data で RA+SE を取得した場合、races と race_entries にレコードが増える     | 冗長化（race_date）が設定されている           |
| V03 | race_entries.race_date が races.race_date と一致する                            | 冗長フィールドが同期されている                |
| V04 | 同一期間で load-data を 2 回実行してもレコード数が増えない                      | UPSERT で冪等                                 |
| V05 | 存在しない jockey_cd を参照する SE を投入した場合、ゴーストレコードが作成される | FK エラーにならない                           |

### 4.2 データ品質検証

| ID  | 項目                                                                | 期待結果         |
| --- | ------------------------------------------------------------------- | ---------------- |
| V06 | race_id の形式が YYYYMMDDJJRR（12 桁）である                        | 命名規則に従う   |
| V07 | 事後情報フィールド（post\_\*）がレース確定前は NULL である          | 事前・事後の分離 |
| V08 | 必須フィールド（race_id, horse_cd, horse_number）に NULL が入らない | NOT NULL 制約    |

### 4.3 エラー・異常系

| ID  | 項目                                                           | 期待結果                   |
| --- | -------------------------------------------------------------- | -------------------------- |
| V09 | 不正なバイト列をパーサに渡した場合、スキップまたは None を返す | Fail-Soft                  |
| V10 | DB 接続失敗時、明確なエラーメッセージが表示される              | 運用者が原因を特定しやすい |
| V11 | 日付形式が不正な場合、CLI がエラーを返す                       | バリデーション             |

---

## 5. テスト実行設定

### 5.1 pytest 設定（pyproject.toml）

```toml
[tool.pytest.ini_options]
markers = ["integration", "anyio"]
addopts = "-n auto --dist loadgroup"
```

- xdist による並列実行（`-n auto`）がデフォルトである
- `--dist loadgroup` を使用し、`@pytest.mark.xdist_group` でグループ化されたテストを同一ワーカーで実行する
- `anyio` マーカーは非同期テスト（FastAPI テストクライアント等）に使用する

### 5.2 conftest.py の共通 fixture

| fixture                  | スコープ            | 内容                                                                 |
| ------------------------ | ------------------- | -------------------------------------------------------------------- |
| `_no_file_logging`       | function（autouse） | テスト中は add_log_file_handler を無効化                             |
| `_no_real_progress_file` | function（autouse） | 進捗ファイルを一時ディレクトリにリダイレクト                         |
| `db_engine`              | session             | 結合テスト用 DB エンジン。xdist 並列時はワーカーごとに独立 DB を作成 |

### 5.3 xdist 並列時の排他制御

結合テスト（DB スキーマ初期化）は `filelock` を使用して直列化する。pg_partman によるパーティション大量作成が PostgreSQL の共有ロックテーブルを圧迫するため、同時に 1 ワーカーだけが `init_database_schema` を実行できるようにしている。

---

## 6. テスト環境

| 項目           | 方針                                                                                                                                              |
| -------------- | ------------------------------------------------------------------------------------------------------------------------------------------------- |
| **単体テスト** | バイト列・辞書はリポジトリ内の固定 fixture を使用。DB 接続不要                                                                                    |
| **結合テスト** | `DB_NAME` に `_test` を付けた別 DB に接続。xdist 並列時はワーカーごとにサフィックス（`_test_gw0` 等）を付与し、テンプレート DB からコピーして独立 |
| **JV-Link**    | 実機は開発環境のみ。CI では JRAVanAPI をモック                                                                                                    |

---

## 7. 自動化ツール

| 種別         | ツール       | コマンド例                                                   |
| ------------ | ------------ | ------------------------------------------------------------ |
| 単体・結合   | pytest       | `uv run pytest` / `uv run pytest -m integration`             |
| 並列実行     | pytest-xdist | `uv run pytest -n auto --dist loadgroup`                     |
| カバレッジ   | pytest-cov   | `uv run pytest --cov=src/jvstable --cov-report=term-missing` |
| Lint         | ruff         | `uv run ruff check .`                                        |
| フォーマット | ruff         | `uv run ruff format .`                                       |
| 型チェック   | ty           | `uv run ty check .`                                          |

品質サイクルの順序と推奨コマンドは `.cursor/rules/quality-cycle.mdc` に従う。

---

## 8. ミニマムデータセット

開発・CI 用に「特定 1 日分の最小限データ」を定義する。

| 項目     | 内容                                                                                                 |
| -------- | ---------------------------------------------------------------------------------------------------- |
| 定義場所 | `tests/integration/test_data_loader_integration.py` の `_build_ra_fixture()` / `_build_se_fixture()` |
| 構成     | RA 1 件 + SE 2 件（race_id=202505010211）                                                            |
| 用途     | CI（結合テスト）、開発（DataLoader + モック JV-Link の検証）                                         |
| マスタ   | SE で参照する horse_cd / jockey_cd 等はゴーストレコードが自動作成される                              |

---

## 9. 関連ドキュメント

- プロダクト仕様: [../overview/product.md](../overview/product.md)
- アーキテクチャ: [../overview/architecture.md](../overview/architecture.md)
- データ品質監査: [../operations/data-quality.md](../operations/data-quality.md)
- ML 特徴量: [ml-features.md](ml-features.md)
