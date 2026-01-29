# マスタテーブル定義

本章では、マスタ系テーブル（コース、馬、騎手、調教師、生産者、馬主、コードマスター）の詳細な設計を記述する。

**システム要件**:

* **PostgreSQL**: バージョン 18必須
  * 理由: パーティションテーブルに対する外部キー制約の完全サポートが必要なため。PostgreSQL 11以下では、パーティションテーブルを参照する外部キー制約に制限がある。PostgreSQL 18を採用することで、最新の機能とパフォーマンス改善を活用できる。

---

## 1. courses (コース情報)

JV-Dataには含まれていないが、分析に不可欠なコースの物理特性を管理するマスターテーブル。
JRA公式サイト等の外部データソースから構築する。
**詳細なデータ構築・ETL設計については、[10-etl-strategy.md](10-etl-strategy.md) を参照のこと。**

```sql
CREATE TABLE courses (
    course_cd VARCHAR(2) NOT NULL,       -- 競馬場コード（例: '01'=札幌, '05'=東京、JV_CS_COURSE.JyoCD）
    track_cd VARCHAR(2) NOT NULL,        -- トラックコード（芝・ダート、内外回り等、JV_CS_COURSE.TrackCD）
    distance INTEGER NOT NULL,           -- 距離（JV_CS_COURSE.Kyori）
    
    -- コース基本情報（JV_CS_COURSE由来）
    modification_date DATE,              -- コース改修年月日（JV_CS_COURSE.KaishuDate、改修後最初の開催日）
    course_description TEXT,             -- コース説明（JV_CS_COURSE.CourseEx、最大6800バイト）
    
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

## 2. horses (馬情報)

JV_HN_HANSYOKU構造体に対応する。馬の基本情報を管理し、**血統データの高速取得**を実現する。

**名称管理の方針**:
本テーブルでは名称変更履歴（History）を保持しない。
常に最新の名称のみを管理し、過去のデータを参照する場合も最新の名称を使用する。
データ更新時は `Upsert` (INSERT ON CONFLICT) を使用して最新状態を維持する。

### 血統データ設計の方針

**問題点（従来設計）**:

* `breeding_num`（繁殖登録番号）と`horse_cd`（血統登録番号）が別フィールド
* 血統取得に繁殖登録番号→血統登録番号の変換が必要
* 3代血統取得に4回のJOINが必要

**解決策**:

1. **父馬・母馬の血統登録番号を直接保持**: `sire_cd`, `dam_cd`で`horse_cd`を参照
2. **3代血統まで完全に非正規化**: 2代（祖父母）および3代（曾祖父母）の情報をhorsesテーブルに直接保持
3. **インデックスは`horse_cd`系のみ**: `breeding_num`検索が不要に

```sql
CREATE TABLE horses (
    horse_cd VARCHAR(10) PRIMARY KEY,  -- 血統登録番号（KettoNum）
    horse_name VARCHAR(100) NOT NULL,
    horse_name_kana VARCHAR(80),       -- 馬名カナ
    horse_name_eng VARCHAR(160),       -- 馬名英字
    
    -- 基本情報
    birth_date DATE,                    -- 生年月日
    gender_cd VARCHAR(1),               -- 性別コード
    breed_cd VARCHAR(1),                -- 品種コード
    coat_color_cd VARCHAR(2),           -- 毛色コード
    belonging_cd VARCHAR(1),            -- 所属コード（1:関東, 2:関西, 3:地方, 4:外国）
    
    -- 取引情報（セリ情報）
    sale_price BIGINT,                  -- 取引価格（円）
    sale_name VARCHAR(200),             -- 取引市場名称
    sale_cd VARCHAR(10),                -- 取引市場コード
    sale_date DATE,                     -- 取引日（市場開催開始日）
    
    -- JV-Data元データ保持用（データ取り込み時に使用）
    breeding_num VARCHAR(10),           -- 繁殖登録番号（JV-Data元データ、sire_cd変換後のトレーサビリティ・リカバリ用として保持）
    broodmare_type VARCHAR(1),          -- 繁殖牝馬区分
    import_year VARCHAR(4),             -- 輸入年
    birthplace_name VARCHAR(20),        -- 産地名
    
    -- 生産者情報（breedersテーブル参照）
    breeder_cd VARCHAR(5),              -- 生産者コード（breedersテーブル参照）
    
    -- ============================================
    -- 血統情報（非正規化、高速取得用）
    -- ============================================
    -- 父馬（1代目）- blood_statistc_registation_numberを直接参照
    sire_cd VARCHAR(10),                -- 父馬の血統登録番号（horsesテーブル参照）
    sire_name VARCHAR(100),             -- 父馬名（非正規化、JOIN回避）
    
    -- 母馬（1代目）
    dam_cd VARCHAR(10),                 -- 母馬の血統登録番号（horsesテーブル参照）
    dam_name VARCHAR(100),              -- 母馬名（非正規化、JOIN回避）
    
    -- 父父（2代目）
    sire_sire_cd VARCHAR(10),           -- 父父の血統登録番号
    sire_sire_name VARCHAR(100),        -- 父父馬名
    
    -- 父母（2代目）
    sire_dam_cd VARCHAR(10),            -- 父母の血統登録番号
    sire_dam_name VARCHAR(100),         -- 父母馬名
    
    -- 母父（2代目）- ブルードメアサイアー
    dam_sire_cd VARCHAR(10),            -- 母父の血統登録番号
    dam_sire_name VARCHAR(100),         -- 母父馬名（BMS）
    
    -- 母母（2代目）
    dam_dam_cd VARCHAR(10),             -- 母母の血統登録番号
    dam_dam_name VARCHAR(100),          -- 母母馬名
    
    -- ============================================
    -- 3代血統情報（非正規化、さらに高速化）
    -- ============================================
    -- 父父父（3代目）
    sire_sire_sire_cd VARCHAR(10),
    sire_sire_sire_name VARCHAR(100),
    -- 父父母（3代目）
    sire_sire_dam_cd VARCHAR(10),
    sire_sire_dam_name VARCHAR(100),
    -- 父母父（3代目）
    sire_dam_sire_cd VARCHAR(10),
    sire_dam_sire_name VARCHAR(100),
    -- 父母母（3代目）
    sire_dam_dam_cd VARCHAR(10),
    sire_dam_dam_name VARCHAR(100),
    -- 母父父（3代目）
    dam_sire_sire_cd VARCHAR(10),
    dam_sire_sire_name VARCHAR(100),
    -- 母父母（3代目）
    dam_sire_dam_cd VARCHAR(10),
    dam_sire_dam_name VARCHAR(100),
    -- 母母父（3代目）
    dam_dam_sire_cd VARCHAR(10),
    dam_dam_sire_name VARCHAR(100),
    -- 母母母（3代目）
    dam_dam_dam_cd VARCHAR(10),
    dam_dam_dam_name VARCHAR(100),
    
    -- メタデータ
    is_stub BOOLEAN DEFAULT FALSE,       -- ゴーストレコードフラグ
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 基本インデックス
CREATE INDEX idx_horses_name ON horses(horse_name);
CREATE INDEX idx_horses_birth_date ON horses(birth_date);

-- 血統検索用インデックス（horse_cd系のみで統一）
CREATE INDEX idx_horses_sire_cd ON horses(sire_cd);
CREATE INDEX idx_horses_dam_cd ON horses(dam_cd);
CREATE INDEX idx_horses_dam_sire_cd ON horses(dam_sire_cd);  -- BMS検索用（重要）

-- 生産者検索用インデックス
CREATE INDEX idx_horses_breeder_cd ON horses(breeder_cd);

-- JV-Data取り込み用（初回データ構築時のみ使用）
CREATE INDEX idx_horses_breeding_num ON horses(breeding_num);

-- ゴースト検知用インデックス
CREATE INDEX idx_horses_stub ON horses(is_stub) WHERE is_stub = TRUE;
```

### 血統データ取得の改善

**Before（4回のJOIN）**:

```sql
-- 旧設計: 繁殖登録番号経由で4回JOIN
FROM horses h
LEFT JOIN horses sire ON h.sire_breeding_num = sire.breeding_num
LEFT JOIN horses dam ON h.dam_breeding_num = dam.breeding_num
LEFT JOIN horses dam_sire ON dam.sire_breeding_num = dam_sire.breeding_num
```

**After（JOINなし）**:

```sql
-- 新設計: 非正規化により直接取得
SELECT 
    horse_cd,
    horse_name,
    -- 父馬
    sire_cd,
    sire_name,
    -- 母馬
    dam_cd,
    dam_name,
    -- 母父（BMS）
    dam_sire_cd,
    dam_sire_name,
    -- 父父、父母、母母
    sire_sire_cd, sire_sire_name,
    sire_dam_cd, sire_dam_name,
    dam_dam_cd, dam_dam_name
FROM horses
WHERE horse_cd = '1234567890';
```

### データ取り込み時の処理（血統情報構築詳細）

JV-Dataでは血統情報が複数の形式で提供されるため、以下の手順で正規化・統合を行う。

**1. データソースと識別子**:

* **JV_HN_HANSYOKU (繁殖馬)**: `HansyokuNum` (繁殖登録番号) と `KettoNum` (血統登録番号) の両方を持つ。
* **JV_SK_SANKU (産駒)**: 3代血統情報が `HansyokuNum` の配列（14要素）として提供される。
* **horses テーブル**: `horse_cd` (血統登録番号) を主キーとする。

**2. 構築フロー**:

1. **繁殖馬マスタ (JV_HN_HANSYOKU) の取り込み**:
    * `HansyokuNum` と `KettoNum` の対応表（マッピングテーブルまたは一時テーブル）を作成・更新する。
    * `horses` テーブルに繁殖馬情報をUPSERTする（`breeding_num` に `HansyokuNum` を格納）。

2. **産駒マスタ (JV_SK_SANKU) の取り込み**:
    * `JV_SK_SANKU` の `HansyokuNum` (配列) を解析。
    * **変換ロジック**:
        * 配列内の `HansyokuNum` をキーに、手順1で作成した対応表から `KettoNum` (`horse_cd`) を引く。
    * 変換された `horse_cd` を `sire_cd`, `dam_cd` 等にセットして `horses` テーブルを更新。

3. **リカバリ対応**:
    * 変換マッピングが失敗した場合（例：親馬のマスタ未登録）は、一時的に `NULL` または「不明」コードを設定し、別途エラーログ (`error_logs`) に記録。

```sql
-- 概念的な更新ロジック
WITH map_sire AS (
    SELECT breeding_num, horse_cd 
    FROM horses 
    WHERE breeding_num IS NOT NULL
),
map_dam AS (
    SELECT breeding_num, horse_cd 
    FROM horses 
    WHERE breeding_num IS NOT NULL
)
UPDATE horses h
SET 
    sire_cd = map_sire.horse_cd,
    dam_cd = map_dam.horse_cd
FROM import_table imp
LEFT JOIN map_sire ON imp.sire_breeding_num = map_sire.breeding_num
LEFT JOIN map_dam ON imp.dam_breeding_num = map_dam.breeding_num
WHERE h.horse_cd = imp.horse_cd
  AND (h.sire_cd IS NULL OR h.dam_cd IS NULL);
```

### 設計のトレードオフ

| 観点 | 旧設計（正規化） | 新設計（非正規化） |
|------|----------------|------------------|
| **血統取得速度** | 遅い（4回JOIN） | **高速（JOINなし）** |
| **ストレージ** | 小さい | やや大きい（+約400バイト/馬） |
| **データ更新** | 容易（1箇所更新） | 要伝播（親馬更新時に子馬も更新） |
| **整合性リスク** | 低い | 中程度（非正規化による） |
| **インデックス数** | 多い（2系統） | 少ない（horse_cd系のみ） |

**推奨**: 競馬データでは血統情報の更新は稀（馬名変更程度）であるため、**取得速度を優先した非正規化設計**が適切である。

### 血統データの更新戦略

血統データは非正規化されているため、親馬の情報が更新された場合、子馬の血統情報も更新する必要がある。以下の更新戦略を定義する。

#### 更新が必要なケース

1. **馬名の変更**: 親馬の`horse_name`が更新された場合、子馬の`sire_name`または`dam_name`も更新
2. **血統登録番号の変更**: 極めて稀だが、親馬の`horse_cd`が変更された場合、子馬の`sire_cd`または`dam_cd`も更新（通常は発生しない）

#### 更新戦略の実装

**方針**: トリガーによる自動更新と、バッチ処理による定期整合性チェックを併用する。

##### 1. トリガーによる自動更新

親馬の情報が更新された場合、子馬の血統情報を自動的に更新するトリガーを実装する。

```sql
-- 血統データ更新用トリガー関数
CREATE OR REPLACE FUNCTION update_descendant_pedigree()
RETURNS TRIGGER AS $$
BEGIN
    -- 親馬の馬名が更新された場合、子馬の血統情報を更新
    -- 父馬として参照されている場合
    IF TG_OP = 'UPDATE' AND (OLD.horse_name IS DISTINCT FROM NEW.horse_name) THEN
        -- 1代目（直接の子）
        UPDATE horses
        SET sire_name = NEW.horse_name
        WHERE sire_cd = NEW.horse_cd;
        
        -- 2代目（孫）
        UPDATE horses
        SET sire_sire_name = NEW.horse_name
        WHERE sire_sire_cd = NEW.horse_cd;
        
        UPDATE horses
        SET sire_dam_name = NEW.horse_name
        WHERE sire_dam_cd = NEW.horse_cd;
        
        -- 3代目（曾孫）
        UPDATE horses
        SET sire_sire_sire_name = NEW.horse_name
        WHERE sire_sire_sire_cd = NEW.horse_cd;
        
        UPDATE horses
        SET sire_sire_dam_name = NEW.horse_name
        WHERE sire_sire_dam_cd = NEW.horse_cd;
        
        UPDATE horses
        SET sire_dam_sire_name = NEW.horse_name
        WHERE sire_dam_sire_cd = NEW.horse_cd;
        
        UPDATE horses
        SET sire_dam_dam_name = NEW.horse_name
        WHERE sire_dam_dam_cd = NEW.horse_cd;
    END IF;
    
    -- 母馬として参照されている場合
    IF TG_OP = 'UPDATE' AND (OLD.horse_name IS DISTINCT FROM NEW.horse_name) THEN
        -- 1代目（直接の子）
        UPDATE horses
        SET dam_name = NEW.horse_name
        WHERE dam_cd = NEW.horse_cd;
        
        -- 2代目（孫）
        UPDATE horses
        SET dam_sire_name = NEW.horse_name
        WHERE dam_sire_cd = NEW.horse_cd;
        
        UPDATE horses
        SET dam_dam_name = NEW.horse_name
        WHERE dam_dam_cd = NEW.horse_cd;
        
        -- 3代目（曾孫）
        UPDATE horses
        SET dam_sire_sire_name = NEW.horse_name
        WHERE dam_sire_sire_cd = NEW.horse_cd;
        
        UPDATE horses
        SET dam_sire_dam_name = NEW.horse_name
        WHERE dam_sire_dam_cd = NEW.horse_cd;
        
        UPDATE horses
        SET dam_dam_sire_name = NEW.horse_name
        WHERE dam_dam_sire_cd = NEW.horse_cd;
        
        UPDATE horses
        SET dam_dam_dam_name = NEW.horse_name
        WHERE dam_dam_dam_cd = NEW.horse_cd;
    END IF;
    
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- トリガー設定
CREATE TRIGGER trg_update_descendant_pedigree
AFTER UPDATE ON horses
FOR EACH ROW
WHEN (OLD.horse_name IS DISTINCT FROM NEW.horse_name)
EXECUTE FUNCTION update_descendant_pedigree();
```

**注意事項**:

* トリガーは`horse_name`の変更時のみ実行される（`WHEN`句による条件付き実行）
* 3代血統まで更新するため、更新コストは高いが、更新頻度が低いため許容可能
* 大量のUPDATEが発生する可能性があるため、パフォーマンス監視が必要

##### 2. バッチ処理による整合性チェック

定期的に血統データの整合性をチェックし、不整合を検出・修正するバッチ処理を実装する。

```sql
-- 血統データ整合性チェック・修正ストアドプロシージャ
CREATE OR REPLACE PROCEDURE check_and_fix_pedigree_consistency()
LANGUAGE plpgsql AS $$
DECLARE
    inconsistency_count INTEGER;
BEGIN
    -- 1. 父馬名の不整合を検出・修正
    UPDATE horses child
    SET sire_name = parent.horse_name
    FROM horses parent
    WHERE child.sire_cd = parent.horse_cd
      AND child.sire_name IS DISTINCT FROM parent.horse_name
      AND child.sire_cd IS NOT NULL;
    
    GET DIAGNOSTICS inconsistency_count = ROW_COUNT;
    RAISE NOTICE 'Fixed % sire_name inconsistencies', inconsistency_count;
    
    -- 2. 母馬名の不整合を検出・修正
    UPDATE horses child
    SET dam_name = parent.horse_name
    FROM horses parent
    WHERE child.dam_cd = parent.horse_cd
      AND child.dam_name IS DISTINCT FROM parent.horse_name
      AND child.dam_cd IS NOT NULL;
    
    GET DIAGNOSTICS inconsistency_count = ROW_COUNT;
    RAISE NOTICE 'Fixed % dam_name inconsistencies', inconsistency_count;
    
    -- 3. 2代血統（祖父母）の不整合を検出・修正
    UPDATE horses child
    SET sire_sire_name = parent.horse_name
    FROM horses parent
    WHERE child.sire_sire_cd = parent.horse_cd
      AND child.sire_sire_name IS DISTINCT FROM parent.horse_name
      AND child.sire_sire_cd IS NOT NULL;
    
    GET DIAGNOSTICS inconsistency_count = ROW_COUNT;
    RAISE NOTICE 'Fixed % sire_sire_name inconsistencies', inconsistency_count;
    
    -- 同様に、他の2代・3代血統フィールドもチェック・修正
    -- （sire_dam_name, dam_sire_name, dam_dam_name等）
    
    -- 4. 統計情報の更新
    ANALYZE horses;
    
    RAISE NOTICE 'Pedigree consistency check completed at %', NOW();
END;
$$;
```

**実行タイミング**:

* **週次バッチ（推奨）**: 毎週月曜日の深夜に実行
* **手動実行**: データ不整合が疑われる場合

##### 3. 整合性チェッククエリ

血統データの整合性を確認するクエリを定義する。

```sql
-- 血統データ整合性チェッククエリ
-- 親馬の馬名と子馬の血統情報が一致しているか確認

-- 父馬名の不整合を検出
SELECT 
    child.horse_cd,
    child.horse_name,
    child.sire_cd,
    child.sire_name AS child_sire_name,
    parent.horse_name AS parent_horse_name,
    CASE 
        WHEN child.sire_name IS DISTINCT FROM parent.horse_name THEN 'INCONSISTENT'
        ELSE 'OK'
    END AS status
FROM horses child
JOIN horses parent ON child.sire_cd = parent.horse_cd
WHERE child.sire_name IS DISTINCT FROM parent.horse_name
ORDER BY child.horse_cd
LIMIT 100;

-- 母馬名の不整合を検出
SELECT 
    child.horse_cd,
    child.horse_name,
    child.dam_cd,
    child.dam_name AS child_dam_name,
    parent.horse_name AS parent_horse_name,
    CASE 
        WHEN child.dam_name IS DISTINCT FROM parent.horse_name THEN 'INCONSISTENT'
        ELSE 'OK'
    END AS status
FROM horses child
JOIN horses parent ON child.dam_cd = parent.horse_cd
WHERE child.dam_name IS DISTINCT FROM parent.horse_name
ORDER BY child.horse_cd
LIMIT 100;
```

#### 更新戦略の選択

**推奨アプローチ**: **トリガー + 定期バッチ処理の併用**

1. **トリガー**: リアルタイムで整合性を保つ（馬名変更時）
2. **バッチ処理**: トリガーが実行されなかったケースや、データ移行時の不整合を修正

**理由**:

* トリガーだけでは、大量データ移行時やETL処理時の不整合に対応できない
* バッチ処理だけでは、リアルタイム性が失われる
* 併用することで、データ整合性を確実に保証できる

#### パフォーマンス考慮事項

1. **トリガーの実行コスト**: 親馬の更新時に、すべての子馬（3代まで）を更新するため、更新コストは高い
2. **インデックスの活用**: `sire_cd`, `dam_cd`等のインデックスを活用して、更新対象を高速に特定
3. **バッチ処理の実行時間**: 全馬の整合性チェックは時間がかかるため、非ピーク時に実行

**推奨**: 血統情報の更新頻度が低いため、トリガーによる自動更新と週次バッチ処理の併用で十分である。

---

## 3. jockeys (騎手情報)

JV_KS_KISYU構造体に対応する。騎手の基本情報を管理する。

**名称管理の方針**:
本テーブルでは名称変更履歴（History）を保持しない。
常に最新の名称のみを管理し、過去のデータを参照する場合も最新の名称を使用する。
データ更新時は `Upsert` (INSERT ON CONFLICT) を使用して最新状態を維持する。

```sql
CREATE TABLE jockeys (
    jockey_cd VARCHAR(5) PRIMARY KEY,    -- 騎手コード
    jockey_name VARCHAR(34) NOT NULL,    -- 騎手名漢字
    jockey_name_kana VARCHAR(30),        -- 騎手名半角カナ
    jockey_name_eng VARCHAR(80),         -- 騎手名欧字
    jockey_short_name VARCHAR(8),        -- 騎手名略称
    
    -- 基本情報
    birth_date DATE,                     -- 生年月日
    gender_cd VARCHAR(1),                -- 性別区分
    license_cd VARCHAR(1),               -- 騎乗資格コード
    apprentice_cd VARCHAR(1),            -- 見習コード
    region_cd VARCHAR(1),                -- 東西所属コード（belonging_cdに統合予定）
    belonging_cd VARCHAR(1),             -- 所属コード（1:関東, 2:関西, 3:地方, 4:外国）
    invitation_area VARCHAR(20),         -- 招待地域名
    
    -- 所属情報
    trainer_cd VARCHAR(5),               -- 所属調教師コード
    trainer_short_name VARCHAR(8),       -- 所属調教師名略称
    
    -- 免許情報
    issue_date DATE,                     -- 騎手免許交付年月日
    deletion_date DATE,                  -- 騎手免許抹消年月日
    deletion_type VARCHAR(1),            -- 抹消区分
    
    -- メタデータ
    is_stub BOOLEAN DEFAULT FALSE,       -- ゴーストレコードフラグ（TRUE: 仮作成、FALSE: 正規）
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 基本インデックス
CREATE INDEX idx_jockeys_name ON jockeys(jockey_name);
CREATE INDEX idx_jockeys_trainer_cd ON jockeys(trainer_cd);
CREATE INDEX idx_jockeys_birth_date ON jockeys(birth_date);
-- ゴースト検知用インデックス
CREATE INDEX idx_jockeys_stub ON jockeys(is_stub) WHERE is_stub = TRUE;
```

---

## 4. jockey_transfers (騎手所属履歴)

騎手の所属変更（フリー転向、所属厩舎変更）の履歴を管理する。
人材の流動分析や、過去のレース時点での正確な所属情報を把握するために使用する。

```sql
CREATE TABLE jockey_transfers (
    id SERIAL PRIMARY KEY,
    jockey_cd VARCHAR(5) NOT NULL,       -- 騎手コード
    
    -- 所属情報
    trainer_cd VARCHAR(5),               -- 所属調教師コード（フリーの場合はNULLまたは特定コード）
    trainer_name VARCHAR(34),            -- 所属調教師名（スナップショット）
    
    -- 期間
    start_date DATE NOT NULL,            -- 所属開始日
    end_date DATE,                       -- 所属終了日（NULLの場合は現在も所属）
    
    -- メタデータ
    reason VARCHAR(100),                 -- 変更理由（備考）
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    FOREIGN KEY (jockey_cd) REFERENCES jockeys(jockey_cd)
);

-- インデックス
CREATE INDEX idx_jockey_transfers_jockey_cd ON jockey_transfers(jockey_cd, start_date);
CREATE INDEX idx_jockey_transfers_trainer_cd ON jockey_transfers(trainer_cd);
```

---

## 5. trainers (調教師情報)

JV_CH_CHOKYOSI構造体に対応する。調教師の基本情報を管理する。

**名称管理の方針**:
本テーブルでは名称変更履歴（History）を保持しない。
常に最新の名称のみを管理し、過去のデータを参照する場合も最新の名称を使用する。
データ更新時は `Upsert` (INSERT ON CONFLICT) を使用して最新状態を維持する。

```sql
CREATE TABLE trainers (
    trainer_cd VARCHAR(5) PRIMARY KEY,    -- 調教師コード
    trainer_name VARCHAR(34) NOT NULL,    -- 調教師名漢字
    trainer_name_kana VARCHAR(30),        -- 調教師名半角カナ
    trainer_name_eng VARCHAR(80),         -- 調教師名欧字
    trainer_short_name VARCHAR(8),        -- 調教師名略称
    
    -- 基本情報
    birth_date DATE,                      -- 生年月日
    region_cd VARCHAR(1),                 -- 東西所属コード（belonging_cdに統合予定）
    belonging_cd VARCHAR(1),              -- 所属コード（1:関東, 2:関西, 3:地方, 4:外国）
    
    -- 免許情報
    issue_date DATE,                      -- 調教師免許交付年月日
    deletion_date DATE,                   -- 調教師免許抹消年月日
    deletion_type VARCHAR(1),             -- 抹消区分
    
    -- メタデータ
    is_stub BOOLEAN DEFAULT FALSE,       -- ゴーストレコードフラグ
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 基本インデックス
CREATE INDEX idx_trainers_name ON trainers(trainer_name);
CREATE INDEX idx_trainers_region_cd ON trainers(region_cd);
-- ゴースト検知用インデックス
CREATE INDEX idx_trainers_stub ON trainers(is_stub) WHERE is_stub = TRUE;
```

---

## 6. breeders (生産者情報)

JV_BR_BREEDER構造体に対応する。生産者の基本情報を管理する。

**名称管理の方針**:
本テーブルでは名称変更履歴（History）を保持しない。
常に最新の名称のみを管理し、データ更新時は `Upsert` (INSERT ON CONFLICT) を使用して最新状態を維持する。

```sql
CREATE TABLE breeders (
    breeder_cd VARCHAR(5) PRIMARY KEY,    -- 生産者コード
    breeder_name VARCHAR(100) NOT NULL,   -- 生産者名
    
    -- メタデータ
    is_stub BOOLEAN DEFAULT FALSE,       -- ゴーストレコードフラグ
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 基本インデックス
CREATE INDEX idx_breeders_name ON breeders(breeder_name);
-- ゴースト検知用インデックス
CREATE INDEX idx_breeders_stub ON breeders(is_stub) WHERE is_stub = TRUE;
```

**設計方針**:

* マスターテーブルとして独立
* `horses`テーブルに`breeder_cd`フィールドを追加し、外部キーとして`breeders`テーブルを参照
* 血統分析に有用（生産者別の成績分析が可能）

**優先度**: 高（血統分析に有用）

---

## 7. owners (馬主情報)

JV_BN_BANUSI構造体に対応する。馬主の基本情報を管理する。

**名称管理の方針**:
本テーブルでは名称変更履歴（History）を保持しない。
常に最新の名称のみを管理し、データ更新時は `Upsert` (INSERT ON CONFLICT) を使用して最新状態を維持する。

```sql
CREATE TABLE owners (
    owner_cd VARCHAR(6) PRIMARY KEY,     -- 馬主コード
    owner_name VARCHAR(64) NOT NULL,    -- 馬主名
    
    -- メタデータ
    is_stub BOOLEAN DEFAULT FALSE,       -- ゴーストレコードフラグ
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 基本インデックス
CREATE INDEX idx_owners_name ON owners(owner_name);
-- ゴースト検知用インデックス
CREATE INDEX idx_owners_stub ON owners(is_stub) WHERE is_stub = TRUE;
```

**設計方針**:

* マスターテーブルとして独立
* 既に`race_entries`テーブルに馬主コード（`owner_cd`）・馬主名（`owner_name`）が含まれているが、マスターテーブルとして分離することで整合性を確保
* `race_entries`の`owner_cd`を外部キーとして`owners`テーブルを参照し、整合性を担保する
* 馬主の成績分析に有用

**優先度**: 中（馬主の成績分析に有用）

---

## 8. code_masters (コードマスター)

JV-Dataで使用される各種コード値の意味を管理するマスターテーブルである。

**外部キー制約の方針**:
本テーブルでコード値を一元管理するが、**各トランザクションテーブル（races, race_entries等）からの外部キー制約（FK）は設定しない**。
アプリケーションレベルでコード値を定数（Enum）として定義し、可読性と保守性を担保する設計とする。

```sql
CREATE TABLE code_masters (
    code_type VARCHAR(30) NOT NULL,       -- コード種別（'grade_cd', 'track_cd'等）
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

### 初期データ

```sql
-- ============================================
-- グレードコード（grade_cd）
-- ============================================
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('grade_cd', '0', '一般競走', 'Maiden/Allowance', 10),
('grade_cd', '1', 'G1', 'Grade 1', 1),
('grade_cd', '2', 'G2', 'Grade 2', 2),
('grade_cd', '3', 'G3', 'Grade 3', 3),
('grade_cd', '4', '重賞以外の特別競走', 'Listed (Non-Graded Stakes)', 5),
('grade_cd', '5', 'リステッド競走', 'Listed Race', 4),
('grade_cd', ' ', '未設定', 'Not Set', 99);

-- ============================================
-- トラックコード（track_cd）
-- ============================================
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('track_cd', '10', '芝・左回り', 'Turf Left', 1),
('track_cd', '11', '芝・左回り・外回り', 'Turf Left Outer', 2),
('track_cd', '12', '芝・左回り・内回り', 'Turf Left Inner', 3),
('track_cd', '13', '芝・左回り・内-外', 'Turf Left Inner-Outer', 4),
('track_cd', '14', '芝・左回り・外-内', 'Turf Left Outer-Inner', 5),
('track_cd', '15', '芝・左回り・内２周', 'Turf Left Inner 2 Laps', 6),
('track_cd', '16', '芝・左回り・外２周', 'Turf Left Outer 2 Laps', 7),
('track_cd', '17', '芝・右回り', 'Turf Right', 10),
('track_cd', '18', '芝・右回り・外回り', 'Turf Right Outer', 11),
('track_cd', '19', '芝・右回り・内回り', 'Turf Right Inner', 12),
('track_cd', '20', '芝・右回り・内-外', 'Turf Right Inner-Outer', 13),
('track_cd', '21', '芝・右回り・外-内', 'Turf Right Outer-Inner', 14),
('track_cd', '22', '芝・右回り・直線', 'Turf Right Straight', 15),
('track_cd', '23', 'ダート・左回り', 'Dirt Left', 20),
('track_cd', '24', 'ダート・右回り', 'Dirt Right', 21),
('track_cd', '25', 'ダート・直線', 'Dirt Straight', 22),
('track_cd', '51', '障害・芝', 'Hurdle Turf', 30),
('track_cd', '52', '障害・ダート', 'Hurdle Dirt', 31);

-- ============================================
-- 所属コード（belonging_cd）
-- ============================================
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('belonging_cd', '1', '関東', 'JRA East', 1),
('belonging_cd', '2', '関西', 'JRA West', 2),
('belonging_cd', '3', '地方', 'NAR', 3),
('belonging_cd', '4', '外国', 'Overseas', 4);

-- ============================================
-- トレセン区分（tresen_kubun_cd / training_center_type）
-- ============================================
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('tresen_kubun_cd', '1', '栗東トレーニング・センター', 'Ritto TC', 1),
('tresen_kubun_cd', '2', '美浦トレーニング・センター', 'Miho TC', 2);

---

## 地方・海外対応（NULL許容方針）

- `belonging_cd` は全マスタ（horses, jockeys, trainers, owners）に存在するが**NULL許容**。NAR/海外や未確定時は未設定でよい。
- `tresen_kubun_cd`（トレセン区分）は中央限定の概念であり、**NULL許容**。NAR/海外のデータでは未提供を正として扱う。
- `training_records.race_id` は任意（**NULL許容**）。紐付けできない開催は未設定で問題ない。
- FKは厳密整合性よりロード継続性を優先し、欠損時は**Ghost Record**（is_stub=TRUE）で暫定登録する。

---

## コード管理方針と外部キー制約（FK）

方針: JV-Data仕様書に定義される多種多様な区分コード（天候、馬場状態、トラックコード等）は、汎用コードマスタ（code_masters）テーブルにて一元管理する。

- トランザクションテーブル（races, race_entries 等）から code_masters への外部キー制約（FK）は設定しない
- アプリケーションレベルでは、これらコード値を定数（Enum）として定義し、可読性と保守性を担保する
- 理由: 速報系・訂正系ETLで未知コードが出てもロード継続（Fail-Soft）、大量ロード時のFK検証コスト回避

-- ============================================
-- 曜日コード（weekday_cd）
-- ============================================
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('weekday_cd', '0', '未設定', 'Not Set', 99),
('weekday_cd', '1', '土曜日', 'Saturday', 1),
('weekday_cd', '2', '日曜日', 'Sunday', 2),
('weekday_cd', '3', '祝日', 'National Holiday', 3),
('weekday_cd', '4', '月曜日', 'Monday', 4),
('weekday_cd', '5', '火曜日', 'Tuesday', 5),
('weekday_cd', '6', '水曜日', 'Wednesday', 6),
('weekday_cd', '7', '木曜日', 'Thursday', 7),
('weekday_cd', '8', '金曜日', 'Friday', 8);

-- ============================================
-- 天候コード（weather_cd）
-- ============================================
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('weather_cd', '1', '晴', 'Fine', 1),
('weather_cd', '2', '曇', 'Cloudy', 2),
('weather_cd', '3', '雨', 'Rainy', 3),
('weather_cd', '4', '小雨', 'Light Rain', 4),
('weather_cd', '5', '雪', 'Snow', 5),
('weather_cd', '6', '小雪', 'Light Snow', 6);

-- ============================================
-- 馬場状態コード（track_condition_cd）
-- ============================================
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('track_condition_cd', '1', '良', 'Good', 1),
('track_condition_cd', '2', '稍重', 'Yielding', 2),
('track_condition_cd', '3', '重', 'Soft', 3),
('track_condition_cd', '4', '不良', 'Heavy', 4);

-- ============================================
-- 馬の性別コード（horse_gender_cd）
-- 注意: horsesテーブルのgender_cdで使用
-- ============================================
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('horse_gender_cd', '1', '牡', 'Colt/Stallion', 1),
('horse_gender_cd', '2', '牝', 'Filly/Mare', 2),
('horse_gender_cd', '3', 'セン', 'Gelding', 3);

-- ============================================
-- 人の性別コード（person_gender_cd）
-- 注意: jockeysテーブルのgender_cdで使用
-- ============================================
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('person_gender_cd', '1', '男', 'Male', 1),
('person_gender_cd', '2', '女', 'Female', 2);

-- ============================================
-- 競馬場コード（course_cd）
-- ============================================
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('course_cd', '00', '未設定・未整備時の初期値', 'Not Set', 99),
('course_cd', '01', '札幌競馬場', 'SAPPORO', 1),
('course_cd', '02', '函館競馬場', 'HAKODATE', 2),
('course_cd', '03', '福島競馬場', 'FUKUSHIMA', 3),
('course_cd', '04', '新潟競馬場', 'NIIGATA', 4),
('course_cd', '05', '東京競馬場', 'TOKYO', 5),
('course_cd', '06', '中山競馬場', 'NAKAYAMA', 6),
('course_cd', '07', '中京競馬場', 'CHUKYO', 7),
('course_cd', '08', '京都競馬場', 'KYOTO', 8),
('course_cd', '09', '阪神競馬場', 'HANSHIN', 9),
('course_cd', '10', '小倉競馬場', 'KOKURA', 10),
('course_cd', '30', '門別競馬場', 'MONBETSU', 30),
('course_cd', '31', '北見競馬場', 'KITAMI', 31),
('course_cd', '32', '岩見沢競馬場', 'IWAMIZAWA', 32),
('course_cd', '33', '帯広競馬場', 'OBIHIRO', 33),
('course_cd', '34', '旭川競馬場', 'ASAHIKAWA', 34),
('course_cd', '35', '盛岡競馬場', 'MORIOKA', 35),
('course_cd', '36', '水沢競馬場', 'MIZUSAWA', 36),
('course_cd', '37', '上山競馬場', 'KAMINOYAMA', 37),
('course_cd', '38', '三条競馬場', 'SANJYO', 38),
('course_cd', '39', '足利競馬場', 'ASHIKAGA', 39),
('course_cd', '40', '宇都宮競馬場', 'UTSUNOMIYA', 40),
('course_cd', '41', '高崎競馬場', 'TAKASAKI', 41),
('course_cd', '42', '浦和競馬場', 'URAWA', 42),
('course_cd', '43', '船橋競馬場', 'FUNABASHI', 43),
('course_cd', '44', '大井競馬場', 'OHI', 44),
('course_cd', '45', '川崎競馬場', 'KAWASAKI', 45),
('course_cd', '46', '金沢競馬場', 'KANAZAWA', 46),
('course_cd', '47', '笠松競馬場', 'KASAMATSU', 47),
('course_cd', '48', '名古屋競馬場', 'NAGOYA', 48),
('course_cd', '49', '紀三井寺競馬場', 'KIMIIDERA', 49),
('course_cd', '50', '園田競馬場', 'SONODA', 50),
('course_cd', '51', '姫路競馬場', 'HIMEJI', 51),
('course_cd', '52', '益田競馬場', 'MASUDA', 52),
('course_cd', '53', '福山競馬場', 'FUKUYAMA', 53),
('course_cd', '54', '高知競馬場', 'KOCHI', 54),
('course_cd', '55', '佐賀競馬場', 'SAGA', 55),
('course_cd', '56', '荒尾競馬場', 'ARAO', 56),
('course_cd', '57', '中津競馬場', 'NAKATSU', 57),
('course_cd', '58', '札幌競馬場（地方競馬）', 'SAPPORO(NAR)', 58),
('course_cd', '59', '函館競馬場（地方競馬）', 'HAKODATE(NAR)', 59),
('course_cd', '60', '新潟競馬場（地方競馬）', 'NIIGATA(NAR)', 60),
('course_cd', '61', '中京競馬場（地方競馬）', 'CHUKYO(NAR)', 61),
('course_cd', 'A0', 'その他の外国', '', 200),
('course_cd', 'A2', '日本', 'Japan', 201),
('course_cd', 'A4', 'アメリカ', 'United States of America', 202),
('course_cd', 'A6', 'イギリス', 'Great Britain', 203),
('course_cd', 'A8', 'フランス', 'France', 204),
('course_cd', 'B0', 'インド', 'India', 205),
('course_cd', 'B2', 'アイルランド', 'Ireland', 206),
('course_cd', 'B4', 'ニュージーランド', 'New Zealand', 207),
('course_cd', 'B6', 'オーストラリア', 'Australia', 208),
('course_cd', 'B8', 'カナダ', 'Canada', 209),
('course_cd', 'C0', 'イタリア', 'Italy', 210),
('course_cd', 'C2', 'ドイツ', 'Germany', 211),
('course_cd', 'C4', '未使用', 'Unused', 212),
('course_cd', 'C5', 'オマーン', 'Oman', 213),
('course_cd', 'C6', 'イラク', 'Iraq', 214),
('course_cd', 'C7', 'アラブ首長国連邦', 'United Arab Emirates', 215),
('course_cd', 'C8', 'シリア', 'Syrian', 216),
('course_cd', 'D0', 'スウェーデン', 'Sweden', 217),
('course_cd', 'D2', 'ハンガリー', 'Hungary', 218),
('course_cd', 'D4', 'ポルトガル', 'Portugal', 219),
('course_cd', 'D6', 'ロシア', 'Russia', 220),
('course_cd', 'D8', 'ウルグアイ', 'Uruguay', 221),
('course_cd', 'E0', 'ペルー', 'Peru', 222),
('course_cd', 'E2', 'アルゼンチン', 'Argentina', 223),
('course_cd', 'E4', 'ブラジル', 'Brazil', 224),
('course_cd', 'E6', 'ベルギー', 'Belgium', 225),
('course_cd', 'E8', 'トルコ', 'Turkey', 226),
('course_cd', 'F0', '韓国', 'Korea', 227),
('course_cd', 'F1', '中国', 'China', 228),
('course_cd', 'F2', 'チリ', 'Chile', 229),
('course_cd', 'F4', '未使用', 'Unused', 230),
('course_cd', 'F6', '未使用', 'Unused', 231),
('course_cd', 'F8', 'パナマ', 'Panama', 232),
('course_cd', 'G0', '香港', 'Hong Kong', 233),
('course_cd', 'G2', 'スペイン', 'Spain', 234),
('course_cd', 'G4', '未使用', 'Unused', 235),
('course_cd', 'G6', '未使用', 'Unused', 236),
('course_cd', 'G8', '未使用', 'Unused', 237),
('course_cd', 'H0', '西ドイツ', 'West Germany', 238),
('course_cd', 'H2', '南アフリカ', 'South Africa', 239),
('course_cd', 'H4', 'スイス', 'Switzerland', 240),
('course_cd', 'H6', 'モナコ', 'Monaco', 241),
('course_cd', 'H8', 'フィリピン', 'Philippines', 242),
('course_cd', 'I0', 'プエルトリコ', 'Puerto Rico', 243),
('course_cd', 'I2', 'コロンビア', 'Colombia', 244),
('course_cd', 'I4', 'チェコスロバキア', 'Czechoslovakia', 245),
('course_cd', 'I6', 'チェコ', 'Czech Republic', 246),
('course_cd', 'I8', 'スロバキア', 'Slovakia', 247),
('course_cd', 'J0', 'エクアドル', 'Ecuador', 248),
('course_cd', 'J2', 'ギリシャ', 'Greece', 249),
('course_cd', 'J4', 'マレーシア', 'Malaysia', 250),
('course_cd', 'J6', 'メキシコ', 'Mexico', 251),
('course_cd', 'J8', 'モロッコ', 'Morocco', 252),
('course_cd', 'K0', 'パキスタン', 'Pakistan', 253),
('course_cd', 'K2', 'ポーランド', 'Poland', 254),
('course_cd', 'K4', 'パラグアイ', 'Paraguay', 255),
('course_cd', 'K6', 'サウジアラビア', 'Saudi Arabia', 256),
('course_cd', 'K8', 'キプロス', 'Cyprus', 257),
('course_cd', 'L0', 'タイ', 'Thailand', 258),
('course_cd', 'L2', 'ウクライナ', 'Ukraine', 259),
('course_cd', 'L4', 'ベネズエラ', 'Venezuela', 260),
('course_cd', 'L6', 'ユーゴスラビア', 'Yugoslavia', 261),
('course_cd', 'L8', 'デンマーク', 'Denmark', 262),
('course_cd', 'M0', 'シンガポール', 'Singapore', 263),
('course_cd', 'M2', 'マカオ', 'Macau', 264),
('course_cd', 'M4', 'オーストリア', 'Austria', 265),
('course_cd', 'M6', 'ヨルダン', 'Jordan', 266),
('course_cd', 'M8', 'カタール', 'Qatar', 267),
('course_cd', 'N0', '東ドイツ', 'East Germany', 268),
('course_cd', 'N2', 'バーレーン', 'Bahrain', 269),
('course_cd', 'N4', 'カザフスタン', 'Kazakhstan', 270),
('course_cd', 'N6', 'モーリシャス', 'Mauritius', 271);

-- ============================================
-- 東西所属コード（region_cd）
-- ============================================
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('region_cd', '1', '関東', 'East (Kanto)', 1),
('region_cd', '2', '関西', 'West (Kansai)', 2),
('region_cd', '3', '地方', 'Regional', 3),
('region_cd', '4', '外国', 'Foreign', 4);

-- ============================================
-- 脚質コード（running_style_type）
-- ============================================
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('running_style_type', '1', '逃げ', 'Front Runner', 1),
('running_style_type', '2', '先行', 'Stalker', 2),
('running_style_type', '3', '差し', 'Closer', 3),
('running_style_type', '4', '追込', 'Deep Closer', 4),
('running_style_type', '5', '自在', 'Versatile', 5);

-- ============================================
-- 異常区分コード（exception_cd）
-- ============================================
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('exception_cd', '0', '異常なし', 'No Exception', 1),
('exception_cd', '1', '出走取消', 'Scratched', 2),
('exception_cd', '2', '発走除外', 'Excluded at Start', 3),
('exception_cd', '3', '競走除外', 'Excluded from Race', 4),
('exception_cd', '4', '競走中止', 'Did Not Finish', 5),
('exception_cd', '5', '失格', 'Disqualified', 6),
('exception_cd', '6', '落馬再騎乗', 'Fell and Remounted', 7);

-- ============================================
-- 重量種別コード（weight_class_cd）
-- ============================================
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('weight_class_cd', '1', '定量', 'Set Weight', 1),
('weight_class_cd', '2', '別定', 'Weight for Age', 2),
('weight_class_cd', '3', '馬齢', 'Age Weight', 3),
('weight_class_cd', '4', 'ハンデ', 'Handicap', 4);

-- ============================================
-- 競走種別コード（race_class_cd）
-- ============================================
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('race_class_cd', '11', '2歳', '2yo', 1),
('race_class_cd', '12', '3歳', '3yo', 2),
('race_class_cd', '13', '3歳以上', '3yo+', 3),
('race_class_cd', '14', '4歳以上', '4yo+', 4),
('race_class_cd', '20', '障害', 'Hurdle/Steeplechase', 10);

-- ============================================
-- 品種コード（breed_cd）
-- ============================================
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('breed_cd', '1', 'サラブレッド', 'Thoroughbred', 1),
('breed_cd', '2', 'アラブ', 'Arabian', 2),
('breed_cd', '3', 'アングロアラブ', 'Anglo-Arabian', 3),
('breed_cd', '4', 'サラブレッド系', 'Thoroughbred Type', 4),
('breed_cd', '5', 'アラブ系', 'Arabian Type', 5);

-- ============================================
-- 毛色コード（coat_color_cd）
-- ============================================
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('coat_color_cd', '01', '栗毛', 'Chestnut', 1),
('coat_color_cd', '02', '栃栗毛', 'Dark Chestnut', 2),
('coat_color_cd', '03', '鹿毛', 'Bay', 3),
('coat_color_cd', '04', '黒鹿毛', 'Dark Bay', 4),
('coat_color_cd', '05', '青鹿毛', 'Brown', 5),
('coat_color_cd', '06', '青毛', 'Black', 6),
('coat_color_cd', '07', '芦毛', 'Grey', 7),
('coat_color_cd', '08', '白毛', 'White', 8);

-- ============================================
-- 所属コード（belonging_cd）
-- ============================================
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('belonging_cd', '1', 'JRA（関東）', 'JRA (East)', 1),
('belonging_cd', '2', 'JRA（関西）', 'JRA (West)', 2),
('belonging_cd', '3', '地方競馬（NAR）', 'NAR (Regional)', 3),
('belonging_cd', '4', '外国', 'Overseas', 4);
```

### code_typeとフィールド名の対応表

`code_masters`テーブルの`code_type`と実際のデータベースフィールド名の対応関係を以下に示す。

**凡例**:
* ✅: `code_masters`テーブルに定義済み
* ⚠️: `code_masters`テーブルに未定義（将来追加予定またはJV-Dataコード体系に依存）

| code_type | 対応フィールド | テーブル | 説明 | 状態 |
|-----------|--------------|---------|------|------|
| `grade_cd` | `grade_cd` | `races` | グレードコード（G1, G2, G3等） | ✅ |
| `track_cd` | `track_cd` | `races`, `race_entries` | トラックコード（芝・ダート等） | ✅ |
| `weather_cd` | `weather_cd` | `races` | 天候コード | ✅ |
| `track_condition_cd` | `track_condition_cd` | `races`, `race_entries` | 馬場状態コード | ✅ |
| `course_cd` | `course_cd` | `races`, `race_entries`, `courses` | 競馬場コード | ✅ |
| `belonging_cd` | `belonging_cd` | `horses`, `jockeys`, `trainers`, `owners` | 所属コード（関東・関西・地方・外国） | ✅ |
| `region_cd` | `region_cd` | `jockeys`, `trainers` | 東西所属コード（`belonging_cd`に統合予定） | ✅ |
| `weekday_cd` | `weekday_cd` | `races` | 曜日コード | ✅ |
| `weight_class_cd` | `weight_class_cd` | `races`, `race_entries` | 重量種別コード（ハンデ・別定等） | ✅ |
| `race_class_cd` | `race_class_cd` | `races` | 競走種別コード（2歳・3歳等） | ✅ |
| `breed_cd` | `breed_cd` | `horses`, `race_entries` | 品種コード（サラブレッド等） | ✅ |
| `coat_color_cd` | `coat_color_cd` | `horses`, `race_entries` | 毛色コード | ✅ |
| `horse_gender_cd` | `gender_cd` | `horses` | 馬の性別コード（牡・牝・セン） | ✅ |
| `person_gender_cd` | `gender_cd` | `jockeys` | 人の性別コード（男・女） | ✅ |
| `exception_cd` | `exception_cd` | `race_entries` | 異常区分コード（取消・除外等） | ✅ |
| `running_style_type` | `running_style_type` | `race_entries`, `horses_detail` | 脚質コード（逃げ・先行等） | ✅ |
| `tresen_kubun_cd` | `training_center_type` | `training_records` | トレセン区分コード（栗東・美浦） | ✅ |
| `apprentice_cd` | `apprentice_cd` | `race_entries`, `jockeys` | 見習コード（減量特典: ☆, △, ▲等） | ⚠️ |
| `license_cd` | `license_cd` | `jockeys` | 騎乗資格コード | ⚠️ |
| `qualification_cd` | `qualification_cd` | `races` | 競走記号コード（○指、○抽等） | ⚠️ |
| `horse_sign_cd` | `horse_sign_cd` | `race_entries` | 馬記号コード | ⚠️ |
| `blinker` | `blinker` | `race_entries` | ブリンカー使用区分 | ⚠️ |
| `course_type_cd` | `course_type_cd` | `races` | コース区分コード | ⚠️ |

**使用時の注意**:

* `code_type`は`code_masters`テーブルで管理されるコード種別名
* 実際のフィールド名は、テーブル定義に従う（例: `horses.gender_cd`は`horse_gender_cd`の`code_type`に対応）
* アプリケーション開発時は、この対応表を参照して適切な`code_type`を指定すること
* ⚠️マークのコード値は、`code_masters`テーブルに未定義のため、アプリケーション側でEnumとして定義する必要がある

**未定義コード値の扱い**:

以下のコード値は、`code_masters`テーブルに未定義であるが、データベースフィールドとして存在する：

1. **`apprentice_cd`（見習コード）**:
   * JV-Data Code 2303に定義されているが、`code_masters`には未登録
   * 値: `'0'`（なし）, `'1'`（☆: 1kg減）, `'2'`（△: 2kg減）, `'3'`（▲: 3kg減）
   * アプリケーション側でEnumとして定義することを推奨

2. **`license_cd`（騎乗資格コード）**:
   * JV-Data仕様に定義されているが、`code_masters`には未登録
   * アプリケーション側でEnumとして定義することを推奨

3. **`qualification_cd`（競走記号コード）**:
   * JV-Data Code 2008に定義されているが、`code_masters`には未登録
   * 値: `'001'`, `'A01'`等（可変長）
   * アプリケーション側でEnumとして定義することを推奨

4. **`horse_sign_cd`（馬記号コード）**:
   * JV-Data仕様に定義されているが、`code_masters`には未登録
   * アプリケーション側でEnumとして定義することを推奨

5. **`blinker`（ブリンカー使用区分）**:
   * JV-Data仕様に定義されているが、`code_masters`には未登録
   * アプリケーション側でEnumとして定義することを推奨

6. **`course_type_cd`（コース区分コード）**:
   * JV-Data Code 2002に定義されているが、`code_masters`には未登録
   * アプリケーション側でEnumとして定義することを推奨

**将来の改善案**:

未定義のコード値についても、`code_masters`テーブルに登録することで、一元管理が可能になる。ただし、以下の点を考慮する必要がある：

1. **JV-Data仕様書との照合**: JV-Data仕様書（`materials/JVData_Specifications_code.csv`）と照合し、すべてのコード値を確認
2. **コード値の追加**: 確認したコード値を`code_masters`テーブルに追加
3. **アプリケーション側のEnum更新**: `code_masters`に追加したコード値に対応するEnumを更新

### 使用例

```sql
-- グレード名を取得するJOIN
SELECT 
    r.race_id,
    r.race_name,
    r.grade_cd,
    cm.code_name AS grade_name,
    cm.code_name_eng AS grade_name_eng
FROM races r
LEFT JOIN code_masters cm ON cm.code_type = 'grade_cd' AND cm.code_value = r.grade_cd
WHERE r.grade_cd IN ('1', '2', '3');

-- 天候・馬場状態を日本語で取得
SELECT 
    r.race_id,
    r.race_name,
    wc.code_name AS weather,
    tc.code_name AS track_condition
FROM races r
LEFT JOIN code_masters wc ON wc.code_type = 'weather_cd' AND wc.code_value = r.weather_cd
LEFT JOIN code_masters tc ON tc.code_type = 'track_condition_cd' AND tc.code_value = r.track_condition_cd;

-- 特定コード種別の一覧を取得
SELECT code_value, code_name, code_name_eng 
FROM code_masters 
WHERE code_type = 'course_cd' 
ORDER BY display_order;
```

**設計方針**:

* コード値の意味をデータベース内で一元管理
* アプリケーションでのハードコーディングを回避
* 多言語対応（日本語・英語）
* 表示順序の管理が可能

**優先度**: 中（データの可読性向上、アプリケーション開発効率向上）

### JV-Data仕様書との照合方法

`code_masters`テーブルのコード体系がJV-Data仕様書と完全に一致していることを確認するため、以下の手順を実施する。

#### 照合手順

1. **JV-Data仕様書の確認**:
   * `materials/JVData_Specifications_code.csv`を参照し、JV-Dataで定義されている全コード体系を確認

2. **不足コードの検出**:

   ```sql
   -- 例: 未知のコード値が出現した場合の検出
   SELECT DISTINCT 
       r.grade_cd AS unknown_code,
       'grade_cd' AS code_type,
       COUNT(*) AS occurrence_count
   FROM races r
   LEFT JOIN code_masters cm 
       ON cm.code_type = 'grade_cd' AND cm.code_value = r.grade_cd
   WHERE cm.code_value IS NULL
     AND r.grade_cd IS NOT NULL
   GROUP BY r.grade_cd;
   ```

3. **コード体系の完全性検証**:
   * 定期的に（月次推奨）、未知コードの検出クエリを実行
   * 検出された未知コードは`error_logs`に記録し、`code_masters`に追加を検討

4. **コード値の整合性確認**:

   ```sql
   -- 各コード種別の整合性確認クエリ例
   -- grade_cdの整合性確認
   SELECT 
       r.grade_cd,
       COUNT(*) AS race_count,
       CASE 
           WHEN cm.code_value IS NULL THEN 'UNKNOWN'
           ELSE 'KNOWN'
       END AS status
   FROM races r
   LEFT JOIN code_masters cm 
       ON cm.code_type = 'grade_cd' AND cm.code_value = r.grade_cd
   WHERE r.grade_cd IS NOT NULL
   GROUP BY r.grade_cd, cm.code_value
   ORDER BY race_count DESC;
   ```

**注意事項**:

* 未知コードが検出された場合、即座に`code_masters`に追加するのではなく、JV-Data仕様書との照合を実施
* 仕様書に存在しないコードは、JV-Dataの仕様変更の可能性があるため、`error_logs`に記録し、管理者に通知
* 地方・海外競馬のコードは、JV-Data仕様書に含まれていない場合があるため、必要に応じて`code_masters`に追加

### コード体系の完全性確認手順

`code_masters`テーブルのコード体系がJV-Data仕様書と完全に一致していることを確認するための手順を以下に示す。

#### 手順1: JV-Data仕様書の読み込み

1. `materials/JVData_Specifications_code.csv`を読み込む
2. 各コード種別（`code_type`）ごとに、JV-Dataで定義されている全コード値を抽出

#### 手順2: 不足コードの検出

```sql
-- 例: grade_cdの不足コード検出
-- JV-Data仕様書に定義されているコード値と、code_mastersに登録されているコード値を比較

-- 1. JV-Data仕様書から取得したコード値リスト（仮想テーブル）
WITH jv_spec_codes AS (
    SELECT '1' AS code_value UNION ALL
    SELECT '2' UNION ALL
    SELECT '3' UNION ALL
    SELECT '4' UNION ALL
    SELECT '5' UNION ALL
    SELECT '0' UNION ALL
    SELECT ' '  -- スペース
)
-- 2. code_mastersに存在しないコード値を検出
SELECT 
    'grade_cd' AS code_type,
    jv.code_value AS missing_code
FROM jv_spec_codes jv
LEFT JOIN code_masters cm 
    ON cm.code_type = 'grade_cd' AND cm.code_value = jv.code_value
WHERE cm.code_value IS NULL;
```

#### 手順3: 未知コードの検出

実際のデータに出現しているが、`code_masters`に登録されていないコード値を検出する。

```sql
-- 例: racesテーブルに出現している未知のgrade_cdを検出
SELECT DISTINCT 
    r.grade_cd AS unknown_code,
    'grade_cd' AS code_type,
    COUNT(*) AS occurrence_count,
    MIN(r.date) AS first_occurrence,
    MAX(r.date) AS last_occurrence
FROM races r
LEFT JOIN code_masters cm 
    ON cm.code_type = 'grade_cd' AND cm.code_value = r.grade_cd
WHERE cm.code_value IS NULL
  AND r.grade_cd IS NOT NULL
GROUP BY r.grade_cd
ORDER BY occurrence_count DESC;
```

#### 手順4: コード体系の完全性検証スクリプト

定期的に実行する検証スクリプトの例：

```sql
-- 全コード種別の完全性検証
CREATE OR REPLACE FUNCTION verify_code_masters_completeness()
RETURNS TABLE (
    code_type VARCHAR,
    missing_count INTEGER,
    unknown_count INTEGER,
    status VARCHAR
) AS $$
BEGIN
    RETURN QUERY
    WITH code_types AS (
        SELECT DISTINCT code_type FROM code_masters
    ),
    missing_codes AS (
        -- 各コード種別ごとに、実際のデータに出現しているがcode_mastersに存在しないコードを検出
        SELECT 
            'grade_cd' AS code_type,
            COUNT(DISTINCT r.grade_cd) AS missing_count
        FROM races r
        LEFT JOIN code_masters cm 
            ON cm.code_type = 'grade_cd' AND cm.code_value = r.grade_cd
        WHERE cm.code_value IS NULL AND r.grade_cd IS NOT NULL
        
        UNION ALL
        
        SELECT 
            'track_cd' AS code_type,
            COUNT(DISTINCT r.track_cd) AS missing_count
        FROM races r
        LEFT JOIN code_masters cm 
            ON cm.code_type = 'track_cd' AND cm.code_value = r.track_cd
        WHERE cm.code_value IS NULL AND r.track_cd IS NOT NULL
        
        -- 他のコード種別も同様に追加
    )
    SELECT 
        ct.code_type,
        COALESCE(mc.missing_count, 0)::INTEGER AS missing_count,
        0::INTEGER AS unknown_count,  -- 未知コードの検出は別途実装
        CASE 
            WHEN COALESCE(mc.missing_count, 0) = 0 THEN 'OK'
            WHEN COALESCE(mc.missing_count, 0) <= 5 THEN 'WARNING'
            ELSE 'ERROR'
        END AS status
    FROM code_types ct
    LEFT JOIN missing_codes mc ON ct.code_type = mc.code_type;
END;
$$ LANGUAGE plpgsql;

-- 実行例
SELECT * FROM verify_code_masters_completeness();
```

#### 手順5: コード体系の更新

検出された不足コード・未知コードを`code_masters`に追加する。

```sql
-- 不足コードの追加例
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order)
VALUES 
    ('grade_cd', '6', '新設グレード', 'New Grade', 6)
ON CONFLICT (code_type, code_value) DO NOTHING;
```

**実行タイミング**:

* **初期構築時**: JV-Data仕様書との照合を実施し、全コードを`code_masters`に登録
* **定期検証（月次推奨）**: 未知コードの検出クエリを実行し、不足コードを追加
* **JV-Data仕様変更時**: 仕様変更情報を確認し、`code_masters`を更新

**注意事項**:

* 未知コードが大量に検出された場合（10件以上）、JV-Data仕様変更の可能性があるため、管理者に通知
* 地方・海外競馬のコードは、JV-Data仕様書に含まれていない場合があるため、必要に応じて`code_masters`に追加
* コード値の整合性確認は、データ品質メトリクスの一部として定期監視する
