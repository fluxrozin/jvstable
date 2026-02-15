# マテリアライズドビュー・SQL関数定義

統計データの事前集計に使用するマテリアライズドビュー（MV）と、推論時用 SQL 関数の定義である。定義の正本は `schemas/views.sql` とする。

---

## 目次

1. [共通ベースライン条件](#1-共通ベースライン条件)
2. [ML用MV: mv_ml_features](#2-ml用mv-mv_ml_features)
3. [統計MV（10 MV）](#3-統計mv10-mv)
4. [SQL関数（CURRENT_DATE 依存 MV の代替）](#4-sql関数current_date-依存-mv-の代替)
5. [一括更新プロシージャ](#5-一括更新プロシージャ)
6. [廃止MV](#6-廃止mv)
7. [MV一覧](#7-mv一覧)

---

## 1. 共通ベースライン条件

全統計 MV の `WHERE` 句に適用するベースライン条件である。

```sql
WHERE data_division IN ('7', '6')   -- JRA 確定＋速報データのみ
  AND is_cancelled = false           -- 出走取消を除外
  AND post_final_position > 0        -- 有効出走のみ（取消・除外は自然に排除）
  AND horse_cd != '0000000000'       -- プレースホルダ馬を除外
```

**設計理由:**

- `data_division IN ('7','6')`: 地方（`'A'`、オッズ=0・上がり3F=0）と海外（`'B'`）を除外し、JRA 予測モデルのノイズを防止する
- `is_cancelled = false`: 明示的に取消レコードを除外する（`post_final_position IS NULL` で自然に除外されるが、意図を明確にする）
- `post_final_position > 0`: 旧条件の `IS NOT NULL` から変更。0 以下の異常値も除外する
- `horse_cd != '0000000000'`: プレースホルダ馬（199 戦 15 勝として存在）を除外する

コース系 MV（`mv_horse_course_statistics`, `mv_jockey_course_statistics`, `mv_trainer_course_statistics`, `mv_sire_course_statistics`）は追加で **JRA 10 場限定フィルタ** を適用する。

```sql
AND course_cd IN ('01','02','03','04','05','06','07','08','09','10')
```

---

## 2. ML用MV: mv_ml_features

`races` テーブルの JSONB・配列・VARCHAR をフラットな数値カラムに展開し、Pandas / LightGBM 等で直接読み込み可能にする。

**スコープ**: レースレベル（`races` テーブル）のデータのみ。馬単位データは `v_ml_features` ビューで結合する。

| カラム | 型 | 説明 |
|-------|---|------|
| `race_id` | VARCHAR(12) | レースID（UNIQUE） |
| `race_date` | DATE | レース日 |
| `course_cd` | VARCHAR(2) | 競馬場コード |
| `distance` | INTEGER | 距離 |
| `track_cd` | VARCHAR(2) | トラックコード |
| `weather_cd` | VARCHAR(1) | 天候コード |
| `track_condition_cd` | VARCHAR(1) | 馬場状態コード |
| `grade_cd` | VARCHAR(1) | グレードコード |
| `race_type` | VARCHAR(1) | 競走種別 |
| `entry_count` | INTEGER | 登録頭数 |
| `starter_count` | INTEGER | 出走頭数 |
| `start_time_minutes` | NUMERIC | 発走時刻（0:00 からの分数） |
| `post_first_3f_time` | NUMERIC | 前半3F タイム（秒、VARCHAR→NUMERIC変換） |
| `race_last_3f_time` | NUMERIC | 後半3F タイム（秒、VARCHAR→NUMERIC変換） |
| `lap_time_01` 〜 `lap_time_10` | NUMERIC | ラップタイム（10ハロン分） |
| `prize_money_1st` 〜 `prize_money_3rd` | DECIMAL(12,0) | 賞金（1着〜3着） |

**フィルタ**: JRA 10 場限定 + `post_lap_time IS NOT NULL`

**インデックス**:

| インデックス名 | カラム |
|--------------|--------|
| `idx_mv_ml_features_race_id` | `race_id`（UNIQUE） |
| `idx_mv_ml_features_date` | `race_date` |
| `idx_mv_ml_features_course_date` | `course_cd, race_date DESC` |

---

## 3. 統計MV（10 MV）

### 3-1. mv_horse_statistics（馬統計情報）

馬ごとのキャリア通算成績を集計する。

| カラム | 型 | 説明 |
|-------|---|------|
| `horse_cd` | VARCHAR | 馬コード（主キー） |
| `total_starts` | BIGINT | 通算出走数 |
| `total_wins` | BIGINT | 通算1着数 |
| `total_seconds` | BIGINT | 通算2着数 |
| `total_thirds` | BIGINT | 通算3着数 |
| `win_rate` | DECIMAL | 勝率 |
| `place_rate` | DECIMAL | 連対率 |
| `show_rate` | DECIMAL | 複勝率 |
| `last_race_date` | DATE | 最終出走日 |

### 3-2. mv_jockey_statistics（騎手統計情報）

騎手ごとのキャリア通算成績を集計する。カラム構成は `mv_horse_statistics` と同一（キーが `jockey_cd`）。

### 3-3. mv_trainer_statistics（調教師統計情報）

| カラム | 型 | 説明 |
|-------|---|------|
| `trainer_cd` | VARCHAR | 調教師コード（主キー） |
| `total_starts` | BIGINT | 通算出走数 |
| `total_wins` | BIGINT | 通算1着数 |
| `total_top3` | BIGINT | 通算3着以内数 |
| `win_rate` | DECIMAL | 勝率 |
| `show_rate` | DECIMAL | 複勝率 |
| `last_race_date` | DATE | 最終出走日 |

### 3-4. mv_jockey_trainer_statistics（騎手×調教師コンビ統計）

| カラム | 型 | 説明 |
|-------|---|------|
| `jockey_cd` | VARCHAR | 騎手コード |
| `trainer_cd` | VARCHAR | 調教師コード |
| `total_starts` | BIGINT | 通算出走数 |
| `total_wins` | BIGINT | 通算1着数 |
| `total_top3` | BIGINT | 通算3着以内数 |
| `win_rate` | DECIMAL | 勝率 |
| `last_race_date` | DATE | 最終出走日 |

**ユニークキー**: `(jockey_cd, trainer_cd)`

### 3-5. mv_jockey_course_statistics（騎手別コース成績統計）

騎手のコース・トラック別成績を集計する。`race_entries` の冗長化カラム `course_cd`, `track_cd` を直接使用し、`races` テーブルとの JOIN は不要である。JRA 10 場限定。

| カラム | 型 | 説明 |
|-------|---|------|
| `jockey_cd` | VARCHAR | 騎手コード |
| `course_cd` | VARCHAR | 競馬場コード |
| `track_cd` | VARCHAR | トラックコード |
| `total_starts` | BIGINT | 通算出走数 |
| `total_wins` | BIGINT | 通算1着数 |
| `total_top3` | BIGINT | 通算3着以内数 |
| `win_rate` | DECIMAL | 勝率 |
| `last_race_date` | DATE | 最終出走日 |

**ユニークキー**: `(jockey_cd, course_cd, track_cd)`

### 3-6. mv_horse_course_statistics（馬別コース成績統計）

馬のコース・トラック・距離別成績を集計する。コース適性は予測精度に直結する特徴量である。JRA 10 場限定。

| カラム | 型 | 説明 |
|-------|---|------|
| `horse_cd` | VARCHAR | 馬コード |
| `course_cd` | VARCHAR | 競馬場コード |
| `track_cd` | VARCHAR | トラックコード |
| `distance` | INTEGER | 距離 |
| `total_starts` | BIGINT | 通算出走数 |
| `total_wins` | BIGINT | 通算1着数 |
| `total_top3` | BIGINT | 通算3着以内数 |
| `win_rate` | DECIMAL | 勝率 |
| `show_rate` | DECIMAL | 複勝率 |
| `avg_position` | DECIMAL | 平均着順 |
| `last_race_date` | DATE | 最終出走日 |

**ユニークキー**: `(horse_cd, course_cd, track_cd, distance)`

### 3-7. mv_trainer_course_statistics（調教師別コース成績統計）

調教師のコース・トラック別成績を集計する。JRA 10 場限定。

| カラム | 型 | 説明 |
|-------|---|------|
| `trainer_cd` | VARCHAR | 調教師コード |
| `course_cd` | VARCHAR | 競馬場コード |
| `track_cd` | VARCHAR | トラックコード |
| `total_starts` | BIGINT | 通算出走数 |
| `total_wins` | BIGINT | 通算1着数 |
| `total_top3` | BIGINT | 通算3着以内数 |
| `win_rate` | DECIMAL | 勝率 |
| `last_race_date` | DATE | 最終出走日 |

**ユニークキー**: `(trainer_cd, course_cd, track_cd)`

### 3-8. mv_sire_statistics（種牡馬統計情報）

父馬（Sire）の産駒成績統計。`sire_cd = '0000000000'` は除外する。

| カラム | 型 | 説明 |
|-------|---|------|
| `sire_cd` | VARCHAR | 種牡馬コード（主キー） |
| `sire_name` | VARCHAR | 種牡馬名 |
| `total_starts` | BIGINT | 通算出走数 |
| `total_wins` | BIGINT | 通算1着数 |
| `total_top3` | BIGINT | 通算3着以内数 |
| `win_rate` | DECIMAL | 勝率 |
| `show_rate` | DECIMAL | 複勝率 |
| `avg_position` | DECIMAL | 平均着順 |
| `total_offspring` | BIGINT | 産駒数（DISTINCT） |
| `last_race_date` | DATE | 最終出走日 |

### 3-9. mv_sire_course_statistics（種牡馬コース適性統計）

種牡馬のコース・トラック・距離別産駒成績。JRA 10 場限定。

| カラム | 型 | 説明 |
|-------|---|------|
| `sire_cd` | VARCHAR | 種牡馬コード |
| `course_cd` | VARCHAR | 競馬場コード |
| `track_cd` | VARCHAR | トラックコード |
| `distance` | INTEGER | 距離 |
| `total_starts` 〜 `last_race_date` | | `mv_sire_statistics` と同構造 |

**ユニークキー**: `(sire_cd, course_cd, track_cd, distance)`

### 3-10. mv_broodmare_sire_statistics（母父（BMS）成績統計）

母父（Broodmare Sire）の産駒成績を集計する。`dam_sire_cd = '0000000000'` は除外する。

| カラム | 型 | 説明 |
|-------|---|------|
| `broodmare_sire_cd` | VARCHAR | 母父コード（主キー） |
| `broodmare_sire_name` | VARCHAR | 母父名 |
| `total_starts` | BIGINT | 通算出走数 |
| `total_wins` | BIGINT | 通算1着数 |
| `total_top3` | BIGINT | 通算3着以内数 |
| `win_rate` | DECIMAL | 勝率 |
| `show_rate` | DECIMAL | 複勝率 |
| `avg_position` | DECIMAL | 平均着順 |
| `last_race_date` | DATE | 最終出走日 |

---

## 4. SQL関数（CURRENT_DATE 依存 MV の代替）

旧 `mv_horse_statistics_recent` および `mv_jockey_statistics_period` は `CURRENT_DATE` に依存しており、MV リフレッシュ時点の統計しか返せないという構造的欠陥があった。これらを廃止し、指定日基準で直近 N 日の統計を計算する SQL 関数で代替する。

**学習時**（バッチ）は Python パイプラインで時点ベースの統計を構築する（データリーク防止のため）。

### fn_horse_recent_stats

馬の指定日基準の直近統計を返す。

```sql
SELECT * FROM fn_horse_recent_stats('1234567890', '2026-02-15', 365);
```

| パラメータ | 型 | 説明 |
|-----------|---|------|
| `p_horse_cd` | VARCHAR | 馬コード |
| `p_base_date` | DATE | 基準日 |
| `p_days` | INT | 遡る日数（30, 90, 365 等） |

| 戻り値カラム | 型 | 説明 |
|-------------|---|------|
| `total_starts` | BIGINT | 期間内出走数 |
| `total_wins` | BIGINT | 期間内1着数 |
| `win_rate` | NUMERIC | 勝率 |
| `show_rate` | NUMERIC | 複勝率 |
| `avg_position` | NUMERIC | 平均着順 |

### fn_jockey_recent_stats

騎手の指定日基準の直近統計を返す。パラメータ・戻り値構成は `fn_horse_recent_stats` と同一（キーが `p_jockey_cd`）。

```sql
SELECT * FROM fn_jockey_recent_stats('01234', '2026-02-15', 90);
```

---

## 5. 一括更新プロシージャ

`refresh_all_statistics()` プロシージャで全 11 MV を `REFRESH MATERIALIZED VIEW CONCURRENTLY` で一括更新する。更新中も読み取りが可能である。

**対象 MV（11 個）:**

1. `mv_ml_features`
2. `mv_horse_statistics`
3. `mv_jockey_statistics`
4. `mv_trainer_statistics`
5. `mv_jockey_trainer_statistics`
6. `mv_jockey_course_statistics`
7. `mv_broodmare_sire_statistics`
8. `mv_sire_statistics`
9. `mv_horse_course_statistics`
10. `mv_trainer_course_statistics`
11. `mv_sire_course_statistics`

**実行方法:**

| 方法 | コマンド | 用途 |
|------|---------|------|
| CLI（推奨） | `jvstable refresh-statistics` | バッチスクリプトからの呼び出し |
| SQL | `CALL refresh_all_statistics();` | psql / PgAdmin 等からの手動実行 |

**更新タイミング**: `load-data` 完了後に自動実行される。日次バッチの最終ステップとして実行することを推奨する。

---

## 6. 廃止MV

以下の MV は `CURRENT_DATE` 依存の構造的欠陥（MV リフレッシュ時点の統計しか返せない）のため廃止された。代替は §4 の SQL 関数を使用する。

| 旧 MV 名 | 代替 | 廃止理由 |
|----------|------|---------|
| `mv_horse_statistics_recent` | `fn_horse_recent_stats()` | `CURRENT_DATE` 依存。過去データの学習時に正しい時点の統計を返せない |
| `mv_jockey_statistics_period` | `fn_jockey_recent_stats()` | 同上 |

---

## 7. MV一覧

| # | MV / 関数名 | 種別 | キー | 用途 |
|---|------------|------|------|------|
| 1 | `mv_ml_features` | MV | `race_id` | JSONB/配列→数値展開（レースレベル） |
| 2 | `mv_horse_statistics` | MV | `horse_cd` | 馬の通算成績 |
| 3 | `mv_jockey_statistics` | MV | `jockey_cd` | 騎手の通算成績 |
| 4 | `mv_trainer_statistics` | MV | `trainer_cd` | 調教師の通算成績 |
| 5 | `mv_jockey_trainer_statistics` | MV | `jockey_cd, trainer_cd` | 騎手×調教師コンビ成績 |
| 6 | `mv_jockey_course_statistics` | MV | `jockey_cd, course_cd, track_cd` | 騎手別コース成績（JRA 10場） |
| 7 | `mv_horse_course_statistics` | MV | `horse_cd, course_cd, track_cd, distance` | 馬別コース成績（JRA 10場） |
| 8 | `mv_trainer_course_statistics` | MV | `trainer_cd, course_cd, track_cd` | 調教師別コース成績（JRA 10場） |
| 9 | `mv_sire_statistics` | MV | `sire_cd` | 種牡馬の産駒成績 |
| 10 | `mv_sire_course_statistics` | MV | `sire_cd, course_cd, track_cd, distance` | 種牡馬コース適性（JRA 10場） |
| 11 | `mv_broodmare_sire_statistics` | MV | `broodmare_sire_cd` | 母父（BMS）成績 |
| 12 | `fn_horse_recent_stats()` | 関数 | `horse_cd, base_date, days` | 馬の指定日基準直近統計 |
| 13 | `fn_jockey_recent_stats()` | 関数 | `jockey_cd, base_date, days` | 騎手の指定日基準直近統計 |

---

## 関連ドキュメント

- [30-views-analysis.md](30-views-analysis.md): 分析用VIEW定義
- [31-views-graph.md](31-views-graph.md): グラフ構造用VIEW定義
- [50-ml-features.md](50-ml-features.md): 機械学習用特徴量
- [21-indexes.md](21-indexes.md): インデックス戦略（§9 MV インデックス）
- `schemas/views.sql`: SQL 定義の正本
