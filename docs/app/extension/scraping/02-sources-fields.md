# 対象サイト・取得項目

スクレイピング対象のサイト、URL パターン、取得項目を定義する。

---

## 1. 対象サイト候補

| サイト | 対象項目 | 優先度 | 状態 |
|--------|---------|--------|------|
| JRA 公式 | コース物理特性（直線距離・高低差） | 中 | 検討中 |
| 競馬情報サイト A | 馬場指数 | 中 | 検討中 |
| 競馬情報サイト B | 他社指数 | 中 | 検討中 |

**注意**: 具体的なサイト名・URL は実装フェーズで確定する。

---

## 2. 取得項目

### 2.1 コース物理特性

| 項目 | 説明 | 保存先 |
|------|------|--------|
| straight_distance | 直線距離（m） | courses.straight_distance |
| elevation_diff | 高低差（m） | courses.elevation_diff |
| width | コース幅（m） | courses.width |

### 2.2 指数

| 項目 | 説明 | 保存先 |
|------|------|--------|
| track_index | 馬場指数 | races（拡張カラム） |
| external_rating | 他社指数 | race_entries（拡張カラム） |

---

## 3. URL パターン

実装フェーズで具体化する。

```
# 例: JRA 公式のコース情報
https://www.jra.go.jp/facilities/race/course/{course_cd}/

# 例: 競馬情報サイトのレースページ
https://example.com/race/{race_id}/
```

---

## 4. データ辞書

取得項目の詳細な仕様（型・単位・NULL 許容性）は実装フェーズで定義する。

---

## 5. 関連ドキュメント

- 目的・スコープ: [01-policy-scope.md](01-policy-scope.md)
- 保存先・スキーマ: [04-storage-schema.md](04-storage-schema.md)
