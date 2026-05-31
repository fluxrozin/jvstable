# リアルタイム速報データ取得コマンド設計書

JVRTOpen を使用したリアルタイム速報データ取得コマンド（`realtime`）の設計仕様を定義する。正本は `src/jvstable/cli/realtime.py` である。

---

## 1. 概要

### 1.1 目的

レース当日にオッズ・馬体重・変更情報などの速報データをリアルタイムで取得し、DB に反映する。

### 1.2 JVOpen と JVRTOpen の違い

| 項目        | JVOpen（蓄積系）         | JVRTOpen（リアルタイム系）                   |
| ----------- | ------------------------ | -------------------------------------------- |
| 用途        | 履歴・マスタ・確定データ | 速報データ（オッズ・馬体重等）               |
| 取得単位    | 日付範囲（fromtime〜）   | **レース単位**（YYYYMMDDJJRR）               |
| key 形式    | YYYYMMDDHHMMSS           | YYYYMMDDJJRR（12 桁）または YYYYMMDD（8 桁） |
| コマンド    | `load-data`              | `realtime`                                   |
| option 引数 | 1〜4                     | なし                                         |

### 1.3 制約

- **レース単位での取得が必須**: 開催日一括では取得できない
- **Windows 環境が必要**: JV-Link COM の呼び出しは C# ブリッジ（32bit）経由で行う
- 3 場開催時は最大 36 レース（各場 12 レース × 3 場）を個別に取得する

---

## 2. 取得対象 dataspec

| dataspec | 名称                       | key 形式       | レコード種別       | 反映先                       |
| -------- | -------------------------- | -------------- | ------------------ | ---------------------------- |
| **0B15** | 速報レース情報             | レース単位     | RA, SE, HR         | races, race_entries, payouts |
| **0B31** | 速報オッズ（単複枠）       | レース単位     | O1                 | odds, odds_win_history       |
| **0B32** | 速報オッズ（馬連）         | レース単位     | O2                 | odds                         |
| **0B33** | 速報オッズ（ワイド）       | レース単位     | O3                 | odds                         |
| **0B34** | 速報オッズ（馬単）         | レース単位     | O4                 | odds                         |
| **0B20** | 速報票数（全賭式）         | レース単位     | H1, H6             | races.post_ticket_pools      |
| **0B11** | 速報馬体重                 | レース単位     | WH                 | race_entries.body_weight     |
| **0B14** | 速報開催情報（一括）       | **開催日単位** | WE, AV, JC, TC, CC | races, race_entries          |
| **0B13** | 速報タイム型マイニング予想 | レース単位     | DM                 | dm_mining_predictions        |
| **0B17** | 速報対戦型マイニング予想   | レース単位     | TM                 | tm_mining_predictions        |
| **0B41** | 時系列オッズ（単複枠）     | レース単位     | O1                 | odds_win_history（専用パス） |

### 投入しないレコード

| レコード種別 | 名称             | 理由                           |
| ------------ | ---------------- | ------------------------------ |
| O5           | オッズ（3 連複） | 組み合わせ数が膨大のため対象外 |
| O6           | オッズ（3 連単） | 組み合わせ数が膨大のため対象外 |

---

## 3. コマンド設計

### 3.1 オプション

```powershell
uv run jvstable realtime [オプション]
```

| オプション                 | 説明                                      | 既定値                       |
| -------------------------- | ----------------------------------------- | ---------------------------- |
| `--target-date YYYY-MM-DD` | 取得対象日                                | 当日                         |
| `--race-id ID`             | レース ID（YYYYMMDDJJRR、カンマ区切り可） | —                            |
| `--once`                   | 1 回実行して終了                          | false                        |
| `--poll-end-time HH:MM`    | ポーリングの壁時計終了（JST）             | `16:45`（`--once` 時は無視） |
| `--log-file PATH`          | ログ出力先                                | `logs/real-time.log`         |

### 3.2 実行モード

| モード       | コマンド例                                        | 説明                                                                                                             |
| ------------ | ------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------- |
| ポーリング   | `uv run jvstable realtime`                        | 5 分間隔で自動巡回。**16:45 JST** で終了（待機前チェックあり）。全レース完了または最終レース発走後 60 分でも終了 |
| 1 回実行     | `uv run jvstable realtime --once`                 | 全レースの速報を即時取得して終了                                                                                 |
| オンデマンド | `uv run jvstable realtime --race-id 202602141011` | 指定レースのみ即時取得                                                                                           |

### 3.3 動作フロー

```
┌─────────────────────────────────────────────────────────────┐
│ 1. プロセス起動（毎日 8:00、タスクスケジューラによる1回の起動）  │
│    - races テーブルから当日のレース一覧と発走時刻を取得          │
│    - レースがなければ即終了（非開催日）                         │
│    - 開催情報（0B14）を取得                                    │
└─────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────┐
│ 2. プロセス内ループ（5分間隔で待機）                           │
│    - 各レースの発走時刻を確認し対象を判定:                      │
│      ├── 発走55〜65分前 → 1回目取得（first）+ 異常検知を先行反映│
│      ├── 発走25〜35分前 → 2回目取得（second）+ 馬体重 + 0B41   │
│      │   └── 拡張異常検知（8特徴量）+ pre_race スナップショット │
│      ├── 発走後35〜45分 → 確定値取得（result）                 │
│      └── それ以外 → スキップ                                   │
└─────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────┐
│ 3. 終了判定                                                   │
│    - 壁時計が 16:45 JST 以降 → 待機せず終了（17:00 OnceNext 前に COM 解放） │
│    - 5 分待機で 16:45 を跨ぐ場合 → sleep 前に終了              │
│    - 全レースの確定値取得完了 → プロセス終了                    │
│    - 最終レース発走後60分経過 → 打ち切り終了                    │
│    ※ --once 指定時は即時取得して終了                           │
└─────────────────────────────────────────────────────────────┘
```

---

## 4. データ反映ロジック

### 4.1 レコード種別と反映先

| レコード種別 | dataspec   | 反映先テーブル            | 反映方式          |
| ------------ | ---------- | ------------------------- | ----------------- |
| RA           | 0B15       | races                     | UPSERT            |
| SE           | 0B15       | race_entries              | UPSERT            |
| HR           | 0B15       | payouts                   | UPSERT            |
| O1           | 0B31       | odds, odds_win_history    | UPSERT / INSERT   |
| O2〜O4       | 0B32〜0B34 | odds                      | UPSERT            |
| H1, H6       | 0B20       | races.post_ticket_pools   | UPDATE            |
| WH           | 0B11       | race_entries.body_weight  | UPDATE            |
| WE           | 0B14       | races                     | UPDATE            |
| AV           | 0B14       | race_entries, race_events | UPDATE + イベント |
| JC           | 0B14       | race_entries              | UPDATE            |
| TC           | 0B14       | races.start_time          | UPDATE            |
| CC           | 0B14       | races.distance, track_cd  | UPDATE            |
| DM           | 0B13       | dm_mining_predictions     | UPSERT            |
| TM           | 0B17       | tm_mining_predictions     | UPSERT            |

### 4.2 確定値と速報値の上書き禁止

**オッズ・マイニング（data_kbn）**: 確定値（data_kbn=4,5）を速報値（data_kbn=1,2,3）で上書きしてはならない。realtime コマンドは当日のレースのみを対象とし、過去日付への速報反映は行わない。

**races / race_entries（data_division）**: RA/SE 保存時に `data_division` の monotonic merge（`max(既存, 新規)`）を適用する。確定済み（`3`〜`7`）レースに `2` が再送されても区分と `post_*` 成績を維持する。確定済み行の `exception_cd` / `is_cancelled` は、新規 SE が `exception_cd='0'` でも上書きしない（`loaders/data_division.py` の CASE）。詳細は [../etl/README.md](../etl/README.md) セクション 3.2。

### 4.3 出走取消・競走除外（AV）

0B14 の **AV** レコードで `race_entries.exception_cd` と `is_cancelled` を更新する。実装は `loaders/speed_report.py` の `apply_av_exception()` に集約し、`cli/realtime.py` の `_update_exception()` から呼び出す。

| 項目           | 内容                                                                         |
| -------------- | ---------------------------------------------------------------------------- |
| 更新条件       | `race_id` + `horse_number` + `race_date`（パーティションキー）               |
| `exception_cd` | パース値。空のとき `"1"`（出走取消）をデフォルト                             |
| `is_cancelled` | 常に `TRUE`                                                                  |
| 行の削除       | しない（履歴・オッズ分母のため）                                             |
| イベント       | 更新 1 件以上で `race_events` に `event_type='CANCEL'` を INSERT             |
| 前提           | 対象行が `load-data` または 0B15 SE で既に存在すること。0 件更新時は警告ログ |

ポーリング・`--once`・`--race-id` いずれも、各イテレーション／処理開始時に **開催日キー（YYYYMMDD）で 0B14 を取得**するため、当日の取消は 5 分間隔で追従する。

管理 UI の出馬表は既定で取消行を非表示とする。任意表示は [../admin-ui/README.md](../admin-ui/README.md) §4.2 を参照する。

---

## 5. 開催情報の取得

当日の開催場を自動判定する。

1. **races テーブルから取得（メイン）**: `load-data` で投入済みの `races` から当日の `course_cd` を取得
2. **0B14 の応答から判定（フォールバック）**: races にデータがない場合、全場コード（01〜10）で 0B14 を試行

通常は方法 1 で取得できる。方法 2 は `load-data` 未実行時のフォールバックである。

---

## 6. オッズ異常検知

first フェーズ（発走 55〜65 分前）でも、0B31 由来の `odds_win_history` から算出可能な特徴量（例: `snapshots.t5`）を `race_entries.odds_anomaly` に先行反映する。second フェーズ（発走 25〜35 分前）では 0B41（時系列オッズ）を追加取得し、特徴量を再算出して上書きする。T6（発走 30 分前）が最も遅い時点であり、second フェーズの時点でデータが揃っているため、レース前に算出を完了できる。

### 6.1 特徴量算出（0B41 時系列ベース）

0B41 から取得した中間オッズ履歴を用いて 8 つの特徴量を算出する。

**6 点の定義**:

| 時点 | 定義          | 用途                   |
| ---- | ------------- | ---------------------- |
| T1   | 最古の時点    | ベースライン           |
| T2   | 発走 240 分前 | 当日朝の市場形成       |
| T3   | 発走 120 分前 | 情報流入の初期段階     |
| T4   | 発走 90 分前  | 中間トレンドの方向確認 |
| T5   | 発走 60 分前  | 主要変動期             |
| T6   | 発走 30 分前  | 最終スナップショット   |

**算出する特徴量**:

| 特徴量                | 説明                                                                                           |
| --------------------- | ---------------------------------------------------------------------------------------------- |
| `type`                | 異常種別（`change_rate_60_30` から導出。`drop`: -50% 以下, `surge`: +100% 以上, `null`: 正常） |
| `change_rate_60_30`   | T5→T6 変化率                                                                                   |
| `overall_trend`       | 全体トレンドの傾き                                                                             |
| `day_change`          | T1→T2 変化率                                                                                   |
| `acceleration`        | 加速度（急落/漸減の判別）                                                                      |
| `max_segment_change`  | 最大変動区間                                                                                   |
| `timing_ratio`        | 後半集中度                                                                                     |
| `direction_reversals` | 方向転換回数                                                                                   |
| `popularity_shift`    | 人気順位変動幅                                                                                 |
| `data_points`         | 算出に使用したデータポイント数                                                                 |

### 6.2 フォールバック（0B41 取得失敗時）

0B41 が取得できなかった場合は、0B31（first/second フェーズで取得済み）由来の `odds_win_history` から発走 60 分前と 30 分前の 2 点を比較し、簡易的な異常判定を行う。

| パターン | 条件例            | 意味         |
| -------- | ----------------- | ------------ |
| 急落     | 変動率 -50% 以上  | 急に人気集中 |
| 急騰     | 変動率 +100% 以上 | 人気離散     |

この場合、保存される JSONB には `type` のみが設定され、8 特徴量は含まれない。

### 6.3 検知結果の保存

`race_entries.odds_anomaly` カラム（JSONB）に保存する。特徴量に加え、算出に使用した t1〜t6 の単勝オッズ値を `snapshots` キーに格納する。

```json
{
  "type": "drop",
  "change_rate_60_30": -0.52,
  "overall_trend": -0.003,
  "day_change": 0.15,
  "acceleration": -0.08,
  "max_segment_change": -0.35,
  "timing_ratio": 2.4,
  "direction_reversals": 0,
  "popularity_shift": -3,
  "data_points": 156,
  "snapshots": {
    "t1": 12.5,
    "t2": 10.8,
    "t3": 7.3,
    "t4": 5.9,
    "t5": 4.2,
    "t6": 2.0
  },
  "snapshot_minutes_before": {
    "t1": 312,
    "t2": 238,
    "t3": 118,
    "t4": 88,
    "t5": 59,
    "t6": 31
  }
}
```

**snapshots の仕様**:

- 各値は該当時点における単勝オッズ（倍率）である
- 特徴量算出の過程で既に参照済みの値を保存するため、追加の DB アクセスは不要である
- フォールバック時（0B41 取得失敗、§6.2）は `snapshots` キーを含まない（`type` のみの簡易 JSON となる）
- ML 特徴量として生値を直接利用可能であり、`odds_win_history` からの逆引きが不要となる

**snapshot_minutes_before の仕様**:

- 各値は該当スナップショットの実際のオッズ記録時刻が発走何分前だったかを整数で格納する
- T2〜T6 の定義上の目標時刻（240/120/90/60/30 分前）と実際にマッチしたデータ点の時刻は異なり得るため、実測値を記録する
- T1 は「最古の時点」であり固定の目標時刻がないため、この値によって T1 の実際の位置を把握できる
- `snapshots` と同じキー（t1〜t6）を持ち、`snapshots` に含まれないキーは `snapshot_minutes_before` にも含まれない
- フォールバック時（§6.2）は `snapshots` と同様に含まれない

---

## 7. 夜間一括取得（realtime-once タスク）

日中のポーリングモードはタイミングウィンドウ（各 10 分幅）の制約があるため取得漏れが発生し得る。また、以下のデータは蓄積系の `load-data` では取得できない。

| データ               | 保存先                               | 備考                 |
| -------------------- | ------------------------------------ | -------------------- |
| 時系列オッズ履歴     | `odds_win_history`（150+ 件/レース） | 0B41 由来            |
| オッズ異常検知特徴量 | `race_entries.odds_anomaly`          | 時系列から算出       |
| 変更イベントログ     | `race_events`                        | リアルタイム専用     |
| スナップショット     | `race_entry_snapshots`               | リアルタイム専用     |
| 変更前の値           | `_before` カラム各種                 | 0B14（JC/WE 等）由来 |

そのため、推奨運用では 1:00 に前日向け、3:00 / 19:30 に当日向け `realtime --once`、17:00 / 20:00 / 23:20 に翌日向け `realtime --once`（`--target-date`）を実行し、20:30 の `load-data`（Night）の前後でこれらを回収する。once モードでは `fetch_all=True` で全 dataspec + 0B41 を取得し、§6 のオッズ異常検知（拡張検知 → フォールバック）も実行する。ポーリングモードで取得漏れしたレースの異常検知もここで補完される。時刻一覧は [scenarios.md §2.3](scenarios.md#23-実行タイミングの目安) を参照する。

> **過去レースの時系列オッズ**: `realtime --once` は `--target-date` を省略すると当日分を取得する。過去レースの 0B41 を日付範囲指定で一括取得する場合は [`load-timeseries-odds`](commands.md#15-load-timeseries-odds) コマンドを使用する。データフロー（0B41 → パース → `odds_win_history` UPSERT）は同一である。

```powershell
# タスクスケジューラ JVStable-RealtimeOncePrevDay（推奨: 1:00・前日の race_date）
# install.ps1 が登録。ログは実行月で logs/realtime-once-month{MM}.log
$m = (Get-Date).Month.ToString('00')
$dPrev = (Get-Date).Date.AddDays(-1).ToString('yyyy-MM-dd')
uv run jvstable realtime --once --target-date $dPrev --log-file "logs/realtime-once-month$m.log"

# タスクスケジューラ JVStable-RealtimeOnceNextDay（推奨: 17:00 / 20:00 / 23:20・翌日）
$dNext = (Get-Date).Date.AddDays(1).ToString('yyyy-MM-dd')
uv run jvstable realtime --once --target-date $dNext --log-file "logs/realtime-once-month$m.log"

# タスクスケジューラ JVStable-RealtimeOnce（推奨: 3:00 / 19:30・当日）
uv run jvstable realtime --once --log-file "logs/realtime-once-month$m.log"
```

---

## 8. エラーハンドリング

### 8.1 JVRTOpen の戻り値

| return_code | 意味                    | 対処                     |
| ----------- | ----------------------- | ------------------------ |
| >= 0        | 成功                    | 正常処理                 |
| -1          | 該当データなし          | スキップ                 |
| -111        | dataspec パラメータ不正 | ログ出力して終了         |
| -114        | key パラメータ不正      | ログ出力してスキップ     |
| -201        | JVInit 未実行           | JVInit を実行して再試行  |
| -202        | 前回の JVClose 未実行   | JVClose を実行して再試行 |
| -301〜-303  | 認証エラー              | ログ出力して終了         |
| -401〜-431  | サーバーエラー          | リトライまたは終了       |
| -504        | サーバーメンテナンス中  | 待機して再試行           |

### 8.2 Fail-Soft 設計

- 1 レースの取得失敗で全体を停止しない
- 失敗レースをログに記録し、次レースに進む
- 連続失敗が閾値を超えた場合のみ終了

### 8.3 リトライ設計

| エラー種別         | リトライ回数 | 待機時間 | 失敗時の挙動           |
| ------------------ | ------------ | -------- | ---------------------- |
| JV-Link 接続エラー | 3 回         | 10 秒    | スキップして次レースへ |
| DB 接続エラー      | 3 回         | 10 秒    | プロセス終了           |
| 1 レース取得失敗   | —            | —        | ログ記録して次レースへ |

---

## 9. 既存パーサ・ローダーの活用

速報系レコードのパーサ・ローダーは既に実装済みである。

| モジュール                | 対象レコード                                      |
| ------------------------- | ------------------------------------------------- |
| `parsers/races.py`        | RA, SE                                            |
| `loaders/races.py`        | races, race_entries                               |
| `parsers/odds.py`         | O1〜O4, H1, HR                                    |
| `loaders/odds.py`         | odds, odds_win_history, payouts                   |
| `parsers/speed_report.py` | WH, WE, AV, JC, TC, CC                            |
| `loaders/speed_report.py` | race_entries, races（AV は `apply_av_exception`） |
| `parsers/mining.py`       | DM, TM                                            |
| `loaders/mining.py`       | dm_mining_predictions, tm_mining_predictions      |

---

## 10. 関連ドキュメント

- コマンド一覧: [commands.md](commands.md)
- 時系列オッズ一括取得（過去分バックフィル）: [commands.md - load-timeseries-odds](commands.md#15-load-timeseries-odds)
- 自動化: [automation.md](automation.md)
- 運用シナリオ: [scenarios.md](scenarios.md)
- オッズテーブル設計: [../database/tables-odds.md](../database/tables-odds.md)
- データソース仕様: [../overview/data-sources.md](../overview/data-sources.md)
- C# ブリッジ: [../etl/jvlink-bridge.md](../etl/jvlink-bridge.md)
- 管理 UI 出馬表: [../admin-ui/README.md](../admin-ui/README.md)
- レコード処理（AV）: [../etl/records.md](../etl/records.md) §13
