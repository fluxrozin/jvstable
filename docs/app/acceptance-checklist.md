# Phase 1 受け入れチェックリスト

[01-product-requirements.md](01-product-requirements.md) の受け入れ条件をチェックリスト形式にまとめたものである。リリース判定に利用する。

---

## 1. スキーマ初期化（F01）

| # | 実施内容 | 期待結果 | 確認 |
|---|----------|----------|------|
| 1 | `uv run python -m jvstable.cli init-db` を実行する | エラーなく完了すること | ☐ |
| 2 | 指定 DB に設計書で定義された全ベーステーブルが存在する | races, race_entries, horses, jockeys, trainers, breeders, owners に加え、courses, course_records, code_masters, odds, odds_win_history, pedigree_closure, error_logs, audit_logs 等が作成されていること。一覧は [operations-guide.md](operations-guide.md) の「init-db で作成されるテーブル」を参照 | ☐ |
| 3 | `race_entries` のパーティションが年単位で存在する | 設計書どおりのパーティションが作成されていること | ☐ |
| 4 | 必須インデックス・FK が存在する | 設計書どおりのインデックス・FK が作成されていること | ☐ |

---

## 2. レース詳細の取得・保存（F02）

| # | 実施内容 | 期待結果 | 確認 |
|---|----------|----------|------|
| 1 | 指定期間・競馬場で `load-data` を実行する | RA が取得され、`races` に保存されること | ☐ |
| 2 | `race_id` が YYYYKKJJRRNN（12文字）形式である | 正しい形式で保存されていること | ☐ |
| 3 | 同一レースを再実行する | 重複なく UPSERT され、データが二重にならないこと | ☐ |

---

## 3. 出走馬情報の取得・保存（F03）

| # | 実施内容 | 期待結果 | 確認 |
|---|----------|----------|------|
| 1 | RA+SE が含まれる期間で `load-data` を実行する | SE が取得され、`race_entries` に保存されること | ☐ |
| 2 | 同一レース内で `horse_number` が一意である | 重複なく保存されていること | ☐ |
| 3 | `race_entries.race_date` が `races.date` と一致する | 冗長フィールドが同期されていること | ☐ |
| 4 | `jockey_name`, `trainer_name` が設定されている | マスタから取得した冗長フィールドが入っていること | ☐ |

---

## 4. マスタの取得・保存（F04）

| # | 実施内容 | 期待結果 | 確認 |
|---|----------|----------|------|
| 1 | UM/KS/CH/BN/BR が含まれるデータで `load-data` を実行する | 各マスタテーブルに UPSERT されること | ☐ |
| 2 | コードをキーに重複がない | 同一コードで二重にならないこと | ☐ |
| 3 | FK 参照先が存在しない場合（例: SE の horse_cd が horses にない） | ゴーストレコード（`is_stub=TRUE`）が作成され、FK エラーで停止しないこと | ☐ |

---

## 5. 期間・競馬場指定（F05）

| # | 実施内容 | 期待結果 | 確認 |
|---|----------|----------|------|
| 1 | `--start-date` / `--end-date` を指定して実行する | 指定どおりの範囲のみが対象となること | ☐ |
| 2 | `--courses` で競馬場コードを指定する | 指定した競馬場のデータのみ取得されること | ☐ |

---

## 6. 非機能・CLI

| # | 実施内容 | 期待結果 | 確認 |
|---|----------|----------|------|
| 1 | JVOpen が一時エラー（return_code != 0）を返す | 1s / 2s / 4s 待機後に再試行されること | ☐ |
| 2 | 期間が 5 年を超える指定で実行する | 警告ログまたはメッセージが表示されること | ☐ |
| 3 | `--log-file` でパスを指定して実行する | 指定ファイルにログが出力されること | ☐ |
| 4 | 実行ログ・エラーログが残る | 障害調査に利用できること | ☐ |

---

## 7. 非機能要件（データ完全性・拡張性）

[01-product-requirements.md](01-product-requirements.md) の非機能要件（メモリ・リソース管理、欠損検知、マスタデータの鮮度、タイムゾーン、マイグレーション戦略）を満たすことを確認する。

| # | 実施内容 | 期待結果 | 確認 |
|---|----------|----------|------|
| 1 | 大量期間（例: 1 年以上）で load-data を実行する | chunk 単位（例: 1ヶ月ごと）でコミット・リソース解放が行われ、プロセスがクラッシュしないこと | ☐ |
| 2 | 特定日付のデータが JV-Link 側で欠けている想定で運用する | 欠損日・欠損範囲を検知する仕組み（ログまたはレポート）があり、再取得可能であること | ☐ |
| 3 | スタブ（is_stub=TRUE）で登録されたマスタに、後から正式データを流す | UPSERT により is_stub=FALSE に更新され、正規データで上書きされること | ☐ |
| 4 | スキーマの日時型カラムを確認する | timestamp with time zone を使用し、JST として扱うことが設計・ドキュメントで明文化されていること | ☐ |

| 5 | 既存DBへマイグレーションを適用する（任意） | `uv run alembic upgrade head` で未適用リビジョンが適用され、データが保持されたままカラム追加等ができること。初回は現行スキーマ適用済みの場合は `uv run alembic stamp head` で同期する。手順は [operations-guide.md](operations-guide.md) 6.6 を参照 | ☐ |

※ スキーマ変更（マイグレーション）は M3-5 で Alembic を導入済み。既存DBへの適用は上記 5 で検証する。

---

## 8. 結合テスト

結合テストは **本番・開発用 DB と別の DB**（`DB_NAME` に `_test` を付けた名前。例: jvstable_db_test）に接続する。**テスト用 DB は実行前に自動作成され、終了後に自動削除される**ため、手動で DB を作成する必要はない。postgres への接続（同一ホスト・ユーザ）ができればよい。

| # | 実施内容 | 期待結果 | 確認 |
|---|----------|----------|------|
| 1 | テスト用 PostgreSQL を起動し、`.env` で接続情報（DB_HOST, DB_PORT, DB_USER, DB_PASSWORD）を設定する | `uv run pytest -m integration` が実行できること | ☐ |
| 2 | 結合テストを実行する | races / race_entries の件数・代表フィールドが期待と一致すること | ☐ |

---

## 9. Phase 2 受け入れ（コース・check-stubs・ログ）

| # | 実施内容 | 期待結果 | 確認 |
|---|----------|----------|------|
| 1 | `init-db` 実行後、`courses` テーブルが存在する | Phase 2 DDL が適用されていること | ☐ |
| 2 | CS を含むデータで `load-data` を実行する | `courses` に UPSERT されること | ☐ |
| 3 | `uv run python -m jvstable.cli check-stubs` を実行する | 7 日以上 is_stub=TRUE のレコードがテーブル別・件数付きで表示されること | ☐ |
| 4 | `--log-file` を指定せずに `load-data` を実行する | 既定で `logs/jvstable.log` にログが出力されること | ☐ |
| 5 | 環境変数 `LOG_LEVEL=DEBUG` で実行する | より詳細なログが出力されること | ☐ |

---

## 確認結果（コード・ドキュメント突合）

以下はコード・ドキュメントの突合により確認した結果である。☐ は**手動または実機での実行確認**が残る項目を示す。

### 実装・仕様で充足している項目

| セクション | 項目 | 根拠 |
|------------|------|------|
| **1. スキーマ初期化** | init-db コマンド、テーブル作成、パーティション、FK | `cli.py` の init-db、`schemas/init.sql` に CREATE TABLE / PARTITION BY RANGE / FK が定義。operations-guide に「init-db で作成されるテーブル」一覧あり。 |
| **2. レース詳細** | race_id 12 文字・UPSERT | `loaders/_common.py` の `race_id_string_from_dict` で 12 文字生成。`loaders/races.py` で ON CONFLICT DO UPDATE。 |
| **3. 出走馬** | race_date 同期・jockey_name/trainer_name | `sync_race_entries_redundant` で races から同期。`_build_race_entry_params` で jockey_name/trainer_name をマスタから設定。 |
| **4. マスタ** | UM/KS/CH/BN/BR の UPSERT・ゴースト | `loaders/masters.py` で各マスタの ON CONFLICT DO UPDATE。参照先不在時は is_stub=TRUE で挿入（ensure_stub_*）。 |
| **5. 期間・競馬場** | --start-date / --end-date / --courses | `cli.py` に `--start-date`, `--end-date`, `--courses` が定義され、data_loader に渡されている。 |
| **6. 非機能・CLI** | リトライ 1s/2s/4s、5 年超警告、--log-file、ログ | `retry.with_retry` で delays=(1,2,4)。cli で 5 年超で警告ログ。`_DEFAULT_LOG_FILE = logs/jvstable.log`、--log-file オプションあり。LOG_LEVEL でコンソールレベル切替。 |
| **7. 非機能** | chunk 単位コミット、スタブ上書き | data_loader で 1 レース単位・バッチ単位で commit。masters の ON CONFLICT で is_stub=EXCLUDED.is_stub により後から正式データで上書き可能。 |
| **8. 結合テスト** | テスト用 DB・integration マーカー | conftest で create_test_database / drop_test_database、DB_NAME に_test を付与。pytest -m integration で実行可能。 |
| **9. Phase 2** | courses、check-stubs 7 日、既定ログ、LOG_LEVEL | init.sql に courses。check_stubs.py で_STUB_DAYS_THRESHOLD=7、テーブル別・件数表示。cli で既定 logs/jvstable.log、LOG_LEVEL で DEBUG 等。 |

### 手動・実機確認が必要な項目

- **1.1〜1.4, 2.1〜2.3, 3.1〜3.4, 4.1〜4.3, 5.1〜5.2**: 実機で init-db / load-data を実行し、DB のテーブル・データを目視またはクエリで確認する必要がある。
- **6.1**: 一時エラーを意図的に発生させてリトライ動作を確認する必要がある。
- **8.1〜8.2**: PostgreSQL を起動し `uv run pytest -m integration` を実行して確認する必要がある。
- **9.1〜9.5**: CS 取得・check-stubs 実行・ログ出力先・LOG_LEVEL を実機で確認する必要がある。

### 要確認・ギャップ

| セクション | 項目 | 状況 |
|------------|------|------|
| **7.2** | 欠損日・欠損範囲の検知 | データなし時はログに「スキップ」「readcount=0」等が出力され、再取得は同一期間の load-data 再実行で可能。**欠損日を一覧する専用レポート・コマンドは未実装**。ログから把握する運用で部分充足。 |
| **7.4** | 日時型と JST の明文化 | **解消済み**。schemas/init.sql の日時型をすべて `TIMESTAMP WITH TIME ZONE` に変更した。JST は接続プールの connect イベントで `SET timezone = 'Asia/Tokyo'` を実行する方式で適用（02-architecture に記載）。トリガー内の現在時刻は `CURRENT_TIMESTAMP` のみ使用（`CURRENT_TIMESTAMP WITH TIME ZONE` は誤りで syntax error になる）。 |
