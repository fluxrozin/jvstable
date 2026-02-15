# リアルタイム速報データ取得コマンド設計書

JVRTOpen を使用したリアルタイム速報データ取得コマンド（`realtime`）の設計仕様を定義する。

---

## 1. 概要

### 1.1 目的

レース当日にオッズ・馬体重・変更情報などの速報データをリアルタイムで取得し、DB に反映する。

### 1.2 JVOpen と JVRTOpen の違い

| 項目 | JVOpen（蓄積系） | JVRTOpen（リアルタイム系） |
|------|------------------|---------------------------|
| 用途 | 履歴・マスタ・確定データ | 速報データ（オッズ・馬体重等） |
| 取得単位 | 日付範囲（fromtime〜） | **レース単位**（YYYYMMDDJJRR） |
| key 形式 | YYYYMMDDHHMMSS | YYYYMMDDJJRR（12桁）または YYYYMMDD（8桁） |
| 既存コマンド | `load-data` | `realtime`（本設計で新規追加） |
| option 引数 | 1〜4 | なし |

### 1.3 制約

- **レース単位での取得が必須**: 開催日一括では取得できない
- **Windows 環境が必要**: JV-Link COM の呼び出しは C# ブリッジ（32bit）経由で行う
- 3 場開催時は最大 36 レース（各場 12 レース × 3 場）を個別に取得する必要がある

---

## 2. 取得対象 dataspec

本コマンドで取得する dataspec を以下に定義する。

### 2.1 取得対象一覧

| dataspec | 名称 | key 形式 | レコード種別 | 反映先 |
|----------|------|----------|-------------|--------|
| **0B15** | 速報レース情報（出走馬名表〜） | レース単位 | RA, SE, HR | races, race_entries, payouts |
| **0B31** | 速報オッズ（単複枠） | レース単位 | O1 | odds, odds_win_history |
| **0B32** | 速報オッズ（馬連） | レース単位 | O2 | odds |
| **0B33** | 速報オッズ（ワイド） | レース単位 | O3 | odds |
| **0B34** | 速報オッズ（馬単） | レース単位 | O4 | odds |
| **0B20** | 速報票数（全賭式） | レース単位 | H1, H6 | races.post_ticket_pools |
| **0B11** | 速報馬体重 | レース単位 | WH | race_entries.body_weight |
| **0B14** | 速報開催情報（一括） | **開催日単位** | WE, AV, JC, TC, CC | races, race_entries |
| **0B13** | 速報タイム型マイニング予想 | レース単位 | DM | dm_mining_predictions |
| **0B17** | 速報対戦型マイニング予想 | レース単位 | TM | tm_mining_predictions |
| **0B41** | 時系列オッズ（単複枠） | レース単位 | O1 | odds_win_history（専用パス） |


### 2.2 key 形式

| 形式 | 長さ | 例 | 用途 |
|------|------|-----|------|
| レース単位 | 12桁（YYYYMMDDJJRR） | `202602010501` | 0B30, 0B11, 0B12, 0B15 等 |
| 開催日単位 | 8桁（YYYYMMDD） | `20260201` | 0B14 のみ |

**JJ（場コード）**:

| コード | 競馬場 |
|--------|--------|
| 01 | 札幌 |
| 02 | 函館 |
| 03 | 福島 |
| 04 | 新潟 |
| 05 | 東京 |
| 06 | 中山 |
| 07 | 中京 |
| 08 | 京都 |
| 09 | 阪神 |
| 10 | 小倉 |

**RR（レース番号）**: 01〜12

---

## 3. コマンド設計

### 3.1 コマンド名

```bash
uv run python -m jvstable.cli realtime [オプション]
```

### 3.2 オプション

| オプション | 必須 | 説明 | 既定値 |
|------------|------|------|--------|
| `--target-date` | × | 取得対象日（YYYY-MM-DD）。省略時は当日 | 当日 |
| `--race-id` | × | DB の race_id（YYYYMMDDJJRR形式、カンマ区切りで複数指定可）。オンデマンド用 | - |
| `--once` | × | 1回実行して終了（ポーリングしない） | false |
| `--log-file PATH` | × | ログ出力先ファイル | `logs/real-time.log` |

**`--race-id` オプション**: DB の `race_id`（YYYYMMDDJJRR 形式）を直接指定して、特定レースの速報データを取得する。オンデマンド取得用であり、レース後の確定値を手動で再取得する際にも使用できる。カンマ区切りで複数指定可能。

#### dataspec の取得単位

| dataspec | 取得単位 | 取得タイミング |
|----------|---------|---------------|
| 0B14 | 開催日単位 | ポーリングごとに更新（天候・馬場変更検知） |
| 0B15, 0B31〜0B34, 0B20, 0B13, 0B17 | レース単位 | 発走60分前・30分前の2点（±5分） |
| 0B11 | レース単位 | 発走30分前（±5分）+ 確定値取得時 |
| 0B15, 0B31, 0B20, 0B11 | レース単位 | 発走後40分（±5分）— 確定値取得 |

### 3.3 実行例

```bash
# 当日の全開催場・全レースをポーリング（発走前2回＋確定値1回）
uv run python -m jvstable.cli realtime

# 当日の全レースに対して即時取得して終了（レース終了後の一括取得に便利）
uv run python -m jvstable.cli realtime --once

# 特定レースの速報データを取得（DB の race_id を指定）
uv run python -m jvstable.cli realtime --race-id 202602141011

# 複数レースを指定（カンマ区切り）
uv run python -m jvstable.cli realtime --race-id 202602141011,202602141012

# 過去日を指定して取得（当日のデータのみ JVRTOpen が返すため、通常は当日のみ有効）
uv run python -m jvstable.cli realtime --target-date 2026-02-14 --once
```

### 3.4 動作フロー

**プロセス内ループ**で5分間隔のポーリングを実行し、発走時刻に応じて対象レースを判定・取得する。タスクスケジューラは1日1回の起動のみを担当する。

```
┌─────────────────────────────────────────────────────────────┐
│ 1. プロセス起動（毎日 8:00、タスクスケジューラによる1日1回の起動）│
│    - races テーブルから当日のレース一覧と発走時刻を取得       │
│    - レースがなければ即終了（非開催日）                       │
│    - 開催情報（0B14）を取得                                   │
│    - プロセス内ループを開始                                   │
└─────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────┐
│ 2. プロセス内ループ（5分間隔で待機）                        │
│    - 各レースの発走時刻を確認し、対象を判定:                  │
│      ├── 発走55〜65分前 → 1回目取得（異常検知の基準値）       │
│      ├── 発走25〜35分前 → 2回目取得（予測用 + 馬体重）        │
│      ├── 発走後35〜45分 → 確定値取得（着順・タイム・払戻等）  │
│      └── それ以外 → スキップ                                  │
│    - 1回目（first）: 全 dataspec を取得                       │
│    - 2回目（second）: 全 dataspec + 馬体重                    │
│      └── 異常検知実行 + pre_race スナップショット保存         │
│    - 確定値（result）: 0B15 + 0B31 + 0B20 + 馬体重           │
│      └── 成績確定時は post_race スナップショット保存          │
│    - 0B14: 開催情報を再取得（天候・馬場変更検知）             │
└─────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────┐
│ 3. 終了判定                                                  │
│    - 全レースの確定値取得完了 → プロセス終了                  │
│    - 最終レース発走後60分経過 → 打ち切り終了                  │
│    ※ --once 指定時は即時取得して終了                          │
└─────────────────────────────────────────────────────────────┘
```

---

## 4. データ反映ロジック

### 4.1 レコード種別と反映先

| レコード種別 | 名称 | dataspec | 反映先テーブル | 反映方式 |
|-------------|------|----------|---------------|---------|
| RA | レース詳細 | 0B15 | races | UPSERT |
| SE | 馬毎レース情報 | 0B15 | race_entries | UPSERT |
| HR | 払戻 | 0B15 | payouts | UPSERT |
| O1 | オッズ（単複枠） | 0B31 | odds, odds_win_history | UPSERT / INSERT |
| O2 | オッズ（馬連） | 0B32 | odds | UPSERT |
| O3 | オッズ（ワイド） | 0B33 | odds | UPSERT |
| O4 | オッズ（馬単） | 0B34 | odds | UPSERT |
| H1 | 票数1 | 0B20 | races.post_ticket_pools | UPDATE |
| H6 | 票数6（3連単） | 0B20 | races.post_ticket_pools | UPDATE |
| WH | 馬体重 | 0B11 | race_entries.body_weight | UPDATE |
| WE | 天候馬場状態 | 0B14 | races | UPDATE |
| AV | 出走取消・競走除外 | 0B14 | race_entries | UPDATE |
| JC | 騎手変更 | 0B14 | race_entries | UPDATE |
| TC | 発走時刻変更 | 0B14 | races.start_time | UPDATE |
| CC | コース変更 | 0B14 | races.distance, track_cd | UPDATE |
| DM | タイム型マイニング予想 | 0B13 | dm_mining_predictions | UPSERT |
| TM | 対戦型マイニング予想 | 0B17 | tm_mining_predictions | UPSERT |

### 4.2 投入しないレコード

| レコード種別 | 名称 | 理由 |
|-------------|------|------|
| O5 | オッズ（3連複） | 組み合わせ数が膨大（数百万行/年）のため対象外 |
| O6 | オッズ（3連単） | 組み合わせ数が膨大（数億行/年）のため対象外 |

### 4.3 既存パーサ・ローダーの活用

速報系レコードのパーサ・ローダーは既に実装済みである。

| モジュール | 対象レコード | 備考 |
|-----------|-------------|------|
| `parsers/races.py` | RA, SE | レース・出走馬パース |
| `loaders/races.py` | races, race_entries | レース・出走馬反映 |
| `parsers/odds.py` | O1〜O4, H1, HR | オッズ・票数・払戻パース |
| `loaders/odds.py` | odds, odds_win_history, payouts, races.post_ticket_pools | オッズ系反映 |
| `parsers/speed_report.py` | WH, WE, AV, JC, TC, CC | 速報系パース |
| `loaders/speed_report.py` | race_entries, races | 速報系反映 |
| `parsers/mining.py` | DM, TM | マイニング予想パース |
| `loaders/mining.py` | dm_mining_predictions, tm_mining_predictions | マイニング予想反映 |

### 4.4 確定値と速報値の上書き禁止

確定値（data_kbn=4,5）を速報値（data_kbn=1,2,3）で上書きしてはならない。運用上、realtime コマンドは**当日のレースのみ**を対象とし、過去日付への速報反映は行わない。詳細は `docs/database/12-tables-odds.md` の「確定値と速報値の区別」を参照。

---

## 5. 開催情報の取得

### 5.1 開催場の自動判定

当日の開催場を自動判定するため、以下の優先順位で取得する。

1. **races テーブルから取得（メイン）**: `load-data` で投入済みの `races` テーブルから当日の `course_cd` を取得。DBクエリのみで高速に動作する
2. **0B14 の応答から判定（フォールバック）**: races テーブルにデータがない場合、0B14 を全場コード（01〜10）で試行し、データがある場をリストアップ

通常の運用では `load-data` → `realtime` の順で実行されるため、方法1で取得できる。方法2は `load-data` 未実行時や、臨時開催など想定外のケースに対応するためのフォールバックである。

### 5.2 推奨実装

```python
def get_today_courses(conn, target_date: date) -> list[str]:
    """当日の開催場コードを取得する.
    
    1. まず races テーブルから取得を試みる（高速）
    2. データがなければ 0B14 で全場を試行する（フォールバック）
    """
    # メイン: DBから取得
    result = conn.execute(text("""
        SELECT DISTINCT course_cd FROM races
        WHERE date = :date AND course_cd IS NOT NULL
    """), {"date": target_date})
    courses = [row[0] for row in result.fetchall()]
    
    if courses:
        return courses
    
    # フォールバック: 0B14で全場試行
    return probe_courses_via_realtime(target_date)
```

---

## 6. 運用設計

### 6.1 推奨構成

```
5分ごとにポーリング
├── 0B14（開催情報・一括）で天候・変更情報を取得（開催日単位）
├── 各レースの発走時刻に応じて判定:
│   ├── first（発走55〜65分前）: 全 dataspec を取得
│   ├── second（発走25〜35分前）: 全 dataspec + 馬体重 + 異常検知 + スナップショット
│   └── result（発走後35〜45分）: 0B15 + 0B31 + 0B20 + 馬体重（確定値）
├── パース → DB保存（UPSERT/UPDATE）
└── 全レース確定値取得完了 or 最終レース発走後60分 → 終了
```

### 6.2 実行タイミング

各レースに対して **3回取得**（発走60分前・30分前・発走後40分、各±5分）を行う。

**5分間隔の固定ポーリング**で、発走時刻に応じて取得対象を判定する。

| タイミング | fetch_type | 取得 dataspec | 用途 |
|-----------|------------|--------------|------|
| 発走55〜65分前 | `first` | 0B31〜0B34, 0B20, 0B15, 0B13, 0B17 | 基準値（異常検知用） |
| 発走25〜35分前 | `second` | 上記 + 0B11（馬体重） | 予測用オッズ、異常検知の比較値 |
| 発走後35〜45分 | `result` | 0B15, 0B31, 0B20, 0B11 | 確定値（着順・タイム・払戻・確定オッズ・票数） |

**終了条件**: 全レースの確定値（result）取得完了、または最終レース発走後60分経過で打ち切り。

```python
def should_fetch(start_time: datetime, now: datetime) -> str | None:
    """取得すべきタイミングか判定."""
    diff = (start_time - now).total_seconds() / 60

    if 55 <= diff < 65:
        return "first"    # 1回目（発走60分前±5分）
    if 25 <= diff < 35:
        return "second"   # 2回目（発走30分前±5分）
    if -45 <= diff < -35:
        return "result"   # 確定値（発走後35〜45分）
    return None
```

**馬体重の発表タイミング**: 馬体重はレース一括ではなく、各レースの発走約30分前（パドック入場時）に順次発表される。0B11 の取得は発走40分前以降に行うこと。馬体重が0（出走取消等で計量なし）の場合は NULL に正規化する。

**AI予測への入力**: 発走30分前頃のオッズを使用する。これより後のオッズは予測→判断→購入の時間が確保できないため、予測用としては使用しない。

### 6.3 オッズ異常検知

#### 6.3.1 簡易検知（second フェーズ: 発走30分前）

発走60分前と30分前のオッズ（0B31 由来の2点）を比較し、異常な変動を検知する。
result フェーズで拡張検知が上書きするため、簡易検知は暫定値である。

| パターン | 条件例 | 意味 |
|---------|-------|------|
| 急落 | 変動率 -50% 以上 | 急に人気集中（情報？） |
| 急騰 | 変動率 +100% 以上 | 人気離散（悪材料？） |

```python
def detect_anomaly(odds_60min: float, odds_30min: float) -> str | None:
    """オッズの異常変動を検知する.
    
    Returns:
        "drop": 急落, "surge": 急騰, None: 正常
    """
    if odds_60min <= 0:
        return None
    change_rate = (odds_30min - odds_60min) / odds_60min
    if change_rate <= -0.5:
        return "drop"
    if change_rate >= 1.0:
        return "surge"
    return None
```

#### 6.3.2 拡張検知（result フェーズ: 発走35-45分後）

0B41（時系列オッズ）から取得した完全な中間オッズ履歴（150+ 件の O1 レコード）を用いて、
8つの特徴量を算出する。半対数スペーシングの6点（T1-T6）を基準に、加速度・方向転換等を計算する。

**6点の定義**:

| 時点 | 定義 | 用途 |
|------|------|------|
| T1 | 最古の時点（前日最終 or 発売開始直後） | ベースライン |
| T2 | 発走240分前 | 当日朝の市場形成 |
| T3 | 発走120分前 | 情報流入の初期段階 |
| T4 | 発走90分前 | 中間トレンドの方向確認 |
| T5 | 発走60分前 | 主要変動期 |
| T6 | 発走30分前 | 最終スナップショット |

**算出する特徴量**:

| 特徴量 | 算出方法 | 用途 |
|--------|----------|------|
| `change_rate_60_30` | (T6-T5)/T5 | 既存互換の変化率 |
| `overall_trend` | 全データ点の線形回帰の傾き | 全体トレンド |
| `day_change` | (T2-T1)/T1 | 前日→当日朝の変化率 |
| `acceleration` | Δrate(T4→T5) - Δrate(T3→T4) | 加速度（急落/漸減の判別） |
| `max_segment_change` | max(\|各区間変化率\|) | 最大変動区間 |
| `timing_ratio` | (T5→T6変動)/(T3→T4変動) | 後半集中度 |
| `direction_reversals` | T3-T6 間の符号反転回数 | 乱高下指標 |
| `popularity_shift` | T6人気順位 - T1人気順位 | 人気順位の変動幅 |

**0B41 の取得**: result フェーズで専用パス（`_fetch_and_save_timeseries_odds()`）を経由して
odds_win_history に一括保存する。odds テーブルや race_entries.odds には触れない。
保存後に `_detect_and_save_anomalies_v2()` で特徴量を算出する。

#### 6.3.3 検知結果の保存

検知結果は `race_entries.odds_anomaly` カラム（JSONB）に保存する。

```sql
-- カラム定義
odds_anomaly JSONB  -- 旧: VARCHAR(10)
```

**JSONB 構造**:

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
  "data_points": 156
}
```

| フィールド | 型 | 意味 |
|-----------|-----|------|
| `type` | string \| null | 既存互換: "drop"（急落）, "surge"（急騰）, null（正常） |
| `change_rate_60_30` | number | T5→T6 変化率 |
| `overall_trend` | number | 全体トレンドの傾き |
| `day_change` | number | T1→T2 変化率 |
| `acceleration` | number | 加速度 |
| `max_segment_change` | number | 最大変動区間 |
| `timing_ratio` | number | 後半集中度 |
| `direction_reversals` | integer | 方向転換回数 |
| `popularity_shift` | integer | 人気順位変動 |
| `data_points` | integer | 使用したデータ点数 |

### 6.4 所要時間の目安

| 項目 | 値 |
|------|-----|
| プロセス起動回数 | 1回/日（タスクスケジューラによる） |
| プロセス稼働時間 | 約9時間（8:00〜17:00、確定値取得含む） |
| 内部ポーリング回数 | 約100回/日（プロセス内ループ） |
| ポーリング間隔 | 5分（time.sleep） |
| 1レースあたり取得時間 | 5〜15秒 |
| 1ポーリングあたり処理時間 | 1〜5分（対象レース数による） |

**スケジューリング方式**: タスクスケジューラは1日1回のプロセス起動のみを担当し、5分間隔のポーリングはプロセス内ループで実現する。これにより複雑なスケジューリングが不要となり、発走時刻変更にも自動対応できる。

### 6.5 自動化（タスクスケジューラ + プロセス内ポーリング）

タスクスケジューラは**1日1回のプロセス起動**のみを担当し、5分間隔のポーリングは**プロセス内のループ**で実現する。

#### プロセスのライフサイクル

| 項目 | 回数/日 | 説明 |
|------|--------|------|
| プロセス起動 | 1回 | 毎日8:00にタスクスケジューラが起動 |
| プロセス終了 | 1回 | 最終レース完了後に自動終了 |
| 内部ポーリング | 約100回 | プロセス内ループ（8:00〜17:00） |

**重要**: タスクスケジューラが5分ごとにプロセスを起動・終了するのではない。1つのプロセスが起動後、内部で `time.sleep(300)` 等を使ってループする。

#### 構成

```
タスクスケジューラ（毎日8:00）
└── realtime プロセス（1日1回起動、数時間稼働）
    ├── 起動時: races テーブルから当日レースを確認
    │   └── レースなし → 即終了（非開催日）
    └── プロセス内ループ（5分間隔）
        ├── 毎ポーリング: 発走時刻に応じて対象レースを判定・取得
        │   ├── 発走55〜65分前 → 1回目取得（first）
        │   ├── 発走25〜35分前 → 2回目取得（second）+ 馬体重
        │   └── 発走後35〜45分 → 確定値取得（result）
        └── 全レース確定値取得完了 or 最終レース発走後60分 → 終了
```

#### プロセス内ループの実装イメージ

```python
async def run_realtime_loop(conn, target_date: date) -> None:
    """プロセス内で5分間隔のポーリングループを実行する."""
    races = get_today_races(conn, target_date)
    if not races:
        logger.info("本日のレースなし。終了")
        return
    
    while not all_races_completed(races):
        for race in races:
            timing = should_fetch(race.start_time, datetime.now())
            if timing:
                fetch_and_save(race, timing)
        
        await asyncio.sleep(300)  # 5分待機（プロセス内）
    
    logger.info("全レース完了。終了")
```

#### タスクスケジューラの設定

タスクスケジューラの設定は [07-startup-automation.md](../operations/07-startup-automation.md) を参照。

#### 開催日判定

起動時に DB の `races` テーブルから当日のレースを確認し、開催がなければ即終了する。

```python
def has_races_today(conn, target_date: date) -> bool:
    """当日にレースがあるか判定する."""
    result = conn.execute(text("""
        SELECT COUNT(*) FROM races WHERE race_date = :race_date
    """), {"race_date": target_date})
    return result.scalar() > 0
```

**メリット**:
- 祝日開催（月曜等）に自動対応
- 土日でも開催がない場合はスキップ（年末年始等）
- 臨時開催・変則開催にも対応
- cron式がシンプル（毎日起動）

#### プロセス内ポーリングのメリット

- **オーバーヘッド最小**: プロセス起動は1日1回のみ（JV-Link接続コストを削減）
- **実装がシンプル**: 複雑なスケジューリング不要
- **発走時刻変更に自動対応**: 毎ポーリング時に判定
- **取得タイミング**: ±5分の誤差（実用上問題なし）

### 6.6 オンデマンド取得（APIサーバー経由）

64bit Python（Streamlit等）からリアルタイムデータを取得する場合、32bit側にAPIサーバーを常駐させ、HTTPリクエスト経由で操作する。

#### アーキテクチャ

```
[Streamlit (64bit Python)]
       │
       │ HTTP POST /api/realtime/refresh
       ▼
[FastAPI (Python)]  ← C#ブリッジ経由でJV-Link COM操作
       │
       │ UPSERT
       ▼
   [PostgreSQL]
       │
       │ SELECT
       ▼
[Streamlit (64bit Python)]  ← 更新されたデータを表示
```

#### APIエンドポイント例

| メソッド | パス | 説明 |
|---------|------|------|
| POST | `/api/realtime/refresh` | 当日全レースの最新データを取得 |
| POST | `/api/realtime/refresh/{race_id}` | 特定レースの最新データを取得 |
| GET | `/api/realtime/status` | APIサーバーの状態確認 |

#### 32bit APIサーバーの実行

```bash
# Windows環境で実行（C#ブリッジがJV-Link COMを処理）
uv run python -m jvstable.api --port 8032
```

#### Streamlitからの呼び出し

```python
import requests

def refresh_realtime(race_id: str | None = None) -> dict:
    """32bit APIサーバー経由でリアルタイムデータを更新する."""
    url = "http://localhost:8032/api/realtime/refresh"
    if race_id:
        url = f"{url}/{race_id}"
    response = requests.post(url, timeout=60)
    response.raise_for_status()
    return response.json()
```

#### APIレスポンス形式

```json
// 成功時
{
    "status": "success",
    "updated_races": ["2026010105", "2026010106"],
    "timestamp": "2026-02-05T10:30:00"
}

// 失敗時（HTTP 500等）
{
    "status": "error",
    "message": "JV-Link connection failed",
    "code": -201
}
```

#### 定期取得との使い分け

| 種別 | 実行方式 | 用途 |
|------|---------|------|
| **定期取得** | タスクスケジューラ | 発走60分前・30分前の自動取得 |
| **オンデマンド取得** | APIリクエスト | ユーザー操作による最新取得 |

**注意**: オンデマンド取得で得たオッズは異常検知のロジックには使用しない（基準値は定期取得の60分前固定）。

---

## 7. エラーハンドリング

### 7.1 JVRTOpen の戻り値

| return_code | 意味 | 対処 |
|-------------|------|------|
| >= 0 | 成功（読み取りファイル数） | 正常処理 |
| -1 | 該当データなし | スキップ（発売前など） |
| -111 | dataspec パラメータ不正 | ログ出力して終了 |
| -114 | key パラメータ不正 | ログ出力してスキップ |
| -201 | JVInit 未実行 | JVInit を実行して再試行 |
| -202 | 前回の JVClose 未実行 | JVClose を実行して再試行 |
| -301〜-303 | 認証エラー | ログ出力して終了 |
| -401〜-431 | サーバーエラー | リトライまたは終了 |
| -504 | サーバーメンテナンス中 | 待機して再試行 |

### 7.2 Fail-Soft 設計

- 1レースの取得失敗で全体を停止しない
- 失敗レースをログに記録し、次レースに進む
- 連続失敗が閾値を超えた場合のみ終了

### 7.3 リトライ設計

| エラー種別 | リトライ回数 | 待機時間 | 失敗時の挙動 |
|-----------|------------|---------|-------------|
| JV-Link接続エラー | 3回 | 10秒 | スキップして次レースへ |
| DB接続エラー | 3回 | 10秒 | プロセス終了 |
| 1レース取得失敗 | - | - | ログ記録して次レースへ |

---

## 8. 実装設計

### 8.1 定数定義

```python
# src/jvstable/commands/realtime.py
POLL_INTERVAL_MIN = 5               # ポーリング間隔（分）
ANOMALY_DROP_THRESHOLD = -0.5       # 急落判定閾値（-50%）
ANOMALY_SURGE_THRESHOLD = 1.0       # 急騰判定閾値（+100%）
API_PORT = 8032                     # APIサーバーポート
API_TIMEOUT_SEC = 60                # APIタイムアウト（秒）
RETRY_COUNT = 3                     # リトライ回数
RETRY_WAIT_SEC = 10                 # リトライ待機時間（秒）
```

### 8.2 異常検知の実装

1回目と2回目のオッズ比較は、`race_entries.odds` カラムを使用する。

```python
def detect_and_save_anomaly(conn, race_id: str, horse_number: int, new_odds: float) -> None:
    """異常検知を実行し、結果を保存する."""
    # 1回目のオッズをDBから取得
    result = conn.execute(text("""
        SELECT odds FROM race_entries
        WHERE race_id = :race_id AND horse_number = :horse_number
    """), {"race_id": race_id, "horse_number": horse_number})
    row = result.fetchone()
    
    if row and row[0]:
        old_odds = float(row[0])
        anomaly = detect_anomaly(old_odds, new_odds)
        
        # 異常検知結果と新オッズを保存
        conn.execute(text("""
            UPDATE race_entries
            SET odds = :new_odds, odds_anomaly = :anomaly
            WHERE race_id = :race_id AND horse_number = :horse_number
        """), {
            "race_id": race_id,
            "horse_number": horse_number,
            "new_odds": new_odds,
            "anomaly": anomaly,
        })
```

### 8.3 32bit/64bit API連携

| 項目 | 値 |
|------|-----|
| APIポート | 8032 |
| 認証方式 | localhost限定（外部からのアクセス不可） |
| タイムアウト | 60秒 |

```python
# Streamlit（64bit）からの呼び出し
import requests

REALTIME_API_URL = "http://localhost:8032"

def refresh_realtime(race_id: str | None = None) -> dict:
    """特定レースの速報データを取得（netkeiba形式IDを使用）."""
    url = f"{REALTIME_API_URL}/api/realtime/refresh"
    if race_id:
        url = f"{url}/{race_id}"
    response = requests.post(url, timeout=60)
    response.raise_for_status()
    return response.json()
```

### 8.4 レースID の形式

CLI の `--race-id` オプションは DB の `race_id`（YYYYMMDDJJRR 形式）を直接受け付ける。`races` テーブルから直接検索するため、ID 変換は不要である。

```
DB race_id:     YYYYMMDDJJRR（年+月日+競馬場コード+レース番号）
JVRTOpen key:   YYYYMMDDJJRR（同上）— race_date + course_cd + race_number から生成
```

DB の `race_id` と JVRTOpen の key は同一形式（YYYYMMDDJJRR）であるため、変換は不要である。

FastAPI（`api.py`）では netkeiba 形式（YYYYJJKKDDRR）の race_id も受け付けるため、`netkeiba_to_jvlink_key()` 関数による変換を行う。この変換は `v_race_external_ids` ビューを参照する。CLI 側ではこの変換は使用しない。

---

## 9. 実装ファイル構成

```
src/jvstable/
├── cli.py                       # realtime コマンド追加
├── api.py                       # 新規: 32bit APIサーバー（FastAPI）
├── commands/
│   └── realtime.py              # 新規: realtime コマンド本体
├── jvlink/
│   └── client.py                # JVRTOpen ラッパー追加
├── parsers/
│   ├── races.py                 # 既存: RA, SE
│   ├── odds.py                  # 既存: O1〜O4, H1, HR
│   ├── speed_report.py          # 既存: WH, WE, AV, JC, TC, CC
│   └── mining.py                # 既存: DM, TM
└── loaders/
    ├── races.py                 # 既存: races, race_entries
    ├── odds.py                  # 既存: odds, odds_win_history, payouts, races.post_ticket_pools
    ├── speed_report.py          # 既存: 速報系反映
    └── mining.py                # 既存: dm_mining_predictions, tm_mining_predictions
```

---

## 10. テスト方針

### 10.1 ユニットテスト

- パーサのテスト（既存の `tests/unit/test_parsers/` を拡充）
- ローダーのテスト（既存の `tests/unit/test_loaders/` を拡充）
- JVRTOpen モックによるコマンドテスト

### 10.2 統合テスト

- 実際の JV-Link を使用した取得テスト（32bit 環境）
- DB 反映の確認

### 10.3 手動テスト用スクリプト

`scripts/list_realtime_files.py` を使用して JVRTOpen の動作を確認できる。

```bash
py -3.12-32 scripts/list_realtime_files.py 202602010501 0B30
```

---

## 10.5 実装 SQL パターン

realtime コマンドで実際に使用されている SQL パターンを示す。UPSERT/UPDATE の SQL パターン（RA/SE→races/race_entries、O1-O4→odds、WH/WE/AV/JC/TC/CC の反映）は [40-etl-overview.md §7](../../database/40-etl-overview.md#7-sql-パターンupsertupdate) を参照。

### 10.5.1 当日のレース一覧取得

`cli/realtime.py` `get_races_for_date()` で使用。

```sql
SELECT race_id, course_cd, race_number, start_time_value, date
FROM races
WHERE date = :date
  AND course_cd = ANY(:courses)   -- courses指定時のみ
ORDER BY start_time_value, race_number;
```

### 10.5.2 レース存在チェック（キャッシュ付き）

`cli/realtime.py` `_race_exists_cb()` で使用。ローダーからのコールバックとして渡される。

```sql
SELECT 1 FROM races WHERE race_id = :race_id LIMIT 1;
```

### 10.5.3 race_entries.odds の更新（O1 単勝）

`cli/realtime.py` `_update_race_entries_odds()` で使用。リアルタイム取得した単勝オッズを反映する。

```sql
UPDATE race_entries
SET odds = :odds_value, updated_at = CURRENT_TIMESTAMP
WHERE race_id = :race_id AND horse_number = :horse_number;
```

### 10.5.4 オッズ異常検知

`cli/realtime.py` `_detect_and_save_anomalies()` で使用。`odds_win_history` の最初と最後の値を比較する。

```sql
-- オッズ履歴を馬番ごとに時系列で取得
SELECT horse_number, odds_value, announcement_timestamp
FROM odds_win_history
WHERE race_id = :race_id
ORDER BY horse_number, announcement_timestamp;

-- 異常検知結果を race_entries に保存
UPDATE race_entries
SET odds_anomaly = :anomaly, updated_at = CURRENT_TIMESTAMP
WHERE race_id = :race_id AND horse_number = :horse_number;
```

### 10.5.5 レースイベントの記録

`cli/realtime.py` `_insert_race_event()` で使用。天候変更・騎手変更・出走取消等のイベントを記録する。

```sql
INSERT INTO race_events (race_id, event_type, happened_at, payload)
VALUES (:race_id, :event_type, CURRENT_TIMESTAMP, :payload);
```

### 10.5.6 出馬表スナップショットの保存

`cli/realtime.py` `_save_snapshot()` で使用。`pre_race`（発走前）と `post_race`（成績確定後）の2タイミングで保存する。

```sql
INSERT INTO race_entry_snapshots
    (race_id, horse_number, snapshot_timing, snapshot_time, payload)
SELECT
    re.race_id, re.horse_number, :snapshot_timing,
    CURRENT_TIMESTAMP, row_to_json(re.*)::jsonb
FROM race_entries re
WHERE re.race_id = :race_id AND re.horse_number IS NOT NULL;
```

---

## 11. 関連ドキュメント

- 運用シナリオ: [../operations/03-scenarios.md](../operations/03-scenarios.md)
- 起動方式・自動化: [../operations/07-startup-automation.md](../operations/07-startup-automation.md)
- オッズテーブル設計: [../../database/12-tables-odds.md](../../database/12-tables-odds.md)
- データソース仕様: [03-data-sources.md](03-data-sources.md)
- JV-Data 仕様書: [../../references/JVData_Specifications_class.csv](../../references/JVData_Specifications_class.csv)
- テストスクリプト: [../../../scripts/list_realtime_files.py](../../../scripts/list_realtime_files.py)
