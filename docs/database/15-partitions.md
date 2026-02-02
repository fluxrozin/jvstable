# パーティション定義一覧

本ドキュメントでは、年単位パーティションを採用しているテーブルを一覧し、設計方針と参照先を定義する。

**パーティション DDL（CREATE TABLE ... PARTITION OF ...）の実装は `schemas/init.sql` を正本とする。** 本ドキュメントには DDL を記載せず、一覧と参照のみを記述する。

---

## 方針

- **単位**: すべて年単位（RANGE パーティション、1年1パーティション）
- **DEFAULT パーティション**: 各親テーブルに `*_default` を定義し、範囲外の値を許容する
- **運用**: 新年度の追加・古いパーティションの削除は `init.sql` の該当ブロックを編集し、必要に応じて DB を初期化する。`pg_partman` による自動管理は [60-capacity-operations.md](60-capacity-operations.md) を参照

---

## パーティション対象テーブル一覧

| 親テーブル | パーティションキー | 単位 | 作成する年範囲（init.sql の実装） | 定義元 |
|-----------|-------------------|------|----------------------------------|--------|
| race_entries | race_date | 年 | 2022～2027 + default | [11-tables-races.md](11-tables-races.md) |
| odds_win_history | race_date | 年 | 2022～2027 + default | [12-tables-odds.md](12-tables-odds.md) |
| race_events | happened_at | 年 | 2022～2027 + default | [11-tables-races.md](11-tables-races.md) |
| race_entry_snapshots | snapshot_time | 年 | 2022～2027 + default | [11-tables-races.md](11-tables-races.md) |
| ticket_counts_history | announcement_time | 年 | 2022～2027 + default | [12-tables-odds.md](12-tables-odds.md) |
| ticket_sales_history | announcement_time | 年 | 2022～2027 + default | [12-tables-odds.md](12-tables-odds.md) |

---

## DDL の参照先

- **実装（正本）**: [schemas/init.sql](../../schemas/init.sql)  
  - 各親テーブル作成直後の `IF NOT EXISTS` ブロック内に、年別パーティションと `*_default` の CREATE 文が含まれる
- **テーブル定義（カラム・制約）**: 上表の「定義元」の各ドキュメントに、親テーブルの `PARTITION BY RANGE (...)` まで記載する。パーティション子テーブルの CREATE 文は記載しない

---

## 関連ドキュメント

- [21-indexes.md](21-indexes.md): パーティションテーブルのインデックス戦略
- [60-capacity-operations.md](60-capacity-operations.md): パーティション運用・pg_partman の設定例
