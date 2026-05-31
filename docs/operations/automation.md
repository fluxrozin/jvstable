# 起動方式と自動化

JVStable の起動方式と、Windows サービス + タスクスケジューラによる自動化の手順を説明する。タスク登録の正本は `installer/install.ps1` である。推奨運用の時刻一覧は [scenarios.md §2.5](scenarios.md#25-自動化) と同一である。

---

## 1. 自動化方式の概要

### 1.1 構成（推奨運用スケジュール）

| アプリ / タスク              | 方式                     | 実行時刻（毎日）    | 内容                                           |
| ---------------------------- | ------------------------ | ------------------- | ---------------------------------------------- |
| JVStable-RealtimeOncePrevDay | タスクスケジューラ       | 1:00                | 速報一括取得（**前日**の `race_date` を対象）  |
| JVStable-RealtimeOnce        | タスクスケジューラ       | 3:00                | 速報一括取得（**当日**・早朝の取りこぼし補完） |
| JVStable-Morning             | タスクスケジューラ       | 7:00                | 蓄積系データ取得（DM/TM・出走表等）            |
| JVStable-Realtime            | タスクスケジューラ       | 8:00                | リアルタイム速報取得（プロセス内ポーリング）   |
| JVStable-RealtimeOnceNextDay | タスクスケジューラ       | 17:00, 20:00, 23:20 | 速報一括取得（**翌日**の `race_date` を対象）  |
| JVStable-RealtimeOnce        | タスクスケジューラ       | 19:30               | 速報一括取得（**当日**・夕方の取得漏れ補完）   |
| JVStable-Night               | タスクスケジューラ       | 20:30               | 確定データ取得                                 |
| JVStable-Audit               | タスクスケジューラ       | 21:30               | 整合性チェック + 残留ゴースト検知 + ログ整理   |
| scraper（日次）              | NAS タスクスケジューラ   | 21:50               | ±3 日の全レースを強制上書きで補完              |
| extract-comments             | NAS タスクスケジューラ   | 22:20               | コメント抽出（正規表現）                       |
| analyze-comments             | NAS タスクスケジューラ   | 22:40               | コメント構造化（LLM）                          |
| embed-comments               | NAS タスクスケジューラ   | 23:00               | コメントベクトル化（Ruri v3-70m）              |
| admin-ui                     | NSSM（Windows サービス） | 常駐                | 管理 UI の常駐実行。OS 起動時に自動開始        |

**注意**: scraper・extract-comments・analyze-comments・embed-comments は Synology NAS 上の Docker コンテナ（ml-pipeline）で動作するため、Windows タスクスケジューラではなく DSM のタスクスケジューラで管理する。

`JVStable-RealtimeOnce` を 3:00 / 19:30 など複数時刻で運用する場合は、タスクスケジューラでトリガーを追加するか、タスクを複製して登録する（**前日**向けは `JVStable-RealtimeOncePrevDay`、**翌日**向けは `JVStable-RealtimeOnceNextDay` と別タスクとする）。

### 1.2 特徴

| 項目                 | 内容                                               |
| -------------------- | -------------------------------------------------- |
| **依存関係**         | なし（Windows ネイティブ機能を使用）               |
| **ターミナル非表示** | サービス・タスクともにバックグラウンド実行         |
| **PC 再起動後**      | サービスは自動開始、タスクは次回スケジュールで実行 |
| **ログ**             | タスクは `logs/*-month{MM}.log` に月単位で追記     |

### 1.3 インストーラースクリプト

`installer/` フォルダに一括セットアップ・アンインストール・状態確認のスクリプトを用意している。

```powershell
# インストール（管理者権限）
.\installer\install.ps1

# 状態確認（管理者権限不要）
.\installer\status.ps1

# アンインストール（管理者権限）
.\installer\uninstall.ps1
```

---

## 2. NSSM によるサービス化（admin-ui）

### 2.1 NSSM のインストール

```powershell
# Scoop 経由
scoop install nssm

# または直接ダウンロード: https://nssm.cc/download
```

### 2.2 サービス登録

`installer/install.ps1` で自動登録される。手動で登録する場合は管理者権限の PowerShell で以下を実行する。

```powershell
nssm install jvstable-admin-ui "<ProjectRoot>\.venv\Scripts\jvstable.exe"
nssm set jvstable-admin-ui AppParameters "admin-ui"
nssm set jvstable-admin-ui AppDirectory "<ProjectRoot>"
nssm set jvstable-admin-ui AppStdout "<ProjectRoot>\logs\admin-ui-out.log"
nssm set jvstable-admin-ui AppStderr "<ProjectRoot>\logs\admin-ui-error.log"
nssm set jvstable-admin-ui AppEnvironmentExtra "PYTHONIOENCODING=utf-8"
nssm set jvstable-admin-ui Start SERVICE_AUTO_START
nssm set jvstable-admin-ui AppThrottle 5000
nssm start jvstable-admin-ui
```

**注意**: `uv run` ではなく `.venv\Scripts\jvstable.exe` を直接使用する。NSSM サービスは `LocalSystem` アカウントで実行されるため、`uv` がユーザー環境にアクセスできず失敗する。

### 2.3 サービス管理コマンド

```powershell
nssm status jvstable-admin-ui    # 状態確認
nssm stop jvstable-admin-ui      # 停止
nssm start jvstable-admin-ui     # 開始
nssm restart jvstable-admin-ui   # 再起動
nssm edit jvstable-admin-ui      # 設定変更（GUI）
```

### 2.4 サービスの削除

```powershell
nssm stop jvstable-admin-ui
nssm remove jvstable-admin-ui confirm
```

---

## 3. タスクスケジューラによるスケジュール実行

### 3.1 タスク一覧

#### 推奨運用（時刻順）

[scenarios.md §2.5](scenarios.md#25-自動化) と同じ。ログの stem は §5.1 を参照する。

| 実行時刻 | タスク名（例）               | コマンド概要                                           |
| -------- | ---------------------------- | ------------------------------------------------------ |
| 1:00     | JVStable-RealtimeOncePrevDay | `realtime --once` + 前日 `--target-date`               |
| 3:00     | JVStable-RealtimeOnce        | `realtime --once`（当日）                              |
| 7:00     | JVStable-Morning             | `load-data`                                            |
| 8:00     | JVStable-Realtime            | `realtime`（ポーリング）                               |
| 17:00    | JVStable-RealtimeOnceNextDay | `realtime --once` + 翌日 `--target-date`               |
| 19:30    | JVStable-RealtimeOnce        | `realtime --once`（当日）                              |
| 20:00    | JVStable-RealtimeOnceNextDay | 同上                                                   |
| 20:30    | JVStable-Night               | `load-data`                                            |
| 21:30    | JVStable-Audit               | `check-integrity` → `check-stubs` → `prune-error-logs` |
| 21:50    | scraper（NAS）               | `scrape`                                               |
| 22:20    | extract-comments（NAS）      | `extract-comments`                                     |
| 22:40    | analyze-comments（NAS）      | `analyze-comments`                                     |
| 23:00    | embed-comments（NAS）        | `embed-comments`                                       |
| 23:20    | JVStable-RealtimeOnceNextDay | `realtime --once` + 翌日 `--target-date`               |

#### `install.ps1` が登録するタスク（初回インストール時）

再インストールで上書きする。§1.1 の推奨運用と**同一のトリガー**を登録する（複数時刻は同一タスク名に複数トリガー）。NAS タスクは含まない。

| タスク名                     | 実行時刻                 | 制限時間     | 再試行        | 実行方式・ログ                                                                                          |
| ---------------------------- | ------------------------ | ------------ | ------------- | ------------------------------------------------------------------------------------------------------- |
| JVStable-RealtimeOncePrevDay | 毎日 1:00                | 20 分        | —             | `powershell.exe` → 前日 `--target-date` 付き `realtime --once` → `logs/realtime-once-month{MM}.log`     |
| JVStable-RealtimeOnce        | 毎日 3:00, 19:30         | 20 分        | —             | `powershell.exe` → `realtime --once` → `logs/realtime-once-month{MM}.log`                               |
| JVStable-Morning             | 毎日 7:00                | 1 時間       | —             | `powershell.exe` → `load-data` → `logs/load-data-month{MM}.log`                                         |
| JVStable-Realtime            | 毎日 8:00                | 8 時間 45 分 | 5 分間隔×3 回 | `powershell.exe` → `realtime --poll-end-time 16:45` → `logs/realtime-month{MM}.log`（16:45 JST で終了） |
| JVStable-RealtimeOnceNextDay | 毎日 17:00, 20:00, 23:20 | 20 分        | —             | `powershell.exe` → 翌日 `--target-date` 付き `realtime --once` → `logs/realtime-once-month{MM}.log`     |
| JVStable-Night               | 毎日 20:30               | 1 時間       | —             | `powershell.exe` → `load-data` → `logs/load-data-month{MM}.log`（Morning と同一ファイル）               |
| JVStable-Audit               | 毎日 21:30               | 10 分        | —             | `powershell.exe` → integrity / stubs / prune（ログは下記 §5.1）                                         |

`{MM}` はタスク**実行時**の月（`01`〜`12`）。インストール月で固定されない。

### 3.2 各タスクの役割

**JVStable-Morning**: 朝 7:00 に蓄積系データ（DM: マイニング予測、TM: 調教データ等）を取得する。`COALESCE` 保護（オッズ・馬体重等）と **`data_division` monotonic merge** により realtime で取得済みのデータを低区分再送で上書きしない。Morning が完了してから Realtime が起動するため、JV-Link COM の同時アクセスを回避できる。

**JVStable-Realtime**: 8:00 起動し、ポーリングは **16:45 JST** で終了する（`--poll-end-time` 既定値。5 分待機で 17:00 以降に跨る場合は sleep 前に終了）。17:00 の OnceNextDay と JV-Link COM が重ならないようにする。異常終了時に 5 分間隔で最大 3 回再試行する設定を持つ。正常終了（非開催日の即終了・16:45 打ち切り・全レース完了等）では再試行は発生しない。

**JVStable-RealtimeOncePrevDay**: 1:00 に `powershell.exe` から、実行時点の**前日**（ローカル日付）を `--target-date` として `realtime --once` を実行する。前日のポーリング（16:45 JST 終了）や 19:30 の once でも取り切れなかった速報を回収する。`install.ps1` が登録する。

**JVStable-RealtimeOnceNextDay**: `powershell.exe` の `-Command` から、実行時点の翌日（ローカル日付）を `--target-date` として `uv run jvstable realtime --once` を実行する。登録内容の正本は `installer/install.ps1` である（17:00 / 20:00 / 23:20 の 3 トリガー）。`races` に翌日分が載っていることが前提である（通常は同日朝の `load-data` の ±3 日窓で取り込まれる）。JVRTOpen は発売前などで該当データなし（戻り値 -1）になり得るため、**前日夕方に速報が揃う保証はない**。週末の翌開催日向けの取りこぼし防止・早期反映を狙う。

**JVStable-RealtimeOnce**: **当日**向けの `realtime --once` で、日中のポーリングで取得漏れした以下を回収する。`install.ps1` は 3:00 / 19:30 の 2 トリガーを登録する。

- 時系列オッズ履歴（`odds_win_history` の中間 150+ 件）
- オッズ異常検知特徴量（`race_entries.odds_anomaly`）
- 変更イベントログ（`race_events`）
- スナップショット（`race_entry_snapshots`）
- 変更前の値（`_before` カラム）

**JVStable-Night**: 20:30 に確定データを取得する。`COALESCE` 保護と **`data_division` monotonic merge** により RealtimeOnce / RealtimeOncePrevDay / RealtimeOnceNextDay が書き込んだ確定成績を、低区分（出馬表 `2`）再送で消すことはない。

**JVStable-Audit**: `check-integrity` 成功時のみ `check-stubs` を実行する。`prune-error-logs` は前段の成否に関わらず常に実行し、90 日より古い解決済みログを削除する。各チェックコマンドは error_logs への記録時に重複排除（Upsert）を行うため、毎日実行しても同じ警告が蓄積されることはない。

### 3.3 共通設定

すべてのタスクに以下の共通設定が適用される。

| 項目             | 設定                                                                                  |
| ---------------- | ------------------------------------------------------------------------------------- |
| ログオンタイプ   | S4U（パスワード保存不要・ウィンドウ非表示）                                           |
| 実行レベル       | Highest（最上位の特権）                                                               |
| バッテリー動作   | 許可                                                                                  |
| プログラム       | 多くは `powershell.exe`（Hidden）。内部で `$env:USERPROFILE\.local\bin\uv.exe` を呼ぶ |
| 作業ディレクトリ | プロジェクトルート                                                                    |

---

## 4. タスク管理コマンド

```powershell
# タスク一覧
schtasks /query /tn "JVStable-*" /fo table

# 手動実行
schtasks /run /tn "JVStable-Realtime"
schtasks /run /tn "JVStable-RealtimeOncePrevDay" # 前日分の realtime --once
schtasks /run /tn "JVStable-RealtimeOnceNextDay" # 翌日分の realtime --once

# 無効化・有効化
schtasks /change /tn "JVStable-Realtime" /disable
schtasks /change /tn "JVStable-Realtime" /enable

# 削除
schtasks /delete /tn "JVStable-Realtime" /f
```

---

## 5. ログとモニタリング

### 5.1 ログファイル

タスクスケジューラ経由の JVStable コマンドは、`installer/install.ps1` が実行時の月（`01`〜`12`）を付与したパスへ `--log-file` で出力する。同一 stem のログは月内で追記される。

| 用途 / タスク                                  | ログファイル（例: 5 月実行時）                         |
| ---------------------------------------------- | ------------------------------------------------------ |
| JVStable-Morning / Night（`load-data`）        | `logs/load-data-month05.log`                           |
| JVStable-Realtime                              | `logs/realtime-month05.log`                            |
| JVStable-RealtimeOnce / OncePrev / OnceNextDay | `logs/realtime-once-month05.log`                       |
| JVStable-Audit（`check-integrity`）            | `logs/check-integrity-month05.log`                     |
| JVStable-Audit（`check-stubs`）                | `logs/check-stubs-month05.log`                         |
| JVStable-Audit（`prune-error-logs`）           | `logs/check-integrity-month05.log`（integrity と同一） |
| admin-ui（NSSM）                               | `logs/admin-ui-out.log`, `logs/admin-ui-error.log`     |
| extract-comments（NAS）                        | `logs/extract-comments.log`                            |
| analyze-comments（NAS）                        | `logs/analyze-comments.log`                            |
| embed-comments（NAS）                          | `logs/embed-comments.log`                              |

手動実行時の CLI 既定ログ（`logs/real-time.log` 等）は [commands.md](commands.md) を参照する。

### 5.2 タスク履歴の確認

```powershell
# タスク履歴を有効化
wevtutil set-log Microsoft-Windows-TaskScheduler/Operational /enabled:true

# 特定タスクの履歴を確認
Get-WinEvent -LogName 'Microsoft-Windows-TaskScheduler/Operational' |
    Where-Object { $_.Message -like '*JVStable-Realtime*' } |
    Select-Object -First 20 | Format-Table TimeCreated, Message -Wrap
```

---

## 6. トラブルシューティング

### 6.1 タスクが実行されない

```powershell
# タスクスケジューラサービスの確認
Get-Service -Name Schedule | Select-Object Status

# タスクの状態確認
schtasks /query /tn "JVStable-Realtime" /v /fo list

# 手動実行で動作確認
schtasks /run /tn "JVStable-Realtime"
```

### 6.2 サービスが起動しない / SERVICE_PAUSED

1. エラーログを確認する: `Get-Content logs\admin-ui-error.log -Tail 20`
2. 手動実行で動作確認する: `uv run jvstable admin-ui`
3. SERVICE_PAUSED の場合はサービスを削除して再登録する（§2.4 → §2.2 参照）

### 6.3 `.venv` が壊れている場合

エラーログに `ModuleNotFoundError` が出る場合、仮想環境を再作成する。

```powershell
Remove-Item -Recurse -Force .venv
uv sync --link-mode=copy   # Dropbox 環境ではハードリンク問題を回避
```

---

## 7. 完全アンインストール手順

### 7.1 一括アンインストール

```powershell
.\installer\uninstall.ps1
```

### 7.2 個別削除（手動）

```powershell
# NSSM サービスの削除
nssm stop jvstable-admin-ui
nssm remove jvstable-admin-ui confirm

# タスクスケジューラのタスク削除
schtasks /delete /tn "JVStable-Realtime" /f
schtasks /delete /tn "JVStable-Morning" /f
schtasks /delete /tn "JVStable-RealtimeOncePrevDay" /f
schtasks /delete /tn "JVStable-RealtimeOnceNextDay" /f
schtasks /delete /tn "JVStable-RealtimeOnce" /f
schtasks /delete /tn "JVStable-Night" /f
schtasks /delete /tn "JVStable-Audit" /f
```

### 7.3 削除されるもの・残るもの

| 項目                                  | 削除される      | 残る |
| ------------------------------------- | --------------- | ---- |
| Windows サービス（jvstable-admin-ui） | ○               | —    |
| タスクスケジューラ登録（JVStable-\*） | ○               | —    |
| NSSM 本体                             | △（オプション） | —    |
| ログファイル（`logs/` 配下）          | —               | ○    |
| アプリケーション本体                  | —               | ○    |
| データベース（PostgreSQL）            | —               | ○    |

---

## 8. 関連ドキュメント

- コマンド一覧: [commands.md](commands.md)
- リアルタイムコマンド設計: [realtime.md](realtime.md)
- 運用シナリオ: [scenarios.md](scenarios.md)
- 時系列オッズ一括取得（手動バックフィル用）: [commands.md - load-timeseries-odds](commands.md#15-load-timeseries-odds)
