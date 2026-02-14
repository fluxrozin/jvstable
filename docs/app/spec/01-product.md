# プロダクト仕様

競馬データ取得〜PostgreSQL 保存アプリケーションのビジョン、スコープ、機能一覧、非機能要件、受け入れ条件を定義する。データベース設計は `docs/database` に従う。

---

## 1. ビジョンと目的

### 1.1 ビジョン

JRA-VAN Data Lab. SDK（JV-Link）および補完的な外部ソースから競馬データを取得し、`docs/database` で定義した PostgreSQL スキーマに一貫した形式で保存する。出馬表を中心とした分析・予測基盤のデータ供給を担い、競馬予測AI等の下流システムに対し、**「過去数十年分の高品質な学習データ」と「開催当日のリアルタイムな状況データ」**の双方を安定供給する基盤となる。

### 1.2 目的

| 目的 | 説明 |
|------|------|
| **データの正本化** | JV-Data を正本（Single Source of Truth）とし、設計書通りの正規化された状態で格納する |
| **完全性と再現性** | 途中停止しても再実行（Resume）が可能であり、何度実行しても結果が同じになる（冪等性）ことを保証する |
| **運用の無人化** | GUI ダイアログや手動介入を排除し、タスクスケジューラによる完全自動運用を実現する |
| **運用のしやすさ** | コマンドラインまたはスケジュール実行で、初期化・取得・更新を安全に実行できる |

---

## 2. スコープ

### 2.1 対象範囲

| 項目 | 内容 |
|------|------|
| データソース（主） | JV-Link (JV-Data) を一次ソースとする |
| データソース（副） | JV-Data に存在しない特定項目の Web スクレイピング（netkeiba・競馬ブック・西田式） |
| 対象レコード種別 | **蓄積系**: RA, SE, UM, KS, CH, BN, BR, CS, CK, O1〜O6, HR, H1, H6, HC, WC, DM, TM, HN, YS, RC, JG 等。**速報系**: O1, H1, WH, WE, AV, JC, TC, CC 等 |
| 保存先 | PostgreSQL（`docs/database` のスキーマ）。接続情報は環境変数で指定 |
| 実行環境 | Windows + Python 3.13（64bit）。JV-Link COM は C# ブリッジ（32bit）が処理する |
| リアルタイム運用 | 開催当日のオッズ・票数・変更情報の時系列取得（インターバル実行） |
| 利用者 | 開発者・運用者が CLI またはスクリプトから実行。一般ユーザ向け UI は対象外 |

### 2.2 対象外

| 項目 | 内容 |
|------|------|
| 秒単位の配信 | WebSocket 等を用いた秒単位のリアルタイム同期は対象外（5 分間隔のポーリング） |
| 網羅的スクレイピング | サイト全体のクローリングは行わず、JV-Data の欠損補完に留める |
| 他 DB・クラウドサービス | 保存先は PostgreSQL に限定 |

---

## 3. 機能一覧

### 3.1 スキーマ初期化（init-db）

| 項目 | 説明 |
|------|------|
| 機能 | テーブル・インデックス・トリガーを自動作成 |
| 実行方法 | `uv run jvstable init-db` |
| 動作 | `schemas/init.sql` を読み込んで DDL を実行。既定では DB を再作成（完全初期化）する。`--no-recreate-database` で既存 DB にスキーマのみ適用可能 |
| code_masters シード | 既定で `schemas/seeds/code_masters.sql` を投入。`--no-seed-code-masters` で省略可能 |
| 受け入れ条件 | 設計書で定義された全テーブルが作成され、必要なインデックス・FK が存在する |

### 3.2 データ取得・保存（load-data）

| 項目 | 説明 |
|------|------|
| 機能 | 指定期間のレース・出走馬・マスタ・オッズ等を JV-Link から取得し、DB に保存 |
| 実行方法 | `uv run jvstable load-data --start-date YYYY-MM-DD --end-date YYYY-MM-DD [オプション]` |
| phase | `--phase` 省略時は一連実行（通常モードは masters → pedigree → races → stats → odds → mining の全6フェーズ。`--setup` 時は races → stats → odds → mining の4フェーズ）。`--phase masters/pedigree/races/stats/odds/mining` で単体指定可能 |
| --setup | option=4（セットアップ）で 1986 年以降の全履歴を一括取得 |
| --courses | 競馬場コードをカンマ区切りで指定（例: `--courses 01,05`） |
| 受け入れ条件 | 指定期間のデータが races / race_entries / odds 等に冪等に保存される |

### 3.3 code_masters シード更新（seed-code-masters）

| 項目 | 説明 |
|------|------|
| 機能 | `schemas/seeds/code_masters.sql` を既存 DB に投入（冪等） |
| 実行方法 | `uv run jvstable seed-code-masters` |
| 用途 | code_masters.sql を更新した後、既存 DB にだけ反映したい場合 |

### 3.4 残留ゴースト検知（check-stubs）

| 項目 | 説明 |
|------|------|
| 機能 | 7 日以上 `is_stub=TRUE` のままのレコードを検知 |
| 実行方法 | `uv run jvstable check-stubs` |
| 出力 | テーブル別・件数付きで表示 |
| 用途 | データ品質モニタリング、定期実行でゴースト滞留を検知 |

### 3.5 対応データ種別

| データ種別 | 対象レコード | 保存先テーブル |
|------------|--------------|----------------|
| マスタ（masters） | UM, KS, CH, BN, BR, RC | horses, jockeys, trainers, owners, breeders, course_records |
| 血統（pedigree） | HN | breeding_horses |
| レース（races） | RA, SE, CS, HC, WC, DM, TM, JG, YS | races, race_entries, courses, training_records, dm/tm_mining_predictions |
| 出走別着度数（stats） | CK | race_entry_stats |
| オッズ・払戻（odds） | O1〜O6, HR, H1, H6 | odds, odds_win_history, payouts, races.post_ticket_pools |
| マイニング予想（mining） | DM, TM | dm_mining_predictions, tm_mining_predictions |

### 3.6 DB メンテナンスコマンド

| コマンド | 説明 |
|----------|------|
| `apply-views` | `schemas/views.sql` を実行し、分析用ビュー・マテリアライズドビューを作成・更新する。mining フェーズ後に自動実行される |
| `apply-indexes` | `schemas/indexes.sql` を実行し、検索用インデックスを作成する |
| `seed-courses` | CSV からコースの手入力データ（直線距離・高低差等）を courses テーブルに反映する。races フェーズ後に自動実行される |
| `refresh-pedigree` | `pedigree_closure` テーブルを再構築する（3〜5 代まで指定可能） |
| `refresh-training-race-ids` | `training_records.race_id` を推定で更新する |
| `refresh-statistics` | 統計マテリアライズドビュー（mv_horse_statistics 等）を一括更新する。mining フェーズ後に自動実行される |
| `refresh-derived` | 派生カラム（`interval_days`, `post_speed_figure` 等）を更新する |
| `check-integrity` | DB 内部の整合性チェック（race_date 不一致・重複検知）を実行する |
| `link-postponed` | 順延レースの `postponed_to_date` / `original_date` を一括設定する |

### 3.7 リアルタイム速報取得（realtime）

| 項目 | 説明 |
|------|------|
| 機能 | レース当日にオッズ・馬体重・確定値（着順・タイム・払戻）などの速報データをリアルタイムで取得する |
| 実行方法 | `uv run jvstable realtime [オプション]` |
| API | `JVRTOpen`（リアルタイム系）を使用。レース単位で取得する |
| 取得タイミング | 各レースに対して 3 回取得: 発走60分前（first）、発走30分前（second: +馬体重）、発走後40分（result: 確定値） |
| ポーリング | 既定 5 分間隔。`--once` で 1 回実行して終了 |
| 詳細 | [10-realtime-command.md](10-realtime-command.md) 参照 |

### 3.8 Web スクレイピング（scrape）

| 項目 | 説明 |
|------|------|
| 機能 | JV-Data に存在しない項目を Web サイトからスクレイピングで補完する |
| 実行方法 | `uv run jvstable scrape [オプション]` |
| 対象サイト | netkeiba（レース名）、競馬ブック（厩舎の話・談話・調教短評）、西田式（スピード指数） |
| 保存先 | `races.race_name_netkeiba`、`race_entries_extra`、`race_entries.post_speed_figure_nishida` |

コマンドの詳細オプションは [../operations/02-commands.md](../operations/02-commands.md) を参照する。

### 3.9 管理 UI（admin-ui）

| 項目 | 説明 |
|------|------|
| 機能 | データ運用の管理画面。ダッシュボード（テーブル統計）、コマンド実行、出馬表閲覧、ログ表示、エラーログ管理を提供する |
| 技術 | FastAPI + HTMX + Alpine.js |
| 詳細 | [../extension/05-admin-ui.md](../extension/05-admin-ui.md) 参照 |

---

## 4. 非機能要件

| 項目 | 要件 |
|------|------|
| **無人運用** | ユーザーの操作（クリック等）を一切必要としない。JV-Link option=4 の利用、エラー時の入力待ち排除 |
| **安定性** | 長時間処理（数時間〜数日）におけるメモリリークや COM プロセスの不安定化を防ぐ |
| **エラー耐性（Fail-Soft）** | 個別のデータ不備（パースエラー等）で全体を停止させない。未知コード・欠損があっても可能な範囲でロードを継続 |
| **冪等性** | 何度リトライしてもデータが重複・破損しない。全テーブルで UPSERT を徹底 |
| **正確性** | JV-Data の仕様（`docs/references`）に基づき、バイト位置・型・エンコーディングを正しく扱う |
| **一貫性** | レース単位でトランザクションを切り、races と race_entries の整合性を保つ |
| **リソース管理** | 大量期間の一括取得時は chunk 単位でコミット・リソース解放 |
| **タイムゾーン** | 日時型は `TIMESTAMP WITH TIME ZONE` を使用し、JST として扱う |
| **JV-Link 排他** | JV-Link API への同時アクセスを避け、シングルインスタンスでの実行を保証 |

---

## 5. 受け入れ条件

| 機能 | 受け入れ条件 |
|------|-------------|
| **init-db** | 設計書の DDL がエラーなく実行され、指定 DB にスキーマが存在する |
| **load-data（races）** | 指定期間の RA/SE が取得され、races / race_entries に冗長フィールドを含めて保存される |
| **マスタ** | 参照される horse_cd, jockey_cd 等がマスタに存在しない場合は、ゴーストレコードが作成され、FK エラーで停止しない |
| **UPSERT** | 同一期間で再実行してもデータが二重にならない |
| **リトライ** | JVOpen 一時エラー時に 1s / 2s / 4s 待機後に再試行される |
| **ログ** | 成功・失敗・スキップ件数がログファイルに記録され、運用監視ができる |
| **メトリクス** | load-data 実行後に取得レコード数・所要時間等が JSON 形式でログに出力される |

---

## 6. 関連ドキュメント

- アーキテクチャ: [02-architecture.md](02-architecture.md)
- データソース: [03-data-sources.md](03-data-sources.md)
- 品質・テスト: [04-quality-testing.md](04-quality-testing.md)
- 運用ガイド: [../operations/](../operations/)
- データベース設計: [../../database/00-index.md](../../database/00-index.md)
