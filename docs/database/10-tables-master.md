# マスタテーブル定義

本ドキュメントでは、マスタ系テーブル（コース、馬、騎手、調教師、生産者、馬主、コードマスター）の詳細な設計を定義する。PostgreSQL 18を必須とし、パーティションテーブルに対する外部キー制約の完全サポートを活用する。

---

## 目次

- [マスタテーブル定義](#マスタテーブル定義)
  - [目次](#目次)
  - [1. courses（コース情報）](#1-coursesコース情報)
  - [2. course\_records（コースレコードマスタ）](#2-course_recordsコースレコードマスタ)
  - [3. horses（馬情報）](#3-horses馬情報)
    - [名称管理の方針](#名称管理の方針)
    - [テーブル定義](#テーブル定義)
    - [血統データの取得例](#血統データの取得例)
    - [血統データ更新トリガー](#血統データ更新トリガー)
    - [血統データ整合性チェック・修正プロシージャ](#血統データ整合性チェック修正プロシージャ)
  - [4. jockeys（騎手情報）](#4-jockeys騎手情報)
  - [5. jockey\_transfers（騎手所属履歴）](#5-jockey_transfers騎手所属履歴)
    - [手持ちデータからの派生構築（スクレイピングなし）](#手持ちデータからの派生構築スクレイピングなし)
  - [6. trainers（調教師情報）](#6-trainers調教師情報)
  - [7. breeders（生産者情報）](#7-breeders生産者情報)
  - [8. owners（馬主情報）](#8-owners馬主情報)
  - [9. code\_masters（コードマスター）](#9-code_mastersコードマスター)
    - [外部キー制約の方針](#外部キー制約の方針)
    - [初期データ投入手順](#初期データ投入手順)
    - [code\_type・使用箇所・JVコード表との対応](#code_type使用箇所jvコード表との対応)
    - [使用例](#使用例)

---

## 1. courses（コース情報）

JV-Data の **COMM**（各種解説情報、レコード種別 CS / JV_CS_COURSE）から競馬場・トラック・距離・改修日・コース説明を取得し、courses に UPSERT する。分析に不可欠なコース物理特性（直線距離・高低差等）は JRA 公式サイト等の外部データで補完する。

→ 参照: [41-etl-records.md#7-コース情報cs](41-etl-records.md#7-コース情報cs)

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
    jv_created_date DATE,                     -- JV-Dataデータ作成年月日（yyyymmdd形式）
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    
    PRIMARY KEY (course_cd, track_cd, distance)
);
```

**インデックス定義**: `schemas/indexes.sql` を参照。

---

## 2. course_records（コースレコードマスタ）

競馬場・トラック・距離ごとの**現在の基準タイム・コースレコード**を保持するマスタである。`races.post_record_time` / `post_record_type` は「そのコースの現在のコースレコード（参照用）」として race フェーズで本テーブルを参照して投入する。本テーブルは「そのコースで現在有効なレコード」を集約した参照用である。

**データソース**:

- JV-Data の **RC**（レコードマスタ / JV_RC_RECORD）: 対象レースに関する最新のレコード情報、または前回提供分から変更・追加のあったレコード情報
- 補完: レース確定時に `races.post_record_update_type` が 1（基準タイム）または 2（コースレコード）のとき、当該レースの `course_cd`, `track_cd`, `distance`, `post_record_type`, `post_record_time` で UPSERT する

**用途**:

- 出馬表・レース画面で「このコースのレコードは 1:08.5」と表示する
- レース結果と「レコード何秒差」を算出する（JOIN またはサブクエリで参照）
- 分析用特徴量（レコードとの秒差）の計算

→ 参照: [90-code-reference.md#426-post_record_type](90-code-reference.md#426-post_record_type)、[11-tables-races.md](11-tables-races.md) の `post_record_*` カラム

```sql
CREATE TABLE course_records (
    course_cd VARCHAR(2) NOT NULL,       -- 競馬場コード（コード表2000）
    track_cd VARCHAR(2) NOT NULL,        -- トラックコード（コード表2009）
    distance INTEGER NOT NULL,          -- 距離（メートル）
    record_type VARCHAR(1) NOT NULL,    -- レコード区分（1:基準タイム 2:コースレコード）
    
    record_time VARCHAR(4),             -- レコードタイム（例: 1085 = 1:08.5、JV_RC_RECORD.RecTime）
    record_time_sec NUMERIC(5, 2),      -- 秒数（例: 1085 → 68.5秒）。ETL で record_time から Python が算出して投入
    
    -- トレーサビリティ（任意）
    set_race_id VARCHAR(12),             -- このレコードを更新したレース（races.race_id）
    set_date DATE,                      -- 更新日（レース開催日）
    
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    
    PRIMARY KEY (course_cd, track_cd, distance, record_type),
    CONSTRAINT chk_record_type CHECK (record_type IN ('1', '2'))
);
```

**インデックス定義**: `schemas/indexes.sql` を参照。コース参照用に `(course_cd, track_cd, distance)` の検索が主であるため、主キーで十分な場合が多い。

**ETL**: RC レコード受信時、またはレース事後情報で `post_record_update_type` が '1' または '2' のときに `(course_cd, track_cd, distance, record_type)` をキーに UPSERT する。races の `post_record_type` / `post_record_time` は race フェーズで本テーブルを `(course_cd, track_cd, distance, record_type='2')` で参照して投入する（全レースでそのコースの現在のコースレコードを参照用に投入）。

---

## 3. horses（馬情報）

JV_UM_UMA（競走馬マスタ）1609バイトフル対応。馬の基本情報を管理し、**血統データの高速取得**を実現する。3代血統まで完全に非正規化し、JOINなしで血統情報を取得できる設計とする。

### 名称管理の方針

名称変更履歴（History）を保持しない。常に最新の名称のみを管理し、過去のデータを参照する場合も最新の名称を使用する。データ更新時はUPSERT (INSERT ON CONFLICT) を使用して最新状態を維持する。

→ 参照: [01-design-principles.md#名称管理の方針](01-design-principles.md#名称管理の方針)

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
    record_type VARCHAR(1),              -- データ区分（レコードヘッダ）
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
    finish_total JSONB,                    -- 総合着回数（中央+地方+海外）
    finish_jra JSONB,                      -- 中央合計着回数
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
    sire_sire_sire_cd VARCHAR(10),       -- 父父父
    sire_sire_sire_name VARCHAR(100),
    sire_sire_dam_cd VARCHAR(10),         -- 父父母
    sire_sire_dam_name VARCHAR(100),
    sire_dam_sire_cd VARCHAR(10),         -- 父母父
    sire_dam_sire_name VARCHAR(100),
    sire_dam_dam_cd VARCHAR(10),          -- 父母母
    sire_dam_dam_name VARCHAR(100),
    dam_sire_sire_cd VARCHAR(10),         -- 母父父
    dam_sire_sire_name VARCHAR(100),
    dam_sire_dam_cd VARCHAR(10),          -- 母父母
    dam_sire_dam_name VARCHAR(100),
    dam_dam_sire_cd VARCHAR(10),          -- 母母父
    dam_dam_sire_name VARCHAR(100),
    dam_dam_dam_cd VARCHAR(10),           -- 母母母
    dam_dam_dam_name VARCHAR(100),
    
    -- メタデータ
    jv_created_date DATE,                -- JV-Dataデータ作成年月日（yyyymmdd形式）
    is_stub BOOLEAN DEFAULT FALSE,       -- ゴーストレコードフラグ
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    
    CONSTRAINT chk_horses_status CHECK (status IS NULL OR status IN ('active', 'retired', 'deceased', 'deleted'))
);
```

**インデックス定義**: `schemas/indexes.sql` を参照。特に血統検索用インデックス（`idx_horses_sire_cd`、`idx_horses_dam_cd`、`idx_horses_dam_sire_cd`）は重要。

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

## 4. jockeys（騎手情報）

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
    jv_created_date DATE,                -- JV-Dataデータ作成年月日（yyyymmdd形式）
    is_stub BOOLEAN DEFAULT FALSE,       -- ゴーストレコードフラグ
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);
```

**インデックス定義**: `schemas/indexes.sql` を参照。

---

## 5. jockey_transfers（騎手所属履歴）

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
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    
    FOREIGN KEY (jockey_cd) REFERENCES jockeys(jockey_cd)
);
```

**インデックス定義**: `schemas/indexes.sql` を参照。

### 手持ちデータからの派生構築（スクレイピングなし）

JV-Data には騎手所属履歴のレコード種別がないため、**現行 ETL では投入しない**。一方で、手持ちの **race_entries** と **jockeys** から「騎手×期間ごとの所属」を推定し、`jockey_transfers` を派生構築する方法がある。

**前提**: `race_entries` には出走ごとに `jockey_cd`, `trainer_cd`, `belonging_cd`, `race_date` が入っている。ここでの `trainer_cd` は**馬の調教師**であるが、中央競馬では騎手が所属厩舎の馬に乗ることが多いため、**騎手がその日どの調教師の馬に多く騎乗したか**を集計すると、その時点の騎手の所属厩舎の近似になる。

**手順の例**:

1. **騎手×日付で「主な trainer_cd」を決める**  
   騎手ごとに `race_date` でソートし、日付ごとにその騎手が騎乗したレースの `trainer_cd` の最頻値（または騎乗数で加重）を求める。ノイズを減らすため、**連続 N 日以上同じ trainer_cd が続いた区間**を 1 つの所属期間とみなす方法が扱いやすい。
2. **所属期間の切れ目を転属とする**  
   上記で得た「騎手 × 連続期間」の `(trainer_cd, start_date, end_date)` を、`jockey_transfers` の 1 行に対応させる。`trainer_name` は `trainers` から、`belonging_cd` は `trainers.belonging_cd` を参照して埋める。
3. **フリー転向の近似**  
   ある期間に同一騎手の騎乗が多数の異なる `trainer_cd` に分散している場合は、`is_free = TRUE` とみなすヒューリスティックが考えられる（閾値は要検討）。未実装の場合は `is_free` は FALSE のままでもよい。

**注意**:

- あくまで**馬の調教師**ベースの推定である。他厩舎への騎乗が多い期間は誤検出やノイズが入る。
- 公式の「所属変更発表日」とは一致しない場合がある。分析用の近似として扱うこと。
- 実装する場合は、日次または週次のバッチで `race_entries` を再集計し、`jockey_transfers` を TRUNCATE のうえ再投入する形が運用しやすい。プロシージャ化する場合は `refresh_pedigree_closure` と同様に `schemas/init.sql` または `schemas/views.sql` に定義し、CLI から呼び出す構成を推奨する。

---

## 6. trainers（調教師情報）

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
    record_type VARCHAR(1),                -- データ区分（ヘッダ）
    recent_results JSONB,                  -- 最近重賞勝利 SAIKIN_JYUSYO_INFO×3（位置216、各163B）
    current_season_record JSONB,                     -- 本年成績 HON_ZEN_RUIKEISEI_INFO（位置705、1052B）
    prior_season_record JSONB,                     -- 前年成績 HON_ZEN_RUIKEISEI_INFO（位置1757、1052B）
    career_record JSONB,                         -- 累計成績 HON_ZEN_RUIKEISEI_INFO（位置2809、1052B）
    
    -- メタデータ
    jv_created_date DATE,                 -- JV-Dataデータ作成年月日（yyyymmdd形式）
    is_stub BOOLEAN DEFAULT FALSE,        -- ゴーストレコードフラグ
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);
```

**インデックス定義**: `schemas/indexes.sql` を参照。

---

## 7. breeders（生産者情報）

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
    jv_created_date DATE,                 -- JV-Dataデータ作成年月日（yyyymmdd形式）
    is_stub BOOLEAN DEFAULT FALSE,        -- ゴーストレコードフラグ
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);
```

**インデックス定義**: `schemas/indexes.sql` を参照。

---

## 8. owners（馬主情報）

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
    jv_created_date DATE,                 -- JV-Dataデータ作成年月日（yyyymmdd形式）
    is_stub BOOLEAN DEFAULT FALSE,        -- ゴーストレコードフラグ
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);
```

**インデックス定義**: `schemas/indexes.sql` を参照。

---

## 9. code_masters（コードマスター）

JV-Dataで使用される各種コード値の意味を管理するマスターテーブルである。

**コードの意味・使用箇所・値の一覧の一元参照**: [90-code-reference.md](90-code-reference.md) を参照すること。各コード種別（code_type）の説明、JV-Data 仕様書（CSV）との対応、およびどのテーブル・どのカラムで使われるかはすべて同ドキュメントに集約している。

### 外部キー制約の方針

トランザクションテーブル（races, race_entries等）からの外部キー制約（FK）は設定しない。速報系・訂正系のETLで未知コードや追加コードが出現してもロードを継続するため（Fail-Soft設計）である。

→ 参照: [01-design-principles.md#コード値管理ポリシー](01-design-principles.md#コード値管理ポリシー)

```sql
CREATE TABLE code_masters (
    code_type VARCHAR(30) NOT NULL,       -- コード種別
    code_value VARCHAR(10) NOT NULL,      -- コード値
    code_name VARCHAR(100) NOT NULL,      -- コード名（日本語）
    code_name_eng VARCHAR(100),           -- コード名（英語）
    display_order INTEGER,                -- 表示順
    
    -- メタデータ
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    
    PRIMARY KEY (code_type, code_value)
);
```

**インデックス定義**: `schemas/indexes.sql` を参照。

### 初期データ投入手順

`code_masters`テーブルへの初期データ投入は、**JV-Data仕様書（`materials/JVData_Specifications_code.csv`）を正本**として行う。コード種別ごとの説明・使用箇所・値の対応は [90-code-reference.md](90-code-reference.md) を参照すること。

**投入手順**:

1. **コードリファレンスの確認**: [90-code-reference.md](90-code-reference.md) で code_type と JV コード表番号の対応を確認
2. **CSV の確認**: `docs/references/JVData_Specifications_code.csv` で該当コード表の値を確認
3. **SQLスクリプトの生成**: CSV から INSERT 文を生成（手動またはスクリプト）。推奨: スクリプトで一括生成
4. **データ投入**: 生成したSQLスクリプトを実行

→ 詳細な投入例は [90-code-reference.md](90-code-reference.md) を参照

### code_type・使用箇所・JVコード表との対応

code_type とフィールド名の対応、JV-Data仕様書のコード表番号との対応、および各コードの使用箇所（テーブル・カラム）は、すべて **[90-code-reference.md](90-code-reference.md)** に一元的に記載している。実装・投入時は同ドキュメントを参照すること。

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
