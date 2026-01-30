# アーキテクチャ・技術設計（テックリーダー視点）

競馬データ取得〜PostgreSQL保存アプリケーションのアーキテクチャ、モジュール構成、データフロー、技術選定、ETL設計を定義する。`docs/database` の設計書を満たす実装方針を示す。

---

## 1. 全体アーキテクチャ

### 1.1 レイヤー構成

```
┌─────────────────────────────────────────────────────────────────┐
│  Entry (CLI / 将来: スケジューラ・API)                             │
│  init-db / load-data の起動、引数検証、ログ設定                    │
└─────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────┐
│  Orchestration (DataLoader / ETL Pipeline)                        │
│  期間・種別指定、JV-Link セッション管理、レコード種別ごとのルーティング │
└─────────────────────────────────────────────────────────────────┘
         │                    │                    │
         ▼                    ▼                    ▼
┌─────────────────┐  ┌─────────────────┐  ┌─────────────────┐
│  JV-Link 層     │  │  Parser 層      │  │  Persistence 層  │
│  JRAVanAPI      │  │  jv_data_parser │  │  database        │
│  (COM ラッパー)  │  │  JV-Data → 辞書  │  │  接続・UPSERT    │
└─────────────────┘  └─────────────────┘  └─────────────────┘
         │                    │                    │
         └────────────────────┴────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────┐
│  PostgreSQL (docs/database スキーマ)                              │
│  races, race_entries, horses, jockeys, trainers, ...             │
└─────────────────────────────────────────────────────────────────┘
```

### 1.2 データ取得の役割分担

| 役割 | 手段 | 目的 |
|------|------|------|
| **過去データの蓄積** | **load-data**（本CLI） | 指定期間のレース・出走馬・マスタ・オッズ・払戻・票数を一括取得し、DB に蓄積する。日次・週次・手動のバッチ実行を想定。 |
| **当日・発売中の継続取得** | **別プログラム（スケジュール用）** | タスクスケジューラで「当日または直近」を短い間隔で取得し、オッズ時系列（odds_tansyo_series）等を複数時点で蓄積する。同一テーブルに UPSERT。実装は別途。 |

load-data は**過去のデータを蓄積させる用**とし、発売中のストリームを継続取得する**スケジュール用の別プログラム**と役割を分ける。詳細は [operations-guide.md](operations-guide.md#44-データ取得の役割分担load-data-とスケジュール用プログラム) を参照。

### 1.3 データフロー（load-data 典型）

1. **CLI**: `load-data --start-date YYYY-MM-DD --end-date YYYY-MM-DD [--courses 01,02,...]` を解析。
2. **Orchestration**: JV-Link で RACE 等のデータ種別を指定して JVOpen → JVGets ループでバイトストリームを取得。
3. **Parser**: バイト列をレコードヘッダ（RECORD_ID）で判別し、RA/SE/UM 等ごとにパースして辞書化。
4. **Persistence**: レコード種別に応じてマスタを先に UPSERT（ゴースト対応）、続いて races → race_entries をトランザクション内で UPSERT。冗長フィールド（race_date, jockey_name, trainer_name 等）を同期。
5. **終了**: JVClose、ログ出力。

---

## 2. モジュール構成

### 2.1 パッケージ構成（src/jvstable）

| モジュール | 責務 | 依存 |
|------------|------|------|
| `cli` | コマンド解析、init-db / load-data の振り分け、日付・オプション検証。 | data_loader, database |
| `data_loader` | 期間・競馬場・データ種別に基づく取得オーケストレーション、JV-Link 読み込みループ、パース結果の永続化（レース単位トランザクション）、冗長フィールド同期。 | database, jra_api, jv_data_parser |
| `database` | 環境変数からの接続、エンジン作成、スキーマ初期化（設計書DDL）、トランザクション実行。 | pg8000, sqlalchemy, dotenv |
| `jra_api` | JV-Link COM ラッパー（JVInit, JVOpen, JVStatus, JVGets, JVClose）。Windows/32bit チェック、ProgID 試行。 | win32com, pythoncom |
| `jv_data_parser` | JV-Data バイト列のパース（RECORD_ID, RA, SE, UM 等）、Shift-JIS デコード、データクラス・辞書出力。 | 標準のみ（struct, dataclasses） |

### 2.2 新規・拡張モジュール（検討）

| モジュール | 役割 | 検討事項 |
|------------|------|----------|
| `etl/pipeline` | レコード種別ごとの ETL パイプライン（RA → races, SE → race_entries 等）を定義し、DataLoader から呼び出す。 | 既存 data_loader をリファクタして分離するか。 |
| `etl/mappers` | JV-Data 辞書から DB 行へのマッピング（jv_data_mapping.csv 連携）。 | マッピングをコード化するか、設定駆動にするか。 |
| `db/schema` | 設計書の DDL をバージョン管理（SQL ファイルまたは Alembic）。 | 現状は database.init_database_schema 内の文字列。設計書スキーマとの一致をどう保つか。 |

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

1. **マスタ**: courses（CS）→ horses（UM）→ jockeys（KS）→ trainers（CH）→ breeders（BR）→ owners（BN）。参照先不在時はゴーストレコード（is_stub=TRUE）を作成。
2. **レース**: races（RA）。race_id = YYYYKKJJRRNN 形式。
3. **出走馬**: race_entries（SE）。race_id, horse_number をキーに、race_date は races.date から冗長化。jockey_name, trainer_name は jockeys / trainers から取得して同期。

### 4.2 トランザクション方針

- **レース単位**: 1 race_id につき 1 トランザクション。races の UPSERT と、そのレースに属する race_entries の UPSERT を同一トランザクションで実行する。
- **デッドロック回避**: 複数レースを扱う場合は race_id 順にソートしてから処理する。

### 4.3 冗長フィールド同期

| フィールド | 取得元 | タイミング |
|------------|--------|------------|
| race_entries.race_date | races.date | race_entries 挿入時に races から取得して設定。 |
| race_entries.jockey_name | jockeys.jockey_name | jockey_cd で jockeys を参照して設定。 |
| race_entries.trainer_name | trainers.trainer_name | trainer_cd で trainers を参照して設定。 |
| race_entries.course_cd, track_cd, distance, track_condition_cd | races | race_entries 挿入時に races から取得して設定。 |
| race_entries.breed_cd | horses.breed_cd | horse_cd で horses を参照して設定（スナップショット）。 |

### 4.4 エラーハンドリング（Fail-Soft）

- 未知のレコード種別・不明フィールド: スキップし、エラーログテーブル（`error_logs`）に記録する。
- マスタ参照先不在: ゴーストレコードを作成し、処理を継続する。
- パース失敗: 当該レコードをスキップし、**エラーログテーブル**（`error_logs`。設計書は [docs/database/tables-auxiliary.md](../database/tables-auxiliary.md#5-error_logsエラーログ)）に記録する。全体は停止しない。
- JV-Link エラー: リトライ方針は 05-considerations に記載。致命的な場合は例外を上げて終了する。

### 4.5 非機能要件への対応（01-product-requirements 準拠）

| 要件 | 方針 |
|------|------|
| メモリ・リソース管理 | 大量期間の一括取得時は chunk 単位（例: 1ヶ月ごと）でコミット・リソース解放を行う。JV-Link および Python プロセスのクラッシュを防ぐ。 |
| タイムゾーン | PostgreSQL の日時型は `timestamp with time zone` を使用し、JST として扱うことを設計・ドキュメントで明文化する。 |
| マスタデータの鮮度 | スタブ（`is_stub = TRUE`）で作成したレコードは、後日正式データが届いたときに UPSERT により `is_stub = FALSE` へ昇格する。 |

---

## 5. スキーマとの対応

### 5.1 現状と設計書のギャップ

- **現状**: `database.init_database_schema` は `races`, `horses`, `race_results`, `odds` 等の簡易スキーマを定義している。
- **設計書**: `docs/database/tables-races.md`, `tables-master.md` 等では `race_id`(VARCHAR(12))、`race_entries`（パーティション、冗長フィールド多数）、マスタの is_stub、血統非正規化等が定義されている。
- **方針**: アプリケーションのスキーマ初期化を設計書の DDL に合わせて移行する。マイグレーションは 04-devops-operations および 05-considerations で扱う。

### 5.2 race_id 形式

- 設計書: `race_id` = YYYYKKJJRRNN（年4桁 + 月日4桁 + 競馬場2桁 + 回次2桁 + 日次2桁 + レース番号2桁）。
- JV-Data: RA の Year, MonthDay, JyoCD, Kaiji, Nichiji, RaceNum を結合して生成する。

---

## 6. 検討事項・決定事項（アーキテクチャ関連）

- **スキーマ DDL の管理方法**（**決定**・C05）: 単一 SQL ファイルでリポジトリ管理し、init-db で読み込んで実行する。Alembic はスキーマ変更が頻繁になってから検討。Phase 2 あたりに migration の仕組みを置く方針（01-product-requirements）。
- **パーサの拡張**（**決定**・C06）: 同一 `jv_data_parser` 内で種別ごとに関数分離（`parse_ra`, `parse_se`, `parse_um` 等）。種別が 10 以上になったらサブモジュール化を検討する。
- **並列取得**: COM（JV-Link）が並列取得に対応していないため、並列取得は不可。単一スレッドを前提として設計する。

詳細・更新履歴は [05-considerations.md](05-considerations.md) に記載する。
