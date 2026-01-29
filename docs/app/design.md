# Pythonアプリケーション設計書

本ドキュメントは、`jvstable` パッケージ（`src/jvstable` 配下）の現在の実装に基づく設計書である。

---

## 1. 概要

### 1.1 目的

- JRA-VAN Data Lab. SDK（JV-Link）経由で競馬データを取得し、PostgreSQL に保存する。
- コマンドラインから「DB初期化」と「期間指定でのデータ取得」を実行できるようにする。

### 1.2 技術スタック

| 項目 | 技術 |
|------|------|
| 言語 | Python 3.10 以上 3.13 未満 |
| パッケージ名 | `jvstable` |
| データ取得 | JV-Link（Windows COM、32bit 専用） |
| データベース | PostgreSQL（pg8000 ドライバ、SQLAlchemy） |
| 設定 | 環境変数（`.env`、`python-dotenv`） |

### 1.3 実行環境

- **JV-Link 利用時**: Windows、32bit Python 必須（COM オブジェクトの制約）。
- **init-db のみ**: Windows 以外でも、DB 接続可能であれば実行可能。

---

## 2. アーキテクチャ

### 2.1 レイヤー構成

```
┌─────────────────────────────────────────────────────────┐
│  CLI (cli.py)                                            │
│  argparse によるコマンド解析 → init_db / load_data 呼出  │
└─────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────┐
│  DataLoader (data_loader.py)                             │
│  期間・競馬場指定で JV-Link 取得 → パース → DB 保存       │
└─────────────────────────────────────────────────────────┘
         │                    │                    │
         ▼                    ▼                    ▼
┌──────────────┐   ┌──────────────────┐   ┌─────────────────┐
│ JRAVanAPI    │   │ jv_data_parser   │   │ database        │
│ (jra_api.py) │   │ (jv_data_parser  │   │ (database.py)   │
│ JV-Link COM  │   │  .py)            │   │ 接続・スキーマ   │
│ ラッパー     │   │ JV-Data バイト解析│   │ 初期化・INSERT  │
└──────────────┘   └──────────────────┘   └─────────────────┘
```

### 2.2 データフロー（load-data）

1. **CLI**: `load-data --start-date YYYY-MM-DD --end-date YYYY-MM-DD [--courses 01,02,...]` を解析。
2. **DataLoader.load_race_data**:
   - `JRAVanAPI.jv_open(dataspec="RACE", fromtime=YYYYMMDD000000, option=1)` で蓄積系データ取得要求。
   - 必要なら `jv_status()` でダウンロード完了をポーリング。
   - `jv_gets(buffer_size)` でバイト配列を取得し、ループで全レコードを読み込み。
3. **jv_data_parser**: バイト列 → レコードヘッダ（RECORD_ID）・レース詳細（RA）をパースし、辞書で返す。
4. **DataLoader**: レース詳細（RA）のみ対象に、競馬場フィルタを適用し、`_save_parsed_race_data` で DB に保存。
5. **database**: SQLAlchemy で `races` テーブルに INSERT（ON CONFLICT で更新）。必要に応じて `horses` / `race_results` / `odds` 用のメソッドも用意済み（現状はレース情報のみ保存）。

### 2.3 依存関係（パッケージ内）

```
cli.py          → data_loader, database
data_loader.py  → database, jra_api, jv_data_parser
database.py     → （外部: pg8000, sqlalchemy, dotenv）
jra_api.py      → （外部: win32com, pythoncom）
jv_data_parser.py → （外部なし、標準のみ）
```

---

## 3. モジュール一覧と責務

| モジュール | 責務 |
|------------|------|
| `cli` | コマンドライン引数の解析、init-db / load-data の振り分け、日付バリデーション。 |
| `data_loader` | 期間・競馬場を指定したレースデータ取得オーケストレーション、JV-Link 読み込みループ、パース結果の DB 保存。 |
| `database` | 環境変数からの DB 接続文字列生成、SQLAlchemy エンジン作成、スキーマ初期化（races / horses / race_results / odds）、pg8000 生接続の取得。 |
| `jra_api` | JV-Link COM のラッパー（JVInit, JVOpen, JVStatus, JVGets, JVClose 等）、Windows/32bit チェック、ProgID の複数試行。 |
| `jv_data_parser` | JV-Data バイト列のパース（レコードヘッダ、RA レース詳細）、Shift-JIS デコード、データクラス（RECORD_ID, RACE_ID, RACE_INFO 等）。 |

---

## 4. モジュール詳細

### 4.1 cli.py

- **役割**: エントリポイント。`.env` をプロジェクトルートから読込み、ロギング設定後にコマンドを実行する。
- **プロジェクトルート**: `Path(__file__).parent.parent.parent`（`src/jvstable/cli.py` から見てプロジェクトルート）。
- **コマンド**:
  - `init-db`: `init_db()` → `create_engine_from_env()` と `init_database_schema(engine)` を実行。
  - `load-data`: `--start-date`, `--end-date` 必須、`--courses` 任意。日付を `YYYY-MM-DD` でパースし、`DataLoader().load_race_data(start, end, course_list)` を呼ぶ。
- **未指定時**: `parser.print_help()` を表示。

### 4.2 data_loader.py

- **クラス**: `DataLoader`
  - **コンストラクタ**: `db_engine`, `jra_api` を省略時は環境変数からエンジン作成および `JRAVanAPI()` を新規作成。
- **主要メソッド**:
  - `load_race_data(start_date, end_date, courses=None)`  
    指定期間のレースデータを JV-Link で取得し、パース後に DB に保存。  
    - 内部: `jv_open("RACE", fromtime=YYYYMMDD000000, 1)` → `_wait_for_download` → `_read_and_save_data`。
  - `_read_and_save_data(readcount, courses)`  
    `jv_gets(60000)` をループし、`parse_record_header` / `parse_race_record` で RA のみ処理。競馬場フィルタ後 `_save_parsed_race_data` で保存。
  - `_save_parsed_race_data(race_data)`  
    `race_id` / `race_info` から `race_id` 文字列と日付・コース・レース番号等を組み立て、`_insert_race` で 1 件ずつ UPSERT。
- **プライベートメソッド**: `_insert_race`, `_insert_horse`, `_insert_race_result`, `_insert_odds`（現状はレース挿入のみ使用、他は将来用）。

### 4.3 database.py

- **接続**:
  - `get_db_connection_string(host, port, database, user, password)`  
    `postgresql+pg8000://...` 形式の文字列を返す。
  - `create_engine_from_env()`  
    `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` を読み、SQLAlchemy の `create_engine` で返す。デフォルト DB 名は `jvstable_db`。
  - `get_pg8000_connection(...)`  
    pg8000 の生接続を返す（将来のバイナリ連携等用）。
- **スキーマ**: `init_database_schema(engine)`  
  - テーブル: `races`, `horses`, `race_results`, `odds` を `CREATE TABLE IF NOT EXISTS` で作成。
  - インデックス: `idx_races_date`, `idx_races_course`, `idx_race_results_*`, `idx_odds_race_id`。
  - トリガー: 各テーブルの `updated_at` を `BEFORE UPDATE` で更新する関数とトリガーを定義。
- **注意**: トリガーは `EXECUTE FUNCTION update_updated_at_column()` を使用（PostgreSQL 11 以降で有効）。

### 4.4 jra_api.py

- **クラス**: `JRAVanAPI`
  - **前提**: Windows かつ 32bit Python。それ以外では初期化時に `RuntimeError`。
- **初期化**: ProgID を `JVDTLab.JVLink`, `JVDTLabLib.JVLink`, `JRAVAN.JRAVAN` の順で試行。`JVInit(app_id)` が 0 でなければエラー。COM 未登録系エラー時は次の ProgID を試す。
- **主なメソッド**:
  - `jv_open(dataspec, fromtime, option)`  
    戻り値: `(return_code, readcount, downloadcount, lastfiletimestamp)`。出力パラメータは `VARIANT` で byref 渡し。
  - `jv_status()`  
    ダウンロード完了ファイル数。
  - `jv_gets(buffer_size)`  
    バイト配列でデータ取得。戻り値: `(return_code, data: bytes | None, filename)`。return_code > 0 でデータあり、-1 でファイル切替、0 で EOF。
  - `jv_close()`, `jv_cancel()`, `jv_set_ui_properties()`  
    終了・キャンセル・設定ダイアログ。
- **非推奨**: `get_race_list`, `get_race_result`, `get_odds`, `get_horse_info` は `NotImplementedError` で、JVOpen/JVGets 利用を促す。

### 4.5 jv_data_parser.py

- **データクラス**（JV-Data 構造に合わせたバイト解析）:
  - `YMD`, `HMS`: 年月日・時分秒。
  - `RECORD_ID`: レコード種別（2 バイト）、データ区分（1 バイト）、作成年月日。
  - `RACE_ID`: 年・月日・場コード・回次・日次・レース番号。
  - `RACE_INFO`: レース名（本題・略称等）、重賞回数等。
- **ユーティリティ**: `_extract_string(data, offset, length)`（Shift-JIS デコード、NULL/末尾空白除去）、`_extract_bytes`。
- **公開関数**:
  - `parse_record_header(data: bytes)`  
    先頭 11 バイトから `RECORD_ID` を返す。失敗時は `None`。
  - `parse_race_record(data: bytes)`  
    `record_spec == "RA"` の場合のみ、`RACE_ID` と `RACE_INFO` をパースし、辞書（`race_id`, `race_info` 等）を返す。失敗時は `None`。

---

## 5. 設定・環境変数

| 変数名 | 説明 | デフォルト（コード側） |
|--------|------|---------------------------|
| `DB_HOST` | PostgreSQL ホスト | `localhost` |
| `DB_PORT` | ポート | `5432` |
| `DB_NAME` | データベース名 | `jvstable_db` |
| `DB_USER` | ユーザ名 | `myuser` |
| `DB_PASSWORD` | パスワード | `mypassword` |

`.env` はプロジェクトルートに配置し、`cli.py` および `database.py` の読み込み時に使用する。

---

## 6. コマンド一覧

| コマンド | 説明 |
|----------|------|
| `python -m jvstable.cli init-db` | データベーススキーマを初期化する（テーブル・インデックス・トリガー作成）。 |
| `python -m jvstable.cli load-data --start-date YYYY-MM-DD --end-date YYYY-MM-DD [--courses 01,02,...] [--odds-minimal]` | 指定期間のレースデータを JV-Link から取得し、DB に保存する。競馬場は省略時は全場。`--odds-minimal` で単複オッズのみ・時系列なし（負荷軽減）。 |
| 引数なし | ヘルプを表示する。 |

---

## 7. 今後の拡張（実装済みメソッドの利用）

- `DataLoader._insert_horse`, `_insert_race_result`, `_insert_odds` は実装済み。出走馬・結果・オッズを保存するデータ種別（SE 等）のパースと連携を行うと、同一パイプラインで DB まで投入できる。
- スキーマは `docs/database` の設計書と突き合わせて、`race_entries` 中心の本設計に合わせたテーブルへ移行する検討が可能。

---

## 8. 関連ドキュメント

- データベース設計: `docs/database/overview.md`
- API・JV-Data 参照: `.cursor/rules/api-reference.mdc`（`docs/database/materials`）
