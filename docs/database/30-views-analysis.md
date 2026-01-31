# 分析用VIEW定義

機械学習の学習データ作成や分析に使用する標準VIEWを定義する。レース予測・分析における基本的なフィルタリングやデータ取得パターンを提供する。

---

## 目次

1. [正常な出走のみをフィルタリングするVIEW](#1-正常な出走のみをフィルタリングするview)
2. [前走データフィルタリングVIEW](#2-前走データフィルタリングview)
3. [出馬表+血統データ取得用VIEW](#3-出馬表血統データ取得用view)
4. [Deep Learning用シーケンスVIEW](#4-deep-learning用シーケンスview)

---

## 1. 正常な出走のみをフィルタリングするVIEW

機械学習の学習データ作成時、出走取消・除外などの異常データを除外するVIEWである。

**異常区分（exception_cd）の扱い**:

| exception_cd | 状態 | 前走扱い | 理由 |
|---|---|---|---|
| `'0'` | 異常なし | **対象** | 正常に完走している |
| `'1'` | 出走取消 | 対象外 | レースに出走していない |
| `'2'` | 発走除外 | 対象外 | レース前に除外された |
| `'3'` | 競走除外 | 対象外 | レース前に除外された |
| `'4'` | 競走中止 | **対象** | スタートしており、馬体に負荷がかかっている |
| `'5'` | 失格 | **対象** | 物理的には完走している |
| `'6'` | 落馬再騎乗 | **対象** | 完走している |

```sql
CREATE VIEW v_race_entries_valid AS
SELECT *
FROM race_entries
WHERE exception_cd = '0';

-- 使用例: 正常完走のみを対象とした前走データ取得
SELECT *
FROM v_race_entries_valid
WHERE horse_cd = :horse_cd
  AND race_date < :target_race_date
ORDER BY race_date DESC
LIMIT 5;
```

---

## 2. 前走データフィルタリングVIEW

**ビジネスルール（前走の定義）**:

| 異常区分 (exception_cd) | 状態 | 前走扱い | 理由 |
|---|---|---|---|
| `0` (なし) | 正常 | **対象** | 当然、前走となる |
| `1` (出走取消) | レース前離脱 | 対象外 | 走っていないため |
| `2` (発走除外) | レース前離脱 | 対象外 | 同上 |
| `3` (競走除外) | レース前離脱 | 対象外 | 競走不成立 |
| `4` (競走中止) | レース中離脱 | **対象** | スタートしており、馬体に負荷がかかっている |
| `5` (失格) | レース後処分 | **対象** | 物理的には完走している |

```sql
CREATE VIEW v_horse_previous_races AS
SELECT
    re.horse_cd,
    r.date AS race_date,
    re.race_id,
    re.horse_number,
    r.race_name,
    r.course_cd,
    r.distance,
    r.track_cd,
    r.grade_cd,
    r.weather_cd,
    r.track_condition_cd,
    re.jockey_cd,
    re.impost_weight,
    re.body_weight,
    re.weight_diff,
    re.odds,
    re.popularity,
    re.post_final_position,
    re.post_time_sec,
    re.post_margin_length,
    re.post_position_3c,
    re.post_position_4c,
    re.post_last_3f_time,
    re.exception_cd
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE (re.exception_cd IS NULL OR re.exception_cd IN ('0', '4', '5', '6'))
ORDER BY r.date DESC;
```

---

## 3. 出馬表+血統データ取得用VIEW

出馬表取得時に血統データも同時に取得するためのVIEWである。

```sql
CREATE VIEW v_race_entries_with_pedigree AS
SELECT
    re.*,
    h.sire_cd,
    h.sire_name,
    h.dam_cd,
    h.dam_name,
    h.dam_sire_cd,
    h.dam_sire_name,
    h.sire_sire_cd,
    h.sire_sire_name,
    h.sire_dam_cd,
    h.sire_dam_name,
    h.dam_dam_cd,
    h.dam_dam_name,
    h.sire_sire_sire_cd,
    h.sire_sire_sire_name,
    h.sire_sire_dam_cd,
    h.sire_sire_dam_name,
    h.sire_dam_sire_cd,
    h.sire_dam_sire_name,
    h.sire_dam_dam_cd,
    h.sire_dam_dam_name,
    h.dam_sire_sire_cd,
    h.dam_sire_sire_name,
    h.dam_sire_dam_cd,
    h.dam_sire_dam_name,
    h.dam_dam_sire_cd,
    h.dam_dam_sire_name,
    h.dam_dam_dam_cd,
    h.dam_dam_dam_name
FROM race_entries re
JOIN horses h ON re.horse_cd = h.horse_cd;
```

**使用例**:

```sql
-- 出馬表+血統データを一括取得
SELECT *
FROM v_race_entries_with_pedigree
WHERE race_id = :race_id
  AND is_cancelled = FALSE
ORDER BY horse_number;
```

**パフォーマンス特性**:

- **JOIN回数**: 1回のみ（`race_entries` → `horses`）
- **インデックス使用**:
  - `idx_race_entries_race_id`: `race_id`による出馬表取得
  - `horses`テーブルの主キー（`horse_cd`）による血統データ取得
- **非正規化の効果**: 血統データは`horses`テーブルに3代まで非正規化されているため、追加のJOINは不要
- **実行時間**: 通常、1秒以内で完了（出走頭数14頭程度の場合）

**使用ケース**:

- 出馬表表示時に血統情報も同時に表示する場合
- 血統分析を行う前のデータ取得
- 機械学習の特徴量生成時のデータ取得

---

## 4. Deep Learning用シーケンスVIEW

TransformerやRNN（LSTM/GRU）などのモデル学習用に、各馬の全レース履歴を時系列順のJSON配列として集約したVIEWである。

```sql
CREATE VIEW v_horse_race_sequence AS
SELECT
    horse_cd,
    jsonb_agg(
        jsonb_build_object(
            'race_date', race_date,
            'race_id', race_id,
            'course_cd', course_cd,
            'distance', distance,
            'track_cd', track_cd,
            'grade_cd', grade_cd,
            'weather_cd', weather_cd,
            'track_condition_cd', track_condition_cd,
            'jockey_cd', jockey_cd,
            'impost_weight', impost_weight,
            'body_weight', body_weight,
            'weight_diff', weight_diff,
            'odds', odds,
            'popularity', popularity,
            'post_final_position', post_final_position,
            'post_time_sec', post_time_sec,
            'post_margin_length', post_margin_length,
            'post_position_3c', post_position_3c,
            'post_position_4c', post_position_4c,
            'post_last_3f_time', post_last_3f_time
        ) ORDER BY race_date ASC
    ) AS race_history
FROM v_horse_previous_races
GROUP BY horse_cd;
```

**使用例**:

```sql
-- 特定の馬のレース履歴を取得
SELECT horse_cd, race_history
FROM v_horse_race_sequence
WHERE horse_cd = :horse_cd;

-- 全馬のレース履歴を取得（機械学習の学習データ生成時）
SELECT horse_cd, race_history
FROM v_horse_race_sequence;
```

**パフォーマンス特性**:

- **処理内容**: `v_horse_previous_races`ビューをベースに、`jsonb_agg`で各馬のレース履歴をJSON配列として集約
- **使用ケース**: Transformer、LSTM/GRU等のシーケンスモデルの学習データ生成
- **注意**: 全馬のデータを取得する場合、処理時間がかかる可能性があるため、必要に応じてフィルタリングを行う

---

## 関連ドキュメント

- [31-views-graph.md](31-views-graph.md): グラフ構造用VIEW（血統・人間関係・競争グラフ）
- [32-query-patterns.md](32-query-patterns.md): 頻出クエリパターン
- [50-ml-features.md](50-ml-features.md): 機械学習向け特徴量・マテリアライズドビュー
