# データベース設計テスト戦略

## 概要

本ドキュメントは、JVStable データベース設計の品質を保証するためのテスト戦略を定義する。設計書（`docs/database/`）と実装（`schemas/`, `src/`）の整合性を自動テストで検証する方針である。

---

## 1. テストの分類

### 1.1 ユニットテスト（`tests/unit/`）

実際の DB 接続を必要とせず、設計書と実装コードの整合性を検証する。

| テストファイル | 検証対象 | 参照設計書 |
|---|---|---|
| `test_database_design.py` | レコード種別マッピング、命名規則、race_id 形式、事後情報プレフィックス、マスタテーブル命名 | `41-etl-records.md`, `02-naming-conventions.md`, `90-code-reference.md` |
| `test_parsers.py` | JV-Data パーサのフィールド抽出正確性 | `JVData_Struct.cs` |
| `test_loaders_*.py` | 各ローダーの SQL 生成・パラメータ構築 | `11-tables-races.md`, `10-tables-master.md` 等 |
| `test_loaders_common.py` | 共通ユーティリティ（race_id 生成、grade_cd 正規化等） | `02-naming-conventions.md` |
| `test_derived_columns.py` | 派生カラムの計算ロジック（`post_time_sec`, `post_speed_figure` 等） | `43-etl-column-gap.md` |
| `test_orchestration_*.py` | ETL オーケストレーション（バッファ、フェーズ、メトリクス） | `40-etl-overview.md` |

### 1.2 統合テスト（`tests/integration/`）

PostgreSQL に接続し、スキーマ・制約・トリガーの動作を検証する。`@pytest.mark.integration` マーカーで分類する。

| テストファイル | 検証対象 | 参照設計書 |
|---|---|---|
| `test_schema_integration.py` | `init.sql` の適用、テーブル・カラムの存在確認 | `10-tables-master.md` ～ `14-partitions.md` |
| `test_ghost_record_integration.py` | ゴーストレコードトリガーの動作、`is_stub` フラグ | `20-relationships.md` §3 |
| `test_loaders_integration.py` | Upsert の動作、冗長カラム同期 | `40-etl-overview.md` |
| `test_redundant_fields_integration.py` | `race_entries` の冗長カラムが `races` と同期されること | `01-design-principles.md` §6 |
| `test_refresh_training_race_ids_integration.py` | `refresh_training_record_race_ids()` プロシージャ | `43-etl-column-gap.md` §13 |
| `test_refresh_pedigree_integration.py` | 血統閉包プロシージャ | `13-tables-auxiliary.md` |
| `test_upsert_integration.py` | ON CONFLICT の動作検証 | `40-etl-overview.md` §3 |
| `test_seed_code_masters_integration.py` | `code_masters` シードデータの投入 | `90-code-reference.md` |
| `test_data_quality_integration.py` | データ品質監査クエリ | `60-capacity-operations.md` §6 |
| `test_check_stubs_integration.py` | 残留ゴースト検知 | `20-relationships.md` §3 |

---

## 2. テスト方針

### 2.1 設計書駆動テスト（Design-Driven Testing）

テストコードに設計書の期待値をハードコードし、実装との乖離を自動検出する。

```python
# 例: test_database_design.py
# 設計書 41-etl-records.md に基づく期待値
_DESIGN_RECORD_SPEC_TO_SAVE_TARGET = {
    "RA": "races",
    "SE": "race_entries",
    ...
}
```

**原則**:

- テストの期待値には設計書のセクション番号をコメントで記載する
- 設計変更時はテストを先に更新し（テスト先行）、その後実装を修正する
- テストを黙らせる対症療法（過剰な skip/xfail）は禁止する

### 2.2 テスト実行方法

```bash
# ユニットテスト（DB接続不要、高速）
uv run pytest tests/unit/ -q

# 統合テスト（DB接続必要）
uv run pytest tests/integration/ -m integration

# 設計整合性テストのみ
uv run pytest tests/unit/test_database_design.py -v

# 全テスト
uv run pytest
```

### 2.3 カバレッジ対象

| 対象 | カバレッジ方針 |
|------|-------------|
| パーサ（`parsers/`） | 全レコード種別のパース結果を検証 |
| ローダー（`loaders/`） | SQL 生成・パラメータ構築を検証 |
| ETL オーケストレーション | フェーズ遷移・バッファ管理を検証 |
| DB トリガー・プロシージャ | 統合テストで動作検証 |
| スキーマ制約（CHECK, UNIQUE, FK） | 統合テストで違反時のエラーを検証 |

---

## 3. 今後のテスト拡充方針

| 優先度 | テスト追加案 | 効果 |
|--------|-----------|------|
| 高 | パーティションプルーニングの検証（`EXPLAIN` で partition pruning が効くことを確認） | クエリ性能の保証 |
| 中 | MV リフレッシュの検証（`refresh_all_statistics()` の動作確認） | 統計データの正確性保証 |
| 中 | `v_ml_entry_all_features` ビューの出力カラム検証 | ML パイプラインの安定性 |
| 低 | インデックス存在の自動検証（`indexes.sql` と `pg_indexes` の突合） | インデックス漏れの防止 |

---

## 関連ドキュメント

- [01-design-principles.md](01-design-principles.md): 設計原則
- [43-etl-column-gap.md](43-etl-column-gap.md): カラムギャップ分析
- `pyproject.toml` `[tool.pytest.ini_options]`: pytest 設定
