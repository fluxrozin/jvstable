# Phase 1 実装計画

Phase 1（MVP）の実装を、依存関係に基づく実行順序とステップごとの成果物・検証方法で整理した実装計画である。タスク ID と工数は [06-roadmap.md](06-roadmap.md) に準拠する。

---

## 1. 目的とスコープ

| 項目 | 内容 |
|------|------|
| **目的** | 設計書（docs/database）のスキーマに基づき、RA（レース詳細）・SE（馬毎レース情報）および必要マスタ（UM, KS, CH, BN, BR）を JV-Link から取得し、PostgreSQL に保存できるようにする。 |
| **スコープ** | init-db（設計書 DDL）、load-data（RA/SE/UM/KS/CH/BN/BR）、CLI（init-db / load-data）、リトライ・ログファイル・3 年超警告、単体・結合テスト、受け入れチェックリスト、README / TROUBLESHOOTING 更新。 |
| **工数** | 約 22 人日。 |
| **完了条件** | [06-roadmap.md 3.7 Phase 1 完了条件](06-roadmap.md#37-phase-1-完了条件) を満たすこと。 |

---

## 2. 実装順序（依存関係）

```
Step 1 スキーマ基盤 (T1-1→T1-2→T1-3)
    ↓
Step 2 パーサ拡張 (T1-4, T1-5 → T1-6)
    ↓
Step 3 マスタ・races の永続化 (T1-7, T1-8)
    ↓
Step 4 race_entries・トランザクション・ループ (T1-9→T1-10→T1-11)
    ↓
Step 5 CLI・リトライ・ログ (T1-12, T1-13, T1-14)  ※Step 4 と並行可能
    ↓
Step 6 テスト・ドキュメント (T1-15, T1-16, T1-17, T1-18)
```

---

## 3. ステップ別実施計画

### Step 1: スキーマ基盤（3 人日）

**目標**: 設計書の DDL を単一 SQL ファイルで管理し、init-db で実行できるようにする。

| 順 | タスク | 実施内容 | 成果物 | 検証方法 | 工数 |
|----|--------|----------|--------|----------|------|
| 1 | T1-1 | tables-races.md から races, race_entries（パーティション含む）の DDL を抽出し、1 ファイルにまとめる。tables-master.md から horses, jockeys, trainers, breeders, owners の DDL を追記。インデックス・トリガー・制約を設計書どおりに含め、実行順序を整理する。 | `schemas/init.sql`（または docs/database 配下の 1 ファイル） | ファイルが存在し、CREATE TABLE / INDEX / TRIGGER が含まれること。 | 1.5 |
| 2 | T1-2 | database モジュールで SQL ファイルパスを引数または既定値で受け取り、ファイルを読み込んで実行する。既存の埋め込み DDL を削除する。 | `database.py` の init_database_schema の変更、プロジェクト内の init.sql パス | `uv run python -m jvstable.cli init-db` がエラーなく完了すること。 | 1 |
| 3 | T1-3 | init-db 実行後、race_entries のパーティションが年単位で作成されていること、必須インデックス・FK が存在することを確認する。 | 確認結果の記録（任意: テストスクリプトまたは手動チェックリスト） | 指定 DB に races, race_entries（パーティション付き）, horses, jockeys 等が存在すること。 | 0.5 |

**Step 1 完了条件**: `uv run python -m jvstable.cli init-db` で設計書どおりのスキーマが作成され、パーティション・インデックスが確認できること。

---

### Step 2: パーサ拡張（5 人日）

**目標**: RA/SE に加え、UM, KS, CH, BN, BR のパースを jv_data_parser に追加し、レコード種別でルーティングする。

| 順 | タスク | 実施内容 | 成果物 | 検証方法 | 工数 |
|----|--------|----------|--------|----------|------|
| 1 | T1-4 | JVData_Specifications_format.csv で UM のバイトレイアウトを確認。データクラスまたは辞書用フィールドを定義。from_bytes / parse_um を実装し、horses 用の辞書を返す。Shift-JIS デコード・トリムを適用。 | `jv_data_parser.py` の parse_um、UM 用データクラス（任意） | 固定バイト列 fixture で parse_um を呼び、期待辞書と一致すること。 | 2 |
| 2 | T1-5 | KS, CH, BN, BR の構造を materials で確認。parse_ks, parse_ch, parse_bn, parse_br を実装。各パーサの単体テスト（fixture）を追加。 | parse_ks, parse_ch, parse_bn, parse_br、各単体テスト | 各パーサに fixture を渡し、期待辞書と一致すること。 | 2.5 |
| 3 | T1-6 | レコードヘッダの record_spec で RA/SE/UM/KS/CH/BN/BR を判別し、対応するパーサを呼ぶ dispatch（例: parse_record または種別別分岐）を実装する。 | レコード種別ルーティング処理 | 各 record_spec のバイト列で正しいパーサが呼ばれ、辞書が返ること。 | 0.5 |

**Step 2 完了条件**: RA/SE/UM/KS/CH/BN/BR のバイト列をパースし、設計書のフィールド名と対応した辞書が得られること。単体テストが通ること。

---

### Step 3: マスタ・races の永続化（3.5 人日）

**目標**: マスタの UPSERT とゴーストレコード、races の UPSERT（RA から）を実装する。

| 順 | タスク | 実施内容 | 成果物 | 検証方法 | 工数 |
|----|--------|----------|--------|----------|------|
| 1 | T1-7 | horses の UPSERT（ON CONFLICT、キー horse_cd）。jockeys, trainers, owners, breeders の UPSERT（キー各_cd）。参照先不在時は is_stub=TRUE で挿入。DataLoader から「マスタを先に流す」順序を組み込む。 | マスタ用 UPSERT 関数・DataLoader 内のマスタ保存フロー | 存在しない horse_cd を参照する SE を流したときに horses に is_stub=TRUE の行が作成され、FK エラーにならないこと。 | 2.5 |
| 2 | T1-8 | RA パース結果から race_id（YYYYKKJJRRNN）を生成。races テーブル用 INSERT ... ON CONFLICT を実装。事前・事後フィールドのマッピングを設計書と突合。 | race_id 生成ロジック、races 用 UPSERT | RA の fixture を流したときに races に 1 行挿入され、race_id が正しい形式であること。 | 1 |

**Step 3 完了条件**: マスタがコードをキーに UPSERT され、ゴーストが作成されること。RA から races に 1 件保存できること。

---

### Step 4: race_entries・トランザクション・ループ（4.5 人日）

**目標**: race_entries の UPSERT と冗長フィールド同期、レース単位トランザクション、JVGets ループでの種別判別・保存順序を実装する。

| 順 | タスク | 実施内容 | 成果物 | 検証方法 | 工数 |
|----|--------|----------|--------|----------|------|
| 1 | T1-9 | SE パース結果から race_entries 用の行を組み立てる。race_date を races.date から取得。jockey_name / trainer_name を jockeys / trainers から取得。course_cd, track_cd, distance, track_condition_cd を races から取得。INSERT ... ON CONFLICT（race_id, horse_number, race_date 等）を実装。 | race_entries 用 UPSERT、冗長フィールド同期ロジック | 同一 race_id で races と race_entries を保存したとき、race_entries.race_date が races.date と一致し、jockey_name 等が入ること。 | 2.5 |
| 2 | T1-10 | 1 race_id につき 1 トランザクションで races + 当該 race_entries をまとめてコミットする。 | DataLoader 内のトランザクション境界 | 途中で失敗した場合、当該 race_id 分がロールバックされ、他レースはコミットされていること。 | 0.5 |
| 3 | T1-11 | JVOpen で取得するデータ種別（RACE およびマスタ種別）の指定方法を整理。JVGets ループで RA/SE/UM/KS/CH/BN/BR を判別し、マスタ→races→race_entries の順で保存するフローを実装。 | DataLoader.load_race_data の整理、種別別保存フロー | モックで RA+SE のバイト列を返したときに、races と race_entries に期待どおり保存されること（結合テストで検証）。 | 1.5 |

**Step 4 完了条件**: load-data の一連の流れで、マスタ→races→race_entries の順で保存され、冗長フィールドが同期されていること。レース単位でトランザクションが切られていること。

---

### Step 5: CLI・リトライ・ログ（1.25 人日）

**目標**: JVOpen / JVGets のリトライ、3 年超警告、ログファイル出力を実装する。Step 4 と並行して実施可能。

| 順 | タスク | 実施内容 | 成果物 | 検証方法 | 工数 |
|----|--------|----------|--------|----------|------|
| 1 | T1-12 | 一時エラー時に 1s / 2s / 4s の待機後に再試行するユーティリティを実装。jra_api または data_loader の呼び出し箇所にリトライを組み込む。 | retry ユーティリティ、data_loader または jra_api のリトライ呼び出し | モックで一時エラーを返したときに最大 3 回まで再試行されること。 | 0.5 |
| 2 | T1-13 | --start-date / --end-date の差が 3 年を超える場合に警告ログまたはメッセージを出す。 | cli 内の日付チェック、警告メッセージ | 3 年超の期間を指定したときに警告が表示されること。 | 0.25 |
| 3 | T1-14 | --log-file オプションを追加し、指定パスにログを書き出す。 | cli の --log-file、FileHandler の追加 | --log-file path 指定で該当ファイルにログが出力されること。 | 0.5 |

**Step 5 完了条件**: リトライが動作すること、3 年超で警告が出ること、--log-file でファイルにログが出力されること。

---

### Step 6: テスト・ドキュメント（4.75 人日）

**目標**: JRAVanAPI モックによる結合テスト、結合テスト用 DB の init-db 実行、受け入れチェックリストの作成、README / TROUBLESHOOTING の更新を行う。

| 順 | タスク | 実施内容 | 成果物 | 検証方法 | 工数 |
|----|--------|----------|--------|----------|------|
| 1 | T1-15 | JRAVanAPI の jv_open / jv_gets / jv_close をモックする fixture を用意。RA+SE の fixture バイト列を返すテストを書き、races / race_entries に期待どおり保存されることを検証。 | tests/ 配下の結合テスト、モック fixture | pytest で結合テストが通り、races / race_entries の件数・代表フィールドが期待と一致すること。 | 1.5 |
| 2 | T1-16 | CI またはローカルでテスト用 PostgreSQL を起動する手順を用意。各結合テストの開始時に init-db（または DROP/CREATE）でクリーンな状態にする。 | pytest fixture または conftest.py、CI 設定（任意） | 結合テスト実行時にテスト用 DB がクリーンな状態で用意され、テストが再現可能であること。 | 1 |
| 3 | T1-17 | 01-product-requirements の受け入れ条件をチェックリスト形式（Markdown 表など）にまとめる。 | docs/app/ または 01 内の受け入れチェックリスト | 全項目が「実施内容・期待結果」で記載され、リリース判定に使えること。 | 0.5 |
| 4 | T1-18 | README にセットアップ（.env, init-db）、load-data の実行例（期間・競馬場指定）を追記。TROUBLESHOOTING に JV-Link エラー・32bit Python・DB 接続エラー等を整理。--log-file、初回フルロード 3 年分・分割実行の案内を追記。 | README.md, TROUBLESHOOTING.md の更新 | 新規利用者が README のみで init-db / load-data を実行でき、障害時に TROUBLESHOOTING を参照できること。 | 1.75 |

**Step 6 完了条件**: 結合テストが CI またはローカルで通り、受け入れチェックリストの全項目が合格すること。README / TROUBLESHOOTING が更新されていること。

---

## 4. スケジュール例

1 人でフルタイムに近いペースで進める場合の目安（人日を営業日で割った目安）。

| 週 | ステップ | 内容 | 累計工数 |
|----|----------|------|----------|
| 1 週目 | Step 1, Step 2 前半 | スキーマ基盤（3 人日）、パーサ UM（2 人日） | 5 人日 |
| 2 週目 | Step 2 後半, Step 3 | パーサ KS/CH/BN/BR とルーティング（3 人日）、マスタ・races 永続化（3.5 人日） | 11.5 人日 |
| 3 週目 | Step 4, Step 5 | race_entries・トランザクション・ループ（4.5 人日）、CLI・リトライ・ログ（1.25 人日） | 17.25 人日 |
| 4 週目 | Step 6 | テスト・ドキュメント（4.75 人日）、受け入れ確認・バグ修正のバッファ | 22 人日 |

※ 並行作業やレビュー・環境準備の時間は含めていない。実態に応じて調整する。

---

## 5. 成果物一覧（Phase 1 完了時）

| 種別 | 成果物 |
|------|--------|
| コード | `schemas/init.sql`（または指定パスの DDL ファイル）、`database.py` の init_database_schema 変更、`jv_data_parser.py` の parse_um / parse_ks / parse_ch / parse_bn / parse_br とルーティング、DataLoader のマスタ・races・race_entries 保存フロー、リトライ・ログファイル・3 年超警告の実装。 |
| テスト | パーサの単体テスト、JRAVanAPI モックを用いた結合テスト、結合テスト用 DB の init-db 実行手順。 |
| ドキュメント | 受け入れチェックリスト、README のセットアップ・実行例・ログ・3 年分案内、TROUBLESHOOTING の JV-Link・DB 項目。 |

---

## 6. 関連ドキュメント

- ロードマップ（タスク・工数詳細）: [06-roadmap.md](06-roadmap.md)
- プロダクト要件・受け入れ条件: [01-product-requirements.md](01-product-requirements.md)
- アーキテクチャ・ETL 設計: [02-architecture.md](02-architecture.md)
- 品質・テスト戦略: [03-quality-testing.md](03-quality-testing.md)
- データベース設計（DDL 参照）: [../database/tables-races.md](../database/tables-races.md), [../database/tables-master.md](../database/tables-master.md)
- ETL 戦略・マッピング: [../database/etl-strategy.md](../database/etl-strategy.md)
