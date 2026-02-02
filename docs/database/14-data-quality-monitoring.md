# データ品質監査（ロード全件登録の確認）

データローダーで読み取ったレコードがすべてDBに登録されているかを確認する監査方法を定義する。JV-Dataはストリームであるため「元データの総件数」を別途取得できないため、**ロード実行時の処理件数**と**DBの実件数**の照合、および**整合性チェック**の組み合わせで監査する。

---

## 目次

1. [監査の種類](#1-監査の種類)
2. [ロード実行件数の永続化](#2-ロード実行件数の永続化)
3. [ロード直後の照合（Run vs DB）](#3-ロード直後の照合run-vs-db)
4. [整合性チェック（ソース不要）](#4-整合性チェックソース不要)
5. [期間別件数サマリ](#5-期間別件数サマリ)
6. [実行タイミングと運用](#6-実行タイミングと運用)

---

## 1. 監査の種類

| 種類 | 目的 | 前提 |
|------|------|------|
| **Run vs DB** | 当該ロードで処理した件数とDBの件数の照合（取りこぼし・重複の目安） | ロード完了時に `record_count_by_spec` を進捗ファイルに保存していること |
| **整合性チェック** | テーブル間の一貫性（冗長化・FK・重複なし） | なし（いつでも実行可能） |
| **期間別サマリ** | 日付ごとの件数で欠損・異常を発見 | なし |

**Run vs DB の解釈**: DB は UPSERT（同一キーで上書き）のため、**ストリームで同一キーが複数回送られると「処理件数」＞「DB件数」** になる。厳密な一致比較は「ストリームに重複が無い前提」でのみ有効。重複があり得る場合は「取りこぼしなし」（DB が Run より少なくないこと）の確認や参考表示とする。

---

## 2. ロード実行件数の永続化

データローダーはストリーム処理中にレコード種別ごとの**処理・保存件数**を `record_count_by_spec`（例: `{"RA": 12345, "SE": 98765}`）として集計している。監査で「期待件数」として使うため、**ロード完了時**にこの値を進捗ファイル（`logs/load_progress.json`）に保存する。

- **保存タイミング**: phase=races の RACE ストリーム処理が正常終了した直後（`_read_and_save_data` 内の成功パス）
- **保存キー**: 既存のレジューム用キー（`races_normal_2025-01-01_2025-12-31` 等）と同じ
- **保存内容**: 既存の `start_date`, `end_date`, `phase`, `use_setup` に加え、`record_count_by_spec`（レコード種別→件数の辞書）と `completed_at`（ISO8601）

これにより「直近の races ロード」の期待件数を後から参照できる。

- **phase=odds**: 現状は進捗キーを渡していないため、期待件数の永続化は phase=races のみを対象とする。必要に応じて odds 用キーと保存を追加できる。
- **phase=masters**: 日付範囲で絞れないが、Run vs DB とは無関係である。当該 run で処理した件数（`record_count_by_spec`）とDBの**該当テーブル総件数**を照合すれば Run vs DB は可能である。phase=masters 完了時にも `record_count_by_spec` を進捗に保存する実装にすれば、UM→horses、KS→jockeys 等の照合ができる。現状は phase=races のみ進捗に保存しているため、masters の Run vs DB を行う場合は保存を追加する。

---

## 3. ロード直後の照合（Run vs DB）

進捗ファイルに `record_count_by_spec` が保存されている run について、DBの実件数と比較する。phase によって「実件数」の取り方（期間で絞るか総件数か）が異なる。

**注意**: `record_count_by_spec` は「ストリームから処理したレコード数」を数える。DB は UPSERT のため同一キーは1行にまとまり、**同一 run 内でストリームに同一キーが複数回含まれると Run ＞ DB になる**。そのため「一致」はストリームに重複が無い前提でのみ期待できる。重複があり得る場合は「取りこぼしなし」（実件数が期待値未満でないこと）の確認とする。

### 3.1 phase=races の照合

- **RA（レース）**:  
  `SELECT COUNT(*) FROM races WHERE date >= :start_date AND date <= :end_date`  
  → 期待値: `record_count_by_spec["RA"]`
- **SE（出走馬）**:  
  `SELECT COUNT(*) FROM race_entries WHERE race_date >= :start_date AND race_date <= :end_date`  
  → 期待値: `record_count_by_spec["SE"]`

**解釈**: ストリームが同一 run で同一キーを重複送信しない前提なら、一致を期待できる。一致しない場合は「ロード中のエラーでコミットされなかった」「パーススキップが発生した」、または**ストリーム側の重複**（同一キーが複数回送られると Run ＞ DB になる）をログで確認する。ストリームに重複があり得る運用では、Run vs DB では取りこぼしを一意に判定できず、参考表示や「実件数が明らかに少ない」場合のアラートに留める。

### 3.2 phase=masters の照合

- **比較対象**: 当該 run で処理した件数（`record_count_by_spec`）と、DBの**該当テーブル総件数**（日付では絞らない）。
- **UM（馬）**: 期待値 `record_count_by_spec["UM"]` vs `SELECT COUNT(*) FROM horses`
- **KS（騎手）**: 期待値 `record_count_by_spec["KS"]` vs `SELECT COUNT(*) FROM jockeys`
- **CH（調教師）**: 期待値 `record_count_by_spec["CH"]` vs `SELECT COUNT(*) FROM trainers`
- **BN（馬主）**: 期待値 `record_count_by_spec["BN"]` vs `SELECT COUNT(*) FROM owners`
- **BR（生産者）**: 期待値 `record_count_by_spec["BR"]` vs `SELECT COUNT(*) FROM breeders`

**解釈**: DIFN では**同一キーが複数回送られる**ため、**Run（処理件数）＞ DB（ユニーク件数）** になることが通常である。Run vs DB で「一致」は期待せず、**参考表示**（総件数の目安・取りこぼしの有無の参考）として扱う。監査では「実件数が期待値未満でないこと（取りこぼしなし）」を確認する運用とする。

### 3.3 phase=odds の照合（将来拡張）

- O1 は `odds`（単複枠確定）と `odds_win_history`（時系列）に分かれるため、単純な件数一致は期待しない。
- レース単位で「該当 race_id のオッズが1件以上あるか」を確認するクエリで代替できる。

### 3.4 監査コマンドの仕様（例）

- 入力: 進捗ファイルの run キー（未指定の場合は直近1件）、または `--start-date` / `--end-date` / `--phase` を明示指定。
- 処理: 該当 run の `record_count_by_spec` と `start_date` / `end_date` を読み、DBの実件数を取得して比較。
- 出力: レコード種別ごとに「期待件数 / 実件数 / 一致可否」を表示。phase=races で不一致時は終了コード 1。phase=masters は重複により一致しないことが通常のため参考表示のみとし、終了コードは常に 0 とする。

---

## 4. 整合性チェック（ソース不要）

「全件登録」の直接証明にはならないが、DB内部の一貫性を保つために定期的に実行する。

### 4.1 race_entries.race_date と races.date の一致

[32-query-patterns.md](32-query-patterns.md#52-race_entriesrace_dateとracesdateの整合性チェック) を参照。

```sql
SELECT re.race_id, re.race_date AS entries_date, r.date AS races_date, COUNT(*) AS mismatch_count
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE re.race_date != r.date
GROUP BY re.race_id, re.race_date, r.date;
```

期待: 0 行。

### 4.2 重複の有無（race_entries）

同一 (race_id, horse_number, race_date) が2件以上存在しないこと。

```sql
SELECT race_id, horse_number, race_date, COUNT(*) AS cnt
FROM race_entries
GROUP BY race_id, horse_number, race_date
HAVING COUNT(*) > 1;
```

期待: 0 行。

### 4.3 参照整合性（race_entries → races）

すべての `race_entries.race_id` が `races` に存在すること。FK制約で保証されている場合は省略可能。パーティション運用時は同一スキーマ内の参照のみ確認する。

### 4.4 残留ゴースト（スタブ）の検知

[32-query-patterns.md](32-query-patterns.md) の「3日以上経過しても is_stub = TRUE のレコード」検知クエリを定期的に実行する。`check_stubs` コマンドで実行可能。

---

## 5. 期間別件数サマリ

日付ごとの races / race_entries 件数を出し、欠損日や異常な落ち込みを発見する。監査用の直接証明にはならないが、運用上の目安になる。

```sql
-- 日付ごとのレース数・出走馬数
SELECT
    r.date,
    COUNT(DISTINCT r.race_id) AS races_count,
    COUNT(re.race_id) AS entries_count
FROM races r
LEFT JOIN race_entries re ON re.race_id = r.race_id AND re.race_date = r.date
WHERE r.date >= :start_date AND r.date <= :end_date
GROUP BY r.date
ORDER BY r.date;
```

特定日の `races_count` が 0 や極端に少ない場合、その日のロード漏れや取得範囲の確認を行う。

---

## 6. 実行タイミングと運用

| 監査種別 | 推奨タイミング |
|----------|----------------|
| **ロード直後の照合（Run vs DB）** | `load-data` 完了直後、または日次バッチの最後に `audit-load` を実行 |
| **整合性チェック** | 日次バッチ（ETL完了後）。不整合が 0 でない場合はアラート |
| **期間別サマリ** | 週次・月次で目視確認、または閾値アラート |
| **残留ゴースト** | 日次で `check_stubs` を実行 |

---

## 関連ドキュメント

- [32-query-patterns.md](32-query-patterns.md): 整合性チェック・ゴースト検知のSQL
- [40-etl-overview.md](40-etl-overview.md): ETL概要・整合性チェックの位置づけ
- [41-etl-records.md](41-etl-records.md): レコード種別と保存先テーブル
