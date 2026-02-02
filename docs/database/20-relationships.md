# リレーションシップとデータ整合性

本ドキュメントでは、テーブル間のリレーションシップ、外部キー制約、ゴーストレコードパターン、データ品質モニタリングについて定義する。

---

## 目次

1. [リレーションシップ](#1-リレーションシップ)
2. [外部キー制約](#2-外部キー制約)
3. [ゴーストレコードパターン](#3-ゴーストレコードパターン)
4. [データ変更管理の方針](#4-データ変更管理の方針)
5. [レース出走状態の遷移](#5-レース出走状態の遷移)
6. [データ品質モニタリング](#6-データ品質モニタリング)
7. [チェック制約・ユニーク制約](#7-チェック制約ユニーク制約)
8. [トリガー関数一覧](#8-トリガー関数一覧)

---

## 1. リレーションシップ

### ER図

```mermaid
erDiagram
    races ||--|{ race_entries : "contains"
    races ||--|{ odds : "has"
    races ||--|{ odds_win_history : "has"
    races ||--|{ payouts : "has"
    races ||--|{ ticket_counts : "has"
    races }|--|| courses : "held_at"

    horses ||--|{ race_entries : "enters"
    horses ||--|{ training_records : "has"
    
    jockeys |o--|{ race_entries : "rides"
    trainers |o--|{ race_entries : "trains"
    owners |o--|{ race_entries : "owns"

    jockeys }o--|| trainers : "belongs_to"
    jockey_transfers }|--|| jockeys : "history_of"
    
    horses }o--|| breeders : "bred_by"
    horses |o--|| horses : "sire"
    horses |o--|| horses : "dam"
```

### テキスト記述

```
races (1) ----< (N) race_entries
horses (1) ----< (N) race_entries
jockeys (1) ----< (N) race_entries
trainers (1) ----< (N) race_entries
owners (1) ----< (N) race_entries
trainers (1) ----< (N) jockeys (所属騎手)
horses (1) ----< (N) training_records
races (1) ----< (N) odds
races (1) ----< (N) odds_win_history
races (1) ----< (N) payouts

race_entries (1) ----< (1) race_entries_extra (race_id, horse_numberで結合)

horses.sire_cd -----> horses.horse_cd (父馬)
horses.dam_cd -----> horses.horse_cd (母馬)
horses.dam_sire_cd -----> horses.horse_cd (母父/BMS)
```

---

## 2. 外部キー制約

### 必須の外部キー制約

```sql
ALTER TABLE race_entries ADD CONSTRAINT fk_race_entries_race_id 
FOREIGN KEY (race_id) REFERENCES races(race_id);

ALTER TABLE race_entries ADD CONSTRAINT fk_race_entries_horse_cd 
FOREIGN KEY (horse_cd) REFERENCES horses(horse_cd);

ALTER TABLE race_entries ADD CONSTRAINT fk_race_entries_jockey_cd 
FOREIGN KEY (jockey_cd) REFERENCES jockeys(jockey_cd);

ALTER TABLE race_entries ADD CONSTRAINT fk_race_entries_trainer_cd 
FOREIGN KEY (trainer_cd) REFERENCES trainers(trainer_cd);

ALTER TABLE race_entries ADD CONSTRAINT fk_race_entries_owner_cd 
FOREIGN KEY (owner_cd) REFERENCES owners(owner_cd);

ALTER TABLE training_records ADD CONSTRAINT fk_training_records_horse_cd 
FOREIGN KEY (horse_cd) REFERENCES horses(horse_cd);

ALTER TABLE odds ADD CONSTRAINT fk_odds_race_id 
FOREIGN KEY (race_id) REFERENCES races(race_id);

ALTER TABLE payouts ADD CONSTRAINT fk_payouts_race_id 
FOREIGN KEY (race_id) REFERENCES races(race_id);

ALTER TABLE ticket_counts ADD CONSTRAINT fk_ticket_counts_race_id 
FOREIGN KEY (race_id) REFERENCES races(race_id);
```

### 設定しない外部キー制約

| テーブル | フィールド | 参照先 | 理由 |
|---------|-----------|--------|------|
| `horses` | `sire_cd` 等 | `horses.horse_cd` | 自己参照による初期ロード時の循環参照回避のため |
| `jockeys` | `trainer_cd` | `trainers.trainer_cd` | 地方・海外騎手はJRA調教師を持たない場合があるため |

---

## 3. ゴーストレコードパターン

データロード順序の依存関係を解消するため、**ゴーストレコード（スタブ）パターン**を採用する。

### 仕組み

- `race_entries`への挿入時、参照先のマスタにレコードが存在しない場合、自動的に「仮のレコード（ゴースト）」を作成する
- `is_stub = TRUE` フラグでゴーストであることを明示する
- 後続のマスタデータロードで正しい情報に上書きされ、`is_stub = FALSE` に更新される

### 対象テーブル

- `jockeys`
- `trainers`
- `owners`
- `breeders`
- `horses`

### トリガー関数定義

**実装箇所**: `schemas/init.sql`

```sql
CREATE OR REPLACE FUNCTION ensure_jockey_exists() RETURNS TRIGGER AS $$
BEGIN
    IF NEW.jockey_cd IS NOT NULL THEN
        INSERT INTO jockeys (jockey_cd, jockey_name, is_stub, created_at, updated_at)
        VALUES (NEW.jockey_cd, '未登録騎手', TRUE, NOW(), NOW())
        ON CONFLICT (jockey_cd) DO NOTHING;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION ensure_trainer_exists() RETURNS TRIGGER AS $$
BEGIN
    IF NEW.trainer_cd IS NOT NULL THEN
        INSERT INTO trainers (trainer_cd, trainer_name, is_stub, created_at, updated_at)
        VALUES (NEW.trainer_cd, '未登録調教師', TRUE, NOW(), NOW())
        ON CONFLICT (trainer_cd) DO NOTHING;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION ensure_owner_exists() RETURNS TRIGGER AS $$
BEGIN
    IF NEW.owner_cd IS NOT NULL THEN
        INSERT INTO owners (owner_cd, owner_name, is_stub, created_at, updated_at)
        VALUES (NEW.owner_cd, '未登録馬主', TRUE, NOW(), NOW())
        ON CONFLICT (owner_cd) DO NOTHING;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION ensure_horse_exists() RETURNS TRIGGER AS $$
BEGIN
    IF NEW.horse_cd IS NOT NULL THEN
        INSERT INTO horses (horse_cd, horse_name, is_stub, created_at, updated_at)
        VALUES (NEW.horse_cd, '未登録馬', TRUE, NOW(), NOW())
        ON CONFLICT (horse_cd) DO NOTHING;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
```

### トリガー設定

**実装箇所**: `schemas/init.sql`

```sql
CREATE TRIGGER trg_ensure_jockey_exists_before_insert
BEFORE INSERT OR UPDATE ON race_entries
FOR EACH ROW EXECUTE FUNCTION ensure_jockey_exists();

CREATE TRIGGER trg_ensure_trainer_exists_before_insert
BEFORE INSERT OR UPDATE ON race_entries
FOR EACH ROW EXECUTE FUNCTION ensure_trainer_exists();

CREATE TRIGGER trg_ensure_owner_exists_before_insert
BEFORE INSERT OR UPDATE ON race_entries
FOR EACH ROW EXECUTE FUNCTION ensure_owner_exists();

CREATE TRIGGER trg_ensure_horse_exists_before_insert
BEFORE INSERT OR UPDATE ON race_entries
FOR EACH ROW EXECUTE FUNCTION ensure_horse_exists();
```

### ETL順序

1. **Level 0（マスタ）**: `courses`, `jockeys`, `trainers`, `owners`, `breeders`
2. **Level 1（基本）**: `horses`
3. **Level 2（トランザクション）**: `races`, `race_entries`
4. **Level 3（従属）**: `odds`, `payouts`, `training_records`

---

## 4. データ変更管理の方針

### 変化しないデータ

- レース識別情報: `date`, `course_cd`, `round_number`, `day_number`, `race_number`
- レース名: `race_name`, `grade_cd`
- 出走基本情報: `race_id`, `horse_cd`, `horse_number`, `bracket_number`

### 変化する可能性があるデータ

**天候・馬場状態**:

- `weather_cd`, `track_condition_cd`（最新値）
- `weather_cd_before`, `track_condition_cd_before`（変更前値）

**騎手変更**:

- `jockey_cd`, `jockey_name`（最新値）
- `jockey_cd_before`, `jockey_name_before`（変更前値）

**馬体重**:

- `body_weight`, `weight_diff_sign`, `weight_diff`（出走前まで更新）

### レース後確定データ（`post_`プレフィックス）

- `post_final_position`: 確定着順
- `post_time`, `post_time_sec`: 走破タイム
- `post_margin_cd`, `post_margin_length`: 着差
- `post_position_4c`: 4コーナー順位
- `post_prize_money`: 獲得賞金

---

## 5. レース出走状態の遷移

### 状態遷移図

```mermaid
stateDiagram-v2
    [*] --> Entry: 出走登録
    Entry --> Scratched: 取消・除外 (異常コード 1, 2, 3)
    Entry --> RaceStart: 発走
    RaceStart --> Finished: 完走 (異常コード 0)
    RaceStart --> DNF: 競走中止 (異常コード 4)
    RaceStart --> DQ: 失格 (異常コード 5)
    Finished --> Demoted: 降着 (異常コード 0, 着順変更)
```

### 状態ごとのカラム値定義

| 状態 | exception_cd | post_final_position | post_time | 定義の理由 |
|------|--------------|---------------------|-----------|-----------|
| **正常完走** | 0 | 1〜18 | 数値 | 正常な計測値が存在する |
| **降着** | 0 | 変更後順位 | 数値 | 完走しており、タイムは有効 |
| **出走取消** | 1 | NULL | NULL | 走っていないため値は存在しない |
| **発走除外** | 2 | NULL | NULL | 同上 |
| **競走除外** | 3 | NULL | NULL | レース直前に除外された |
| **競走中止** | 4 | NULL | NULL | ゴールしていない |
| **失格** | 5 | NULL | NULL | 記録が剥奪された |

---

## 6. データ品質モニタリング

### 残留ゴースト検知

**監視方針**:

- **監視頻度**: 日次バッチ（ETL完了後）
- **警告閾値**: 7日以上残存するスタブレコード
- **通知方法**: `error_logs`テーブルに記録、または管理者に通知

```sql
-- 残留ゴースト検知クエリ（7日以上残存）
WITH stale_stubs AS (
    SELECT 'jockeys' AS table_name, jockey_cd AS code, created_at
    FROM jockeys WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '7 days'
    UNION ALL
    SELECT 'trainers', trainer_cd, created_at
    FROM trainers WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '7 days'
    UNION ALL
    SELECT 'owners', owner_cd, created_at
    FROM owners WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '7 days'
    UNION ALL
    SELECT 'breeders', breeder_cd, created_at
    FROM breeders WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '7 days'
    UNION ALL
    SELECT 'horses', horse_cd, created_at
    FROM horses WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '7 days'
)
SELECT table_name, code AS record_id, created_at, NOW() - created_at AS duration
FROM stale_stubs
ORDER BY created_at ASC;

-- 自動通知プロシージャ
CREATE OR REPLACE PROCEDURE check_stale_stubs()
LANGUAGE plpgsql AS $$
DECLARE
    stale_count INTEGER;
BEGIN
    WITH stale_stubs AS (
        SELECT 'jockeys' AS table_name, jockey_cd AS code, created_at
        FROM jockeys WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '7 days'
        UNION ALL
        SELECT 'trainers', trainer_cd, created_at
        FROM trainers WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '7 days'
        UNION ALL
        SELECT 'owners', owner_cd, created_at
        FROM owners WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '7 days'
        UNION ALL
        SELECT 'breeders', breeder_cd, created_at
        FROM breeders WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '7 days'
        UNION ALL
        SELECT 'horses', horse_cd, created_at
        FROM horses WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '7 days'
    )
    SELECT COUNT(*) INTO stale_count FROM stale_stubs;
    
    IF stale_count > 0 THEN
        INSERT INTO error_logs (
            process_name,
            error_type,
            severity_level,
            error_message,
            occurred_at
        ) VALUES (
            'stale_stub_checker',
            'Data Quality',
            'WARNING',
            format('Found %s stale stub records (older than 7 days)', stale_count),
            NOW()
        );
        RAISE NOTICE 'Found % stale stub records', stale_count;
    END IF;
END;
$$;
```

### データ品質メトリクス

| メトリクス名 | 定義 | 目標値 | 閾値（警告） |
|------------|------|--------|------------|
| データ完全性率 | 必須フィールドがNULLでない割合 | ≥ 99.5% | < 99.0% |
| ゴーストレコード率 | is_stub=TRUEの割合 | ≤ 0.5% | > 1.0% |
| 残留ゴースト率 | 3日以上経過したゴーストの割合 | ≤ 5.0% | > 10.0% |
| データ整合性率 | FK制約違反がない割合 | = 100% | < 99.9% |
| 冗長フィールド同期率 | race_date同期率 | = 100% | < 99.9% |

---

## 7. チェック制約・ユニーク制約

**実装場所**: `schemas/init.sql`

本セクションで記載する制約は、`schemas/init.sql` の `CREATE TABLE` 文内で `CONSTRAINT` として定義されている。以下に示す `ALTER TABLE` 形式は参考用であり、実際の実装は `init.sql` を参照すること。

### チェック制約一覧

全テーブルのチェック制約を以下にまとめる。

#### racesテーブル

**実装箇所**: `schemas/init.sql`

```sql
-- レース番号（1-14R）
ALTER TABLE races ADD CONSTRAINT chk_race_number 
CHECK (race_number >= 1 AND race_number <= 14);

-- グレードコード（JV-Data コード表 2003）
ALTER TABLE races ADD CONSTRAINT chk_grade_cd 
CHECK (grade_cd IS NULL OR grade_cd IN ('A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'L', ' '));

-- 距離（400-6000m。芝〜障害を許容。race_entries にのみ定義）
ALTER TABLE race_entries ADD CONSTRAINT chk_distance 
CHECK (distance IS NULL OR (distance >= 400 AND distance <= 6000));
```

#### race_entriesテーブル

**実装箇所**: `schemas/init.sql`

```sql
-- 着順（1-18着）
ALTER TABLE race_entries ADD CONSTRAINT chk_post_final_position 
CHECK (post_final_position IS NULL OR (post_final_position >= 1 AND post_final_position <= 18));

-- 馬番（1-18番）
ALTER TABLE race_entries ADD CONSTRAINT chk_horse_number 
CHECK (horse_number >= 1 AND horse_number <= 18);

-- 枠番（1-8枠）
ALTER TABLE race_entries ADD CONSTRAINT chk_bracket_number 
CHECK (bracket_number IS NULL OR (bracket_number >= 1 AND bracket_number <= 8));

-- 負担重量（40.0-80.0kg、単位0.5kg）
ALTER TABLE race_entries ADD CONSTRAINT chk_impost_weight 
CHECK (impost_weight IS NULL OR (impost_weight >= 40.0 AND impost_weight <= 80.0));

-- 馬体重（300-700kg）
ALTER TABLE race_entries ADD CONSTRAINT chk_body_weight 
CHECK (body_weight IS NULL OR (body_weight >= 300 AND body_weight <= 700));

-- 同着区分
ALTER TABLE race_entries ADD CONSTRAINT chk_post_dead_heat_type 
CHECK (post_dead_heat_type IS NULL OR post_dead_heat_type IN ('0', '1'));

-- 同着頭数
ALTER TABLE race_entries ADD CONSTRAINT chk_post_dead_heat_count 
CHECK (post_dead_heat_count IS NULL OR (post_dead_heat_count >= 0 AND post_dead_heat_count <= 2));

-- レコード更新区分
ALTER TABLE race_entries ADD CONSTRAINT chk_post_record_update_type 
CHECK (post_record_update_type IS NULL OR post_record_update_type IN ('0', '1', '2'));
```

#### horsesテーブル

**実装箇所**: `schemas/init.sql`

```sql
-- ステータス
ALTER TABLE horses ADD CONSTRAINT chk_horses_status 
CHECK (status IS NULL OR status IN ('active', 'retired', 'deceased', 'deleted'));
```

### ユニーク制約

**実装箇所**: `schemas/init.sql`

```sql
-- レースの一意性
ALTER TABLE races ADD CONSTRAINT uk_races_unique 
UNIQUE (year, month_day, course_cd, round_number, day_number, race_number);

-- 出走馬の一意性
ALTER TABLE race_entries ADD CONSTRAINT uk_race_entries_unique 
UNIQUE (race_id, horse_number, race_date);
```

---

## 8. トリガー関数一覧

**実装場所**: `schemas/init.sql`（5. トリガーセクション）

本データベースで使用されるトリガー関数とトリガーの一覧を以下に示す。

### 8.1 トリガー一覧表

| トリガー名 | テーブル | タイミング | 目的 | 関数名 |
|-----------|---------|----------|------|--------|
| `trg_sync_race_date` | `races` | AFTER UPDATE | `race_entries.race_date`の同期 | `sync_race_date()` |
| `trg_update_descendant_pedigree` | `horses` | AFTER UPDATE | 血統名称の更新伝播 | `update_descendant_pedigree()` |
| `trg_ensure_jockey_exists_before_insert` | `race_entries` | BEFORE INSERT OR UPDATE | ゴーストレコード作成（騎手） | `ensure_jockey_exists()` |
| `trg_ensure_trainer_exists_before_insert` | `race_entries` | BEFORE INSERT OR UPDATE | ゴーストレコード作成（調教師） | `ensure_trainer_exists()` |
| `trg_ensure_owner_exists_before_insert` | `race_entries` | BEFORE INSERT OR UPDATE | ゴーストレコード作成（馬主） | `ensure_owner_exists()` |
| `trg_ensure_horse_exists_before_insert` | `race_entries` | BEFORE INSERT OR UPDATE | ゴーストレコード作成（馬） | `ensure_horse_exists()` |

### 8.2 トリガー詳細

#### 8.2.1 `trg_sync_race_date`（race_date同期）

**実装箇所**: `schemas/init.sql`

**目的**: `races.date`が更新された際に、関連する`race_entries.race_date`を自動的に同期する。

**定義場所**: [11-tables-races.md](11-tables-races.md#race_dateの同期メカニズム)

**動作**: `races.date`が変更された場合、同じ`race_id`を持つすべての`race_entries`レコードの`race_date`を更新する。

#### 8.2.2 `trg_update_descendant_pedigree`（血統名称更新伝播）

**実装箇所**: `schemas/init.sql`

**目的**: `horses`テーブルの血統名称（`sire_name`, `dam_name`等）が更新された際に、子孫馬の血統名称を自動的に更新する。

**定義場所**: [10-tables-master.md](10-tables-master.md)（血統名称の更新伝播セクション）

**動作**: 親馬の血統名称が変更された場合、その馬を祖先に持つすべての子孫馬の血統名称を再計算する。

#### 8.2.3 ゴーストレコード作成トリガー

**実装箇所**: `schemas/init.sql`

**目的**: `race_entries`への挿入・更新時に、参照先のマスタレコード（`jockeys`, `trainers`, `owners`, `horses`）が存在しない場合、自動的にゴーストレコードを作成する。

**定義場所**: [20-relationships.md](20-relationships.md#3-ゴーストレコードパターン)

**動作**:

- `jockey_cd`が指定されているが`jockeys`テーブルに存在しない場合、`is_stub = TRUE`のゴーストレコードを作成
- `trainer_cd`, `owner_cd`, `horse_cd`についても同様

**注意**: ゴーストレコードは後で正式なデータに置き換えられる前提で作成される。
