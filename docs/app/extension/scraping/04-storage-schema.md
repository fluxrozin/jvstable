# 保存先・スキーマ拡張

スクレイピングで取得したデータの保存先とスキーマ拡張を定義する。

---

## 1. 保存方針

### 1.1 既存テーブルへの追加

JV-Data の補完として、既存テーブルに拡張カラムを追加する。

| テーブル | 追加カラム | 説明 |
|----------|-----------|------|
| courses | straight_distance, elevation_diff, width | コース物理特性 |
| races | track_index | 馬場指数（外部データ） |
| race_entries | external_rating | 他社指数（外部データ） |

### 1.2 補完用テーブルの新設

大量の外部データがある場合、補完用テーブルを新設する。

```sql
CREATE TABLE external_ratings (
    id SERIAL PRIMARY KEY,
    race_id VARCHAR(12) NOT NULL,
    horse_number INTEGER NOT NULL,
    source VARCHAR(50) NOT NULL,     -- データソース
    rating_type VARCHAR(20) NOT NULL, -- 指数種別
    rating_value DECIMAL(10, 2),
    fetched_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (race_id, horse_number, source, rating_type)
);
```

---

## 2. カラムギャップとの対応

[../../../database/43-etl-column-gap.md](../../../database/43-etl-column-gap.md) の「📄 設計のみ」カラムが対象となる。

| テーブル | カラム | 対応方針 |
|----------|--------|---------|
| courses | straight_distance, elevation_diff, width | スクレイピングで取得 |
| races | track_index | スクレイピングで取得 |

---

## 3. マイグレーション

新規カラム追加時は Alembic でマイグレーションを作成する。

```bash
uv run alembic revision -m "add_external_rating_columns"
```

---

## 4. 関連ドキュメント

- 対象サイト・取得項目: [02-sources-fields.md](02-sources-fields.md)
- マイグレーション: [../../operations/04-migration.md](../../operations/04-migration.md)
