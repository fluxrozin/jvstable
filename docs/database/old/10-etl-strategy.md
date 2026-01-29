# ETL戦略

本章では、JV-Dataを正本（Primary Source）とし、外部データで補完するETL設計について記述する。

---

## 1. 概要

**設計方針**:

- **JV-Dataを正本（Primary Source）** とし、外部データはあくまで補完用の**副本（Secondary Source）** と位置付ける
- 外部サイトの仕様変更によるシステム停止リスクを最小化する（Fail-Soft設計）
- スクレイピングは利用規約を遵守し、サーバー負荷に配慮した設計とする

---

## 2. JV-Data提供データの全体像

### 2.1 レコード種別一覧（32種類）

| レコードID | 名称 | 構造体 | 提供タイミング | 用途 |
|:---:|--------|--------|--------------|------|
| TK | 特別登録馬 | JV_TK_TOKUUMA | 週初〜 | 出馬予定 |
| RA | レース詳細 | JV_RA_RACE | 木曜〜 | レース基本情報 |
| SE | 馬毎レース情報 | JV_SE_RACE_UMA | 木曜〜 | 出馬表・成績 |
| HR | 払戻 | JV_HR_PAY | レース後 | 払戻金 |
| H1 | 票数1 | JV_H1_HYOSU_ZENKAKE | 確定後 | 票数（単〜3連複） |
| H6 | 票数6 | JV_H6_HYOSU_SANRENTAN | 確定後 | 票数（3連単） |
| O1 | オッズ1 | JV_O1_ODDS_TANFUKUWAKU | 発売中 | 単複枠オッズ |
| O2 | オッズ2 | JV_O2_ODDS_UMAREN | 発売中 | 馬連オッズ |
| O3 | オッズ3 | JV_O3_ODDS_WIDE | 発売中 | ワイドオッズ |
| O4 | オッズ4 | JV_O4_ODDS_UMATAN | 発売中 | 馬単オッズ |
| O5 | オッズ5 | JV_O5_ODDS_SANREN | 発売中 | 3連複オッズ |
| O6 | オッズ6 | JV_O6_ODDS_SANRENTAN | 発売中 | 3連単オッズ |
| UM | 競走馬マスタ | JV_UM_UMA | 随時 | 馬基本情報・血統 |
| KS | 騎手マスタ | JV_KS_KISYU | 随時 | 騎手情報 |
| CH | 調教師マスタ | JV_CH_CHOKYOSI | 随時 | 調教師情報 |
| BR | 生産者マスタ | JV_BR_BREEDER | 随時 | 生産者情報 |
| BN | 馬主マスタ | JV_BN_BANUSI | 随時 | 馬主情報 |
| HN | 繁殖馬マスタ | JV_HN_HANSYOKU | 随時 | 繁殖馬情報 |
| SK | 産駒マスタ | JV_SK_SANKU | 随時 | 産駒情報 |
| CK | 出走別着度数 | JV_CK_UMA | レース後 | 馬別成績統計 |
| RC | レコードマスタ | JV_RC_RECORD | 随時 | コースレコード |
| HC | 坂路調教 | JV_HC_HANRO | 毎日 | 坂路調教タイム |
| WC | ウッドチップ調教 | JV_WC_WOOD | 毎日 | ウッド調教タイム |
| HS | 競走馬市場取引価格 | JV_HS_SALE | 随時 | セリ価格 |
| HY | 馬名の意味由来 | JV_HY_BAMEIORIGIN | 随時 | 馬名由来 |
| YS | 開催スケジュール | JV_YS_SCHEDULE | 年末・随時 | 開催予定 |
| BT | 系統情報 | JV_BT_KEITO | 随時 | 血統系統 |
| CS | コース情報 | JV_CS_COURSE | 随時 | コース説明 |
| DM | タイム型マイニング予想 | JV_DM_INFO | 前日〜当日 | AI予想（タイム） |
| TM | 対戦型マイニング予想 | JV_TM_INFO | 前日〜当日 | AI予想（スコア） |
| WF | 重勝式(WIN5) | JV_WF_INFO | WIN5確定時 | WIN5情報 |
| JG | 競走馬除外情報 | JV_JG_JOGAIBA | 出馬確定時 | 除外馬情報 |

### 2.2 速報系レコード（当日情報）

| レコードID | 名称 | 構造体 | 提供タイミング | 用途 |
|:---:|--------|--------|--------------|------|
| WH | 馬体重 | JV_WH_BATAIJYU | 当日発表時 | 馬体重 |
| WE | 天候馬場状態 | JV_WE_WEATHER | 随時 | 天候・馬場 |
| AV | 出走取消・競走除外 | JV_AV_INFO | 発生時 | 取消・除外 |
| JC | 騎手変更 | JV_JC_INFO | 発生時 | 騎手変更 |
| TC | 発走時刻変更 | JV_TC_INFO | 発生時 | 時刻変更 |
| CC | コース変更 | JV_CC_INFO | 発生時 | コース変更 |

### 2.3 データ更新ルール（事前情報と事後情報）

JV-Dataは、同一のレースに対して時間の経過とともに複数のレコード（速報系、確定系）を提供するため、以下の更新ルールを適用する。

**原則: 最新の情報で上書き更新（Overwrite）する**

特に以下の項目は、レース前（事前情報）とレース後（事後情報/確定情報）で意味合いが変わるが、同一カラムで管理し、値を更新する。

### 2.4 トランザクション管理

データの整合性を保つため、特に`races`と`race_entries`の同時更新時は、必ずトランザクション内で処理を行う。

**方針**:

- **アトミック性の保証**: レース単位（`race_id`）でトランザクションを区切り、`races`と`race_entries`の更新が「全成功」か「全失敗」のいずれかになるようにする。
- **デッドロック回避**: 複数のレースを同時に更新する場合、`race_id`順にソートしてから処理を行うか、並列処理の単位を調整する。
- **レース結果確定時の処理**:
    1. トランザクション開始
    2. `races`テーブルの更新（天候・馬場・払戻金確定フラグ等）
    3. `race_entries`テーブルの一括更新（着順・タイム・確定オッズ等）
    4. 関連する集計（票数・配当）の更新
    5. コミット

### 2.5 冗長フィールドの同期ルール

パフォーマンス最適化のため、`race_entries`テーブルには`races`テーブルから冗長化されたフィールドが含まれている。これらのフィールドは、データ整合性を保つため、ETL処理時に必ず同期する必要がある。

#### 2.5.1 冗長化フィールド一覧

| テーブル | 冗長フィールド | 元フィールド | 用途 |
|---------|--------------|------------|------|
| `race_entries` | `race_date` | `races.date` | 前走データ取得時のJOIN回避、パーティションキー |
| `race_entries` | `jockey_name` | `jockeys.jockey_name` | 出馬表取得時のJOIN回避（スナップショット） |
| `race_entries` | `trainer_name` | `trainers.trainer_name` | 出馬表取得時のJOIN回避（スナップショット） |
| `race_entries` | `course_cd` | `races.course_cd` | 条件付き過去走検索の高速化 |
| `race_entries` | `track_cd` | `races.track_cd` | 条件付き過去走検索の高速化 |
| `race_entries` | `distance` | `races.distance` | 条件付き過去走検索の高速化 |
| `race_entries` | `track_condition_cd` | `races.track_condition_cd` | 条件付き過去走検索の高速化 |
| `race_entries` | `weight_class_cd` | `races.weight_class_cd` | 分析フィルタリング用 |

#### 2.5.2 同期ルール

**基本原則**: 冗長フィールドは、元フィールドの値から**常に同期**する。

##### race_entries.race_date の同期

`race_entries.race_date`は`races.date`から取得した冗長フィールドであり、パーティションキーとして使用されるため、**必須で同期**する必要がある。

**ETL処理での実装**:

```sql
-- race_entries挿入時の同期例
INSERT INTO race_entries (
    race_id,
    horse_cd,
    race_date,  -- races.dateから取得
    horse_number,
    ...
)
SELECT 
    :race_id,
    :horse_cd,
    (SELECT date FROM races WHERE race_id = :race_id) AS race_date,  -- 必須: races.dateから取得
    :horse_number,
    ...
FROM staging_table;
```

**注意事項**:

- `race_entries`挿入時は、必ず`races.date`から`race_date`を設定する
- `races.date`が存在しない場合は、エラーとして処理する（Ghost Recordパターンは適用しない）
- `races`テーブルの`date`が更新された場合（稀だが、訂正等で発生する可能性がある）、`race_entries.race_date`も同期して更新する必要がある

##### race_entries.jockey_name, trainer_name の同期

`race_entries.jockey_name`と`race_entries.trainer_name`は、レース時点のスナップショットとして保持する。

**ETL処理での実装**:

```sql
-- race_entries挿入時の同期例
INSERT INTO race_entries (
    race_id,
    horse_cd,
    jockey_cd,
    jockey_name,  -- jockeys.jockey_nameから取得（スナップショット）
    trainer_cd,
    trainer_name,  -- trainers.trainer_nameから取得（スナップショット）
    ...
)
SELECT 
    :race_id,
    :horse_cd,
    :jockey_cd,
    (SELECT jockey_name FROM jockeys WHERE jockey_cd = :jockey_cd) AS jockey_name,  -- 必須: スナップショット
    :trainer_cd,
    (SELECT trainer_name FROM trainers WHERE trainer_cd = :trainer_cd) AS trainer_name,  -- 必須: スナップショット
    ...
FROM staging_table;
```

**注意事項**:

- `jockey_cd`、`trainer_cd`が存在しない場合は、Ghost Recordパターンにより自動生成されるため、その時点での名称を使用する
- マスタデータ（`jockeys`, `trainers`）が更新されても、過去の`race_entries`レコードは更新しない（スナップショットとして保持）

##### race_entries.course_cd, track_cd, distance, track_condition_cd の同期

これらのフィールドは、条件付き過去走検索の高速化のために冗長化されている。

**ETL処理での実装**:

```sql
-- race_entries挿入時の同期例
INSERT INTO race_entries (
    race_id,
    horse_cd,
    course_cd,  -- races.course_cdから取得
    track_cd,  -- races.track_cdから取得
    distance,  -- races.distanceから取得
    track_condition_cd,  -- races.track_condition_cdから取得
    ...
)
SELECT 
    :race_id,
    :horse_cd,
    (SELECT course_cd FROM races WHERE race_id = :race_id) AS course_cd,
    (SELECT track_cd FROM races WHERE race_id = :race_id) AS track_cd,
    (SELECT distance FROM races WHERE race_id = :race_id) AS distance,
    (SELECT track_condition_cd FROM races WHERE race_id = :race_id) AS track_condition_cd,
    ...
FROM staging_table;
```

**注意事項**:

- `races`テーブルのこれらのフィールドが更新された場合（コース変更等）、`race_entries`の対応するフィールドも同期して更新する必要がある
- ただし、レース確定後は通常更新されないため、主にレース前の変更（JV_CC_INFO等）に対応する

#### 2.5.3 整合性チェック

冗長フィールドの整合性を保つため、定期的に整合性チェックを実行する。

**チェッククエリ**:

```sql
-- race_entries.race_dateとraces.dateの整合性チェック
SELECT
    re.race_id,
    re.race_date AS entries_date,
    r.date AS races_date,
    COUNT(*) AS mismatch_count
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE re.race_date != r.date
GROUP BY re.race_id, re.race_date, r.date;

-- race_entries.course_cdとraces.course_cdの整合性チェック
SELECT
    re.race_id,
    re.course_cd AS entries_course_cd,
    r.course_cd AS races_course_cd,
    COUNT(*) AS mismatch_count
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE re.course_cd != r.course_cd
GROUP BY re.race_id, re.course_cd, r.course_cd;
```

**実行タイミング**:

- 日次バッチ（ETL完了後）
- 異常が検出された場合は、`error_logs`に記録し、管理者に通知

**修正手順**:

整合性エラーが検出された場合、以下の手順で修正する。

```sql
-- race_entries.race_dateの修正例
UPDATE race_entries re
SET race_date = r.date
FROM races r
WHERE re.race_id = r.race_id
  AND re.race_date != r.date;
```

---

## 3. レコード種別別ETL設計詳細

### 3.1 特別登録馬（JV_TK_TOKUUMA / TK）

**レコードID**: `TK`  
**構造体**: `JV_TK_TOKUUMA`  
**提供タイミング**: 週初〜（出馬予定段階）

**ETL設計**:

1. **対象テーブル**: `special_entries`
2. **処理フロー**:
   - `special_entries`テーブルに対して`UPSERT`（INSERT ON CONFLICT）を実行
   - キー: `race_id`, `horse_cd`
   - `races`テーブルに存在しない`race_id`の場合は、スタブレコードを作成（`race_entries`と同様のゴーストレコードパターン）

3. **マッピング**:
   - `RaceID` → `race_id`
   - `KettoNum` → `horse_cd`
   - `Bamei` → `horse_name`
   - `UmaKigoCD` → `horse_sign_cd`
   - `SexCD` → `sex_cd`
   - `ChokyosiCode` → `trainer_cd`
   - `ChokyosiRyakusyo` → `trainer_name_abbr`
   - `TozaiCD` → `trainer_belonging_cd`
   - `Futan` → `burden_weight`
   - `Koryu` → `exchange_class_cd`
   - `Num` → `entry_number`

4. **エラーハンドリング**:
   - `race_id`が`races`テーブルに存在しない場合: `races`テーブルにスタブレコードを作成（`error_logs`に記録）
   - `horse_cd`が`horses`テーブルに存在しない場合: ゴーストレコードパターンにより自動生成
   - `trainer_cd`が`trainers`テーブルに存在しない場合: ゴーストレコードパターンにより自動生成

### 3.2 レース詳細（JV_RA_RACE / RA）

**レコードID**: `RA`  
**構造体**: `JV_RA_RACE`  
**提供タイミング**: 木曜〜（レース基本情報）

**ETL設計**:

1. **対象テーブル**: `races`
2. **処理フロー**:
   - `races`テーブルに対して`UPSERT`（INSERT ON CONFLICT）を実行
   - キー: `race_id`（YYYYKKJJRRNN形式）
   - 事前情報と事後情報を同一カラムで管理（`post_`プレフィックスで区別）

3. **マッピング**:
   - `Year` + `MonthDay` + `JyoCD` + `Kaiji` + `Nichiji` + `RaceNum` → `race_id`
   - `KaisaiNengappi` → `date`
   - `JyoCD` → `course_cd`
   - `Kaiji` → `kai`
   - `Nichiji` → `nichi`
   - `RaceNum` → `race_number`
   - `YoubiCD` → `weekday_cd`
   - `Hondai` → `race_name`
   - `GradeCD` → `grade_cd`
   - `Kyori` → `distance`
   - `TrackCD` → `track_cd`
   - `TenkoCD` → `weather_cd`
   - `BabaJoutaiCD` → `track_condition_cd`
   - `HassoJikoku` → `start_time`
   - `TorokuTosu` → `entry_count`
   - `ShussoTosu` → `starter_count`
   - `NyusenTosu` → `post_finisher_count`（事後情報）
   - `LapTime` → `post_lap_time`（事後情報、NUMERIC[]配列）
   - `HaronTimeS3` → `post_first_3f_time`（事後情報）
   - `HaronTimeL3` → `post_last_3f_time`（事後情報）

4. **エラーハンドリング**:
   - 必須フィールド（`race_id`, `date`, `course_cd`等）が`NULL`の場合: `error_logs`に記録し、該当レコードをスキップ
   - コード値（`grade_cd`, `track_cd`等）が`code_masters`に存在しない場合: `error_logs`に記録しつつ、ロードを継続（Fail-Soft）

### 3.3 馬毎レース情報（JV_SE_RACE_UMA / SE）

**レコードID**: `SE`  
**構造体**: `JV_SE_RACE_UMA`  
**提供タイミング**: 木曜〜（出馬表・成績）

**ETL設計**:

1. **対象テーブル**: `race_entries`
2. **処理フロー**:
   - `race_entries`テーブルに対して`UPSERT`（INSERT ON CONFLICT）を実行
   - キー: `race_id`, `horse_number`（パーティションキー`race_date`を含む）
   - 冗長フィールド（`race_date`, `jockey_name`, `trainer_name`等）を同期

3. **マッピング**:
   - `RaceID` → `race_id`
   - `KettoNum` → `horse_cd`
   - `Umaban` → `horse_number`
   - `Wakuban` → `bracket_number`
   - `Bamei` → `horse_name`
   - `KisyuCode` → `jockey_cd`
   - `KisyuRyakusyo` → `jockey_short_name`
   - `ChokyosiCode` → `trainer_cd`
   - `ChokyosiRyakusyo` → `trainer_short_name`
   - `BanusiName` → `owner_name`
   - `Futan` → `impost_weight`
   - `Odds` → `odds`
   - `Ninki` → `popularity`
   - `KakuteiJyuni` → `post_final_position`（事後情報）
   - `Time` → `post_time`（事後情報）

4. **冗長フィールドの同期**:
   - `race_date`: `races.date`から取得（必須）
   - `jockey_name`: `jockeys.jockey_name`から取得（スナップショット）
   - `trainer_name`: `trainers.trainer_name`から取得（スナップショット）
   - `course_cd`, `track_cd`, `distance`, `track_condition_cd`: `races`テーブルから取得

5. **エラーハンドリング**:
   - `race_id`が`races`テーブルに存在しない場合: エラーとして処理（`races`を先にロードする必要がある）
   - `horse_cd`が`horses`テーブルに存在しない場合: ゴーストレコードパターンにより自動生成
   - `jockey_cd`が`jockeys`テーブルに存在しない場合: ゴーストレコードパターンにより自動生成
   - `trainer_cd`が`trainers`テーブルに存在しない場合: ゴーストレコードパターンにより自動生成

### 3.4 WIN5結果情報（JV_WF_INFO / WF）

**レコードID**: `WF`  
**構造体**: `JV_WF_INFO`  
**提供タイミング**: WIN5確定時

**ETL設計**:

1. **対象テーブル**: `win5_results`
2. **処理フロー**:
   - `win5_results`テーブルに対して`UPSERT`（INSERT ON CONFLICT）を実行
   - キー: `kaisai_date`（開催年月日）

3. **マッピング**:
   - `KaisaiNengappi` → `kaisai_date`
   - `Hatsubai_Hyo` → `sales_amount`（×100円）
   - `COShoki` → `carryover_initial`
   - `COZanDaka` → `carryover_residual`
   - `HenkanFlag` → `is_refund`（逆フラグ）
   - `FuseiritsuFlag` → `is_established`（逆フラグ）
   - `TekichunashiFlag` → `has_winner`（逆フラグ）
   - 対象レース情報 → `target_races`（JSONB配列）
   - 払戻情報 → `payouts`（JSONB配列）

4. **JSONB構造**:

```json
// target_races の構造例
[
  {
    "jyo_cd": "06",
    "kaiji": "01",
    "nichiji": "08",
    "race_num": "10",
    "race_id": "202306010810"
  },
  ...
]

// payouts の構造例
[
  {
    "combination": "10-5-3-12-8",
    "payout": 12345600,
    "winning_tickets": 10
  },
  ...
]
```

1. **エラーハンドリング**:
   - JSONB構造のバリデーション: JSON Schemaを使用して検証（`schemas/win5_results.schema.json`）
   - 対象レースIDの整合性: `target_races`内の`race_id`が`races`テーブルに存在するか確認（存在しない場合は`error_logs`に記録）

### 3.5 オッズ情報（JV_O1_ODDS_TANFUKUWAKU 等 / O1-O6）

**レコードID**: `O1`（単複）、`O2`（馬連）、`O3`（ワイド）、`O4`（馬単）、`O5`（3連複）、`O6`（3連単）  
**構造体**: `JV_O1_ODDS_TANFUKUWAKU` 等  
**提供タイミング**: 発売中（速報系）

**ETL設計**:

1. **対象テーブル**:
   - `odds`（最新値）
   - `odds_tansyo_timeseries`（単勝オッズのみ時系列データ）

2. **処理フロー**:
   - `odds`テーブルに対して`UPSERT`（INSERT ON CONFLICT）を実行
   - キー: `race_id`, `odds_type`, `horse_numbers`
   - 単勝オッズ（`O1`）の場合は、`odds_tansyo_timeseries`にも時系列データとして保存

3. **マッピング**:
   - `RaceID` → `race_id`
   - レコードIDから`odds_type`を決定（`O1` → `'tansyo'`, `O2` → `'umaren'`等）
   - `Umaban` / `Kumiban` → `horse_numbers`（JSONB配列）
   - `Odds` → `odds_value`
   - `Ninki` → `popularity`

4. **時系列データの処理**（単勝オッズのみ）:
   - `happyo_time`（発表時刻）を`TIMESTAMP`型に変換
   - `race_date`を`races.date`から取得（パーティションキー）
   - 時系列データとして`odds_tansyo_timeseries`にINSERT（重複チェック: `race_id`, `horse_numbers`, `happyo_timestamp`, `race_date`）

5. **エラーハンドリング**:
   - `race_id`が`races`テーブルに存在しない場合: エラーとして処理
   - 馬番が範囲外（1-18以外）の場合: `error_logs`に記録し、該当レコードをスキップ
   - オッズ値が異常値（負の値、極端に大きい値等）の場合: `error_logs`に記録しつつ、ロードを継続

### 3.6 払戻金情報（JV_HR_PAY / HR）

**レコードID**: `HR`  
**構造体**: `JV_HR_PAY`  
**提供タイミング**: レース後

**ETL設計**:

1. **対象テーブル**: `payouts`
2. **処理フロー**:
   - `payouts`テーブルに対して`UPSERT`（INSERT ON CONFLICT）を実行
   - キー: `race_id`, `payout_type`, `horse_numbers`

3. **マッピング**:
   - `RaceID` → `race_id`
   - 券種から`payout_type`を決定（`Tansyo` → `'tansyo'`, `Fukusyo` → `'fukusyo'`等）
   - `Umaban` / `Kumiban` → `horse_numbers`（JSONB配列）
   - `Pay` → `payout_amount`
   - `Ninki` → `popularity`

4. **エラーハンドリング**:
   - `race_id`が`races`テーブルに存在しない場合: エラーとして処理
   - 払戻金額が負の値の場合: `error_logs`に記録し、該当レコードをスキップ

### 3.7 票数情報（JV_H1_HYOSU_ZENKAKE 等 / H1, H6）

**レコードID**: `H1`（単〜3連複）、`H6`（3連単）  
**構造体**: `JV_H1_HYOSU_ZENKAKE` 等  
**提供タイミング**: 確定後

**ETL設計**:

1. **対象テーブル**:
   - `ticket_counts`（最新値）
   - `ticket_counts_series`（時系列データ、オプション）

2. **処理フロー**:
   - `ticket_counts`テーブルに対して`UPSERT`（INSERT ON CONFLICT）を実行
   - キー: `race_id`, `ticket_type`, `horse_numbers`
   - 時系列データが必要な場合は、`ticket_counts_series`にも保存

3. **マッピング**:
   - `RaceID` → `race_id`
   - `Shikibetsu` → `ticket_type`（`'tansyo'`, `'fukusyo'`等）
   - `Umaban` / `Kumiban` → `horse_numbers`（JSONB配列）
   - `Hyosu` → `ticket_count`

4. **エラーハンドリング**:
   - `race_id`が`races`テーブルに存在しない場合: エラーとして処理
   - 票数が負の値の場合: `error_logs`に記録し、該当レコードをスキップ

### 3.8 調教記録（JV_HC_HANRO / HC, JV_WC_WOOD / WC）

**レコードID**: `HC`（坂路）、`WC`（ウッドチップ等）  
**構造体**: `JV_HC_HANRO`, `JV_WC_WOOD`  
**提供タイミング**: 毎日

**ETL設計**:

1. **対象テーブル**: `training_records`
2. **処理フロー**:
   - `training_records`テーブルに対して`UPSERT`（INSERT ON CONFLICT）を実行
   - キー: `horse_cd`, `training_date`, `training_time`, `course_type`
   - `race_id`の推定は、ETL処理後、定期バッチで実行

3. **マッピング**:
   - `KettoNum` → `horse_cd`
   - `ChokyoDate` → `training_date`
   - `ChokyoTime` → `training_time`
   - `ChokyoCenterCD` → `training_center_type`
   - `ChokyoCourseCD` → `course_type`
   - `ChokyoMuki` → `track_direction`
   - `ChokyoBaba` → `baba_condition`
   - `LapTime` → `lap_times`（JSONB配列）
   - `HaronTime4F` → `furlong_4_time`
   - `HaronTime3F` → `lap_1_time`
   - `Hyoka` → `evaluation_rank`
   - `Tanshyo` → `training_comment`
   - `source_type`: `'HANRO'`（HC）または`'WOOD'`（WC）

4. **race_idの推定**（定期バッチ）:
   - 調教日以降、最も近い同馬の出走レースIDを設定（30日以内）
   - 詳細は`05-tables-auxiliary.md`の「training_records.race_id の推定ロジック詳細」を参照

5. **エラーハンドリング**:
   - `horse_cd`が`horses`テーブルに存在しない場合: ゴーストレコードパターンにより自動生成
   - 調教タイムが異常値の場合: `error_logs`に記録しつつ、ロードを継続

### 3.9 外部データソースのスクレイピング設計

#### 3.9.1 netkeiba（コース情報）

**対象URL**: `https://www.netkeiba.com/course/{course_id}/`

**スクレイピング設計**:

1. **取得データ**:
   - 直線距離（`straight_distance`）
   - 最大高低差（`slope_max`）
   - フルゲート頭数（`full_gate`）
   - 回り方向（`rotation_direction`）

2. **処理フロー**:
   - `courses`テーブルの既存レコードに対して`UPDATE`を実行
   - キー: `course_cd`, `track_cd`, `distance`
   - DOM構造変更等でスクレイピングが失敗した場合: `error_logs`に記録しつつ、ロードを継続（Fail-Soft）

3. **スクレイピング頻度**:
   - 月次、またはコース改修時（`modification_date`が更新された場合）

4. **エラーハンドリング**:
   - DOM構造変更によるスクレイピング失敗: `error_logs`に記録し、システム全体は停止しない
   - 取得データのバリデーション: 数値範囲チェック（直線距離: 100-500m、高低差: 0-20m等）

#### 3.9.2 競馬ブック（厩舎コメント、調教評価）

**対象URL**: `https://s.keibabook.co.jp/`（レース詳細ページ）

**スクレイピング設計**:

1. **取得データ**:
   - 厩舎コメント（`stable_comment`）
   - 調教評価（`evaluation_rank`）
   - 調教コメント（`training_comment`）

2. **処理フロー**:
   - `race_entries_extra`テーブルに対して`UPSERT`を実行（キー: `race_id`, `horse_number`）
   - `training_records`テーブルに対して`UPDATE`を実行（調教評価・コメントの補完）

3. **スクレイピング頻度**:
   - レース登録時（出馬表確定後）

4. **エラーハンドリング**:
   - スクレイピング失敗: `error_logs`に記録しつつ、ロードを継続（Fail-Soft）
   - コメントの文字コード変換: Shift_JIS → UTF-8（NFKC正規化）

---

## 4. コース情報（courses）ETL設計

### 3.1 データソースと役割

| 優先度 | ソース名 | 構造体/URL | 取得データ | 役割 |
|:---:|---------|------------|-----------|------|
| **1** | **JV-Data** | **JV_CS_COURSE** | 競馬場CD, トラックCD, 距離, 改修年月日, コース説明 | **ベースレコード作成**<br>信頼性高・停止リスク低 |
| **2** | **外部データ** | netkeiba等 | 直線距離, 高低差, フルゲート | **物理定数の補完 (UPDATE)**<br>分析用付加情報 |

### 3.2 ETLフロー詳細

#### Phase 1: JV-Data ロード (必須)

システム運用における必須フェーズ。JV-Dataの提供する公式コース情報をロードする。

1. **入力**: `JV_CS_COURSE` (レコードID: CS)
2. **処理**:
    - `courses` テーブルに対して `UPSERT` (INSERT ON CONFLICT) を実行。
    - `course_cd`, `track_cd`, `distance` をキーとする。
    - `modification_date` (改修年月日), `course_description` (コース説明) を更新。
3. **完了状態**:
    - 全ての有効なコースレコードが存在する状態。
    - この時点でシステム（レース分析等）は稼働可能となる（物理定数はNULLの状態）。

#### Phase 2: 外部データ補完 (任意/ベストエフォート)

より高度な分析に必要な物理定数を外部サイトから取得し、既存レコードを更新する。

1. **入力**: Webスクレイピング (Playwright)
2. **処理**:
    - Phase 1で作成されたレコードに対し、`UPDATE` を実行。
    - 対象カラム: `straight_distance`, `slope_max`, `full_gate` 等。
3. **リスク対策 (Fail-Soft)**:
    - DOM構造変更等でスクレイピングが失敗しても、Phase 1のデータが保護されているため、システム全体は停止しない。
    - 物理定数がNULLの場合は、分析ロジック側でデフォルト値を使用するか、該当ファクターを除外して計算する。

### 3.3 JV_CS_COURSE マッピング

- **レコードID**: `CS`
- **データ区分**: `1`:新規登録, `2`:更新, `0`:削除
- **マッピング**:
  - `JyoCD` -> `course_cd`
  - `TrackCD` -> `track_cd`
  - `Kyori` -> `distance`
  - `KaishuDate` -> `modification_date` (改修後最初の開催日)
  - `CourseEx` -> `course_description` (最大6800バイト)
-

---

## 5. テーブル別ギャップ分析

### 4.1 courses（コース情報）

| 項目 | JV-Data提供 | 外部補完 | 用途 |
|------|:---:|:---:|------|
| 競馬場コード (course_cd) | ✅ JyoCD | - | PK |
| トラックコード (track_cd) | ✅ TrackCD | - | PK |
| 距離 (distance) | ✅ Kyori | - | PK |
| 改修年月日 (modification_date) | ✅ KaishuDate | - | 改修管理 |
| コース説明 (course_description) | ✅ CourseEx | - | テキスト |
| **直線距離 (straight_distance)** | ❌ | ✅ netkeiba | 分析用 |
| **最大高低差 (slope_max)** | ❌ | ✅ netkeiba | 分析用 |
| **フルゲート (full_gate)** | ❌ | ✅ netkeiba | 分析用 |
| **回り方向 (rotation_direction)** | ❌ | ✅ JRA公式 | 分析用 |

**補完優先度**: 高

### 4.2 race_entries_extra（出走馬追加情報）

-
- 項目 | JV-Data提供 | 外部補完 | 用途 |
|------|:---:|:---:|------|
| **厩舎コメント (stable_comment)** | ❌ | ✅ 競馬ブック/netkeiba | テキスト |
| **コメント出典 (stable_comment_source)** | ❌ | ✅ スクレイピング時記録 | ソース管理 |

**補完優先度**: 中（予測モデルの参考情報として有用）

### 4.3 training_records（調教記録）

| 項目 | JV-Data提供 | 外部補完 | 用途 |
|------|:---:|:---:|------|
| 血統登録番号 (horse_cd) | ✅ KettoNum | - | PK |
| 調教日 (training_date) | ✅ ChokyoDate | - | PK |
| 4Fタイム（坂路800m） | ✅ HaronTime4F | - | タイム |
| 3Fタイム（坂路600m） | ✅ HaronTime3F | - | タイム |
| **調教評価（A/B/C等）** | ❌ | ✅ 競馬ブック | 評価 |
| **調教コメント** | ❌ | ✅ 競馬ブック | 参考 |

**補完優先度**: 中

---

## 6. 外部データソース

### 5.1 netkeiba (<https://www.netkeiba.com/>)

**提供データ**:

- コース情報（直線距離、高低差等）
- 出馬表・オッズ（JV-Dataと重複）
- ユーザー予想・コメント
- 独自のスピード指数

**スクレイピング対象**:

| データ | URL例 | 頻度 | 優先度 |
|--------|------|------|:---:|
| コース情報 | `/course/{course_id}/` | 月次/改修時 | 高 |
| 馬詳細 | `/horse/{horse_cd}/` | 必要時 | 低 |

### 5.2 競馬ブック (<https://s.keibabook.co.jp/>)

**提供データ**:

- TM（トラックマン）情報・コメント
- 調教評価（ピカイチ等）
- 厩舎回り情報

---

## 7. ロード後処理（バッチ処理）

JV-Dataのロード完了後、以下の派生データ更新処理を遅延バッチで実行する。これにより、リアルタイムロード時の負荷を軽減し、システム全体のパフォーマンスを維持する。

### 6.1 pedigree_closure (血統閉包テーブル) の再構築

- **頻度**: 日次夜間バッチ、または大量の競走馬登録後 (JV_UM_UMA 更新後)
- **方法**: `refresh_pedigree_closure()` ストアドプロシージャの呼び出し
- **理由**:
  - Closure Tableの更新は再帰的処理を伴い、コストが高い。
  - 新馬登録などのトランザクションごとに更新すると、データロードのボトルネックとなるため。
  - 全件再構築（`TRUNCATE` -> `INSERT`）の方が、複雑な差分管理よりも高速かつ安全である場合が多い。

### 6.2 統計マテリアライズドビューの更新

- **頻度**: レース結果確定後 (JV_RA_RACE / JV_SE_RACE_UMA 更新後)
- **方法**: `REFRESH MATERIALIZED VIEW CONCURRENTLY` コマンド
- **対象**:
  - `mv_horse_statistics`
  - `mv_jockey_statistics`
  - `mv_trainer_statistics`
  - `mv_jockey_trainer_statistics`
  - `mv_jockey_course_statistics`

---

## 8. 変更情報の取り込みフロー (Event-Driven Updates)

JV-Dataから配信される「変更通知」を受信した際の、`race_events` へのログ記録とメインテーブル (`races`, `race_entries`) の更新ロジックを定義する。

**基本原則**:

1. **イベントログ記録 (Always Log)**: すべての変更通知を `race_events` に INSERT する。
2. **メインテーブル反映 (Apply Change)**: `races` または `race_entries` の現状ステータスを更新する。
3. **確定後の訂正 (Correction Policy)**: 既にレースが確定（着順確定）している場合でも、公式の訂正であればデータを修正し、訂正履歴を残す。

### 7.1 騎手変更 (JV_JC_INFO)

- **トリガー**: `JV_JC_INFO` (騎手変更情報) 受信
- **処理フロー**:
    1. `race_events` に `event_type = 'JOCKEY_CHANGE'` として INSERT (JSONBペイロードに変更前後の騎手コード、斤量を含める)。
    2. `race_entries` テーブルを UPDATE。

        ```sql
        UPDATE race_entries
        SET jockey_cd = [変更後騎手CD],
            impost_weight = [変更後斤量],
            updated_at = CURRENT_TIMESTAMP
        WHERE race_id = [RaceID] AND horse_number = [馬番];
        ```

### 7.2 出走取消・競走除外 (JV_AV_INFO)

- **トリガー**: `JV_AV_INFO` (出走取消・競走除外情報) 受信
- **処理フロー**:
    1. `race_events` に `event_type = 'CANCEL'` として INSERT。
    2. `race_entries` テーブルを UPDATE (論理削除状態にする)。

        ```sql
        UPDATE race_entries
        SET exception_cd = [事由区分], -- 1:取消, 2:発走除外, 3:競走除外
            is_cancelled = TRUE,
            updated_at = CURRENT_TIMESTAMP
        WHERE race_id = [RaceID] AND horse_number = [馬番];
        ```

    3. **注意**: `is_cancelled = TRUE` となってもレコードは物理削除しない（オッズ計算の分母として履歴が必要なため）。

### 7.3 天候・馬場状態変更 (JV_WE_WEATHER)

- **トリガー**: `JV_WE_WEATHER` (天候馬場状態) 受信
- **処理フロー**:
    1. `race_events` に `event_type = 'WEATHER'` として INSERT。
    2. `races` テーブルを UPDATE。

        ```sql
        UPDATE races
        SET weather_cd = [天候CD],
            track_condition_cd = [馬場状態CD],
            updated_at = CURRENT_TIMESTAMP
        WHERE race_id = [RaceID]; -- キーに注意（JV_WE_WEATHERは競馬場単位の場合があるため、該当する未発走レースを特定して更新）
        ```

### 7.4 発走時刻・コース変更 (JV_TC_INFO / JV_CC_INFO)

- **トリガー**: `JV_TC_INFO` (発走時刻変更) / `JV_CC_INFO` (コース変更) 受信
- **処理フロー**:
    1. `race_events` に `event_type = 'COURSE_CHANGE'` または `event_type = 'TIME_CHANGE'` として INSERT。
    2. `races` テーブルを UPDATE。

        ```sql
        -- 時刻変更
        UPDATE races SET start_time = [変更後時刻] WHERE race_id = [RaceID];
        
        -- コース変更（芝→ダート等）
        UPDATE races 
        SET track_cd = [変更後トラックCD], 
            distance = [変更後距離],
            course_cd_changed = TRUE -- 変更フラグ（分析用）
        WHERE race_id = [RaceID];
        ```

### 7.5 確定後のデータ訂正 (Correction Policy)

レース確定後（着順決定後）に、判定の覆りや集計ミス等でJV-Dataの再送（訂正）が行われた場合の対応。

- **検知**: `JV_RA_RACE` (レース詳細) や `JV_SE_RACE_UMA` (成績) が、既にDBに存在する状態で再度送られてきた場合。
- **アクション**:
    1. **無条件上書き**: マスタデータ（`race_entries`の着順やタイム、`payouts`の金額など）は、常に**最新の受信データで上書き**する。
    2. **履歴保持**: 重要な変更（着順の変更など）の場合、`race_events` に `event_type = 'DATA_CORRECTION'` としてログを残すことが望ましいが、実装の複雑さを避けるため、基本は「最新正（Last Write Wins）」とする。
    3. **再集計**: 過去レースのデータが訂正された場合、影響を受けるマテリアライズドビュー（`mv_horse_statistics` 等）の再計算が必要になる場合があるが、これは次回の定期バッチ（6.2節）で吸収する。

### 7.6 スナップショット生成ポリシー（リーク防止）

予測AIの学習用に、レース直前（確定前）とレース確定後の状態を`race_entry_snapshots`に保存する。これにより、確定情報で上書きされた最新テーブルを参照せず、リークのない学習データを構築できる。

**スナップショット区分**:

- `pre_race`: 発走直前状態（確定前）

**生成タイミング（トランザクション制御）**:

1. `JV_RA_RACE`/`JV_SE_RACE_UMA` 受信時に以下を1トランザクションで実施

    ```sql
    BEGIN;
    -- 1) pre_race: 上書き前の現行状態を保存
    INSERT INTO race_entry_snapshots (race_id, horse_number, snapshot_timing, snapshot_time, payload)
    SELECT 
        re.race_id, 
        re.horse_number, 
        'pre_race', 
        NOW(),
        to_jsonb(re) || jsonb_build_object('weather_cd', r.weather_cd, 'track_condition_cd', r.track_condition_cd)
    FROM race_entries re
    JOIN races r ON r.race_id = re.race_id
    WHERE re.race_id = [RaceID];
    
    -- 2) races / race_entries を確定情報で更新（既存の7.5のロジックに従う）
    -- ...
    
    -- 3) post_race: 上書き後の最終状態を保存
    INSERT INTO race_entry_snapshots (race_id, horse_number, snapshot_timing, snapshot_time, payload)
    SELECT 
        re.race_id, 
        re.horse_number, 
        'post_race', 
        NOW(),
        to_jsonb(re) || jsonb_build_object('weather_cd', r.weather_cd, 'track_condition_cd', r.track_condition_cd)
    FROM race_entries re
    JOIN races r ON r.race_id = re.race_id
    WHERE re.race_id = [RaceID];
    COMMIT;
    ```

**補足**:

- `pre_race` は「レース直前に観測可能だった最新状態」を記録（オッズ・馬体重・騎手変更等の速報反映済み、post_*列は含まれない）。
- 追加のより細かい区分（例: `morning`, `final_odds`）が必要になった場合も、`race_entry_snapshots` の `snapshot_timing` 拡張で対応可能。

### 7.7 地方・海外データの欠損対応（NAR/Overseas）

地方交流戦や海外競馬データ取り込み時は、JV-Dataのキー体系や補助データ（HC/WCの調教等）に欠損が生じる。以下の方針でNULL許容・緩和運用を行う。

- **所属・トレセン区分**:
  - `belonging_cd` は 1:関東, 2:関西, 3:地方, 4:外国 を採用（NULL許容）。
  - `training_center_type`（調教レコード）や `tresen_kubun_cd`（将来拡張）はNULL許容。NAR/海外は未設定でよい。
- **マスタ結合の緩和**:
  - `jockeys`, `trainers`, `owners`, `horses` のFKは基本ガイドライン上「参照用」であり、欠損時は**Ghost Record**（is_stub=TRUE）を許容して先行ロードを行う。
  - 記録整合性は後続のマスタロードで解決する（Last Write Wins）。
- **調教データ欠損**:
  - `training_records` の `race_id` は任意（NULL許容）。NAR/海外では紐付け不可やデータ未提供を許容する。
  - HC/WCが未提供の開催では調教行を作成しない（NULL/未存在を正とする）。
- **コース・コード拡張**:
  - `code_masters` に地方・海外の競馬場コードを追加する（別章）。未知コードは受け取り、画面表示はコード値そのままをフォールバック。
- **ETLエラー処理**:
  - 欠損・未知コードは `error_logs` に記録しつつ、ロードは継続（Fail-Soft）。致命的エラーのみ中断。

### 7.8 文字コード変換・正規化ポリシー（Shift_JIS → UTF-8）

JV-Dataは `Encoding.GetEncoding("Shift_JIS")`（CP932/Windows-31J）で提供される。PostgreSQLはUTF-8運用のため、ETLで以下の変換と正規化を行う。

- **入力デコード**:
  - 受信バイト列をCP932として厳密デコード（不正シーケンスは代替文字に置換し、`error_logs` に記録）。
- **Unicode正規化**:
  - 文字列はUnicode NFKCで正規化（半角カナ→全角、丸数字・括弧付き記号・互換文字を正規形へ）。
  - 例: 「ﾊﾝｼﾝ」「㈱」「①」等はNFKCで正規形に統一。
- **機種依存文字の扱い**:
  - Unicodeに定義済みの記号（例: ㈱ U+3231）はそのまま保存可能。検索の互換性確保のため、正規化後の文字列を保存し、原文はログ（`race_events.payload` など）に保持。
- **長さ制約の遵守**:
  - JV-Dataの「36バイト」等の制約はSJIS基準であるため、保存時はUTF-8の文字数で制約を適用（超過時はグラフェム境界で安全に切り詰め、`error_logs` に記録）。
- **クライアント設定**:
  - DB接続は `client_encoding = 'UTF8'` を徹底。アプリケーション層でCP932→UTF-8変換を完了してからINSERT/UPDATEする。
- **検索互換性**:
  - `LIKE` 検索等で不都合が出ないよう、正規化ポリシー（NFKC）を徹底する。

---

## 9. データ整合性チェックと品質管理 (Data Integrity)

ETL処理とは非同期で実行される、データ品質監視の仕組みを定義する。

### 8.1 自動整合性チェッククエリ (Health Check)

以下のチェックを日次バッチ（ETL完了後）で実行し、異常があれば `error_logs` に記録または管理者に通知する。

1. **レコード数整合性**:
    - `races` と `race_entries` の関係チェック（出走馬が0頭のレースがないか）。
2. **マスタ参照整合性**:
    - `race_entries` の `horse_cd` が `horses` テーブルに存在するか（Ghost Recordの割合監視）。
3. **論理整合性**:
    - `post_final_position`（着順）の重複チェック（同着以外）。
    - `payoff`（払戻金）と `odds`（オッズ）の乖離チェック（計算値と実測値の大幅なズレ）。

```sql
-- 例: 出走馬が登録されていないレースを検出
SELECT r.race_id, r.date
FROM races r
LEFT JOIN race_entries re ON r.race_id = re.race_id
WHERE re.race_id IS NULL AND r.date < CURRENT_DATE;
```

### 8.2 データ品質モニタリング (Data Quality)

- **Ghost Record監視**:
  - 作成から一定期間（例: 7日）経過しても `is_stub=TRUE` のままのレコードを検出し、マスタ取り込み漏れ警告を発する。
- **欠損値率**:
  - 主要カラム（タイム、着順）のNULL率を監視。

---

## 10. エラーハンドリングとリトライ戦略

### 10.1 エラー分類と対応方針

ETL処理中に発生するエラーを以下の4種類に分類し、それぞれに適切な対応方針を定義する。

| エラー種別 | 例 | 対応方針 | リトライ | ログレベル |
| :--- | :--- | :--- | :--- | :--- |
| **Transient Error** | ネットワークタイムアウト、DB接続断 | 指数バックオフでリトライ | **Yes** (3回) | WARNING |
| **Data Validation Error** | 型不整合、制約違反（NOT NULL）、範囲外値 | `error_logs` に記録し、該当レコードのみスキップ | **No** | ERROR |
| **Logic Error** | コードバグ、想定外のデータ構造 | `error_logs` に記録し、プロセス停止（要修正） | **No** | CRITICAL |
| **Dependency Error** | 必須マスタ未存在（FK違反） | Ghost Recordを作成して続行、または `error_logs` 記録 | **No** | WARNING |

### 10.2 エラー処理フロー

ETL処理中にエラーが発生した場合、以下のフローに従って処理する。

#### 10.2.1 エラー発生時の処理手順

1. **エラー検出**: エラーが発生した場合、エラー種別を判定
2. **エラーログ記録**: `error_logs`テーブルに以下の情報を記録
   - `process_name`: プロセス名（例: 'JV_Import_RA', 'Scraper_Netkeiba'）
   - `error_type`: エラー種別（'Validation', 'ForeignKey', 'Parse', 'BusinessLogic'等）
   - `severity_level`: 重要度（'INFO', 'WARNING', 'ERROR', 'CRITICAL'）
   - `error_message`: エラーメッセージ
   - `source_table`: 対象テーブル名
   - `source_record_id`: 対象レコードID（複合キーの場合はJSON形式）
   - `error_data`: エラーに関連するデータペイロード（JSONB形式）
3. **対応方針の実行**: エラー種別に応じた対応方針を実行
4. **処理継続**: Fail-Soft設計により、エラーが発生しても処理を継続（Logic Errorを除く）

#### 10.2.2 エラー種別別の詳細処理

##### Transient Error（一時的エラー）

**特徴**: ネットワークタイムアウト、DB接続断など、一時的な問題によるエラー

**処理フロー**:

1. エラー検出
2. 指数バックオフでリトライ（最大3回）
3. リトライ成功: 処理継続
4. リトライ失敗: `error_logs`に記録し、該当レコードをスキップ

**実装例**:

```python
# Pythonでの実装例
import time
from functools import wraps

def retry_with_backoff(max_retries=3, base_delay=1.0):
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            for attempt in range(max_retries):
                try:
                    return func(*args, **kwargs)
                except (ConnectionError, TimeoutError) as e:
                    if attempt == max_retries - 1:
                        # 最終リトライ失敗時はエラーログに記録
                        log_error('Transient Error', str(e), severity='ERROR')
                        raise
                    delay = base_delay * (2 ** attempt)
                    time.sleep(delay)
            return None
        return wrapper
    return decorator
```

##### Data Validation Error（データ検証エラー）

**特徴**: 型不整合、制約違反（NOT NULL）、範囲外値など、データ形式の問題によるエラー

**処理フロー**:

1. エラー検出
2. `error_logs`に記録（`severity_level='ERROR'`）
3. 該当レコードをスキップ
4. 処理継続（Fail-Soft設計）

**記録する情報**:

- `error_type`: 'Validation'
- `error_message`: 具体的な検証エラー内容（例: "horse_number out of range: 19")
- `error_data`: 検証に失敗したデータのJSONBペイロード
- `source_record_id`: 対象レコードID

**実装例**:

```python
# Pythonでの実装例
def validate_race_entry(data):
    """race_entriesデータの検証"""
    errors = []
    
    # 馬番の範囲チェック
    if 'horse_number' in data:
        if not (1 <= data['horse_number'] <= 18):
            errors.append({
                'field': 'horse_number',
                'value': data['horse_number'],
                'message': 'horse_number out of range: must be 1-18'
            })
    
    # 必須項目のNULLチェック
    required_fields = ['race_id', 'horse_cd', 'race_date']
    for field in required_fields:
        if field not in data or data[field] is None:
            errors.append({
                'field': field,
                'value': None,
                'message': f'{field} is required but NULL'
            })
    
    if errors:
        # エラーログに記録
        log_error('Validation', errors, severity='ERROR', 
                 source_table='race_entries', source_record_id=data.get('race_id'))
        return False
    
    return True
```

##### Logic Error（ロジックエラー）

**特徴**: コードバグ、想定外のデータ構造など、プログラムの問題によるエラー

**処理フロー**:

1. エラー検出
2. `error_logs`に記録（`severity_level='CRITICAL'`）
3. **プロセス停止**（データ整合性を保つため）
4. 管理者に通知

**記録する情報**:

- `error_type`: 'Logic'
- `error_message`: エラーメッセージ
- `stack_trace`: スタックトレース（例外発生時）
- `error_data`: エラーに関連するデータのJSONBペイロード

**実装例**:

```python
# Pythonでの実装例
def process_race_data(data):
    """レースデータの処理"""
    try:
        # データ処理
        result = transform_data(data)
        return result
    except Exception as e:
        # ロジックエラーとして記録
        log_error('Logic', str(e), severity='CRITICAL',
                 stack_trace=traceback.format_exc(),
                 error_data=data)
        # プロセス停止
        raise
```

##### Dependency Error（依存関係エラー）

**特徴**: 必須マスタ未存在（FK違反）など、データ依存関係の問題によるエラー

**処理フロー**:

1. エラー検出
2. Ghost Recordを作成（必要に応じて）
3. `error_logs`に記録（`severity_level='WARNING'`）
4. 処理継続（Fail-Soft設計）

**記録する情報**:

- `error_type`: 'ForeignKey'
- `error_message`: 依存関係エラーの内容（例: "jockey_cd '12345' not found in jockeys table")
- `error_data`: エラーに関連するデータのJSONBペイロード

**実装例**:

```python
# Pythonでの実装例
def ensure_jockey_exists(jockey_cd):
    """騎手マスタの存在確認（Ghost Record作成）"""
    if not jockey_exists(jockey_cd):
        # Ghost Recordを作成
        create_ghost_jockey(jockey_cd)
        # エラーログに記録（WARNING）
        log_error('ForeignKey', f'jockey_cd {jockey_cd} not found, created ghost record',
                 severity='WARNING', source_table='jockeys', source_record_id=jockey_cd)
```

### 10.3 エラーログの記録方法

`error_logs`テーブルへの記録は、以下の形式で実施する。

```sql
-- エラーログ記録の例
INSERT INTO error_logs (
    process_name,
    error_type,
    severity_level,
    error_message,
    source_table,
    source_record_id,
    error_data,
    occurred_at
) VALUES (
    'JV_Import_RA',
    'Validation',
    'ERROR',
    'horse_number out of range: 19',
    'race_entries',
    '{"race_id": "202606010812", "horse_number": 19}',
    '{"race_id": "202606010812", "horse_cd": "1234567890", "horse_number": 19, "jockey_cd": "12345"}'::jsonb,
    NOW()
);
```

### 10.4 エラー率の監視とアラート

エラー率が閾値を超えた場合、アラートを発報する。

**エラー率の計算**:

```sql
-- エラー率の計算（日次）
SELECT 
    DATE(occurred_at) AS error_date,
    process_name,
    error_type,
    COUNT(*) AS error_count,
    -- 全処理件数（ETL処理ログから取得、仮想）
    (SELECT COUNT(*) FROM etl_logs WHERE DATE(created_at) = DATE(error_logs.occurred_at)) AS total_processed,
    -- エラー率
    COUNT(*)::NUMERIC / NULLIF(
        (SELECT COUNT(*) FROM etl_logs WHERE DATE(created_at) = DATE(error_logs.occurred_at)),
        0
    ) * 100 AS error_rate
FROM error_logs
WHERE occurred_at >= CURRENT_DATE - INTERVAL '7 days'
  AND severity_level IN ('ERROR', 'CRITICAL')
GROUP BY DATE(occurred_at), process_name, error_type
HAVING COUNT(*)::NUMERIC / NULLIF(
    (SELECT COUNT(*) FROM etl_logs WHERE DATE(created_at) = DATE(error_logs.occurred_at)),
    0
) * 100 > 1.0  -- エラー率が1.0%を超えた場合
ORDER BY error_rate DESC;
```

**アラート基準**:

- **WARNING**: エラー率が0.5%を超えた場合
- **ERROR**: エラー率が1.0%を超えた場合
- **CRITICAL**: エラー率が5.0%を超えた場合、またはLogic Errorが発生した場合

### 10.5 リカバリフロー

エラーが発生した場合、以下のフローでリカバリを実施する。

1. **スキップ記録**: バリデーションエラー等のレコードは `error_logs` にJSONペイロードごと保存
2. **修正**: 管理者がログを確認し、データ修正またはプログラム修正を実施
3. **再取り込み (Replay)**: `error_logs` のJSONペイロードを使用して、修正後のロジックで再INSERTを試行するツールを用意する

**再取り込みツールの実装例**:

```python
# Pythonでの実装例
def replay_failed_records(error_log_ids):
    """失敗したレコードの再取り込み"""
    for error_log_id in error_log_ids:
        error_log = get_error_log(error_log_id)
        
        # エラーログからデータを復元
        data = error_log['error_data']
        
        # 修正後のロジックで再INSERT
        try:
            insert_race_entry(data)
            # 成功時はエラーログを解決済みにマーク
            mark_error_log_resolved(error_log_id)
        except Exception as e:
            # 再失敗時は新しいエラーログを作成
            log_error('Replay', str(e), severity='ERROR',
                     source_table=error_log['source_table'],
                     source_record_id=error_log['source_record_id'],
                     error_data=data)
```

### 10.6 エラーハンドリングのベストプラクティス

1. **Fail-Soft設計**: エラーが発生しても、システム全体は停止しない
2. **詳細なログ記録**: エラーに関連するデータをJSONB形式で記録し、後で再取り込み可能にする
3. **エラー率の監視**: 定期的にエラー率を監視し、閾値を超えた場合にアラートを発報
4. **再取り込み機能**: エラーログからデータを復元し、修正後のロジックで再取り込み可能にする
5. **Ghost Recordの活用**: 依存関係エラーに対しては、Ghost Recordを作成して処理を継続

---

## 11. データ移行手順 (Migration)

JV-Dataの初期ロードおよび旧システムからの移行ステップ。

### Step 1: 初期マスタロード

1. **JV_UM_UMA (競走馬)**: 過去全期間をロード。
2. **JV_KS_KISYU (騎手)** / **JV_CH_CHOKYOSI (調教師)**: 過去全期間をロード。
3. **JV_CS_COURSE (コース)**: コースマスタを構築。

### Step 2: レースデータロード (年次並列処理)

1. **JV_RA_RACE (レース詳細)** と **JV_SE_RACE_UMA (馬毎レース)** を年単位で並列ロード。
2. 外部キー制約エラーを回避するため、関連マスタ（生産者、馬主）は随時Ghost Recordとして生成するか、事前にロードしておく。

### Step 3: オッズ・票数ロード (高負荷処理)

1. **JV_O1** 等のオッズデータはデータ量が膨大なため、直近データ（ホットデータ）を優先してロード。
2. 過去データはバックグラウンドで低優先度でロード。

### Step 4: 整合性検証

1. ロード完了後、`8.1 自動整合性チェッククエリ` を実行し、データの完全性を検証する。

- 検索は正規化済みの文字列を対象とし、必要に応じて `pg_trgm` を用いたインデックスで部分一致を高速化（詳細は 09-queries-views.md に記載予定）。

---

## 12. JV-Data仕様書との詳細対応

### 12.1 jv_data_mapping.csvの拡張

`jv_data_mapping.csv`は、JV-Data構造体とデータベースフィールドの対応を管理するマッピングファイルである。

**拡張内容**:

1. **JV-Data仕様書の詳細項目との対応**:
   - `materials/JVData_Specifications_format.csv`を参照し、各フィールドのデータ型、文字列長、数値範囲を追加
   - `materials/JVData_Specifications_class.csv`を参照し、各フィールドのクラス分類を追加

2. **必須項目・任意項目の識別**:
   - JV-Data仕様書に基づき、必須項目（NOT NULL）と任意項目（NULL許容）を識別
   - データベーステーブル定義の`NOT NULL`制約と整合性を確認

3. **データ型の対応**:
   - JV-Dataのデータ型（文字列長、数値範囲等）とデータベースのデータ型の対応を明確化
   - 例: JV-Dataの「36バイト（Shift_JIS）」→ データベースの「VARCHAR(36)（UTF-8）」

**マッピングファイルの拡張例**:

```csv
Table Name,Column Name,JV-Data Structure,JV-Data Member,Description/Notes,Data Type,Max Length,Nullable,JV-Data Code
races,race_id,JV_RA_RACE,id,Derived from Year + MonthDay + JyoCD + Kaiji + Nichiji + RaceNum (YYYYKKJJRRNN),VARCHAR,12,NOT NULL,
races,date,JV_RA_RACE,KaisaiNengappi,レース開催日,DATE,,NOT NULL,
races,course_cd,JV_RA_RACE,JyoCD,競馬場コード,VARCHAR,2,NOT NULL,Code 2000
races,grade_cd,JV_RA_RACE,GradeCD,グレードコード,VARCHAR,1,NULL,Code 2003
race_entries,horse_cd,JV_SE_RACE_UMA,KettoNum,血統登録番号,VARCHAR,10,NOT NULL,
race_entries,jockey_cd,JV_SE_RACE_UMA,KisyuCode,騎手コード,VARCHAR,5,NULL,
race_entries,post_final_position,JV_SE_RACE_UMA,KakuteiJyuni,確定着順,INTEGER,,NULL,
```

**使用手順**:

1. **ETL開発時**: `jv_data_mapping.csv`を参照し、JV-Data構造体からデータベースフィールドへのマッピングを実装
2. **データ検証時**: JV-Data仕様書と`jv_data_mapping.csv`を照合し、マッピングの整合性を確認
3. **仕様変更時**: JV-Data仕様書の変更に合わせて、`jv_data_mapping.csv`を更新

### 12.2 データ型の対応関係

JV-Dataのデータ型とデータベースのデータ型の対応関係を以下に示す。

| JV-Data型 | データベース型 | 変換ルール | 例 |
|-----------|--------------|----------|-----|
| 文字列（バイト長指定、Shift_JIS） | VARCHAR(n) | UTF-8の文字数で制約（バイト長÷2程度を目安） | 36バイト → VARCHAR(36) |
| 数値（整数） | INTEGER / BIGINT | そのまま | 距離: INTEGER |
| 数値（小数） | DECIMAL(精度, スケール) | そのまま | オッズ: DECIMAL(12, 2) |
| 日付（YYYYMMDD） | DATE | 文字列からDATE型に変換 | '20260128' → DATE '2026-01-28' |
| 時刻（HHMM） | VARCHAR(4) / TIME | 元データ保持用はVARCHAR、分析用はTIME | '1530' → VARCHAR(4) または TIME '15:30:00' |
| 配列 | JSONB / NUMERIC[] | 配列データはJSONB、数値配列はNUMERIC[] | ラップタイム: NUMERIC[] |

**文字コード変換の注意事項**:

- JV-DataはShift_JIS（CP932）で提供される
- データベースはUTF-8で運用
- ETL処理時に、Shift_JIS → UTF-8への変換とNFKC正規化を実施
- 文字列長の制約は、UTF-8の文字数で適用（JV-Dataのバイト長とは異なる）

### 12.3 必須項目・任意項目の識別

JV-Data仕様書に基づき、必須項目と任意項目を識別する。

**必須項目の判定基準**:

1. JV-Data仕様書で「必須」と明記されている項目
2. 主キー、外部キー相当の項目
3. レース識別に必要な項目（`race_id`, `date`, `course_cd`等）

**任意項目の判定基準**:

1. JV-Data仕様書で「任意」と明記されている項目
2. 事後情報（`post_`プレフィックス付きフィールド）
3. 地方・海外競馬で欠損する可能性がある項目

**データベーステーブル定義との整合性確認**:

```sql
-- 必須項目の整合性確認例
-- racesテーブルの必須項目がNULLでないことを確認
SELECT 
    COUNT(*) AS total_records,
    COUNT(race_id) AS race_id_count,
    COUNT(date) AS date_count,
    COUNT(course_cd) AS course_cd_count,
    -- NULLでない必須項目の割合
    (COUNT(race_id) + COUNT(date) + COUNT(course_cd))::DECIMAL / (COUNT(*) * 3) * 100 AS completeness_rate
FROM races;
```

---

## 13. コード体系の完全性確認
