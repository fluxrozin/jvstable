# 補助テーブル定義

本ドキュメントでは、血統閉包、繁殖馬マスタ、調教記録、出走別着度数、マイニング予想、ETL 水準管理などの補助テーブルの詳細な設計を定義する。馬の詳細（賞金・着回数・適性等）は `horses` テーブルに含まれるため、`horses_detail` は廃止している。

---

## 目次

1. [pedigree_closure（血統閉包テーブル）](#1-pedigree_closure血統閉包テーブル)
2. [breeding_horses（繁殖馬マスタ）](#2-breeding_horses繁殖馬マスタ)
3. [training_records（調教記録）](#3-training_records調教記録)
4. [race_entry_stats（出走別着度数スナップショット）](#4-race_entry_stats出走別着度数スナップショット)
5. [error_logs（エラーログ）](#5-error_logsエラーログ)
6. [audit_logs（データ監査ログ）](#6-audit_logsデータ監査ログ)
7. [dm_mining_predictions（タイム型データマイニング予想）](#7-dm_mining_predictionsタイム型データマイニング予想)
8. [tm_mining_predictions（対戦型データマイニング予想）](#8-tm_mining_predictions対戦型データマイニング予想)
9. [etl_watermarks（増分取得用水準）](#9-etl_watermarks増分取得用水準)
10. [race_comments_features（コメント構造化特徴量）](#10-race_comments_featuresコメント構造化特徴量)
11. [race_comments_embeddings（コメントベクトル埋め込み）](#11-race_comments_embeddingsコメントベクトル埋め込み)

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

- **手動実行**: 閉包を再構築するときは `uv run jvstable refresh-pedigree [GENERATIONS]` を実行する。世代数は 3, 4, 5 のいずれか（省略時は 4）。3 を指定すると horses テーブルの非正規化カラムのみを使用し高速に構築できる。マスタ投入後に閉包を更新したいときや、日次夜間バッチでマスタを流さずに閉包だけ更新する場合などに使用する。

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

| 方策                                     | 効果           | 備考                                                                                                                                                                             |
| ---------------------------------------- | -------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **再帰 CTE 廃止・世代別 INSERT**         | 大             | 再帰 CTE をやめ、1〜3 代は horses の非正規化カラムから直接 INSERT、4・5 代は「前世代 × horses」の単純 JOIN で INSERT。プランナがインデックスを効かせやすく、メモリも抑えられる。 |
| **work_mem の増加**                      | 中             | `SET LOCAL work_mem = '512MB'` などで GROUP BY / ハッシュ結合のディスク溢出を抑制。                                                                                              |
| **breeding_horses の正規化インデックス** | 小〜中         | `idx_breeding_horses_horse_cd_norm` を追加し、4・5 代拡張時の JOIN をインデックス検索にできるようにする。                                                                        |
| **UNLOGGED 化（手順内のみ）**            | 大（I/O 削減） | 再構築中だけ `pedigree_closure` を UNLOGGED にし、完了後に LOGGED に戻す。クラッシュ時は閉包を再構築する前提で WAL と I/O を削減。                                               |

上記のうち「再帰 CTE 廃止・世代別 INSERT」を採用した実装が `schemas/init.sql` の `refresh_pedigree_closure` である。

> **注意**: 最新の実装は `schemas/init.sql` を参照すること。以下は主要な設計方針の説明である。

### 実装の概要

プロシージャは以下の手順で血統閉包を構築する：

1. **1〜3 代**: `horses` テーブルの非正規化カラム（`sire_cd`, `dam_cd`, `sire_sire_cd` 等）から直接 INSERT
2. **4・5 代**: `breeding_horses` テーブルのみを使用し、`breeding_reg_no`（PK）で JOIN して祖先を拡張

**ancestor_cd の形式（重要）**: `ancestor_cd` は**全世代で繁殖登録番号形式**（`'11...'`形式）に統一されている。`horses` テーブルの非正規化カラム（`sire_cd`, `dam_cd` 等）は繁殖登録番号を格納しており、`breeding_horses.breeding_reg_no` と同じ形式である。この統一により、世代をまたいだクロス判定（同じ祖先が父系・母系両方に現れる検出）が正しく動作する。

**ancestor_name の取得方針**: 1〜3 代目は `horses` の非正規化カラム（`sire_name`, `dam_name` 等）から取得する。4・5 代目は `breeding_horses` から `LEFT JOIN` で取得し、未登録の祖先でも行を生成する。

**重複の除去**: 同一の (ancestor_cd, descendant_cd, generation) が複数経路で生成される可能性がある（父系・母系両方に現れる祖先など）。主キー制約違反を防ぐため、各 INSERT 文に `ON CONFLICT (ancestor_cd, descendant_cd, generation) DO NOTHING` を付与している。

**既存 DB での更新**: `uv run jvstable refresh-pedigree`（4 代まで）または `refresh-pedigree 5`（5 代まで）を実行すると、**常に init.sql の最新プロシージャ定義を DB に適用してから** CALL する。手動で `CREATE OR REPLACE PROCEDURE` を流す必要はない。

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

| 仕様               | レコード種別 | 構造体         | 主な項目                                                                                                                                                     |
| ------------------ | ------------ | -------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| １８．繁殖馬マスタ | HN (251B)    | JV_HN_HANSYOKU | 繁殖登録番号(キー)、血統登録番号、馬名、馬名カナ、馬名英字、生年、性別コード、毛色コード、繁殖馬持込区分、輸入年、産地名、父馬繁殖登録番号、母馬繁殖登録番号 |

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
    broodmare_type VARCHAR(1),              -- 繁殖馬持込区分（HN HansyokuMochiKubun）
    import_year VARCHAR(4),                 -- 輸入年（HN ImportYear）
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

- **取得**: `uv run jvstable load-data --start-date 1986-01-01 --end-date 2099-12-31 --phase pedigree [--setup]`。BLDN を 1986 年起点で開き、HN レコードをパースして `breeding_horses` に UPSERT する。
- **閉包の 4・5 代**: `refresh_pedigree_closure(p_max_generation)` は、1〜3 代を horses（UM）から構築したあと、**breeding_horses が存在する場合**に 3 代目の祖先の繁殖登録番号で父・母を辿り、4 代目・5 代目を INSERT（ON CONFLICT DO NOTHING）する。曾祖父母が horses に無くても breeding_horses にいれば 4・5 代が埋まる。
- **運用順**: masters（DIFF/DIFN）→ **pedigree（BLDN）** → refresh-pedigree 5。

### JV-Data からの構築（HN・SK）— 詳細

SK は**現行では未実装**。HN は上記のとおり pedigree フェーズで BLDN から取得し `breeding_horses` に投入している。以下は SK や UM に依存しない構成を検討する場合の参照用である。

| 仕様               | レコード種別 | 主な項目                                                             | 閉包への使われ方                                                                                                                                                                                        |
| ------------------ | ------------ | -------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| １８．繁殖馬マスタ | HN (251B)    | 繁殖登録番号(キー)、血統登録番号、父馬繁殖登録番号、母馬繁殖登録番号 | 繁殖登録番号↔血統登録番号の対応。親子は「父馬/母馬 繁殖登録番号」をHNで血統登録番号に変換して (ancestor_cd, descendant_cd, 1) を生成。HNのみで再帰すれば5代まで構築可能。                               |
| １９．産駒マスタ   | SK (208B)    | 血統登録番号(キー)、3代血統 繁殖登録番号(14繰返×10B)                 | 血統登録番号=子孫、14位置=父・母・父父・父母・母父・母母・…・母母母。各位置の繁殖登録番号をHNで血統登録番号に変換し、(ancestor_cd, descendant_cd, generation) を生成。SKからは**3代**まで一括取得可能。 |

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

**パーティション**: `training_date` を年単位でレンジパーティション。pg_partman で自動管理（`p_start_partition => '1986-01-01'`、`p_premake => 2`）。詳細は [partitions.md](partitions.md) を参照。

**インデックス定義**: `schemas/indexes.sql` を参照。

**race_id の投入**: JV-Data の HC/WC には出走レース ID がない。load-data の後に `refresh-training-race-ids` を実行すると、`race_id` が NULL の行について、調教日以降のその馬の最初の出走（race_entries）の race_id で更新される。詳細は [column-gap.md §13 training_records](../etl/column-gap.md#13-training_records) を参照。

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

## 4. race_entry_stats（出走別着度数スナップショット）

出走時点での馬・騎手・調教師・馬主・生産者の成績スナップショットを保持するテーブルである。JV-Data の CK レコード（出走別着度数）に対応する。レースの前走分析や統計モデルの時系列特徴量として使用する。

### 目的

- 出走時点の各エンティティの成績を、当時の値で記録する（MV とは異なり、過去の値が保存される）
- 馬場別・距離別・競馬場別の着回数を詳細に保持する

### テーブル概要

| 項目           | 値                                               |
| -------------- | ------------------------------------------------ |
| テーブル名     | race_entry_stats                                 |
| JV-Data対応    | JV_CK_CHAKU                                      |
| 主キー         | (id, race_date)                                  |
| ユニーク制約   | (race_id, horse_cd, race_date)                   |
| 外部キー       | race_id → races(race_id)                         |
| パーティション | 年単位（race_date）、pg_partman 管理、2004年開始 |
| カラム数       | 約370                                            |

### カラム構成

5つのセクションで構成される:

1. **キーカラム**: id, race_id, horse_cd, race_date
2. **馬セクション** (~80カラム): 賞金6、着回数(総合/JRA)2、馬場別7、馬場状態別12、距離別18、競馬場別30、脚質傾向4、登録レース数1
3. **騎手セクション** (~120カラム): 本年成績(賞金5+着回数(馬場3+距離18+競馬場30))、累計成績(同構成)
4. **調教師セクション** (~120カラム): 本年成績(同構成)、累計成績(同構成)
5. **馬主・生産者セクション** (~20カラム): 本年/累計の賞金・着回数

着回数カラムはすべて JSONB 型で `[1着,2着,3着,4着,5着,着外]` の6要素配列を格納する。

### 設計判断

- **カラム数が多い理由**: JV-Data CK レコードが馬場別×距離別×競馬場別の着回数を網羅的に提供しており、それをフラットに展開している。JSONB でネストする選択肢もあったが、SQL での直接参照を優先した
- **パーティション開始が2004年の理由**: CK データの JV-Data 提供開始が2004年であるため
- **MV との使い分け**: MV（mv_horse_statistics 等）は「最新の累計統計」、race_entry_stats は「出走時点のスナップショット」という役割の違いがある

### 関連ドキュメント

- [パーティション](partitions.md): pg_partman 設定の詳細
- [ETLレコード](../etl/records.md): CK レコードのパース・ロード仕様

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
    occurred_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    resolved_at TIMESTAMP WITH TIME ZONE,
    resolution_note TEXT
);
```

**インデックス定義**: `schemas/indexes.sql` を参照。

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
    changed_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);
```

**インデックス定義**: `schemas/indexes.sql` を参照。

---

## 7. dm_mining_predictions（タイム型データマイニング予想）

JV-Data の **DM**（タイム型データマイニング予想、レコード種別 DM / JV_DM_INFO）に対応する。予想走破タイムと誤差（信頼度）を出走馬単位で保持する。

### 用途

- レース単位のタイム型マイニング予想の参照（前日/当日/直前の別保持）
- `race_entries` との JOIN による出走馬別予想タイムの取得
- 予想順位は本テーブルの `dm_time` から導出可能（または `race_entries.post_dm_rank` の冗長値を利用）

### JV-Data 対応

| 仕様                               | レコード種別 | 構造体     | 主な項目                                                                                                       |
| ---------------------------------- | ------------ | ---------- | -------------------------------------------------------------------------------------------------------------- |
| ２８．タイム型データマイニング予想 | DM (303B)    | JV_DM_INFO | レコードヘッダー、RACE_ID、データ作成時分、&lt;マイニング予想&gt; 18件（馬番・予想走破タイム・予想誤差＋／－） |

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
- **速報マイニング（0B13）の扱い**: 速報系データ種別 0B13（速報タイム型データマイニング予想）で取得する場合も、本テーブルに速報値を逐次 UPSERT で上書きする。最終的に確定値で上書きされた結果が残る（オッズと同様の運用。詳細は [tables-odds.md](tables-odds.md) の「速報オッズの扱い」を参照）。**確定値を速報値で上書きしてはならない**。上書きルールは [ETL概要](../etl/README.md) セクション 3「データ更新ルール」を参照する。
- **race_entries との同期**: 必要に応じて `race_entries.post_dm_time` / `post_dm_error_plus` / `post_dm_error_minus` / `post_dm_rank` を本テーブルから冗長コピーする（同一レース・馬番・データ区分の最新を参照）。`race_entries` 側は確定値として `post_dm_*` プレフィックスを使用し、`dm_mining_predictions` は速報値として `dm_*` のまま保持する

---

## 8. tm_mining_predictions（対戦型データマイニング予想）

JV-Data の **TM**（対戦型データマイニング予想、レコード種別 TM / JV_TM_INFO）に対応する。予測スコアを出走馬単位で保持する。

### 用途

- レース単位の対戦型マイニング予想の参照（前日/当日/直前の別保持）
- `race_entries` との JOIN による出走馬別予測スコアの取得
- スコア比較による対戦優劣の分析

### JV-Data 対応

| 仕様                             | レコード種別 | 構造体     | 主な項目                                                                                   |
| -------------------------------- | ------------ | ---------- | ------------------------------------------------------------------------------------------ |
| ２９．対戦型データマイニング予想 | TM (141B)    | JV_TM_INFO | レコードヘッダー、RACE_ID、データ作成時分、&lt;マイニング予想&gt; 18件（馬番・予測スコア） |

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
- **速報マイニング（0B17）の扱い**: 速報系データ種別 0B17（速報対戦型データマイニング予想）で取得する場合も、本テーブルに速報値を逐次 UPSERT で上書きする。最終的に確定値で上書きされた結果が残る（オッズ・dm_mining_predictions と同様の運用）。**確定値を速報値で上書きしてはならない**。上書きルールは [ETL概要](../etl/README.md) セクション 3「データ更新ルール」を参照する。
- **出馬表での利用**: TMスコアが必要な場合は本テーブルを `race_id`, `horse_number` で JOIN して取得する（同一レース・馬番・データ区分の最新を参照）

---

## 9. etl_watermarks（増分取得用水準）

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

- 増分取得の全体設計・CLI 仕様: [../operations/commands.md](../operations/commands.md) を参照する。

---

## 10. race_comments_features（コメント構造化特徴量）

`race_entries_extra` のテキストカラム（厩舎コメント、調教短評等）を LLM で分析し、構造化された特徴量を JSONB で格納するテーブルである。LightGBM 等の予測モデルへの入力として使用する。

### 用途

- LLM による自然言語テキストの構造化（自信度スコア、感情分析、懸念事項の抽出等）
- 予測モデルの特徴量エンジニアリング
- プロンプトバージョン管理による分析結果の再現性確保

### 設計方針

- **JSONB で柔軟性を確保**: プロンプトを変えて抽出項目が増えても DDL 変更なしで対応できる。プロンプト設計が安定した段階で、頻出フィルタ項目をトップレベルカラムに昇格させるリファクタリングを検討する
- **モデル・プロンプトの組み合わせ管理**: `llm_model` + `prompt_version` でユニーク制約を構成し、A/B テストやモデル切替時に新旧の結果を共存させられる
- **パーティションあり**: `race_entries` / `race_entries_extra` と同じ `race_date` 年単位パーティションを使用する。`v_ml_features` 等との JOIN 時にパーティションプルーニングが効く
- **再生成**: プロンプト変更時は該当の `(llm_model, prompt_version)` を DELETE → 再生成する

### テーブル定義

```sql
CREATE TABLE race_comments_features (
    id SERIAL,
    race_id VARCHAR(12) NOT NULL,
    horse_number INTEGER NOT NULL,
    race_date DATE NOT NULL,                  -- パーティションキー

    -- 分析メタデータ
    target_column VARCHAR(50) NOT NULL,       -- 分析対象カラム名（例: 'kb_stable_comment', 'nk_training_brief'）
    llm_model VARCHAR(50) NOT NULL,           -- LLM モデル名（例: 'gpt-5-nano-2025-08-07'）
    prompt_version VARCHAR(20) NOT NULL DEFAULT 'v1.1', -- プロンプトバージョン

    -- LLM 出力（JSONB で柔軟性を確保）
    -- 例: {"confidence": 8, "is_fat": false, "tone": "positive", "concerns": ["gate"]}
    analysis_result JSONB NOT NULL,

    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,

    PRIMARY KEY (id, race_date),
    -- 同一馬・同一カラム・同一モデル・同一プロンプトの分析は 1 件のみ
    CONSTRAINT uk_race_comments_features UNIQUE (
        race_id, horse_number, target_column, llm_model, prompt_version, race_date
    ),
    FOREIGN KEY (race_id) REFERENCES races(race_id)
) PARTITION BY RANGE (race_date);

-- パーティション定義は [partitions.md](partitions.md) を参照。DDL は schemas/init.sql を正本とする。
```

**インデックス定義**: `schemas/indexes.sql` を参照。

### 分析対象カラム（`target_column` の値）

LLM 構造化の対象は以下の 3 カラムである。`kb_training_brief` / `nk_training_brief` は短文（5〜10文字）のため LLM 構造化のコスパが悪く、キーワードマッチまたはベクトル類似度で活用する。

前走分析用ビュー `v_horse_previous_races` は、上記 3 カラムに対応する `analysis_result` を `kb_stable_comment_features` / `nk_stable_comment_features` / `kb_training_analysis_features` として別名結合する（`schemas/views.sql` を参照）。

| `target_column`        | データソース | 内容                                   | LLM 構造化 |
| ---------------------- | ------------ | -------------------------------------- | ---------- |
| `kb_stable_comment`    | 競馬ブック   | 厩舎コメント（調教コメント等の自由文） | **対象**   |
| `nk_stable_comment`    | netkeiba     | 厩舎コメント（質問＋回答形式）         | **対象**   |
| `kb_training_analysis` | 競馬ブック   | 調教解説（重賞・OP クラスのみ）        | **対象**   |
| `kb_training_brief`    | 競馬ブック   | 調教短評（定型句 5〜10文字）           | 対象外     |
| `nk_training_brief`    | netkeiba     | 調教短評（定型句 5〜10文字）           | 対象外     |

### LLM モデルの選定

**OpenAI gpt-5-nano-2025-08-07** を採用する（2026年2月時点）。本タスクは「短い日本語テキスト → 固定スキーマの JSON」という単純な分類・スコアリングであり、推論力は不要である。Structured Outputs により JSON スキーマ準拠の出力を強制でき、パース失敗リスクはほぼゼロである。Batch API を併用することで、初回バックフィルのコストを 50% に抑えられる。

| モデル                              | Input / 1M | Output / 1M | 年間コスト（推定） | 備考                                 |
| ----------------------------------- | ---------- | ----------- | ------------------ | ------------------------------------ |
| **gpt-5-nano（通常 API）**（採用）  | $0.10      | $0.40       | **~$8**            | 日次更新用。即時レスポンス           |
| **gpt-5-nano（Batch API）**（採用） | $0.05      | $0.20       | —                  | 初回バックフィル / 再生成用。50% OFF |
| Gemini 2.0 Flash                    | $0.10      | $0.40       | ~$8                | 低コスト・高速                       |

日次更新は通常 API、初回バックフィルおよびプロンプト改訂時の再生成は Batch API を使用する。詳細は [../development/comment-analysis.md §3](../development/comment-analysis.md#3-構造化パイプラインllm) を参照すること。

### `analysis_result` JSONB スキーマ

`analysis_result` の内部構造は `target_column` ごとに異なる。プロンプトバージョン（`prompt_version`）の変更に伴いフィールドが増減する可能性があるため JSONB で柔軟性を確保している。以下は **v1.1** 時点のスキーマ定義である。

正本は `src/jvstable/ml/prompts.py` のプロンプト定義であり、本セクションはそのリファレンスである。

#### stable_comment 用（kb_stable_comment / nk_stable_comment 共通、v1.1: 11フィールド）

| フィールド             | 型          | 値域                                                                                            | NOT NULL | 説明                                            |
| ---------------------- | ----------- | ----------------------------------------------------------------------------------------------- | -------- | ----------------------------------------------- |
| `confidence`           | int         | 1–5                                                                                             | YES      | 陣営自信度（ルーブリック準拠）                  |
| `prev_excuse`          | bool        | true / false                                                                                    | YES      | 前走敗因への言及有無                            |
| `prev_excuse_type`     | str \| null | `pace` / `position` / `interference` / `surface` / `distance` / `start` / `condition` / `other` | NO       | 前走敗因の種別（`prev_excuse=false` 時は null） |
| `improvement_expected` | bool        | true / false                                                                                    | YES      | 上積み・変わり身の期待表明                      |
| `fit_mention`          | str         | `positive` / `negative` / `none`                                                                | YES      | 距離・コース適性への言及                        |
| `equipment_change`     | bool        | true / false                                                                                    | YES      | 装具変更への言及                                |
| `temperament_concern`  | bool        | true / false                                                                                    | YES      | 気性面の課題への言及                            |
| `rest_context`         | str         | `fresh` / `second_start` / `short_interval` / `none`                                            | YES      | 休み明け文脈                                    |
| `gate_concern`         | bool        | true / false                                                                                    | YES      | ゲート・発馬課題への言及                        |
| `health_concern`       | bool        | true / false                                                                                    | YES      | 健康・故障懸念への言及                          |
| `body_mention`         | str         | `positive` / `negative` / `none`                                                                | YES      | 馬体への言及                                    |

出力例:

```json
{
  "confidence": 4,
  "prev_excuse": true,
  "prev_excuse_type": "position",
  "improvement_expected": true,
  "fit_mention": "positive",
  "equipment_change": false,
  "temperament_concern": false,
  "rest_context": "second_start",
  "gate_concern": false,
  "health_concern": false,
  "body_mention": "none"
}
```

#### training_analysis 用（kb_training_analysis、v1.1: 9フィールド）

| フィールド        | 型          | 値域                                 | NOT NULL | 説明                                    |
| ----------------- | ----------- | ------------------------------------ | -------- | --------------------------------------- |
| `overall_score`   | int         | 1–5                                  | YES      | 調教総合評価（ルーブリック準拠）        |
| `fitness_trend`   | str         | `improving` / `stable` / `declining` | YES      | 状態変化の方向                          |
| `intensity`       | str         | `heavy` / `moderate` / `light`       | YES      | 調教強度                                |
| `movement_score`  | int         | 1–5                                  | YES      | 動きの質                                |
| `workmate_result` | str \| null | `ahead` / `even` / `behind`          | NO       | 併走結果（併走なし時は null）           |
| `workmate_level`  | str \| null | `superior` / `equal` / `inferior`    | NO       | 併走相手の格（併走なし時は null）       |
| `response`        | str \| null | `light` / `moderate` / `hard`        | NO       | 手応え（余裕度）（判断不能時は null）   |
| `body_condition`  | str \| null | `tightened` / `normal` / `heavy`     | NO       | 馬体の状態（言及なし時は null）         |
| `temperament`     | str \| null | `calm` / `normal` / `high`           | NO       | テンション・精神面（言及なし時は null） |

出力例:

```json
{
  "overall_score": 5,
  "fitness_trend": "improving",
  "intensity": "moderate",
  "movement_score": 5,
  "workmate_result": "ahead",
  "workmate_level": "superior",
  "response": "light",
  "body_condition": "tightened",
  "temperament": "normal"
}
```

---

## 11. race_comments_embeddings（コメントベクトル埋め込み）

`race_entries_extra` のテキストカラムをエンベディングモデルでベクトル化し、pgvector で格納するテーブルである。RAG（検索拡張生成）や類似コメント検索に使用する。

### 用途

- 類似コメント検索（「過去に同様の厩舎コメントがあったレースの結果を調べる」等）
- RAG パイプラインでの検索ソース
- テキスト特徴量のベクトル表現として予測モデルに入力

### 設計方針

- **パーティションなし**: ベクトル類似検索（HNSW / IVFFlat）はグローバルインデックスを前提とする。パーティション分割すると各パーティションに個別のインデックスが作られ、KNN 検索が非効率になるため、非パーティションとする
- **次元数はメインモデルに合わせて固定**: モデル変更時は `TRUNCATE → ALTER COLUMN vector_data TYPE vector(N) → 再生成` で対応する
- **`source_text` を再掲**: ベクトル検索結果の表示やデバッグ時に JOIN なしで元テキストを返せるようにする
- **`embedding_model` でモデルを記録**: モデル変更時の追跡可能性を確保する

### テーブル定義

```sql
-- pgvector 拡張が前提（init.sql で CREATE EXTENSION vector 済み）
CREATE TABLE race_comments_embeddings (
    id BIGSERIAL PRIMARY KEY,
    race_id VARCHAR(12) NOT NULL,
    horse_number INTEGER NOT NULL,
    race_date DATE NOT NULL,                    -- JOIN 用（パーティションキーではない）

    -- 分析メタデータ
    target_column VARCHAR(50) NOT NULL,         -- 埋め込み対象カラム名（例: 'kb_stable_comment'）
    embedding_model VARCHAR(50) NOT NULL,       -- モデル名（例: 'cl-nagoya/ruri-v3-70m'）

    -- ベクトルデータ（次元数はメインモデルに合わせて固定）
    vector_data vector(384),                    -- Ruri v3-70m: 384 次元

    -- デバッグ・RAG レスポンス表示用（元テキスト再掲）
    source_text TEXT,

    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,

    -- 同一馬・同一カラム・同一モデルの埋め込みは 1 件のみ
    CONSTRAINT uk_race_comments_embeddings UNIQUE (
        race_id, horse_number, target_column, embedding_model
    ),
    FOREIGN KEY (race_id) REFERENCES races(race_id)
);
```

**インデックス定義**: `schemas/indexes.sql` を参照。

### エンベディングモデルの選定

NAS（Synology DS1823xs+, Ryzen V1780B 4C/8T, GPU なし）上でローカル CPU 推論を行う前提で選定する。

| モデル                  | パラメータ | 次元 | メモリ  | 推論速度（目安） | 位置づけ                           |
| ----------------------- | ---------- | ---- | ------- | ---------------- | ---------------------------------- |
| **Ruri v3-70m**（推奨） | 70M        | 384  | ~280 MB | ~10 ms/件        | 日本語特化・軽量。NAS で余裕で動作 |
| multilingual-e5-small   | 118M       | 384  | ~450 MB | ~15 ms/件        | 多言語対応。実績豊富               |
| Ruri v3-310m            | 315M       | 768  | ~1.2 GB | ~40 ms/件        | 日本語最高精度。RAM 16 GB 以上推奨 |

- **第 1 候補は Ruri v3-70m**: 名古屋大学開発の日本語特化モデルで、384 次元・70M パラメータと軽量でありながら日本語ベンチマーク（JMTEB）で高いスコアを記録している。競馬コメントは日本語テキストであるため、多言語モデルより日本語特化モデルが適切である
- 10 年分（約 49 万件 × 5 カラム = 最大 245 万件）の全件処理は **数時間**で完了する見込みであり、NAS のバックグラウンドジョブとして夜間に実行可能である

### 容量見積もり（10 年間）

前提: 年間 3,500 レース × 14 頭 = 49,000 件/年、10 年で 490,000 件。

| シナリオ        | 行数      | 純データ量 | HNSW インデックス込み |
| --------------- | --------- | ---------- | --------------------- |
| 全件 × 5 カラム | 2,450,000 | 4.3 GB     | 6.4 GB                |
| 全件 × 3 カラム | 1,470,000 | 2.6 GB     | 3.8 GB                |
| 50% × 5 カラム  | 1,225,000 | 2.1 GB     | 3.2 GB                |

1 行あたり約 1.8 KB（うちベクトル 1,536 bytes = 384 次元 × 4 bytes/float）。

### HNSW インデックスパラメータ

```sql
CREATE INDEX idx_race_comments_embeddings_hnsw
    ON race_comments_embeddings
    USING hnsw (vector_data vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);
```

- `m = 16`: 各ノードの接続数。精度と速度のバランス（デフォルト 16）
- `ef_construction = 64`: インデックス構築時の探索幅。大きいほど高精度だが構築が遅い
- `vector_cosine_ops`: コサイン類似度で検索する

### 類似検索クエリ例

```sql
-- 特定のコメントに類似した過去のコメントを検索
SELECT
    e.race_id,
    e.horse_number,
    e.source_text,
    e.vector_data <=> :query_vector AS distance
FROM race_comments_embeddings e
WHERE e.target_column = 'nk_stable_comment'
  AND e.embedding_model = 'cl-nagoya/ruri-v3-70m'
ORDER BY e.vector_data <=> :query_vector
LIMIT 10;
```

---

## 関連ドキュメント

- マテリアライズドビュー・SQL 関数の定義は [views.md](views.md) を参照すること
- テキストカラムの元テーブル定義は [tables-races.md §3 race_entries_extra](tables-races.md#3-race_entries_extra出走馬追加情報) を参照すること
- 容量計画は [capacity.md](capacity.md) を参照すること
- コメント構造化・ベクトル化パイプラインの詳細（プロンプト設計・バッチ処理・コスト見積もり）は [../development/comment-analysis.md](../development/comment-analysis.md) を参照すること
