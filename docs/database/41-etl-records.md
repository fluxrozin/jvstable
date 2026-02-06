# レコード種別別ETL設計詳細

JV-Dataの各レコード種別に対するETL処理の詳細を定義する。マッピング、処理フロー、冗長フィールドの同期方法を網羅する。

---

## 目次

1. [レース詳細（RA）](#1-レース詳細ra)
2. [馬毎レース情報（SE）](#2-馬毎レース情報se)
3. [オッズ情報（O1-O6）](#3-オッズ情報o1-o6)
4. [払戻金情報（HR）](#4-払戻金情報hr)
5. [票数情報（H1, H6）](#5-票数情報h1-h6)
6. [調教記録（HC, WC）](#6-調教記録hc-wc)
7. [コース情報（CS）](#7-コース情報cs)
8. [レコードマスタ（RC）](#8-レコードマスタrc)
9. [繁殖馬マスタ（HN）](#9-繁殖馬マスタhn)
10. [変更情報の取り込みフロー](#10-変更情報の取り込みフロー)
11. [スナップショット生成ポリシー](#11-スナップショット生成ポリシー)
12. [地方・海外データの欠損対応](#12-地方海外データの欠損対応)

---

## 1. レース詳細（RA）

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
   - `Kaiji` → `round_number`
   - `Nichiji` → `day_number`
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

---

## 2. 馬毎レース情報（SE）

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
   - `Fukusyoku` → `clothing_info`
   - `Futan` → `impost_weight`
   - `Odds` → `odds`
   - `Ninki` → `popularity`
   - `KakuteiJyuni` → `post_final_position`（事後情報）
   - `Time` → `post_time`（事後情報）

   **注意**: 以下のフィールドはJV-Dataの`JV_SE_RACE_UMA`には含まれていないため、別途取得が必要：
   - `jockey_name`: `jockeys.jockey_name`から取得（冗長化フィールド）
   - `trainer_name`: `trainers.trainer_name`から取得（冗長化フィールド）
   - `owner_cd`: `owner_name`から逆引き、または`JV_BN_BANUSI`から取得（冗長化フィールド）

4. **冗長フィールドの同期**:
   - `race_date`: `races.date`から取得（必須）
   - `jockey_name`: `jockeys.jockey_name`から取得（スナップショット）
   - `trainer_name`: `trainers.trainer_name`から取得（スナップショット）
   - `owner_cd`: `owner_name`から逆引き、または`JV_BN_BANUSI`（馬主マスタ）から取得
   - `breed_cd`: `horses.breed_cd`から取得（スナップショット）
   - `course_cd`, `track_cd`, `distance`, `track_condition_cd`: `races`テーブルから取得

---

## 3. オッズ情報（O1-O6）

**レコードID**: `O1`（単複）、`O2`（馬連）、`O3`（ワイド）、`O4`（馬単）、`O5`（3連複）、`O6`（3連単）  
**提供タイミング**: 発売中（速報系）  
**投入方針**: **odds** には単勝・複勝・枠連・馬連・ワイド・馬単の**確定値（事後情報）**を格納する。**O1** は時系列を `odds_win_history` に、単複枠の確定値を `odds` に投入。**O2〜O4** は馬連・ワイド・馬単の確定値を `odds` に投入。**O5/O6** はパースせず読み飛ばす（DB に投入しない）。

**ETL設計**:

1. **対象テーブル**:
   - `odds`（最新値）
   - `odds_win_history`（単勝オッズのみ時系列データ）

2. **処理フロー**:
   - `odds`テーブルに対して`UPSERT`（INSERT ON CONFLICT）を実行
   - キー: `race_id`, `odds_type`, `horse_numbers`
   - 単勝・複勝・枠連の確定値（`O1`）を **odds** に、単勝の時系列を **odds_win_history** に保存。馬連・ワイド・馬単の確定値（O2〜O4）を **odds** に保存

3. **マッピング**:
   - `RaceID` → `race_id`
   - レコードIDから`odds_type`を決定（`O1` → `'win'`, `'place'`, `'quinella_bracket'`、`O2` → `'quinella'`、`O3` → `'wide'`、`O4` → `'exacta'` 等）
   - `Umaban` / `Kumiban` → `horse_numbers`（JSONB配列）
   - `Odds` → `odds_value`
   - `Ninki` → `popularity`

---

## 4. 払戻金情報（HR）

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
   - 券種から`payout_type`を決定（`Tansyo` → `'win'`, `Fukusyo` → `'place'`等）
   - `Umaban` / `Kumiban` → `horse_numbers`（JSONB配列）
   - `Pay` → `payout_amount`
   - `Ninki` → `popularity`

---

## 5. 票数情報（H1, H6）

**レコードID**: `H1`（単勝・複勝）、`H6`（3連単・**ローダーで投入しない**）  
**提供タイミング**: 確定後

**ETL設計**:

1. **対象テーブル**:
   - `ticket_counts`（H1 のみ投入。H6 はパースせず読み飛ばす）

2. **処理フロー**:
   - H1 のみ `ticket_counts` に UPSERT（INSERT ON CONFLICT）。H6 は先頭 2 バイトでスキップ。
   - キー: `race_id`, `ticket_type`, `horse_numbers`

3. **マッピング**:
   - `RaceID` → `race_id`
   - `Shikibetsu` → `ticket_type`（`'win'`, `'place'`等）
   - `Umaban` / `Kumiban` → `horse_numbers`（JSONB配列）
   - `Hyosu` → `ticket_count`

---

## 6. 調教記録（HC, WC）

**レコードID**: `HC`（坂路）、`WC`（ウッドチップ等）  
**提供タイミング**: 毎日

**注意**: HC/WC（調教データ）はデータ量が莫大なため、現状ではロードをスキップしている。以下のETL設計は将来の実装に備えたものである。

**ETL設計**（将来実装用）:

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
   - `ChokyoBaba` → `track_condition`（調教馬場状態）
   - `LapTime` → `lap_times`（JSONB配列）
   - `HaronTime4F` → `furlong_4_time`
   - `HaronTime3F` → `lap_1_time`
   - `Hyoka` → `evaluation_rank`
   - `Tanshyo` → `training_comment`
   - `source_type`: `'HANRO'`（HC）または`'WOOD'`（WC）

---

## 7. コース情報（CS）

### データソースと役割

| 優先度 | ソース名 | 構造体/URL | 取得データ | 役割 |
|:---:|---------|------------|-----------|------|
| **1** | **JV-Data** | **JV_CS_COURSE** | 競馬場CD, トラックCD, 距離, 改修年月日, コース説明 | **ベースレコード作成**（信頼性高・停止リスク低） |
| **2** | **外部データ** | netkeiba等 | 直線距離, 高低差, フルゲート | **物理定数の補完 (UPDATE)**（分析用付加情報） |

### ETLフロー詳細

#### Phase 1: JV-Data ロード (必須)

1. **入力**: `JV_CS_COURSE` (レコードID: CS)
2. **処理**:
    - `courses` テーブルに対して `UPSERT` (INSERT ON CONFLICT) を実行
    - `course_cd`, `track_cd`, `distance` をキーとする
    - `modification_date` (改修年月日), `course_description` (コース説明) を更新
3. **完了状態**:
    - 全ての有効なコースレコードが存在する状態
    - この時点でシステム（レース分析等）は稼働可能となる（物理定数はNULLの状態）

#### Phase 2: 外部データ補完 (任意/ベストエフォート)

より高度な分析に必要な物理定数を外部サイトから取得し、既存レコードを更新する。

1. **入力**: Webスクレイピング (Playwright)
2. **処理**:
    - Phase 1で作成されたレコードに対し、`UPDATE` を実行
    - 対象カラム: `straight_distance`, `slope_max`, `full_gate` 等
3. **リスク対策 (Fail-Soft)**:
    - DOM構造変更等でスクレイピングが失敗しても、Phase 1のデータが保護されているため、システム全体は停止しない

### JV_CS_COURSE マッピング

- **レコードID**: `CS`
- **データ区分**: `1`:新規登録, `2`:更新, `0`:削除
- **マッピング**:
  - `JyoCD` → `course_cd`
  - `TrackCD` → `track_cd`
  - `Kyori` → `distance`
  - `KaishuDate` → `modification_date` (改修後最初の開催日)
  - `CourseEx` → `course_description` (最大6800バイト)

---

## 8. レコードマスタ（RC）

**レコードID**: `RC`  
**構造体**: `JV_RC_RECORD`  
**データ種別**: DIFF / DIFN（蓄積系ソフト用蓄積情報）。セットアップ時は「1986年以降のコースレコード履歴、2003年以降のG1レコード履歴」。

**ETL設計**:

1. **対象テーブル**: `course_records`
2. **処理フロー**:
   - phase=masters で DIFF/DIFN を開いた際に RC レコードをパースし、`course_records` に UPSERT する
   - キー: `(course_cd, track_cd, distance, record_type)`
   - 他マスタと同様に **バッチ 200 件で UPSERT**、**1000 件ごとにコミット**（DB ボトルネック軽減）
3. **マッピング**:
   - RACE_ID（オフセット13, 16バイト）内の `JyoCD` → `course_cd`
   - `Kyori` → `distance`
   - `TrackCD` → `track_cd`
   - `RecKubun` → `record_type`（1:基準タイム, 2:コースレコードのみ投入。3:参考・4:備考はスキップ）
   - `RecTime` → `record_time`
   - RACE_ID から `set_race_id`, `set_date` を生成
4. **データ区分**: `0`（該当レコード削除）の場合はスキップする。

---

## 9. 繁殖馬マスタ（HN）

**レコードID**: `HN`  
**構造体**: `JV_HN_HANSYOKU`（繁殖馬マスタ、251バイト）  
**提供タイミング**: 随時（データ種別 BLDN ストリーム）

**ETL設計**:

1. **対象テーブル**: `breeding_horses`
2. **処理フロー**:
   - phase=pedigree で BLDN ストリームを取得した際に HN レコードをパースし、`breeding_horses` に UPSERT する
   - キー: `breeding_reg_no`（繁殖登録番号）
   - 血統閉包（`pedigree_closure`）の 4・5 代拡張に使用する。`refresh_pedigree_closure` 実行前に BLDN を流すと曾祖父母以降の世代が補完される
3. **マッピング**:
   - 繁殖登録番号（項番4）→ `breeding_reg_no`
   - 血統登録番号（KettoNum）→ `horse_cd`（horses.horse_cd に対応。外国繁殖馬等は NULL）
   - 馬名 → `horse_name`
   - 父馬繁殖登録番号（項番18）→ `sire_breeding_reg_no`
   - 母馬繁殖登録番号（項番19）→ `dam_breeding_reg_no`

**注意**: HN は masters フェーズでは処理しない。`load-data --phase pedigree` で BLDN を取得し、HN のみを `breeding_horses` に投入する。

---

## 10. 変更情報の取り込みフロー

JV-Dataから配信される「変更通知」を受信した際の、`race_events` へのログ記録とメインテーブル (`races`, `race_entries`) の更新ロジックを定義する。

**基本原則**:

1. **イベントログ記録 (Always Log)**: すべての変更通知を `race_events` に INSERT する
2. **メインテーブル反映 (Apply Change)**: `races` または `race_entries` の現状ステータスを更新する
3. **確定後の訂正 (Correction Policy)**: 既にレースが確定（着順確定）している場合でも、公式の訂正であればデータを修正し、訂正履歴を残す

### 騎手変更 (JV_JC_INFO)

```sql
UPDATE race_entries
SET jockey_cd = [変更後騎手CD],
    impost_weight = [変更後斤量],
    updated_at = CURRENT_TIMESTAMP
WHERE race_id = [RaceID] AND horse_number = [馬番];
```

### 出走取消・競走除外 (JV_AV_INFO)

```sql
UPDATE race_entries
SET exception_cd = [事由区分],
    is_cancelled = TRUE,
    updated_at = CURRENT_TIMESTAMP
WHERE race_id = [RaceID] AND horse_number = [馬番];
```

`is_cancelled = TRUE` となってもレコードは物理削除しない（オッズ計算の分母として履歴が必要なため）。

### 天候・馬場状態変更 (JV_WE_WEATHER)

```sql
UPDATE races
SET weather_cd = [天候CD],
    track_condition_cd = [馬場状態CD],
    updated_at = CURRENT_TIMESTAMP
WHERE race_id = [RaceID];
```

### 発走時刻・コース変更 (JV_TC_INFO / JV_CC_INFO)

```sql
-- 時刻変更
UPDATE races SET start_time = [変更後時刻] WHERE race_id = [RaceID];

-- コース変更（芝→ダート等）
UPDATE races 
SET track_cd = [変更後トラックCD], 
    distance = [変更後距離]
WHERE race_id = [RaceID];
```

---

## 11. スナップショット生成ポリシー

予測AIの学習用に、レース直前（確定前）とレース確定後の状態を`race_entry_snapshots`に保存する。

**スナップショット区分**:

- `pre_race`: 発走直前状態（確定前）
- `post_race`: 確定後状態

**生成タイミング（トランザクション制御）**:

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

-- 2) races / race_entries を確定情報で更新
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

---

## 12. 地方・海外データの欠損対応

地方交流戦や海外競馬データ取り込み時は、JV-Dataのキー体系や補助データに欠損が生じる。以下の方針でNULL許容・緩和運用を行う。

- **所属・トレセン区分**:
  - `belonging_cd` は 1:関東, 2:関西, 3:地方, 4:外国 を採用（NULL許容）
  - `training_center_type`はNULL許容。NAR/海外は未設定でよい
- **マスタ結合の緩和**:
  - `jockeys`, `trainers`, `owners`, `horses` のFKは基本ガイドライン上「参照用」であり、欠損時は**Ghost Record**（is_stub=TRUE）を許容して先行ロードを行う
  - 記録整合性は後続のマスタロードで解決する（Last Write Wins）
- **調教データ欠損**:
  - `training_records` の `race_id` は任意（NULL許容）。NAR/海外では紐付け不可やデータ未提供を許容する
- **コード・コード拡張**:
  - `code_masters` に地方・海外の競馬場コードを追加する。未知コードは受け取り、画面表示はコード値そのままをフォールバックする
- **ETLエラー処理**:
  - 欠損・未知コードは `error_logs` に記録しつつ、ロードは継続（Fail-Soft）。致命的エラーのみ中断

---

## 関連ドキュメント

- [40-etl-overview.md](40-etl-overview.md): ETL概要・設計原則・トランザクション管理
- [42-etl-encoding.md](42-etl-encoding.md): 文字コード変換・正規化
- [20-relationships.md](20-relationships.md): ゴーストレコードパターン
