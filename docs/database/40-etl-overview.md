# ETL概要

JV-Dataを正本（Primary Source）とし、外部データで補完するETL設計を定義する。速報系データのリアルタイム更新、マスタデータの整合性維持、エラーハンドリングを網羅する。

---

## 目次

1. [概要](#1-概要)
2. [JV-Data提供データの全体像](#2-jv-data提供データの全体像)
3. [データ更新ルール](#3-データ更新ルール)
4. [トランザクション管理](#4-トランザクション管理)
5. [冗長フィールドの同期ルール](#5-冗長フィールドの同期ルール)
6. [テーブル別・提供タイミングとカラム投入](#6-テーブル別提供タイミングとカラム投入)
7. [過去データ取得時の2パス処理](#7-過去データ取得時の2パス処理)

**カラム取得状況の確認**: 設計書の全テーブル・全カラムが現行 ETL で取得・投入されているかは [43-etl-column-gap.md](43-etl-column-gap.md)（ETL カラム取得ギャップ分析）を参照すること。コース情報（CS）の詳細 ETL は [41-etl-records.md#7-コース情報cs](41-etl-records.md#7-コース情報cs) を参照すること。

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

---

## 3. データ更新ルール

**原則: 最新の情報で上書き更新（Overwrite）する。ただし確定値を速報値で上書きしてはならない。**

JV-Dataは、同一のレースに対して時間の経過とともに複数のレコード（速報系、確定系）を提供する。更新方針は次のとおりとする。

- **上書きしてよい**: 速報→速報、速報→確定、未登録→速報、未登録→確定。
- **上書きしてはならない**: 確定→速報（既に確定値が入っている行を、後から届いた速報で上書きしない）。

対象テーブルは、速報と確定の両方を受け取り得るもの（odds, odds_win_history, dm_mining_predictions, tm_mining_predictions。races / race_entries の事後情報が速報成績・確定成績の両方で提供される場合も同様）である。

**行単位の data_kbn が有効なテーブル**: 1 件の JV レコードが 1 DB 行（または同一データ区分の複数行）に対応するテーブル（odds, odds_win_history, dm_mining_predictions, tm_mining_predictions）では、行ごとに data_kbn を投入し、DO UPDATE に「既存が確定かつ今回が速報のときは更新しない」条件を付ければ上書き禁止を保証できる。

**複合体テーブル（races, race_entries）**: 1 行が複数の JV レコード種別・複数回の更新の複合体であるテーブルでは、行単位の 1 個の data_kbn では「どの列が速報か確定か」を区別できず意味がない。上書き禁止を保証するには、列単位または論理グループ単位の制御（例: 事後情報列は「確定成績の SE のときだけ更新する」と ETL で制御する）が必要である。詳細は [01-design-principles.md](01-design-principles.md) の「確定値と速報値の上書きルール」を参照する。

**現状の ETL はデータ区分を投入しておらず、単純な ON CONFLICT DO UPDATE のため、実行順序によっては確定値が速報値で上書きされるリスクがある。** 区別の投入と条件付き更新の詳細は [12-tables-odds.md](12-tables-odds.md) の「確定値と速報値の区別」を参照する。

**現実的な運用（推奨）**: **過去の日付のデータに対して、速報データによる更新をかけない。** 過去日付（すでに確定値が option=1 で投入済みの日付）には速報による UPSERT を適用しない。これにより、データ区分を投入せずとも「確定を速報で上書きしない」を保証できる。詳細は [03-scenarios.md](../app/operations/03-scenarios.md) の日次更新を参照する。

---

## 4. トランザクション管理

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

---

## 5. 冗長フィールドの同期ルール

パフォーマンス最適化のため、`race_entries`テーブルには`races`テーブルから冗長化されたフィールドが含まれている。これらのフィールドは、データ整合性を保つため、ETL処理時に必ず同期する必要がある。

### 冗長化フィールド一覧

| テーブル | 冗長フィールド | 元フィールド | 用途 |
|---------|--------------|------------|------|
| `race_entries` | `race_date` | `races.date` | 前走データ取得時のJOIN回避、パーティションキー |
| `race_entries` | `jockey_name` | `jockeys.jockey_name` | 出馬表取得時のJOIN回避（スナップショット） |
| `race_entries` | `trainer_name` | `trainers.trainer_name` | 出馬表取得時のJOIN回避（スナップショット） |
| `race_entries` | `course_cd` | `races.course_cd` | 条件付き過去走検索の高速化 |
| `race_entries` | `track_cd` | `races.track_cd` | 条件付き過去走検索の高速化 |
| `race_entries` | `distance` | `races.distance` | 条件付き過去走検索の高速化 |
| `race_entries` | `track_condition_cd` | `races.track_condition_cd` | 条件付き過去走検索の高速化 |
| `race_entries` | `breed_cd` | `horses.breed_cd` | 出馬表取得時のJOIN回避（スナップショット） |

### 同期ルール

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

### 整合性チェック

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

## 6. テーブル別・提供タイミングとカラム投入

各テーブルの「まだ入っていないカラム」は、**JV-Data の提供タイミング**および**参照元テーブルのロード順**で決まる。ソースがその時点で値を送っていない、または参照先マスタが未ロードのため、DB には null（または 0）のままになる。

| テーブル | 投入元レコード | 提供タイミング | null／未投入になりうる主なカラムと理由 |
|----------|---------------------------|----------------|----------------------------------------|
| **races** | RA | 木曜〜 | `post_finisher_count`, `post_lap_time`, `post_first_3f_time`, `post_last_3f_time` 等の **事後情報**（`post_`付き）はレース終了後の RA が来るまで null。 |
| **race_entries** | SE（RA と同時に必要） | 木曜〜 | **事後情報**（`post_final_position`, `post_time`, `post_prize_money` 等）はレース終了後の SE が来るまで null。**冗長化フィールド**（`jockey_name`, `trainer_name`, `owner_cd`, `breed_cd`）は、対応するマスタ（KS, CH, BN, UM）が先にロードされていないと null またはゴーストになる。 |
| **horses** | UM | 随時 | 血統・馬名等は UM 受信時に投入。 |
| **jockeys** | KS | 随時 | 騎手名等は KS 受信時に投入。 |
| **trainers** | CH | 随時 | 調教師名等は CH 受信時に投入。 |
| **owners** | BN | 随時 | 馬主名等は BN 受信時に投入。 |
| **breeders** | BR | 随時 | 生産者情報は BR 受信時に投入。 |
| **courses** | CS | 随時 | コース説明・改修日等は CS 受信時に投入。 |
| **odds** | O1（単複枠確定値）・O2〜O4 | 発売中 | 単勝・複勝・枠連・馬連・ワイド・馬単の**確定値（事後情報）**を格納。 |
| **payouts** | HR | レース後 | `payout_amount`, `popularity` はレース確定後でないと入らない。 |
| **ticket_counts** | H1 | 確定後 | `ticket_count` は票数確定後の H1 で入る。 |
| **training_records** | HC, WC | 毎日 | 調教日・タイム等は HC/WC 受信時に投入。 |

### 運用上のポイント（全テーブル共通）

- **事後情報（post_ 付き）が null**: レース終了後の RA/SE がまだ来ていない。→ レース日以降の日付で再取得する。
- **マスタ連携で null（jockey_name, trainer_name, owner_cd 等）**: KS, CH, BN, UM 等を **SE より先に** ロードするか、同一バッチ内でマスタを先に取り込む。
- **オッズ・払戻・票数**: odds には単勝・複勝・枠連・馬連・ワイド・馬単の確定値（O1 単複枠＋O2〜O4）を投入。O1 時系列は odds_win_history。HR は payouts、H1 は ticket_counts。O5/O6/H6 はパースせず読み飛ばす。
- **派生フィールド（interval_days, post_speed_figure, post_pace_position_4c_ratio 等）**: データロード完了後に Python の data_loader で一括計算・更新する。日次更新または手動ロードのたびに実行される。DB 側のプロシージャは使用しない。詳細は [50-ml-features.md](50-ml-features.md) を参照すること。

---

## 7. 過去データ取得時の2パス処理

**現状の実装**: 過去データ取得では **データ種別 RACE のみ** を 1 回 JVOpen し、**2 パス**で処理する。

- **第1パス（phase=races）**: RA, SE, UM, KS, CH, BN, BR, CS, HC, WC を登録。O1〜O6, HR, H1, H6 はスキップする。
- **第2パス（phase=odds）**: 同一条件で再オープンし、O1 の単複枠確定値を odds に・単勝時系列を odds_win_history に、O2〜O4 を odds（馬連・ワイド・馬単の確定値）に、HR を payouts に、H1 を ticket_counts に登録。O5/O6/H6 は先頭 2 バイトで判定しパースせず読み飛ばす。RA, SE, マスタはスキップする。

**なぜ2パスか**:

1. **FK 制約** — odds / payouts / ticket_counts は `race_id` で races を参照するため、レース行が先に存在する必要がある。
2. **ストリーム順序の非保証** — JV-Data のストリーム内で「RA が必ず O1 より先に来る」とは限らない。

2 パスにすることで「第1パスで全レースを登録 → 第2パスで race_id を DB から事前投入したキャッシュで参照しつつオッズのみ投入」とし、ストリーム順に依存せず確実に投入できる。

---

## 関連ドキュメント

- [41-etl-records.md](41-etl-records.md): JV-Dataレコード種別と処理方法
- [42-etl-encoding.md](42-etl-encoding.md): 文字コード変換・正規化
- [43-etl-column-gap.md](43-etl-column-gap.md): スキーマカラムギャップ分析
- [44-odds-phase.md](44-odds-phase.md): オッズフェーズ処理詳細
- [45-jv-data-mapping-guide.md](45-jv-data-mapping-guide.md): JV-Dataマッピング更新ガイド
