# マスタテーブル定義

本ドキュメントでは、マスタ系テーブル（コース、馬、騎手、調教師、生産者、馬主、コードマスター）の詳細な設計を定義する。PostgreSQL 18を必須とし、パーティションテーブルに対する外部キー制約の完全サポートを活用する。

---

## 目次

- [マスタテーブル定義](#マスタテーブル定義)
  - [目次](#目次)
  - [1. courses（コース情報）](#1-coursesコース情報)
  - [2. horses（馬情報）](#2-horses馬情報)
    - [名称管理の方針](#名称管理の方針)
    - [テーブル定義](#テーブル定義)
    - [血統データの取得例](#血統データの取得例)
    - [血統データ更新トリガー](#血統データ更新トリガー)
    - [血統データ整合性チェック・修正プロシージャ](#血統データ整合性チェック修正プロシージャ)
  - [3. jockeys（騎手情報）](#3-jockeys騎手情報)
  - [4. jockey\_transfers（騎手所属履歴）](#4-jockey_transfers騎手所属履歴)
  - [5. trainers（調教師情報）](#5-trainers調教師情報)
  - [6. breeders（生産者情報）](#6-breeders生産者情報)
  - [7. owners（馬主情報）](#7-owners馬主情報)
  - [8. code\_masters（コードマスター）](#8-code_mastersコードマスター)
    - [外部キー制約の方針](#外部キー制約の方針)
    - [初期データ投入手順](#初期データ投入手順)
    - [code\_type・使用箇所・JVコード表との対応](#code_type使用箇所jvコード表との対応)
    - [使用例](#使用例)

---

## 1. courses（コース情報）

JV-Data の **COMM**（各種解説情報、レコード種別 CS / JV_CS_COURSE）から競馬場・トラック・距離・改修日・コース説明を取得し、courses に UPSERT する。分析に不可欠なコース物理特性（直線距離・高低差等）は JRA 公式サイト等の外部データで補完する。

→ 参照: [etl-strategy.md#コース情報ETL](etl-strategy.md#コース情報etl)

```sql
CREATE TABLE courses (
    course_cd VARCHAR(2) NOT NULL,       -- 競馬場コード（例: '01'=札幌, '05'=東京）
    track_cd VARCHAR(2) NOT NULL,        -- トラックコード（芝・ダート、内外回り等）
    distance INTEGER NOT NULL,           -- 距離（メートル）
    
    -- コース基本情報（JV-Data COMM / JV_CS_COURSE 由来）
    modification_date DATE,              -- コース改修年月日
    course_description TEXT,             -- コース説明
    
    -- コース物理特性（外部データ/スクレイピングで補完）
    course_name VARCHAR(50),             -- コース名（例: 東京 芝 2400m）
    straight_distance INTEGER,           -- 直線距離（m）
    slope_max DECIMAL(3, 1),             -- 最大高低差（m）
    rotation_direction VARCHAR(10),      -- 回り（'Right', 'Left', 'Straight'）
    full_gate INTEGER,                   -- フルゲート頭数
    
    -- メタデータ
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    PRIMARY KEY (course_cd, track_cd, distance)
);

-- インデックス
CREATE INDEX idx_courses_attributes ON courses(straight_distance);
```

---

## 2. horses（馬情報）

JV_UM_UMA（競走馬マスタ）1609バイトフル対応。馬の基本情報を管理し、**血統データの高速取得**を実現する。3代血統まで完全に非正規化し、JOINなしで血統情報を取得できる設計とする。

### 名称管理の方針

名称変更履歴（History）を保持しない。常に最新の名称のみを管理し、過去のデータを参照する場合も最新の名称を使用する。データ更新時はUPSERT (INSERT ON CONFLICT) を使用して最新状態を維持する。

→ 参照: [key-design.md#名称管理の方針](key-design.md#名称管理の方針)

### テーブル定義

**テーブルサイズの見積もり**:

- **カラム数**: 約80カラム（基本・UMマスタ全項目 + 血統情報 + 取引情報）
- **推定行サイズ**: 約1KB/行（JSONB・VARCHAR考慮）
- **10年運用時の推定行数**: 約80,000行（年間新規登録馬8,000頭 × 10年）
- **推定テーブルサイズ**: 約80MB（データ）+ 約30MB（インデックス）= 約110MB

```sql
CREATE TABLE horses (
    horse_cd VARCHAR(10) PRIMARY KEY,  -- 血統登録番号（KettoNum）
    horse_name VARCHAR(100) NOT NULL,
    horse_name_phonetic VARCHAR(80),       -- 馬名カナ
    horse_name_eng VARCHAR(160),       -- 馬名英字
    
    -- 基本情報（JV_UM_UMA）
    birth_date DATE,                    -- 生年月日
    horse_sex_cd VARCHAR(1),            -- 性別コード
    breed_cd VARCHAR(1),                -- 品種コード
    coat_color_cd VARCHAR(2),           -- 毛色コード
    horse_symbol_cd VARCHAR(2),        -- 馬記号コード（UmaKigoCD）
    belonging_cd VARCHAR(1),            -- 東西所属コード（1:関東, 2:関西, 3:地方, 4:外国）
    status VARCHAR(10),                 -- ステータス（'active':現役, 'retired':引退, 'deceased':死亡, 'deleted':抹消）
    data_kubun VARCHAR(1),              -- データ区分（レコードヘッダ）
    registration_date DATE,             -- 競走馬登録年月日（RegDate）
    deletion_date DATE,                 -- 競走馬抹消年月日（DelDate）
    jra_facility_flag VARCHAR(1),       -- JRA施設在きゅうフラグ（ZaikyuFlag）
    trainer_cd VARCHAR(5),              -- 調教師コード（ChokyosiCode）
    trainer_short_name VARCHAR(8),      -- 調教師名略称（ChokyosiRyakusyo）
    invitation_area VARCHAR(20),        -- 招待地域名（Syotai）
    breeder_cd VARCHAR(5),              -- 生産者コード（breedersテーブル参照）
    breeder_name VARCHAR(72),           -- 生産者名（BreederName）
    birthplace_name VARCHAR(20),        -- 産地名（SanchiName）
    owner_cd VARCHAR(6),                -- 馬主コード（BanusiCode）
    owner_name VARCHAR(64),             -- 馬主名（BanusiName）
    
    -- 賞金累計（単位: 百円）
    total_flat_prize BIGINT,            -- 平地本賞金累計（RuikeiHonsyoHeiti）
    total_steeple_prize BIGINT,         -- 障害本賞金累計（RuikeiHonsyoSyogai）
    total_flat_added_prize BIGINT,     -- 平地付加賞金累計（RuikeiFukaHeichi）
    total_steeple_added_prize BIGINT,  -- 障害付加賞金累計（RuikeiFukaSyogai）
    total_flat_obtained_prize BIGINT,   -- 平地収得賞金累計（RuikeiSyutokuHeichi）
    total_steeple_obtained_prize BIGINT,-- 障害収得賞金累計（RuikeiSyutokuSyogai）
    
    -- 着回数（CHAKUKAISU3_INFO: 1着〜5着+着外の6要素、JSONB配列）
    finish_summary JSONB,                   -- 総合着回数（中央+地方+海外）
    finish_center JSONB,                   -- 中央合計着回数
    finish_count_by_track JSONB,               -- 馬場別着回数（7要素: 芝直・芝右・芝左・ダ直・ダ右・ダ左・障害）
    finish_count_by_condition JSONB,           -- 馬場状態別着回数（12要素）
    finish_count_by_distance JSONB,            -- 距離別着回数（6要素: 芝16下・芝22下・芝22超・ダ16下・ダ22下・ダ22超）
    -- 脚質傾向（中央レースのみ・過去出走の脚質判定回数、JV: 1593, 4×3B）
    running_style_front_count INTEGER,             -- 逃げ回数（running_style_type=1）
    running_style_stalker_count INTEGER,            -- 先行回数（running_style_type=2）
    running_style_closer_count INTEGER,            -- 差し回数（running_style_type=3）
    running_style_finisher_count INTEGER,           -- 追込回数（running_style_type=4）
    race_count INTEGER,                 -- 登録レース数（RaceCount）
    
    -- JV-Data元データ保持用
    breeding_num VARCHAR(10),           -- 繁殖登録番号（Ketto3Info[0].HansyokuNum）
    broodmare_type VARCHAR(1),          -- 繁殖牝馬区分
    import_year VARCHAR(4),             -- 輸入年
    
    -- ============================================
    -- 血統情報（非正規化、高速取得用）
    -- ============================================
    -- 父馬（1代目）
    sire_cd VARCHAR(10),                -- 父馬の血統登録番号
    sire_name VARCHAR(100),             -- 父馬名（非正規化）
    
    -- 母馬（1代目）
    dam_cd VARCHAR(10),                 -- 母馬の血統登録番号
    dam_name VARCHAR(100),              -- 母馬名（非正規化）
    
    -- 父父（2代目）
    sire_sire_cd VARCHAR(10),
    sire_sire_name VARCHAR(100),
    
    -- 父母（2代目）
    sire_dam_cd VARCHAR(10),
    sire_dam_name VARCHAR(100),
    
    -- 母父（2代目）- ブルードメアサイアー
    dam_sire_cd VARCHAR(10),
    dam_sire_name VARCHAR(100),
    
    -- 母母（2代目）
    dam_dam_cd VARCHAR(10),
    dam_dam_name VARCHAR(100),
    
    -- ============================================
    -- 3代血統情報（非正規化）
    -- ============================================
    sire_sire_sire_cd VARCHAR(10),
    sire_sire_sire_name VARCHAR(100),
    sire_sire_dam_cd VARCHAR(10),
    sire_sire_dam_name VARCHAR(100),
    sire_dam_sire_cd VARCHAR(10),
    sire_dam_sire_name VARCHAR(100),
    sire_dam_dam_cd VARCHAR(10),
    sire_dam_dam_name VARCHAR(100),
    dam_sire_sire_cd VARCHAR(10),
    dam_sire_sire_name VARCHAR(100),
    dam_sire_dam_cd VARCHAR(10),
    dam_sire_dam_name VARCHAR(100),
    dam_dam_sire_cd VARCHAR(10),
    dam_dam_sire_name VARCHAR(100),
    dam_dam_dam_cd VARCHAR(10),
    dam_dam_dam_name VARCHAR(100),
    
    -- メタデータ
    is_stub BOOLEAN DEFAULT FALSE,       -- ゴーストレコードフラグ
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    CONSTRAINT chk_horses_status CHECK (status IS NULL OR status IN ('active', 'retired', 'deceased', 'deleted'))
);

-- 基本インデックス
CREATE INDEX idx_horses_name ON horses(horse_name);
CREATE INDEX idx_horses_birth_date ON horses(birth_date);

-- 血統検索用インデックス
CREATE INDEX idx_horses_sire_cd ON horses(sire_cd);
CREATE INDEX idx_horses_dam_cd ON horses(dam_cd);
CREATE INDEX idx_horses_dam_sire_cd ON horses(dam_sire_cd);  -- BMS検索用

-- 生産者検索用インデックス
CREATE INDEX idx_horses_breeder_cd ON horses(breeder_cd);

-- JV-Data取り込み用
CREATE INDEX idx_horses_breeding_num ON horses(breeding_num);

-- ゴースト検知用インデックス
CREATE INDEX idx_horses_stub ON horses(is_stub) WHERE is_stub = TRUE;
```

### 血統データの取得例

3代血統まで非正規化されているため、JOINなしで血統情報を取得できる。

```sql
SELECT 
    horse_cd, horse_name,
    sire_cd, sire_name,
    dam_cd, dam_name,
    dam_sire_cd, dam_sire_name,
    sire_sire_cd, sire_sire_name,
    sire_dam_cd, sire_dam_name,
    dam_dam_cd, dam_dam_name
FROM horses
WHERE horse_cd = '1234567890';
```

### 血統データ更新トリガー

親馬の馬名が更新された場合、子馬の血統情報を自動的に更新するトリガーを実装する。

```sql
CREATE OR REPLACE FUNCTION update_descendant_pedigree()
RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND (OLD.horse_name IS DISTINCT FROM NEW.horse_name) THEN
        -- 1代目（直接の子）
        UPDATE horses SET sire_name = NEW.horse_name WHERE sire_cd = NEW.horse_cd;
        UPDATE horses SET dam_name = NEW.horse_name WHERE dam_cd = NEW.horse_cd;
        
        -- 2代目（孫）
        UPDATE horses SET sire_sire_name = NEW.horse_name WHERE sire_sire_cd = NEW.horse_cd;
        UPDATE horses SET sire_dam_name = NEW.horse_name WHERE sire_dam_cd = NEW.horse_cd;
        UPDATE horses SET dam_sire_name = NEW.horse_name WHERE dam_sire_cd = NEW.horse_cd;
        UPDATE horses SET dam_dam_name = NEW.horse_name WHERE dam_dam_cd = NEW.horse_cd;
        
        -- 3代目（曾孫）
        UPDATE horses SET sire_sire_sire_name = NEW.horse_name WHERE sire_sire_sire_cd = NEW.horse_cd;
        UPDATE horses SET sire_sire_dam_name = NEW.horse_name WHERE sire_sire_dam_cd = NEW.horse_cd;
        UPDATE horses SET sire_dam_sire_name = NEW.horse_name WHERE sire_dam_sire_cd = NEW.horse_cd;
        UPDATE horses SET sire_dam_dam_name = NEW.horse_name WHERE sire_dam_dam_cd = NEW.horse_cd;
        UPDATE horses SET dam_sire_sire_name = NEW.horse_name WHERE dam_sire_sire_cd = NEW.horse_cd;
        UPDATE horses SET dam_sire_dam_name = NEW.horse_name WHERE dam_sire_dam_cd = NEW.horse_cd;
        UPDATE horses SET dam_dam_sire_name = NEW.horse_name WHERE dam_dam_sire_cd = NEW.horse_cd;
        UPDATE horses SET dam_dam_dam_name = NEW.horse_name WHERE dam_dam_dam_cd = NEW.horse_cd;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_update_descendant_pedigree
AFTER UPDATE ON horses
FOR EACH ROW
WHEN (OLD.horse_name IS DISTINCT FROM NEW.horse_name)
EXECUTE FUNCTION update_descendant_pedigree();
```

### 血統データ整合性チェック・修正プロシージャ

```sql
CREATE OR REPLACE PROCEDURE check_and_fix_pedigree_consistency()
LANGUAGE plpgsql AS $$
DECLARE
    inconsistency_count INTEGER;
BEGIN
    -- 父馬名の不整合を検出・修正
    UPDATE horses child
    SET sire_name = parent.horse_name
    FROM horses parent
    WHERE child.sire_cd = parent.horse_cd
      AND child.sire_name IS DISTINCT FROM parent.horse_name
      AND child.sire_cd IS NOT NULL;
    
    GET DIAGNOSTICS inconsistency_count = ROW_COUNT;
    RAISE NOTICE 'Fixed % sire_name inconsistencies', inconsistency_count;
    
    -- 母馬名の不整合を検出・修正
    UPDATE horses child
    SET dam_name = parent.horse_name
    FROM horses parent
    WHERE child.dam_cd = parent.horse_cd
      AND child.dam_name IS DISTINCT FROM parent.horse_name
      AND child.dam_cd IS NOT NULL;
    
    GET DIAGNOSTICS inconsistency_count = ROW_COUNT;
    RAISE NOTICE 'Fixed % dam_name inconsistencies', inconsistency_count;
    
    -- 統計情報の更新
    ANALYZE horses;
    
    RAISE NOTICE 'Pedigree consistency check completed at %', NOW();
END;
$$;
```

---

## 3. jockeys（騎手情報）

JV_KS_KISYU（騎手マスタ）4173バイトフル対応。騎手の基本情報に加え、初騎乗・初勝利・最近重賞勝利・本年・前年・累計成績をJSONBで保持する。

```sql
CREATE TABLE jockeys (
    jockey_cd VARCHAR(5) PRIMARY KEY,    -- 騎手コード
    jockey_name VARCHAR(34) NOT NULL,    -- 騎手名漢字
    jockey_name_phonetic VARCHAR(30),        -- 騎手名半角カナ
    jockey_name_eng VARCHAR(80),         -- 騎手名欧字
    jockey_short_name VARCHAR(8),        -- 騎手名略称
    
    -- 基本情報
    birth_date DATE,                     -- 生年月日
    gender_cd VARCHAR(1),                -- 性別区分
    license_cd VARCHAR(1),               -- 騎乗資格コード
    apprentice_cd VARCHAR(1),            -- 見習コード
    region_cd VARCHAR(1),                -- 東西所属コード
    belonging_cd VARCHAR(1),             -- 所属コード（1:関東, 2:関西, 3:地方, 4:外国）
    invitation_area VARCHAR(20),         -- 招待地域名
    
    -- 所属情報
    trainer_cd VARCHAR(5),               -- 所属調教師コード
    trainer_short_name VARCHAR(8),       -- 所属調教師名略称
    
    -- 免許情報
    issue_date DATE,                     -- 騎手免許交付年月日
    deletion_date DATE,                  -- 騎手免許抹消年月日
    deletion_type VARCHAR(1),            -- 抹消区分
    
    -- 騎手マスタフル仕様（JV_KS_KISYU 4173バイト）
    record_type VARCHAR(1),             -- データ区分（レコードヘッダ DataKubun）
    license_history JSONB,                   -- 初騎乗情報（2件: 平地・障害 HATUKIJYO_INFO）
    race_debut_history JSONB,                    -- 初勝利情報（2件: 平地・障害 HATUSYORI_INFO）
    recent_results JSONB,                 -- 最近重賞勝利情報（3件 SAIKIN_JYUSYO_INFO）
    current_season_record JSONB,                    -- 本年成績（HON_ZEN_RUIKEISEI_INFO 1件目）
    prior_season_record JSONB,                    -- 前年成績（HON_ZEN_RUIKEISEI_INFO 2件目）
    career_record JSONB,                        -- 累計成績（HON_ZEN_RUIKEISEI_INFO 3件目）
    
    -- メタデータ
    is_stub BOOLEAN DEFAULT FALSE,       -- ゴーストレコードフラグ
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 基本インデックス
CREATE INDEX idx_jockeys_name ON jockeys(jockey_name);
CREATE INDEX idx_jockeys_trainer_cd ON jockeys(trainer_cd);
CREATE INDEX idx_jockeys_birth_date ON jockeys(birth_date);
CREATE INDEX idx_jockeys_stub ON jockeys(is_stub) WHERE is_stub = TRUE;
```

---

## 4. jockey_transfers（騎手所属履歴）

騎手の所属変更（フリー転向、所属厩舎変更）の履歴を管理する。

```sql
CREATE TABLE jockey_transfers (
    id SERIAL PRIMARY KEY,
    jockey_cd VARCHAR(5) NOT NULL,       -- 騎手コード
    
    -- 所属区分・フリー（コード表2301 東西所属コード）
    belonging_cd VARCHAR(1),              -- 所属区分（0:下記以外 1:美浦 2:栗東 3:地方招待 4:外国招待）
    is_free BOOLEAN DEFAULT FALSE,        -- フリーフラグ（所属厩舎なし＝フリー騎手の期間）
    
    -- 所属厩舎情報（is_free=TRUE のとき trainer_cd は NULL または '00000'）
    trainer_cd VARCHAR(5),               -- 所属調教師コード
    trainer_name VARCHAR(34),            -- 所属調教師名（スナップショット）
    
    -- 期間
    start_date DATE NOT NULL,            -- 所属開始日
    end_date DATE,                       -- 所属終了日（NULLは現在も所属）
    
    -- メタデータ
    reason VARCHAR(100),                 -- 変更理由
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    FOREIGN KEY (jockey_cd) REFERENCES jockeys(jockey_cd)
);

-- インデックス
CREATE INDEX idx_jockey_transfers_jockey_cd ON jockey_transfers(jockey_cd, start_date);
CREATE INDEX idx_jockey_transfers_trainer_cd ON jockey_transfers(trainer_cd);
CREATE INDEX idx_jockey_transfers_belonging_cd ON jockey_transfers(belonging_cd);
CREATE INDEX idx_jockey_transfers_is_free ON jockey_transfers(is_free) WHERE is_free = TRUE;
```

---

## 5. trainers（調教師情報）

JV_CH_CHOKYOSI（調教師マスタ）構造体に対応する。調教師の基本情報・免許情報・最近重賞勝利・本年・前年・累計成績を管理する。構造体のフィールド・オフセット・長さは `JVData_Struct.cs`（3862バイト）に準拠する。

**調教師の所属厩舎変更履歴について**:

- **方針**: 調教師の所属厩舎変更履歴は**対応しない**
- **理由**:
  - 調教師の移籍は極めて稀である（騎手と比較して）
  - 所属厩舎の変更は、調教師の成績に大きな影響を与えない
  - データ取得の複雑さと、実用性のバランスを考慮し、対応しないことを決定

```sql
CREATE TABLE trainers (
    trainer_cd VARCHAR(5) PRIMARY KEY,    -- 調教師コード
    trainer_name VARCHAR(34) NOT NULL,    -- 調教師名漢字
    trainer_name_phonetic VARCHAR(30),        -- 調教師名半角カナ
    trainer_name_eng VARCHAR(80),         -- 調教師名欧字
    trainer_short_name VARCHAR(8),        -- 調教師名略称
    
    -- 基本情報
    birth_date DATE,                      -- 生年月日
    gender_cd VARCHAR(1),                 -- 性別コード（位置194 SexCD）
    region_cd VARCHAR(1),                 -- 東西所属コード（位置195 TozaiCD）
    belonging_cd VARCHAR(1),              -- 所属コード（位置195 TozaiCD、1:関東, 2:関西, 3:地方, 4:外国）
    invitation_area VARCHAR(20),          -- 招待地区（位置196 Syotai）
    
    -- 免許情報
    issue_date DATE,                      -- 調教師免許交付年月日
    deletion_date DATE,                   -- 調教師免許抹消年月日
    deletion_type VARCHAR(1),             -- 抹消区分
    
    -- 拡張（CH 3862バイトフル）
    data_kubun VARCHAR(1),                -- データ区分（ヘッダ）
    recent_results JSONB,                  -- 最近重賞勝利 SAIKIN_JYUSYO_INFO×3（位置216、各163B）
    current_season_record JSONB,                     -- 本年成績 HON_ZEN_RUIKEISEI_INFO（位置705、1052B）
    prior_season_record JSONB,                     -- 前年成績 HON_ZEN_RUIKEISEI_INFO（位置1757、1052B）
    career_record JSONB,                         -- 累計成績 HON_ZEN_RUIKEISEI_INFO（位置2809、1052B）
    
    -- メタデータ
    is_stub BOOLEAN DEFAULT FALSE,        -- ゴーストレコードフラグ
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 基本インデックス
CREATE INDEX idx_trainers_name ON trainers(trainer_name);
CREATE INDEX idx_trainers_region_cd ON trainers(region_cd);
CREATE INDEX idx_trainers_stub ON trainers(is_stub) WHERE is_stub = TRUE;
```

---

## 6. breeders（生産者情報）

JV_BR_BREEDER構造体に対応する。生産者の基本情報および本年・累計成績情報を管理する。構造体のフィールド・オフセット・長さは `JVData_Struct.cs`（BreederCode 12/8、BreederName_Co 20/72、BreederName 92/72、BreederNameKana 164/72、BreederNameEng 236/168、Address 404/20、HonRuikei 424+60×i/60）に準拠する。

**名称の扱い**: Current Master Policy に従い、表示用には `breeder_name`（法人格無）を推奨する。法人格有は `breeder_name_co` に格納する。

**current_season_record / career_record**: 1段ネストなし。本年成績（SEI_RUIKEI_INFO 1件目、JV: 424, 60B）を `current_season_record`、累計成績（2件目、JV: 484, 60B）を `career_record` に各1件の JSONB で保持する。各オブジェクトは `set_year`（設定年4）、`finish_count`（着回数6要素の配列）、`main_prize_total`（本賞金合計10）、`additional_prize_total`（付加賞金合計10）をこの順で持つ。

```sql
CREATE TABLE breeders (
    breeder_cd VARCHAR(5) PRIMARY KEY,    -- 生産者コード（JV: 12, 8バイト）
    
    -- 名称（JV_BR_BREEDER）
    breeder_name_co VARCHAR(72),           -- 生産者名(法人格有)（JV: 20, 72バイト）
    breeder_name VARCHAR(72) NOT NULL,    -- 生産者名(法人格無)（JV: 92, 72バイト）
    breeder_name_phonetic VARCHAR(72),        -- 生産者名半角カナ（JV: 164, 72バイト）
    breeder_name_eng VARCHAR(168),        -- 生産者名欧字（JV: 236, 168バイト）
    
    -- 住所・成績（1段ネストなし）
    address VARCHAR(20),                   -- 生産者住所自治省名（JV: 404, 20バイト）
    current_season_record JSONB,                      -- 本年成績 SEI_RUIKEI_INFO 1件目（JV: 424, 60B）
    career_record JSONB,                          -- 累計成績 SEI_RUIKEI_INFO 2件目（JV: 484, 60B）
    
    -- メタデータ
    is_stub BOOLEAN DEFAULT FALSE,        -- ゴーストレコードフラグ
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 基本インデックス
CREATE INDEX idx_breeders_name ON breeders(breeder_name);
CREATE INDEX idx_breeders_name_phonetic ON breeders(breeder_name_phonetic);
CREATE INDEX idx_breeders_stub ON breeders(is_stub) WHERE is_stub = TRUE;

-- 成績検索用（必要に応じて GIN を追加）
-- CREATE INDEX idx_breeders_current_season_record ON breeders USING GIN (current_season_record);
```

---

## 7. owners（馬主情報）

JV_BN_BANUSI（馬主マスタ）構造体に対応する。馬主の基本情報および本年・累計成績を管理する。構造体のフィールド・オフセット・長さは `JVData_Struct.cs` SetDataB（477バイト）に準拠する。

**名称の扱い**: Current Master Policy に従い、表示用には `owner_name`（法人格無）を推奨する。法人格有は `owner_name_co` に格納する。

**current_season_record / career_record**: 1段ネストなし。本年成績（SEI_RUIKEI_INFO 1件目、JV: 356, 60B）を `current_season_record`、累計成績（2件目、JV: 416, 60B）を `career_record` に各1件の JSONB で保持する。各オブジェクトは breeders と同様に `set_year`, `finish_count`, `main_prize_total`, `additional_prize_total` をこの順で持つ。

```sql
CREATE TABLE owners (
    owner_cd VARCHAR(6) PRIMARY KEY,     -- 馬主コード（JV: 12, 6）
    owner_name VARCHAR(64) NOT NULL,     -- 馬主名(法人格無)（JV: 82, 64）
    owner_name_co VARCHAR(64),           -- 馬主名(法人格有)（JV: 18, 64）
    owner_name_kana VARCHAR(50),         -- 馬主名半角カナ（JV: 146, 50）
    owner_name_eng VARCHAR(100),         -- 馬主名欧字（JV: 196, 100）
    racing_colors VARCHAR(60),           -- 服色標示（JV: 296, 60）
    current_season_record JSONB,                     -- 本年成績 SEI_RUIKEI_INFO 1件目（JV: 356, 60B）
    career_record JSONB,                        -- 累計成績 SEI_RUIKEI_INFO 2件目（JV: 416, 60B）
    
    -- メタデータ
    is_stub BOOLEAN DEFAULT FALSE,        -- ゴーストレコードフラグ
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 基本インデックス
CREATE INDEX idx_owners_name ON owners(owner_name);
CREATE INDEX idx_owners_stub ON owners(is_stub) WHERE is_stub = TRUE;
```

---

## 8. code_masters（コードマスター）

JV-Dataで使用される各種コード値の意味を管理するマスターテーブルである。

**コードの意味・使用箇所・値の一覧の一元参照**: [code-reference.md](code-reference.md) を参照すること。各コード種別（code_type）の説明、JV-Data 仕様書（CSV）との対応、およびどのテーブル・どのカラムで使われるかはすべて同ドキュメントに集約している。

### 外部キー制約の方針

トランザクションテーブル（races, race_entries等）からの外部キー制約（FK）は設定しない。速報系・訂正系のETLで未知コードや追加コードが出現してもロードを継続するため（Fail-Soft設計）である。

→ 参照: [key-design.md#コード値管理ポリシー](key-design.md#コード値管理ポリシー)

```sql
CREATE TABLE code_masters (
    code_type VARCHAR(30) NOT NULL,       -- コード種別
    code_value VARCHAR(10) NOT NULL,      -- コード値
    code_name VARCHAR(100) NOT NULL,      -- コード名（日本語）
    code_name_eng VARCHAR(100),           -- コード名（英語）
    display_order INTEGER,                -- 表示順
    
    -- メタデータ
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    PRIMARY KEY (code_type, code_value)
);

-- 検索用インデックス
CREATE INDEX idx_code_masters_type ON code_masters(code_type);
CREATE INDEX idx_code_masters_order ON code_masters(code_type, display_order);
```

### 初期データ投入手順

`code_masters`テーブルへの初期データ投入は、**JV-Data仕様書（`materials/JVData_Specifications_code.csv`）を正本**として行う。コード種別ごとの説明・使用箇所・値の対応は [code-reference.md](code-reference.md) を参照すること。

**投入手順**:

1. **コードリファレンスの確認**: [code-reference.md](code-reference.md) で code_type と JV コード表番号の対応を確認
2. **CSV の確認**: `docs/database/materials/JVData_Specifications_code.csv` で該当コード表の値を確認
3. **SQLスクリプトの生成**: CSV から INSERT 文を生成（手動またはスクリプト）。推奨: スクリプトで一括生成
4. **データ投入**: 生成したSQLスクリプトを実行

**自動生成スクリプト例（Python）**:

```python
import csv

def generate_code_masters_sql(csv_path: str) -> str:
    """JVData_Specifications_code.csvからcode_mastersテーブルへのINSERT文を生成"""
    sql_statements = []
    
    with open(csv_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            code_type = row['code_type']  # 例: 'grade_cd'
            code_value = row['code_value']
            code_name = row['code_name']
            code_name_eng = row.get('code_name_eng', '')
            display_order = row.get('display_order', '99')
            
            sql = f"""
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order)
VALUES ('{code_type}', '{code_value}', '{code_name}', '{code_name_eng}', {display_order})
ON CONFLICT (code_type, code_value) DO UPDATE
SET code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;
"""
            sql_statements.append(sql)
    
    return '\n'.join(sql_statements)
```

**手動投入例**:

```sql
-- グレードコード（JV-Data コード表 2003.グレードコード）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('grade_cd', 'A', 'G1（平地競走）', 'Grade 1 (Flat)', 1),
('grade_cd', 'B', 'G2（平地競走）', 'Grade 2 (Flat)', 2),
('grade_cd', 'C', 'G3（平地競走）', 'Grade 3 (Flat)', 3),
('grade_cd', 'D', 'グレードのない重賞', 'Graded Stakes (Non-Graded)', 4),
('grade_cd', 'E', '重賞以外の特別競走', 'Listed (Non-Graded Stakes)', 5),
('grade_cd', 'F', 'J･G1（障害競走）', 'J-G1 (Steeple)', 6),
('grade_cd', 'G', 'J･G2（障害競走）', 'J-G2 (Steeple)', 7),
('grade_cd', 'H', 'J･G3（障害競走）', 'J-G3 (Steeple)', 8),
('grade_cd', 'L', 'L（リステッド）', 'Listed (L)', 9),
('grade_cd', ' ', '一般競走 または未設定', 'Maiden/Allowance or Not Set', 99);

-- 天候コード
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('weather_cd', '1', '晴', 'Fine', 1),
('weather_cd', '2', '曇', 'Cloudy', 2),
('weather_cd', '3', '雨', 'Rainy', 3),
('weather_cd', '4', '小雨', 'Light Rain', 4),
('weather_cd', '5', '雪', 'Snow', 5),
('weather_cd', '6', '小雪', 'Light Snow', 6);

-- 馬場状態コード
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('track_condition_cd', '1', '良', 'Good', 1),
('track_condition_cd', '2', '稍重', 'Yielding', 2),
('track_condition_cd', '3', '重', 'Soft', 3),
('track_condition_cd', '4', '不良', 'Heavy', 4);

-- 異常区分コード
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('exception_cd', '0', '異常なし', 'No Exception', 1),
('exception_cd', '1', '出走取消', 'Scratched', 2),
('exception_cd', '2', '発走除外', 'Excluded at Start', 3),
('exception_cd', '3', '競走除外', 'Excluded from Race', 4),
('exception_cd', '4', '競走中止', 'Did Not Finish', 5),
('exception_cd', '5', '失格', 'Disqualified', 6),
('exception_cd', '6', '落馬再騎乗', 'Fell and Remounted', 7);

-- 重量種別コード
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('weight_class_cd', '1', '定量', 'Set Weight', 1),
('weight_class_cd', '2', '別定', 'Weight for Age', 2),
('weight_class_cd', '3', '馬齢', 'Age Weight', 3),
('weight_class_cd', '4', 'ハンデ', 'Handicap', 4);

-- 脚質コード
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('running_style_type', '1', '逃げ', 'Front Runner', 1),
('running_style_type', '2', '先行', 'Stalker', 2),
('running_style_type', '3', '差し', 'Closer', 3),
('running_style_type', '4', '追込', 'Deep Closer', 4),
('running_style_type', '5', '自在', 'Versatile', 5);

-- 競馬場コード（中央）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('course_cd', '01', '札幌競馬場', 'SAPPORO', 1),
('course_cd', '02', '函館競馬場', 'HAKODATE', 2),
('course_cd', '03', '福島競馬場', 'FUKUSHIMA', 3),
('course_cd', '04', '新潟競馬場', 'NIIGATA', 4),
('course_cd', '05', '東京競馬場', 'TOKYO', 5),
('course_cd', '06', '中山競馬場', 'NAKAYAMA', 6),
('course_cd', '07', '中京競馬場', 'CHUKYO', 7),
('course_cd', '08', '京都競馬場', 'KYOTO', 8),
('course_cd', '09', '阪神競馬場', 'HANSHIN', 9),
('course_cd', '10', '小倉競馬場', 'KOKURA', 10);

-- トラックコード（主要な値のみ、JV-Data仕様書2009参照）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('track_cd', '10', '平地　芝　直線', 'Turf Str.', 1),
('track_cd', '11', '平地　芝　左回り', 'Turf', 2),
('track_cd', '12', '平地　芝　左回り　外回り', 'Turf', 3),
('track_cd', '20', '平地　ダート　直線', 'Dirt Str.', 10),
('track_cd', '21', '平地　ダート　左回り', 'Dirt', 11),
('track_cd', '30', '障害', 'Steeplechase', 20);

-- 競走記号コード（主要な値のみ、JV-Data仕様書2006参照）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('qualification_cd', '000', '記号なし', 'No Mark', 1),
('qualification_cd', '001', '(指定)', 'DSN', 2),
('qualification_cd', '003', '[指定]', 'DES', 3),
('qualification_cd', '004', '(特指)', 'SD', 4),
('qualification_cd', '020', '牝', 'F&M', 5),
('qualification_cd', '030', '牡・セン', 'C･G', 6),
('qualification_cd', '040', '牡・牝', 'C･F', 7);

-- 競走条件コード（主要な値のみ、JV-Data仕様書2007参照）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('race_class_cd', '000', '未設定', 'Not Set', 99),
('race_class_cd', '001', '１００万円以下', '1,000,000 & LESS', 1),
('race_class_cd', '002', '２００万円以下', '2,000,000 & LESS', 2),
('race_class_cd', '003', '３００万円以下', '3,000,000 & LESS', 3),
('race_class_cd', '005', '５００万円以下　１勝クラス', '5,000,000 & LESS 1 Win Class', 5);

-- 着差コード（主要な値のみ、JV-Data仕様書2102参照）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('post_margin_cd', '___', '未設定', 'Not Set', 99),
('post_margin_cd', '_12', '1/2馬身', '1/2', 1),
('post_margin_cd', '_34', '3/4馬身', '3/4', 2),
('post_margin_cd', '1__', '１馬身', '１', 3),
('post_margin_cd', '112', '１1/2馬身', '１1/2', 4),
('post_margin_cd', '114', '１1/4馬身', '１1/4', 5),
('post_margin_cd', '2__', '２馬身', '２', 6),
('post_margin_cd', '3__', '３馬身', '３', 7),
('post_margin_cd', '4__', '４馬身', '４', 8),
('post_margin_cd', '5__', '５馬身', '５', 9);

-- 品種コード（JV-Data仕様書2201参照）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('breed_cd', '0', '未設定', 'Not Set', 99),
('breed_cd', '1', 'サラブレッド', 'Thoroughbred', 1),
('breed_cd', '2', 'サラブレッド系種', 'Thoroughbred Type', 2),
('breed_cd', '5', 'アングロアラブ', 'Anglo-Arabian', 5),
('breed_cd', '6', 'アラブ系種', 'Arabian Type', 6),
('breed_cd', '7', 'アラブ', 'Arabian', 7);

-- 性別コード（JV-Data仕様書2202参照、馬の性別コード）
-- 注意: code_typeはhorse_sex_cdに統一（horses.horse_sex_cdとrace_entries.horse_sex_cdで使用）
-- 注意: 以下は主要なコード値のみ。全コード値は`materials/JVData_Specifications_code.csv`からの自動生成スクリプトで投入すること。
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('horse_sex_cd', '0', '未設定', 'Not Set', 99),
('horse_sex_cd', '1', '牡馬', 'Colt/Stallion', 1),
('horse_sex_cd', '2', '牝馬', 'Filly/Mare', 2),
('horse_sex_cd', '3', 'セン馬', 'Gelding', 3);

-- 毛色コード（主要な値のみ、JV-Data仕様書2203参照）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('coat_color_cd', '00', '未設定', 'Not Set', 99),
('coat_color_cd', '01', '栗毛', 'chestnut', 1),
('coat_color_cd', '02', '栃栗毛', 'dark chestnut', 2),
('coat_color_cd', '03', '鹿毛', 'bay', 3),
('coat_color_cd', '04', '黒鹿毛', 'dark bay', 4),
('coat_color_cd', '05', '青鹿毛', 'brown', 5),
('coat_color_cd', '06', '青毛', 'black', 6),
('coat_color_cd', '07', '芦毛', 'grey', 7),
('coat_color_cd', '08', '白毛', 'white', 8);

-- 馬記号コード（主要な値のみ、JV-Data仕様書2204参照）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('horse_sign_cd', '00', '下記以外', 'Other', 99),
('horse_sign_cd', '01', '(抽)', '(S)', 1),
('horse_sign_cd', '02', '[抽]', '[S]', 2),
('horse_sign_cd', '03', '(父)', '(D)', 3),
('horse_sign_cd', '04', '(市)', '(A)', 4),
('horse_sign_cd', '05', '(地)', '(R)', 5),
('horse_sign_cd', '06', '(外)', '(F)', 6);

-- 東西所属コード（JV-Data仕様書2301参照）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('belonging_cd', '0', '下記以外', 'Other', 99),
('belonging_cd', '1', '関東', 'JRA East', 1),
('belonging_cd', '2', '関西', 'JRA West', 2),
('belonging_cd', '3', '地方招待', 'NAR Invitation', 3),
('belonging_cd', '4', '外国招待', 'Overseas Invitation', 4);

-- 騎乗資格コード（JV-Data仕様書2302参照）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('license_cd', '0', '資格なし', 'No License', 99),
('license_cd', '1', '平・障', 'Flat & Jump', 1),
('license_cd', '2', '平地', 'Flat', 2),
('license_cd', '3', '障害', 'Jump', 3);

-- 騎手見習コード（JV-Data仕様書2303参照）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('apprentice_cd', '0', '下記以外', 'Other', 99),
('apprentice_cd', '1', '☆', '☆ (1Kg減)', 1),
('apprentice_cd', '2', '△', '△ (2Kg減)', 2),
('apprentice_cd', '3', '▲', '▲ (3Kg減)', 3);
```

**注意**: 上記のコード値は主要な値のみを記載している。コードの意味・使用箇所・全値の参照先は [code-reference.md](code-reference.md) を、値の一次情報は JV-Data仕様書（`materials/JVData_Specifications_code.csv`）を参照し、必要に応じて追加すること。

### code_type・使用箇所・JVコード表との対応

code_type とフィールド名の対応、JV-Data仕様書のコード表番号との対応、および各コードの使用箇所（テーブル・カラム）は、すべて **[code-reference.md](code-reference.md)** に一元的に記載している。実装・投入時は同ドキュメントを参照すること。

### 使用例

```sql
-- グレード名を取得するJOIN
SELECT 
    r.race_id,
    r.race_name,
    r.grade_cd,
    cm.code_name AS grade_name
FROM races r
LEFT JOIN code_masters cm ON cm.code_type = 'grade_cd' AND cm.code_value = r.grade_cd
WHERE r.grade_cd IN ('A', 'B', 'C');  -- G1/G2/G3（平地競走）
```
