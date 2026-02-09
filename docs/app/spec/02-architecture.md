# アーキテクチャ・技術設計

競馬データ取得〜PostgreSQL保存アプリケーションのアーキテクチャ、モジュール構成、データフロー、ETL設計を定義する。

---

## 1. 全体アーキテクチャ

### 1.1 レイヤー構成

```text
┌─────────────────────────────────────────────────────────────────────────────┐
│  Entry (CLI)                                                                │
│  cli/load_data, cli/realtime, cli/seed, cli/audit … 引数検証、ログ設定       │
└─────────────────────────────────────────────────────────────────────────────┘
                                        │
                                        ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  DataLoader (data_loader.py)                                                │
│  JV-Link セッション管理、fromtime/watermark 計算、フェーズ実行の統括           │
└─────────────────────────────────────────────────────────────────────────────┘
                                        │
                                        ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  PhaseLoader (orchestration/phase_loaders/*.py)                              │
│  フェーズ固有のストリーム管理（DIFF/DIFN/RACE/MING/BLDN の open/close）        │
└─────────────────────────────────────────────────────────────────────────────┘
                                        │
                                        ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  ReadLoop (orchestration/read_loop.py)                                       │
│  JV-Link ストリームからの逐次読み取り、レコード種別判定、ハンドラー振り分け     │
└─────────────────────────────────────────────────────────────────────────────┘
         │                    │                    │
         ▼                    ▼                    ▼
┌─────────────────┐  ┌─────────────────┐  ┌─────────────────────────────────┐
│  JV-Link 層     │  │  Parser 層      │  │  PhaseHandler + Buffer            │
│  jra_api        │  │  jv_data_parser  │  │  orchestration/phases/            │
│  (COM ラッパー)  │  │  JV-Data → 辞書  │  │  orchestration/buffers/           │
└─────────────────┘  └─────────────────┘  └─────────────────────────────────┘
                                                   │
                                                   ▼
                            ┌─────────────────────────────────────────────┐
                            │  Loaders（永続化責務）                        │
                            │  loaders/masters/ / races/ / odds / mining   │
                            │  UPSERT・冗長同期・バッチ                      │
                            └─────────────────────────────────────────────┘
                                                   │
                                                   ▼
                            ┌─────────────────────────────────────────────┐
                            │  infra/database                              │
                            │  接続・スキーマ初期化・シード・watermark 管理   │
                            └─────────────────────────────────────────────┘
                                                   │
                                                   ▼
                            ┌─────────────────────────────────────────────┐
                            │  PostgreSQL（schemas/init.sql）               │
                            └─────────────────────────────────────────────┘
```

---

## 2. モジュール構成

### 2.1 パッケージ構成（src/jvstable）

| モジュール | 責務 |
|------------|------|
| `cli/` | コマンド解析パッケージ。init-db / load-data / seed-code-masters / check-stubs / check-integrity / realtime の振り分け、日付・オプション検証、ログファイル設定 |
| `infra/` | 基盤モジュールパッケージ。`database`（環境変数からの接続、エンジン作成、スキーマ初期化、watermark 管理）、`error_logging`（エラーログ記録） |
| `core/` | `jra_api`（JV-Link COM ラッパー）、`retry`（リトライ付き実行） |
| `data_loader` | 期間・競馬場・phase に基づく取得オーケストレーション、fromtime/watermark 計算、レース存在キャッシュ |
| `parsers/` | JV-Data パーサパッケージ。`parse_record` ディスパッチャを提供。種別ごとにサブモジュール: `races`, `masters`, `training`, `courses`, `odds`, `mining` |

### 2.2 Orchestration（オーケストレーション層）

DataLoader から抽出された責務別モジュール群。

| モジュール | 責務 |
|------------|------|
| `orchestration.phase_loaders/` | フェーズ別ストリーム管理。サブモジュール: `masters`（DIFF/DIFN）、`races`（RACE+補助ストリーム）、`odds`（RACE再オープン）、`mining`（MING）、`pedigree`（BLDN） |
| `orchestration.read_loop` | JV-Link ストリームの読み取りループ。リターンコード処理、レコードスキップ、レジューム |
| `orchestration.phases/` | `PhaseContext`（バッファ・統計管理）と `handle_*_record`（レコード種別ごとの処理）を提供 |
| `orchestration.buffers/` | バッファ管理パッケージ。一覧は 2.2.1 参照 |
| `orchestration.progress` | レジューム用進捗管理（`logs/load_progress.json` の読み書き） |
| `orchestration.metrics` | メトリクス収集・出力（処理件数、経過時間のログ出力、ボトルネック分析） |
| `orchestration.audit` | ロード結果の照合・監査（`race_entries.race_date` vs `races.race_date` の整合性チェック等） |
| `orchestration.check_stubs` | 残留ゴースト検知（7日以上 `is_stub=TRUE` のレコード） |
| `orchestration.derived_columns` | 派生カラムの一括計算・更新（`interval_days`, `post_speed_figure` 等） |
| `orchestration.constants` | 定数定義（バッチサイズ、コミット間隔、JV-Link バッファサイズなど） |

#### 2.2.1 バッファクラス一覧

`orchestration.buffers` で提供するバッファクラス。ReadLoop でパース結果を蓄積し、閾値またはストリーム終了時に Loaders へフラッシュする。

| クラス | 用途 | フラッシュ条件 |
|--------|------|--------------|
| RaceBuffer | レース・出走馬（RA/SE） | 20レースごとにバッチコミット |
| MasterBuffer | マスタ（BR/BN/KS/CH/UM/RC） | 種別ごと500件で UPSERT、1,000件でコミット |
| OddsBuffer | オッズ・払戻・票数（O1〜O4/HR/H1/H6） | 5,000件以上で並列フラッシュ、10バッチごとにコミット |
| MiningBuffer | マイニング予想（DM/TM） | 200件でバッチ UPSERT |
| BreedingBuffer | 繁殖馬（HN） | 200件で UPSERT、1,000件でコミット |
| TrainingBuffer | 調教記録（HC/WC） | バッチ処理 |
| CoursesBuffer | コース情報（CS） | バッチ処理 |

### 2.3 Loaders（永続化責務）

| モジュール | 責務 |
|------------|------|
| `loaders._common` | 共通ヘルパ（race_id 文字列化、オッズ値変換、発表日時変換、grade_cd 正規化） |
| `loaders.masters/` | マスタ UPSERT パッケージ。サブモジュール: `breeders`, `owners`, `jockeys`, `trainers`, `horses`, `stubs`（ゴースト確保） |
| `loaders.races/` | レース・出走馬 UPSERT パッケージ。サブモジュール: `core`（races テーブル）、`entries`（race_entries テーブル）、冗長フィールド同期 |
| `loaders.odds` | オッズ・単勝時系列・払戻・票数のバッチ UPSERT |
| `loaders.mining` | データマイニング予想（DM/TM）の UPSERT |
| `loaders.courses` | コース情報（CS）とコースレコード（RC）の UPSERT |
| `loaders.training` | 調教記録（HC/WC）の UPSERT |
| `loaders.speed_report` | 速報系レコード（WH/WE/AV/JC/TC/CC）の UPDATE |

---

## 3. 技術選定

| 項目 | 選定 | 理由 |
|------|------|------|
| 言語 | Python 3.10〜3.12 | JV-Link が 32bit COM のため 32bit Python が必要 |
| DB ドライバ | pg8000 | 純粋 Python のため 32bit 環境でもビルド不要 |
| ORM / 実行 | SQLAlchemy（Core） | DDL 実行・パラメータバインド・トランザクションを明示的に制御 |
| 設定 | 環境変数 + python-dotenv | DB 接続情報を .env で管理 |
| JV-Data 参照 | docs/references | JVData_IF_Specifications.pdf, JVData_Struct.cs を正本とする |

---

## 4. ETL 設計

### 4.1 5フェーズ処理

ETL はデータ種別と依存関係に応じて **5 つのフェーズ**に分割し、順序どおりに実行する。

| 順序 | フェーズ | ストリーム | 対象レコード | 投入先テーブル |
|:---:|---------|-----------|-------------|--------------|
| 1 | **masters** | DIFF → DIFN | UM, KS, CH, BN, BR, RC | horses, jockeys, trainers, owners, breeders, race_records |
| 2 | **pedigree** | BLDN | HN | breeding_horses |
| 3 | **races** | RACE (+COMM/SLOP/WOOD) | RA, SE, CS, HC, WC, DM, TM, JG | races, race_entries, courses, training_records, dm/tm_mining_predictions |
| 4 | **odds** | RACE（再オープン） | O1〜O4, HR, H1, H6 | odds, odds_win_history, payouts, races.post_ticket_pools |
| 5 | **mining** | MING | DM, TM | dm_mining_predictions, tm_mining_predictions |

### 4.2 フェーズ依存関係

```text
masters ──→ races ──→ odds
  │                     │
  └──→ pedigree         └──→ mining（独立）
```

- **masters → races**: マスタデータ（馬・騎手・調教師等）が先に存在しないと、races フェーズで FK 制約エラーが発生する。ゴーストレコード（スタブ）で暫定回避するが、マスタを先にロードすることで騎手名・調教師名の冗長フィールドが正しく同期される。
- **races → odds**: odds / payouts は `race_id` で races を参照するため、レース行が先に存在する必要がある。JV-Data のストリーム内で「RA が必ず O1 より先に来る」とは限らないため、フェーズを分割して順序を保証する。
- **pedigree**: masters と同じウォーターマークベースの増分取得だが、独立した BLDN ストリームを使用する。masters フェーズの後に実行する。
- **mining**: MING ストリームを使用する独立フェーズ。`race_id` の存在を事前チェックし、存在しないレースのマイニング予想はスキップする。

### 4.3 ウォーターマークベースの増分取得

masters フェーズと pedigree フェーズは、`etl_watermarks` テーブルで管理するウォーターマーク（最終取得タイムスタンプ）を使用して増分取得を行う。

- **初回取得**: `fromtime = "19860101000000"`（1986年1月1日、JRA-VAN データの最古日付）
- **増分取得**: 前回取得完了時の UTC タイムスタンプを `fromtime` として使用
- **ウォーターマーク更新**: フェーズ完了時に `set_etl_watermark()` で現在の UTC タイムスタンプを保存

```python
# ウォーターマーク取得・設定
fromtime = get_etl_watermark(engine, phase="masters")  # → "20250201123456" or None
set_etl_watermark(engine, phase="masters", watermark=now_utc_str)
```

### 4.4 セットアップモードと通常モード

| 項目 | セットアップモード (`--setup`) | 通常モード |
|------|------|------|
| JVOpen option | `4`（セットアップ） | `1`（通常） |
| 用途 | 初回データ投入・大量データ取得 | 日次増分更新 |
| masters/pedigree fromtime | `"19860101000000"` | ウォーターマーク値 |
| races/odds | 指定日付範囲 | 指定日付範囲 |

### 4.5 トランザクション方針

バッファ単位でトランザクションを管理する。各バッファの閾値は `orchestration/constants.py` で定義する。

| バッファ | コミット戦略 | 特記事項 |
|---------|-------------|---------|
| RaceBuffer | 20レースごとにバッチコミット | スタブ作成→名前取得→UPSERT→冗長同期を一括処理 |
| MasterBuffer | 1,000件ごとにコミット | 種別ごとに独立バッファ。単一コネクション |
| OddsBuffer | 10バッチごとにコミット | 5,000件以上で `ThreadPoolExecutor` 並列フラッシュ。複数コネクション |
| MiningBuffer | 200件でバッチ UPSERT | race_id の存在を事前チェック |
| BreedingBuffer | 1,000件ごとにコミット | 単一コネクション |

**DB レベルの要件**:

- **アトミック性の保証**: races と race_entries の更新が「全成功」か「全失敗」のいずれかになること
- **デッドロック回避**: 複数のレースを同時に更新する場合、race_id 順にソートしてから処理
- **ロールバック**: エラー発生時はロールバックして新規トランザクションを開始する

### 4.6 定数・設定値

`orchestration/constants.py` で定義される主要な制御パラメータ:

| 定数 | 値 | 説明 |
|------|-----|------|
| `MASTER_BATCH_COMMIT_SIZE` | 1,000 | マスタフェーズのコミット間隔（レコード数） |
| `MASTER_BATCH_UPSERT_SIZE` | 500 | マスタフェーズのバッチ UPSERT サイズ |
| `RACES_BATCH_COMMIT_SIZE` | 20 | レースフェーズのコミット間隔（レース数） |
| `ODDS_BATCH_SIZE` | 10,000 | オッズフェーズのバッチサイズ |
| `ODDS_COMMIT_EVERY_BATCHES` | 10 | オッズフェーズのコミット頻度（バッチ数） |
| `ODDS_PARALLEL_THRESHOLD` | 5,000 | オッズ並列フラッシュの閾値 |
| `ODDS_PARALLEL_MAX_WORKERS` | 4 | オッズ並列フラッシュの最大ワーカー数 |
| `ODDS_USE_COPY_STRATEGY` | False | COPY 戦略の有効化フラグ |
| `MINING_BATCH_UPSERT_SIZE` | 200 | マイニングフェーズのバッチ UPSERT サイズ |
| `BREEDING_BATCH_COMMIT_SIZE` | 1,000 | 繁殖馬フェーズのコミット間隔 |
| `BREEDING_BATCH_UPSERT_SIZE` | 200 | 繁殖馬フェーズのバッチ UPSERT サイズ |
| `JV_GETS_BUFFER_SIZE` | 110,000 | JVGets バッファサイズ（H6 最大 102,890 バイト対応） |

### 4.7 リードループ

`run_read_loop()` が JV-Link ストリームからレコードを逐次読み取り、フェーズハンドラーに振り分ける。

- **リターンコード**: `> 0` はレコードデータ、`-1` はファイル境界、`0` は EOF
- **レコードスキップ**: フェーズに無関係なレコードは `JVSkip` API で高速スキップ
- **日付範囲フィルタ**: `_race_in_date_range()` で対象外の日付のレースをスキップ
- **メトリクス追跡**: JV-Link 読み取り時間・パース時間・DB 時間を個別に計測

### 4.8 フェーズハンドラー

レコード種別に応じたバッファ振り分けを行うハンドラー関数（すべて `bool` を返す）:

| ハンドラー | 対象レコード | 処理内容 |
|-----------|-------------|---------|
| `handle_master_record()` | BR, BN, KS, CH, UM, RC | MasterBuffer に追加 |
| `handle_race_record()` | RA, SE | RaceBuffer に追加（RA 受信時に前のバッチをフラッシュ） |
| `handle_odds_record()` | O1〜O4, HR, H1, H6 | OddsBuffer に追加 |
| `handle_mining_record()` | DM, TM | MiningBuffer に追加 |
| `handle_training_record()` | HC, WC | TrainingBuffer に追加 |
| `handle_courses_record()` | CS | CoursesBuffer に追加 |
| `handle_breeding_record()` | HN | BreedingBuffer に追加 |
| `handle_jg_record()` | JG | race_entries の `exception_cd` と `is_cancelled` を直接更新 |
| `handle_speed_report_record()` | WH, WE, AV, JC, TC, CC | races / race_entries を直接更新（option=2 のみ） |

### 4.9 エラーハンドリング（Fail-Soft）

| ケース | 対応 |
|--------|------|
| 未知のレコード種別・不明フィールド | スキップし、`error_logs` に記録 |
| マスタ参照先不在 | ゴーストレコード（`is_stub=TRUE`）を作成し、処理を継続 |
| パース失敗 | 当該レコードをスキップし、`error_logs` に記録。全体は停止しない |
| JV-Link エラー | リトライ（3 回・指数バックオフ）。致命的な場合は例外を上げて終了 |
| DB 書き込み失敗 | ロールバックしてバッチを再開。エラーログ記録自体が失敗した場合はロガーにフォールバック |

### 4.10 パフォーマンス最適化

| 最適化 | 実装 |
|--------|------|
| バッチ UPSERT | `unnest()` 配列展開（races/race_entries）、`insertmanyvalues`（masters/odds） |
| 並列フラッシュ | OddsBuffer で `ThreadPoolExecutor` を使用し複数コネクションで並列書き込み |
| メモリキャッシュ | race_id 存在キャッシュ（スレッドセーフ）、コースレコードキャッシュ、騎手/調教師名キャッシュ |
| レコードスキップ | `JVSkip` API でフェーズに無関係なレコードを高速スキップ |
| コネクションプーリング | SQLAlchemy コネクションプール |

---

## 5. 進捗管理とレジューム

### 5.1 進捗ファイル

ETL の実行進捗は `logs/load_progress.json` に保存される。`ProgressManager` クラスがファイルの読み書きを管理する。

**進捗キーの形式**: `{phase}_{setup|normal}_{start_date}_{end_date}`

**保存される情報**:

| フィールド | 説明 |
|-----------|------|
| `last_file_index` | 最終処理ファイルのインデックス（ストリーム別） |
| `record_count_by_spec` | レコード種別ごとの処理件数 |
| `completed_at` | フェーズ完了タイムスタンプ |

### 5.2 レジューム機構

ETL が中断した場合、次回実行時に中断地点から再開できる。

1. **完了チェック**: `is_phase_completed()` で `completed_at` と `record_count_by_spec` の両方が存在するか確認
2. **ファイルレベルレジューム**: `get_resume_file_index(stream)` で中断ファイルインデックスを取得
3. **スキップ処理**: `skip_to_resume_point()` でレジュームポイントまで高速スキップ
4. **完了マーク**: `mark_completed()` でフェーズ完了を記録（中間フィールドをクリア）

### 5.3 ストリーム別レジューム

masters フェーズは DIFF → DIFN の 2 ストリームを順次処理するため、ストリーム別にファイルインデックスを管理する。

```python
# ストリーム別レジュームインデックスの取得
last_file_index_diff = progress.get_resume_file_index("DIFF")
last_file_index_difn = progress.get_resume_file_index("DIFN")
```

---

## 6. 派生カラム計算

races フェーズ完了後、`orchestration/derived_columns.py` で派生カラムを一括計算・更新する。DB 側のプロシージャは使用しない。

### 6.1 計算対象カラム

| カラム | 計算ロジック | 前提条件 |
|--------|------------|---------|
| `interval_days` | 同一馬の前走からの日数（ウィンドウ関数で算出） | `post_final_position` が存在するか `exception_cd` が取消・除外系 |
| `post_pace_position_4c_ratio` | `(post_position_4c - 1) / (starter_count - 1)` | `post_position_4c` と `starter_count` が非 NULL |
| `post_speed_figure` | 距離別基準値 − `post_time_sec` + 距離補正 + 馬場補正 | `post_time` が非 NULL |

### 6.2 実行パターン

- **通常実行**: `force=False` の場合、NULL のカラムのみ計算（増分更新）
- **強制実行**: `force=True` の場合、全カラムを再計算
- **ディスパッチ**: `update_derived_column(engine, target)` で個別またはまとめて実行

```python
# 全派生カラムの更新
results = update_all_derived_columns(engine, force=False)
# → {"interval_days": 1234, "post_pace_position_4c_ratio": 567, "post_speed_figure": 890}
```

---

## 7. メトリクス

`MetricsCollector` クラスおよびユーティリティ関数で ETL パフォーマンスを計測・出力する。

- **`emit_phase_metrics()`**: フェーズ完了時に JSON メトリクスを出力
- **`log_bottleneck_summary()`**: JV-Link 読み取り vs パース+DB 時間のボトルネック分析
- **`log_processing_summary()`**: レコード種別→テーブルのマッピングで投入件数をログ
- **`format_elapsed()`**: 秒数を「N日 N時間 N分 N秒」形式にフォーマット

---

## 8. スキーマとの対応

- **正本**: `schemas/init.sql` と設計書（`docs/database/10〜13`）
- **race_id 形式**: YYYYKKJJRRNN（12 桁文字列）
- **シード**: `schemas/seeds/code_masters.sql`
- **マイグレーション**: 既存 DB には Alembic で ALTER TABLE 等を適用（`alembic/` 参照）

---

## 9. 関連ドキュメント

- プロダクト仕様: [01-product.md](01-product.md)
- データソース: [03-data-sources.md](03-data-sources.md)
- 品質・テスト: [04-quality-testing.md](04-quality-testing.md)
- ETL データルール・SQL パターン: [../../database/40-etl-overview.md](../../database/40-etl-overview.md)
- テーブル定義: [../../database/10-tables-master.md](../../database/10-tables-master.md)
- 運用コマンド: [../operations/02-commands.md](../operations/02-commands.md)
- 運用シナリオ: [../operations/03-scenarios.md](../operations/03-scenarios.md)
