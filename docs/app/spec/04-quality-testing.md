# 品質・テスト戦略

競馬データ取得〜PostgreSQL 保存アプリケーションのテスト戦略、品質基準、検証項目、自動化方針を定義する。

---

## 1. 参照リソース

| 種別 | パス | 用途 |
|------|------|------|
| 設計書 | docs/database（00-index, 01-design-principles, 10〜13, 40-etl-overview 等） | スキーマ・命名規則・race_id 形式・ゴーストレコードの検証基準 |
| JV-Data 仕様 | docs/references（JVData_Struct.cs, JVData_Specifications_*.csv） | パーサのバイト位置・フィールド長・型の正本 |

---

## 2. 品質目標

| 観点 | 目標 |
|------|------|
| **正確性** | JV-Data のバイト仕様に基づき、パース結果が設計書のフィールドと一致する。race_id は YYYYMMDDJJRR 形式 |
| **一貫性** | 同一入力で再実行した場合、DB 状態が冪等である（UPSERT） |
| **堅牢性** | 異常データ・欠損・未知コードがあっても、可能な範囲で処理を継続し、エラーを記録する（Fail-Soft） |
| **保守性** | 単体テスト・結合テストが CI で実行可能であり、リグレッションを検知できる |

---

## 3. テストピラミッド

### 3.1 単体テスト（Unit）

66 ファイル、以下のカテゴリに分類される。

#### パーサー

| 対象 | 内容 | 場所 |
|------|------|------|
| jv_data_parser | RA, SE, UM, KS, CH, BN, BR, CS, HC, WC, O1〜O6, HR, H1, H6 等のパース | test_jv_data_parser.py |
| parsers 全般 | parse_um, parse_record, parse_se, parse_ra 等のレコードパース | test_parsers.py |
| parsers.stats | CK パーサー（脚質・本賞金・着回数等） | test_parsers_stats.py |
| parsers カバレッジ | _common, breeding, courses, mining, races, speed_report, training の分岐網羅 | test_parsers_coverage.py, test_parsers_coverage2.py |
| parsers.masters | UM, KS, CH, BN, BR のエッジケース | test_parsers_masters_extended.py |
| parsers.schedule | YS 開催スケジュールパーサー | test_schedule_parsers.py |
| parsers.speed_report | WH/WE/AV/JC/TC/CC 速報系パーサー | test_speed_report_parsers.py |

#### ローダー

| 対象 | 内容 | 場所 |
|------|------|------|
| loaders._common | race_id 文字列化、オッズ値変換、発表日時変換 | test_loaders_common.py |
| loaders.races | build_race_context, upsert_races_batch, sync_race_entries_redundant 等 | test_loaders_races.py, test_loaders_races_extended.py |
| loaders.odds | _prepare_odds_rows, upsert_odds_batch, upsert_payout_batch, ticket_pools 等 | test_loaders_odds.py, test_loaders_odds_extended.py, test_loaders_odds_prepare.py, test_loaders_odds_upsert.py |
| loaders.stats | race_entry_stats への CK レコード UPSERT | test_loaders_stats.py |
| loaders.courses | upsert_course, update_courses_manual_columns | test_loaders_courses.py |
| loaders.speed_report | apply_wh_body_weight, apply_we_weather 等速報系ローダー | test_loaders_speed_report.py |
| loaders.training | _training_row_params, upsert_training_records_batch | test_loaders_training.py |
| loaders.mining | DM/TM パラメータ構築、upsert_dm/tm_mining_predictions_batch | test_loaders_mining.py |
| loaders.breeding | upsert_breeding_horse, upsert_breeding_horses_batch | test_loaders_breeding.py |
| loaders.masters | horses, jockeys, trainers, owners, breeders の upsert | test_loaders_masters.py |
| loaders.masters.stubs | ゴーストレコード作成（ensure_stub_masters_for_race_entries） | test_loaders_stubs.py |
| loaders.schedule | apply_ys_schedule, _apply_graded_races | test_loaders_schedule.py |

#### CLI

| 対象 | 内容 | 場所 |
|------|------|------|
| cli | 引数パース、日付バリデーション、各サブコマンド呼び出し | test_cli.py |
| cli.realtime | should_fetch, detect_anomaly, get_races_for_date, save_snapshot 等 | test_cli_realtime.py |
| cli.load_data | フェーズスキップ、依存チェック、例外処理 | test_cli_load_data_extended.py |
| cli.scrape | サイト設定構築、netkeiba/keibabook/nishida からのデータ収集・DB 保存 | test_cli_scrape.py |

#### オーケストレーション

| 対象 | 内容 | 場所 |
|------|------|------|
| orchestration.buffers.stats | StatsBuffer の初期化・add・flush・commit・close | test_buffers_stats.py |
| orchestration.phase_loaders | load_masters_phase, load_races_phase 等（ダンプモード） | test_orchestration_loaders.py, test_orchestration_loaders_extended.py |
| orchestration.phase_loaders.stats | _dump_stats_stream, load_stats_phase | test_phase_loaders_stats.py |
| orchestration.phase_loaders.masters | make_dump_path, load_masters_phase | test_phase_loaders_masters_extended.py |
| orchestration.phases | handle_race_record, handle_odds_record 等各ハンドラー | test_orchestration_phases.py, test_orchestration_phases_extended.py |
| orchestration.phases（モジュール） | breeding/course/jg/masters/mining/odds/race/schedule/training ハンドラー | test_phase_handlers_modules.py |
| orchestration.record_router | should_skip_raw, should_skip_parsed, route_record | test_record_router.py |
| orchestration.progress | ProgressManager, purge_stale_entries, reset_all_progress | test_orchestration_progress.py |
| orchestration.audit | check_integrity（整合性チェック各項目） | test_orchestration_audit.py |
| orchestration.metrics | format_elapsed, emit_phase_metrics, MetricsCollector | test_orchestration_metrics.py |
| orchestration.derived_columns | update_interval_days, update_post_pace_position_4c_ratio 等 | test_derived_columns.py |
| orchestration.check_stubs | run_check_stubs, format_check_stubs_output | test_check_stubs.py |
| orchestration.read_loop | log_file_progress, skip_to_resume_point, run_read_loop | test_read_loop_extended.py |

#### スクレイピング

| 対象 | 内容 | 場所 |
|------|------|------|
| scraping.sites.keibabook | 談話パーサー、調教パーサー、SVG 評価記号、KeibabookScraper | test_scraping_keibabook.py |
| scraping.sites.netkeiba | NetkeibaCredentials, LoginResult, RaceNameEntry, NetkeibaScraper | test_scraping_netkeiba.py |
| scraping.sites.nishida | NishidaScraper, SpeedFigureEntry, レース検証、パーサー | test_scraping_nishida.py |
| scraping.sites（共通） | keibabook/nishida の共通機能 | test_scraping_sites.py |
| scraping.checkpoint | ScrapeCheckpoint の書き出し・読み込み | test_scrape_checkpoint.py |
| scraping.vpn | NordVPNManager, VPNStatus | test_scraping_vpn.py |
| scraping.browser | BrowserConfig, BrowserManager, take_screenshot | test_scraping_browser.py |
| scraping.profiles | SiteProfile, Referrer プール, 指紋選択 | test_profiles.py |

#### DB・インフラ

| 対象 | 内容 | 場所 |
|------|------|------|
| infra.database | get_db_connection_string, create_engine_from_env, refresh_pedigree_closure | test_database.py, test_database_extended.py |
| infra.database（エラー系） | DB 接続エラー時の挙動 | test_database_errors.py |
| infra.jra_api | C# ブリッジモック、_find_bridge_exe, dump_data, jv_read | test_jra_api.py, test_jra_api_extended.py |
| infra.dump_reader | DumpFileIterator, is_dump_complete, result_from_dump_file | test_dump_reader_extended.py, test_dump_reuse.py |
| infra.error_logging | log_etl_error, log_etl_error_batch | test_error_logging.py |
| 設計書整合性 | docs/database 設計書と実装の整合性チェック | test_database_design.py |

#### API・その他

| 対象 | 内容 | 場所 |
|------|------|------|
| api | FastAPI の /health, /realtime/dataspecs, /realtime/race, /realtime/kaisai | test_api.py |
| admin_ui | log_reader, CommandRunner, DbStats | test_admin_ui.py |
| data_loader | DataLoader の初期化・フェーズ分岐・レジューム・EOF・エラー | test_data_loader.py, test_data_loader_phases.py, test_data_loader_extended.py |
| core.retry | with_retry の成功・失敗・待機 | test_retry.py |

### 3.2 結合テスト（Integration）

17 ファイル。すべて **@pytest.mark.integration** を付与し、PostgreSQL 未設定時はスキップする。

| 対象 | 内容 | 場所 |
|------|------|------|
| スキーマ初期化 | テーブル・FK・パーティション存在確認 | test_schema_integration.py |
| DataLoader + Parser + DB | モック JV-Link から RA+SE を流し、races / race_entries に保存 | test_data_loader_integration.py |
| DataLoader スナップショット | load_race_data 出力のゴールデンテスト | test_data_loader_snapshot.py |
| UPSERT 冪等性 | レース・出走馬の重複なし保存 | test_upsert_integration.py |
| ゴーストレコード | is_stub 自動作成・後続データでの上書き | test_ghost_record_integration.py |
| 冗長フィールド | race_entries の race_date / jockey_name 等の同期 | test_redundant_fields_integration.py |
| データ品質 | 事後情報（post_*）が確定前に NULL、NOT NULL 制約 | test_data_quality_integration.py |
| パース→DB | バイト列パース〜DB 保存のエンドツーエンド | test_parse_to_db_integration.py |
| マスタ | UM/KS/CH/BN/BR ローダーの結合テスト | test_masters_integration.py |
| オッズ・払戻 | O5/O6/H1/H6/RC/JG の追加オッズ・払戻・コースレコード | test_odds_extra_integration.py |
| ローダー統合 | オッズ/コース/調教/マイニング各ローダー | test_loaders_integration.py |
| 速報系 | WH/WE/AV/JC/TC/CC ローダー | test_speed_report_integration.py |
| スケジュール・繁殖馬 | YS/HN ローダー | test_schedule_breeding_integration.py |
| 調教 race_id 推定 | training_records.race_id 推定更新 | test_refresh_training_race_ids_integration.py |
| code_masters シード | init-db 後に seed_code_masters | test_seed_code_masters_integration.py |
| 血統閉包 | pedigree_closure 再構築 | test_refresh_pedigree_integration.py |
| check-stubs | 残留ゴースト検知コマンド | test_check_stubs_integration.py |

### 3.3 E2E・手動テスト

| 対象 | 内容 |
|------|------|
| **JV-Link 実機** | Windows 環境で実際にデータが取得・保存されることを確認（C# ブリッジ経由） |
| **期間指定** | 過去の特定期間で load-data を実行し、件数・代表レースの内容を DB 上で確認 |

---

## 4. 検証項目一覧

### 4.1 機能検証

| ID | 項目 | 期待結果 |
|----|------|----------|
| V01 | init-db 実行後、設計書で定義された全テーブルが存在する | schemas/init.sql のテーブルが作成されている |
| V02 | load-data で RA+SE を取得した場合、races と race_entries にレコードが増える | 冗長化（race_date）が設定されている |
| V03 | race_entries.race_date が races.race_date と一致する | 冗長フィールドが同期されている |
| V04 | 同一期間で load-data を 2 回実行してもレコード数が増えない | UPSERT で冪等 |
| V05 | 存在しない jockey_cd を参照する SE を投入した場合、ゴーストレコードが作成される | FK エラーにならない |

### 4.2 データ品質検証

| ID | 項目 | 期待結果 |
|----|------|----------|
| V06 | race_id の形式が YYYYMMDDJJRR（12 桁）である | 命名規則に従う |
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
| 並列実行 | pytest-xdist | `uv run pytest -n auto --dist worksteal`（pyproject.toml の既定値） |
| カバレッジ | pytest-cov | `uv run pytest --cov=src/jvstable --cov-report=term-missing` |
| Lint | ruff | `uv run ruff check .` |
| フォーマット | ruff | `uv run ruff format .` |
| 型チェック | ty | `uv run ty check .` |

品質サイクルの順序と推奨コマンドは `.cursor/rules/quality-cycle.mdc` に従う。

---

## 6. テスト実行設定

### 6.1 pytest 設定（pyproject.toml）

```toml
[tool.pytest.ini_options]
markers = ["integration"]
addopts = "-n auto --dist worksteal"
```

- xdist による並列実行（`-n auto`）がデフォルトである
- `WorkStealingScheduling` を使用し、テスト実行時間のばらつきを吸収する

### 6.2 conftest.py の共通 fixture

| fixture | スコープ | 内容 |
|---------|---------|------|
| `_no_file_logging` | function（autouse） | テスト中は add_log_file_handler を無効化し、本番ログファイルへの書き込みを防ぐ |
| `_no_real_progress_file` | function（autouse） | 進捗ファイルを一時ディレクトリにリダイレクトする |
| `db_engine` | session | 結合テスト用 DB エンジン。xdist 並列時はテンプレート DB 方式でワーカーごとに独立した DB を作成する |

### 6.3 xdist 並列時の排他制御

結合テスト（DB スキーマ初期化）は `filelock` を使用して直列化する。pg_partman によるパーティション大量作成が PostgreSQL の共有ロックテーブルを圧迫するため、同時に 1 ワーカーだけが init_database_schema を実行できるようにしている。

---

## 7. ミニマムデータセット

開発・CI 用に「特定 1 日分の最小限データ」を定義する。

| 項目 | 内容 |
|------|------|
| **定義場所** | `tests/integration/test_data_loader_integration.py` の `_build_ra_fixture()` / `_build_se_fixture()` |
| **構成** | RA 1 件 + SE 2 件（race_id=202505010211） |
| **用途** | CI（結合テスト）、開発（DataLoader + モック JV-Link の検証） |
| **マスタ** | SE で参照する horse_cd / jockey_cd 等はマスタに存在しないため、ゴーストレコードが自動作成される |

---

## 8. テスト環境

| 項目 | 方針 |
|------|------|
| **単体テスト** | バイト列・辞書はリポジトリ内の固定 fixture を使用。DB 接続不要 |
| **結合テスト** | 本番・開発用 DB 名（`DB_NAME`）に `_test` を付けた別 DB に接続。xdist 並列時はワーカーごとにサフィックス（`_test_gw0`, `_test_gw1` 等）を付与し、テンプレート DB からコピーして独立した環境を確保する。テスト終了後に自動削除される |
| **JV-Link** | 実機は開発環境のみ。CI では JRAVanAPI をモック |

---

## 9. 関連ドキュメント

- プロダクト仕様: [01-product.md](01-product.md)
- アーキテクチャ: [02-architecture.md](02-architecture.md)
- データ品質監査: [../operations/08-data-quality-audit.md](../operations/08-data-quality-audit.md)
