# 実装ロードマップ

競馬データ取得〜PostgreSQL保存アプリケーションの実装を、設計書（01〜05）および決定済み検討事項（[05-considerations.md](05-considerations.md)）に基づき段階的に進めるためのロードマップである。タスクを細分化し、工数（人日）を付与する。

---

## 1. 実装状況（現時点）

| フェーズ | 状態 | 備考 |
|----------|------|------|
| **Phase 1** | **完了** | init-db（schemas/init.sql, schemas/seeds/code_masters.sql）、load-data（RA/SE/UM/KS/CH/BN/BR）、マスタ・races・race_entries の UPSERT、ゴースト・冗長フィールド同期、リトライ（retry.with_retry）、5年超警告・--log-file・LOG_LEVEL、check-stubs CLI、seed-code-masters、README/TROUBLESHOOTING/operations-guide 整備済み。結合テストは conftest（db_engine, create_test_database）と test_data_loader_integration（JRAVanAPI モック・RA+SE fixture）で検証。 |
| **Phase 2** | **完了** | CS（コース）・O1〜O4（オッズ。O5/O6 は投入しない）・HR（払戻）・H1/H6（票数）・HC/WC（調教）のパースと courses / odds / odds_win_history / payouts / ticket_counts / training_records への保存。check-stubs 実装済み。CS/HC/WC は data_loader 内の_upsert_course /_upsert_training_record で処理。永続化は loaders（masters, races, odds, _common）に分割済み（02-architecture §2.1 参照）。load-data は --phase（省略時は races→odds を一連で実行、masters/races/odds で単体指定可）・--setup で制御。 |
| **仕上げ・品質** | **未完了** | ETL カラムギャップ解消、ミニマムデータセット（C23）のドキュメント化、初回フルロード所要日数・案内のドキュメント化（C04a）。C23 は結合テスト内で _build_ra_fixture /_build_se_fixture で fixture を用意済み（[03-quality-testing.md](03-quality-testing.md)、[05-considerations.md](05-considerations.md) §8 参照）。 |
| **Phase 3** | **未着手** | 増分更新（C10）・監視・パフォーマンス計測（C13）・マイグレーションは将来検討。 |

**実装・プロジェクトとの対応**: 決定済み事項とファイル・モジュールの対応は [05-considerations.md](05-considerations.md) の「実装・プロジェクトとの対応」を参照する。

**仕上げ・品質の詳細**（[etl-column-gap.md](../database/etl-column-gap.md) 参照）:

- **races**: `weather_cd_before`, `track_condition_cd_before`, `post_corner_info`, `post_record_type`, `post_record_time` 等が未投入。RA パーサ・ローダー拡張で対応可能。
- **race_entries**: `body_weight`, `weight_diff_*`, `is_cancelled`, DM/TM 由来項目、`post_time_sec`, `post_winner_horse_cd`, `post_margin_length` 等が未投入。SE 拡張・WH/DM/TM 取得で対応可能。
- **horses**: `status`, `sale_*` は UM 以外（HS 等）または別仕様。必要に応じ別レコードのパースを追加。
- **training_records**: `track_condition`, `evaluation_rank`, `training_comment`, `race_id` はパーサで取得可能ならローダーに追加可能。

### 1.1 既知のボトルネック（load-data phase=races）

**現象**: `load-data --phase races` 実行時、ログ上「パース+DB」が 99.9% を占め、JV-Link 読取は 0.1% 程度である。出走馬 0 頭のレースは約 40〜150ms/レース、16 頭のレースは約 1.0〜1.8 秒/レースとなり、出走頭数に比例して処理時間が伸びる。**DB 往復がボトルネック**である。

**原因**: `flush_race_and_entries`（`loaders/races.py`）内で、出走馬 1 頭ごとに以下を実行している。

| 処理 | 内容 | 1 レース 16 頭時の往復目安 |
|------|------|-----------------------------|
| `ensure_stub_masters(conn, se)` | horse / jockey / trainer / owner の存在確認（SELECT）＋なければ INSERT | 最大 4×2×16 ≒ 128 往復 |
| `upsert_race_entry(conn, ...)` | `jockey_name` 用 SELECT、`trainer_name` 用 SELECT、race_entry の UPDATE/INSERT | 16×3 ≒ 48 往復 |

レース単位の `sync_race_entries_redundant` は 1 往復のため影響は小さい。合計で 1 レースあたり 100〜200 往復程度となり、16 頭で約 1.5 秒/レースの主因となっている。

**対策の方向性**（Phase 3 でタスク化）:

1. **騎手・調教師名の一括取得**: 1 レース分の `se_list` から `jockey_cd` / `trainer_cd` を集め、`WHERE jockey_cd IN (...)` / `WHERE trainer_cd IN (...)` で 1 レースあたり 2 回の SELECT にまとめる。
2. **スタブ確保の一括化**: 1 レース分の horse / jockey / trainer / owner をまとめて「存在しないものだけ」を判定し、必要なスタブを一括 INSERT（または `INSERT ... ON CONFLICT DO NOTHING` の一括実行）。
3. **race_entries の一括 UPSERT**: 1 レース分のパラメータをまとめ、1 回の `INSERT ... ON CONFLICT DO UPDATE`（複数行）または `executemany` で保存する。

上記を実施すると、1 レースあたりの DB 往復を十数回程度に削減できる想定である。トランザクション単位（1 レース = 1 トランザクション）は設計方針のまま維持する。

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
| **仕上げ・品質** | ETL カラムギャップ解消、ミニマムデータセット定義、所要日数・案内のドキュメント化。 | **約 4〜7 人日（目安）** | 未完了 |
| **Phase 3** | 増分更新・監視・パフォーマンス計測・マイグレーションの検討。 | **約 7〜12.5 人日（目安）** | 未着手 |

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

**参照**: [etl-column-gap.md](../database/etl-column-gap.md) に未投入カラム一覧と対応方針を記載している。

### 6.1 マイルストーンと工数（目安）

| # | マイルストーン | 内容 | 工数（目安） |
|---|----------------|------|--------------|
| M2.5-1 | ETL カラムギャップ（races） | RA パーサ・ローダー拡張。weather_cd_before, track_condition_cd_before, post_corner_info, post_record_type, post_record_time 等の投入。 | 1〜1.5 人日 |
| M2.5-2 | ETL カラムギャップ（race_entries） | SE 由来・事後情報の全量投入。body_weight 等は WH 取得、dm_* 等は DM/TM 取得を追加する場合は別タスク。is_cancelled は exception_cd から導出。 | 1.5〜2 人日 |
| M2.5-3 | ETL カラムギャップ（その他） | training_records の track_condition, evaluation_rank, training_comment, race_id。horses の status, sale_* は必要なら HS 等のパース追加。 | 0.5〜1 人日 |
| M2.5-4 | ミニマムデータセット（C23） | 開発・CI 用に「特定 1 日分のミニマムデータセット」を定義。**現状**: 結合テスト内で _build_ra_fixture /_build_se_fixture で RA/SE の最小バイト列を用意済み（test_data_loader_integration）。03-quality-testing・05-considerations §8 に記載。必要に応じて UM/KS/CH/BN/BR の fixture を追加し、レコード数・日付をドキュメント化する。 | 0.5〜1 人日 |
| M2.5-5 | 初回フルロード案内（C04a） | 5 年分の実測または見積もり（所要日数）を README / TROUBLESHOOTING に記載。長期は 5 年×N 回の分割実行で案内。 | 0.25 人日 |

**仕上げ合計（目安）: 約 4〜7 人日**

### 6.2 完了条件

- etl-column-gap.md で「⚠️ 未投入」とされているカラムのうち、設計書・JV-Data 仕様で取得可能なものについて、パーサまたはローダーで投入する方針が決まり、必要分が実装されている。
- ミニマムデータセットが定義され、結合テスト・ローカル確認で利用されている。
- 初回フルロード 5 年分の所要日数または見積もりが README / TROUBLESHOOTING に記載されている。
- 派生・外部補完と定義されているカラム（📐 派生・📄 設計のみ）は対象外とする。

---

## 7. Phase 3（将来検討）

**目標**: 運用の効率化と拡張。必要に応じて検討する（[05-considerations.md](05-considerations.md) の C10, C13 等に準拠）。

| 項目 | 内容 | 工数（目安） |
|------|------|----------------|
| 増分更新（C10） | 初版は「期間指定でフル取得・UPSERT」のまま。JV-Link の fromtime と DB の最大日付を比較し変更分のみ取得するオプションは、Phase 3 で運用必要性が明らかになってから検討。設計・突合ロジック・CLI オプション・テストを含む。 | 3〜5 人日 |
| **load-data phase=races の DB ボトルネック解消** | 本ロードマップ §1.1 の既知のボトルネックに対応する。騎手・調教師名の一括取得、スタブ確保の一括化、race_entries の一括 UPSERT を実装し、1 レースあたりの DB 往復を十数回程度に削減する。1 レース = 1 トランザクションの設計は維持。loaders/races.py・loaders/masters.py の変更と結合テストの見直しを含む。 | 2〜3 人日 |
| 監視・メトリクス | 取得レコード数・所要時間・エラー件数等をログまたは外部に送る。集計フォーマットの定義・出力先の選定・ドキュメント化を含む。 | 1.5〜2.5 人日 |
| パフォーマンス計測（C13） | 初版では CI にパフォーマンス閾値は設けない。必要なら 1 年分 load-data の所要時間・メモリを手動計測し、README や [60-capacity-operations.md](../database/60-capacity-operations.md) に目安として記載。計測手順の整備・ドキュメント化。 | 0.5〜1 人日 |
| スキーマ変更（マイグレーション） | データを保持したままカラム追加等ができる migration の仕組み（01-product-requirements 非機能要件）。Alembic 等の導入・既存 init.sql との役割分担・初回適用手順の整備。 | 2〜4 人日 |

**Phase 3 合計（目安）: 約 7〜12.5 人日**（将来検討のため、スコープ・優先度により変動する。）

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
