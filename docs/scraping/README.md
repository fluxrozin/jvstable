# スクレイピング概要

JV-Data に存在しない項目を Web スクレイピングで補完する機能の全体像を定義する。

---

## 1. 目的・スコープ

### 1.1 目的

JV-Data に存在しない特定項目を Web スクレイピングで補完する。

**対象**: JV-Data の欠損補完（Patch）に限定する。

**対象外**: サイト全体のクローリング、網羅的なデータ収集。

### 1.2 正本と副本の関係

| 種別     | データソース       | 位置付け                         |
| -------- | ------------------ | -------------------------------- |
| **正本** | JV-Link (JV-Data)  | すべてのデータの第一ソース       |
| **副本** | Web スクレイピング | JV-Data に存在しない項目の補完用 |

JV-Data と外部データで同一項目が存在する場合、**JV-Data を優先**する。

---

## 2. Fail-Soft 設計

### 2.1 原則

- スクレイピングの失敗がメイン処理（`load-data`）を止めない
- エラーはログに記録し、処理を継続する

### 2.2 エラー時の挙動

| ケース       | 対応                                 |
| ------------ | ------------------------------------ |
| 接続エラー   | リトライ後、失敗をログに記録して継続 |
| パースエラー | 当該項目をスキップし、ログに記録     |
| レート制限   | 待機後にリトライ                     |

---

## 3. 対象サイト・取得項目

### 3.1 対象サイト

`src/jvstable/scraping/sites/` に実装されているスクレイパーは以下の 3 サイトである。

| サイト                | URL                           | 対象項目                     | モジュール           |
| --------------------- | ----------------------------- | ---------------------------- | -------------------- |
| netkeiba              | <https://www.netkeiba.com/>   | レース名                     | `sites/netkeiba.py`  |
| 競馬ブック            | <https://s.keibabook.co.jp/>  | 厩舎コメント・談話評価・調教 | `sites/keibabook.py` |
| 競馬新聞&スピード指数 | <https://jiro8.sakura.ne.jp/> | 西田式スピード指数           | `sites/nishida.py`   |

### 3.2 取得項目とデータ保存先

#### netkeiba 由来データ

| 項目               | 説明                   | 保存先                     |
| ------------------ | ---------------------- | -------------------------- |
| race_name_netkeiba | レース名（全角12文字） | `races.race_name_netkeiba` |

#### 競馬ブック由来データ

| 項目                     | 説明                     | 保存先                                        |
| ------------------------ | ------------------------ | --------------------------------------------- |
| kb_stable_comment        | 厩舎コメント             | `race_entries_extra.kb_stable_comment`        |
| kb_stable_comment_source | コメント出典             | `race_entries_extra.kb_stable_comment_source` |
| kb_discourse_evaluation  | 談話評価記号（◎○▲△× 等） | `race_entries_extra.kb_discourse_evaluation`  |
| kb_training_brief        | 調教短評                 | `race_entries_extra.kb_training_brief`        |
| kb_training_analysis     | 調教解説                 | `race_entries_extra.kb_training_analysis`     |

#### netkeiba由来データ（race_entries_extra）

| 項目                   | 説明         | 保存先                                      |
| ---------------------- | ------------ | ------------------------------------------- |
| nk_stable_comment      | 厩舎コメント | `race_entries_extra.nk_stable_comment`      |
| nk_stable_evaluation   | 厩舎評価     | `race_entries_extra.nk_stable_evaluation`   |
| nk_training_brief      | 調教短評     | `race_entries_extra.nk_training_brief`      |
| nk_training_evaluation | 調教評価     | `race_entries_extra.nk_training_evaluation` |

#### 競馬新聞&スピード指数由来データ

| 項目                      | 説明               | 保存先                                   |
| ------------------------- | ------------------ | ---------------------------------------- |
| post_speed_figure_nishida | 西田式スピード指数 | `race_entries.post_speed_figure_nishida` |

### 3.3 URL パターン

```text
# netkeiba: 開催レース一覧（公開ページ、ログイン不要）
https://race.netkeiba.com/top/race_list.html?kaisai_date={YYYYMMDD}

# 競馬ブック: 厩舎の話（会員限定）
https://s.keibabook.co.jp/cyuou/danwa/0/{keibabook_race_id}

# 競馬ブック: 調教（会員限定）
https://s.keibabook.co.jp/cyuou/cyokyo/0/{keibabook_race_id}

# 競馬新聞&スピード指数（公開ページ、ログイン不要）
https://jiro8.sakura.ne.jp/index.php?code={nishida_race_id}
```

### 3.4 レース ID 変換

各サイトは JVStable の `race_id`（YYYYMMDDJJRR）とは異なる ID 体系を使用する。`v_race_external_ids` ビュー（`schemas/views.sql`）で一括変換する。

| サイト      | カラム名            | 形式         | 桁数 | 例（1回東京4日12R） |
| ----------- | ------------------- | ------------ | ---- | ------------------- |
| JVStable    | `race_id`           | YYYYMMDDJJRR | 12   | `202602100512`      |
| netkeiba    | `netkeiba_race_id`  | YYYYJJKKDDRR | 12   | `202605010412`      |
| 競馬新聞&SI | `nishida_race_id`   | YYJJKKDDRR   | 10   | `2605010412`        |
| 競馬ブック  | `keibabook_race_id` | YYYYKKPPDDRR | 12   | `202601040412`      |

ビューは JRA 中央競馬のみ（`course_cd` '01'〜'10'）かつ CANCELLED 除外済みであるため、利用側での追加フィルタは不要である。

### 3.5 データ辞書

| カラム                    | テーブル           | 型           | NULL | 出典                  |
| ------------------------- | ------------------ | ------------ | ---- | --------------------- |
| race_name_netkeiba        | races              | VARCHAR(24)  | 可   | netkeiba              |
| kb_stable_comment         | race_entries_extra | TEXT         | 可   | 競馬ブック            |
| kb_stable_comment_source  | race_entries_extra | VARCHAR(20)  | 可   | 競馬ブック            |
| kb_discourse_evaluation   | race_entries_extra | VARCHAR(20)  | 可   | 競馬ブック            |
| kb_training_brief         | race_entries_extra | TEXT         | 可   | 競馬ブック            |
| kb_training_analysis      | race_entries_extra | TEXT         | 可   | 競馬ブック            |
| nk_stable_comment         | race_entries_extra | TEXT         | 可   | netkeiba              |
| nk_stable_evaluation      | race_entries_extra | VARCHAR(20)  | 可   | netkeiba              |
| nk_training_brief         | race_entries_extra | TEXT         | 可   | netkeiba              |
| nk_training_evaluation    | race_entries_extra | VARCHAR(20)  | 可   | netkeiba              |
| post_speed_figure_nishida | race_entries       | DECIMAL(6,2) | 可   | 競馬新聞&スピード指数 |

---

## 4. 保存先・スキーマ

### 4.1 既存テーブルへの追加

| テーブル     | 追加カラム                | 説明                  |
| ------------ | ------------------------- | --------------------- |
| races        | race_name_netkeiba        | netkeiba 由来レース名 |
| race_entries | post_speed_figure_nishida | 西田式スピード指数    |

### 4.2 補完用テーブル

`race_entries_extra` テーブルに競馬ブック由来のデータを保存する。

- ユニーク制約: `(race_id, horse_number, race_date)`
- パーティション: `race_date` による年単位パーティション（`pg_partman` 管理）

テーブル定義の詳細は [../database/tables-races.md](../database/tables-races.md) を参照。

---

## 5. レート制限・エラー処理

### 5.1 レート制限

| 項目           | 値       | 説明                                               |
| -------------- | -------- | -------------------------------------------------- |
| リクエスト間隔 | 1〜3 秒  | ランダムジッター付き（`base × uniform(0.5, 1.5)`） |
| サイト間並列   | 3 サイト | 各サイトを独立した Worker タスクとして同時実行     |
| サイト内並列   | 2〜3     | Semaphore による同時リクエスト数制御               |

環境変数 `SCRAPE_RATE_LIMIT_SEC`（既定: `2`）で基本間隔を設定する。サイト内の同時実行数は `SCRAPE_MAX_CONCURRENT_NETKEIBA`（既定: `3`）、`SCRAPE_MAX_CONCURRENT_KEIBABOOK`（既定: `2`）、`SCRAPE_MAX_CONCURRENT_NISHIDA`（既定: `3`）で制御する。さらに、最後の 1 ワーカーだけが残った場合は `SCRAPE_MAX_CONCURRENT_LAST_WORKER`（既定: `4`、内部上限も `8`）まで一時的に引き上げる。

### 5.2 リトライ

| HTTP ステータス       | 対応                         |
| --------------------- | ---------------------------- |
| 429 Too Many Requests | 指定待機後にリトライ         |
| 500, 502, 503, 504    | 指数バックオフでリトライ     |
| 403 Forbidden         | リトライしない（ログに記録） |
| 404 Not Found         | リトライしない（ログに記録） |

---

## 6. 法的・倫理的配慮

- 対象サイトの利用規約を遵守する
- robots.txt を確認し、クロール禁止ページは対象外とする
- レート制限（Sleep）を実装し、サーバー負荷に配慮する
- 短時間での大量リクエストを避ける

---

## 7. テスト方針

- **CI では実サイトに接続しない** — モックと fixture を使用する
- 実サイトへのテストは手動または専用環境で実施する
- テスト fixture は `tests/fixtures/scraping/` に HTML ファイルを配置する
- スクレイピング関連のテストには `@pytest.mark.integration` を付与する（`pyproject.toml` の `markers` に登録されているマーカーを使用する）

---

## 8. 関連ドキュメント

- アーキテクチャ: [architecture.md](architecture.md)
- 運用: [operations.md](operations.md)
- NordVPN Docker: [nordvpn.md](nordvpn.md)
- データソース: [../overview/data-sources.md](../overview/data-sources.md)
- CLI コマンド一覧: [../operations/commands.md](../operations/commands.md)
- Docker 構成: [../operations/docker.md](../operations/docker.md)
- DB 設計（race_entries_extra）: [../database/tables-races.md](../database/tables-races.md)
