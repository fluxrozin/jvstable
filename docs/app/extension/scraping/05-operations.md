# 運用

スクレイピングの実行方法、セッション管理、ログ、監視を定義する。

---

## 1. 実行タイミング

### 1.1 推奨スケジュール

| 対象 | タイミング | 理由 |
|------|-----------|------|
| コース物理特性 | 年1回（または改修時） | 頻繁に変わらない |
| 馬場指数 | 毎日（開催日前日〜当日） | 開催日に必要 |
| 他社指数 | 毎日（開催日前日〜当日） | 開催日に必要 |

### 1.2 メイン処理との分離

- スクレイピングは load-data とは**別プロセス**で実行する
- メイン処理（JV-Link からの取得）に影響を与えない
- **実行環境**: Dockerコンテナまたはローカル環境で実行可能（詳細は [07-architecture.md](07-architecture.md) 参照）

---

## 2. 実行方法

### 2.1 ローカル実行（開発・デバッグ）

ローカル環境で VPN なし・ブラウザ表示ありで実行できる。ログインフォームの挙動を目視確認しながら作り込む際に使用する。

```powershell
# 全サイト（ブラウザ表示、VPN なし、セッション保存）
uv run jvstable scrape --skip-vpn --no-headless --session-dir ./sessions

# netkeiba のみ
uv run jvstable scrape --source netkeiba --skip-vpn --no-headless --session-dir ./sessions

# 競馬ブックのみ
uv run jvstable scrape --source keibabook --skip-vpn --no-headless --session-dir ./sessions
```

**初回のみ**: Playwright の Chromium をインストールする必要がある。

```powershell
uv run playwright install chromium
```

### 2.2 Dockerコンテナでの実行（本番）

NordVPN 経由でスクレイピングを実行する。詳細は [07-architecture.md](07-architecture.md) 参照。

```powershell
# 手動実行
docker-compose run --rm scraper

# 特定のソースのみ実行
docker-compose run --rm -e SCRAPE_SOURCE=netkeiba scraper
```

### 2.3 タスクスケジューラでの定期実行

Windows タスクスケジューラで定期実行する場合：

```powershell
# 毎日8:00に実行
$action = New-ScheduledTaskAction -Execute "docker-compose" `
    -Argument "run --rm scraper" `
    -WorkingDirectory "C:\Users\aoki\Dropbox\Projects\jvstable"
$trigger = New-ScheduledTaskTrigger -Daily -At 8:00AM
Register-ScheduledTask -TaskName "jvstable-scraper" `
    -Action $action -Trigger $trigger
```

### 2.4 CLI オプション一覧

| オプション | 説明 | 既定値 |
|-----------|------|--------|
| `--source` | 対象サイト（`all` / `netkeiba` / `keibabook`） | `all` |
| `--rate-limit` | リクエスト間の待機秒数 | `2.0` |
| `--skip-vpn` | VPN 接続をスキップ（ローカル開発時に使用） | `false` |
| `--no-headless` | ブラウザを表示する（目視確認用） | `false`（ヘッドレス） |
| `--session-dir DIR` | セッション保存先ディレクトリ | 環境変数 `BROWSER_STORAGE_STATE_DIR` |
| `--log-file PATH` | ログ出力先ファイル | なし |

---

## 3. セッション永続化

### 3.1 概要

Playwright の `storage_state` 機能を使用し、Cookie/LocalStorage をファイルに保存する。次回起動時に復元することで、ログイン済みセッションを再利用する。

```text
初回:
  session.json なし → フォームログイン → session.json 保存

2回目以降:
  session.json あり → Cookie 復元 → セッション有効性チェック
    → 有効: ログインスキップ（高速）
    → 無効: フォームログイン → session.json 再保存
```

### 3.2 設定

| 設定方法 | 説明 |
|---------|------|
| CLI 引数 | `--session-dir ./sessions` |
| 環境変数 | `BROWSER_STORAGE_STATE_DIR=./sessions` |
| Docker | `docker-compose.yml` で `/app/sessions` に自動設定 |

ローカルのセッションファイルは `./sessions/session.json` に保存される。このファイルには Cookie が含まれるため `.gitignore` に追加済みである。

### 3.3 セッション有効性チェック

各サイトのトップページまたはマイページにアクセスし、ログイン済みの指標を確認する。

| サイト | チェック方法 | タイムアウト |
|--------|-------------|-------------|
| netkeiba | `www.netkeiba.com` にアクセスし、ログアウトリンクまたはマイページリンクの存在を確認 | 15秒 |
| 競馬ブック | `s.keibabook.co.jp/mypage/top` にアクセスし、ログインページへのリダイレクトがないか確認 | 15秒 |

セッションが無効な場合は通常のフォームログインにフォールバックする。

### 3.4 競馬ブック「ログイン状態を保持する」

競馬ブックのログインページには「ログイン状態を保持する（30日間）」チェックボックスがある。ログイン時にこのチェックボックスを自動でクリックし、サーバー側でもセッションを長期保持する。

### 3.5 セッション永続化時のログアウト抑制

セッション永続化が有効な場合、スクレイパー終了時にログアウトを行わない。ログアウトするとサーバー側でセッションが無効化され、次回起動時に再ログインが必要になるためである。

---

## 4. 対象サイトとURL

### 4.1 netkeiba

| 項目 | URL |
|------|-----|
| トップページ | `https://www.netkeiba.com` |
| ログインページ | `https://regist.netkeiba.com/account/?pid=login` |
| マイページ | `https://regist.netkeiba.com/?rf=navi` |

ログイン成功後は `db.netkeiba.com` や `my.netkeiba.com` 等のサブドメインにリダイレクトされる。

### 4.2 競馬ブック

| 項目 | URL |
|------|-----|
| トップページ | `https://s.keibabook.co.jp` |
| ログインページ | `https://s.keibabook.co.jp/login/login` |
| マイページ | `https://s.keibabook.co.jp/mypage/top` |

---

## 5. ログ

### 5.1 ログ出力

| レベル | 内容 |
|--------|------|
| INFO | 取得開始・完了・件数・セッション状態 |
| WARNING | リトライ発生・ログイン失敗（スキップ） |
| ERROR | 取得失敗・パースエラー |
| DEBUG | セッション検証結果・ブラウザ操作詳細 |

### 5.2 セッション関連のログ例

```text
# 保存済みセッションでログイン成功
INFO - 保存済みセッションを読み込み: ./sessions/session.json
INFO - 保存済みセッションでnetkeibaにログイン済み

# セッション無効で再ログイン
DEBUG - セッション検証中にエラー（無視して通常ログインへ）
INFO - netkeibaにログイン中...
INFO - netkeibaログイン成功（セッション保存済み）: URL=https://db.netkeiba.com/...

# セッション永続化でログアウトスキップ
INFO - セッション永続化有効: ログアウトをスキップ
INFO - セッション状態を保存: ./sessions/session.json
```

### 5.3 メトリクス

```
SCRAPE_METRICS {"source": "jra_course", "fetched": 100, "errors": 2, "elapsed_sec": 45.3}
```

---

## 6. 監視

### 6.1 監視項目

| 項目 | アラート条件 |
|------|-------------|
| エラー率 | 10% 以上でアラート |
| 取得件数 | 期待値の 80% 未満でアラート |
| 実行時間 | 閾値超過でアラート |

### 6.2 ダッシュボード

将来的に Grafana 等でダッシュボードを構築する（[../monitoring-metrics.md](../monitoring-metrics.md) 参照）。

---

## 7. 環境変数

| 環境変数 | 説明 | 既定値 |
|---------|------|--------|
| `BROWSER_HEADLESS` | ヘッドレスモード（`true` / `false`） | `true` |
| `BROWSER_SLOW_MO` | ブラウザ操作の遅延（ミリ秒、デバッグ用） | `0` |
| `BROWSER_STORAGE_STATE_DIR` | セッション保存先ディレクトリ | なし |
| `NETKEIBA_USERNAME` | netkeiba ログインID | （必須） |
| `NETKEIBA_PASSWORD` | netkeiba パスワード | （必須） |
| `KEIBABOOK_USERNAME` | 競馬ブック ログインID | （必須） |
| `KEIBABOOK_PASSWORD` | 競馬ブック パスワード | （必須） |
| `SCRAPE_SOURCE` | 対象サイト（Docker 用） | `all` |
| `SCRAPE_RATE_LIMIT_SEC` | レート制限秒数（Docker 用） | `2` |

---

## 8. 関連ドキュメント

- レート制限・エラー: [03-rate-errors.md](03-rate-errors.md)
- テスト: [06-testing.md](06-testing.md)
- アーキテクチャ: [07-architecture.md](07-architecture.md)
- NordVPN Docker統合: [08-nordvpn-docker.md](08-nordvpn-docker.md)
- CLI コマンド一覧: [../../operations/02-commands.md](../../operations/02-commands.md)
