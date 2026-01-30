# schemas ディレクトリ

## init.sql の根拠

`init.sql` は **設計書（正本）の DDL を単一ファイルにまとめた実行用 SQL** である。

| 根拠 | 内容 |
|------|------|
| **正本** | [docs/database](../docs/database/) の設計書（[tables-races.md](../docs/database/tables-races.md), [tables-master.md](../docs/database/tables-master.md), [tables-odds.md](../docs/database/tables-odds.md), [tables-auxiliary.md](../docs/database/tables-auxiliary.md)）がスキーマ定義の正本。DDL はここから取得する。 |
| **決定事項** | [05-considerations.md](../docs/app/05-considerations.md) C05: 設計書の DDL を 1 つの SQL ファイル（`schemas/init.sql`）でリポジトリ管理し、init-db で読み込んで実行する。 |
| **作成手順** | [06-roadmap.md](../docs/app/06-roadmap.md) T1-1: tables-races.md から races / race_entries、tables-master.md から horses / jockeys 等の DDL を抽出し、インデックス・制約を含めて 1 ファイルにまとめる。Phase 2 で courses, odds, payouts, ticket_counts, training_records 等を追加。 |

**制約・インデックスの変更**: 設計書（上記 tables-*.md）を先に更新し、その内容を `init.sql` に反映すること。`init.sql` 単体で仕様を決めない。

---

## インデックス（indexes.sql）と大量ロード

検索用インデックスは `indexes.sql` に分離している。**大量ロード時**は次の順で実行すると高速である。

1. `init-db` … テーブルのみ作成（インデックスは作成しない）
2. `load-data` … 指定期間のデータ投入
3. `psql -f schemas/indexes.sql` … ロード完了後にインデックスを一括作成

ロード中にインデックスがあると INSERT のたびに更新が走るため遅くなる。ロード後にまとめて CREATE INDEX するだけで数倍速くなる（05-considerations.md C04a）。

- 通常の増分ロードや既存DB利用時は、初回または必要時に `indexes.sql` を実行しておけばよい。
- `init.sql` にはインデックス定義を含めない。`indexes.sql` が正本である。

---

## シードデータ（seeds/）

| ファイル | 内容 | 正本 |
|----------|------|------|
| `seeds/code_masters.sql` | コードマスター初期データ（code_type / code_value / code_name 等） | [code-reference.md](../docs/database/code-reference.md), [JVData_Specifications_code.csv](../docs/database/materials/JVData_Specifications_code.csv) |

- `init.sql` ではシードは実行しない（`\ir` は psql 専用のため）。アプリから投入する場合は `uv run python -m jvstable.cli seed-code-masters` を使用する。
- 単体で投入する場合: `uv run python -m jvstable.cli seed-code-masters` または `psql -f schemas/seeds/code_masters.sql`（ON CONFLICT で冪等）。

---

## JSON Schema定義

本ディレクトリには、データベース内のJSONBフィールドの構造を定義するJSON Schemaファイルを格納する。

## 目的

- **データバリデーション**: ETL処理でのJSONBデータの妥当性検証
- **ドキュメント化**: JSONBフィールドの構造を明確に定義
- **型安全性**: アプリケーション側での型チェック支援

## JSON Schemaファイル一覧

| ファイル名 | 対象フィールド | テーブル | 説明 |
|-----------|--------------|---------|------|
| `graded_race_info.schema.json` | `graded_race_info` | `races` | 重賞情報配列（最大3件） |
| `post_prize_money.schema.json` | `post_prize_money` | `races` | 本賞金配列（着順別） |
| `post_added_money.schema.json` | `post_added_money` | `races` | 付加賞金配列（着順別） |
| `post_corner_info.schema.json` | `post_corner_info` | `races` | コーナー通過順位配列 |
| `post_record_horse_info.schema.json` | `post_record_horse_info` | `races` | レコード保持馬情報配列（最大3頭） |
| `post_winner_info.schema.json` | `post_winner_info` | `race_entries` | 1着馬（相手馬）情報 |
| `horse_numbers.schema.json` | `horse_numbers` | `odds`, `odds_tansyo_series`, `payouts`, `ticket_counts` | 馬番配列（1-3要素） |

## 使用方法

### Pythonでのバリデーション例

```python
import json
import jsonschema

# JSON Schemaを読み込む
with open('schemas/graded_race_info.schema.json', 'r', encoding='utf-8') as f:
    schema = json.load(f)

# データを検証
data = [
    {
        "toku_num": "0001",
        "hondai": "レース名本題",
        "grade_cd": "1",
        "distance": "1800",
        "track_cd": "01"
    }
]

try:
    jsonschema.validate(instance=data, schema=schema)
    print("バリデーション成功")
except jsonschema.ValidationError as e:
    print(f"バリデーションエラー: {e.message}")
```

### PostgreSQLでのバリデーション（拡張機能使用）

PostgreSQLでは、`pg_jsonschema`拡張機能を使用してJSONBデータを検証できる。

```sql
-- 拡張機能のインストール（要インストール）
CREATE EXTENSION IF NOT EXISTS pg_jsonschema;

-- チェック制約としてJSON Schemaを適用（例）
ALTER TABLE races
ADD CONSTRAINT chk_graded_race_info_schema
CHECK (jsonb_matches_schema(
    '{"type": "array", "maxItems": 3, ...}'::jsonb,
    graded_race_info
));
```

## 注意事項

- JSON Schemaは、JV-Data仕様に基づいて定義されている
- 実際のデータがJSON Schemaに完全に準拠していない場合がある（未知コード、データ欠損等）
- ETL処理では、Fail-Soft設計により、バリデーションエラーがあってもロードを継続する
- バリデーションエラーは`error_logs`テーブルに記録する

## 参考

- [JSON Schema Specification](https://json-schema.org/)
- [JV-Data構造体仕様書](docs/database/materials/JVData_IF_Specifications.pdf)
