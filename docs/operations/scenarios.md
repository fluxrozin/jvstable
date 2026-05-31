# 運用シナリオ

JVStable の代表的な運用シナリオと実行手順を説明する。

---

## 1. 初回構築

レース・出走馬・マスタ・オッズを全期間で揃える場合の手順。

### 1.1 推奨する実行順序

1. **マスタを最初に実行**（騎手名・調教師名の冗長化に必要）
2. **繁殖馬マスタを取得**（血統データの完全性に必要）
3. **レース → 出走別着度数 → オッズ → マイニング** の順（`--setup` 時の一連実行。mining 完了後に apply-indexes → apply-views → refresh-statistics → refresh-backtest-statistics → refresh-derived が自動実行される）

### 1.2 実行コマンド

```powershell
# 1. マスタを1回だけ取得（DIFF → DIFN）
uv run jvstable load-data --start-date 1986-01-01 --end-date 1986-01-01 --phase masters --setup

# 2. 繁殖馬マスタを取得（BLDN/HN → breeding_horses）
uv run jvstable load-data --start-date 1986-01-01 --end-date 2099-12-31 --phase pedigree --setup

# 3. レース・出走別着度数・オッズ・マイニングを一連で取得
#    mining フェーズ完了後、apply-indexes → apply-views → refresh-statistics → refresh-backtest-statistics → refresh-derived が自動実行される
uv run jvstable load-data --start-date 1986-01-01 --end-date 2025-12-31 --setup

# 4. mining のみ再実行し、後処理は手動運用のため省略
uv run jvstable load-data --start-date 2025-01-01 --end-date 2025-01-31 --phase mining --skip-post-mining-tasks
```

### 1.3 注意事項

- `--setup` で option=4（セットアップ）を使用し、保持期間制限を避ける
- マスタ・繁殖馬マスタは 1 回実行すればよい
- **`--setup` 時は mining フェーズ完了後に apply-indexes → apply-views → refresh-statistics → refresh-backtest-statistics → refresh-derived が自動実行される**ため、手動での `apply-indexes` は不要である
- 日次更新時は refresh-statistics → refresh-backtest-statistics → refresh-derived のみ自動実行される（apply-indexes / apply-views は既に適用済みのためスキップ）
- 自動後処理を実行したくない場合は `--skip-post-mining-tasks` を指定する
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

mining フェーズ完了後、**refresh-statistics** → **refresh-backtest-statistics** → **refresh-derived** が自動実行される（日次更新時は apply-indexes / apply-views はスキップされる）。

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

| 時刻  | コマンド                                  | 目的                                               |
| ----- | ----------------------------------------- | -------------------------------------------------- |
| 1:00  | `realtime --once`（前日 `--target-date`） | 前日分の速報最終回収（ポーリング打ち切り後の補完） |
| 3:00  | `realtime --once`（当日）                 | 早朝帯の速報回収・取りこぼし補完                   |
| 7:00  | `load-data`（morning）                    | 蓄積系データ取得（DM/TM・出走表等）                |
| 8:00  | `realtime`                                | リアルタイム速報取得を開始（16:45 JST で終了）     |
| 17:00 | `realtime --once`（翌日 `--target-date`） | 翌開催日の速報系を先取り                           |
| 19:30 | `realtime --once`（当日）                 | 夕方の速報データ一括回収（取得漏れ補完）           |
| 20:00 | `realtime --once`（翌日 `--target-date`） | 翌開催日の速報系を再取得                           |
| 20:30 | `load-data`（night）                      | 確定成績・払戻・マスタ更新                         |
| 21:30 | `check-integrity` + `check-stubs`         | 整合性チェック                                     |
| 21:50 | `scrape`（NAS）                           | ±3 日の全レースを強制上書きで補完                  |
| 22:20 | `extract-comments`（NAS）                 | コメント抽出                                       |
| 22:40 | `analyze-comments`（NAS）                 | コメント構造化（LLM）                              |
| 23:00 | `embed-comments`（NAS）                   | コメントベクトル化                                 |
| 23:20 | `realtime --once`（翌日 `--target-date`） | 翌日分の最終速報回収                               |

morning（load-data）は realtime の前に完了するため、JV-Link COM の同時アクセスは発生しない。UPSERT の `COALESCE` 保護（オッズ・馬体重等）と **`data_division` monotonic merge**（`races` / `race_entries`）により、realtime / night で取得済みの確定データを低区分再送で上書きしない。

### 2.4 JVOpen と JVRTOpen の違い

| 項目     | JVOpen（蓄積系）         | JVRTOpen（リアルタイム系）          |
| -------- | ------------------------ | ----------------------------------- |
| 用途     | 履歴・マスタ・確定データ | 速報データ（オッズ・馬体重等）      |
| 取得単位 | 日付範囲                 | レース単位                          |
| コマンド | `load-data`              | `realtime` / `load-timeseries-odds` |

### 2.5 土曜夜の data_division 再送

JV-Data の仕様上、土曜日中に成績確定（`data_division=7`）したレースが、土曜夜の翌週向けバッチで `data_division=2`（出馬表）として再配信されることがある。ETL は `max(既存, 新規)` で区分ダウングレードを拒否する（[ETL概要](../etl/README.md) セクション 3.2）。`load-data` night 実行後も VIEW 用の `data_division` と `post_*` 成績が維持される。

### 2.6 自動化

| タスク名                     | コマンド                                  | 実行時刻   |
| ---------------------------- | ----------------------------------------- | ---------- |
| JVStable-RealtimeOncePrevDay | `powershell` + `uv run … realtime --once` | 毎日 1:00  |
| JVStable-RealtimeOnce        | `realtime --once`                         | 毎日 3:00  |
| JVStable-Morning             | `load-data`                               | 毎日 7:00  |
| JVStable-Realtime            | `realtime`                                | 毎日 8:00  |
| JVStable-RealtimeOnceNextDay | `powershell` + `uv run … realtime --once` | 毎日 17:00 |
| JVStable-RealtimeOnce        | `realtime --once`                         | 毎日 19:30 |
| JVStable-RealtimeOnceNextDay | `powershell` + `uv run … realtime --once` | 毎日 20:00 |
| JVStable-Night               | `load-data`                               | 毎日 20:30 |
| JVStable-Audit               | `check-integrity` + `check-stubs`         | 毎日 21:30 |
| scraper（NAS）               | `scrape`                                  | 毎日 21:50 |
| extract-comments（NAS）      | `extract-comments`                        | 毎日 22:20 |
| analyze-comments（NAS）      | `analyze-comments`                        | 毎日 22:40 |
| embed-comments（NAS）        | `embed-comments`                          | 毎日 23:00 |
| JVStable-RealtimeOnceNextDay | `powershell` + `uv run … realtime --once` | 毎日 23:20 |

ログはタスク実行時の月で `logs/*-month{MM}.log` に出力する（例: `logs/load-data-month10.log`）。Windows タスクの登録内容は `installer/install.ps1` が §1.1 と同一のトリガーを設定する。詳細は [automation.md §3](automation.md#31-タスク一覧) を参照する。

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

## 5. 時系列オッズのバックフィル

`realtime --once` は当日分しか取得しないため、過去レースの時系列オッズ（0B41）を遡って取得したい場合は `load-timeseries-odds` を使用する。

### 5.1 典型的な利用シーン

| シーン                                 | コマンド例                                                                          |
| -------------------------------------- | ----------------------------------------------------------------------------------- |
| 初回構築後に時系列オッズを埋める       | `load-timeseries-odds --start-date 2020-01-01 --end-date 2025-12-31`                |
| 異常検知特徴量も含めて埋める           | `load-timeseries-odds --start-date 2020-01-01 --end-date 2025-12-31 --with-anomaly` |
| 特定月だけ再取得（データ破損時）       | `load-timeseries-odds --start-date 2024-06-01 --end-date 2024-06-30 --force`        |
| JV-Link への負荷を減らしてゆっくり取得 | `load-timeseries-odds --start-date 2024-01-01 --end-date 2024-12-31 --interval 2.0` |

### 5.2 前提条件

- `load-data --phase races` が完了していること（`races` テーブルにレースが存在する必要がある）
- 0B41 データは**レース確定後**に利用可能となる。未確定（発売前）のレースでは取得できない

### 5.3 レジューム

既に `odds_win_history` にデータがあるレースは自動的にスキップするため、処理途中で中断しても再実行すれば未処理のレースから再開される。`--force` で全レースを再取得することも可能である。

### 5.4 大量取得時の注意

全期間を一括で取得する場合は 3〜4 日かかる。年単位で分割実行することを推奨する。

```powershell
# 年単位で分割実行する例
uv run jvstable load-timeseries-odds --start-date 2020-01-01 --end-date 2020-12-31
uv run jvstable load-timeseries-odds --start-date 2021-01-01 --end-date 2021-12-31
uv run jvstable load-timeseries-odds --start-date 2022-01-01 --end-date 2022-12-31
```

---

## 6. データ品質モニタリング

### 6.1 残留ゴースト検知

```powershell
uv run jvstable check-stubs
```

### 6.2 整合性チェック

```powershell
uv run jvstable check-integrity
```

`check-integrity` の警告には、成績確定 `7` に到達していない過去レース（`stale_data_division`）の検知も含まれる。monotonic merge 導入後は新規の区分ダウングレードは防止されるが、過去に `2` へ戻ってしまったレースの修復は別途 `load-data` 再取得等が必要である。

### 6.3 メトリクス確認

```powershell
Select-String -Path logs\jvstable.log -Pattern "METRICS "
```

詳細は [data-quality.md](data-quality.md) を参照する。

---

## 7. 関連ドキュメント

- 初回セットアップ: [setup.md](setup.md)
- コマンド一覧: [commands.md](commands.md)
- 自動化: [automation.md](automation.md)
- バックアップ・リカバリ: [backup.md](backup.md)
- データ品質監査: [data-quality.md](data-quality.md)
- リアルタイムコマンド: [realtime.md](realtime.md)
