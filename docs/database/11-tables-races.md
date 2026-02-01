# レース系テーブル定義

本ドキュメントでは、レース系テーブル（レース情報、出走馬情報、レースイベント）の詳細な設計を定義する。事前情報と事後情報を明確に分離し、パーティショニングによる大規模データ対応を実現する。

---

## 目次

- [レース系テーブル定義](#レース系テーブル定義)
  - [目次](#目次)
  - [1. races（レース情報）](#1-racesレース情報)
  - [2. race\_entries（出走馬情報）](#2-race_entries出走馬情報)
    - [賞金の単位（post\_prize\_money 等）](#賞金の単位post_prize_money-等)
    - [race\_dateの同期メカニズム](#race_dateの同期メカニズム)
    - [post\_winner\_info（1着馬(相手馬)情報）のデータ構造](#post_winner_info1着馬相手馬情報のデータ構造)
    - [ゴーストレコード作成トリガー](#ゴーストレコード作成トリガー)
    - [パーティショニング管理](#パーティショニング管理)
    - [入線順位と確定着順の仕様](#入線順位と確定着順の仕様)
  - [3. race\_entries\_extra（出走馬追加情報）](#3-race_entries_extra出走馬追加情報)
    - [結合VIEW](#結合view)
  - [4. race\_events（レース変更イベントログ）](#4-race_eventsレース変更イベントログ)
    - [イベント種別とペイロード構造](#イベント種別とペイロード構造)
  - [5. race\_entry\_snapshots（出走馬スナップショット履歴）](#5-race_entry_snapshots出走馬スナップショット履歴)
    - [利用方針](#利用方針)

---

## 1. races（レース情報）

JV_RA_RACE構造体（レース詳細フォーマット仕様1272バイト）にフル対応する。事前情報と事後情報の両方を含む。

```sql
CREATE TABLE races (
    race_id VARCHAR(12) PRIMARY KEY,  -- YYYYKKJJRRNN形式
    
    -- ============================================
    -- 識別・開催情報（RACE_ID / レコードヘッダー）
    -- ============================================
    date DATE NOT NULL,                -- レース開催日（KaisaiNengappi）
    year VARCHAR(4) GENERATED ALWAYS AS (TO_CHAR(date, 'YYYY')) STORED,
    month_day VARCHAR(4) GENERATED ALWAYS AS (TO_CHAR(date, 'MMDD')) STORED,
    course_cd VARCHAR(2) NOT NULL,     -- 競馬場コード
    round_number VARCHAR(2) NOT NULL,  -- 回次
    day_number VARCHAR(2) NOT NULL,    -- 日次
    race_number INTEGER NOT NULL,     -- レース番号
    record_type VARCHAR(1),              -- データ区分（1:出走馬名表 2:出馬表 3-7:速報〜成績 9:中止 0:削除）
    weekday_cd VARCHAR(1),             -- 曜日コード
    qualification_cd VARCHAR(3),       -- 競走記号コード（RACE_JYOKEN.KigoCD）
    weight_class_cd VARCHAR(1),        -- 重量種別コード（RACE_JYOKEN.JyuryoCD）
    eligibility_codes JSONB,             -- 競走条件コード（RACE_JYOKEN.JyokenCD 5要素、各3バイト）
    graded_race_info JSONB,            -- 重賞情報（TokuNum+Nkai から生成）
    
    -- レース名（RACE_INFO）
    race_name VARCHAR(200),            -- レース名本題（Hondai）
    race_name_sub VARCHAR(200),        -- レース名副題（Fukudai）
    race_name_bracket VARCHAR(200),    -- レース名括弧（Kakko）
    race_name_eng VARCHAR(120),        -- レース名本題欧字（HondaiEng）
    race_name_sub_eng VARCHAR(120),    -- レース名副題欧字（FukudaiEng）
    race_name_bracket_eng VARCHAR(120), -- レース名括弧欧字（KakkoEng）
    race_name_short_10 VARCHAR(20),    -- レース名略称10文字
    race_name_short_6 VARCHAR(12),     -- レース名略称6文字
    race_name_short_3 VARCHAR(6),      -- レース名略称3文字
    race_type VARCHAR(1),              -- 競走名区分（Kubun: 0:初期値 1:本題 2:副題 3:カッコ内）
    grade_cd VARCHAR(1),               -- グレードコード（コード表 2003）
    grade_cd_before VARCHAR(1),        -- 変更前グレードコード
    race_type_cd VARCHAR(2),         -- 種別コード（RACE_JYOKEN.SyubetuCD）
    distance SMALLINT,                 -- 距離（メートル）
    track_cd VARCHAR(2),               -- トラックコード
    course_type_cd VARCHAR(2),         -- コース区分コード
    eligibility_name VARCHAR(60),        -- 競走条件名称（地方競馬時等）
    
    -- 変更前（コース・発走時刻）
    distance_before INTEGER,           -- 変更前距離
    track_cd_before VARCHAR(2),        -- 変更前トラックコード
    course_type_cd_before VARCHAR(2),  -- 変更前コース区分コード
    start_time VARCHAR(4),             -- 発走時刻（HHMM形式）
    start_time_value TIME GENERATED ALWAYS AS (
        CASE WHEN start_time IS NOT NULL AND LENGTH(start_time) >= 4 THEN
            MAKE_TIME(
                (SUBSTRING(start_time FROM 1 FOR 2))::INTEGER,
                (SUBSTRING(start_time FROM 3 FOR 2))::INTEGER,
                0
            )
        ELSE NULL END
    ) STORED,
    start_time_before VARCHAR(4),      -- 変更前発走時刻
    entry_count INTEGER,               -- 登録頭数
    starter_count INTEGER,             -- 出走頭数
    
    -- 天候・馬場状態（TENKO_BABA_INFO）
    weather_cd VARCHAR(1),             -- 天候コード
    track_condition_cd VARCHAR(1),    -- 芝馬場状態コード
    track_moisture VARCHAR(1),         -- ダート馬場状態コード
    weather_cd_before VARCHAR(1),      -- 変更前天候コード
    track_condition_cd_before VARCHAR(1),
    track_moisture_before VARCHAR(1),
    
    -- ============================================
    -- 事後情報（post_プレフィックス）
    -- ============================================
    post_finisher_count INTEGER,      -- 入線頭数
    post_lap_time NUMERIC[],           -- ラップタイム（25要素、99.9秒形式）
    post_steeplechase_mile_time VARCHAR(4), -- 障害マイルタイム（障害競走のみ、例: 1572=1分57秒2）
    post_first_3f_time VARCHAR(3),     -- 前3ハロンタイム
    post_first_4f_time VARCHAR(3),     -- 前4ハロンタイム
    post_last_3f_time VARCHAR(3),      -- 後3ハロンタイム
    post_last_4f_time VARCHAR(3),      -- 後4ハロンタイム
    post_prize_money JSONB,            -- 本賞金（7要素、単位:百円）
    post_prize_money_before JSONB,     -- 変更前本賞金（5要素）
    post_prize_money_additional JSONB, -- 付加賞金（5要素、単位:百円）
    post_prize_money_additional_before JSONB, -- 変更前付加賞金（3要素）
    post_corner_info JSONB,           -- コーナー通過順位（4x CORNER_INFO）
    post_record_update_type VARCHAR(1), -- レコード更新区分（0:初期値 1:基準タイム 2:コースレコード）
    post_record_type VARCHAR(1),      -- レコード区分（JV_RC_RECORD 由来）
    post_record_time VARCHAR(4),      -- レコードタイム（JV_RC_RECORD 由来）
    
    -- メタデータ
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    CONSTRAINT uk_races_unique UNIQUE (year, month_day, course_cd, round_number, day_number, race_number),
    CONSTRAINT chk_race_number CHECK (race_number >= 1 AND race_number <= 12),
    CONSTRAINT chk_grade_cd CHECK (grade_cd IS NULL OR grade_cd IN ('A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'L', ' ')),
    CONSTRAINT chk_grade_cd_before CHECK (grade_cd_before IS NULL OR grade_cd_before IN ('A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'L', ' '))
);

-- インデックス
CREATE INDEX idx_races_date ON races(date);
CREATE INDEX idx_races_date_course ON races(date, course_cd);
CREATE INDEX idx_races_grade ON races(grade_cd);
CREATE INDEX idx_races_grade_date ON races(grade_cd, date DESC);
CREATE INDEX idx_races_graded_race_info ON races USING GIN (graded_race_info);
```

---

## 2. race_entries（出走馬情報）

JV_SE_RACE_UMA構造体（馬毎レース情報フォーマット仕様555バイト）にフル対応する。レースごとの出走馬情報を管理する。年単位でパーティショニングを行う。

```sql
CREATE TABLE race_entries (
    id BIGSERIAL,
    race_id VARCHAR(12) NOT NULL,
    horse_cd VARCHAR(10) NOT NULL,
    race_date DATE NOT NULL,            -- パーティションキー（races.dateから冗長化）
    interval_days INTEGER,              -- 前走からの日数（ETL計算）
    record_type VARCHAR(1),              -- データ区分（1:出走馬名表 2:出馬表 3-7:速報〜成績 9:中止 0:削除）
    
    -- 検索用非正規化カラム
    course_cd VARCHAR(2),
    track_cd VARCHAR(2),
    distance INTEGER,
    track_condition_cd VARCHAR(1),
    
    -- 注意: race_name_*フィールドは冗長化していない
    -- 理由: 出馬表取得時には通常racesテーブルとのJOINが必要であり、
    --       レース名は頻繁に変更されることはないため、冗長化によるメリットが少ない
    --       レース名が必要な場合は、racesテーブルとのJOINで取得する
    
    -- ============================================
    -- 事前情報
    -- ============================================
    bracket_number INTEGER,             -- 枠番
    horse_number INTEGER NOT NULL,      -- 馬番
    horse_name VARCHAR(36),             -- 馬名（スナップショット）
    horse_sex_cd VARCHAR(1),            -- 性別コード
    horse_age INTEGER,                  -- 馬齢
    breed_cd VARCHAR(1),                -- 品種コード
    coat_color_cd VARCHAR(2),           -- 毛色コード
    horse_symbol_cd VARCHAR(2),         -- 馬記号コード
    belonging_cd VARCHAR(1),            -- 所属コード
    
    -- 騎手・調教師情報
    jockey_cd VARCHAR(5),
    jockey_name VARCHAR(34),
    jockey_short_name VARCHAR(8),
    apprentice_cd VARCHAR(1),           -- 見習コード
    apprentice_cd_before VARCHAR(1),    -- 変更前騎手見習コード
    jockey_cd_before VARCHAR(5),        -- 変更前騎手コード
    jockey_name_before VARCHAR(34),
    trainer_cd VARCHAR(5),
    trainer_name VARCHAR(34),
    trainer_short_name VARCHAR(8),
    owner_cd VARCHAR(6),
    owner_name VARCHAR(64),
    
    -- 装具・負担重量
    clothing_info VARCHAR(60),          -- 服色標示
    blinker VARCHAR(1),
    impost_weight DECIMAL(4, 1),         -- 負担重量（斤量、単位0.5kg、例: 57.5kg）
    impost_weight_before DECIMAL(4, 1),  -- 変更前負担重量
    weight_class_cd VARCHAR(1),
    body_weight INTEGER,                  -- 馬体重（単位: kg、例: 480kg）
    weight_diff_sign VARCHAR(1),          -- 馬体重増減符号（'+' or '-'）
    weight_diff INTEGER,                  -- 馬体重増減差（単位: kg）
    
    -- 出走取消・競走除外
    is_cancelled BOOLEAN DEFAULT FALSE,
    exception_cd VARCHAR(1) DEFAULT '0',
    
    -- マイニング情報
    dm_type VARCHAR(1),
    dm_time VARCHAR(5),
    tm_score VARCHAR(5),
    dm_rank INTEGER,
    dm_error_plus VARCHAR(4),          -- マイニング予想誤差(信頼度)＋（99秒99で設定）
    dm_error_minus VARCHAR(4),          -- マイニング予想誤差(信頼度)－（99秒99で設定）
    running_style_type VARCHAR(1),
    
    -- オッズ・人気
    odds DECIMAL(10, 2),
    popularity INTEGER,
    
    -- ============================================
    -- 事後情報（post_プレフィックス）
    -- ============================================
    post_finish_order INTEGER,
    post_final_position INTEGER,
    post_is_dead_heat BOOLEAN DEFAULT FALSE,
    post_dead_heat_type VARCHAR(1),    -- 同着区分（0:同着馬なし、1:同着馬あり）
    post_dead_heat_count INTEGER,      -- 同着頭数（0:初期値、1:自身以外に同着1頭、2:自身以外に同着2頭）
    post_time VARCHAR(4),
    post_time_sec DECIMAL(5, 1),
    post_margin_cd VARCHAR(3),
    post_margin_plus_cd VARCHAR(3),   -- ＋着差コード（前馬が失格・降着発生時）
    post_margin_plus_plus_cd VARCHAR(3), -- ＋＋着差コード（前馬2頭が失格・降着発生時）
    post_margin_length DECIMAL(4, 2),
    post_position_1c INTEGER,
    post_position_2c INTEGER,
    post_position_3c INTEGER,
    post_position_4c INTEGER,
    post_prize_money DECIMAL(12, 0),     -- 獲得賞金（単位: 円、億単位対応）
    post_prize_money_additional DECIMAL(12, 0), -- 獲得付加賞金（単位: 円）
    post_last_3f_time DECIMAL(4, 1),
    post_last_4f_time DECIMAL(4, 1),   -- 後4ハロンタイム（秒単位）
    post_winner_horse_cd VARCHAR(10),
    post_winner_info JSONB,            -- 1着馬(相手馬)情報（繰返し3回、同着を考慮）
    post_time_diff_sec DECIMAL(4, 1),
    post_record_update_type VARCHAR(1), -- レコード更新区分（0:初期値、1:基準タイム、2:コースレコード）
    post_speed_figure DECIMAL(5, 1),
    post_pace_position_4c_ratio DECIMAL(4, 3),
    
    -- メタデータ
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    PRIMARY KEY (id, race_date),
    CONSTRAINT uk_race_entries_unique UNIQUE (race_id, horse_number, race_date),
    
    -- 外部キー制約
    CONSTRAINT fk_race_entries_race_id FOREIGN KEY (race_id) REFERENCES races(race_id),
    CONSTRAINT fk_race_entries_horse_cd FOREIGN KEY (horse_cd) REFERENCES horses(horse_cd),
    CONSTRAINT fk_race_entries_jockey_cd FOREIGN KEY (jockey_cd) REFERENCES jockeys(jockey_cd),
    CONSTRAINT fk_race_entries_trainer_cd FOREIGN KEY (trainer_cd) REFERENCES trainers(trainer_cd),
    CONSTRAINT fk_race_entries_owner_cd FOREIGN KEY (owner_cd) REFERENCES owners(owner_cd),
    
    -- チェック制約
    CONSTRAINT chk_post_final_position CHECK (post_final_position IS NULL OR (post_final_position >= 1 AND post_final_position <= 18)),
    CONSTRAINT chk_horse_number CHECK (horse_number >= 1 AND horse_number <= 18),
    CONSTRAINT chk_bracket_number CHECK (bracket_number IS NULL OR (bracket_number >= 1 AND bracket_number <= 8)),
    CONSTRAINT chk_impost_weight CHECK (impost_weight IS NULL OR (impost_weight >= 40.0 AND impost_weight <= 80.0)),
    CONSTRAINT chk_body_weight CHECK (body_weight IS NULL OR (body_weight >= 300 AND body_weight <= 700)),
    CONSTRAINT chk_post_dead_heat_type CHECK (post_dead_heat_type IS NULL OR post_dead_heat_type IN ('0', '1')),
    CONSTRAINT chk_post_dead_heat_count CHECK (post_dead_heat_count IS NULL OR (post_dead_heat_count >= 0 AND post_dead_heat_count <= 2)),
    CONSTRAINT chk_post_record_update_type CHECK (post_record_update_type IS NULL OR post_record_update_type IN ('0', '1', '2')),
    CONSTRAINT chk_distance CHECK (distance IS NULL OR (distance >= 400 AND distance <= 6000))  -- 芝〜障害（例: 中山障害4250m）を許容
) PARTITION BY RANGE (race_date);

-- パーティション定義（年単位）
CREATE TABLE race_entries_2023 PARTITION OF race_entries FOR VALUES FROM ('2023-01-01') TO ('2024-01-01');
CREATE TABLE race_entries_2024 PARTITION OF race_entries FOR VALUES FROM ('2024-01-01') TO ('2025-01-01');
CREATE TABLE race_entries_2025 PARTITION OF race_entries FOR VALUES FROM ('2025-01-01') TO ('2026-01-01');
CREATE TABLE race_entries_2026 PARTITION OF race_entries FOR VALUES FROM ('2026-01-01') TO ('2027-01-01');
CREATE TABLE race_entries_default PARTITION OF race_entries DEFAULT;

-- インデックス
CREATE INDEX idx_race_entries_race_id ON race_entries(race_id);
CREATE INDEX idx_race_entries_horse_cd ON race_entries(horse_cd);
CREATE INDEX idx_race_entries_jockey_cd ON race_entries(jockey_cd);
CREATE INDEX idx_race_entries_trainer_cd ON race_entries(trainer_cd);

-- 前走データ取得用（最重要）
CREATE INDEX idx_race_entries_horse_date ON race_entries(horse_cd, race_date DESC);
CREATE INDEX idx_race_entries_jockey_date ON race_entries(jockey_cd, race_date DESC);
CREATE INDEX idx_race_entries_trainer_date ON race_entries(trainer_cd, race_date DESC);

-- 条件付き過去走検索用
CREATE INDEX idx_race_entries_history_course ON race_entries(horse_cd, course_cd, track_cd, distance, race_date DESC);

-- 馬主の前走データ取得用
CREATE INDEX idx_race_entries_owner_date ON race_entries(owner_cd, race_date DESC);

-- JSONBフィールド用GINインデックス
CREATE INDEX idx_race_entries_winner_info ON race_entries USING GIN (post_winner_info);
```

### 賞金の単位（post_prize_money 等）

JV-Data の賞金は **百円単位**（本賞金・付加賞金・獲得賞金いずれも）で格納されている。DB には **円単位** で統一して保存する。

| 項目 | JV-Data | DB（本設計） | ETL 変換 |
|------|---------|--------------|----------|
| 単位 | 百円 | 円 | 格納時に ×100 |
| 理由 | 他システム・表示・集計との統一。DECIMAL(12,0) で億円まで表現可能。 | | |

- **races.post_prize_money**（JSONB）: 着順別本賞金配列。各要素を円で格納する（ETL で百円→円に変換）。
- **race_entries.post_prize_money**: 獲得本賞金（円）。
- **race_entries.post_prize_money_additional**: 獲得付加賞金（円）。

万円で揃える案（百円→万円は ÷100）も可能だが、一般的な金額表現・他システム連携・整数のみで億円まで扱うことを考慮し、**円** を採用する。

**オッズ（odds）**: JV-Data では単勝オッズが **10 倍**の値で格納される。DB には倍率（小数）で保存するため、ETL で **÷10** して格納する（例: 352.1 → 35.21）。

### race_dateの同期メカニズム

`race_entries.race_date`は`races.date`から冗長化されたフィールドであり、パーティションキーとして使用されるため、**必須で同期**する必要がある。

**同期トリガー**:

```sql
-- race_dateの同期関数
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

-- races.date更新時にrace_entries.race_dateを自動同期
CREATE TRIGGER trg_sync_race_date
AFTER UPDATE OF date ON races
FOR EACH ROW EXECUTE FUNCTION sync_race_date();
```

**ETL時の同期ルール**:

- `race_entries`挿入時: `race_date`は必ず`races.date`から取得して設定する
- `races.date`更新時: トリガーにより自動的に`race_entries.race_date`が更新される
- 整合性チェック: 日次バッチで`race_entries.race_date`と`races.date`の一致を確認する

→ 参照: [40-etl-overview.md#冗長フィールドの同期ルール](40-etl-overview.md#冗長フィールドの同期ルール)

### post_winner_info（1着馬(相手馬)情報）のデータ構造

`post_winner_info`は、JV-Data仕様書の`JV_SE_RACE_UMA`構造体の`ChakuUmaInfo`配列（最大3件）に対応するJSONBフィールドである。

**JV-Data仕様**:

- 位置: 394-531バイト（繰返し3回、各46バイト）
- 構造: 血統登録番号（10バイト）、馬名（36バイト）
- 用途: 同着を考慮して繰返し3回、自身が1着の場合は2着馬を設定

**データ構造例**:

```json
[
  {
    "horse_cd": "1234567890",
    "horse_name": "サンプル馬"
  },
  {
    "horse_cd": "0987654321",
    "horse_name": "サンプル馬2"
  },
  {
    "horse_cd": "1122334455",
    "horse_name": "サンプル馬3"
  }
]
```

**注意事項**:

- `post_winner_horse_cd`は、`post_winner_info`の最初の要素の`horse_cd`と一致する（冗長化）
- 分析高速化のため、`post_winner_horse_cd`は保持する
- GINインデックスにより、JSONB検索が高速化される

→ 参照: [21-indexes.md#JSONBフィールドの使用一覧](21-indexes.md#jsonbフィールドの使用一覧)

### ゴーストレコード作成トリガー

`race_entries`への挿入時、参照先のマスタ（`horses`, `jockeys`, `trainers`, `owners`）が存在しない場合、自動的にゴーストレコード（スタブ）を作成するトリガーが設定されている。

→ 参照: [20-relationships.md#ゴーストレコードパターン](20-relationships.md#ゴーストレコードパターン)

### パーティショニング管理

`race_entries`テーブルは年単位でパーティショニングされており、`pg_partman`拡張を使用して自動管理される。

**手動パーティション作成**（初期構築時）:

上記のSQL例では、2023-2026年のパーティションを手動で作成しているが、運用時は`pg_partman`による自動管理を推奨する。

**pg_partman設定**:

→ 参照: [60-capacity-operations.md#パーティショニング戦略](60-capacity-operations.md#パーティショニング戦略)

パーティションの自動作成・削除、メンテナンス手順については、`60-capacity-operations.md`を参照すること。

**pg_partman設定例**:

```sql
-- race_entriesテーブルのpg_partman設定
SELECT partman.create_parent(
    p_parent_table => 'public.race_entries',
    p_control => 'race_date',
    p_type => 'range',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '2020-01-01'::date,
    p_jobmon => true
);
```

詳細な設定方法とメンテナンス手順については、[60-capacity-operations.md#各テーブルの設定例](60-capacity-operations.md#各テーブルの設定例)を参照すること。

### 入線順位と確定着順の仕様

| ケース | is_cancelled | exception_cd | post_finish_order | post_final_position | 状態の解釈 |
|--------|--------------|--------------|-------------------|---------------------|-----------|
| 正常 | FALSE | '0' | 1 | 1 | 正常に完走 |
| 取消 | TRUE | '1' | NULL | NULL | 出走取消（返還対象） |
| 除外 | TRUE | '2','3' | NULL | NULL | 発走除外・競走除外 |
| 降着 | FALSE | '0' | 1 | 4 | 能力は1位相当だが結果は4着 |
| 失格 | FALSE | '5' | 1 | NULL | 1位入線だが失格 |
| 中止 | FALSE | '4' | NULL | NULL | 競走中止（ゴールせず） |

→ 参照: [20-relationships.md#レース出走状態の遷移](20-relationships.md#レース出走状態の遷移)

---

## 3. race_entries_extra（出走馬追加情報）

使用頻度の低い情報を分離し、テーブルスキャン時のI/O効率を向上させる。

```sql
CREATE TABLE race_entries_extra (
    id SERIAL PRIMARY KEY,
    race_id VARCHAR(12) NOT NULL,
    horse_number INTEGER NOT NULL,
    
    -- 厩舎コメント
    stable_comment TEXT,
    stable_comment_source VARCHAR(20),
    stable_comment_date DATE,
    
    -- メタデータ
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    CONSTRAINT uk_race_entries_extra_unique UNIQUE (race_id, horse_number),
    FOREIGN KEY (race_id) REFERENCES races(race_id)
);

CREATE INDEX idx_race_entries_extra_race_id ON race_entries_extra(race_id);
```

### 結合VIEW

```sql
CREATE VIEW v_race_entries_full AS
SELECT 
    re.*,
    rex.stable_comment,
    rex.stable_comment_source,
    rex.stable_comment_date
FROM race_entries re
LEFT JOIN race_entries_extra rex 
    ON re.race_id = rex.race_id AND re.horse_number = rex.horse_number;
```

---

## 4. race_events（レース変更イベントログ）

オッズ変動の要因分析やAI予測のために、レースに関する変更イベントを時系列で記録する。

```sql
CREATE TABLE race_events (
    id SERIAL,
    race_id VARCHAR(12) NOT NULL,
    event_type VARCHAR(20) NOT NULL,    -- 'WEATHER', 'JOCKEY_CHANGE', 'WEIGHT', 'CANCEL', 'COURSE_CHANGE'
    happened_at TIMESTAMP NOT NULL,
    payload JSONB NOT NULL,
    
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    PRIMARY KEY (id, happened_at)
) PARTITION BY RANGE (happened_at);

-- 年単位パーティショニング
CREATE TABLE race_events_2024 PARTITION OF race_events FOR VALUES FROM ('2024-01-01') TO ('2025-01-01');
CREATE TABLE race_events_2025 PARTITION OF race_events FOR VALUES FROM ('2025-01-01') TO ('2026-01-01');
CREATE TABLE race_events_2026 PARTITION OF race_events FOR VALUES FROM ('2026-01-01') TO ('2027-01-01');
CREATE TABLE race_events_default PARTITION OF race_events DEFAULT;

CREATE INDEX idx_race_events_search ON race_events(race_id, event_type, happened_at);
```

### イベント種別とペイロード構造

| イベント種別 | JV-Data | ペイロード例 | 分析用途 |
|-------------|---------|-------------|---------|
| WEATHER | JV_WE_WEATHER | `{"weather_cd": "3", "turf_cond": "2"}` | 天候変化によるオッズ変動分析 |
| JOCKEY_CHANGE | JV_JC_INFO | `{"horse_no": 5, "old": "01088", "new": "05339"}` | 騎手変更直後の人気変動検知 |
| CANCEL | JV_AV_INFO | `{"horse_no": 3, "reason": "疾病", "type": "出走取消"}` | 有力馬取消による票数流出先分析 |
| WEIGHT | JV_WH_BATAIJYU | `[{"horse": 1, "weight": 480, "diff": +2}]` | 馬体重発表後のオッズ急変分析 |
| COURSE_CHANGE | JV_TC_INFO | `{"type": "TIME", "old": "1530", "new": "1540"}` | 発走遅延時の影響分析 |

---

## 5. race_entry_snapshots（出走馬スナップショット履歴）

予想AIの学習用に、レース直前の状態とレース確定後の状態を保持する。

```sql
CREATE TABLE race_entry_snapshots (
    id BIGSERIAL,
    race_id VARCHAR(12) NOT NULL,
    horse_number INTEGER NOT NULL,
    snapshot_timing VARCHAR(12) NOT NULL,  -- 'pre_race', 'post_race'
    snapshot_time TIMESTAMP NOT NULL,
    payload JSONB NOT NULL,
    
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    CONSTRAINT uk_race_entry_snapshots UNIQUE (race_id, horse_number, snapshot_timing),
    PRIMARY KEY (id, snapshot_time)
) PARTITION BY RANGE (snapshot_time);

-- 年単位パーティショニング
CREATE TABLE race_entry_snapshots_2024 PARTITION OF race_entry_snapshots FOR VALUES FROM ('2024-01-01') TO ('2025-01-01');
CREATE TABLE race_entry_snapshots_2025 PARTITION OF race_entry_snapshots FOR VALUES FROM ('2025-01-01') TO ('2026-01-01');
CREATE TABLE race_entry_snapshots_2026 PARTITION OF race_entry_snapshots FOR VALUES FROM ('2026-01-01') TO ('2027-01-01');
CREATE TABLE race_entry_snapshots_default PARTITION OF race_entry_snapshots DEFAULT;

CREATE INDEX idx_race_entry_snapshots_key ON race_entry_snapshots(race_id, horse_number, snapshot_timing);
```

### 利用方針

- 予測モデルの学習には `snapshot_timing = 'pre_race'` を使用し、確定情報のリークを防ぐ
- 成績分析・回顧には `snapshot_timing = 'post_race'` を使用する
