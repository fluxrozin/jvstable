# 対象サイト・取得項目

スクレイピング対象のサイト、URL パターン、取得項目を定義する。

---

## 1. 対象サイト

| サイト | URL | 対象項目 | 優先度 | 状態 |
|--------|-----|---------|--------|------|
| netkeiba | <https://www.netkeiba.com/> | レース名 | 中 | 検討中 |
| 競馬ブック | <https://s.keibabook.co.jp/> | 厩舎コメント・調教評価 | 高 | 検討中 |
| 競馬新聞&スピード指数 | <https://jiro8.sakura.ne.jp/> | 西田式スピード指数 | 高 | 検討中 |

---

## 2. 取得項目

### 2.1 netkeiba 由来データ

| 項目 | 説明 | 保存先 |
|------|------|--------|
| race_name_netkeiba | レース名（全角12文字） | `races.race_name_netkeiba` |

### 2.2 競馬ブック由来データ

| 項目 | 説明 | 保存先 |
|------|------|--------|
| stable_comment | 厩舎コメント | `race_entries_extra.stable_comment` |
| stable_comment_source | 厩舎コメント出典 | `race_entries_extra.stable_comment_source` |
| discourse_evaluation | 談話評価 | `race_entries_extra.discourse_evaluation` |
| training_brief | 調教短評 | `race_entries_extra.training_brief` |
| training_analysis | 調教解説 | `race_entries_extra.training_analysis` |
| post_rating_keiba_book | 競馬ブックレイティング | `race_entries.post_rating_keiba_book` |

### 2.3 西田式スピード指数由来データ

| 項目 | 説明 | 保存先 |
|------|------|--------|
| post_speed_figure_nishida | 西田式スピード指数 | `race_entries.post_speed_figure_nishida` |

---

## 3. URL パターン

```
# netkeiba: レースページ
https://race.netkeiba.com/race/shutuba.html?race_id={race_id}
# netkeiba: 開催レース一覧
https://race.netkeiba.com/top/race_list.html?kaisai_date={YYYYMMDD}

# 競馬ブック: 厩舎の話
https://s.keibabook.co.jp/cyuou/danwa/0/{race_id_keibabook}
# 競馬ブック: 調教
https://s.keibabook.co.jp/cyuou/cyokyo/0/{race_id_keibabook}
# 競馬ブック: レイティング
https://s.keibabook.co.jp/cyuou/rating/0/{race_id_keibabook}

# 競馬新聞&スピード指数: レースページ（code = YYKK0RR0NN 形式）
https://jiro8.sakura.ne.jp/index.php?code={code}
```

---

## 4. データ辞書

取得項目の詳細な仕様（型・単位・NULL 許容性）は実装フェーズで定義する。

| カラム | テーブル | 型 | NULL | 出典 |
|--------|---------|-----|------|------|
| race_name_netkeiba | races | VARCHAR(24) | 可 | netkeiba |
| stable_comment | race_entries_extra | TEXT | 可 | 競馬ブック |
| stable_comment_source | race_entries_extra | VARCHAR(20) | 可 | 競馬ブック |
| discourse_evaluation | race_entries_extra | VARCHAR(20) | 可 | 競馬ブック |
| training_brief | race_entries_extra | TEXT | 可 | 競馬ブック |
| training_analysis | race_entries_extra | TEXT | 可 | 競馬ブック |
| post_speed_figure_nishida | race_entries | DECIMAL(5,1) | 可 | 競馬新聞&スピード指数 |
| post_rating_keiba_book | race_entries | DECIMAL(4,1) | 可 | 競馬ブック |

---

## 5. 関連ドキュメント

- 目的・スコープ: [01-policy-scope.md](01-policy-scope.md)
- 保存先・スキーマ: [04-storage-schema.md](04-storage-schema.md)
