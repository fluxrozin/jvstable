# アーキテクチャ・技術設計

競馬データ取得〜PostgreSQL保存アプリケーションのアーキテクチャ、モジュール構成、データフロー、技術選定、ETL設計を定義する。

---

## 1. 全体アーキテクチャ

### 1.1 レイヤー構成

```
┌─────────────────────────────────────────────────────────────────────────────┐
│  Entry (CLI)                                                                 │
│  init-db / load-data / seed-code-masters / check-stubs の起動、引数検証、ログ │
└─────────────────────────────────────────────────────────────────────────────┘
                                        │
                                        ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  Orchestration (DataLoader)                                                  │
│  期間・種別指定、JV-Link セッション（JVOpen/JVGets/JVClose）、phase 分岐、    │
│  DIFF/DIFN（マスタ）・RACE（レース・オッズ）の読み込みループ、loaders 呼び出し │
└─────────────────────────────────────────────────────────────────────────────┘
         │                    │                    │                    │
         ▼                    ▼                    ▼                    ▼
┌─────────────────┐  ┌─────────────────┐  ┌─────────────────────────────────┐
│  JV-Link 層     │  │  Parser 層      │  │  Loaders（永続化責務）            │
│  jra_api        │  │  jv_data_parser  │  │  masters / races / odds / mining │
│  (COM ラッパー)  │  │  JV-Data → 辞書  │  │  UPSERT・冗長同期・バッチ          │
└─────────────────┘  └─────────────────┘  └─────────────────────────────────┘
         │                    │                    │
         └────────────────────┴────────────────────┘
                                        │
                                        ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  database（接続・スキーマ初期化・シード）                                      │
│  create_engine_from_env / init_database_schema / seed_code_masters            │
└─────────────────────────────────────────────────────────────────────────────┘
                                        │
                                        ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  PostgreSQL（schemas/init.sql + docs/database 設計書）                         │
│  races, race_entries, horses, jockeys, trainers, breeders, owners,          │
│  odds, odds_win_history, payouts, ticket_counts, courses, ...              │
└─────────────────────────────────────────────────────────────────────────────┘
```

### 1.2 phase 別の動作

| phase | 動作 |
|-------|------|
| **省略時** | races → odds → mining を順に実行（masters は含めない） |
| **masters** | DIFF → DIFN の順でマスタを取得。完了後に pedigree_closure を自動再構築 |
| **races** | RACE ストリームから RA/SE/CS/HC/WC を取得し、races / race_entries / courses / training_records に保存 |
| **odds** | RACE ストリームから O1〜O4/HR/H1 を取得し、odds / odds_win_history / payouts / ticket_counts に保存 |
| **mining** | MING ストリームから DM/TM を取得し、dm_mining_predictions / tm_mining_predictions に保存 |

---

## 2. モジュール構成

### 2.1 パッケージ構成（src/jvstable）

| モジュール | 責務 |
|------------|------|
| `cli` | コマンド解析、init-db / load-data / seed-code-masters / check-stubs の振り分け、日付・オプション検証、ログファイル設定 |
| `data_loader` | 期間・競馬場・phase に基づく取得オーケストレーション、JV-Link 読み込みループ、パース結果の loaders へのルーティング、レース存在キャッシュ |
| `database` | 環境変数からの接続、エンジン作成、スキーマ初期化、code_masters シード、テスト用 DB 作成・削除 |
| `jra_api` | JV-Link COM ラッパー（JVInit, JVOpen, JVStatus, JVGets, JVClose）。Windows/32bit チェック |
| `jv_data_parser` | JV-Data バイト列のパース。Shift-JIS デコード、辞書出力。`docs/database/materials/JVData_Struct.cs` に基づく |
| `retry` | リトライ付き実行（1s / 2s / 4s の指数バックオフ、最大 3 回） |
| `check_stubs` | 残留ゴースト（7 日以上 is_stub=TRUE）の検知・出力 |

### 2.2 Orchestration（オーケストレーション層）

DataLoader から抽出された責務別モジュール群。

| モジュール | 責務 |
|------------|------|
| `orchestration.progress` | レジューム用進捗管理（load_progress.json の読み書き）、audit_load による照合 |
| `orchestration.metrics` | メトリクス収集・出力（処理件数、経過時間のログ出力） |
| `orchestration.buffers` | バッファ管理クラス群（RaceBuffer, TrainingBuffer, MiningBuffer, MasterBuffer） |
| `orchestration.constants` | 定数定義（バッチサイズ、コミット間隔など） |

### 2.3 Loaders（永続化責務）

| モジュール | 責務 |
|------------|------|
| `loaders._common` | 共通ヘルパ（race_id 文字列化、オッズ値変換、発表日時変換、grade_cd 正規化） |
| `loaders.masters` | マスタ UPSERT（BR/BN/KS/CH/UM）、ゴースト確保（ensure_stub_masters） |
| `loaders.races` | レース・出走馬の UPSERT とフラッシュ、冗長フィールド同期 |
| `loaders.odds` | オッズ・単勝時系列・払戻・票数のバッチ UPSERT |
| `loaders.mining` | データマイニング予想（DM/TM）の UPSERT |
| `loaders.courses` | コース情報（CS）の UPSERT（data_loader 内の_upsert_course で処理） |
| `loaders.training` | 調教記録（HC/WC）の UPSERT（data_loader 内の_upsert_training_record で処理） |

---

## 3. 技術選定

| 項目 | 選定 | 理由 |
|------|------|------|
| 言語 | Python 3.10〜3.12 | JV-Link が 32bit COM のため 32bit Python が必要 |
| DB ドライバ | pg8000 | 純粋 Python のため 32bit 環境でもビルド不要 |
| ORM / 実行 | SQLAlchemy（Core） | DDL 実行・パラメータバインド・トランザクションを明示的に制御 |
| 設定 | 環境変数 + python-dotenv | DB 接続情報を .env で管理 |
| JV-Data 参照 | docs/database/materials | JVData_IF_Specifications.pdf, JVData_Struct.cs を正本とする |

---

## 4. ETL 設計

### 4.1 処理順序（ロード順序）

FK 制約を満たすため、以下の順で UPSERT する。

1. **マスタ**（phase=masters）: breeders → owners → jockeys → trainers → horses
2. **レース**（phase=races）: races（RA）→ race_entries（SE）
3. **オッズ・払戻・票数**（phase=odds）: odds / odds_win_history / payouts / ticket_counts
4. **マイニング予想**（phase=mining）: dm_mining_predictions / tm_mining_predictions

### 4.2 トランザクション方針

- **レース単位**: 1 race_id につき 1 トランザクション
- **デッドロック回避**: 複数レースを扱う場合は race_id 順にソートしてから処理

### 4.3 冗長フィールド同期

| フィールド | 取得元 | タイミング |
|------------|--------|------------|
| race_entries.race_date | races.date | flush_race_and_entries / sync_race_entries_redundant で設定 |
| race_entries.jockey_name | jockeys.jockey_name | jockey_cd で参照して設定 |
| race_entries.trainer_name | trainers.trainer_name | trainer_cd で参照して設定 |
| race_entries.course_cd, track_cd, distance, track_condition_cd | races | race_entries 挿入時に設定 |

### 4.4 エラーハンドリング（Fail-Soft）

| ケース | 対応 |
|--------|------|
| 未知のレコード種別・不明フィールド | スキップし、error_logs に記録 |
| マスタ参照先不在 | ゴーストレコード（is_stub=TRUE）を作成し、処理を継続 |
| パース失敗 | 当該レコードをスキップし、error_logs に記録。全体は停止しない |
| JV-Link エラー | リトライ（3 回・指数バックオフ）。致命的な場合は例外を上げて終了 |

### 4.5 パフォーマンス最適化

| 最適化 | 実装 |
|--------|------|
| 騎手・調教師名の一括取得 | 1 レースあたり 2 回の SELECT（`WHERE jockey_cd = ANY(:cds)`） |
| スタブ確保の一括化 | 1 レース分の horse_cd / jockey_cd / trainer_cd / owner_cd を集め、1 回の INSERT で挿入 |
| race_entries の一括 UPSERT | 1 レース分を 1 回の INSERT ... ON CONFLICT DO UPDATE にまとめる |

---

## 5. スキーマとの対応

- **正本**: `schemas/init.sql` と設計書（`docs/database/10〜13`）
- **race_id 形式**: YYYYKKJJRRNN（12 桁文字列）
- **シード**: `schemas/seeds/code_masters.sql`
- **マイグレーション**: 既存 DB には Alembic で ALTER TABLE 等を適用（`alembic/` 参照）

---

## 6. 関連ドキュメント

- プロダクト仕様: [01-product.md](01-product.md)
- データソース: [03-data-sources.md](03-data-sources.md)
- 品質・テスト: [04-quality-testing.md](04-quality-testing.md)
- ETL 概要: [../../database/40-etl-overview.md](../../database/40-etl-overview.md)
- テーブル定義: [../../database/10-tables-master.md](../../database/10-tables-master.md)
