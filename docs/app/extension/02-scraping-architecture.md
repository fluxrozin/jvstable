# スクレイピング アーキテクチャ

スクレイピング機能のアーキテクチャ設計を定義する。

---

## 1. 設計方針

### 1.1 基本方針

**スクレイピング専用 Docker コンテナを分離し、JV-Link 処理とは独立して実行する。**

| 処理 | 実行環境 | Python | 理由 |
|------|---------|--------|------|
| JV-Link 処理 | Windows ホスト | 32bit | JV-Link は 32bit 専用 COM オブジェクト |
| スクレイピング | Docker コンテナ | 64bit | Playwright のパフォーマンス向上、NordVPN 対応 |

### 1.2 分離の理由

1. **アーキテクチャの制約**
   - JV-Link は 32bit 専用の Windows COM オブジェクトだが、C# ブリッジ（32bit）が COM を処理するため Python は 64bit でも動作する
   - スクレイピングは Docker コンテナで独立して実行する設計

2. **責務の分離**
   - JV-Link 処理: Windows ホスト上の Python（C# ブリッジ経由）
   - スクレイピング: Docker コンテナで Python

3. **Fail-Soft 設計との整合**
   - スクレイピングの失敗がメイン処理（load-data）に影響しない
   - コンテナ分離により、プロセスレベルでの独立性を確保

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
│  │ - Playwright                                     │  │
│  │ - NordVPN                                        │  │
│  │ - スケジュール: DSM タスクスケジューラ           │  │
│  └──────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────┘
```

### 2.2 データフロー

```text
1. JV-Link処理（Windowsホスト）
   └─> PostgreSQLにレースデータを書き込み

2. スクレイピング（Dockerコンテナ）
   └─> PostgreSQLからレースID等を読み取り
   └─> Webサイトからデータを取得
   └─> PostgreSQLに補完データを書き込み

3. データ利用
   └─> JV-Link処理・スクレイピングの両方のデータを参照可能
```

---

## 3. Docker コンテナ設計

### 3.1 コンテナ構成

| 項目 | 内容 |
|------|------|
| ベースイメージ | `ubuntu:24.04`（64bit） |
| 主要パッケージ | Playwright, BeautifulSoup4, psycopg2, NordVPN CLI |
| ボリューム | ログ出力用（`./logs:/app/logs`）、セッション保存用 |
| ネットワーク | Docker ネットワーク経由で PostgreSQL に接続 |

**注**: `ubuntu:24.04` を採用した理由は NordVPN CLI の公式 deb パッケージとの親和性が高いためである。詳細は [04-nordvpn-docker.md](04-nordvpn-docker.md) §5.3 を参照。

**プロジェクトコードが必要な理由**:

スクレイピング機能は以下のプロジェクトコードに依存しているため、コンテナ内に含める必要がある:

| 依存項目 | 用途 | モジュール |
|---------|------|-----------|
| **データベース接続** | PostgreSQL への接続・クエリ実行 | `infra/database.py` |
| **SQLAlchemy モデル** | テーブル定義・ORM 操作 | `core/models.py` |
| **エラーログ記録** | スクレイピングエラーの記録 | `error_logs` テーブル |
| **設定管理** | 環境変数の読み込み・設定 | `infra/database.py` |
| **CLI コマンド** | スクレイピング実行エントリーポイント | `cli/scrape.py` |

### 3.2 NordVPN 統合

**目的**: IP アドレスの変更により、レート制限やブロックを回避する。

- **NordVPN は必須機能**: スクレイピング実行時に VPN 接続を確立して IP 変更を行う
- **レート制限との併用**: 適切な待機時間（1-3 秒）を設定し、サーバー負荷に配慮する
- **Fail-Soft 設計**: VPN 接続の失敗時もエラーログに記録して継続
- **プロトコル**: OpenVPN (TCP)（Docker 環境では NordLynx が使用不可のため）

詳細な設定手順とトラブルシューティングは [04-nordvpn-docker.md](04-nordvpn-docker.md) を参照。

---

## 4. 実装詳細

### 4.1 モジュール構成

```
src/jvstable/
├── scraping/
│   ├── __init__.py           # モジュールエクスポート
│   ├── browser.py            # Playwright ブラウザ管理（Stealth, セッション永続化）
│   ├── vpn.py                # NordVPN 接続管理
│   ├── profiles.py           # サイト別ブラウザプロファイル（UA ローテーション）
│   └── sites/
│       ├── __init__.py
│       ├── netkeiba.py       # netkeiba スクレイパー（レース名）
│       └── keibabook.py      # 競馬ブック スクレイパー（談話）
└── cli/
    └── scrape.py             # CLI エントリーポイント
```

### 4.2 Dockerfile.scraper

```dockerfile
FROM ubuntu:24.04

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        wget curl apt-transport-https ca-certificates gnupg \
        iptables iproute2 iputils-ping kmod dnsutils \
        ... && \
    # NordVPN CLI のインストール
    wget -qO /etc/apt/trusted.gpg.d/nordvpn_public.asc \
        https://repo.nordvpn.com/gpg/nordvpn_public.asc && \
    echo "deb https://repo.nordvpn.com/deb/nordvpn/debian stable main" \
        > /etc/apt/sources.list.d/nordvpn.list && \
    apt-get update && \
    apt-get install -y --no-install-recommends nordvpn && \
    apt-get clean && rm -rf /var/lib/apt/lists/* && \
    # ★ 最重要: iptables を legacy モードに切り替え
    update-alternatives --set iptables /usr/sbin/iptables-legacy && \
    update-alternatives --set ip6tables /usr/sbin/ip6tables-legacy

WORKDIR /app

COPY pyproject.toml uv.lock ./
COPY src/ ./src/

RUN pip install --no-cache-dir uv && \
    uv pip install --system -e .

RUN playwright install chromium && \
    playwright install-deps chromium

RUN mkdir -p /app/logs

ENTRYPOINT ["python", "-m", "jvstable.cli.scrape"]
```

### 4.3 docker-compose.yml への追加

```yaml
services:
  scraper:
    build: .
    container_name: jvstable-scraper
    hostname: jvstable-scraper
    restart: "no"
    cap_add:
      - NET_ADMIN
      - NET_RAW
      - SYS_MODULE
    sysctls:
      - net.ipv6.conf.all.disable_ipv6=0
    devices:
      - /dev/net/tun:/dev/net/tun
    environment:
      DB_HOST: db
      DB_PORT: 5432
      DB_NAME: ${DB_NAME:-jvstable_db}
      DB_USER: ${DB_USER:-myuser}
      DB_PASSWORD: ${DB_PASSWORD:-mypassword}
      NORDVPN_TOKEN: ${NORDVPN_TOKEN}
      SCRAPE_SOURCE: ${SCRAPE_SOURCE:-all}
      SCRAPE_RATE_LIMIT_SEC: ${SCRAPE_RATE_LIMIT_SEC:-2}
    volumes:
      - ./logs:/app/logs
      - ./sessions:/app/sessions
    depends_on:
      - db
    networks:
      - default
```

---

## 5. アンチ検出対策

スクレイピングがボット検知されないよう、複数の対策を組み合わせて実装している。

### 5.1 サイト別ブラウザプロファイル

対象サイトの性質（PC / スマホ）に合わせて、ブラウザコンテキストの設定を最適化する。

| 項目 | netkeiba（PC サイト） | 競馬ブック（スマホサイト） |
|------|----------------------|--------------------------|
| デバイス種別 | デスクトップ | モバイル |
| User-Agent | Chrome / Edge / Safari / Firefox（Windows / macOS） | Mobile Safari（iOS）/ Mobile Chrome（Android） |
| Viewport | 1920x1080, 1366x768, 1536x864, 1440x900 | 393x852, 390x844, 412x915, 360x780 |
| `is_mobile` | `false` | `true` |
| `has_touch` | `false` | `true` |
| `device_scale_factor` | `1.0` | `2.625` 〜 `3.0` |

**実装**: `src/jvstable/scraping/profiles.py`

- `DeviceFingerprint` — User-Agent と viewport・デバイス属性をセットで保持
- `SiteProfile` — サイトごとの指紋プール、Referrer プール、共通設定（locale, timezone）
- `NETKEIBA_PROFILE` — デスクトップ指紋 6 種 + Referrer プール
- `KEIBABOOK_PROFILE` — モバイル指紋 6 種 + Referrer プール

起動ごとにプールからランダムに 1 つ選択し、セッション中は固定する。

### 5.2 User-Agent ローテーション

User-Agent は `DeviceFingerprint` のプールからランダムに選択される。固定値ではなく、起動のたびに異なる UA を使用するため、同一 UA による連続アクセスパターンを回避できる。

UA と viewport は整合性を保つ必要がある（例: iPhone の UA なら iPhone 相当の viewport）。このため `DeviceFingerprint` で UA・viewport・デバイス属性をセットで管理し、不整合を防いでいる。

### 5.3 ランダム遅延

リクエスト間の待機時間にランダムジッターを付与し、機械的なアクセスパターンを回避する。

```text
実際の遅延 = base × uniform(0.5, 1.5)
```

| 設定値 (`SCRAPE_RATE_LIMIT_SEC`) | 実際の遅延範囲 | 平均 |
|----------------------------------|---------------|------|
| `2`（既定値） | 1.0 〜 3.0 秒 | 2.0 秒 |
| `3` | 1.5 〜 4.5 秒 | 3.0 秒 |

### 5.4 防御層の全体像

| 層 | 対策 | 実装 |
|----|------|------|
| **ブラウザ** | Playwright Stealth（WebDriver 検出パッチ） | `playwright_stealth` |
| **指紋** | サイト別 UA + viewport ローテーション | `profiles.py` |
| **Referrer** | エントリー / サイト内遷移の Referrer 偽装 | `profiles.py` |
| **タイミング** | ランダムジッター付きレート制限 | `_wait_rate_limit()` |
| **ネットワーク** | NordVPN による IP ローテーション | `vpn.py` |
| **セッション** | Cookie / LocalStorage 永続化（ログイン回数削減） | `browser.py` |

### 5.5 Referrer 偽装

Referrer ヘッダーを偽装し、自然なユーザー遷移パターンを再現する。

| 種別 | 用途 | 設定値（プールからランダム選択） |
|------|------|-------------------------------|
| **エントリー Referrer** | 初回アクセス（ログインページ等） | `google.com`, `google.co.jp`, `search.yahoo.co.jp` |
| **サイト内 Referrer** | データ取得ページへの遷移 | サイトのトップページ URL |

**実装方式**:

- エントリー Referrer は `SiteProfile.entry_referrers` プールから起動時にランダム選択し、ブラウザコンテキストの `extra_http_headers["Referer"]` に設定する。ログインページやサブリソース（CSS/JS/画像）にはこの値が適用される。
- サイト内 Referrer は `SiteProfile.internal_referrer` に定義し、データ取得ページへの `page.goto(referer=...)` で明示的に設定する。コンテキストレベルのエントリー Referrer をオーバーライドする。

### 5.6 採用しなかった対策

| 対策 | 不採用の理由 |
|------|-------------|
| Canvas / WebGL 指紋ランダム化 | UA やデバイスとの不整合が生まれ、逆に検出されやすくなる |
| プロキシプールローテーション | NordVPN で十分。プロキシプールは管理コストが高い |

---

## 6. 実行戦略: ラウンドロビン + 定期フラッシュ

### 6.1 処理フロー

スクレイピング処理は以下のステップで実行される。

```text
Step 0: 自動リカバリ（JSONL 残存時）
  └─> JSONL チェックポイントが残っていれば前回中断と判断
  └─> 残データを DB にフラッシュし、force=False に自動切替
  └─> 同じコマンドを再実行するだけで安全に再開できる

Step 1: 対象取得（DB 読み取り）
  └─> スクレイピング対象の日付・レース ID を取得

Step 2: ラウンドロビン + 定期フラッシュ
  └─> 各サイトを少量ずつ巡回しながら JSONL に書き出し
  └─> 一定ラウンドごとに VPN 切断 → DB 書き込み → VPN 再接続のサイクルを実行
  └─> 中間データを DB に確定させ、長時間実行時のデータロスリスクを低減

Step 3: 最終フラッシュ
  └─> ループ終了後、JSONL に残っているデータを DB に書き込む
  └─> 定期フラッシュで書き込み済みの場合は no-op となる
```

定期フラッシュにより、数十時間に及ぶバックフィル実行中でもデータが段階的に DB に確定される。プロセス異常終了時も、最後のフラッシュ以降の JSONL データが保持される。再実行時は自動リカバリ（Step 0）により、JSONL 残データを DB にフラッシュしてから未取得分のみスクレイピングするため、同じコマンドをそのまま再実行するだけでよい。

### 6.2 ラウンドロビン方式

Phase 2 では、複数サイトを **ラウンドロビン**で少量ずつ巡回する。1 サイトの全データを取りきってから次のサイトへ移るのではなく、各サイトを 1 単位ずつ交互に処理する。

**1 ラウンドあたりの処理量**:

| サイト | 1 ラウンドの処理量 | ページ数 |
|--------|-------------------|---------|
| netkeiba | 1 日分（レース一覧ページ → 複数レース名） | 1 ページ |
| keibabook | 1 レース分（談話 + 調教） | 2 ページ |
| nishida | 1 レース分（スピード指数） | 1 ページ |

**実行イメージ**:

```text
Round 1: netkeiba(日付1) → keibabook(レース1) → nishida(レース1)
Round 2: netkeiba(日付2) → keibabook(レース2) → nishida(レース2)
Round 3: netkeiba(日付3) → keibabook(レース3) → nishida(レース3)
  ...
Round N: （各サイトの残データがなくなるまで継続）
```

全サイトのデータを処理し終えた時点でループを終了する。サイトごとにデータ件数が異なる場合、先に完了したサイトはスキップされ、残りのサイトのみ処理が続く。

**ラウンドロビンの利点**:

- 特定サイトへの集中アクセスを避け、検出リスクを低減する
- 1 サイトでエラーが発生しても、他サイトの収集は進行する
- VPN ローテーションの恩恵がすべてのサイトに均等に行き渡る

### 6.3 定期フラッシュと VPN ローテーション

ラウンドロビンの進行に合わせて、一定ラウンドごとに以下のサイクルを実行する。

```text
1. VPN 切断
2. JSONL チェックポイントを DB に書き込み（_flush_checkpoint_to_db）
3. 書き込み成功時に JSONL ファイルを削除
4. VPN 再接続（新しいサーバーに接続 = IP ローテーション）
```

| 設定 | 既定値 | 説明 |
|------|--------|------|
| `vpn_rotate_interval` | `20` | ローテーション + DB フラッシュの間隔（ラウンド数） |
| 環境変数 | `SCRAPE_VPN_ROTATE_INTERVAL` | Docker 環境での設定 |

- 既定値 `20` の場合、20 ラウンドごとに VPN ローテーション + DB フラッシュを実行する
- `skip_vpn` 時は VPN 操作なしで DB フラッシュのみ行う
- `0` 以下を指定するとローテーションもフラッシュも無効化する（全データを最終フラッシュで書き込む）
- DB 中間書き込みに失敗した場合は JSONL を保持しスクレイピングを継続する（次回フラッシュで再試行）
- VPN 再接続に失敗した場合はスクレイピングを中断し、最終フラッシュで残りの JSONL を DB に書き込む
- すべての `_save_*_to_db` 関数は UPSERT ベースであるため、重複フラッシュでもデータの整合性は保たれる

### 6.4 進捗ログ

10 ラウンドごとに進捗をログ出力する。

```text
ラウンドロビン進捗: 10/150 (netkeiba=10/50, keibabook=10/80, nishida=10/150) [JSONL: race_names=120, danwa=10, training=10, speed_figure=10]
```

`total_rounds` は各サイトの対象件数の最大値であり、全サイトの処理が完了するまでのラウンド数の目安を示す。

---

## 7. レース名スクレイピング（netkeiba）

### 7.1 概要

JV-Data のレース名は正式名称（「3歳以上1勝クラス」等）だが、netkeiba では異なるレース名（「3歳以上障害未勝利」等）を使用している場合がある。`races.race_name_netkeiba` カラムに netkeiba 由来のレース名を補完する。

### 7.2 データソース

netkeiba のレース一覧ページ（公開ページ、ログイン不要）からレース名を取得する。ログイン不要のページであるが、ログイン状態で取得する。

```text
URL: https://race.netkeiba.com/top/race_list.html?kaisai_date=YYYYMMDD
```

HTML 構造（`#RaceTopRace` 内）:

```html
<a href="../race/result.html?race_id=202105030301&rf=race_list">
  <div class="RaceList_ItemContent">
    <div class="RaceList_ItemTitle">
      <span class="ItemTitle">3歳以上障害未勝利</span>
    </div>
  </div>
</a>
```

- `race_id` — `<a>` タグの `href` から正規表現 `race_id=(\d{12})` で抽出
- レース名 — `span.ItemTitle` のテキストコンテンツ

### 7.3 処理フロー

```text
1. DB 問い合わせ（--start-date / --end-date で対象範囲を指定、省略時は ±3日）
   force（デフォルト）:
     SELECT DISTINCT race_date FROM races
     WHERE race_date BETWEEN :start_date AND :end_date

   no-force:
     SELECT DISTINCT race_date FROM races
     WHERE race_date BETWEEN :start_date AND :end_date
       AND race_name_netkeiba IS NULL

2. 日付ごとにスクレイピング（日付の新しい順から古い順に処理する）
   GET race_list.html?kaisai_date=YYYYMMDD
   → #RaceTopRace 内の a[href*="race_id="] を解析
   → (netkeiba_race_id, race_name) のペアを抽出

3. race_id 変換
   netkeiba で得た netkeiba_race_id は netkeiba 形式であるため、
   v_race_external_ids ビューを用いて JV-Link 形式の race_id に変換する
   （ビュー側で CANCELLED 除外済みのため、利用側での追加フィルタは不要）

4. DB 更新
   UPDATE races SET race_name_netkeiba = :race_name
   WHERE race_id = :race_id

5. 次の日付へ（ランダム遅延 1.0〜3.0 秒）
```

### 7.4 冪等性と耐障害性

- **冪等**: 全レースの `race_name_netkeiba` が埋まっている日付はスクレイピング対象外
- **部分補完**: 1 日 12 レース中 1 件でも NULL なら、その日を再スクレイピング
- **耐障害性**: 1 日分の取得失敗でも全体を停止せず、ログに記録して次の日付へ進む
- **重複排除**: ページ内の同一 `race_id` リンクは `seen_ids` で除外
- **ページ不存在**: HTTP ステータス 400 以上（404 Not Found 等）の場合は空リストを返し、警告ログを記録して次の日付へ進む。0 件取得の場合も警告ログを出力する

### 7.5 保存先

| テーブル | カラム | 型 | 説明 |
|---------|--------|-----|------|
| `races` | `race_name_netkeiba` | `VARCHAR(24)` | netkeiba 由来レース名（全角 12 文字） |

---

## 8. 談話スクレイピング（競馬ブック）

### 8.1 概要

競馬ブックの「厩舎の話」ページから、馬番ごとの談話データを取得し `race_entries_extra` テーブルに保存する。取得するカラムは `discourse_evaluation`（評価記号）、`stable_comment_source`（コメント出典）、`stable_comment`（コメント本文）、`stable_comment_date`（取得日）である。

### 8.2 race_id 変換

競馬ブックは JV-Data とは異なる race_id 体系を使用しているため、アクセス前に変換が必要である。

| 項目 | JV-Data | 競馬ブック |
|------|---------|-----------|
| フォーマット | `YYYY` + `KK`(course_cd) + `JJ`(回次) + `RR`(日次) + `NN`(レース番号) | `YYYY` + `KK`(回次) + `PP`(場所コード) + `DD`(日次) + `RR`(レース番号) |
| フィールド順 | 競馬場コード → 回次 | 回次 → 場所コード |
| 例（1回阪神1日1R） | `202109010101` | `202101010101` |

**競馬場コード対応表**:

| JV-Data course_cd | 競馬場 | 競馬ブック place_cd |
|---|---|---|
| 01 | 札幌 | 08 |
| 02 | 函館 | 09 |
| 03 | 福島 | 06 |
| 04 | 新潟 | 07 |
| 05 | 東京 | 04 |
| 06 | 中山 | 05 |
| 07 | 中京 | 02 |
| 08 | 京都 | 00 |
| 09 | 阪神 | 01 |
| 10 | 小倉 | 03 |

実際の変換は `v_race_external_ids` ビューを用いて、`race_id` から `keibabook_race_id` を取得する。DB には JV-Data 形式の race_id を保存し、競馬ブックへのアクセス時のみ変換する。

### 8.3 データソース

競馬ブックの 3 種類のページ（いずれも会員限定）からデータを取得する。

#### 8.3.1 談話ページ

```text
URL: https://s.keibabook.co.jp/cyuou/danwa/0/{keibabook_race_id}
（keibabook_race_id は v_race_external_ids ビューで取得した競馬ブック形式の ID）
```

HTML 構造（`<table class="default danwa">` 内）:

```html
<!-- 馬情報行 -->
<tr>
  <td>1</td>       <!-- 枠番 -->
  <td>1</td>       <!-- 馬番 -->
  <td><a href="/db/uma/0873215">ローラズウィシュ</a></td>
</tr>
<!-- 談話行 -->
<tr>
  <td class="danwa" colspan="3">
    <p>○ローラズウィシュ【矢野助手】大型で叩いた上積みは見込めそう。ダート替わりで前進を期待したいところです。</p>
  </td>
</tr>
```

- 馬番 — 馬情報行の 2 列目
- 評価記号 — 談話テキストの先頭文字（◎○▲△× 等）→ `discourse_evaluation`
- コメント出典 — テキスト内の「師」「助手」で終わる単語を抽出（例: `矢野助手`, `斎藤誠師`）→ `stable_comment_source`
  - 【矢野助手】形式（括弧内）と「斎藤誠師――」形式（本文中）の両方に対応する
- コメント本文 — 元のテキスト全体を変更せずに保持 → `stable_comment`

#### 8.3.2 調教ページ

```text
URL: https://s.keibabook.co.jp/cyuou/cyokyo/0/{keibabook_race_id}
（keibabook_race_id は談話ページと同一の ID を使用）
```

HTML 構造:

```html
<tr>
  <td class="waku"><p class="waku1">1</p></td>
  <td class="umaban">1</td>                          <!-- 馬番 -->
  <td class="kbamei"><a href="/db/uma/0936331">ルパヴィヨン</a></td>
  <td class="tanpyo">一息入るも上々</td>                  <!-- 短評 -->
  <td class="yajirusi"><span class="kakusuji2keta">→</span></td>
</tr>
<tr>
  <td colspan="5">
    <!-- 調教タイム等（省略） -->
    <div class="semekaisetu">
      <span class="semekaisetu-title">攻め解説</span>
      <p>スピード感のある走り。あとは滞在で落ち着きがあれば</p>
    </div>
  </td>
</tr>
```

- 馬番 — `td.umaban` のテキスト
- 短評 — `td.tanpyo` のテキスト → `training_brief`
- 攻め解説 — `div.semekaisetu > p` のテキスト → `training_analysis`

### 8.4 処理フロー

```text
1. 取得対象の決定（--start-date / --end-date で対象範囲を指定、省略時は ±3日）
   v_race_external_ids ビュー経由で (race_id, keibabook_race_id) のペアを取得する。

   force（デフォルト）: 指定範囲内の全レース
   no-force:            race_entries の頭数と race_entries_extra の件数が
                        不一致のレースのみ

2. ビューから取得した keibabook_race_id を用いてスクレイピング
   （ビュー側で CANCELLED 除外・JRA 中央競馬フィルタ済み）

3. レースごとにスクレイピング（談話 + 調教の 2 ページ）

   3a. 談話ページ
       GET /cyuou/danwa/0/{keibabook_race_id}
       → <table class="danwa"> をパース
       → 馬番ごとに (discourse_evaluation, stable_comment_source, stable_comment) を抽出

   3b. 調教ページ
       GET /cyuou/cyokyo/0/{keibabook_race_id}
       → td.umaban で馬番、td.tanpyo で短評、div.semekaisetu > p で攻め解説を抽出
       → 馬番ごとに (training_brief, training_analysis) を抽出

4. DB 保存（UPSERT）
   race_entries_extra:
     INSERT INTO race_entries_extra ... ON CONFLICT (race_id, horse_number) DO UPDATE SET ...
     → 談話カラム（discourse_evaluation, stable_comment_source, stable_comment, stable_comment_date）
     → 調教カラム（training_brief, training_analysis）
     → stable_comment_date は取得日（CURRENT_DATE）を設定

5. 次のレースへ（ランダム遅延 1.0〜3.0 秒）
```

### 8.5 冪等性と耐障害性

- **冪等**: UPSERT により同一 `(race_id, horse_number)` への再実行は上書き更新になる
- **不完全検出**: `race_entries`（出走馬）の頭数と `race_entries_extra`（談話）の件数を比較し、件数が一致しないレースを対象とする
- **耐障害性**: 1 レース分の取得失敗でも全体を停止せず、ログに記録して次のレースへ進む
- **ページ不存在**: HTTP ステータス 400 以上（404 Not Found 等）の場合は空リストを返し、警告ログを記録して次のレースへ進む。談話テーブル（`<table class="danwa">`）、調教データ（`td.umaban`）が見つからない場合も同様に警告ログを出力して空リストを返す
- **部分取得**: 談話・調教の 2 ページは独立して取得する。一部が失敗しても他の結果は保存する

### 8.6 保存先

| テーブル | カラム | 型 | 説明 |
|---------|--------|-----|------|
| `race_entries_extra` | `discourse_evaluation` | `VARCHAR(20)` | 談話評価記号（◎○▲△× 等） |
| `race_entries_extra` | `stable_comment_source` | `VARCHAR(20)` | コメント出典（例: 矢野助手、中舘師） |
| `race_entries_extra` | `stable_comment` | `TEXT` | コメント本文 |
| `race_entries_extra` | `stable_comment_date` | `DATE` | 取得日 |
| `race_entries_extra` | `training_brief` | `TEXT` | 調教短評（例: 一息入るも上々） |
| `race_entries_extra` | `training_analysis` | `TEXT` | 攻め解説（例: スピード感のある走り。…） |

---

## 9. スピード指数スクレイピング（競馬新聞＆スピード指数）

### 9.1 概要

西田式スピード指数を [競馬新聞＆スピード指数](https://jiro8.sakura.ne.jp/) から取得し、`race_entries.post_speed_figure_nishida` カラムに保存する。ログイン不要の公開サイトである。

### 9.2 データソース

```text
URL: https://jiro8.sakura.ne.jp/index.php?code={nishida_race_id}
（nishida_race_id は v_race_external_ids ビューで取得した 10 桁の ID）
```

HTML 構造（`table.c1` 内）:

```html
<!-- 2行目: 馬番（馬番が大きい順に右から左へ並ぶ） -->
<tr>
  <td class="c22">16</td>
  <td class="c32">15</td>
  <!-- ... -->
  <td class="c22">2</td>
  <td class="c32">1</td>
  <td class="c57">馬番</td>
</tr>

<!-- 17行目: スピード指数（馬番と同じ順序で並ぶ。ラベルは空） -->
<tr>
  <td class="c27">64.42</td>
  <td class="c37">72.38</td>
  <!-- ... -->
  <td class="c27">75.84</td>
  <td class="c37">62.96</td>
  <td nowrap="" class="c53"></td>
</tr>
```

- `table.c1` の 2 行目（`馬番` ラベル行）で馬番の並び順を取得する
- 17 行目（1-indexed）の各 `<td>` がスピード指数値である（ラベル列は空）
- 馬番は大きい順（降順）に並んでおり、最後の `<td>` はラベル列（テキストなし）である
- 2 行目の馬番と 17 行目のスピード指数を位置で対応付けて取得する

### 9.3 処理フロー

```text
1. 取得対象の決定（--start-date / --end-date で対象範囲を指定、省略時は ±3日）
   v_race_external_ids ビューで (race_id, nishida_race_id) のペアを取得する。
   force（デフォルト）: 指定範囲内の全レース
   no-force:            post_speed_figure_nishida が NULL のレースのみ

3. レースごとにスクレイピング
   GET https://jiro8.sakura.ne.jp/index.php?code={nishida_race_id}
   → table.c1 の 2 行目から馬番一覧を取得
   → table.c1 の 17 行目からスピード指数を取得
   → 馬番ごとに (post_speed_figure_nishida) を抽出

4. DB 保存
   UPDATE race_entries SET post_speed_figure_nishida = :speed_figure
   WHERE race_id = :race_id AND horse_number = :horse_number

5. 次のレースへ（ランダム遅延 1.0〜3.0 秒）
```

### 9.4 冪等性と耐障害性

- **冪等**: UPDATE による上書きのため、同一レースへの再実行は最新値で更新される
- **耐障害性**: 1 レース分の取得失敗でも全体を停止せず、ログに記録して次のレースへ進む
- **ページ不存在**: HTTP ステータス 400 以上の場合やテーブルが見つからない場合は空リストを返し、警告ログを記録して次のレースへ進む
- **フォールバック検出**: 存在しないレースIDを指定した場合、サイトは別レースのページを表示する（404 を返さない）。HTML 取得後に `<nobr>` タグ内の「{回次}回{会場名}{日次}日 {レース番号}R」を `nishida_race_id` と照合し、不一致の場合は空リストを返して次のレースへ進む（`_verify_race_identity()`）
- **データ未登録**: スピード指数が空（レース前など）の場合はスキップする

### 9.5 保存先

| テーブル | カラム | 型 | 説明 |
|---------|--------|-----|------|
| `race_entries` | `post_speed_figure_nishida` | `DECIMAL(6,2)` | 西田式スピード指数（例: 78.38） |

---

## 10. メリット・デメリット

### 10.1 メリット

| 項目 | 説明 |
|------|------|
| **64bit Python** | Playwright 等のパフォーマンス向上 |
| **NordVPN 統合** | IP 変更によるレート制限回避が容易 |
| **環境分離** | スクレイピング専用環境で依存関係を管理 |
| **独立性** | JV-Link 処理に影響を与えない |
| **再現性** | Docker イメージで環境を固定化 |
| **スケーラビリティ** | 必要に応じて複数コンテナで並列実行可能 |

### 10.2 デメリット・注意事項

| 項目 | 説明 | 対策 |
|------|------|------|
| **NAS の Docker 環境が必要** | Synology NAS 上で Docker が必要 | DSM から Container Manager をインストール |
| **ネットワーク設定** | NAS 上の Docker ネットワーク経由で PostgreSQL に接続 | docker-compose.yml で設定 |
| **NordVPN 認証情報** | 環境変数で管理が必要（必須） | `.env` ファイルで管理（gitignore に追加） |
| **ログ管理** | コンテナとホストのログを統合 | ボリュームマウントで統合 |

---

## 11. セキュリティ考慮事項

### 11.1 認証情報の管理

- NordVPN 認証情報は環境変数で管理
- スクレイピング対象サイトの認証情報も環境変数で管理
- `.env` ファイルを gitignore に追加（設定済み）

### 11.2 ネットワークセキュリティ

- スクレイピングコンテナは PostgreSQL にのみ接続可能
- 外部への接続は NordVPN 経由で保護
- 不要なポートは公開しない

---

## 12. 関連ドキュメント

- 概要: [01-scraping-overview.md](01-scraping-overview.md)
- 運用: [03-scraping-operations.md](03-scraping-operations.md)
- NordVPN Docker: [04-nordvpn-docker.md](04-nordvpn-docker.md)
- 起動方式・自動化: [../operations/07-startup-automation.md](../operations/07-startup-automation.md)
