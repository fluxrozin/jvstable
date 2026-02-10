# 拡張機能

JV-Data を補完する拡張機能の設計・実装ドキュメントを格納する。

---

## ドキュメント一覧

| パス | 内容 |
|------|------|
| [01-scraping-overview.md](01-scraping-overview.md) | スクレイピング: 目的・対象サイト・取得項目・スキーマ・レート制限・テスト |
| [02-scraping-architecture.md](02-scraping-architecture.md) | スクレイピング: アーキテクチャ・Docker・アンチ検出・データフロー |
| [03-scraping-operations.md](03-scraping-operations.md) | スクレイピング: 運用・CLI・セッション管理・スケジューリング |
| [04-nordvpn-docker.md](04-nordvpn-docker.md) | NordVPN Docker 統合ガイド・トラブルシューティング |
| [05-admin-ui.md](05-admin-ui.md) | 管理 UI（FastAPI + HTMX + Alpine.js） |

---

## 実装状況

| 機能 | 状態 | モジュール |
|------|------|-----------|
| netkeiba レース名スクレイピング | 実装済み | `src/jvstable/scraping/sites/netkeiba.py` |
| 競馬ブック 談話スクレイピング | 実装済み | `src/jvstable/scraping/sites/keibabook.py` |
| ブラウザ管理（Playwright + Stealth） | 実装済み | `src/jvstable/scraping/browser.py` |
| サイト別ブラウザプロファイル | 実装済み | `src/jvstable/scraping/profiles.py` |
| NordVPN 統合 | 実装済み | `src/jvstable/scraping/vpn.py` |
| スクレイピング CLI | 実装済み | `src/jvstable/cli/scrape.py` |
| DB スキーマ拡張（Alembic） | 実装済み | `schemas/init.sql` に統合済み（マイグレーション履歴はスカッシュ済み） |
| 管理 UI | 実装済み | `src/jvstable/admin_ui/` |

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

---

## 関連ドキュメント

- プロダクト仕様: [../spec/01-product.md](../spec/01-product.md)
- データソース: [../spec/03-data-sources.md](../spec/03-data-sources.md)
- 運用: [../operations/](../operations/)
