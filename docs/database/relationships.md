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
9. [ストアドプロシージャ一覧](#9-ストアドプロシージャ一覧)

---

## 1. リレーションシップ

### ER図（FK制約あり）

```mermaid
erDiagram
    races ||--|{ race_entries : "contains"
    races ||--|{ odds : "has"
    races ||--|{ payouts : "has"
    races ||--|{ race_entries_extra : "has"
    races ||--|{ dm_mining_predictions : "has"
    races ||--|{ tm_mining_predictions : "has"

    horses ||--|{ race_entries : "enters"
    horses ||--|{ training_records : "has"

    jockeys |o--|{ race_entries : "rides"
    trainers |o--|{ race_entries : "trains"
    owners |o--|{ race_entries : "owns"
```

### ER図（論理的関連・FK制約なし）

```mermaid
erDiagram
    races ||--|{ race_events : "has (no FK)"
    races ||--|{ race_entry_snapshots : "has (no FK)"

    jockeys }o--|| trainers : "belongs_to (FK)"
    horses |o--|| horses : "sire (no FK)"
    horses |o--|| horses : "dam (no FK)"

    breeding_horses |o--|| breeding_horses : "sire (no FK)"
    breeding_horses |o--|| breeding_horses : "dam (no FK)"
```

### テキスト記述

**FK制約あり（実線）**:

```
races (1) ────< (N) race_entries
horses (1) ────< (N) race_entries
jockeys (1) ────< (N) race_entries
trainers (1) ────< (N) race_entries
owners (1) ────< (N) race_entries
horses (1) ────< (N) training_records
races (1) ────< (N) odds
races (1) ────< (N) payouts
races (1) ────< (N) race_entries_extra
races (1) ────< (N) dm_mining_predictions
races (1) ────< (N) tm_mining_predictions
```

**FK制約なし（論理的関連のみ）**:

```
races (1) ──── (N) odds_win_history（FK制約あり、PostgreSQL 18でパーティションテーブルのFK対応済み）
races (1) ···· (N) race_events（イベントログ、疎結合。下記参照）
races (1) ···· (N) race_entry_snapshots（スナップショット履歴、疎結合。下記参照）

trainers (1) ──── (N) jockeys（所属調教師。FK制約あり＋ゴーストレコードトリガーで整合性担保）
trainers (1) ──── (N) horses（管理調教師。FK制約あり＋ゴーストレコードトリガーで整合性担保）
breeders (1) ──── (N) horses（生産者。FK制約あり＋ゴーストレコードトリガーで整合性担保）
owners (1) ──── (N) horses（馬主。FK制約あり＋ゴーストレコードトリガーで整合性担保）

horses.sire_cd ····> horses.horse_cd（父馬。自己参照循環回避のためFK省略）
horses.dam_cd ····> horses.horse_cd（母馬。同上）
horses.dam_sire_cd ····> horses.horse_cd（母父/BMS。同上）

race_entries (1) ···· (0..1) race_entries_extra（race_id, horse_numberで結合。race_entries_extraのFK先はraces）
```

---

## 2. 外部キー制約

### 実装済みの外部キー制約

以下のFKは `schemas/init.sql` の `CREATE TABLE` 文内で定義されている。

#### race_entries テーブル（名前付き CONSTRAINT）

```sql
CONSTRAINT fk_race_entries_race_id FOREIGN KEY (race_id) REFERENCES races(race_id)
CONSTRAINT fk_race_entries_horse_cd FOREIGN KEY (horse_cd) REFERENCES horses(horse_cd)
CONSTRAINT fk_race_entries_jockey_cd FOREIGN KEY (jockey_cd) REFERENCES jockeys(jockey_cd)
CONSTRAINT fk_race_entries_trainer_cd FOREIGN KEY (trainer_cd) REFERENCES trainers(trainer_cd)
CONSTRAINT fk_race_entries_owner_cd FOREIGN KEY (owner_cd) REFERENCES owners(owner_cd)
```

#### race_entries_extra テーブル（名前付き CONSTRAINT）

```sql
CONSTRAINT fk_race_entries_extra_race_id FOREIGN KEY (race_id) REFERENCES races(race_id)
```

#### horses テーブル（名前付き CONSTRAINT）

```sql
CONSTRAINT fk_horses_trainer_cd FOREIGN KEY (trainer_cd) REFERENCES trainers(trainer_cd)
CONSTRAINT fk_horses_breeder_cd FOREIGN KEY (breeder_cd) REFERENCES breeders(breeder_cd)
CONSTRAINT fk_horses_owner_cd FOREIGN KEY (owner_cd) REFERENCES owners(owner_cd)
```

※ ゴーストレコードトリガー `ensure_horse_master_refs()` により、参照先マスタが存在しない場合はスタブを自動作成する。

#### jockeys テーブル（名前付き CONSTRAINT）

```sql
CONSTRAINT fk_jockeys_trainer_cd FOREIGN KEY (trainer_cd) REFERENCES trainers(trainer_cd)
```

※ ゴーストレコードトリガー `ensure_trainer_exists()` により、所属調教師マスタが存在しない場合はスタブを自動作成する。

#### その他のテーブル（インライン REFERENCES）

```sql
-- odds
race_id VARCHAR(12) NOT NULL REFERENCES races(race_id)

-- odds_win_history
race_id VARCHAR(12) NOT NULL REFERENCES races(race_id)

-- payouts
race_id VARCHAR(12) NOT NULL REFERENCES races(race_id)

-- training_records
horse_cd VARCHAR(10) NOT NULL REFERENCES horses(horse_cd)

-- dm_mining_predictions
race_id VARCHAR(12) NOT NULL REFERENCES races(race_id)

-- tm_mining_predictions
race_id VARCHAR(12) NOT NULL REFERENCES races(race_id)
```

### 設定しない外部キー制約

| テーブル               | フィールド             | 参照先            | 理由                                                             |
| ---------------------- | ---------------------- | ----------------- | ---------------------------------------------------------------- |
| `horses`               | `sire_cd`, `dam_cd` 等 | `horses.horse_cd` | 自己参照による初期ロード時の循環参照回避のため                   |
| `race_events`          | `race_id`              | `races.race_id`   | イベントログの疎結合設計（後述）                                 |
| `race_entry_snapshots` | `race_id`              | `races.race_id`   | スナップショット履歴の疎結合設計（後述）                         |
| `breeding_horses`      | `horse_cd`             | `horses.horse_cd` | コード体系が異なる場合があるため（繁殖登録番号 vs 血統登録番号） |

**`race_events` / `race_entry_snapshots` に FK を設定しない理由**:

1. **書き込み保証**: レース変更イベント（出走取消、騎手変更等）やスナップショットは、対象レースの状態に関わらず確実に記録する必要がある。FK 制約があるとレースが存在しない一時的なタイミングで INSERT が失敗する
2. **削除時の独立性**: レースデータの再投入（DELETE → INSERT）時にイベントログまで連鎖削除（CASCADE）されるのは不適切である。ON DELETE SET NULL は `race_id NOT NULL` と矛盾し、ON DELETE RESTRICT はレースの再投入を妨げる
3. **ログの性質**: これらはレースの「付属データ」ではなく「発生した事実の記録」であり、参照先の存在に依存しない設計が適切である
4. **整合性の担保**: アプリケーション層で `race_id` の存在チェックを行い、データ品質モニタリング（`race_events.race_id NOT IN (SELECT race_id FROM races)` の定期検知）で補完する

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
        VALUES (NEW.jockey_cd, COALESCE(NEW.jockey_name, '未登録騎手'), TRUE, NOW(), NOW())
        ON CONFLICT (jockey_cd) DO NOTHING;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION ensure_trainer_exists() RETURNS TRIGGER AS $$
BEGIN
    IF NEW.trainer_cd IS NOT NULL THEN
        INSERT INTO trainers (trainer_cd, trainer_name, is_stub, created_at, updated_at)
        VALUES (NEW.trainer_cd, COALESCE(NEW.trainer_name, '未登録調教師'), TRUE, NOW(), NOW())
        ON CONFLICT (trainer_cd) DO NOTHING;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION ensure_owner_exists() RETURNS TRIGGER AS $$
BEGIN
    IF NEW.owner_cd IS NOT NULL THEN
        INSERT INTO owners (owner_cd, owner_name, is_stub, created_at, updated_at)
        VALUES (NEW.owner_cd, COALESCE(NEW.owner_name, '未登録馬主'), TRUE, NOW(), NOW())
        ON CONFLICT (owner_cd) DO NOTHING;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION ensure_horse_exists() RETURNS TRIGGER AS $$
BEGIN
    IF NEW.horse_cd IS NOT NULL THEN
        INSERT INTO horses (horse_cd, horse_name, is_stub, created_at, updated_at)
        VALUES (NEW.horse_cd, COALESCE(NEW.horse_name, '未登録馬'), TRUE, NOW(), NOW())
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

-- jockeys テーブル: 所属調教師のゴーストレコード作成
CREATE TRIGGER trg_ensure_trainer_exists_on_jockeys
BEFORE INSERT OR UPDATE ON jockeys
FOR EACH ROW EXECUTE FUNCTION ensure_trainer_exists();
```

### ETL順序

1. **Level 0（マスタ）**: `courses`, `code_masters`, `jockeys`, `trainers`, `owners`, `breeders`
2. **Level 1（基本）**: `horses`, `breeding_horses`
3. **Level 2（トランザクション）**: `races`, `race_entries`
4. **Level 3（従属）**: `odds`, `odds_win_history`, `payouts`, `training_records`, `race_entries_extra`, `dm_mining_predictions`, `tm_mining_predictions`
5. **Level 4（イベント・スナップショット）**: `race_events`, `race_entry_snapshots`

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

| 状態         | exception_cd | post_final_position | post_time | 定義の理由                     |
| ------------ | ------------ | ------------------- | --------- | ------------------------------ |
| **正常完走** | 0            | 1〜18               | 数値      | 正常な計測値が存在する         |
| **降着**     | 0            | 変更後順位          | 数値      | 完走しており、タイムは有効     |
| **出走取消** | 1            | NULL                | NULL      | 走っていないため値は存在しない |
| **発走除外** | 2            | NULL                | NULL      | 同上                           |
| **競走除外** | 3            | NULL                | NULL      | レース直前に除外された         |
| **競走中止** | 4            | NULL                | NULL      | ゴールしていない               |
| **失格**     | 5            | NULL                | NULL      | 記録が剥奪された               |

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
```

**備考**: 残留ゴースト検知は Python アプリケーション側（`src/jvstable/orchestration/check_stubs.py`）で実装している。DB側にストアドプロシージャとしては定義していない。

### データ品質メトリクス

| メトリクス名         | 定義                           | 目標値  | 閾値（警告） |
| -------------------- | ------------------------------ | ------- | ------------ |
| データ完全性率       | 必須フィールドがNULLでない割合 | ≥ 99.5% | < 99.0%      |
| ゴーストレコード率   | is_stub=TRUEの割合             | ≤ 0.5%  | > 1.0%       |
| 残留ゴースト率       | 7日以上経過したゴーストの割合  | ≤ 5.0%  | > 10.0%      |
| データ整合性率       | FK制約違反がない割合           | = 100%  | < 99.9%      |
| 冗長フィールド同期率 | race_date同期率                | = 100%  | < 99.9%      |

---

## 7. チェック制約・ユニーク制約

**実装場所**: `schemas/init.sql`

本セクションで記載する制約は、`schemas/init.sql` の `CREATE TABLE` 文内で `CONSTRAINT` として定義されている。以下に示す `ALTER TABLE` 形式は参考用であり、実際の実装は `init.sql` を参照すること。

### チェック制約一覧

全テーブルのチェック制約を以下にまとめる。

#### racesテーブル

**実装箇所**: `schemas/init.sql`

```sql
-- レースステータス（SCHEDULED/COMPLETED/CANCELLED）
ALTER TABLE races ADD CONSTRAINT chk_race_status
CHECK (status IN ('SCHEDULED', 'COMPLETED', 'CANCELLED'));

-- レース番号（1-14R）
ALTER TABLE races ADD CONSTRAINT chk_race_number
CHECK (race_number >= 1 AND race_number <= 14);

-- グレードコード（JV-Data コード表 2003）
ALTER TABLE races ADD CONSTRAINT chk_grade_cd
CHECK (grade_cd IS NULL OR grade_cd IN ('A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'L', ' '));

-- グレードコード変更前（同上）
ALTER TABLE races ADD CONSTRAINT chk_grade_cd_before
CHECK (grade_cd_before IS NULL OR grade_cd_before IN ('A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'L', ' '));
```

#### race_entriesテーブル

**実装箇所**: `schemas/init.sql`

```sql
-- 着順（1-18着）
ALTER TABLE race_entries ADD CONSTRAINT chk_post_final_position
CHECK (post_final_position IS NULL OR (post_final_position >= 1 AND post_final_position <= 18));

-- 馬番（1-18番、NULL=仮登録）
ALTER TABLE race_entries ADD CONSTRAINT chk_horse_number
CHECK (horse_number IS NULL OR (horse_number >= 1 AND horse_number <= 18));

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

-- 距離（400-6000m。芝〜障害を許容。例: 中山障害4250m）
ALTER TABLE race_entries ADD CONSTRAINT chk_distance
CHECK (distance IS NULL OR (distance >= 400 AND distance <= 6000));
```

#### horsesテーブル

**実装箇所**: `schemas/init.sql`

```sql
-- ステータス
ALTER TABLE horses ADD CONSTRAINT chk_horses_status
CHECK (status IS NULL OR status IN ('active', 'retired', 'deceased', 'deleted'));
```

#### course_recordsテーブル

**実装箇所**: `schemas/init.sql`

```sql
-- レコード区分（1: 基準タイム, 2: コースレコード）
ALTER TABLE course_records ADD CONSTRAINT chk_course_records_record_category
CHECK (record_category IN ('1', '2'));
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

-- 出走馬追加情報の一意性（パーティションキー race_date を含む）
ALTER TABLE race_entries_extra ADD CONSTRAINT uk_race_entries_extra_unique
UNIQUE (race_id, horse_number, race_date);

-- 出走馬スナップショットの一意性
ALTER TABLE race_entry_snapshots ADD CONSTRAINT uk_race_entry_snapshots
UNIQUE (race_id, horse_number, snapshot_timing, snapshot_time);

-- オッズの一意性（パーティションキー含む）
ALTER TABLE odds ADD UNIQUE (race_id, odds_type, horse_numbers, race_date);

-- 単勝オッズ履歴の一意性（パーティションキー含む）
ALTER TABLE odds_win_history ADD UNIQUE (race_id, horse_number, announcement_timestamp, race_date);

-- 払戻金の一意性（パーティションキー含む）
ALTER TABLE payouts ADD UNIQUE (race_id, payout_type, horse_numbers, race_date);

-- 調教記録の一意性（パーティションキー含む）
ALTER TABLE training_records ADD UNIQUE (horse_cd, training_date, training_time, course_type, training_course_cd);
```

**暫定登録（仮登録）用の条件付きユニークインデックス**:

```sql
-- horse_number IS NULL の場合は horse_cd + race_id で一意性を担保する
-- horse_cd='0000000000'（スタブ）は除外
CREATE UNIQUE INDEX idx_race_entries_tentative ON race_entries (race_id, horse_cd, race_date)
    WHERE horse_number IS NULL AND horse_cd <> '0000000000';
```

---

## 8. トリガー関数一覧

**実装場所**: `schemas/init.sql`（5. トリガーセクション）

本データベースで使用されるトリガー関数とトリガーの一覧を以下に示す。

### 8.1 トリガー一覧表

| トリガー名                                | テーブル       | タイミング                         | 目的                                         | 関数名                         |
| ----------------------------------------- | -------------- | ---------------------------------- | -------------------------------------------- | ------------------------------ |
| `trg_update_descendant_pedigree`          | `horses`       | AFTER UPDATE（`horse_name`変更時） | 血統名称の更新伝播                           | `update_descendant_pedigree()` |
| `trg_ensure_horse_master_refs`            | `horses`       | BEFORE INSERT OR UPDATE            | ゴーストレコード作成（調教師・生産者・馬主） | `ensure_horse_master_refs()`   |
| `trg_ensure_jockey_exists_before_insert`  | `race_entries` | BEFORE INSERT OR UPDATE            | ゴーストレコード作成（騎手）                 | `ensure_jockey_exists()`       |
| `trg_ensure_trainer_exists_before_insert` | `race_entries` | BEFORE INSERT OR UPDATE            | ゴーストレコード作成（調教師）               | `ensure_trainer_exists()`      |
| `trg_ensure_owner_exists_before_insert`   | `race_entries` | BEFORE INSERT OR UPDATE            | ゴーストレコード作成（馬主）                 | `ensure_owner_exists()`        |
| `trg_ensure_horse_exists_before_insert`   | `race_entries` | BEFORE INSERT OR UPDATE            | ゴーストレコード作成（馬）                   | `ensure_horse_exists()`        |
| `trg_ensure_trainer_exists_on_jockeys`    | `jockeys`      | BEFORE INSERT OR UPDATE            | ゴーストレコード作成（所属調教師）           | `ensure_trainer_exists()`      |

### 8.2 ユーティリティ関数（トリガー未使用）

| 関数名                       | 目的                         | 備考                                                         |
| ---------------------------- | ---------------------------- | ------------------------------------------------------------ |
| `update_updated_at_column()` | `updated_at`カラムの自動更新 | 汎用関数として定義済み。必要に応じてトリガーに接続可能である |

### 8.3 トリガー詳細

#### 8.3.1 `trg_update_descendant_pedigree`（血統名称更新伝播）

**実装箇所**: `schemas/init.sql`

**目的**: `horses`テーブルの`horse_name`が更新された際に、その馬を祖先として持つ子孫馬の血統名称カラムを自動的に更新する。

**定義場所**: [tables-master.md](tables-master.md)（血統名称の更新伝播セクション）

**動作**: 親馬の`horse_name`が変更された場合、1代目（`sire_name`, `dam_name`）、2代目（`sire_sire_name`等）、3代目（`sire_sire_sire_name`等）の全14カラムを対象に更新する。トリガーの`WHEN`句で`OLD.horse_name IS DISTINCT FROM NEW.horse_name`を条件としており、名称変更時のみ発火する。

#### 8.3.2 ゴーストレコード作成トリガー

**実装箇所**: `schemas/init.sql`

**目的**: `race_entries`への挿入・更新時に、参照先のマスタレコード（`jockeys`, `trainers`, `owners`, `horses`）が存在しない場合、自動的にゴーストレコードを作成する。

**定義場所**: [relationships.md](relationships.md#3-ゴーストレコードパターン)

**動作**:

- `jockey_cd`が指定されているが`jockeys`テーブルに存在しない場合、`is_stub = TRUE`のゴーストレコードを作成
- `trainer_cd`, `owner_cd`, `horse_cd`についても同様
- ゴーストの名称には`COALESCE(NEW.jockey_name, '未登録騎手')`を使用し、`race_entries`側の名称が利用可能な場合はそれを採用する

**注意**: ゴーストレコードは後で正式なデータに置き換えられる前提で作成される。

---

## 9. ストアドプロシージャ一覧

**実装場所**: `schemas/init.sql`

### 9.1 一覧表

| プロシージャ名                               | 目的                             | 呼び出し方                                |
| -------------------------------------------- | -------------------------------- | ----------------------------------------- |
| `refresh_training_record_race_ids()`         | 調教記録と対応するレースの紐付け | `CALL refresh_training_record_race_ids()` |
| `refresh_pedigree_closure(p_max_generation)` | 血統閉包テーブルの再構築         | `CALL refresh_pedigree_closure(4)`        |

### 9.2 詳細

#### 9.2.1 `refresh_training_record_race_ids()`

**目的**: `training_records.race_id`が`NULL`のレコードに対して、調教日以降のその馬の最初の出走レースを対応付ける。

**動作**:

- バッチサイズ100,000件で繰り返し更新する
- `DISTINCT ON`で`training_records`の各行に対して最も近い次走を特定する
- `work_mem`を一時的に256MBに増加してソート・ハッシュ結合を高速化する
- バッチごとにCOMMITしてロック解放・WAL肥大化を防止する

#### 9.2.2 `refresh_pedigree_closure(p_max_generation)`

**目的**: `pedigree_closure`テーブルを完全に再構築する。

**引数**: `p_max_generation`（3, 4, 5のいずれか。デフォルト: 4）

**動作**:

- 既存のインデックスを削除後、`TRUNCATE`でテーブルをクリアする
- 1〜3代: `horses`テーブルの非正規化カラム（`sire_cd`, `dam_cd`等）から直接INSERTする
- 4〜5代: `breeding_horses`テーブルの`sire_breeding_reg_no`, `dam_breeding_reg_no`を辿って拡張する
- 完了後にインデックスを再作成し、`ANALYZE`を実行する
