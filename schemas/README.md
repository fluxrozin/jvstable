# schemas ディレクトリ

jvstable のデータベーススキーマ定義・インデックス・ビュー・シードデータ・JSONB スキーマを管理する。

## ファイル構成

| ファイル | 内容 | 正本 |
|----------|------|------|
| `init.sql` | テーブル・制約・トリガー・ストアドプロシージャの DDL | [docs/database](../docs/database/) 設計書 |
| `indexes.sql` | 検索用インデックス定義（`init.sql` には含めない） | [21-indexes.md](../docs/database/21-indexes.md) |
| `views.sql` | 分析用 VIEW・マテリアライズドビュー・統計プロシージャ | [30-views-analysis.md](../docs/database/30-views-analysis.md), [31-views-graph.md](../docs/database/31-views-graph.md) |
| `seeds/code_masters.sql` | コードマスター初期データ（ON CONFLICT で冪等） | [90-code-reference.md](../docs/database/90-code-reference.md) |
| `jsonb/*.schema.json` | JSONB フィールドの構造定義（JSON Schema） | JV-Data 仕様 |

---

## init.sql

**設計書（正本）の DDL を単一ファイルにまとめた実行用 SQL** である。

### 正本となる設計書

| 設計書 | 対象テーブル |
|--------|------------|
| [10-tables-master.md](../docs/database/10-tables-master.md) | horses, jockeys, trainers, breeders, owners, courses, course_records, code_masters |
| [11-tables-races.md](../docs/database/11-tables-races.md) | races, race_entries, race_entries_extra, race_events, race_entry_snapshots |
| [12-tables-odds.md](../docs/database/12-tables-odds.md) | odds, odds_win_history, payouts |
| [13-tables-auxiliary.md](../docs/database/13-tables-auxiliary.md) | training_records, pedigree_closure, breeding_horses, error_logs, audit_logs, dm_mining_predictions, tm_mining_predictions, etl_watermarks |
| [14-partitions.md](../docs/database/14-partitions.md) | パーティション設計（race_entries, odds, odds_win_history, training_records, race_events, race_entry_snapshots） |

### 含まれるもの

- テーブル定義（CREATE TABLE）と制約（CHECK, UNIQUE, FK）
- パーティション設定（`partman.create_parent()`）
- PostgreSQL 拡張（pg_partman, pg_cron, pg_trgm, pgvector 等）
- トリガー（updated_at 自動更新, race_date 同期, 血統名称伝播, ゴーストレコード自動作成）
- ストアドプロシージャ（`refresh_pedigree_closure()`, `refresh_training_record_race_ids()`）
- pg_cron ジョブ（パーティション自動メンテナンス）

### 含まれないもの

- **インデックス定義** → `indexes.sql` が正本
- **ビュー・マテリアライズドビュー** → `views.sql` が正本
- **シードデータ** → `seeds/` が正本

**制約・テーブル定義の変更**: 設計書（上記 tables-*.md）を先に更新し、その内容を `init.sql` に反映すること。`init.sql` 単体で仕様を決めない。

---

## インデックス（indexes.sql）

検索用インデックスは `indexes.sql` に分離している。**大量ロード時**は次の順で実行すると高速である。

1. `init-db` … テーブルのみ作成（インデックスは作成しない）
2. `load-data` … 指定期間のデータ投入
3. `apply-indexes` … ロード完了後にインデックスを一括作成

```bash
# CLI 経由
uv run python -m jvstable.cli apply-indexes

# psql 経由
psql -f schemas/indexes.sql
```

ロード中にインデックスがあると INSERT のたびに更新が走るため遅くなる。ロード後にまとめて CREATE INDEX するだけで数倍速くなる。

- 通常の増分ロードや既存 DB 利用時は、初回または必要時に `apply-indexes` を実行しておけばよい。
- `init.sql` にはインデックス定義を含めない。`indexes.sql` が正本である。

---

## ビュー（views.sql）

分析用ビュー・マテリアライズドビューは `views.sql` に分離している。**テーブル作成後**に実行する。

```bash
# CLI 経由
uv run python -m jvstable.cli apply-views

# psql 経由
psql -f schemas/views.sql
```

### 含まれるビュー・MV

| 種別 | 名前 | 用途 |
|------|------|------|
| VIEW | `v_race_entries_valid` | 正常出走のみ（exception_cd='0'）をフィルタ |
| VIEW | `v_horse_previous_races` | 前走データ取得用（ML 学習データ作成向け） |
| VIEW | `v_race_entries_with_pedigree` | 出馬表＋3 代血統データ統合 |
| VIEW | `v_horse_race_sequence` | Deep Learning 用時系列 JSON 配列 |
| VIEW | `v_graph_pedigree_edges` | GNN 用血統グラフエッジリスト |
| VIEW | `v_graph_human_edges` | GNN 用人脈グラフエッジリスト |
| VIEW | `v_graph_hetero_edges` | GNN 用異質グラフエッジリスト |
| VIEW | `v_graph_competition_edges` | GNN 用対戦関係グラフエッジリスト |
| MV | `mv_ml_features` | ML 用フラットビュー（JSONB・配列を数値展開） |
| MV | `mv_horse_statistics` | 馬別統計（勝率・連対率・複勝率） |
| MV | `mv_jockey_statistics` | 騎手別統計 |
| MV | `mv_trainer_statistics` | 調教師別統計 |
| MV | `mv_jockey_trainer_statistics` | 騎手×調教師コンビ統計 |
| MV | `mv_jockey_course_statistics` | 騎手別コース成績 |
| MV | `mv_jockey_statistics_period` | 騎手期間別統計（30/90/365日） |
| MV | `mv_broodmare_sire_statistics` | 母父（BMS）成績統計 |
| PROC | `refresh_all_statistics()` | 上記 MV を一括 CONCURRENTLY 更新 |

- ビューはテーブル構造に依存するため、`init-db` 実行後に作成する。
- データロードのパフォーマンスには影響しないため、データ投入前後どちらでも実行可能。
- MV の更新: `uv run python -m jvstable.cli refresh-statistics` または `CALL refresh_all_statistics()`。

---

## シードデータ（seeds/）

| ファイル | 内容 | 正本 |
|----------|------|------|
| `seeds/code_masters.sql` | コードマスター初期データ（code_type / code_value / code_name 等） | [90-code-reference.md](../docs/database/90-code-reference.md), [JVData_Specifications_code.csv](../docs/references/JVData_Specifications_code.csv) |

- `init-db` はデフォルトで code_masters シードを投入する（`--no-seed-code-masters` で抑止可能）。
- 単体で投入・更新する場合: `uv run python -m jvstable.cli seed-code-masters` または `psql -f schemas/seeds/code_masters.sql`（ON CONFLICT で冪等）。

---

## Alembic マイグレーション

既存 DB のスキーマ拡張は [Alembic](../alembic/) で管理する。

- 新規環境: `init-db`（`init.sql`）でスキーマを作成し、`alembic stamp head` で Alembic と同期する。
- 既存 DB: `alembic upgrade head` で ALTER TABLE 等を適用する。
- 手順の詳細: [04-migration.md](../docs/app/operations/04-migration.md)

---

## JSON Schema 定義（jsonb/）

`jsonb/` サブディレクトリに、データベース内の JSONB フィールドの構造を定義する JSON Schema ファイルを格納する。

### 目的

- **データバリデーション**: ETL 処理での JSONB データの妥当性検証
- **ドキュメント化**: JSONB フィールドの構造を明確に定義
- **型安全性**: アプリケーション側での型チェック支援

### JSON Schema ファイル一覧

**races テーブル**

| ファイル名 | 対象フィールド | 説明 |
|-----------|--------------|------|
| `jsonb/graded_race_info.schema.json` | `graded_race_info` | 重賞情報配列（最大3件） |
| `jsonb/post_prize_money.schema.json` | `post_prize_money`, `post_prize_money_before` | 本賞金配列（着順別） |
| `jsonb/post_added_money.schema.json` | `post_prize_money_additional`, `post_prize_money_additional_before` | 付加賞金配列（着順別） |
| `jsonb/post_corner_info.schema.json` | `post_corner_info` | コーナー通過順位配列 |
| `jsonb/post_ticket_pools.schema.json` | `post_ticket_pools` | 券種別プール・返還票数合計（H1/H6） |
| `jsonb/eligibility_codes.schema.json` | `eligibility_codes` | 競走条件コード配列（5要素） |
| `jsonb/post_record_horse_info.schema.json` | — | レコード保持馬情報（参考定義） |

**race_entries テーブル**

| ファイル名 | 対象フィールド | 説明 |
|-----------|--------------|------|
| `jsonb/post_winner_info.schema.json` | `post_winner_info` | 1着馬（相手馬）情報 |

**horses テーブル**

| ファイル名 | 対象フィールド | 説明 |
|-----------|--------------|------|
| `jsonb/finish_count.schema.json` | `finish_total`, `finish_jra` | 着回数配列（6要素: 1着〜着外） |
| `jsonb/finish_count_by_track.schema.json` | `finish_count_by_track` | 馬場別着回数（7馬場×6着順） |
| `jsonb/finish_count_by_condition.schema.json` | `finish_count_by_condition` | 馬場状態別着回数（12条件×6着順） |
| `jsonb/finish_count_by_distance.schema.json` | `finish_count_by_distance` | 距離別着回数（6区間×6着順） |

**jockeys テーブル**

| ファイル名 | 対象フィールド | 説明 |
|-----------|--------------|------|
| `jsonb/season_record_detail.schema.json` | `current_season_record`, `prior_season_record`, `career_record` | 本年/前年/累計成績（HON_ZEN_RUIKEI） |
| `jsonb/license_history.schema.json` | `license_history` | 初騎乗情報配列（最大2件） |
| `jsonb/race_debut_history.schema.json` | `race_debut_history` | 初勝利情報配列（最大2件） |
| `jsonb/recent_results.schema.json` | `recent_results` | 最近重賞勝利情報配列（最大3件） |

**trainers テーブル**

| ファイル名 | 対象フィールド | 説明 |
|-----------|--------------|------|
| `jsonb/season_record_detail.schema.json` | `current_season_record`, `prior_season_record`, `career_record` | 本年/前年/累計成績（HON_ZEN_RUIKEI） |
| `jsonb/recent_results.schema.json` | `recent_results` | 最近重賞勝利情報配列（最大3件） |

**owners・breeders テーブル**

| ファイル名 | 対象フィールド | 説明 |
|-----------|--------------|------|
| `jsonb/season_record_summary.schema.json` | `current_season_record`, `career_record` | 本年/累計成績（SEI_RUIKEI_INFO） |

**odds・payouts テーブル**

| ファイル名 | 対象フィールド | 説明 |
|-----------|--------------|------|
| `jsonb/horse_numbers.schema.json` | `horse_numbers` | 馬番配列（1-3要素） |

**training_records テーブル**

| ファイル名 | 対象フィールド | 説明 |
|-----------|--------------|------|
| `jsonb/lap_times.schema.json` | `lap_times` | ラップタイム配列（HC: 最大4, WC: 最大10） |

**race_events テーブル**

| ファイル名 | 対象フィールド | 説明 |
|-----------|--------------|------|
| `jsonb/race_event_payload.schema.json` | `payload` | イベント内容（event_type により構造が異なる） |

**race_entry_snapshots テーブル**

| ファイル名 | 対象フィールド | 説明 |
|-----------|--------------|------|
| `jsonb/race_entry_snapshot_payload.schema.json` | `payload` | race_entries 行の JSONB スナップショット |

**error_logs テーブル**

| ファイル名 | 対象フィールド | 説明 |
|-----------|--------------|------|
| `jsonb/error_data.schema.json` | `error_data` | ETL エラーの追加コンテキスト |

**audit_log テーブル**

| ファイル名 | 対象フィールド | 説明 |
|-----------|--------------|------|
| `jsonb/audit_values.schema.json` | `old_values`, `new_values` | 変更前後のカラム値（未実装） |

### 注意事項

- JSON Schema は JV-Data 仕様に基づいて定義されている
- 実際のデータが JSON Schema に完全に準拠していない場合がある（未知コード、データ欠損等）
- ETL 処理では Fail-Soft 設計により、バリデーションエラーがあってもロードを継続する
- バリデーションエラーは `error_logs` テーブルに記録する

---

## CLI コマンド一覧

スキーマ関連の CLI コマンド（`uv run python -m jvstable.cli <command>`）:

| コマンド | 説明 |
|----------|------|
| `init-db` | DB を（再）作成し `init.sql` を実行する |
| `apply-indexes` | `indexes.sql` を実行しインデックスを作成する |
| `apply-views` | `views.sql` を実行しビュー・MV を作成する |
| `seed-code-masters` | code_masters にシードデータを投入する |
| `refresh-statistics` | 統計 MV を一括更新する |
| `refresh-pedigree [N]` | pedigree_closure を再構築する（N=3,4,5 世代） |
| `refresh-training-race-ids` | training_records.race_id を推定更新する |
| `refresh-derived` | 派生カラム（interval_days, post_speed_figure 等）を更新する |
| `check-stubs` | 残留ゴースト（7 日以上 is_stub=TRUE）を検知する |
| `check-integrity` | DB 内部の整合性チェックを実行する |

---

## 参考

- [docs/database/](../docs/database/): データベース設計書（正本）
- [docs/app/operations/04-migration.md](../docs/app/operations/04-migration.md): Alembic マイグレーション手順
- [JSON Schema Specification](https://json-schema.org/)
- [JV-Data 構造体仕様書](../docs/references/JVData_IF_Specifications.pdf)
