# 補助テーブル定義

本ドキュメントでは、血統閉包、馬詳細情報、調教記録、統計マテリアライズドビューなどの補助テーブルの詳細な設計を定義する。

---

## 目次

1. [pedigree_closure（血統閉包テーブル）](#1-pedigree_closure血統閉包テーブル)
2. [horses_detail（馬詳細情報）](#2-horses_detail馬詳細情報)
3. [training_records（調教記録）](#3-training_records調教記録)
4. [統計マテリアライズドビュー](#4-統計マテリアライズドビュー)
5. [error_logs（エラーログ）](#5-error_logsエラーログ)
6. [audit_logs（データ監査ログ）](#6-audit_logsデータ監査ログ)

---

## 1. pedigree_closure（血統閉包テーブル）

複雑な血統分析（クロス判定、全兄弟クロスなど）を高速に行うための閉包テーブル（Closure Table）である。

### 用途

- 5代前までのクロス判定（インブリード）
- 特定の祖先を持つ馬の検索
- 全兄弟・3/4同血の判定

```sql
CREATE TABLE pedigree_closure (
    ancestor_cd VARCHAR(10) NOT NULL,    -- 祖先馬コード
    descendant_cd VARCHAR(10) NOT NULL,  -- 子孫馬コード
    generation INTEGER NOT NULL,         -- 世代数（1=親, 2=祖父母, ..., 5=5代前）
    
    -- 検索効率化のための冗長フィールド
    ancestor_name VARCHAR(100),
    descendant_name VARCHAR(100),
    
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    PRIMARY KEY (ancestor_cd, descendant_cd, generation)
);

-- インデックス
CREATE INDEX idx_pedigree_closure_ancestor ON pedigree_closure(ancestor_cd, generation);
CREATE INDEX idx_pedigree_closure_descendant ON pedigree_closure(descendant_cd, generation);
```

### データ構築プロシージャ

遅延バッチ更新を採用する。horsesテーブルへの取り込み時は更新せず、夜間バッチで再構築する。

**リフレッシュ頻度とパフォーマンス**:

- **更新頻度**: 日次夜間バッチ（推奨: 毎日午前2時）
- **更新タイミング**:
  - 新規馬登録（JV_UM_UMA）が大量に取り込まれた後
  - 血統データの修正が行われた後
- **パフォーマンス特性**:
  - 全件再構築（`TRUNCATE` → `INSERT`）方式を採用
  - 10,000頭の馬データで約5-10秒で完了
  - 100,000頭の馬データで約1-2分で完了
- **更新方法**: `REFRESH MATERIALIZED VIEW CONCURRENTLY`と異なり、`TRUNCATE` → `INSERT`方式のため、更新中は一時的にデータが空になる
- **推奨**: 更新は低負荷時間帯（夜間）に実行する

```sql
CREATE OR REPLACE PROCEDURE refresh_pedigree_closure()
LANGUAGE plpgsql AS $$
DECLARE
    start_time TIMESTAMP;
    end_time TIMESTAMP;
    row_count INTEGER;
BEGIN
    start_time := NOW();
    
    TRUNCATE TABLE pedigree_closure;

    INSERT INTO pedigree_closure (ancestor_cd, descendant_cd, generation, ancestor_name, descendant_name)
    WITH RECURSIVE ancestor_tree AS (
        -- ベースケース: 直接の親
        SELECT h.horse_cd AS descendant_cd, h.sire_cd AS ancestor_cd, 1 AS generation,
               h.horse_name AS descendant_name, s.horse_name AS ancestor_name
        FROM horses h
        LEFT JOIN horses s ON h.sire_cd = s.horse_cd
        WHERE h.sire_cd IS NOT NULL
        UNION ALL
        SELECT h.horse_cd AS descendant_cd, h.dam_cd AS ancestor_cd, 1 AS generation,
               h.horse_name AS descendant_name, d.horse_name AS ancestor_name
        FROM horses h
        LEFT JOIN horses d ON h.dam_cd = d.horse_cd
        WHERE h.dam_cd IS NOT NULL
        
        UNION ALL
        
        -- 再帰ケース: 親の親
        SELECT t.descendant_cd, h.sire_cd AS ancestor_cd, t.generation + 1,
               t.descendant_name, s.horse_name AS ancestor_name
        FROM ancestor_tree t
        JOIN horses h ON t.ancestor_cd = h.horse_cd
        LEFT JOIN horses s ON h.sire_cd = s.horse_cd
        WHERE h.sire_cd IS NOT NULL AND t.generation < 5
        UNION ALL
        SELECT t.descendant_cd, h.dam_cd AS ancestor_cd, t.generation + 1,
               t.descendant_name, d.horse_name AS ancestor_name
        FROM ancestor_tree t
        JOIN horses h ON t.ancestor_cd = h.horse_cd
        LEFT JOIN horses d ON h.dam_cd = d.horse_cd
        WHERE h.dam_cd IS NOT NULL AND t.generation < 5
    )
    SELECT DISTINCT ancestor_cd, descendant_cd, generation, ancestor_name, descendant_name 
    FROM ancestor_tree;
    
    GET DIAGNOSTICS row_count = ROW_COUNT;
    ANALYZE pedigree_closure;
    
    end_time := NOW();
    RAISE NOTICE 'pedigree_closure refreshed: % rows inserted in %', row_count, end_time - start_time;
END;
$$;
```

### JV-Data からの構築（HN・SK）

`pedigree_closure` は、現行どおり **horses テーブル**（UM 由来の `sire_cd` / `dam_cd`）を元にした上記プロシージャで構築するほか、**JV-Data の繁殖馬マスタ（HN）と産駒マスタ（SK）** から直接構築することも可能である。

| 仕様 | レコード種別 | 主な項目 | 閉包への使われ方 |
|------|-------------|----------|------------------|
| １８．繁殖馬マスタ | HN (251B) | 繁殖登録番号(キー)、血統登録番号、父馬繁殖登録番号、母馬繁殖登録番号 | 繁殖登録番号↔血統登録番号の対応。親子は「父馬/母馬 繁殖登録番号」をHNで血統登録番号に変換して (ancestor_cd, descendant_cd, 1) を生成。HNのみで再帰すれば5代まで構築可能。 |
| １９．産駒マスタ | SK (208B) | 血統登録番号(キー)、3代血統 繁殖登録番号(14繰返×10B) | 血統登録番号=子孫、14位置=父・母・父父・父母・母父・母母・…・母母母。各位置の繁殖登録番号をHNで血統登録番号に変換し、(ancestor_cd, descendant_cd, generation) を生成。SKからは**3代**まで一括取得可能。 |

**対応関係の要点**

- **SK**: 項番13「3代血統 繁殖登録番号」は 父・母(1代)・父父・父母・母父・母母(2代)・父父父～母母母(3代)の順。各値は**繁殖登録番号**のため、HN の「繁殖登録番号→血統登録番号」で `ancestor_cd` に変換する。同一馬で繁殖登録番号が複数ある場合（HN仕様）は、HN側で1繁殖登録番号あたり1血統登録番号に正規化して利用する。
- **HN**: 項番4 繁殖登録番号(キー)、項番6 血統登録番号、項番18/19 父馬/母馬繁殖登録番号。父馬/母馬の繁殖登録番号をHNで血統登録番号に解決すれば generation=1 の組が得られる。その血統登録番号をキーにHNを再帰的に参照すれば、4・5代目まで拡張できる。
- **血統登録番号が初期値の祖先**（外国繁殖馬等、HN項番6の説明）は、`ancestor_cd` に変換できないため、該当する祖先は閉包に登録しないか NULL 扱いとする。

**運用上の選択**

- horses を UM で運用している場合は、現行どおり horses ベースの `refresh_pedigree_closure()` で問題ない。
- HN/SK を先行してロードする構成（繁殖系統のみ・血統分析専用など）では、HN+SK から閉包を構築する**代替ETL**を用意すれば、UM に依存せずに `pedigree_closure` を維持できる。

---

## 2. horses_detail（馬詳細情報）

JV_UM_UMA構造体に対応する。累計成績や適性スコアなどの分析情報を保持する。

```sql
CREATE TABLE horses_detail (
    horse_cd VARCHAR(10) PRIMARY KEY,
    
    -- 累計賞金
    total_prize_heichi BIGINT,
    total_prize_shogai BIGINT,
    
    -- 着回数統計（総合）
    total_starts INTEGER,
    total_wins INTEGER,
    total_seconds INTEGER,
    total_thirds INTEGER,
    
    -- 着回数統計（馬場別）
    turf_starts INTEGER,
    turf_wins INTEGER,
    dirt_starts INTEGER,
    dirt_wins INTEGER,
    
    -- 着回数統計（距離別）
    sprint_starts INTEGER,
    sprint_wins INTEGER,
    mile_starts INTEGER,
    mile_wins INTEGER,
    middle_starts INTEGER,
    middle_wins INTEGER,
    long_starts INTEGER,
    long_wins INTEGER,
    
    -- 脚質傾向
    running_style_cd VARCHAR(1),
    running_style_ratio DECIMAL(5,2),
    
    -- ============================================
    -- 機械学習用適性スコア（0-1）
    -- ============================================
    -- コース適性
    aptitude_tokyo DECIMAL(4, 3),
    aptitude_nakayama DECIMAL(4, 3),
    aptitude_hanshin DECIMAL(4, 3),
    aptitude_kyoto DECIMAL(4, 3),
    aptitude_chukyo DECIMAL(4, 3),
    aptitude_kokura DECIMAL(4, 3),
    aptitude_sapporo DECIMAL(4, 3),
    aptitude_hakodate DECIMAL(4, 3),
    aptitude_niigata DECIMAL(4, 3),
    aptitude_fukushima DECIMAL(4, 3),
    
    -- 距離適性
    aptitude_sprint DECIMAL(4, 3),
    aptitude_mile DECIMAL(4, 3),
    aptitude_middle DECIMAL(4, 3),
    aptitude_long DECIMAL(4, 3),
    
    -- トラック適性
    aptitude_turf DECIMAL(4, 3),
    aptitude_dirt DECIMAL(4, 3),
    
    -- 馬場状態適性
    aptitude_good DECIMAL(4, 3),
    aptitude_heavy DECIMAL(4, 3),
    
    aptitude_updated_at DATE,
    
    -- メタデータ
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    FOREIGN KEY (horse_cd) REFERENCES horses(horse_cd) ON DELETE CASCADE
);
```

### 更新タイミング

`horses_detail`テーブルは、以下のタイミングで更新される：

- **レース結果確定後の夜間バッチ**: レース結果が確定した後、夜間バッチ処理で累計成績（着回数、賞金等）を更新
- **週次バッチ**: 適性スコア（`aptitude_*`フィールド）を週次で再計算・更新
- **手動更新**: 必要に応じて`update_aptitude_scores()`プロシージャを手動実行可能

**更新頻度**:

- 累計成績: レース確定後、即座に更新（リアルタイム更新）
- 適性スコア: 週次更新（毎週日曜日の夜間バッチ）

### 適性スコア更新プロシージャ

```sql
CREATE OR REPLACE PROCEDURE update_aptitude_scores()
LANGUAGE plpgsql AS $$
BEGIN
    -- 東京適性スコアの計算例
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
          AND r.course_cd = '05'
          AND re.post_final_position IS NOT NULL
    );
    
    -- 他の適性スコアも同様に更新
    
    UPDATE horses_detail
    SET aptitude_updated_at = CURRENT_DATE
    WHERE aptitude_updated_at IS NULL 
       OR aptitude_updated_at < CURRENT_DATE - INTERVAL '7 days';
    
    RAISE NOTICE 'Aptitude scores updated at %', NOW();
END;
$$;
```

---

## 3. training_records（調教記録）

JV_HC_HANRO（坂路）およびJV_WC_WOOD（ウッドチップ等）構造体に対応する。

```sql
CREATE TABLE training_records (
    id SERIAL PRIMARY KEY,
    horse_cd VARCHAR(10) NOT NULL REFERENCES horses(horse_cd),
    training_date DATE NOT NULL,
    training_time VARCHAR(4),
    training_timestamp TIMESTAMP,
    training_center_type VARCHAR(1),    -- 1:栗東, 2:美浦
    
    -- コース情報
    course_type VARCHAR(1) NOT NULL,    -- 坂路, ウッド, ダート等
    track_direction VARCHAR(1),
    track_condition VARCHAR(1),  -- 調教馬場状態（JV ChokyoBaba）
    
    -- タイム情報（JSONB）
    lap_times JSONB,
    furlong_4_time VARCHAR(4),
    lap_1_time VARCHAR(3),
    
    -- 調教評価
    evaluation_rank VARCHAR(2),
    training_comment TEXT,
    
    -- 出走レースID（推定）
    race_id VARCHAR(12),
    
    -- メタデータ
    source_type VARCHAR(10),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    UNIQUE(horse_cd, training_date, training_time, course_type)
);

-- インデックス
CREATE INDEX idx_training_records_horse_cd ON training_records(horse_cd);
CREATE INDEX idx_training_records_race_id ON training_records(race_id);
CREATE INDEX idx_training_records_horse_date ON training_records(horse_cd, training_date DESC);
CREATE INDEX idx_training_records_horse_timestamp ON training_records(horse_cd, training_timestamp DESC);
```

---

## 4. 統計マテリアライズドビュー

統計データはrace_entriesテーブルから集計可能なため、マテリアライズドビューとして実装する。

### 4-1. mv_horse_statistics（馬統計情報）

```sql
CREATE MATERIALIZED VIEW mv_horse_statistics AS
SELECT 
    horse_cd,
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE post_final_position = 2) AS total_seconds,
    COUNT(*) FILTER (WHERE post_final_position = 3) AS total_thirds,
    ROUND(COUNT(*) FILTER (WHERE post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    ROUND(COUNT(*) FILTER (WHERE post_final_position <= 2)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS place_rate,
    ROUND(COUNT(*) FILTER (WHERE post_final_position <= 3)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS show_rate,
    MAX(race_date) AS last_race_date
FROM race_entries
WHERE post_final_position IS NOT NULL
GROUP BY horse_cd;

CREATE UNIQUE INDEX idx_mv_horse_statistics_pk ON mv_horse_statistics(horse_cd);
CREATE INDEX idx_mv_horse_statistics_wins ON mv_horse_statistics(total_wins DESC);
```

### 4-2. mv_jockey_statistics（騎手統計情報）

```sql
CREATE MATERIALIZED VIEW mv_jockey_statistics AS
SELECT 
    jockey_cd,
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE post_final_position = 2) AS total_seconds,
    COUNT(*) FILTER (WHERE post_final_position = 3) AS total_thirds,
    ROUND(COUNT(*) FILTER (WHERE post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    ROUND(COUNT(*) FILTER (WHERE post_final_position <= 2)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS place_rate,
    ROUND(COUNT(*) FILTER (WHERE post_final_position <= 3)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS show_rate,
    MAX(race_date) AS last_race_date
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE post_final_position IS NOT NULL
GROUP BY jockey_cd;

CREATE UNIQUE INDEX idx_mv_jockey_statistics_pk ON mv_jockey_statistics(jockey_cd);
CREATE INDEX idx_mv_jockey_statistics_wins ON mv_jockey_statistics(total_wins DESC);
```

### 4-3. mv_trainer_statistics（調教師統計情報）

```sql
CREATE MATERIALIZED VIEW mv_trainer_statistics AS
SELECT 
    trainer_cd,
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE post_final_position <= 3) AS total_top3,
    ROUND(COUNT(*) FILTER (WHERE post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    ROUND(COUNT(*) FILTER (WHERE post_final_position <= 3)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS show_rate,
    MAX(race_date) AS last_race_date
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE post_final_position IS NOT NULL
GROUP BY trainer_cd;

CREATE UNIQUE INDEX idx_mv_trainer_statistics_pk ON mv_trainer_statistics(trainer_cd);
```

### 4-4. mv_jockey_trainer_statistics（騎手×調教師コンビ統計）

```sql
CREATE MATERIALIZED VIEW mv_jockey_trainer_statistics AS
SELECT 
    jockey_cd,
    trainer_cd,
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE post_final_position <= 3) AS total_top3,
    ROUND(COUNT(*) FILTER (WHERE post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    MAX(race_date) AS last_race_date
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE post_final_position IS NOT NULL
GROUP BY jockey_cd, trainer_cd;

CREATE UNIQUE INDEX idx_mv_jockey_trainer_statistics_pk ON mv_jockey_trainer_statistics(jockey_cd, trainer_cd);
```

### 4-5. mv_jockey_course_statistics（騎手別コース成績統計）

```sql
CREATE MATERIALIZED VIEW mv_jockey_course_statistics AS
SELECT 
    jockey_cd,
    course_cd,
    track_cd,
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE post_final_position <= 3) AS total_top3,
    ROUND(COUNT(*) FILTER (WHERE post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    MAX(race_date) AS last_race_date
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE post_final_position IS NOT NULL
GROUP BY jockey_cd, course_cd, track_cd;

CREATE UNIQUE INDEX idx_mv_jockey_course_statistics_pk ON mv_jockey_course_statistics(jockey_cd, course_cd, track_cd);
```

### 4-6. mv_jockey_statistics_period（騎手期間別統計）

騎手の直近30日/90日/365日の期間別統計を提供する。

```sql
CREATE MATERIALIZED VIEW mv_jockey_statistics_period AS
SELECT 
    jockey_cd,
    '30days' AS period_type,
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE post_final_position <= 3) AS total_top3,
    ROUND(COUNT(*) FILTER (WHERE post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    ROUND(COUNT(*) FILTER (WHERE post_final_position <= 3)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS show_rate,
    MAX(race_date) AS last_race_date
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE post_final_position IS NOT NULL
  AND re.race_date >= CURRENT_DATE - INTERVAL '30 days'
GROUP BY jockey_cd

UNION ALL

SELECT 
    jockey_cd,
    '90days' AS period_type,
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE post_final_position <= 3) AS total_top3,
    ROUND(COUNT(*) FILTER (WHERE post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    ROUND(COUNT(*) FILTER (WHERE post_final_position <= 3)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS show_rate,
    MAX(race_date) AS last_race_date
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE post_final_position IS NOT NULL
  AND re.race_date >= CURRENT_DATE - INTERVAL '90 days'
GROUP BY jockey_cd

UNION ALL

SELECT 
    jockey_cd,
    '365days' AS period_type,
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE post_final_position <= 3) AS total_top3,
    ROUND(COUNT(*) FILTER (WHERE post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    ROUND(COUNT(*) FILTER (WHERE post_final_position <= 3)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS show_rate,
    MAX(race_date) AS last_race_date
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE post_final_position IS NOT NULL
  AND re.race_date >= CURRENT_DATE - INTERVAL '365 days'
GROUP BY jockey_cd;

CREATE UNIQUE INDEX idx_mv_jockey_statistics_period_pk ON mv_jockey_statistics_period(jockey_cd, period_type);
CREATE INDEX idx_mv_jockey_statistics_period_wins ON mv_jockey_statistics_period(period_type, total_wins DESC);
```

### 4-7. mv_broodmare_sire_statistics（母父（BMS）成績統計）

母父（Broodmare Sire、BMS）の成績統計を提供する。

```sql
CREATE MATERIALIZED VIEW mv_broodmare_sire_statistics AS
SELECT 
    h.dam_sire_cd AS broodmare_sire_cd,
    h.dam_sire_name AS broodmare_sire_name,
    COUNT(*) AS total_starts,
    COUNT(*) FILTER (WHERE re.post_final_position = 1) AS total_wins,
    COUNT(*) FILTER (WHERE re.post_final_position <= 3) AS total_top3,
    ROUND(COUNT(*) FILTER (WHERE re.post_final_position = 1)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS win_rate,
    ROUND(COUNT(*) FILTER (WHERE re.post_final_position <= 3)::DECIMAL / NULLIF(COUNT(*), 0), 3) AS show_rate,
    AVG(re.post_final_position) AS avg_position,
    MAX(re.race_date) AS last_race_date
FROM race_entries re
JOIN horses h ON re.horse_cd = h.horse_cd
WHERE re.post_final_position IS NOT NULL
  AND h.dam_sire_cd IS NOT NULL
GROUP BY h.dam_sire_cd, h.dam_sire_name;

CREATE UNIQUE INDEX idx_mv_broodmare_sire_statistics_pk ON mv_broodmare_sire_statistics(broodmare_sire_cd);
CREATE INDEX idx_mv_broodmare_sire_statistics_wins ON mv_broodmare_sire_statistics(total_wins DESC);
```

### 一括更新プロシージャ

```sql
CREATE OR REPLACE PROCEDURE refresh_all_statistics()
LANGUAGE plpgsql AS $$
BEGIN
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_horse_statistics;
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_jockey_statistics;
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_trainer_statistics;
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_jockey_trainer_statistics;
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_jockey_course_statistics;
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_jockey_statistics_period;
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_broodmare_sire_statistics;
END;
$$;
```

---

## 5. error_logs（エラーログ）

ETL処理中のエラーやデータ品質問題を記録する。Fail-Soft設計の中核となる。

```sql
CREATE TABLE error_logs (
    id BIGSERIAL PRIMARY KEY,
    
    -- エラー発生源
    process_name VARCHAR(50) NOT NULL,
    error_type VARCHAR(50) NOT NULL,
    severity_level VARCHAR(10) DEFAULT 'ERROR',
    
    -- エラー詳細
    error_message TEXT NOT NULL,
    stack_trace TEXT,
    
    -- データコンテキスト
    source_table VARCHAR(50),
    source_record_id VARCHAR(100),
    error_data JSONB,
    
    -- 時刻
    occurred_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    resolved_at TIMESTAMP,
    resolution_note TEXT
);

CREATE INDEX idx_error_logs_occurred_at ON error_logs(occurred_at DESC);
CREATE INDEX idx_error_logs_unresolved ON error_logs(occurred_at) WHERE resolved_at IS NULL;
CREATE INDEX idx_error_logs_process ON error_logs(process_name);
```

---

## 6. audit_logs（データ監査ログ）

マスタデータの変更履歴を保持する。

```sql
CREATE TABLE audit_logs (
    id BIGSERIAL PRIMARY KEY,
    
    table_name VARCHAR(50) NOT NULL,
    record_id VARCHAR(100) NOT NULL,
    operation VARCHAR(10) NOT NULL,    -- 'INSERT', 'UPDATE', 'DELETE'
    
    old_values JSONB,
    new_values JSONB,
    
    changed_by VARCHAR(50),
    changed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_audit_logs_table_record ON audit_logs(table_name, record_id);
CREATE INDEX idx_audit_logs_changed_at ON audit_logs(changed_at DESC);
```
