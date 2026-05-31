# レコード種別別ETL設計詳細

JV-Data の各レコード種別に対する ETL 処理（マッピング、処理フロー、バッファリング戦略、冗長フィールドの同期方法）を網羅的に定義する。全体アーキテクチャとフェーズ構成は [README.md](README.md) を参照すること。

---

## 目次

- [レコード種別別ETL設計詳細](#レコード種別別etl設計詳細)
  - [目次](#目次)
  - [全体アーキテクチャ](#全体アーキテクチャ)
    - [データフロー](#データフロー)
    - [フェーズ別レコード種別マッピング](#フェーズ別レコード種別マッピング)
    - [スキップリスト（read_loop.py）](#スキップリストread_looppy)
    - [バッチサイズ定数（`orchestration/constants.py`）](#バッチサイズ定数orchestrationconstantspy)
  - [1. レース詳細（RA）](#1-レース詳細ra)
  - [2. 馬毎レース情報（SE）](#2-馬毎レース情報se)
  - [3. オッズ情報（O1-O6）](#3-オッズ情報o1-o6)
  - [4. 払戻金情報（HR）](#4-払戻金情報hr)
  - [5. 票数情報（H1, H6）](#5-票数情報h1-h6)
  - [6. 調教記録（HC, WC）](#6-調教記録hc-wc)
  - [7. コース情報（CS）](#7-コース情報cs)
    - [データソースと役割](#データソースと役割)
    - [ETLフロー詳細](#etlフロー詳細)
      - [Phase 1: JV-Data ロード (必須)](#phase-1-jv-data-ロード-必須)
      - [Phase 2: 外部データ補完 (任意/ベストエフォート)](#phase-2-外部データ補完-任意ベストエフォート)
    - [JV_CS_COURSE マッピング](#jv_cs_course-マッピング)
  - [8. レコードマスタ（RC）](#8-レコードマスタrc)
  - [9. 繁殖馬マスタ（HN）](#9-繁殖馬マスタhn)
  - [10. マスタデータ（UM, KS, CH, BN, BR）](#10-マスタデータum-ks-ch-bn-br)
  - [11. マイニング予想（DM, TM）](#11-マイニング予想dm-tm)
  - [12. 除外情報（JG）](#12-除外情報jg)
  - [13. 速報系レコード（WH, WE, AV, JC, TC, CC）](#13-速報系レコードwh-we-av-jc-tc-cc)
    - [WH（馬体重）→ `race_entries`](#wh馬体重-race_entries)
    - [WE（天候・馬場状態）→ `races`](#we天候馬場状態-races)
    - [AV（出走取消・競走除外）→ `race_entries`](#av出走取消競走除外-race_entries)
    - [JC（騎手変更）→ `race_entries`](#jc騎手変更-race_entries)
    - [TC（発走時刻変更）→ `races`](#tc発走時刻変更-races)
    - [CC（コース変更）→ `races`](#ccコース変更-races)
  - [14. 出走別着度数（CK）](#14-出走別着度数ck)
  - [15. 開催スケジュール（YS）](#15-開催スケジュールys)
  - [16. 変更情報の取り込みフロー](#16-変更情報の取り込みフロー)
    - [騎手変更 (JV_JC_INFO)](#騎手変更-jv_jc_info)
    - [出走取消・競走除外 (JV_AV_INFO)](#出走取消競走除外-jv_av_info)
    - [天候・馬場状態変更 (JV_WE_WEATHER)](#天候馬場状態変更-jv_we_weather)
    - [発走時刻・コース変更 (JV_TC_INFO / JV_CC_INFO)](#発走時刻コース変更-jv_tc_info--jv_cc_info)
  - [17. スナップショット生成ポリシー](#17-スナップショット生成ポリシー)
  - [18. 地方・海外データの欠損対応](#18-地方海外データの欠損対応)
  - [関連ドキュメント](#関連ドキュメント)

---

## 全体アーキテクチャ

### データフロー

```
JV-Link COM → jvlink-bridge.exe (C#) → JSONL → parse_record() → Handler → Buffer → Loader → Database
```

C# ブリッジの詳細は [jvlink-bridge.md](jvlink-bridge.md) を参照すること。

### フェーズ別レコード種別マッピング

|   フェーズ   | 処理対象レコード                           | ハンドラ                   | バッファ                                      |
| :----------: | :----------------------------------------- | :------------------------- | :-------------------------------------------- |
| **masters**  | UM, KS, CH, BN, BR, RC                     | `handle_master_record()`   | `MasterBuffer`                                |
|  **races**   | RA, SE, CS, HC(skip), WC(skip), DM, TM, YS | `handle_race_record()` 等  | `RaceBuffer`, `CoursesBuffer`, `MiningBuffer` |
|  **stats**   | CK                                         | `handle_stats_record()`    | `StatsBuffer`                                 |
|   **odds**   | O1-O4, HR, H1, DM/TM(option=2)             | `handle_odds_record()` 等  | `OddsBuffer`                                  |
|  **mining**  | DM, TM                                     | `handle_mining_record()`   | `MiningBuffer`                                |
| **pedigree** | HN                                         | `handle_breeding_record()` | `BreedingBuffer`                              |

### スキップリスト（read_loop.py）

- **phase=races**: O1-O6, HR, H1, H6, WF をスキップ。RACE ストリーム内の CS/HC/WC もスキップ（COMM/SLOP/WOOD/YSCH で取り込むため）
- **phase=odds**: BR, BN, KS, CH, UM, CS, HC, WC, RA, SE, WF, JG, O5, O6, H6 をスキップ
- **phase=masters**: UM, KS, CH, BN, BR, RC 以外をスキップ
- **phase=stats**: CK のみ処理、他はすべてスキップ
- **phase=pedigree**: HN のみ処理、他はすべてスキップ

### バッチサイズ定数（`orchestration/constants.py`）

| 定数名                       | 値     | 用途                                                   |
| :--------------------------- | :----- | :----------------------------------------------------- |
| `MASTER_BATCH_UPSERT_SIZE`   | 1000   | マスタ系バッチ UPSERT の1回あたり件数                  |
| `MASTER_BATCH_COMMIT_SIZE`   | 3000   | マスタ系コミット間隔                                   |
| `RACES_BATCH_COMMIT_SIZE`    | 20     | レースフェーズのコミット間隔（レース数）               |
| `ODDS_BATCH_SIZE`            | 10000  | オッズ一括投入のバッチサイズ                           |
| `ODDS_COMMIT_EVERY_BATCHES`  | 10     | オッズコミット間隔（バッチ回数）                       |
| `ODDS_USE_COPY_STRATEGY`     | True   | COPY 戦略の有効化フラグ（`loaders/odds.py` で定義）    |
| `MINING_BATCH_UPSERT_SIZE`   | 2000   | マイニングバッチ UPSERT の1回あたり件数                |
| `MINING_BATCH_COMMIT_SIZE`   | 5000   | マイニングコミット間隔                                 |
| `BREEDING_BATCH_UPSERT_SIZE` | 1000   | 血統バッチ UPSERT の1回あたり件数                      |
| `BREEDING_BATCH_COMMIT_SIZE` | 5000   | 血統コミット間隔                                       |
| `STATS_BATCH_UPSERT_SIZE`    | 10000  | 出走別着度数バッチ UPSERT の1回あたり件数（COPY 戦略） |
| `STATS_BATCH_COMMIT_SIZE`    | 50000  | 出走別着度数コミット間隔                               |
| `JV_READ_BUFFER_SIZE`        | 110000 | JVRead バッファサイズ（H6対応）                        |

---

## 1. レース詳細（RA）

**レコードID**: `RA`
**構造体**: `JV_RA_RACE`
**提供タイミング**: 木曜〜（レース基本情報）
**ハンドラ**: `handle_race_record()`
**バッファ**: `RaceBuffer`
**ローダー**: `upsert_races_batch()`（`loaders/races/core.py`）

**ETL設計**:

1. **対象テーブル**: `races`
2. **処理フロー**:
   - `RaceBuffer` に RA レコードを蓄積し、後続の SE レコードと紐付けてバッチ処理する
   - `races` テーブルに対して `UPSERT`（INSERT ON CONFLICT）を実行
   - キー: `race_id`（YYYYMMDDJJRR形式、VARCHAR(12)）
   - `COALESCE(EXCLUDED.field, races.field)` で既存値を保持（NULL での上書きを防止）
   - **`data_division`**: monotonic merge（`max(既存, 新規)`）。詳細は [README.md](README.md) セクション 3.2
   - **`post_*` 列**: 新規区分 rank ≥ 既存 rank のときのみ更新（低区分再送で成績を消さない）
   - `course_records` テーブルからコースレコード（`record_category='2'`）を参照し、`post_record_type`・`post_record_time` を設定

3. **マッピング**:

   | JV-Data フィールド                | DB カラム                            | 特記                                 |
   | :-------------------------------- | :----------------------------------- | :----------------------------------- |
   | Year + MonthDay + JyoCD + RaceNum | `race_id`                            | YYYYMMDDJJRR形式で構築               |
   | KaisaiNengappi                    | `date`                               | Year + MonthDay → `YYYY-MM-DD`       |
   | JyoCD                             | `course_cd`                          |                                      |
   | Kaiji                             | `round_number`                       | 2桁ゼロ埋め                          |
   | Nichiji                           | `day_number`                         | 2桁ゼロ埋め                          |
   | RaceNum                           | `race_number`                        | 1-14の範囲でバリデーション           |
   | YoubiCD                           | `weekday_cd`                         |                                      |
   | Hondai                            | `race_name`                          |                                      |
   | Fukudai                           | `race_name_sub`                      |                                      |
   | Kakko                             | `race_name_bracket`                  |                                      |
   | HondaiEng                         | `race_name_eng`                      |                                      |
   | FukudaiEng                        | `race_name_sub_eng`                  |                                      |
   | KakkoEng                          | `race_name_bracket_eng`              |                                      |
   | Ryakusyo10                        | `race_name_short_10`                 |                                      |
   | Ryakusyo6                         | `race_name_short_6`                  |                                      |
   | Ryakusyo3                         | `race_name_short_3`                  |                                      |
   | Kubun                             | `race_type`                          |                                      |
   | GradeCD                           | `grade_cd`                           | A-L・空白のみ許可、不正値は NULL     |
   | GradeCDBefore                     | `grade_cd_before`                    | 同上                                 |
   | RaceTypeCd                        | `race_type_cd`                       |                                      |
   | QualificationCd                   | `qualification_cd`                   |                                      |
   | WeightClassCd                     | `weight_class_cd`                    |                                      |
   | EligibilityCodes[5]               | `eligibility_codes`                  | JSONB配列、全空なら NULL             |
   | EligibilityName                   | `eligibility_name`                   |                                      |
   | Kyori                             | `distance`                           |                                      |
   | KyoriBefore                       | `distance_before`                    |                                      |
   | TrackCD                           | `track_cd`                           |                                      |
   | TrackCDBefore                     | `track_cd_before`                    |                                      |
   | CourseTypeCd                      | `course_type_cd`                     |                                      |
   | CourseTypeCdBefore                | `course_type_cd_before`              |                                      |
   | TokuNum, Nkai                     | `graded_race_info`                   | JSONB: `[toku_num, nkai]`            |
   | HassoJikoku                       | `start_time`                         | HHMM形式文字列                       |
   | ─                                 | `start_time_value`                   | `start_time` から TIME 型に変換      |
   | HassoJikokuBefore                 | `start_time_before`                  |                                      |
   | TorokuTosu                        | `entry_count`                        |                                      |
   | ShussoTosu                        | `starter_count`                      |                                      |
   | TenkoCD                           | `weather_cd`                         |                                      |
   | BabaJoutaiCD                      | `track_condition_cd`                 |                                      |
   | TrackMoisture                     | `track_moisture`                     |                                      |
   | NyusenTosu                        | `post_finisher_count`                | 事後情報                             |
   | LapTime[25]                       | `post_lap_time`                      | NUMERIC[] 配列（÷10、小数1桁）       |
   | SteeplechaseMileTime              | `post_steeplechase_mile_time`        | 事後情報                             |
   | HaronTimeS3                       | `post_first_3f_time`                 | 事後情報                             |
   | HaronTimeS4                       | `post_first_4f_time`                 | 事後情報                             |
   | HaronTimeL3                       | `post_last_3f_time`                  | 事後情報                             |
   | HaronTimeL4                       | `post_last_4f_time`                  | 事後情報                             |
   | PrizeMoney[7]                     | `post_prize_money`                   | JSONB配列（×100、万円→円）           |
   | PrizeMoneyBefore[5]               | `post_prize_money_before`            | 同上                                 |
   | PrizeMoneyAdditional[5]           | `post_prize_money_additional`        | 同上                                 |
   | PrizeMoneyAdditionalBefore[3]     | `post_prize_money_additional_before` | 同上                                 |
   | CornerInfo[4]                     | `post_corner_info`                   | JSONB: `[{corner, syukaisu, jyuni}]` |
   | RecordUpdateType                  | `post_record_update_type`            | 事後情報                             |
   | ─                                 | `post_record_type`                   | `course_records` テーブルから参照    |
   | ─                                 | `post_record_time`                   | `course_records` テーブルから参照    |
   | RECORD_ID.MakeDate                | `jv_created_date`                    | ISO日付に変換                        |

---

## 2. 馬毎レース情報（SE）

**レコードID**: `SE`
**構造体**: `JV_SE_RACE_UMA`
**提供タイミング**: 木曜〜（出馬表・成績）
**ハンドラ**: `handle_race_record()`
**バッファ**: `RaceBuffer`（RA と紐付けて蓄積）
**ローダー**: `upsert_race_entries_batch()`（`loaders/races/entries.py`）

**ETL設計**:

1. **対象テーブル**: `race_entries`
2. **処理フロー**:
   - `RaceBuffer` に SE レコードを蓄積し、対応する RA レコードとバッチ処理する
   - `race_entries` テーブルに対して `UPSERT`（INSERT ON CONFLICT）を実行
   - キー: `(race_id, horse_number, race_date)`（パーティションキー含む）
   - `horse_number` が NULL（暫定出走）の場合は既存の NULL 行を UPDATE し、なければ INSERT
   - ゴーストレコード（`is_stub=TRUE`）を事前にバッチ作成（`ensure_stub_masters_for_race_entries_batch()`）
   - 冗長フィールド（`jockey_name`, `trainer_name` 等）を同期
   - **`data_division`**: monotonic merge（`loaders/data_division.py`）。`7` 確定後に `2` が再送されても区分は `7` を維持する
   - **`post_*` 列**: 新規区分 rank ≥ 既存 rank のときのみ更新。事前情報（騎手・斤量等）は常に更新可

3. **マッピング**:

   | JV-Data フィールド    | DB カラム                     | 特記                                                           |
   | :-------------------- | :---------------------------- | :------------------------------------------------------------- |
   | RACE_ID               | `race_id`                     | YYYYMMDDJJRR形式                                               |
   | RACE_ID → race_date   | `race_date`                   | 冗長化フィールド                                               |
   | RACE_ID → jyo_cd      | `course_cd`                   | 冗長化フィールド                                               |
   | RECORD_ID.record_type | `data_division`               | monotonic merge（`1`〜`7` は昇順のみ更新。`0`/`9` は常に反映） |
   | Wakuban               | `bracket_number`              | 1-8でバリデーション                                            |
   | Umaban                | `horse_number`                | 1-18でバリデーション、範囲外は NULL（暫定）                    |
   | KettoNum              | `horse_cd`                    | **必須**                                                       |
   | Bamei                 | `horse_name`                  |                                                                |
   | SymbolCd              | `horse_symbol_cd`             |                                                                |
   | SexCd                 | `horse_sex_cd`                |                                                                |
   | BreedCd               | `breed_cd`                    |                                                                |
   | CoatColorCd           | `coat_color_cd`               |                                                                |
   | Age                   | `horse_age`                   |                                                                |
   | BelongingCd           | `region_cd`                   |                                                                |
   | ChokyosiCode          | `trainer_cd`                  |                                                                |
   | ChokyosiRyakusyo      | `trainer_short_name`          |                                                                |
   | ─                     | `trainer_name`                | `trainers` テーブルから取得（冗長化）                          |
   | BanusiCode            | `owner_cd`                    |                                                                |
   | BanusiName            | `owner_name`                  |                                                                |
   | Fukusyoku             | `clothing_info`               |                                                                |
   | Futan                 | `impost_weight`               | ≥1000→÷100, ≥100→÷10、40.0-80.0 でクランプ                     |
   | FutanBefore           | `impost_weight_before`        | 同上の正規化                                                   |
   | Blinker               | `blinker`                     |                                                                |
   | KisyuCode             | `jockey_cd`                   |                                                                |
   | KisyuCodeBefore       | `jockey_cd_before`            |                                                                |
   | KisyuRyakusyo         | `jockey_short_name`           |                                                                |
   | KisyuNameBefore       | `jockey_name_before`          |                                                                |
   | ─                     | `jockey_name`                 | `jockeys` テーブルから取得（冗長化）                           |
   | MinaraiCD             | `apprentice_cd`               |                                                                |
   | MinaraiCDBefore       | `apprentice_cd_before`        |                                                                |
   | Bataiju               | `body_weight`                 | 300-700 の範囲外は NULL                                        |
   | ZogenSa（符号）       | `weight_diff_sign`            |                                                                |
   | ZogenSa（差）         | `weight_diff`                 |                                                                |
   | IjyoCD                | `exception_cd`                | 空なら "0"                                                     |
   | ─                     | `is_cancelled`                | `exception_cd` が "1","2","3" なら TRUE                        |
   | Odds                  | `odds`                        | ÷10（例: 3521 → 352.1）                                        |
   | Ninki                 | `popularity`                  |                                                                |
   | ChakuJyuni（入線）    | `post_finish_order`           | 事後情報                                                       |
   | KakuteiJyuni          | `post_final_position`         | 1-18 でバリデーション                                          |
   | DJType                | `post_dead_heat_type`         |                                                                |
   | DJCount               | `post_dead_heat_count`        |                                                                |
   | ─                     | `post_is_dead_heat`           | `post_dead_heat_count > 0` なら TRUE                           |
   | Time                  | `post_time`                   | HHMM形式文字列                                                 |
   | ─                     | `post_time_sec`               | `post_time` から秒（float）に変換                              |
   | ChakusaCD             | `post_margin_cd`              |                                                                |
   | ─                     | `post_margin_length`          | `post_margin_cd` からコード変換（例: "1\_\_" → 1.00）          |
   | ChakusaCDPlus         | `post_margin_plus_cd`         |                                                                |
   | ChakusaCDPlusPlus     | `post_margin_plus_plus_cd`    |                                                                |
   | Jyuni1c               | `post_position_1c`            | 通過順位                                                       |
   | Jyuni2c               | `post_position_2c`            |                                                                |
   | Jyuni3c               | `post_position_3c`            |                                                                |
   | Jyuni4c               | `post_position_4c`            |                                                                |
   | Honsyokin             | `post_prize_money`            | ×100（万円→円）                                                |
   | Fukasyokin            | `post_prize_money_additional` | ×100                                                           |
   | KohanS4F              | `post_last_4f_time`           | 事後情報                                                       |
   | KohanS3F              | `post_last_3f_time`           | 事後情報                                                       |
   | WinnerInfo[3]         | `post_winner_info`            | JSONB: `[{horse_cd, horse_name}]`                              |
   | ─                     | `post_winner_horse_cd`        | `post_winner_info` の先頭 horse_cd                             |
   | TimeDiff              | `post_time_diff_sec`          | ÷10、小数1桁                                                   |
   | RecordUpdateType      | `post_record_update_type`     |                                                                |
   | DMType                | `post_dm_type`                | レース確定後の確定値（post\_ プレフィックス）                  |
   | DMTime                | `post_dm_time`                | レース確定後の確定値（post\_ プレフィックス）                  |
   | DMErrorPlus           | `post_dm_error_plus`          | レース確定後の確定値（post\_ プレフィックス）                  |
   | DMErrorMinus          | `post_dm_error_minus`         | レース確定後の確定値（post\_ プレフィックス）                  |
   | DMRank                | `post_dm_rank`                | レース確定後の確定値（post\_ プレフィックス）                  |
   | RunningStyleType      | `running_style_type`          |                                                                |
   | RECORD_ID.MakeDate    | `jv_created_date`             | ISO日付に変換                                                  |

4. **冗長フィールドの同期**（`sync_race_entries_redundant_batch()`）:
   - `race_date`: `races.race_date` から取得（必須）
   - `jockey_name`: `jockeys.jockey_name` から取得。名前キャッシュにより同一バッチ内で重複クエリを回避
   - `trainer_name`: `trainers.trainer_name` から取得。同上
   - `track_cd`, `distance`, `track_condition_cd`: `races` テーブルから同期

5. **RaceBuffer のバッチ処理フロー**:
   1. ゴーストレコード作成（バッチ）
   2. 騎手・調教師名の一括取得（キャッシュ活用）
   3. `races` UPSERT（バッチ）
   4. `race_entries` UPSERT（レース単位、名前は取得済み）
   5. 冗長フィールド同期（バッチ）
   6. 20 レースごとにコミット

---

## 3. オッズ情報（O1-O6）

**レコードID**: `O1`（単複枠）、`O2`（馬連）、`O3`（ワイド）、`O4`（馬単）、`O5`（3連複）、`O6`（3連単）
**提供タイミング**: 発売中（速報系）
**ハンドラ**: `handle_odds_record()`
**バッファ**: `OddsBuffer`
**ローダー**: `upsert_odds_batch()`（`loaders/odds.py`）

**投入方針**:

- **O1**: 単勝・複勝・枠連の確定値を `odds` に、単勝の時系列を `odds_win_history` に投入
- **O2-O4**: 馬連・ワイド・馬単の確定値を `odds` に投入
- **O5/O6/H6**: パーサーは実装済みだが、ハンドラで処理対象外（`_ODDS_SKIP` に含まれる）。DB に投入しない

**ETL設計**:

1. **対象テーブル**:
   - `odds`（確定値）
   - `odds_win_history`（単勝オッズの時系列データ）

2. **処理フロー**:
   - `OddsBuffer` にレコードを蓄積し、`ODDS_BATCH_SIZE`（10000行）ごとにバッチ UPSERT
   - `ODDS_COMMIT_EVERY_BATCHES`（10バッチ）ごとにコミット
   - キー: `(race_id, odds_type, horse_numbers, race_date)`

3. **マッピング**:

   | レコード  | odds_type            | horse_numbers              | 値カラム                       |
   | :-------- | :------------------- | :------------------------- | :----------------------------- |
   | O1 単勝   | `'win'`              | `[馬番]`                   | `odds_value`（÷10）            |
   | O1 複勝   | `'place'`            | `[馬番]`                   | `odds_low`, `odds_high`（÷10） |
   | O1 枠連   | `'quinella_bracket'` | `[枠番, 枠番]`             | `odds_value`（÷10）            |
   | O2 馬連   | `'quinella'`         | `[馬番, 馬番]`（ソート済） | `odds_value`（÷10）            |
   | O3 ワイド | `'wide'`             | `[馬番, 馬番]`（ソート済） | `odds_low`, `odds_high`（÷10） |
   | O4 馬単   | `'exacta'`           | `[馬番, 馬番]`（順序保持） | `odds_value`（÷10）            |

   **オッズ変換**: JV-Data のオッズ値は10倍整数（例: 3521 → 352.1）。`odds_jv_to_float()` で÷10に変換する。

---

## 4. 払戻金情報（HR）

**レコードID**: `HR`
**構造体**: `JV_HR_PAY`
**提供タイミング**: レース後
**ハンドラ**: `handle_odds_record()`
**バッファ**: `OddsBuffer`（`_payout_buffer`）
**ローダー**: `upsert_payouts_batch()`（`loaders/odds.py`）

**ETL設計**:

1. **対象テーブル**: `payouts`
2. **処理フロー**:
   - `OddsBuffer` の `_payout_buffer` に蓄積してバッチ UPSERT
   - キー: `(race_id, payout_type, horse_numbers)`

3. **マッピング**:

   | 券種                     | payout_type          | horse_numbers                    | 特記 |
   | :----------------------- | :------------------- | :------------------------------- | :--- |
   | 単勝（PayTansyo[3]）     | `'win'`              | `[馬番]`                         |      |
   | 複勝（PayFukusyo[5]）    | `'place'`            | `[馬番]`                         |      |
   | 枠連（PayWakuren[3]）    | `'quinella_bracket'` | `[枠番, 枠番]`                   |      |
   | 馬連（PayUmaren[3]）     | `'quinella'`         | `[馬番, 馬番]`（ソート済）       |      |
   | ワイド（PayWide[7]）     | `'wide'`             | `[馬番, 馬番]`（ソート済）       |      |
   | 馬単（PayUmatan[6]）     | `'exacta'`           | `[馬番, 馬番]`（順序保持）       |      |
   | 3連複（PaySanren[3]）    | `'trio'`             | `[馬番, 馬番, 馬番]`（ソート済） |      |
   | 3連単（PaySanrentan[6]） | `'trifecta'`         | `[馬番, 馬番, 馬番]`（順序保持） |      |

   **horse_numbers の順序**: quinella, wide, trio はソート済み。exacta, trifecta は順序保持（着順に意味があるため）。

---

## 5. 票数情報（H1, H6）

**レコードID**: `H1`（全賭式票数）、`H6`（3連単票数）
**提供タイミング**: 確定後
**ハンドラ**: `handle_odds_record()`（H1 のみ。H6 は `_ODDS_SKIP` に含まれるため蓄積系 ETL では処理されない）
**ローダー**: `loaders/odds.py`（即時 UPDATE、バッファリングなし）

**ETL設計**:

1. **対象テーブル**:
   - `races.post_ticket_pools`（H1: 7券種合計を JSONB で投入。H6 は蓄積系 ETL では未投入）

2. **処理フロー**:
   - H1: HyoTotal（7券種合計・返還）を `races.post_ticket_pools` に UPDATE
   - H6: パーサーは実装済みだが、`_ODDS_SKIP` に含まれるため蓄積系 ETL では DB に投入されない。リアルタイム取得時にのみ使用される可能性がある
   - `post_ticket_pools` は `COALESCE(post_ticket_pools, '{}'::jsonb) || :pools` でマージする
   - JV-Data の票数単位（百円）を **円** に変換して格納する
   - 馬番別の個別票数は `odds` テーブルのオッズ値と `post_ticket_pools` のプール合計から導出可能なため、別テーブルには保存しない
   - **バッファリングせず即時 UPDATE** する（OddsBuffer 内で直接処理）

3. **マッピング**:
   - `RaceID` → `race_id`
   - `HyoTotal[0-6]` → `post_ticket_pools.{券種}.total`（×100、百円→円に変換）
   - `HyoTotal[7-13]` → `post_ticket_pools.{券種}.refund`（×100、百円→円に変換）

---

## 6. 調教記録（HC, WC）

**レコードID**: `HC`（坂路）、`WC`（ウッドチップ等）
**提供タイミング**: 毎日
**ハンドラ**: `handle_training_record()`
**バッファ**: `TrainingBuffer`（未使用）

**注意**: HC/WC（調教データ）はデータ量が莫大なため、現状ではロードをスキップしている。ハンドラは常に `False` を返し、バッファへの蓄積を行わない。以下のETL設計は将来の実装に備えたものである。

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

**レコードID**: `CS`
**構造体**: `JV_CS_COURSE`
**ハンドラ**: `handle_courses_record()`
**バッファ**: `CoursesBuffer`（phase=races 時）
**ローダー**: `upsert_course()`（`loaders/courses.py`）

### データソースと役割

| 優先度 | ソース名       | 構造体/URL       | 取得データ                                         | 役割                                             |
| :----: | -------------- | ---------------- | -------------------------------------------------- | ------------------------------------------------ |
| **1**  | **JV-Data**    | **JV_CS_COURSE** | 競馬場CD, トラックCD, 距離, 改修年月日, コース説明 | **ベースレコード作成**（信頼性高・停止リスク低） |
| **2**  | **外部データ** | netkeiba等       | 直線距離, 高低差, フルゲート                       | **物理定数の補完 (UPDATE)**（分析用付加情報）    |

### ETLフロー詳細

#### Phase 1: JV-Data ロード (必須)

1. **入力**: `JV_CS_COURSE` (レコードID: CS)
2. **処理**:
   - phase=races 時は `CoursesBuffer` でバッチ処理（`MASTER_BATCH_UPSERT_SIZE`=1000件ごと）
   - phase=races 以外は即時 `upsert_course()` で個別処理
   - `courses` テーブルに対して `UPSERT` (INSERT ON CONFLICT) を実行
   - `course_cd`, `track_cd`, `distance` をキーとする
3. **完了状態**:
   - 全ての有効なコースレコードが存在する状態
   - この時点でシステム（レース分析等）は稼働可能となる（物理定数はNULLの状態）

#### Phase 2: 外部データ補完 (任意/ベストエフォート)

より高度な分析に必要な物理定数を外部サイトから取得し、既存レコードを更新する。

1. **入力**: Webスクレイピング (Playwright)
2. **処理**:
   - Phase 1で作成されたレコードに対し、`UPDATE` を実行
   - 対象カラム: `straight_distance`, `elevation_diff`, `full_gate` 等
3. **リスク対策 (Fail-Soft)**:
   - DOM構造変更等でスクレイピングが失敗しても、Phase 1のデータが保護されているため、システム全体は停止しない

### JV_CS_COURSE マッピング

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
**ハンドラ**: `handle_master_record()`
**バッファ**: `MasterBuffer`
**ローダー**: `upsert_course_records_batch()`（`loaders/masters/`）

**ETL設計**:

1. **対象テーブル**: `course_records`
2. **処理フロー**:
   - phase=masters で DIFF/DIFN を開いた際に RC レコードをパースし、`MasterBuffer` に蓄積
   - `MASTER_BATCH_UPSERT_SIZE`（1000件）ごとにバッチ UPSERT、`MASTER_BATCH_COMMIT_SIZE`（3000件）ごとにコミット
   - キー: `(course_cd, track_cd, distance, record_category)`
   - 重複行は `dedupe_rows_by_key()` で最後の出現が優先
3. **マッピング**:
   - RACE_ID（オフセット13, 16バイト）内の `JyoCD` → `course_cd`
   - `Kyori` → `distance`
   - `TrackCD` → `track_cd`
   - `RecKubun` → `record_category`（1:基準タイム, 2:コースレコードのみ投入。3:参考・4:備考はスキップ）
   - `RecTime` → `record_time`
   - RACE_ID から `set_race_id`, `set_date` を生成
4. **データ区分**: `0`（該当レコード削除）の場合はスキップする。

---

## 9. 繁殖馬マスタ（HN）

**レコードID**: `HN`
**構造体**: `JV_HN_HANSYOKU`（繁殖馬マスタ、251バイト）
**提供タイミング**: 随時（データ種別 BLDN ストリーム）
**ハンドラ**: `handle_breeding_record()`
**バッファ**: `BreedingBuffer`
**ローダー**: `upsert_breeding_horses_batch()`（`loaders/breeding.py`）

**ETL設計**:

1. **対象テーブル**: `breeding_horses`
2. **処理フロー**:
   - phase=pedigree で BLDN ストリームを取得した際に HN レコードをパースし、`BreedingBuffer` に蓄積
   - `BREEDING_BATCH_UPSERT_SIZE`（1000件）ごとにバッチ UPSERT、`BREEDING_BATCH_COMMIT_SIZE`（5000件）ごとにコミット
   - キー: `breeding_reg_no`（繁殖登録番号）
3. **マッピング**:
   - 繁殖登録番号（項番4）→ `breeding_reg_no`
   - 血統登録番号（KettoNum）→ `horse_cd`（horses.horse_cd に対応。外国繁殖馬等は NULL）
   - 馬名 → `horse_name`
   - 父馬繁殖登録番号（項番18）→ `sire_breeding_reg_no`
   - 母馬繁殖登録番号（項番19）→ `dam_breeding_reg_no`

**注意**: HN は masters フェーズでは処理しない。`load-data --phase pedigree` で BLDN を取得し、HN のみを `breeding_horses` に投入する。

---

## 10. マスタデータ（UM, KS, CH, BN, BR）

**レコードID**: `UM`（競走馬）、`KS`（騎手）、`CH`（調教師）、`BN`（馬主）、`BR`（生産者）
**提供タイミング**: 随時（データ種別 DIFF/DIFN）
**ハンドラ**: `handle_master_record()`
**バッファ**: `MasterBuffer`（レコード種別ごとに個別バッファ）
**ローダー**: `loaders/masters/` 配下の各種バッチ関数

**ETL設計**:

1. **対象テーブル・キー**:

   | レコード | テーブル   | 主キー       | ローダー関数              |
   | :------- | :--------- | :----------- | :------------------------ |
   | UM       | `horses`   | `horse_cd`   | `upsert_horses_batch()`   |
   | KS       | `jockeys`  | `jockey_cd`  | `upsert_jockeys_batch()`  |
   | CH       | `trainers` | `trainer_cd` | `upsert_trainers_batch()` |
   | BN       | `owners`   | `owner_cd`   | `upsert_owners_batch()`   |
   | BR       | `breeders` | `breeder_cd` | `upsert_breeders_batch()` |

2. **処理フロー**:
   - `MasterBuffer` にレコード種別ごとに蓄積
   - `MASTER_BATCH_UPSERT_SIZE`（1000件）ごとにバッチ UPSERT（`insertmanyvalues` 最適化）
   - `MASTER_BATCH_COMMIT_SIZE`（3000件）ごとにコミット
   - 重複行は `dedupe_rows_by_key()` で最後の出現が優先（Last Write Wins）
   - 全レコード種別で単一コネクション・トランザクションを共有

3. **UPSERT パターン**:
   - `INSERT ... ON CONFLICT DO UPDATE SET ...`
   - 主キー以外の全カラムを更新
   - ゴーストレコード（`is_stub=TRUE`）も正規データで上書き

4. **`horses.status` の変換ロジック**:
   - 他のマスタ（`jockeys`, `trainers`）は JV-Data の `DelKubun` をそのまま `deletion_type` として保持する
   - `horses` のみ ETL 時に `DelKubun` → `status` に変換する（`deletion_type` カラムは存在しない）
   - 変換表: `'0'` → `'active'`（現役）、`'1'` → `'retired'`（抹消）、空/NULL → `NULL`（未確定）

5. **ゴーストレコード（スタブ）**:
   - SE ロード時に未登録のマスタコード（`horse_cd`, `jockey_cd`, `trainer_cd`, `owner_cd`）があれば、`is_stub=TRUE` でスタブを自動作成
   - `ensure_stub_masters_for_race_entries_batch()` でバッチ処理（既存コードを先にチェックし、不足分のみ INSERT）
   - 後続のマスタロードで正規データに上書きされる

---

## 11. マイニング予想（DM, TM）

**レコードID**: `DM`（タイム型予想）、`TM`（対戦型予想）
**ハンドラ**: `handle_mining_record()`
**バッファ**: `MiningBuffer`（DM/TM 別バッファ）
**ローダー**: `loaders/mining.py`

**ETL設計**:

1. **対象テーブル**:

   | レコード | テーブル                |
   | :------- | :---------------------- |
   | DM       | `dm_mining_predictions` |
   | TM       | `tm_mining_predictions` |

2. **処理フロー**:
   - phase=races, mining, または odds（option=2）で処理
   - `MiningBuffer` に DM/TM 別に蓄積
   - `MINING_BATCH_UPSERT_SIZE`（2000件）ごとにバッチ UPSERT、`MINING_BATCH_COMMIT_SIZE`（5000件）ごとにコミット
   - 単一コネクションを DM/TM で共有

---

## 12. 除外情報（JG）

**レコードID**: `JG`
**構造体**: `JV_JG_JOGAISHA`
**ハンドラ**: `handle_jg_record()`
**バッファ**: なし（即時 UPDATE）

**ETL設計**:

1. **対象テーブル**: `race_entries`
2. **処理フロー**:
   - バッファリングせず即時に `UPDATE` を実行
   - `exception_cd` と `is_cancelled = TRUE` を設定
   - `race_id` と `horse_cd` で対象行を特定（`horse_number` ではなく `horse_cd` で検索）
   - 更新失敗時はログに警告を出力し、処理を継続（Fail-Soft）

---

## 13. 速報系レコード（WH, WE, AV, JC, TC, CC）

**ハンドラ**: 蓄積系 `load-data` では `route_record` にルーティングされない。`loaders/speed_report.py` の `apply_*` は **リアルタイム**（`cli/realtime.py` の `save_realtime_records`）から呼び出す。AV の UPDATE 本体は `apply_av_exception()` に共通化する。
**バッファ**: なし（即時 UPDATE）
**ローダー**: `loaders/speed_report.py`
**処理条件**: リアルタイム取得時のみ使用

### WH（馬体重）→ `race_entries`

| フィールド     | カラム             | 特記                 |
| :------------- | :----------------- | :------------------- |
| HorseNumber    | WHERE 条件         |                      |
| BodyWeight     | `body_weight`      | 0 または 999 は NULL |
| WeightDiffSign | `weight_diff_sign` |                      |
| WeightDiff     | `weight_diff`      | 999 は NULL          |

### WE（天候・馬場状態）→ `races`

| フィールド             | カラム                      | 特記                                       |
| :--------------------- | :-------------------------- | :----------------------------------------- |
| race_id_prefix         | WHERE 条件                  | `LIKE prefix_pattern` で該当レース全件更新 |
| WeatherCd              | `weather_cd`                | COALESCE で既存値保持                      |
| TrackConditionCd       | `track_condition_cd`        | COALESCE で既存値保持                      |
| WeatherCdBefore        | `weather_cd_before`         |                                            |
| TrackConditionCdBefore | `track_condition_cd_before` |                                            |

### AV（出走取消・競走除外）→ `race_entries`

| フィールド  | カラム         | 特記                                                          |
| :---------- | :------------- | :------------------------------------------------------------ |
| ExceptionCd | `exception_cd` | 事由区分先頭 1 文字（`JiyuKubun`）。空なら `"1"` をデフォルト |
| ─           | `is_cancelled` | 常に `TRUE`                                                   |
| ─           | `race_events`  | `realtime` 経由時のみ `CANCEL` イベントを記録                 |

**ローダー**: `loaders/speed_report.py` の `apply_av_exception()`。`race_id`・`horse_number`・`race_date` で UPDATE する（`race_date` 省略時は 0 件）。

**realtime**: `cli/realtime.py` の `_update_exception()` → `apply_av_exception()`。0 件時は警告。1 件以上で `race_events` にペイロード `horse_no`, `exception_cd` を記録。

**管理 UI**: 出馬表は既定で当該行をクエリ除外。`include_cancelled=1` で表示可能（[../admin-ui/README.md](../admin-ui/README.md)）。

### JC（騎手変更）→ `race_entries`

| フィールド             | カラム                 | 特記                  |
| :--------------------- | :--------------------- | :-------------------- |
| JockeyCd（変更後）     | `jockey_cd`            | COALESCE で既存値保持 |
| JockeyName（変更後）   | `jockey_name`          | COALESCE で既存値保持 |
| ApprenticeCd（変更後） | `apprentice_cd`        | COALESCE で既存値保持 |
| JockeyCdBefore         | `jockey_cd_before`     |                       |
| JockeyNameBefore       | `jockey_name_before`   |                       |
| ApprenticeCdBefore     | `apprentice_cd_before` |                       |

### TC（発走時刻変更）→ `races`

| フィールド      | カラム              | 特記                  |
| :-------------- | :------------------ | :-------------------- |
| StartTime       | `start_time`        | COALESCE で既存値保持 |
| StartTimeBefore | `start_time_before` |                       |

### CC（コース変更）→ `races`

| フィールド     | カラム            | 特記                  |
| :------------- | :---------------- | :-------------------- |
| Distance       | `distance`        | COALESCE で既存値保持 |
| TrackCd        | `track_cd`        | COALESCE で既存値保持 |
| DistanceBefore | `distance_before` |                       |
| TrackCdBefore  | `track_cd_before` |                       |

---

## 14. 出走別着度数（CK）

**レコードID**: `CK`
**構造体**: `JV_CK_UMA`
**提供タイミング**: レース後
**ストリーム**: SNAP（旧フォーマット）→ SNPN（新フォーマット）
**ハンドラ**: `handle_stats_record()`
**バッファ**: `StatsBuffer`
**ローダー**: `upsert_race_entry_stats_batch()`（`loaders/stats.py`）

**ETL設計**:

- DIFF/DIFN と同じ 2 段階取得方式で CK レコードを取得する
  - 第 1 段階: SNAP で CK を取得（旧フォーマット、6864 バイト）
  - 第 2 段階: SNPN で CK を取得（新フォーマット、6870 バイト。Upsert で上書き）
- 差分は生産者セクション（BreederCode 8→6, BreederName_Co 72→70, BreederName 72→70 で合計 −6 バイト）のみ
- CK データは **2004 年以降のデータのみ** 提供される
- COPY FROM STDIN → ステージングテーブル → INSERT ON CONFLICT（WHERE EXISTS）方式で高速投入
- races テーブルに存在しない `race_id` は SQL レベルで除外される（FK 違反が発生しない）
- ウォーターマークベースの増分取得（masters/pedigree と同様）

**投入先テーブル**: `race_entry_stats`

| パース元フィールド                    | DBカラム                              | 備考                             |
| :------------------------------------ | :------------------------------------ | :------------------------------- |
| race_id                               | `race_id`                             | レースID（12桁）                 |
| horse_cd                              | `horse_cd`                            | 馬コード                         |
| race_date                             | `race_date`                           | レース日付（パーティションキー） |
| `horse_finish_*`                      | `horse_finish_*`                      | 馬の着度数統計（JSONB）          |
| jockey_cd                             | `jockey_cd`                           | 騎手コード                       |
| `jockey_year_*` / `jockey_career_*`   | `jockey_year_*` / `jockey_career_*`   | 騎手年度・通算成績（JSONB）      |
| trainer_cd                            | `trainer_cd`                          | 調教師コード                     |
| `trainer_year_*` / `trainer_career_*` | `trainer_year_*` / `trainer_career_*` | 調教師年度・通算成績（JSONB）    |
| owner_cd                              | `owner_cd`                            | 馬主コード                       |
| `owner_year_*` / `owner_career_*`     | `owner_year_*` / `owner_career_*`     | 馬主年度・通算成績（JSONB）      |
| breeder_cd                            | `breeder_cd`                          | 生産者コード                     |
| `breeder_year_*` / `breeder_career_*` | `breeder_year_*` / `breeder_career_*` | 生産者年度・通算成績（JSONB）    |

---

## 15. 開催スケジュール（YS）

**レコードID**: `YS`
**構造体**: `JV_YS_SCHEDULE`（382バイト）
**提供タイミング**: 随時（データ種別 YSCH ストリーム）
**ハンドラ**: `handle_schedule_record()`
**バッファ**: なし（即時 UPDATE）
**ローダー**: `apply_ys_schedule()`（`loaders/schedule.py`）

**ETL設計**:

1. **対象テーブル**: `races`、`race_entries`（中止・削除時の伝播）
2. **処理フロー**:
   - phase=races の補助ストリーム（YSCH）取得時に YS レコードをパースし、即時 UPDATE を実行
   - `race_id_prefix`（YYYYMMDDJJ 形式、レース番号なし）で一致する全レースを対象とする
   - `data_division` に応じて以下の処理を行う:
     - `'9'`（開催中止）: 該当日・場の全レースを中止扱いに更新し、`race_entries` にも `data_division` を伝播する
     - `'0'`（削除）: 該当日・場の全レースの `data_division` を `'0'` に更新し、`race_entries` にも伝播する
     - その他: `weekday_cd` を更新し、`race_entries` の冗長フィールドを再同期する

3. **マッピング**:

   | JV-Data フィールド      | DB カラム / 処理 | 特記                                               |
   | :---------------------- | :--------------- | :------------------------------------------------- |
   | Year + MonthDay + JyoCD | `race_id_prefix` | WHERE 条件（LIKE 検索）                            |
   | DataKubun               | `data_division`  | 1:予定(年末) 2:予定(直前) 3:終了 9:開催中止 0:削除 |
   | YoubiCD                 | `weekday_cd`     |                                                    |
   | JyusyoInfo[3]           | `graded_races`   | 重賞情報（最大3レース分。JSONB として参照用）      |

**注意**: YS は `parse_record()` ディスパッチャで `parse_ys()` を呼び出してパースされる。レース番号を含まない `RACE_ID2` 形式のため、`race_id_prefix` でのプレフィックス一致検索を行う。

---

## 16. 変更情報の取り込みフロー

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

## 17. スナップショット生成ポリシー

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

## 18. 地方・海外データの欠損対応

地方交流戦や海外競馬データ取り込み時は、JV-Dataのキー体系や補助データに欠損が生じる。以下の方針でNULL許容・緩和運用を行う。

- **所属・トレセン区分**:
  - `region_cd` は 1:関東, 2:関西, 3:地方, 4:外国 を採用（NULL許容）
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

- [README.md](README.md): ETL 概要・データフロー・フェーズ構成
- [jvlink-bridge.md](jvlink-bridge.md): C# ブリッジの仕様
- [encoding.md](encoding.md): 文字コード変換・正規化
- [column-gap.md](column-gap.md): カラム取得ギャップ分析
- [テーブル定義（マスタ）](../database/tables-master.md)
- [テーブル定義（レース）](../database/tables-races.md)
- [テーブル定義（オッズ）](../database/tables-odds.md)
- [テーブル定義（補助）](../database/tables-auxiliary.md)
- [リレーション](../database/relationships.md)
- [命名規則](../database/naming.md)
- [クエリパターン](../database/query-patterns.md)
- `references/JVData_IF_Specifications.pdf`: JV-Link API 仕様書
- `references/JVData_Struct.cs`: JV-Data 構造体定義
