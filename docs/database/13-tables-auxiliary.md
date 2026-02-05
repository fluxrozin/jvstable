# 補助テーブル定義

本ドキュメントでは、血統閉包、調教記録、統計マテリアライズドビューなどの補助テーブルの詳細な設計を定義する。馬の詳細（賞金・着回数・適性等）は `horses` テーブルに含まれるため、`horses_detail` は廃止している。

---

## 目次

1. [pedigree_closure（血統閉包テーブル）](#1-pedigree_closure血統閉包テーブル)
2. [training_records（調教記録）](#2-training_records調教記録)
3. [統計マテリアライズドビュー](#3-統計マテリアライズドビュー)
4. [error_logs（エラーログ）](#4-error_logsエラーログ)
5. [audit_logs（データ監査ログ）](#5-audit_logsデータ監査ログ)
6. [dm_mining_predictions（タイム型データマイニング予想）](#6-dm_mining_predictionsタイム型データマイニング予想)
7. [tm_mining_predictions（対戦型データマイニング予想）](#7-tm_mining_predictions対戦型データマイニング予想)
8. [etl_watermarks（増分取得用水準）](#8-etl_watermarks増分取得用水準)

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
    
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    
    PRIMARY KEY (ancestor_cd, descendant_cd, generation)
);
```

**インデックス定義**: `schemas/indexes.sql` を参照。

### データ構築プロシージャ

**更新タイミング**:

- **手動実行**: 閉包を再構築するときは `uv run python -m jvstable.cli refresh-pedigree [GENERATIONS]` を実行する。世代数は 4 または 5（省略時は 4）。マスタ投入後に閉包を更新したいときや、日次夜間バッチでマスタを流さずに閉包だけ更新する場合などに使用する。

**リフレッシュ頻度とパフォーマンス**:

- **更新頻度**: 必要に応じて手動で `refresh-pedigree` を実行する（masters フェーズには同梱していない）。
- **更新タイミング**:
  - 新規馬登録（JV_UM_UMA）が大量に取り込まれた後（load-data --phase masters 実行後に手動で refresh-pedigree）
  - 血統データの修正が行われた後（手動で refresh-pedigree）
- **パフォーマンス特性**:
  - 全件再構築（`TRUNCATE` → `INSERT`）方式を採用
  - 10,000頭の馬データで約5-10秒で完了
  - 100,000頭の馬データで約1-2分で完了（21万頭規模では数百万〜千万行になる想定）
- **更新方法**: `REFRESH MATERIALIZED VIEW CONCURRENTLY`と異なり、`TRUNCATE` → `INSERT`方式のため、更新中は一時的にデータが空になる
- **推奨**: 更新は低負荷時間帯（夜間）に実行する

**高速化の工夫**（プロシージャ内）:

- **副次インデックスの一時削除**: INSERT 前に `idx_pedigree_closure_ancestor` / `idx_pedigree_closure_descendant` を DROP し、INSERT 完了後に再作成する。一括 INSERT 時のインデックス更新コストを避け、最後にまとめてインデックス構築する。
- **work_mem の一時増加**: `SET LOCAL work_mem = '256MB'` で GROUP BY と再帰 JOIN のメモリを増やし、ディスク溢出を防ぐ。
- **horses の関数インデックス**: `schemas/indexes.sql` に `idx_horses_horse_cd_norm`（正規化 horse_cd の式に対するインデックス）を定義する。再帰項で `LPAD(TRIM(LEADING '0' FROM ...), 10, '0')` で horses を検索する際にこのインデックスが使われ、21万行に対する繰り返し検索が高速化する。

**再構築の劇的高速化方策**（実装済みまたは検討案）:

| 方策 | 効果 | 備考 |
|------|------|------|
| **再帰 CTE 廃止・世代別 INSERT** | 大 | 再帰 CTE をやめ、1〜3 代は horses の非正規化カラムから直接 INSERT、4・5 代は「前世代 × horses」の単純 JOIN で INSERT。プランナがインデックスを効かせやすく、メモリも抑えられる。 |
| **work_mem の増加** | 中 | `SET LOCAL work_mem = '512MB'` などで GROUP BY / ハッシュ結合のディスク溢出を抑制。 |
| **breeding_horses の正規化インデックス** | 小〜中 | `idx_breeding_horses_horse_cd_norm` を追加し、4・5 代拡張時の JOIN をインデックス検索にできるようにする。 |
| **UNLOGGED 化（手順内のみ）** | 大（I/O 削減） | 再構築中だけ `pedigree_closure` を UNLOGGED にし、完了後に LOGGED に戻す。クラッシュ時は閉包を再構築する前提で WAL と I/O を削減。 |

上記のうち「再帰 CTE 廃止・世代別 INSERT」を採用した実装が `schemas/init.sql` の `refresh_pedigree_closure` である。

```sql
CREATE OR REPLACE PROCEDURE refresh_pedigree_closure(p_max_generation INTEGER DEFAULT 4)
LANGUAGE plpgsql AS $$
DECLARE
    start_time TIMESTAMP WITH TIME ZONE;
    end_time TIMESTAMP WITH TIME ZONE;
    row_count INTEGER;
BEGIN
    IF p_max_generation NOT IN (4, 5) THEN
        RAISE EXCEPTION 'p_max_generation must be 4 or 5, got %', p_max_generation;
    END IF;
    start_time := NOW();
    -- 一括 INSERT を高速化: 副次インデックスを落としてから TRUNCATE/INSERT、最後に再作成する。
    DROP INDEX IF EXISTS idx_pedigree_closure_ancestor;
    DROP INDEX IF EXISTS idx_pedigree_closure_descendant;
    TRUNCATE TABLE pedigree_closure;
    -- GROUP BY と再帰 JOIN のメモリを増やし、ディスク溢出を防ぐ。
    SET LOCAL work_mem = '256MB';
    INSERT INTO pedigree_closure (ancestor_cd, descendant_cd, generation, ancestor_name, descendant_name)
    WITH RECURSIVE ancestor_tree AS (
        -- 非再帰項: 1〜3代を子馬行の非正規化カラムから直接投入（親・祖父母が horses に無くても埋まる）。
        (
            SELECT h.horse_cd AS descendant_cd, h.sire_cd AS ancestor_cd, 1 AS generation,
                   h.horse_name AS descendant_name, h.sire_name AS ancestor_name FROM horses h WHERE h.sire_cd IS NOT NULL
            UNION ALL
            SELECT h.horse_cd, h.dam_cd, 1, h.horse_name, h.dam_name FROM horses h WHERE h.dam_cd IS NOT NULL
            UNION ALL
            SELECT h.horse_cd, h.sire_sire_cd, 2, h.horse_name, h.sire_sire_name FROM horses h WHERE h.sire_sire_cd IS NOT NULL
            UNION ALL
            SELECT h.horse_cd, h.sire_dam_cd, 2, h.horse_name, h.sire_dam_name FROM horses h WHERE h.sire_dam_cd IS NOT NULL
            UNION ALL
            SELECT h.horse_cd, h.dam_sire_cd, 2, h.horse_name, h.dam_sire_name FROM horses h WHERE h.dam_sire_cd IS NOT NULL
            UNION ALL
            SELECT h.horse_cd, h.dam_dam_cd, 2, h.horse_name, h.dam_dam_name FROM horses h WHERE h.dam_dam_cd IS NOT NULL
            UNION ALL
            SELECT h.horse_cd, h.sire_sire_sire_cd, 3, h.horse_name, h.sire_sire_sire_name FROM horses h WHERE h.sire_sire_sire_cd IS NOT NULL
            UNION ALL
            SELECT h.horse_cd, h.sire_sire_dam_cd, 3, h.horse_name, h.sire_sire_dam_name FROM horses h WHERE h.sire_sire_dam_cd IS NOT NULL
            UNION ALL
            SELECT h.horse_cd, h.sire_dam_sire_cd, 3, h.horse_name, h.sire_dam_sire_name FROM horses h WHERE h.sire_dam_sire_cd IS NOT NULL
            UNION ALL
            SELECT h.horse_cd, h.sire_dam_dam_cd, 3, h.horse_name, h.sire_dam_dam_name FROM horses h WHERE h.sire_dam_dam_cd IS NOT NULL
            UNION ALL
            SELECT h.horse_cd, h.dam_sire_sire_cd, 3, h.horse_name, h.dam_sire_sire_name FROM horses h WHERE h.dam_sire_sire_cd IS NOT NULL
            UNION ALL
            SELECT h.horse_cd, h.dam_sire_dam_cd, 3, h.horse_name, h.dam_sire_dam_name FROM horses h WHERE h.dam_sire_dam_cd IS NOT NULL
            UNION ALL
            SELECT h.horse_cd, h.dam_dam_sire_cd, 3, h.horse_name, h.dam_dam_sire_name FROM horses h WHERE h.dam_dam_sire_cd IS NOT NULL
            UNION ALL
            SELECT h.horse_cd, h.dam_dam_dam_cd, 3, h.horse_name, h.dam_dam_dam_name FROM horses h WHERE h.dam_dam_dam_cd IS NOT NULL
        )
        UNION ALL
        -- 再帰項: 1〜3代の祖先のうち horses に存在する行から 4・5 代目を拡張。horse_cd は先頭ゼロ正規化して比較。再帰項では CTE を1回だけ参照する。
        SELECT t.descendant_cd, parent.ancestor_cd, t.generation + 1, t.descendant_name, parent.ancestor_name
        FROM ancestor_tree t
        CROSS JOIN LATERAL (
            SELECT h.sire_cd AS ancestor_cd, h.sire_name AS ancestor_name
            FROM horses h
            WHERE LPAD(TRIM(LEADING '0' FROM COALESCE(h.horse_cd, '')), 10, '0') = LPAD(TRIM(LEADING '0' FROM TRIM(COALESCE(t.ancestor_cd, ''))), 10, '0') AND h.sire_cd IS NOT NULL
            UNION ALL
            SELECT h.dam_cd, h.dam_name
            FROM horses h
            WHERE LPAD(TRIM(LEADING '0' FROM COALESCE(h.horse_cd, '')), 10, '0') = LPAD(TRIM(LEADING '0' FROM TRIM(COALESCE(t.ancestor_cd, ''))), 10, '0') AND h.dam_cd IS NOT NULL
        ) parent
        WHERE t.generation < p_max_generation
    )
    SELECT ancestor_cd, descendant_cd, generation,
           MAX(ancestor_name) AS ancestor_name,
           MAX(descendant_name) AS descendant_name
    FROM ancestor_tree
    GROUP BY ancestor_cd, descendant_cd, generation;
    
    GET DIAGNOSTICS row_count = ROW_COUNT;
    -- 副次インデックスを再作成（検索用）。
    CREATE INDEX idx_pedigree_closure_ancestor ON pedigree_closure(ancestor_cd, generation);
    CREATE INDEX idx_pedigree_closure_descendant ON pedigree_closure(descendant_cd, generation);
    ANALYZE pedigree_closure;
    
    end_time := NOW();
    RAISE NOTICE 'pedigree_closure refreshed: % rows inserted in %', row_count, end_time - start_time;
    RAISE NOTICE 'by generation: %', COALESCE(
        (SELECT string_agg(g::text || ':' || c::text, ', ' ORDER BY g) FROM (SELECT generation AS g, COUNT(*) AS c FROM pedigree_closure GROUP BY generation) t),
        'none'
    );
END;
$$;
```

**ancestor_name の取得方針**: 親・祖父母が `horses` に行として存在しなくても名前を入れるため、`ancestor_name` は **horses の非正規化カラム**（子馬行の `sire_name`/`dam_name`、再帰では「今の祖先」行の `sire_name`/`dam_name`）から取得する。これにより外国産馬の父・母など `horses` に未登録の祖先も名前が入る。

**重複の除去**: 同一の (ancestor_cd, descendant_cd, generation) が再帰経路の違いで複数行になることがある（父系・母系両方に現れる祖先など）。主キー制約違反を防ぐため、`GROUP BY ancestor_cd, descendant_cd, generation` で1行にまとめ、名前は `MAX(ancestor_name)` / `MAX(descendant_name)` で採用する（NULL でない値を優先）。

**4・5代の拡張**: 再帰では「今の祖先の horse_cd」が horses に存在する行だけ 1 世代上に伸ばす。一致判定に `LPAD(TRIM(LEADING '0' FROM TRIM(...)), 10, '0')` を使い、先頭ゼロの有無・前後空白を吸収する。実行後は NOTICE で「by generation: 1:xxx, 2:xxx, ...」と件数が出る。4・5 が 0 のときは、3 代目の ancestor_cd が horses に 1 件も無い（曾祖父母がマスタ未登録）可能性が高い。確認例: `SELECT COUNT(*) FROM (SELECT DISTINCT ancestor_cd FROM pedigree_closure WHERE generation = 3) a WHERE EXISTS (SELECT 1 FROM horses h WHERE LPAD(TRIM(LEADING '0' FROM h.horse_cd), 10, '0') = LPAD(TRIM(LEADING '0' FROM TRIM(a.ancestor_cd)), 10, '0'));` この件数が 0 なら、曾祖父母が horses に行として存在していない。`load-data --phase masters` で馬マスタを広めに取得したうえで `refresh-pedigree 5` を再実行すると 4・5 代が埋まることが多い。

**既存 DB での更新**: `uv run python -m jvstable.cli refresh-pedigree`（4 代まで）または `refresh-pedigree 5`（5 代まで）を実行すると、**常に init.sql の最新プロシージャ定義を DB に適用してから** CALL する。手動で `CREATE OR REPLACE PROCEDURE` を流す必要はない。以前「generation が 1 のみ」「ancestor_name がすべて null」だった場合は、このコマンドを再実行すれば解消する。

**4・5 代投入時の重複抑止**: 理論上、1 頭（descendant_cd）あたり 4 代前は**最大 16 件**（5 代前は最大 32 件）である。しかし `horses` または `breeding_horses` に**正規化 horse_cd が同一の行が複数**あると、3 代目祖先との JOIN で 1 組の (ancestor, descendant, 3) が複数行にマッチし、各行の異なる sire_cd/dam_cd がそのまま 4 代前として挿入され、同一 descendant の generation=4 が数百〜千件単位で膨らむ不具合が起きる。このためプロシージャでは 4・5 代の投入時に **LATERAL (SELECT ... ORDER BY horse_cd / breeding_reg_no LIMIT 1)** で正規化 horse_cd（または繁殖登録番号）あたり**代表 1 行だけ**を使うようにしており、同一 descendant の 4 代前は最大 16 件に収まる。

**所要時間と 4 時間かかる場合の確認**: 再帰 CTE と GROUP BY のため、**horses の行数・環境によっては 1〜4 時間以上**かかることがある。特に次の点を確認する。

- **`idx_horses_horse_cd_norm` の有無**: 再帰項で正規化 horse_cd による horses の検索に使う。このインデックスがないと、中間結果の各行ごとに horses のフルスキャンが発生し、極端に遅くなる。`schemas/indexes.sql` を適用しているか、`\di idx_horses_horse_cd_norm`（psql）や `SELECT indexname FROM pg_indexes WHERE indexname = 'idx_horses_horse_cd_norm';` で確認する。無ければ `CREATE INDEX CONCURRENTLY idx_horses_horse_cd_norm ON horses ((LPAD(TRIM(LEADING '0' FROM COALESCE(horse_cd, '')), 10, '0')));` で作成する（既存 DB では CONCURRENTLY 推奨）。
- **horses の行数**: `SELECT COUNT(*) FROM horses;` で確認する。20 万行超で数十分〜1 時間、30 万行以上で 2〜4 時間程度になる環境もある。
- **メモリ**: プロシージャ内で `SET LOCAL work_mem = '256MB'` を指定している。サーバに余裕があれば、PostgreSQL の `work_mem` をさらに増やすと GROUP BY やハッシュが速くなる場合がある（セッションやサーバ設定で調整）。

### 現行の構築元（UM のみ）

- **現行実装では** `pedigree_closure` は **horses テーブル（UM 由来）** から上記プロシージャで構築する。HN・SK は取得・使用していない。
- **1〜3代**: 各 horses 行の非正規化カラム（sire_cd/dam_cd, sire_sire_cd 等, sire_sire_sire_cd 等）から**直接**投入する。親・祖父母・曾祖父母が horses に行として存在しなくても、UM の 1 件に 3 代血統が含まれるため generation 1〜3 は必ず埋まる。
- **4〜5代**: 非再帰項で得た 3 代目の祖先のうち、その馬が horses に存在する行についてのみ、再帰で sire_cd/dam_cd を辿って 4・5 代目を追加する。曾祖父母が horses に無い枝は 3 代までとなる。
- **データの現実**: `load-data --phase masters` では DIFF/DIFN で馬マスタを取得するため、血統で参照される祖先もマスタに含まれることが多く、多くの枝で 5 代まで埋まる。外国繁殖馬などマスタに存在しない祖先は、その枝は 3 代で止まる。

### breeding_horses（繁殖馬マスタ・HN）と pedigree フェーズ

**HN は DIFF/DIFN ではなく BLDN ストリーム**で提供されるため、`load-data --phase pedigree` として**別フェーズ**で取得する。

```sql
CREATE TABLE IF NOT EXISTS breeding_horses (
    breeding_reg_no VARCHAR(10) NOT NULL,   -- 繁殖登録番号（主キー。HN 項番4）
    horse_cd VARCHAR(10),                   -- 血統登録番号（horses.horse_cd に対応。外国繁殖馬等は NULL）
    horse_name VARCHAR(100),                -- 馬名
    sire_breeding_reg_no VARCHAR(10),       -- 父馬繁殖登録番号（HN 項番18）
    dam_breeding_reg_no VARCHAR(10),        -- 母馬繁殖登録番号（HN 項番19）
    jv_created_date DATE,                   -- JV-Dataデータ作成年月日（yyyymmdd形式）
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (breeding_reg_no)
);
-- horse_cd: pedigree_closure の ancestor_cd との突合・4・5 代拡張用
CREATE INDEX IF NOT EXISTS idx_breeding_horses_horse_cd ON breeding_horses(horse_cd) WHERE horse_cd IS NOT NULL;
-- sire/dam: 親の breeding_horses 行を辿るための検索用
CREATE INDEX IF NOT EXISTS idx_breeding_horses_sire_reg ON breeding_horses(sire_breeding_reg_no) WHERE sire_breeding_reg_no IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_breeding_horses_dam_reg ON breeding_horses(dam_breeding_reg_no) WHERE dam_breeding_reg_no IS NOT NULL;
```

**血統登録番号が `0000000000` の馬について**: JV-Data 仕様（HN 項番6）では、血統登録番号の**初期値**は `0`（10 桁で `0000000000`）であり、「外国の繁殖馬等の理由で血統登録番号が初期値の場合がある」とある。つまり日本で血統登録番号が付与されていない馬（主に**外国繁殖馬**）は、JV-Data 上で血統登録番号が初期値として扱われる。このような行は `horse_cd` が NULL または `0000000000` となり、`pedigree_closure` の `ancestor_cd` としては使わない（閉包に登録しないか NULL 扱いとする）。

- **取得**: `uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 2099-12-31 --phase pedigree [--setup]`。BLDN を 1986 年起点で開き、HN レコードをパースして `breeding_horses` に UPSERT する。
- **閉包の 4・5 代**: `refresh_pedigree_closure(p_max_generation)` は、1〜3 代を horses（UM）から構築したあと、**breeding_horses が存在する場合**に 3 代目の祖先の繁殖登録番号で父・母を辿り、4 代目・5 代目を INSERT（ON CONFLICT DO NOTHING）する。曾祖父母が horses に無くても breeding_horses にいれば 4・5 代が埋まる。
- **運用順**: masters（DIFF/DIFN）→ **pedigree（BLDN）** → refresh-pedigree 5。

### JV-Data からの構築（HN・SK）— 詳細

SK は**現行では未実装**。HN は上記のとおり pedigree フェーズで BLDN から取得し `breeding_horses` に投入している。以下は SK や UM に依存しない構成を検討する場合の参照用である。

| 仕様 | レコード種別 | 主な項目 | 閉包への使われ方 |
|------|-------------|----------|------------------|
| １８．繁殖馬マスタ | HN (251B) | 繁殖登録番号(キー)、血統登録番号、父馬繁殖登録番号、母馬繁殖登録番号 | 繁殖登録番号↔血統登録番号の対応。親子は「父馬/母馬 繁殖登録番号」をHNで血統登録番号に変換して (ancestor_cd, descendant_cd, 1) を生成。HNのみで再帰すれば5代まで構築可能。 |
| １９．産駒マスタ | SK (208B) | 血統登録番号(キー)、3代血統 繁殖登録番号(14繰返×10B) | 血統登録番号=子孫、14位置=父・母・父父・父母・母父・母母・…・母母母。各位置の繁殖登録番号をHNで血統登録番号に変換し、(ancestor_cd, descendant_cd, generation) を生成。SKからは**3代**まで一括取得可能。 |

**対応関係の要点**

- **SK**: 項番13「3代血統 繁殖登録番号」は 父・母(1代)・父父・父母・母父・母母(2代)・父父父～母母母(3代)の順。各値は**繁殖登録番号**のため、HN の「繁殖登録番号→血統登録番号」で `ancestor_cd` に変換する。同一馬で繁殖登録番号が複数ある場合（HN仕様）は、HN側で1繁殖登録番号あたり1血統登録番号に正規化して利用する。
- **HN**: 項番4 繁殖登録番号(キー)、項番6 血統登録番号、項番18/19 父馬/母馬繁殖登録番号。父馬/母馬の繁殖登録番号をHNで血統登録番号に解決すれば generation=1 の組が得られる。その血統登録番号をキーにHNを再帰的に参照すれば、4・5代目まで拡張できる。
- **血統登録番号が初期値の祖先**（外国繁殖馬等、HN項番6の説明）は、`ancestor_cd` に変換できないため、該当する祖先は閉包に登録しないか NULL 扱いとする。

**運用上の選択**

- **現行**: horses を UM で運用し、1〜3 代は horses から構築。4・5 代は horses に曾祖父母が存在する枝では再帰で埋まり、**breeding_horses（BLDN/HN）をロードした場合は**曾祖父母が horses に無い枝も breeding_horses から 4・5 代を拡張する。CLI で `refresh-pedigree 5` と指定すると 5 代まで構築する。
- **pedigree フェーズ**: 4・5 代を埋めるには `load-data --phase pedigree` で BLDN から HN を取得し、続けて `refresh-pedigree 5` を実行する。

---

## 2. training_records（調教記録）

JV-Data の **SLOP**（坂路調教情報、レコード種別 HC / JV_HC_HANRO）および **WOOD**（ウッドチップ調教情報、レコード種別 WC / JV_WC_WOOD）構造体に対応する。

```sql
CREATE TABLE training_records (
    id SERIAL PRIMARY KEY,
    horse_cd VARCHAR(10) NOT NULL REFERENCES horses(horse_cd),
    training_date DATE NOT NULL,
    training_time VARCHAR(4),
    training_timestamp TIMESTAMP WITH TIME ZONE,
    training_center_type VARCHAR(1),    -- トレセン区分（0:美浦, 1:栗東）
    
    -- コース情報
    training_course_cd VARCHAR(1),      -- 調教コース（0～4、JV-Data Course）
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
    
    -- 出走レースID（推定。JV にないため refresh_training_record_race_ids で race_entries から対応付け）
    race_id VARCHAR(12),
    
    -- メタデータ
    jv_created_date DATE,                -- JV-Dataデータ作成年月日（yyyymmdd形式）
    source_type VARCHAR(10),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    
    UNIQUE(horse_cd, training_date, training_time, course_type, training_course_cd)
);
```

**インデックス定義**: `schemas/indexes.sql` を参照。

**race_id の投入**: JV-Data の HC/WC には出走レース ID がない。load-data の後に `refresh-training-race-ids` を実行すると、`race_id` が NULL の行について、調教日以降のその馬の最初の出走（race_entries）の race_id で更新される。詳細は [46-columns-requiring-scraping.md §12 training_records](46-columns-requiring-scraping.md#12-training_records調教記録) を参照。

### ラップタイム（`lap_times` JSONB）の内容

`lap_times` は調教コース種別に応じて異なるラップタイムを保持する。

**HC（坂路調教）の場合**:

- 4つのラップタイムを配列として保持（200m区間ごと）
- 順序: `[800M～600M, 600M～400M, 400M～200M, 200M～0M]`
- 単位: 99.9秒形式（例: "12.3" = 12.3秒）
- 測定不良時: "000" は配列から除外される（NULL扱い）

**WC（ウッドチップ調教）の場合**:

- 10個のラップタイムを配列として保持（200m区間ごと）
- 順序: `[2000M～1800M, 1800M～1600M, 1600M～1400M, 1400M～1200M, 1200M～1000M, 1000M～800M, 800M～600M, 600M～400M, 400M～200M, 200M～0M]`
- 単位: 99.9秒形式（例: "12.3" = 12.3秒）
- 測定不良時: "000" は配列から除外される（NULL扱い）
- 99.9秒以上: "999" が設定される場合あり

**実装上の注意**:

- JV-Dataから取得したラップタイムのうち、NULLまたは空文字列は配列から除外される
- `lap_times` は JSONB 配列として格納（例: `["12.3", "11.8", "11.5", "11.2"]`）
- `furlong_4_time`: 4ハロン（800m）の合計タイム（999.9秒形式、HC/WC共通）
- `lap_1_time`: 最後の1ハロン（200M～0M）のラップタイム（99.9秒形式、HC/WC共通）

---

## 3. 統計マテリアライズドビュー

統計データはrace_entriesテーブルから集計可能なため、マテリアライズドビューとして実装する。

### 3-1. mv_horse_statistics（馬統計情報）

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

### 3-2. mv_jockey_statistics（騎手統計情報）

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

### 3-3. mv_trainer_statistics（調教師統計情報）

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

### 3-4. mv_jockey_trainer_statistics（騎手×調教師コンビ統計）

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

### 3-5. mv_jockey_course_statistics（騎手別コース成績統計）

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

### 3-6. mv_jockey_statistics_period（騎手期間別統計）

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

**実行方法**:

- **CLI（推奨・psql が使えない環境向け）**: `uv run python -m jvstable.cli refresh-statistics`
- **psql**: `psql -c "CALL refresh_all_statistics();"`

---

## 4. error_logs（エラーログ）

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
    occurred_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    resolved_at TIMESTAMP WITH TIME ZONE,
    resolution_note TEXT
);
```

**インデックス定義**: `schemas/indexes.sql` を参照。

---

## 5. audit_logs（データ監査ログ）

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
    changed_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);
```

**インデックス定義**: `schemas/indexes.sql` を参照。

---

## 6. dm_mining_predictions（タイム型データマイニング予想）

JV-Data の **DM**（タイム型データマイニング予想、レコード種別 DM / JV_DM_INFO）に対応する。予想走破タイムと誤差（信頼度）を出走馬単位で保持する。

### 用途

- レース単位のタイム型マイニング予想の参照（前日/当日/直前の別保持）
- `race_entries` との JOIN による出走馬別予想タイムの取得
- 予想順位は本テーブルの `dm_time` から導出可能（または `race_entries.dm_rank` の冗長値を利用）

### JV-Data 対応

| 仕様 | レコード種別 | 構造体 | 主な項目 |
|------|-------------|--------|----------|
| ２８．タイム型データマイニング予想 | DM (303B) | JV_DM_INFO | レコードヘッダー、RACE_ID、データ作成時分、&lt;マイニング予想&gt; 18件（馬番・予想走破タイム・予想誤差＋／－） |

```sql
CREATE TABLE dm_mining_predictions (
    race_id VARCHAR(12) NOT NULL REFERENCES races(race_id),
    horse_number SMALLINT NOT NULL,          -- 馬番（01～18）
    record_type VARCHAR(1) NOT NULL,         -- データ区分（1:前日 2:当日 3:直前 7:成績 0:削除）
    
    -- タイム型マイニング予想（JV DM_INFO 由来）
    dm_time VARCHAR(5),                      -- 予想走破タイム（9分99秒99形式）
    dm_error_plus VARCHAR(4),               -- 予想誤差(信頼度)＋（99秒99で設定）
    dm_error_minus VARCHAR(4),              -- 予想誤差(信頼度)－（99秒99で設定）
    
    -- データ作成情報
    made_date DATE,                         -- データ作成年月日（yyyymmdd）
    made_hm VARCHAR(4),                     -- データ作成時分（HHMM）
    
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    
    PRIMARY KEY (race_id, horse_number, record_type)
);
```

**インデックス定義**: `schemas/indexes.sql` を参照。

### データ更新方針

- **ETL**: DM レコード受信時に `(race_id, horse_number, record_type)` で UPSERT（INSERT ON CONFLICT UPDATE）。更新時は `updated_at` を自動更新する。
- **速報マイニング（0B13）の扱い**: 速報系データ種別 0B13（速報タイム型データマイニング予想）で取得する場合も、本テーブルに速報値を逐次 UPSERT で上書きする。最終的に確定値で上書きされた結果が残る（オッズと同様の運用。詳細は [12-tables-odds.md](12-tables-odds.md) の「速報オッズの扱い」を参照）。**確定値を速報値で上書きしてはならない**。上書きルールは [01-design-principles.md](01-design-principles.md) の「確定値と速報値の上書きルール」を参照する。
- **race_entries との同期**: 必要に応じて `race_entries.dm_time` / `dm_error_plus` / `dm_error_minus` を本テーブルから冗長コピーする（同一レース・馬番・データ区分の最新を参照）

---

## 7. tm_mining_predictions（対戦型データマイニング予想）

JV-Data の **TM**（対戦型データマイニング予想、レコード種別 TM / JV_TM_INFO）に対応する。予測スコアを出走馬単位で保持する。

### 用途

- レース単位の対戦型マイニング予想の参照（前日/当日/直前の別保持）
- `race_entries` との JOIN による出走馬別予測スコアの取得
- スコア比較による対戦優劣の分析

### JV-Data 対応

| 仕様 | レコード種別 | 構造体 | 主な項目 |
|------|-------------|--------|----------|
| ２９．対戦型データマイニング予想 | TM (141B) | JV_TM_INFO | レコードヘッダー、RACE_ID、データ作成時分、&lt;マイニング予想&gt; 18件（馬番・予測スコア） |

```sql
CREATE TABLE tm_mining_predictions (
    race_id VARCHAR(12) NOT NULL REFERENCES races(race_id),
    horse_number SMALLINT NOT NULL,          -- 馬番（01～18）
    record_type VARCHAR(1) NOT NULL,         -- データ区分（1:前日 2:当日 3:直前 7:成績 0:削除）
    
    -- 対戦型マイニング予想（JV TM_INFO 由来）
    tm_score VARCHAR(5),                     -- 予測スコア（000.0～100.0、右から1バイト目を小数点第1位）
    
    -- データ作成情報
    made_date DATE,                         -- データ作成年月日（yyyymmdd）
    made_hm VARCHAR(4),                     -- データ作成時分（HHMM）
    
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    
    PRIMARY KEY (race_id, horse_number, record_type)
);
```

**インデックス定義**: `schemas/indexes.sql` を参照。

### データ更新方針

- **ETL**: TM レコード受信時に `(race_id, horse_number, record_type)` で UPSERT（INSERT ON CONFLICT UPDATE）。更新時は `updated_at` を自動更新する。
- **速報マイニング（0B17）の扱い**: 速報系データ種別 0B17（速報対戦型データマイニング予想）で取得する場合も、本テーブルに速報値を逐次 UPSERT で上書きする。最終的に確定値で上書きされた結果が残る（オッズ・dm_mining_predictions と同様の運用）。**確定値を速報値で上書きしてはならない**。上書きルールは [01-design-principles.md](01-design-principles.md) の「確定値と速報値の上書きルール」を参照する。
- **出馬表での利用**: TMスコアが必要な場合は本テーブルを `race_id`, `horse_number` で JOIN して取得する（同一レース・馬番・データ区分の最新を参照）

---

## 8. etl_watermarks（水準管理用）

pedigree フェーズなどで、次回差分取得の起点とする「最終取得日時」を保持するためのメタデータテーブルである。

### 用途

- **phase=pedigree**: BLDN/HN の差分取得の起点。JV-Link の fromtime に渡す「繁殖馬マスタ最終取得日時」を格納する。

### 設計方針

- 水準の保存先: DB の新規テーブル `etl_watermarks` に保持する（進捗 JSON には持たない）。
- pedigree 用: `phase = 'pedigree'` の行の `last_fetched_at` を、`load-data --phase pedigree` の正常終了時に更新する。

### テーブル定義

```sql
CREATE TABLE etl_watermarks (
    phase VARCHAR(20) NOT NULL PRIMARY KEY,   -- 'masters' 等。load-data の --phase と対応
    last_fetched_at TIMESTAMP WITH TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);
```

- **phase**: `load-data --phase` の値と一致させる。現状は `masters` のみを格納する想定。
- **last_fetched_at**: 当該 phase で JV-Link からデータを取得した際の「取得終了時点」または JVOpen に渡した fromtime の終端。JV-Link の fromtime は YYYYMMDDhhmmss 形式のため、保存時は TIMESTAMP WITH TIME ZONE に変換して格納する。
- **updated_at**: 行を更新した時刻。

### 更新タイミング

- **masters**: `load-data --phase masters` を **正常終了**したときに、その実行の終了時刻（または JVOpen に渡した fromtime の終端）で `last_fetched_at` を UPSERT する。初回は行が存在しないため INSERT、2 回目以降は UPDATE とする。

### 参照

- 増分取得の全体設計・CLI 仕様: [06-roadmap.md](../app/06-roadmap.md) §7.2.2、[05-considerations.md](../app/05-considerations.md) C10。
