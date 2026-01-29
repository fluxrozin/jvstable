# 補助テーブル定義

本章では、血統閉包、馬詳細情報、調教記録、統計マテリアライズドビューなどの補助テーブルの詳細な設計を記述する。

---

## 1. pedigree_closure (血統閉包テーブル)

複雑な血統分析（クロス判定、全兄弟クロスなど）を高速に行うための閉包テーブル（Closure Table）。
グラフ理論に基づき、すべての祖先・子孫関係を保持する。

**用途**:

* 5代前までのクロス判定（インブリード）
* 特定の祖先を持つ馬の検索
* 全兄弟・3/4同血の判定

```sql
CREATE TABLE pedigree_closure (
    ancestor_cd VARCHAR(10) NOT NULL,    -- 祖先馬コード（horses.horse_cd）
    descendant_cd VARCHAR(10) NOT NULL,  -- 子孫馬コード（horses.horse_cd）
    generation INTEGER NOT NULL,         -- 世代数（1=親, 2=祖父母, ..., 5=5代前）
    
    -- 検索効率化のための冗長フィールド（任意）
    ancestor_name VARCHAR(100),          -- 祖先馬名
    descendant_name VARCHAR(100),        -- 子孫馬名
    
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    -- 主キー
    PRIMARY KEY (ancestor_cd, descendant_cd, generation)
);

-- インデックス
-- 特定の祖先を持つ馬を探す（例: サンデーサイレンスの血を持つ馬）
CREATE INDEX idx_pedigree_closure_ancestor ON pedigree_closure(ancestor_cd, generation);
-- 特定の馬の全祖先を探す（クロス判定用）
CREATE INDEX idx_pedigree_closure_descendant ON pedigree_closure(descendant_cd, generation);
```

**データ構築と更新戦略（遅延更新）**:

* **課題**: Closure Tableの更新コストは高く、新馬登録時（INSERT）ごとのリアルタイム更新はロード処理のボトルネックとなる。
* **戦略**: **遅延バッチ更新（Delayed Batch Update）** を採用する。
  * `horses` テーブルへの取り込み時は `pedigree_closure` を更新しない。
  * JV-Dataのロード完了後、または夜間バッチにて、差分更新または全件再構築（`TRUNCATE` & `INSERT`）を行う。
  * 全件再構築でも数分程度で完了するため、複雑な差分管理よりもシンプルで堅牢な全件再構築を推奨する。

```sql
-- バッチ処理用: pedigree_closureの再構築プロシージャ
CREATE OR REPLACE PROCEDURE refresh_pedigree_closure()
LANGUAGE plpgsql
AS $$
BEGIN
    -- 既存データの削除（または一時テーブル作成→SWAP）
    TRUNCATE TABLE pedigree_closure;

    -- 再帰CTEによる全祖先取得と挿入
    INSERT INTO pedigree_closure (ancestor_cd, descendant_cd, generation)
    WITH RECURSIVE ancestor_tree AS (
        -- ベースケース: 直接の親（1世代前）
        SELECT 
            h.horse_cd AS descendant_cd,
            h.sire_cd AS ancestor_cd,
            1 AS generation
        FROM horses h
        WHERE h.sire_cd IS NOT NULL
        UNION ALL
        SELECT 
            h.horse_cd AS descendant_cd,
            h.dam_cd AS ancestor_cd,
            1 AS generation
        FROM horses h
        WHERE h.dam_cd IS NOT NULL
        
        UNION ALL
        
        -- 再帰ケース: 親の親（世代+1）
        SELECT 
            t.descendant_cd,
            h.sire_cd AS ancestor_cd,
            t.generation + 1
        FROM ancestor_tree t
        JOIN horses h ON t.ancestor_cd = h.horse_cd
        WHERE h.sire_cd IS NOT NULL AND t.generation < 5 -- 5代前まで
        UNION ALL
        SELECT 
            t.descendant_cd,
            h.dam_cd AS ancestor_cd,
            t.generation + 1
        FROM ancestor_tree t
        JOIN horses h ON t.ancestor_cd = h.horse_cd
        WHERE h.dam_cd IS NOT NULL AND t.generation < 5
    )
    SELECT DISTINCT ancestor_cd, descendant_cd, generation FROM ancestor_tree;
    
    -- 統計情報の更新
    ANALYZE pedigree_closure;
END;
$$;
```

---

## 2. horses_detail (馬詳細情報)

JV_UM_UMA構造体に対応する。馬の詳細情報（成績統計など）を管理する。

**注意**: 血統情報（3代血統まで）は`horses`テーブルに非正規化して保持しているため、`horses_detail`には累計成績や適性スコアなどの分析情報を保持する。

```sql
CREATE TABLE horses_detail (
    horse_cd VARCHAR(10) PRIMARY KEY,  -- 血統登録番号（horsesテーブルへの外部キー）
    
    -- ============================================
    -- 累計賞金
    -- ============================================
    total_prize_heichi BIGINT,           -- 累計賞金（平地）
    total_prize_shogai BIGINT,           -- 累計賞金（障害）
    
    -- ============================================
    -- 着回数統計（総合）
    -- ============================================
    total_starts INTEGER,                -- 総出走回数
    total_wins INTEGER,                  -- 総勝利回数
    total_seconds INTEGER,               -- 総2着回数
    total_thirds INTEGER,                -- 総3着回数
    
    -- 着回数統計（中央競馬）
    central_starts INTEGER,               -- 中央出走回数
    central_wins INTEGER,                -- 中央勝利回数
    central_seconds INTEGER,              -- 中央2着回数
    central_thirds INTEGER,              -- 中央3着回数
    
    -- 着回数統計（馬場別）
    turf_starts INTEGER,                 -- 芝出走回数
    turf_wins INTEGER,                   -- 芝勝利回数
    dirt_starts INTEGER,                  -- ダート出走回数
    dirt_wins INTEGER,                   -- ダート勝利回数
    
    -- 着回数統計（馬場状態別）
    good_starts INTEGER,                 -- 良出走回数
    good_wins INTEGER,                   -- 良勝利回数
    yielding_starts INTEGER,             -- 稍重出走回数
    yielding_wins INTEGER,               -- 稍重勝利回数
    soft_starts INTEGER,                 -- 重出走回数
    soft_wins INTEGER,                   -- 重勝利回数
    heavy_starts INTEGER,                -- 不良出走回数
    heavy_wins INTEGER,                  -- 不良勝利回数
    
    -- 着回数統計（距離別）
    sprint_starts INTEGER,               -- 短距離出走回数（1200m以下）
    sprint_wins INTEGER,                 -- 短距離勝利回数
    mile_starts INTEGER,                 -- マイル出走回数（1201-1800m）
    mile_wins INTEGER,                   -- マイル勝利回数
    middle_starts INTEGER,               -- 中距離出走回数（1801-2400m）
    middle_wins INTEGER,                 -- 中距離勝利回数
    long_starts INTEGER,                 -- 長距離出走回数（2401m以上）
    long_wins INTEGER,                   -- 長距離勝利回数
    
    -- 脚質傾向
    running_style_cd VARCHAR(1),         -- 脚質コード（逃げ、先行、差し、追込など）
    running_style_ratio DECIMAL(5,2),    -- 脚質傾向の割合（%）
    
    -- ============================================
    -- 機械学習用適性スコア（race_entriesから定期的に計算）
    -- ============================================
    -- コース適性（競馬場別）
    aptitude_tokyo DECIMAL(4, 3),         -- 東京適性スコア（0-1）
    aptitude_nakayama DECIMAL(4, 3),      -- 中山適性スコア（0-1）
    aptitude_hanshin DECIMAL(4, 3),       -- 阪神適性スコア（0-1）
    aptitude_kyoto DECIMAL(4, 3),         -- 京都適性スコア（0-1）
    aptitude_chukyo DECIMAL(4, 3),        -- 中京適性スコア（0-1）
    aptitude_kokura DECIMAL(4, 3),        -- 小倉適性スコア（0-1）
    aptitude_sapporo DECIMAL(4, 3),       -- 札幌適性スコア（0-1）
    aptitude_hakodate DECIMAL(4, 3),      -- 函館適性スコア（0-1）
    aptitude_niigata DECIMAL(4, 3),       -- 新潟適性スコア（0-1）
    aptitude_fukushima DECIMAL(4, 3),     -- 福島適性スコア（0-1）
    
    -- 距離適性
    aptitude_sprint DECIMAL(4, 3),        -- 短距離適性（〜1400m）（0-1）
    aptitude_mile DECIMAL(4, 3),          -- マイル適性（1401-1800m）（0-1）
    aptitude_middle DECIMAL(4, 3),        -- 中距離適性（1801-2200m）（0-1）
    aptitude_long DECIMAL(4, 3),          -- 長距離適性（2201m〜）（0-1）
    
    -- トラック適性
    aptitude_turf DECIMAL(4, 3),          -- 芝適性（0-1）
    aptitude_dirt DECIMAL(4, 3),          -- ダート適性（0-1）
    
    -- 馬場状態適性
    aptitude_good DECIMAL(4, 3),          -- 良馬場適性（0-1）
    aptitude_heavy DECIMAL(4, 3),         -- 重馬場適性（0-1）
    
    -- 適性スコア最終更新日
    aptitude_updated_at DATE,
    
    -- メタデータ
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    -- 外部キー制約
    FOREIGN KEY (horse_cd) REFERENCES horses(horse_cd) ON DELETE CASCADE
);
```

### 適性スコア（aptitude_*）の計算方法

`horses_detail`テーブルの`aptitude_*`フィールドは、`race_entries`テーブルから定期的に計算される機械学習用の適性スコアである。

#### 計算ロジック

**基本方針**: 各条件（競馬場、距離、トラック、馬場状態）での成績を0-1の範囲で正規化したスコアとして保持する。

**計算式**:

```sql
-- コース適性スコアの計算例（東京適性）
-- スコア = (勝利回数 × 3 + 2着回数 × 2 + 3着回数 × 1) / (出走回数 × 3)
-- ただし、出走回数が3回未満の場合は信頼性が低いため、NULLとする

UPDATE horses_detail hd
SET aptitude_tokyo = (
    SELECT 
        CASE 
            WHEN COUNT(*) >= 3 THEN
                (COUNT(*) FILTER (WHERE re.post_final_position = 1) * 3.0 +
                 COUNT(*) FILTER (WHERE re.post_final_position = 2) * 2.0 +
                 COUNT(*) FILTER (WHERE re.post_final_position = 3) * 1.0) / 
                (COUNT(*) * 3.0)
            ELSE NULL
        END
    FROM race_entries re
    JOIN races r ON re.race_id = r.race_id
    WHERE re.horse_cd = hd.horse_cd
      AND r.course_cd = '05'  -- 東京競馬場
      AND re.post_final_position IS NOT NULL
)
WHERE hd.horse_cd IN (SELECT DISTINCT horse_cd FROM race_entries);
```

**距離適性スコアの計算**:

```sql
-- 短距離適性（〜1400m）の計算例
UPDATE horses_detail hd
SET aptitude_sprint = (
    SELECT 
        CASE 
            WHEN COUNT(*) >= 3 THEN
                (COUNT(*) FILTER (WHERE re.post_final_position = 1) * 3.0 +
                 COUNT(*) FILTER (WHERE re.post_final_position = 2) * 2.0 +
                 COUNT(*) FILTER (WHERE re.post_final_position = 3) * 1.0) / 
                (COUNT(*) * 3.0)
            ELSE NULL
        END
    FROM race_entries re
    JOIN races r ON re.race_id = r.race_id
    WHERE re.horse_cd = hd.horse_cd
      AND r.distance <= 1400
      AND re.post_final_position IS NOT NULL
)
WHERE hd.horse_cd IN (SELECT DISTINCT horse_cd FROM race_entries);
```

**トラック適性スコアの計算**:

```sql
-- 芝適性の計算例
UPDATE horses_detail hd
SET aptitude_turf = (
    SELECT 
        CASE 
            WHEN COUNT(*) >= 3 THEN
                (COUNT(*) FILTER (WHERE re.post_final_position = 1) * 3.0 +
                 COUNT(*) FILTER (WHERE re.post_final_position = 2) * 2.0 +
                 COUNT(*) FILTER (WHERE re.post_final_position = 3) * 1.0) / 
                (COUNT(*) * 3.0)
            ELSE NULL
        END
    FROM race_entries re
    JOIN races r ON re.race_id = r.race_id
    WHERE re.horse_cd = hd.horse_cd
      AND r.track_cd LIKE '1%'  -- 芝トラック（10-22）
      AND re.post_final_position IS NOT NULL
)
WHERE hd.horse_cd IN (SELECT DISTINCT horse_cd FROM race_entries);
```

**馬場状態適性スコアの計算**:

```sql
-- 良馬場適性の計算例
UPDATE horses_detail hd
SET aptitude_good = (
    SELECT 
        CASE 
            WHEN COUNT(*) >= 3 THEN
                (COUNT(*) FILTER (WHERE re.post_final_position = 1) * 3.0 +
                 COUNT(*) FILTER (WHERE re.post_final_position = 2) * 2.0 +
                 COUNT(*) FILTER (WHERE re.post_final_position = 3) * 1.0) / 
                (COUNT(*) * 3.0)
            ELSE NULL
        END
    FROM race_entries re
    JOIN races r ON re.race_id = r.race_id
    WHERE re.horse_cd = hd.horse_cd
      AND r.track_condition_cd = '1'  -- 良
      AND re.post_final_position IS NOT NULL
)
WHERE hd.horse_cd IN (SELECT DISTINCT horse_cd FROM race_entries);
```

#### 更新タイミング

適性スコアは以下のタイミングで更新する：

1. **定期バッチ（週次推奨）**: レース結果確定後、週次で全馬の適性スコアを再計算
2. **新規出走後**: 新規出走が発生した馬のみ、適性スコアを更新（増分更新）

**更新ストアドプロシージャ**:

```sql
-- 全適性スコアを更新するストアドプロシージャ
CREATE OR REPLACE PROCEDURE update_aptitude_scores()
LANGUAGE plpgsql AS $$
BEGIN
    -- コース適性（競馬場別）
    -- 東京、中山、阪神、京都、中京、小倉、札幌、函館、新潟、福島
    -- ... (上記のUPDATE文を各競馬場ごとに実行)
    
    -- 距離適性
    -- 短距離、マイル、中距離、長距離
    -- ... (上記のUPDATE文を各距離区分ごとに実行)
    
    -- トラック適性
    -- 芝、ダート
    -- ... (上記のUPDATE文を各トラックごとに実行)
    
    -- 馬場状態適性
    -- 良、重
    -- ... (上記のUPDATE文を各馬場状態ごとに実行)
    
    -- 更新日時を設定
    UPDATE horses_detail
    SET aptitude_updated_at = CURRENT_DATE
    WHERE aptitude_updated_at IS NULL 
       OR aptitude_updated_at < CURRENT_DATE - INTERVAL '7 days';
    
    RAISE NOTICE 'Aptitude scores updated at %', NOW();
END;
$$;
```

**注意事項**:

* 出走回数が3回未満の場合は、信頼性が低いため`NULL`とする
* 適性スコアは0-1の範囲で正規化される（1.0が最高、0.0が最低）
* 計算式は必要に応じて調整可能（重み付けの変更等）

-- 3代血統検索用インデックス（必要に応じて追加）
CREATE INDEX idx_horses_detail_sire_sire_sire ON horses_detail(sire_sire_sire_cd);
CREATE INDEX idx_horses_detail_dam_sire_sire ON horses_detail(dam_sire_sire_cd);

```

**設計方針**:

* `horses`テーブルとは1対1の関係（`horse_cd`が主キーかつ外部キー）
* **2代血統**は`horses`テーブルに非正規化（高頻度アクセス）
* **3代血統**は`horses_detail`テーブルに保持（低頻度アクセス）
* 着回数統計は各種条件での成績分析に有用

**horses_detailとmv_horse_statisticsの使い分け**:

| テーブル | データソース | 更新タイミング | 用途 |
|---------|-------------|--------------|------|
| `horses_detail` | JV-Data（JV_UM_UMA構造体） | JV-Data取り込み時 | JRA公式の統計情報、条件別（馬場状態・距離）の詳細成績 |
| `mv_horse_statistics` | `race_entries`テーブルから自動集計 | 定期REFRESH（週次推奨） | 実績ベースの統計、勝率・連対率・複勝率の自動計算 |

* **公式データが必要な場合**: `horses_detail`を使用（JV-Dataから取得した正確な統計）
* **リアルタイム性が重要な場合**: `mv_horse_statistics`を使用（最新の出走結果を反映）

**優先度**: 中（詳細な血統分析に有用）

---

## 3. training_records (調教記録)

JV_HC_HANRO（坂路）およびJV_WC_WOOD（ウッドチップ等）構造体に対応する。調教情報を統合管理する。

**情報区分**: **事前情報**（レース前の調教記録）

**地方・海外競馬への対応 (Relaxed Constraints)**:
地方競馬や海外競馬の場合、詳細な調教データが存在しない、またはフォーマットが異なる場合が多い。
そのため、`training_time` や `training_center_type` などのカラムは `NULL` を許容し、厳格な外部キー制約によるエラー落ちを防ぐ設計とする。

**設計判断**: 時系列データであり、コース（坂路・ウッド等）によって計測区間が異なるため、タイム情報はJSONBで柔軟に保持する設計とする。

```sql
CREATE TABLE training_records (
    id SERIAL PRIMARY KEY,
    horse_cd VARCHAR(10) NOT NULL REFERENCES horses(horse_cd),
    training_date DATE NOT NULL,          -- 調教年月日
    training_time VARCHAR(4),             -- 調教時刻（HHMM、地方競馬では不明な場合あり -> NULL許容）
    training_timestamp TIMESTAMP,         -- 調教日時（TIMESTAMP型、時系列クエリ用）
    training_center_type VARCHAR(1),      -- トレセン区分（1:栗東, 2:美浦 等、地方競馬では不明 -> NULL許容）
    
    -- コース情報（ウッドチップ対応）
    course_type VARCHAR(1) NOT NULL,      -- コース区分（坂路, ウッド, ダート, 芝, ポリトラック等、JV_WC_WOOD.Course）
    track_direction VARCHAR(1),           -- コース周回方向（JV_WC_WOOD.BabaAround、直線等はNULLあり）
    baba_condition VARCHAR(1),            -- 馬場状態（別途取得可能な場合）
    
    -- タイム情報（JSONB配列化）
    -- 距離・区間がコースにより異なるためJSONBで柔軟に管理
    -- 例: [{"distance": 800, "time": 52.1, "lap": 12.5}, ...]
    lap_times JSONB,
    
    -- 検索用主要タイム（ラスト1F, 4F計）
    furlong_4_time VARCHAR(4),            -- 4ハロンタイム累計（検索用）
    lap_1_time VARCHAR(3),                -- ラスト1F（検索用）
    
    -- 調教評価・コメント
    evaluation_rank VARCHAR(2),           -- 調教評価（A, B+, B, C等）
    training_comment TEXT,                -- 調教コメント（短評）
    
    -- 出走レースID（ETL/バッチ処理で推定・設定）
    -- 紐付けルール: 調教日以降、最も近い同馬の出走レースIDを設定（例: 30日以内）
    -- これにより、JOIN training_records ON training_records.race_id = race_entries.race_id が可能となり、
    -- クエリコストを劇的に削減できる。
    race_id VARCHAR(12),                       -- ターゲットとなるレースID（推定、YYYYKKJJRRNN形式、NULL許容）
    
    -- メタデータ
    source_type VARCHAR(10),              -- 情報源（'HANRO' or 'WOOD'）
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    -- 同じ馬の同じ日時の調教記録の重複を防止
    UNIQUE(horse_cd, training_date, training_time, course_type)
);

-- 基本インデックス
CREATE INDEX idx_training_records_horse_cd ON training_records(horse_cd);
CREATE INDEX idx_training_records_race_id ON training_records(race_id);
CREATE INDEX idx_training_records_training_date ON training_records(training_date);
CREATE INDEX idx_training_records_training_timestamp ON training_records(training_timestamp);

-- 時系列クエリ用の複合インデックス（最新の調教記録を高速取得）
CREATE INDEX idx_training_records_horse_timestamp ON training_records(horse_cd, training_timestamp DESC);

-- 日付範囲検索用
CREATE INDEX idx_training_records_horse_date ON training_records(horse_cd, training_date DESC);
```

### training_records.race_id の推定ロジック詳細

`training_records`テーブルの`race_id`フィールドは、調教記録と出走レースを紐付けるための推定値である。

#### 推定ロジック

**基本方針**: 調教日以降、最も近い同馬の出走レースIDを設定する。

**具体的な推定手順**:

1. **対象レースの特定**:
   * 調教日（`training_date`）以降のレースを対象とする
   * 同一馬（`horse_cd`）の出走レースのみを対象とする
   * 調教日から30日以内のレースを優先的に対象とする（超過する場合は最も近いレースを選択）

2. **推定ロジックの実装**:

```sql
-- training_records.race_idの推定・更新クエリ
UPDATE training_records tr
SET race_id = (
    SELECT re.race_id
    FROM race_entries re
    JOIN races r ON re.race_id = r.race_id
    WHERE re.horse_cd = tr.horse_cd
      AND r.date >= tr.training_date  -- 調教日以降
      AND r.date <= tr.training_date + INTERVAL '30 days'  -- 30日以内
    ORDER BY r.date ASC  -- 最も近いレース
    LIMIT 1
)
WHERE tr.race_id IS NULL
  AND tr.training_date IS NOT NULL;
```

**複数のレース候補がある場合の処理**:

* **優先順位1**: 調教日から最も近いレース（日付の昇順）
* **優先順位2**: 同じ日付に複数のレースがある場合は、レース番号が小さい方（1R優先）

**紐付けできない場合の処理**:

以下の場合は`race_id`を`NULL`のまま保持する：

1. 調教日以降に同馬の出走レースが存在しない場合
2. 調教日が未来の日付の場合（データ不整合の可能性）
3. 地方・海外競馬の調教記録で、JRAレースに紐付けできない場合

**更新タイミング**:

1. **ETL処理時**: 調教記録取り込み時に、既存の出走レースと紐付けを試行
2. **定期バッチ（日次）**: 新規出走レースが追加された後、未紐付けの調教記録を再評価

**注意事項**:

* `race_id`は推定値であるため、100%正確ではない可能性がある
* 複数のレース候補がある場合、最も近いレースを選択するが、実際の紐付けが間違っている可能性がある
* アプリケーション側では、`race_id`が`NULL`の場合も適切にハンドリングすること

---

## 4. 統計マテリアライズドビュー

統計データは`race_entries`テーブルから集計可能なため、**マテリアライズドビュー**として実装する。これによりデータの二重管理を回避し、整合性を確保する。

### 4-1. mv_horse_statistics (馬統計情報)

JV_CK_UMA構造体に対応する。馬の出走別着度数統計を管理する。

```sql
CREATE MATERIALIZED VIEW mv_horse_statistics AS
SELECT 
    horse_cd,
    -- 出走回数統計
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE post_final_position = 2) AS total_seconds,
    COUNT(*) FILTER (WHERE post_final_position = 3) AS total_thirds,
    COUNT(*) FILTER (WHERE post_final_position = 4) AS total_fourths,
    COUNT(*) FILTER (WHERE post_final_position = 5) AS total_fifths,
    COUNT(*) FILTER (WHERE post_final_position > 5) AS total_below_fifth,
    -- 勝率・連対率・複勝率
    ROUND(COUNT(*) FILTER (WHERE post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    ROUND(COUNT(*) FILTER (WHERE post_final_position <= 2)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS place_rate,
    ROUND(COUNT(*) FILTER (WHERE post_final_position <= 3)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS show_rate,
    -- 最終更新日
    MAX(race_date) AS last_race_date
FROM race_entries
WHERE post_final_position IS NOT NULL
GROUP BY horse_cd;

-- ユニークインデックス（CONCURRENTLY REFRESHに必要）
CREATE UNIQUE INDEX idx_mv_horse_statistics_pk ON mv_horse_statistics(horse_cd);
CREATE INDEX idx_mv_horse_statistics_wins ON mv_horse_statistics(total_wins DESC);
CREATE INDEX idx_mv_horse_statistics_starts ON mv_horse_statistics(total_starts DESC);

-- 定期的に更新（レース結果確定後に実行）
-- REFRESH MATERIALIZED VIEW CONCURRENTLY mv_horse_statistics;
```

### 4-2. mv_jockey_statistics (騎手統計情報)

JV_CK_KISYU構造体に対応する。騎手の出走別着度数統計を管理する。

```sql
CREATE MATERIALIZED VIEW mv_jockey_statistics AS
SELECT 
    jockey_cd,
    -- 出走回数統計
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE post_final_position = 2) AS total_seconds,
    COUNT(*) FILTER (WHERE post_final_position = 3) AS total_thirds,
    COUNT(*) FILTER (WHERE post_final_position <= 3) AS total_top3,
    -- 勝率・連対率・複勝率
    ROUND(COUNT(*) FILTER (WHERE post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    ROUND(COUNT(*) FILTER (WHERE post_final_position <= 2)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS place_rate,
    ROUND(COUNT(*) FILTER (WHERE post_final_position <= 3)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS show_rate,
    -- 重賞成績
    COUNT(*) FILTER (WHERE post_final_position = 1 AND grade_cd IN ('1', '2', '3')) AS graded_wins,
    -- 最終騎乗日
    MAX(race_date) AS last_race_date
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE post_final_position IS NOT NULL
GROUP BY jockey_cd;

-- ユニークインデックス（CONCURRENTLY REFRESHに必要）
CREATE UNIQUE INDEX idx_mv_jockey_statistics_pk ON mv_jockey_statistics(jockey_cd);
CREATE INDEX idx_mv_jockey_statistics_wins ON mv_jockey_statistics(total_wins DESC);
CREATE INDEX idx_mv_jockey_statistics_starts ON mv_jockey_statistics(total_starts DESC);

-- 定期的に更新
-- REFRESH MATERIALIZED VIEW CONCURRENTLY mv_jockey_statistics;
```

### 4-3. mv_trainer_statistics (調教師統計情報)

JV_CK_CHOKYOSI構造体に対応する。調教師の出走別着度数統計を管理する。

```sql
CREATE MATERIALIZED VIEW mv_trainer_statistics AS
SELECT 
    trainer_cd,
    -- 出走回数統計
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE post_final_position = 2) AS total_seconds,
    COUNT(*) FILTER (WHERE post_final_position = 3) AS total_thirds,
    COUNT(*) FILTER (WHERE post_final_position <= 3) AS total_top3,
    -- 勝率・連対率・複勝率
    ROUND(COUNT(*) FILTER (WHERE post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    ROUND(COUNT(*) FILTER (WHERE post_final_position <= 2)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS place_rate,
    ROUND(COUNT(*) FILTER (WHERE post_final_position <= 3)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS show_rate,
    -- 重賞成績
    COUNT(*) FILTER (WHERE post_final_position = 1 AND grade_cd IN ('1', '2', '3')) AS graded_wins,
    -- 最終出走日
    MAX(race_date) AS last_race_date
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE post_final_position IS NOT NULL
GROUP BY trainer_cd;

-- ユニークインデックス（CONCURRENTLY REFRESHに必要）
CREATE UNIQUE INDEX idx_mv_trainer_statistics_pk ON mv_trainer_statistics(trainer_cd);
CREATE INDEX idx_mv_trainer_statistics_wins ON mv_trainer_statistics(total_wins DESC);
CREATE INDEX idx_mv_trainer_statistics_starts ON mv_trainer_statistics(total_starts DESC);

-- 定期的に更新
-- REFRESH MATERIALIZED VIEW CONCURRENTLY mv_trainer_statistics;
```

### 4-4. mv_jockey_trainer_statistics (騎手×調教師コンビ統計情報)

騎手と調教師の組み合わせによる成績統計を管理する。相性分析に利用する。

```sql
CREATE MATERIALIZED VIEW mv_jockey_trainer_statistics AS
SELECT 
    jockey_cd,
    trainer_cd,
    -- 出走回数統計
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE post_final_position = 2) AS total_seconds,
    COUNT(*) FILTER (WHERE post_final_position = 3) AS total_thirds,
    COUNT(*) FILTER (WHERE post_final_position <= 3) AS total_top3,
    -- 勝率・連対率・複勝率
    ROUND(COUNT(*) FILTER (WHERE post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    ROUND(COUNT(*) FILTER (WHERE post_final_position <= 2)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS place_rate,
    ROUND(COUNT(*) FILTER (WHERE post_final_position <= 3)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS show_rate,
    -- 最終コンビ結成日
    MAX(race_date) AS last_race_date
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE post_final_position IS NOT NULL
GROUP BY jockey_cd, trainer_cd;

-- ユニークインデックス（CONCURRENTLY REFRESHに必要）
CREATE UNIQUE INDEX idx_mv_jockey_trainer_statistics_pk ON mv_jockey_trainer_statistics(jockey_cd, trainer_cd);
CREATE INDEX idx_mv_jockey_trainer_statistics_wins ON mv_jockey_trainer_statistics(total_wins DESC);
CREATE INDEX idx_mv_jockey_trainer_statistics_starts ON mv_jockey_trainer_statistics(total_starts DESC);

-- 定期的に更新
-- REFRESH MATERIALIZED VIEW CONCURRENTLY mv_jockey_trainer_statistics;
```

### 4-5. mv_jockey_course_statistics (騎手別コース成績統計情報)

騎手の競馬場・トラック別成績統計を管理する。得意コース分析に利用する。

```sql
CREATE MATERIALIZED VIEW mv_jockey_course_statistics AS
SELECT 
    jockey_cd,
    course_cd,           -- 競馬場コード
    track_cd,            -- トラックコード（芝/ダート）
    -- 出走回数統計
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE post_final_position = 2) AS total_seconds,
    COUNT(*) FILTER (WHERE post_final_position = 3) AS total_thirds,
    COUNT(*) FILTER (WHERE post_final_position <= 3) AS total_top3,
    -- 勝率・連対率・複勝率
    ROUND(COUNT(*) FILTER (WHERE post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    ROUND(COUNT(*) FILTER (WHERE post_final_position <= 2)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS place_rate,
    ROUND(COUNT(*) FILTER (WHERE post_final_position <= 3)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS show_rate,
    -- 最終騎乗日
    MAX(race_date) AS last_race_date
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE post_final_position IS NOT NULL
GROUP BY jockey_cd, course_cd, track_cd;

-- ユニークインデックス（CONCURRENTLY REFRESHに必要）
CREATE UNIQUE INDEX idx_mv_jockey_course_statistics_pk ON mv_jockey_course_statistics(jockey_cd, course_cd, track_cd);
CREATE INDEX idx_mv_jockey_course_statistics_wins ON mv_jockey_course_statistics(total_wins DESC);
CREATE INDEX idx_mv_jockey_course_statistics_starts ON mv_jockey_course_statistics(total_starts DESC);

-- 定期的に更新
-- REFRESH MATERIALIZED VIEW CONCURRENTLY mv_jockey_course_statistics;
```

### マテリアライズドビューの更新戦略

```sql
-- 全統計ビューを一括更新するストアドプロシージャ
CREATE OR REPLACE PROCEDURE refresh_all_statistics()
LANGUAGE plpgsql AS $$
BEGIN
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_horse_statistics;
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_jockey_statistics;
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_trainer_statistics;
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_jockey_trainer_statistics;
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_jockey_course_statistics;
END;
$$;

-- 更新タイミング: レース結果確定後（通常は月曜日）
-- CALL refresh_all_statistics();
```

**設計方針**:

* **マテリアライズドビュー採用**: データの二重管理を回避し、整合性を保証
* **CONCURRENTLY REFRESH**: 更新中もSELECTが可能（ロックなし）
* **勝率・連対率・複勝率を追加**: 分析に有用な派生指標を事前計算
* **重賞成績を追加**: 重賞レースの勝利数を別途集計

**優先度**: 中

### 従来のテーブル方式との比較

| 観点 | テーブル方式 | マテリアライズドビュー方式 |
|-----|------------|------------------------|
| **データ整合性** | 手動同期が必要 | **自動保証（REFRESH時）** |
| **ストレージ** | 二重管理でストレージ増加 | **単一ソースから生成** |
| **更新コスト** | INSERT/UPDATE/DELETEごと | **定期的なREFRESH** |
| **参照速度** | 高速（事前計算済み） | 高速（事前計算済み） |
| **リアルタイム性** | 即時反映 | REFRESH後に反映 |

**推奨**: 競馬データは日次〜週次での更新頻度のため、マテリアライズドビュー方式が適切である。

---

## 5. error_logs (エラーログ)

ETL処理中のエラーやデータ品質問題を記録するテーブル。Fail-Soft設計の中核となる。

```sql
CREATE TABLE error_logs (
    id BIGSERIAL PRIMARY KEY,
    
    -- エラー発生源
    process_name VARCHAR(50) NOT NULL,    -- プロセス名（例: 'JV_Import_RA', 'Scraper_Netkeiba'）
    error_type VARCHAR(50) NOT NULL,      -- エラー種別（例: 'Validation', 'ForeignKey', 'Parse'）
    severity_level VARCHAR(10) DEFAULT 'ERROR', -- 重要度（'INFO', 'WARNING', 'ERROR', 'CRITICAL'）
    
    -- エラー詳細
    error_message TEXT NOT NULL,          -- エラーメッセージ
    stack_trace TEXT,                     -- スタックトレース（例外発生時）
    
    -- データコンテキスト
    source_table VARCHAR(50),             -- 対象テーブル名
    source_record_id VARCHAR(100),        -- 対象レコードID（複合キーの場合はJSON形式推奨）
    error_data JSONB,                     -- エラーに関連するデータペイロード
    
    -- 時刻
    occurred_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    resolved_at TIMESTAMP,                -- 解決日時（NULLなら未解決）
    resolution_note TEXT                  -- 解決時のメモ
);

-- インデックス
CREATE INDEX idx_error_logs_occurred_at ON error_logs(occurred_at DESC);
CREATE INDEX idx_error_logs_unresolved ON error_logs(occurred_at) WHERE resolved_at IS NULL;
CREATE INDEX idx_error_logs_process ON error_logs(process_name);
```

---

## 6. audit_logs (データ監査ログ)

マスタデータや重要なトランザクションデータの変更履歴を保持する。
`race_events`が「レースに関するビジネスイベント」を記録するのに対し、`audit_logs`は「データベース操作レベルの履歴」を記録する。

**記録対象（推奨）**:

* `horses`, `jockeys`, `trainers` 等のマスタデータの修正
* 手動オペレーションによるデータ修正

```sql
CREATE TABLE audit_logs (
    id BIGSERIAL PRIMARY KEY,
    
    table_name VARCHAR(50) NOT NULL,      -- 対象テーブル
    record_id VARCHAR(100) NOT NULL,      -- 対象レコードID
    operation VARCHAR(10) NOT NULL,       -- 操作（'INSERT', 'UPDATE', 'DELETE'）
    
    -- 変更内容（JSONBで差分を保持）
    old_values JSONB,                     -- 変更前の値（UPDATE/DELETE時）
    new_values JSONB,                     -- 変更後の値（INSERT/UPDATE時）
    
    -- 操作者情報
    changed_by VARCHAR(50),               -- 操作ユーザー/プロセス名
    changed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- インデックス
CREATE INDEX idx_audit_logs_table_record ON audit_logs(table_name, record_id);
CREATE INDEX idx_audit_logs_changed_at ON audit_logs(changed_at DESC);
```
