# 運用シナリオ

JVStable の代表的な運用シナリオと実行手順を説明する。

---

## 1. 初回構築

レース・出走馬・マスタ・オッズを全期間で揃える場合の手順。

### 1.1 推奨する実行順序

1. **マスタを最初に実行**（騎手名・調教師名の冗長化に必要）
2. **繁殖馬マスタを取得**（血統データの完全性に必要）
3. **レース → 出走別着度数 → オッズ → マイニング** の順（`--setup` 時の一連実行。mining 完了後に apply-views → refresh-statistics → refresh-derived が自動実行される）
4. **インデックスを作成**（データ投入後に実行すると高速）

### 1.2 実行コマンド

```powershell
# 1. マスタを1回だけ取得（DIFF → DIFN）
uv run jvstable load-data --start-date 1986-01-01 --end-date 1986-01-01 --phase masters --setup

# 2. 繁殖馬マスタを取得（BLDN/HN → breeding_horses）
uv run jvstable load-data --start-date 1986-01-01 --end-date 2099-12-31 --phase pedigree --setup

# 3. レース・出走別着度数・オッズ・マイニングを一連で取得
#    mining フェーズ完了後、apply-views → refresh-statistics → refresh-derived が自動実行される
uv run jvstable load-data --start-date 1986-01-01 --end-date 2025-12-31 --setup

# 4. インデックスを作成（データ投入後に実行すると高速）
uv run jvstable apply-indexes
```

### 1.3 注意事項

- **10 年を超える期間は分割実行を推奨**（例: 10 年ずつ）
- `--setup` で option=4（セットアップ）を使用し、保持期間制限を避ける
- マスタ・繁殖馬マスタは 1 回実行すればよい
- **apply-views、refresh-statistics、refresh-derived は mining フェーズ完了時に自動実行される**ため、手動実行は不要である
- 完了済みフェーズはスキップされる（`--force` で再実行可）

### 1.4 所要時間の目安

| 期間               | 所要時間（目安） |
| ------------------ | ---------------- |
| 1 年分             | 数時間           |
| 5 年分             | 1〜2 日          |
| 全期間（約 40 年） | 1〜2 週間        |

JV-Link の取得速度は API 側の制限を受ける。

### 1.5 血統（4・5 代）を埋める場合

`pedigree_closure` の 4・5 代は `horses`（UM）だけでは曾祖父母が DB に無いため 0 件になる。1.2 で繁殖馬マスタ（HN）を取得済みなので、続けて `refresh-pedigree 5` を実行すると 4・5 代が埋まる。

```powershell
# 閉包を 5 代まで再構築（breeding_horses があれば 4・5 代が追加される）
uv run jvstable refresh-pedigree 5
```

**注意**: `refresh-pedigree 5` は全馬の 5 代血統を再構築するため、**十数時間かかる**。初回構築後に 1 回実行すればよい。

---

## 2. 日次更新

毎日決まった時刻に `load-data` を実行し、その日の開催分や増分を取り込む運用。手動実行でもスケジューラ等で自動実行でも同じコマンドでよい。UPSERT のため**冪等**であり、同じ日付範囲を複数回実行しても問題ない。

### 2.1 通常更新

`--phase` を省略した場合の一連実行:

- **`--setup` なし**（日次更新）: masters → pedigree → races → stats → odds → mining
- **`--setup` あり**（初回構築）: races → stats → odds → mining

mining フェーズ完了後、**apply-views** → **refresh-statistics** → **refresh-derived** が自動実行される。

```powershell
# 日付省略で前後3日分を取得（スケジューラ運用向き）
uv run jvstable load-data

# 明示的に期間を指定
uv run jvstable load-data --start-date 2025-01-01 --end-date 2025-12-31
```

### 2.2 レース当日の更新

レース当日のデータ取得は **2 つのコマンドを使い分ける**。

#### load-data（蓄積系 / JVOpen）

出馬表・枠順確定などの蓄積系データを取り込む。

```powershell
uv run jvstable load-data
```

#### realtime（速報系 / JVRTOpen）

オッズ・馬体重・騎手変更・天候変更などの速報データを取得する。

```powershell
# ポーリングモード（5分間隔で自動巡回）
uv run jvstable realtime

# 1回だけ実行
uv run jvstable realtime --once

# 特定レースのみ取得
uv run jvstable realtime --race-id 202501180511
```

### 2.3 実行タイミングの目安

| 時刻  | コマンド                          | 目的                                |
| ----- | --------------------------------- | ----------------------------------- |
| 8:00  | `realtime`                        | リアルタイム速報取得を開始          |
| 9:00  | `load-data`（morning）            | 蓄積系データ取得（DM/TM・出走表等） |
| 20:00 | `realtime --once`                 | 速報データ一括回収（取得漏れ補完）  |
| 20:25 | `load-data`（night）              | 確定成績・払戻・マスタ更新          |
| 21:00 | `check-integrity` + `check-stubs` | 整合性チェック                      |

morning（load-data）と realtime の同時実行時は UPSERT の `COALESCE` 保護により、realtime で取得済みのデータを上書きしない。

### 2.4 JVOpen と JVRTOpen の違い

| 項目     | JVOpen（蓄積系）         | JVRTOpen（リアルタイム系）     |
| -------- | ------------------------ | ------------------------------ |
| 用途     | 履歴・マスタ・確定データ | 速報データ（オッズ・馬体重等） |
| 取得単位 | 日付範囲                 | レース単位                     |
| コマンド | `load-data`              | `realtime`                     |

### 2.5 自動化

| タスク名              | コマンド                          | 実行時刻   |
| --------------------- | --------------------------------- | ---------- |
| JVStable-Realtime     | `realtime`                        | 毎日 8:00  |
| JVStable-Morning      | `load-data`                       | 毎日 9:00  |
| JVStable-RealtimeOnce | `realtime --once`                 | 毎日 20:00 |
| JVStable-Night        | `load-data`                       | 毎日 20:25 |
| JVStable-Audit        | `check-integrity` + `check-stubs` | 毎日 21:00 |

詳細な登録手順は [automation.md](automation.md) を参照する。

---

## 3. 障害時の対応

### 3.1 処理が途中で停止した場合

同じコマンドを再実行する。UPSERT により冪等に処理される。完了済みフェーズは進捗ファイルによりスキップされる（`--force` で再実行可）。

```powershell
uv run jvstable load-data --start-date 2025-01-01 --end-date 2025-12-31
```

### 3.2 データ不整合が疑われる場合

```powershell
# 1. 整合性を確認
uv run jvstable check-integrity

# 2. 残留ゴーストを確認
uv run jvstable check-stubs

# 3. 該当期間で再取得
uv run jvstable load-data --start-date 2025-01-01 --end-date 2025-01-31
```

### 3.3 順延レースの管理

天候や災害により開催が順延された場合、中止レースと順延先レースは**別の race_id** として管理される。

- **中止レコード**: `status='CANCELLED'`、`postponed_to_date` で順延先日付を記録
- **実施レコード**: `status='COMPLETED'`、`original_date` で元日程を記録
- **自動リンク**: `link_postponed_races()` がロード時に自動実行される。事後の一括リンクは `link-postponed` コマンドで実行可能

### 3.4 スキーマ・制約違反の場合

init-db で完全初期化のうえ、load-data で再投入する。

```powershell
uv run jvstable init-db
uv run jvstable load-data --start-date 1986-01-01 --end-date 2025-12-31 --setup
```

---

## 4. code_masters の更新

`schemas/seeds/code_masters.sql` を更新した後、既存 DB にだけ反映する。

```powershell
uv run jvstable seed-code-masters
```

---

## 5. データ品質モニタリング

### 5.1 残留ゴースト検知

```powershell
uv run jvstable check-stubs
```

### 5.2 整合性チェック

```powershell
uv run jvstable check-integrity
```

### 5.3 メトリクス確認

```powershell
Select-String -Path logs\jvstable.log -Pattern "METRICS "
```

詳細は [data-quality.md](data-quality.md) を参照する。

---

## 6. 関連ドキュメント

- 初回セットアップ: [setup.md](setup.md)
- コマンド一覧: [commands.md](commands.md)
- 自動化: [automation.md](automation.md)
- バックアップ・リカバリ: [backup.md](backup.md)
- データ品質監査: [data-quality.md](data-quality.md)
- リアルタイムコマンド: [realtime.md](realtime.md)
