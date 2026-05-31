# 機械学習用特徴量

機械学習に活用するための数値型フィールドへの変換、派生特徴量の計算、統計マテリアライズドビュー、分析用 VIEW について定義する。

**運用方針**: 数値変換（`post_time_sec`, `post_time_diff_sec`, `post_margin_length`）は **ETL 時**（パーサー / ローダー）で計算・投入する。派生フィールド（`interval_days`, `post_pace_position_4c_ratio`, `post_speed_figure`）は **データロード完了後** に `orchestration/derived_columns.py` で一括更新する。統計マテリアライズドビューは `refresh_all_statistics()` プロシージャで一括更新する。`post_speed_figure_nishida` はスクレイピングで外部取得する。

---

## 1. 数値型フィールド（ETL 時投入）

JV-Data の文字列型データを数値型に変換して保持する。

### 走破タイム（post_time → post_time_sec）

| フィールド      | 型            | 説明                                         | 例       |
| --------------- | ------------- | -------------------------------------------- | -------- |
| `post_time`     | VARCHAR(4)    | JV-Data 元データ（分秒、「1375」= 1分37秒5） | `'1375'` |
| `post_time_sec` | DECIMAL(5, 1) | 秒単位に変換（機械学習用）                   | `97.5`   |

**実装**: ETL 時に `loaders/races/entries.py` の `_post_time_to_sec` で変換して投入する。

### タイム差（post_time_diff → post_time_diff_sec）

| フィールド           | 型            | 説明             | 例       |
| -------------------- | ------------- | ---------------- | -------- |
| `post_time_diff`     | VARCHAR(4)    | JV-Data 元データ | `'0003'` |
| `post_time_diff_sec` | DECIMAL(4, 1) | 秒単位に変換     | `0.3`    |

**実装**: `parsers/races.py` でパース時に `float(raw) / 10.0` で変換し、ローダー経由で投入する。

**分析用 VIEW（`v_horse_previous_races`）**: `post_time_diff_sec` は 1着のとき 2着との差、その他は 1着との差である。学習用にスケールを揃えるため、同 VIEW で `post_time_behind_winner_sec`（1着は 0、2着以下は勝ち馬からの遅れ秒）および `margin_over_runner_up_sec`（1着のみ 2着との差、それ以外は NULL）を定義している。`post_time_diff_sec` を列としても保持する。馬体重増減は `weight_diff_signed_kg`（`weight_diff_sign` と絶対値 `weight_diff` から構築、`999` は NULL）を用いる。

### 着差（post_margin_cd → post_margin_length）

JV-Data の着差コードを馬身単位に変換する。実装は `loaders/races/entries.py` の `_POST_MARGIN_CD_TO_LENGTH` マッピングを参照すること。

| 着差コード | 表記   | 馬身    |
| ---------- | ------ | ------- |
| `'D__'`    | 同着   | `0.00`  |
| `'H__'`    | ハナ   | `0.05`  |
| `'A__'`    | アタマ | `0.10`  |
| `'K__'`    | クビ   | `0.25`  |
| `'1__'`    | 1      | `1.00`  |
| `'2__'`    | 2      | `2.00`  |
| `'T__'`    | 大差   | `20.00` |

（全 24 パターン。詳細は実装コードを参照）

---

## 2. 派生フィールド（データロード完了後に一括更新）

`orchestration/derived_columns.py` で一括計算する。CLI コマンド `refresh-derived` で実行可能。

### interval_days（前走からの日数）

**計算ロジック**:

1. 同一馬（`horse_cd`）の対象レースより前のレースを検索
2. 前走条件: `post_final_position IS NOT NULL` または `exception_cd IN ('4','5','6')`（中止・失格・落馬再騎乗）
3. 除外: `exception_cd IN ('1','2','3')`（出走取消・発走除外・競走除外）
4. `interval_days = 対象レースの race_date - 前走の race_date`
5. 前走なし（デビュー戦等）: `NULL`

**実装**: ウィンドウ関数 `MAX() FILTER(...) OVER(PARTITION BY horse_cd ORDER BY race_date)` で一括計算する。`force=False`（既定）では `IS NULL` の行のみ、`force=True` で全行を再計算する。

### post_pace_position_4c_ratio（4コーナー順位率）

**計算式**: `(post_position_4c - 1) / (starter_count - 1)`（`starter_count = 1` の場合は `0`）

### post_speed_figure（簡易スピード指数）

距離帯別基準タイムと馬場状態の簡易補正で算出する。

```text
基準タイム:
  ≤1200m → 70.0    ≤1600m → 95.0    ≤2000m → 120.0
  ≤2400m → 145.0   >2400m → 170.0

距離補正: (distance - 1600) * 0.06
馬場補正: 良=0, 稍重=-1, 重=-2, 不良=-3

式: (基準タイム - post_time_sec + 距離補正 + 馬場補正) * -1 + 80
```

### post_speed_figure_nishida（西田式スピード指数）

内部計算ではなく、外部サイト（[競馬新聞&スピード指数](https://jiro8.sakura.ne.jp/)）からスクレイピングで取得する。基準タイム・馬場差・斤量補正が組み込まれた精密版である。詳細は [../scraping/README.md](../scraping/README.md) を参照。

---

## 3. 派生フィールド更新スケジュール

| フィールド                    | テーブル     | 更新タイミング   | 実装                                                   |
| ----------------------------- | ------------ | ---------------- | ------------------------------------------------------ |
| `post_time_sec`               | race_entries | ETL 投入時       | `loaders/races/entries.py`                             |
| `post_time_diff_sec`          | race_entries | ETL 投入時       | `parsers/races.py` → ローダー                          |
| `post_margin_length`          | race_entries | ETL 投入時       | `loaders/races/entries.py`                             |
| `interval_days`               | race_entries | データロード後   | `derived_columns.py` → CLI: `refresh-derived`          |
| `post_pace_position_4c_ratio` | race_entries | データロード後   | `derived_columns.py` → CLI: `refresh-derived`          |
| `post_speed_figure`           | race_entries | データロード後   | `derived_columns.py` → CLI: `refresh-derived`          |
| `post_speed_figure_nishida`   | race_entries | スクレイピング時 | 外部取得 → CLI: `scrape`                               |
| 統計 MV                       | `mv_*`       | 手動/定期        | `refresh_all_statistics()` → CLI: `refresh-statistics` |

---

## 4. 統計マテリアライズドビュー

統計データは `race_entries` テーブルから集計し、マテリアライズドビューとして事前計算する。MV の詳細定義は [../database/views.md](../database/views.md) を参照。

### MV 一覧

| MV 名                          | 用途                                  |
| ------------------------------ | ------------------------------------- |
| `mv_ml_features`               | JSONB/配列 → 数値展開（レースレベル） |
| `mv_horse_statistics`          | 馬のキャリア通算成績                  |
| `mv_jockey_statistics`         | 騎手のキャリア通算成績                |
| `mv_trainer_statistics`        | 調教師のキャリア通算成績              |
| `mv_jockey_trainer_statistics` | 騎手×調教師コンビ成績                 |
| `mv_jockey_course_statistics`  | 騎手別コース成績（JRA 10場）          |
| `mv_horse_course_statistics`   | 馬別コース成績（JRA 10場）            |
| `mv_trainer_course_statistics` | 調教師別コース成績（JRA 10場）        |
| `mv_sire_statistics`           | 種牡馬の産駒成績                      |
| `mv_sire_course_statistics`    | 種牡馬コース適性（JRA 10場）          |
| `mv_broodmare_sire_statistics` | 母父（BMS）成績                       |

### SQL 関数

| 関数名                                               | 用途                     |
| ---------------------------------------------------- | ------------------------ |
| `fn_horse_recent_stats(horse_cd, base_date, days)`   | 馬の指定日基準直近統計   |
| `fn_jockey_recent_stats(jockey_cd, base_date, days)` | 騎手の指定日基準直近統計 |

---

## 5. 分析用 VIEW

### テーブル形式 VIEW

| VIEW 名                        | 目的                                                     |
| ------------------------------ | -------------------------------------------------------- |
| `v_race_entries_valid`         | JRA 正常出走のみフィルタ                                 |
| `v_horse_previous_races`       | 前走データフィルタ                                       |
| `v_race_entries_with_pedigree` | 出馬表＋3代血統データ                                    |
| `v_horse_race_sequence`        | 馬の全レース履歴を JSON 配列で集約（Transformer/RNN 用） |

### ML 用ビュー（3 層構造）

正本は `schemas/views.sql`。特徴量（レース前情報）とラベル（レース後情報）を分離する。

| VIEW 名              | 目的                       |
| -------------------- | -------------------------- |
| `v_ml_features`      | レース前情報のみ（特徴量） |
| `v_ml_train_dataset` | 特徴量＋ラベル             |

**予測・学習の対象外（レース前離脱）**: `exception_cd IN ('1','2','3')`（出走取消・発走除外・競走除外）および `is_cancelled = true` の行は `v_ml_features` / `v_ml_train_dataset` / `v_race_entries_valid` から除外する。DB 行は残す。管理 UI 出馬表の既定表示も同趣旨（[../admin-ui/README.md](../admin-ui/README.md)）。競走中止（`4`）・失格（`5`）等は前走・一部 VIEW では対象に含めうる（[../database/views.md](../database/views.md) §2）。

### グラフ構造 VIEW（GNN 準備）

| VIEW 名                     | エッジ種別                                            |
| --------------------------- | ----------------------------------------------------- |
| `v_graph_pedigree_edges`    | 血統エッジ（sire / dam）                              |
| `v_graph_human_edges`       | 人脈エッジ（騎手↔調教師の所属・共演）                 |
| `v_graph_hetero_edges`      | 異質グラフエッジ（ridden_by / trained_by / raced_at） |
| `v_graph_competition_edges` | 競走エッジ（「誰が誰に勝ったか」の対戦関係）          |

---

## 6. CLI コマンド

| コマンド                          | 説明                                                                                   | 実装                            |
| --------------------------------- | -------------------------------------------------------------------------------------- | ------------------------------- |
| `refresh-derived`                 | 派生カラムを一括更新                                                                   | `derived_columns.py`            |
| `refresh-derived --target <name>` | 個別指定（`interval_days`, `post_pace_position_4c_ratio`, `post_speed_figure`, `all`） | 同上                            |
| `refresh-derived --force`         | 既に値がある行も再計算                                                                 | 同上                            |
| `refresh-statistics`              | 統計 MV を一括更新                                                                     | `CALL refresh_all_statistics()` |

---

## 7. 設計改善ポイントまとめ

### race_entries の ML 向けカラム

| カラム                        | 型           | 説明                                 |
| ----------------------------- | ------------ | ------------------------------------ |
| `post_time_sec`               | DECIMAL(5,1) | 走破タイムを秒単位で保持             |
| `post_time_diff_sec`          | DECIMAL(4,1) | タイム差を秒単位で保持               |
| `post_margin_length`          | DECIMAL(5,2) | 着差を馬身単位で保持                 |
| `post_speed_figure`           | DECIMAL(6,2) | 簡易スピード指数                     |
| `post_speed_figure_nishida`   | DECIMAL(6,2) | 西田式スピード指数（スクレイピング） |
| `post_pace_position_4c_ratio` | DECIMAL(5,4) | 4コーナー順位率                      |
| `interval_days`               | INTEGER      | 前走からの日数                       |

---

## 8. コメント構造化特徴量

厩舎コメント・調教解説テキストを LLM で構造化し、LightGBM 用の特徴量として活用するパイプラインが別途定義されている。

- 対象: `kb_stable_comment`（11特徴量）、`nk_stable_comment`（11特徴量）、`kb_training_analysis`（9特徴量）
- 派生: 主観と客観の乖離スコア等（1〜3特徴量）
- 合計: **34〜39 特徴量**がテキストから得られる

詳細（プロンプト設計・バッチ処理・コスト見積もり・ベクトル化含む）は [comment-analysis.md](comment-analysis.md) を参照すること。

---

## 9. 関連ドキュメント

- DB ビュー・MV 定義: [../database/views.md](../database/views.md)
- グラフ構造 VIEW: [../database/views-graph.md](../database/views-graph.md)
- コメント構造化・ベクトル化: [comment-analysis.md](comment-analysis.md)
- スクレイピング: [../scraping/README.md](../scraping/README.md)
- CLI コマンド: [../operations/commands.md](../operations/commands.md)
