# レース系テーブル定義

本章では、レース系テーブル（レース情報、出走馬情報、レースイベント）の詳細な設計を記述する。

---

## 1. races (レース情報)

JV_RA_RACE構造体に対応する。

**情報区分**: 事前情報と事後情報の両方を含む

```sql
CREATE TABLE races (
    race_id VARCHAR(12) PRIMARY KEY,  -- YYYYKKJJRRNN形式（文字列結合）
                                       -- YYYY: 年, KK: 競馬場コード(2桁文字列), JJ: 回次(2桁), RR: 日次(2桁), NN: レース番号(2桁)
                                       -- 例: "202606010801" (数値キャストなし)
    -- ============================================
    -- 事前情報（レース前の情報）
    -- ============================================
    -- レース識別情報（事前情報、変化しない）
    date DATE NOT NULL,                -- レース開催日（前走データ取得用、事前情報）
    -- パーティショニングおよび検索最適化用（自動生成）
    -- dateカラムから自動生成することでデータ不整合（Data Rot）を完全防止
    year VARCHAR(4) GENERATED ALWAYS AS (TO_CHAR(date, 'YYYY')) STORED,      -- 年（自動生成）
    month_day VARCHAR(4) GENERATED ALWAYS AS (TO_CHAR(date, 'MMDD')) STORED, -- 月日（自動生成）
    course_cd VARCHAR(2) NOT NULL,     -- 競馬場コード（事前情報）
    kai VARCHAR(2) NOT NULL,           -- 回次（事前情報）
    nichi VARCHAR(2) NOT NULL,         -- 日次（事前情報）
    race_number INTEGER NOT NULL,      -- レース番号（事前情報）
    -- スケジュール情報（事前情報、JV_YS_SCHEDULE, JV_RA_RACE統合）
    weekday_cd VARCHAR(1),             -- 曜日コード（事前情報）
    
    -- 競走記号（JV-Data: KigoCD / Code 2008）
    -- 「○指」「○抽」などの出走資格情報を保持。
    qualification_cd VARCHAR(3),       -- 競走記号コード（事前情報、例: '001', 'A01'等、JV-Data: KigoCD）
    
    -- 重量種別（JV-Data: JyuryoCD / Code 2009）
    -- ユーザー指摘の impost_type_cd に相当。「ハンデ」「別定」「馬齢」などの斤量決定条件。
    -- 機械学習においてハンデ戦か否かを判断する最重要特徴量。
    weight_class_cd VARCHAR(1),        -- 重量種別コード（事前情報、1:馬齢, 2:別定, 3:ハンデ, 4:定量）
    
    graded_race_info JSONB,            -- 重賞情報（JSONB配列、最大3件、JV_YS_SCHEDULE統合、事前情報）
    
    -- レース基本情報（事前情報、変化しない）
    race_name VARCHAR(200),            -- レース名本題（事前情報）
    race_name_sub VARCHAR(200),        -- レース名副題（事前情報）
    race_name_bracket VARCHAR(200),    -- レース名括弧（事前情報）
    race_name_short_10 VARCHAR(20),    -- レース名略称10文字（事前情報）
    race_name_short_6 VARCHAR(12),     -- レース名略称6文字（事前情報）
    race_name_short_3 VARCHAR(6),      -- レース名略称3文字（事前情報）
    race_type VARCHAR(1),              -- レース名区分（事前情報）
    grade_edition VARCHAR(3),          -- 重賞回数（事前情報）
    
    -- レース条件（事前情報、最新値）
    grade_cd VARCHAR(1),               -- グレードコード（変化しない、事前情報、検索頻度高のためJSONBから独立）
    race_class_cd VARCHAR(2),          -- 種別コード（変化しない、事前情報）
    distance INTEGER,                  -- 距離（メートル、最新値、事前情報）
    track_cd VARCHAR(2),               -- トラックコード（最新値、事前情報）
    course_type_cd VARCHAR(2),         -- コース区分コード（最新値、事前情報）
    condition_name VARCHAR(60),        -- 競走条件名称（変化しない、事前情報）
    -- コース変更情報（事前情報、JV_CC_INFO統合、変更があった場合のみ）
    distance_before INTEGER,           -- 変更前距離（メートル、事前情報）
    track_cd_before VARCHAR(2),        -- 変更前トラックコード（事前情報）
    course_type_cd_before VARCHAR(2),  -- 変更前コース区分コード（事前情報）
    
    -- レース実施情報（事前情報）
    start_time VARCHAR(4),             -- 発走時刻（HHMM形式、JV-Data元データ保持、事前情報）
    -- 分析用時刻カラム（自動生成、必須）
    start_time_value TIME GENERATED ALWAYS AS (
        MAKE_TIME(
            CAST(SUBSTRING(start_time, 1, 2) AS INTEGER),
            CAST(SUBSTRING(start_time, 3, 2) AS INTEGER),
            0
        )
    ) STORED,
    start_time_before VARCHAR(4),      -- 変更前発走時刻（JV_TC_INFO統合、変更があった場合のみ、事前情報）
    entry_count INTEGER,               -- 登録頭数（変化しない、事前情報）
    starter_count INTEGER,             -- 出走頭数（出走確定時に設定される事前情報）
    
    -- 天候・馬場状態（事前情報、最新値）
    weather_cd VARCHAR(1),             -- 天候コード（最新値、事前情報）
    track_condition_cd VARCHAR(1),     -- 馬場コード（最新値、事前情報）
    track_moisture VARCHAR(1),         -- 馬場状態（最新値、事前情報）
    -- 天候変更情報（事前情報、JV_WE_WEATHER統合、変更があった場合のみ）
    weather_cd_before VARCHAR(1),      -- 変更前天候コード（事前情報）
    track_condition_cd_before VARCHAR(1), -- 変更前馬場コード（事前情報）
    track_moisture_before VARCHAR(1),  -- 変更前馬場状態（事前情報）
    
    -- ============================================
    -- 事後情報（レース後の情報、post_プレフィックス）
    -- ============================================
    post_finisher_count INTEGER,             -- 入線頭数（レース後確定、事後情報）
    
    -- タイム情報（事後情報）
    -- 要素数上限: 25 (最大距離レースのハロン数 + 予備)
    post_lap_time NUMERIC[],                 -- ラップタイム（数値配列、例: {12.3, 11.5}、分析効率のためJSONBから変更、事後情報）
    -- 要素数上限: 25
    post_lap_time_data VARCHAR[],            -- ラップタイム元データ（文字列表現配列、例: {"12.3", "11.5"}、完全再現性保持用、事後情報）
    post_hurdle_mile_time VARCHAR(4),        -- 障害マイルタイム（レース後確定、事後情報）
    post_first_3f_time VARCHAR(3),           -- 前3ハロンタイム（レース後確定、事後情報）
    post_first_4f_time VARCHAR(3),           -- 前4ハロンタイム（レース後確定、事後情報）
    post_last_3f_time VARCHAR(3),            -- 後3ハロンタイム（レース後確定、事後情報）
    post_last_4f_time VARCHAR(3),            -- 後4ハロンタイム（レース後確定、事後情報）
    
    -- 賞金情報（事後情報、JSONB配列）
    post_prize_money JSONB,                  -- 本賞金（レース後確定、事後情報）
    post_added_money JSONB,                  -- 付加賞金（レース後確定、事後情報）
    
    -- コーナー通過順位（事後情報、JSONB配列）
    post_corner_info JSONB,                  -- コーナー通過順位（レース後確定、事後情報）
    
    -- レコード情報（事後情報、JV_RC_RECORD統合）
    post_record_type VARCHAR(1),             -- レコード区分（レース後確定、事後情報）
    post_record_time VARCHAR(4),             -- レコードタイム（分秒、レース後確定、事後情報）
    post_record_horse_info JSONB,            -- レコード保持馬情報（JSONB配列、最大3頭、レース後確定、事後情報）
    post_record_update_type VARCHAR(1),      -- レコード更新区分（レース後確定、事後情報）
    
    -- メタデータ
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    -- ユニーク制約
    CONSTRAINT uk_races_unique UNIQUE (year, month_day, course_cd, kai, nichi, race_number),
    
    -- チェック制約
    CONSTRAINT chk_race_number CHECK (race_number >= 1 AND race_number <= 12),
    CONSTRAINT chk_grade_cd CHECK (grade_cd IS NULL OR grade_cd IN ('0', '1', '2', '3', '4', '5', ' '))
);

-- インデックス: 日付ベースのクエリ用（前走データ取得に重要）
CREATE INDEX idx_races_date ON races(date);
CREATE INDEX idx_races_date_course ON races(date, course_cd);
CREATE INDEX idx_races_course ON races(course_cd);
CREATE INDEX idx_races_grade ON races(grade_cd);
CREATE INDEX idx_races_grade_date ON races(grade_cd, date DESC);

-- グレードレースの検索最適化
CREATE INDEX idx_races_grade_course_date ON races(grade_cd, course_cd, date DESC);

-- 重賞情報のJSONBインデックス（PostgreSQL）
CREATE INDEX idx_races_graded_race_info ON races USING GIN (graded_race_info);
```

---

## 2. race_entries (出走馬情報)

JV_SE_RACE_UMA構造体に対応する。レースごとの出走馬情報を管理する。

```sql
CREATE TABLE race_entries (
    id BIGSERIAL,
    race_id VARCHAR(12) NOT NULL,       -- YYYYKKJJRRNN形式（文字列結合）
    horse_cd VARCHAR(10) NOT NULL,      -- 血統登録番号（horses.horse_cd参照）
    
    -- レース日付（前走データ取得用に追加、パーティションキー）
    -- 注意: races.dateから取得した冗長フィールド。races.date更新時はトリガーまたはアプリケーションで同期が必要
    race_date DATE NOT NULL,            -- races.dateから取得（JOIN回避のため、冗長化）

    -- レース間隔（ETL計算項目、分析用非正規化）
    -- 予想ファクターとして重要な「中〇週」を即座に利用可能にするため、ETL時に前走日付との差分を計算して格納
    -- JV-Dataには直接存在しないが、分析・予想における最重要フィールドの一つ
    interval_days INTEGER,              -- 前走からの日数（初出走時はNULL）
    
    -- 検索用非正規化カラム（racesテーブルからの冗長化、インデックス用）
    -- 「同コース」「同距離」「重馬場」などの条件付き過去走検索を高速化するために追加
    course_cd VARCHAR(2),               -- 競馬場コード（検索用冗長化）
    track_cd VARCHAR(2),                -- トラックコード（芝/ダート等、検索用冗長化）
    distance INTEGER,                   -- 距離（検索用冗長化）
    track_condition_cd VARCHAR(1),      -- 馬場状態コード（検索用冗長化）
    
    -- ============================================
    -- 事前情報（レース前の情報）
    -- ============================================
    -- 出走情報（事前情報、変化しない）
    bracket_number INTEGER,              -- 枠番（事前情報）
    horse_number INTEGER NOT NULL,       -- 馬番（事前情報）
    horse_name VARCHAR(36),              -- 馬名（JV_SE_RACE_UMA, 36バイト、レース時点のスナップショット、JOIN回避用。騎手履歴検索時も「当時騎乗した馬名」として使用）
    horse_sex_cd VARCHAR(1),             -- 性別コード（JV_SE_RACE_UMA.SexCD、事前情報、JOIN回避用）
    horse_age INTEGER,                   -- 馬齢（JV_SE_RACE_UMA.Barei、事前情報、JOIN回避用）
    breed_cd VARCHAR(1),                 -- 品種コード（JV_SE_RACE_UMA.HinsyuCD、事前情報、1:サラブレッド等）
    coat_color_cd VARCHAR(2),            -- 毛色コード（JV_SE_RACE_UMA.MouSyokuCD、事前情報）
    horse_sign_cd VARCHAR(2),            -- 馬記号コード（事前情報）
    belonging_cd VARCHAR(1),             -- 所属コード（1:関東, 2:関西, 3:地方, 4:外国、事前情報）
    
    -- 騎手・調教師情報（事前情報）
    -- 注意: 騎手コード・調教師コードは参照整合性のためのものだが、外部キー制約は設定しない
    -- 理由: データロード順序の柔軟性確保、パフォーマンス向上、マスターデータ欠損時の対応
    jockey_cd VARCHAR(5),                -- 騎手コード（事前情報、jockeysテーブル参照）
    jockey_name VARCHAR(34),             -- 騎手名（jockeysテーブルから取得してスナップショット化、JV_SE_RACE_UMAには略称しかないためETLで結合必須）
    jockey_short_name VARCHAR(8),        -- 騎手名略称（事前情報、JV_SE_RACE_UMA.KisyuRyakusyo）
    
    -- 騎手見習コード（JV-Data: MinaraiCD / Code 2303）
    -- ユーザー指摘の jockey_allowance_cd または apprentice_mark に相当。
    -- 減量特典（▲, △, ☆, ◇）を示す重要な特徴量。
    apprentice_cd VARCHAR(1),            -- 見習コード（事前情報、1:☆(1kg減), 2:△(2kg減), 3:▲(3kg減), 0:なし）
    
    -- 騎手変更情報（事前情報、JV_JC_INFO統合）
    jockey_cd_before VARCHAR(5),         -- 変更前騎手コード（事前情報）
    jockey_name_before VARCHAR(34),      -- 変更前騎手名（事前情報）
    jockey_short_name_before VARCHAR(8), -- 変更前騎手名略称（事前情報）
    apprentice_cd_before VARCHAR(1),     -- 変更前見習コード（事前情報）
    trainer_cd VARCHAR(5),               -- 調教師コード（事前情報、trainersテーブル参照、地方・外国調教師はNULLの場合あり）
    trainer_name VARCHAR(34),            -- 調教師名（trainersテーブルから取得してスナップショット化、JV_SE_RACE_UMAには略称しかないためETLで結合必須）
    trainer_short_name VARCHAR(8),       -- 調教師名略称（事前情報、JV_SE_RACE_UMA.ChokyosiRyakusyo）
    
    -- 馬主情報（事前情報）
    -- 注意: 馬主コードはownersテーブルを参照（Ghost Record対応）
    owner_cd VARCHAR(6),                 -- 馬主コード（事前情報、ownersテーブル参照）
    owner_name VARCHAR(64),              -- 馬主名（事前情報、レース時点のスナップショット）
    clothing_info VARCHAR(60),           -- 服色標示（事前情報、JV_SE_RACE_UMA.Fukusyoku、例: "水色，赤山形一本輪，水色袖"）
    
    -- 装具・負担重量（事前情報、変化しない）
    blinker VARCHAR(1),                  -- ブリンカー使用区分（変化しない、事前情報）
    impost_weight DECIMAL(3, 1),         -- 負担重量（kg、変化しない、事前情報、0.1kg単位）
    weight_class_cd VARCHAR(1),          -- 重量種別コード（1:馬齢, 2:別定, 3:ハンデ, 4:定量, racesテーブルからの冗長化、分析フィルタリング用）
    
    -- 馬体重（事前情報、出走前まで更新、JV_WH_BATAIJYU）
    body_weight INTEGER,                 -- 馬体重（kg、出走前まで更新、事前情報）
    weight_diff_sign VARCHAR(1),         -- 増減符号（出走前まで更新、事前情報）
    weight_diff INTEGER,                 -- 増減差（出走前まで更新、事前情報）
    
    -- 出走取消・競走除外（事前情報、JV_AV_INFO統合）
    -- 方針: レース確定後もレコードは物理削除せず、以下のフラグとコードで状態を管理する。
    -- これにより、オッズ発表後に除外された馬のデータもML学習用に保持する。
    is_cancelled BOOLEAN DEFAULT FALSE,  -- 出走取消・除外フラグ（TRUEの場合、出走していない。計算対象外）
                                         -- exception_cd が 1(取消), 2(発走除外), 3(競走除外) の場合に TRUE
    
    -- 取消理由コード（異常区分コード）
    -- JV-Data: IJyoCD (異常区分) に対応。ユーザー指摘の cancellation_reason_cd に相当。
    exception_cd VARCHAR(1) DEFAULT '0', -- 異常区分コード（0:正常, 1:出走取消, 2:発走除外, 3:競走除外, 4:競走中止, 5:失格）
                                         -- <コード表 2101.異常区分コード>参照
    
    -- マイニング情報（事前情報、JV_DM_INFO, JV_TM_INFO統合）
    dm_type VARCHAR(1),                  -- マイニング区分（事前情報）
    dm_time VARCHAR(5),                  -- マイニング予想走破タイム（事前情報）
    -- JV_TM_INFOマッピング:
    -- レコードID: TM, 予測スコア(000.0-100.0) -> tm_score
    -- データ区分: 1:前日予想, 2:当日予想, 3:直前予想, 7:成績
    -- 方針: 常に最新のデータ区分の値で上書き（速報系データ優先）
    tm_score VARCHAR(5),                 -- 対戦型マイニングスコア（JV_TM_INFO.TMScore、事前情報、"000.0"-"100.0"、5桁確保）
    dm_error_plus VARCHAR(4),            -- 予測誤差(信頼度)+（事前情報）
    dm_error_minus VARCHAR(4),           -- 予測誤差(信頼度)-（事前情報）
    dm_rank INTEGER,                     -- マイニング予想順位（事前情報）
    running_style_type VARCHAR(1),       -- 今回レース脚質判定（事前情報）

    -- オッズ・人気（事前情報、出走前まで更新）
    -- 注意: レース確定後は「確定オッズ」として扱われる（ETLで最新値に更新されるため）
    -- 分析時に「朝一オッズ」等が必要な場合は、別途時系列テーブル(odds)を参照すること
    odds DECIMAL(10, 2),                 -- 単勝オッズ（最新値、JV_OD_ODDS系から取得、事前情報）
    popularity INTEGER,                  -- 単勝人気順（最新値、事前情報）
    
    -- ============================================
    -- 事後情報（レース後の情報、post_プレフィックス）
    -- ============================================
    -- レース結果（事後情報、レース後確定）
    post_finish_order INTEGER,               -- 入線順位（レース後確定、事後情報、降着・失格でも入線時の順位を保持）
    
    -- 確定着順（1-18位。除外・取消・中止・失格の場合はNULL）
    -- 
    -- 【入線順位と確定着順の仕様と異常区分の関係】
    -- JV-Dataの仕様に基づき、ETL処理では以下のロジックを厳密に実装すること。
    -- 特に、失格・降着時の入線順位の取り扱いに注意。
    --
    -- | ケース | is_cancelled | exception_cd | post_finish_order | post_final_position | 状態の解釈 |
    -- | :--- | :--- | :--- | :--- | :--- | :--- |
    -- | 正常 | FALSE | '0' | 1 | 1 | 正常に完走 |
    -- | 取消 | TRUE  | '1' | NULL | NULL | 出走取消（返還対象）。入線順位もNULLとする |
    -- | 除外 | TRUE  | '2','3' | NULL | NULL | 発走除外・競走除外。入線順位もNULLとする |
    -- | 降着 | FALSE | '0' | 1 | 4 | 能力は1位相当だが結果は4着。入線順位は1位を保持 |
    -- | 失格 | FALSE | '5' | 1 | NULL | 1位入線だが失格（順位なし）。入線順位は1位を保持 |
    -- | 中止 | FALSE | '4' | NULL | NULL | 競走中止（ゴールせず）。入線順位はNULL |
    -- 
    -- 重要: クエリ時は必ず "AND post_final_position IS NOT NULL" を指定すること。
    -- さもないと、競走中止馬が集計に含まれたり、意図しない順序になるリスクがある。
    -- 詳細は 06-relationships.md の「レース出走状態の遷移とデータ定義」を参照
    post_final_position INTEGER,             -- 確定着順（レース後確定、事後情報）
    -- 同着フラグ: 同着の場合にTRUE。post_final_positionは同着馬すべて同じ値が入るため、順序不定を防ぐために使用
    post_is_dead_heat BOOLEAN DEFAULT FALSE, -- 同着フラグ（レース後確定、事後情報）
    post_dead_heat_type VARCHAR(1),          -- 同着区分（レース後確定、事後情報）
    post_dead_heat_count INTEGER,            -- 同着頭数（レース後確定、事後情報）
    
    -- 走破タイム（事後情報）
    post_time VARCHAR(4),                    -- 走破タイム（分秒、JV-Data元データ保持用、事後情報）
    post_time_sec DECIMAL(5, 1),             -- 走破タイム（秒単位、ML用数値型、例: 97.5秒、事後情報）
    
    -- 着差（事後情報）
    post_margin_cd VARCHAR(3),               -- 着差コード（JV-Data元データ保持用、事後情報）
    post_margin_cd_p VARCHAR(3),             -- +着差コード（JV-Data元データ保持用、事後情報）
    post_margin_cd_pp VARCHAR(3),            -- ++着差コード（JV-Data元データ保持用、事後情報）
    post_margin_length DECIMAL(4, 2),        -- 着差（馬身単位、ML用数値型、例: 0.5馬身、事後情報）
    
    -- コーナー通過順位（事後情報）
    -- JV-Data仕様: (4,5,6,*7) のように「団子状態」や「先頭」を表す記号を含む文字列形式
    -- 分析用には数値のみを抽出したカラムを使用し、再現性確保のために元の文字列も保持する
    post_position_1c INTEGER,                -- 1コーナー順位（数値のみ抽出、レース後確定、事後情報）
    post_position_1c_raw VARCHAR(10),        -- 1コーナー順位（元データ、例: "(4,*7)"、レース後確定、事後情報）
    post_position_2c INTEGER,                -- 2コーナー順位（数値のみ抽出、レース後確定、事後情報）
    post_position_2c_raw VARCHAR(10),        -- 2コーナー順位（元データ、レース後確定、事後情報）
    post_position_3c INTEGER,                -- 3コーナー順位（数値のみ抽出、レース後確定、事後情報）
    post_position_3c_raw VARCHAR(10),        -- 3コーナー順位（元データ、レース後確定、事後情報）
    post_position_4c INTEGER,                -- 4コーナー順位（数値のみ抽出、レース後確定、事後情報）
    post_position_4c_raw VARCHAR(10),        -- 4コーナー順位（元データ、レース後確定、事後情報）
    
    -- 賞金（事後情報）
    post_prize_money INTEGER,                -- 獲得本賞金（レース後確定、事後情報）
    post_added_money INTEGER,                -- 獲得付加賞金（レース後確定、事後情報）
    
    -- ハロンタイム（事後情報）
    post_last_4f_time DECIMAL(4, 1),         -- 後4ハロンタイム（秒単位、レース後確定、事後情報、検索・分析用）
    post_last_3f_time DECIMAL(4, 1),         -- 後3ハロンタイム（秒単位、レース後確定、事後情報、検索・分析用）
    
    -- 1着馬（相手馬）情報（事後情報、JSONB配列）
    post_winner_info JSONB,                  -- 1着馬（相手馬）情報（レース後確定、事後情報）
    post_winner_horse_cd VARCHAR(10),        -- 1着馬（勝ち馬）の血統登録番号（事後情報、分析高速化のためJSONBから切り出し）
    
    -- タイム差（事後情報）
    post_time_diff VARCHAR(4),               -- タイム差（JV-Data元データ保持用、事後情報）
    post_time_diff_sec DECIMAL(4, 1),        -- タイム差（秒単位、ML用数値型、例: 0.3秒、事後情報）
    
    post_record_update_type VARCHAR(1),      -- レコード更新区分（レース後確定、事後情報）
    
    -- ============================================
    -- 機械学習用派生フィールド
    -- ============================================
    -- 注意: interval_daysは上記（行162）で定義済み
    -- 事後情報（レース結果から計算）
    post_speed_figure DECIMAL(5, 1),          -- スピード指数（レース結果から計算、事後情報）
    post_pace_position_4c_ratio DECIMAL(4, 3), -- 4コーナー順位率（順位/出走頭数、0-1、事後情報）
    
    -- メタデータ
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    -- 主キー定義（パーティションキーを含める必要がある）
    PRIMARY KEY (id, race_date),
    
    -- ユニーク制約
    -- パーティショニングの仕様上、パーティションキー(race_date)を主キーおよびユニーク制約に含める必要があるため、
    -- race_idから一意に決まるrace_dateが含まれており冗長だが、これは意図的な設計である。
    CONSTRAINT uk_race_entries_unique UNIQUE (race_id, horse_number, race_date),
    
    -- チェック制約
    CONSTRAINT chk_post_final_position CHECK (post_final_position IS NULL OR (post_final_position >= 1 AND post_final_position <= 18)),
    CONSTRAINT chk_horse_number CHECK (horse_number >= 1 AND horse_number <= 18),
    CONSTRAINT chk_bracket_number CHECK (bracket_number IS NULL OR (bracket_number >= 1 AND bracket_number <= 8)),
    CONSTRAINT chk_impost_weight CHECK (impost_weight IS NULL OR (impost_weight >= 40 AND impost_weight <= 80)),
    CONSTRAINT chk_body_weight CHECK (body_weight IS NULL OR (body_weight >= 300 AND body_weight <= 700))
) PARTITION BY RANGE (race_date);

-- パーティション定義（年単位）
CREATE TABLE race_entries_2023 PARTITION OF race_entries FOR VALUES FROM ('2023-01-01') TO ('2024-01-01');
CREATE TABLE race_entries_2024 PARTITION OF race_entries FOR VALUES FROM ('2024-01-01') TO ('2025-01-01');
CREATE TABLE race_entries_2025 PARTITION OF race_entries FOR VALUES FROM ('2025-01-01') TO ('2026-01-01');
CREATE TABLE race_entries_2026 PARTITION OF race_entries FOR VALUES FROM ('2026-01-01') TO ('2027-01-01');
CREATE TABLE race_entries_default PARTITION OF race_entries DEFAULT;

-- 基本インデックス
CREATE INDEX idx_race_entries_race_id ON race_entries(race_id);
CREATE INDEX idx_race_entries_horse_cd ON race_entries(horse_cd);
CREATE INDEX idx_race_entries_jockey_cd ON race_entries(jockey_cd);
CREATE INDEX idx_race_entries_trainer_cd ON race_entries(trainer_cd);
CREATE INDEX idx_race_entries_race_horse_number ON race_entries(race_id, horse_number);

-- 前走データ取得用インデックス（最重要）
-- 馬の前走データ取得: horse_cd + race_date
CREATE INDEX idx_race_entries_horse_date ON race_entries(horse_cd, race_date DESC);

-- 条件付き過去走検索用（フィルタリング最適化）
-- 「この馬の東京芝2400mでの実績」などを高速に取得する
CREATE INDEX idx_race_entries_history_course ON race_entries(horse_cd, course_cd, track_cd, distance, race_date DESC);
CREATE INDEX idx_race_entries_history_condition ON race_entries(horse_cd, track_condition_cd, race_date DESC);

-- 騎手の前走データ取得: jockey_cd + race_date
CREATE INDEX idx_race_entries_jockey_date ON race_entries(jockey_cd, race_date DESC);
-- 調教師の前走データ取得: trainer_cd + race_date
CREATE INDEX idx_race_entries_trainer_date ON race_entries(trainer_cd, race_date DESC);
-- レース日付ベースの検索
CREATE INDEX idx_race_entries_race_date ON race_entries(race_date);

-- 追加インデックス（分析用）
-- 馬主分析用
CREATE INDEX idx_race_entries_owner_date ON race_entries(owner_cd, race_date DESC);
-- 人気順での検索用
CREATE INDEX idx_race_entries_race_popularity ON race_entries(race_id, popularity);
-- 着順での検索用（レース結果分析）
CREATE INDEX idx_race_entries_race_position ON race_entries(race_id, post_final_position);
-- 日付範囲での統計クエリ用
CREATE INDEX idx_race_entries_date_horse ON race_entries(race_date, horse_cd);
-- マイニング予想順位での検索用
CREATE INDEX idx_race_entries_dm_rank ON race_entries(race_id, dm_rank);
```

---

## 3. race_entries_extra (出走馬追加情報)

使用頻度の低い情報を`race_entries`テーブルから分離し、テーブルスキャン時のI/O効率を向上させる。

**分離したデータ**:

* **厩舎コメント**: 調教師・助手からのコメント

**設計方針**:

* `race_entries`との1対1リレーション（同じ主キー構造）
* 必要な場合のみJOINして取得
* 機械学習で使用する場合はVIEWで結合

```sql
CREATE TABLE race_entries_extra (
    id SERIAL PRIMARY KEY,
    race_id VARCHAR(12) NOT NULL,       -- YYYYKKJJRRNN形式
    horse_number INTEGER NOT NULL,
    
    -- ============================================
    -- 厩舎コメント（事前情報、自然文テキスト）
    -- ============================================
    stable_comment TEXT,                      -- 厩舎コメント（調教師・助手コメント、自然文）
    stable_comment_source VARCHAR(20),        -- コメント出典（'trainer', 'assistant', 'stable'）
    stable_comment_date DATE,                 -- コメント取得日
    
    -- メタデータ
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    -- ユニーク制約（race_entriesと同じ複合キー）
    CONSTRAINT uk_race_entries_extra_unique UNIQUE (race_id, horse_number),
    
    -- 外部キー制約
    FOREIGN KEY (race_id) REFERENCES races(race_id),
    -- race_entriesとの整合性を保証（race_entriesが存在しないとrace_entries_extraを挿入できない）
    FOREIGN KEY (race_id, horse_number) REFERENCES race_entries(race_id, horse_number)
);

-- 基本インデックス
CREATE INDEX idx_race_entries_extra_race_id ON race_entries_extra(race_id);
```

### race_entriesとの結合VIEW

```sql
-- 出走馬情報と追加情報を結合するVIEW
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

### 設計のトレードオフ

| 観点 | 統合設計（旧） | 分離設計（新） |
|-----|--------------|--------------|
| **テーブルスキャン** | 1レコード約2KB | 1レコード約1.2KB（40%削減） |
| **出馬表取得** | 1クエリ | 1クエリ（変更なし） |
| **ML特徴量取得** | 1クエリ | JOINまたはVIEW経由 |
| **データ整合性** | 単一テーブル | 外部キー制約で保証 |
| **INSERT効率** | 1テーブル | 2テーブル（やや低下） |

**推奨**: 出馬表取得（最頻出クエリ）のパフォーマンスを優先し、長文でサイズが大きい厩舎コメントは別テーブルに分離する。マイニング情報は数値データであり機械学習での利用頻度が高いため、`race_entries`本体に統合した。

---

## 4. special_entries (特別登録馬)

JV_TK_TOKUUMA構造体に対応する。出馬表発表前（特別登録段階）の馬情報を管理する。
レースID確定前のデータが含まれる場合があるが、JRA-VAN仕様上はレースIDが割り当てられている。
racesテーブルに存在しないレースIDの場合、ETLプロセスはracesテーブルにスタブを作成し、整合性を維持する。

```sql
CREATE TABLE special_entries (
    race_id VARCHAR(12) NOT NULL,       -- YYYYKKJJRRNN形式（FK to races）
    horse_cd VARCHAR(10) NOT NULL,      -- 血統登録番号
    
    -- 馬情報（スナップショット）
    horse_name VARCHAR(36),             -- 馬名
    horse_sign_cd VARCHAR(2),           -- 馬記号コード（JV-Data: UmaKigoCD）
    sex_cd VARCHAR(1),                  -- 性別コード
    
    -- 調教師情報
    trainer_cd VARCHAR(5),              -- 調教師コード
    trainer_name_abbr VARCHAR(8),       -- 調教師名略称
    trainer_belonging_cd VARCHAR(1),    -- 調教師東西所属コード（1:関東, 2:関西, 3:地方, 4:外国）
    
    -- 登録情報
    burden_weight DECIMAL(3, 1),        -- 負担重量（kg）
    exchange_class_cd VARCHAR(1),       -- 交流区分（JV-Data: Koryu）
    entry_number INTEGER,               -- 連番（JV-Data: Num）
    
    -- メタデータ
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    PRIMARY KEY (race_id, horse_cd),
    FOREIGN KEY (race_id) REFERENCES races(race_id),
    -- horses, trainersへのFKは設定しない（マスタデータ欠損対策）
    CONSTRAINT chk_burden_weight CHECK (burden_weight >= 0)
);

-- インデックス
CREATE INDEX idx_special_entries_race ON special_entries(race_id);
CREATE INDEX idx_special_entries_horse ON special_entries(horse_cd);
```

---

## 5. race_events (レース変更イベントログ)

オッズ変動の要因分析やAI予測のために、レースに関する変更イベント（速報）を時系列で記録する。
「最新値」のみを保持する`races`や`race_entries`とは異なり、すべての変更履歴を保持する。

**情報区分**: **速報情報**（イベントログ）

```sql
CREATE TABLE race_events (
    id SERIAL,
    race_id VARCHAR(12) NOT NULL,       -- YYYYKKJJRRNN形式
    
    -- イベント種別
    -- 'WEATHER' (天候/馬場), 'JOCKEY_CHANGE' (騎手変更),
    -- 'WEIGHT' (馬体重), 'CANCEL' (取消/除外), 'COURSE_CHANGE' (コース/時刻)
    event_type VARCHAR(20) NOT NULL,
    
    -- イベント発生時刻（JRA発表時刻）
    happened_at TIMESTAMP NOT NULL,
    
    -- 詳細データ (JSONB)
    -- イベントごとに異なるデータ構造をここに格納
    payload JSONB NOT NULL,
    
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    -- 主キー (パーティションキーを含む)
    PRIMARY KEY (id, happened_at)
) PARTITION BY RANGE (happened_at);

-- 年単位パーティショニング（管理・削除を容易にするため）
CREATE TABLE race_events_2024 PARTITION OF race_events FOR VALUES FROM ('2024-01-01') TO ('2025-01-01');
CREATE TABLE race_events_2025 PARTITION OF race_events FOR VALUES FROM ('2025-01-01') TO ('2026-01-01');
CREATE TABLE race_events_2026 PARTITION OF race_events FOR VALUES FROM ('2026-01-01') TO ('2027-01-01');
CREATE TABLE race_events_default PARTITION OF race_events DEFAULT;

-- インデックス
CREATE INDEX idx_race_events_search ON race_events(race_id, event_type, happened_at);
```

### イベント種別とペイロード構造

| イベント種別 (`event_type`) | JV-Data | ペイロード (`payload`) 例 | 分析用途 |
| :--- | :--- | :--- | :--- |
| **WEATHER** | JV_WE_WEATHER | `{"weather_cd": "3", "turf_cond": "2", "dirt_cond": "1"}` | 天候変化による特定血統・脚質のオッズ変動分析 |
| **JOCKEY_CHANGE** | JV_JC_INFO | `{"horse_no": 5, "old": "01088", "new": "05339", "weight_old": 540, "weight_new": 540}` | 騎手変更直後の過剰人気・過剰嫌悪の検知（斤量変更含む） |
| **CANCEL** | JV_AV_INFO | `{"horse_no": 3, "reason": "疾病", "type": "出走取消"}` | 有力馬取消による票数の流出先（再投資）分析 |
| **WEIGHT** | JV_WH_BATAIJYU | `[{"horse": 1, "weight": 480, "diff": +2}, ...]` | 馬体重発表（大幅増減）による直前オッズの急変分析 |
| **COURSE_CHANGE** | JV_TC_INFO, JV_CC_INFO | `{"type": "TIME", "old": "1530", "new": "1540"}` | 発走遅延時の入れ込み馬（気性難）のオッズ下落分析 |

**設計方針**:

* **単一テーブル管理**: イベント種類ごとにテーブルを作成せず、JSONBを活用して1つのテーブルに集約することで管理コストを低減。
* **パーティショニング**: 時系列データとして蓄積されるため、年次パーティショニングでパフォーマンスと保守性を確保。

---

## 6. race_entry_snapshots (出走馬スナップショット履歴)

予想AIの学習用に、レース直前の「不完全な状態」とレース確定後の「最終状態」を切り出して保持する。
メインテーブル（`race_entries`）は常に最新値を持つが、リーク防止のためスナップショット履歴を参照して学習データを作成する。

```sql
CREATE TABLE race_entry_snapshots (
    id BIGSERIAL,
    race_id VARCHAR(12) NOT NULL,       -- YYYYKKJJRRNN形式
    horse_number INTEGER NOT NULL,
    
    -- スナップショット区分（学習用の境界定義）
    -- 'pre_race'  : 発走直前（確定前）状態
    -- 'post_race' : レース確定後（成績反映）状態
    snapshot_timing VARCHAR(12) NOT NULL,
    
    -- スナップショット取得時刻（ETLで制御）
    snapshot_time TIMESTAMP NOT NULL,
    
    -- 取得時点の出走馬状態（race_entries行のシリアライズ + 必要なracesフィールド）
    payload JSONB NOT NULL,
    
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    -- 一意性: 同一レース・馬番・区分のスナップショットは1件
    CONSTRAINT uk_race_entry_snapshots UNIQUE (race_id, horse_number, snapshot_timing),
    
    -- 主キー (パーティションキーを含む)
    PRIMARY KEY (id, snapshot_time)
) PARTITION BY RANGE (snapshot_time);

-- 年単位パーティショニング
CREATE TABLE race_entry_snapshots_2024 PARTITION OF race_entry_snapshots FOR VALUES FROM ('2024-01-01') TO ('2025-01-01');
CREATE TABLE race_entry_snapshots_2025 PARTITION OF race_entry_snapshots FOR VALUES FROM ('2025-01-01') TO ('2026-01-01');
CREATE TABLE race_entry_snapshots_2026 PARTITION OF race_entry_snapshots FOR VALUES FROM ('2026-01-01') TO ('2027-01-01');
CREATE TABLE race_entry_snapshots_default PARTITION OF race_entry_snapshots DEFAULT;

-- 検索用インデックス
CREATE INDEX idx_race_entry_snapshots_key ON race_entry_snapshots(race_id, horse_number, snapshot_timing);
CREATE INDEX idx_race_entry_snapshots_time ON race_entry_snapshots(snapshot_time);
```

### 利用方針

* 予測モデルの学習には `snapshot_timing = 'pre_race'` を使用し、確定情報のリークを防ぐ。

* 成績分析・回顧には `snapshot_timing = 'post_race'` を使用し、最終状態を参照する。
