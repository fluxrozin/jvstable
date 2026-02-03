# 実装ロードマップ

競馬データ取得〜PostgreSQL保存アプリケーションの実装を、設計書（01〜05）および決定済み検討事項（[05-considerations.md](05-considerations.md)）に基づき段階的に進めるためのロードマップである。タスクを細分化し、工数（人日）を付与する。

---

## 1. 実装状況（現時点）

| フェーズ | 状態 | 備考 |
|----------|------|------|
| **Phase 1** | **完了** | init-db（schemas/init.sql, schemas/seeds/code_masters.sql）、load-data（RA/SE/UM/KS/CH/BN/BR）、マスタ・races・race_entries の UPSERT、ゴースト・冗長フィールド同期、リトライ（retry.with_retry）、5年超警告・--log-file・LOG_LEVEL、check-stubs CLI、seed-code-masters、README/TROUBLESHOOTING/operations-guide 整備済み。結合テストは conftest（db_engine, create_test_database）と test_data_loader_integration（JRAVanAPI モック・RA+SE fixture）で検証。 |
| **Phase 2** | **完了** | CS（コース）・O1〜O4（オッズ。O5/O6 は投入しない）・HR（払戻）・H1/H6（票数）・HC/WC（調教）のパースと courses / odds / odds_win_history / payouts / ticket_counts / training_records への保存。check-stubs 実装済み。CS/HC/WC は data_loader 内の_upsert_course /_upsert_training_record で処理。永続化は loaders（masters, races, odds, _common）に分割済み（02-architecture §2.1 参照）。load-data は --phase（省略時は races→odds を一連で実行、masters/races/odds で単体指定可）・--setup で制御。 |
| **仕上げ・品質** | **完了** | M2.5-1: races の weather_cd_before 等は方針 A（現状未対応）で 43-etl-column-gap に注記。M2.5-2: race_entries は 43-etl-column-gap と loaders/races.py 突合済み。M2.5-3: training_records の evaluation_rank / training_comment / race_id は JV HC/WC に該当なしと文書化。M2.5-4: ミニマムデータセットを 03-quality-testing §6.1 と README に記載。M2.5-5: 初回フルロード案内を README / TROUBLESHOOTING に記載。T2.5-6 で検証済み。 |
| **Phase 3** | **完了** | M3-1〜M3-5 実装済み。Alembic で既存DB向けマイグレーションを管理。新規環境は init-db、既存DBは `alembic upgrade head` / 初回は `alembic stamp head`。役割分担・手順は operations-guide 6.6 と database-design.mdc §16 に記載。 |

**実装・プロジェクトとの対応**: 決定済み事項とファイル・モジュールの対応は [05-considerations.md](05-considerations.md) の「実装・プロジェクトとの対応」を参照する。

**仕上げ・品質の詳細**（[43-etl-column-gap.md](../database/43-etl-column-gap.md) 参照）:

- **races**: `weather_cd_before`, `track_condition_cd_before`, `track_moisture_before` は WE で取得可能だが速報時のみ・セットアップでは取得不可のため方針 A（現状未対応）で注記済み。post_corner_info, post_record_type, post_record_time 等は投入済み。
- **race_entries**: 43-etl-column-gap と loaders/races.py の _RACE_ENTRY_BULK_COLUMNS / _build_race_entry_params を突合済み。body_weight, is_cancelled, dm_*, post_time_sec, post_margin_length 等は投入済み。
- **horses**: status は投入済み。sale_* は UM 以外または別仕様で必要に応じ拡張可能。
- **training_records**: track_condition は WC の BabaAround から投入済み。evaluation_rank, training_comment, race_id は JVData_Struct.cs で JV_HC_HANRO / JV_WC_WOOD に該当フィールドなしと確認済みのため未投入。

### 1.1 既知のボトルネック（load-data phase=races）— **M3-1 で解消済み**

**現象**（対策前）: `load-data --phase races` 実行時、ログ上「パース+DB」が 99.9% を占め、JV-Link 読取は 0.1% 程度であった。出走馬 16 頭のレースで約 1.0〜1.8 秒/レースとなり、**DB 往復がボトルネック**であった。

**対策**（Phase 3 M3-1 で実装済み）:

1. **騎手・調教師名の一括取得**: `_fetch_jockey_trainer_names_batch(conn, se_list)` で 1 レースあたり 2 回の SELECT（`WHERE jockey_cd = ANY(:cds)` / `WHERE trainer_cd = ANY(:cds)`）にまとめている。
2. **スタブ確保の一括化**: `loaders.masters.ensure_stub_masters_for_race_entries(conn, se_list)` で 1 レース分の horse_cd / jockey_cd / trainer_cd / owner_cd を集め、存在しないコードだけを 1 回の SELECT＋1 回の INSERT（`unnest`＋`ON CONFLICT DO NOTHING`）で挿入している。
3. **race_entries の一括 UPSERT**: `upsert_race_entries_batch` で 1 レース分を 1 回の INSERT ... ON CONFLICT DO UPDATE にまとめている。

1 レースあたりの DB 往復は十数回程度に削減されている。トランザクション単位（1 レース = 1 トランザクション）は設計方針のまま維持する。

---

## 2. 前提・方針

### 2.1 工数の読み方

| 項目 | 説明 |
|------|------|
| **工数単位** | **人日**（1 人日 = 1 人が 1 日あたり 6〜8 時間の作業を想定）。 |
| **見積もり前提** | 設計書・既存コードを参照できる開発者が担当する場合の目安。初見・仕様不明の場合は 1.2〜1.5 倍を想定する。 |
| **サブタスク** | 親タスクを実行可能な粒度に分解したもの。サブタスクの工数合計が親タスクの工数となる。 |
| **依存** | 他タスクの完了を前提とする場合に「前提: T1-x」等で記載する。 |

### 2.2 決定事項の反映（05-considerations）

| 項目 | 内容 |
|------|------|
| 初回フルロード（C01） | 5 年ずつを推奨。それ以上は分割実行を推奨。 |
| 所要日数・インデックス（C04a） | 5 年分の実測または見積もりを README / TROUBLESHOOTING に記載。長期は 5 年×N 回の分割実行で案内。インデックスはロード前 DDL で定義・ロード後に作成する現状のまま。 |
| ミニマムデータセット（C23） | 開発・CI 用に「特定 1 日分のミニマムデータセット」を定義する。RA/SE/UM/KS/CH/BN/BR の最小限 fixture をまとめ、結合テスト・ローカル確認で再利用。 |

---

## 3. 全体像と工数サマリ

| フェーズ | 目的 | 工数（目安） | 状態 |
|----------|------|----------------|------|
| **Phase 1** | 設計書スキーマでの RA/SE および必要マスタの取得・保存を実現する。 | **約 22 人日** | 完了 |
| **Phase 2** | コース・オッズ・払戻・票数・調教の取り込みと check-stubs を追加する。 | **約 18 人日** | 完了 |
| **仕上げ・品質** | ETL カラムギャップ解消、ミニマムデータセット定義、所要日数・案内のドキュメント化。 | **約 4〜7 人日（目安）** | 完了 |
| **Phase 3** | 増分更新・監視・パフォーマンス計測・マイグレーションの検討。 | **約 7〜12.5 人日（目安）** | 完了 |

---

## 4. Phase 1（MVP）詳細

**目標**: 設計書のスキーマに基づき、RA/SE および必要マスタ（UM, KS, CH, BN, BR）を JV-Link から取得し、PostgreSQL に保存できるようにする。**（現状: 実装済み）**

### 4.1 マイルストーンと工数

| # | マイルストーン | 内容 | 工数 |
|---|----------------|------|------|
| M1-1 | スキーマ基盤 | 設計書の DDL を単一 SQL で管理し、init-db で実行できるようにする。 | 3 人日 |
| M1-2 | パーサ拡張 | RA/SE に加え、UM, KS, CH, BN, BR のパースを追加する。 | 5 人日 |
| M1-3 | ETL パイプライン | マスタ→races→race_entries の UPSERT、ゴースト・冗長フィールド同期を実装する。 | 8 人日 |
| M1-4 | CLI・リトライ | リトライ・5年超警告・ログファイル出力を実装する。 | 1.25 人日 |
| M1-5 | テスト・ドキュメント | 単体・結合テストと受け入れチェックリスト、README/TROUBLESHOOTING を整える。 | 4.75 人日 |

**Phase 1 合計: 約 22 人日**

### 4.2 スキーマ（M1-1）— 3 人日

| ID | タスク | サブタスク | 工数 | 前提 |
|----|--------|------------|------|------|
| T1-1 | DDL を単一 SQL ファイルにまとめる | | **1.5** | - |
| | | 11-tables-races.md から races, race_entries（パーティション含む）の DDL を抽出し、1 ファイルにまとめる。 | 0.5 | |
| | | 10-tables-master.md から horses, jockeys, trainers, breeders, owners の DDL を抽出し、同一ファイルに追記する。 | 0.5 | |
| | | インデックス・トリガー・制約を設計書どおりに含め、実行順序を整理する。 | 0.5 | |
| T1-2 | init-db で SQL ファイルを読み込んで実行する | | **1** | T1-1 |
| | | database モジュールに「SQL ファイルパスを引数または既定値で受け取る」処理を追加する。 | 0.25 | |
| | | 既存の埋め込み DDL 文字列を削除し、ファイル読み込みに差し替える。 | 0.5 | |
| | | プロジェクトルートまたは schemas/ から init.sql を読むパスを決め、README に記載する。 | 0.25 | |
| T1-3 | パーティション・制約の動作確認 | | **0.5** | T1-2 |
| | | init-db 実行後、race_entries のパーティションが年単位で作成されていることを確認する。 | 0.25 | |
| | | 必須インデックス・FK が作成されていることを確認する。 | 0.25 | |

### 4.3 パーサ拡張（M1-2）— 5 人日

| ID | タスク | サブタスク | 工数 | 前提 |
|----|--------|------------|------|------|
| T1-4 | parse_um（JV_UM_UMA / UM）を実装する | | **2** | - |
| | | JVData_Specifications_format.csv で UM のバイトレイアウトを確認する。 | 0.25 | |
| | | データクラス（例: UMA_ID, UMA_INFO）または辞書用のフィールド一覧を定義する。 | 0.5 | |
| | | from_bytes / parse_um を実装し、horses 用の辞書を返す。 | 1 | |
| | | 既存 RA/SE と同様に Shift-JIS デコード・トリムを適用する。 | 0.25 | |
| T1-5 | parse_ks, parse_ch, parse_bn, parse_br を実装する | | **2.5** | - |
| | | KS（騎手）: 構造確認 0.25 + 実装 0.25。 | 0.5 | |
| | | CH（調教師）: 構造確認 0.25 + 実装 0.25。 | 0.5 | |
| | | BN（馬主）: 構造確認 0.25 + 実装 0.25。 | 0.5 | |
| | | BR（生産者）: 構造確認 0.25 + 実装 0.25。 | 0.5 | |
| | | 単体テスト（fixture バイト列で期待辞書と一致）を各 0.25 で追加。 | 0.5 | |
| T1-6 | レコード種別のルーティング | | **0.5** | T1-4, T1-5 |
| | | レコードヘッダの record_spec で RA/SE/UM/KS/CH/BN/BR を判別し、対応するパーサを呼ぶ dispatch を実装する。 | 0.5 | |

### 4.4 ETL・永続化（M1-3）— 8 人日

| ID | タスク | サブタスク | 工数 | 前提 |
|----|--------|------------|------|------|
| T1-7 | マスタの UPSERT とゴーストレコード | | **2.5** | T1-2, T1-4, T1-5 |
| | | horses の UPSERT（ON CONFLICT）。キーは horse_cd。 | 0.5 | |
| | | jockeys, trainers, owners, breeders の UPSERT。キーは各 _cd。 | 1 | |
| | | 参照先不在時に is_stub=TRUE で挿入するロジックを実装する。 | 0.5 | |
| | | DataLoader から「マスタを先に流す」順序を組み込む。 | 0.5 | |
| T1-8 | races の UPSERT（RA から） | | **1** | T1-2, T1-6 |
| | | RA パース結果から race_id（YYYYKKJJRRNN）を生成する。 | 0.25 | |
| | | races テーブル用の INSERT ... ON CONFLICT を実装する。 | 0.5 | |
| | | 事前・事後フィールドのマッピングを設計書と突合する。 | 0.25 | |
| T1-9 | race_entries の UPSERT と冗長フィールド同期 | | **2.5** | T1-7, T1-8 |
| | | SE パース結果から race_entries 用の行を組み立てる。 | 0.5 | |
| | | race_date を races.date から取得して設定する。 | 0.25 | |
| | | jockey_name / trainer_name を jockeys / trainers から取得して設定する。 | 0.5 | |
| | | course_cd, track_cd, distance, track_condition_cd を races から取得して設定する。 | 0.25 | |
| | | INSERT ... ON CONFLICT（race_id, horse_number, race_date 等）を実装する。 | 1 | |
| T1-10 | レース単位トランザクション | | **0.5** | T1-8, T1-9 |
| | | 1 race_id につき 1 トランザクションで races + 当該 race_entries をまとめてコミットする。 | 0.5 | |
| T1-11 | データ種別の取得順序・ループ整理 | | **1.5** | T1-6, T1-7, T1-10 |
| | | JVOpen で取得するデータ種別（RACE およびマスタ種別）の指定方法を整理する。 | 0.5 | |
| | | JVGets ループで RA/SE/UM/KS/CH/BN/BR を判別し、マスタ→races→race_entries の順で保存するフローを実装する。 | 1 | |

### 4.5 CLI・リトライ（M1-4）— 1.25 人日

| ID | タスク | サブタスク | 工数 | 前提 |
|----|--------|------------|------|------|
| T1-12 | JVOpen / JVGets のリトライ（3 回・指数バックオフ） | | **0.5** | - |
| | | 一時エラー時に 1s / 2s / 4s の待機後に再試行するユーティリティを実装する。 | 0.25 | |
| | | jra_api または data_loader の呼び出し箇所にリトライを組み込む。 | 0.25 | |
| T1-13 | 5 年超の警告・案内（任意） | | **0.25** | - |
| | | --start-date / --end-date の差が 5 年を超える場合に警告ログまたはメッセージを出す。 | 0.25 | |
| T1-14 | ログのファイル出力オプション | | **0.5** | - |
| | | --log-file オプションを追加し、指定パスにログを書き出す。 | 0.5 | |

### 4.6 テスト・ドキュメント（M1-5）— 4.75 人日

| ID | タスク | サブタスク | 工数 | 前提 |
|----|--------|------------|------|------|
| T1-15 | JRAVanAPI モックによる結合テスト | | **1.5** | T1-11 |
| | | JRAVanAPI の jv_open / jv_gets / jv_close をモックする fixture を用意する。 | 0.5 | |
| | | RA+SE の fixture バイト列を返すテストを書き、races / race_entries に期待どおり保存されることを検証する。 | 1 | |
| T1-16 | 結合テスト用 DB の init-db 実行 | | **1** | T1-2 |
| | | CI またはローカルでテスト用 PostgreSQL を起動する手順を用意する。 | 0.25 | |
| | | 各結合テストの開始時に init-db（または DROP/CREATE）でクリーンな状態にする。 | 0.75 | |
| T1-17 | 受け入れチェックリストの作成 | | **0.5** | - |
| | | 01-product-requirements の受け入れ条件をチェックリスト形式（Markdown 表など）にまとめる。 | 0.5 | |
| T1-18 | README / TROUBLESHOOTING の更新 | | **1.75** | T1-2, T1-14 |
| | | README にセットアップ（.env, init-db）、load-data の実行例（期間・競馬場指定）を追記する。 | 0.75 | |
| | | TROUBLESHOOTING に JV-Link エラー・32bit Python・DB 接続エラー等の項目を整理する。 | 0.5 | |
| | | ログファイル出力（--log-file）の説明を追記する。 | 0.25 | |
| | | 初回フルロード 5 年ずつ・分割実行の案内を追記する。 | 0.25 | |

### 4.7 Phase 1 完了条件

- init-db で設計書のスキーマが作成される。
- load-data で指定期間の RA/SE が取得され、races / race_entries に冗長フィールドを含めて保存される。
- 必要マスタ（UM, KS, CH, BN, BR）が取得され、ゴーストレコードで FK エラーが発生しない。
- 受け入れチェックリストの全項目が合格する。
- README / TROUBLESHOOTING が更新されている。

---

## 5. Phase 2（拡張）詳細

**目標**: コース情報（CS）、オッズ・払戻・票数・調教の取り込みと、check-stubs を実装する。**（現状: 実装済み）**

### 5.1 マイルストーンと工数

| # | マイルストーン | 内容 | 工数 |
|---|----------------|------|------|
| M2-1 | コース情報 | CS をパースし、courses に UPSERT する。 | 2 人日 |
| M2-2 | オッズ・払戻・票数 | O1〜O4（O5/O6 は投入しない）, HR, H1/H6 のパースと odds, payouts, ticket_counts への保存。 | 6 人日 |
| M2-3 | 調教記録 | HC, WC のパースと training_records への保存。 | 3 人日 |
| M2-4 | データ品質・ログ | check-stubs の実装とログファイル出力の標準化。 | 7 人日 |

**Phase 2 合計: 約 18 人日**

### 5.2 コース情報（M2-1）— 2 人日

| ID | タスク | サブタスク | 工数 | 前提 |
|----|--------|------------|------|------|
| T2-1 | parse_cs（JV_CS_COURSE）の実装 | | 1 | - |
| | | 構造確認 0.25 + パース実装 0.5 + 単体テスト 0.25。 | 1 | |
| T2-2 | courses への UPSERT | | 1 | T2-1, Phase 1 完了 |
| | | courses テーブル用 INSERT ... ON CONFLICT。キーは course_cd, track_cd, distance。 | 0.5 | |
| | | DataLoader に CS 取得・保存フローを追加する。 | 0.5 | |

### 5.3 オッズ・払戻・票数（M2-2）— 6 人日

| ID | タスク | サブタスク | 工数 | 前提 |
|----|--------|------------|------|------|
| T2-3 | オッズ（O1〜O6）のパース | | 2 | - |
| | | O1（単複）〜O6（3連単）の構造確認と parse_o1 〜 parse_o6 の実装。odds には O1〜O4 のみ投入（O5/O6 は投入しない）。 | 1.5 | |
| | | 単体テスト（fixture）を追加。 | 0.5 | |
| T2-4 | odds / odds_win_history への保存 | | 1.5 | T2-3 |
| | | odds の UPSERT（race_id, odds_type, horse_numbers）。 | 0.75 | |
| | | 単勝時系列用 odds_win_history の保存（設計書に従う）。 | 0.75 | |
| T2-5 | 払戻（HR）のパースと payouts への保存 | | 1.25 | - |
| | | parse_hr の実装 0.75 + payouts への UPSERT 0.5。 | 1.25 | |
| T2-6 | 票数（H1, H6）のパースと ticket_counts への保存 | | 1.25 | - |
| | | parse_h1, parse_h6 の実装 0.75 + ticket_counts への UPSERT 0.5。 | 1.25 | |

### 5.4 調教記録（M2-3）— 3 人日

| ID | タスク | サブタスク | 工数 | 前提 |
|----|--------|------------|------|------|
| T2-7 | HC（坂路）・WC（ウッド）のパース | | 1.5 | - |
| | | JV_HC_HANRO / JV_WC_WOOD の構造確認と parse_hc, parse_wc の実装。 | 1.5 | |
| T2-8 | training_records への保存 | | 1.5 | T2-7 |
| | | training_records の UPSERT。キーは horse_cd, training_date, training_time, course_type 等。 | 1 | |
| | | DataLoader に調教データ種別の取得・保存フローを追加する。 | 0.5 | |

### 5.5 データ品質・ログ（M2-4）— 7 人日

| ID | タスク | サブタスク | 工数 | 前提 |
|----|--------|------------|------|------|
| T2-9 | check-stubs の実装 | | 3 | Phase 1 完了 |
| | | 「7 日以上 is_stub=TRUE のレコード」を検知するクエリを実装する。 | 0.75 | |
| | | CLI サブコマンド check-stubs を追加する（または別スクリプト）。 | 0.75 | |
| | | 出力形式（一覧・件数・テーブル別）を決め、README に定期実行手順を記載する。 | 0.5 | |
| | | 単体・結合テストを追加する。 | 1 | |
| T2-10 | ログファイル出力の標準化 | | 2 | T1-14 |
| | | 出力先の既定値（例: logs/jvstable.log）とディレクトリ自動作成を決める。 | 0.25 | |
| | | ローテーション方針（日次・サイズ上限等）を決め、実装またはドキュメントに記載する。 | 0.75 | |
| | | ログレベル（環境変数 LOG_LEVEL）の切り替えを実装する。 | 0.5 | |
| | | README にログの見方を追記する。 | 0.5 | |
| T2-11 | Phase 2 の受け入れ・ドキュメント整備 | | 2 | T2-1〜T2-10 |
| | | Phase 2 の受け入れ条件をチェックリストに追加する。 | 0.5 | |
| | | README にコース・オッズ・払戻・票数・調教の取得オプションと check-stubs の説明を追記する。 | 1 | |
| | | 結合テストの拡張（オッズ・払戻・調教の fixture を追加）。 | 0.5 | |

### 5.6 Phase 2 完了条件

- コース・オッズ・払戻・票数・調教のいずれかが設計書どおりに保存される（優先度に応じて段階的に完了可）。
- check-stubs が実行でき、残留ゴーストの検知結果が確認できる。
- ログがファイルに出力され、出力先・ローテーション方針がドキュメント化されている。

---

## 6. 仕上げ・品質

**目標**: ETL カラムギャップの解消、ミニマムデータセット（C23）の定義、初回フルロード所要日数・案内のドキュメント化（C04a）。設計書の未投入カラムを投入し、開発・CI の再現性を高める。

**参照**: [43-etl-column-gap.md](../database/43-etl-column-gap.md) に未投入カラム一覧と対応方針を記載している。本計画は同ドキュメントの「まとめ」および各テーブル表の状態（✅/⚠️）に基づく。

### 6.1 マイルストーンと工数（目安）

| # | マイルストーン | 内容 | 工数（目安） |
|---|----------------|------|--------------|
| M2.5-1 | ETL カラムギャップ（races） | weather_cd_before, track_condition_cd_before, track_moisture_before の扱いを方針決定。WE（天候馬場状態変更）で取得可能だが速報時のみ・セットアップでは取得不可のため、現状未対応のまま README に注記するか、WE 取得時に投入する拡張のいずれかとする。 | 0.5〜1 人日 |
| M2.5-2 | ETL カラムギャップ（race_entries） | 43-etl-column-gap では body_weight, is_cancelled, dm_*, post_time_sec, post_margin_length 等は投入済み（✅）。突合確認と必要に応じた軽微な修正のみ。 | 0.25〜0.5 人日 |
| M2.5-3 | ETL カラムギャップ（その他） | training_records の track_condition, evaluation_rank, training_comment, race_id をパーサ（HC/WC）・ローダーに追加。JVData_Struct.cs で該当バイト位置を確認し、取得可能なら投入する。horses の status は投入済み。courses の straight_distance 等は 📄 設計のみのため対象外。 | 0.5〜1 人日 |
| M2.5-4 | ミニマムデータセット（C23） | 開発・CI 用に「特定 1 日分のミニマムデータセット」を定義。結合テスト内の _build_ra_fixture /_build_se_fixture を文書化し、必要に応じて UM/KS/CH/BN/BR の fixture 概要を追記する。 | 0.5〜1 人日 |
| M2.5-5 | 初回フルロード案内（C04a） | 5 年分の所要日数（実測または見積もり）を README / TROUBLESHOOTING に記載。長期は 5 年×N 回の分割実行で案内する。 | 0.25 人日 |

**仕上げ合計（目安）: 約 2〜4.25 人日**（43-etl-column-gap 突合後の縮小見積もり）

### 6.2 仕上げの実装計画（タスク詳細）

以下は実行可能な粒度に分解したタスクである。工数は人日。前提は他タスクの ID で示す。

#### 6.2.1 ETL カラムギャップ（races）— M2.5-1

| ID | タスク | サブタスク | 工数 | 前提 |
|----|--------|------------|------|------|
| T2.5-1 | races の未投入カラム方針の決定と反映 | | **0.5〜1** | - |
| | | 43-etl-column-gap を確認し、未投入は weather_cd_before, track_condition_cd_before, track_moisture_before のみであることを把握する。 | 0.25 | |
| | | 方針 A: 「WE は速報時のみ・セットアップでは取得不可」を README または TROUBLESHOOTING に注記し、現状未対応のままとする。 | 0.25 | |
| | | 方針 B（任意）: WE レコード取得フローを追加し、取得時に _upsert_race で *_before を投入する。JV-Data 仕様で WE のバイト位置を確認してから実装。 | 0.5 | |

#### 6.2.2 ETL カラムギャップ（race_entries）— M2.5-2

| ID | タスク | サブタスク | 工数 | 前提 |
|----|--------|------------|------|------|
| T2.5-2 | race_entries の投入状態の突合確認 | | **0.25〜0.5** | - |
| | | 43-etl-column-gap の race_entries 表と、loaders/races.py の_RACE_ENTRY_BULK_COLUMNS /_build_race_entry_params を突合する。 | 0.25 | |
| | | 不足があればパーサまたはローダーを軽微に修正し、単体・結合テストで検証する。 | 0.25 | |

#### 6.2.3 ETL カラムギャップ（training_records 他）— M2.5-3

| ID | タスク | サブタスク | 工数 | 前提 |
|----|--------|------------|------|------|
| T2.5-3 | training_records の 4 カラム投入 | | **0.5〜1** | - |
| | | JVData_Struct.cs および JVData_Specifications_*.csv で HC/WC の track_condition, evaluation_rank, training_comment, race_id（または相当フィールド）の有無・バイト位置を確認する。 | 0.25 | |
| | | 取得可能な項目について parse_hc / parse_wc の戻り辞書に追加する。 | 0.25 | |
| | | loaders/training.py の _training_row_params と INSERT/ON CONFLICT に track_condition, evaluation_rank, training_comment, race_id を追加する。 | 0.25 | |
| | | 単体テスト（jv_data_parser, training ローダー）を追加または拡張する。 | 0.25 | |

#### 6.2.4 ミニマムデータセット（C23）— M2.5-4

| ID | タスク | サブタスク | 工数 | 前提 |
|----|--------|------------|------|------|
| T2.5-4 | ミニマムデータセットの定義とドキュメント化 | | **0.5〜1** | - |
| | | 結合テストで利用している「RA 1 件 + SE 2 件」（race_id=202505010211、_build_ra_fixture /_build_se_fixture）を、ミニマムデータセットとして 03-quality-testing または README に明記する。 | 0.25 | |
| | | レコード数・日付・用途（開発・CI・ローカル確認）を記載する。 | 0.25 | |
| | | 必要に応じて UM/KS/CH/BN/BR の最小 fixture 概要を追記し、テストで再利用可能であることを記載する。 | 0.25 | |

#### 6.2.5 初回フルロード案内（C04a）— M2.5-5

| ID | タスク | サブタスク | 工数 | 前提 |
|----|--------|------------|------|------|
| T2.5-5 | 初回フルロードの所要日数・案内の記載 | | **0.25** | - |
| | | 5 年分の実測値または見積もり（例: 1 年あたり N 時間など）を README または TROUBLESHOOTING に追記する。 | 0.125 | |
| | | 5 年を超える期間は「5 年×N 回の分割実行」で案内する。インデックスタイミング（ロード後 indexes.sql）の記載があれば確認する。 | 0.125 | |

#### 6.2.6 仕上げフェーズの受け入れ・品質サイクル

| ID | タスク | サブタスク | 工数 | 前提 |
|----|--------|------------|------|------|
| T2.5-6 | 仕上げ完了時の検証 | | **0.25** | T2.5-1〜T2.5-5 |
| | | 43-etl-column-gap の「⚠️ 未投入」のうち、方針決定・実装した項目を ✅ に更新する（または「WE 時のみ」等の注記を追加する）。 | 0.125 | |
| | | 品質サイクル（ruff check / ruff format / ty check / pytest）を実行し、編集ファイルに問題がないことを確認する。 | 0.125 | |

### 6.3 完了条件

- 43-etl-column-gap.md で「⚠️ 未投入」とされているカラムのうち、設計書・JV-Data 仕様で取得可能なものについて、パーサまたはローダーで投入する方針が決まり、必要分が実装されている。
- ミニマムデータセットが定義され、結合テスト・ローカル確認で利用されている。
- 初回フルロード 5 年分の所要日数または見積もりが README / TROUBLESHOOTING に記載されている。
- 派生・外部補完と定義されているカラム（📐 派生・📄 設計のみ）は対象外とする。

---

## 7. Phase 3（将来検討）

**目標**: 運用の効率化と拡張。必要に応じて検討する（[05-considerations.md](05-considerations.md) の C10, C13 等に準拠）。各マイルストーンは独立して着手可能であり、優先順位は運用ニーズに応じて決める。

### 7.1 マイルストーンと工数（目安）

| # | マイルストーン | 内容 | 工数（目安） | 状態 |
|---|----------------|------|--------------|------|
| M3-1 | **load-data phase=races の DB ボトルネック解消** | §1.1 の既知のボトルネックに対応。騎手・調教師名の一括取得、スタブ確保の一括化、race_entries の一括 UPSERT で 1 レースあたりの DB 往復を十数回程度に削減。 | 2〜3 人日 | **完了** |
| M3-2 | 増分更新（C10） | JV-Link の fromtime と DB の最大日付を比較し、変更分のみ取得するオプションの検討・実装。 | 3〜5 人日 | **完了** |
| M3-3 | 監視・メトリクス | 取得レコード数・所要時間・エラー件数等の集計フォーマット定義と出力（ログまたは外部）。 | 1.5〜2.5 人日 | **完了** |
| M3-4 | パフォーマンス計測（C13） | 1 年分 load-data の所要時間・メモリの手動計測手順と README / 60-capacity-operations への目安記載。 | 0.5〜1 人日 | **完了** |
| M3-5 | スキーマ変更（マイグレーション） | データ保持のままカラム追加等ができる migration の仕組み（Alembic 等）。init.sql との役割分担・初回適用手順。 | 2〜4 人日 | **完了** |

**Phase 3 合計（目安）: 約 9〜15.5 人日**（実施するマイルストーンの組み合わせにより変動する。）

### 7.2 実装計画（タスク詳細）

以下は実行可能な粒度に分解したタスクである。工数は人日。前提は他タスクの ID で示す。

#### 7.2.1 load-data phase=races の DB ボトルネック解消 — M3-1（2〜3 人日）

**参照**: 本ロードマップ §1.1（既知のボトルネック）。1 レース = 1 トランザクションの設計は維持する。

| ID | タスク | サブタスク | 工数 | 前提 |
|----|--------|------------|------|------|
| T3-1 | 騎手・調教師名の一括取得 | | **0.5** | - |
| | | 1 レース分の se_list から jockey_cd / trainer_cd の重複を除いた集合を取得する。 | 0.25 | |
| | | `WHERE jockey_cd IN (...)` / `WHERE trainer_cd IN (...)` で 1 レースあたり 2 回の SELECT にまとめ、jockey_name_map / trainer_name_map を組み立てる。 | 0.25 | |
| T3-2 | スタブ確保の一括化 | | **0.75〜1** | - |
| | | 1 レース分の se_list から horse_cd / jockey_cd / trainer_cd / owner_cd を集め、存在しないコードだけを 1 回の SELECT（複数 IN または EXISTS）で判定する。 | 0.25 | |
| | | 存在しないものについて ensure_stub_* を「一括 INSERT（INSERT ... ON CONFLICT DO NOTHING の複数行）」に変更する。loaders/masters.py の一括スタブ挿入関数を追加または拡張する。 | 0.5 | |
| | | flush_race_and_entries 内で 1 頭ごとではなく 1 レース分まとめてスタブ確保を呼ぶように変更する。 | 0.25 | |
| T3-3 | race_entries の一括 UPSERT | | **0.75〜1** | T3-1 |
| | | 既存の upsert_race_entries_batch（_RACE_ENTRY_BULK_COLUMNS /_build_race_entry_params / unnest）を、flush_race_and_entries から常に使用するパスに統一する。 | 0.25 | |
| | | 1 頭ごとの upsert_race_entry 呼び出しを廃止し、1 レース分の params_list を組み立てて upsert_race_entries_batch に渡す。 | 0.5 | |
| | | トランザクション境界（1 レース = 1 コミット）は維持する。 | 0.25 | |
| T3-4 | 結合テスト・品質サイクル | | **0.25** | T3-1〜T3-3 |
| | | test_data_loader_integration が通ることを確認する。必要に応じて fixture やアサーションを調整する。 | 0.125 | |
| | | ruff check / ruff format / ty check / pytest を実行し、問題がないことを確認する。 | 0.125 | |

**M3-1 完了条件**: load-data --phase races 実行時、1 レースあたりの DB 往復が十数回程度に削減されていること。既存の結合テストが合格すること。

#### 7.2.2 増分更新（C10）— M3-2（3〜5 人日）

**参照**: [05-considerations.md](05-considerations.md) C10。運用必要性が明らかになってから着手する。

**設計決定（M3-2 実装時の前提）**:

| 項目 | 決定内容 |
|------|----------|
| 水準の保存先 | マスタ用の「最終取得日時」は **DB の新規テーブル `etl_watermarks`** に保持する。phase と last_fetched_at（TIMESTAMP WITH TIME ZONE）を格納。設計書は [13-tables-auxiliary.md](../database/13-tables-auxiliary.md) の etl_watermarks を参照。 |
| RACE 系の水準 | races / odds / mining の増分起点は **`races.date` の MAX** で共通とする。phase 別の別水準は持たない。 |
| 空 DB で --incremental 指定時 | **エラー**とする。メッセージで「初回は --incremental なしで実行してください」と案内する。 |
| --incremental 時の日付引数 | **終了日（--end-date）は必須**とする。取得範囲は「水準（MAX またはマスタ最終取得日時）〜 end_date」。start_date は増分時は無視する。 |
| fromtime の境界 | 増分時も **MAX の日を含めて再取得**する。fromtime の開始は `(MAX(races.date) - 1日) 00:00:00` とする（取りこぼし防止）。JV-Link 仕様の「指定時刻より後」に合わせて実装時に確認する。 |

**T3-5 仕様確認**: JVData_IF_Specifications.pdf で JVOpen の fromtime 仕様を確認済み。指定時刻より後のデータのみ返す。増分時の fromtime 境界は上記設計決定（(MAX(date)-1日) 00:00:00）に従い実装した。

| ID | タスク | サブタスク | 工数 | 前提 |
|----|--------|------------|------|------|
| T3-5 | 増分取得の設計 | | **0.75** | - |
| | | JV-Link の fromtime 仕様（JVOpen の引数等）を JVData_IF_Specifications.pdf で確認する。 | 0.25 | |
| | | DB 側の「対象データ種別ごとの最大日付（または最終更新時刻）」の取得方法を決める（races.date MAX、phase 別の考慮等）。 | 0.25 | |
| | | フル取得と増分取得の切り替え方（CLI オプション例: --incremental）を設計書に記載する。 | 0.25 | |
| T3-6 | 突合ロジックの実装 | | **1〜1.5** | T3-5 |
| | | data_loader または cli で、増分モード時に DB から最大日付を取得し、JVOpen に渡す fromtime を組み立てる。 | 0.5 | |
| | | データ種別（RACE / MING 等）ごとに最大日付が異なる場合の扱いを決め、実装する。 | 0.5 | |
| T3-7 | CLI オプション・ドキュメント | | **0.5** | T3-6 |
| | | load-data に --incremental オプションを追加する。指定時は DB の最大日付以降のみ取得する。 | 0.25 | |
| | | README または operations-guide に増分取得の使い方・注意点を記載する。 | 0.25 | |
| T3-8 | テスト | | **0.75〜1.25** | T3-7 |
| | | 増分モード時に対象期間が空の場合・1 件のみの場合の動作を単体または結合テストで検証する。 | 0.5 | |
| | | フル取得と増分取得で同一期間を流したときの結果が一致することを検証する（任意）。 | 0.25〜0.75 | |

**M3-2 完了条件**: --incremental 指定で DB の最大日付以降のみ取得できること。設計・注意点がドキュメント化されていること。

#### 7.2.3 監視・メトリクス — M3-3（1.5〜2.5 人日）【完了】

| ID | タスク | サブタスク | 工数 | 前提 |
|----|--------|------------|------|------|
| T3-9 | 集計フォーマットの定義 | | **0.5** | - |
| | | 取得レコード数（種別別）、所要時間、エラー件数、スキップ件数等の項目を決める。 | 0.25 | |
| | | ログ出力形式（JSON 1 行 / キー=値 / 表形式）を決め、ドキュメントに記載する。 | 0.25 | |
| T3-10 | ログへのメトリクス出力 | | **0.5〜1** | T3-9 |
| | | load-data 終了時（または phase 単位）に上記メトリクスをログに出力する。 | 0.5 | |
| | | 既存ロガーと整合する形で実装する（LOG_LEVEL に応じた出し分けは任意）。 | 0〜0.5 | |
| T3-11 | 外部送信（任意） | | **0.5〜1** | T3-10 |
| | | メトリクスを外部システム（CloudWatch / Datadog / ファイル出力等）に送るオプションを検討・実装する。出力先の選定とドキュメント化を含む。 | 0.5〜1 | |

**集計フォーマット（T3-9/T3-10 実装）**: load-data 実行時、phase 完了ごとおよび run 最後に **JSON 1 行**をログに出力する。行頭は `METRICS`（ログフィルタ用）。

- **phase_metrics**（phase 完了時）: `event`, `phase`, `elapsed_sec`, `start_date`, `end_date`, `incremental`, `record_count_by_spec`（レコード種別別件数。例: RA, SE, O1, HR）。
- **run_summary**（run 最後）: `event`, `elapsed_sec`（run 全体）, `phases`（実行した phase 一覧）, `record_count_by_spec`（全 phase の合算）, `start_date`, `end_date`, `incremental`。
- ログレベルは INFO。`grep "METRICS " logs/jvstable.log` でメトリクス行のみ抽出可能。

**M3-3 完了条件**: load-data 実行後に取得レコード数・所要時間等がログで確認できること。集計フォーマットがドキュメント化されていること。

#### 7.2.4 パフォーマンス計測（C13）— M3-4（0.5〜1 人日）【完了】

**参照**: [05-considerations.md](05-considerations.md) C13。CI にパフォーマンス閾値は設けない。計測手順と目安は [60-capacity-operations.md](../database/60-capacity-operations.md) §2.5 に記載済み。

| ID | タスク | サブタスク | 工数 | 前提 |
|----|--------|------------|------|------|
| T3-12 | 計測手順の整備 | | **0.25** | - |
| | | 1 年分（または 1 ヶ月分）の load-data を実行し、所要時間・メモリ使用量を手動で計測する手順をドキュメントに記載する。 | 0.25 | |
| T3-13 | 目安の記載 | | **0.25〜0.75** | T3-12 |
| | | 実測値または見積もりを README または [60-capacity-operations.md](../database/60-capacity-operations.md) に目安として追記する。 | 0.25 | |
| | | 環境（CPU・メモリ・ディスク・JV-Link 応答）による差がある旨を注記する。 | 0〜0.5 | |

**M3-4 完了条件**: 計測手順がドキュメント化され、目安が README または 60-capacity-operations に記載されていること。

#### 7.2.5 スキーマ変更（マイグレーション）— M3-5（2〜4 人日）【完了】

**参照**: 01-product-requirements 非機能要件。データを保持したままカラム追加等を行う仕組み。Alembic を採用。役割分担・初回適用手順は [operations-guide.md](operations-guide.md) 6.6 および [database-design.mdc](../.cursor/rules/database-design.mdc) §16 に記載済み。

| ID | タスク | サブタスク | 工数 | 前提 |
|----|--------|------------|------|------|
| T3-14 | マイグレーション方針の決定 | | **0.5** | - |
| | | Alembic 等のツールを採用するか、SQL スクリプトのバージョン管理で行うかを決める。 | 0.25 | |
| | | 既存 schemas/init.sql との役割分担（新規環境は init.sql、既存 DB は migration で ALTER 等）を設計書に記載する。 | 0.25 | |
| T3-15 | 初回セットアップ | | **1〜2** | T3-14 |
| | | Alembic を採用する場合: alembic init、env.py で DB 接続を .env から読む設定、初回リビジョンの作成（現行 init.sql 相当をベース）。 | 0.5〜1 | |
| | | 既存 init.sql は「新規作成用」として残し、migration は「既存 DB への適用用」として運用する。 | 0.25 | |
| | | 初回適用手順（既存 DB に 1 回だけ適用する場合のコマンド例）を README または operations-guide に記載する。 | 0.25〜0.75 | |
| T3-16 | ドキュメント・受け入れ | | **0.5〜1** | T3-15 |
| | | スキーマ変更時は設計書（10-tables-master.md 等）と init.sql を更新し、必要に応じて migration リビジョンを追加する旨をドキュメント化する。 | 0.25 | |
| | | 受け入れチェックリストに「既存 DB へ migration を適用し、データが保持されたままカラムが追加されること」を追加する（任意）。 | 0.25〜0.75 | |

**M3-5 完了条件**: 既存 DB に対してデータを保持したままカラム追加等ができること。init.sql との役割分担と初回適用手順がドキュメント化されていること。

### 7.3 優先順位・依存関係

| マイルストーン | 推奨優先度 | 依存 | 備考 |
|----------------|------------|------|------|
| M3-1（ボトルネック解消） | 高 | なし | 初回フルロード・日次ロードの体感速度改善に直結する。 |
| M3-2（増分更新） | 中 | なし | 運用で「前回以降の差分だけ流したい」需要が明らかになってからでよい。 |
| M3-3（監視・メトリクス） | 中 | なし | 運用監視・障害調査のため、M3-1 と並行または後に実施可。 |
| M3-4（パフォーマンス計測） | 低 | なし | 手動計測とドキュメント記載のみ。必要になった時点で実施。 |
| M3-5（マイグレーション） | 中 | なし | スキーマを変更する必要が生じた時点で検討する。 |

M3-1 と M3-2 / M3-3 は独立しているため、並行して着手可能である。M3-5 は初回適用時に既存 DB が存在する場合にのみ必要となる。

### 7.4 Phase 3 の完了条件（マイルストーン単位）

- **M3-1**: §1.1 のボトルネックが解消され、1 レースあたりの DB 往復が十数回程度に削減されていること。結合テストが合格すること。
- **M3-2**: --incremental で増分取得が動作し、設計・注意点がドキュメント化されていること。
- **M3-3**: load-data 実行後にメトリクスがログで確認でき、集計フォーマットがドキュメント化されていること。
- **M3-4**: 計測手順と目安が README または 60-capacity-operations に記載されていること。
- **M3-5**: 既存 DB にデータ保持のままスキーマ変更を適用できること。init.sql との役割分担と初回適用手順がドキュメント化されていること。

---

## 8. 依存関係

| 依存 | 内容 |
|------|------|
| docs/database | スキーマの正本。DDL は 11-tables-races.md, 10-tables-master.md 等から取得する。schemas/init.sql, schemas/seeds/code_masters.sql は設計書に準拠。 |
| docs/database/materials | JV-Data のバイト仕様。パーサ実装時は JVData_Specifications_format.csv, JVData_Struct.cs を参照する。 |
| docs/database/40-etl-overview.md | レコード種別ごとの ETL 設計・マッピング・冗長フィールド同期ルール。 |
| docs/database/43-etl-column-gap.md | 未投入カラム一覧と対応方針。仕上げ・品質タスクで参照する。 |
| docs/app 01〜05 | 要件・アーキテクチャ・品質・運用・検討事項の決定内容。実装との対応は 05-considerations §8 を参照。 |
| docs/app acceptance-checklist.md | 受け入れ条件のチェックリスト。リリース判定に利用。 |
| docs/app operations-guide.md | セットアップ・コマンド一覧・定期実行例。 |

---

## 9. 関連ドキュメント

- プロダクト要件: [01-product-requirements.md](01-product-requirements.md)
- アーキテクチャ: [02-architecture.md](02-architecture.md)
- 品質・テスト: [03-quality-testing.md](03-quality-testing.md)
- DevOps・運用: [04-devops-operations.md](04-devops-operations.md)
- 検討事項: [05-considerations.md](05-considerations.md)（実装・プロジェクトとの対応は §8 を参照）
- 受け入れチェックリスト: [acceptance-checklist.md](acceptance-checklist.md)
- 運用ガイド: [operations-guide.md](operations-guide.md)
- データベース設計: [../database/00-index.md](../database/00-index.md)
- ETL概要: [../database/40-etl-overview.md](../database/40-etl-overview.md)
- ETL カラム取得ギャップ: [../database/43-etl-column-gap.md](../database/43-etl-column-gap.md)
