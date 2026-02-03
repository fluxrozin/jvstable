# アーキテクチャ・技術設計（テックリーダー視点）

競馬データ取得〜PostgreSQL保存アプリケーションのアーキテクチャ、モジュール構成、データフロー、技術選定、ETL設計を定義する。`docs/database` の設計書を満たし、[01-product-requirements.md](01-product-requirements.md) の機能要件（F01〜F12）・非機能要件に準拠する実装方針を示す。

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
│  jra_api        │  │  jv_data_parser  │  │  masters / races / odds / _common  │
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

- **load-data** は `--phase` を省略すると **races → odds → mining** を一連で実行する（masters は含めない）。`--phase` で **masters** / **races** / **odds** / **mining** を指定するとその phase のみ実行する。マスタは `masters` のときのみ DIFF→DIFN で取得。レース・出走馬は `races`、オッズ・払戻・票数は `odds`、データマイニング予想は `mining`（MING）で取得する。
- 初回構築時は **load-data --setup** により RACE を option=4（セットアップ）で取得し、保持期間制限を避けつつ races / race_entries とマスタの整合性を確保する（要件 F02 準拠）。

### 1.2 データ取得の役割分担

| 役割 | 手段 | 目的 |
|------|------|------|
| **過去データの蓄積** | **load-data**（本CLI） | 指定期間のレース・出走馬・マスタ・オッズ・払戻・票数・マイニング予想を取得し、DB に蓄積する。`--phase` 省略時は races → odds → mining を一連で実行（masters は含めない）。`--phase` で masters / races / odds / mining を指定可能。日次・週次・手動のバッチ実行を想定。 |
| **当日・発売中の継続取得** | **別プログラム（スケジュール用）** | タスクスケジューラで「当日または直近」を短い間隔で取得し、オッズ時系列（odds_win_history）等を複数時点で蓄積する。同一テーブルに UPSERT。実装は別途（Phase 2 想定）。 |

load-data は**過去のデータを蓄積させる用**とし、発売中のストリームを継続取得する**スケジュール用の別プログラム**と役割を分ける。詳細は [operations-guide.md](operations-guide.md#47-データ取得の役割分担) を参照する。

### 1.3 データフロー（load-data 典型）

1. **CLI**: `load-data --start-date YYYY-MM-DD --end-date YYYY-MM-DD [--courses 01,02,...] [--phase masters|races|odds|mining] [--setup]` を解析。`--phase` 省略時は races → odds → mining を順に実行。
2. **Orchestration**: phase に応じて JV-Link を開く。**masters** 時は DIFF → DIFN の順でマスタを取得（--setup 時は option=4 で全件／長期分、通常は option=1 で増分）。**races** / **odds** 時は RACE を option=4（--setup 時）または option=1（通常）で指定期間取得。**mining** 時は MING を開いてデータマイニング予想（DM/TM）を取得する。
3. **Parser**: バイト列をレコードヘッダ（RECORD_ID）で判別し、RA/SE/UM/KS/CH/BN/BR/O1〜O4/HR/H1 等をパースして辞書化（`jv_data_parser.parse_record`）。
4. **Loaders**: phase に応じてレコード種別をルーティングする。
   - **masters**: BR→breeders, BN→owners, KS→jockeys, CH→trainers, UM→horses（loaders.masters）。参照先不在時はゴースト（is_stub=TRUE）を loaders.masters.ensure_stub_masters で確保。
   - **races**: RA→races（loaders.races.upsert_race_from_ra）、RA+SE をバッファして race 単位で flush_race_and_entries。冗長フィールド（race_date, jockey_name, trainer_name 等）は sync_race_entries_redundant で同期。
   - **odds**: O1〜O4→odds / odds_win_history、HR→payouts、H1→ticket_counts（loaders.odds のバッチ UPSERT）。race 存在チェックは DataLoader のキャッシュ付きコールバックで行う。
   - **mining**: DM/TM→dm_mining_predictions / tm_mining_predictions（loaders.mining）。MING ストリームから取得する。
5. **終了**: JVClose、ログ出力。

---

## 2. モジュール構成

### 2.1 パッケージ構成（src/jvstable）

| モジュール | 責務 | 依存 |
|------------|------|------|
| `cli` | コマンド解析、init-db / load-data / seed-code-masters / check-stubs の振り分け、日付・オプション検証、ログファイル設定。 | data_loader, database, check_stubs |
| `data_loader` | 期間・競馬場・phase に基づく取得オーケストレーション、JV-Link 読み込みループ、パース結果の loaders へのルーティング、レース存在キャッシュ。CS/HC/WC は当面 data_loader 内の_upsert_course /_upsert_training_record で処理。 | database, jra_api, jv_data_parser, loaders.*, retry |
| `database` | 環境変数からの接続、エンジン作成、スキーマ初期化（schemas/init.sql の DDL 実行）、code_masters シード（schemas/seeds/code_masters.sql）、テスト用 DB 作成・削除。 | pg8000, sqlalchemy, dotenv |
| `jra_api` | JV-Link COM ラッパー（JVInit, JVOpen, JVStatus, JVGets, JVClose）。Windows/32bit チェック、ProgID 試行。 | win32com, pythoncom |
| `jv_data_parser` | JV-Data バイト列のパース（RECORD_ID, RA, SE, UM, KS, CH, BN, BR, CS, HC, WC, O1〜O6, HR, H1, H6）。Shift-JIS デコード、辞書出力。docs/database/materials/JVData_Struct.cs に基づく。 | 標準のみ |
| `retry` | リトライ付き実行（JV-Link 取得失敗時等）。 | 標準のみ |
| `check_stubs` | 残留ゴースト（7 日以上 is_stub=TRUE）の検知・出力。 | database |
| `loaders._common` | 共通ヘルパ（race_id 文字列化、オッズ値変換、発表日時変換、grade_cd 正規化）。 | なし |
| `loaders.masters` | マスタ UPSERT（BR/BN/KS/CH/UM）、ゴースト確保（ensure_stub_masters）。 | database, _common |
| `loaders.races` | レース・出走馬の UPSERT とフラッシュ（upsert_race_from_ra, flush_race_and_entries, upsert_race_entry）、冗長フィールド同期（sync_race_entries_redundant）。 | database, _common |
| `loaders.odds` | オッズ・単勝時系列・払戻・票数のバッチ UPSERT。 | database, _common |
| `loaders.mining` | データマイニング予想（DM/TM）の UPSERT。dm_mining_predictions / tm_mining_predictions。 | database, _common |

Loaders は _common, masters, races, odds, mining に分割済み（上記 §2.1 の表を参照）。CS/HC/WC は data_loader 内の _upsert_course / _upsert_training_record で処理し、責務が増えたら loaders への移行を検討する。

### 2.2 新規・拡張モジュール（検討）

| モジュール | 役割 | 検討事項 |
|------------|------|----------|
| `loaders.courses` / `loaders.training` | CS（コース）・HC/WC（調教記録）の UPSERT を data_loader から分離。 | 現状は data_loader 内の_upsert_course /_upsert_training_record。責務が増えたら loaders に移す。 |
| `etl/mappers` | JV-Data 辞書から DB 行へのマッピング（jv_data_mapping.csv 連携）。 | マッピングをコード化するか、設定駆動にするか。 |

- スキーマ DDL は **schemas/init.sql** でリポジトリ管理し、init-db で読み込んで実行する。Alembic はスキーマ変更が頻繁になってから検討（01-product-requirements Phase 2 で migration を置く方針）。

---

## 3. 技術選定

| 項目 | 選定 | 理由 |
|------|------|------|
| 言語 | Python 3.10〜3.12 | JV-Link が 32bit COM のため 32bit Python が必要。既存パッケージと統一。 |
| DB ドライバ | pg8000 | 純粋 Python のため 32bit 環境でもビルド不要。SQLAlchemy で利用。 |
| ORM / 実行 | SQLAlchemy（Core） | DDL 実行・パラメータバインド・トランザクションを明示的に制御するため、ORM ではなく Core を採用。 |
| 設定 | 環境変数 + python-dotenv | DB 接続情報を .env で管理。Secrets は環境変数で注入する方針。 |
| JV-Data 参照 | docs/database/materials | JVData_IF_Specifications.pdf, JVData_Specifications_*.csv, JVData_Struct.cs を正本とする。 |

---

## 4. ETL 設計（設計書準拠）

### 4.1 処理順序（ロード順序）

FK 制約を満たすため、以下の順で UPSERT する。

1. **マスタ**（phase=masters 時）: breeders（BR）→ owners（BN）→ jockeys（KS）→ trainers（CH）→ horses（UM）。参照先不在時は loaders.masters でゴーストレコード（is_stub=TRUE）を作成。CS（courses）・HC/WC（training_records）は RACE ストリーム内で随時 UPSERT。
2. **レース**（phase=races 時）: races（RA）。race_id = YYYYKKJJRRNN 形式。RA 到着時に upsert_race_from_ra、SE はバッファして race 単位で flush_race_and_entries。
3. **出走馬**（同上）: race_entries（SE）。race_id, horse_number をキーに、race_date は races.date から冗長化。jockey_name, trainer_name は jockeys / trainers から sync_race_entries_redundant で同期。
4. **オッズ・払戻・票数**（phase=odds 時）: O1〜O4→odds / odds_win_history、HR→payouts、H1→ticket_counts。バッチサイズ単位で loaders.odds の各 upsert_*_batch を呼ぶ。
5. **データマイニング予想**（phase=mining 時）: DM/TM→dm_mining_predictions / tm_mining_predictions。loaders.mining で MING ストリームから取得・保存する。

### 4.2 トランザクション方針

- **レース単位**: 1 race_id につき 1 トランザクション。races の UPSERT と、そのレースに属する race_entries の UPSERT を loaders.races.flush_race_and_entries 内で同一トランザクションで実行する。
- **デッドロック回避**: 複数レースを扱う場合は race_id 順にソートしてから処理する。

### 4.3 冗長フィールド同期

| フィールド | 取得元 | タイミング |
|------------|--------|------------|
| race_entries.race_date | races.date | flush_race_and_entries / sync_race_entries_redundant で races から取得して設定。 |
| race_entries.jockey_name | jockeys.jockey_name | jockey_cd で jockeys を参照して設定。 |
| race_entries.trainer_name | trainers.trainer_name | trainer_cd で trainers を参照して設定。 |
| race_entries.course_cd, track_cd, distance, track_condition_cd | races | race_entries 挿入時に races から取得して設定。 |
| race_entries.breed_cd | horses.breed_cd | horse_cd で horses を参照して設定（スナップショット）。 |

### 4.4 エラーハンドリング（Fail-Soft）

- 未知のレコード種別・不明フィールド: スキップし、エラーログテーブル（`error_logs`）に記録する。
- マスタ参照先不在: ゴーストレコードを作成し、処理を継続する（loaders.masters.ensure_stub_masters）。
- パース失敗: 当該レコードをスキップし、**エラーログテーブル**（`error_logs`。設計書は [docs/database/13-tables-auxiliary.md](../database/13-tables-auxiliary.md#4-error_logsエラーログ)）に記録する。全体は停止しない。
- JV-Link エラー: リトライ方針は 05-considerations に記載。致命的な場合は例外を上げて終了する。

### 4.5 非機能要件への対応（01-product-requirements 準拠）

| 要件 | 方針 |
|------|------|
| メモリ・リソース管理 | 大量期間の一括取得時は chunk 単位（例: 1ヶ月ごと）でコミット・リソース解放を行う。オッズ系は BATCH_SIZE 単位で flush。JV-Link および Python プロセスのクラッシュを防ぐ。 |
| タイムゾーン | PostgreSQL の日時型は `TIMESTAMP WITH TIME ZONE`（schemas/init.sql）を使用する。JST として扱う場合は、アプリケーションが接続プールの `connect` イベントで `SET timezone = 'Asia/Tokyo'` を実行する（pg8000 は URL の `options` 引数に対応していないため、接続後に SET で指定する）。トリガー等で現在時刻を代入する場合は `CURRENT_TIMESTAMP` のみとし、`CURRENT_TIMESTAMP WITH TIME ZONE` とは書かない（後者は syntax error になる）。 |
| マスタデータの鮮度 | スタブ（`is_stub = TRUE`）で作成したレコードは、後日正式データが届いたときに UPSERT により `is_stub = FALSE` へ昇格する。 |

---

## 5. スキーマとの対応

### 5.1 現状と設計書の対応

- **現状**: `database.init_database_schema` は **schemas/init.sql** を読み込み、`reset_data=True` のときは `_DROP_TABLE_ORDER` に従い既存テーブルを DROP してから DDL を実行する。テーブルは設計書（docs/database/10〜13）に沿って races, race_entries, horses, jockeys, trainers, breeders, owners, odds, odds_win_history, payouts, ticket_counts, courses, training_records, code_masters 等を定義している。
- **設計書**: [docs/database/11-tables-races.md](../database/11-tables-races.md)、[10-tables-master.md](../database/10-tables-master.md)、[12-tables-odds.md](../database/12-tables-odds.md) 等で `race_id`(VARCHAR(12))、`race_entries`（冗長フィールド）、マスタの is_stub、オッズ時系列等が定義されている。
- **シード**: `database.seed_code_masters` で **schemas/seeds/code_masters.sql** を実行する。init-db はデフォルトでシードを投入する。投入したくない場合は `--no-seed-code-masters` を付ける。別コマンド `seed-code-masters` で単体冪等投入も可能である。
- **方針**: スキーマ変更は init.sql を編集し、必要に応じてマイグレーション手順を 04-devops-operations および 05-considerations で扱う。

### 5.2 race_id 形式

- 設計書: `race_id` = YYYYKKJJRRNN（年4桁 + 月日4桁 + 競馬場2桁 + 回次2桁 + 日次2桁 + レース番号2桁）。
- JV-Data: RA の Year, MonthDay, JyoCD, Kaiji, Nichiji, RaceNum を結合して生成する（loaders._common.race_id_string_from_dict）。

---

## 6. 検討事項・決定事項（アーキテクチャ関連）

- **スキーマ DDL の管理方法**（**決定**・C05）: 単一 SQL ファイル（schemas/init.sql）でリポジトリ管理し、init-db で読み込んで実行する。Alembic はスキーマ変更が頻繁になってから検討。Phase 2 あたりに migration の仕組みを置く方針（01-product-requirements）。
- **パーサの拡張**（**決定**・C06）: 同一 `jv_data_parser` 内で種別ごとに関数分離（parse_race_record, parse_se, parse_um, parse_o1 等）。種別が 10 以上になったらサブモジュール化を検討する。
- **Loaders 分割**（**完了**）: マスタ・レース・オッズの永続化は `loaders.masters` / `loaders.races` / `loaders.odds` に分割済み。§2.1 のモジュール構成を参照。
- **並列取得**: COM（JV-Link）が並列取得に対応していないため、並列取得は不可。単一スレッドを前提として設計する。

詳細・更新履歴は [05-considerations.md](05-considerations.md) に記載する。
