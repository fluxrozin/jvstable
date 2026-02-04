# JV-Data では埋まらずスクレイピングが必要なカラム一覧

全テーブルにおいて、**JV-Data だけでは投入できず、スクレイピングまたは外部データで補完が必要なカラム**をテーブル別に整理する。設計書（10〜13-tables-*.md）、43-etl-column-gap.md、jv_data_mapping.csv、41-etl-records.md に基づく。

---

## 凡例

| 記号 | 意味 |
|------|------|
| **必須** | そのカラムを埋めるにはスクレイピング（または外部 API）が事実上必須である |
| **任意** | JV-Data で一部取得可能だが、取得タイミング・範囲の制約があり、過去分・一括補完には外部データが必要になり得る |
| **テーブル全体** | 当該テーブルは JV-Data にレコード種別がなく、行全体を外部で賄う想定である |

---

## 1. races（レース情報）

| カラム | 必要性 | 理由・補足 |
|--------|--------|------------|
| `weather_cd_before` | 任意 | WE（天候馬場状態変更）で取得可能だが**速報時のみ**。セットアップ・過去データの遡りでは WE が配信されないため未投入。過去分を埋めるには JRA 公式等のスクレイピングが必要になり得る。 |
| `track_condition_cd_before` | 任意 | 同上（WE 由来）。速報時のみ投入可能。 |
| `track_moisture_before` | 任意 | 同上（WE 由来）。速報時のみ投入可能。 |

その他の `races` カラムは JV-Data（RA / RC / WE 等）で投入可能。

---

## 2. race_entries（出走馬情報）

JV-Data（SE / WH 等）で主要カラムはすべて投入可能。**スクレイピング必須のカラムはなし**。  
派生カラム（`interval_days`, `post_speed_figure`, `post_pace_position_4c_ratio`）はデータロード後の Python 一括計算で投入する。

---

## 3. race_entries_extra（出走馬追加情報）

| カラム | 必要性 | 理由・補足 |
|--------|--------|------------|
| `stable_comment` | **必須** | 厩舎コメント（調教コメント等の自由文）。JV-Data に該当フィールドなし。調教映像・記者コメント・netkeiba 等のスクレイピングで補完する想定。 |
| `stable_comment_source` | **必須** | 厩舎コメントの出典（例: 調教映像、記者コメント、外部 API）。同上。 |
| `stable_comment_date` | **必須** | 厩舎コメントの日付（取得日または発表日）。同上。 |

※ 現行 ETL では本テーブルは投入対象外（設計上の将来拡張・手動投入用）。投入する場合は上記をスクレイピング等で埋める必要がある。

---

## 4. courses（コース情報）

| カラム | 必要性 | 理由・補足 |
|--------|--------|------------|
| `course_name` | **必須** | JV_CS_COURSE にはコース名が含まれない。例: 「東京 芝 2400m」。JRA 公式サイト・netkeiba 等のスクレイピングで補完（41-etl-records Phase 2）。 |
| `straight_distance` | **必須** | 直線距離（m）。JV-Data にない。分析に不可欠な物理定数として、JRA 公式サイト等の外部データで補完（10-tables-master, 41-etl-records）。 |
| `slope_max` | **必須** | 最大高低差（m）。同上。 |
| `rotation_direction` | **必須** | 回り（Right / Left / Straight）。同上。 |
| `full_gate` | **必須** | フルゲート頭数。同上。 |

`course_cd`, `track_cd`, `distance`, `modification_date`, `course_description` は JV-Data（CS）で投入可能。

---

## 5. course_records（コースレコードマスタ）

JV-Data（RC）で全カラム投入可能。**スクレイピング必須のカラムはなし**。

---

## 6. horses（馬情報）

JV_UM_UMA および jv_data_mapping.csv に基づき、**産地名（birthplace_name）は JV-Data の UM に SanchiName として存在**し、43-etl-column-gap ではローダーで投入済み（✅）とされている。  
**スクレイピング必須のカラムはなし**。  
（JVData_Struct.cs の SanchiName が UM の 963 バイト位置にあり、マッピング表に明示が無くとも ETL で設定している想定。）

---

## 7. jockeys（騎手情報）

JV_KS_KISYU で全カラム投入可能。**スクレイピング必須のカラムはなし**。

---

## 8. jockey_transfers（騎手所属履歴）

| 備考 | 必要性 | 理由・補足 |
|------|--------|------------|
| **テーブル全体** | **必須** | JV-Data に騎手所属履歴に相当するレコード種別がない。所属変更（フリー転向・厩舎変更）は JRA 発表・netkeiba 等のスクレイピングで取得する想定。全カラムが外部データ依存。 |

※ 現行 ETL では投入対象外（設計上の将来拡張・手動投入用）。

**スクレイピングなしの代替**: 手持ちの `race_entries` から、騎手×日付で「主に騎乗した trainer_cd」を集計し、所属期間の変化を検出して `jockey_transfers` を派生構築する方法がある。詳細は [10-tables-master.md §5 jockey_transfers「手持ちデータからの派生構築」](10-tables-master.md#5-jockey_transfers騎手所属履歴) を参照。

---

## 9. trainers（調教師情報）

JV_CH_CHOKYOSI で全カラム投入可能。**スクレイピング必須のカラムはなし**。

---

## 10. owners（馬主情報）

JV_BN_BANUSI で全カラム投入可能。**スクレイピング必須のカラムはなし**。

---

## 11. breeders（生産者情報）

JV_BR_BREEDER で全カラム投入可能。**スクレイピング必須のカラムはなし**。

---

## 12. training_records（調教記録）

| カラム | 必要性 | 理由・補足 |
|--------|--------|------------|
| `track_condition` | 要確認 | JV-Data: WC の BabaAround は「馬場周り（右/左）」として投入済み（43-etl-column-gap）。jv_data_mapping では「馬場状態」が External とされ、**調教馬場状態（良・稍重等）**に相当する項目は JV にないため、必要なら netkeiba 等で補完する。 |
| `evaluation_rank` | **必須** | 調教評価。JVData_Struct.cs に JV_HC_HANRO / JV_WC_WOOD 該当フィールドなし。jv_data_mapping: 「調教評価（JV-Data 仕様書に記載なし、外部データから補完）」→ External。 |
| `training_comment` | **必須** | 調教コメント。同上、JV に該当フィールドなし。jv_data_mapping: 「調教コメント（JV-Data 仕様書に記載なし、外部データから補完）」→ External。 |
| `race_id` | **必須** | 出走レース ID（推定）。JV の HC/WC 構造体に該当フィールドなし。どのレースに向けた調教かは外部情報・推論で補完する必要がある。 |

その他（horse_cd, training_date, lap_times 等）は JV-Data（HC / WC）で投入可能。

---

## 13. odds / odds_win_history / payouts / ticket_counts

JV-Data（O1〜O4, HR, H1 等）で投入可能。**スクレイピング必須のカラムはなし**。

---

## 14. ticket_counts_history（票数履歴）

JV_H1_HYOSU を時系列で蓄積すれば JV-Data のみで埋められる設計。現行 ETL では投入対象外のため未実装。**実装する場合は JV の H1 を逐次取り込めばよく、スクレイピング必須ではない**。  
（過去に遡って履歴を再構築する場合は、JV に過去の時系列が残っていないとスクレイピングが必要になり得る。）

---

## 15. ticket_sales_history（券種別売上履歴）

| 備考 | 必要性 | 理由・補足 |
|------|--------|------------|
| 券種別合計・総売上 | **要確認** | レースごとの券種別合計票数（プール）の推移。JV の H1 は「各馬の票数」であり、券種別の**合計売上**が構造体に含まれるかは JV 仕様次第。含まれない場合は JRA 発表・公式サイト等のスクレイピングで補完する必要がある。 |

※ 現行 ETL では投入対象外。

---

## 16. race_events（レース変更イベントログ）

設計上は JV_JC_INFO（騎手変更）、JV_WE_WEATHER（天候変更）等で投入可能。現行 ETL では投入しない。**過去分・セットアップ時の WE 由来項目**を埋めるには、WE が過去に配信されていないため、必要に応じて外部データ（スクレイピング）で補完する必要があり得る。

---

## 17. race_entry_snapshots（出走馬スナップショット履歴）

現行 ETL では投入対象外。予測用に直前状態を保存する場合は、JV の出馬表・オッズ等を時点ごとに保存すれば JV のみで賄える可能性が高い。**スクレイピング必須とは限らない**。

---

## 18. pedigree_closure / code_masters / dm_mining_predictions / tm_mining_predictions / error_logs / audit_logs / etl_watermarks

JV-Data または DB 内計算・プロシージャ・シードで賄う。**スクレイピング必須のカラムはなし**。

---

## まとめ表（スクレイピング必須）

| テーブル | カラム（または備考） | 補完想定ソース |
|----------|----------------------|----------------|
| **courses** | course_name, straight_distance, slope_max, rotation_direction, full_gate | JRA 公式・netkeiba 等（41-etl-records Phase 2） |
| **race_entries_extra** | stable_comment, stable_comment_source, stable_comment_date | 調教映像・記者コメント・netkeiba 等 |
| **jockey_transfers** | テーブル全体 | JRA 発表・netkeiba 等（所属履歴） |
| **training_records** | evaluation_rank, training_comment, race_id；場合により track_condition の詳細 | 調教評価・コメントは netkeiba 等；race_id は推論または外部情報 |
| **races**（任意・過去分） | weather_cd_before, track_condition_cd_before, track_moisture_before | WE は速報時のみのため、過去分は JRA 等で補完 |
| **ticket_sales_history**（要確認） | 券種別合計・総売上 | JV に無ければ JRA 発表等 |

---

## 関連ドキュメント

- [43-etl-column-gap.md](43-etl-column-gap.md): ETL で未投入のカラム一覧
- [41-etl-records.md](41-etl-records.md): Phase 2 外部データ補完（courses）
- [10-tables-master.md](10-tables-master.md): マスタテーブル定義（courses の外部補完方針）
- [11-tables-races.md](11-tables-races.md): race_entries_extra の定義
- [jv_data_mapping.csv](jv_data_mapping.csv): Mapping_Status = External の項目
