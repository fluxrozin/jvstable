# リレーションシップとデータ整合性

本章では、テーブル間のリレーションシップ、データ変更管理方針、およびゴーストレコード（スタブ）パターンによるデータ整合性の確保について記述する。

---

## 1. リレーションシップ

### 1.1 ER図 (Entity Relationship Diagram)

```mermaid
erDiagram
    races ||--|{ race_entries : "contains"
    races ||--|{ odds : "has"
    races ||--|{ odds_tansyo_timeseries : "has"
    races ||--|{ payouts : "has"
    races ||--|{ ticket_counts : "has"
    races }|--|| courses : "held_at"

    horses ||--|{ race_entries : "enters"
    horses ||--|{ training_records : "has"
    horses ||--|| horses_detail : "has_detail"
    
    jockeys |o--|{ race_entries : "rides"
    trainers |o--|{ race_entries : "trains"
    owners |o--|{ race_entries : "owns"

    jockeys }o--|| trainers : "belongs_to"
    jockey_transfers }|--|| jockeys : "history_of"
    
    horses }o--|| breeders : "bred_by"

    %% Recursive relationships for Pedigree (Conceptual)
    horses |o--|| horses : "sire"
    horses |o--|| horses : "dam"

    races {
        varchar(12) race_id PK
        date date
        varchar(2) course_cd
        varchar(100) race_name
    }

    race_entries {
        bigint id PK
        varchar(12) race_id FK
        varchar(10) horse_cd FK
        varchar(5) jockey_cd FK
        varchar(5) trainer_cd FK
    }

    horses {
        varchar(10) horse_cd PK
        varchar(100) horse_name
        varchar(10) sire_cd FK
        varchar(10) dam_cd FK
    }

    jockeys {
        varchar(5) jockey_cd PK
        varchar(34) jockey_name
    }

    trainers {
        varchar(5) trainer_cd PK
        varchar(34) trainer_name
    }
```

### 1.2 テキスト記述

```
races (1) ----< (N) race_entries
horses (1) ----< (N) race_entries
horses (1) ----< (1) horses_detail
jockeys (1) ----< (N) race_entries
trainers (1) ----< (N) race_entries
owners (1) ----< (N) race_entries
trainers (1) ----< (N) jockeys (所属騎手)
horses (1) ----< (N) training_records
races (1) ----< (N) odds
races (1) ----< (N) odds_tansyo_timeseries
races (1) ----< (N) payouts
races (1) ----< (N) ticket_counts
horses (1) ----< (1) mv_horse_statistics (マテリアライズドビュー)
jockeys (1) ----< (1) mv_jockey_statistics (マテリアライズドビュー)
trainers (1) ----< (1) mv_trainer_statistics (マテリアライズドビュー)

-- 出走馬追加情報（1対1、使用頻度の低いフィールドを分離）
race_entries (1) ----< (1) race_entries_extra (race_id, horse_numberで結合)

-- 血統関係（非正規化により直接参照、JOINなしで取得可能）
horses.sire_cd -----> horses.horse_cd (父馬)
horses.dam_cd -----> horses.horse_cd (母馬)
horses.sire_sire_cd -----> horses.horse_cd (父父)
horses.sire_dam_cd -----> horses.horse_cd (父母)
horses.dam_sire_cd -----> horses.horse_cd (母父/BMS)
horses.dam_dam_cd -----> horses.horse_cd (母母)
-- 3代血統（曾祖父母）も同様に horses テーブル内で自己参照（非正規化）
horses.sire_sire_sire_cd -----> horses.horse_cd (父父父)
... (他7系統) ...
```

### 血統リレーションシップの特徴

**非正規化による最適化**:

- 血統情報は`horses`テーブルに直接保持（`sire_cd`, `dam_cd`など）
- 馬名も冗長に保持（`sire_name`, `dam_name`など）
- これにより血統取得時のJOINが不要

---

## 2. 外部キー制約

### 2.1 必須の外部キー制約

以下の外部キー制約は、データの整合性を確保するために**必須**である。

```sql
-- race_entries → races（必須）
ALTER TABLE race_entries 
ADD CONSTRAINT fk_race_entries_race_id 
FOREIGN KEY (race_id) REFERENCES races(race_id);

-- race_entries → horses（必須）
ALTER TABLE race_entries 
ADD CONSTRAINT fk_race_entries_horse_cd 
FOREIGN KEY (horse_cd) REFERENCES horses(horse_cd);

-- race_entries → jockeys（必須: ゴーストレコード対応）
ALTER TABLE race_entries 
ADD CONSTRAINT fk_race_entries_jockey_cd 
FOREIGN KEY (jockey_cd) REFERENCES jockeys(jockey_cd);

-- race_entries → trainers（必須: ゴーストレコード対応）
ALTER TABLE race_entries 
ADD CONSTRAINT fk_race_entries_trainer_cd 
FOREIGN KEY (trainer_cd) REFERENCES trainers(trainer_cd);

-- race_entries → owners（必須: ゴーストレコード対応）
ALTER TABLE race_entries 
ADD CONSTRAINT fk_race_entries_owner_cd 
FOREIGN KEY (owner_cd) REFERENCES owners(owner_cd);

-- training_records → horses（必須）
ALTER TABLE training_records 
ADD CONSTRAINT fk_training_records_horse_cd 
FOREIGN KEY (horse_cd) REFERENCES horses(horse_cd);

-- odds → races（必須）
ALTER TABLE odds 
ADD CONSTRAINT fk_odds_race_id 
FOREIGN KEY (race_id) REFERENCES races(race_id);

-- odds_tansyo_timeseries → races（必須）
ALTER TABLE odds_tansyo_timeseries 
ADD CONSTRAINT fk_odds_tansyo_race_id 
FOREIGN KEY (race_id) REFERENCES races(race_id);

-- payouts → races（必須）
ALTER TABLE payouts 
ADD CONSTRAINT fk_payouts_race_id 
FOREIGN KEY (race_id) REFERENCES races(race_id);

-- ticket_counts → races（必須）
ALTER TABLE ticket_counts 
ADD CONSTRAINT fk_ticket_counts_race_id 
FOREIGN KEY (race_id) REFERENCES races(race_id);
```

### 2.2 設定しない外部キー制約と代替措置

以下のフィールドは参照関係があるが、**外部キー制約を設定しない、または遅延設定**とする。

| テーブル | フィールド | 参照先 | 理由と対策 |
|---------|-----------|--------|--------------|
| `horses` | `sire_cd` 等 | `horses.horse_cd` | **理由**: 自己参照による初期ロード時の循環参照回避のため。<br>**対策**: ロード完了後に `NOT VALID` オプション付きで制約を追加するか、アプリケーション側で親馬存在チェックを行う。 |
| `jockeys` | `trainer_cd` | `trainers.trainer_cd` | **理由**: 地方・海外騎手はJRA調教師を持たない場合があるため（NULL許容）。<br>**対策**: 制約なし。アプリケーション側でNULLハンドリングを行う。 |

### 2.3 パーティションテーブルの外部キー制約（重要）

`race_entries` 等のパーティションテーブルから `races` への外部キー制約については、以下の点に注意が必要である。

- **PostgreSQL 18**: パーティションテーブルに対する外部キー制約が完全にサポートされているため、通常通り定義可能。
- **パフォーマンス**: 親テーブル（`races`）の主キーインデックスが必須。
- **制約の継承**: 親テーブルに定義したFK制約は、すべての子パーティションに自動的に継承される。

```sql
-- パーティションテーブル race_entries への FK 追加例
-- 既存の子パーティションすべてに適用される
ALTER TABLE race_entries 
ADD CONSTRAINT fk_race_entries_race_id 
FOREIGN KEY (race_id) REFERENCES races(race_id);
```

---

## 3. ゴーストレコード（スタブ）パターン

`race_entries` の `jockey_cd` や `trainer_cd` については、データ不整合（Data Rot）を防ぐため、**外部キー制約を必須**とする。
ただし、データロード順序の依存関係を解消するため、**「ゴーストレコード（スタブ）パターン」**を採用する。

### 3.1 仕組み

- `race_entries` への挿入時、参照先の `jockeys` や `trainers` にレコードが存在しない場合、**自動的に「仮のレコード（ゴースト）」を作成**する。
- この際、`is_stub = TRUE` フラグを設定し、ゴーストであることを明示する。
- これにより、FK制約エラーを回避しつつ、データの整合性を維持する。
- ゴーストレコードは、後続のマスタデータロード処理によって正しい情報（氏名など）で上書き（UPDATE）され、`is_stub = FALSE` に更新されることが期待される。

### 3.2 対象テーブル

- `jockey_cd` (jockeysテーブル)
- `trainer_cd` (trainersテーブル)
- `owner_cd` (ownersテーブル)
- `breeder_cd` (breedersテーブル)
- `horse_cd` (horsesテーブル)

### 3.3 ETL順序とゴースト生成抑止

**原則: マスタデータの先行ロードを必須とする**

外部キー制約エラーを回避するための「ゴーストレコード自動生成」は、あくまで**緊急避難的な措置**であり、正規の運用フローではない。
ETLパイプラインは以下の依存関係を厳守して実装されなければならない。

1. **マスタデータ (Level 0)**: `courses`, `jockeys`, `trainers`, `owners`, `breeders`
2. **基本データ (Level 1)**: `horses` (血統情報は再帰的依存があるため、適切な順序または遅延制約が必要)
3. **トランザクションデータ (Level 2)**: `races`, `race_entries`
4. **従属データ (Level 3)**: `odds`, `payouts`, `training_records`

**ゴーストレコードのリスク対策**:

1. **生成抑止**: ETLジョブスケジューラで、マスタロード完了を待ってからトランザクションロードを開始する。
2. **監視 (Monitoring)**: `is_stub = TRUE` のレコードが作成された場合、即座にWarningログを出力する。
3. **滞留検知 (Stale Stub Detection)**: 作成から3日以上経過しても `is_stub = TRUE` のままのレコードを検知するアラートを実装する（正規データで上書きされていない異常状態）。

### 3.4 トリガー関数定義（緊急避難用）

```sql
-- 騎手マスタ自動生成関数
CREATE OR REPLACE FUNCTION ensure_jockey_exists() RETURNS TRIGGER AS $$
BEGIN
    -- 参照先が存在しない場合のみ挿入
    IF NEW.jockey_cd IS NOT NULL THEN
        INSERT INTO jockeys (jockey_cd, jockey_name, is_stub, created_at, updated_at)
        VALUES (NEW.jockey_cd, '未登録騎手', TRUE, NOW(), NOW())
        ON CONFLICT (jockey_cd) DO NOTHING; -- 同時実行時の競合回避
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- 馬マスタ自動生成関数
CREATE OR REPLACE FUNCTION ensure_horse_exists() RETURNS TRIGGER AS $$
BEGIN
    IF NEW.horse_cd IS NOT NULL THEN
        -- is_stub = TRUE で作成
        INSERT INTO horses (horse_cd, horse_name, is_stub, created_at, updated_at)
        VALUES (NEW.horse_cd, '未登録馬', TRUE, NOW(), NOW())
        ON CONFLICT (horse_cd) DO NOTHING;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- 調教師マスタ自動生成関数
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

-- 馬主マスタ自動生成関数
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
```

### 3.5 トリガー設定

```sql
-- race_entries 挿入前に騎手マスタを確認
CREATE TRIGGER trg_ensure_jockey_exists_before_insert
BEFORE INSERT OR UPDATE ON race_entries
FOR EACH ROW
EXECUTE FUNCTION ensure_jockey_exists();

-- race_entries 挿入前に調教師マスタを確認
CREATE TRIGGER trg_ensure_trainer_exists_before_insert
BEFORE INSERT OR UPDATE ON race_entries
FOR EACH ROW
EXECUTE FUNCTION ensure_trainer_exists();

-- race_entries 挿入前に馬主マスタを確認
CREATE TRIGGER trg_ensure_owner_exists_before_insert
BEFORE INSERT OR UPDATE ON race_entries
FOR EACH ROW
EXECUTE FUNCTION ensure_owner_exists();

-- race_entries 挿入前に馬マスタを確認
CREATE TRIGGER trg_ensure_horse_exists_before_insert
BEFORE INSERT OR UPDATE ON race_entries
FOR EACH ROW
EXECUTE FUNCTION ensure_horse_exists();
```

これにより、ETLプロセスは順序を気にせずデータをロードでき、かつDBレベルでの参照整合性が常に保たれる。

### 3.6 Ghost Record事後解決プロセス

**課題**:
`ensure_jockey_exists` 等のトリガーによって作成された「未登録」レコード（Ghost Record）は、あくまで一時的なプレースホルダーであり、正しい情報で上書きされる必要がある。しかし、ETLプロセスが失敗したり、マスタデータの提供が遅れた場合、これらのレコードが残留するリスクがある。

**解決策**:
以下のプロセスを定義し、データの整合性を維持する。

1. **Ghost Record検知レポート（Daily）**:
    - 毎日、以下の条件に合致するレコードを抽出・通知する。

        ```sql
        -- 未登録騎手の検知
        SELECT jockey_cd, created_at FROM jockeys WHERE is_stub = TRUE;
        -- 未登録調教師の検知
        SELECT trainer_cd, created_at FROM trainers WHERE is_stub = TRUE;
        -- 未登録馬主の検知
        SELECT owner_cd, created_at FROM owners WHERE is_stub = TRUE;
        -- 未登録馬の検知
        SELECT horse_cd, created_at FROM horses WHERE is_stub = TRUE;
        ```

2. **マスタ再取得バッチ（Weekly/On-Demand）**:
    - Ghost Recordとして検知されたコード（ID）に対し、JRA-VAN APIから最新のマスタデータを再取得する専用バッチを実行する。
    - 取得できた場合、正規のデータでUPDATEを行う（INSERTではない）。

3. **アラート設定**:
    - 作成から7日以上経過したGhost Recordが存在する場合、管理者へCriticalアラートを送信する（データ不整合の可能性が高いため）。

---

## 4. データ変更管理の方針

### 4.1 データの分類

#### 1. 変化しないデータ（レース登録時点で確定）

以下のデータはレース登録時点で確定し、基本的に変更されない。

**racesテーブル**:

- **レース識別情報**: `date`, `year`, `month_day`, `course_cd`, `kai`, `nichi`, `race_number`
- **レース名**: `race_name`, `race_name_sub`, `race_name_bracket`, `race_name_short_*`, `race_type`, `grade_edition`
- **レース条件（基本）**: `grade_cd`, `race_class_cd`, `condition_name`
- **登録頭数**: `entry_count`

**race_entriesテーブル**:

- **出走情報（基本）**: `race_id`, `horse_cd`, `horse_number`, `bracket_number`, `uma_race_sign_cd`
- **装具**: `blinker`
- **負担重量**: `impost_weight`

**扱い方**:

- `ON CONFLICT`で更新しない（または、変更があった場合のみ更新）
- これらのデータは、レース登録時点で確定しているため、後から変更されることは稀

#### 2. 変化する可能性があるデータ（出走前まで更新）

##### 2-1. レース条件の変更（racesテーブル）

**天候・馬場状態（JV_WE_WEATHER）**

- `weather_cd`: 天候コード（最新値）
- `track_condition_cd`: 馬場コード（最新値）
- `track_moisture`: 馬場状態（最新値）
- `weather_cd_before`: 変更前天候コード（変更があった場合のみ）
- `track_condition_cd_before`: 変更前馬場コード（変更があった場合のみ）
- `track_moisture_before`: 変更前馬場状態（変更があった場合のみ）

**コース変更（JV_CC_INFO）**

- `distance`: 距離（最新値）
- `track_cd`: トラックコード（最新値）
- `course_type_cd`: コース区分コード（最新値）
- `distance_before`: 変更前距離（変更があった場合のみ）
- `track_cd_before`: 変更前トラックコード（変更があった場合のみ）
- `course_type_cd_before`: 変更前コース区分コード（変更があった場合のみ）

**発走時刻変更（JV_TC_INFO）**

- `start_time`: 発走時刻（最新値）
- `start_time_before`: 変更前発走時刻（変更があった場合のみ）

**扱い方**:

- **最新値のみ保持**: 通常のフィールドに最新値を保存
- **変更前の値**: `_before`フィールドに変更前の値を保存（JV-Dataの仕様に合わせる）
- **複数回変更**: JV-Dataでは変更前後の値のみ提供されるため、最新の変更前後の値のみ保持
- **更新ロジック**: JV-Dataから変更前後の値が提供される場合は、そのまま保存

##### 2-2. 出走馬情報の変更（race_entriesテーブル）

**騎手変更（JV_JC_INFO）**

- `jockey_cd`: 騎手コード（最新値）
- `jockey_name`: 騎手名（最新値）
- `jockey_short_name`: 騎手名略称（最新値）
- `jockey_cd_before`: 変更前騎手コード（変更があった場合のみ）
- `jockey_name_before`: 変更前騎手名（変更があった場合のみ）
- `jockey_short_name_before`: 変更前騎手名略称（変更があった場合のみ）
- `apprentice_cd_before`: 変更前騎手見習コード（変更があった場合のみ）

**馬体重（JV_WH_BATAIJYU）**

- `body_weight`: 馬体重（出走前まで更新、JV_WH_BATAIJYUから取得）
- `weight_diff_sign`: 増減符号（出走前まで更新、JV_WH_BATAIJYUから取得）
- `weight_diff`: 増減差（出走前まで更新、JV_WH_BATAIJYUから取得）

**出走取消・競走除外（JV_AV_INFO）**

- `exception_cd`: 異常区分コード（出走取消・競走除外の場合に設定、JV_AV_INFOから取得）

**扱い方**:

- **最新値のみ保持**: 通常のフィールドに最新値を保存
- **変更前の値**: `_before`フィールドに変更前の値を保存
- **出走取消**: `exception_cd`フィールドで取消・除外を記録
- **馬体重**: 出走前まで複数回更新される可能性があるため、最新値のみ保持

##### 2-3. 時系列で更新される事前情報

**オッズ情報（oddsテーブル）**

- 発表時刻ごとに更新される（レース前）
- `updated_at`で更新時刻を記録
- **情報区分**: **事前情報**

**単勝オッズの時系列データ（odds_tansyo_timeseriesテーブル）**

- 発表時刻ごとに新しいレコードとして保存（レース前）
- `happyo_timestamp`で時系列クエリを実行
- **情報区分**: **事前情報**

**調教記録（training_recordsテーブル）**

- レース前の調教情報
- 時系列データとして保存
- **情報区分**: **事前情報**

#### 3. レース後確定データ

以下のデータはレース後（レース結果確定後）に設定される。

**racesテーブル**（`post_`プレフィックス）:

- `post_finisher_count`: 入線頭数（レース後確定、事後情報）
- `post_lap_time`: ラップタイム（レース後確定、事後情報）
- `post_first_*f_time`, `post_last_*f_time`: ハロンタイム（レース後確定、事後情報）
- `post_corner_info`: コーナー通過順位（レース後確定、事後情報）

**注意**: `starter_count`（出走頭数）は出走確定時に設定される**事前情報**であり、`post_`プレフィックスは付かない。

**race_entriesテーブル**（`post_`プレフィックス）:

- `post_finish_order`: 入線順位（レース後確定、事後情報）
- `post_final_position`: 確定着順（レース後確定、事後情報）
- `post_time`: 走破タイム（レース後確定、事後情報）
- `post_margin_cd`: 着差コード（レース後確定、事後情報）
- `post_position_*c`: コーナー通過順位（レース後確定、事後情報）
- `post_prize_money`: 獲得本賞金（レース後確定、事後情報）
- `post_added_money`: 獲得付加賞金（レース後確定、事後情報）

---

## 5. レース出走状態の遷移とデータ定義

出走取消・競走除外などが発生した場合のデータ状態（特に `post_` 系カラムの NULL 扱い）を定義する。

### 5.1 状態遷移図 (State Diagram)

```mermaid
stateDiagram-v2
    [*] --> Entry: 出走登録

    state "レース確定前" as PreRace {
        Entry --> Scratched: 取消・除外 (異常コード 1, 2, 3)
        Entry --> RaceStart: 発走
    }

    state "レース結果" as Result {
        RaceStart --> Finished: 完走 (異常コード 0)
        RaceStart --> DNF: 競走中止 (異常コード 4)
        RaceStart --> DQ: 失格 (異常コード 5)
        Finished --> Demoted: 降着 (異常コード 0, 着順変更)
    }

    Scratched --> [*]
    DNF --> [*]
    DQ --> [*]
    Finished --> [*]
    Demoted --> [*]
```

### 5.2 状態ごとのカラム値定義

`race_entries` テーブルの各カラム値は、状態（`exception_cd`）によって以下のように定義される。
※ `exception_cd` は JV-Data 仕様に準拠する（0:正常, 1:出走取消, 2:発走除外, 3:競走除外, 4:競走中止, 5:失格）。

| 状態 (Status) | exception_cd | post_final_position (着順) | post_time (走破タイム) | post_last_3f_time (上がり3F) | 定義の理由 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **正常完走** | 0 | 1〜18 | 数値 | 数値 | 正常な計測値が存在するため。 |
| **降着 (完走)** | 0 | 変更後順位 | 数値 | 数値 | 完走しており、タイムは有効であるため。 |
| **出走取消** | 1 | NULL | NULL | NULL | 走っていないため、値は存在し得ない。 |
| **発走除外** | 2 | NULL | NULL | NULL | 同上。 |
| **競走除外** | 3 | NULL | NULL | NULL | レース直前に除外されたため、タイムは存在しない。 |
| **競走中止** | 4 | NULL | NULL | NULL | ゴールしていないため、タイムが存在しない。 |
| **失格** | 5 | NULL | NULL | NULL | 記録が剥奪されたため、分析値としては無効。 |

**注意**:

- **集計クエリ**では、必ず `post_final_position IS NOT NULL` または `exception_cd = '0'` を条件に含めること。
- NULLハンドリングを誤ると、平均タイム計算などで意図しない結果を招く恐れがある。

---

## 6. データ品質モニタリング

システムの健全性を維持するため、定期的に実行すべき監査クエリ。

### 6.1 残留ゴースト検知 (Stale Stub Detection)

FK制約回避のために作成されたゴーストレコードが、正規データで上書きされずに一定期間以上残留しているケースを検知する。
通常、データは週末の開催後、月曜日には更新されるため、作成から3日（72時間）以上経過したゴーストレコードは異常とみなす。

```sql
-- 残留ゴースト検知クエリ
-- 3日以上経過したスタブレコードを全マスタから抽出
WITH stale_stubs AS (
    SELECT 'jockeys' AS table_name, jockey_cd AS code, created_at
    FROM jockeys WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '3 days'
    UNION ALL
    SELECT 'trainers', trainer_cd, created_at
    FROM trainers WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '3 days'
    UNION ALL
    SELECT 'owners', owner_cd, created_at
    FROM owners WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '3 days'
    UNION ALL
    SELECT 'breeders', breeder_cd, created_at
    FROM breeders WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '3 days'
    UNION ALL
    SELECT 'horses', horse_cd, created_at
    FROM horses WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '3 days'
)
SELECT
    table_name,
    code AS record_id,
    created_at,
    NOW() - created_at AS duration
FROM stale_stubs
ORDER BY created_at ASC;
```

### 6.2 データ品質メトリクス

データ品質を定量的に評価するためのメトリクスを定義する。これらのメトリクスは、定期的に監視し、閾値を超えた場合にアラートを発報する。

#### 6.2.1 メトリクス定義

| メトリクス名 | 定義 | 計算式 | 目標値 | 閾値（警告） | 閾値（エラー） |
|------------|------|--------|--------|------------|--------------|
| **データ完全性率** | 必須フィールドがNULLでない割合 | `(NULLでない必須フィールド数) / (全必須フィールド数) × 100` | ≥ 99.5% | < 99.0% | < 98.0% |
| **エラー率** | エラーログに記録されたエラー件数の割合 | `(エラー件数) / (全処理件数) × 100` | ≤ 0.1% | > 0.5% | > 1.0% |
| **ゴーストレコード率** | ゴーストレコード（is_stub=TRUE）の割合 | `(ゴーストレコード数) / (全レコード数) × 100` | ≤ 0.5% | > 1.0% | > 2.0% |
| **残留ゴースト率** | 3日以上経過したゴーストレコードの割合 | `(3日以上経過したゴースト数) / (全ゴースト数) × 100` | ≤ 5.0% | > 10.0% | > 20.0% |
| **データ整合性率** | 外部キー制約違反がない割合 | `(整合性が取れているレコード数) / (全レコード数) × 100` | = 100% | < 99.9% | < 99.5% |
| **冗長フィールド同期率** | 冗長フィールドが正しく同期されている割合 | `(同期済みレコード数) / (全レコード数) × 100` | = 100% | < 99.9% | < 99.5% |
| **パーティション分散率** | パーティション間のデータ分散の均一性 | `1 - (最大パーティションサイズ - 最小パーティションサイズ) / 平均パーティションサイズ` | ≥ 0.8 | < 0.7 | < 0.5 |

#### 6.2.2 データ完全性率の計算

```sql
-- racesテーブルのデータ完全性率
WITH required_fields AS (
    SELECT 
        COUNT(*) AS total_records,
        COUNT(race_id) AS race_id_count,
        COUNT(date) AS date_count,
        COUNT(course_cd) AS course_cd_count,
        COUNT(race_number) AS race_number_count
    FROM races
)
SELECT 
    total_records,
    (race_id_count + date_count + course_cd_count + race_number_count) AS filled_fields,
    (race_id_count + date_count + course_cd_count + race_number_count)::NUMERIC / (total_records * 4) * 100 AS completeness_rate
FROM required_fields;

-- race_entriesテーブルのデータ完全性率
WITH required_fields AS (
    SELECT 
        COUNT(*) AS total_records,
        COUNT(race_id) AS race_id_count,
        COUNT(horse_cd) AS horse_cd_count,
        COUNT(race_date) AS race_date_count,
        COUNT(horse_number) AS horse_number_count
    FROM race_entries
)
SELECT 
    total_records,
    (race_id_count + horse_cd_count + race_date_count + horse_number_count) AS filled_fields,
    (race_id_count + horse_cd_count + race_date_count + horse_number_count)::NUMERIC / (total_records * 4) * 100 AS completeness_rate
FROM required_fields;
```

#### 6.2.3 エラー率の計算

```sql
-- エラーログテーブルからエラー率を計算（error_logsテーブルが存在する場合）
WITH error_stats AS (
    SELECT 
        DATE(created_at) AS error_date,
        COUNT(*) AS error_count,
        COUNT(DISTINCT race_id) AS affected_races
    FROM error_logs
    WHERE log_level IN ('ERROR', 'CRITICAL')
      AND created_at >= CURRENT_DATE - INTERVAL '7 days'
    GROUP BY DATE(created_at)
),
total_stats AS (
    SELECT 
        DATE(created_at) AS process_date,
        COUNT(*) AS total_processed
    FROM etl_logs  -- ETL処理ログテーブル（存在する場合）
    WHERE created_at >= CURRENT_DATE - INTERVAL '7 days'
    GROUP BY DATE(created_at)
)
SELECT 
    COALESCE(e.error_date, t.process_date) AS date,
    COALESCE(e.error_count, 0) AS error_count,
    COALESCE(t.total_processed, 0) AS total_processed,
    CASE 
        WHEN COALESCE(t.total_processed, 0) > 0 
        THEN COALESCE(e.error_count, 0)::NUMERIC / t.total_processed * 100
        ELSE 0
    END AS error_rate
FROM error_stats e
FULL OUTER JOIN total_stats t ON e.error_date = t.process_date
ORDER BY date DESC;
```

#### 6.2.4 ゴーストレコード率の計算

```sql
-- 各マスターテーブルのゴーストレコード率
WITH ghost_stats AS (
    SELECT 
        'jockeys' AS table_name,
        COUNT(*) FILTER (WHERE is_stub = TRUE) AS ghost_count,
        COUNT(*) AS total_count
    FROM jockeys
    UNION ALL
    SELECT 
        'trainers',
        COUNT(*) FILTER (WHERE is_stub = TRUE),
        COUNT(*)
    FROM trainers
    UNION ALL
    SELECT 
        'owners',
        COUNT(*) FILTER (WHERE is_stub = TRUE),
        COUNT(*)
    FROM owners
    UNION ALL
    SELECT 
        'breeders',
        COUNT(*) FILTER (WHERE is_stub = TRUE),
        COUNT(*)
    FROM breeders
    UNION ALL
    SELECT 
        'horses',
        COUNT(*) FILTER (WHERE is_stub = TRUE),
        COUNT(*)
    FROM horses
)
SELECT 
    table_name,
    ghost_count,
    total_count,
    CASE 
        WHEN total_count > 0 
        THEN ghost_count::NUMERIC / total_count * 100
        ELSE 0
    END AS ghost_rate,
    CASE 
        WHEN total_count > 0 AND ghost_count::NUMERIC / total_count * 100 > 2.0 THEN 'ERROR'
        WHEN total_count > 0 AND ghost_count::NUMERIC / total_count * 100 > 1.0 THEN 'WARNING'
        ELSE 'OK'
    END AS status
FROM ghost_stats
ORDER BY ghost_rate DESC;
```

#### 6.2.5 残留ゴースト率の計算

```sql
-- 3日以上経過したゴーストレコードの割合
WITH stale_ghost_stats AS (
    SELECT 
        'jockeys' AS table_name,
        COUNT(*) FILTER (WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '3 days') AS stale_ghost_count,
        COUNT(*) FILTER (WHERE is_stub = TRUE) AS total_ghost_count
    FROM jockeys
    UNION ALL
    SELECT 
        'trainers',
        COUNT(*) FILTER (WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '3 days'),
        COUNT(*) FILTER (WHERE is_stub = TRUE)
    FROM trainers
    UNION ALL
    SELECT 
        'owners',
        COUNT(*) FILTER (WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '3 days'),
        COUNT(*) FILTER (WHERE is_stub = TRUE)
    FROM owners
    UNION ALL
    SELECT 
        'breeders',
        COUNT(*) FILTER (WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '3 days'),
        COUNT(*) FILTER (WHERE is_stub = TRUE)
    FROM breeders
    UNION ALL
    SELECT 
        'horses',
        COUNT(*) FILTER (WHERE is_stub = TRUE AND created_at < NOW() - INTERVAL '3 days'),
        COUNT(*) FILTER (WHERE is_stub = TRUE)
    FROM horses
)
SELECT 
    table_name,
    stale_ghost_count,
    total_ghost_count,
    CASE 
        WHEN total_ghost_count > 0 
        THEN stale_ghost_count::NUMERIC / total_ghost_count * 100
        ELSE 0
    END AS stale_ghost_rate,
    CASE 
        WHEN total_ghost_count > 0 AND stale_ghost_count::NUMERIC / total_ghost_count * 100 > 20.0 THEN 'ERROR'
        WHEN total_ghost_count > 0 AND stale_ghost_count::NUMERIC / total_ghost_count * 100 > 10.0 THEN 'WARNING'
        ELSE 'OK'
    END AS status
FROM stale_ghost_stats
WHERE total_ghost_count > 0
ORDER BY stale_ghost_rate DESC;
```

#### 6.2.6 データ整合性率の計算

```sql
-- 外部キー制約違反のチェック
WITH integrity_checks AS (
    -- race_entriesとracesの整合性
    SELECT 
        'race_entries → races' AS check_name,
        COUNT(*) AS violation_count,
        (SELECT COUNT(*) FROM race_entries) AS total_count
    FROM race_entries re
    LEFT JOIN races r ON re.race_id = r.race_id
    WHERE r.race_id IS NULL
    
    UNION ALL
    
    -- race_entriesとhorsesの整合性
    SELECT 
        'race_entries → horses',
        COUNT(*),
        (SELECT COUNT(*) FROM race_entries)
    FROM race_entries re
    LEFT JOIN horses h ON re.horse_cd = h.horse_cd
    WHERE h.horse_cd IS NULL
    
    UNION ALL
    
    -- race_entriesとjockeysの整合性
    SELECT 
        'race_entries → jockeys',
        COUNT(*),
        (SELECT COUNT(*) FROM race_entries)
    FROM race_entries re
    LEFT JOIN jockeys j ON re.jockey_cd = j.jockey_cd
    WHERE j.jockey_cd IS NULL
    
    UNION ALL
    
    -- race_entriesとtrainersの整合性
    SELECT 
        'race_entries → trainers',
        COUNT(*),
        (SELECT COUNT(*) FROM race_entries)
    FROM race_entries re
    LEFT JOIN trainers t ON re.trainer_cd = t.trainer_cd
    WHERE t.trainer_cd IS NULL
)
SELECT 
    check_name,
    violation_count,
    total_count,
    CASE 
        WHEN total_count > 0 
        THEN (total_count - violation_count)::NUMERIC / total_count * 100
        ELSE 100
    END AS integrity_rate,
    CASE 
        WHEN total_count > 0 AND violation_count::NUMERIC / total_count * 100 > 0.5 THEN 'ERROR'
        WHEN total_count > 0 AND violation_count::NUMERIC / total_count * 100 > 0.1 THEN 'WARNING'
        ELSE 'OK'
    END AS status
FROM integrity_checks
ORDER BY violation_count DESC;
```

#### 6.2.7 冗長フィールド同期率の計算

```sql
-- race_entries.race_dateとraces.dateの同期率
WITH sync_check AS (
    SELECT 
        COUNT(*) AS total_records,
        COUNT(*) FILTER (WHERE re.race_date = r.date) AS synced_records
    FROM race_entries re
    JOIN races r ON re.race_id = r.race_id
)
SELECT 
    total_records,
    synced_records,
    total_records - synced_records AS unsynced_records,
    CASE 
        WHEN total_records > 0 
        THEN synced_records::NUMERIC / total_records * 100
        ELSE 100
    END AS sync_rate,
    CASE 
        WHEN total_records > 0 AND (total_records - synced_records)::NUMERIC / total_records * 100 > 0.5 THEN 'ERROR'
        WHEN total_records > 0 AND (total_records - synced_records)::NUMERIC / total_records * 100 > 0.1 THEN 'WARNING'
        ELSE 'OK'
    END AS status
FROM sync_check;
```

#### 6.2.8 パーティション分散率の計算

```sql
-- パーティション間のデータ分散の均一性
WITH partition_sizes AS (
    SELECT 
        schemaname || '.' || tablename AS partition_name,
        pg_total_relation_size(schemaname || '.' || tablename) AS partition_size
    FROM pg_tables
    WHERE schemaname = 'partman'
      AND tablename LIKE 'race_entries%'
),
partition_stats AS (
    SELECT 
        COUNT(*) AS partition_count,
        AVG(partition_size) AS avg_size,
        MIN(partition_size) AS min_size,
        MAX(partition_size) AS max_size
    FROM partition_sizes
)
SELECT 
    partition_count,
    pg_size_pretty(avg_size::BIGINT) AS avg_size,
    pg_size_pretty(min_size::BIGINT) AS min_size,
    pg_size_pretty(max_size::BIGINT) AS max_size,
    CASE 
        WHEN avg_size > 0 
        THEN 1 - (max_size - min_size)::NUMERIC / avg_size
        ELSE 0
    END AS distribution_rate,
    CASE 
        WHEN avg_size > 0 AND (max_size - min_size)::NUMERIC / avg_size > 0.5 THEN 'WARNING'
        WHEN avg_size > 0 AND (max_size - min_size)::NUMERIC / avg_size > 0.3 THEN 'INFO'
        ELSE 'OK'
    END AS status
FROM partition_stats;
```

#### 6.2.9 メトリクス監視の実装

**定期実行**:

```sql
-- 日次メトリクス計算（pg_cronを使用）
SELECT cron.schedule(
    'daily-quality-metrics',
    '0 3 * * *',  -- 毎日午前3時
    $$
    INSERT INTO quality_metrics (
        metric_date,
        completeness_rate,
        error_rate,
        ghost_rate,
        stale_ghost_rate,
        integrity_rate,
        sync_rate,
        distribution_rate
    )
    SELECT 
        CURRENT_DATE,
        -- データ完全性率（race_entriesを例に）
        (SELECT ... FROM race_entries ...),
        -- エラー率
        (SELECT ... FROM error_logs ...),
        -- ゴーストレコード率
        (SELECT ... FROM jockeys, trainers, ...),
        -- 残留ゴースト率
        (SELECT ... FROM jockeys, trainers, ...),
        -- データ整合性率
        (SELECT ... FROM race_entries ...),
        -- 冗長フィールド同期率
        (SELECT ... FROM race_entries, races ...),
        -- パーティション分散率
        (SELECT ... FROM pg_tables ...)
    $$
);
```

**アラート設定**:

```sql
-- 閾値を超えた場合のアラート（例）
CREATE OR REPLACE FUNCTION check_quality_metrics()
RETURNS TABLE (
    metric_name VARCHAR,
    current_value NUMERIC,
    threshold_warning NUMERIC,
    threshold_error NUMERIC,
    status VARCHAR
) AS $$
BEGIN
    -- 各メトリクスを計算し、閾値を超えたものを返す
    -- 実装は上記のクエリを組み合わせる
    RETURN QUERY
    SELECT ...;
END;
$$ LANGUAGE plpgsql;
```

---

## 7. チェック制約

**推奨**: データの妥当性を確保する。

```sql
-- ============================================
-- racesテーブルのチェック制約
-- ============================================

-- レース番号の範囲チェック（1-12R）
ALTER TABLE races 
ADD CONSTRAINT chk_race_number 
CHECK (race_number >= 1 AND race_number <= 12);

-- グレードコードの妥当性チェック
-- 0: 一般競走, 1: G1, 2: G2, 3: G3, 4: 重賞以外の特別競走, 5: リステッド競走, ' ': 未設定
ALTER TABLE races 
ADD CONSTRAINT chk_grade_cd 
CHECK (grade_cd IS NULL OR grade_cd IN ('0', '1', '2', '3', '4', '5', ' '));

-- 重賞情報JSONBの構造検証（配列、最大3件）
ALTER TABLE races 
ADD CONSTRAINT chk_graded_race_info 
CHECK (
    graded_race_info IS NULL OR 
    (jsonb_typeof(graded_race_info) = 'array' AND 
     jsonb_array_length(graded_race_info) BETWEEN 0 AND 3)
);

-- ============================================
-- race_entriesテーブルのチェック制約
-- ============================================

-- 着順の範囲チェック（1-18着）
ALTER TABLE race_entries 
ADD CONSTRAINT chk_post_final_position 
CHECK (post_final_position IS NULL OR (post_final_position >= 1 AND post_final_position <= 18));

-- 馬番の範囲チェック（1-18番）
ALTER TABLE race_entries 
ADD CONSTRAINT chk_horse_number 
CHECK (horse_number >= 1 AND horse_number <= 18);

-- 枠番の範囲チェック（1-8枠）
ALTER TABLE race_entries 
ADD CONSTRAINT chk_bracket_number 
CHECK (bracket_number IS NULL OR (bracket_number >= 1 AND bracket_number <= 8));

-- 負担重量の妥当性チェック（40-80kg）
ALTER TABLE race_entries 
ADD CONSTRAINT chk_impost_weight 
CHECK (impost_weight IS NULL OR (impost_weight >= 40 AND impost_weight <= 80));

-- 馬体重の妥当性チェック（300-700kg）
ALTER TABLE race_entries 
ADD CONSTRAINT chk_body_weight 
CHECK (body_weight IS NULL OR (body_weight >= 300 AND body_weight <= 700));

-- ============================================
-- oddsテーブルのチェック制約
-- ============================================

-- 馬番配列の構造検証（配列、1-3要素）
ALTER TABLE odds 
ADD CONSTRAINT chk_horse_numbers 
CHECK (
    horse_numbers IS NULL OR 
    (jsonb_typeof(horse_numbers) = 'array' AND 
     jsonb_array_length(horse_numbers) BETWEEN 1 AND 3)
);

-- ============================================
-- payoutsテーブルのチェック制約
-- ============================================

-- 馬番配列の構造検証（配列、1-3要素）
ALTER TABLE payouts 
ADD CONSTRAINT chk_horse_numbers_payouts 
CHECK (
    horse_numbers IS NULL OR 
    (jsonb_typeof(horse_numbers) = 'array' AND 
     jsonb_array_length(horse_numbers) BETWEEN 1 AND 3)
);
```

---

## 8. ユニーク制約

**推奨**: データの重複を防止する。

```sql
-- レースの一意性
ALTER TABLE races 
ADD CONSTRAINT uk_races_unique 
UNIQUE (year, month_day, course_cd, kai, nichi, race_number);

-- 出走馬の一意性
ALTER TABLE race_entries 
ADD CONSTRAINT uk_race_entries_unique 
UNIQUE (race_id, horse_number);
```
