# ETL戦略

JV-Dataを正本（Primary Source）とし、外部データで補完するETL設計を定義する。速報系データのリアルタイム更新、マスタデータの整合性維持、エラーハンドリングを網羅する。

---

## 目次

1. [概要](#1-概要)
2. [JV-Data提供データの全体像](#2-jv-data提供データの全体像)
   - [2.6 テーブル別・提供タイミングとカラム投入（null になる理由）](#26-テーブル別提供タイミングとカラム投入null-になる理由)
3. [レコード種別別ETL設計詳細](#3-レコード種別別etl設計詳細)
4. [コース情報ETL設計](#4-コース情報etl設計)
5. [テーブル別ギャップ分析](#5-テーブル別ギャップ分析)
6. [外部データソース](#6-外部データソース)
7. [ロード後処理（バッチ処理）](#7-ロード後処理バッチ処理)
8. [変更情報の取り込みフロー](#8-変更情報の取り込みフローevent-driven-updates)
9. [データ整合性チェックと品質管理](#9-データ整合性チェックと品質管理)
10. [エラーハンドリングとリトライ戦略](#10-エラーハンドリングとリトライ戦略)
11. [データ移行手順](#11-データ移行手順)
12. [JV-Data仕様書との詳細対応](#12-jv-data仕様書との詳細対応)

**カラム取得状況の確認**: 設計書の全テーブル・全カラムが現行 ETL で取得・投入されているかは [etl-column-gap.md](etl-column-gap.md)（ETL カラム取得ギャップ分析）を参照すること。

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
| O5 | オッズ5 | JV_O5_ODDS_SANREN | 発売中 | 3連複オッズ（**ローダーで投入しない**） |
| O6 | オッズ6 | JV_O6_ODDS_SANRENTAN | 発売中 | 3連単オッズ（**ローダーで投入しない**） |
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
| WF | 重勝式(WIN5) | JV_WF_INFO | WIN5確定時 | WIN5情報（**対象外**: 本プロジェクトでは取得しない） |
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

### 2.3 データ更新ルール

**原則: 最新の情報で上書き更新（Overwrite）する**

JV-Dataは、同一のレースに対して時間の経過とともに複数のレコード（速報系、確定系）を提供するため、最新の情報で上書き更新する方針を採用する。

### 2.4 トランザクション管理

データの整合性を保つため、特に`races`と`race_entries`の同時更新時は、必ずトランザクション内で処理を行う。

**方針**:

- **アトミック性の保証**: レース単位（`race_id`）でトランザクションを区切り、`races`と`race_entries`の更新が「全成功」か「全失敗」のいずれかになるようにする
- **デッドロック回避**: 複数のレースを同時に更新する場合、`race_id`順にソートしてから処理を行うか、並列処理の単位を調整する
- **レース結果確定時の処理**:
    1. トランザクション開始
    2. `races`テーブルの更新（天候・馬場・払戻金確定フラグ等）
    3. `race_entries`テーブルの一括更新（着順・タイム・確定オッズ等）
    4. 関連する集計（票数・配当）の更新
    5. コミット

### 2.5 冗長フィールドの同期ルール

パフォーマンス最適化のため、`race_entries`テーブルには`races`テーブルから冗長化されたフィールドが含まれている。これらのフィールドは、データ整合性を保つため、ETL処理時に必ず同期する必要がある。

#### 冗長化フィールド一覧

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
| `race_entries` | `breed_cd` | `horses.breed_cd` | 出馬表取得時のJOIN回避（スナップショット） |

#### 同期ルール

**基本原則**: 冗長フィールドは、元フィールドの値から**常に同期**する。

**race_entries.race_date の同期**:

`race_entries.race_date`は`races.date`から取得した冗長フィールドであり、パーティションキーとして使用されるため、**必須で同期**する必要がある。

```sql
-- race_entries挿入時の同期例
INSERT INTO race_entries (
    race_id,
    horse_cd,
    race_date,
    horse_number,
    ...
)
SELECT 
    :race_id,
    :horse_cd,
    (SELECT date FROM races WHERE race_id = :race_id) AS race_date,
    :horse_number,
    ...
FROM staging_table;
```

**race_entries.jockey_name, trainer_name の同期**:

`race_entries.jockey_name`と`race_entries.trainer_name`は、レース時点のスナップショットとして保持する。マスタデータ（`jockeys`, `trainers`）が更新されても、過去の`race_entries`レコードは更新しない。

### 2.6 テーブル別・提供タイミングとカラム投入（null になる理由）

各テーブルの「まだ入っていないカラム」は、**JV-Data の提供タイミング**および**参照元テーブルのロード順**で決まる。ソースがその時点で値を送っていない、または参照先マスタが未ロードのため、DB には null（または 0）のままになる。別クエリで「先に取得する」ことはできず、**そのフェーズのデータを取得する実行タイミング**および**ロード順**を合わせる必要がある。

#### テーブル一覧（提供元レコード・タイミング・null になりうる主なカラム）

| テーブル | 投入元レコード（JV-Data） | 提供タイミング | null／未投入になりうる主なカラムと理由 |
|----------|---------------------------|----------------|----------------------------------------|
| **races** | RA | 木曜〜 | `post_finisher_count`, `post_lap_time`, `post_first_3f_time`, `post_last_3f_time` 等の **事後情報**（`post_`付き）はレース終了後の RA が来るまで null。天候・馬場・発走時刻は木曜〜で入る。 |
| **race_entries** | SE（RA と同時に必要） | 木曜〜 | **事後情報**（`post_final_position`, `post_time`, `post_prize_money` 等）はレース終了後の SE が来るまで null。**冗長化フィールド**（`jockey_name`, `trainer_name`, `owner_cd`, `breed_cd`）は、対応するマスタ（KS, CH, BN, UM）が先にロードされていないと null またはゴーストになる。 |
| **horses** | UM | 随時 | 血統・馬名等は UM 受信時に投入。出走馬の UM がその時点で未配信だと、race_entries 参照時に馬マスタが無くゴーストになる。 |
| **jockeys** | KS | 随時 | 騎手名等は KS 受信時に投入。SE 取り込み時に KS が未ロードだと、race_entries.jockey_name は null またはゴースト。 |
| **trainers** | CH | 随時 | 調教師名等は CH 受信時に投入。SE 取り込み時に CH が未ロードだと、race_entries.trainer_name は null またはゴースト。 |
| **owners** | BN | 随時 | 馬主名等は BN 受信時に投入。SE の owner_name から逆引きするため、BN が未ロードだと race_entries.owner_cd が null またはゴースト。 |
| **breeders** | BR | 随時 | 生産者情報は BR 受信時に投入。UM に含まれる生産者コードに対応する BR が未配信だと breeders 側が未登録。 |
| **courses** | CS | 随時 | コース説明・改修日等は CS 受信時に投入。CS を未取得の期間でロードすると、当該コースの行が無いか説明が null。 |
| **odds** | O1（単複枠確定値）・O2〜O4 | 発売中 | 単勝・複勝・枠連・馬連・ワイド・馬単の**確定値（事後情報）**を格納。O1 から単複枠、O2〜O4 から馬連・ワイド・馬単を投入。O1 時系列は odds_tansyo_series。O5/O6 は投入しない。`odds_value`, `odds_low`, `odds_high`, `popularity` はオッズ発表前・未確定時に null。 |
| **payouts** | HR | レース後 | `payout_amount`, `popularity` はレース確定後でないと入らない。レース前・発売中に HR を取っても null。 |
| **ticket_counts** | H1 | 確定後 | `ticket_count` は票数確定後の H1 で入る。H6 は投入しない。確定前は 0 で投入されるか、レコード自体が無い。 |
| **training_records** | HC, WC | 毎日 | 調教日・タイム等は HC/WC 受信時に投入。該当日の HC/WC をまだ取得していないと、その日の調教は無い。 |
| **special_entries** | TK | 週初〜 | 特別登録馬は TK 受信時に投入。週初より前に取得すると対象レースの TK が無い。 |
| **win5_results** | （対象外） | - | WIN5 は分析範囲外のため取得しない。 |

#### 運用上のポイント（全テーブル共通）

- **事後情報（post_ 付き）が null**: レース終了後の RA/SE がまだ来ていない。→ レース日以降の日付で再取得する。
- **マスタ連携で null（jockey_name, trainer_name, owner_cd 等）**: KS, CH, BN, UM 等を **SE より先に** ロードするか、同一バッチ内でマスタを先に取り込む。
- **オッズ・払戻・票数**: odds には単勝・複勝・枠連・馬連・ワイド・馬単の確定値（O1 単複枠＋O2〜O4）を投入。O1 時系列は odds_tansyo_series。HR は payouts、H1 は ticket_counts。O5/O6/H6 はパースせず読み飛ばす。
- **コース・馬・騎手・調教師・馬主**: 「随時」のため、初回ロードで過去分を一括取得するか、日次で増分取得する。取得していない期間のレコードは存在しないか null。

詳細なレコード種別一覧は [2.1 レコード種別一覧](#21-レコード種別一覧32種類)、各ETL設計は [第3章 レコード種別別ETL設計詳細](#3-レコード種別別etl設計詳細) を参照すること。

#### 過去データ取得（load-data）時の「すべて取得」について

**現状の実装**: 過去データ取得では **データ種別 RACE のみ** を 1 回 JVOpen し、**2 パス**で処理する。

- **第1パス（phase=races）**: RA, SE, UM, KS, CH, BN, BR, CS, HC, WC を登録。O1〜O6, HR, H1, H6 はスキップする。
- **第2パス（phase=odds）**: 同一条件で再オープンし、O1 の単複枠確定値を odds に・単勝時系列を odds_tansyo_series に、O2〜O4 を odds（馬連・ワイド・馬単の確定値）に、HR を payouts に、H1 を ticket_counts に登録。O5/O6/H6 は先頭 2 バイトで判定しパースせず読み飛ばす。RA, SE, マスタはスキップする。

**なぜ2パスか**: (1) **FK 制約** — odds / payouts / ticket_counts は `race_id` で races を参照するため、レース行が先に存在する必要がある。(2) **ストリーム順序の非保証** — JV-Data のストリーム内で「RA が必ず O1 より先に来る」とは限らない（マスタが RA/SE より後に送られることもある）。1 パスだけにすると、O1 が RA より先に届いた場合にオッズをスキップ（データ欠損）するか、race_id 単位でバッファして RA 到着時にまとめて投入する複雑な実装が必要になる。2 パスにすることで「第1パスで全レースを登録 → 第2パスで race_id を DB から事前投入したキャッシュで参照しつつオッズのみ投入」とし、ストリーム順に依存せず確実に投入できる。コストはストリームの二重読み（キャッシュ利用時はメモリ上の二重走査）である。

**「ストリーム順序を保証する」場合の選択肢**: (A) **提供側の仕様として** — JV-Link / JV-Data は外部システムのため、こちらから順序を「保証させる」ことはできない。仕様書や実測で「レース単位で RA → SE → … → O1 の順で送られる」と確認できれば、1 パスで「RA 到着時に race 登録＋キャッシュ追加、O1 到着時にキャッシュ参照して投入」とし、二重読みをやめられる。その場合は「前提: ストリーム順序は仕様で保証されている」とドキュメントに明記する。(B) **自前で順序を保証する** — ストリームをいったんすべて読み、`(race_id, レコード種別の優先度)` でソートしてから 1 パスで処理する。これなら順序は保証できるが、対象期間分のレコードをメモリまたはディスクに保持する必要があり（3 年分は膨大）、ソートの実装・保守コストとトレードオフになる。現状は「2 パス（二重読み）」を採用し、バッファ・ソートの複雑さを避けている。

**結論**: **odds** には単勝・複勝・枠連・馬連・ワイド・馬単の**確定値（事後情報）**を格納。**O1** の確定値は `odds` へ、単勝時系列は `odds_tansyo_series` へ。**O2〜O4** の確定値は `odds` へ。**HR** は `payouts`、**H1** は `ticket_counts` へ。**O5/O6/H6** は投入せず、パースも行わない（高速化）。

**null が残る主な要因**:

1. **RACE にオッズ・払戻・票数が含まれない場合**: JV-Data の RACE 仕様が該当期間で HR, O1〜O4, H1 を返さない場合は、別データ種別の指定や追加取得の実装が必要になる。O5/O6/H6 は意図的にパース・投入していない。
2. **ストリーム内のレコード順**: マスタ（KS, CH, BN, UM）が RA/SE **より後に** 送られると、その時点では `race_entries.jockey_name` 等が null で登録される。マスタが先に来る前提であれば問題ないが、順序が逆の場合はマスタ登録後の **冗長フィールドのバックフィル** を検討する。
3. **事後情報**: レース日より前の日付範囲で取得していると、RA/SE の事後情報（着順・払戻等）はまだ無いため null のままになる。レース日以降の期間を含めて再取得すれば入る。

運用時は「RACE で何が返るか」をログやサンプルで確認し、不足があればデータ種別の追加やバックフィルで補うこと。

#### 整合性チェック

冗長フィールドの整合性を保つため、定期的に整合性チェックを実行する。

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
```

**実行タイミング**: 日次バッチ（ETL完了後）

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
   - `races`テーブルに存在しない`race_id`の場合は、スタブレコードを作成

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
     - `jockey_cd`が存在する場合、`jockeys`テーブルから`jockey_name`を取得して設定
     - JV-Dataの`JV_SE_RACE_UMA`には騎手名のフルネームが含まれていないため、マスタテーブルから取得が必要
   - `trainer_name`: `trainers.trainer_name`から取得（スナップショット）
     - `trainer_cd`が存在する場合、`trainers`テーブルから`trainer_name`を取得して設定
     - JV-Dataの`JV_SE_RACE_UMA`には調教師名のフルネームが含まれていないため、マスタテーブルから取得が必要
   - `owner_cd`: `owner_name`から逆引き、または`JV_BN_BANUSI`（馬主マスタ）から取得
   - `breed_cd`: `horses.breed_cd`から取得（スナップショット）
     - `horse_cd`が存在する場合、`horses`テーブルから`breed_cd`を取得して設定
     - レース時点の品種コードを保持するため、スナップショットとして冗長化
     - 優先順位1: `owner_name`が存在する場合、`owners`テーブルで`owner_name`から`owner_cd`を逆引き
     - 優先順位2: `JV_BN_BANUSI`レコードが存在する場合、`BanusiCode`を直接取得
     - 取得できない場合は、ゴーストレコード（`is_stub = TRUE`）を作成
   - `course_cd`, `track_cd`, `distance`, `track_condition_cd`: `races`テーブルから取得

### 3.4 WIN5結果情報（JV_WF_INFO / WF）【対象外】

**レコードID**: `WF`  
**構造体**: `JV_WF_INFO`  
**提供タイミング**: WIN5確定時

**方針**: 本プロジェクトでは WIN5 を分析対象としないため、`win5_results` テーブルの定義・ETL取得は行わない。

### 3.5 オッズ情報（JV_O1_ODDS_TANFUKUWAKU 等 / O1-O6）

**レコードID**: `O1`（単複）、`O2`（馬連）、`O3`（ワイド）、`O4`（馬単）、`O5`（3連複）、`O6`（3連単）  
**提供タイミング**: 発売中（速報系）  
**投入方針**: **odds** には単勝・複勝・枠連・馬連・ワイド・馬単の**確定値（事後情報）**を格納する。**O1** は時系列を `odds_tansyo_series` に、単複枠の確定値を `odds` に投入。**O2〜O4** は馬連・ワイド・馬単の確定値を `odds` に投入。**O5/O6** はパースせず読み飛ばす（DB に投入しない）。

**ETL設計**:

1. **対象テーブル**:
   - `odds`（最新値）
   - `odds_tansyo_series`（単勝オッズのみ時系列データ）

2. **処理フロー**:
   - `odds`テーブルに対して`UPSERT`（INSERT ON CONFLICT）を実行
   - キー: `race_id`, `odds_type`, `horse_numbers`
   - 単勝・複勝・枠連の確定値（`O1`）を **odds** に、単勝の時系列を **odds_tansyo_series** に保存。馬連・ワイド・馬単の確定値（O2〜O4）を **odds** に保存

3. **マッピング**:
   - `RaceID` → `race_id`
   - レコードIDから`odds_type`を決定（`O1` → `'tansyo'`, `'fukusyo'`, `'wakuren'`、`O2` → `'umaren'`、`O3` → `'wide'`、`O4` → `'umatan'` 等）
   - `Umaban` / `Kumiban` → `horse_numbers`（JSONB配列）
   - `Odds` → `odds_value`
   - `Ninki` → `popularity`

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

### 3.7 票数情報（JV_H1_HYOSU_ZENKAKE 等 / H1, H6）

**レコードID**: `H1`（単勝・複勝）、`H6`（3連単・**ローダーで投入しない**）  
**提供タイミング**: 確定後

**ETL設計**:

1. **対象テーブル**:
   - `ticket_counts`（H1 のみ投入。H6 はパースせず読み飛ばす）
   - `ticket_counts_series`（時系列データ、オプション）

2. **処理フロー**:
   - H1 のみ `ticket_counts` に UPSERT（INSERT ON CONFLICT）。H6 は先頭 2 バイトでスキップ。
   - キー: `race_id`, `ticket_type`, `horse_numbers`

3. **マッピング**:
   - `RaceID` → `race_id`
   - `Shikibetsu` → `ticket_type`（`'tansyo'`, `'fukusyo'`等）
   - `Umaban` / `Kumiban` → `horse_numbers`（JSONB配列）
   - `Hyosu` → `ticket_count`

### 3.8 調教記録（JV_HC_HANRO / HC, JV_WC_WOOD / WC）

**レコードID**: `HC`（坂路）、`WC`（ウッドチップ等）  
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
   - `ChokyoBaba` → `track_condition`（調教馬場状態）
   - `LapTime` → `lap_times`（JSONB配列）
   - `HaronTime4F` → `furlong_4_time`
   - `HaronTime3F` → `lap_1_time`
   - `Hyoka` → `evaluation_rank`
   - `Tanshyo` → `training_comment`
   - `source_type`: `'HANRO'`（HC）または`'WOOD'`（WC）

---

## 4. コース情報ETL設計

### 4.1 データソースと役割

| 優先度 | ソース名 | 構造体/URL | 取得データ | 役割 |
|:---:|---------|------------|-----------|------|
| **1** | **JV-Data** | **JV_CS_COURSE** | 競馬場CD, トラックCD, 距離, 改修年月日, コース説明 | **ベースレコード作成**（信頼性高・停止リスク低） |
| **2** | **外部データ** | netkeiba等 | 直線距離, 高低差, フルゲート | **物理定数の補完 (UPDATE)**（分析用付加情報） |

### 4.2 ETLフロー詳細

#### Phase 1: JV-Data ロード (必須)

システム運用における必須フェーズである。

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
    - 物理定数がNULLの場合は、分析ロジック側でデフォルト値を使用するか、該当ファクターを除外して計算する

### 4.3 JV_CS_COURSE マッピング

- **レコードID**: `CS`
- **データ区分**: `1`:新規登録, `2`:更新, `0`:削除
- **マッピング**:
  - `JyoCD` → `course_cd`
  - `TrackCD` → `track_cd`
  - `Kyori` → `distance`
  - `KaishuDate` → `modification_date` (改修後最初の開催日)
  - `CourseEx` → `course_description` (最大6800バイト)

---

## 5. テーブル別ギャップ分析

### 5.1 courses（コース情報）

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

### 5.2 race_entries_extra（出走馬追加情報）

| 項目 | JV-Data提供 | 外部補完 | 用途 |
|------|:---:|:---:|------|
| **厩舎コメント (stable_comment)** | ❌ | ✅ 競馬ブック/netkeiba | テキスト |
| **コメント出典 (stable_comment_source)** | ❌ | ✅ スクレイピング時記録 | ソース管理 |

**補完優先度**: 中（予測モデルの参考情報として有用）

### 5.3 training_records（調教記録）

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

### 6.1 netkeiba (<https://www.netkeiba.com/>)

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

### 6.2 競馬ブック (<https://s.keibabook.co.jp/>)

**提供データ**:

- TM（トラックマン）情報・コメント
- 調教評価（ピカイチ等）
- 厩舎回り情報

---

## 7. ロード後処理（バッチ処理）

JV-Dataのロード完了後、以下の派生データ更新処理を遅延バッチで実行する。

### 7.1 pedigree_closure (血統閉包テーブル) の再構築

- **頻度**: 日次夜間バッチ、または大量の競走馬登録後 (JV_UM_UMA 更新後)
- **方法**: `refresh_pedigree_closure()` ストアドプロシージャの呼び出し
- **理由**:
  - Closure Tableの更新は再帰的処理を伴い、コストが高い
  - 新馬登録などのトランザクションごとに更新すると、データロードのボトルネックとなるため
  - 全件再構築（`TRUNCATE` → `INSERT`）の方が、複雑な差分管理よりも高速かつ安全である

### 7.2 統計マテリアライズドビューの更新

- **頻度**: レース結果確定後 (JV_RA_RACE / JV_SE_RACE_UMA 更新後)
- **方法**: `REFRESH MATERIALIZED VIEW CONCURRENTLY` コマンド
- **対象**:
  - `mv_horse_statistics`
  - `mv_jockey_statistics`
  - `mv_trainer_statistics`
  - `mv_jockey_trainer_statistics`
  - `mv_jockey_course_statistics`

---

## 8. 変更情報の取り込みフロー（Event-Driven Updates）

JV-Dataから配信される「変更通知」を受信した際の、`race_events` へのログ記録とメインテーブル (`races`, `race_entries`) の更新ロジックを定義する。

**基本原則**:

1. **イベントログ記録 (Always Log)**: すべての変更通知を `race_events` に INSERT する
2. **メインテーブル反映 (Apply Change)**: `races` または `race_entries` の現状ステータスを更新する
3. **確定後の訂正 (Correction Policy)**: 既にレースが確定（着順確定）している場合でも、公式の訂正であればデータを修正し、訂正履歴を残す

### 8.1 騎手変更 (JV_JC_INFO)

- **トリガー**: `JV_JC_INFO` (騎手変更情報) 受信
- **処理フロー**:
    1. `race_events` に `event_type = 'JOCKEY_CHANGE'` として INSERT
    2. `race_entries` テーブルを UPDATE

```sql
UPDATE race_entries
SET jockey_cd = [変更後騎手CD],
    impost_weight = [変更後斤量],
    updated_at = CURRENT_TIMESTAMP
WHERE race_id = [RaceID] AND horse_number = [馬番];
```

### 8.2 出走取消・競走除外 (JV_AV_INFO)

- **トリガー**: `JV_AV_INFO` (出走取消・競走除外情報) 受信
- **処理フロー**:
    1. `race_events` に `event_type = 'CANCEL'` として INSERT
    2. `race_entries` テーブルを UPDATE (論理削除状態にする)

```sql
UPDATE race_entries
SET exception_cd = [事由区分],
    is_cancelled = TRUE,
    updated_at = CURRENT_TIMESTAMP
WHERE race_id = [RaceID] AND horse_number = [馬番];
```

`is_cancelled = TRUE` となってもレコードは物理削除しない（オッズ計算の分母として履歴が必要なため）。

### 8.3 天候・馬場状態変更 (JV_WE_WEATHER)

- **トリガー**: `JV_WE_WEATHER` (天候馬場状態) 受信
- **処理フロー**:
    1. `race_events` に `event_type = 'WEATHER'` として INSERT
    2. `races` テーブルを UPDATE

```sql
UPDATE races
SET weather_cd = [天候CD],
    track_condition_cd = [馬場状態CD],
    updated_at = CURRENT_TIMESTAMP
WHERE race_id = [RaceID];
```

### 8.4 発走時刻・コース変更 (JV_TC_INFO / JV_CC_INFO)

- **トリガー**: `JV_TC_INFO` (発走時刻変更) / `JV_CC_INFO` (コース変更) 受信
- **処理フロー**:
    1. `race_events` に `event_type = 'COURSE_CHANGE'` または `event_type = 'TIME_CHANGE'` として INSERT
    2. `races` テーブルを UPDATE

```sql
-- 時刻変更
UPDATE races SET start_time = [変更後時刻] WHERE race_id = [RaceID];

-- コース変更（芝→ダート等）
UPDATE races 
SET track_cd = [変更後トラックCD], 
    distance = [変更後距離]
WHERE race_id = [RaceID];
```

### 8.5 確定後のデータ訂正 (Correction Policy)

レース確定後（着順決定後）に、判定の覆りや集計ミス等でJV-Dataの再送（訂正）が行われた場合の対応である。

- **検知**: `JV_RA_RACE` (レース詳細) や `JV_SE_RACE_UMA` (成績) が、既にDBに存在する状態で再度送られてきた場合
- **アクション**:
    1. **無条件上書き**: マスタデータは常に**最新の受信データで上書き**する
    2. **再集計**: 過去レースのデータが訂正された場合、影響を受けるマテリアライズドビューの再計算が必要になる場合があるが、これは次回の定期バッチで吸収する

### 8.6 スナップショット生成ポリシー（リーク防止）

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

### 8.7 地方・海外データの欠損対応（NAR/Overseas）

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

### 8.8 文字コード変換・正規化ポリシー（Shift_JIS → UTF-8）

JV-Dataは `Encoding.GetEncoding("Shift_JIS")`（CP932/Windows-31J）で提供される。PostgreSQLはUTF-8運用のため、ETLで以下の変換と正規化を行う。

**変換エラー処理の詳細定義**:

1. **入力デコード**:
   - 受信バイト列をCP932として厳密デコード
   - 不正シーケンス（変換不能文字）の処理:
     - 代替文字（U+FFFD: REPLACEMENT CHARACTER）に置換
     - `error_logs`テーブルに記録（`error_type = 'CharacterEncoding'`, `severity_level = 'WARNING'`）
     - 元のバイト列を`error_data`（JSONB）に保存
   - 例: `'0x81 0x00'`（不正なShift_JISシーケンス）→ `'\uFFFD'` + エラーログ記録

2. **Unicode正規化**:
   - **適用タイミング**: 文字コード変換後、データベース保存前
   - **適用対象**: 全文字列フィールド（`VARCHAR`, `TEXT`型の全フィールド）
   - **正規化方式**: Unicode NFKC（Normalization Form Compatibility Composition）
   - **正規化内容**:
     - 半角カナ → 全角カナ（例: `'ﾊﾝｼﾝ'` → `'ハンシン'`）
     - 丸数字・括弧付き記号 → 正規形（例: `'①'` → `'1'`, `'㈱'` → `'株式会社'`）
     - 互換文字 → 正規形（例: `'①'` → `'1'`）
   - **例**: 「ﾊﾝｼﾝ」「㈱」「①」等はNFKCで正規形に統一

3. **機種依存文字の扱い**:
   - Unicodeに定義済みの記号（例: ㈱ U+3231）はそのまま保存可能
   - 検索の互換性確保のため、正規化後の文字列を保存する

4. **長さ制約の遵守**:
   - JV-Dataの「36バイト」等の制約はSJIS基準であるため、保存時はUTF-8の文字数で制約を適用
   - 超過時はグラフェム境界で安全に切り詰め、`error_logs` に記録

5. **クライアント設定**:
   - DB接続は `client_encoding = 'UTF8'` を徹底
   - アプリケーション層でCP932→UTF-8変換を完了してからINSERT/UPDATEする

**実装例（Python）**:

```python
import unicodedata
from typing import Optional

def convert_shiftjis_to_utf8(byte_data: bytes) -> tuple[str, Optional[dict]]:
    """
    Shift_JIS → UTF-8 変換（エラーハンドリング付き）
    
    Returns:
        (converted_string, error_info): 変換後の文字列とエラー情報（エラー時のみ）
    """
    try:
        # CP932としてデコード
        text = byte_data.decode('cp932')
    except UnicodeDecodeError as e:
        # 不正シーケンスを代替文字に置換
        text = byte_data.decode('cp932', errors='replace')
        error_info = {
            'error_type': 'CharacterEncoding',
            'severity': 'WARNING',
            'message': f'Invalid Shift_JIS sequence: {e.reason}',
            'byte_data': byte_data.hex(),
            'position': e.start
        }
        return text, error_info
    
    # Unicode正規化（NFKC）
    normalized_text = unicodedata.normalize('NFKC', text)
    
    return normalized_text, None
```

---

## 9. データ整合性チェックと品質管理

ETL処理とは非同期で実行される、データ品質監視の仕組みを定義する。

### 9.1 自動整合性チェッククエリ (Health Check)

以下のチェックを日次バッチ（ETL完了後）で実行し、異常があれば `error_logs` に記録または管理者に通知する。

1. **レコード数整合性**:
    - `races` と `race_entries` の関係チェック（出走馬が0頭のレースがないか）
2. **マスタ参照整合性**:
    - `race_entries` の `horse_cd` が `horses` テーブルに存在するか（Ghost Recordの割合監視）
3. **論理整合性**:
    - `post_final_position`（着順）の重複チェック（同着以外）
    - `payoff`（払戻金）と `odds`（オッズ）の乖離チェック

```sql
-- 例: 出走馬が登録されていないレースを検出
SELECT r.race_id, r.date
FROM races r
LEFT JOIN race_entries re ON r.race_id = re.race_id
WHERE re.race_id IS NULL AND r.date < CURRENT_DATE;
```

### 9.2 データ品質モニタリング (Data Quality)

- **Ghost Record監視**:
  - 作成から一定期間（例: 7日）経過しても `is_stub=TRUE` のままのレコードを検出し、マスタ取り込み漏れ警告を発する
- **欠損値率**:
  - 主要カラム（タイム、着順）のNULL率を監視

### 9.3 データ品質モニタリングの自動化

**監視頻度**:

| 監視項目 | 実行頻度 | 実行タイミング | 理由 |
|:---|:---|:---|:---|
| **Ghost Record監視** | 日次 | ETL完了後（毎日午前3時） | マスタ取り込み漏れの早期発見 |
| **欠損値率監視** | 日次 | ETL完了後（毎日午前3時） | データ完全性の確認 |
| **整合性チェック** | 日次 | ETL完了後（毎日午前3時） | データ整合性の確認 |
| **統計情報更新** | 週次 | 毎週月曜午前4時 | マテリアライズドビューの更新 |

**監視閾値と通知**:

| 監視項目 | 閾値 | 通知条件 | 通知先 |
|:---|:---|:---|:---|
| **Ghost Record残存率** | 5% | 7日以上残存するGhost Recordが全体の5%超 | Slack (#data-quality) |
| **欠損値率（タイム）** | 10% | レース確定後もタイムがNULLのレコードが10%超 | Slack (#data-quality) |
| **欠損値率（着順）** | 5% | レース確定後も着順がNULLのレコードが5%超 | Slack (#data-quality) |
| **整合性エラー** | 0件 | 整合性チェックでエラーが1件でも検出 | メール + Slack (#alerts) |

**データ品質問題の修正手順**:

1. **問題検知**:
   - 監視バッチが閾値超過を検知
   - `error_logs`テーブルに記録
   - 通知を送信

2. **原因調査**:
   - `error_logs`の`error_data`フィールドを確認
   - 影響範囲を特定（どのレース、どの馬に影響があるか）

3. **修正実施**:
   - データ修正SQLの作成
   - トランザクション内で修正実行
   - 修正履歴を`data_quality_fixes`テーブルに記録

4. **検証**:
   - 修正後の整合性チェックを再実行
   - 問題が解決したことを確認

**修正履歴の記録**:

```sql
-- データ品質修正履歴テーブル
CREATE TABLE data_quality_fixes (
    id SERIAL PRIMARY KEY,
    issue_type VARCHAR(50) NOT NULL,
    issue_description TEXT NOT NULL,
    affected_records JSONB,
    fix_sql TEXT,
    fixed_by VARCHAR(50),
    fixed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    verification_status VARCHAR(20) DEFAULT 'PENDING',  -- 'PENDING', 'VERIFIED', 'FAILED'
    verification_note TEXT
);

CREATE INDEX idx_data_quality_fixes_fixed_at ON data_quality_fixes(fixed_at DESC);
CREATE INDEX idx_data_quality_fixes_issue_type ON data_quality_fixes(issue_type);
```

**自動修正の実装例**:

```python
def fix_ghost_records():
    """Ghost Recordの自動修正（マスタデータが後から取得できた場合）"""
    stale_stubs = get_stale_stubs(days=7)
    
    for stub in stale_stubs:
        # マスタデータの取得を試行
        master_data = fetch_master_data(stub.code, stub.table_name)
        
        if master_data:
            # マスタデータで更新
            update_master_record(
                table=stub.table_name,
                code=stub.code,
                data=master_data,
                is_stub=False
            )
            
            # 修正履歴を記録
            record_fix(
                issue_type='Ghost Record',
                issue_description=f'Stub record {stub.code} updated with master data',
                affected_records=[{'table': stub.table_name, 'code': stub.code}],
                fixed_by='auto_fix_batch'
            )
```

**監視ダッシュボード要件**:

1. **データ品質メトリクス**:
   - Ghost Record残存率の推移
   - 欠損値率の推移（タイム、着順別）
   - 整合性エラー件数の推移

2. **アラート表示**:
   - 閾値超過のアラート一覧
   - 未対応アラートの件数

3. **修正履歴**:
   - 修正実施履歴
   - 修正成功率
   - 修正にかかった時間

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

#### Transient Error（一時的エラー）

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
                        log_error('Transient Error', str(e), severity='ERROR')
                        raise
                    delay = base_delay * (2 ** attempt)
                    time.sleep(delay)
            return None
        return wrapper
    return decorator
```

#### Data Validation Error（データ検証エラー）

```python
def validate_race_entry(data):
    """race_entriesデータの検証"""
    errors = []
    
    if 'horse_number' in data:
        if not (1 <= data['horse_number'] <= 18):
            errors.append({
                'field': 'horse_number',
                'value': data['horse_number'],
                'message': 'horse_number out of range: must be 1-18'
            })
    
    required_fields = ['race_id', 'horse_cd', 'race_date']
    for field in required_fields:
        if field not in data or data[field] is None:
            errors.append({
                'field': field,
                'value': None,
                'message': f'{field} is required but NULL'
            })
    
    if errors:
        log_error('Validation', errors, severity='ERROR', 
                 source_table='race_entries', source_record_id=data.get('race_id'))
        return False
    
    return True
```

### 10.3 エラーログの記録方法

```sql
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
    '{"race_id": "202606010812", "horse_cd": "1234567890", "horse_number": 19}'::jsonb,
    NOW()
);
```

### 10.4 リカバリフロー

1. **スキップ記録**: バリデーションエラー等のレコードは `error_logs` にJSONペイロードごと保存
2. **修正**: 管理者がログを確認し、データ修正またはプログラム修正を実施
3. **再取り込み (Replay)**: `error_logs` のJSONペイロードを使用して、修正後のロジックで再INSERTを試行する

### 10.5 エラーログの保持期間とアーカイブ方針

**保持期間**:

- **アクティブログ**: 直近90日間のエラーログを`error_logs`テーブルに保持
- **アーカイブログ**: 90日経過後のエラーログは`error_logs_archive`テーブルに移動

**アーカイブ手順**:

```sql
-- アーカイブテーブルの作成（初回のみ）
CREATE TABLE error_logs_archive (LIKE error_logs INCLUDING ALL);

-- アーカイブ処理（月次バッチで実行）
INSERT INTO error_logs_archive
SELECT * FROM error_logs
WHERE occurred_at < NOW() - INTERVAL '90 days';

-- アーカイブ済みレコードの削除
DELETE FROM error_logs
WHERE occurred_at < NOW() - INTERVAL '90 days';
```

**アーカイブテーブルのパーティショニング**:

```sql
-- 年単位でパーティショニング（容量削減のため）
CREATE TABLE error_logs_archive (
    LIKE error_logs INCLUDING ALL
) PARTITION BY RANGE (occurred_at);

CREATE TABLE error_logs_archive_2024 PARTITION OF error_logs_archive
    FOR VALUES FROM ('2024-01-01') TO ('2025-01-01');
CREATE TABLE error_logs_archive_2025 PARTITION OF error_logs_archive
    FOR VALUES FROM ('2025-01-01') TO ('2026-01-01');
-- 必要に応じて追加
```

**自動アーカイブの設定**:

```sql
-- pg_cronを使用した自動アーカイブ（月次実行）
SELECT cron.schedule(
    'archive-error-logs',
    '0 2 1 * *',  -- 毎月1日午前2時
    $$SELECT archive_error_logs()$$
);
```

### 10.6 エラー通知方法と閾値

**通知チャネル**:

| 通知チャネル | 用途 | 設定方法 |
|:---|:---|:---|
| **メール通知** | CRITICALエラーの即時通知 | SMTPサーバー設定 |
| **Slack通知** | WARNING/ERRORエラーの日次サマリー | Webhook URL設定 |
| **ログファイル** | 全エラーの記録 | ファイルシステム |

**通知閾値**:

| エラーレベル | 通知タイミング | 通知先 | 通知内容 |
|:---|:---|:---|:---|
| **CRITICAL** | 即時（発生時） | メール + Slack | エラー詳細、スタックトレース、影響範囲 |
| **ERROR** | 日次サマリー（毎日午前9時） | Slack | エラー件数、主要エラーの概要 |
| **WARNING** | 週次サマリー（毎週月曜午前9時） | Slack | 警告件数、傾向分析 |

**通知実装例（Python）**:

```python
import smtplib
from email.mime.text import MIMEText
from datetime import datetime

def send_error_notification(error_log: dict):
    """エラー通知の送信"""
    severity = error_log['severity_level']
    
    if severity == 'CRITICAL':
        # 即時メール通知
        send_email(
            to='admin@example.com',
            subject=f'[CRITICAL] {error_log["error_type"]} in {error_log["process_name"]}',
            body=format_error_message(error_log)
        )
        # Slack通知
        send_slack_webhook(
            channel='#alerts',
            message=format_slack_message(error_log)
        )
    elif severity == 'ERROR':
        # 日次サマリーに追加（バッチ処理で送信）
        add_to_daily_summary(error_log)
    elif severity == 'WARNING':
        # 週次サマリーに追加（バッチ処理で送信）
        add_to_weekly_summary(error_log)

def send_daily_summary():
    """日次エラーサマリーの送信（毎日午前9時）"""
    errors = get_errors_since(datetime.now() - timedelta(days=1))
    if errors:
        summary = format_error_summary(errors)
        send_slack_webhook(
            channel='#etl-monitoring',
            message=summary
        )
```

### 10.7 エラー発生率の監視

**監視メトリクス**:

| メトリクス | 閾値 | アラート条件 | 対応 |
|:---|:---|:---|:---|
| **1時間あたりのエラー数** | 100件 | > 100件/時 | エラーログを確認し、根本原因を調査 |
| **CRITICALエラー発生率** | 0件 | > 0件 | 即時通知、プロセス停止の検討 |
| **エラー解決率** | 80% | < 80% | 未解決エラーの確認、対応優先度の見直し |
| **同一エラーの繰り返し** | 10回/日 | 同一エラーが10回/日以上 | 自動リトライの無効化、手動対応が必要 |

**監視クエリ**:

```sql
-- 1時間あたりのエラー数
SELECT 
    DATE_TRUNC('hour', occurred_at) AS hour,
    COUNT(*) AS error_count,
    COUNT(*) FILTER (WHERE severity_level = 'CRITICAL') AS critical_count,
    COUNT(*) FILTER (WHERE severity_level = 'ERROR') AS error_level_count,
    COUNT(*) FILTER (WHERE severity_level = 'WARNING') AS warning_count
FROM error_logs
WHERE occurred_at >= NOW() - INTERVAL '24 hours'
GROUP BY DATE_TRUNC('hour', occurred_at)
ORDER BY hour DESC;

-- 未解決エラーの確認
SELECT 
    error_type,
    severity_level,
    COUNT(*) AS unresolved_count,
    MIN(occurred_at) AS first_occurrence,
    MAX(occurred_at) AS last_occurrence
FROM error_logs
WHERE resolved_at IS NULL
GROUP BY error_type, severity_level
ORDER BY unresolved_count DESC;

-- 同一エラーの繰り返し検知
SELECT 
    error_type,
    error_message,
    COUNT(*) AS repeat_count,
    COUNT(DISTINCT DATE(occurred_at)) AS days_occurred
FROM error_logs
WHERE occurred_at >= NOW() - INTERVAL '7 days'
GROUP BY error_type, error_message
HAVING COUNT(*) >= 10
ORDER BY repeat_count DESC;
```

**監視ダッシュボード要件**:

1. **リアルタイム監視**:
   - 直近1時間のエラー発生数
   - CRITICALエラーの有無
   - 未解決エラーの件数

2. **トレンド分析**:
   - 日次エラー発生数の推移
   - エラータイプ別の発生傾向
   - エラー解決率の推移

3. **アラート設定**:
   - 閾値超過時の自動通知
   - エスカレーションルール（未対応時の上位通知）

---

## 11. データ移行手順

JV-Dataの初期ロードおよび旧システムからの移行ステップである。

### Step 1: 初期マスタロード

1. **JV_UM_UMA (競走馬)**: 過去全期間をロード
2. **JV_KS_KISYU (騎手)** / **JV_CH_CHOKYOSI (調教師)**: 過去全期間をロード
3. **JV_CS_COURSE (コース)**: コースマスタを構築

### Step 2: レースデータロード (年次並列処理)

1. **JV_RA_RACE (レース詳細)** と **JV_SE_RACE_UMA (馬毎レース)** を年単位で並列ロード
2. 外部キー制約エラーを回避するため、関連マスタ（生産者、馬主）は随時Ghost Recordとして生成するか、事前にロードしておく

### Step 3: オッズ・票数ロード (高負荷処理)

1. **JV_O1** 等のオッズデータはデータ量が膨大なため、直近データ（ホットデータ）を優先してロード
2. 過去データはバックグラウンドで低優先度でロード

### Step 4: 整合性検証

1. ロード完了後、自動整合性チェッククエリを実行し、データの完全性を検証する

---

## 12. JV-Data仕様書との詳細対応

JV-Data仕様書の詳細情報は、`docs/database/materials/`ディレクトリに格納されている。ETL実装時は、これらのファイルを参照して正確なデータ型・文字列長・必須項目を確認すること。

### 12.1 materialsディレクトリのファイル構成

| ファイル名 | 内容 | 用途 |
|----------|------|------|
| `JVData_Specifications_format.csv` | 各フィールドのデータ型、文字列長、数値範囲の詳細仕様 | データ型変換、文字列長の決定 |
| `JVData_Specifications_class.csv` | 各フィールドのクラス分類 | 必須項目・任意項目の識別 |
| `JVData_Specifications_code.csv` | コード値の詳細定義 | `code_masters`テーブルの初期データ作成 |
| `JVData_Struct.cs` | JV-Data構造体のC#定義 | 構造体のフィールドとデータベースフィールドの対応確認 |
| `JVData_IF_Specifications.pdf` | JV-Dataインターフェース仕様書（PDF） | 全体仕様の確認 |

### 12.2 データ型対応表

JV-Dataは**Shift_JIS（全角2バイト、半角1バイト）**で提供されるが、データベースは**UTF-8**で運用する。

詳細なデータ型対応表は、[naming-conventions.md#JV-Data仕様書とのデータ型対応](naming-conventions.md#jv-data仕様書とのデータ型対応)を参照すること。

**主要な対応関係**:

| JV-Data型 | データベース型 | 変換ルール | 例 |
|-----------|--------------|----------|-----|
| 文字列（バイト長指定、Shift_JIS） | VARCHAR(n) | UTF-8の文字数で制約 | 36バイト → VARCHAR(36) |
| 数値（整数、2バイト） | INTEGER | そのまま | `race_number INTEGER` |
| 数値（整数、4バイト） | INTEGER | そのまま | `distance INTEGER` |
| 数値（整数、8バイト） | BIGINT | そのまま | `ticket_count BIGINT` |
| 数値（小数） | DECIMAL(精度, スケール) | そのまま | `odds DECIMAL(12, 2)` |
| 日付（YYYYMMDD、8バイト） | DATE | 文字列からDATE型に変換 | `'20260128'` → `DATE '2026-01-28'` |
| 時刻（HHMM、4バイト） | VARCHAR(4) / TIME | 元データ保持用はVARCHAR、分析用はTIME | `start_time VARCHAR(4)` |
| 数値配列 | NUMERIC[] | 数値配列はNUMERIC[]型 | `post_lap_time NUMERIC[]` |
| 可変長配列 | JSONB | 配列データ、可変長データ、疎なデータはJSONB | `graded_race_info JSONB` |

### 12.3 jv_data_mapping.csvの拡張

`jv_data_mapping.csv`は、JV-Data構造体とデータベースフィールドの対応を管理するマッピングファイルである。

**拡張方針**:

1. **JV-Data仕様書の詳細項目との対応**:
   - `materials/JVData_Specifications_format.csv`を参照し、各フィールドのデータ型、文字列長、数値範囲を追加
   - `materials/JVData_Specifications_class.csv`を参照し、各フィールドのクラス分類を追加

2. **必須項目・任意項目の識別**:
   - JV-Data仕様書に基づき、必須項目（NOT NULL）と任意項目（NULL許容）を識別
   - データベーステーブル定義の`NOT NULL`制約と整合性を確認

3. **データ型の対応**:
   - JV-Dataのデータ型とデータベースのデータ型の対応を明確化
   - 例: JV-Dataの「36バイト（Shift_JIS）」→ データベースの「VARCHAR(36)（UTF-8）」

4. **JV-Data仕様書の詳細仕様列の追加（推奨）**:
   - `JV_Data_Byte_Position`: JV-Data仕様書の位置（バイト位置）
   - `JV_Data_Byte_Length`: JV-Data仕様書のバイト長（既存の`JV-Data Byte Length`列に対応）
   - `JV_Data_Initial_Value`: JV-Data仕様書の初期値
   - `JV_Data_Repeat_Count`: 繰返し回数（配列・繰返しフィールドの場合）
   - `Mapping_Status`: マッピング状態（'Mapped', 'Not Mapped', 'Redundant', 'Derived'）

**マッピング状態の定義**:

| 状態 | 説明 | 例 |
|------|------|-----|
| `Mapped` | JV-Dataフィールドがデータベースフィールドに直接マッピングされている | `KettoNum` → `horse_cd` |
| `Not Mapped` | JV-Dataフィールドがデータベースにマッピングされていない（不要・未使用） | 予備フィールド |
| `Redundant` | JV-Dataフィールドが冗長化フィールドとしてデータベースに保持されている | `KisyuName` → `jockey_name`（スナップショット） |
| `Derived` | JV-Dataフィールドから計算・導出されたデータベースフィールド | `race_id`（複合フィールドから生成） |

**注意**: JV-Data仕様書（`materials/JVData_Specifications_format.csv`）の全フィールドとの完全突合が必要。未マッピングフィールドについては、`Mapping_Status = 'Not Mapped'`として追加し、`Description/Notes`列に「不要フィールド」または「将来対応予定」を明記すること。

**注意**: 上記の列を追加することで、JV-Data仕様書（`JVData_Specifications_format.csv`）の全フィールドとの対応確認が容易になる。特に、以下の構造体の全フィールドとの対応確認が必要：

- `JV_SE_RACE_UMA`（馬毎レース情報）: 全69フィールドの確認
- `JV_RA_RACE`（レース詳細）: 全60フィールドの確認
- `JV_UM_UMA`（競走馬マスタ）: 全63フィールドの確認

**JV-Data仕様書の全フィールドとの対応確認手順**:

1. **JV-Data仕様書の確認**:
   - `materials/JVData_Specifications_format.csv`を開き、各構造体の全フィールドを確認
   - 特に、以下の項目を確認：
     - フィールド名（項番、名称）
     - バイト位置（位置）
     - バイト長（バイト）
     - 初期値（初期値）
     - 繰返し回数（繰返）

2. **マッピングファイルとの比較**:
   - `jv_data_mapping.csv`の各行と、JV-Data仕様書の各フィールドを比較
   - 不足しているフィールドを特定
   - マッピング状態（`Mapping_Status`）を確認

3. **不足フィールドの分類と対応**:
   - **Mapped**: データベースフィールドに直接マッピングされている → 問題なし
   - **Not Mapped**: データベースにマッピングされていない → 設計意図を確認
     - 不要・未使用: `Description/Notes`列に「不要フィールド」と明記
     - 将来対応: `Description/Notes`列に「将来対応予定」と明記
   - **Redundant**: 冗長化フィールドとして保持 → 問題なし
   - **Derived**: 計算・導出されたフィールド → 問題なし

4. **不足フィールドの追加**:
   - 不足しているフィールドを`jv_data_mapping.csv`に追加
   - 各列（`JV_Data_Byte_Position`, `JV_Data_Byte_Length`, `JV_Data_Initial_Value`, `JV_Data_Repeat_Count`, `Mapping_Status`）を適切に記入
   - `JV_Data_Struct_Field`列に、`JVData_Struct.cs`の実際のフィールド名を記録

5. **データ型の整合性確認**:
   - JV-Data仕様書のバイト数とデータベースのVARCHAR長の対応を確認
   - 特に、Shift_JISからUTF-8への変換時の文字列長の扱いを再確認
   - 数値型、日付・時刻型の変換ルールを確認

6. **検証**:
   - 全フィールドの対応確認を実施
   - マッピング漏れがないことを確認
   - データ型の整合性を確認

**確認対象構造体の優先順位**:

1. **最優先**: `JV_SE_RACE_UMA`（馬毎レース情報、69フィールド）
   - `race_entries`テーブルの中核となる構造体
   - 出馬表取得に直接影響

2. **高優先度**: `JV_RA_RACE`（レース詳細、60フィールド）
   - `races`テーブルの中核となる構造体
   - レース情報取得に直接影響

3. **高優先度**: `JV_UM_UMA`（競走馬マスタ、63フィールド）
   - `horses`テーブルの中核となる構造体
   - 血統データ取得に直接影響

**実装時の注意事項**:

- JV-Data仕様書（`JVData_Specifications_format.csv`）の全フィールドを確認し、マッピング漏れがないことを保証する
- 未マッピングフィールドがある場合は、必ず設計意図（不要・未使用・将来対応）を`Description/Notes`列に明記する
- `jv_data_mapping.csv`の更新は、JV-Data仕様書の変更に合わせて定期的に実施する

**実装時の対応**:

`jv_data_mapping.csv`に上記の列を追加する際は、以下の手順を推奨：

1. **既存データのバックアップ**: 現在の`jv_data_mapping.csv`をバックアップ
2. **列の追加**: ヘッダー行に新しい列を追加
3. **データの補完**: 既存の各行に、JV-Data仕様書（`JVData_Specifications_format.csv`）を参照して値を補完
4. **検証**: 全フィールドの対応確認を実施

5. **JV-Data構造体のフィールド名との対応確認**:
   - `JVData_Struct.cs`の全構造体を確認し、`jv_data_mapping.csv`の`JV-Data Member`列との対応を確認
   - 特に、以下の構造体のフィールド名の確認が必要：
     - `JV_SE_RACE_UMA`（馬毎レース情報）: C#構造体のフィールド名（例: `KettoNum`, `Bamei`, `KisyuCode`等）と`jv_data_mapping.csv`の`JV-Data Member`列の対応
     - `JV_RA_RACE`（レース詳細）: C#構造体のフィールド名（例: `JyoCD`, `Kaiji`, `RaceNum`等）と`jv_data_mapping.csv`の`JV-Data Member`列の対応
     - `JV_UM_UMA`（競走馬マスタ）: C#構造体のフィールド名（例: `KettoNum`, `Bamei`, `SexCD`等）と`jv_data_mapping.csv`の`JV-Data Member`列の対応
   - フィールド名の不一致がある場合は、修正または理由を明記する
   - 推奨: `jv_data_mapping.csv`に`JV_Data_Struct_Field`列を追加し、`JVData_Struct.cs`の実際のフィールド名を記録する

**マッピングファイルの例**:

```csv
Table Name,Column Name,JV-Data Structure,JV-Data Member,JV_Data_Struct_Field,Description/Notes,Data Type,Max Length,Nullable,JV_Data_Byte_Position,JV_Data_Byte_Length,JV_Data_Initial_Value,Mapping_Status
races,race_id,JV_RA_RACE,id,id,Derived from Year + MonthDay + JyoCD + Kaiji + Nichiji + RaceNum (YYYYKKJJRRNN),VARCHAR,12,NOT NULL,,,Derived
races,date,JV_RA_RACE,KaisaiNengappi,KaisaiNengappi,レース開催日,DATE,,NOT NULL,4,8,0,Mapped
races,course_cd,JV_RA_RACE,JyoCD,JyoCD,競馬場コード,VARCHAR,2,NOT NULL,20,2,0,Mapped
races,grade_cd,JV_RA_RACE,GradeCD,GradeCD,グレードコード,VARCHAR,1,NULL,変動,1, ,Mapped
race_entries,horse_cd,JV_SE_RACE_UMA,KettoNum,KettoNum,血統登録番号,VARCHAR,10,NOT NULL,31,10,0,Mapped
race_entries,jockey_cd,JV_SE_RACE_UMA,KisyuCode,KisyuCode,騎手コード,VARCHAR,5,NULL,297,5,0,Mapped
race_entries,post_final_position,JV_SE_RACE_UMA,KakuteiJyuni,KakuteiJyuni,確定着順,INTEGER,,NULL,335,2,0,Mapped
```

**列の説明**:

- `JV_Data_Struct_Field`: `JVData_Struct.cs`の実際のフィールド名（C#構造体のフィールド名）
- `JV_Data_Byte_Position`: JV-Data仕様書のバイト位置（`JVData_Specifications_format.csv`の「位置」列）
- `JV_Data_Byte_Length`: JV-Data仕様書のバイト長（`JVData_Specifications_format.csv`の「バイト」列）
- `JV_Data_Initial_Value`: JV-Data仕様書の初期値（`JVData_Specifications_format.csv`の「初期値」列）
- `Mapping_Status`: マッピング状態（'Mapped', 'Not Mapped', 'Redundant', 'Derived'）

### 12.4 文字コード変換と文字列長の扱い

JV-DataはShift_JIS（全角2バイト、半角1バイト）で提供されるが、データベースはUTF-8で運用する。

**変換ルール**:

1. **入力デコード**:
   - 受信バイト列をCP932（Windows-31J）として厳密デコード
   - 不正シーケンスは代替文字に置換し、`error_logs`に記録

2. **Unicode正規化**:
   - 文字列はUnicode NFKCで正規化（半角カナ→全角、丸数字・括弧付き記号・互換文字を正規形へ）
   - 例: 「ﾊﾝｼﾝ」「㈱」「①」等はNFKCで正規形に統一

3. **文字列長の扱い**:
   - JV-Dataの「36バイト（Shift_JIS）」等の制約は、UTF-8の文字数で制約を適用
   - 実際の日本語文字列は通常1文字3バイト程度のため、JV-Dataのバイト数と同じ文字数で十分
   - 超過時はグラフェム境界で安全に切り詰め、`error_logs`に記録

**具体例**:

| JV-Data仕様 | データベース型 | 理由 |
|------------|--------------|------|
| 36バイト（Shift_JIS） | VARCHAR(36) | UTF-8でも通常36文字で十分 |
| 60バイト（Shift_JIS） | VARCHAR(60) | 同上 |
| 200バイト（Shift_JIS） | VARCHAR(200) | 同上 |

詳細は[naming-conventions.md#JV-Data仕様書とのデータ型対応](naming-conventions.md#jv-data仕様書とのデータ型対応)を参照すること。

### 12.5 パース実装と構造体の対応

**jv_data_parser.py の全パース処理は、`docs/database/materials/JVData_Struct.cs` の構造体定義に基づいて実装している。**

- **オフセットの換算**: C# 構造体は **1-based バイト位置**（`MidB2S(ref bBuff, bSt, bLen)` の bSt）で定義されている。Python の `_extract_string(data, offset, length)` は **0-based** のため、**offset = bSt - 1** で統一している。
- **参照ルール**: パース処理を追加・修正する際は、必ず `JVData_Struct.cs` の該当構造体（SetDataB / MidB2S の位置・長さ）を確認し、それに合わせて実装すること。`.cursor/rules/api-reference.mdc` も参照すること。

| パーサ関数 | 対応構造体 | 備考 |
|-----------|------------|------|
| RECORD_ID.from_bytes | RECORD_ID | 1-2, 3, 4-11 |
| RACE_ID.from_bytes | RACE_ID | 12-27 の先頭16バイト |
| RACE_INFO.from_bytes | RACE_INFO | 28-614（587バイト） |
| parse_race_record | JV_RA_RACE | RACE_INFO 以降の GradeCD, JyokenName, Kyori, LapTime 等 |
| parse_se | JV_SE_RACE_UMA | Wakuban 28〜, KettoNum 31〜, Odds 360〜 等 |
| parse_hr | JV_HR_PAY | PayTansyo 103+13*i, PayFukusyo 142+13*i 等（0-based で -1） |
| parse_o1〜parse_o6 | JV_O1_ODDS_* 等 | 各 Odds*Info の開始位置・要素長は構造体に準拠 |
| parse_h1, parse_h6 | JV_H1_*, JV_H6_* | HyoTansyo / HyoSanrentan の位置・長さ |
| parse_um | JV_UM_UMA | KettoNum 12〜, Bamei 14〜 等 |
| parse_ks | JV_KS_KISYU | KisyuCode 12〜 等 |
| parse_ch | JV_CH_CHOKYOSI | ChokyosiCode 12〜 等 |
| parse_bn | JV_BN_BANUSI | BanusiCode 12〜 等 |
| parse_br | JV_BR_BREEDER | 生産者コード・名 等 |
| parse_hc, parse_wc | JV_HC_*, JV_WC_* | 調教レコードの日付・タイム・周回等 |
