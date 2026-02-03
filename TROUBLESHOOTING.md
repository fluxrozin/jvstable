# トラブルシューティング

## ポート5432が既に使用されている（バインド元の重複）

**エラー**: `port is already allocated` または `ポート5432は既に使用されています` または `Bind for 0.0.0.0:5432 failed: port is already allocated`

**原因**: ホスト側（バインド元）のポート5432が既に別のプロセスやコンテナによって使用されている

**注意**: これはコンテナ内部のポートではなく、**ホスト側のポート**の重複です。`docker-compose.yml`のポートマッピング `"${DB_PORT:-5432}:5432"` の左側（ホスト側）が重複しています。

**解決方法**:

1. **別のポート番号を使用する（推奨）**:
   `.env`ファイルで`DB_PORT`を別のポート番号に変更してください：

   ```env
   DB_PORT=15132  # 例: 15132を使用
   ```

   その後、`docker-compose up -d`を再実行してください。

2. **既存のPostgreSQLプロセスを確認**:

   ```bash
   # ポート5432を使用しているプロセスを確認
   lsof -i :5432  # Linux/Mac
   netstat -ano | findstr :5432  # Windows
   ```

3. **既存のコンテナを停止・削除**:

   ```bash
   # 既存のPostgreSQLコンテナを確認
   docker ps -a | grep postgres
   # またはコンテナ名で確認
   docker ps -a | grep jvstable-postgres
   
   # 既存のコンテナを停止・削除
   docker stop jvstable-postgres
   docker rm jvstable-postgres
   ```

**その他の重複エラー**:

- **コンテナ名の重複**: `container_name: jvstable-postgres` が既に存在する場合
  - 解決: 上記の方法で既存コンテナを削除するか、`docker-compose.yml` の `container_name` を変更

- **ボリュームの重複**: `./pgdata`ディレクトリが既に別のコンテナで使用されている場合
  - 解決: 既存のコンテナを停止・削除するか、`docker-compose.yml`の`volumes`パスを変更

- **コンテナ内部ポート（右側）の重複**: 通常は問題になりません（各コンテナは独立したネットワーク空間を持つため）

## 仮登録（馬番未定）で horse_number NOT NULL 違反

**エラー**: `null value in column "horse_number" of relation "race_entries_2026" violates not-null constraint`

**原因**: 既存DBで `race_entries` の親テーブルだけ `horse_number` を NULL 許容に変更しており、パーティション（`race_entries_2026` 等）には NOT NULL が残っている場合がある。

**解決方法**: スキーマを再作成する。`init-db` を実行すると既存データは消えるため、続けて `load-data` で再投入する。

```bash
uv run python -m jvstable.cli init-db
uv run python -m jvstable.cli load-data --start-date YYYY-MM-DD --end-date YYYY-MM-DD
```

## race_entries の chk_distance 違反（距離 3600m 超）

**エラー**: `new row for relation "race_entries_YYYY" violates check constraint "chk_distance"`

**原因**: JV-Data に 3600m を超える長距離（例: 4100m）のレースが含まれており、従来の制約（800–3600m）に抵触している。

**解決方法**:

1. **既存DBで制約を緩和する**: 親テーブル `race_entries` の `chk_distance` を 800–5000m に変更する。

   ```sql
   ALTER TABLE race_entries DROP CONSTRAINT chk_distance;
   ALTER TABLE race_entries ADD CONSTRAINT chk_distance
     CHECK (distance IS NULL OR (distance >= 800 AND distance <= 5000));
   ```

2. **新規構築**: `schemas/init.sql` は既に 800–5000m に更新済みのため、`init-db` で新規作成する場合はそのままでよい。

## Synology NASでのボリュームマウントエラー

**エラー**:

- `error mounting "/volume1/docker/jvstable/pgdata" to rootfs at "/var/lib/postgresql/data"`
- `runc create failed: unable to start container process: error during container init`
- `change mount propagation through procfd: open o_path procfd: open /volume1/@docker/btrfs/su`

**原因**:

- **PostgreSQL 18+の変更**: PostgreSQL 18以降では、データディレクトリのマウント方法が変更されました。`/var/lib/postgresql/data`ではなく、`/var/lib/postgresql`をマウントする必要があります（PostgreSQLが自動的にサブディレクトリにデータを配置します）
- Synology NASでは、Btrfsファイルシステムとの互換性の問題により、bind mount（`./pgdata`のような相対パス）が正常に動作しない場合があります
- **Alpine Linuxベースのイメージ**（`postgres:18.1-alpine`）は、Synology NASのDocker実装と相性が悪く、ボリュームマウントやファイルシステム操作でエラーが発生することがあります

**解決方法**:

`docker-compose.yml`では以下の対策を実施しています：

1. **Named volume**を使用（bind mountの問題を回避）
2. **Alpine版ではなく通常版**（`postgres:18.1`）を使用（Synology NASとの互換性向上）
3. **PostgreSQL 18+対応**: `/var/lib/postgresql`をマウント（PostgreSQL 18+の新しいデータディレクトリ構造に対応）

Synology NASでは追加の対処が必要な場合があります。

**手順1: 完全なクリーンアップ**:

```bash
# 既存のコンテナを停止・削除
docker-compose down

# 既存のボリュームを削除（データが失われることに注意）
docker volume rm jvstable_pgdata 2>/dev/null || true

# または、すべての未使用ボリュームを削除
docker volume prune -f

# 既存のコンテナを完全に削除
docker rm -f jvstable-postgres 2>/dev/null || true
```

**手順2: Synology DSMのDockerアプリケーションから確認**:

1. Synology DSMにログイン
2. 「Docker」アプリケーションを開く
3. 「コンテナ」タブで `jvstable-postgres` が存在する場合は削除
4. 「ボリューム」タブで `jvstable_pgdata` が存在する場合は削除

**手順3: 再度起動**:

```bash
# プロジェクトディレクトリに移動
cd /volume1/docker/jvstable

# 再度起動
docker-compose up -d
```

**手順4: ログを確認**:

```bash
# コンテナのログを確認
docker-compose logs db

# コンテナの状態を確認
docker ps -a | grep jvstable-postgres
```

**それでもエラーが発生する場合**:

Synology NASのDocker実装に問題がある可能性があります。以下の代替方法を試してください：

1. **Synology DSMのDockerアプリケーションから直接作成**:
   - Dockerアプリケーションの「イメージ」から`postgres:18.1-alpine`を選択
   - 「コンテナを作成」をクリック
   - 環境変数とポート設定を手動で設定
   - ボリュームは「ボリューム」タブで作成したNamed volumeを使用

2. **Dockerのバージョンを確認**:

   ```bash
   docker version
   ```

   Synology DSMのDockerパッケージを最新版に更新してください。

**注意**: Named volumeを使用すると、データはDockerが管理する場所（通常は`/var/lib/docker/volumes/`）に保存されます。Synology DSMのDockerアプリケーションからもボリュームを確認・管理できます。

## ロケール設定について

**重要**: ロケール設定は**必須ではありません**。

`docker-compose.yml`では`client_encoding=UTF8`を`command`で設定しているため、データベースの文字エンコーディングはUTF-8になります。これにより、日本語データの保存・取得は問題なく動作します。

**ロケール設定が必要な場合**:

- 特定のソート順（COLLATE）が必要な場合
- 特定の日付・時刻形式が必要な場合

これらの要件がない限り、ロケール設定は省略できます。`docker-compose.yml`ではロケール設定を省略しており、デフォルトのロケール（通常は`C`）が使用されます。

**もしロケールエラーが発生した場合**:

- エラーメッセージ: `initdb: error: invalid locale settings; check LANG and LC_* environment variables`
- 解決方法: ロケール設定を削除するか、`LC_ALL: C.UTF-8`を設定してください（現在の設定では既に削除されています）

## JRA-VAN APIエラー

### 基本的な確認事項

- **JV-Linkがインストールされているか確認**（JRA-VAN Data Lab. SDKに含まれます）
- Windows環境で実行しているか確認
- `pywin32`が正しくインストールされているか確認

### JV-Linkのインストール方法

JV-LinkはJRA-VAN Data Lab. SDKに含まれるActiveX COMサービスです。

1. **JRA-VAN Data Lab. SDKのダウンロード**:
   - JRA-VANサイトのソフトウェア開発キット(ＳＤＫ)提供コーナーからSDKをダウンロード
   - URL: <https://jra-van.jp/dlb/sdv/sdk.html>

2. **JV-Linkのインストール**:
   - SDKに含まれる `ＪＶ－Ｌｉｎｋ.exe` をダブルクリック
   - 使用許諾契約に同意し、インストール先を指定
   - インストールを実行（管理者権限での実行を推奨）

3. **インストールの確認**:
   - レジストリエディタで `HKEY_CLASSES_ROOT\JRAVAN.JRAVAN` が存在するか確認

### エラー: `クラス文字列が無効です` (-2147221005)

**エラーメッセージ**:

```
pywintypes.com_error: (-2147221005, 'クラス文字列が無効です', None, None)
RuntimeError: JRA-VAN APIの初期化に失敗しました
```

**原因**:
JRA-VAN APIのCOMオブジェクトが正しく登録されていない、またはJRA-VAN APIがインストールされていません。

**解決方法**:

1. **JV-Linkのインストール確認**:
   - JV-Linkが正しくインストールされているか確認してください
   - JRA-VAN Data Lab. SDKから `ＪＶ－Ｌｉｎｋ.exe` を実行してインストールしてください
   - SDKは <https://jra-van.jp/dlb/sdv/sdk.html> からダウンロードできます

2. **管理者権限での再インストール**:
   - JV-Linkをアンインストールしてから、管理者権限で再インストールしてください
   - これによりCOMオブジェクトが正しく登録されます

3. **COMオブジェクトの登録確認**:
   - Windowsのレジストリエディタで `HKEY_CLASSES_ROOT\JRAVAN.JRAVAN` が存在するか確認してください
   - 存在しない場合、JRA-VAN APIの再インストールが必要です

4. **pywin32の再インストール**:

   ```bash
   uv run pip uninstall pywin32
   uv run pip install pywin32
   ```

5. **JV-Linkのバージョン確認**:
   - 使用しているJV-Linkのバージョンと、コード内のProgID（`JRAVAN.JRAVAN`）が正しいか確認してください
   - バージョンによってProgIDが異なる場合があります
   - JV-Linkインターフェース仕様書を参照して、正しいProgIDを確認してください

## 32bit Python（JV-Link 利用時）

**エラー**: `JV-Linkは32bit専用のCOMオブジェクトです` または `64bit Pythonからは32bit COMオブジェクトにアクセスできません`

**原因**: JV-Link は 32bit 専用のため、64bit Python からは利用できない。

**対処**:

1. **32bit Python をインストール**: <https://www.python.org/downloads/> から 32bit 版をダウンロード
2. **仮想環境を 32bit で作成**: `py -3.12-32 -m venv .venv32` のうえ、その環境で `uv sync` を実行
3. **アーキテクチャ確認**: `python -c "import platform; print(platform.architecture()[0])"` で `32bit` と出ること

DB のみ利用する処理（例: init-db をリモート DB に対して実行）は OS 非依存であり、64bit Python でも可能。

## load-data 実行時にダイアログが出る（DIFN 取得時）

**状況**: `load-data` 実行中、マスタ取得（DIFN）のタイミングで JV-Link のダイアログが表示される。

**原因**: 初回構築（`--setup`）時は DIFN を option=4（ダイアログ無しセットアップ）で取得するが、**環境や JV-Link のバージョン・設定によってはダイアログが表示されることがある**（仕様上は「無し」でも、実装や設定により出る場合がある）。

**対処**:

1. **手動で OK を押して続行**: ダイアログが出たらその場で OK を押す。処理はそのまま進む。
2. **ダイアログの内容を確認する（デバッグ）**: ダイアログが出ている状態で、別のターミナルから以下を実行すると、表示中のウィンドウ一覧にダイアログの**タイトル・クラス名**が出る。どの値が送られているか確認できる。

   ```bash
   uv run python scripts/debug_jv_dialog.py list
   ```

   タイトルが分かったら、その一部を指定して子コントロール（ボタン等）を表示できる。

   ```bash
   uv run python scripts/debug_jv_dialog.py inspect --title "ここにダイアログのタイトルの一部"
   ```

3. **OK をプログラムから送る試行**: ダイアログのタイトルの一部が分かっているとき、以下のようにすると「OK」「確定」等のボタンに BM_CLICK を送り、ダイアログを閉じる試行ができる（環境によっては効かない場合あり）。

   ```bash
   uv run python scripts/debug_jv_dialog.py send-ok --title "ここにダイアログのタイトルの一部"
   ```

4. **セットアップダイアログで「スタートキットを持っていない」で常に応答**: ダイアログのタイトルが「セットアップ」で、選択肢が「スタートキット(CD/DVD-ROM)を持っている」「持っていない」のときは、以下で「持っていない」を選んでから OK を送信できる。ダイアログ表示中に別ターミナルで実行するか、タスクスケジューラや監視スクリプトから呼ぶ。

   ```bash
   uv run python scripts/debug_jv_dialog.py send-setup-no-kit
   ```

5. **タスクスケジューラで「ユーザーがログオンしているときのみ実行」にする**: 無人実行でダイアログに止まらないよう、ログオン中に実行する。
6. **JRA-VAN の案内・サポートに確認**: ダイアログ無しで取得する設定や、JV-Link の更新可否を問い合わせる。

## データベース接続エラー（接続拒否・タイムアウト）

**エラー**: `Connection refused` / `could not connect to server` / タイムアウト

**確認**:

- `.env` の `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` が正しいか
- PostgreSQL が起動しているか（`docker ps` またはサービス状態の確認）
- ファイアウォールでポートが開いているか（クライアント → DB サーバー）

**init-db のみ試す場合**: 接続文字列が正しければ、DB がリモート（NAS 等）でも init-db は実行できる。

## ログファイル（--log-file）

**用途**: 実行ログをファイルに残し、障害調査に使う。

**使い方**:

```bash
uv run python -m jvstable.cli init-db --log-file logs/init-db.log
uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-12-31 --log-file logs/load-data.log
```

指定したパスの親ディレクトリは自動作成される。コンソール出力に加えて、同じ内容がファイルに追記される。

## races の天候・馬場「変更前」項目（weather_cd_before 等）

**対象**: `races` の `weather_cd_before`, `track_condition_cd_before`, `track_moisture_before` は、JV-Data の **WE（天候馬場状態変更）** レコードで取得可能である。

**現状**: セットアップ取得（DIFN）では WE が含まれず、速報時（RACE ストリーム）のみ取得される。そのため ETL では現状これらの項目は未投入としており、NULL のままである。必要に応じて WE 取得フローを追加し、取得時に `_upsert_race` で `*_before` を投入する拡張が可能である。詳細は [docs/database/43-etl-column-gap.md](docs/database/43-etl-column-gap.md) を参照。

## 初回フルロード（5 年分以上）

**警告**: `指定期間が5年を超えています。初回フルロードは5年分ずつ分割実行することを推奨します。`

### 5 年超は分割実行

5 年を超える期間は、**5 年×N 回** の分割実行を推奨する。

- 例: 2020-01-01 ～ 2024-12-31 を実行したあと、2025-01-01 ～ 2025-12-31 を実行
- UPSERT のため、同じ期間を再実行してもデータは二重にならない

### 所要時間の目安

5 年分の初回フルロードは環境（CPU・ディスク・JV-Link 応答）により異なる。**1 年あたり数時間〜十数時間程度**を想定する。実測値が得られた場合は本項・README または [docs/database/60-capacity-operations.md](docs/database/60-capacity-operations.md) §2.5 に追記する。

**計測手順・phase 別の目安**: load-data の所要時間・メモリを手動で計測する手順と、phase 別の目安は [docs/database/60-capacity-operations.md](docs/database/60-capacity-operations.md) §2.5（load-data のパフォーマンス計測）を参照。

大量ロード時の高速化（ロード完了後にインデックスを一括作成する手順）は、下記「[初回フルロードが遅い場合（インデックスタイミング）](#初回フルロードが遅い場合インデックスタイミング)」を参照。

## 初回フルロードが遅い場合（インデックスタイミング）

**状況**: 大量ロード（5 年分以上など）で `load-data` が非常に遅い。

**原因**: テーブルに検索用インデックスが付いた状態で INSERT すると、1 件ごとにインデックス更新が走り、ロードが遅くなる。

**改善**: ロード中はインデックスを貼らず、ロード完了後にまとめて CREATE INDEX する。

1. `uv run python -m jvstable.cli init-db` … テーブルのみ作成（インデックスは作成しない）
2. `uv run python -m jvstable.cli load-data --start-date ... --end-date ...` … データ投入
3. ロード完了後、`psql` で `schemas/indexes.sql` を実行してインデックスを一括作成

   ```bash
   psql -h $DB_HOST -p $DB_PORT -U $DB_USER -d $DB_NAME -f schemas/indexes.sql
   ```

これだけで数倍速くなる場合がある。詳細は [schemas/README.md](schemas/README.md) を参照。

## 処理の中断・ネットワークエラー時の挙動

### 意図しない処理の中断が発生した場合

**挙動**:

1. **例外の伝播**: レコード読み込み中・DB 保存中の例外（ネットワークエラー、DB エラー、パースエラー等）は捕捉されログ出力されたあと **再スロー** され、プロセスは終了する。
2. **部分的なデータが残る**: トランザクションは **1 レース単位**（レース＋出走馬）および **1 件単位**（マスタ・オッズ・払戻・票数）でコミットしているため、**中断時点までにコミット済みのデータは DB に残る**。全体をロールバックする仕様にはなっていない。
3. **JV-Link のクローズ**: `finally` で `jv_close()` が呼ばれるため、異常終了時でも JV-Link のリソースは解放される。

**例**: 100 レース分処理中に 50 レース目で PostgreSQL が切断された場合 → 49 レース分は登録済み、50 レース目以降は未登録。

### ネットワークエラーが発生した場合

- **JV-Link（jv_open）**: `jv_open` の戻り値が「一時エラー」とみなされる場合のみ、1s / 2s / 4s 待機後に **最大 3 回まで再試行** する。**例外**（COM エラー・タイムアウト等）が発生した場合は再試行せず、そのまま終了する。
- **JV-Link（jv_gets）**: ストリーム読み込み中にネットワークエラー等で例外が出た場合、再試行は行わず例外が伝播し、プロセス終了。その時点までにコミット済みのデータは残る。
- **PostgreSQL**: 接続エラー・タイムアウト等で `conn.execute` が失敗した場合、再試行は行わず例外が伝播。部分的なデータは残る。

### 復旧方法

- **同一期間の再実行**: 失敗した期間に対して、**同じ期間で `load-data` を再度実行** する。UPSERT のため既存データは上書き・重複せず、**未登録だったレース・オッズ等だけが追加** される。
- 途中で止まった場合でも、**同じ期間を再度流せば不足分が補完される** 運用になる。

## RA レコードが 985 バイト未満かどうかの確認

**状況**: `races` テーブルの `distance`, `track_cd`, `weather_cd`, `track_condition_cd` 等が多く null になる場合、JV-Data から届いている RA（レース詳細）レコードのバイト長が 985 未満である可能性がある。パーサは 985 バイト以上でないとこれらのフィールドを読まない。

**確認方法**:

1. **load-data 実行時のログを確認する**
   - `load-data` を実行し、ログ（コンソールまたは `--log-file` で指定したファイル）を確認する。
   - **RA record length XXX < 985** という WARNING が出ていれば、その RA は 985 未満であり、拡張フィールド（distance, track_cd 等）は null になる。
   - 例:

     ```text
     WARNING - RA record length 620 < 985, extended fields (distance, track_cd, weather_cd, etc.) will be null
     ```

2. **全 RA のバイト長をログに出して確認する**
   - 環境変数で `LOG_LEVEL=DEBUG` を設定してから `load-data` を実行する。
   - 各 RA ごとに `RA record length: NNNN` が DEBUG で出力される。985 未満の件数や最小・最大を目視で確認できる。
   - 例:

     ```bash
     set LOG_LEVEL=DEBUG
     uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-01-07
     ```

**対処**: 実データの RA が常に 985 未満である場合は、`jv_data_parser.parse_race_record` で「読めるオフセットまで」段階的に読むように拡張する必要がある。仕様書（JVData_Struct.cs）で RA の最小レコード長を確認し、614〜890 付近のフィールドをより短いレコード長でも読むようにする。
