# マイグレーション

既存 DB にデータを保持したままスキーマ変更を適用する手順を説明する。Alembic を使用する。

---

## 1. init.sql と Alembic の役割分担

| 用途                             | 手段                       | コマンド                      |
| -------------------------------- | -------------------------- | ----------------------------- |
| **新規環境**                     | `init.sql` を実行          | `uv run jvstable init-db`     |
| **既存 DB へスキーマ変更を適用** | Alembic でリビジョンを適用 | `uv run alembic upgrade head` |

- **新規環境**は `init-db` だけでよい（`init.sql` が常に「現在のスキーマ」）
- **既存 DB**には Alembic で ALTER TABLE 等を適用する

---

## 2. Alembic の基本コマンド

```powershell
# 未適用リビジョンを適用
uv run alembic upgrade head

# 現在のリビジョンを確認
uv run alembic current

# 履歴を確認
uv run alembic history

# 1つ前に戻す（ロールバック）
uv run alembic downgrade -1
```

---

## 3. 初回適用（既存 DB が現行スキーマの場合）

既存 DB が「現行 init.sql 相当のスキーマ」と一致している場合、Alembic の履歴を「ベースライン適用済み」としてマークする。

```powershell
# 1. .env が有効であることを確認
# 2. 既存 DB が現行スキーマと一致していることを確認
# 3. ベースラインを適用済みとしてマーク
uv run alembic stamp head
```

これにより `alembic_version` テーブルに最新リビジョンが記録され、次回の `upgrade head` では何も適用されない。

---

## 4. スキーマを変更するときの流れ

1. **設計書と init.sql を更新**
   - `docs/database/tables-*.md` 等を更新
   - `schemas/init.sql` を更新

2. **Alembic リビジョンを追加**

   ```powershell
   uv run alembic revision -m "add_xxx_column"
   ```

3. **リビジョンファイルを編集**

   ```python
   def upgrade():
       op.add_column('table_name', sa.Column('new_column', sa.VARCHAR(10)))

   def downgrade():
       op.drop_column('table_name', 'new_column')
   ```

4. **既存 DB に適用**

   ```powershell
   uv run alembic upgrade head
   ```

5. **新規環境は init-db のみ**で揃う

---

## 5. リビジョンファイルの構成

```
alembic/
├── env.py              # 接続設定（.env から読み込む）
├── script.py.mako      # リビジョンテンプレート
└── versions/
    ├── 001_baseline_current_schema.py  # ベースライン
    └── 002_add_xxx.py                  # 追加リビジョン
```

---

## 6. 履歴のクリア（スカッシュ）

リファクタリング時に履歴をクリアする場合:

1. 現在のスキーマを新ベースラインにまとめる
2. 既存 DB は `alembic stamp head` で同期する
3. 古いリビジョンファイルを削除

---

## 7. 注意事項

- **init-db は常に完全初期化**: 既存データはすべて削除される
- **既存 DB には Alembic を使用**: データを保持したままスキーマ変更を適用
- **リビジョンは Git で管理**: `alembic/versions/` をコミットする

---

## 8. 関連ドキュメント

- コマンド一覧: [commands.md](commands.md)
- 運用シナリオ: [scenarios.md](scenarios.md)
- データベース設計: [../database/README.md](../database/README.md)
