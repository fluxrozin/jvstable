# 将来拡張設計

JVStable の将来拡張に関する設計ドキュメントを格納する。ここに記載されている内容は**設計中心**であり、実装は未定である。

---

## ドキュメント一覧

| パス | 内容 |
|------|------|
| [scraping/](scraping/) | スクレイピング設計（JV-Data 補完用） |
| [backup-advanced.md](backup-advanced.md) | バックアップ高度化（PITR・リテンション・自動化） |
| [monitoring-metrics.md](monitoring-metrics.md) | 監視・メトリクス外部送信 |
| [admin-ui.md](admin-ui.md) | 管理 UI（Streamlit 等） |

---

## 設計原則

### 1. JV-Data を正本とする

- JV-Data を正本（Primary Source）とし、外部データは副本（Secondary Source）と位置付ける
- 外部サイトの仕様変更によるシステム停止リスクを最小化する

### 2. Fail-Soft 設計

- 拡張機能の失敗がメイン処理を止めない
- エラーはログに記録し、可能な範囲で処理を継続する

### 3. 段階的導入

- 拡張機能は段階的に導入し、安定性を確認しながら進める
- 設計を先に固め、実装は必要性が明確になってから行う

---

## 関連ドキュメント

- プロダクト仕様: [../spec/01-product.md](../spec/01-product.md)
- データソース: [../spec/03-data-sources.md](../spec/03-data-sources.md)
- 運用: [../operations/](../operations/)
