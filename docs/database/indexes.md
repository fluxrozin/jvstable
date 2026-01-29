# インデックス戦略

本ドキュメントでは、各テーブルのインデックス戦略とパフォーマンス最適化について定義する。

---

## 目次

1. [必須インデックス](#1-必須インデックス)
2. [推奨インデックス](#2-推奨インデックス)
3. [パーティションテーブルのインデックス戦略](#3-パーティションテーブルのインデックス戦略)
4. [パフォーマンス最適化](#4-パフォーマンス最適化)
5. [JSONB型の活用](#5-jsonb型の活用)
6. [JSONBフィールドの使用一覧](#6-jsonbフィールドの使用一覧)

---

## 1. 必須インデックス

### 前走データ取得用（最重要）

```sql
-- 馬の前走データ取得（基本）
CREATE INDEX idx_race_entries_horse_date 
ON race_entries(horse_cd, race_date DESC);

-- 馬の条件付き前走データ取得
CREATE INDEX idx_race_entries_history_course 
ON race_entries(horse_cd, course_cd, distance, race_date DESC);

CREATE INDEX idx_race_entries_history_condition 
ON race_entries(horse_cd, track_condition_cd, race_date DESC);

-- 騎手の前走データ取得
CREATE INDEX idx_race_entries_jockey_date 
ON race_entries(jockey_cd, race_date DESC);

-- 調教師の前走データ取得
CREATE INDEX idx_race_entries_trainer_date 
ON race_entries(trainer_cd, race_date DESC);
```

### 時系列データ取得用

```sql
-- 単勝オッズの最新値取得
CREATE INDEX idx_odds_tansyo_race_timestamp 
ON odds_tansyo_timeseries(race_id, announcement_timestamp DESC);

-- 特定馬番の時系列推移
CREATE INDEX idx_odds_tansyo_race_horse_timestamp 
ON odds_tansyo_timeseries(race_id, horse_numbers, announcement_timestamp DESC);

-- 調教記録の最新値取得
CREATE INDEX idx_training_records_horse_timestamp 
ON training_records(horse_cd, training_timestamp DESC);
```

### 血統データ取得用

```sql
-- 父馬（種牡馬）産駒検索
CREATE INDEX idx_horses_sire_cd ON horses(sire_cd);

-- 母馬産駒検索
CREATE INDEX idx_horses_dam_cd ON horses(dam_cd);

-- 母父（BMS）産駒検索
CREATE INDEX idx_horses_dam_sire_cd ON horses(dam_sire_cd);

-- JV-Data取り込み用
CREATE INDEX idx_horses_breeding_num ON horses(breeding_num);
```

---

## 2. 推奨インデックス

```sql
-- レース検索用
CREATE INDEX idx_races_date_course ON races(date, course_cd);
CREATE INDEX idx_races_grade_date ON races(grade_cd, date DESC);
CREATE INDEX idx_races_grade_course_date ON races(grade_cd, course_cd, date DESC);

-- 出馬表取得用
CREATE INDEX idx_race_entries_race_horse_number ON race_entries(race_id, horse_number);

-- 馬主分析用
CREATE INDEX idx_race_entries_owner_date ON race_entries(owner_cd, race_date DESC);

-- 人気順での検索用
CREATE INDEX idx_race_entries_race_popularity ON race_entries(race_id, popularity);

-- 着順での検索用
CREATE INDEX idx_race_entries_race_position ON race_entries(race_id, post_final_position);

-- 日付範囲での統計クエリ用
CREATE INDEX idx_race_entries_date_horse ON race_entries(race_date, horse_cd);
```

---

## 3. パーティションテーブルのインデックス戦略

### PostgreSQL 18のパーティションインデックス動作

- 親テーブルにインデックスを作成すると、すべての子パーティションに自動的に作成される
- 各パーティションは独立したインデックスを持つ
- クエリ実行時、PostgreSQLは適切なパーティションを選択し（パーティションプルーニング）、該当パーティションのインデックスを使用する

### パーティションキーを含むインデックスの重要性

パーティションテーブルに対するクエリでは、パーティションキー（`race_date`等）を含むインデックスを使用する。

**推奨パターン**:

```sql
-- パーティションキー（race_date）を含むインデックス
CREATE INDEX idx_race_entries_horse_date 
ON race_entries(horse_cd, race_date DESC);

-- クエリ例
SELECT * FROM race_entries
WHERE horse_cd = '1234567890'
  AND race_date < '2026-01-25'
ORDER BY race_date DESC
LIMIT 5;
```

**非推奨パターン**:

```sql
-- パーティションキーを含まないインデックス
CREATE INDEX idx_race_entries_horse_cd_only ON race_entries(horse_cd);
-- → すべてのパーティションをスキャンする可能性がある
```

### パーティションキーの順序

パーティションキーは、インデックスの最後のカラムとして配置することを推奨する。

```sql
-- 推奨: パーティションキー（race_date）を最後に配置
CREATE INDEX idx_race_entries_history_course 
ON race_entries(horse_cd, course_cd, track_cd, distance, race_date DESC);
```

---

## 4. パフォーマンス検証計画

主要クエリパターンのパフォーマンス検証を実施し、インデックスの効果を確認する。

### 4.1 検証対象クエリ

1. **出馬表取得**: `race_entries`から指定レースの出走馬を取得
2. **前走5走取得**: 指定馬の過去5走を取得
3. **血統検索**: 指定馬の3代血統を取得

### 4.2 検証手順

```sql
-- 1. 出馬表取得の検証
EXPLAIN (ANALYZE, BUFFERS, VERBOSE)
SELECT *
FROM race_entries
WHERE race_id = '202606010801'
ORDER BY horse_number;

-- 期待される結果:
-- - Index Scan または Index Only Scan が使用される
-- - 実行時間: 100ms以内

-- 2. 前走5走取得の検証
EXPLAIN (ANALYZE, BUFFERS, VERBOSE)
SELECT *
FROM race_entries
WHERE horse_cd = '1234567890'
  AND race_date < '2026-01-25'
ORDER BY race_date DESC
LIMIT 5;

-- 期待される結果:
-- - Index Scan (idx_race_entries_horse_date) が使用される
-- - パーティションプルーニングが効いている
-- - 実行時間: 500ms以内

-- 3. 血統検索の検証
EXPLAIN (ANALYZE, BUFFERS, VERBOSE)
SELECT *
FROM horses
WHERE horse_cd = '1234567890';

-- 期待される結果:
-- - Index Scan (horses_pkey) が使用される
-- - 実行時間: 10ms以内
```

### 4.3 検証タイミング

- **初期構築時**: インデックス作成後、全クエリパターンを検証
- **データ投入後**: 実データ投入後、再度検証
- **定期的**: 四半期ごとに主要クエリのパフォーマンスを確認

## 5. パフォーマンス最適化

### 冗長化の活用

**race_dateの冗長化**:

- `race_entries`テーブルに`race_date`を追加し、前走データ取得時のJOINを回避する

**同期トリガー**:

```sql
CREATE OR REPLACE FUNCTION sync_race_date()
RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND OLD.date <> NEW.date THEN
        UPDATE race_entries SET race_date = NEW.date
        WHERE race_id = NEW.race_id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_sync_race_date
AFTER UPDATE OF date ON races
FOR EACH ROW EXECUTE FUNCTION sync_race_date();
```

### 降順インデックス

最新の前走データを高速取得するため、`DESC`を指定する。

```sql
CREATE INDEX idx_race_entries_horse_date ON race_entries(horse_cd, race_date DESC);
CREATE INDEX idx_odds_tansyo_race_timestamp ON odds_tansyo_timeseries(race_id, announcement_timestamp DESC);
```

---

## 6. JSONB型の活用

PostgreSQLの`JSONB`型を採用する。

### メリット

- **GINインデックス対応**: 配列要素の検索が高速
- **演算子サポート**: `@>`, `<@`, `?`, `?|`, `?&`などの演算子が使用可能
- **パフォーマンス**: バイナリ形式で保存され、パース不要

### 使用例

```sql
-- G1レースの検索（JSONBの包含演算子を使用）
SELECT race_id, race_name, graded_race_info
FROM races 
WHERE graded_race_info @> '[{"grade_cd": "A"}]';  -- G1（コード表2003）

-- 馬番を含むオッズの検索
SELECT race_id, odds_type, odds_value
FROM odds
WHERE horse_numbers @> '[1]';

-- 馬連で1-2番の組み合わせを検索
SELECT race_id, odds_value
FROM odds
WHERE odds_type = 'umaren'
  AND horse_numbers @> '[1, 2]';
```

---

## 7. JSONBフィールドの使用一覧

| テーブル | フィールド | 用途 | 情報区分 |
|---------|-----------|------|---------|
| `races` | `graded_race_info` | 重賞情報配列（最大3件） | 事前情報 |
| `races` | `post_prize_money` | 本賞金配列 | 事後情報 |
| `races` | `post_corner_info` | コーナー通過順位 | 事後情報 |
| `race_entries` | `post_winner_info` | 1着馬情報 | 事後情報 |
| `odds` | `horse_numbers` | 馬番配列 | 事前情報 |
| `odds_tansyo_timeseries` | `horse_numbers` | 馬番 | 事前情報 |
| `payouts` | `horse_numbers` | 馬番配列 | 事後情報 |
| `ticket_counts` | `horse_numbers` | 馬番配列 | 事前情報 |

### 推奨GINインデックス

**JSONBインデックスの最適化方針**:

- **更新頻度の高いテーブル**: JSONBインデックスは必要最小限とする
- **頻繁な検索パターンのみ**: 実際に検索条件として使用されるJSONBフィールドのみにGINインデックスを適用
- **書き込みオーバーヘッド**: GINインデックスは更新時にオーバーヘッドが発生するため、`odds`テーブル等の更新頻度が高いテーブルでは慎重に検討する

```sql
-- 推奨GINインデックス（検索頻度が高いもののみ）
CREATE INDEX idx_races_graded_race_info ON races USING GIN (graded_race_info);
CREATE INDEX idx_race_entries_winner_info ON race_entries USING GIN (post_winner_info);
-- oddsテーブルは更新頻度が高いため、GINインデックスは最小限
-- CREATE INDEX idx_odds_horse_numbers ON odds USING GIN (horse_numbers);  -- 必要に応じて追加
CREATE INDEX idx_odds_tansyo_horse_numbers ON odds_tansyo_timeseries USING GIN (horse_numbers);
CREATE INDEX idx_payouts_horse_numbers ON payouts USING GIN (horse_numbers);
CREATE INDEX idx_ticket_counts_horse_numbers ON ticket_counts USING GIN (horse_numbers);
CREATE INDEX idx_training_records_lap_times ON training_records USING GIN (lap_times);
```

**JSONBインデックスの使用判断基準**:

| テーブル | JSONBフィールド | 検索頻度 | 更新頻度 | インデックス推奨 |
|---------|----------------|---------|---------|----------------|
| `races` | `graded_race_info` | 高 | 低 | ✅ 推奨 |
| `race_entries` | `post_winner_info` | 中 | 低 | ✅ 推奨 |
| `odds` | `horse_numbers` | 中 | **高** | ⚠️ 慎重に検討（更新オーバーヘッド） |
| `odds_tansyo_timeseries` | `horse_numbers` | 高 | 中 | ✅ 推奨 |
| `payouts` | `horse_numbers` | 中 | 低 | ✅ 推奨 |
| `ticket_counts` | `horse_numbers` | 中 | 中 | ✅ 推奨 |
| `training_records` | `lap_times` | 低 | 低 | ⚠️ 必要に応じて追加 |

### 重賞情報（graded_race_info）の構造

```json
[
  {
    "toku_num": "0001",
    "hondai": "レース名本題",
    "grade_cd": "A",
    "race_class_cd": "01",
    "distance": "1800",
    "track_cd": "01"
  }
]
```
