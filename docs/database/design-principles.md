# 設計原則

本ドキュメントでは、JVStable データベースの設計原則、キー設計方針、正規化方針、JSONB最適化、グラフ構造対応を定義する。

正本は `schemas/init.sql`（テーブル定義）、`schemas/indexes.sql`（インデックス）、`schemas/views.sql`（ビュー・MV）である。

---

## 目次

1. [設計概要](#設計概要)
2. [対象データベース](#対象データベース)
3. [キー設計方針](#キー設計方針)
4. [名称管理の方針](#名称管理の方針)
5. [出馬表中心の設計](#出馬表中心の設計)
6. [適度な正規化](#適度な正規化)
7. [JV-Data構造体の統合方針](#jv-data構造体の統合方針)
8. [パーティショニング戦略](#パーティショニング戦略)
9. [JSONBと検索パフォーマンスの最適化](#jsonbと検索パフォーマンスの最適化)
10. [グラフ構造への対応](#グラフ構造への対応)
11. [NULL許容性の方針](#null許容性の方針)
12. [コード値管理ポリシー](#コード値管理ポリシー)
13. [確定値と速報値の上書きルール](#確定値と速報値の上書きルール)
14. [監査証跡の方針](#監査証跡の方針)
15. [テーブル構成](#テーブル構成)

---

## 設計概要

本設計の基本方針は、**出馬表（race_entries）を中心**とし、そこから**騎手の前走データ**、**馬の前走データ**、**血統データ**を効率的に取得できる構造とすることである。

### 設計の特徴

| 特徴                             | 説明                                                                      |
| -------------------------------- | ------------------------------------------------------------------------- |
| JSONB型の採用                    | 配列データの効率的な保存と高速検索を実現する                              |
| 事前・事後情報の明確な分離       | `post_`プレフィックスによる命名規則で区別する                             |
| 国際的な命名規則                 | JV-Dataのローマ字読みを英語名に統一する                                   |
| 冗長化によるパフォーマンス最適化 | `race_date`の冗長化、騎手名・調教師名のスナップショット保持を行う         |
| 堅牢なデータ整合性               | 外部キー制約、チェック制約、ユニーク制約を適切に設定する                  |
| 最新マスタ正の方針               | 名称変更履歴を持たず、常に最新情報を正とする（YAGNI適用）                 |
| ゴーストレコードパターン         | データロード順序依存を解消しつつFK制約を維持する                          |
| データ品質モニタリング           | 残留ゴースト検知など、システムの健全性を維持する                          |
| パーティショニング               | 10テーブルを年単位でレンジパーティション（pg_partman + pg_cron 自動管理） |
| 速報データ統合                   | 6種の速報（WH/WE/AV/JC/TC/CC）を既存テーブルに統合する                    |
| グラフ分析対応                   | 血統・人脈・異質・競走関係のVIEWを提供する                                |
| 機械学習対応                     | MV によるフラットビュー、時系列JSON、統計の事前計算を行う                 |

---

## 対象データベース

**PostgreSQL 18**（最新安定版）を採用する。以下のPostgreSQL固有機能を使用する。

- `JSONB`型による柔軟なデータ構造
- 宣言的レンジパーティショニング（パーティションテーブルからのFK制約を含む）
- GINインデックスによるJSONB検索最適化
- `GENERATED ALWAYS AS ... STORED` による導出カラム
- マテリアライズドビューの `CONCURRENTLY` リフレッシュ
- PL/pgSQL によるストアドプロシージャ

`pg_partman`（自動パーティション管理）および `pg_cron`（タスクスケジューリング）を使用している。`init.sql` 内で `partman.create_parent()` を呼び出してパーティションセットを登録し、`pg_cron`（毎月1日 02:00）で `run_maintenance_proc()` を実行して新年度パーティションを自動作成する。メンテナンスの成否は PostgreSQL のサーバーログで確認する。

---

## キー設計方針

テーブルの性質に応じて**ナチュラルキー**と**サロゲートキー**を使い分ける。

### マスタテーブル（ナチュラルキー）

JV-Dataで定義された一意識別子をそのまま主キーとして使用する。

| テーブル          | 主キー            | 型          | 説明                                 |
| ----------------- | ----------------- | ----------- | ------------------------------------ |
| `races`           | `race_id`         | VARCHAR(12) | 複合キー（YYYYMMDDJJRR）を文字列結合 |
| `horses`          | `horse_cd`        | VARCHAR(10) | 血統登録番号                         |
| `jockeys`         | `jockey_cd`       | VARCHAR(5)  | 騎手コード                           |
| `trainers`        | `trainer_cd`      | VARCHAR(5)  | 調教師コード                         |
| `breeders`        | `breeder_cd`      | VARCHAR(8)  | 生産者コード                         |
| `owners`          | `owner_cd`        | VARCHAR(6)  | 馬主コード                           |
| `breeding_horses` | `breeding_reg_no` | VARCHAR(10) | 繁殖登録番号                         |
| `etl_watermarks`  | `phase`           | VARCHAR(20) | ETLフェーズ名                        |

### マスタテーブル（複合ナチュラルキー）

| テーブル                | 主キー                                             | 説明                     |
| ----------------------- | -------------------------------------------------- | ------------------------ |
| `code_masters`          | `(code_type, code_value)`                          | コード種別＋コード値     |
| `courses`               | `(course_cd, track_cd, distance)`                  | 競馬場＋トラック＋距離   |
| `course_records`        | `(course_cd, track_cd, distance, record_category)` | コース＋レコード種別     |
| `pedigree_closure`      | `(ancestor_cd, descendant_cd, generation)`         | 祖先＋子孫＋世代         |
| `dm_mining_predictions` | `(race_id, horse_number, prediction_phase)`        | レース＋馬番＋データ区分 |
| `tm_mining_predictions` | `(race_id, horse_number, prediction_phase)`        | レース＋馬番＋データ区分 |

### トランザクション・履歴テーブル（サロゲートキー）

SERIAL/BIGSERIAL を主キーとし、複合ユニーク制約で一意性を保証する。パーティションテーブルはパーティションキーを主キーに含める。

| テーブル               | 主キー                | パーティションキー | ユニーク制約                                                                |
| ---------------------- | --------------------- | ------------------ | --------------------------------------------------------------------------- |
| `race_entries`         | `(id, race_date)`     | `race_date`        | `(race_id, horse_number, race_date)`                                        |
| `odds`                 | `(id, race_date)`     | `race_date`        | `(race_id, odds_type, horse_numbers, race_date)`                            |
| `odds_win_history`     | `(id, race_date)`     | `race_date`        | `(race_id, horse_number, announcement_timestamp, race_date)`                |
| `payouts`              | `(id, race_date)`     | `race_date`        | `(race_id, payout_type, horse_numbers, race_date)`                          |
| `training_records`     | `(id, training_date)` | `training_date`    | `(horse_cd, training_date, training_time, course_type, training_course_cd)` |
| `race_entries_extra`   | `(id, race_date)`     | `race_date`        | `(race_id, horse_number, race_date)`                                        |
| `race_events`          | `(id, happened_at)`   | `happened_at`      | —                                                                           |
| `race_entry_snapshots` | `(id, snapshot_time)` | `snapshot_time`    | `(race_id, horse_number, snapshot_timing, snapshot_time)`                   |
| `error_logs`           | `id`                  | —                  | —                                                                           |
| `audit_logs`           | `id`                  | —                  | —                                                                           |

### 設計理由

- **マスターデータ**: JV-Dataで定義された一意識別子をそのまま使用する（ナチュラルキー）。マスターデータとの結合が自然であり、JV-Dataとの対応が明確である
- **トランザクションデータ**: サロゲートキー（SERIAL）を使用し、複合ユニーク制約で一意性を保証する
- **パーティションテーブル**: PostgreSQLの制約により、主キーにパーティションキーを含める必要がある

---

## 名称管理の方針

名称変更履歴テーブル（History Table）は作成しない。すべての名称は一意のコード（`jockey_cd`, `trainer_cd`, `horse_cd`）に基づいて管理し、マスタテーブル上の**「最新の名称」のみを正**とする（Current Master Policy）。ETL では UPSERT で最新化する。

---

## 出馬表中心の設計

`race_entries`テーブルを中心として、そこから関連データを効率的に取得できる設計とする。

### 採用理由

- 出馬表の取得が最も頻繁な操作である
- 前走データ、血統データの取得を高速化する
- JOINの回数を最小化する

### 実装方法

- `race_entries`から`horse_cd`で馬の前走データを取得可能（インデックス: `idx_race_entries_horse_date`）
- `race_entries`から`jockey_cd`で騎手の前走データを取得可能（インデックス: `idx_race_entries_jockey_date`）
- `race_entries`から`trainer_cd`で調教師の前走データを取得可能（インデックス: `idx_race_entries_trainer_date`）
- `race_entries`から`owner_cd`で馬主の前走データを取得可能（インデックス: `idx_race_entries_owner_date`）
- `race_entries`から`horse_cd`で血統データを取得可能（`horses`テーブルから3代血統まで直接取得、JOIN 1回のみ）
- 冗長化カラム（`race_date`, `course_cd`, `track_cd`, `distance`, `track_condition_cd`）によりJOIN不要で検索条件を指定可能
- 出走取消・発走除外・競走除外（`exception_cd` `1`〜`3`）の行は DB に残し、分析 VIEW・管理 UI 出馬表で必要に応じて除外する（[views.md](views.md) §1、[../admin-ui/README.md](../admin-ui/README.md)）

---

## 適度な正規化

過度な正規化を避け、実用的なバランスを取る。

### 正規化するもの

- マスターデータ（`horses`, `jockeys`, `trainers`, `breeders`, `owners`）
- 理由: データの整合性と更新の容易さを確保するため

### 非正規化するもの

**`race_entries`への冗長化**:

| カラム               | 同期元                     | 理由                                           |
| -------------------- | -------------------------- | ---------------------------------------------- |
| `race_date`          | `races.race_date`          | 前走データ取得時のJOIN回避、パーティションキー |
| `course_cd`          | `races.course_cd`          | 条件検索用                                     |
| `track_cd`           | `races.track_cd`           | 条件検索用                                     |
| `distance`           | `races.distance`           | 条件検索用                                     |
| `track_condition_cd` | `races.track_condition_cd` | 条件検索用                                     |
| `jockey_name`        | `jockeys.jockey_name`      | 表示用スナップショット                         |
| `trainer_name`       | `trainers.trainer_name`    | 表示用スナップショット                         |
| `owner_name`         | `owners.owner_name`        | 表示用スナップショット                         |
| `horse_name`         | `horses.horse_name`        | 表示用スナップショット                         |

**`horses`への血統データ非正規化**:

- 3代血統まで完全に非正規化して保持（`sire_cd`/`sire_name` ～ `dam_dam_dam_cd`/`dam_dam_dam_name`、計30カラム）
- 血統取得時のJOINが不要（`horses`テーブルから直接取得可能）
- 馬名更新時はトリガー（`trg_update_descendant_pedigree`）で子孫馬の血統名称を自動更新

**`horses`への統計データ非正規化**:

- 累計賞金・着回数統計はJV-Data由来カラム（`total_*_prize`, `finish_total` JSONB等）で`horses`テーブルに直接保持

---

## JV-Data構造体の統合方針

JV-Dataの30以上の構造体を25テーブル + 11MV + 12VIEW に統合している。各構造体がどのテーブルに対応するかのマッピングは、アプリケーション設計書を参照する。

→ 詳細: [03-data-sources.md](../overview/data-sources.md) セクション 5「JV-Data構造体のテーブルマッピング」

---

## パーティショニング戦略

データ量が大きいテーブルは年単位でレンジパーティショニングする。

### パーティション対象テーブル

| テーブル                 | パーティションキー | 型                       | 範囲                     |
| ------------------------ | ------------------ | ------------------------ | ------------------------ |
| `race_entries`           | `race_date`        | DATE                     | 1986～現在年+2 + DEFAULT |
| `race_entries_extra`     | `race_date`        | DATE                     | 1986～現在年+2 + DEFAULT |
| `odds`                   | `race_date`        | DATE                     | 1986～現在年+2 + DEFAULT |
| `odds_win_history`       | `race_date`        | DATE                     | 1986～現在年+2 + DEFAULT |
| `payouts`                | `race_date`        | DATE                     | 1986～現在年+2 + DEFAULT |
| `training_records`       | `training_date`    | DATE                     | 1986～現在年+2 + DEFAULT |
| `race_entry_stats`       | `race_date`        | DATE                     | 2004～現在年+2 + DEFAULT |
| `race_events`            | `happened_at`      | TIMESTAMP WITH TIME ZONE | 1986～現在年+2 + DEFAULT |
| `race_entry_snapshots`   | `snapshot_time`    | TIMESTAMP WITH TIME ZONE | 1986～現在年+2 + DEFAULT |
| `race_comments_features` | `race_date`        | DATE                     | 1986～現在年+2 + DEFAULT |

### パーティション管理方式

- **pg_partman 自動管理**: `init.sql` 内で `partman.create_parent()` を呼び出し、パーティションセットを pg_partman に登録する
- `p_start_partition => '1986-01-01'`、`p_premake => 2` で、JV-Dataセットアップデータの提供開始年（1986年）から現在年+2年先まで自動作成する
- 新年度パーティションは `pg_cron`（毎月1日 02:00）で `run_maintenance_proc()` を実行して自動追加される
- メンテナンスの成否は PostgreSQL のサーバーログで確認する
- パーティション命名規則は pg_partman の標準形式（`{table}_p{YYYYMMDD}`）に従う

### パーティションキーの制約

PostgreSQLの制約により、パーティションテーブルの主キーにはパーティションキーを含める必要がある。

- 例: `race_entries` の主キーは `(id, race_date)` であり、`id` だけでは不可
- ユニーク制約にもパーティションキーを含める: `UNIQUE(race_id, horse_number, race_date)`

### パーティション対象外

以下のテーブルはデータ量が比較的小さいか、パーティション化のメリットが薄いため、通常テーブルとする。

- `races`（レース数は年間数千件程度）
- `race_comments_embeddings`（HNSW ベクトルインデックスはパーティション分割と相性が悪いため、非パーティション）

---

## JSONBと検索パフォーマンスの最適化

JSONB型は柔軟性が高いが、数千万件規模のデータに対してJSON内部の属性をフィルタリング条件にすると、GINインデックスを使用しても通常のカラム検索より遅くなる場合がある。

### 最適化戦略

1. **頻出フィルタ項目のカラム化**:
   - 検索条件として頻繁に使用される重要な属性（例: G1レースフラグ、開催区分など）は、JSONBの外に出して独立したカラムとして保持する
   - これにより、メインのフィルタリングは高速なB-Treeインデックスで行い、JSONBは詳細情報の取得や稀な条件検索に使用する

2. **ハイブリッド構成の採用**:
   - 構造化データ（カラム）と非構造化データ（JSONB）を適切に使い分ける
   - **カラム**: 検索条件、集計キー、ソートキー
   - **JSONB**: 可変長データ、疎なデータ、表示用詳細情報

### 検索パフォーマンスの最適化

頻繁に検索条件として使用されるフィールドは、JSONBや配列から抽出して**トップレベルのカラム**として定義し、適切なデータ型（数値型）を設定する。

**具体例**:

- **上がり3ハロン（post_last_3f_time）**: JV-Dataの文字列（例: '345'）ではなく、`DECIMAL(4,1)`（34.5）として保持し、数値範囲検索（例: `<= 34.0`）を高速化する
- **4コーナー通過順位（post_position_4c）**: `INTEGER`として保持し、位置取りによるフィルタリングを容易にする
- **走破タイム（post_time_sec）**: 文字列 `post_time` とは別に `DECIMAL(5,1)` として秒数を保持し、タイム比較を高速化する
- **着差（post_margin_length）**: コード値 `post_margin_cd` とは別に `DECIMAL(4,2)` として馬身数を保持し、数値フィルタリングを可能にする

### JSONB使用箇所の一覧

| テーブル                 | カラム                                             | 内容                                     |
| ------------------------ | -------------------------------------------------- | ---------------------------------------- |
| `races`                  | `graded_race_info`                                 | 重賞情報（グレード・距離等）             |
| `races`                  | `eligibility_codes`                                | 出走条件コード配列                       |
| `races`                  | `post_corner_info`                                 | コーナー通過順位                         |
| `races`                  | `post_prize_money` / `post_prize_money_additional` | 着順別賞金                               |
| `race_entries`           | `post_winner_info`                                 | 勝ち馬情報                               |
| `horses`                 | `finish_total`, `finish_jra` 等                    | 着回数統計                               |
| `jockeys`, `trainers`    | `career_record`, `current_season_record` 等        | 成績統計                                 |
| `odds`                   | `horse_numbers`                                    | 馬番組合せ                               |
| `payouts`                | `horse_numbers`                                    | 馬番組合せ                               |
| `training_records`       | `lap_times`                                        | ラップタイム配列                         |
| `race_events`            | `payload`                                          | イベント詳細                             |
| `race_entry_snapshots`   | `payload`                                          | スナップショットデータ                   |
| `race_comments_features` | `analysis_result`                                  | LLM構造化結果（target_column別スキーマ） |

---

## グラフ構造への対応

GNN・Embedding 向けにリレーショナルデータからエッジリストを抽出する VIEW を提供する。専用テーブルは作成しない。

| VIEW                        | 内容                                |
| --------------------------- | ----------------------------------- |
| `v_graph_pedigree_edges`    | 血統グラフ（子→父/母）              |
| `v_graph_human_edges`       | 人脈グラフ（騎手×調教師×馬主）      |
| `v_graph_hetero_edges`      | 異質グラフ（馬×騎手×調教師×コース） |
| `v_graph_competition_edges` | 競走関係グラフ（対戦勝利）          |

→ VIEW 定義の詳細: [views-graph.md](views-graph.md)

---

## NULL許容性の方針

可能な限り `NOT NULL` 制約を設定し、データの完全性を担保する。ただし、以下のケースでは `NULL` を許容し、アプリケーションまたはETLプロセスで適切にハンドリングする。

### NULLを許容するケース

1. **事前情報と事後情報の共存**:
   - `races` や `race_entries` テーブルでは、レース確定後にのみ判明する情報（着順、タイム、配当など）は、レース前段階では `NULL` となる
   - これらは「未確定」を意味する正当な `NULL` である

2. **データ欠損（地方・海外）**:
   - 地方競馬や海外競馬のデータを取り込む際、JRA固有のコード体系にマッピングできない項目（調教タイム、詳細な馬主情報など）は `NULL` を許容する
   - これは「情報不在」を意味する

3. **該当なし（取消・除外）**:
   - 出走取消や競走除外となった馬の着順やタイムは `NULL` となる
   - これは「適用外」を意味する

4. **仮登録（馬番未定）**:
   - `race_entries.horse_number` は仮登録段階では `NULL` を許容する
   - 枠順確定後に上書きされる

### 具体的な適用ルール

- **主キー・外部キー相当のカラム**: 原則 `NOT NULL`。ただし、外部キー制約を緩和しているカラム（`trainer_cd`など）については、地方・海外データの場合に限り `NULL` を許容する場合がある
- **区分コード（Code）**: 原則 `NOT NULL`。不明な場合は、コードマスターに「0: 不明」「9: その他」などの定義がある場合はそれを使用し、`NULL` は避ける。定義がない場合は `NULL` を許容する
- **数値データ（タイム・賞金）**: `0` と `NULL` を明確に区別する。`0` は「値がゼロ」、`NULL` は「値が存在しない（未確定・欠損）」とする

---

## コード値管理ポリシー

区分コードは汎用コードマスタ（`code_masters`）テーブルで一元管理する。トランザクションテーブルから `code_masters` への FK 制約は設定しない（Fail-Soft 設計）。

### 地方・海外対応

- `region_cd` は全マスタで **NULL許容**である。NAR/海外・未確定時は未設定でよい
- `training_records.race_id` は任意（**NULL許容**）である。プロシージャ `refresh_training_record_race_ids()` で後方から推定更新する
- FK は厳密整合性よりロード継続性を優先し、欠損時は **Ghost Record**（`is_stub=TRUE`）で暫定登録する

**外国馬・地方馬の扱い**:

- **中央競馬所属外の馬**: `region_cd = '3'`（地方）または`'4'`（外国）として管理
- **horse_cd体系**: JV-Dataの血統登録番号体系に準拠（中央・地方・外国で統一）
- **データ取得方針**: 中央競馬のレースに出走した地方・外国馬のみを対象とする

→ 参照: [relationships.md#ゴーストレコードパターン](relationships.md#ゴーストレコードパターン)

---

## 確定値と速報値の上書きルール

確定値を速報値で上書きしてはならない。

**races / race_entries** では ETL ローダーが `data_division` の monotonic merge（`max(既存, 新規)`）と `post_*` 列の条件付き更新を行う。実装は `loaders/data_division.py` を参照する。

**オッズ・マイニング** では行単位の `data_kbn` による上書き禁止を適用する（将来拡張含む）。

→ 詳細: [../etl/README.md](../etl/README.md) セクション 3「データ更新ルール」
→ オッズテーブル: [tables-odds.md](tables-odds.md)

---

## 監査証跡の方針

現時点では監査証跡は対象外である。将来必要になった場合は `audit_logs` テーブル（[tables-auxiliary.md](tables-auxiliary.md) に定義済み）を活用する。

---

## テーブル構成

### マスタテーブル（8テーブル）

| #   | テーブル         | 説明                              | 主キー                                             |
| --- | ---------------- | --------------------------------- | -------------------------------------------------- |
| 1   | `horses`         | 馬情報（3代血統・統計データ含む） | `horse_cd`                                         |
| 2   | `jockeys`        | 騎手情報（成績統計JSONB含む）     | `jockey_cd`                                        |
| 3   | `trainers`       | 調教師情報（成績統計JSONB含む）   | `trainer_cd`                                       |
| 4   | `breeders`       | 生産者情報                        | `breeder_cd`                                       |
| 5   | `owners`         | 馬主情報                          | `owner_cd`                                         |
| 6   | `courses`        | コース物理特性                    | `(course_cd, track_cd, distance)`                  |
| 7   | `course_records` | コースレコードタイム              | `(course_cd, track_cd, distance, record_category)` |
| 8   | `code_masters`   | 各種コード値の意味を管理          | `(code_type, code_value)`                          |

→ 参照: [tables-master.md](tables-master.md)

### レース系テーブル（5テーブル）

| #   | テーブル               | 説明                               | パーティション  |
| --- | ---------------------- | ---------------------------------- | --------------- |
| 1   | `races`                | レース情報（天候・コース変更統合） | —               |
| 2   | `race_entries`         | 出馬表の中心テーブル               | `race_date`     |
| 3   | `race_entries_extra`   | 厩舎コメント等                     | `race_date`     |
| 4   | `race_events`          | レース変更イベントログ             | `happened_at`   |
| 5   | `race_entry_snapshots` | 出走馬スナップショット履歴         | `snapshot_time` |

→ 参照: [tables-races.md](tables-races.md)

### オッズ・払戻金テーブル（3テーブル）

| #   | テーブル           | 説明                                 | パーティション |
| --- | ------------------ | ------------------------------------ | -------------- |
| 1   | `odds`             | オッズ確定値（単複枠馬連ワイド馬単） | `race_date`    |
| 2   | `odds_win_history` | 単勝オッズ履歴                       | `race_date`    |
| 3   | `payouts`          | 払戻金情報                           | `race_date`    |

→ 参照: [tables-odds.md](tables-odds.md)

### 補助テーブル（11テーブル）

| #   | テーブル                   | 説明                                                       |
| --- | -------------------------- | ---------------------------------------------------------- |
| 1   | `race_entry_stats`         | 出走別着度数スナップショット、`race_date` でパーティション |
| 2   | `training_records`         | 調教記録（坂路・ウッド）、`training_date` でパーティション |
| 3   | `breeding_horses`          | 繁殖馬マスタ（血統閉包4・5代用）                           |
| 4   | `pedigree_closure`         | 血統閉包テーブル（5代対応）                                |
| 5   | `dm_mining_predictions`    | タイム型データマイニング予想                               |
| 6   | `tm_mining_predictions`    | 対戦型データマイニング予想                                 |
| 7   | `error_logs`               | エラーログ                                                 |
| 8   | `audit_logs`               | データ監査ログ                                             |
| 9   | `etl_watermarks`           | 増分取得用水準                                             |
| 10  | `race_comments_features`   | LLM 構造化特徴量、`race_date` でパーティション             |
| 11  | `race_comments_embeddings` | ベクトル埋め込み（pgvector）、パーティションなし           |

→ 参照: [tables-auxiliary.md](tables-auxiliary.md)

### 分析用ビュー（12ビュー）

| #     | ビュー                               | 説明                                                             |
| ----- | ------------------------------------ | ---------------------------------------------------------------- |
| 1     | `v_race_entries_valid`               | JRA 正常出走のみフィルタ（`data_division` + `exception_cd='0'`） |
| 2     | `v_horse_previous_races`             | 前走データフィルタ（JRA + 取消除外を除外）                       |
| 3     | `v_race_entries_with_pedigree`       | 出馬表+3代血統（JRA + プレースホルダ除外、JOIN 1回）             |
| 4     | `v_horse_race_sequence`              | 馬の全レース履歴を時系列JSON配列に集約（Transformer/RNN用）      |
| 5     | `v_ml_features`                      | ML 特徴量（レース前情報のみ、推論用）                            |
| 6     | `v_ml_train_dataset`                 | ML 学習データセット（特徴量 + ラベル）                           |
| ~~7~~ | ~~`v_ml_entry_all_features_legacy`~~ | 廃止済み（2026-02-17）                                           |
| 8     | `v_graph_pedigree_edges`             | 血統グラフエッジリスト                                           |
| 9     | `v_graph_human_edges`                | 人脈グラフエッジリスト（JRA フィルタ）                           |
| 10    | `v_graph_hetero_edges`               | 異質グラフエッジリスト（JRA フィルタ）                           |
| 11    | `v_graph_competition_edges`          | 競走関係グラフエッジリスト（JRA フィルタ）                       |
| 12    | `v_race_external_ids`                | 外部サイト用レースID変換                                         |

→ 参照: [views.md](views.md)、[views-graph.md](views-graph.md)

### 統計マテリアライズドビュー（11 MV + 2 関数）

| #   | MV / 関数名                    | 説明                                           |
| --- | ------------------------------ | ---------------------------------------------- |
| 1   | `mv_ml_features`               | ML用フラットビュー（JSONB→数値展開、JRA 10場） |
| 2   | `mv_horse_statistics`          | 馬の着度数統計                                 |
| 3   | `mv_jockey_statistics`         | 騎手の着度数統計                               |
| 4   | `mv_trainer_statistics`        | 調教師の着度数統計                             |
| 5   | `mv_jockey_trainer_statistics` | 騎手×調教師コンビ統計                          |
| 6   | `mv_jockey_course_statistics`  | 騎手別コース成績統計（JRA 10場）               |
| 7   | `mv_horse_course_statistics`   | 馬別コース成績統計（JRA 10場）                 |
| 8   | `mv_trainer_course_statistics` | 調教師別コース成績統計（JRA 10場）             |
| 9   | `mv_sire_statistics`           | 種牡馬の産駒成績統計                           |
| 10  | `mv_sire_course_statistics`    | 種牡馬コース適性統計（JRA 10場）               |
| 11  | `mv_broodmare_sire_statistics` | 母父（BMS）統計                                |
| 12  | `fn_horse_recent_stats()`      | 馬の指定日基準直近統計（旧 MV 代替）           |
| 13  | `fn_jockey_recent_stats()`     | 騎手の指定日基準直近統計（旧 MV 代替）         |

一括更新: `CALL refresh_all_statistics()`（11 MV を CONCURRENTLY で更新）

→ 参照: [views.md](views.md)、`schemas/views.sql`
