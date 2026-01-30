# 操作ガイド（PostgreSQL 初期化・一通りの手順）

PostgreSQL の準備からスキーマ初期化・データ取得までの一通りの操作方法をまとめたものである。初回セットアップや日常運用の参照用とする。

---

## 1. 前提条件

- **Python**: 3.10 以上（JV-Link でデータ取得する場合は **32bit Python** 必須）
- **uv**: パッケージ管理・実行に使用（`uv run` でコマンド実行）
- **PostgreSQL**: 18 推奨（設計書準拠）。Docker またはローカルインストール
- **JV-Link**: データ取得時のみ必要（JRA-VAN Data Lab. SDK に含まれる）

---

## 2. PostgreSQL の準備

詳細な手順（Docker 単体・docker-compose・NAS での起動・`.env` とポート・pgdata）は **[../postgresql-server.md](../postgresql-server.md)** を参照。以下は要点のみ。

### 2.1 Docker で PostgreSQL を起動する場合

**例: ローカルで Docker を使う**

```bash
# プロジェクトルートで
docker run -d \
  --name jvstable-pg \
  -e POSTGRES_USER=myuser \
  -e POSTGRES_PASSWORD=mypassword \
  -e POSTGRES_DB=jvstable_db \
  -p 5432:5432 \
  postgres:18
```

**例: Synology NAS 上で Docker Compose を使う場合**

- NAS の Docker アプリでコンテナを作成するか、`docker-compose.yml` を配置して `docker-compose up -d` を実行する。
- 接続情報（ホスト名・ポート・DB名・ユーザ・パスワード）を後述の `.env` に合わせて設定する。

### 2.2 ローカルに PostgreSQL をインストールする場合

- [PostgreSQL 公式](https://www.postgresql.org/download/) からインストーラーをダウンロードし、サーバーとクライアントをインストールする。
- インストール時に「データベースの初期化」でスーパーユーザのパスワードを設定する。
- 必要に応じて `createdb` や `psql` でデータベース・ユーザを作成する。

```bash
# 例: データベースとユーザを作成（psql でスーパーユーザとして接続後）
CREATE USER myuser WITH PASSWORD 'mypassword';
CREATE DATABASE jvstable_db OWNER myuser;
```

### 2.3 接続確認

- クライアント（`psql` や DBeaver 等）で、後述の `.env` の値を使って接続できることを確認する。
- 本アプリからは `init-db` 実行時に接続される（後述）。

---

## 3. 環境変数（.env）の設定

プロジェクトルートに `.env` ファイルを作成し、PostgreSQL の接続情報を設定する。

### 3.1 .env の作成

```bash
# .env.example をコピー
cp .env.example .env

# .env を編集（任意のエディタで）
```

### 3.2 設定項目

| 変数名 | 説明 | 例 |
|--------|------|-----|
| DB_HOST | PostgreSQL のホスト名または IP アドレス | `localhost` / `192.168.1.10` / NAS のホスト名 |
| DB_PORT | ポート番号 | `5432` |
| DB_NAME | データベース名 | `jvstable_db` |
| DB_USER | 接続ユーザ名 | `myuser` |
| DB_PASSWORD | 接続パスワード | `mypassword` |

**例（.env の内容）**

```env
DB_HOST=localhost
DB_PORT=5432
DB_NAME=jvstable_db
DB_USER=myuser
DB_PASSWORD=mypassword
```

- リモートの PostgreSQL（NAS 上のコンテナ等）を使う場合は `DB_HOST` をそのアドレスに変更する。
- ポートが既に使用されている場合は `DB_PORT` を変更する（例: `15132`）。

---

## 4. 一通りの操作手順

### 4.1 依存関係のインストール

```bash
# プロジェクトルートで
uv sync
```

### 4.2 スキーマの初期化（init-db）

初回のみ、またはスキーマ・データを一から作り直す場合に実行する。

```bash
uv run python -m jvstable.cli init-db
```

- **デフォルト**: 既存のテーブル（`race_entries`, `races`, `horses`, `jockeys`, `trainers`, `owners`, `breeders`）を DROP してから再作成するため、**既存データはすべて削除される**。
- 正常に完了すると、指定した DB に上記テーブルとインデックス・パーティションが作成される。
- エラーが出る場合は [TROUBLESHOOTING.md](../../TROUBLESHOOTING.md) の「データベース接続エラー」を参照する。

**既存データを残したままテーブルのみ用意する場合**（存在しないテーブルだけ作成）

```bash
uv run python -m jvstable.cli init-db --preserve-data
```

- Phase 2 で追加されたテーブル（`courses`, `odds`, `odds_tansyo_series`, `payouts`, `ticket_counts`, `training_records`）を使う場合も、上記を再実行すると不足しているテーブルだけが作成される。既存のレース・出走馬データは残る。

**ログをファイルに残す場合**

```bash
uv run python -m jvstable.cli init-db --log-file logs/init-db.log
```

**スキーマ初期化と同時に code_masters のシードを投入する場合**

コード値の表示名（競馬場名・グレード・天候・馬場状態など）を DB で参照したい場合は、`code_masters` にシードを投入する。冪等のため繰り返し実行可能。

```bash
# init-db の直後にシードを投入
uv run python -m jvstable.cli init-db --seed-code-masters
```

**code_masters のみ後から投入・更新する場合**

```bash
uv run python -m jvstable.cli seed-code-masters
```

- 正本: `schemas/seeds/code_masters.sql`（ON CONFLICT で冪等）。詳細は [../database/code-reference.md](../database/code-reference.md) を参照。

### 4.3 データの取得・保存（load-data）

JV-Link がインストールされた **Windows（32bit Python）** で実行する。指定期間の RA/SE およびマスタ（UM, KS, CH, BN, BR）を取得し、DB に保存する。

```bash
# 期間を指定（YYYY-MM-DD）
uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-01-31
```

**競馬場を限定する場合**

```bash
# 競馬場コードをカンマ区切りで指定（例: 01=札幌, 05=東京, 10=京都）
uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-01-31 --courses 05,10
```

**ログをファイルに残す場合**

```bash
uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-01-31 --log-file logs/load-data.log
```

**phase を指定する場合（レース・出走馬のみ、またはオッズ・払戻・票数のみ）**

```bash
# レース・出走馬・マスタのみ登録（オッズは登録しない）
uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-01-31 --phase races

# オッズ・払戻・票数のみ登録（既にレース・出走馬が登録済みの前提）
uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-01-31 --phase odds
```

**オッズを最小限にする場合（--odds-minimal）**

オッズ取得時の負荷を軽減したい場合に指定する。単勝・複勝のみを `odds` テーブルに登録し、`odds_tansyo_series`（単勝オッズ時系列）は登録しない。バッチサイズの拡大と race_id キャッシュの事前投入により処理を高速化する。

```bash
# 単複オッズのみ・時系列なし（負荷軽減）
uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-01-31 --odds-minimal
```

- `--phase odds` または `--phase all` のときのみ有効。馬連・ワイド・馬単・3連複・3連単のオッズは登録されない。
- 時系列データ（`odds_tansyo_series`）は登録しない。票数・払戻は通常どおり取得・保存する。

**開発用: キャッシュモード（--use-cache）**

- **生成**: `load-data` 実行のたびに、JV-Link から取得したストリームをファイル単位で `.cache` に常に書き出す（オプションなしでも生成される）。
- **利用**: `--use-cache` を付けたときだけ、要求期間と重なるキャッシュがあれば JVOpen/JVGets をスキップしてキャッシュから再生し、高速化する。

```bash
# 1 回目: 通常取得しつつキャッシュを書き出す
uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-01-31 --phase races --use-cache

# 2 回目以降: キャッシュから読み取り（JV-Link を叩かず高速）
uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-01-31 --phase races --use-cache
```

- **最小単位**: JV-Link の「1 ファイル」（`return_code == -1` で区切られるストリームの 1 区切り）。この単位で `.cache/stream_<競馬場>_<odds>/stream_<index>_<日付範囲>.pkl` に保存する。
- **期間の再利用**: 要求期間と日付範囲が重なるキャッシュファイルを列挙し、それらの併合範囲が要求期間を包含する場合のみキャッシュを使用する。そのため「完全に同じ期間」でなくても、一度キャッシュした範囲に含まれる期間であれば再利用される。
- `--phase` は含めず、races と odds で同一キャッシュを共用する。
- `.cache` は `.gitignore` に含まれており、リポジトリにはコミットしない。
- **懸念点**: キャッシュは常に生成されるため、実行のたびに `.cache` が増える。ディスク容量に余裕を持たせるか、不要になったら `.cache` を手動削除すること。

- 同一期間を再実行しても UPSERT のためデータは二重にならない。
- 3 年を超える期間を指定すると警告が出る。3 年分ずつ分割実行することを推奨する。
- **二段階フロー**: `load-data` は既定（`--phase all`）で次の順に処理する。（1）第 1 段階でレース・出走馬・マスタ（RA, SE, UM, KS, CH 等）のみ登録し、（2）同一データを再オープンして第 2 段階で O1 の単複枠確定値→odds、単勝時系列→odds_tansyo_series、O2〜O4（馬連・ワイド・馬単の確定値）→odds、HR→payouts、H1→ticket_counts のみ登録する。O5/O6/H6 はパースせず読み飛ばす。これにより `races` に未登録のレースに対する FK 違反やスキップを防ぐ。`--phase odds` でオッズのみ実行する場合は、あらかじめ同一期間で `--phase races` または `--phase all` を実行済みであること。
- **中断・ネットワークエラー時**: 例外が発生すると処理は終了するが、その時点までにコミット済みのデータは DB に残る。同一期間を再実行すれば UPSERT で不足分が補完される。詳細は [TROUBLESHOOTING.md](../../TROUBLESHOOTING.md) の「処理の中断・ネットワークエラー時の挙動」を参照。

---

## 5. コマンド一覧

| コマンド | 説明 | 主なオプション |
|----------|------|----------------|
| `init-db` | データベーススキーマを初期化する（デフォルトで既存データを削除） | `--preserve-data` : 既存データを残す, `--seed-code-masters` : スキーマ初期化後に code_masters シードを投入, `--log-file` : ログ出力先ファイル |
| `seed-code-masters` | code_masters にシードデータを投入する（冪等） | `--log-file` : ログ出力先ファイル |
| `load-data` | 指定期間のレースデータを取得して保存する | `--start-date`, `--end-date`（必須）, `--courses`, `--phase`（races/odds/all）, `--odds-minimal`, `--use-cache`（開発用キャッシュ）, `--log-file` |

**init-db の例**

```bash
uv run python -m jvstable.cli init-db
uv run python -m jvstable.cli init-db --preserve-data
uv run python -m jvstable.cli init-db --seed-code-masters
uv run python -m jvstable.cli init-db --log-file logs/init-db.log
```

**seed-code-masters の例**

```bash
uv run python -m jvstable.cli seed-code-masters
```

**load-data の例**

```bash
# 基本
uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-12-31

# 競馬場指定
uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-12-31 --courses 01,05,10

# ログファイル出力
uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-12-31 --log-file logs/load.log

# オッズを最小限（単複のみ・時系列なし、負荷軽減）
uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-12-31 --odds-minimal
```

---

## 6. よくある操作パターン

### 6.1 初回セットアップ（ゼロから使う）

1. PostgreSQL を起動する（Docker またはローカル）。
2. `.env` を用意し、`DB_HOST` / `DB_PORT` / `DB_NAME` / `DB_USER` / `DB_PASSWORD` を設定する。
3. `uv sync` で依存をインストールする。
4. `uv run python -m jvstable.cli init-db` でスキーマを初期化する。
5. （データが必要な場合）Windows で 32bit Python を用意し、`load-data` で期間を指定してデータを取得する。

### 6.2 定期実行（例: 毎日 1 回）

- 前日〜当日分などを取得する場合、日付をスクリプトやタスクスケジューラで計算し、`load-data` を実行する。
- 例（PowerShell）: 前日の日付を変数にし、`uv run python -m jvstable.cli load-data --start-date $start --end-date $end`

### 6.3 初回フルロード（3 年分など）

- 期間が 3 年を超えると警告が出る。**3 年分ずつ**に分けて実行することを推奨する。
- 例: 2020-01-01 ～ 2024-12-31 を実行したあと、2025-01-01 ～ 2025-12-31 を実行する。
- UPSERT のため、同じ期間を再実行しても二重にならない。

### 6.4 障害時・データの再投入

- **DB 接続エラー**: `.env` の値と PostgreSQL の稼働・ファイアウォールを確認する。
- **データ不整合**: 該当期間で `load-data` を再実行すれば、UPSERT で上書きされる。
- **スキーマ・データをやり直す**: `init-db` をオプションなしで実行すると既存テーブルを DROP してから再作成するため、データは消え、続けて `load-data` で再投入すればよい。既存データを残したい場合は `init-db --preserve-data` を使う。

---

## 7. 関連ドキュメント

- **README**: セットアップの概要・前提条件は [README.md](../../README.md) を参照。
- **トラブルシューティング**: 接続エラー・JV-Link・32bit Python・ログ・3 年超は [TROUBLESHOOTING.md](../../TROUBLESHOOTING.md) を参照。
- **運用手順（DevOps）**: 環境・CI/CD・バックアップ等は [04-devops-operations.md](04-devops-operations.md) を参照。
- **受け入れチェックリスト**: リリース判定用の確認項目は [acceptance-checklist.md](acceptance-checklist.md) を参照。
