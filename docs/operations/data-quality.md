# データ品質チェック・監視

DB 内部の一貫性と件数傾向からデータ品質の異常を検知する方法、およびアプリケーションの監視方針を定義する。旧 `08-data-quality-audit.md` と `06-devops.md` の監視セクションを統合したドキュメントである。

---

## 1. 監査の種類

| 種類                 | コマンド                                          | 目的                                                   |
| -------------------- | ------------------------------------------------- | ------------------------------------------------------ |
| **整合性チェック**   | `check-integrity`                                 | テーブル間の一貫性（冗長化・FK・重複なし・状態矛盾等） |
| **残留ゴースト検知** | `check-stubs`                                     | 7 日以上 `is_stub=TRUE` のままのレコードを検出         |
| **期間別件数サマリ** | `check-integrity --start-date ... --end-date ...` | 日付ごとの件数で欠損・異常を発見                       |

> **補足（Run vs DB 照合を採用しない理由）**: DB は UPSERT のため、ストリームで同一キーが複数回送られると「処理件数 ＞ DB 件数」となり、不一致が重複由来か取りこぼし由来かを区別できない。ロード処理件数（`record_count_by_spec`）はログに記録されており、問題発生時の調査に利用できる。

---

## 2. 整合性チェック（check-integrity）

`orchestration/audit.py` の `check_integrity()` で DB 内部の一貫性を検証する。チェック項目はエラー（不整合 = 終了コード 1）と警告（注意喚起のみ）の 2 種類に分かれる。検出された不整合は `error_logs` テーブルに自動記録される。

```powershell
uv run jvstable check-integrity
uv run jvstable check-integrity --start-date 2025-01-01 --end-date 2025-12-31
```

### 2.1 エラー（all_ok に影響する）

| #   | キー                         | チェック内容                                                                     | 期待 |
| --- | ---------------------------- | -------------------------------------------------------------------------------- | ---- |
| 1   | `race_date_mismatches`       | `race_entries.race_date` と `races.race_date` の一致                             | 0 件 |
| 2   | `duplicate_entries`          | 同一 (race_id, horse_number, race_date) の重複                                   | 0 件 |
| 3   | `redundant_field_mismatches` | 冗長フィールド（course_cd / track_cd / distance / track_condition_cd）の同期ずれ | 0 件 |
| 4   | `odds_race_date_mismatches`  | odds / payouts / odds_win_history の race_date と races.race_date の不一致       | 0 件 |
| 5   | `race_entry_stats_missing`   | 2004 年以降 JRA 確定出走に `race_entry_stats` 行が欠落                           | 0 件 |
| 6   | `race_entry_stats_pit_jra`   | `horse_finish_jra` PiT 単調性違反（1000 頭ランダム · 合意 v1.1 監査式）          | 0 件 |

### 2.2 警告（all_ok に影響しない）

| #   | キー                    | チェック内容                                                                  | 備考                                                                                                                              |
| --- | ----------------------- | ----------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------- |
| 5   | `races_without_entries` | 出走馬 0 頭のレース                                                           | CANCELLED レースは除外                                                                                                            |
| 6   | `post_data_missing`     | 確定成績が未登録の過去レース                                                  | CANCELLED レースは除外                                                                                                            |
| 7   | `stale_data_division`   | 成績確定 `7` に到達していない過去レース（`data_division=2` 等の低区分のまま） | 当日レースは除外。monotonic merge 導入後は新規ダウングレードは防止されるが、**修正前に既に `2` に戻ったデータ**は本警告で検知する |
| 8   | `state_conflicts`       | 状態遷移の矛盾（exception_cd と着順 / is_cancelled の不整合）                 | 取消なのに着順あり等。取消反映は `realtime` AV（[realtime.md](realtime.md) §4.3）                                                 |
| 9   | `orphaned_records`      | FK なしテーブル（race_events / race_entry_snapshots）の孤立レコード           | 参照先の races が存在しない                                                                                                       |
| 10  | `unlinked_postponed`    | CANCELLED レースで順延先候補が存在するにもかかわらずリンク未設定              | `link-postponed` で解消可能                                                                                                       |

### 2.3 期間別件数サマリ

`--start-date` / `--end-date` を指定した場合、整合性チェック結果のあとに日付ごとの races / race_entries 件数が出力される。特定日の件数が 0 や極端に少ない場合、ロード漏れや取得範囲の確認を行う。

### 2.4 race_entry_stats 欠落・PiT 監査（Vanguard 合意 v1.1）

`check-integrity` に **エラー**として組込済みである。日次監査（[automation.md](automation.md) の `JVStable-Audit`）で自動実行される。

| チェックキー               | 内容                                                                      | 監査式                                                                |
| -------------------------- | ------------------------------------------------------------------------- | --------------------------------------------------------------------- |
| `race_entry_stats_missing` | JRA 確定出走（`data_division='7'` · `exception_cd='0'`）に stats 行がない | 2004 年以降 · `missing = 0`                                           |
| `race_entry_stats_pit_jra` | 中央累計 `horse_finish_jra` の PiT 単調性                                 | 1000 頭ランダム · `exception_cd IN ('0','4','5','6','7')` · 違反 0 件 |

**PiT 判定**: 同一馬を `race_date` 昇順に並べ、隣接 2 走で累計が **非減少** かつ **差 ≤ 1** であること。`decrease` は常に 0 必須。

**Vanguard 突合**: 固定 seed `0.20260613` で再現比較する。定例 `check-integrity` は seed 未固定（ランダム 1000 頭）である。

**stats 再取込**: 行欠落検出時は [commands.md §2 stats フェーズ](commands.md#stats-フェーズの運用race_entry_stats) の `--setup` 手順を参照する。

---

## 3. 残留ゴースト検知（check-stubs）

`orchestration/check_stubs.py` の `run_check_stubs()` で実行する。**7 日以上** `is_stub=TRUE` のままのレコードを「残留ゴースト」として検知し、テーブル別・件数付きで表示する。

```powershell
uv run jvstable check-stubs
```

対象テーブル: `horses`, `jockeys`, `trainers`, `owners`, `breeders`

管理 UI のダッシュボードでもゴースト件数を表示する。

---

## 4. 実行タイミングと自動化

| 監査種別           | 推奨タイミング                                                        |
| ------------------ | --------------------------------------------------------------------- |
| **整合性チェック** | 日次バッチ（ETL 完了後）に `check-integrity` を実行                   |
| **期間別サマリ**   | 週次・月次で `check-integrity --start-date ... --end-date ...` を実行 |
| **残留ゴースト**   | 日次で `check-stubs` を実行                                           |

タスクスケジューラに `JVStable-Audit` タスクを登録し、毎日 21:30（JVStable-Night 完了後）に `check-integrity` と `check-stubs` を順次実行する。ログは `logs/check-integrity-month{MM}.log` と `logs/check-stubs-month{MM}.log` に分離して出力する。詳細は [automation.md](automation.md) を参照する。

---

## 5. アプリケーションログ

### 5.1 ログ形式

- 出力先: 標準出力および `--log-file` で指定したファイル（タスクスケジューラ実行時は [automation.md §5.1](automation.md#51-ログファイル) の月次ログ）
- 形式: `日時 - モジュール - レベル - メッセージ`
- メトリクス: `METRICS` プレフィックスの JSON 行

```
METRICS {"event": "run_summary", "elapsed_sec": 123.45, "phases": ["races"], "record_count_by_spec": {"RA": 100}}
```

### 5.2 ログの確認

```powershell
# メトリクス行のみ抽出
Select-String -Path logs\jvstable.log -Pattern "METRICS "

# エラーのみ抽出
Select-String -Path logs\jvstable.log -Pattern "ERROR"

# 末尾を表示
Get-Content logs\jvstable.log -Tail 50
```

### 5.3 error_logs テーブル

ETL 中のパースエラー・ロードエラーは `error_logs` テーブルに記録される。`error_logs` は履歴保持（追記）を前提とし、同一種別のエラーが再発した場合も新規行として記録する。admin-ui ダッシュボードの「エラーログ」画面で確認・解決済みマークが可能である。

現在の未解決状況は集約ビュー `v_error_log_issue_summary` で確認できる。保持期間ポリシーを適用して古いログを削除する場合は、`uv run jvstable prune-error-logs` を実行する。

---

## 6. DB 監視

[../database/capacity.md](../database/capacity.md) に従い、以下を監視する。

- 接続数
- WAL サイズ
- ディスク使用量
- パーティション数（pg_partman 自動管理）

---

## 7. CI/CD **[未実装]**

以下の CI/CD パイプラインは推奨構成であるが、現時点では GitHub Actions 等のワークフロー定義は未実装である。

| ジョブ     | コマンド                             | トリガー                        |
| ---------- | ------------------------------------ | ------------------------------- |
| Lint       | `uv run ruff check .`                | プッシュ・PR                    |
| Format     | `uv run ruff format --check .`       | プッシュ・PR                    |
| 型チェック | `uv run ty check .`                  | プッシュ・PR                    |
| 単体テスト | `uv run pytest -m "not integration"` | プッシュ・PR                    |
| 結合テスト | `uv run pytest -m integration`       | プッシュ・PR（PostgreSQL 必要） |
| カバレッジ | `uv run pytest --cov=src/jvstable`   | PR                              |

---

## 8. セキュリティ

| 項目                   | 方針                                                       |
| ---------------------- | ---------------------------------------------------------- |
| **認証情報**           | `.env` で管理。ファイル権限で保護。`.gitignore` に記載済み |
| **ネットワーク**       | DB は NAS 内または VPN 内に限定                            |
| **依存関係**           | `uv.lock` を利用し、定期的に脆弱性チェック                 |
| **スクレイピング認証** | netkeiba / 競馬ブックのパスワードは `.env` に格納          |

---

## 9. 関連ドキュメント

- コマンド一覧: [commands.md](commands.md)
- 自動化: [automation.md](automation.md)
- ETL 概要: [../etl/README.md](../etl/README.md)
- クエリパターン: [../database/query-patterns.md](../database/query-patterns.md)
