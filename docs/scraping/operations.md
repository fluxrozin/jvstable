# スクレイピング運用

スクレイピングの実行方法、CLI オプション、セッション管理、Docker 設定、ログを定義する。

---

## 1. 実行タイミングと役割分担

### 1.1 実行モード

`--start-date` / `--end-date` で対象範囲を指定する。省略時は ±3 日間がデフォルトである。

| モード                 | オプション                        | 対象範囲                        | 用途                               |
| ---------------------- | --------------------------------- | ------------------------------- | ---------------------------------- |
| **日次**（デフォルト） | なし                              | ±3 日間の全レース（強制上書き） | 日次更新（NAS タスクスケジューラ） |
| **日次（未取得のみ）** | `--no-force`                      | ±3 日間の未取得分のみ           | リクエスト数を抑えたい場合         |
| **バックフィル**       | `--start-date ... --end-date ...` | 指定範囲の全レース              | 手動実行                           |

### 1.2 メイン処理との分離

- スクレイピングは `load-data` とは**別プロセス**で実行する
- メイン処理（JV-Link からの取得）に影響を与えない
- **実行環境**: Docker コンテナ（本番）またはローカル環境（開発）

---

## 2. CLI オプション

`uv run jvstable scrape` で実行する。オプションは `src/jvstable/cli/__init__.py` の `scrape_parser` で定義されている。

| オプション      | 型           | 既定値                                                     | 説明                                                                   |
| --------------- | ------------ | ---------------------------------------------------------- | ---------------------------------------------------------------------- |
| `--source`      | `choices`    | `all`（環境変数 `SCRAPE_SOURCE` で上書き可）               | 対象サイト: `all`, `netkeiba`, `keibabook`, `nishida`                  |
| `--start-date`  | `str`        | `None`（省略時は実行日の 3 日前）                          | 開始日（YYYY-MM-DD 形式）                                              |
| `--end-date`    | `str`        | `None`（省略時は実行日の 3 日後）                          | 終了日（YYYY-MM-DD 形式）                                              |
| `--no-force`    | `store_true` | `false`（強制上書き）                                      | 未取得分のみ対象とする（判定条件はソースごとに異なる）                 |
| `--skip-vpn`    | `store_true` | `false`（VPN 接続）                                        | VPN 接続をスキップする（ローカル開発時向け）                           |
| `--no-resume`   | `store_true` | `false`（自動リカバリ有効）                                | 起動時の自動リカバリを無効化し、既存チェックポイントを削除して開始する |
| `--no-headless` | `store_true` | `false`（ヘッドレス）                                      | ブラウザを表示する（目視確認用）                                       |
| `--log-file`    | `str`        | `logs/scrape.log`（環境変数 `SCRAPE_LOG_FILE` で上書き可） | ログ出力先ファイルパス                                                 |

**デフォルト動作（強制上書き）**: スクレイピングデータは外部サイト側で更新されることがあるため、デフォルトで強制上書きモードが有効である。対象範囲内の全レースを再取得し、最新の値で上書きする。DB 書き込みは UPSERT/UPDATE であるため、再取得は安全である。`--no-force` を指定すると未取得分のみに切り替わる。

**`--no-force` の判定条件**:

この節を `--no-force` 判定仕様の正本とする。

- `netkeiba` のコメント・調教: `race_entries_extra.nk_stable_comment` が未取得の馬を含むレースを対象とする
- `keibabook` の談話・調教: `race_entries_extra` の `kb_discourse_evaluation` / `kb_stable_comment` / `kb_training_brief` / `kb_training_analysis` の必須4項目が未取得の馬を含むレースを対象とする
- `nishida`: `race_entries.post_speed_figure_nishida` が未取得の馬を含むレースを対象とする

**チェックポイントの扱い**: 既定では `data/scrape` に残っている JSONL を起動時に自動リカバリ（Step 0）する。`--no-resume` を指定すると起動時に既存チェックポイントを削除して新規開始する。未反映データは破棄されるため、バッチで意図的に捨てたい場合のみ使用する。

---

## 3. 環境変数

`cli/scrape.py` の `scrape()` 関数および `main()` 関数で参照される環境変数を以下に示す。

| 環境変数                            | 説明                                                                  | 既定値                  |
| ----------------------------------- | --------------------------------------------------------------------- | ----------------------- |
| `SCRAPE_SOURCE`                     | 対象サイト（`all` / `netkeiba` / `keibabook` / `nishida`）            | `all`                   |
| `SCRAPE_START_DATE`                 | 開始日（YYYY-MM-DD）。Docker 環境で日付を指定する場合に使用           | なし（±3 日）           |
| `SCRAPE_END_DATE`                   | 終了日（YYYY-MM-DD）                                                  | なし（±3 日）           |
| `SCRAPE_NO_FORCE`                   | `1` / `true` / `yes` で未取得分のみに限定する                         | なし（強制上書き）      |
| `SCRAPE_RATE_LIMIT_SEC`             | レート制限秒数（ランダムジッターの基本値）                            | `2`                     |
| `SCRAPE_SKIP_VPN`                   | `1` / `true` / `yes` で VPN 接続をスキップする                        | なし（VPN 接続）        |
| `SCRAPE_ENABLE_PERIODIC_FLUSH`      | `1` / `true` / `yes` で定期フラッシュ（+ VPN ローテーション）を有効化 | `1`                     |
| `SCRAPE_FLUSH_INTERVAL_SECS`        | 定期フラッシュの間隔（秒）                                            | `600`                   |
| `SCRAPE_MAX_CONCURRENT_NETKEIBA`    | netkeiba のサイト内同時リクエスト数                                   | `3`                     |
| `SCRAPE_MAX_CONCURRENT_KEIBABOOK`   | keibabook のサイト内同時リクエスト数                                  | `2`                     |
| `SCRAPE_MAX_CONCURRENT_NISHIDA`     | nishida のサイト内同時リクエスト数                                    | `3`                     |
| `SCRAPE_MAX_CONCURRENT_LAST_WORKER` | 最後の 1 ワーカー時の同時実行数上限（内部上限は `8`）                 | `4`                     |
| `SCRAPE_LOG_FILE`                   | ログ出力先ファイルパス                                                | `logs/scrape.log`       |
| `BROWSER_HEADLESS`                  | ヘッドレスモード（`true` / `false`）                                  | `true`                  |
| `BROWSER_SLOW_MO`                   | ブラウザ操作の遅延（ミリ秒、デバッグ用）                              | `0`                     |
| `BROWSER_STORAGE_STATE_DIR`         | セッション保存先ディレクトリ                                          | なし                    |
| `NETKEIBA_USERNAME`                 | netkeiba ログイン ID                                                  | （必須）                |
| `NETKEIBA_PASSWORD`                 | netkeiba パスワード                                                   | （必須）                |
| `KEIBABOOK_USERNAME`                | 競馬ブック ログイン ID                                                | （必須）                |
| `KEIBABOOK_PASSWORD`                | 競馬ブック パスワード                                                 | （必須）                |
| `NORDVPN_TOKEN`                     | NordVPN アクセストークン                                              | （Docker 実行時は必須） |

`SCRAPE_NO_RESUME=1` を設定すると、`--no-resume` と同様に起動時の自動リカバリを無効化し、既存チェックポイントを削除して開始する。

既定ログ（`logs/scrape.log`）を使用する場合、実行開始時に既存ファイルは `logs/archive/` へタイムスタンプ付き（`scrape_YYYYMMDD_HHMMSS_PID.log`）で自動退避される。

---

## 4. 実行方法

### 4.1 ローカル実行（開発・デバッグ）

ローカル環境で VPN なし・ブラウザ表示ありで実行できる。ログインフォームの挙動を目視確認しながら作り込む際に使用する。

**前提**: `v_race_external_ids` ビューが DB に作成済みであること。未作成の場合は起動に失敗する。`uv run jvstable apply-views` で作成できる。

**初回のみ**: Playwright の Chromium をインストールする必要がある。

```powershell
uv run playwright install chromium
```

```powershell
# 全サイト（VPN スキップ + ブラウザ表示）
uv run jvstable scrape --skip-vpn --no-headless

# netkeiba のみ
uv run jvstable scrape --source netkeiba --skip-vpn --no-headless

# 競馬ブックのみ
uv run jvstable scrape --source keibabook --skip-vpn --no-headless

# 西田式のみ
uv run jvstable scrape --source nishida --skip-vpn --no-headless

# 日付範囲を指定
uv run jvstable scrape --skip-vpn --start-date 2021-06-01 --end-date 2021-06-30

# 未取得分のみ
uv run jvstable scrape --skip-vpn --no-force

# 既存チェックポイントを破棄して新規開始（未反映データは破棄）
uv run jvstable scrape --skip-vpn --no-resume

# バックフィル（広い範囲を指定）
uv run jvstable scrape --skip-vpn --start-date 2020-01-01 --end-date 2024-12-31
```

セッション保存先は環境変数で設定する。`--skip-vpn` は環境変数 `SCRAPE_SKIP_VPN=1`、`--no-resume` は `SCRAPE_NO_RESUME=1` でも有効化できる（Docker 環境向け）。

```powershell
$env:BROWSER_STORAGE_STATE_DIR = "./sessions"
uv run jvstable scrape --source netkeiba --skip-vpn --no-headless
```

### 4.2 Docker コンテナでの実行（本番）

NordVPN 経由でスクレイピングを実行する。Docker 環境では `python -m jvstable.cli.scrape` がエントリーポイントとなり、環境変数で動作モードを制御する。

#### 前提条件

- Docker および Docker Compose がインストール済みであること
- `.env` ファイルに必要な環境変数が設定済みであること

#### イメージのビルド

```bash
docker-compose build scraper
```

ビルドの主な処理内容（`Dockerfile.scraper`）:

1. **ベースイメージ**: `ubuntu:24.04`
2. **NordVPN CLI** のインストール（iptables を legacy モードに切り替え）
3. **Playwright 依存ライブラリ**（libnss3, libgbm1 等）のインストール
4. **uv** のインストール（astral-sh 公式イメージからコピー）
5. **Python 依存関係** のインストール（`uv sync --no-dev`）
6. **Playwright Chromium** のインストール

#### コンテナの実行

```bash
# 日次（デフォルト: ±3日、強制上書き）
docker-compose run --rm scraper

# ソースを指定
docker-compose run --rm -e SCRAPE_SOURCE=netkeiba scraper
docker-compose run --rm -e SCRAPE_SOURCE=keibabook scraper
docker-compose run --rm -e SCRAPE_SOURCE=nishida scraper

# 日付範囲を指定
docker-compose run --rm \
  -e SCRAPE_START_DATE=2025-02-15 \
  -e SCRAPE_END_DATE=2025-02-15 \
  scraper

# バックフィル + 未取得分のみ
docker-compose run --rm \
  -e SCRAPE_START_DATE=2020-01-01 \
  -e SCRAPE_END_DATE=2024-12-31 \
  -e SCRAPE_NO_FORCE=1 \
  scraper

# レート制限を変更
docker-compose run --rm -e SCRAPE_RATE_LIMIT_SEC=3 scraper

# VPN なし（テスト用）
docker-compose run --rm -e SCRAPE_SKIP_VPN=1 scraper

# 起動時リカバリを無効化して開始（引数で指定）
docker-compose run --rm scraper --no-resume

# 起動時リカバリを無効化して開始（環境変数で指定）
docker-compose run --rm -e SCRAPE_NO_RESUME=1 scraper
```

#### コンテナの設定

`docker-compose.yml` の `scraper` サービスの主要設定:

| 設定               | 値                                   | 理由                                            |
| ------------------ | ------------------------------------ | ----------------------------------------------- |
| `build.dockerfile` | `Dockerfile.scraper`                 | スクレイピング専用イメージ                      |
| `cap_add`          | `NET_ADMIN`, `NET_RAW`, `SYS_MODULE` | NordVPN が iptables・TUN デバイスを操作するため |
| `sysctls`          | `net.ipv6.conf.all.disable_ipv6=0`   | NordVPN の IPv6 対応                            |
| `devices`          | `/dev/net/tun`                       | VPN トンネルデバイス                            |
| `restart`          | `no`                                 | ワンショット実行                                |
| `env_file`         | `.env`                               | 環境変数の読み込み                              |

**コンテナ内の環境変数上書き**:

| 変数                        | 値              | 理由                        |
| --------------------------- | --------------- | --------------------------- |
| `DB_HOST`                   | `db`            | Docker 内部ネットワーク向け |
| `DB_PORT`                   | `5432`          | Docker 内部ネットワーク向け |
| `BROWSER_STORAGE_STATE_DIR` | `/app/sessions` | コンテナ内パスに固定        |

#### ボリュームマウント

```text
./logs      → /app/logs         （実行ログ）
./sessions  → /app/sessions     （セッションファイル）
./scrapes   → /app/data/scrape  （JSONL チェックポイント）
```

`./scrapes` のマウントにより、コンテナが異常終了してもチェックポイント JSONL が保持される。既定では次回実行時の自動リカバリ（Step 0）が残データを DB にフラッシュする。`--no-resume` 指定時は起動時に既存チェックポイントを削除して新規開始する。

#### 開発時の追加設定

既定では `docker-compose.yml` のみを使用する。開発時に追加設定が必要な場合は、`docker compose -f docker-compose.yml -f <任意の override ファイル> ...` で明示的に上書きする。

### 4.3 NAS タスクスケジューラでの定期実行

スクレイピングコンテナは Synology NAS 上で動作するため、**DSM のタスクスケジューラ**で定期実行する。Windows タスクスケジューラではない点に注意すること。

| タスク      | 実行場所 | 時刻  | 説明                                  |
| ----------- | -------- | ----- | ------------------------------------- |
| `load-data` | Windows  | 20:25 | JV-Link から当日データを取り込み      |
| `scraper`   | NAS      | 21:50 | DB の未取得分を検出してスクレイピング |

```bash
# DSM タスクスケジューラに登録するスクリプト
cd /volume1/docker/jvstable
docker-compose run --rm scraper >> /volume1/docker/jvstable/logs/scraper-cron.log 2>&1
```

---

## 5. セッション永続化

### 5.1 概要

Playwright の `storage_state` 機能を使用し、Cookie / LocalStorage をファイルに保存する。次回起動時に復元することで、ログイン済みセッションを再利用する。

```text
初回:
  {site}.json なし → フォームログイン → {site}.json 保存

2回目以降:
  {site}.json あり → Cookie 復元 → セッション有効性チェック
    → 有効: ログインスキップ（高速）
    → 無効: フォームログイン → {site}.json 再保存
```

### 5.2 設定

| 設定方法 | 説明                                               |
| -------- | -------------------------------------------------- |
| 環境変数 | `BROWSER_STORAGE_STATE_DIR=./sessions`             |
| Docker   | `docker-compose.yml` で `/app/sessions` に自動設定 |

セッションファイルはサイトごとに分離される。各サイトで異なるブラウザプロファイル（UA・viewport 等）を使用するためである。

```text
./sessions/
  netkeiba.json    ← netkeiba 用 Cookie/LocalStorage
  keibabook.json   ← 競馬ブック用 Cookie/LocalStorage
```

これらのファイルには Cookie が含まれるため `.gitignore` に追加済みである。

### 5.3 セッション有効性チェック

| サイト     | チェック方法                                                          | タイムアウト |
| ---------- | --------------------------------------------------------------------- | ------------ |
| netkeiba   | `www.netkeiba.com` にアクセスし、ログアウトリンクの存在を確認         | 15秒         |
| 競馬ブック | `s.keibabook.co.jp/mypage/top` にアクセスし、リダイレクトがないか確認 | 15秒         |

セッションが無効な場合は通常のフォームログインにフォールバックする。

### 5.4 ログアウト抑制

セッション永続化が有効な場合、スクレイパー終了時にログアウトを行わない。ログアウトするとサーバー側でセッションが無効化され、次回起動時に再ログインが必要になるためである。

---

## 6. ログ

### 6.1 ログレベル

| レベル  | 内容                                   |
| ------- | -------------------------------------- |
| INFO    | 取得開始・完了・件数・セッション状態   |
| WARNING | リトライ発生・ログイン失敗（スキップ） |
| ERROR   | 取得失敗・パースエラー                 |
| DEBUG   | セッション検証結果・ブラウザ操作詳細   |

### 6.2 セッション関連のログ例

```text
# 保存済みセッションでログイン成功
INFO - 保存済みセッションを読み込み: ./sessions/netkeiba.json
INFO - 保存済みセッションでnetkeibaにログイン済み

# セッション無効で再ログイン
DEBUG - セッション検証中にエラー（無視して通常ログインへ）
INFO - netkeibaにログイン中...
INFO - netkeibaログイン成功（セッション保存済み）

# セッション永続化でログアウトスキップ
INFO - セッション永続化有効: ログアウトをスキップ
INFO - セッション状態を保存: ./sessions/netkeiba.json
```

### 6.3 fetch メトリクスログ

スクレイピング開始時に `run_id` を発行し、fetch 単位ログと集計ログの両方に出力する。定期フラッシュ時は中間集計（`[metrics][progress]`）、最終フラッシュ後は最終集計（`[metrics][final]`）を出力する。

```text
# fetch 単位ログ
INFO - [fetch][keibabook/danwa] run_id=20260226... status=ok url=... fetched=12件 累計=120件 elapsed_ms=842
INFO - [fetch][nishida/speed] run_id=20260226... status=zero url=... fetched=0件 累計=88件 elapsed_ms=513
INFO - [fetch][netkeiba/comments] run_id=20260226... status=error:TimeoutError url=... fetched=0件 累計=54件 elapsed_ms=30001

# 中間集計（定期フラッシュ時）
INFO - [metrics][progress] run_id=20260226... scope=site name=netkeiba ok=120 zero=8 error=3 other=0 total=131 error_rate=2.29% zero_rate=6.11%

# 最終集計（最終フラッシュ後）
INFO - [metrics][final] run_id=20260226... scope=category name=keibabook/danwa ok=40 zero=2 error=1 other=0 total=43 error_rate=2.33% zero_rate=4.65%
```

`status=zero` は「取得件数 0 件」を示すステータスであり、失敗（`error:*`）とは区別して集計する。

### 6.4 データ未提供の判定（リダイレクト）

対象 URL へアクセスした結果、最終到達 URL が要求 URL と異なる場合は、データ未提供として扱う。これは「存在しないレース」「提供対象外ページ」「エラーページ」へ自動遷移されるケースを取得失敗と区別するためである。

- 判定タイミング: `goto_with_retry()` 直後
- 判定方法: 要求 URL と最終 URL を比較し、不一致なら未提供と判定
- 比較時の正規化: スキーム/ホストの大小文字、末尾 `/`、`#fragment` の差分は無視
- 動作: その fetch は空配列を返し、`status=zero` として集計する

```text
INFO - 厩舎コメントページがリダイレクトされたため未提供として扱う:
       race_id=202602100511, requested=https://race.netkeiba.com/race/comment.html?race_id=...,
       actual=https://race.netkeiba.com/error/not_available.html
```

---

## 7. 関連ドキュメント

- 概要: [README.md](README.md)
- アーキテクチャ: [architecture.md](architecture.md)
- NordVPN Docker: [nordvpn.md](nordvpn.md)
- CLI コマンド一覧: [../operations/commands.md](../operations/commands.md)
- Docker 構成: [../operations/docker.md](../operations/docker.md)
- 自動化: [../operations/automation.md](../operations/automation.md)
