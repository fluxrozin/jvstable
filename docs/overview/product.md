# プロダクト仕様

JRA-VAN Data Lab. SDK（JV-Link）を中心に競馬データを取得・変換し、PostgreSQL に格納する ETL アプリケーションである。出馬表中心の分析・予測基盤へデータを安定供給することを目的とする。

---

## 1. ビジョンと目的

### 1.1 ビジョン

JRA-VAN Data Lab. SDK（JV-Link）および補完的な外部ソースから競馬データを取得し、PostgreSQL スキーマに一貫した形式で保存する。出馬表を中心とした分析・予測基盤のデータ供給を担い、競馬予測AI等の下流システムに対し、**「過去数十年分の高品質な学習データ」と「開催当日のリアルタイムな状況データ」**の双方を安定供給する基盤となる。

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
| 対象レコード種別 | **蓄積系**: RA, SE, UM, KS, CH, BN, BR, CS, CK, O1〜O4, HR, H1, H6, DM, TM, HN, YS, RC, JG 等（O5/O6 はパースのみ・DB 投入しない。HC/WC は将来実装予定）。**速報系**: O1, H1, WH, WE, AV, JC, TC, CC 等 |
| 保存先 | PostgreSQL（スキーマ設計は [データベース設計](../database/README.md) を参照） |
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

コマンドの詳細な引数・オプションは [コマンドリファレンス](../operations/commands.md) を参照する。

### 3.1 スキーマ初期化（init-db）

テーブル・インデックス・トリガーを `schemas/init.sql` に基づいて自動作成する。既定では DB を再作成（完全初期化）し、`code_masters` のシードデータも投入する。

### 3.2 データ取得・保存（load-data）

指定期間のレース・出走馬・マスタ・オッズ等を JV-Link から取得し、DB に保存する。全 6 フェーズ（masters → pedigree → races → stats → odds → mining）を一連実行するほか、フェーズ単体での実行も可能である。`--setup` で 1986 年以降の全履歴を一括取得できる。`--phase` 省略かつ `--setup` 指定時は races → stats → odds → mining の 4 フェーズのみ実行される（masters と pedigree は別コマンドで個別に実行する）。mining フェーズ完了後、**apply-views** → **refresh-statistics** → **refresh-derived** が自動実行される。

### 3.3 code_masters シード更新（seed-code-masters）

`schemas/seeds/code_masters.sql` を既存 DB に冪等に投入する。SQL を更新した後に既存 DB へ反映する用途で使用する。

### 3.4 残留ゴースト検知（check-stubs）

7 日以上 `is_stub=TRUE` のままのレコードをテーブル別・件数付きで検知・表示する。データ品質モニタリングの定期実行で利用する。

### 3.5 対応データ種別

| データ種別 | 対象レコード | 保存先テーブル |
|------------|--------------|----------------|
| マスタ（masters） | UM, KS, CH, BN, BR, RC | horses, jockeys, trainers, owners, breeders, course_records |
| 血統（pedigree） | HN | breeding_horses |
| レース（races） | RA, SE, CS, DM, TM, JG, YS | races, race_entries, courses, dm/tm_mining_predictions |
| 出走別着度数（stats） | CK | race_entry_stats |
| オッズ・払戻（odds） | O1〜O4, HR, H1, H6 | odds, odds_win_history, payouts, races.post_ticket_pools |
| マイニング予想（mining） | DM, TM | dm_mining_predictions, tm_mining_predictions |

### 3.6 DB メンテナンスコマンド

| コマンド | 説明 |
|----------|------|
| `apply-views` | ビュー・マテリアライズドビューを作成・更新する |
| `apply-indexes` | 検索用インデックスを作成する |
| `seed-courses` | CSV からコースの手入力データを courses テーブルに反映する |
| `refresh-pedigree` | `pedigree_closure` テーブルを再構築する |
| `refresh-training-race-ids` | `training_records.race_id` を推定で更新する |
| `refresh-statistics` | 統計マテリアライズドビューを一括更新する |
| `refresh-derived` | 派生カラム（`interval_days`, `post_speed_figure` 等）を更新する |
| `check-integrity` | DB 内部の整合性チェックを実行する |
| `link-postponed` | 順延レースの `postponed_to_date` / `original_date` を一括設定する |

### 3.7 リアルタイム速報取得（realtime）

レース当日にオッズ・馬体重・確定値（着順・タイム・払戻）などの速報データをリアルタイムで取得する。各レースに対して発走前後の複数タイミングで取得し、既定 5 分間隔でポーリングする。

詳細は [コマンドリファレンス](../operations/commands.md) を参照する。

### 3.8 Web スクレイピング（scrape）

JV-Data に存在しない項目を Web サイト（netkeiba・競馬ブック・西田式）からスクレイピングで補完する。

詳細は [スクレイピング](../scraping/README.md) を参照する。

### 3.9 管理 UI（admin-ui）

データ運用の管理画面。ダッシュボード（テーブル統計）、コマンド実行、出馬表閲覧、ログ表示、エラーログ管理を提供する。FastAPI + HTMX + Alpine.js で構成される。

詳細は [管理 UI](../admin-ui/README.md) を参照する。

---

## 4. 非機能要件

| 項目 | 要件 |
|------|------|
| **無人運用** | ユーザーの操作（クリック等）を一切必要としない。JV-Link option=4 の利用、エラー時の入力待ち排除 |
| **安定性** | 長時間処理（数時間〜数日）におけるメモリリークや COM プロセスの不安定化を防ぐ |
| **エラー耐性（Fail-Soft）** | 個別のデータ不備（パースエラー等）で全体を停止させない。未知コード・欠損があっても可能な範囲でロードを継続 |
| **冪等性** | 何度リトライしてもデータが重複・破損しない。全テーブルで UPSERT を徹底 |
| **正確性** | JV-Data の仕様（`references`）に基づき、バイト位置・型・エンコーディングを正しく扱う |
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

- アーキテクチャ: [architecture.md](architecture.md)
- データソース: [data-sources.md](data-sources.md)
- 品質・テスト: [../development/testing.md](../development/testing.md)
- 運用ガイド: [../operations/](../operations/)
- コマンドリファレンス: [../operations/commands.md](../operations/commands.md)
- データベース設計: [../database/README.md](../database/README.md)
