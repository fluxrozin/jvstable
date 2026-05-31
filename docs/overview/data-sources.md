# データソース仕様

JV-Link を正本としたデータソースの方針、option/phase の使い分け、レコード種別、スクレイピング副本の概要を定義する。ETL の実装詳細は [ETL ドキュメント](../etl/README.md) を参照すること。

---

## 1. データソースの方針

### 1.1 正本と副本

| 種別                         | データソース       | 位置付け                                                                                             |
| ---------------------------- | ------------------ | ---------------------------------------------------------------------------------------------------- |
| **正本（Primary Source）**   | JV-Link (JV-Data)  | すべてのデータの第一ソース。C# ブリッジ（`jvlink-bridge/`）経由で JV-Link COM API を呼び出し取得する |
| **副本（Secondary Source）** | Web スクレイピング | JV-Data に存在しない項目の補完用                                                                     |

### 1.2 設計原則

- JV-Data を正本とし、外部データはあくまで補完用の副本と位置付ける
- 外部サイトの仕様変更によるシステム停止リスクを最小化する（Fail-Soft 設計）
- スクレイピングは利用規約を遵守し、サーバー負荷に配慮した設計とする

---

## 2. JV-Link の option 引数

JV-Link の `JVOpen` メソッドの `option` 引数を使い分け、取得対象を制御する。JVOpen/JVRead 等の COM API 呼び出しは C# ブリッジ（`jvlink-bridge/`）が担当し、Python 側（`infra/jra_api.py`）は JSON Lines プロトコルでブリッジプロセスと通信する。詳細は [C# ブリッジ](../etl/jvlink-bridge.md) を参照。

**option ごとに指定可能な dataspec は JV-Data 仕様書で定義されている**（`references/JVData_Specifications_class.csv` の下部「■JV-Link JVOpenメソッドで指定可能なoptionとdataspec」を参照）。

| option | 名称                     | 用途                                                           | CLI オプション |
| ------ | ------------------------ | -------------------------------------------------------------- | -------------- |
| 1      | 通常                     | fromtime で指定した期間のレース・マスタ増分を取得              | （既定）       |
| 4      | セットアップ・サイレント | RACE は 1986 年以降の全履歴を一括ストリーム。DIFN はマスタ全件 | `--setup`      |

option=1 は「指定期間のスナップショット」を取得する方式のため、取得タイミングは実行時刻に依存する。レース当日のオッズ・馬体重・変更情報を取りたい場合は、option=1 を定間隔で実行する運用で対応する。

**日付範囲（start と end が同一日）**: 開始日と終了日に同一日を指定することは有効である。実装では「開始日の前日 00:00:00」を fromtime の起点とし、RACE 用には `YYYYMMDDhhmmss-YYYYMMDDhhmmss` の範囲（終了日 23:59:59 まで）を JVOpen に渡す。そのため同一日指定でもその日は取得対象に含まれる。詳細は [commands.md](../operations/commands.md) の load-data セクションを参照。

### 2.1 初回構築時

`--setup` を指定すると option=4 で取得する。

```bash
# マスタ（全件）
uv run jvstable load-data --start-date 1986-01-01 --end-date 1986-01-01 --phase masters --setup

# レース・オッズ・マイニング（全履歴）
uv run jvstable load-data --start-date 1986-01-01 --end-date 2025-12-31 --setup
```

### 2.2 通常更新時

`--setup` なしで期間を指定すると option=1 で増分取得する。

```bash
uv run jvstable load-data --start-date 2025-01-01 --end-date 2025-12-31
```

---

## 3. phase の使い分け

`load-data` の `--phase` オプションで取得対象を制御する。

| phase        | 取得対象                                                                                                                                                                | データ種別                 | 保存先                                                      |
| ------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------- | ----------------------------------------------------------- |
| **省略**     | 一連実行。--setup でないときは masters → pedigree → races → stats → odds → mining。--setup 時は races → stats → odds → mining のみ（マスタ・血統は別コマンドで1回だけ） | -                          | -                                                           |
| **masters**  | マスタ（DIFF → DIFN）                                                                                                                                                   | UM, KS, CH, BN, BR, RC     | horses, jockeys, trainers, owners, breeders, course_records |
| **pedigree** | 血統（BLOD → BLDN）                                                                                                                                                     | HN                         | breeding_horses                                             |
| **races**    | レース・出走馬（RACE）                                                                                                                                                  | RA, SE, CS, DM, TM, JG, YS | races, race_entries, courses, dm/tm_mining_predictions      |
| **stats**    | 出走別着度数（SNAP → SNPN）                                                                                                                                             | CK                         | race_entry_stats                                            |
| **odds**     | オッズ・払戻・票数（RACE option=2）                                                                                                                                     | O1〜O4, HR, H1, H6         | odds, odds_win_history, payouts, races.post_ticket_pools    |
| **mining**   | マイニング予想（MING）                                                                                                                                                  | DM, TM                     | dm_mining_predictions, tm_mining_predictions                |

### 3.1 推奨する実行順序

1. **masters** を最初に実行（騎手名・調教師名の冗長化に必要）
2. **masters** → **pedigree** → **races** → **stats** → **odds** → **mining** の順（`--phase` 省略で一連実行される）
3. mining フェーズ完了後、**apply-views** → **refresh-statistics** → **refresh-derived** が自動実行される

---

## 4. レコード種別一覧

### 4.1 蓄積系レコード

| レコードID | 名称                   | 構造体                 | 提供タイミング | 投入対象                                                        |
| :--------: | ---------------------- | ---------------------- | -------------- | --------------------------------------------------------------- |
|     RA     | レース詳細             | JV_RA_RACE             | 木曜〜         | ✅                                                              |
|     SE     | 馬毎レース情報         | JV_SE_RACE_UMA         | 木曜〜         | ✅                                                              |
|     HR     | 払戻                   | JV_HR_PAY              | レース後       | ✅                                                              |
|     H1     | 票数1                  | JV_H1_HYOSU_ZENKAKE    | 確定後         | ✅                                                              |
|     H6     | 票数6                  | JV_H6_HYOSU_SANRENTAN  | 確定後         | ✅（3連単合計・返還を races.post_ticket_pools に JSONB マージ） |
|     O1     | オッズ1（単複枠）      | JV_O1_ODDS_TANFUKUWAKU | 発売中         | ✅                                                              |
|     O2     | オッズ2（馬連）        | JV_O2_ODDS_UMAREN      | 発売中         | ✅                                                              |
|     O3     | オッズ3（ワイド）      | JV_O3_ODDS_WIDE        | 発売中         | ✅                                                              |
|     O4     | オッズ4（馬単）        | JV_O4_ODDS_UMATAN      | 発売中         | ✅                                                              |
|     O5     | オッズ5（3連複）       | JV_O5_ODDS_SANREN      | 発売中         | ❌（投入しない）                                                |
|     O6     | オッズ6（3連単）       | JV_O6_ODDS_SANRENTAN   | 発売中         | ❌（投入しない）                                                |
|     UM     | 競走馬マスタ           | JV_UM_UMA              | 随時           | ✅                                                              |
|     KS     | 騎手マスタ             | JV_KS_KISYU            | 随時           | ✅                                                              |
|     CH     | 調教師マスタ           | JV_CH_CHOKYOSI         | 随時           | ✅                                                              |
|     BR     | 生産者マスタ           | JV_BR_BREEDER          | 随時           | ✅                                                              |
|     BN     | 馬主マスタ             | JV_BN_BANUSI           | 随時           | ✅                                                              |
|     CS     | コース情報             | JV_CS_COURSE           | 随時           | ✅                                                              |
|     HC     | 坂路調教               | JV_HC_HANRO            | 毎日           | ❌（将来実装予定）                                              |
|     WC     | ウッドチップ調教       | JV_WC_WOOD             | 毎日           | ❌（将来実装予定）                                              |
|     DM     | タイム型マイニング予想 | JV_DM_INFO             | 前日〜当日     | ✅                                                              |
|     TM     | 対戦型マイニング予想   | JV_TM_INFO             | 前日〜当日     | ✅                                                              |

### 4.2 速報系レコード

| レコードID | 名称               | 構造体         | 提供タイミング | 備考                                                                                                    |
| :--------: | ------------------ | -------------- | -------------- | ------------------------------------------------------------------------------------------------------- |
|     WH     | 馬体重             | JV_WH_BATAIJYU | 当日発表時     | race_entries に反映                                                                                     |
|     WE     | 天候馬場状態       | JV_WE_WEATHER  | 随時           | races に反映（速報時のみ）                                                                              |
|     AV     | 出走取消・競走除外 | JV_AV_INFO     | 発生時（0B14） | race_entries に反映（`realtime` → `apply_av_exception`、[realtime.md](../operations/realtime.md) §4.3） |
|     JC     | 騎手変更           | JV_JC_INFO     | 発生時         | race_entries に反映                                                                                     |
|     TC     | 発走時刻変更       | JV_TC_INFO     | 発生時         | races に反映                                                                                            |
|     CC     | コース変更         | JV_CC_INFO     | 発生時         | races に反映                                                                                            |

---

## 5. JV-Data構造体のテーブルマッピング

JV-Dataの30以上の構造体を、テーブル統合・分離の判断を経て25テーブル + 11MV + 12VIEW に整理している。以下に構造体とテーブルの対応を示す。

### 5.1 racesテーブルに統合（5構造体）

| JV-Data構造体      | 用途                               | 統合フィールド                                                                   | 情報区分 |
| ------------------ | ---------------------------------- | -------------------------------------------------------------------------------- | -------- |
| **JV_RC_RECORD**   | レースのレコードタイム情報         | `post_record_type`, `post_record_time`, `post_record_update_type`                | 事後情報 |
| **JV_WE_WEATHER**  | 天候・馬場状態の変更情報           | `weather_cd_before`, `track_condition_cd_before`, `track_moisture_before`        | 事前情報 |
| **JV_CC_INFO**     | コース（距離・トラック）の変更情報 | `distance_before`, `track_cd_before`, `course_type_cd_before`                    | 事前情報 |
| **JV_TC_INFO**     | 発走時刻の変更情報                 | `start_time_before`                                                              | 事前情報 |
| **JV_YS_SCHEDULE** | 開催スケジュール情報               | `weekday_cd`, `qualification_cd`, `weight_class_cd`, `graded_race_info`（JSONB） | 事前情報 |

**注**: JV_YS_SCHEDULE のパーサーは `parsers/schedule.py` に実装済みである。`weekday_cd` 等の該当フィールドは JV_RA_RACE の解析時にも取得している（両方から更新可能）。`data_division='9'`（開催中止）の場合は、該当日・場の全レースの `data_division` を `'9'` に更新する。

### 5.2 race_entriesテーブルに統合（4構造体）

| JV-Data構造体      | 用途                           | 統合フィールド                                                                                                                                                        | 情報区分           |
| ------------------ | ------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------ |
| **JV_JC_INFO**     | 騎手変更の情報                 | `jockey_cd_before`, `jockey_name_before`, `apprentice_cd_before`                                                                                                      | 事前情報           |
| **JV_WH_BATAIJYU** | レース前の馬体重情報           | `body_weight`, `weight_diff_sign`, `weight_diff`                                                                                                                      | 事前情報           |
| **JV_AV_INFO**     | 出走取消や競走除外の情報       | `exception_cd`, `is_cancelled`                                                                                                                                        | 事前情報           |
| **JV_DM_INFO**     | データマイニングによる予想情報 | `post_dm_type`, `post_dm_time`, `post_dm_error_plus`, `post_dm_error_minus`, `post_dm_rank`, `running_style_type`（`race_entries` は確定値として `post_dm_*` を使用） | 事後情報（確定値） |

### 5.3 race_entries_extraテーブルに分離

| データ                       | 用途                   | 統合フィールド                                  | 出典       | 情報区分 |
| ---------------------------- | ---------------------- | ----------------------------------------------- | ---------- | -------- |
| **厩舎コメント**             | 厩舎コメント           | `kb_stable_comment`, `kb_stable_comment_source` | 競馬ブック | 事前情報 |
| **談話評価**                 | 関係者談話に基づく評価 | `kb_discourse_evaluation`                       | 競馬ブック | 事前情報 |
| **調教短評**                 | 調教内容の短い評価     | `kb_training_brief`                             | 競馬ブック | 事前情報 |
| **調教解説**                 | 調教内容の詳細な解説   | `kb_training_analysis`                          | 競馬ブック | 事前情報 |
| **厩舎コメント（netkeiba）** | 厩舎コメント           | `nk_stable_comment`                             | netkeiba   | 事前情報 |
| **厩舎評価（netkeiba）**     | 厩舎の評価             | `nk_stable_evaluation`                          | netkeiba   | 事前情報 |
| **調教短評（netkeiba）**     | 調教内容の短い評価     | `nk_training_brief`                             | netkeiba   | 事前情報 |
| **調教評価（netkeiba）**     | 調教の評価             | `nk_training_evaluation`                        | netkeiba   | 事前情報 |

**分離理由**: 長文テキストである厩舎コメントや使用頻度が低い談話評価はサイズが大きく使用頻度が低いため、`race_entries`のテーブルスキャン効率を維持するために分離する。

### 5.4 別テーブルとして管理

| JV-Data構造体              | 用途                                  | テーブル名                  | 備考                                               |
| -------------------------- | ------------------------------------- | --------------------------- | -------------------------------------------------- |
| **JV_UM_UMA**              | 馬マスタ（賞金・着回数・3代血統含む） | `horses`                    | マスターテーブル                                   |
| **JV_KS_KISYU**            | 騎手マスタ                            | `jockeys`                   | マスターテーブル                                   |
| **JV_CH_CHOKYOSI**         | 調教師マスタ                          | `trainers`                  | マスターテーブル                                   |
| **JV_BR_BREEDER**          | 生産者マスタ                          | `breeders`                  | マスターテーブル                                   |
| **JV_BN_BANUSI**           | 馬主マスタ                            | `owners`                    | マスターテーブル                                   |
| **JV_HN_HANSYOKU**         | 繁殖馬マスタ                          | `breeding_horses`           | 血統閉包4・5代拡張用                               |
| **JV_CS_COURSE**           | コース情報                            | `courses`                   | コース物理特性                                     |
| **JV_RC_RECORD**           | コースレコード                        | `course_records`            | レコードタイム管理（racesにも一部統合）            |
| **JV_O1_ODDS_TANFUKUWAKU** | 単勝・複勝・枠連オッズ                | `odds` / `odds_win_history` | 確定値→odds、単勝履歴→odds_win_history             |
| **JV_O2_ODDS_UMAREN**      | 馬連オッズ                            | `odds`                      | 確定値のみ                                         |
| **JV_O3_ODDS_WIDE**        | ワイドオッズ                          | `odds`                      | 確定値のみ                                         |
| **JV_O4_ODDS_UMATAN**      | 馬単オッズ                            | `odds`                      | 確定値のみ                                         |
| **JV_O5_ODDS_SANREN**      | 3連複オッズ                           | —                           | パーサー実装済み、**ローダー未投入**（データ量大） |
| **JV_O6_ODDS_SANRENTAN**   | 3連単オッズ                           | —                           | パーサー実装済み、**ローダー未投入**（データ量大） |
| **JV_HR_PAY**              | 払戻金情報                            | `payouts`                   | 最新値のみ保存                                     |
| **JV_H1_HYOSU_ZENKAKE**    | 票数（全賭式合計）                    | `races.post_ticket_pools`   | 7券種の合計・返還を JSONB で格納                   |
| **JV_H6_HYOSU_SANRENTAN**  | 票数（3連単合計）                     | `races.post_ticket_pools`   | 3連単の合計・返還を JSONB マージで格納             |
| **JV_HC_HANRO**            | 坂路調教の情報                        | `training_records`          | 時系列データ                                       |
| **JV_WC_WOOD**             | ウッドチップ調教の情報                | `training_records`          | 時系列データ、HC と同一テーブル                    |
| **JV_DM_INFO**             | タイム型データマイニング予想          | `dm_mining_predictions`     | race_entries にも一部統合                          |
| **JV_TM_INFO**             | 対戦型データマイニング予想            | `tm_mining_predictions`     | 独立テーブル                                       |

### 5.5 統計マテリアライズドビュー（race_entries から集計）

| ソース                         | MV名                           | 備考                                 |
| ------------------------------ | ------------------------------ | ------------------------------------ |
| `race_entries` 集計            | `mv_horse_statistics`          | 馬の着度数統計                       |
| `race_entries` 集計            | `mv_jockey_statistics`         | 騎手の着度数統計                     |
| `race_entries` 集計            | `mv_trainer_statistics`        | 調教師の着度数統計                   |
| `race_entries` 集計            | `mv_jockey_trainer_statistics` | 騎手×調教師コンビ統計                |
| `race_entries` 集計            | `mv_jockey_course_statistics`  | 騎手別コース成績統計                 |
| `race_entries` 集計            | `mv_jockey_statistics_period`  | 騎手期間別統計（30/90/365日）        |
| `race_entries` + `horses` 集計 | `mv_broodmare_sire_statistics` | 母父（BMS）統計                      |
| `races` 展開                   | `mv_ml_features`               | ML用フラットビュー（JSONB→数値展開） |

**注**: JV_CK_UMA（出走別着度数）のパーサーは実装済みであり、`race_entry_stats` テーブルに投入される。統計 MV はこれとは別に `race_entries` から集計した統計を提供する。

### 5.6 統合のメリット

1. **テーブル数の最適化**: JV-Dataの30以上の構造体を25テーブル + 11MV + 12VIEW に整理
2. **クエリの簡素化**: JOINの回数を削減、関連データを1つのテーブルから取得可能
3. **データの整合性**: 関連データを同じテーブルに保存することで整合性を確保
4. **I/O効率の向上**: 使用頻度の低いデータを分離し、テーブルスキャン効率を改善

---

## 6. スクレイピング（副本データソース）

JV-Data に存在しない項目を補完するためのスクレイピング機能を実装している。

| ソース             | 取得内容         | 保存先                                                                 | 状態     |
| ------------------ | ---------------- | ---------------------------------------------------------------------- | -------- |
| netkeiba           | レース名         | `races.race_name_netkeiba`                                             | 実装済み |
| 競馬ブック         | 厩舎の話（談話） | `race_entries_extra`（`kb_discourse_evaluation`, `kb_stable_comment`） | 実装済み |
| 西田式スピード指数 | スピード指数     | `race_entries.post_speed_figure_nishida`                               | 実装済み |

### 6.1 設計原則

- JV-Data を正本、スクレイピングは副本
- 取得失敗時もメイン処理を止めない（Fail-Soft）
- レート制限（Sleep）を実装し、サーバー負荷に配慮

### 6.2 将来拡張候補

- 馬場指数・他社指数
- コース物理特性（直線距離・高低差等）

詳細は [../scraping/README.md](../scraping/README.md) を参照する。

---

## 7. 関連ドキュメント

- プロダクト仕様: [product.md](product.md)
- アーキテクチャ: [architecture.md](architecture.md)
- ETL 概要: [../etl/README.md](../etl/README.md)
- レコード別 ETL: [../etl/records.md](../etl/records.md)
- テーブル定義（マスタ）: [../database/tables-master.md](../database/tables-master.md)
- テーブル定義（レース系）: [../database/tables-races.md](../database/tables-races.md)
- JV-Data 仕様書: プロジェクトルート `references/` を参照
