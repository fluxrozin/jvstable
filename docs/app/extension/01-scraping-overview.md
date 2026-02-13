# スクレイピング概要

JV-Data に存在しない項目を Web スクレイピングで補完する機能の全体像を定義する。

---

## 1. 目的・スコープ

### 1.1 目的

JV-Data に存在しない特定項目を Web スクレイピングで補完する。

**対象**: JV-Data の欠損補完（Patch）に限定する。

**対象外**: サイト全体のクローリング、網羅的なデータ収集。

### 1.2 正本と副本の関係

| 種別 | データソース | 位置付け |
|------|-------------|---------|
| **正本** | JV-Link (JV-Data) | すべてのデータの第一ソース |
| **副本** | Web スクレイピング | JV-Data に存在しない項目の補完用 |

JV-Data と外部データで同一項目が存在する場合、**JV-Data を優先**する。

---

## 2. Fail-Soft 設計

### 2.1 原則

- スクレイピングの失敗がメイン処理（load-data）を止めない
- エラーは `error_logs` テーブルに記録し、処理を継続する

### 2.2 エラー時の挙動

| ケース | 対応 |
|--------|------|
| 接続エラー | リトライ後、失敗をログに記録して継続 |
| パースエラー | 当該項目をスキップし、ログに記録 |
| レート制限 | 待機後にリトライ |

---

## 3. 対象サイト・取得項目

### 3.1 対象サイト

| サイト | URL | 対象項目 | 状態 |
|--------|-----|---------|------|
| netkeiba | <https://www.netkeiba.com/> | レース名 | **実装済み** |
| 競馬ブック | <https://s.keibabook.co.jp/> | 厩舎コメント・談話評価・調教・レーティング | **実装済み** |
| 競馬新聞&スピード指数 | <https://jiro8.sakura.ne.jp/> | 西田式スピード指数 | **実装済み** |

### 3.2 実装済みの取得項目

#### netkeiba 由来データ

| 項目 | 説明 | 保存先 |
|------|------|--------|
| race_name_netkeiba | レース名（全角12文字） | `races.race_name_netkeiba` |

#### 競馬ブック由来データ

| 項目 | 説明 | 保存先 |
|------|------|--------|
| stable_comment | 厩舎コメント | `race_entries_extra.stable_comment` |
| stable_comment_source | コメント出典 | `race_entries_extra.stable_comment_source` |
| discourse_evaluation | 談話評価記号（◎○▲△× 等） | `race_entries_extra.discourse_evaluation` |
| training_brief | 調教短評 | `race_entries_extra.training_brief` |
| training_analysis | 調教解説 | `race_entries_extra.training_analysis` |

#### 競馬新聞&スピード指数由来データ

| 項目 | 説明 | 保存先 |
|------|------|--------|
| post_speed_figure_nishida | 西田式スピード指数 | `race_entries.post_speed_figure_nishida` |

### 3.4 URL パターン

```
# netkeiba: 開催レース一覧（公開ページ、ログイン不要）
https://race.netkeiba.com/top/race_list.html?kaisai_date={YYYYMMDD}

# 競馬ブック: 厩舎の話（会員限定）
https://s.keibabook.co.jp/cyuou/danwa/0/{race_id_keibabook}

# 競馬ブック: 調教
https://s.keibabook.co.jp/cyuou/cyokyo/0/{race_id_keibabook}

# 競馬新聞&スピード指数
https://jiro8.sakura.ne.jp/index.php?code={nishida_race_id}
```

### 3.5 レースID変換

各サイトは JVStable の `race_id`（YYYYMMDDJJRR）とは異なるID体系を使用する。`v_race_external_ids` ビュー（`schemas/views.sql`）で一括変換する。

| サイト | カラム名 | 形式 | 桁数 | 例（1回東京4日12R） |
|---|---|---|---|---|
| JVStable | `race_id` | YYYYMMDDJJRR | 12 | `202602100512` |
| netkeiba | `netkeiba_race_id` | YYYYJJKKDDRR | 12 | `202605010412` |
| 競馬新聞&SI | `nishida_race_id` | YYJJKKDDRR | 10 | `2605010412` |
| 競馬ブック | `keibabook_race_id` | YYYYKKPPDDRR | 12 | `202601040412` |

```sql
-- 使用例: 特定日の全レースの外部サイトIDを取得
SELECT race_id, netkeiba_race_id, keibabook_race_id, nishida_race_id
FROM v_race_external_ids
WHERE race_date = '2026-02-10';
```

ビューは JRA中央競馬のみ（`course_cd` '01'〜'10'）かつ CANCELLED 除外済みであるため、利用側での追加フィルタは不要である。

設計詳細は [docs/database/30-views-analysis.md §6](../../database/30-views-analysis.md) を参照。

### 3.6 データ辞書

| カラム | テーブル | 型 | NULL | 出典 | 状態 |
|--------|---------|-----|------|------|------|
| race_name_netkeiba | races | VARCHAR(24) | 可 | netkeiba | 実装済み |
| stable_comment | race_entries_extra | TEXT | 可 | 競馬ブック | 実装済み |
| stable_comment_source | race_entries_extra | VARCHAR(20) | 可 | 競馬ブック | 実装済み |
| discourse_evaluation | race_entries_extra | VARCHAR(20) | 可 | 競馬ブック | 実装済み |
| stable_comment_date | race_entries_extra | DATE | 可 | 競馬ブック | 実装済み |
| training_brief | race_entries_extra | TEXT | 可 | 競馬ブック | 実装済み |
| training_analysis | race_entries_extra | TEXT | 可 | 競馬ブック | 実装済み |
| post_speed_figure_nishida | race_entries | DECIMAL(6,2) | 可 | 競馬新聞&スピード指数 | 実装済み |

---

## 4. 保存先・スキーマ拡張

### 4.1 保存方針

スクレイピングで取得したデータは、既存テーブルへのカラム追加または補完用テーブルへの保存を行う。

#### 既存テーブルへの追加（実装済み）

| テーブル | 追加カラム | 説明 | マイグレーション |
|----------|-----------|------|-----------------|
| races | race_name_netkeiba | netkeiba 由来レース名 | `init.sql` に統合済み |

#### 補完用テーブルの新設（実装済み）

`race_entries_extra` テーブル:

| カラム | 型 | 説明 |
|--------|-----|------|
| id | SERIAL PRIMARY KEY | サロゲートキー |
| race_id | VARCHAR(12) NOT NULL | レース ID（FK → races） |
| horse_number | INTEGER NOT NULL | 馬番 |
| stable_comment | TEXT | 厩舎コメント本文 |
| stable_comment_source | VARCHAR(20) | コメント出典 |
| stable_comment_date | DATE | 取得日 |
| discourse_evaluation | VARCHAR(20) | 談話評価記号 |
| training_brief | TEXT | 調教短評（未使用） |
| training_analysis | TEXT | 調教解説（未使用） |
| created_at | TIMESTAMP | 作成日時 |
| updated_at | TIMESTAMP | 更新日時 |

- ユニーク制約: `(race_id, horse_number)`
- 外部キー: `race_id → races.race_id`
- インデックス: `idx_race_entries_extra_race_id`

### 4.2 マイグレーション

新規カラム追加時は Alembic でマイグレーションを作成する。

```bash
uv run alembic revision -m "add_new_column"
```

実施済みのマイグレーション:

以下のカラム追加は `schemas/init.sql` に統合済みである（マイグレーション履歴はスカッシュ済み）。

- `races.race_name_netkeiba`: netkeiba 由来レース名
- `race_entries_extra.discourse_evaluation`: 談話評価

---

## 5. レート制限・エラー処理

### 5.1 レート制限

| 項目 | 値 | 説明 |
|------|-----|------|
| リクエスト間隔 | 1〜3 秒 | ランダムジッター付き（`base × uniform(0.5, 1.5)`） |
| 並列リクエスト | 1 | 同時リクエスト数は 1 に制限 |
| 時間帯 | 深夜〜早朝 | サーバー負荷の低い時間帯に実行 |

### 5.2 リトライ

| HTTP ステータス | 対応 |
|----------------|------|
| 429 Too Many Requests | 指定待機後にリトライ |
| 500, 502, 503, 504 | 指数バックオフでリトライ |
| 403 Forbidden | リトライしない（ログに記録） |
| 404 Not Found | リトライしない（ログに記録） |

| 項目 | 値 |
|------|-----|
| 最大リトライ回数 | 3 回 |
| 待機時間 | 1s / 2s / 4s（指数バックオフ） |

### 5.3 エラーログ

| カラム | 内容 |
|--------|------|
| error_type | `SCRAPE_CONNECT` / `SCRAPE_PARSE` / `SCRAPE_RATE_LIMIT` |
| source | 対象 URL |
| message | エラーメッセージ |
| raw_data | レスポンス（省略可） |

---

## 6. 法的・倫理的配慮

- 対象サイトの利用規約を遵守する
- robots.txt を確認し、クロール禁止ページは対象外とする
- レート制限（Sleep）を実装し、サーバー負荷に配慮する
- 短時間での大量リクエストを避ける

---

## 7. テスト方針

### 7.1 原則

- **CI では実サイトに接続しない**
- モックと fixture を使用して単体・結合テストを行う
- 実サイトへのテストは手動または専用環境で実施

### 7.2 テストの種類

#### 単体テスト

| 対象 | 内容 |
|------|------|
| パーサ | HTML のパースロジック（BeautifulSoup） |
| 変換 | 取得データから DB 行への変換 |
| race_id 変換 | JV-Data → 競馬ブック形式の変換 |

#### 結合テスト

| 対象 | 内容 |
|------|------|
| DB 保存 | パース結果が正しく DB に UPSERT される |
| エラーログ | エラー時に error_logs に記録される |

### 7.3 fixture

`tests/fixtures/scraping/` に HTML ファイルを配置する。

```
tests/
└── fixtures/
    └── scraping/
        ├── netkeiba_race_list.html
        └── keibabook_danwa.html
```

### 7.4 CI での扱い

- スクレイピング関連のテストは `@pytest.mark.scraping` を付与
- 実サイト接続が必要なテストは `@pytest.mark.slow` または `@pytest.mark.manual`
- CI ではモックを使用したテストのみ実行

---

## 8. 関連ドキュメント

- アーキテクチャ: [02-scraping-architecture.md](02-scraping-architecture.md)
- 運用: [03-scraping-operations.md](03-scraping-operations.md)
- NordVPN Docker: [04-nordvpn-docker.md](04-nordvpn-docker.md)
- データソース: [../spec/03-data-sources.md](../spec/03-data-sources.md)
- マイグレーション: [../operations/04-migration.md](../operations/04-migration.md)
- 品質・テスト: [../spec/04-quality-testing.md](../spec/04-quality-testing.md)
