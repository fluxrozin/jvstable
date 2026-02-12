# 補助テーブル定義

本ドキュメントでは、血統閉包、調教記録、マイニング予想、ETL 水準管理などの補助テーブルおよび統計マテリアライズドビューの詳細な設計を定義する。馬の詳細（賞金・着回数・適性等）は `horses` テーブルに含まれるため、`horses_detail` は廃止している。

---

## 目次

1. [pedigree_closure（血統閉包テーブル）](#1-pedigree_closure血統閉包テーブル)
2. [breeding_horses（繁殖馬マスタ）](#2-breeding_horses繁殖馬マスタ)
3. [training_records（調教記録）](#3-training_records調教記録)
4. [error_logs（エラーログ）](#4-error_logsエラーログ)
5. [audit_logs（データ監査ログ）](#5-audit_logsデータ監査ログ)
6. [dm_mining_predictions（タイム型データマイニング予想）](#6-dm_mining_predictionsタイム型データマイニング予想)
7. [tm_mining_predictions（対戦型データマイニング予想）](#7-tm_mining_predictions対戦型データマイニング予想)
8. [etl_watermarks（増分取得用水準）](#8-etl_watermarks増分取得用水準)
9. [統計マテリアライズドビュー](#9-統計マテリアライズドビュー)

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

- **手動実行**: 閉包を再構築するときは `uv run python -m jvstable.cli refresh-pedigree [GENERATIONS]` を実行する。世代数は 3, 4, 5 のいずれか（省略時は 4）。3 を指定すると horses テーブルの非正規化カラムのみを使用し高速に構築できる。マスタ投入後に閉包を更新したいときや、日次夜間バッチでマスタを流さずに閉包だけ更新する場合などに使用する。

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

> **注意**: 最新の実装は `schemas/init.sql` を参照すること。以下は主要な設計方針の説明である。

### 実装の概要

プロシージャは以下の手順で血統閉包を構築する：

1. **1〜3 代**: `horses` テーブルの非正規化カラム（`sire_cd`, `dam_cd`, `sire_sire_cd` 等）から直接 INSERT
2. **4・5 代**: `breeding_horses` テーブルのみを使用し、`breeding_reg_no`（PK）で JOIN して祖先を拡張

**ancestor_cd の形式（重要）**: `ancestor_cd` は**全世代で繁殖登録番号形式**（`'11...'`形式）に統一されている。`horses` テーブルの非正規化カラム（`sire_cd`, `dam_cd` 等）は繁殖登録番号を格納しており、`breeding_horses.breeding_reg_no` と同じ形式である。この統一により、世代をまたいだクロス判定（同じ祖先が父系・母系両方に現れる検出）が正しく動作する。

**ancestor_name の取得方針**: 1〜3 代目は `horses` の非正規化カラム（`sire_name`, `dam_name` 等）から取得する。4・5 代目は `breeding_horses` から `LEFT JOIN` で取得し、未登録の祖先でも行を生成する。

**重複の除去**: 同一の (ancestor_cd, descendant_cd, generation) が複数経路で生成される可能性がある（父系・母系両方に現れる祖先など）。主キー制約違反を防ぐため、各 INSERT 文に `ON CONFLICT (ancestor_cd, descendant_cd, generation) DO NOTHING` を付与している。

**既存 DB での更新**: `uv run python -m jvstable.cli refresh-pedigree`（4 代まで）または `refresh-pedigree 5`（5 代まで）を実行すると、**常に init.sql の最新プロシージャ定義を DB に適用してから** CALL する。手動で `CREATE OR REPLACE PROCEDURE` を流す必要はない。

### 4・5 代投入の設計原則

4・5 代の投入は `breeding_horses` テーブル**のみ**を使用する。以下の理由から `horses` テーブルは使用しない：

1. **`horses.breeding_num` は非ユニーク**: 種牡馬は数千頭の産駒を持つため、同じ `breeding_num` を持つ `horses` 行が大量にある（例: `'1120002006'` が 1,673 件重複）。`breeding_num` で JOIN すると 1 組の gen-3 行から数千件の gen-4 行が生成され、全体で数千万〜1 億件に爆発する
2. **`horses.horse_cd` は形式不一致**: `horse_cd` は血統登録番号形式（`'2022...'`形式）だが、`ancestor_cd` は繁殖登録番号形式（`'11...'`形式）であり、JOIN が成立しない
3. **`breeding_horses.horse_cd` も非ユニーク**: `horse_cd = '0000000000'` が 86,000 件以上あり、gen-3 の `ancestor_cd = '0000000000'`（15,000 件以上）とのクロスプロダクトで爆発する

これに対し、`breeding_horses.breeding_reg_no`（PK）は：
- **ユニーク**: 1 行しかマッチしないため爆発しない
- **形式一致**: `ancestor_cd`（繁殖登録番号）と同じ形式なので正しく JOIN できる
- **`'0000000000'` フィルタ**: プロシージャで明示的に除外する

```sql
-- 4 代目（sire側）の INSERT 例
INSERT INTO pedigree_closure (ancestor_cd, descendant_cd, generation, ancestor_name, descendant_name)
SELECT bh_one.sire_breeding_reg_no, t.descendant_cd, 4,
       bh_sire.horse_name, t.descendant_name
FROM pedigree_closure t
JOIN breeding_horses bh_one
    ON bh_one.breeding_reg_no = t.ancestor_cd           -- PK で JOIN（ユニーク）
    AND bh_one.sire_breeding_reg_no IS NOT NULL
    AND bh_one.sire_breeding_reg_no != '0000000000'     -- 未登録馬を除外
LEFT JOIN breeding_horses bh_sire
    ON bh_sire.breeding_reg_no = bh_one.sire_breeding_reg_no  -- 名前取得用
WHERE t.generation = 3
    AND t.ancestor_cd != '0000000000'                   -- 未登録馬を除外
ON CONFLICT (ancestor_cd, descendant_cd, generation) DO NOTHING;
```

### 構築元と期待される件数

- **1〜3代**: `horses`（UM 由来）の非正規化カラムから直接投入する。各 `horses` 行に 3 代血統が含まれるため generation 1〜3 は必ず埋まる
- **4・5代**: `breeding_horses`（HN 由来）から拡張する。gen-3 の祖先のうち `breeding_horses` に存在するものだけが拡張対象
- **期待される比率**: gen-1 → gen-2 → gen-3 はそれぞれ約 2 倍。gen-4 は gen-3 の約 2 倍（`breeding_horses` のカバー率による）
- **`load-data --phase pedigree`** で BLDN ストリームから繁殖馬マスタを取得すると、gen-4 のカバー率が向上する

---

## 2. breeding_horses（繁殖馬マスタ）

JV-Data の **HN**（繁殖馬マスタ、レコード種別 HN / JV_HN_HANSYOKU）に対応する。`pedigree_closure` の4・5代拡張に使用する。

### 用途

- `horses`（UM）に存在しない祖先馬（主に外国繁殖馬）の血統情報を補完する
- `pedigree_closure` の4・5代目を拡張する際の参照元
- 繁殖登録番号と血統登録番号の対応付け

### JV-Data 対応

| 仕様 | レコード種別 | 構造体 | 主な項目 |
|------|-------------|--------|----------|
| １８．繁殖馬マスタ | HN (251B) | JV_HN_HANSYOKU | 繁殖登録番号(キー)、血統登録番号、馬名、馬名カナ、馬名英字、生年、性別コード、毛色コード、産地名、父馬繁殖登録番号、母馬繁殖登録番号 |

### テーブル定義

**HN は DIFF/DIFN ではなく BLDN ストリーム**で提供されるため、`load-data --phase pedigree` として**別フェーズ**で取得する。

```sql
CREATE TABLE IF NOT EXISTS breeding_horses (
    breeding_reg_no VARCHAR(10) NOT NULL,   -- 繁殖登録番号（主キー。HN 項番4）
    horse_cd VARCHAR(10),                   -- 血統登録番号（horses.horse_cd に対応。外国繁殖馬等は NULL）
    horse_name VARCHAR(100),                -- 馬名（HN 項番7 Bamei）
    horse_name_kana VARCHAR(40),            -- 馬名半角カナ（HN 項番8 BameiKana）
    horse_name_eng VARCHAR(80),             -- 馬名欧字（HN 項番9 BameiEng）
    birth_year VARCHAR(4),                  -- 生年（HN 項番10 BirthYear）
    sex_cd VARCHAR(1),                      -- 性別コード（HN 項番11 SexCD）
    coat_color_cd VARCHAR(2),               -- 毛色コード（HN 項番13 KeiroCD）
    birthplace_name VARCHAR(20),            -- 産地名（HN 項番16 SanchiName）
    sire_breeding_reg_no VARCHAR(10),       -- 父馬繁殖登録番号（HN 項番18）
    dam_breeding_reg_no VARCHAR(10),        -- 母馬繁殖登録番号（HN 項番19）
    jv_created_date DATE,                   -- JV-Dataデータ作成年月日（yyyymmdd形式）
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (breeding_reg_no)
);
```

**インデックス定義**: `schemas/indexes.sql` を参照。

### 血統登録番号が `0000000000` の馬について

JV-Data 仕様（HN 項番6）では、血統登録番号の**初期値**は `0`（10 桁で `0000000000`）であり、「外国の繁殖馬等の理由で血統登録番号が初期値の場合がある」とある。つまり日本で血統登録番号が付与されていない馬（主に**外国繁殖馬**）は、JV-Data 上で血統登録番号が初期値として扱われる。このような行は `horse_cd` が NULL または `0000000000` となり、`pedigree_closure` の `ancestor_cd` としては使わない（閉包に登録しないか NULL 扱いとする）。

### データ取得と運用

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

## 3. training_records（調教記録）

JV-Data の **SLOP**（坂路調教情報、レコード種別 HC / JV_HC_HANRO）および **WOOD**（ウッドチップ調教情報、レコード種別 WC / JV_WC_WOOD）構造体に対応する。

**注意**: HC/WC（調教データ）はデータ量が莫大なため、現状ではロードをスキップしている。テーブル定義は将来の実装に備えて残しているが、データは投入されない。

```sql
CREATE TABLE training_records (
    id SERIAL,
    horse_cd VARCHAR(10) NOT NULL REFERENCES horses(horse_cd),
    training_date DATE NOT NULL,
    training_time VARCHAR(4),
    training_timestamp TIMESTAMP WITH TIME ZONE,
    training_center_type VARCHAR(1),    -- トレセン区分（0:美浦, 1:栗東）
    
    -- コース情報
    training_course_cd VARCHAR(1),      -- 調教コース（0～4、JV-Data Course）
    course_type VARCHAR(10) NOT NULL,   -- 坂路, ウッド, ダート等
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
    
    PRIMARY KEY (id, training_date),
    UNIQUE(horse_cd, training_date, training_time, course_type, training_course_cd)
) PARTITION BY RANGE (training_date);
```

**パーティション**: `training_date` を年単位でレンジパーティション。pg_partman で自動管理（`p_start_partition => '2020-01-01'`、`p_premake => 2`）。詳細は [14-partitions.md](14-partitions.md) を参照。

**インデックス定義**: `schemas/indexes.sql` を参照。

**race_id の投入**: JV-Data の HC/WC には出走レース ID がない。load-data の後に `refresh-training-race-ids` を実行すると、`race_id` が NULL の行について、調教日以降のその馬の最初の出走（race_entries）の race_id で更新される。詳細は [43-etl-column-gap.md §13 training_records](43-etl-column-gap.md#13-training_records) を参照。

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
- 予想順位は本テーブルの `dm_time` から導出可能（または `race_entries.post_dm_rank` の冗長値を利用）

### JV-Data 対応

| 仕様 | レコード種別 | 構造体 | 主な項目 |
|------|-------------|--------|----------|
| ２８．タイム型データマイニング予想 | DM (303B) | JV_DM_INFO | レコードヘッダー、RACE_ID、データ作成時分、&lt;マイニング予想&gt; 18件（馬番・予想走破タイム・予想誤差＋／－） |

```sql
CREATE TABLE dm_mining_predictions (
    race_id VARCHAR(12) NOT NULL REFERENCES races(race_id),
    horse_number SMALLINT NOT NULL,          -- 馬番（01～18）
    prediction_phase VARCHAR(1) NOT NULL,         -- データ区分（1:前日 2:当日 3:直前 7:成績 0:削除）
    
    -- タイム型マイニング予想（JV DM_INFO 由来）
    dm_time VARCHAR(5),                      -- 予想走破タイム（9分99秒99形式）
    dm_error_plus VARCHAR(4),               -- 予想誤差(信頼度)＋（99秒99で設定）
    dm_error_minus VARCHAR(4),              -- 予想誤差(信頼度)－（99秒99で設定）
    
    -- データ作成情報
    made_date DATE,                         -- データ作成年月日（yyyymmdd）
    made_hm VARCHAR(4),                     -- データ作成時分（HHMM）
    
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    
    PRIMARY KEY (race_id, horse_number, prediction_phase)
);
```

**インデックス定義**: `schemas/indexes.sql` を参照。

### データ更新方針

- **ETL**: DM レコード受信時に `(race_id, horse_number, prediction_phase)` で UPSERT（INSERT ON CONFLICT UPDATE）。更新時は `updated_at` を自動更新する。
- **速報マイニング（0B13）の扱い**: 速報系データ種別 0B13（速報タイム型データマイニング予想）で取得する場合も、本テーブルに速報値を逐次 UPSERT で上書きする。最終的に確定値で上書きされた結果が残る（オッズと同様の運用。詳細は [12-tables-odds.md](12-tables-odds.md) の「速報オッズの扱い」を参照）。**確定値を速報値で上書きしてはならない**。上書きルールは [40-etl-overview.md](40-etl-overview.md) セクション 3「データ更新ルール」を参照する。
- **race_entries との同期**: 必要に応じて `race_entries.post_dm_time` / `post_dm_error_plus` / `post_dm_error_minus` / `post_dm_rank` を本テーブルから冗長コピーする（同一レース・馬番・データ区分の最新を参照）。`race_entries` 側は確定値として `post_dm_*` プレフィックスを使用し、`dm_mining_predictions` は速報値として `dm_*` のまま保持する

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
    prediction_phase VARCHAR(1) NOT NULL,         -- データ区分（1:前日 2:当日 3:直前 7:成績 0:削除）
    
    -- 対戦型マイニング予想（JV TM_INFO 由来）
    tm_score VARCHAR(5),                     -- 予測スコア（000.0～100.0、右から1バイト目を小数点第1位）
    
    -- データ作成情報
    made_date DATE,                         -- データ作成年月日（yyyymmdd）
    made_hm VARCHAR(4),                     -- データ作成時分（HHMM）
    
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    
    PRIMARY KEY (race_id, horse_number, prediction_phase)
);
```

**インデックス定義**: `schemas/indexes.sql` を参照。

### データ更新方針

- **ETL**: TM レコード受信時に `(race_id, horse_number, prediction_phase)` で UPSERT（INSERT ON CONFLICT UPDATE）。更新時は `updated_at` を自動更新する。
- **速報マイニング（0B17）の扱い**: 速報系データ種別 0B17（速報対戦型データマイニング予想）で取得する場合も、本テーブルに速報値を逐次 UPSERT で上書きする。最終的に確定値で上書きされた結果が残る（オッズ・dm_mining_predictions と同様の運用）。**確定値を速報値で上書きしてはならない**。上書きルールは [40-etl-overview.md](40-etl-overview.md) セクション 3「データ更新ルール」を参照する。
- **出馬表での利用**: TMスコアが必要な場合は本テーブルを `race_id`, `horse_number` で JOIN して取得する（同一レース・馬番・データ区分の最新を参照）

---

## 8. etl_watermarks（増分取得用水準）

全フェーズの「最終取得日時」を保持するためのメタデータテーブルである。masters / pedigree / stats では次回差分取得の fromtime として使用し、races / odds / mining では運用監視（各フェーズがいつ最後に正常終了したか）の目的で記録する。

### 用途

- **phase=masters**: DIFF/DIFN の差分取得の起点。JV-Link の fromtime に渡す「マスタデータ最終取得日時」を格納する。マスタデータはレース日付に依存しないため、CLI の `--start-date` は使用せず、常に watermark または 1986 年固定値を fromtime とする。
- **phase=races**: レースフェーズの最終取得日時を記録する。races は `--start-date`/`--end-date` で日付範囲を指定するため、fromtime としては使用しないが、運用監視用に記録する。
- **phase=odds**: オッズフェーズの最終取得日時を記録する。races と同様、運用監視用に記録する。
- **phase=mining**: マイニングフェーズの最終取得日時を記録する。races と同様、運用監視用に記録する。
- **phase=pedigree**: BLDN/HN の差分取得の起点。JV-Link の fromtime に渡す「繁殖馬マスタ最終取得日時」を格納する。
- **phase=stats**: SNAP/SNPN の差分取得の起点。JV-Link の fromtime に渡す「出走別着度数最終取得日時」を格納する。

### 設計方針

- 水準の保存先: DB の `etl_watermarks` テーブルに保持する（進捗 JSON には持たない）。
- 全フェーズ共通: `load-data --phase <phase>` の正常終了時に `last_fetched_at` を UPSERT する。
- masters / pedigree / stats: 次回実行時に watermark が存在すれば差分取得の fromtime として使用する。
- races / odds / mining: 日付範囲指定のため fromtime としては使用しないが、最終取得日時として記録する。

### テーブル定義

```sql
CREATE TABLE etl_watermarks (
    phase VARCHAR(20) NOT NULL PRIMARY KEY,   -- 'masters', 'races', 'odds', 'mining', 'pedigree', 'stats'。load-data の --phase と対応
    last_fetched_at TIMESTAMP WITH TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);
```

- **phase**: `load-data --phase` の値と一致させる。全 6 フェーズ（`masters`, `races`, `odds`, `mining`, `pedigree`, `stats`）を格納する。
- **last_fetched_at**: 当該 phase で JV-Link からデータを取得した際の「取得終了時点」。JV-Link の fromtime は YYYYMMDDhhmmss 形式のため、保存時は TIMESTAMP WITH TIME ZONE に変換して格納する。
- **updated_at**: 行を更新した時刻。

### 更新タイミング

- **masters**: `load-data --phase masters`（DIFF/DIFN 両ストリーム処理後）を **正常終了**したときに、その実行の終了時刻で `last_fetched_at` を UPSERT する。初回は行が存在しないため INSERT、2 回目以降は UPDATE とする。次回実行時に watermark が存在すれば差分取得の fromtime として使用し、存在しなければ 1986 年からの全件取得となる。
- **races**: `load-data --phase races`（RACE ストリーム処理後）を **正常終了**したときに、その実行の終了時刻で `last_fetched_at` を UPSERT する。
- **odds**: `load-data --phase odds`（RACE ストリーム処理後）を **正常終了**したときに、その実行の終了時刻で `last_fetched_at` を UPSERT する。
- **mining**: `load-data --phase mining`（MING ストリーム処理後）を **正常終了**したときに、その実行の終了時刻で `last_fetched_at` を UPSERT する。
- **pedigree**: `load-data --phase pedigree`（BLDN ストリーム処理後）を **正常終了**したときに、その実行の終了時刻で `last_fetched_at` を UPSERT する。次回実行時に watermark が存在すれば差分取得の fromtime として使用し、存在しなければ 1986 年からの全件取得となる。
- **stats**: `load-data --phase stats`（SNAP/SNPN ストリーム処理後）を **正常終了**したときに、その実行の終了時刻で `last_fetched_at` を UPSERT する。次回実行時に watermark が存在すれば差分取得の fromtime として使用し、存在しなければ 1986 年からの全件取得となる。

### 参照

- 増分取得の全体設計・CLI 仕様: [06-roadmap.md](../app/06-roadmap.md) §7.2.2、[05-considerations.md](../app/05-considerations.md) C10。

---

## 9. 統計マテリアライズドビュー

統計データは `race_entries` テーブルから集計可能なため、マテリアライズドビューとして実装する。定義は `schemas/views.sql` を参照。

### 9-0. mv_ml_features（機械学習用フラットビュー）

JSONB・配列を数値カラムに展開し、Pandas / LightGBM 等で直接読み込み可能にする。詳細な設計は [50-ml-features.md](50-ml-features.md) を参照。

```sql
CREATE MATERIALIZED VIEW mv_ml_features AS
SELECT
    r.race_id,
    r.race_date,
    r.course_cd,
    r.distance,
    r.track_cd,
    r.weather_cd,
    r.track_condition_cd,

    -- ラップタイムの展開（NUMERIC[]配列から個別カラムへ）
    r.post_lap_time[1] AS lap_time_01,
    r.post_lap_time[2] AS lap_time_02,
    -- ... lap_time_03 ～ lap_time_10 ...

    -- コーナー通過順位の展開（JSONB から個別カラムへ）
    -- corner_1_pos ～ corner_4_pos ...

    -- 払い戻し情報の展開（JSONB 配列から個別カラムへ）
    -- prize_money_1st ～ prize_money_5th ...

FROM races r
WHERE r.post_lap_time IS NOT NULL;

CREATE UNIQUE INDEX idx_mv_ml_features_race_id ON mv_ml_features(race_id);
CREATE INDEX idx_mv_ml_features_date ON mv_ml_features(date);
CREATE INDEX idx_mv_ml_features_course_date ON mv_ml_features(course_cd, date DESC);
```

### 9-1. mv_horse_statistics（馬統計情報）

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

### 9-2. mv_jockey_statistics（騎手統計情報）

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

### 9-3. mv_trainer_statistics（調教師統計情報）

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

### 9-4. mv_jockey_trainer_statistics（騎手×調教師コンビ統計）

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

### 9-5. mv_jockey_course_statistics（騎手別コース成績統計）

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

### 9-6. mv_jockey_statistics_period（騎手期間別統計）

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
    -- ... 同構造 ...
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE post_final_position IS NOT NULL
  AND re.race_date >= CURRENT_DATE - INTERVAL '90 days'
GROUP BY jockey_cd

UNION ALL

SELECT 
    jockey_cd,
    '365days' AS period_type,
    -- ... 同構造 ...
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE post_final_position IS NOT NULL
  AND re.race_date >= CURRENT_DATE - INTERVAL '365 days'
GROUP BY jockey_cd;

CREATE UNIQUE INDEX idx_mv_jockey_statistics_period_pk ON mv_jockey_statistics_period(jockey_cd, period_type);
CREATE INDEX idx_mv_jockey_statistics_period_wins ON mv_jockey_statistics_period(period_type, total_wins DESC);
```

### 9-7. mv_broodmare_sire_statistics（母父（BMS）成績統計）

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
  AND h.dam_sire_cd <> '0000000000'
GROUP BY h.dam_sire_cd, h.dam_sire_name;

CREATE UNIQUE INDEX idx_mv_broodmare_sire_statistics_pk ON mv_broodmare_sire_statistics(broodmare_sire_cd);
CREATE INDEX idx_mv_broodmare_sire_statistics_wins ON mv_broodmare_sire_statistics(total_wins DESC);
```

### 一括更新プロシージャ

```sql
CREATE OR REPLACE PROCEDURE refresh_all_statistics()
LANGUAGE plpgsql AS $$
BEGIN
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_ml_features;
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
