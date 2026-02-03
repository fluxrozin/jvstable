# 管理 UI

管理 UI（Streamlit 等）の設計を定義する。

---

## 1. 現状

現在の管理方法:

- CLI（init-db, load-data, check-stubs）
- ログファイル
- psql / DBeaver 等での直接 DB 操作

---

## 2. 管理 UI の候補

### 2.1 Streamlit

| 項目 | 内容 |
|------|------|
| メリット | Python で簡単に構築可能、データ可視化に強い |
| デメリット | 大規模なアプリには向かない |
| 用途 | ダッシュボード、簡易操作画面 |

### 2.2 その他の候補

| ツール | 用途 |
|--------|------|
| Gradio | 簡易 UI |
| Flask / FastAPI + React | 本格的な Web アプリ |
| pgAdmin | DB 管理（既存） |

---

## 3. 機能候補

### 3.1 ダッシュボード

| 機能 | 説明 |
|------|------|
| レコード数サマリ | テーブル別のレコード数 |
| 最新ロード情報 | 最終実行日時・件数・ステータス |
| ゴースト状況 | 残留ゴーストの一覧 |
| エラーログ | 最近のエラー一覧 |

### 3.2 操作機能

| 機能 | 説明 |
|------|------|
| load-data 実行 | 期間・phase を指定して実行 |
| check-stubs 実行 | ゴースト検知の実行 |
| ログ表示 | 実行ログのリアルタイム表示 |

---

## 4. 実装方針

### 4.1 Streamlit 構成

```
admin_ui/
├── app.py              # エントリポイント
├── pages/
│   ├── dashboard.py    # ダッシュボード
│   ├── load_data.py    # load-data 実行
│   └── logs.py         # ログ表示
└── requirements.txt
```

### 4.2 起動

```bash
streamlit run admin_ui/app.py
```

---

## 5. セキュリティ

| 項目 | 対策 |
|------|------|
| 認証 | Streamlit の認証機能またはリバースプロキシ |
| ネットワーク | ローカルまたは VPN 内に限定 |
| DB 接続 | 読み取り専用ユーザの使用を検討 |

---

## 6. 優先度

**低**（CLI とログで運用可能なため、必要性が明確になってから検討）

---

## 7. 関連ドキュメント

- コマンド一覧: [../operations/02-commands.md](../operations/02-commands.md)
- DevOps: [../operations/06-devops.md](../operations/06-devops.md)
