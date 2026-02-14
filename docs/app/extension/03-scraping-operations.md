# スクレイピング運用

スクレイピングの実行方法、セッション管理、ログ、監視を定義する。

---

## 1. 実行タイミングと役割分担

### 1.1 初回スクレイピングと日次スクレイピング

`load-data` と同様に、スクレイピングにも **初回（バックフィル）** と **日次（増分更新）** の2つのモードがある。

| モード | オプション | 対象範囲 | 用途 | 実行頻度 |
|--------|----------|---------|------|---------|
| **日次**（デフォルト） | なし | ±3 日間の未取得分 | 日次更新 | 毎日 21:00（NAS タスクスケジューラ） |
| **初回** | `--setup` | DB 内の**全未取得分** | 初回バックフィル | 1回（手動実行、数時間〜数日） |

**`load-data` との対比**:

| | load-data | scrape |
|---|---|---|
| 初回 | `--setup`（全期間、option=4） | `--setup`（全未取得分） |
| 日次 | デフォルト（±3日） | デフォルト（±3日） |
| 環境変数（Docker） | — | `SCRAPE_SETUP=1` |

### 1.2 メイン処理との分離

- スクレイピングは load-data とは**別プロセス**で実行する
- メイン処理（JV-Link からの取得）に影響を与えない
- **実行環境**: Docker コンテナまたはローカル環境で実行可能（詳細は [02-scraping-architecture.md](02-scraping-architecture.md) 参照）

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

### 2.2 Docker コンテナでの実行（本番）

NordVPN 経由でスクレイピングを実行する。詳細は [02-scraping-architecture.md](02-scraping-architecture.md) 参照。

#### 前提条件

- Docker および Docker Compose がインストール済みであること
- `.env` ファイルに必要な環境変数が設定済みであること（`.env.example` を参照）

必須の環境変数は以下の通りである。

| 環境変数 | 説明 |
|---------|------|
| `NORDVPN_TOKEN` | NordVPN のアクセストークン |
| `NETKEIBA_USERNAME` / `NETKEIBA_PASSWORD` | netkeiba のログイン情報 |
| `KEIBABOOK_USERNAME` / `KEIBABOOK_PASSWORD` | 競馬ブックのログイン情報 |
| `DB_USER` / `DB_PASSWORD` / `DB_NAME` | PostgreSQL の接続情報 |

#### イメージのビルド

`Dockerfile.scraper` を使用してイメージをビルドする。ビルドコンテキストはプロジェクトルートである。

```bash
# scraper イメージをビルド（初回または Dockerfile・ソースコード変更時）
docker-compose build scraper
```

ビルドの主な処理内容は以下の通りである。

1. **ベースイメージ**: Ubuntu 24.04
2. **NordVPN CLI** のインストール（iptables を legacy モードに切り替え）
3. **Playwright の依存ライブラリ**（libnss3, libgbm1 等）のインストール
4. **uv** のインストール（astral-sh 公式イメージからコピー）
5. **Python 依存関係**のインストール（`uv sync --no-dev` で `uv.lock` に基づく再現性を確保）
6. **Playwright Chromium** のインストール（`playwright install chromium`）

ソースコード（`src/`）や依存関係（`pyproject.toml`, `uv.lock`）を変更した場合は再ビルドが必要である。Docker のレイヤーキャッシュにより、依存関係に変更がなければ `uv sync` 以降のステップはキャッシュが効く。

#### コンテナの実行

`docker-compose run` でコンテナを起動する。コンテナは `entrypoint.sh` により以下の手順で初期化される。

1. TUN デバイスの確認・作成
2. NordVPN デーモンの起動と待機
3. ネットワーク診断（疎通確認）
4. NordVPN 設定（OpenVPN TCP モード、ファイアウォール無効化）
5. アプリケーション（`python3 -m jvstable.cli.scrape`）の実行

```bash
# 日次（デフォルト: ±3日の未取得分）
docker-compose run --rm scraper

# 初回バックフィル（全未取得分）
docker-compose run --rm -e SCRAPE_SETUP=1 scraper

# 特定のソースのみ実行
docker-compose run --rm -e SCRAPE_SOURCE=netkeiba scraper
```

#### コンテナの設定

`docker-compose.yml` の `scraper` サービスには以下の設定が含まれている。

| 設定 | 値 | 理由 |
|------|-----|------|
| `cap_add` | `NET_ADMIN`, `NET_RAW`, `SYS_MODULE` | NordVPN が iptables・TUN デバイスを操作するため |
| `sysctls` | `net.ipv6.conf.all.disable_ipv6=0` | NordVPN の IPv6 対応 |
| `devices` | `/dev/net/tun` | VPN トンネルデバイス |
| `restart` | `no` | ワンショット実行（タスクスケジューラから起動） |

ボリュームマウントにより、ログとセッションファイルがホスト側に永続化される。

```text
./logs      → /app/logs       （実行ログ）
./sessions  → /app/sessions   （セッションファイル）
```

### 2.3 NAS タスクスケジューラでの定期実行（日次）

スクレイピングコンテナは Synology NAS 上で動作するため、**DSM のタスクスケジューラ**で定期実行する。Windows タスクスケジューラではない点に注意すること。

NAS タスクスケジューラで実行する場合は**日次モード（デフォルト）**となり、±3 日間の未取得分のみを対象とする（`load-data` のデフォルト範囲と一致）。初回バックフィルは `SCRAPE_SETUP=1` を付けて手動実行すること。

#### DSM での設定手順

1. DSM にログイン → 「コントロールパネル」→「タスクスケジューラ」
2. 「作成」→「予約タスク」→「ユーザー指定のスクリプト」
3. 以下を設定する

| タブ | 項目 | 設定値 |
|------|------|--------|
| 全般 | タスク名 | `jvstable-scraper` |
| 全般 | ユーザー | `root` |
| スケジュール | 実行日 | 毎日 |
| スケジュール | 時刻 | 21:00（`load-data` 完了後を想定） |
| タスク設定 | スクリプト | 下記参照 |

#### スクリプト

```bash
cd /volume1/docker/jvstable
docker-compose run --rm scraper >> /volume1/docker/jvstable/logs/scraper-cron.log 2>&1
```

**パスは NAS の環境に合わせて変更すること。** `docker-compose.yml` と `.env` が配置されているディレクトリを指定する。

#### 時刻の考え方

| タスク | 実行場所 | 時刻 | 説明 |
|--------|---------|------|------|
| `load-data` | Windows | 20:25 | JV-Link から当日データを取り込み |
| `scraper` | NAS | 21:00 | DB の未取得分を検出してスクレイピング |

`load-data` が新しいレースデータを PostgreSQL に書き込んだ後にスクレイピングが動くことで、当日分のデータが補完対象に含まれる。

### 2.4 CLI オプション一覧

| オプション | 説明 | 既定値 |
|-----------|------|--------|
| `--source` | 対象サイト（`all` / `netkeiba` / `keibabook`） | `all` |
| `--rate-limit` | リクエスト間の待機秒数（±50% のランダムジッター付き） | `2.0` |
| `--skip-vpn` | VPN 接続をスキップ（ローカル開発時に使用） | `false` |
| `--no-headless` | ブラウザを表示する（目視確認用） | `false`（ヘッドレス） |
| `--session-dir DIR` | セッション保存先ディレクトリ | 環境変数 `BROWSER_STORAGE_STATE_DIR` |
| `--date YYYY-MM-DD` | 指定日のデータを取得する（省略時は DB の未取得分を自動検出） | なし（自動検出） |
| `--race-id RACE_ID` | 指定レース（12桁）の談話を取得する。`--source keibabook` と併用推奨 | なし |
| `--setup` | 全期間を対象とする（初回バックフィル用） | `false`（±3日のみ） |
| `--force` / `--no-force` | 既取得分も含めて再取得し上書きする（既定: **有効**）。`--no-force` で未取得分のみに限定 | `true`（強制上書き） |
| `--log-file PATH` | ログ出力先ファイル | なし |

**取得対象の優先順位**: `--race-id` > `--date` > 自動検出（`--setup` / `--no-force` の有無で対象範囲が変わる）。

**デフォルト動作（強制上書き）**: スクレイピングデータは外部サイト側で更新されることがあるため、デフォルトで強制上書きモード（`--force`）が有効である。対象範囲内の全レースを再取得し、最新の値で上書きする。DB 書き込みは UPSERT/UPDATE であるため、再取得は安全である。`--no-force` を指定すると旧来の「未取得分のみ」動作に戻る。Docker 環境では環境変数 `SCRAPE_NO_FORCE=1` で無効化できる。

### 2.5 使用例

#### ローカル実行

ローカル環境では `--skip-vpn` で VPN をスキップし、`--no-headless` でブラウザを表示して目視確認できる。`--session-dir` でセッションを永続化すると再ログインを省略できる。

```powershell
# 日次更新（±3日、強制上書き有効 — デフォルト）
uv run jvstable scrape --skip-vpn --session-dir ./sessions

# 初回バックフィル（全期間）
uv run jvstable scrape --setup --skip-vpn --session-dir ./sessions

# 指定日のレース名を取得（netkeiba のみ、ブラウザ表示）
uv run jvstable scrape --source netkeiba --date 2021-06-12 --skip-vpn --no-headless

# 競馬ブック：特定レースの談話を取得
uv run jvstable scrape --source keibabook --race-id 202101010101 --skip-vpn --no-headless --session-dir ./sessions

# 競馬ブック：指定日の全レースの談話を取得
uv run jvstable scrape --source keibabook --date 2021-02-13 --skip-vpn --no-headless --session-dir ./sessions

# 未取得分のみ（リクエスト数を抑えたい場合）
uv run jvstable scrape --no-force --skip-vpn --session-dir ./sessions

# 全期間の未取得分のみ
uv run jvstable scrape --setup --no-force --skip-vpn --session-dir ./sessions
```

#### Docker コンテナ実行

Docker 環境では環境変数で動作モードを制御する。CLI オプションとの対応は以下の通りである。

| CLI オプション | 環境変数 |
|---------------|---------|
| `--setup` | `SCRAPE_SETUP=1` |
| `--no-force` | `SCRAPE_NO_FORCE=1` |
| `--source` | `SCRAPE_SOURCE=netkeiba` 等 |

```bash
# 日次更新（±3日、強制上書き有効 — デフォルト）
docker-compose run --rm scraper

# 初回バックフィル（全期間）
docker-compose run --rm -e SCRAPE_SETUP=1 scraper

# 特定のソースのみ実行
docker-compose run --rm -e SCRAPE_SOURCE=netkeiba scraper

# 未取得分のみ（リクエスト数を抑えたい場合）
docker-compose run --rm -e SCRAPE_NO_FORCE=1 scraper

# 全期間の未取得分のみ
docker-compose run --rm -e SCRAPE_SETUP=1 -e SCRAPE_NO_FORCE=1 scraper
```

---

## 3. セッション永続化

### 3.1 概要

Playwright の `storage_state` 機能を使用し、Cookie/LocalStorage をファイルに保存する。次回起動時に復元することで、ログイン済みセッションを再利用する。

セッションファイルはサイトごとに独立して管理される。

```text
初回:
  {site}.json なし → フォームログイン → {site}.json 保存

2回目以降:
  {site}.json あり → Cookie 復元 → セッション有効性チェック
    → 有効: ログインスキップ（高速）
    → 無効: フォームログイン → {site}.json 再保存
```

### 3.2 設定

| 設定方法 | 説明 |
|---------|------|
| CLI 引数 | `--session-dir ./sessions` |
| 環境変数 | `BROWSER_STORAGE_STATE_DIR=./sessions` |
| Docker | `docker-compose.yml` で `/app/sessions` に自動設定 |

セッションファイルはサイトごとに分離される。これは各サイトで異なるブラウザプロファイル（UA・viewport 等）を使用するためである。

```text
./sessions/
  netkeiba.json    ← netkeiba 用 Cookie/LocalStorage
  keibabook.json   ← 競馬ブック用 Cookie/LocalStorage
```

これらのファイルには Cookie が含まれるため `.gitignore` に追加済みである。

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

## 4. 対象サイトと URL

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
| 厩舎の話（談話） | `https://s.keibabook.co.jp/cyuou/danwa/0/{race_id}` |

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
SCRAPE_METRICS {"source": "netkeiba", "fetched": 100, "errors": 2, "elapsed_sec": 45.3}
```

---

## 6. 監視

### 6.1 監視項目

| 項目 | アラート条件 |
|------|-------------|
| エラー率 | 10% 以上でアラート |
| 取得件数 | 期待値の 80% 未満でアラート |
| 実行時間 | 閾値超過でアラート |

---

## 7. 環境変数

| 環境変数 | 説明 | 既定値 |
|---------|------|--------|
| `BROWSER_HEADLESS` | ヘッドレスモード（`true` / `false`） | `true` |
| `BROWSER_SLOW_MO` | ブラウザ操作の遅延（ミリ秒、デバッグ用） | `0` |
| `BROWSER_STORAGE_STATE_DIR` | セッション保存先ディレクトリ | なし |
| `NETKEIBA_USERNAME` | netkeiba ログイン ID | （必須） |
| `NETKEIBA_PASSWORD` | netkeiba パスワード | （必須） |
| `KEIBABOOK_USERNAME` | 競馬ブック ログイン ID | （必須） |
| `KEIBABOOK_PASSWORD` | 競馬ブック パスワード | （必須） |
| `SCRAPE_SOURCE` | 対象サイト（Docker 用） | `all` |
| `SCRAPE_RATE_LIMIT_SEC` | レート制限秒数（Docker 用） | `2` |
| `SCRAPE_SETUP` | `1` / `true` で全期間を対象とする（Docker 用、初回バックフィル） | なし（±3日） |
| `SCRAPE_NO_FORCE` | `1` / `true` で未取得分のみに限定する（Docker 用）。デフォルトは強制上書き | なし（強制上書き） |
| `SCRAPE_VPN_ROTATE_INTERVAL` | VPN サーバーをローテーションするラウンド間隔（ラウンドロビンのラウンド数）。`0` でローテーション無効 | `20` |

---

## 8. 関連ドキュメント

- 概要: [01-scraping-overview.md](01-scraping-overview.md)
- アーキテクチャ: [02-scraping-architecture.md](02-scraping-architecture.md)
- NordVPN Docker: [04-nordvpn-docker.md](04-nordvpn-docker.md)
- CLI コマンド一覧: [../operations/02-commands.md](../operations/02-commands.md)
- 起動方式・自動化: [../operations/07-startup-automation.md](../operations/07-startup-automation.md)
