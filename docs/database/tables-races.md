# レース系テーブル定義

本ドキュメントでは、レース系テーブル（レース情報、出走馬情報、レースイベント）の詳細な設計を定義する。事前情報と事後情報を明確に分離し、パーティショニングによる大規模データ対応を実現する。

---

## 目次

- [レース系テーブル定義](#レース系テーブル定義)
  - [目次](#目次)
  - [1. races（レース情報）](#1-racesレース情報)
    - [data_division と monotonic merge](#data_division-と-monotonic-merge)
  - [2. race_entries（出走馬情報）](#2-race_entries出走馬情報)
    - [post_ticket_pools（券種別プール情報）のデータ構造](#post_ticket_pools券種別プール情報のデータ構造)
    - [賞金の単位（post_prize_money 等）](#賞金の単位post_prize_money-等)
    - [race_dateの同期メカニズム](#race_dateの同期メカニズム)
    - [順延レースの管理](#順延レースの管理)
    - [post_winner_info（1着馬(相手馬)情報）のデータ構造](#post_winner_info1着馬相手馬情報のデータ構造)
    - [ゴーストレコード作成トリガー](#ゴーストレコード作成トリガー)
    - [パーティショニング管理](#パーティショニング管理)
    - [入線順位と確定着順の仕様](#入線順位と確定着順の仕様)
  - [3. race_entries_extra（出走馬追加情報）](#3-race_entries_extra出走馬追加情報)
    - [パーティショニング管理](#パーティショニング管理-1)
    - [結合VIEW（未実装）](#結合view未実装)
  - [4. race_events（レース変更イベントログ）](#4-race_eventsレース変更イベントログ)
    - [イベント種別とペイロード構造](#イベント種別とペイロード構造)
  - [5. race_entry_snapshots（出走馬スナップショット履歴）](#5-race_entry_snapshots出走馬スナップショット履歴)
    - [利用方針](#利用方針)

---

## 1. races（レース情報）

JV_RA_RACE構造体（レース詳細フォーマット仕様1272バイト）にフル対応する。事前情報と事後情報の両方を含む。

```sql
CREATE TABLE races (
    race_id VARCHAR(12) PRIMARY KEY,  -- YYYYMMDDJJRR形式（年+月日+場コード+レース番号）

    -- ============================================
    -- 識別・開催情報（RACE_ID / レコードヘッダー）
    -- ============================================
    race_date DATE NOT NULL,           -- レース開催日（KaisaiNengappi）
    year VARCHAR(4) GENERATED ALWAYS AS (LPAD((EXTRACT(YEAR FROM race_date)::INTEGER)::TEXT, 4, '0')) STORED,
    month_day VARCHAR(4) GENERATED ALWAYS AS (LPAD((EXTRACT(MONTH FROM race_date)::INTEGER)::TEXT, 2, '0') || LPAD((EXTRACT(DAY FROM race_date)::INTEGER)::TEXT, 2, '0')) STORED,
    course_cd VARCHAR(2) NOT NULL,     -- 競馬場コード
    round_number VARCHAR(2) NOT NULL,  -- 回次
    day_number VARCHAR(2) NOT NULL,    -- 日次
    race_number INTEGER NOT NULL,     -- レース番号
    data_division VARCHAR(1),              -- データ区分（1:出走馬名表 2:出馬表 3-7:速報〜成績 9:中止 0:削除）
    status VARCHAR(10) DEFAULT 'SCHEDULED', -- レースステータス（SCHEDULED/COMPLETED/CANCELLED）
    postponed_to_date DATE,            -- 順延先の日付（中止レコードにのみ設定）
    original_date DATE,                -- 元の日付（順延先レコードにのみ設定）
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
    race_name_netkeiba VARCHAR(24),    -- netkeiba由来レース名（全角12文字）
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
    start_time_value TIME,             -- 発走時刻（TIME型）。ETL で start_time から変換して投入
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
    post_record_type VARCHAR(1),      -- そのコースの現在のコースレコード区分（参照用）。course_records から投入
    post_record_time VARCHAR(4),      -- そのコースの現在のコースレコードタイム（参照用）。course_records から投入
    post_ticket_pools JSONB,          -- 券種別プール・返還票数（H1/H6 の HyoTotal、単位: 円）

    -- メタデータ
    jv_created_date DATE,                -- JV-Dataデータ作成年月日（yyyymmdd形式）
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT chk_race_status CHECK (status IN ('SCHEDULED', 'COMPLETED', 'CANCELLED')),
    CONSTRAINT chk_race_number CHECK (race_number >= 0 AND race_number <= 99),
    CONSTRAINT chk_grade_cd CHECK (grade_cd IS NULL OR grade_cd IN ('A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'L', ' ')),
    CONSTRAINT chk_grade_cd_before CHECK (grade_cd_before IS NULL OR grade_cd_before IN ('A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'L', ' '))
);
```

**インデックス定義**: `schemas/indexes.sql` を参照。

### data_division と monotonic merge

`data_division` は RA/SE レコードヘッダ（DataKubun）由来である。JRA 中央の典型値は次のとおり。

| 値       | 意味（概要）                   |
| -------- | ------------------------------ |
| `1`      | 出走馬名表                     |
| `2`      | 出馬表                         |
| `3`〜`6` | 速報（レース進行に応じた段階） |
| `7`      | 成績確定                       |
| `9`      | 開催中止                       |
| `0`      | 削除                           |

**区分のダウングレード防止**: JV-Data は確定後に `data_division=2` を再送することがある（土曜日中に `7` まで到達したレースが、土曜夜の翌週向けバッチで `2` として再配信される等）。ETL は UPSERT 時に `effective_division = max(既存, 新規)` を適用し、**既存が `3`〜`7` のとき低区分での上書きを拒否**する。`post_*` 列も同 rank 以上の再送でのみ更新する。

実装: `loaders/data_division.py` → [ETL概要](../etl/README.md) セクション 3.2

**`status` との関係**: `status=COMPLETED` は区分が一時的に `2` に戻っても維持されるが、分析用 VIEW は `data_division IN ('7','6')` でフィルタするため、区分の monotonic 保護が VIEW 整合性に直結する。

---

## 2. race_entries（出走馬情報）

JV_SE_RACE_UMA構造体（馬毎レース情報フォーマット仕様555バイト）にフル対応する。レースごとの出走馬情報を管理する。年単位でパーティショニングを行う。

`data_division` と `post_*` 列の UPSERT ルールは [§1 data_division と monotonic merge](#data_division-と-monotonic-merge) と同一である（SE ヘッダの DataKubun を `races` と同様に merge する）。

```sql
CREATE TABLE race_entries (
    id BIGSERIAL,                         -- 主キー（サロゲート）。パーティションのため race_date と複合
    race_id VARCHAR(12) NOT NULL,         -- レース識別子（YYYYMMDDJJRR形式）。races.race_id を参照
    horse_cd VARCHAR(10) NOT NULL,       -- 血統登録番号。horses.horse_cd を参照
    race_date DATE NOT NULL,             -- パーティションキー（races.race_date から冗長化）
    interval_days INTEGER,               -- 前走からの日数（データロード時に Python で一括計算）
    data_division VARCHAR(1),              -- データ区分（1:出走馬名表 2:出馬表 3-7:速報〜成績 9:中止 0:削除）

    -- 検索用非正規化カラム（races から同期）
    course_cd VARCHAR(2),                -- 競馬場コード（コード表2000）
    track_cd VARCHAR(2),                  -- トラックコード（コード表2009）
    distance INTEGER,                    -- 距離（メートル）
    track_condition_cd VARCHAR(1),       -- 馬場状態コード（コード表2010）

    -- 注意: race_name_*フィールドは冗長化していない
    -- 理由: 出馬表取得時には通常racesテーブルとのJOINが必要であり、
    --       レース名は頻繁に変更されることはないため、冗長化によるメリットが少ない
    --       レース名が必要な場合は、racesテーブルとのJOINで取得する

    -- ============================================
    -- 事前情報
    -- ============================================
    bracket_number INTEGER,             -- 枠番（1～8）
    horse_number INTEGER,               -- 馬番（NULL=枠番・馬番未定の仮登録。確定後に上書き）
    horse_name VARCHAR(36),              -- 馬名（レース時点のスナップショット、全角18文字）
    horse_sex_cd VARCHAR(1),            -- 性別コード（コード表2202）
    horse_age INTEGER,                   -- 馬齢（出走当時の満年齢。2001年以降は満年齢表記）
    breed_cd VARCHAR(1),                 -- 品種コード（コード表2201、horses から冗長化）
    coat_color_cd VARCHAR(2),            -- 毛色コード（コード表2203）
    horse_symbol_cd VARCHAR(2),           -- 馬記号コード（コード表2204）
    region_cd VARCHAR(1),                -- 東西所属コード（コード表2301）

    -- 騎手・調教師情報
    jockey_cd VARCHAR(5),                 -- 騎手コード。jockeys.jockey_cd を参照
    jockey_name VARCHAR(34),             -- 騎手名（スナップショット、jockeys から冗長化）
    jockey_short_name VARCHAR(8),        -- 騎手名略称（全角4文字）
    apprentice_cd VARCHAR(1),            -- 見習コード（▲・☆等、コード表2303）
    apprentice_cd_before VARCHAR(1),     -- 変更前騎手見習コード
    jockey_cd_before VARCHAR(5),        -- 変更前騎手コード（騎手変更時のみ）
    jockey_name_before VARCHAR(34),      -- 変更前騎手名略称
    trainer_cd VARCHAR(5),               -- 調教師コード。trainers.trainer_cd を参照
    trainer_name VARCHAR(34),            -- 調教師名（スナップショット、trainers から冗長化）
    trainer_short_name VARCHAR(8),      -- 調教師名略称（全角4文字）
    owner_cd VARCHAR(6),                 -- 馬主コード。owners.owner_cd を参照
    owner_name VARCHAR(64),              -- 馬主名（法人格無、全角32文字相当）

    -- 装具・負担重量
    clothing_info VARCHAR(60),            -- 服色標示（勝負服の色・模様、レーシングプログラム記載）
    blinker VARCHAR(1),                  -- ブリンカー使用区分（0:未使用 1:使用）
    impost_weight DECIMAL(4, 1),        -- 負担重量（斤量、単位0.5kg。JVは0.1kg単位で受信）
    impost_weight_before DECIMAL(4, 1),  -- 変更前負担重量（変更時のみ）
    body_weight INTEGER,                 -- 馬体重（単位: kg。999:計量不能、000:出走取消）
    weight_diff_sign VARCHAR(1),         -- 馬体重増減符号（+:増加 -:減少 スペース:その他）
    weight_diff INTEGER,                 -- 馬体重増減差（単位: kg。999:計量不能 000:前差なし）

    -- 出走取消・競走除外
    is_cancelled BOOLEAN DEFAULT FALSE,  -- 出走取消フラグ（exception_cd から導出可能）
    exception_cd VARCHAR(1) DEFAULT '0',  -- 異常区分コード（取消・除外・中止・失格、コード表2101）

    -- マイニング情報（DM/TM等、別レコード由来・確定値）
    post_dm_type VARCHAR(1),                  -- マイニング区分（1:前日 2:当日 3:直前）。レース確定後の確定値
    post_dm_time VARCHAR(5),                   -- マイニング予想走破タイム（9分99秒99形式）。レース確定後の確定値
    post_dm_rank INTEGER,                      -- マイニング予想順位（01～18位）。レース確定後の確定値
    post_dm_error_plus VARCHAR(4),             -- マイニング予想誤差(信頼度)＋（99秒99で設定）。レース確定後の確定値
    post_dm_error_minus VARCHAR(4),            -- マイニング予想誤差(信頼度)－（99秒99で設定）。レース確定後の確定値
    running_style_type VARCHAR(1),        -- 今回レース脚質判定（1:逃 2:先 3:差 4:追 0:初期値）

    -- オッズ・人気
    odds DECIMAL(10, 2),                  -- 単勝オッズ（999.9倍。出走取消時は初期値）
    popularity INTEGER,                   -- 単勝人気順（出走取消時は初期値）
    odds_anomaly JSONB,                   -- オッズ異常検知結果（JSONB: type, change_rate_60_30, acceleration 等。詳細は docs/operations/realtime.md §6.3 参照）

    -- ============================================
    -- 事後情報（post_プレフィックス）
    -- ============================================
    post_finish_order INTEGER,           -- 入線順位（失格・降着確定前の順位）
    post_final_position INTEGER,         -- 確定着順（失格・降着時は入線順位と異なる）
    post_is_dead_heat BOOLEAN DEFAULT FALSE, -- 同着の有無（post_dead_heat_type から導出可能）
    post_dead_heat_type VARCHAR(1),       -- 同着区分（0:同着馬なし、1:同着馬あり）
    post_dead_heat_count INTEGER,         -- 同着頭数（0:初期値、1:自身以外に同着1頭、2:自身以外に同着2頭）
    post_time VARCHAR(4),                 -- 走破タイム（9分99秒9形式、分秒4桁）
    post_time_sec DECIMAL(5, 1),         -- 走破タイム秒単位（ETL 時に Python で変換して投入）
    post_margin_cd VARCHAR(3),           -- 着差コード（前馬との着差、コード表2102）
    post_margin_plus_cd VARCHAR(3),      -- ＋着差コード（前馬が失格・降着発生時）
    post_margin_plus_plus_cd VARCHAR(3), -- ＋＋着差コード（前馬2頭が失格・降着発生時）
    post_margin_length DECIMAL(4, 2),    -- 着差を馬身単位で表した数値（ETL 時に Python で変換して投入、コード表2102）
    post_position_1c INTEGER,            -- 1コーナー通過時の順位
    post_position_2c INTEGER,            -- 2コーナー通過時の順位
    post_position_3c INTEGER,            -- 3コーナー通過時の順位
    post_position_4c INTEGER,             -- 4コーナー通過時の順位
    post_prize_money DECIMAL(12, 0),     -- 獲得本賞金（単位: 円、億単位対応。JVは百円単位で受信）
    post_prize_money_additional DECIMAL(12, 0), -- 獲得付加賞金（単位: 円。JVは百円単位で受信）
    post_last_3f_time DECIMAL(4, 1),     -- 後3ハロンタイム（秒単位。JVは99.9秒形式で受信）
    post_last_4f_time DECIMAL(4, 1),     -- 後4ハロンタイム（秒単位。JVは99.9秒形式で受信）
    post_winner_horse_cd VARCHAR(10),     -- 1着馬の血統登録番号（post_winner_info の先頭から冗長化）
    post_winner_info JSONB,              -- 1着馬(相手馬)情報（繰返し3回、同着を考慮。血統登録番号・馬名等）
    post_time_diff_sec DECIMAL(4, 1),    -- 1着馬とのタイム差（秒。符号付き。自身1着時は2着馬との差）。未設定等は 999.9（元 9999÷10）が入る場合あり。分析用は v_horse_previous_races で NULL に正規化
    post_record_update_type VARCHAR(1),  -- レコード更新区分（0:初期値、1:基準タイム、2:コースレコード）
    post_speed_figure DECIMAL(5, 1),     -- 簡易スピード指数（派生・データロード時に Python で一括計算、50-ml-features）
    post_speed_figure_nishida DECIMAL(6, 2), -- 西田式スピード指数（外部取得・https://jiro8.sakura.ne.jp/ からスクレイピング）
    post_pace_position_4c_ratio DECIMAL(4, 3), -- 4コーナー順位の相対位置比（派生・データロード時に Python で一括計算、ML用）

    -- メタデータ
    jv_created_date DATE,                                            -- JV-Dataデータ作成年月日（yyyymmdd形式）
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,  -- レコード作成日時
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,   -- レコード更新日時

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
    CONSTRAINT chk_horse_number CHECK (horse_number IS NULL OR (horse_number >= 1 AND horse_number <= 18)),
    CONSTRAINT chk_bracket_number CHECK (bracket_number IS NULL OR (bracket_number >= 1 AND bracket_number <= 8)),
    CONSTRAINT chk_impost_weight CHECK (impost_weight IS NULL OR (impost_weight >= 40.0 AND impost_weight <= 80.0)),
    CONSTRAINT chk_body_weight CHECK (body_weight IS NULL OR (body_weight >= 300 AND body_weight <= 700)),
    CONSTRAINT chk_post_dead_heat_type CHECK (post_dead_heat_type IS NULL OR post_dead_heat_type IN ('0', '1')),
    CONSTRAINT chk_post_dead_heat_count CHECK (post_dead_heat_count IS NULL OR (post_dead_heat_count >= 0 AND post_dead_heat_count <= 2)),
    CONSTRAINT chk_post_record_update_type CHECK (post_record_update_type IS NULL OR post_record_update_type IN ('0', '1', '2')),
    CONSTRAINT chk_distance CHECK (distance IS NULL OR (distance >= 400 AND distance <= 6000))  -- 芝〜障害（例: 中山障害4250m）を許容
) PARTITION BY RANGE (race_date);

-- パーティション定義（年単位）は [partitions.md](partitions.md) を参照。DDL は schemas/init.sql を正本とする。
```

**インデックス定義**: `schemas/indexes.sql` を参照。特に前走データ取得用インデックス（`idx_race_entries_horse_date`、`idx_race_entries_jockey_date`、`idx_race_entries_trainer_date`、`idx_race_entries_owner_date`）は最重要。

### post_ticket_pools（券種別プール情報）のデータ構造

H1（全賭式票数）と H6（3連単票数）の HyoTotal をマージし、1レースあたり8券種の合計売上・返還票数を JSONB で格納する。JV-Data の単位（百円）を **円** に変換して保存する。

```json
{
  "win": { "total": 12345600, "refund": 0 },
  "place": { "total": 23456700, "refund": 0 },
  "quinella_bracket": { "total": 34567800, "refund": 0 },
  "quinella": { "total": 45678900, "refund": 0 },
  "wide": { "total": 56789000, "refund": 100000 },
  "exacta": { "total": 67890100, "refund": 0 },
  "trio": { "total": 78901200, "refund": 0 },
  "trifecta": { "total": 89012300, "refund": 0 }
}
```

| キー               | 券種   | ソース |
| ------------------ | ------ | ------ |
| `win`              | 単勝   | H1     |
| `place`            | 複勝   | H1     |
| `quinella_bracket` | 枠連   | H1     |
| `quinella`         | 馬連   | H1     |
| `wide`             | ワイド | H1     |
| `exacta`           | 馬単   | H1     |
| `trio`             | 3連複  | H1     |
| `trifecta`         | 3連単  | H6     |

- **total**: 合計売上金額（円）
- **refund**: 返還金額（円）。出走取消等がない場合は 0
- H1 と H6 は別レコードで届くため、JSONB `||` 演算子でマージする

---

### 賞金の単位（post_prize_money 等）

JV-Data の賞金は **百円単位**（本賞金・付加賞金・獲得賞金いずれも）で格納されている。DB には **円単位** で統一して保存する。

| 項目 | JV-Data                                                            | DB（本設計） | ETL 変換      |
| ---- | ------------------------------------------------------------------ | ------------ | ------------- |
| 単位 | 百円                                                               | 円           | 格納時に ×100 |
| 理由 | 他システム・表示・集計との統一。DECIMAL(12,0) で億円まで表現可能。 |              |               |

- **races.post_prize_money**（JSONB）: 着順別本賞金配列。各要素を円で格納する（ETL で百円→円に変換）。
- **race_entries.post_prize_money**: 獲得本賞金（円）。
- **race_entries.post_prize_money_additional**: 獲得付加賞金（円）。

万円で揃える案（百円→万円は ÷100）も可能だが、一般的な金額表現・他システム連携・整数のみで億円まで扱うことを考慮し、**円** を採用する。

**オッズ（odds）**: JV-Data では単勝オッズが **10 倍**の値で格納される。DB には倍率（小数）で保存するため、ETL で **÷10** して格納する（例: 352.1 → 35.21）。

### race_dateの同期メカニズム

`race_entries.race_date`は`races.race_date`から冗長化されたフィールドであり、パーティションキーとして使用されるため、**必須で同期**する必要がある。

**ETL時の同期ルール**:

- `race_entries`挿入時: `race_date`は必ず`races.race_date`から取得して設定する
- 整合性チェック: 日次バッチで`race_entries.race_date`と`races.race_date`の一致を確認する

→ 参照: [../etl/README.md#冗長フィールドの同期ルール](../etl/README.md#冗長フィールドの同期ルール)

### 順延レースの管理

レースが順延（天候不良等による中止→別日開催）された場合、順延元と順延先は**別の`race_id`**として管理する。`race_id`が日付ベース（YYYYMMDDJJRR）であるため、日付が変わればIDも変わる。

- **順延元レース**: `status = 'CANCELLED'`、`postponed_to_date` に順延先の日付を設定
- **順延先レース**: `status = 'SCHEDULED'`（通常通り）、`original_date` に元の日付を設定
- 両者は`course_cd`と`race_number`で対応関係を追跡可能である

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

→ 参照: [indexes.md#10-ginインデックスjsonb](indexes.md#10-ginインデックスjsonb)

### ゴーストレコード作成トリガー

`race_entries`への挿入時、参照先のマスタ（`horses`, `jockeys`, `trainers`, `owners`）が存在しない場合、自動的にゴーストレコード（スタブ）を作成するトリガーが設定されている。

→ 参照: [relationships.md#ゴーストレコードパターン](relationships.md#ゴーストレコードパターン)

### パーティショニング管理

`race_entries`テーブルは年単位でパーティショニングされており、`pg_partman`拡張を使用して自動管理される。

**pg_partman 設定例**:

```sql
SELECT partman.create_parent(
    p_parent_table => 'public.race_entries',
    p_control => 'race_date',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '1986-01-01',
    p_default_table => true,
    p_jobmon => false
);
```

詳細な設定方法とメンテナンス手順については、[パーティション](partitions.md)を参照すること。

### 入線順位と確定着順の仕様

| ケース | is_cancelled | exception_cd | post_finish_order | post_final_position | 状態の解釈                 |
| ------ | ------------ | ------------ | ----------------- | ------------------- | -------------------------- |
| 正常   | FALSE        | '0'          | 1                 | 1                   | 正常に完走                 |
| 取消   | TRUE         | '1'          | NULL              | NULL                | 出走取消（返還対象）       |
| 除外   | TRUE         | '2','3'      | NULL              | NULL                | 発走除外・競走除外         |
| 降着   | FALSE        | '0'          | 1                 | 4                   | 能力は1位相当だが結果は4着 |
| 失格   | FALSE        | '5'          | 1                 | NULL                | 1位入線だが失格            |
| 中止   | FALSE        | '4'          | NULL              | NULL                | 競走中止（ゴールせず）     |

→ 参照: [relationships.md#レース出走状態の遷移](relationships.md#レース出走状態の遷移)

**運用・表示**: 行は削除しない。速報の AV は `realtime` → `apply_av_exception`（[../operations/realtime.md](../operations/realtime.md) §4.3）。管理 UI 出馬表は `exception_cd` `1`〜`3` を既定で非表示（[../admin-ui/README.md](../admin-ui/README.md)）。機械学習の予測対象外は [views.md](views.md) §1・[../development/ml-features.md](../development/ml-features.md)。

---

## 3. race_entries_extra（出走馬追加情報）

使用頻度の低い情報を分離し、テーブルスキャン時のI/O効率を向上させる。`race_entries` と 1:1 対応し、同一の `race_date` パーティション戦略を共有する。

```sql
CREATE TABLE race_entries_extra (
    id SERIAL,                            -- 主キー（サロゲート）。パーティションのため race_date と複合
    race_id VARCHAR(12) NOT NULL,         -- レース識別子（YYYYMMDDJJRR形式）。races.race_id を参照。race_entries と race_id + horse_number で結合
    horse_number INTEGER NOT NULL,       -- 馬番。race_entries と結合するキー
    race_date DATE NOT NULL,             -- パーティションキー（races.race_date から冗長化。race_entries と同一）

    -- 競馬ブック スクレイピング情報
    kb_stable_comment TEXT,              -- 厩舎コメント（競馬ブック。調教コメント等の自由文）
    kb_stable_comment_extracted TEXT,    -- 抽出厩舎コメント（競馬ブック。kb_stable_comment からノイズを除去した抽出コメント）
    kb_stable_comment_source VARCHAR(20),-- 厩舎コメントの出典（競馬ブック。例: 調教映像、記者コメント等）
    kb_discourse_evaluation VARCHAR(20), -- 談話評価（競馬ブック。関係者談話に基づく評価）
    kb_training_brief TEXT,              -- 調教短評（競馬ブック。調教内容の短い評価テキスト）
    kb_training_analysis TEXT,           -- 調教解説（競馬ブック。調教内容の詳細な解説テキスト）

    -- netkeiba スクレイピング情報
    nk_stable_comment TEXT,              -- 厩舎コメント（netkeiba）
    nk_stable_comment_extracted TEXT,    -- 抽出厩舎コメント（netkeiba。nk_stable_comment からノイズを除去した抽出コメント）
    nk_stable_evaluation VARCHAR(20),    -- 厩舎評価（netkeiba。厩舎の評価コード）
    nk_training_brief TEXT,              -- 調教短評（netkeiba。調教内容の短い評価テキスト）
    nk_training_evaluation VARCHAR(20),  -- 調教評価（netkeiba。調教の評価コード）

    -- メタデータ
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,  -- レコード作成日時
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,  -- レコード更新日時

    PRIMARY KEY (id, race_date),
    CONSTRAINT uk_race_entries_extra_unique UNIQUE (race_id, horse_number, race_date),
    FOREIGN KEY (race_id) REFERENCES races(race_id)
) PARTITION BY RANGE (race_date);

-- パーティション定義は [partitions.md](partitions.md) を参照。DDL は schemas/init.sql を正本とする。
```

**インデックス定義**: `schemas/indexes.sql` を参照。

### パーティショニング管理

`race_entries_extra` テーブルは `race_entries` と同一の年単位パーティション（`race_date`）で管理される。`pg_partman` 拡張を使用して自動管理される。

**pg_partman 設定例**:

```sql
SELECT partman.create_parent(
    p_parent_table => 'public.race_entries_extra',
    p_control => 'race_date',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '1986-01-01',
    p_default_table => true,
    p_jobmon => false
);
```

### 結合VIEW（未実装）

以下のビューは設計案であり、`schemas/views.sql` には未定義である。必要に応じて実装する。

```sql
CREATE VIEW v_race_entries_full AS
SELECT
    re.*,
    rex.kb_stable_comment,
    rex.kb_stable_comment_extracted,
    rex.kb_stable_comment_source,
    rex.kb_discourse_evaluation,
    rex.kb_training_brief,
    rex.kb_training_analysis,
    rex.nk_stable_comment,
    rex.nk_stable_comment_extracted,
    rex.nk_stable_evaluation,
    rex.nk_training_brief,
    rex.nk_training_evaluation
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
    event_type VARCHAR(20) NOT NULL,    -- 'WEATHER', 'JOCKEY_CHANGE', 'WEIGHT', 'CANCEL', 'START_TIME_CHANGE', 'COURSE_CHANGE'
    happened_at TIMESTAMP WITH TIME ZONE NOT NULL,
    payload JSONB NOT NULL,

    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,

    PRIMARY KEY (id, happened_at)
) PARTITION BY RANGE (happened_at);

-- パーティション定義は [partitions.md](partitions.md) を参照。DDL は schemas/init.sql を正本とする。
```

**インデックス定義**: `schemas/indexes.sql` を参照。

### イベント種別とペイロード構造

| イベント種別      | JV-Data        | ペイロード例                                                    | 分析用途                       |
| ----------------- | -------------- | --------------------------------------------------------------- | ------------------------------ |
| WEATHER           | JV_WE_WEATHER  | `{"weather_cd": "3", "turf_cond": "2"}`                         | 天候変化によるオッズ変動分析   |
| JOCKEY_CHANGE     | JV_JC_INFO     | `{"horse_no": 5, "old": "01088", "new": "05339"}`               | 騎手変更直後の人気変動検知     |
| CANCEL            | JV_AV_INFO     | `{"horse_no": 3, "reason": "疾病", "type": "出走取消"}`         | 有力馬取消による票数流出先分析 |
| WEIGHT            | JV_WH_BATAIJYU | `[{"horse": 1, "weight": 480, "diff": +2}]`                     | 馬体重発表後のオッズ急変分析   |
| START_TIME_CHANGE | JV_TC_INFO     | `{"old": "1530", "new": "1540"}`                                | 発走遅延時の影響分析           |
| COURSE_CHANGE     | JV_TC_INFO     | `{"type": "COURSE", "distance_before": 2000, "distance": 1800}` | コース変更時の影響分析         |

---

## 5. race_entry_snapshots（出走馬スナップショット履歴）

予想AIの学習用に、レース直前の状態とレース確定後の状態を保持する。

```sql
CREATE TABLE race_entry_snapshots (
    id BIGSERIAL,
    race_id VARCHAR(12) NOT NULL,
    horse_number INTEGER NOT NULL,
    snapshot_timing VARCHAR(12) NOT NULL,  -- 'pre_race', 'post_race'
    snapshot_time TIMESTAMP WITH TIME ZONE NOT NULL,
    payload JSONB NOT NULL,

    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT uk_race_entry_snapshots UNIQUE (race_id, horse_number, snapshot_timing, snapshot_time),
    PRIMARY KEY (id, snapshot_time)
) PARTITION BY RANGE (snapshot_time);

-- パーティション定義は [partitions.md](partitions.md) を参照。DDL は schemas/init.sql を正本とする。
```

**インデックス定義**: `schemas/indexes.sql` を参照。

### 利用方針

- 予測モデルの学習には `snapshot_timing = 'pre_race'` を使用し、確定情報のリークを防ぐ
- 成績分析・回顧には `snapshot_timing = 'post_race'` を使用する
