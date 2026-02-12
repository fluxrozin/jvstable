# 命名規則

本ドキュメントでは、データベースの命名規則を定義する。フィールド名、テーブル名、オブジェクト名、レースID形式、JV-Dataとのマッピングルール、データ型対応を規定する。

正本は `schemas/init.sql`（テーブル定義）および各ローダー実装（`src/jvstable/loaders/`）である。本ドキュメントは規則と代表例を示すものであり、全カラムの網羅的リストは `init.sql` を参照すること。

---

## 目次

1. [フィールド名の統一ルール](#フィールド名の統一ルール)
2. [テーブル名・オブジェクト名の命名規則](#テーブル名オブジェクト名の命名規則)
3. [レースID形式](#レースid形式)
4. [JV-Data → データベース フィールドマッピング](#jv-data--データベース-フィールドマッピング)
5. [JV-Data仕様書とのデータ型対応](#jv-data仕様書とのデータ型対応)

---

## フィールド名の統一ルール

### 基本規則

| 規則               | 例                        | 説明                                                                 |
| ------------------ | ------------------------- | -------------------------------------------------------------------- |
| スネークケース     | `horse_name`, `race_date` | 全フィールドで統一する                                               |
| 英語名             | `jockey_cd`, `trainer_cd` | 国際的に理解しやすい名称を採用する                                   |
| コード系フィールド | `jockey_cd`, `course_cd`  | コード値は**必ず**`_cd`サフィックスを使用する（`_code`は使用しない） |

### 識別子のサフィックス（`_id` / `_cd` / `_no`）

| サフィックス | 用途                                        | 型                     | 例                                               |
| ------------ | ------------------------------------------- | ---------------------- | ------------------------------------------------ |
| `_id`        | 複合要素を結合して生成された識別子          | VARCHAR または INTEGER | `race_id` (VARCHAR(12), YYYYMMDDJJRR形式)        |
| `_cd`        | JV-Dataで定義されたコード体系に基づく識別子 | VARCHAR                | `horse_cd`, `jockey_cd`, `course_cd`, `track_cd` |
| `_no`        | 登録番号系の識別子                          | VARCHAR                | `breeding_reg_no`（繁殖登録番号）                |

### 時系列・状態に関するプレフィックス／サフィックス

| パターン               | 例                                                       | 説明                                           |
| ---------------------- | -------------------------------------------------------- | ---------------------------------------------- |
| `post_` プレフィックス | `post_final_position`, `post_time`, `post_prize_money`   | レース後確定情報（事後情報）に**必ず**付与する |
| `_before` サフィックス | `jockey_cd_before`, `track_cd_before`, `grade_cd_before` | 変更前の値を保持するフィールドに付与する       |

### 派生値・変換値のサフィックス

| パターン               | 例                                 | 説明                                         |
| ---------------------- | ---------------------------------- | -------------------------------------------- |
| `_sec` サフィックス    | `post_time_sec`, `record_time_sec` | 文字列タイムから変換した秒数（DECIMAL型）    |
| `_value` サフィックス  | `start_time_value`                 | 文字列から変換した型付き値（TIME型など）     |
| `_length` サフィックス | `post_margin_length`               | コード値から換算した数値（着差の馬身数など） |

### 名称フィールドのバリエーション

| パターン         | 例                                            | 説明                |
| ---------------- | --------------------------------------------- | ------------------- |
| `_name`          | `horse_name`, `jockey_name`                   | 標準名称            |
| `_short_name`    | `jockey_short_name`, `trainer_short_name`     | 略称                |
| `_name_phonetic` | `horse_name_phonetic`, `jockey_name_phonetic` | フリガナ            |
| `_name_eng`      | `horse_name_eng`, `jockey_name_eng`           | 英語名              |
| `_name_co`       | `breeder_name_co`, `owner_name_co`            | 法人名（Corporate） |
| `_name_kana`     | `horse_name_kana`（`breeding_horses`）        | 半角カナ名          |

### BOOLEAN フィールド

| パターン                  | 例                                   | 説明             |
| ------------------------- | ------------------------------------ | ---------------- |
| `is_` プレフィックス      | `is_stub`, `is_cancelled`, `is_free` | 状態を表す真偽値 |
| `post_is_` プレフィックス | `post_is_dead_heat`                  | 事後情報の真偽値 |

### 集計・統計フィールド

| パターン                | 例                                                                | 説明                           |
| ----------------------- | ----------------------------------------------------------------- | ------------------------------ |
| `total_` プレフィックス | `total_flat_prize`, `total_starts`, `total_wins`                  | 累計値                         |
| `_count` サフィックス   | `race_count`, `running_style_front_count`, `post_dead_heat_count` | 個数・回数                     |
| `_total` サフィックス   | `total_flat_prize`, `total_steeple_prize`                         | 合計値                         |
| `_rate` サフィックス    | `win_rate`, `place_rate`, `show_rate`                             | 比率（マテリアライズドビュー） |

### 共通カラム

全テーブルに共通するカラムパターン:

| カラム            | 型                       | 説明                                            |
| ----------------- | ------------------------ | ----------------------------------------------- |
| `created_at`      | TIMESTAMP WITH TIME ZONE | レコード作成日時                                |
| `updated_at`      | TIMESTAMP WITH TIME ZONE | レコード更新日時（トリガーで自動更新）          |
| `jv_created_date` | DATE                     | JV-Dataデータ作成年月日（yyyymmdd形式から変換） |
| `is_stub`         | BOOLEAN                  | ゴーストレコードフラグ（マスタテーブルのみ）    |

### カラム名の略語・ドメイン用語

カラム名に使用する略語・ドメイン固有の用語を以下に定義する。

| 略語・用語             | 正式名称      | 使用箇所                                                                                                             | 説明                                                                       |
| ---------------------- | ------------- | -------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------- |
| `dm`                   | Data Mining   | `post_dm_type`, `post_dm_time`, `post_dm_rank`, `post_dm_error_plus`, `post_dm_error_minus`, `dm_mining_predictions` | JV-Data のデータマイニング予想。走破タイム・順位を予測する                 |
| `tm`                   | Target Mining | `tm_score`, `tm_mining_predictions`                                                                                  | JV-Data のターゲットマイニング予想。スコアで予測する                       |
| `discourse_evaluation` | 談話評価      | `race_entries_extra.discourse_evaluation`                                                                            | 関係者談話（厩舎関係者・記者等）に基づく出走馬の評価。スクレイピングで取得 |

---

## テーブル名・オブジェクト名の命名規則

### テーブル名

- **スネークケース・複数形**: すべてのテーブルは複数形で統一する

| 分類             | テーブル名                                            | 説明                                             |
| ---------------- | ----------------------------------------------------- | ------------------------------------------------ |
| マスタ           | `horses`, `jockeys`, `trainers`, `breeders`, `owners` | 主要マスタ                                       |
| マスタ           | `courses`, `course_records`, `code_masters`           | コース・コードマスタ                             |
| マスタ           | `breeding_horses`                                     | 繁殖馬マスタ                                     |
| レース           | `races`                                               | レース情報                                       |
| レース           | `race_entries`                                        | 出走馬情報（パーティション）                     |
| レース           | `race_entries_extra`                                  | 出走馬追加情報（厩舎コメント等、パーティション） |
| オッズ           | `odds`                                                | オッズ確定値                                     |
| オッズ           | `odds_win_history`                                    | 単勝オッズ履歴（パーティション）                 |
| 払戻             | `payouts`                                             | 払戻金情報                                       |
| 調教             | `training_records`                                    | 調教記録                                         |
| 予想             | `dm_mining_predictions`                               | タイム型データマイニング予想                     |
| 予想             | `tm_mining_predictions`                               | 対戦型データマイニング予想                       |
| 血統             | `pedigree_closure`                                    | 血統閉包テーブル                                 |
| イベント         | `race_events`                                         | レース変更イベントログ（パーティション）         |
| スナップショット | `race_entry_snapshots`                                | 出走馬スナップショット履歴（パーティション）     |
| 監査             | `error_logs`, `audit_logs`                            | エラー・監査ログ                                 |
| ETL              | `etl_watermarks`                                      | 増分取得用水準                                   |

### テーブル名プレフィックスの使用方針

テーブル内のコンテキストが明確な場合は、カラム名にテーブル名プレフィックスを省略する。

**コンテキストが明確な場合（省略）**:

- `races.year`, `races.month_day`: `races`テーブル内で`date`から自動生成されるため、コンテキストが明確である
- `race_entries.interval_days`: `race_entries`テーブル内で前走からの日数を表すため、コンテキストが明確である

**コンテキストが不明確な場合（プレフィックス付与）**:

- `race_entries.race_date`: `races.race_date`から冗長化されたフィールドのため、`race_`プレフィックスを付与する
- `race_entries.race_id`: `races.race_id`を参照するため、`race_`プレフィックスを付与する

### ビュー・マテリアライズドビュー

| プレフィックス | 例                                                                               | 説明                   |
| -------------- | -------------------------------------------------------------------------------- | ---------------------- |
| `v_`           | `v_race_entries_valid`, `v_horse_previous_races`, `v_race_entries_with_pedigree` | 通常のビュー           |
| `v_graph_`     | `v_graph_pedigree_edges`, `v_graph_hetero_edges`                                 | グラフ分析用ビュー     |
| `mv_`          | `mv_horse_statistics`, `mv_jockey_statistics`, `mv_ml_features`                  | マテリアライズドビュー |

### インデックス

| プレフィックス | 命名規則                      | 例                                                      |
| -------------- | ----------------------------- | ------------------------------------------------------- |
| `idx_`         | `idx_{テーブル名}_{カラム名}` | `idx_race_entries_horse_date`, `idx_horses_sire_cd`     |
| `idx_mv_`      | `idx_mv_{MV名}_{カラム名}`    | `idx_mv_horse_statistics_pk`, `idx_mv_ml_features_date` |
| `uk_`          | `uk_{テーブル名}_{用途}`      | `uk_race_entries_unique`, `uk_races_unique`             |

### 制約

| プレフィックス | 命名規則                     | 例                                                       |
| -------------- | ---------------------------- | -------------------------------------------------------- |
| `fk_`          | `fk_{テーブル名}_{カラム名}` | `fk_race_entries_race_id`, `fk_race_entries_horse_cd`    |
| `chk_`         | `chk_{検証内容}`             | `chk_race_number`, `chk_horse_number`, `chk_body_weight` |

### トリガー

| プレフィックス | 命名規則            | 例                                                                |
| -------------- | ------------------- | ----------------------------------------------------------------- |
| `trg_`         | `trg_{動作}_{対象}` | `trg_update_updated_at`, `trg_ensure_jockey_exists_before_insert` |

### プロシージャ・関数

| パターン    | 例                                                           | 説明                 |
| ----------- | ------------------------------------------------------------ | -------------------- |
| `refresh_`  | `refresh_pedigree_closure()`, `refresh_all_statistics()`     | データ再構築         |
| `ensure_`   | `ensure_jockey_exists()`, `ensure_horse_exists()`            | ゴーストレコード作成 |
| `update_`   | `update_updated_at_column()`, `update_descendant_pedigree()` | 更新処理             |
| `sync_`     | `sync_redundant_fields()`                                    | データ同期           |
| `generate_` | `generate_race_id()`                                         | 識別子生成           |

---

## レースID形式

`race_id`は**12桁の日付ベース形式**を採用する。

**形式**: `YYYYMMDDJJRR` (VARCHAR(12))

| 位置  | 桁数 | 内容         | JV-Data対応 | 例               |
| ----- | ---- | ------------ | ----------- | ---------------- |
| 1-4   | 4    | 年           | `Year`      | `2026`           |
| 5-8   | 4    | 月日         | `MonthDay`  | `0601`（6月1日） |
| 9-10  | 2    | 競馬場コード | `JyoCd`     | `06`（中山）     |
| 11-12 | 2    | レース番号   | `RaceNum`   | `01`             |

**例**: `202606010601` = 2026年6月1日 中山(06) 1R(01)

### JV-Data → race_id 変換ロジック

JV-Dataの`JV_RA_RACE`構造体から`race_id`を生成する:

```sql
-- 変換ロジック（ETL処理時）
CREATE OR REPLACE FUNCTION generate_race_id(
    p_year VARCHAR(4),
    p_month_day VARCHAR(4),
    p_course_cd VARCHAR(2),
    p_race_number INTEGER
) RETURNS VARCHAR(12) AS $$
BEGIN
    RETURN LPAD(p_year, 4, '0') ||
           LPAD(p_month_day, 4, '0') ||
           LPAD(p_course_cd, 2, '0') ||
           LPAD(p_race_number::VARCHAR, 2, '0');
END;
$$ LANGUAGE plpgsql IMMUTABLE;
```

**JV-Dataフィールドとの対応**:

| JV-Dataフィールド | データ型   | 変換方法                           | 例           |
| ----------------- | ---------- | ---------------------------------- | ------------ |
| `Year`            | VARCHAR(4) | そのまま使用                       | `'2026'`     |
| `MonthDay`        | VARCHAR(4) | そのまま使用（4桁ゼロ埋め）        | `'0601'`     |
| `JyoCd`           | VARCHAR(2) | そのまま使用（2桁ゼロ埋め）        | `'06'`       |
| `RaceNum`         | INTEGER    | INTEGER→VARCHAR変換後、2桁ゼロ埋め | `1` → `'01'` |

**注意事項**:

- `RaceNum`は1-14の整数値であるため、2桁ゼロ埋めが必要である
- 変換後の`race_id`は常に12桁の文字列となる
- 順延レースは順延先の日付で新しい`race_id`が生成される（別レースとして管理）

### 採用理由

- 日付が`race_id`に直接含まれるため、日付範囲でのフィルタリングが容易である
- JV-Dataの`Year`+`MonthDay`+`JyoCd`+`RaceNum`から直接構築可能であり、回次・日次の不要な複雑さを排除できる
- 視認性が高く、デバッグやログ確認が容易である

---

## JV-Data → データベース フィールドマッピング

すべてのフィールド名を国際的に理解しやすい英語名に統一する。データ取り込み時にローダー（`src/jvstable/loaders/`）でマッピング処理を行う。

以下は代表的なフィールドを示す。全カラムの定義は `schemas/init.sql` を参照すること。

### レース情報（races）

| JV-Data（ローマ字） | データベース（英語）          | 説明                                                                                                                       |
| ------------------- | ----------------------------- | -------------------------------------------------------------------------------------------------------------------------- |
| `JyoCd`             | `course_cd`                   | 競馬場コード                                                                                                               |
| `Kaiji`             | `round_number`                | 回次                                                                                                                       |
| `Nichiji`           | `day_number`                  | 日次                                                                                                                       |
| `RaceNum`           | `race_number`                 | レース番号                                                                                                                 |
| `YoubiCd`           | `weekday_cd`                  | 曜日コード                                                                                                                 |
| `KigoCd`            | `qualification_cd`            | 競走記号コード                                                                                                             |
| `JyuryoCd`          | `weight_class_cd`             | 重量種別コード                                                                                                             |
| `JyusyoInfo`        | `graded_race_info`            | 重賞情報（JSONB）                                                                                                          |
| `Hondai`            | `race_name`                   | レース名本題                                                                                                               |
| `Fukudai`           | `race_name_sub`               | レース名副題                                                                                                               |
| `Kakko`             | `race_name_bracket`           | レース名カッコ内                                                                                                           |
| `HondaiEng`         | `race_name_eng`               | レース名英語                                                                                                               |
| `Ryakusyo10`        | `race_name_short_10`          | 略称10文字                                                                                                                 |
| `Ryakusyo6`         | `race_name_short_6`           | 略称6文字                                                                                                                  |
| `Ryakusyo3`         | `race_name_short_3`           | 略称3文字                                                                                                                  |
| `Kubun`             | `race_type`                   | 競走種別区分                                                                                                               |
| `GradeCd`           | `grade_cd`                    | グレードコード                                                                                                             |
| `GradeCd`           | `grade_cd_before`             | グレードコード（変更前）                                                                                                   |
| `SyubetuCd`         | `race_type_cd`                | 競走種別コード                                                                                                             |
| `Kyori`             | `distance`                    | 距離                                                                                                                       |
| `TrackCd`           | `track_cd`                    | トラックコード                                                                                                             |
| `CourseKubunCd`     | `course_type_cd`              | コース区分コード                                                                                                           |
| `TenkoCd`           | `weather_cd`                  | 天候コード                                                                                                                 |
| `BabaCd`            | `track_condition_cd`          | 馬場コード                                                                                                                 |
| `BabaSyuku`         | `track_moisture`              | 馬場含水率                                                                                                                 |
| `HassoTime`         | `start_time`                  | 発走時刻（VARCHAR(4), HHMM）                                                                                               |
| （派生）            | `start_time_value`            | 発走時刻（TIME型、`start_time`から変換）                                                                                   |
| `TorokuTosu`        | `entry_count`                 | 登録頭数                                                                                                                   |
| `SyussoTosu`        | `starter_count`               | 出走頭数                                                                                                                   |
| `NyusenTosu`        | `post_finisher_count`         | 入線頭数（事後情報）                                                                                                       |
| `LapTime`           | `post_lap_time`               | ラップタイム（NUMERIC[]、事後情報）                                                                                        |
| `HaronTimeS3`       | `post_first_3f_time`          | 前3ハロンタイム（事後情報）                                                                                                |
| `HaronTimeL3`       | `post_last_3f_time`           | 後3ハロンタイム（事後情報）                                                                                                |
| `CornerInfo`        | `post_corner_info`            | コーナー通過順位（JSONB、事後情報）                                                                                        |
| `RecKubun`          | `post_record_update_type`     | レコード更新区分（事後情報）                                                                                               |
| `Honsyokin`         | `post_prize_money`            | 着順別本賞金配列（JSONB、事後情報）。※ `race_entries.post_prize_money` は個別馬の獲得本賞金で DECIMAL(12,0)                |
| `Fukasyokin`        | `post_prize_money_additional` | 着順別付加賞金配列（JSONB、事後情報）。※ `race_entries.post_prize_money_additional` は個別馬の獲得付加賞金で DECIMAL(12,0) |

**派生カラム（GENERATED）**:

| カラム      | 生成元                          | 説明                                             |
| ----------- | ------------------------------- | ------------------------------------------------ |
| `year`      | `EXTRACT(YEAR FROM date)`       | 年（VARCHAR(4)、パーティション・ユニーク制約用） |
| `month_day` | `EXTRACT(MONTH, DAY FROM date)` | 月日（VARCHAR(4)、ユニーク制約用）               |

### 出走馬情報（race_entries）

| JV-Data（ローマ字）  | データベース（英語）                   | 説明                                                                                                                                                                                                 |
| -------------------- | -------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `KettoNum`           | `horse_cd`                             | 血統登録番号                                                                                                                                                                                         |
| `Wakuban`            | `bracket_number`                       | 枠番                                                                                                                                                                                                 |
| `Umaban`             | `horse_number`                         | 馬番（NULL=仮登録）                                                                                                                                                                                  |
| `Bamei`              | `horse_name`                           | 馬名（スナップショット）                                                                                                                                                                             |
| `SexCd`              | `horse_sex_cd`                         | 性別コード                                                                                                                                                                                           |
| `Barei`              | `horse_age`                            | 馬齢                                                                                                                                                                                                 |
| `UmaKigoCd`          | `horse_symbol_cd`                      | 馬記号コード                                                                                                                                                                                         |
| `KisyuCode`          | `jockey_cd`                            | 騎手コード                                                                                                                                                                                           |
| `KisyuName`          | `jockey_name`                          | 騎手名（マスタ参照）                                                                                                                                                                                 |
| （騎手マスタ）       | `jockey_short_name`                    | 騎手略称                                                                                                                                                                                             |
| `MinaraiCd`          | `apprentice_cd`                        | 見習コード                                                                                                                                                                                           |
| `KisyuCodeBefore`    | `jockey_cd_before`                     | 騎手コード（変更前）                                                                                                                                                                                 |
| `KisyuNameBefore`    | `jockey_name_before`                   | 騎手名（変更前）                                                                                                                                                                                     |
| `MinaraiCdBefore`    | `apprentice_cd_before`                 | 見習コード（変更前）                                                                                                                                                                                 |
| `ChokyosiCode`       | `trainer_cd`                           | 調教師コード                                                                                                                                                                                         |
| `ChokyosiName`       | `trainer_name`                         | 調教師名（マスタ参照）                                                                                                                                                                               |
| （調教師マスタ）     | `trainer_short_name`                   | 調教師略称                                                                                                                                                                                           |
| `BanusiCode`         | `owner_cd`                             | 馬主コード                                                                                                                                                                                           |
| `BanusiName`         | `owner_name`                           | 馬主名                                                                                                                                                                                               |
| `Fuku`               | `clothing_info`                        | 服色情報                                                                                                                                                                                             |
| `Blinker`            | `blinker`                              | ブリンカー使用区分                                                                                                                                                                                   |
| `Futan`              | `impost_weight`                        | 負担重量（DECIMAL(4,1), ETLで÷10）                                                                                                                                                                   |
| `FutanBefore`        | `impost_weight_before`                 | 負担重量（変更前）                                                                                                                                                                                   |
| `Bataijyu`           | `body_weight`                          | 馬体重                                                                                                                                                                                               |
| `ZogenFugo`          | `weight_diff_sign`                     | 馬体重増減符号                                                                                                                                                                                       |
| `ZogenSa`            | `weight_diff`                          | 馬体重増減差                                                                                                                                                                                         |
| `IjyoCd`             | `exception_cd`                         | 異常区分コード                                                                                                                                                                                       |
| （派生）             | `is_cancelled`                         | 出走取消フラグ（exception_cdから導出）                                                                                                                                                               |
| `Odds`               | `odds`                                 | 単勝オッズ（DECIMAL(10,2), ETLで÷10）                                                                                                                                                                |
| `Ninki`              | `popularity`                           | 人気順                                                                                                                                                                                               |
| （計算値）           | `odds_anomaly`                         | オッズ異常検知結果（VARCHAR(10)、`realtime` コマンドで投入。`drop`:急落/-50%以上, `surge`:急騰/+100%以上, NULL:正常。詳細は [10-realtime-command.md](../app/spec/10-realtime-command.md) §6.3 参照） |
| `NyusenJyuni`        | `post_finish_order`                    | 入線順位（事後情報）                                                                                                                                                                                 |
| `KakuteiJyuni`       | `post_final_position`                  | 確定着順（事後情報）                                                                                                                                                                                 |
| `Time`               | `post_time`                            | 走破タイム（VARCHAR(4)、事後情報）                                                                                                                                                                   |
| （派生）             | `post_time_sec`                        | 走破タイム秒（DECIMAL(5,1)、`post_time`から変換）                                                                                                                                                    |
| `ChakusaCd`          | `post_margin_cd`                       | 着差コード（事後情報）                                                                                                                                                                               |
| （派生）             | `post_margin_length`                   | 着差馬身数（DECIMAL(4,2)、`post_margin_cd`から換算）                                                                                                                                                 |
| `Jyuni1c`～`Jyuni4c` | `post_position_1c`～`post_position_4c` | コーナー順位（事後情報）                                                                                                                                                                             |
| `HaronTimeL3`        | `post_last_3f_time`                    | 後3ハロンタイム（DECIMAL(4,1)、事後情報）                                                                                                                                                            |
| `Honsyokin`          | `post_prize_money`                     | 獲得本賞金（DECIMAL(12,0)、ETLで×100）。※ `races.post_prize_money` は着順別配列で JSONB                                                                                                              |
| `Fukasyokin`         | `post_prize_money_additional`          | 獲得付加賞金（DECIMAL(12,0)、ETLで×100）。※ `races.post_prize_money_additional` は着順別配列で JSONB                                                                                                 |
| （派生）             | `post_time_diff_sec`                   | 勝ち馬とのタイム差（DECIMAL(4,1)）                                                                                                                                                                   |
| （派生）             | `post_speed_figure`                    | 簡易スピード指数（DECIMAL(5,1)）                                                                                                                                                                     |
| （外部）             | `post_speed_figure_nishida`            | 西田式スピード指数（DECIMAL(5,1)、https://jiro8.sakura.ne.jp/ からスクレイピング）                                                                                                                   |
| （外部）             | `post_rating_keiba_book`               | 競馬ブックレイティング（DECIMAL(4,1)、0.0～100.0）                                                                                                                                                   |

**冗長化カラム（`races`テーブルから同期）**:

| カラム               | 同期元                     | 説明                             |
| -------------------- | -------------------------- | -------------------------------- |
| `race_date`          | `races.race_date`          | レース日付（パーティションキー） |
| `course_cd`          | `races.course_cd`          | 競馬場コード                     |
| `track_cd`           | `races.track_cd`           | トラックコード                   |
| `distance`           | `races.distance`           | 距離                             |
| `track_condition_cd` | `races.track_condition_cd` | 馬場状態コード                   |

### 馬情報（horses）

| JV-Data（ローマ字） | データベース（英語）  | 説明                                          |
| ------------------- | --------------------- | --------------------------------------------- |
| `KettoNum`          | `horse_cd`            | 血統登録番号                                  |
| `Bamei`             | `horse_name`          | 馬名                                          |
| `BameiKana`         | `horse_name_phonetic` | 馬名フリガナ                                  |
| `BameiEng`          | `horse_name_eng`      | 馬名英語                                      |
| `BirthDate`         | `birth_date`          | 生年月日                                      |
| `SexCd`             | `horse_sex_cd`        | 性別コード                                    |
| `HinsyuCd`          | `breed_cd`            | 品種コード                                    |
| `KeiroCd`           | `coat_color_cd`       | 毛色コード                                    |
| `UmaKigoCd`         | `horse_symbol_cd`     | 馬記号コード                                  |
| `SyozokuCd`         | `region_cd`           | 東西所属コード（`TozaiCd`と統一）             |
| `DelKubun`          | `status`              | 状態（active/retired/deceased/deleted, 導出） |
| `TourokDate`        | `registration_date`   | 登録日                                        |
| `DelDate`           | `deletion_date`       | 抹消日                                        |
| `ChokyosiCode`      | `trainer_cd`          | 調教師コード                                  |
| `BreederCode`       | `breeder_cd`          | 生産者コード                                  |
| `BreederName`       | `breeder_name`        | 生産者名（非正規化）                          |
| `SanchiName`        | `birthplace_name`     | 産地名                                        |
| `BanusiCode`        | `owner_cd`            | 馬主コード                                    |
| `BanusiName`        | `owner_name`          | 馬主名（非正規化）                            |
| `HansyokuNum`       | `breeding_num`        | 繁殖登録番号                                  |

**血統データ（3代血統の非正規化）**:

| 世代              | JV-Data                           | データベース（\_cd / \_name）                    |
| ----------------- | --------------------------------- | ------------------------------------------------ |
| 1代目（父）       | `Ketto3Info[0].HansyokuNum/Bamei` | `sire_cd` / `sire_name`                          |
| 1代目（母）       | `Ketto3Info[1].HansyokuNum/Bamei` | `dam_cd` / `dam_name`                            |
| 2代目（父父）     | `Ketto3Info[2]`                   | `sire_sire_cd` / `sire_sire_name`                |
| 2代目（父母）     | `Ketto3Info[3]`                   | `sire_dam_cd` / `sire_dam_name`                  |
| 2代目（母父=BMS） | `Ketto3Info[4]`                   | `dam_sire_cd` / `dam_sire_name`                  |
| 2代目（母母）     | `Ketto3Info[5]`                   | `dam_dam_cd` / `dam_dam_name`                    |
| 3代目             | `Ketto3Info[6]`～`[13]`           | `sire_sire_sire_cd` ～ `dam_dam_dam_name`（8組） |

**統計データ（JSONB / INTEGER）**:

| カラム                         | 型      | 説明                 |
| ------------------------------ | ------- | -------------------- |
| `finish_total`                 | JSONB   | 通算着回数（全成績） |
| `finish_jra`                   | JSONB   | JRA着回数            |
| `finish_count_by_track`        | JSONB   | トラック別着回数     |
| `finish_count_by_condition`    | JSONB   | 馬場状態別着回数     |
| `finish_count_by_distance`     | JSONB   | 距離別着回数         |
| `running_style_front_count`    | INTEGER | 逃げ回数             |
| `running_style_stalker_count`  | INTEGER | 先行回数             |
| `running_style_closer_count`   | INTEGER | 差し回数             |
| `running_style_finisher_count` | INTEGER | 追込回数             |
| `total_flat_prize`             | BIGINT  | 平地通算賞金         |
| `total_steeple_prize`          | BIGINT  | 障害通算賞金         |

### 騎手情報（jockeys）

| JV-Data（ローマ字）     | データベース（英語）    | 説明                  |
| ----------------------- | ----------------------- | --------------------- |
| `KisyuCode`             | `jockey_cd`             | 騎手コード            |
| `KisyuName`             | `jockey_name`           | 騎手名                |
| `KisyuNameKana`         | `jockey_name_phonetic`  | 騎手名フリガナ        |
| `KisyuNameEng`          | `jockey_name_eng`       | 騎手名英語            |
| `KisyuRyakusyo`         | `jockey_short_name`     | 騎手略称              |
| `BirthDate`             | `birth_date`            | 生年月日              |
| `SexCd`                 | `gender_cd`             | 性別コード            |
| `SikakuCd`              | `license_cd`            | 騎乗資格コード        |
| `MinaraiCd`             | `apprentice_cd`         | 見習コード            |
| `TozaiCd` / `SyozokuCd` | `region_cd`             | 東西所属コード        |
| `MenkyoJouhou`          | `license_history`       | 免許情報履歴（JSONB） |
| `HatsuKijou`            | `race_debut_history`    | 初騎乗情報（JSONB）   |
| `SaikinJisseki`         | `recent_results`        | 最近成績（JSONB）     |
| `HonnenSeiSeki`         | `current_season_record` | 本年成績（JSONB）     |
| `ZennenSeiSeki`         | `prior_season_record`   | 前年成績（JSONB）     |
| `RuikeiSeiSeki`         | `career_record`         | 累計成績（JSONB）     |

### 調教師情報（trainers）

| JV-Data（ローマ字）     | データベース（英語）    | 説明             |
| ----------------------- | ----------------------- | ---------------- |
| `ChokyosiCode`          | `trainer_cd`            | 調教師コード     |
| `ChokyosiName`          | `trainer_name`          | 調教師名         |
| `ChokyosiNameKana`      | `trainer_name_phonetic` | 調教師名フリガナ |
| `ChokyosiNameEng`       | `trainer_name_eng`      | 調教師名英語     |
| `ChokyosiRyakusyo`      | `trainer_short_name`    | 調教師略称       |
| `TozaiCd` / `SyozokuCd` | `region_cd`             | 東西所属コード   |

### 生産者情報（breeders）

| JV-Data（ローマ字） | データベース（英語）    | 説明             |
| ------------------- | ----------------------- | ---------------- |
| `BreederCode`       | `breeder_cd`            | 生産者コード     |
| `BreederName`       | `breeder_name`          | 生産者名         |
| `BreederNameCo`     | `breeder_name_co`       | 生産者名（法人） |
| `BreederNameKana`   | `breeder_name_phonetic` | 生産者名フリガナ |
| `BreederNameEng`    | `breeder_name_eng`      | 生産者名英語     |
| `Address`           | `address`               | 所在地           |

### 馬主情報（owners）

| JV-Data（ローマ字） | データベース（英語）  | 説明           |
| ------------------- | --------------------- | -------------- |
| `BanusiCode`        | `owner_cd`            | 馬主コード     |
| `BanusiName`        | `owner_name`          | 馬主名         |
| `BanusiNameCo`      | `owner_name_co`       | 馬主名（法人） |
| `BanusiNameKana`    | `owner_name_phonetic` | 馬主名フリガナ |
| `BanusiNameEng`     | `owner_name_eng`      | 馬主名英語     |
| `Fukusyoku`         | `racing_colors`       | 勝負服情報     |

### オッズ情報（odds）

| JV-Data      | データベース                 | 説明                               |
| ------------ | ---------------------------- | ---------------------------------- |
| `race_id`    | `race_id`                    | レースID                           |
| （導出）     | `odds_type`                  | オッズ種別（win/place/quinella等） |
| （導出）     | `horse_numbers`              | 馬番組合せ（JSONB、ソート済み）    |
| （導出）     | `horse_number_1`, `_2`, `_3` | 馬番（INTEGER、検索用）            |
| `OddsData`   | `odds_value`                 | オッズ値                           |
| `OddsLow`    | `odds_low`                   | オッズ下限（複勝・ワイド）         |
| `OddsHigh`   | `odds_high`                  | オッズ上限（複勝・ワイド）         |
| `Ninki`      | `popularity`                 | 人気順                             |
| `TorokuTime` | `announcement_time`          | 発表月日時分（MMDDHHMM）           |

### 単勝オッズ履歴（odds_win_history）

| カラム                   | 型                       | 説明                                                                       |
| ------------------------ | ------------------------ | -------------------------------------------------------------------------- |
| `race_id`                | VARCHAR(12)              | レースID                                                                   |
| `horse_number`           | INTEGER                  | 馬番                                                                       |
| `odds_value`             | DECIMAL(12,2)            | オッズ値                                                                   |
| `popularity`             | INTEGER                  | 人気順                                                                     |
| `data_kbn`               | VARCHAR(1)               | データ区分（1:中間 2:前日売最終 3:最終 4:確定 5:確定(月曜) 9:中止 0:削除） |
| `announcement_timestamp` | TIMESTAMP WITH TIME ZONE | 発表日時（`race_date` + `announcement_time`から導出）                      |
| `race_date`              | DATE                     | レース日付（パーティションキー）                                           |

### 払戻金情報（payouts）

| JV-Data   | データベース    | 説明                |
| --------- | --------------- | ------------------- |
| `race_id` | `race_id`       | レースID            |
| （導出）  | `payout_type`   | 払戻種別            |
| （導出）  | `horse_numbers` | 馬番組合せ（JSONB） |
| `Pay`     | `payout_amount` | 払戻金額（BIGINT）  |
| `Ninki`   | `popularity`    | 人気順              |

### 調教記録（training_records）

| JV-Data            | データベース           | 説明                                     |
| ------------------ | ---------------------- | ---------------------------------------- |
| `KettoNum`         | `horse_cd`             | 血統登録番号                             |
| `ChokyoDate`       | `training_date`        | 調教日                                   |
| `ChokyoTime`       | `training_time`        | 調教時刻（HHMM）                         |
| （派生）           | `training_timestamp`   | 調教日時（TIMESTAMP、導出）              |
| `ChokyoCenterType` | `training_center_type` | 調教センター種別                         |
| `Course`           | `training_course_cd`   | 調教コースコード                         |
| `CourseType`       | `course_type`          | コース種別（hanro/wood等）               |
| `TrackDirection`   | `track_direction`      | 走路方向                                 |
| `TrackCondition`   | `track_condition`      | 馬場状態                                 |
| `LapTime`          | `lap_times`            | ラップタイム（JSONB）                    |
| `F4Time`           | `furlong_4_time`       | 4ハロンタイム                            |
| `Lap1Time`         | `lap_1_time`           | ラップ1タイム                            |
| `HyoukaRank`       | `evaluation_rank`      | 評価ランク                               |
| `ChokyoComment`    | `training_comment`     | 調教コメント                             |
| （後方結合）       | `race_id`              | 対応レースID（推定、プロシージャで更新） |
| （導出）           | `source_type`          | データソース種別                         |

### 繁殖馬マスタ（breeding_horses）

| JV-Data        | データベース           | 説明               |
| -------------- | ---------------------- | ------------------ |
| `HansyokuNum`  | `breeding_reg_no`      | 繁殖登録番号（PK） |
| `KettoNum`     | `horse_cd`             | 血統登録番号       |
| `Bamei`        | `horse_name`           | 馬名               |
| `BameiKana`    | `horse_name_kana`      | 馬名半角カナ       |
| `BameiEng`     | `horse_name_eng`       | 馬名欧字           |
| `BirthYear`    | `birth_year`           | 生年               |
| `SexCD`        | `sex_cd`               | 性別コード         |
| `KeiroCD`      | `coat_color_cd`        | 毛色コード         |
| `SanchiName`   | `birthplace_name`      | 産地名             |
| `FHansyokuNum` | `sire_breeding_reg_no` | 父繁殖登録番号     |
| `MHansyokuNum` | `dam_breeding_reg_no`  | 母繁殖登録番号     |

### コース情報（courses / course_records）

| JV-Data             | データベース         | 説明                                     |
| ------------------- | -------------------- | ---------------------------------------- |
| `JyoCd`             | `course_cd`          | 競馬場コード                             |
| `TrackCd`           | `track_cd`           | トラックコード                           |
| `Kyori`             | `distance`           | 距離                                     |
| `KaisyuDate`        | `modification_date`  | 改修日                                   |
| `CourseDescription` | `course_description` | コース説明                               |
| `RecTime`           | `record_time`        | レコードタイム（VARCHAR(4)）             |
| （派生）            | `record_time_sec`    | レコードタイム秒（NUMERIC(5,2)、変換値） |
| `RecRaceId`         | `set_race_id`        | レコード樹立レースID                     |
| `RecDate`           | `set_date`           | レコード樹立日                           |

### データマイニング予想（dm_mining_predictions / tm_mining_predictions）

| JV-Data        | データベース                                | 説明                                                                               |
| -------------- | ------------------------------------------- | ---------------------------------------------------------------------------------- |
| `RaceId`       | `race_id`                                   | レースID                                                                           |
| `Umaban`       | `horse_number`                              | 馬番（SMALLINT）                                                                   |
| `DataKubun`    | `data_division`                             | データ区分                                                                         |
| `DMTime`       | `post_dm_time`（`race_entries`）            | 予想タイム（DM）。`race_entries` は確定値として `post_dm_time` を使用              |
| `DMTime`       | `dm_time`（`dm_mining_predictions`）        | 予想タイム（DM）。`dm_mining_predictions` は速報値として `dm_time` を使用          |
| `DMErrorPlus`  | `post_dm_error_plus`（`race_entries`）      | 誤差プラス（DM）。`race_entries` は確定値として `post_dm_error_plus` を使用        |
| `DMErrorPlus`  | `dm_error_plus`（`dm_mining_predictions`）  | 誤差プラス（DM）。`dm_mining_predictions` は速報値として `dm_error_plus` を使用    |
| `DMErrorMinus` | `post_dm_error_minus`（`race_entries`）     | 誤差マイナス（DM）。`race_entries` は確定値として `post_dm_error_minus` を使用     |
| `DMErrorMinus` | `dm_error_minus`（`dm_mining_predictions`） | 誤差マイナス（DM）。`dm_mining_predictions` は速報値として `dm_error_minus` を使用 |
| `TMScore`      | `tm_score`                                  | 予想スコア（TM）                                                                   |
| `MadeDate`     | `made_date`                                 | 作成日                                                                             |
| `MadeHM`       | `made_hm`                                   | 作成時分                                                                           |

### 速報更新（speed_report）による更新

速報データ（WH/WE/AV/JC/TC/CC）は既存テーブルのカラムを更新する:

| 速報種別           | 対象テーブル   | 更新カラム                                                                                                    |
| ------------------ | -------------- | ------------------------------------------------------------------------------------------------------------- |
| WH（馬体重）       | `race_entries` | `body_weight`, `weight_diff_sign`, `weight_diff`                                                              |
| WE（天候・馬場）   | `races`        | `weather_cd`, `track_condition_cd`, `weather_cd_before`, `track_condition_cd_before`                          |
| AV（出走取消）     | `race_entries` | `exception_cd`, `is_cancelled`                                                                                |
| JC（騎手変更）     | `race_entries` | `jockey_cd`, `jockey_name`, `apprentice_cd`, `jockey_cd_before`, `jockey_name_before`, `apprentice_cd_before` |
| TC（発走時刻変更） | `races`        | `start_time`, `start_time_before`                                                                             |
| CC（コース変更）   | `races`        | `distance`, `track_cd`, `distance_before`, `track_cd_before`                                                  |

---

## JV-Data仕様書とのデータ型対応

JV-Dataは**Shift_JIS（全角2バイト、半角1バイト）**で提供されるが、データベースは**UTF-8**で運用する。

### 文字列型の変換

| JV-Data仕様           | データベース型 | 変換ルール                                      |
| --------------------- | -------------- | ----------------------------------------------- |
| String(36) Shift_JIS  | VARCHAR(36)    | JV-Dataのバイト長をそのまま文字数として使用する |
| String(200) Shift_JIS | VARCHAR(200)   | 同上（余裕を持たせたサイズも可）                |

**原則**: JV-Dataのバイト長をそのままVARCHARの文字数として使用する。PostgreSQLのVARCHAR型は文字数基準であり、実用上十分である。超過時はグラフェム境界で安全に切り詰め、`error_logs`に記録する。

### 数値型の変換

| JV-Data型                | データベース型          | 変換ルール | 例                                                   |
| ------------------------ | ----------------------- | ---------- | ---------------------------------------------------- |
| Integer (2バイト)        | INTEGER / SMALLINT      | そのまま   | `race_number INTEGER`, `horse_number SMALLINT`       |
| Integer (4バイト)        | INTEGER                 | そのまま   | `distance INTEGER`                                   |
| Integer (8バイト)        | BIGINT                  | そのまま   | `payout_amount BIGINT`                               |
| Decimal (精度, スケール) | DECIMAL(精度, スケール) | そのまま   | `odds DECIMAL(10, 2)`, `impost_weight DECIMAL(4, 1)` |

### 日付・時刻型の変換

| JV-Data型                | データベース型           | 変換ルール                              | 例                                             |
| ------------------------ | ------------------------ | --------------------------------------- | ---------------------------------------------- |
| Date (8バイト, yyyymmdd) | DATE                     | 文字列からDATE型に変換。初期値`0`はNULL | `birth_date DATE`                              |
| Time (4バイト, HHMM)     | VARCHAR(4)               | 元データ保持用                          | `start_time VARCHAR(4)`                        |
| Time (4バイト, HHMM)     | TIME                     | 分析用にTIME型に変換                    | `start_time_value TIME`                        |
| Date + Time              | TIMESTAMP WITH TIME ZONE | 日付と時刻を結合して導出                | `announcement_timestamp`, `training_timestamp` |

### 配列・JSON型の変換

| JV-Data型  | データベース型 | 変換ルール                           | 例                                              |
| ---------- | -------------- | ------------------------------------ | ----------------------------------------------- |
| 数値配列   | NUMERIC[]      | 数値配列はNUMERIC[]型                | `post_lap_time NUMERIC[]`                       |
| 可変長配列 | JSONB          | 配列データ、可変長データ、疎なデータ | `graded_race_info JSONB`, `horse_numbers JSONB` |
| ネスト構造 | JSONB          | 複合構造体はJSONBで保持              | `post_corner_info JSONB`, `career_record JSONB` |

### その他のデータ型

| JV-Data仕様 | データベース型 | 変換ルール              | 例                                             |
| ----------- | -------------- | ----------------------- | ---------------------------------------------- |
| Boolean     | BOOLEAN        | `0` → FALSE, `1` → TRUE | `is_stub BOOLEAN`                              |
| Code(1-3)   | VARCHAR(1-3)   | コード値をそのまま保持  | `weather_cd VARCHAR(1)`, `track_cd VARCHAR(2)` |

### PostgreSQL 日時型（TIMESTAMP WITH TIME ZONE）の書き方

スキーマ（DDL）およびトリガー・PL/pgSQL で日時型を扱う際のルールを以下に示す。

| 用途                                | 正しい書き方                                    | 誤り（syntax error 等）                                                       |
| ----------------------------------- | ----------------------------------------------- | ----------------------------------------------------------------------------- |
| 型名（CREATE TABLE 等）             | `TIMESTAMP WITH TIME ZONE` または `timestamptz` | -                                                                             |
| デフォルト値（DEFAULT 句）          | `DEFAULT CURRENT_TIMESTAMP`                     | -                                                                             |
| 現在時刻の式（トリガー・UPDATE 等） | `CURRENT_TIMESTAMP`                             | `CURRENT_TIMESTAMP WITH TIME ZONE`（WITH が CTE 開始と解釈され syntax error） |

- **型名**: `TIMESTAMP WITH TIME ZONE` は SQL 標準の正式な型名。PostgreSQL の省略形 `timestamptz` も同義。
- **現在時刻**: 関数 `CURRENT_TIMESTAMP` の戻り値はすでに `timestamp with time zone` であるため、式として「WITH TIME ZONE」を付けてはならない。
- **JST の適用**: アプリケーションは接続時に `SET timezone = 'Asia/Tokyo'` を実行する。

### ETL時の主要な値変換ルール

ローダーが実行する代表的な値変換:

| 変換対象       | 変換ルール                               | 例                   |
| -------------- | ---------------------------------------- | -------------------- |
| 単勝オッズ     | JV-Data値を÷10                           | `3521` → `352.1`     |
| 負担重量       | JV-Data値を÷10（場合により÷100）         | `550` → `55.0`       |
| 獲得賞金       | JV-Data百円単位を×100で円換算            | `12345` → `1234500`  |
| 走破タイム     | 4桁文字列を秒数に変換                    | `"0136"` → `96.0`秒  |
| 着差コード     | 3桁コードを馬身数に換算                  | `"200"` → `1.0`馬身  |
| グレードコード | 正規化（許可値: A/B/C/D/E/F/G/H/L/空白） | 不正値はNULL         |
| 馬体重         | 300-700の範囲外はNULL                    | `0`, `999` → NULL    |
| 馬番           | 1-18の範囲外はNULL                       | `0` → NULL（仮登録） |

---

## 参照ドキュメント

### 仕様書

| 種別                | パス                                                                   |
| ------------------- | ---------------------------------------------------------------------- |
| JV-Data IF仕様書    | `docs/references/JVData_IF_Specifications.pdf`                         |
| JV-Data仕様（CSV）  | `docs/references/JVData_Specifications_*.csv`（class / code / format） |
| JV-Data構造体（C#） | `docs/references/JVData_Struct.cs`                                     |

### データベース設計

| ドキュメント                           | 内容                               |
| -------------------------------------- | ---------------------------------- |
| `schemas/init.sql`                     | テーブル定義の正本（全カラム）     |
| `schemas/indexes.sql`                  | インデックス定義                   |
| `schemas/views.sql`                    | ビュー・マテリアライズドビュー定義 |
| `docs/database/10-tables-master.md`    | マスタテーブル設計                 |
| `docs/database/11-tables-races.md`     | レース系テーブル設計               |
| `docs/database/12-tables-odds.md`      | オッズ・払戻テーブル設計           |
| `docs/database/13-tables-auxiliary.md` | 補助テーブル・MV設計               |
| `docs/database/40-etl-overview.md`     | ETL概要                            |
