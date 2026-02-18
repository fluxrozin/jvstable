# インデックス戦略

本ドキュメントでは、各テーブルのインデックス設計について定義する。
実装の正本は `schemas/indexes.sql` である。

---

## 目次

1. [設計原則](#1-設計原則)
2. [マスタテーブル](#2-マスタテーブル)
3. [races](#3-races)
4. [race_entries](#4-race_entries)
5. [odds・odds_win_history](#5-oddsodds_win_history)
6. [payouts](#6-payouts)
7. [training_records](#7-training_records)
8. [補助テーブル](#8-補助テーブル)
9. [マテリアライズドビュー](#9-マテリアライズドビュー)
10. [GINインデックス（JSONB）](#10-ginインデックスjsonb)
11. [バルクロード時のインデックス管理](#11-バルクロード時のインデックス管理)
12. [パフォーマンス最適化](#12-パフォーマンス最適化)

---

## 1. 設計原則

- **前走データ取得を最優先**: `race_entries` の `(horse_cd, race_date DESC)` 系インデックスが最重要
- **降順インデックス**: 最新データを高速取得するため、時系列カラムに `DESC` を指定する
- **パーティションキーを末尾に配置**: パーティションプルーニングを有効にするため、`race_date` 等のパーティションキーをインデックス末尾に置く
- **FK参照先にインデックス**: 外部キーの参照先カラムには必ずインデックスを作成する
- **ゴースト検知用**: 全マスタテーブルに `WHERE is_stub = TRUE` の部分インデックスを作成する

---

## 2. マスタテーブル

### breeders

| インデックス名               | カラム                  | 用途         |
| ---------------------------- | ----------------------- | ------------ |
| `idx_breeders_name`          | `breeder_name`          | 名前検索     |
| `idx_breeders_name_phonetic` | `breeder_name_phonetic` | フリガナ検索 |
| `idx_breeders_stub`          | `is_stub` WHERE TRUE    | ゴースト検知 |

### owners

| インデックス名    | カラム               | 用途         |
| ----------------- | -------------------- | ------------ |
| `idx_owners_name` | `owner_name`         | 名前検索     |
| `idx_owners_stub` | `is_stub` WHERE TRUE | ゴースト検知 |

### jockeys

| インデックス名           | カラム               | 用途                   |
| ------------------------ | -------------------- | ---------------------- |
| `idx_jockeys_name`       | `jockey_name`        | 名前検索               |
| `idx_jockeys_trainer_cd` | `trainer_cd`         | FK参照・所属調教師検索 |
| `idx_jockeys_birth_date` | `birth_date`         | 年齢検索               |
| `idx_jockeys_stub`       | `is_stub` WHERE TRUE | ゴースト検知           |

### trainers

| インデックス名           | カラム               | 用途         |
| ------------------------ | -------------------- | ------------ |
| `idx_trainers_name`      | `trainer_name`       | 名前検索     |
| `idx_trainers_region_cd` | `region_cd`          | 所属地域検索 |
| `idx_trainers_stub`      | `is_stub` WHERE TRUE | ゴースト検知 |

### horses

| インデックス名             | カラム               | 用途                      |
| -------------------------- | -------------------- | ------------------------- |
| `idx_horses_name`          | `horse_name`         | 馬名検索                  |
| `idx_horses_birth_date`    | `birth_date`         | 年齢検索                  |
| `idx_horses_sire_cd`       | `sire_cd`            | 父馬（種牡馬）産駒検索    |
| `idx_horses_dam_cd`        | `dam_cd`             | 母馬産駒検索              |
| `idx_horses_dam_sire_cd`   | `dam_sire_cd`        | 母父（BMS）産駒検索       |
| `idx_horses_sire_sire_cd`  | `sire_sire_cd`       | 父父検索・トリガー高速化  |
| `idx_horses_sire_dam_cd`   | `sire_dam_cd`        | 父母検索・トリガー高速化  |
| `idx_horses_dam_dam_cd`    | `dam_dam_cd`         | 母母検索・トリガー高速化  |
| `idx_horses_breeder_cd`    | `breeder_cd`         | FK参照・生産者検索        |
| `idx_horses_trainer_cd`    | `trainer_cd`         | FK参照・管理馬検索        |
| `idx_horses_owner_cd`      | `owner_cd`           | FK参照・所有馬検索        |
| `idx_horses_breeding_num`  | `breeding_num`       | JV-Data取り込み用         |
| `idx_horses_stub`          | `is_stub` WHERE TRUE | ゴースト検知              |
| `idx_horses_horse_cd_norm` | 正規化 `horse_cd`    | pedigree_closure 再構築用 |

**血統インデックスの設計判断**:

1代目（`sire_cd`, `dam_cd`）と2代目（`sire_sire_cd`, `sire_dam_cd`, `dam_sire_cd`, `dam_dam_cd`）の6インデックスを維持する。3代目（曾祖父母）はインデックスなし。

2代目インデックスの利用箇所:

| 利用箇所                                | 用途                                                                         | インデックスなしの影響                      |
| --------------------------------------- | ---------------------------------------------------------------------------- | ------------------------------------------- |
| `update_descendant_pedigree` トリガー   | 馬名変更時に `WHERE sire_sire_cd = NEW.horse_cd` 等で子孫の血統名を一括更新  | `horses` テーブル全件スキャン（10万行以上） |
| `refresh_pedigree_closure` プロシージャ | 2代目の血統データを `pedigree_closure` に挿入                                | フルテーブルスキャン                        |
| `dam_sire_cd`（BMS）                    | 母父（ブルードメアサイアー）産駒統計。`mv_broodmare_sire_stats` ビューで使用 | 競馬分析の最頻出クエリの1つ                 |

3代目にインデックスを設定しない理由: 3代目の血統コードで直接検索するクエリパターンは存在せず、`pedigree_closure` テーブル経由で検索するため不要である。

---

## 3. races

| インデックス名                | カラム                                | 用途                            |
| ----------------------------- | ------------------------------------- | ------------------------------- |
| `idx_races_date`              | `race_date`                           | 日付検索                        |
| `idx_races_date_course`       | `race_date, course_cd`                | 日付+競馬場検索                 |
| `idx_races_grade`             | `grade_cd`                            | グレード検索                    |
| `idx_races_grade_date`        | `grade_cd, race_date DESC`            | グレード別の最新レース検索      |
| `idx_races_grade_course_date` | `grade_cd, course_cd, race_date DESC` | グレード+競馬場の最新レース検索 |
| `idx_races_graded_race_info`  | `graded_race_info` GIN                | 重賞情報のJSONB検索             |

---

## 4. race_entries

出馬表中心設計の要となるテーブルであり、最もインデックスが多い。

### 前走データ取得用

| インデックス名                       | カラム                                                    | 用途                               |
| ------------------------------------ | --------------------------------------------------------- | ---------------------------------- |
| `idx_race_entries_horse_date`        | `horse_cd, race_date DESC`                                | 馬の前走取得（最重要）             |
| `idx_race_entries_horse_date_asc`    | `horse_cd, race_date ASC`                                 | 調教日以降の最初の出走検索（後述） |
| `idx_race_entries_jockey_date`       | `jockey_cd, race_date DESC`                               | 騎手の前走取得                     |
| `idx_race_entries_trainer_date`      | `trainer_cd, race_date DESC`                              | 調教師の前走取得                   |
| `idx_race_entries_owner_date`        | `owner_cd, race_date DESC`                                | 馬主の前走取得                     |
| `idx_race_entries_history_course`    | `horse_cd, course_cd, track_cd, distance, race_date DESC` | 条件付き前走（同コース・同距離）   |
| `idx_race_entries_history_condition` | `horse_cd, track_condition_cd, race_date DESC`            | 条件付き前走（同馬場状態）         |

### 単一カラム検索用

| インデックス名                | カラム       | 用途           |
| ----------------------------- | ------------ | -------------- |
| `idx_race_entries_race_id`    | `race_id`    | レース指定検索 |
| `idx_race_entries_horse_cd`   | `horse_cd`   | 馬指定検索     |
| `idx_race_entries_jockey_cd`  | `jockey_cd`  | 騎手指定検索   |
| `idx_race_entries_trainer_cd` | `trainer_cd` | 調教師指定検索 |

### レース内検索用

| インデックス名                       | カラム                          | 用途                                     |
| ------------------------------------ | ------------------------------- | ---------------------------------------- |
| `idx_race_entries_race_horse_number` | `race_id, horse_number`         | 出馬表取得・race_entries_extra との JOIN |
| `idx_race_entries_race_popularity`   | `race_id, popularity`           | 人気順検索                               |
| `idx_race_entries_race_position`     | `race_id, post_final_position`  | 着順検索                                 |
| `idx_race_entries_date_horse`        | `race_date, horse_cd`           | 日付範囲での統計クエリ                   |
| `idx_race_entries_horse_position`    | `horse_cd, post_final_position` | 馬別着順統計（勝利数カウント等）         |

### 特殊インデックス

| インデックス名                 | カラム                                      | 用途                 |
| ------------------------------ | ------------------------------------------- | -------------------- |
| `idx_race_entries_winner_info` | `post_winner_info` GIN                      | 1着馬情報のJSONB検索 |
| `idx_race_entries_tentative`   | `race_id, horse_cd, race_date` UNIQUE WHERE | 暫定登録の一意制約   |

### `idx_race_entries_horse_date_asc` の設計判断

`(horse_cd, race_date DESC)` と `(horse_cd, race_date ASC)` の2つのインデックスが存在する。
DESC 版の Backward Index Scan で ASC 版を代替できるとの指摘があるが、以下の理由で ASC 版を維持する。

**利用箇所**: `refresh_training_record_race_ids` プロシージャ（`src/jvstable/infra/database.py`）

```sql
-- 調教日以降のその馬の最初の出走を取得
SELECT DISTINCT ON (t.id) t.id AS tr_id, re.race_id
FROM training_records t
JOIN race_entries re ON re.horse_cd = t.horse_cd
                    AND re.race_date > t.training_date
ORDER BY t.id, re.race_date
```

**ASC インデックスが有利な理由**:

- このクエリは `race_date > training_date ORDER BY race_date ASC` パターンである
- ASC インデックスでは `horse_cd` で一致するエントリ群から `training_date` 直後の位置へ直接シークし、最初の1行を即座に返せる
- DESC インデックスの Backward Scan では `race_date > ?` の範囲条件とスキャン方向が逆になるため、効率的なシークが困難である
- バッチサイズ 10,000 行の JOIN であるため、インデックス効率がクエリ全体の性能に直結する

**削除基準**: `refresh_training_record_race_ids` が廃止された場合、ASC 版は削除可能である。

---

## 5. odds・odds_win_history

### odds

| インデックス名            | カラム               | 用途                |
| ------------------------- | -------------------- | ------------------- |
| `idx_odds_race_id`        | `race_id`            | レース指定検索      |
| `idx_odds_race_date`      | `race_date`          | 日付検索            |
| `idx_odds_type`           | `odds_type`          | 券種検索            |
| `idx_odds_race_type`      | `race_id, odds_type` | レース+券種検索     |
| `idx_odds_horse_number_1` | `horse_number_1`     | 1頭目の馬番検索     |
| `idx_odds_horse_number_2` | `horse_number_2`     | 2頭目の馬番検索     |
| `idx_odds_horse_number_3` | `horse_number_3`     | 3頭目の馬番検索     |
| `idx_odds_horse_numbers`  | `horse_numbers` GIN  | 馬番配列のJSONB検索 |

### odds_win_history

| インデックス名                      | カラム                                               | 用途                 |
| ----------------------------------- | ---------------------------------------------------- | -------------------- |
| `idx_odds_win_race_id`              | `race_id`                                            | レース指定検索       |
| `idx_odds_win_race_date`            | `race_date`                                          | 日付検索             |
| `idx_odds_win_race_timestamp`       | `race_id, announcement_timestamp DESC`               | 最新オッズ取得       |
| `idx_odds_win_race_horse_timestamp` | `race_id, horse_number, announcement_timestamp DESC` | 特定馬番の時系列推移 |

---

## 6. payouts

| インデックス名              | カラム                 | 用途                |
| --------------------------- | ---------------------- | ------------------- |
| `idx_payouts_race_id`       | `race_id`              | レース指定検索      |
| `idx_payouts_type`          | `payout_type`          | 券種検索            |
| `idx_payouts_race_type`     | `race_id, payout_type` | レース+券種検索     |
| `idx_payouts_horse_numbers` | `horse_numbers` GIN    | 馬番配列のJSONB検索 |

---

## 7. training_records

| インデックス名                         | カラム                                            | 用途                       |
| -------------------------------------- | ------------------------------------------------- | -------------------------- |
| `idx_training_records_horse_cd`        | `horse_cd`                                        | 馬指定検索                 |
| `idx_training_records_race_id`         | `race_id`                                         | レース指定検索             |
| `idx_training_records_horse_date`      | `horse_cd, training_date DESC`                    | 馬の調教履歴取得           |
| `idx_training_records_horse_timestamp` | `horse_cd, training_timestamp DESC`               | 馬の最新調教取得           |
| `idx_training_records_lap_times`       | `lap_times` GIN                                   | ラップタイムのJSONB検索    |
| `idx_training_records_race_id_null`    | `horse_cd, training_date` WHERE `race_id IS NULL` | race_id 未設定行の高速特定 |

---

## 8. 補助テーブル

### courses・course_records

| インデックス名                   | テーブル         | カラム                       | 用途             |
| -------------------------------- | ---------------- | ---------------------------- | ---------------- |
| `idx_courses_attributes`         | `courses`        | `straight_distance`          | コース属性検索   |
| `idx_course_records_set_race_id` | `course_records` | `set_race_id` WHERE NOT NULL | トレーサビリティ |

### breeding_horses

| インデックス名                      | カラム                                | 用途                          |
| ----------------------------------- | ------------------------------------- | ----------------------------- |
| `idx_breeding_horses_horse_cd`      | `horse_cd` WHERE NOT NULL             | 血統登録番号検索              |
| `idx_breeding_horses_sire_reg`      | `sire_breeding_reg_no` WHERE NOT NULL | 父馬の繁殖登録番号検索        |
| `idx_breeding_horses_dam_reg`       | `dam_breeding_reg_no` WHERE NOT NULL  | 母馬の繁殖登録番号検索        |
| `idx_breeding_horses_horse_cd_norm` | 正規化 `horse_cd`                     | pedigree_closure 4・5代拡張用 |

### code_masters・pedigree_closure

| インデックス名                    | テーブル           | カラム                      | 用途           |
| --------------------------------- | ------------------ | --------------------------- | -------------- |
| `idx_code_masters_type`           | `code_masters`     | `code_type`                 | コード種別検索 |
| `idx_code_masters_order`          | `code_masters`     | `code_type, display_order`  | 表示順検索     |
| `idx_pedigree_closure_ancestor`   | `pedigree_closure` | `ancestor_cd, generation`   | 祖先検索       |
| `idx_pedigree_closure_descendant` | `pedigree_closure` | `descendant_cd, generation` | 子孫検索       |

### イベント・スナップショット

| インデックス名                   | テーブル               | カラム                                   | 用途                 |
| -------------------------------- | ---------------------- | ---------------------------------------- | -------------------- |
| `idx_race_entries_extra_race_id` | `race_entries_extra`   | `race_id`                                | レース指定検索       |
| `idx_race_events_search`         | `race_events`          | `race_id, event_type, happened_at`       | イベント検索         |
| `idx_race_entry_snapshots_key`   | `race_entry_snapshots` | `race_id, horse_number, snapshot_timing` | スナップショット検索 |

### 運用・監査

| インデックス名                | テーブル     | カラム                                    | 用途                  |
| ----------------------------- | ------------ | ----------------------------------------- | --------------------- |
| `idx_error_logs_occurred_at`  | `error_logs` | `occurred_at DESC`                        | エラー時系列検索      |
| `idx_error_logs_unresolved`   | `error_logs` | `occurred_at` WHERE `resolved_at IS NULL` | 未解決エラー検索      |
| `idx_error_logs_process`      | `error_logs` | `process_name`                            | プロセス別検索        |
| `idx_audit_logs_table_record` | `audit_logs` | `table_name, record_id`                   | テーブル+レコード検索 |
| `idx_audit_logs_changed_at`   | `audit_logs` | `changed_at DESC`                         | 変更時系列検索        |

### race_entry_stats

| インデックス名                        | カラム                     | 用途                       |
| ------------------------------------- | -------------------------- | -------------------------- |
| `idx_race_entry_stats_horse_cd`       | `horse_cd`                 | 馬指定検索                 |
| `idx_race_entry_stats_horse_date`     | `horse_cd, race_date DESC` | 馬の着度数時系列取得       |

### race_comments_features

| インデックス名                          | カラム                                    | 用途                               |
| --------------------------------------- | ----------------------------------------- | ---------------------------------- |
| `idx_race_comments_features_result`     | `analysis_result` GIN                     | 構造化結果のJSONB検索              |
| `idx_race_comments_features_model`      | `llm_model, prompt_version, race_date DESC` | モデル・バージョン別の時系列検索 |

### race_comments_embeddings

| インデックス名                           | カラム                             | 用途                                 |
| ---------------------------------------- | ---------------------------------- | ------------------------------------ |
| `idx_race_comments_embeddings_hnsw`      | `vector_data` HNSW (cosine)       | ベクトル近傍検索                     |
| `idx_race_comments_embeddings_race`      | `race_id, target_column`          | レース+カラム指定検索                |
| `idx_race_comments_embeddings_date`      | `race_date DESC`                  | 日付検索                             |

### データマイニング予想

| インデックス名                   | テーブル                | カラム                    | 用途           |
| -------------------------------- | ----------------------- | ------------------------- | -------------- |
| `idx_dm_mining_predictions_race` | `dm_mining_predictions` | `race_id`                 | レース指定検索 |
| `idx_dm_mining_predictions_made` | `dm_mining_predictions` | `made_date DESC, made_hm` | 予想日時検索   |
| `idx_tm_mining_predictions_race` | `tm_mining_predictions` | `race_id`                 | レース指定検索 |
| `idx_tm_mining_predictions_made` | `tm_mining_predictions` | `made_date DESC, made_hm` | 予想日時検索   |

---

## 9. マテリアライズドビュー

マテリアライズドビューのインデックスは `views.sql` で定義されている。`REFRESH ... CONCURRENTLY` を使用するためユニークインデックスが必須である。

| インデックス名                          | MV                             | カラム                                    | 種別   | 用途             |
| --------------------------------------- | ------------------------------ | ----------------------------------------- | ------ | ---------------- |
| `idx_mv_ml_features_race_id`            | `mv_ml_features`               | `race_id`                                 | UNIQUE | 主キー相当       |
| `idx_mv_ml_features_date`               | `mv_ml_features`               | `race_date`                               | B-tree | 日付範囲検索     |
| `idx_mv_ml_features_course_date`        | `mv_ml_features`               | `course_cd, race_date DESC`               | B-tree | コース別日付検索 |
| `idx_mv_horse_statistics_pk`            | `mv_horse_statistics`          | `horse_cd`                                | UNIQUE | 主キー相当       |
| `idx_mv_horse_statistics_wins`          | `mv_horse_statistics`          | `total_wins DESC`                         | B-tree | 勝利数ランキング |
| `idx_mv_jockey_statistics_pk`           | `mv_jockey_statistics`         | `jockey_cd`                               | UNIQUE | 主キー相当       |
| `idx_mv_jockey_statistics_wins`         | `mv_jockey_statistics`         | `total_wins DESC`                         | B-tree | 勝利数ランキング |
| `idx_mv_trainer_statistics_pk`          | `mv_trainer_statistics`        | `trainer_cd`                              | UNIQUE | 主キー相当       |
| `idx_mv_jockey_trainer_statistics_pk`   | `mv_jockey_trainer_statistics` | `jockey_cd, trainer_cd`                   | UNIQUE | 主キー相当       |
| `idx_mv_jockey_course_statistics_pk`    | `mv_jockey_course_statistics`  | `jockey_cd, course_cd, track_cd`          | UNIQUE | 主キー相当       |
| `idx_mv_broodmare_sire_statistics_pk`   | `mv_broodmare_sire_statistics` | `broodmare_sire_cd`                       | UNIQUE | 主キー相当       |
| `idx_mv_broodmare_sire_statistics_wins` | `mv_broodmare_sire_statistics` | `total_wins DESC`                         | B-tree | 勝利数ランキング |
| `idx_mv_sire_statistics_pk`             | `mv_sire_statistics`           | `sire_cd`                                 | UNIQUE | 主キー相当       |
| `idx_mv_sire_statistics_wins`           | `mv_sire_statistics`           | `total_wins DESC`                         | B-tree | 勝利数ランキング |
| `idx_mv_horse_course_statistics_pk`     | `mv_horse_course_statistics`   | `horse_cd, course_cd, track_cd, distance` | UNIQUE | 主キー相当       |
| `idx_mv_horse_course_statistics_horse`  | `mv_horse_course_statistics`   | `horse_cd`                                | B-tree | 馬指定検索       |
| `idx_mv_trainer_course_statistics_pk`   | `mv_trainer_course_statistics` | `trainer_cd, course_cd, track_cd`         | UNIQUE | 主キー相当       |
| `idx_mv_sire_course_statistics_pk`      | `mv_sire_course_statistics`    | `sire_cd, course_cd, track_cd, distance`  | UNIQUE | 主キー相当       |
| `idx_mv_sire_course_statistics_sire`    | `mv_sire_course_statistics`    | `sire_cd`                                 | B-tree | 種牡馬指定検索   |

---

## 10. GINインデックス（JSONB）

全JSONBフィールドのGINインデックスを実装済みである。

| インデックス名                   | テーブル           | フィールド         | 用途             |
| -------------------------------- | ------------------ | ------------------ | ---------------- |
| `idx_races_graded_race_info`     | `races`            | `graded_race_info` | 重賞情報検索     |
| `idx_race_entries_winner_info`   | `race_entries`     | `post_winner_info` | 1着馬情報検索    |
| `idx_odds_horse_numbers`         | `odds`             | `horse_numbers`    | 馬番配列検索     |
| `idx_payouts_horse_numbers`      | `payouts`          | `horse_numbers`    | 馬番配列検索     |
| `idx_training_records_lap_times` | `training_records` | `lap_times`        | ラップタイム検索 |

---

## 11. バルクロード時のインデックス管理

`race_entries` は出馬表中心設計の要であり 18 個のインデックスを持つ。
インデックスが多いと `INSERT` / `UPSERT` のたびに全インデックスが更新されるため、
初回バルクロード時は **テーブルのみ作成 → データロード → インデックス一括作成** の順序で実行する。

### 推奨手順（初回バルクロード）

```bash
# 1. スキーマ作成（テーブルのみ。インデックスは含まない）
jvstable init-db

# 2. データロード（インデックスなしで高速 INSERT）
jvstable load-data --phase masters
jvstable load-data --phase races
jvstable load-data --phase odds

# 3. インデックス一括作成（ロード完了後）
jvstable apply-indexes
```

### 既存環境への増分ロード

日次・週次の増分ロード（数百〜数千行）ではインデックス削除は不要である。
PostgreSQL の B-tree インデックスは差分更新に最適化されており、
少量の `UPSERT` であればインデックス維持コストは問題にならない。

### インデックス数の設計判断

`race_entries` の 18 インデックスは以下の理由で正当化される。

| カテゴリ                             | 件数 | 根拠                                             |
| ------------------------------------ | ---- | ------------------------------------------------ |
| 前走取得用（`*_cd, race_date DESC`） | 7    | 出馬表中心設計の最重要クエリ群                   |
| 単一カラム FK 参照                   | 4    | FK の DELETE / UPDATE 性能に必須                 |
| レース内検索                         | 5    | 人気順・着順・馬番検索・馬別着順統計は頻出クエリ |
| 特殊（GIN, UNIQUE 部分）             | 2    | JSONB 検索・暫定登録の一意制約                   |

増分ロード時のベンチマーク結果が性能要件を下回る場合は、
利用頻度の低いインデックスの削除を検討する。

---

## 12. パフォーマンス最適化

### race_date の冗長化

`race_entries` テーブルに `race_date` を冗長化し、前走データ取得時の `races` テーブルとの JOIN を回避する。

新設計では `race_id` に日付（YYYYMMDD）が埋め込まれているため、同一 `race_id` に対して `race_date` が変わることはない。順延レースは異なる `race_id`（異なる日付）として登録されるため、`race_date` の同期トリガー（旧 `sync_race_date`）は廃止した。

### 降順インデックス

最新の前走データを高速取得するため、時系列カラムに `DESC` を指定する。`ORDER BY ... DESC LIMIT N` クエリで逆方向スキャンを回避できる。

```sql
-- 前走5走取得: Index Scan → LIMIT 5 で即座に返る
SELECT * FROM race_entries
WHERE horse_cd = '1234567890'
  AND race_date < '2026-02-08'
ORDER BY race_date DESC
LIMIT 5;
```
