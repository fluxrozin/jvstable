# スクレイピング アーキテクチャ

スクレイピング機能のアーキテクチャ設計とモジュール構成を定義する。

---

## 1. 設計方針

### 1.1 基本方針

**スクレイピング専用 Docker コンテナを分離し、JV-Link 処理とは独立して実行する。**

| 処理           | 実行環境        | Python                                  | 理由                            |
| -------------- | --------------- | --------------------------------------- | ------------------------------- |
| JV-Link 処理   | Windows ホスト  | 64bit（C# ブリッジが 32bit COM を処理） | JV-Link は 32bit 専用 COM       |
| スクレイピング | Docker コンテナ | 64bit                                   | Playwright 最適化、NordVPN 対応 |

### 1.2 分離の理由

1. **責務の分離** — JV-Link 処理は Windows ホスト、スクレイピングは Docker コンテナで独立実行
2. **Fail-Soft 設計** — スクレイピングの失敗がメイン処理（`load-data`）に影響しない
3. **環境分離** — NordVPN や Playwright の依存関係を Windows ホストから隔離

---

## 2. システム構成

### 2.1 全体構成図

```text
┌─────────────────────────────────────────────────────────┐
│  Windows Host                                           │
│                                                         │
│  ┌──────────────────────────────────────────────────┐  │
│  │ JV-Link処理 (Python + C#ブリッジ)                 │  │
│  │ - load-data (ETL)                                │  │
│  │ - realtime (リアルタイム取得)                    │  │
│  │ - admin-ui (管理UI)                              │  │
│  │ - スケジュール: Windows タスクスケジューラ       │  │
│  └──────────────────────────────────────────────────┘  │
│           │                                             │
│           │ ネットワーク経由で PostgreSQL に接続        │
│           ▼                                             │
┌─────────────────────────────────────────────────────────┐
│  Synology NAS (DSM 7.x)                                │
│                                                         │
│  ┌──────────────────────────────────────────────────┐  │
│  │ PostgreSQL (Docker Container)                    │  │
│  │ - ポート: 5432                                    │  │
│  │ - ボリューム: /volume1/docker/jvstable/pgdata    │  │
│  └──────────────────────────────────────────────────┘  │
│           ▲                                             │
│           │ Docker ネットワーク経由で接続               │
│           │                                             │
│  ┌──────────────────────────────────────────────────┐  │
│  │ スクレイピング (Docker Container)                │  │
│  │ - 64bit Python                                   │  │
│  │ - Playwright + Stealth                           │  │
│  │ - NordVPN (OpenVPN TCP)                          │  │
│  │ - スケジュール: DSM タスクスケジューラ           │  │
│  └──────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────┘
```

### 2.2 データフロー

```text
1. JV-Link処理（Windowsホスト）
   └─> PostgreSQLにレースデータを書き込み

2. スクレイピング（Dockerコンテナ）
   └─> PostgreSQLからレースID等を読み取り（v_race_external_ids）
   └─> Webサイトからデータを取得
   └─> JSONL チェックポイントに逐次書き出し
   └─> 定期フラッシュ / 最終フラッシュで DB に書き込み

3. データ利用
   └─> JV-Link処理・スクレイピングの両方のデータを参照可能
```

### 2.3 NAS 環境での CPU 制御

Synology NAS 環境では、Docker の `cpus`（NanoCPUs/CFS）制限がカーネル・cgroup 構成により利用できない場合がある。そのため、スクレイピングコンテナの CPU 制御は `cpuset` を採用する。

- `docker-compose.yml` の `scraper` に `cpuset: "0"` を設定し、使用 CPU コアを固定する
- 細かな負荷制御は `SCRAPE_RATE_LIMIT_SEC` と `SCRAPE_MAX_CONCURRENT_*` で調整する
- `cpus` / `--cpus` は環境依存エラーが発生する場合があるため、標準運用では使用しない

---

## 3. モジュール構成

実装は `src/jvstable/scraping/` に配置されている。

```text
src/jvstable/
├── scraping/
│   ├── __init__.py           # モジュールエクスポート
│   ├── browser.py            # Playwright ブラウザ管理（Stealth, セッション永続化）
│   ├── vpn.py                # NordVPN 接続管理（NordVPNManager）
│   ├── profiles.py           # サイト別ブラウザプロファイル（UA ローテーション）
│   ├── checkpoint.py         # JSONL チェックポイント管理（ScrapeCheckpoint）
│   └── sites/
│       ├── __init__.py       # サイトスクレイパーのエクスポート
│       ├── netkeiba.py       # netkeiba スクレイパー（レース名）
│       ├── keibabook.py      # 競馬ブック スクレイパー（談話・調教）
│       └── nishida.py        # 西田式スピード指数スクレイパー
└── cli/
    └── scrape.py             # CLI エントリーポイント・DB 書き込みロジック
```

各モジュールの役割:

| モジュール           | クラス / 関数                      | 役割                                                |
| -------------------- | ---------------------------------- | --------------------------------------------------- |
| `browser.py`         | `BrowserManager`, `BrowserConfig`  | Playwright ブラウザの起動・停止・セッション管理     |
| `vpn.py`             | `NordVPNManager`, `VPNStatus`      | NordVPN CLI のラップ（接続・切断・ローテーション）  |
| `profiles.py`        | `SiteProfile`, `DeviceFingerprint` | サイト別 UA・viewport・Referrer プロファイル        |
| `checkpoint.py`      | `ScrapeCheckpoint`                 | JSONL ファイルへの逐次書き出しと DB フラッシュ      |
| `sites/netkeiba.py`  | `NetkeibaScraper`                  | netkeiba からレース名・厩舎コメント・調教評価を取得 |
| `sites/keibabook.py` | `KeibabookScraper`                 | 競馬ブックから談話・調教をスクレイピング            |
| `sites/nishida.py`   | `NishidaScraper`                   | 西田式スピード指数をスクレイピング                  |

---

## 4. サイト別ブラウザプロファイル

対象サイトの性質（PC / スマホ）に合わせて、ブラウザコンテキストの設定を最適化する。実装は `profiles.py` の `SiteProfile` データクラスである。

### 4.1 プリセットプロファイル

| プロファイル        | サイト     | デバイス種別 | 指紋プール                            |
| ------------------- | ---------- | ------------ | ------------------------------------- |
| `NETKEIBA_PROFILE`  | netkeiba   | デスクトップ | 6 種（Chrome, Edge, Safari, Firefox） |
| `KEIBABOOK_PROFILE` | 競馬ブック | モバイル     | 6 種（iPhone, Pixel, Galaxy）         |
| `NISHIDA_PROFILE`   | 西田式     | デスクトップ | 6 種（Chrome, Edge, Safari, Firefox） |

プロファイルは `get_profile(site_name)` で取得し、`apply_profile_to_config()` で `BrowserConfig` に適用する。

### 4.2 サイト別設定の比較

| 項目                  | netkeiba / nishida（PC サイト）                     | 競馬ブック（スマホサイト）                     |
| --------------------- | --------------------------------------------------- | ---------------------------------------------- |
| User-Agent            | Chrome / Edge / Safari / Firefox（Windows / macOS） | Mobile Safari（iOS）/ Mobile Chrome（Android） |
| Viewport              | 1920x1080, 1366x768, 1536x864, 1440x900             | 393x852, 390x844, 412x915, 360x780             |
| `is_mobile`           | `false`                                             | `true`                                         |
| `has_touch`           | `false`                                             | `true`                                         |
| `device_scale_factor` | `1.0`                                               | `2.625` 〜 `3.0`                               |

起動ごとにプールからランダムに 1 つ選択し、セッション中は固定する。

### 4.3 Referrer 偽装

Referrer ヘッダーを偽装し、自然なユーザー遷移パターンを再現する。

| 種別                    | 用途                             | 設定値（プールからランダム選択）                   |
| ----------------------- | -------------------------------- | -------------------------------------------------- |
| **エントリー Referrer** | 初回アクセス（ログインページ等） | `google.com`, `google.co.jp`, `search.yahoo.co.jp` |
| **サイト内 Referrer**   | データ取得ページへの遷移         | サイトのトップページ URL                           |

エントリー Referrer は `SiteProfile.entry_referrers` プールから起動時にランダム選択し、ブラウザコンテキストの `extra_http_headers["Referer"]` に設定する。サイト内 Referrer は `SiteProfile.internal_referrer` に定義し、`page.goto(referer=...)` で明示的に設定する。

---

## 5. JSONL チェックポイント機構

実装は `checkpoint.py` の `ScrapeCheckpoint` クラスである。

### 5.1 概要

スクレイピング中にデータを JSONL ファイルへ逐次書き出し、定期フラッシュ（または最終フラッシュ）でまとめて DB に読み込む。プロセス異常終了時でも書き込み済みデータを保持し、データ喪失を防止する。JV-Link のダンプモード（`data/dump/` に JSONL 書き出し → Python が読み込み）と同じパターンである。

### 5.2 JSONL ファイル

チェックポイントディレクトリ（既定: `data/scrape/`）に以下のファイルを生成する。

| ファイル名           | 内容                  | 対応メソッド                                    |
| -------------------- | --------------------- | ----------------------------------------------- |
| `race_names.jsonl`   | netkeiba レース名     | `append_race_names()` / `load_race_names()`     |
| `danwa.jsonl`        | 競馬ブック談話        | `append_danwa()` / `load_danwa()`               |
| `training.jsonl`     | 競馬ブック調教        | `append_training()` / `load_training()`         |
| `speed_figure.jsonl` | 西田式スピード指数    | `append_speed_figure()` / `load_speed_figure()` |
| `nk_comments.jsonl`  | netkeiba 厩舎コメント | `append_nk_comments()` / `load_nk_comments()`   |
| `nk_training.jsonl`  | netkeiba 調教評価     | `append_nk_training()` / `load_nk_training()`   |

ファイルは append モードで書き出すため、プロセスが途中で落ちても書き込み済みの行は保持される。

### 5.3 自動リカバリ

次回実行時に JSONL チェックポイントが残っていれば前回中断と判断し、以下の処理を自動実行する。

1. 残データを DB にフラッシュする
2. `force=False` に自動切替し、DB 確定済み分の再取得を回避する
3. 未取得分のみスクレイピングを続行する

すべての `_save_*_to_db` 関数は UPSERT ベースであるため、重複フラッシュでもデータの整合性は保たれる。

---

## 6. 実行戦略: Worker パイプライン + 定期フラッシュ

### 6.1 処理フロー

```text
Step 0: 自動リカバリ（JSONL 残存時）
  └─> JSONL チェックポイントが残っていれば前回中断と判断
  └─> 残データを DB にフラッシュし、force=False に自動切替

Step 1: 対象取得（DB 読み取り）
  └─> v_race_external_ids 経由でスクレイピング対象を取得

Step 2: Worker パイプライン + 定期フラッシュ
  └─> 各サイトを独立した Worker タスクとして並列起動
  └─> 一定時間ごとに Worker 一時停止 → VPN 切断 → DB 書き込み → VPN 再接続 → 再開

Step 3: 最終フラッシュ
  └─> 全 Worker 完了後、JSONL に残っているデータを DB に書き込む
```

### 6.2 Worker パイプライン

各サイトを独立した Worker タスク（`asyncio.Task`）として並列に起動する。各 Worker は自分の全対象を自律的に処理し、他サイトの完了を待たずに進行する。

```text
[worker-netkeiba]  ──┐
[worker-keibabook] ──┼── asyncio.wait（タイムアウト付き）── [オーケストレーター]
[worker-nishida]   ──┘
```

**並列化の3層構造**:

| 層                     | 仕組み                                              | 制御                                        |
| ---------------------- | --------------------------------------------------- | ------------------------------------------- |
| サイト間並列           | 各サイトが独立した Worker タスクとして同時実行      | `asyncio.Task` + `asyncio.wait`             |
| サイト内並列           | 1 チャンク内の複数レースを Semaphore 付きで同時処理 | `asyncio.Semaphore` + `asyncio.gather`      |
| VPN ローテーション同期 | Worker 一時停止 → フラッシュ → 再開                 | `asyncio.Event`（resume）+ `_ActiveCounter` |

**1 チャンクあたりの処理量**:

| サイト    | チャンクサイズ（既定） | 同時実行数（既定） | 環境変数                          |
| --------- | ---------------------- | ------------------ | --------------------------------- |
| netkeiba  | 3                      | 3                  | `SCRAPE_MAX_CONCURRENT_NETKEIBA`  |
| keibabook | 2                      | 2                  | `SCRAPE_MAX_CONCURRENT_KEIBABOOK` |
| nishida   | 3                      | 3                  | `SCRAPE_MAX_CONCURRENT_NISHIDA`   |

ログイン必須サイト（netkeiba / keibabook）は BAN リスクを考慮して控えめに設定し、公開サイト（nishida）はやや多めにしている。
また、残りワーカーが 1 つになったタイミングでは、該当サイトの同時実行数を `SCRAPE_MAX_CONCURRENT_LAST_WORKER`（既定 `4`、内部上限 `8`）まで一時的に引き上げる。

### 6.3 定期フラッシュと VPN ローテーション

オーケストレーターが `asyncio.wait` のタイムアウトで定期的にフラッシュを実行する。

```text
1. Worker 一時停止（resume イベントをクリア）
2. アクティブチャンクの完了を待機（_ActiveCounter）
3. VPN 切断
4. JSONL チェックポイントを DB に書き込み
5. 書き込み成功時に JSONL ファイルを削除
6. VPN 再接続（新しいサーバーに接続 = IP ローテーション）
7. Worker 再開（resume イベントをセット）
```

| 設定                           | 既定値 | 説明                                                |
| ------------------------------ | ------ | --------------------------------------------------- |
| `SCRAPE_ENABLE_PERIODIC_FLUSH` | `1`    | `1` / `true` / `yes` で定期フラッシュを有効化する   |
| `SCRAPE_FLUSH_INTERVAL_SECS`   | `600`  | フラッシュ間隔（秒）。Worker の自律的な進行に基づく |

- `SCRAPE_SKIP_VPN` 時は VPN 操作なしで DB フラッシュのみ行う
- DB 中間書き込みに失敗した場合は JSONL を保持しスクレイピングを継続する
- VPN 再接続に失敗した場合は全 Worker をキャンセルし、最終フラッシュへ進む

### 6.4 進捗ログ

定期フラッシュごとに JSONL の蓄積件数と残り Worker をログ出力する。あわせて、`run_id` 単位の fetch 集計（サイト別・カテゴリ別）を中間出力する。

```text
進捗 [JSONL: race_names.jsonl=120, danwa.jsonl=10, training.jsonl=10, speed_figure.jsonl=10] 残ワーカー: worker-netkeiba, worker-keibabook
[metrics][progress] run_id=20260226... scope=site name=netkeiba ok=120 zero=8 error=3 other=0 total=131 error_rate=2.29% zero_rate=6.11%
```

Worker 完了時にも個別にログを出力する。

```text
ワーカー 'worker-nishida' が完了
```

全 Worker 完了後の最終フラッシュ後には `"[metrics][final]"` を出力し、同一 `run_id` の最終値を記録する。`status=zero` は失敗ではなく「取得件数 0 件」として `error` と分離して扱う。

---

## 7. アンチ検出対策

スクレイピングがボット検知されないよう、複数の対策を組み合わせて実装している。

| 層               | 対策                                             | 実装                 |
| ---------------- | ------------------------------------------------ | -------------------- |
| **ブラウザ**     | Playwright Stealth（WebDriver 検出パッチ）       | `playwright_stealth` |
| **指紋**         | サイト別 UA + viewport ローテーション            | `profiles.py`        |
| **Referrer**     | エントリー / サイト内遷移の Referrer 偽装        | `profiles.py`        |
| **タイミング**   | ランダムジッター付きレート制限                   | `_wait_rate_limit()` |
| **ネットワーク** | NordVPN による IP ローテーション                 | `vpn.py`             |
| **セッション**   | Cookie / LocalStorage 永続化（ログイン回数削減） | `browser.py`         |

### 採用しなかった対策

| 対策                          | 不採用の理由                                            |
| ----------------------------- | ------------------------------------------------------- |
| Canvas / WebGL 指紋ランダム化 | UA やデバイスとの不整合が生まれ、逆に検出されやすくなる |
| プロキシプールローテーション  | NordVPN で十分。プロキシプールは管理コストが高い        |

---

## 8. サイト別スクレイピング詳細

### 8.1 netkeiba — レース名・厩舎コメント・調教評価

netkeiba から 3 種類のデータを取得する。

| 種別         | URL パターン                                          | 取得項目                                  | 保存先                                                                                                                              |
| ------------ | ----------------------------------------------------- | ----------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------- |
| レース名     | `/top/race_list.html?kaisai_date=YYYYMMDD`            | レース名                                  | `races.race_name_netkeiba`                                                                                                          |
| 厩舎コメント | `/race/comment.html?race_id={netkeiba_race_id}`       | コメント本文、抽出コメント、評価（◎/○/△） | `race_entries_extra.nk_stable_comment`, `race_entries_extra.nk_stable_comment_extracted`, `race_entries_extra.nk_stable_evaluation` |
| 調教評価     | `/race/oikiri.html?race_id={netkeiba_race_id}&type=3` | 調教短評、評価（A〜D）                    | `race_entries_extra.nk_training_brief`, `race_entries_extra.nk_training_evaluation`                                                 |

**処理フロー**:

1. レース名対象日付を `races` から取得（`force` 時: 全日付、`no-force` 時: `race_name_netkeiba IS NULL` の日付のみ）
2. コメント・調教対象レースを `v_race_external_ids` から取得（`force` 時: 全レース、`no-force` 時: `race_entries_extra.nk_stable_comment` 未取得レースのみ）
3. レース名を日付単位で取得し `races.race_name_netkeiba` を UPDATE
4. コメント・調教評価をレース単位で取得し `race_entries_extra` に UPSERT

**冪等性**:

- レース名: UPDATE による上書きで再実行可能
- 厩舎コメント・調教評価: `ON CONFLICT (race_id, horse_number, race_date) DO UPDATE` で再実行可能

### 8.2 競馬ブック — 談話・調教

競馬ブックの会員限定ページから馬番ごとの談話データと調教データを取得し、`race_entries_extra` に UPSERT する。

**取得ページ**:

| ページ   | URL パターン                          | 取得項目                             |
| -------- | ------------------------------------- | ------------------------------------ |
| 厩舎の話 | `/cyuou/danwa/0/{keibabook_race_id}`  | 談話評価、コメント出典、コメント本文 |
| 調教     | `/cyuou/cyokyo/0/{keibabook_race_id}` | 調教短評、攻め解説                   |

**処理フロー**:

1. `v_race_external_ids` から `(race_id, keibabook_race_id)` を取得（`no-force` の厳密な未取得判定は `operations.md` に定義）
2. レースごとに談話ページ + 調教ページの 2 ページをスクレイピング
3. `race_entries_extra` に UPSERT（`ON CONFLICT (race_id, horse_number, race_date) DO UPDATE`）
   - 談話: `kb_discourse_evaluation`, `kb_stable_comment_source`, `kb_stable_comment`
   - 調教: `kb_training_brief`, `kb_training_analysis`

**冪等性**: UPSERT により同一 `(race_id, horse_number, race_date)` への再実行は上書き更新になる。

### 8.3 西田式スピード指数

[競馬新聞&スピード指数](https://jiro8.sakura.ne.jp/) から西田式スピード指数を取得し、`race_entries.post_speed_figure_nishida` を UPDATE する。ログイン不要の公開サイトである。

**処理フロー**:

1. `v_race_external_ids` から `(race_id, nishida_race_id)` を取得
2. レースごとに `index.php?code={nishida_race_id}` をスクレイピング
3. `table.c1` をラベルベースで解析して馬番行（`馬番`）とスピード指数行（`レース結果` セクション末尾）を対応付けて取得
4. `race_entries.post_speed_figure_nishida` を UPDATE

**フォールバック検出**: 存在しない `nishida_race_id` を指定した場合、サイトは別レースのページを表示する（404 を返さない）。HTML 内のレース識別情報と `nishida_race_id` を照合し、不一致の場合はスキップする。

### 8.4 データ未提供判定（共通）

データ未提供（リダイレクト）判定の仕様は `operations.md` に一本化する。本章では判定の存在のみを示し、運用手順・判定条件・ログ例の詳細は運用ドキュメントを参照すること。

---

## 9. セキュリティ考慮事項

### 9.1 認証情報の管理

- NordVPN 認証情報は環境変数 `NORDVPN_TOKEN` で管理する
- スクレイピング対象サイトの認証情報は環境変数（`NETKEIBA_USERNAME` 等）で管理する
- `.env` ファイルを `.gitignore` に追加済みである

### 9.2 ネットワークセキュリティ

- スクレイピングコンテナは PostgreSQL にのみ接続可能
- 外部への接続は NordVPN 経由で保護
- 不要なポートは公開しない

---

## 10. 関連ドキュメント

- 概要: [README.md](README.md)
- 運用: [operations.md](operations.md)
- NordVPN Docker: [nordvpn.md](nordvpn.md)
- CLI コマンド一覧: [../operations/commands.md](../operations/commands.md)
- Docker 構成: [../operations/docker.md](../operations/docker.md)
