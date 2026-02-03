# バックアップ・リカバリ

PostgreSQL のバックアップとリカバリの手順を説明する。

---

## 1. バックアップ方針

| 項目 | 方針 |
|------|------|
| **DB バックアップ** | pg_dump による日次バックアップ |
| **アプリ設定** | `.env` とスケジュール定義を別途バックアップ |

---

## 2. pg_dump によるバックアップ

データベースを指定して `pg_dump` を実行すると、**テーブル・ビュー・マテリアライズドビュー・関数・トリガ・インデックス・制約・シーケンス・計算式（生成列）など、その DB に属するオブジェクトをすべて一括でバックアップ**する。

| バックアップ対象の例 |
|----------------------|
| テーブル（データ含む） |
| ビュー（定義） |
| マテリアライズドビュー（定義およびデータ） |
| インデックス・制約・シーケンス |
| 関数・トリガ |
| 生成列（GENERATED 列）や計算式の定義 |
| スキーマ・ロール・権限（`-d` のみの場合は DB 内オブジェクト） |

`-t` でテーブルを限定しない限り、上記はすべて 1 つのダンプに含まれる。

### 手順（カスタム形式）

```bash
pg_dump -h localhost -p 5432 -U myuser -d jvstable_db -Fc -f backup.dump
```

| オプション | 説明 |
|------------|------|
| `-Fc` | カスタム形式（圧縮、並列リストア対応） |
| `-f` | 出力ファイル |

---

## 3. リストア

```bash
pg_restore -h localhost -p 5432 -U myuser -d jvstable_db -c backup.dump
```

| オプション | 説明 |
|------------|------|
| `-c` | リストア前に既存オブジェクトを DROP |

---

## 4. load-data による再投入（最終手段）

pg_dump によるリストアができない場合に限り、init-db と load-data で DB を再構築する方法がある。

**注意**:

- **所要時間**: 全期間の再取得には数日〜数週間かかり、運用負荷が大きい。
- **時系列データの喪失**: 再取得は「現在取得可能なデータ」の再投入であり、バックアップ時点の状態には戻らない。取得元に残っていないデータや、過去にだけ存在した時点のスナップショットは復元されない。**通常の復旧は pg_dump のリストアで行うこと。**

```bash
# スキーマを初期化
uv run python -m jvstable.cli init-db

# マスタを取得
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 1986-01-01 --phase masters --setup

# レース・オッズ・マイニングを取得
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 2025-12-31 --setup
```

---

## 5. バックアップのスケジュール

**PostgreSQL の公式 Docker イメージ（サーバー側コンテナ）にはバックアップのスケジュール実行機能は含まれていない。** 本運用では、pg_dump（PostgreSQL 標準ツール）をホスト側で定期実行する。**ホストが Windows の場合は、Windows のタスクスケジューラでバッチまたは PowerShell をスケジュール実行する。** Postgres が Docker で動いている場合は、ホストから `localhost:5432` に接続して pg_dump を実行するか、ホストから `docker exec <container> pg_dump ...` でコンテナ内の pg_dump を実行する。

### 5.1 日次バックアップ（例・Windows）

タスクスケジューラで毎日実行する。バックアップ先は任意のパスに変更する。pg_dump は PostgreSQL をインストールした環境、または Docker 利用時は `docker exec` で実行する。

**PowerShell の例**（`C:\backups` に保存、7 日より古いファイルを削除）:

```powershell
$BackupDir = "C:\backups"
$Date = Get-Date -Format "yyyyMMdd"
$env:PGPASSWORD = "yourpassword"
& pg_dump -h localhost -p 5432 -U myuser -d jvstable_db -Fc -f "$BackupDir\jvstable_$Date.dump"
Get-ChildItem $BackupDir -Filter "jvstable_*.dump" | Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-7) } | Remove-Item
```

タスクスケジューラでは「プログラムの開始」に `powershell.exe`、「引数」に `-File C:\path\to\backup.ps1` のようにスクリプトを指定し、トリガーで日次実行を設定する。

### 5.2 リテンションポリシー

| 種別 | 保持期間 |
|------|---------|
| 日次バックアップ | 7 日 |
| 週次バックアップ | 4 週 |
| 月次バックアップ | 12 ヶ月 |

---

## 6. 関連ドキュメント

- 運用シナリオ: [03-scenarios.md](03-scenarios.md)
- DevOps: [06-devops.md](06-devops.md)
- 容量計画: [../../database/60-capacity-operations.md](../../database/60-capacity-operations.md)
