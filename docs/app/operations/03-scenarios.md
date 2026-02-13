# 運用シナリオ

JVStable の代表的な運用シナリオと実行手順を説明する。

---

## 1. 初回構築

レース・出走馬・マスタ・オッズを全期間で揃える場合の手順。

### 1.1 推奨する実行順序

1. **マスタを最初に実行**（騎手名・調教師名の冗長化に必要）
2. **繁殖馬マスタを取得**（血統データの完全性に必要）
3. **レース → 出走別着度数 → オッズ → マイニング** の順（`--setup` 時の一連実行）
4. **インデックスを作成**（データ投入後に実行すると高速）

### 1.2 実行コマンド

```bash
# 1. マスタを1回だけ取得（DIFF → DIFN）
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 1986-01-01 --phase masters --setup

# 2. 繁殖馬マスタを取得（BLDN/HN → breeding_horses）
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 2099-12-31 --phase pedigree --setup

# 3. レース・出走別着度数・オッズ・マイニングを一連で取得
#    mining フェーズ完了後、apply-views → refresh-statistics が自動実行される
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 2025-12-31 --setup

# 4. インデックスを作成（データ投入後に実行すると高速）
uv run python -m jvstable.cli apply-indexes

# 5. 派生カラムを更新（interval_days, post_speed_figure 等）
uv run python -m jvstable.cli refresh-derived
```

### 1.3 注意事項

- **10 年を超える期間は分割実行を推奨**（例: 10 年ずつ）
- `--setup` で option=4（セットアップ）を使用し、保持期間制限を避ける
- マスタ・繁殖馬マスタは 1 回実行すればよい
- **apply-views と refresh-statistics は mining フェーズ完了時に自動実行される**ため、手動実行は不要である
- **refresh-derived は自動実行されない**ため、初回構築後に手動で実行する

### 1.4 所要時間の目安

| 期間 | 所要時間（目安） |
|------|-----------------|
| 1 年分 | 数時間 |
| 5 年分 | 1〜2 日 |
| 全期間（約 40 年） | 1〜2 週間 |

JV-Link の取得速度は API 側の制限を受ける。

### 1.5 血統（4・5 代）を埋める場合

`pedigree_closure` の 4・5 代は horses（UM）だけでは曾祖父母が DB に無いため 0 件になる。1.2 で繁殖馬マスタ（HN）を取得済みなので、続けて `refresh-pedigree 5` を実行すると 4・5 代が埋まる。

```bash
# 閉包を 5 代まで再構築（breeding_horses があれば 4・5 代が追加される）
uv run python -m jvstable.cli refresh-pedigree 5
```

**注意**: `refresh-pedigree 5` は全馬の 5 代血統を再構築するため、**十数時間かかる**。初回構築後に 1 回実行すればよい。

---

## 2. 日次更新

毎日決まった時刻に `load-data` を実行し、その日の開催分や増分を取り込む運用。**手動実行**でも**スケジューラ等で自動実行**でも、同じコマンドでよい。

**同じ範囲を何度実行してもよいか**: UPSERT のため**冪等**であり、同じ日付範囲を複数回実行しても問題ない。

### 2.1 通常更新

`--start-date` と `--end-date` で指定した範囲をそのまま JV-Link に渡し、その範囲のデータを取得する。同じ範囲を何度実行しても、指定範囲全体を再取得する（冪等）。

**日次更新ではマスタ・血統の増分も更新対象とする**。`--phase` を省略した場合、**--setup でないとき**は **masters → pedigree → races → stats → odds → mining** の順で一連実行され、マスタの差分（DIFF→DIFN）・血統（BLDN/HN）・レース・出走別着度数（CK）・オッズ・マイニングが取り込まれる。**--setup のとき**（初回構築の3本目）はマスタ・血統は含めず **races → stats → odds → mining** のみ実行される（マスタ・血統は別コマンドで1回だけ取得する）。

mining フェーズ完了後、**apply-views**（ビュー定義の作成/更新）→ **refresh-statistics**（統計 MV のデータ最新化）が自動実行される。

**注意**: マスタ（horses, jockeys, trainers 等）は更新されるが、既に投入済みの race_entries の冗長化フィールド（jockey_name, trainer_name）は更新されない。これは DB 設計の仕様であり、race_entries は INSERT 時点のスナップショットを保持する。

```bash
uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-12-31
```

### 2.2 レース当日の更新

レース当日のデータ取得は **2つのコマンドを使い分ける**。

#### load-data（蓄積系 / JVOpen）

当日朝に `load-data` を実行し、出馬表・枠順確定などの蓄積系データを取り込む。レース終了後にも実行して確定成績・払戻を取り込む。

**option について**: ここで述べる取得は **option=1（通常データ）** による増分取得である。`--setup` を付けない限り option=1 が使われる。詳細は [03-data-sources.md](../spec/03-data-sources.md) の「JV-Link の option 引数」を参照。

```bash
# 日付省略で前後3日分を取得（スケジューラ運用向き）
uv run python -m jvstable.cli load-data
```

#### realtime（速報系 / JVRTOpen）

レース当日のオッズ・馬体重・騎手変更・天候変更などの速報データは `realtime` コマンドで取得する。10分間隔のポーリングで発走前のレースを自動的に巡回し、DB を更新する。

```bash
# ポーリングモード（10分間隔で自動巡回）
uv run python -m jvstable.cli realtime

# 1回だけ実行
uv run python -m jvstable.cli realtime --once
```

**実行タイミングの目安**:

| 時刻 | コマンド | 目的 |
|------|---------|------|
| 8:00 | `realtime` | リアルタイム速報取得を開始（発走60分前・30分前の2点） |
| 9:00 | `load-data` (morning) | 蓄積系データ取得（DM/TM・出走表等） |
| 20:25 | `load-data` (night) | 確定成績・払戻・マスタ更新 |

- **出走表・枠順・マイニング予測・調教**: 当日朝 9:00 に `load-data` で取得（morning タスク）
- **オッズ・馬体重・変更情報**: `realtime` で自動取得（発走60分前・30分前の2点）
- **確定成績・払戻**: レース終了後 20:25 に `load-data` で取得（night タスク）

morning（load-data）と realtime の同時実行時は UPSERT の `COALESCE` 保護により、realtime で取得済みのリアルタイムデータ（オッズ、馬体重、騎手変更等）を上書きしない。

いずれも UPSERT のため、同じ日で複数回実行しても冪等である。

### 2.3 リアルタイム速報データ取得（JVRTOpen）

レース当日にオッズや馬体重などの速報データをリアルタイムで取得するには、`JVOpen`（蓄積系）ではなく **`JVRTOpen`（リアルタイム系）** を使用する。

#### JVOpen と JVRTOpen の違い

| 項目 | JVOpen（蓄積系） | JVRTOpen（リアルタイム系） |
|------|------------------|---------------------------|
| 用途 | 履歴・マスタ・確定データ | 速報データ（オッズ・馬体重等） |
| 取得単位 | 日付範囲 | レース単位 |
| コマンド | `load-data` | `realtime` |

#### 取得できるデータ

- オッズ（単勝・複勝・枠連・馬連・ワイド・馬単・三連複・三連単）
- 馬体重
- 騎手変更・出走取消・競走除外
- 天候・馬場状態変更
- 発走時刻変更
- 払戻確定

#### 制約

- **レース単位での取得が必要**: 開催日一括では取得できない
- 3場開催時は最大36レース（各場12レース × 3場）を個別に取得する必要がある

#### 推奨設計

- **常駐プロセス + 10分間隔ポーリング**
- 発走前レースのみを対象にループ取得
- 36レース × 数秒 = 1〜2分で1サイクル完了、残り時間は待機

```
10分ごとに全発走前レースを順次取得
├── JVRTOpen(dataspec, race_id) でレースごとに取得
├── パース → DB保存（UPSERT）
└── 発走済みレースはスキップ
```

#### 実装状況

`realtime` コマンドとして実装済みである。`load-data`（JVOpen）とは責務・API・運用が異なるため、別コマンドとしている。詳細な設計は [../spec/10-realtime-command.md](../spec/10-realtime-command.md) を参照。

### 2.4 自動化（Windowsサービス + タスクスケジューラ）

| タスク名 | コマンド | 実行時刻 | 説明 |
|----------|---------|----------|------|
| JVStable-Realtime | `realtime` | 毎日 8:00 | リアルタイム速報取得（開催日のみ動作） |
| JVStable-Morning | `load-data` | 毎日 9:00 | 蓄積系データ取得（DM/TM・出走表等） |
| JVStable-Night | `load-data` | 毎日 20:25 | 確定成績・払戻・マスタ更新 |

日次更新・複数時刻実行・ダッシュボード常駐・PC 再起動後の自動復帰までを含む **起動方式と自動化** の手順は [07-startup-automation.md](07-startup-automation.md) にまとめている。

- **Windowsサービス（NSSM）**: admin-ui等の常駐アプリ向け。OS起動時に自動開始し、異常終了時は自動再起動する。
- **タスクスケジューラ**: realtime・night等のスケジュールジョブ向け。毎日指定時刻に起動する。
- `realtime` はプロセス内で開催日判定してスキップする設計であり、毎日起動しても問題ない。
- 日次 1 回・リアルタイム取得・管理UI常駐・PC再起動後の自動復帰の具体例は同文書を参照すること。

---

## 3. 障害時の対応

### 3.1 処理が途中で停止した場合

同じコマンドを再実行する。UPSERT により冪等に処理される。

```bash
# 途中で停止した場合、同じコマンドを再実行
uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-12-31
```

### 3.2 データ不整合が疑われる場合

1. **check-integrity で整合性を確認**

   ```bash
   uv run python -m jvstable.cli check-integrity
   ```

2. **check-stubs で残留ゴーストを確認**

   ```bash
   uv run python -m jvstable.cli check-stubs
   ```

3. **該当期間で再取得**

   ```bash
   uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-01-31
   ```

### 3.3 順延レースの管理

天候や災害により開催が順延された場合、race_id に開催日（YYYYMMDD）が埋め込まれているため、中止レースと順延先レースは**別の race_id**として管理される。

- **中止レコード**: 元日程の race_id（例: `202003290603`）に `status='CANCELLED'`、`postponed_to_date` で順延先日付を記録
- **実施レコード**: 順延先の race_id（例: `202003310603`）に `status='COMPLETED'`、`original_date` で元日程を記録
- **status の優先度**: UPSERT 時に CANCELLED > COMPLETED > SCHEDULED の優先度で更新し、確定状態が下位に戻ることを防ぐ
- **順延リンク**: `link_postponed_races()` がロード時に自動実行される。事後の一括リンクは `link-postponed` コマンドで実行可能

これらの処理は初回構築（`--setup`）・日次更新のいずれでも自動的に機能するため、ユーザーが手動で対応する必要はない。整合性の確認には `check-integrity` コマンドを使用する。

### 3.4 スキーマ・制約違反の場合

init-db で完全初期化のうえ、load-data で再投入する。

```bash
uv run python -m jvstable.cli init-db
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 2025-12-31 --setup
```

詳細は [TROUBLESHOOTING.md](../../../TROUBLESHOOTING.md) を参照する。

---

## 4. code_masters の更新

`schemas/seeds/code_masters.sql` を更新した後、既存 DB にだけ反映する。

```bash
uv run python -m jvstable.cli seed-code-masters
```

**注意**: init-db は完全初期化のため、code_masters だけ更新したい場合は seed-code-masters を使用する。

---

## 5. データ品質モニタリング

### 5.1 残留ゴースト検知

7 日以上 `is_stub=TRUE` のままのレコードを検知する。

```bash
uv run python -m jvstable.cli check-stubs
```

定期的に実行し、ゴースト滞留を監視する。

### 5.2 メトリクス確認

load-data 実行後のログから METRICS 行を抽出する。

```bash
grep "METRICS " logs/jvstable.log
```

---

## 6. 関連ドキュメント

- 初回セットアップ: [01-setup.md](01-setup.md)
- コマンド一覧: [02-commands.md](02-commands.md)
- 起動方式・自動化: [07-startup-automation.md](07-startup-automation.md)
- マイグレーション: [04-migration.md](04-migration.md)
- バックアップ・リカバリ: [05-backup-recovery.md](05-backup-recovery.md)
