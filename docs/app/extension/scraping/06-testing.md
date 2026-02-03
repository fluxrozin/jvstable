# テスト

スクレイピングのテスト方針を定義する。

---

## 1. テスト方針

### 1.1 原則

- **CI では実サイトに接続しない**
- モックとfixture を使用して単体・結合テストを行う
- 実サイトへのテストは手動または専用環境で実施

---

## 2. テストの種類

### 2.1 単体テスト

| 対象 | 内容 |
|------|------|
| パーサ | HTML/JSON のパースロジック |
| 変換 | 取得データから DB 行への変換 |
| リトライ | リトライロジックの動作 |

### 2.2 結合テスト

| 対象 | 内容 |
|------|------|
| DB 保存 | パース結果が正しく DB に保存される |
| エラーログ | エラー時に error_logs に記録される |

---

## 3. モック・fixture

### 3.1 HTML fixture

`tests/fixtures/scraping/` に HTML ファイルを配置する。

```
tests/
└── fixtures/
    └── scraping/
        ├── jra_course_01.html
        └── external_rating_sample.html
```

### 3.2 モック

```python
@pytest.fixture
def mock_requests_get(monkeypatch):
    def _mock_get(url, *args, **kwargs):
        # fixture ファイルを読み込んで返す
        ...
    monkeypatch.setattr("requests.get", _mock_get)
```

---

## 4. CI での扱い

- スクレイピング関連のテストは `@pytest.mark.scraping` を付与
- 実サイト接続が必要なテストは `@pytest.mark.slow` または `@pytest.mark.manual`
- CI ではモックを使用したテストのみ実行

---

## 5. 関連ドキュメント

- 品質・テスト: [../../spec/04-quality-testing.md](../../spec/04-quality-testing.md)
- 運用: [05-operations.md](05-operations.md)
