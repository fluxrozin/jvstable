# 運用シナリオ

JVStable の代表的な運用シナリオと実行手順を説明する。

---

## 1. 初回構築

レース・出走馬・マスタ・オッズを全期間で揃える場合の手順。

### 1.1 推奨する実行順序

1. **マスタを最初に実行**（騎手名・調教師名の冗長化に必要）
2. **繁殖馬マスタを取得**（血統データの完全性に必要）
3. **レース → オッズ → マイニング** の順
4. **インデックスを作成**（データ投入後に実行すると高速）

### 1.2 実行コマンド

```bash
# 1. マスタを1回だけ取得（DIFF → DIFN）
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 1986-01-01 --phase masters --setup

# 2. 繁殖馬マスタを取得（BLDN/HN → breeding_horses）
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 2099-12-31 --phase pedigree --setup

# 3. レース・オッズ・マイニングを一連で取得
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 2025-12-31 --setup

# 4. インデックスを作成（データ投入後に実行すると高速）
uv run python -m jvstable.cli apply-indexes
```

### 1.3 注意事項

- **5 年を超える期間は分割実行を推奨**（例: 5 年ずつ）
- `--setup` で option=4（セットアップ）を使用し、保持期間制限を避ける
- マスタ・繁殖馬マスタは 1 回実行すればよい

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

**日次更新ではマスタ・血統の増分も更新対象とする**。`--phase` を省略した場合、**--setup でないとき**は **masters → pedigree → races → odds → mining** の順で一連実行され、マスタの差分（DIFF→DIFN）・血統（BLDN/HN）・レース・オッズ・マイニングが取り込まれる。**--setup のとき**（初回構築の3本目）はマスタ・血統は含めず **races → odds → mining** のみ実行される（マスタ・血統は別コマンドで1回だけ取得する）。

**注意**: マスタ（horses, jockeys, trainers 等）は更新されるが、既に投入済みの race_entries の冗長化フィールド（jockey_name, trainer_name）は更新されない。これは DB 設計の仕様であり、race_entries は INSERT 時点のスナップショットを保持する。

```bash
uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-12-31
```

### 2.2 レース当日の更新

レース当日も同じ `load-data` で取得できる。開始日・終了日にその日を指定する。

**option について**: ここで述べる「レース当日の更新」は **option=1（通常データ）** による取得である。`--setup` を付けない限り option=1 が使われ、指定期間の増分が取得される。option=1 を定間隔で実行する運用でレース当日のオッズ・変更情報も取り込める。詳細は [03-data-sources.md](../spec/03-data-sources.md) の「JV-Link の option 引数」を参照。

```bash
# 例: 2025年2月4日分のみ取得
uv run python -m jvstable.cli load-data --start-date 2025-02-04 --end-date 2025-02-04
```

**実行タイミングの目安**:

- **出走表**: 当日朝（発走前に実行すると出馬表が揃う）
- **オッズ**: レース前に随時実行すると最新オッズが取り込まれる
- **結果・馬体重など**: レース終了後に実行すると事後情報が更新される

いずれも UPSERT のため、同じ日で複数回実行しても冪等である。

### 2.3 リアルタイム速報データ取得（JVRTOpen）

レース当日にオッズや馬体重などの速報データをリアルタイムで取得するには、`JVOpen`（蓄積系）ではなく **`JVRTOpen`（リアルタイム系）** を使用する。

#### JVOpen と JVRTOpen の違い

| 項目 | JVOpen（蓄積系） | JVRTOpen（リアルタイム系） |
|------|------------------|---------------------------|
| 用途 | 履歴・マスタ・確定データ | 速報データ（オッズ・馬体重等） |
| 取得単位 | 日付範囲 | レース単位 |
| コマンド | `load-data` | `realtime`（未実装） |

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

- **常駐プロセス + 5分間隔ポーリング**
- 発走前レースのみを対象にループ取得
- 36レース × 数秒 = 1〜2分で1サイクル完了、残り時間は待機

```
5分ごとに全発走前レースを順次取得
├── JVRTOpen(dataspec, race_id) でレースごとに取得
├── パース → DB保存（UPSERT）
└── 発走済みレースはスキップ
```

#### 実装状況

**未実装**: `realtime` コマンドとして別途実装予定。`load-data`（JVOpen）とは責務・API・運用が異なるため、別コマンドとする。詳細な設計は [../spec/10-realtime-command.md](../spec/10-realtime-command.md) を参照。

### 2.4 自動化（常駐方式 PM2 + schedule）

| コマンド | 実行頻度 | スケジュール |
|----------|----------|--------------|
| `load-data` | 日次1回 | 毎日実行でOK（非開催日は短時間で終わる） |
| `realtime` | 5分ごと | **開催日のみ実行**（土日・祝日開催） |

日次更新・複数時刻実行・ダッシュボード常駐・PC 再起動後の自動復帰までを含む **起動方式と自動化** の手順は [07-startup-automation.md](07-startup-automation.md) にまとめている。

- **常駐方式（PM2 + schedule）**: 必要なものは Node.js。落ちても即座に待機状態に復帰し、PM2 のログ管理・監視が使える。**pm2 save** と **pm2-windows-startup** で PC 再起動後も自動復帰する。
- `realtime` は開催日のみ起動するか、プロセス内で開催日判定してスキップする設計を推奨する。
- 日次 1 回・複数時刻・発走前オッズの定間隔実行・失敗時リトライ・Streamlit 常駐の具体例は同文書を参照すること。

---

## 3. 障害時の対応

### 3.1 処理が途中で停止した場合

同じコマンドを再実行する。UPSERT により冪等に処理される。

```bash
# 途中で停止した場合、同じコマンドを再実行
uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-12-31
```

### 3.2 データ不整合が疑われる場合

1. **check-stubs で残留ゴーストを確認**

   ```bash
   uv run python -m jvstable.cli check-stubs
   ```

2. **該当期間で再取得**

   ```bash
   uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-01-31
   ```

### 3.3 スキーマ・制約違反の場合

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
