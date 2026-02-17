# グラフ構造分析用VIEW（GNN準備）

Graph Neural Networks (GNN) やEmbedding（Node2Vec等）の学習データ生成を支援するための、エッジリスト形式のVIEW定義である。

---

## 目次

- [グラフ構造分析用VIEW（GNN準備）](#グラフ構造分析用viewgnn準備)
  - [目次](#目次)
  - [1. 血統グラフエッジ](#1-血統グラフエッジ)
  - [2. 人脈・関係グラフエッジ](#2-人脈関係グラフエッジ)
  - [3. 異質グラフエッジ](#3-異質グラフエッジ)
  - [4. 競走関係グラフエッジ](#4-競走関係グラフエッジ)
  - [関連ドキュメント](#関連ドキュメント)

---

## 1. 血統グラフエッジ

馬の親子関係をエッジリストとして抽出する。

```sql
CREATE VIEW v_graph_pedigree_edges AS
-- 父馬との関係
SELECT
    horse_cd AS source_cd,
    sire_cd AS target_cd,
    'sire' AS relation_type,
    1.0 AS weight
FROM horses
WHERE sire_cd IS NOT NULL

UNION ALL

-- 母馬との関係
SELECT
    horse_cd AS source_cd,
    dam_cd AS target_cd,
    'dam' AS relation_type,
    1.0 AS weight
FROM horses
WHERE dam_cd IS NOT NULL;
```

**使用ケース**:

- 血統に基づくGraph Embedding（Node2Vec等）の学習
- 血統パターンの分析
- 産駒成績の予測

**出力サンプル**:

| source_cd    | target_cd    | relation_type | weight |
| ------------ | ------------ | ------------- | ------ |
| `1234567890` | `0001122334` | `sire`        | `1.0`  |
| `1234567890` | `0005566778` | `dam`         | `1.0`  |

---

## 2. 人脈・関係グラフエッジ

騎手、調教師、馬主の間の関係性をエッジリストとして抽出する。

```sql
CREATE VIEW v_graph_human_edges AS
-- 騎手の所属関係（Jockey -> Trainer）
SELECT
    jockey_cd AS source_cd,
    'jockey' AS source_type,
    trainer_cd AS target_cd,
    'trainer' AS target_type,
    'affiliation' AS relation_type,
    1.0 AS weight
FROM jockeys
WHERE trainer_cd IS NOT NULL

UNION ALL

-- 騎手と調教師の共演関係（Collaboration: レースでの騎乗回数を重みとする）
SELECT
    jockey_cd AS source_cd,
    'jockey' AS source_type,
    trainer_cd AS target_cd,
    'trainer' AS target_type,
    'collaboration' AS relation_type,
    COUNT(*)::numeric AS weight
FROM race_entries
WHERE jockey_cd IS NOT NULL AND trainer_cd IS NOT NULL
  AND data_division IN ('7', '6')       -- JRA のみ
GROUP BY jockey_cd, trainer_cd;
```

**使用ケース**:

- 騎手・調教師のコンビ成績分析
- 人脈ネットワークの可視化
- 騎手変更時の影響分析

**出力サンプル**:

| source_cd | source_type | target_cd | target_type | relation_type   | weight  |
| --------- | ----------- | --------- | ----------- | --------------- | ------- |
| `12345`   | `jockey`    | `67890`   | `trainer`   | `affiliation`   | `1.0`   |
| `12345`   | `jockey`    | `67890`   | `trainer`   | `collaboration` | `150.0` |

---

## 3. 異質グラフエッジ

馬、騎手、調教師、コース（環境）を含む異質グラフ（Heterogeneous Graph）のエッジリストである。

```sql
CREATE VIEW v_graph_hetero_edges AS
-- 1. Horse --[ridden_by]--> Jockey
SELECT
    horse_cd AS source_cd,
    'horse' AS source_type,
    jockey_cd AS target_cd,
    'jockey' AS target_type,
    'ridden_by' AS relation_type,
    COUNT(*)::numeric AS weight,
    NULL::jsonb AS edge_attr
FROM race_entries
WHERE jockey_cd IS NOT NULL
  AND data_division IN ('7', '6')       -- JRA のみ
GROUP BY horse_cd, jockey_cd

UNION ALL

-- 2. Horse --[trained_by]--> Trainer
SELECT
    horse_cd AS source_cd,
    'horse' AS source_type,
    trainer_cd AS target_cd,
    'trainer' AS target_type,
    'trained_by' AS relation_type,
    COUNT(*)::numeric AS weight,
    NULL::jsonb AS edge_attr
FROM race_entries
WHERE trainer_cd IS NOT NULL
  AND data_division IN ('7', '6')       -- JRA のみ
GROUP BY horse_cd, trainer_cd

UNION ALL

-- 3. Horse --[raced_at]--> Course（冗長化カラム使用、races JOIN 不要）
SELECT
    re.horse_cd AS source_cd,
    'horse' AS source_type,
    re.course_cd || '-' || re.track_cd || '-' || re.distance AS target_cd,
    'course' AS target_type,
    'raced_at' AS relation_type,
    COUNT(*)::numeric AS weight,
    jsonb_build_object(
        'best_pos', MIN(re.post_final_position),
        'avg_pos', AVG(re.post_final_position)
    ) AS edge_attr
FROM race_entries re
WHERE re.data_division IN ('7', '6')    -- JRA のみ
  AND re.post_final_position > 0
GROUP BY re.horse_cd, re.course_cd, re.track_cd, re.distance;
```

> **設計注記**: 「Horse --[raced_at]--> Course」サブクエリは `race_entries` の冗長化カラム（`course_cd`, `track_cd`, `distance`）を直接使用しており、`races` テーブルとの JOIN は不要である。

**使用ケース**:

- Heterogeneous Graph Neural Networks (HetGNN) の学習
- 馬・騎手・調教師・コースの関係性分析
- コース適性の予測

**出力サンプル**:

| source_cd    | source_type | target_cd    | target_type | relation_type | weight | edge_attr                         |
| ------------ | ----------- | ------------ | ----------- | ------------- | ------ | --------------------------------- |
| `1234567890` | `horse`     | `12345`      | `jockey`    | `ridden_by`   | `15.0` | `null`                            |
| `1234567890` | `horse`     | `67890`      | `trainer`   | `trained_by`  | `30.0` | `null`                            |
| `1234567890` | `horse`     | `05-17-1600` | `course`    | `raced_at`    | `5.0`  | `{"best_pos": 1, "avg_pos": 2.4}` |

---

## 4. 競走関係グラフエッジ

「誰が誰に勝ったか」という対戦関係（Competition Graph）のエッジリストである。データ量が膨大になるため、使用時はレース日付やグレードでフィルタリングすることを推奨する。

**想定ユースケース**:

- 対戦成績の相対評価
- 推移律による強さの推定
- グラフニューラルネットワーク（GNN）の学習データ生成

**出力サンプル**:

| source_cd    | target_cd    | relation_type | weight | edge_attr                                           |
| ------------ | ------------ | ------------- | ------ | --------------------------------------------------- |
| `1234567890` | `0987654321` | `beat`        | `1.0`  | `{"race_id": "202606010801", "grade_cd": "A", ...}` |

```sql
CREATE VIEW v_graph_competition_edges AS
SELECT
    winner.horse_cd AS source_cd,
    loser.horse_cd AS target_cd,
    'beat'::text AS relation_type,
    (loser.post_final_position - winner.post_final_position)::numeric AS weight,
    jsonb_build_object(
        'race_id', winner.race_id,
        'grade_cd', r.grade_cd,
        'track_condition_cd', r.track_condition_cd,
        'margin', winner.post_margin_length,
        'winner_weight', winner.impost_weight,
        'loser_weight', loser.impost_weight
    ) AS edge_attr
FROM race_entries winner
JOIN race_entries loser ON winner.race_id = loser.race_id
    AND winner.post_final_position < loser.post_final_position
JOIN races r ON winner.race_id = r.race_id
WHERE winner.data_division IN ('7', '6')    -- JRA のみ
  AND loser.data_division IN ('7', '6')     -- JRA のみ
  AND winner.post_final_position > 0
  AND loser.post_final_position > 0;

-- 使用例: 特定期間の対戦関係を取得
SELECT * FROM v_graph_competition_edges
WHERE edge_attr->>'race_id' IN (
    SELECT race_id FROM races
    WHERE race_date >= '2026-01-01' AND race_date < '2026-02-01'
);
```

**性能警告**:

> **`SELECT * FROM v_graph_competition_edges` を WHERE 句なしで実行してはならない。**
>
> 本ビューは `race_entries` の自己結合であり、フィルタなしでは全年度の全レースに対して `n*(n-1)/2` の組み合わせを生成する。

- **データ量**: 1レースあたり最大 `n*(n-1)/2` エッジ（n=出走頭数）
- **18頭立ての場合**: 最大 153 エッジ/レース
- **年間データ量**: 約 50万エッジ/年（3,500レース × 平均143エッジ）
- **全年度（20年分）**: 約 1,000万エッジ — フィルタなしでは極めて重い
- **推奨**: 必ず `race_id`、`edge_attr->>'grade_cd'`、`edge_attr->>'race_id'` 等でフィルタすること
- **大規模取得が必要な場合**: 対象期間を絞って MATERIALIZED VIEW に書き出すか、テーブル関数化してフィルタを強制することを検討する

**使用例（フィルタリング）**:

```sql
-- 重賞レースのみの対戦関係を取得
SELECT * FROM v_graph_competition_edges
WHERE edge_attr->>'grade_cd' IN ('A', 'B', 'C');

-- 特定期間の対戦関係を取得（race_idの先頭4桁で年度フィルタ）
SELECT * FROM v_graph_competition_edges
WHERE edge_attr->>'race_id' LIKE '2026%';
```

---

## 関連ドキュメント

- [views.md](views.md): 分析用VIEW（前走データ・ML用ビュー）
- [views.md](views.md): マテリアライズドビュー・SQL関数定義
- [query-patterns.md](query-patterns.md): 頻出クエリパターン
- [tables-auxiliary.md](tables-auxiliary.md): 血統閉包テーブル（`pedigree_closure`）
