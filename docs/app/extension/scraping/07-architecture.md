# アーキテクチャ設計

スクレイピング機能のアーキテクチャ設計を定義する。

---

## 1. 設計方針

### 1.1 基本方針

**スクレイピング専用Dockerコンテナを分離し、JV-Link処理とは独立して実行する。**

| 処理 | 実行環境 | Python | 理由 |
|------|---------|--------|------|
| JV-Link処理 | Windowsホスト | 32bit | JV-Linkは32bit専用COMオブジェクト |
| スクレイピング | Dockerコンテナ | 64bit | Playwrightのパフォーマンス向上、NordVPN対応 |

### 1.2 分離の理由

1. **アーキテクチャの制約**
   - JV-Linkは32bit専用のWindows COMオブジェクト
   - 64bit Pythonからは32bit COMオブジェクトにアクセスできない
   - スクレイピングは64bit Pythonの方がパフォーマンスが良い（Playwright等）

2. **責務の分離**
   - JV-Link処理: Windowsホストで32bit Python（現状維持）
   - スクレイピング: Dockerコンテナで64bit Python（新規）
   - 互いに独立して実行可能

3. **Fail-Soft設計との整合**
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
│  │ JV-Link処理 (32bit Python)                       │  │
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

## 3. Dockerコンテナ設計

### 3.1 コンテナ構成

| 項目 | 内容 |
|------|------|
| ベースイメージ | `python:3.12-slim`（64bit） |
| 主要パッケージ | Playwright, BeautifulSoup4, psycopg2, NordVPN CLI |
| ボリューム | ログ出力用（`./logs:/app/logs`） |
| ネットワーク | Dockerネットワーク経由でPostgreSQLに接続 |

**注**: プロジェクトコード（`src/jvstable/`配下のPythonソースコード、`pyproject.toml`等）は`Dockerfile.scraper`の`COPY`命令でイメージに含める。開発時は必要に応じてボリュームマウントでホストのコードをマウント可能。

**プロジェクトコードが必要な理由**:

スクレイピング機能は以下のプロジェクトコードに依存しているため、コンテナ内に含める必要がある：

| 依存項目 | 用途 | モジュール |
|---------|------|-----------|
| **データベース接続** | PostgreSQLへの接続・クエリ実行 | `infra/database.py`（`create_engine_from_env`等） |
| **SQLAlchemyモデル** | テーブル定義・ORM操作 | `core/models.py`（`courses`, `races`, `race_entries`等） |
| **エラーログ記録** | スクレイピングエラーの記録 | `error_logs`テーブルへの書き込み |
| **設定管理** | 環境変数の読み込み・設定 | `infra/database.py`（`.env`ファイルの読み込み） |
| **CLIコマンド** | スクレイピング実行エントリーポイント | `cli/scrape.py`（`python -m jvstable.cli.scrape`） |

**代替案（非推奨）**:

スタンドアロンスクリプトを作成してプロジェクトコードを除外することも可能だが、以下の理由で推奨しない：

- コードの重複（データベース接続ロジックの再実装が必要）
- 保守性の低下（モデル定義の変更時に2箇所を修正する必要）
- スキーマ変更への追従が困難（プロジェクトのスキーマ変更に自動的に対応できない）

したがって、プロジェクトコード全体を含める設計を採用する。

### 3.2 NordVPN統合

**目的**: IPアドレスの変更により、レート制限やブロックを回避する。

**基本的な方針**:

- **NordVPNは必須機能**: スクレイピング実行時にVPN接続を確立してIP変更を行う
- **レート制限との併用**: 適切な待機時間（1-3秒）を設定し、サーバー負荷に配慮する（[03-rate-errors.md](03-rate-errors.md) 参照）
- **Fail-Soft設計**: VPN接続の失敗時もエラーログに記録して継続（スクレイピング自体は継続）

**実装方針**:

- NordVPN CLIをコンテナ内にインストール（必須）
- 環境変数でNordVPN認証情報を設定（必須）
- スクレイピング実行前にVPN接続を確立
- 実行後にVPN切断（オプション）

**注意事項**:

- NordVPNの利用規約を遵守すること
- VPN接続の失敗時はエラーログに記録して継続（Fail-Soft）
- IP変更の頻度は適切に制御（過度な変更は避ける）
- 認証情報が未設定の場合はエラーとして扱う（必須機能のため）

---

## 4. 実装詳細

### 4.1 Dockerfile.scraper

```dockerfile
FROM python:3.12-slim

# システムパッケージのインストール
RUN apt-get update && apt-get install -y \
    curl \
    wget \
    gnupg \
    && rm -rf /var/lib/apt/lists/*

# NordVPN CLIのインストール（必須）
RUN wget -qO - https://repo.nordvpn.com/gpg/nordvpn_public.asc | apt-key add - && \
    echo "deb https://repo.nordvpn.com/deb/nordvpn/debian stable main" | tee /etc/apt/sources.list.d/nordvpn.list && \
    apt-get update && \
    apt-get install -y nordvpn && \
    rm -rf /var/lib/apt/lists/*

# Playwrightの依存関係
RUN apt-get update && apt-get install -y \
    libnss3 \
    libnspr4 \
    libatk1.0-0 \
    libatk-bridge2.0-0 \
    libcups2 \
    libdrm2 \
    libdbus-1-3 \
    libxkbcommon0 \
    libxcomposite1 \
    libxdamage1 \
    libxfixes3 \
    libxrandr2 \
    libgbm1 \
    libasound2 \
    && rm -rf /var/lib/apt/lists/*

# 作業ディレクトリの設定
WORKDIR /app

# プロジェクトコードのコピー（読み取り専用）
COPY pyproject.toml uv.lock ./
COPY src/ ./src/

# Python依存関係のインストール
RUN pip install --no-cache-dir uv && \
    uv pip install --system -e .

# Playwrightブラウザのインストール
RUN playwright install chromium && \
    playwright install-deps chromium

# ログディレクトリの作成
RUN mkdir -p /app/logs

# スクレイピングコマンドのエントリーポイント
ENTRYPOINT ["python", "-m", "jvstable.cli.scrape"]
```

### 4.2 docker-compose.yml への追加

```yaml
services:
  # ... 既存の db, backups, pgadmin ...

  scraper:
    build: .
    container_name: jvstable-scraper
    restart: "no"  # 手動実行またはタスクスケジューラで起動
    environment:
      # PostgreSQL接続情報
      DB_HOST: db
      DB_PORT: 5432
      DB_NAME: ${DB_NAME:-jvstable_db}
      DB_USER: ${DB_USER:-myuser}
      DB_PASSWORD: ${DB_PASSWORD:-mypassword}
      # NordVPN認証情報（必須）
      NORDVPN_USERNAME: ${NORDVPN_USERNAME}
      NORDVPN_PASSWORD: ${NORDVPN_PASSWORD}
      # スクレイピング設定
      SCRAPE_SOURCE: ${SCRAPE_SOURCE:-all}  # all, jra_course, track_index, external_rating
      SCRAPE_RATE_LIMIT_SEC: ${SCRAPE_RATE_LIMIT_SEC:-2}
    volumes:
      - ./logs:/app/logs  # ログ出力用
      # 開発時のみ: プロジェクトコードをマウント（ホットリロード用）
      # - ./src:/app/src:ro
      # - ./pyproject.toml:/app/pyproject.toml:ro
    depends_on:
      - db
    networks:
      - default
```

**注意**: 本番環境ではプロジェクトコードはイメージに含まれるため、ボリュームマウントは不要。開発時のみコメントアウトを解除してホストのコードをマウント可能。

### 4.3 CLIコマンドの追加

`src/jvstable/cli/scrape.py` を作成し、スクレイピング専用のCLIコマンドを実装する。

```python
"""スクレイピングCLIコマンド."""

import sys
from typing import Optional

def main() -> int:
    """スクレイピングを実行する."""
    # 実装: スクレイピングロジック
    # - NordVPN接続（必須）
    # - PostgreSQLから対象データを取得
    # - Webサイトからデータをスクレイピング
    # - PostgreSQLに結果を書き込み
    # - エラーログの記録
    return 0

if __name__ == "__main__":
    sys.exit(main())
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
- `SiteProfile` — サイトごとの指紋プールと共通設定（locale, timezone）
- `NETKEIBA_PROFILE` — デスクトップ指紋 6 種
- `KEIBABOOK_PROFILE` — モバイル指紋 6 種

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
| **タイミング** | ランダムジッター付きレート制限 | `_wait_rate_limit()` |
| **ネットワーク** | NordVPN による IP ローテーション | `vpn.py` |
| **セッション** | Cookie / LocalStorage 永続化（ログイン回数削減） | `browser.py` |

### 5.5 採用しなかった対策

| 対策 | 不採用の理由 |
|------|-------------|
| Canvas / WebGL 指紋ランダム化 | UA やデバイスとの不整合が生まれ、逆に検出されやすくなる |
| Referrer 偽装 | 対象サイトが Referrer ベースの検知を実施していない |
| プロキシプールローテーション | NordVPN で十分。プロキシプールは管理コストが高い |

---

## 6. レース名スクレイピング（netkeiba）

### 6.1 概要

JV-Data のレース名は正式名称（「3歳以上1勝クラス」等）だが、netkeiba では異なるレース名（「3歳以上障害未勝利」等）を使用している場合がある。`races.race_name_netkeiba` カラムに netkeiba 由来のレース名を補完する。

### 6.2 データソース

netkeiba のレース一覧ページ（公開ページ、ログイン不要）からレース名を取得する。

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

### 6.3 処理フロー

```text
1. DB 問い合わせ（対象範囲は --setup の有無で変わる）
   日次（デフォルト）:
     SELECT DISTINCT race_date FROM races
     WHERE race_name_netkeiba IS NULL
       AND race_date BETWEEN CURRENT_DATE - INTERVAL '3 days'
                     AND CURRENT_DATE + INTERVAL '3 days'
     ORDER BY race_date

   初回（--setup）:
     SELECT DISTINCT race_date FROM races
     WHERE race_name_netkeiba IS NULL
     ORDER BY race_date

2. 日付ごとにスクレイピング
   GET race_list.html?kaisai_date=YYYYMMDD
   → #RaceTopRace 内の a[href*="race_id="] を解析
   → (race_id, race_name) のペアを抽出

3. DB 更新
   UPDATE races SET race_name_netkeiba = :race_name
   WHERE race_id = :race_id

4. 次の日付へ（ランダム遅延 1.0〜3.0 秒）
```

### 6.4 冪等性と耐障害性

- **冪等**: 全レースの `race_name_netkeiba` が埋まっている日付はスクレイピング対象外
- **部分補完**: 1 日 12 レース中 1 件でも NULL なら、その日を再スクレイピング（ページ単位で全レース取得するため効率的）
- **耐障害性**: 1 日分の取得失敗でも全体を停止せず、ログに記録して次の日付へ進む
- **重複排除**: ページ内の同一 `race_id` リンクは `seen_ids` で除外

### 6.5 保存先

| テーブル | カラム | 型 | 説明 |
|---------|--------|-----|------|
| `races` | `race_name_netkeiba` | `VARCHAR(24)` | netkeiba 由来レース名（全角 12 文字） |

---

## 7. 談話スクレイピング（競馬ブック）

### 7.1 概要

競馬ブックの「厩舎の話」ページから、馬番ごとの談話データを取得し `race_entries_extra` テーブルに保存する。取得するカラムは `discourse_evaluation`（評価記号）、`stable_comment_source`（コメント出典）、`stable_comment`（コメント本文）、`stable_comment_date`（取得日）である。

### 7.2 race_id 変換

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

変換は `race_id_to_keibabook()` 関数（`keibabook.py`）で行う。DB には JV-Data 形式の race_id を保存し、競馬ブックへのアクセス時のみ変換する。

### 7.3 データソース

競馬ブックの談話ページ（会員限定）からデータを取得する。

```text
URL: https://s.keibabook.co.jp/cyuou/danwa/0/{kb_race_id}
（kb_race_id は競馬ブック形式に変換済みの ID）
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
- コメント出典 — 【】で囲まれた部分（例: 矢野助手）→ `stable_comment_source`
- コメント本文 — 【】の後ろの文章 → `stable_comment`

### 7.4 処理フロー

```text
1. 取得対象の決定（優先順位: --race-id > --date > 自動検出）
   a. --race-id: 指定レースのみ（JV-Data 形式）
   b. --date:    指定日の全 race_id を DB から取得
   c. 自動検出（対象範囲は --setup の有無で変わる）:
      race_entries の頭数と race_entries_extra の件数が不一致の race_id を検出
      日次（デフォルト）: ±3 日間の不完全なレース
      初回（--setup）:   全期間の不完全なレース

2. レースごとにスクレイピング
   race_id_to_keibabook() で JV-Data → 競馬ブック形式に変換
   GET /cyuou/danwa/0/{kb_race_id}
   → <table class="danwa"> をパース
   → 馬番ごとに (discourse_evaluation, stable_comment_source, stable_comment) を抽出

3. DB 保存（UPSERT）
   INSERT INTO race_entries_extra ... ON CONFLICT (race_id, horse_number) DO UPDATE SET ...
   → stable_comment_date は取得日（CURRENT_DATE）を設定

4. 次のレースへ（ランダム遅延 1.0〜3.0 秒）
```

### 7.5 冪等性と耐障害性

- **冪等**: UPSERT により同一 `(race_id, horse_number)` への再実行は上書き更新になる
- **不完全検出**: `race_entries`（出走馬）の頭数と `race_entries_extra`（談話）の件数を比較し、件数が一致しないレースを対象とする。談話が 0 件のレースだけでなく、部分的にしか取得できていないレースも再取得される
- **耐障害性**: 1 レース分の取得失敗でも全体を停止せず、ログに記録して次のレースへ進む

### 7.6 保存先

| テーブル | カラム | 型 | 説明 |
|---------|--------|-----|------|
| `race_entries_extra` | `discourse_evaluation` | `VARCHAR(20)` | 談話評価記号（◎○▲△× 等） |
| `race_entries_extra` | `stable_comment_source` | `VARCHAR(20)` | コメント出典（例: 矢野助手、中舘師） |
| `race_entries_extra` | `stable_comment` | `TEXT` | コメント本文 |
| `race_entries_extra` | `stable_comment_date` | `DATE` | 取得日 |

---

## 8. 実行方法

### 8.1 手動実行

```powershell
# Dockerコンテナのビルド
docker-compose build scraper

# スクレイピングの実行（1回実行して終了）
docker-compose run --rm scraper

# 特定のソースのみ実行
docker-compose run --rm -e SCRAPE_SOURCE=netkeiba scraper
```

### 8.2 定期実行（NAS タスクスケジューラ）

スクレイピングコンテナは Synology NAS 上で動作するため、**DSM のタスクスケジューラ**で定期実行する。設定手順は [05-operations.md](05-operations.md) の「2.3 NAS タスクスケジューラでの定期実行」を参照。

```bash
# NAS 上で実行されるスクリプト
cd /volume1/docker/jvstable
docker-compose run --rm scraper >> /volume1/docker/jvstable/logs/scraper-cron.log 2>&1
```

`load-data`（Windows 側、毎日 20:25）の完了後に動くよう、21:00 等に設定することを推奨する。

---

## 9. メリット・デメリット

### 9.1 メリット

| 項目 | 説明 |
|------|------|
| **64bit Python** | Playwright等のパフォーマンス向上 |
| **NordVPN統合** | IP変更によるレート制限回避が容易 |
| **環境分離** | スクレイピング専用環境で依存関係を管理 |
| **独立性** | JV-Link処理に影響を与えない |
| **再現性** | Dockerイメージで環境を固定化 |
| **スケーラビリティ** | 必要に応じて複数コンテナで並列実行可能 |

### 9.2 デメリット・注意事項

| 項目 | 説明 | 対策 |
|------|------|------|
| **NAS の Docker 環境が必要** | Synology NAS 上で Docker（Container Manager）が必要 | DSM から Container Manager をインストール |
| **ネットワーク設定** | NAS 上の Docker ネットワーク経由で PostgreSQL に接続 | docker-compose.yml で設定 |
| **NordVPN認証情報** | 環境変数で管理が必要（必須） | `.env`ファイルで管理（gitignoreに追加）、未設定時はエラー |
| **ログ管理** | コンテナとホストのログを統合 | ボリュームマウントで統合 |

---

## 10. セキュリティ考慮事項

### 10.1 認証情報の管理

- NordVPN認証情報は環境変数で管理
- `.env`ファイルをgitignoreに追加（既に設定済み）
- `.env.example`にテンプレートを追加（実装時に実施）

**`.env.example`への追加例**:

```bash
# NordVPN (スクレイピング用、必須)
NORDVPN_USERNAME=your_username
NORDVPN_PASSWORD=your_password

# スクレイピング設定
SCRAPE_SOURCE=all  # all, jra_course, track_index, external_rating
SCRAPE_RATE_LIMIT_SEC=2
```

- 本番環境ではシークレット管理サービス（例: Docker Secrets）を使用

### 10.2 ネットワークセキュリティ

- スクレイピングコンテナはPostgreSQLにのみ接続可能
- 外部への接続はNordVPN経由で保護
- 不要なポートは公開しない

---

## 11. 監視・ログ

### 11.1 ログ出力

- コンテナの標準出力・標準エラー出力をログファイルにリダイレクト
- `logs/scraper.log` に統合して管理
- admin-uiでログを参照可能にする

### 11.2 メトリクス

- スクレイピング実行回数・成功/失敗件数
- 実行時間・レート制限発生回数
- PostgreSQLへの書き込み件数

---

## 12. 関連ドキュメント

- 目的・スコープ: [01-policy-scope.md](01-policy-scope.md)
- 対象サイト・取得項目: [02-sources-fields.md](02-sources-fields.md)
- レート制限・エラー: [03-rate-errors.md](03-rate-errors.md)
- 保存先・スキーマ: [04-storage-schema.md](04-storage-schema.md)
- 運用: [05-operations.md](05-operations.md)
- テスト: [06-testing.md](06-testing.md)
- 起動方式・自動化: [../../operations/07-startup-automation.md](../../operations/07-startup-automation.md)
