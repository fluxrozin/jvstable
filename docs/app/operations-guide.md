# 操作ガイド

PostgreSQL の準備からスキーマ初期化・データ取得までの手順をまとめたものである。初回セットアップと日常運用の参照用とする。

---

## 1. 前提条件

- **Python**: 3.10 以上（JV-Link でデータ取得する場合は **32bit Python** 必須）
- **uv**: パッケージ管理・実行（`uv run` でコマンド実行）
- **PostgreSQL**: 18 推奨（Docker またはローカル）
- **JV-Link**: データ取得時のみ必要（JRA-VAN Data Lab. SDK に含まれる）

---

## 2. PostgreSQL の準備

詳細は **[../postgresql-server.md](../postgresql-server.md)** を参照。要点のみ示す。

### 2.1 Docker で起動する場合

```bash
docker run -d \
  --name jvstable-pg \
  -e POSTGRES_USER=myuser \
  -e POSTGRES_PASSWORD=mypassword \
  -e POSTGRES_DB=jvstable_db \
  -p 5432:5432 \
  postgres:18
```

### 2.2 ローカルにインストールする場合

- [PostgreSQL 公式](https://www.postgresql.org/download/) からインストールする。
- 必要に応じて `createdb` や `psql` でデータベース・ユーザを作成する。

```bash
CREATE USER myuser WITH PASSWORD 'mypassword';
CREATE DATABASE jvstable_db OWNER myuser;
```

### 2.3 接続確認

- 後述の `.env` の値でクライアント（`psql` 等）から接続できることを確認する。

---

## 3. 環境変数（.env）

プロジェクトルートに `.env` を作成し、接続情報を設定する。

```bash
cp .env.example .env
# .env を編集
```

| 変数名 | 説明 | 例 |
|--------|------|-----|
| DB_HOST | ホスト名または IP | `localhost` / `192.168.1.10` |
| DB_PORT | ポート番号 | `5432` |
| DB_NAME | データベース名 | `jvstable_db` |
| DB_USER | 接続ユーザ名 | `myuser` |
| DB_PASSWORD | 接続パスワード | `mypassword` |

```env
DB_HOST=localhost
DB_PORT=5432
DB_NAME=jvstable_db
DB_USER=myuser
DB_PASSWORD=mypassword
```

---

## 4. 操作手順

### 4.1 依存関係のインストール

```bash
uv sync
```

### 4.2 スキーマの初期化（init-db）

初回、またはスキーマを一から作り直すときに実行する。

```bash
uv run python -m jvstable.cli init-db
```

- **デフォルト**: 既存テーブルを DROP して再作成するため、**既存データはすべて削除される**。
- 既存データを残したい場合は `--preserve-data` を付ける。
- スキーマ初期化と同時に `code_masters` のシードを投入する場合は `--seed-code-masters` を付ける。

```bash
uv run python -m jvstable.cli init-db --preserve-data
uv run python -m jvstable.cli init-db --seed-code-masters
```

### 4.3 データの取得（load-data）

**Windows（32bit Python）** で JV-Link を使って実行する。指定期間のレース・出走馬・マスタ・オッズ等を取得し、DB に保存する。

#### 初回構築（推奨）

レース・出走馬・オッズを**全期間**、マスタを**1986年以降**揃える場合は、**マスタを1回**取得したあと、**レース・出走馬**と**オッズ**をそれぞれ取得する。

```bash
# 1. マスタを1回だけ取得（DIFF → DIFN）
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 1986-01-01 --phase masters

# 2. レース・出走馬を全期間で取得（--setup で option=4、保持期間制限を避ける）
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 2025-12-31 --setup

# 3. オッズ・払戻・票数を同じ期間で取得
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 2025-12-31 --phase odds --setup
```

- **マスタ**: `--phase masters` で DIFF（旧フォーマット）→ DIFN（新フォーマット）の順に取得し、同一キーで UPSERT する。初回に1回実行すればよい。
- **RACE**: `--setup` を付けると option=4（セットアップ）で 1986年以降の中央・地方・海外の全履歴を一括取得する。`--phase` 省略時はレース・出走馬のみ。
- 3年を超える期間は分割実行を推奨する（6.3 参照）。その場合もマスタは1回でよい。

#### 通常更新（日次・週次）

`--setup` は付けず、取得したい期間を指定する。

```bash
uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-12-31
```

- **RACE**: option=1（通常データ）で指定期間のレース・オッズ等を取得する。`--phase` を省略すると **races**（レース・出走馬のみ）が実行される。
- マスタ・オッズも取り込む場合は、先に `--phase masters` を1回実行したあと、同一期間で `--phase races` と `--phase odds` を実行する。

#### その他の指定

| 目的 | 例 |
|------|-----|
| 競馬場を限定 | `--courses 01,05,10` |
| レース・出走馬のみ | `--phase races` |
| オッズ・払戻・票数のみ | `--phase odds` |
| マスタのみ | `--phase masters` |
| ログをファイルに出力 | `--log-file logs/load.log` |

- 同一期間を再実行しても UPSERT のため二重にならない。
- 3 年を超える期間を指定すると警告が出る。3 年分ずつ分割実行することを推奨する。

### 4.4 load-data の処理の流れ（phase 別）

- **phase=masters**: DIFF（option=4）で 1986年以降の全履歴を取得 → UPSERT。続けて DIFN（option=4）で 2023年8月以降を取得 → UPSERT。
- **phase=races**（既定）: RACE（option=1 または 4）を開き、RA/SE のみ登録。マスタは取得しない。
- **phase=odds**: RACE を開き、O1〜O4/HR/H1 等のみ登録。レース・出走馬は取得しない。

**複数期間に分けて取り込む場合**（例: 5年分を1年ずつ5回）は、**マスタは1回だけ** `--phase masters` で実行し、各期間では `--phase races` と `--phase odds` をそれぞれ実行する。マスタを毎回流す必要はない。

### 4.5 データ取得の役割分担

| 役割 | 手段 | 実行例 |
|------|------|--------|
| 過去データの蓄積 | **load-data**（本 CLI） | 日次バッチ、週次、手動で期間指定 |
| 当日・発売中の継続取得 | 別プログラム（スケジュール用） | タスクスケジューラで数分間隔（未実装） |

load-data は過去のデータを蓄積させる用である。当日オッズの時系列を複数時点で残す場合は、別プログラムを想定している。

---

## 5. コマンド一覧

| コマンド | 説明 | 主なオプション |
|----------|------|----------------|
| `init-db` | スキーマを初期化する | `--preserve-data`, `--seed-code-masters`, `--log-file` |
| `seed-code-masters` | code_masters にシードを投入する（冪等） | `--log-file` |
| `load-data` | 指定期間のデータを取得して保存する | `--start-date`, `--end-date`（必須）, `--courses`, `--phase`, `--setup`, `--log-file` |
| `check-stubs` | 残留ゴースト（3 日以上 is_stub=TRUE）を検知する | `--log-file` |

`--log-file` を省略した場合は `logs/jvstable.log` に出力する（コンソールにも出る）。

---

## 6. よくある操作パターン

### 6.1 初回セットアップ（ゼロから使う）

1. PostgreSQL を起動する（Docker またはローカル）。
2. `.env` に `DB_HOST` / `DB_PORT` / `DB_NAME` / `DB_USER` / `DB_PASSWORD` を設定する。
3. `uv sync` で依存をインストールする。
4. `uv run python -m jvstable.cli init-db` でスキーマを初期化する。
5. （データが必要な場合）Windows で 32bit Python を用意し、4.3「初回構築」の手順（マスタ1回 → レース・出走馬 → オッズ）でデータを取得する。

通常更新では `--setup` を付けずに期間を指定し、`--phase` 省略でレース・出走馬を取得する。オッズも必要な場合は同一期間で `--phase odds` を実行する。

### 6.2 定期実行（例: 毎日 1 回）

- 前日〜当日分などを取得する場合、日付を計算して `load-data` を実行する。
- 例（PowerShell）: `uv run python -m jvstable.cli load-data --start-date $start --end-date $end`

### 6.3 初回フルロード（3 年分・5 年分など）

- 3 年を超える期間は警告が出る。**3 年分ずつ**（または1年ずつ）に分けて実行することを推奨する。
- **マスタは1回だけ** `--phase masters` で実行する。各期間では `--phase races`（既定）と `--phase odds` をそれぞれ実行する。
- 例（5年を1年ずつ）: まず `--phase masters` を1回。続けて 2020年 → 2021年 → … → 2024年 の順に、各年で `load-data … --phase races` と `load-data … --phase odds` を実行する。
- UPSERT のため、同じ期間を再実行しても二重にならない。

### 6.4 障害時・データの再投入

- **DB 接続エラー**: `.env` と PostgreSQL の稼働・ファイアウォールを確認する。
- **データ不整合**: 該当期間で `load-data` を再実行すれば、UPSERT で上書きされる。
- **スキーマをやり直す**: `init-db` をオプションなしで実行すると既存テーブルが DROP され、データは消える。続けて `load-data` で再投入する。既存データを残したい場合は `init-db --preserve-data` を使う。

---

## 7. 参考: JVData のデータ種別と option

### 7.1 通常データとセットアップデータ

`docs/database/materials/JVData_Specifications_class.csv` に基づく。

| 項目 | option=1（通常） | option=3,4（セットアップ） |
|------|------------------|----------------------------|
| **RACE** | 中央のみ。fromtime で指定した期間。 | 1986年以降の中央・地方・海外。 |
| **マスタ（UM/KS/CH/BN/BR）** | 前回分からの変更・追加のみ（増分）。 | 1986年以降 or 全件（種別による）。 |

- **初回構築**: RACE は `--setup` で option=4。マスタは DIFF → DIFN の2段階で option=4。
- **通常更新**: RACE は option=1。マスタは従来どおり DIFF → DIFN で option=4。
- 環境によっては option=4 でもダイアログが出ることがある。その場合は [TROUBLESHOOTING.md](../../TROUBLESHOOTING.md) を参照する。

### 7.2 データ種別の併記（DIFF / DIFN など）

仕様書では同一名称で**データ種別IDが2行で併記**されている箇所がある。

| 名称（例） | 種別ID（上段／下段） | 解釈 |
|------------|---------------------|------|
| 蓄積系ソフト用　蓄積情報 | **DIFF** / **DIFN** | 上段＝拡張前（旧）、下段＝拡張対応（新） |
| 蓄積系ソフト用　血統情報 | BLOD / BLDN | 同上 |
| 出走時点情報 | SNAP / SNPN | 同上 |

- **DIFN, BLDN, SNPN 等**（下段）: 2023年8月8日以降に提供開始された拡張フォーマット。取得対象は「2023年8月8日以降に提供されているデータ」に限られる。
- **DIFF, BLOD, SNAP 等**（上段）: 拡張前の旧フォーマット。1986年以降の全履歴が取得できる。

本 CLI では、マスタ取得時に **DIFF（旧）を先に** option=4 で取得し、続けて **DIFN（新）** を option=4 で取得する。同一キーで UPSERT するため、1986年以降の完全なマスタが揃う。RACE は上記注釈の対象外である。

### 7.3 マスタテーブルとデータ種別

| マスタテーブル | レコード種別 | データ種別 | 備考 |
|----------------|-------------|------------|------|
| horses | UM | DIFF / DIFN | 2段階で自動取得 |
| jockeys | KS | DIFF / DIFN | 同上 |
| trainers | CH | DIFF / DIFN | 同上 |
| owners | BN | DIFF / DIFN | 同上 |
| breeders | BR | DIFF / DIFN | 同上 |
| courses | CS | COMM | 未取得 |

RACE には UM/KS/CH/BN/BR は含まれない。マスタは `--phase masters` のときにのみ DIFF/DIFN で取得する。`--phase races`（既定）では RACE のみ開き、マスタは取得しない。

---

## 8. 関連ドキュメント

- **README**: 概要・前提条件は [README.md](../../README.md) を参照。
- **トラブルシューティング**: 接続エラー・JV-Link・32bit Python 等は [TROUBLESHOOTING.md](../../TROUBLESHOOTING.md) を参照。
- **運用手順（DevOps）**: 環境・CI/CD・バックアップ等は [04-devops-operations.md](04-devops-operations.md) を参照。
