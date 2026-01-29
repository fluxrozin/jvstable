# インデックス戦略

本章では、各テーブルのインデックス戦略とパフォーマンス最適化について記述する。

---

## 1. 必須インデックス

### 1.1 前走データ取得用（最重要）

```sql
-- 馬の前走データ取得（基本）
CREATE INDEX idx_race_entries_horse_date 
ON race_entries(horse_cd, race_date DESC);

-- 馬の条件付き前走データ取得（フィルタリング最適化）
-- 用途: 「東京・芝・2400m」での過去実績取得など
CREATE INDEX idx_race_entries_history_course 
ON race_entries(horse_cd, course_cd, distance, race_date DESC);

-- 用途: 「重馬場」での過去実績取得など
CREATE INDEX idx_race_entries_history_condition 
ON race_entries(horse_cd, track_condition_cd, race_date DESC);

-- 騎手の前走データ取得
CREATE INDEX idx_race_entries_jockey_date 
ON race_entries(jockey_cd, race_date DESC);

-- 調教師の前走データ取得
CREATE INDEX idx_race_entries_trainer_date 
ON race_entries(trainer_cd, race_date DESC);
```

### 1.2 時系列データ取得用

```sql
-- 単勝オッズの最新値取得
CREATE INDEX idx_odds_tansyo_race_timestamp 
ON odds_tansyo_timeseries(race_id, happyo_timestamp DESC);

-- 特定馬番の時系列推移
CREATE INDEX idx_odds_tansyo_race_horse_timestamp 
ON odds_tansyo_timeseries(race_id, horse_numbers, happyo_timestamp DESC);

-- 調教記録の最新値取得
CREATE INDEX idx_training_records_horse_timestamp 
ON training_records(horse_cd, training_timestamp DESC);
```

### 1.3 血統データ取得用

```sql
-- 父馬（種牡馬）産駒検索
CREATE INDEX idx_horses_sire_cd 
ON horses(sire_cd);

-- 母馬産駒検索
CREATE INDEX idx_horses_dam_cd 
ON horses(dam_cd);

-- 母父（BMS: ブルードメアサイアー）産駒検索（重要）
CREATE INDEX idx_horses_dam_sire_cd 
ON horses(dam_sire_cd);

-- JV-Data取り込み用（初回構築時に使用、運用時は低頻度）
CREATE INDEX idx_horses_breeding_num 
ON horses(breeding_num);
```

**設計のポイント**:

- 血統検索は`horse_cd`系（`sire_cd`, `dam_cd`, `dam_sire_cd`）のみでOK
- `breeding_num`インデックスはデータ取り込み時のみ使用
- BMS検索は競馬分析で頻繁に使用するため必須

---

## 2. 推奨インデックス

```sql
-- レース検索用
CREATE INDEX idx_races_date_course 
ON races(date, course_cd);

-- グレード検索用
CREATE INDEX idx_races_grade_date 
ON races(grade_cd, date DESC);

-- グレードレースの検索最適化
CREATE INDEX idx_races_grade_course_date 
ON races(grade_cd, course_cd, date DESC);

-- 出馬表取得用
CREATE INDEX idx_race_entries_race_horse_number 
ON race_entries(race_id, horse_number);

-- 馬主分析用
CREATE INDEX idx_race_entries_owner_date 
ON race_entries(owner_cd, race_date DESC);

-- 人気順での検索用
CREATE INDEX idx_race_entries_race_popularity 
ON race_entries(race_id, popularity);

-- 着順での検索用（レース結果分析）
CREATE INDEX idx_race_entries_race_position 
ON race_entries(race_id, post_final_position);

-- 日付範囲での統計クエリ用
CREATE INDEX idx_race_entries_date_horse 
ON race_entries(race_date, horse_cd);
-- `horse_cd`でパーティションプルーニングは効かないが、グローバルインデックス的な役割を果たす
-- または、各パーティションにインデックスを作成する

-- 【重要】過去走データの取得（特定馬の履歴）
-- アプリケーション側で「ある馬の過去走を取得したい」という要求は頻出する。
-- パーティショニングされているため、race_dateを含まないと全パーティションスキャンになる可能性があるが、
-- PostgreSQL 18では、親テーブルにインデックスを作成すると、すべての子パーティションに自動的に作成される。各パーティションのインデックスを使用する。
-- インデックス`(horse_cd, race_date DESC)`で高速化
```

---

## 3. パーティションテーブルのインデックス戦略

パーティションテーブル（`race_entries`, `races`, `odds_tansyo_timeseries`, `training_records`等）に対するインデックス戦略について説明する。

### 3.1 PostgreSQL 18のパーティションインデックス動作

**PostgreSQL 18の動作**:

- 親テーブル（パーティションテーブル）にインデックスを作成すると、**すべての子パーティションに自動的に作成される**
- 各パーティションは独立したインデックスを持つ
- クエリ実行時、PostgreSQLは適切なパーティションを選択し（パーティションプルーニング）、該当パーティションのインデックスを使用する

**例**:

```sql
-- 親テーブルにインデックスを作成
CREATE INDEX idx_race_entries_horse_date 
ON race_entries(horse_cd, race_date DESC);

-- このインデックスは、すべての子パーティション（race_entries_2023, race_entries_2024等）に自動的に作成される
-- 各パーティションは独立したインデックスを持つ
```

### 3.2 パーティションキーを含むインデックスの重要性

**パーティションキーを含むインデックスの重要性**:

パーティションテーブルに対するクエリでは、**パーティションキー（`race_date`等）を含むインデックス**が重要である。

**理由**:

1. **パーティションプルーニングの効率化**: パーティションキーを含む条件により、不要なパーティションを除外できる
2. **インデックス効率の向上**: パーティションキーを含むインデックスは、各パーティション内での検索を高速化する
3. **全パーティションスキャンの回避**: パーティションキーを含まないクエリは、すべてのパーティションをスキャンする可能性がある

**推奨パターン**:

```sql
-- ✅ 推奨: パーティションキー（race_date）を含むインデックス
CREATE INDEX idx_race_entries_horse_date 
ON race_entries(horse_cd, race_date DESC);

-- このインデックスを使用するクエリ例
SELECT * FROM race_entries
WHERE horse_cd = '1234567890'
  AND race_date < '2026-01-25'  -- パーティションキーを含む条件
ORDER BY race_date DESC
LIMIT 5;
-- → パーティションプルーニングが効き、該当パーティションのみスキャンされる
```

**非推奨パターン**:

```sql
-- ⚠️ 非推奨: パーティションキーを含まないインデックス
CREATE INDEX idx_race_entries_horse_cd_only 
ON race_entries(horse_cd);

-- このインデックスを使用するクエリ例
SELECT * FROM race_entries
WHERE horse_cd = '1234567890'  -- パーティションキーを含まない条件
ORDER BY race_date DESC
LIMIT 5;
-- → すべてのパーティションをスキャンする可能性がある（パフォーマンス低下）
```

### 3.3 パーティションテーブル別のインデックス戦略

#### race_entriesテーブル

**パーティションキー**: `race_date`（年単位パーティショニング）

**必須インデックス**:

```sql
-- パーティションキー（race_date）を含むインデックス
CREATE INDEX idx_race_entries_horse_date 
ON race_entries(horse_cd, race_date DESC);

CREATE INDEX idx_race_entries_jockey_date 
ON race_entries(jockey_cd, race_date DESC);

CREATE INDEX idx_race_entries_trainer_date 
ON race_entries(trainer_cd, race_date DESC);

CREATE INDEX idx_race_entries_owner_date 
ON race_entries(owner_cd, race_date DESC);
```

**推奨インデックス**:

```sql
-- 条件付き過去走検索用（パーティションキーを含む）
CREATE INDEX idx_race_entries_history_course 
ON race_entries(horse_cd, course_cd, track_cd, distance, race_date DESC);

CREATE INDEX idx_race_entries_history_condition 
ON race_entries(horse_cd, track_condition_cd, race_date DESC);
```

#### racesテーブル

**パーティションキー**: `date`（年単位パーティショニング）

**推奨インデックス**:

```sql
-- パーティションキー（date）を含むインデックス
CREATE INDEX idx_races_date_course 
ON races(date, course_cd);

CREATE INDEX idx_races_grade_date 
ON races(grade_cd, date DESC);

CREATE INDEX idx_races_grade_course_date 
ON races(grade_cd, course_cd, date DESC);
```

#### odds_tansyo_timeseriesテーブル

**パーティションキー**: `race_date`（年単位パーティショニング）

**推奨インデックス**:

```sql
-- パーティションキー（race_date）を含むインデックス
CREATE INDEX idx_odds_tansyo_race_timestamp 
ON odds_tansyo_timeseries(race_id, happyo_timestamp DESC);

-- 注意: race_dateを含めるとより効率的だが、race_idでパーティションを特定できる場合は省略可能
-- ただし、パーティションプルーニングを確実にするため、race_dateを含めることを推奨
```

### 3.4 インデックス作成時の注意事項

**パーティションキーの順序**:

- パーティションキーは、インデックスの**最後のカラム**として配置することを推奨
- 例: `(horse_cd, race_date DESC)` ではなく `(horse_cd, course_cd, race_date DESC)` の順序

**理由**:

- パーティションプルーニングは、パーティションキーを含む条件で効く
- インデックスの先頭カラムは、パーティション内での検索を高速化する
- パーティションキーを最後に配置することで、両方の効果を得られる

**実装例**:

```sql
-- ✅ 推奨: パーティションキー（race_date）を最後に配置
CREATE INDEX idx_race_entries_history_course 
ON race_entries(horse_cd, course_cd, track_cd, distance, race_date DESC);

-- クエリ例
SELECT * FROM race_entries
WHERE horse_cd = '1234567890'
  AND course_cd = '05'  -- 東京
  AND distance = 2400
  AND race_date < '2026-01-25'  -- パーティションキー
ORDER BY race_date DESC;
-- → パーティションプルーニング + パーティション内インデックス検索の両方が効く
```

---

## 4. パフォーマンス最適化

### 3.1 冗長化の活用

**`race_date`の冗長化**:

- `race_entries`テーブルに`race_date`を追加
- 前走データ取得時のJOINを回避
- インデックス`(horse_cd, race_date DESC)`で高速化

**同期メカニズム**:

`race_entries.race_date`は`races.date`から取得した冗長フィールドであるため、同期が必要である。以下の方法で同期を確保する：

1. **アプリケーションレベル**: `race_entries`挿入時に`races.date`から値を設定
2. **トリガー（推奨）**: `races.date`更新時に自動同期

```sql
-- race_date同期用トリガー（PostgreSQL）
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

**注意**: 通常、`races.date`は変更されないため、このトリガーが実行されることは稀である。

**騎手名・調教師名の冗長化**:

- `race_entries`テーブルに直接保持
- 出馬表取得時のJOINを回避
- 詳細情報が必要な場合のみ`jockeys`・`trainers`テーブルとJOIN

**設計意図**: 騎手名・調教師名はレース時点の「スナップショット」として保持する。これにより、マスターデータの更新（改名など）が過去のレース記録に影響しない。

### 3.2 複合インデックスの活用

**降順インデックス**:

- `(horse_cd, race_date DESC)`: 最新の前走データを高速取得

**複合インデックス**:

- `(race_id, happyo_timestamp DESC)`: 最新オッズの高速取得

---

## 5. JSONB型の活用

PostgreSQLの`JSONB`型を採用する。

**メリット**:

- **GINインデックス対応**: 配列要素の検索が高速
- **演算子サポート**: `@>`, `<@`, `?`, `?|`, `?&`などの演算子が使用可能
- **パフォーマンス**: バイナリ形式で保存され、パース不要
- **機能豊富**: `jsonb_array_length`, `jsonb_array_elements`などの関数が利用可能

**使用例**:

```sql
-- 重賞情報のJSONBインデックス作成
CREATE INDEX idx_races_graded_race_info 
ON races USING GIN (graded_race_info);

-- G1レースの検索（JSONBの包含演算子を使用）
SELECT race_id, race_name, graded_race_info
FROM races 
WHERE graded_race_info @> '[{"grade_cd": "1"}]';

-- 重賞情報の配列長を取得
SELECT 
    race_id,
    race_name,
    jsonb_array_length(graded_race_info) AS jyusyo_count
FROM races
WHERE graded_race_info IS NOT NULL;

-- 馬番を含むオッズの検索
SELECT race_id, odds_type, odds_value
FROM odds
WHERE horse_numbers @> '[1]';  -- 1番馬を含む

-- 馬連で1-2番の組み合わせを検索
SELECT race_id, odds_value
FROM odds
WHERE odds_type = 'umaren'
  AND horse_numbers @> '[1, 2]';
```

**注意事項**:

- `JSONB`型は`TEXT`型よりもストレージを消費する場合がある
- 他のデータベース（MySQL、SQLiteなど）を使用する場合は、`TEXT`型でJSON文字列として保存し、アプリケーションでパースする

---

## 6. JSONBフィールドの使用一覧

PostgreSQLの`JSONB`型を使用することで、以下のメリットがある：

- **インデックス作成が可能**: GINインデックスによる高速検索
- **クエリ最適化**: JSONBオペレータによる効率的なクエリ
- **ストレージ効率**: バイナリ形式で保存、重複キーの自動除去

以下のフィールドで`JSONB`型を使用：

| テーブル | フィールド | 用途 | 情報区分 | JSON Schema |
|---------|-----------|------|---------|------------|
| `races` | `graded_race_info` | 重賞情報配列（最大3件） | 事前情報 | [`schemas/graded_race_info.schema.json`](../../schemas/graded_race_info.schema.json) |
| `races` | `post_lap_time` | ラップタイム配列 | 事後情報 | - |
| `races` | `post_prize_money` | 本賞金配列 | 事後情報 | [`schemas/post_prize_money.schema.json`](../../schemas/post_prize_money.schema.json) |
| `races` | `post_added_money` | 付加賞金配列 | 事後情報 | [`schemas/post_added_money.schema.json`](../../schemas/post_added_money.schema.json) |
| `races` | `post_corner_info` | コーナー通過順位 | 事後情報 | [`schemas/post_corner_info.schema.json`](../../schemas/post_corner_info.schema.json) |
| `races` | `post_record_horse_info` | レコード保持馬情報（最大3頭） | 事後情報 | [`schemas/post_record_horse_info.schema.json`](../../schemas/post_record_horse_info.schema.json) |
| `race_entries` | `post_winner_info` | 1着馬（相手馬）情報 | 事後情報 | [`schemas/post_winner_info.schema.json`](../../schemas/post_winner_info.schema.json) |
| `odds` | `horse_numbers` | 馬番または組み | 事前情報 | [`schemas/horse_numbers.schema.json`](../../schemas/horse_numbers.schema.json) |
| `odds_tansyo_timeseries` | `horse_numbers` | 馬番 | 事前情報 | [`schemas/horse_numbers.schema.json`](../../schemas/horse_numbers.schema.json) |
| `payouts` | `horse_numbers` | 馬番または組み | 事後情報 | [`schemas/horse_numbers.schema.json`](../../schemas/horse_numbers.schema.json) |
| `ticket_counts` | `horse_numbers` | 馬番または組み | 事前情報 | [`schemas/horse_numbers.schema.json`](../../schemas/horse_numbers.schema.json) |

**JSON Schemaの参照**:

各JSONBフィールドの構造定義は、`schemas/`ディレクトリにJSON Schema形式で定義されている。
ETL処理でのデータバリデーションや、アプリケーション側での型チェックに使用することを推奨する。

詳細は [`schemas/README.md`](../../schemas/README.md) を参照のこと。

**推奨インデックス**:

```sql
-- 重賞情報のJSONBインデックス
CREATE INDEX idx_races_graded_race_info ON races USING GIN (graded_race_info);

-- 馬番検索用のJSONBインデックス
CREATE INDEX idx_odds_horse_numbers ON odds USING GIN (horse_numbers);
CREATE INDEX idx_odds_tansyo_horse_numbers ON odds_tansyo_timeseries USING GIN (horse_numbers);
CREATE INDEX idx_payouts_horse_numbers ON payouts USING GIN (horse_numbers);
CREATE INDEX idx_ticket_counts_horse_numbers ON ticket_counts USING GIN (horse_numbers);

-- 調教ラップタイムのJSONBインデックス
CREATE INDEX idx_training_records_lap_times ON training_records USING GIN (lap_times);
```

---

## 7. 重賞情報（graded_race_info）の構造

`races`テーブルの`graded_race_info`フィールドは、JV_YS_SCHEDULE構造体の`JyusyoInfo[3]`（重賞情報配列）をJSON配列として保存する。

### JSON構造

```json
[
  {
    "toku_num": "0001",
    "hondai": "レース名本題",
    "ryakusyo10": "レース名略称10文字",
    "ryakusyo6": "レース名略称6文字",
    "ryakusyo3": "レース名略称3文字",
    "grade_edition": "001",
    "grade_cd": "1",
    "race_class_cd": "01",
    "race_sign_cd": "001",
    "weight_class_cd": "1",
    "distance": "1800",
    "track_cd": "01"
  }
]
```

### フィールド説明

各重賞情報オブジェクトには以下のフィールドが含まれる：

- `toku_num`: 特別競走番号（4文字）
- `hondai`: 競走名本題（60文字）
- `ryakusyo10`: 競走名略称10文字（20文字）
- `ryakusyo6`: 競走名略称6文字（12文字）
- `ryakusyo3`: 競走名略称3文字（6文字）
- `grade_edition`: 重賞回次（3文字）
- `grade_cd`: グレードコード（1文字）
- `race_class_cd`: 競走種別コード（2文字）
- `race_sign_cd`: 競走記号コード（3文字）
- `weight_class_cd`: 重量種別コード（1文字）
- `distance`: 距離（4文字、メートル）
- `track_cd`: トラックコード（2文字）

### データの保存方針

JV_YS_SCHEDULEは日次レベルの情報（レース番号なし）で、その日の重賞情報（最大3件）を含む。

**保存方法**:

- 同じ日のすべてのレース（`year`, `month_day`, `course_cd`, `kai`, `nichi`が同じ）に、同じ重賞情報（`graded_race_info`）を保存する
- 重賞情報がない場合は`NULL`または空配列`[]`を保存する

---

## 8. 時系列データの管理

以下のテーブルは時系列データとして管理する：

- **`odds_tansyo_timeseries`**: 単勝オッズのみ時系列データとして保存

**時系列データの取得方法**:

- **最新値**: `ORDER BY happyo_timestamp DESC LIMIT 1`
- **時系列推移**: `ORDER BY happyo_timestamp ASC`
- **特定時刻の値**: `WHERE happyo_timestamp = :timestamp`

**注意**:

- 単勝オッズの最新値は`odds`テーブルにも保存される（時系列データは`odds_tansyo_timeseries`で管理）
- その他のオッズ（複勝、馬連、ワイド、馬単、3連複、3連単）は`odds`テーブルに最新値のみ保存
