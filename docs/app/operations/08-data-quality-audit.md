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

DB 内部の一貫性を保つために定期的に実行する。

### 2.1 race_entries.race_date と races.race_date の一致

[32-query-patterns.md](../../database/32-query-patterns.md#52-race_entriesrace_dateとracesdateの整合性チェック) を参照。

```sql
SELECT re.race_id, re.race_date AS entries_date, r.race_date AS races_date, COUNT(*) AS mismatch_count
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE re.race_date != r.race_date
GROUP BY re.race_id, re.race_date, r.race_date;
```

期待: 0 行。

### 2.2 重複の有無（race_entries）

同一 (race_id, horse_number, race_date) が2件以上存在しないこと。

```sql
SELECT race_id, horse_number, race_date, COUNT(*) AS cnt
FROM race_entries
GROUP BY race_id, horse_number, race_date
HAVING COUNT(*) > 1;
```

期待: 0 行。

### 2.3 参照整合性（race_entries → races）

すべての `race_entries.race_id` が `races` に存在すること。FK制約で保証されている場合は省略可能。パーティション運用時は同一スキーマ内の参照のみ確認する。

### 2.4 残留ゴースト（スタブ）の検知

`orchestration/check_stubs.py` で実装。**7日以上** `is_stub = TRUE` のままのレコードを「残留ゴースト」として検知する。`check-stubs` コマンドで実行可能。検知結果は `error_logs` テーブルにも自動記録される。

```sql
-- 各マスタテーブルで残留ゴーストを検知（horses の例）
SELECT horse_cd, created_at::date AS created_date
FROM horses
WHERE is_stub = TRUE
  AND (created_at::date <= :threshold OR updated_at::date <= :threshold)
ORDER BY horse_cd;
```

対象テーブル: `horses`, `jockeys`, `trainers`, `owners`, `breeders`

管理 UI のダッシュボードでは以下のサマリクエリでゴースト件数を表示する（`admin_ui/services/db_stats.py`）:

```sql
SELECT 'horses' AS tbl, COUNT(*) FROM horses
    WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '7 days'
UNION ALL
SELECT 'jockeys', COUNT(*) FROM jockeys
    WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '7 days'
UNION ALL
SELECT 'trainers', COUNT(*) FROM trainers
    WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '7 days'
UNION ALL
SELECT 'owners', COUNT(*) FROM owners
    WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '7 days'
UNION ALL
SELECT 'breeders', COUNT(*) FROM breeders
    WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '7 days';
```

### 2.5 期間別件数サマリ

`orchestration/audit.py` `_count_summary()` で実装。指定期間のレース数・出走馬数を日付ごとに集計する。

```sql
SELECT
    r.race_date,
    COUNT(DISTINCT r.race_id) AS races_count,
    COUNT(re.race_id)         AS entries_count
FROM races r
LEFT JOIN race_entries re
    ON re.race_id = r.race_id AND re.race_date = r.race_date
WHERE r.race_date >= :start_date AND r.race_date <= :end_date
GROUP BY r.race_date
ORDER BY r.race_date;
```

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
