# コマンド一覧

JVStable の CLI コマンドと主なオプションを説明する。

---

## 1. init-db

スキーマを初期化する。

```bash
uv run python -m jvstable.cli init-db [オプション]
```

| オプション | 説明 |
|------------|------|
| `--no-seed-code-masters` | code_masters シードを投入しない |
| `--log-file PATH` | ログ出力先ファイル（既定: `logs/jvstable.log`） |

**動作**:

- `schemas/init.sql` を読み込んで DDL を実行
- 常に**完全初期化**（既存データは削除される）
- 既定で `schemas/seeds/code_masters.sql` を投入

---

## 2. load-data

指定期間のデータを取得して保存する。

```bash
uv run python -m jvstable.cli load-data --start-date YYYY-MM-DD --end-date YYYY-MM-DD [オプション]
```

### 2.1 必須オプション

| オプション | 説明 |
|------------|------|
| `--start-date` | 取得開始日（YYYY-MM-DD） |
| `--end-date` | 取得終了日（YYYY-MM-DD） |

### 2.2 任意オプション

| オプション | 説明 |
|------------|------|
| `--phase` | 取得対象（masters / races / odds / mining）。省略時は races → odds → mining を順に実行 |
| `--setup` | option=4（セットアップ）で取得。初回構築時に使用 |
| `--incremental` | DB の水準以降のデータのみ取得（増分モード） |
| `--courses` | 競馬場コードをカンマ区切りで指定（例: `01,05`） |
| `--log-file PATH` | ログ出力先ファイル |

### 2.3 実行例

```bash
# 初回構築（マスタ）
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 1986-01-01 --phase masters --setup

# 初回構築（レース・オッズ・マイニング）
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 2025-12-31 --setup

# 通常更新
uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-12-31

# 増分取得
uv run python -m jvstable.cli load-data --start-date 2020-01-01 --end-date 2025-02-03 --incremental
```

### 2.4 メトリクス出力

load-data 実行後、以下の形式でメトリクスがログに出力される。

```
METRICS {"event": "run_summary", "elapsed_sec": 123.45, "phases": ["races", "odds"], "record_count_by_spec": {"RA": 100, "SE": 1500, "O1": 200}}
```

---

## 3. seed-code-masters

code_masters シードを既存 DB に投入する（冪等）。

```bash
uv run python -m jvstable.cli seed-code-masters [オプション]
```

| オプション | 説明 |
|------------|------|
| `--log-file PATH` | ログ出力先ファイル |

**用途**: `schemas/seeds/code_masters.sql` を更新した後、既存 DB にだけ反映したい場合。

---

## 4. apply-views

`schemas/views.sql` を実行し、分析用ビュー・マテリアライズドビューを作成または更新する。

```bash
uv run python -m jvstable.cli apply-views [オプション]
```

| オプション | 説明 |
|------------|------|
| `--file PATH` | 実行する SQL ファイルのパス（省略時は `schemas/views.sql`） |
| `--log-file PATH` | ログ出力先ファイル |

---

## 5. apply-indexes

`schemas/indexes.sql` を実行し、検索用インデックスを作成する。load-data の後に実行すると大量ロードが高速になる。

```bash
uv run python -m jvstable.cli apply-indexes [オプション]
```

| オプション | 説明 |
|------------|------|
| `--file PATH` | 実行する SQL ファイルのパス（省略時は `schemas/indexes.sql`） |
| `--log-file PATH` | ログ出力先ファイル |

**運用の目安**: init-db でテーブルのみ作成 → load-data でデータ投入 → 本コマンドでインデックス作成、の順で行うと初回構築が効率的である。

---

## 6. refresh-pedigree

`pedigree_closure` テーブルを再構築する（horses の sire_cd / dam_cd から 5 代まで閉包を生成）。実行時に **schemas/init.sql の最新プロシージャ定義を DB に適用してから** 閉包を再構築するため、既存 DB でも generation 2〜5 および ancestor_name が正しく入る。load-data --phase masters 実行時は自動で実行される。閉包だけを再構築したいときに手動で使用する。

```bash
uv run python -m jvstable.cli refresh-pedigree [オプション]
```

| オプション | 説明 |
|------------|------|
| `--log-file PATH` | ログ出力先ファイル |

---

## 7. refresh-statistics

統計マテリアライズドビュー（mv_horse_statistics 等）を一括更新する。load-data や日次バッチ後に実行する（psql が使えない環境向け）。

```bash
uv run python -m jvstable.cli refresh-statistics [オプション]
```

| オプション | 説明 |
|------------|------|
| `--log-file PATH` | ログ出力先ファイル |

---

## 8. check-stubs

残留ゴースト（7 日以上 is_stub=TRUE）を検知する。

```bash
uv run python -m jvstable.cli check-stubs [オプション]
```

| オプション | 説明 |
|------------|------|
| `--log-file PATH` | ログ出力先ファイル |

**出力例**:

```
=== 残留ゴースト検知結果 ===
horses: 5 件
jockeys: 2 件
trainers: 0 件
owners: 1 件
breeders: 0 件
合計: 8 件
```

---

## 9. audit-load

直近（または指定キー）の指定 phase ロードの処理件数と DB 件数を照合する。進捗ファイル（logs/load_progress.json）に記録された件数と DB の実件数を比較し、phase=races で不一致の場合は終了コード 1 を返す。

```bash
uv run python -m jvstable.cli audit-load [オプション]
```

| オプション | 説明 |
|------------|------|
| `--phase PHASE` | 照合対象（races / odds / masters / mining）。既定: races |
| `--progress-key KEY` | 進捗キーを指定。未指定時は直近の指定 phase 完了 run を照合 |
| `--log-file PATH` | ログ出力先ファイル |

---

## 10. Alembic（マイグレーション）

既存 DB にスキーマ変更を適用する場合は Alembic を使用する。

```bash
# 未適用リビジョンを適用
uv run alembic upgrade head

# 現在のスキーマを「適用済み」としてマーク（初回のみ）
uv run alembic stamp head

# 現在のリビジョンを確認
uv run alembic current

# 履歴を確認
uv run alembic history
```

詳細は [04-migration.md](04-migration.md) を参照する。

---

## 11. 共通オプション

すべてのコマンドで使用できるオプション。

| オプション | 説明 |
|------------|------|
| `--log-file PATH` | ログ出力先ファイル（既定: `logs/jvstable.log`） |

### 11.1 ログレベル

環境変数 `LOG_LEVEL` でログレベルを切り替える。

```bash
LOG_LEVEL=DEBUG uv run python -m jvstable.cli load-data ...
```

| 値 | 説明 |
|----|------|
| DEBUG | 詳細なデバッグ情報 |
| INFO | 通常の情報（既定） |
| WARNING | 警告のみ |
| ERROR | エラーのみ |

---

## 12. 関連ドキュメント

- 初回セットアップ: [01-setup.md](01-setup.md)
- 運用シナリオ: [03-scenarios.md](03-scenarios.md)
- マイグレーション: [04-migration.md](04-migration.md)
