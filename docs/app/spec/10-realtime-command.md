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
| `--date` | × | 取得対象日（YYYY-MM-DD）。省略時は当日 | 当日 |
| `--courses` | × | 競馬場コードをカンマ区切り（例: `05,06,09`） | 当日開催の全場 |
| `--races` | × | レース番号をカンマ区切り（例: `1,11,12`） | 全レース（1〜12） |
| `--race-id` | × | netkeiba形式のレースID（例: `202605010211`）。オンデマンド用 | - |
| `--dataspec` | × | 取得する dataspec（複数指定可、カンマ区切り） | 全対象（2.1参照） |
| `--once` | × | 1回実行して終了（スケジューリングしない） | false |
| `--log-file PATH` | × | ログ出力先ファイル | `logs/jvstable.log` |

**`--race-id` オプション**: レースID（YYYYMMDDJJRR）を指定して、特定レースの速報データを取得する。オンデマンド取得用であり、`--once` と併用することを前提とする。race_id 自体が YYYYMMDDJJRR 形式であるため、JVRTOpen の key としてそのまま使用できる。netkeiba 形式（YYYYJJKKDDRR）が指定された場合は DB から変換する。

#### dataspec の取得単位

| dataspec | 取得単位 | 取得タイミング |
|----------|---------|---------------|
| 0B14 | 開催日単位 | 開始時に1回 + 定期的に更新（天候・馬場変更検知） |
| その他（0B15, 0B30系, 0B11等） | レース単位 | 発走60分前・30分前の2点（±5分） |

**--dataspec未指定時の動作**: 0B14は開催日単位で取得し、その他のdataspecはレース単位で2点取得する。0B14を毎レース取得する必要はない。

### 3.3 実行例

```bash
# 当日の全開催場・全レースを2点取得（発走60分前・30分前）
uv run python -m jvstable.cli realtime

# 東京・中山の11R・12Rのみ取得（1回のみ、即時取得）
uv run python -m jvstable.cli realtime --courses 05,06 --races 11,12 --once

# 馬体重のみ取得
uv run python -m jvstable.cli realtime --dataspec 0B11 --once

# 開催情報のみ取得（天候・馬場確認用）
uv run python -m jvstable.cli realtime --dataspec 0B14 --once

# 特定レースの速報データを取得（オンデマンド、netkeiba形式ID）
uv run python -m jvstable.cli realtime --race-id 202605010211 --once

# 複数レースを指定（オンデマンド）
uv run python -m jvstable.cli realtime --race-id 202605010211,202605010212 --once
```

### 3.4 動作フロー

**プロセス内ループ**で10分間隔のポーリングを実行し、発走時刻に応じて対象レースを判定・取得する。タスクスケジューラは1日1回の起動のみを担当する。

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
│ 2. プロセス内ループ（10分間隔、asyncio.sleep等で待機）       │
│    - 各レースの発走時刻を確認し、対象を判定:                  │
│      ├── 発走65〜55分前 → 1回目取得（異常検知の基準値）       │
│      ├── 発走35〜25分前 → 2回目取得（予測用 + 馬体重）        │
│      └── それ以外 → スキップ                                  │
│    - 対象レースに対して:                                      │
│      ├── 0B31〜0B34: オッズ取得                               │
│      ├── 0B20: 票数取得                                       │
│      ├── 0B15: レース情報取得                                 │
│      ├── 0B11: 馬体重取得（2回目のみ）                        │
│      ├── パース → DB反映（UPSERT）                            │
│      └── 2回目の場合: 異常検知実行（1回目オッズと比較）       │
│    - 0B14: 開催情報を再取得（天候・馬場変更検知）             │
└─────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────┐
│ 3. 最終レース発走後                                          │
│    - 全レースの2回目取得完了 → プロセス終了                   │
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
10分ごとに全発走前レースを順次取得
├── 0B14（開催情報・一括）で天候・変更情報を取得（開催日単位）
├── 各レースに対して:
│   ├── 0B15（レース情報）: RA, SE, HR
│   ├── 0B31〜0B34（オッズ）: O1, O2, O3, O4
│   ├── 0B20（票数）: H1, H6
│   ├── 0B11（馬体重）: WH
│   ├── 0B13（マイニング）: DM
│   ├── 0B17（マイニング）: TM
│   └── パース → DB保存（UPSERT）
└── 発走済み・確定済みレースはスキップ
```

### 6.2 実行タイミング

各レースに対して **2点取得**（発走60分前・30分前、±5分）を行う。

**10分間隔の固定ポーリング**で、発走時刻に応じて取得対象を判定する。

| タイミング | 取得内容 | 用途 |
|-----------|---------|------|
| 発走65〜55分前 | オッズ（0B30系）、票数、レース情報 | 基準値（異常検知用） |
| 発走35〜25分前 | オッズ + 馬体重（0B11）、票数、レース情報 | 予測用オッズ、異常検知の比較値 |
| 発走後 | 成績速報（0B12）、確定オッズ | 記録用（必要に応じて） |

```python
def should_fetch(race_start_time: datetime, now: datetime) -> str | None:
    """取得すべきタイミングか判定."""
    minutes_until_start = (race_start_time - now).total_seconds() / 60
    
    if 55 <= minutes_until_start < 65:
        return "first"   # 1回目（60分前±5分）
    if 25 <= minutes_until_start < 35:
        return "second"  # 2回目（30分前±5分）
    return None
```

**馬体重の発表タイミング**: 馬体重はレース一括ではなく、各レースの発走約30分前（パドック入場時）に順次発表される。0B11 の取得は発走35分前以降に行うこと。

**AI予測への入力**: 発走30分前頃のオッズを使用する。これより後のオッズは予測→判断→購入の時間が確保できないため、予測用としては使用しない。

### 6.3 オッズ異常検知

発走60分前と30分前のオッズを比較し、異常な変動を検知する。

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

#### 検知結果の保存

検知結果は `race_entries.odds_anomaly` カラムに保存する。

```sql
-- カラム定義
odds_anomaly VARCHAR(10)  -- 値: 'drop', 'surge', NULL
```

| 値 | 意味 |
|----|------|
| `drop` | 急落（60分前→30分前で-50%以上） |
| `surge` | 急騰（60分前→30分前で+100%以上） |
| `NULL` | 正常（異常なし） |

### 6.4 所要時間の目安

| 項目 | 値 |
|------|-----|
| プロセス起動回数 | 1回/日（タスクスケジューラによる） |
| プロセス稼働時間 | 約8時間（8:00〜16:30） |
| 内部ポーリング回数 | 約50回/日（プロセス内ループ） |
| ポーリング間隔 | 10分（asyncio.sleep等） |
| 1レースあたり取得時間 | 5〜15秒 |
| 1ポーリングあたり処理時間 | 1〜5分（対象レース数による） |

**スケジューリング方式**: タスクスケジューラは1日1回のプロセス起動のみを担当し、10分間隔のポーリングはプロセス内ループで実現する。これにより複雑なスケジューリングが不要となり、発走時刻変更にも自動対応できる。

### 6.5 自動化（タスクスケジューラ + プロセス内ポーリング）

タスクスケジューラは**1日1回のプロセス起動**のみを担当し、10分間隔のポーリングは**プロセス内のループ**で実現する。

#### プロセスのライフサイクル

| 項目 | 回数/日 | 説明 |
|------|--------|------|
| プロセス起動 | 1回 | 毎日8:00にタスクスケジューラが起動 |
| プロセス終了 | 1回 | 最終レース完了後に自動終了 |
| 内部ポーリング | 約50回 | プロセス内ループ（8:00〜16:30） |

**重要**: タスクスケジューラが10分ごとにプロセスを起動・終了するのではない。1つのプロセスが起動後、内部で `asyncio.sleep(600)` 等を使ってループする。

#### 構成

```
タスクスケジューラ（毎日8:00）
└── realtime プロセス（1日1回起動、数時間稼働）
    ├── 起動時: races テーブルから当日レースを確認
    │   └── レースなし → 即終了（非開催日）
    └── プロセス内ループ（10分間隔）
        ├── 毎ポーリング: 発走時刻に応じて対象レースを判定・取得
        │   ├── 発走65〜55分前 → 1回目取得
        │   └── 発走35〜25分前 → 2回目取得
        └── 全レース2回目完了後: ループ終了 → プロセス終了
```

#### プロセス内ループの実装イメージ

```python
async def run_realtime_loop(conn, target_date: date) -> None:
    """プロセス内で10分間隔のポーリングループを実行する."""
    races = get_today_races(conn, target_date)
    if not races:
        logger.info("本日のレースなし。終了")
        return
    
    while not all_races_completed(races):
        for race in races:
            timing = should_fetch(race.start_time, datetime.now())
            if timing:
                fetch_and_save(race, timing)
        
        await asyncio.sleep(600)  # 10分待機（プロセス内）
    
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
POLL_INTERVAL_MIN = 10              # ポーリング間隔（分）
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

### 8.4 netkeiba形式からJVRTOpen key形式への変換

`--race-id` オプションで指定された ID が netkeiba 形式（YYYYJJKKDDRR）の場合、`v_race_external_ids` ビューを参照して JVRTOpen の key 形式（= JV-Data の `race_id`）に変換する。JVStable の race_id は YYYYMMDDJJRR 形式であり、JVRTOpen key と同一であるため、race_id がそのまま指定された場合は変換不要である。

```
JVStable race_id / JVRTOpen key: YYYYMMDDJJRR（年月日+競馬場+レース番号）
netkeiba形式:                    YYYYJJKKDDRR（年+競馬場+回次+日次+レース番号）
```

```python
def netkeiba_to_jvlink_key(conn, netkeiba_id: str) -> str | None:
    """netkeiba形式のrace_idをJVRTOpenのkey形式（= JV-Data race_id）に変換.

    v_race_external_ids ビューを使用して netkeiba 形式から
    JV-Data の race_id（YYYYMMDDJJRR）を取得する。
    JVRTOpen の key は race_id と同一形式である。

    Args:
        conn: DBコネクション
        netkeiba_id: netkeiba形式のrace_id（例: 202605010211）

    Returns:
        JVRTOpenのkey形式（= race_id、例: 202602010511）、見つからない場合はNone
    """
    result = conn.execute(
        text(
            "SELECT race_id FROM v_race_external_ids "
            "WHERE netkeiba_race_id = :netkeiba_id"
        ),
        {"netkeiba_id": netkeiba_id},
    )
    row = result.fetchone()
    return row[0] if row else None
```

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

---

## 12. 実装状況

| 項目 | 状況 |
|------|------|
| パーサ（RA, SE） | ✅ 実装済み |
| パーサ（O1〜O4, H1, HR） | ✅ 実装済み |
| パーサ（WH, WE, AV, JC, TC, CC） | ✅ 実装済み |
| パーサ（DM, TM） | ✅ 実装済み |
| ローダー（races, race_entries） | ✅ 実装済み |
| ローダー（odds, payouts） | ✅ 実装済み |
| ローダー（速報系反映） | ✅ 実装済み |
| ローダー（mining） | ✅ 実装済み |
| JVRTOpen ラッパー | ✅ 実装済み |
| realtime コマンド | ✅ 実装済み |
| 開催場自動判定 | ✅ 実装済み（DB参照。0B14フォールバックは未実装） |
| タスクスケジューラ設定 | ✅ 設計済み（07-startup-automation.md） |

---

## 変更履歴

| 日付 | 内容 |
|------|------|
| 2026-02-05 | 初版作成 |
| 2026-02-05 | 取得対象 dataspec を明確化（0B15, 0B31〜0B34, 0B20, 0B11, 0B14, 0B13, 0B17） |
