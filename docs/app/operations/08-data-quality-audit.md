# データ品質監査

DB 内部の一貫性と件数傾向から、データ品質の異常を検知する監査方法を定義する。

---

## 目次

1. [監査の種類](#1-監査の種類)
2. [整合性チェック](#2-整合性チェック)
3. [期間別件数サマリ](#3-期間別件数サマリ)
4. [実行タイミングと運用](#4-実行タイミングと運用)

---

## 1. 監査の種類

| 種類 | 目的 | 前提 |
|------|------|------|
| **整合性チェック** | テーブル間の一貫性（冗長化・FK・重複なし） | なし（いつでも実行可能） |
| **期間別サマリ** | 日付ごとの件数で欠損・異常を発見 | なし |

> **補足（Run vs DB 照合を採用しない理由）**: DB は UPSERT のため、ストリームで同一キーが複数回送られると「処理件数 ＞ DB件数」となり、不一致が重複由来か取りこぼし由来かを区別できない。masters（DIFN）では同一キーの重複送信が常態であり、odds も複数テーブルに分散するため件数一致を期待できない。したがってロード処理件数と DB 件数の照合は監査手法として採用しない。ロード処理件数（`record_count_by_spec`）はログに記録されており、問題発生時の調査に利用できる。

---

## 2. 整合性チェック

`check-integrity` コマンド（`orchestration/audit.py`）で DB 内部の一貫性を検証する。チェックはエラー（不整合あり = 終了コード 1）と警告（データ品質の注意喚起のみ）の2種類に分かれる。

### エラー（all_ok に影響する）

#### 2.1 race_entries.race_date と races.race_date の一致

`race_entries.race_date` と `races.race_date` が一致しないレコードを検出する。race_id に日付が埋め込まれているため、通常は発生しない。

期待: 0 件。

#### 2.2 race_entries の重複

同一 (race_id, horse_number, race_date) が2件以上存在しないことを確認する。

期待: 0 件。

#### 2.3 冗長フィールドの同期ずれ

`race_entries` に冗長化した `course_cd`, `track_cd`, `distance`, `track_condition_cd` が `races` テーブルの値と一致することを確認する。

期待: 0 件。

#### 2.4 odds/payouts/odds_win_history の race_date 不一致

`odds`, `payouts`, `odds_win_history` の `race_date` が `races.race_date` と一致することを確認する。

期待: 0 件。

### 警告（all_ok に影響しない）

#### 2.5 出走馬 0 頭のレース

`race_entries` が1件も存在しないレースを検出する。CANCELLED レースは成績が存在しないのが正常であるため、除外される。

#### 2.6 確定成績が未登録の過去レース

過去のレースで `post_final_position` が1件も登録されていないレースを検出する。CANCELLED レースは除外される。

#### 2.7 状態遷移の矛盾

`exception_cd`（取消/除外）と着順・`is_cancelled` の整合性を確認する。取消/除外なのに着順がある、`is_cancelled=TRUE` だが取消系コードでない等のケースを検出する。

#### 2.8 孤立レコード

FK 制約のないテーブル（`race_events`, `race_entry_snapshots`）で参照先が存在しないレコードを検出する。

#### 2.9 順延リンク未設定の CANCELLED レース

`status='CANCELLED'` であるが `postponed_to_date` が設定されていないレースを検出する。`link-postponed` コマンドで一括リンクを設定できる。

### 2.10 残留ゴースト（スタブ）の検知

`check-stubs` コマンド（`orchestration/check_stubs.py`）で実行する。**7日以上** `is_stub = TRUE` のままのレコードを「残留ゴースト」として検知する。検知結果は `error_logs` テーブルにも自動記録される。

対象テーブル: `horses`, `jockeys`, `trainers`, `owners`, `breeders`

管理 UI のダッシュボードでもゴースト件数を表示する（`admin_ui/services/db_stats.py`）。

### 2.11 期間別件数サマリ

`check-integrity --start-date YYYY-MM-DD --end-date YYYY-MM-DD` で実行すると、整合性チェック結果のあとに日付ごとの races / race_entries 件数が出力される。欠損日や異常な落ち込みの発見に使用する。

---

## 3. 期間別件数サマリ

日付ごとの races / race_entries 件数を出し、欠損日や異常な落ち込みを発見する。監査用の直接証明にはならないが、運用上の目安になる。

`check-integrity --start-date YYYY-MM-DD --end-date YYYY-MM-DD` で実行できる。整合性チェック結果のあとに日付ごとの件数が出力される。

特定日の `races_count` が 0 や極端に少ない場合、その日のロード漏れや取得範囲の確認を行う。

---

## 4. 実行タイミングと運用

| 監査種別 | 推奨タイミング |
|----------|----------------|
| **整合性チェック** | 日次バッチ（ETL完了後）に `check-integrity` を実行。不整合が 0 でない場合はアラート |
| **期間別サマリ** | 週次・月次で `check-integrity --start-date ... --end-date ...` を実行して目視確認 |
| **残留ゴースト** | 日次で `check-stubs` を実行 |

### 自動化

タスクスケジューラに `JVStable-Audit` タスクを登録し、毎日 21:00（JVStable-Night 完了後）に `check-integrity` と `check-stubs` を順次実行する。不整合・残留ゴーストが検出された場合は `error_logs` テーブルに記録される。admin-ui ダッシュボードで `error_logs` の未解決レコードを確認できる。

詳細は [07-startup-automation.md](07-startup-automation.md) のセクション 3.1 を参照。

---

## 関連ドキュメント

- [32-query-patterns.md](../../database/32-query-patterns.md): 参照クエリパターン（出馬表・前走・血統）
- [40-etl-overview.md](../../database/40-etl-overview.md): ETL データルール・SQL パターン（§7）
- [41-etl-records.md](../../database/41-etl-records.md): レコード種別と保存先テーブル
- [07-startup-automation.md](07-startup-automation.md): タスクスケジューラ設定（JVStable-Audit）
- [02-commands.md](02-commands.md): CLIコマンド一覧（check-integrity）
