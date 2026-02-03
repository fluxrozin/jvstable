# 操作ガイド

PostgreSQL の準備からスキーマ初期化・データ取得までの手順をまとめたものである。初回セットアップと日常運用の参照用とする。

---

## 目次

| # | 章 | 内容 |
|---|-----|------|
| 1 | [準備](#1-準備) | 前提条件・PostgreSQL・環境変数・依存関係 |
| 2 | [スキーマの管理](#2-スキーマの管理) | init-db・マイグレーション（既存DB）・code_masters シード |
| 3 | [データの取得（load-data）](#3-データの取得load-data) | 実行順序・初回構築・通常更新・増分・phase 別の動き・メトリクス |
| 4 | [補助処理](#4-補助処理) | 血統閉包・統計マテリアライズドビュー・データ取得の役割 |
| 5 | [コマンド一覧](#5-コマンド一覧) | CLI と Alembic の一覧・主なオプション |
| 6 | [運用パターン（シナリオ別）](#6-運用パターンシナリオ別) | 初回セットアップ・定期実行・初回フルロード・障害時・シード更新・マイグレーション |
| 7 | [参考](#7-参考) | JVData のデータ種別・option・マスタと種別・ボトルネック診断・audit-load |
| 8 | [関連ドキュメント](#8-関連ドキュメント) | README・TROUBLESHOOTING・DevOps |

---

## 1. 準備

### 1.1 前提条件

- **Python**: 3.10 以上（JV-Link でデータ取得する場合は **32bit Python** 必須）
- **uv**: パッケージ管理・実行（`uv run` でコマンド実行）
- **PostgreSQL**: 18 推奨（Docker またはローカル）
- **JV-Link**: データ取得時のみ必要（JRA-VAN Data Lab. SDK に含まれる）

### 1.2 PostgreSQL の準備

詳細は **[../postgresql-server.md](../postgresql-server.md)** を参照。要点のみ示す。

**docker-compose で動かす場合**

プロジェクトルートの `docker-compose.yml` を使う。`.env` を用意したうえで次を実行する。

```bash
docker-compose up -d
```

**接続確認**: 後述の `.env` の値でクライアント（`psql` 等）から接続できることを確認する。

### 1.3 環境変数（.env）

`.env.example` をコピーして `.env` を作成し、`DB_HOST` / `DB_PORT` / `DB_NAME` / `DB_USER` / `DB_PASSWORD` を編集する。変数一覧・説明は [postgresql-server.md](../postgresql-server.md) の 1.1 を参照。

```bash
cp .env.example .env
# .env を編集
```

### 1.4 依存関係のインストール

```bash
uv sync
```

---

## 2. スキーマの管理

### 2.1 スキーマの初期化（init-db）

初回、またはスキーマを一から作り直すときに実行する。

```bash
uv run python -m jvstable.cli init-db
```

- **常に完全初期化**: public 内のテーブル・ビュー・マテリアライズドビューをすべて DROP してから init.sql を再実行するため、**既存データはすべて削除される**。あわせて **code_masters のシードを投入する**。既存データを残すオプションはない（設計方針: スキーマ変更時は DB 再作成）。
- code_masters のシードを投入したくない場合は `--no-seed-code-masters` を付ける。

```bash
uv run python -m jvstable.cli init-db                              # 完全初期化＋code_masters シード（既定）
uv run python -m jvstable.cli init-db --no-seed-code-masters       # シードを投入しない
```

**init-db で作成されるテーブル**

`init-db` 実行時、`schemas/init.sql` により設計書で定義されたベーステーブルが作成される（`CREATE TABLE IF NOT EXISTS`）。パーティション親テーブルの子パーティションは同一 init.sql 内の `DO $$ ...` で作成される。

| 区分 | テーブル | 設計書 |
|------|----------|--------|
| **マスタ** | breeders, owners, jockeys, trainers, horses, courses, course_records, code_masters, jockey_transfers | [10-tables-master.md](../database/10-tables-master.md) |
| **レース** | races, race_entries, race_entries_extra, race_events, race_entry_snapshots | [11-tables-races.md](../database/11-tables-races.md) |
| **オッズ** | odds, odds_win_history, payouts, ticket_counts, ticket_counts_history, ticket_sales_history | [12-tables-odds.md](../database/12-tables-odds.md) |
| **補助** | training_records, pedigree_closure, error_logs, audit_logs, dm_mining_predictions, tm_mining_predictions, etl_watermarks | [13-tables-auxiliary.md](../database/13-tables-auxiliary.md) |

- **パーティション**: race_entries, race_events, race_entry_snapshots, odds_win_history, ticket_counts_history, ticket_sales_history はレンジパーティションを持ち、init.sql 内の `DO $$ ...` で子パーティションを作成する。
- **マテリアライズドビュー**（mv_horse_statistics 等）: 設計書にはあるが init.sql では作成しない。必要に応じて別途作成する。
- **完全初期化**（常にこの動作）: public 内のマテリアライズドビュー・ビュー・テーブルを**すべて DROP**（パーティション子は親 DROP で連鎖削除）してから init.sql が実行される。カラム名・テーブル名変更後も古いオブジェクトは残らない。

### 2.2 スキーマ変更（マイグレーション・既存DB）

**既存DBにデータを残したままカラム追加等を行う**場合は **Alembic** を使う。新規環境は従来どおり `init-db`（init.sql）で作成する。

| 用途 | 手段 | コマンド例 |
|------|------|------------|
| **新規環境** | init.sql を実行 | `uv run python -m jvstable.cli init-db` |
| **既存DBへスキーマ変更を適用** | Alembic でリビジョンを適用 | プロジェクトルートで `uv run alembic upgrade head` |

**初回のみ（既存DBがすでに現行 init.sql 相当のスキーマの場合）**

1. プロジェクトルートで `.env` が有効であることを確認する。
2. 既存DBが「現行スキーマ」と一致していることを確認する。
3. Alembic の履歴を「ベースライン適用済み」とマークする: `uv run alembic stamp head`

**スキーマを変更するときの流れ**

1. 設計書と `schemas/init.sql` を更新する。
2. `alembic/versions/` に新しいリビジョン（例: `002_add_xxx.py`）を追加する。
3. **既存DB**には `uv run alembic upgrade head` で適用する。
4. **新規環境**は **`init-db` だけ**でよい。init-db で読み込む init.sql が常に「現在のスキーマ」なので、新規で立てるDBは init-db だけで揃う。`alembic stamp head` は、その環境で後から `alembic upgrade head` を実行する可能性がある場合にだけ「適用済み」と記録しておくために使う（省略してよい）。

**リファクタリング時に履歴をクリア（スカッシュ）する運用**も可能である。その場合は [06-roadmap.md](06-roadmap.md) §7.2.5 および設計ルール（database-design.mdc §16）を参照する。

### 2.3 code_masters のシードだけ更新する

**schemas/seeds/code_masters.sql** を更新したあと（例: JV-Data で新コードが追加され、90-code-reference.md とシードを同期した場合）、**既存DBにだけ反映したいとき**は `seed-code-masters` を実行する。

```bash
uv run python -m jvstable.cli seed-code-masters
```

- **init-db は使わない**: init-db は常に完全初期化のため、既存の races / race_entries 等はすべて消える。code_masters だけ更新したい場合は `seed-code-masters` のみ実行する。
- **冪等**: 同一内容を再実行しても問題ない（ON CONFLICT DO UPDATE）。

---

## 3. データの取得（load-data）

**Windows（32bit Python）** で JV-Link を使って実行する。指定期間のレース・出走馬・マスタ・オッズ等を取得し、DB に保存する。

### 3.1 実行順序の推奨（手順の原則）

**マスタを一番最初に実行する**ことを推奨する。

| 順序 | フェーズ | 内容 |
|------|----------|------|
| **1** | **masters** | 馬・騎手・調教師・馬主・生産者（DIFF→DIFN）を取得。完了後に pedigree_closure を自動再構築する。 |
| **2** | races → odds → mining | レース・出走馬を取得したあと、同一期間でオッズ・払戻・票数、続けてデータマイニング予想（DM/TM）を取得する。`--phase` 省略で一連実行、または `--phase races` / `--phase odds` / `--phase mining` で個別に実行する。 |

**理由**: マスタを先に流すと、race_entries の冗長化フィールド（騎手名・調教師名等）が正しく入る。スタブが減り、pedigree_closure もマスタ投入直後に揃う。後から masters を流すことも可能（ゴーストレコードで不足分を補う）が、既に投入済みの race_entries の冗長化フィールドは更新されない。

### 3.2 初回構築（推奨）

レース・出走馬・オッズ・マイニングを**全期間**、マスタを**1986年以降**揃える場合は、**上記の順序に従い**、まず**マスタを1回**取得したあと、**レース・出走馬→オッズ→マイニング**を取得する。`--phase` を省略するとレース・出走馬→オッズ→マイニングを一連で実行する。

```bash
# 1. マスタを1回だけ取得（DIFF → DIFN）。--setup で option=4、1986年以降の全履歴を一括取得
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 1986-01-01 --phase masters --setup

# 2. レース・出走馬→オッズ→マイニングを一連で取得（--setup で option=4、保持期間制限を避ける）
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 2025-12-31 --setup
```

**フェーズを分けて実行する場合**

```bash
# 1. マスタを1回だけ取得（DIFF → DIFN）。--setup で option=4、1986年以降の全履歴を一括取得
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 1986-01-01 --phase masters --setup

# 2. レース・出走馬を全期間で取得（--setup で option=4、保持期間制限を避ける）
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 2025-12-31 --phase races --setup

# 3. オッズ・払戻・票数を同じ期間で取得
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 2025-12-31 --phase odds --setup

# 4. マイニング予想（DM/TM）を同じ期間で取得
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 2025-12-31 --phase mining --setup
```

- **フェーズ省略時**: 同一期間で **races → odds → mining** を順に実行する。マスタは含めず、初回は別途 `--phase masters --setup` を1回実行する。
- **マスタ**: DIFF（旧フォーマット）→ DIFN（新フォーマット）の順に取得し、同一キーで UPSERT する。初回は **`--setup` を付ける**と option=4 となり 1986年以降の全履歴を一括取得する。1回実行すればよい。**期間指定**は JV-Link の fromtime と進捗キー（レジューム用）に使われる。option=4 では実質「全履歴」が返るため日付は任意でも動くが、**進捗の一貫性・レジュームのため `1986-01-01 ～ 1986-01-01` に揃えることを推奨**する（別の日付だと別キーとなり、前回の続きから再開されない）。
- **RACE**: `--setup` を付けると option=4（セットアップ）で 1986年以降の中央・地方・海外の全履歴を一括取得する。
- 5年を超える期間は分割実行を推奨する（6.1 参照）。その場合もマスタは1回でよい。

### 3.3 通常更新（日次・週次）

`--setup` は付けず、取得したい期間を指定する。**実行順序の推奨**に従い、新規騎手・調教師等が増えたタイミングでは必要に応じて先に `--phase masters` を実行してから、レース・オッズを取得する。

```bash
uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-12-31
```

- **フェーズ省略時**: 指定期間で **races → odds → mining** を順に実行する。レース・出走馬・オッズ・マイニングを一括で取り込める。
- レース・出走馬のみ、オッズのみ、マイニングのみに絞る場合は `--phase races` / `--phase odds` / `--phase mining` を指定する。
- **重要**: `--phase odds` および `--phase mining` を単体で実行する場合は、対象の race_id が **races に既に存在する場合のみ**保存する。先に同じ期間で `--phase races` を実行しておく必要がある。

### 3.4 増分取得（--incremental）

`--incremental` を指定すると、**DB に記録した水準以降のデータのみ**を取得する。日次・週次で「前回以降の差分だけ流したい」場合に使う。

**期間の指定**: **`--incremental` あり**のときは開始日は **DB の水準で自動**、**なし**のときは **`--start-date` / `--end-date` を手動で指定**する。

```bash
# 例: DB の最大日付（またはマスタ最終取得日時）～ 指定終了日まで取得（--start-date は無視される）
uv run python -m jvstable.cli load-data --start-date 2020-01-01 --end-date 2025-02-03 --incremental
```

- **--end-date は必須**である。取得範囲の終了日を指定する。開始側は DB の水準が使われるため、`--start-date` は増分時は無視される。
- **phase=masters**: 水準は `etl_watermarks` テーブルの `phase='masters'` の `last_fetched_at`。行が無い（初回）の場合はエラーとなり「初回は --incremental なしで実行してください」と案内される。正常終了時に `last_fetched_at` が更新される。
- **phase=races / odds / mining**: 水準は `races.date` の **MAX**。1件も無い（空 DB）の場合はエラーとなる。MAX の日を含めて再取得する（取りこぼし防止）。
- **注意**: 手動で過去データを削除したあと `--incremental` だけを使うと、削除した範囲が欠損する。その場合は `--incremental` なしで該当期間を再度指定して取得する。
- 詳細な設計・決定事項は [06-roadmap.md](06-roadmap.md) §7.2.2 および [05-considerations.md](05-considerations.md) C10 を参照する。

### 3.5 その他の指定・メトリクス

| 目的 | 例 |
|------|-----|
| レース・出走馬→オッズ→マイニングを一連で実行（既定） | `--phase` 省略 |
| 競馬場を限定 | `--courses 01,05,10` |
| レース・出走馬のみ | `--phase races` |
| オッズ・払戻・票数のみ | `--phase odds` |
| マイニング予想（DM/TM）のみ | `--phase mining` |
| マスタのみ | `--phase masters` |
| ログをファイルに出力 | `--log-file logs/load.log` |

- 同一期間を再実行しても UPSERT のため二重にならない。
- 5 年を超える期間を指定すると警告が出る。5 年ずつ分割実行することを推奨する。
- **メトリクス（METRICS）**: load-data 実行後、phase 完了ごとおよび run 最後に **JSON 1 行**がログに出力される（行頭は `METRICS`）。取得レコード数（種別別）・所要時間・incremental 等を含む。`grep "METRICS " logs/jvstable.log` でメトリクス行のみ抽出可能。集計フォーマットは [06-roadmap.md](06-roadmap.md) §7.2.3 を参照。

### 3.6 phase=odds の所要時間と増分ロードの推奨

- **過去一括**: `--phase odds` で 1 年分を流すと、環境にもよるが **おおむね 3〜4 時間** かかることがある。主な時間は「パース+DB」（INSERT … ON CONFLICT）であり、O3（ワイド等）・O2（馬連等）・O1（単複枠＋履歴）の順に 1 ファイルあたりの処理が重い。
- **推奨運用**: 初回は過去期間で一括取得してもよいが、**日常運用では直近数日〜1 週間の増分のみ**を短い間隔で流すことを推奨する。増分のみにすると所要時間が短く、体感も軽くなる。
- **ログでの分析**: DEBUG ログを有効にすると、ファイル切替時に「1ファイル内 投入行数: odds=…, odds_win_history=…, payouts=…, ticket_counts=…」が出力され、重いファイルの行数把握に使える。また 1 秒を超えるバッチ投入ごとに「odds batch N rows in X.Xs」が出力され、DB 投入のボトルネック確認に使える。
- **2並列バッチ**: 5,000 行以上の odds / odds_win_history フラッシュ時、内部で 2 本の DB 接続に分割して並列投入する。PostgreSQL が 2 コア以上使える環境では、1 バッチあたりの所要時間がおおむね半減する想定である。
- **今後の検討**: さらに短縮したい場合は、新規 DB 構築時に `odds` の UNIQUE を `(race_id, odds_type, (horse_numbers::text))` のように式インデックスに変更し、ON CONFLICT の比較コストを下げる案がある（スキーマ変更が必要なため、既存 DB のマイグレーションは行わない方針の場合は新規のみ）。

### 3.7 load-data の処理の流れ（phase 別）

- **フェーズ省略時（既定）**: 同一期間で **races → odds → mining** を順に実行する。マスタは含めない。
- **phase=masters**: データ種別は **DIFF**（旧フォーマット）→ **DIFN**（新フォーマット）の順で開く。処理するレコード種別は **UM（馬）・KS（騎手）・CH（調教師）・BN（馬主）・BR（生産者）の 5 種のみ**。HN（繁殖馬マスタ）・SK（産駒マスタ）・**COMM（CS＝コース）・SLOP（HC＝坂路調教）・WOOD（WC＝ウッドチップ調教）**はこの phase では取得・処理しない（これらは RACE ストリーム由来で、phase=races / phase=odds 実行時に **courses** および **training_records** に格納する）。`--setup` 時は DIFF（option=4）で 1986 年以降の全履歴、DIFN（option=4）で 2023 年 8 月以降を取得 → UPSERT。通常更新時は DIFF/DIFN とも option=1 で前回分からの増分を取得 → UPSERT。**完了後に pedigree_closure（血統閉包）を自動で再構築する**。
- **phase=races**: RACE（option=1 または 4）を開き、RA/SE を races・race_entries に登録。RACE ストリーム内に CS/HC/WC があれば随時 courses / training_records に格納する。続けて **COMM**（CS＝コース）・**SLOP**（HC＝坂路調教）・**WOOD**（WC＝ウッドチップ調教）を**別ストリームとして開き**、CS を **courses** に、HC/WC を **training_records** に格納する。UM/KS/CH/BN/BR はこの phase では登録しない。
- **phase=odds**: RACE を開き、O1〜O4/HR/H1 等を登録。レース・出走馬は取得しない。CS/HC/WC は phase=odds ではスキップするため、**courses / training_records への格納は phase=races 実行時のみ**行う。
- **phase=mining**: データ種別 **MING** を開き、レコード種別 **DM**（データマイニング予想）・**TM**（ターゲットマイニング予想）を **dm_mining_predictions** / **tm_mining_predictions** に格納する。レース・出走馬・オッズは取得しない。**races に存在する race_id の予想のみ**を保存する（存在しない race_id はスキップ）。同一期間で先に `--phase races` を実行しておく必要がある。

**複数期間に分けて取り込む場合**（例: 5年分を1年ずつ5回）は、**実行順序の推奨**に従い、**最初にマスタを1回だけ** `--phase masters` で実行する。続けて各期間では `--phase` 省略（races→odds→mining 一連）または `--phase races` / `--phase odds` / `--phase mining` をそれぞれ実行する。マスタを毎回流す必要はない。

---

## 4. 補助処理

### 4.1 pedigree_closure（血統閉包）の再構築

- **構築元**: 閉包は **horses テーブル（UM の sire_cd / dam_cd）のみ**から、ストアドプロシージャで再帰的に 5 代まで構築する。HN・SK は使用しない。
- **自動実行**: `load-data --phase masters` を実行すると、マスタ（UM/KS/CH/BN/BR）投入完了後に **pedigree_closure が自動で再構築**される。通常は手動実行不要である。
- **手動実行**: マスタを流さずに閉包だけ更新したいとき（例: 日次バッチで閉包だけ再計算する場合）は、次を実行する。

```bash
uv run python -m jvstable.cli refresh-pedigree
```

- テーブル定義・プロシージャの詳細は [../database/13-tables-auxiliary.md](../database/13-tables-auxiliary.md) を参照する。

### 4.2 統計マテリアライズドビューの更新

- **対象**: views.sql で定義された mv_horse_statistics, mv_jockey_statistics 等の統計マテリアライズドビュー。
- **実行タイミング**: load-data で race_entries を投入した後や、日次バッチ後に実行する。
- **手動実行**: 次を実行する（psql が使えない環境では CLI を使用する）。

```bash
uv run python -m jvstable.cli refresh-statistics
```

- プロシージャの定義は [../database/13-tables-auxiliary.md#統計マテリアライズドビュー](../database/13-tables-auxiliary.md#3-統計マテリアライズドビュー) を参照する。

### 4.3 データ取得の役割分担

| 役割 | 手段 | 実行例 |
|------|------|--------|
| 過去データの蓄積 | **load-data**（本 CLI） | 日次バッチ、週次、手動で期間指定 |
| 当日・発売中の継続取得 | 別プログラム（スケジュール用） | タスクスケジューラで数分間隔（未実装） |

load-data は過去のデータを蓄積させる用である。当日オッズの時系列を複数時点で残す場合は、別プログラムを想定している。

---

## 5. コマンド一覧

| コマンド | 説明 | 主なオプション |
|----------|------|----------------|
| `init-db` | スキーマを初期化する（常に完全初期化） | `--no-seed-code-masters`（シードを投入しない）, `--log-file` |
| `seed-code-masters` | code_masters にシードを投入する（冪等）。**schemas/seeds/code_masters.sql を更新したあと、既存DBにだけ反映したいとき**に実行する（init-db は使わない。全データが消えるため） | `--log-file` |
| `load-data` | 指定期間のデータを取得して保存する。フェーズ省略時はレース・出走馬→オッズ→マイニングを一連で実行。phase=masters 時は完了後に pedigree_closure を自動再構築する。`--incremental` で DB 水準以降のみ取得可能 | `--start-date`, `--end-date`（必須）, `--courses`, `--phase`, `--setup`, `--incremental`, `--log-file` |
| `refresh-pedigree` | pedigree_closure（血統閉包）だけを再構築する。load-data --phase masters 時は自動実行されるため、閉包だけ更新したいとき用 | `--log-file` |
| `apply-views` | views.sql を実行し、分析用ビュー・統計マテリアライズドビューを作成または更新する。init-db 実行後に実行する（psql が使えない環境向け） | `--file`（省略時: schemas/views.sql）, `--log-file` |
| `apply-indexes` | indexes.sql を実行し、検索用インデックスを作成する。load-data 後に実行すると大量ロードが高速になる（psql が使えない環境向け） | `--file`（省略時: schemas/indexes.sql）, `--log-file` |
| `refresh-statistics` | 統計マテリアライズドビュー（mv_horse_statistics 等）を一括更新する。load-data や日次バッチ後に実行する（psql が使えない環境向け） | `--log-file` |
| `check-stubs` | 残留ゴースト（7 日以上 is_stub=TRUE）を検知する | `--log-file` |
| `audit-load` | 指定 phase のロード処理件数とDB件数を照合する（races/odds/masters/mining） | `--phase`（races/odds/masters/mining。既定: races）, `--progress-key`, `--log-file` |

**スキーマ変更（既存DB）**: プロジェクトルートで `uv run alembic upgrade head` を実行すると、未適用のマイグレーションが適用される。初回は「現行スキーマ適用済み」の場合は `uv run alembic stamp head` を実行する。詳細は 2.2 を参照。

`--log-file` を省略した場合は `logs/jvstable.log` に出力する（コンソールにも出る）。

---

## 6. 運用パターン（シナリオ別）

### 6.1 初回データ取得（フルロード）

初回にレース・出走馬・オッズ・マイニングを取得する手順である。3.1「実行順序の推奨」に従い、**マスタを最初に1回** `--phase masters --setup` で取得したあと、レース・出走馬→オッズ→マイニングを取得する。短期（例: 直近 1 年）なら一括、**5 年超**の場合は期間を分割して実行する（5 年超は警告が出るため推奨）。

**短期（例: 直近 1 年）を一括で取得する場合**

```bash
# 1. マスタを1回だけ（option=4、1986年以降の全履歴）
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 1986-01-01 --phase masters --setup

# 2. レース・出走馬→オッズ→マイニングを一連で取得
uv run python -m jvstable.cli load-data --start-date 2024-01-01 --end-date 2025-12-31 --setup
```

**長期（5 年超）を分割して取得する場合**

5 年を超える期間は 1 年ずつ（または 5 年ずつ）に分けて実行する。

```bash
# 1. マスタを1回だけ
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 1986-01-01 --phase masters --setup

# 2. 各年でレース・出走馬→オッズ→マイニングを一連で取得（例: 2020年～2024年）
uv run python -m jvstable.cli load-data --start-date 2020-01-01 --end-date 2020-12-31 --setup
uv run python -m jvstable.cli load-data --start-date 2021-01-01 --end-date 2021-12-31 --setup
uv run python -m jvstable.cli load-data --start-date 2022-01-01 --end-date 2022-12-31 --setup
uv run python -m jvstable.cli load-data --start-date 2023-01-01 --end-date 2023-12-31 --setup
uv run python -m jvstable.cli load-data --start-date 2024-01-01 --end-date 2024-12-31 --setup
```

- フェーズを分ける場合は `--phase races --setup` / `--phase odds --setup` / `--phase mining --setup` を各期間で個別に実行する。
- UPSERT のため、同じ期間を再実行しても二重にならない。

### 6.2 定期実行（例: 毎日 1 回）

- **手動で期間を指定する**: 取得したい開始日・終了日を `--start-date` / `--end-date` で指定する。例（PowerShell）: `uv run python -m jvstable.cli load-data --start-date $start --end-date $end`
- **前回以降の差分だけ取得する**: `--incremental` を付けると、DB の水準（races.date の MAX またはマスタの最終取得日時）以降のみ取得する。開始日は自動で `--start-date` は無視されるが、CLI 上は **`--start-date` と `--end-date` の両方が必須**のため、任意の開始日と取得したい終了日を指定する。例: `uv run python -m jvstable.cli load-data --start-date 2020-01-01 --end-date 2025-02-03 --incremental`（§3.4 参照）

### 6.3 障害時・データの再投入

- **DB 接続エラー**: `.env` と PostgreSQL の稼働・ファイアウォールを確認する。
- **データ不整合**: 該当期間で `load-data` を再実行すれば、UPSERT で上書きされる。**増分運用（`--incremental`）中に欠損が出た場合**は、該当期間を **`--incremental` なし**で `--start-date` / `--end-date` を指定して再取得する（§3.4 参照）。
- **スキーマをやり直す**: `init-db` を実行すると既存テーブル・ビュー・マテリアライズドビューが DROP され、データは消える。続けて `load-data` で再投入する。CLI の `init-db` に既存データを残すオプションはない。

---

## 7. 参考

### 7.1 JVData のデータ種別と option

`docs/database/materials/JVData_Specifications_class.csv` に基づく。

**通常データとセットアップデータ**

| 項目 | option=1（通常） | option=3,4（セットアップ） |
|------|------------------|----------------------------|
| **RACE** | 中央のみ。fromtime で指定した期間。 | 1986年以降の中央・地方・海外。 |
| **マスタ（UM/KS/CH/BN/BR）** | 前回分からの変更・追加のみ（増分）。 | 1986年以降 or 全件（種別による）。 |

- **初回構築**: `--setup` を付けると RACE およびマスタ（DIFF → DIFN）を option=4 で取得。
- **通常更新**: RACE およびマスタ（DIFF → DIFN）を option=1 で取得（増分のみ）。
- 環境によっては option=4 でもダイアログが出ることがある。その場合は [TROUBLESHOOTING.md](../../TROUBLESHOOTING.md) を参照する。

**データ種別の併記（DIFF / DIFN など）**

仕様書では同一名称で**データ種別IDが2行で併記**されている箇所がある。

| 名称（例） | 種別ID（上段／下段） | 解釈 |
|------------|---------------------|------|
| 蓄積系ソフト用　蓄積情報 | **DIFF** / **DIFN** | 上段＝拡張前（旧）、下段＝拡張対応（新） |
| 蓄積系ソフト用　血統情報 | BLOD / BLDN | 同上 |
| 出走時点情報 | SNAP / SNPN | 同上 |

- **DIFN, BLDN, SNPN 等**（下段）: 2023年8月8日以降に提供開始された拡張フォーマット。取得対象は「2023年8月8日以降に提供されているデータ」に限られる。
- **DIFF, BLOD, SNAP 等**（上段）: 拡張前の旧フォーマット。1986年以降の全履歴が取得できる。

本 CLI では、マスタ取得時に **DIFF（旧）を先に** 取得し、続けて **DIFN（新）** を取得する。`--setup` 時は両方 option=4（全件／長期分）で、同一キーで UPSERT するため 1986 年以降の完全なマスタが揃う。通常更新時は両方 option=1（増分）で取得する。RACE は上記注釈の対象外である。

### 7.2 マスタテーブルとデータ種別

| テーブル | レコード種別 | データ種別（JV-Data） | 備考 |
|----------|-------------|------------------------|------|
| horses | UM | DIFF / DIFN | 2段階で自動取得 |
| jockeys | KS | DIFF / DIFN | 同上 |
| trainers | CH | DIFF / DIFN | 同上 |
| owners | BN | DIFF / DIFN | 同上 |
| breeders | BR | DIFF / DIFN | 同上 |
| courses | CS | **COMM**（各種解説情報） | phase=races 時に **COMM** を開き **courses** に格納。RACE 内の CS も随時格納 |
| training_records | HC / WC | **SLOP**（坂路調教） / **WOOD**（ウッドチップ調教） | phase=races 時に **SLOP**・**WOOD** を開き **training_records** に格納。RACE 内の HC/WC も随時格納 |

RACE には UM/KS/CH/BN/BR は含まれない。マスタは `--phase masters` のときにのみ DIFF/DIFN で取得する。フェーズ省略時は races → odds → mining を順に実行する。`--phase races` では RACE を開いて RA/SE を登録したあと、**COMM・SLOP・WOOD を別ストリームとして開き**、CS を **courses** へ、HC/WC を **training_records** へ格納する。phase=odds では CS/HC/WC はスキップする。**phase=mining** では MING を開き、DM/TM を dm_mining_predictions / tm_mining_predictions に格納する。

### 7.3 load-data のボトルネック診断と改善策

**ログの見方**

- **【ボトルネック監査サマリ】**（DEBUG）: JV-Link読取と「パース+DB」の割合。主因が「パース+DB」の場合は読み込みより処理・保存が遅い。
- **【パース vs DB】**（INFO、phase=masters 時のみ）: 「パース+DB」の内訳。**パース**（バイト列のパース・辞書化）と **DB**（INSERT/UPDATE の実行）のどちらが主因かが分かる。

**診断の目安**

- **JV-Link読取** が 1% 未満で **パース+DB** が 99% 以上 → 取得は速く、処理・保存がボトルネック。
- **【パース vs DB】** で **DB** が大部分（例: 90% 以上）→ **DB が主因**。DB のラウンドトリップ・コミット負荷を減らすと効果が大きい。
- **【パース vs DB】** で **パース** が大部分 → パース処理（Python 側）の最適化やバッチ化を検討する。

**改善策（DB が主因の場合）**

1. **バッチトランザクション**（実装済み）: マスタフェーズでは **1000 件ごとに 1 コミット** している。1 件ごとコミットから変更すると約 10 倍速くなるケースがある。
2. **バッチ UPSERT（複数行 1 回 INSERT）**: 現状は 1 レコードごとに 1 回 `execute()` している。同一テーブル（例: horses）のレコードを N 件バッファに溜め、`INSERT INTO t (...) VALUES (...), (...), ... ON CONFLICT DO UPDATE` を 1 回で実行すると、ラウンドトリップ回数が 1/N になる。レコード種別（BR/BN/KS/CH/UM）ごとにバッファを持ち、N 件でフラッシュする形が考えられる。
3. **コミット間隔の微調整**: 1000 件のままでも十分な場合が多いが、メモリとロールバックコストのトレードオフで 2000〜5000 件にするとさらに速くなる可能性がある（`_MASTER_BATCH_COMMIT_SIZE` の変更）。
4. **COPY + 一時テーブル**: 大量フルロード時は PostgreSQL の COPY で一時テーブルに流し込み、`INSERT ... SELECT ... ON CONFLICT` で本テーブルに反映する方法もある。スキーマ・一時テーブル管理が必要。
5. **PostgreSQL の work_mem**: セッション単位で `SET work_mem = '256MB'` などにすると、ソート・ハッシュが大きい UPSERT で効く場合がある。

**改善策（パースが主因の場合）**

- パース処理の見直し（不要な変換の削減、バイト列のスライス最小化）、または C 拡張・PyPy の検討。

### 7.4 データロード監査（audit-load）

指定 **phase**（races / odds / masters / mining）でロードしたデータが DB に期待どおり登録されているかを **run 単位**で確認するには **audit-load** コマンドを使う。照合する phase は **`--phase`** で指定する（省略時は races）。

- **対象 phase**: `--phase races`（既定）、`--phase odds`、`--phase masters`、`--phase mining` のいずれかを指定して照合する。**省略時は races のみ**。odds / masters / mining を照合するときは必ず `--phase odds` / `--phase masters` / `--phase mining` を付ける。
- **前提**: 照合したい phase で `load-data` を完了した run の進捗が `logs/load_progress.json` に保存されていること。ロード完了時にレコード種別ごとの処理件数（`record_count_by_spec`）が進捗に記録される。
- **実行例**:
  - `uv run python -m jvstable.cli audit-load` … 直近の **phase=races** を照合（既定）
  - `uv run python -m jvstable.cli audit-load --phase odds` … 直近の **phase=odds** を照合
  - `uv run python -m jvstable.cli audit-load --phase masters` … 直近の **phase=masters** を照合
  - `uv run python -m jvstable.cli audit-load --phase mining` … 直近の **phase=mining** を照合
- **結果（races）**: RA（races）と SE（race_entries）の期待件数と実件数が一致すれば「一致」、不一致の場合は終了コード 1 で終了する。
- **結果（odds）**: 期待（処理レコード数 O1/O2/O3/O4/HR/H1）と実件数（DB の odds / odds_win_history / payouts / ticket_counts）を参考表示する。1 レコード→複数行のため厳密一致は求めず、終了コードは常に 0。
- **結果（masters）**: UM（horses）・KS（jockeys）・CH（trainers）・BN（owners）・BR（breeders）の**処理レコード数**（期待）と **DB 件数**（実件数）を参考表示する。UPSERT のため同一行を複数回更新し、処理件数と DB 件数は一致しないことがある。**参考表示のみで終了コードは常に 0**（失敗扱いにしない）。
- **結果（mining）**: DM（dm_mining_predictions）と TM（tm_mining_predictions）の期待件数と実件数が一致すれば「一致」、不一致の場合は終了コード 1 で終了する。
- **指定 run**: `--progress-key races_normal_2025-01-01_2025-12-31` や `--progress-key masters_normal_2025-01-01_2025-01-01` のようにキーを指定すると、その run を照合対象にできる。
- **分割ロード時**: 6.1 のように期間を分割して複数 run でロードした場合は、**「全期間を一括で全件確認」はできない**。各 run ごとに `audit-load` を実行するか、`--progress-key` で run を指定して照合する必要がある。全期間の整合性は [14-data-quality-monitoring.md](../../database/14-data-quality-monitoring.md) の期間別サマリ等で別途確認する。

詳細な監査方法（整合性チェックSQL・期間別サマリ等）は [14-data-quality-monitoring.md](../../database/14-data-quality-monitoring.md) を参照する。

---

## 8. 関連ドキュメント

- **README**: 概要・前提条件は [README.md](../../README.md) を参照。
- **トラブルシューティング**: 接続エラー・JV-Link・32bit Python 等は [TROUBLESHOOTING.md](../../TROUBLESHOOTING.md) を参照。
- **運用手順（DevOps）**: 環境・CI/CD・バックアップ等は [04-devops-operations.md](04-devops-operations.md) を参照。
