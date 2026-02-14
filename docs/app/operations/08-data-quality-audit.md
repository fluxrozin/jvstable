# データ品質監査

DB 内部の一貫性と件数傾向から、データ品質の異常を検知する監査方法を定義する。

---

## 1. 監査の種類

| 種類 | コマンド | 目的 |
|------|---------|------|
| **整合性チェック** | `check-integrity` | テーブル間の一貫性（冗長化・FK・重複なし・状態矛盾等） |
| **残留ゴースト検知** | `check-stubs` | 7日以上 `is_stub=TRUE` のままのレコードを検出 |
| **期間別件数サマリ** | `check-integrity --start-date ... --end-date ...` | 日付ごとの件数で欠損・異常を発見 |

> **補足（Run vs DB 照合を採用しない理由）**: DB は UPSERT のため、ストリームで同一キーが複数回送られると「処理件数 ＞ DB件数」となり、不一致が重複由来か取りこぼし由来かを区別できない。masters（DIFN）では同一キーの重複送信が常態であり、odds も複数テーブルに分散するため件数一致を期待できない。ロード処理件数（`record_count_by_spec`）はログに記録されており、問題発生時の調査に利用できる。

---

## 2. 整合性チェック（check-integrity）

`orchestration/audit.py` の `check_integrity()` で DB 内部の一貫性を検証する。チェック項目はエラー（不整合 = 終了コード 1）と警告（注意喚起のみ）の2種類に分かれる。検出された不整合は `error_logs` テーブルに自動記録される。

```bash
uv run jvstable check-integrity
uv run jvstable check-integrity --start-date 2025-01-01 --end-date 2025-12-31
```

### 2.1 エラー（all_ok に影響する）

| # | キー | チェック内容 | 期待 |
|---|------|------------|------|
| 1 | `race_date_mismatches` | `race_entries.race_date` と `races.race_date` の一致 | 0 件 |
| 2 | `duplicate_entries` | 同一 (race_id, horse_number, race_date) の重複 | 0 件 |
| 3 | `redundant_field_mismatches` | 冗長フィールド（course_cd / track_cd / distance / track_condition_cd）の同期ずれ | 0 件 |
| 4 | `odds_race_date_mismatches` | odds / payouts / odds_win_history の race_date と races.race_date の不一致 | 0 件 |

### 2.2 警告（all_ok に影響しない）

| # | キー | チェック内容 | 備考 |
|---|------|------------|------|
| 5 | `races_without_entries` | 出走馬 0 頭のレース | CANCELLED レースは除外 |
| 6 | `post_data_missing` | 確定成績（post_final_position）が未登録の過去レース | CANCELLED レースは除外 |
| 7 | `state_conflicts` | 状態遷移の矛盾（exception_cd と着順 / is_cancelled の不整合） | 取消なのに着順あり等 |
| 8 | `orphaned_records` | FK なしテーブル（race_events / race_entry_snapshots）の孤立レコード | 参照先の races が存在しない |
| 9 | `unlinked_postponed` | CANCELLED レースで順延先候補が存在するにもかかわらずリンク未設定 | `link-postponed` で解消可能。単純中止（候補なし）は対象外 |

### 2.3 期間別件数サマリ

`--start-date` / `--end-date` を指定した場合、整合性チェック結果のあとに日付ごとの races / race_entries 件数が出力される。特定日の件数が 0 や極端に少ない場合、ロード漏れや取得範囲の確認を行う。

---

## 3. 残留ゴースト検知（check-stubs）

`orchestration/check_stubs.py` の `run_check_stubs()` で実行する。**7日以上** `is_stub=TRUE` のままのレコードを「残留ゴースト」として検知し、テーブル別・件数付きで表示する。検知結果は `error_logs` テーブルにも自動記録される。

```bash
uv run jvstable check-stubs
```

対象テーブル: `horses`, `jockeys`, `trainers`, `owners`, `breeders`

管理 UI のダッシュボードでもゴースト件数を表示する（`admin_ui/services/db_stats.py`）。

---

## 4. 実行タイミングと運用

| 監査種別 | 推奨タイミング |
|----------|----------------|
| **整合性チェック** | 日次バッチ（ETL 完了後）に `check-integrity` を実行。エラーが 0 でない場合はアラート |
| **期間別サマリ** | 週次・月次で `check-integrity --start-date ... --end-date ...` を実行して目視確認 |
| **残留ゴースト** | 日次で `check-stubs` を実行 |

### 自動化

タスクスケジューラに `JVStable-Audit` タスクを登録し、毎日 21:00（JVStable-Night 完了後）に `check-integrity` と `check-stubs` を順次実行する。不整合・残留ゴーストが検出された場合は `error_logs` テーブルに記録される。admin-ui ダッシュボードで `error_logs` の未解決レコードを確認できる。

詳細は [07-startup-automation.md](07-startup-automation.md) のセクション 3.1 を参照する。

---

## 関連ドキュメント

- [02-commands.md](02-commands.md): CLI コマンド一覧（check-integrity / check-stubs）
- [07-startup-automation.md](07-startup-automation.md): タスクスケジューラ設定（JVStable-Audit）
- [../../database/40-etl-overview.md](../../database/40-etl-overview.md): ETL データルール・SQL パターン
- [../../database/32-query-patterns.md](../../database/32-query-patterns.md): 参照クエリパターン
