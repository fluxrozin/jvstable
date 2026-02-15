# 起動方式と自動化

JVStable の起動方式と、**Windowsサービス + タスクスケジューラ** による自動化の手順をまとめる。日次更新・リアルタイム取得・障害復帰・PC 再起動後の自動復帰までを一括で扱う。

---

## 1. 自動化方式の概要

### 1.1 構成

| アプリ | 実行場所 | 方式 | 理由 |
|--------|---------|------|------|
| admin-ui | Windows | NSSM（Windowsサービス） | 常駐プロセス。OS起動時に自動開始 |
| realtime | Windows | タスクスケジューラ | 毎日8:00に起動、プロセス内でポーリング |
| morning (load-data) | Windows | タスクスケジューラ | 毎日9:00に起動、蓄積系データ（DM/TM・調教等）を取得して終了 |
| realtime-once | Windows | タスクスケジューラ | 毎日20:00に起動、全レースの速報データを一括取得して終了 |
| night (load-data) | Windows | タスクスケジューラ | 毎日20:25に起動、1回実行して終了 |
| audit (check-integrity / check-stubs) | Windows | タスクスケジューラ | 毎日21:00に起動、整合性チェックと残留ゴースト検知を実行して終了 |
| scraper（日次） | NAS | DSM タスクスケジューラ | 毎日21:00に起動、±3日の全レースを強制上書きで補完して終了。定期フラッシュで中間データを DB に確定し、異常終了時も自動リカバリで再開可能 |

**注意**: scraper は Synology NAS 上の Docker コンテナで動作するため、Windows タスクスケジューラではなく DSM のタスクスケジューラで管理する。NAS タスクスケジューラで実行されるのは日次モード（デフォルト）であり、±3日間の全レースを強制上書きで再取得する（`load-data` のデフォルト範囲と一致）。バックフィルは `--start-date` / `--end-date` で範囲を指定して手動実行する。バックフィル中にクラッシュした場合も、同じコマンドを再実行すれば自動リカバリ（JSONL 残データの DB フラッシュ + 未取得分のみモード切替）が働く。詳細は [スクレイピング運用](../extension/03-scraping-operations.md) を参照。

### 1.2 特徴

| 項目 | 内容 |
|------|------|
| **依存関係** | なし（Windowsネイティブ機能を使用） |
| **ターミナル非表示** | サービス・タスクともにバックグラウンド実行 |
| **PC再起動後** | サービスは自動開始、タスクは次回スケジュールで実行 |
| **ログ** | 各アプリのログファイルに出力 |

### 1.3 インストーラースクリプト

`installer/` フォルダに一括セットアップ・アンインストール・状態確認のスクリプトを用意している。手動で個別設定する代わりに、これらを使用することを推奨する。

```powershell
# インストール（管理者権限）
.\installer\install.ps1

# 状態確認（管理者権限不要）
.\installer\status.ps1

# アンインストール（管理者権限）
.\installer\uninstall.ps1
```

詳細は [installer/README.md](../../../installer/README.md) を参照。

---

## 2. NSSM によるサービス化（admin-ui）

### 2.1 NSSM のインストール

```powershell
# Scoop 経由
scoop install nssm

# または直接ダウンロード: https://nssm.cc/download
```

### 2.2 サービス登録

管理者権限の PowerShell で実行する。

```powershell
# サービス登録（.venv の Python を直接使用）
nssm install jvstable-admin-ui "C:\Users\aoki\Dropbox\Projects\jvstable\.venv\Scripts\python.exe"
nssm set jvstable-admin-ui AppParameters "-m jvstable.admin_ui.app"
nssm set jvstable-admin-ui AppDirectory "C:\Users\aoki\Dropbox\Projects\jvstable"
nssm set jvstable-admin-ui AppStdout "C:\Users\aoki\Dropbox\Projects\jvstable\logs\admin-ui-out.log"
nssm set jvstable-admin-ui AppStderr "C:\Users\aoki\Dropbox\Projects\jvstable\logs\admin-ui-error.log"
nssm set jvstable-admin-ui AppEnvironmentExtra "PYTHONIOENCODING=utf-8"
nssm set jvstable-admin-ui Start SERVICE_AUTO_START

# サービス開始
nssm start jvstable-admin-ui
```

**注意**: 
- `uv run` ではなく `.venv\Scripts\python.exe` を直接使用する。NSSM サービスは `LocalSystem` アカウントで実行されるため、`uv` がユーザー環境（キャッシュや Python パス）にアクセスできず失敗する。`.venv` 内の Python を直接呼び出すことでこの問題を回避できる。
- `AppEnvironmentExtra` で `PYTHONIOENCODING=utf-8` を設定することで、Pythonの標準出力・標準エラーのエンコーディングをUTF-8に統一し、ログファイルの日本語が正しく表示される。設定しない場合、WindowsのエラーメッセージがShift-JISで出力され、文字化けする可能性がある。

### 2.3 サービス管理コマンド

```powershell
# 状態確認
nssm status jvstable-admin-ui

# 停止・開始・再起動
nssm stop jvstable-admin-ui
nssm start jvstable-admin-ui
nssm restart jvstable-admin-ui

# 設定変更（GUIエディタ）
nssm edit jvstable-admin-ui
```

### 2.4 サービスの削除（元に戻す）

サービス登録を解除して元の状態に戻す場合：

```powershell
# 1. サービスを停止
nssm stop jvstable-admin-ui

# 2. サービスを削除（confirm で確認なしに削除）
nssm remove jvstable-admin-ui confirm
```

**注意**: `nssm remove` で、`nssm set` で設定した全ての項目（AppParameters、AppDirectory、AppStdout等）がまとめて削除される。個別に削除する必要はない。

削除後は、手動でコマンドを実行する形に戻る：

```powershell
cd C:\Users\aoki\Dropbox\Projects\jvstable
uv run python -m jvstable.admin_ui.app
```

### 2.5 障害時の自動復旧

NSSM はデフォルトでプロセス異常終了時に自動再起動する。再起動間隔や回数制限を設定する場合：

```powershell
# 再起動遅延（ミリ秒）
nssm set jvstable-admin-ui AppThrottle 5000

# 再起動回数制限（0 = 無制限）
nssm set jvstable-admin-ui AppRestartDelay 5000
```

---

## 3. タスクスケジューラによるスケジュール実行

### 3.1 タスク一覧

| タスク名 | 実行時刻 | コマンド |
|---------|---------|---------|
| JVStable-Realtime | 毎日 8:00 | `uv run python -m jvstable.cli realtime` |
| JVStable-Morning | 毎日 9:00 | `uv run python -m jvstable.cli load-data --log-file logs/morning.log` |
| JVStable-RealtimeOnce | 毎日 20:00 | `uv run python -m jvstable.cli realtime --once --log-file logs/realtime-once.log` |
| JVStable-Night | 毎日 20:25 | `uv run python -m jvstable.cli load-data --log-file logs/night.log` |
| JVStable-Audit | 毎日 21:00 | `uv run python -m jvstable.cli check-integrity --log-file logs/audit.log && uv run python -m jvstable.cli check-stubs --log-file logs/audit.log` |

**JVStable-Realtime** は異常終了時に 5 分間隔で最大 3 回再試行する設定を持つ。正常終了（非開催日の即終了・最終レース後の終了）では再試行は発生しない。

**JVStable-Morning** は朝 9:00 に蓄積系データ（DM: マイニング予測、TM: 調教データ等）を取得する。realtime（8:00〜）でリアルタイム速報取得が開始された後に、前日夜〜当日朝に提供された蓄積データを補完する役割を持つ。UPSERT の `COALESCE` 保護により、realtime で取得済みのリアルタイムデータを上書きすることはない。

**JVStable-RealtimeOnce** は 20:00 に `realtime --once` を実行し、当日全レースの速報データを一括取得する。日中のポーリング（JVStable-Realtime）がタイミングウィンドウの制約で取得漏れしたデータを補完する役割を持つ。特に以下のデータは `load-data`（蓄積系）では取得できないため、このタスクで回収する:
- **時系列オッズ履歴**（`odds_win_history` の中間150+件 — 0B41 由来）
- **オッズ異常検知特徴量**（`race_entries.odds_anomaly`）
- **race_events**（天候・騎手変更等のイベントログ）
- **race_entry_snapshots**（post_race スナップショット）
- **変更前の値**（`_before` カラム — 0B14 の JC/WE 等由来）

20:00 実行は最終レース確定（通常17時前後）から十分な余裕があり、後続の JVStable-Night（20:25）までに確実に完了する。JVStable-Night の `load-data` は蓄積系の確定データで上書きするが、`COALESCE` 保護により `realtime --once` が書き込んだ `_before` カラムや `odds_anomaly` を消すことはない。

**JVStable-Audit** は JVStable-Night（load-data）の完了後に整合性チェックと残留ゴースト検知を実行する。不整合やゴーストが検出された場合は `error_logs` テーブルに記録され、admin-ui ダッシュボードから確認できる。`check-integrity` は不整合時に終了コード 1 を返すため、後続の `check-stubs` はスキップされる（`&&` による連結）。

### 3.2 GUI での登録手順（JVStable-Realtime）

1. `taskschd.msc` を開く（または「タスク スケジューラ」で検索）
2. 「タスクの作成」を選択（「基本タスクの作成」ではなく）
3. 以下の設定を行う

#### 全般タブ

| 項目 | 設定 |
|------|------|
| 名前 | `JVStable-Realtime` |
| セキュリティオプション | 「ユーザーがログオンしているかどうかにかかわらず実行する」 |
| 最上位の特権で実行する | チェック |

#### トリガータブ

| 項目 | 設定 |
|------|------|
| 開始 | 毎日 |
| 開始時刻 | 8:00:00 |

#### 操作タブ

| 項目 | 設定 |
|------|------|
| プログラム/スクリプト | `C:\Users\aoki\.local\bin\uv.exe` |
| 引数の追加 | `run python -m jvstable.cli realtime` |
| 開始（オプション） | `C:\Users\aoki\Dropbox\Projects\jvstable` |

#### 設定タブ

| 項目 | 設定 |
|------|------|
| タスクを停止するまでの時間 | 12時間 |
| タスクが失敗した場合の再起動の間隔 | 5分間 |
| 再起動の試行の最大数 | 3回 |
| 要求時に実行する | チェック |

### 3.3 GUI での登録手順（JVStable-Morning）

1. `taskschd.msc` を開く（または「タスク スケジューラ」で検索）
2. 「タスクの作成」を選択（「基本タスクの作成」ではなく）
3. 以下の設定を行う

#### 全般タブ

| 項目 | 設定 |
|------|------|
| 名前 | `JVStable-Morning` |
| セキュリティオプション | 「ユーザーがログオンしているかどうかにかかわらず実行する」 |
| 最上位の特権で実行する | チェック |

#### トリガータブ

| 項目 | 設定 |
|------|------|
| 開始 | 毎日 |
| 開始時刻 | 9:00:00 |

#### 操作タブ

| 項目 | 設定 |
|------|------|
| プログラム/スクリプト | `C:\Users\aoki\.local\bin\uv.exe` |
| 引数の追加 | `run python -m jvstable.cli load-data --log-file logs/morning.log` |
| 開始（オプション） | `C:\Users\aoki\Dropbox\Projects\jvstable` |

#### 設定タブ

| 項目 | 設定 |
|------|------|
| タスクを停止するまでの時間 | 1時間 |
| 要求時に実行する | チェック |

### 3.4 GUI での登録手順（JVStable-RealtimeOnce）

1. `taskschd.msc` を開く（または「タスク スケジューラ」で検索）
2. 「タスクの作成」を選択（「基本タスクの作成」ではなく）
3. 以下の設定を行う

#### 全般タブ

| 項目 | 設定 |
|------|------|
| 名前 | `JVStable-RealtimeOnce` |
| セキュリティオプション | 「ユーザーがログオンしているかどうかにかかわらず実行する」 |
| 最上位の特権で実行する | チェック |

#### トリガータブ

| 項目 | 設定 |
|------|------|
| 開始 | 毎日 |
| 開始時刻 | 20:00:00 |

#### 操作タブ

| 項目 | 設定 |
|------|------|
| プログラム/スクリプト | `C:\Users\aoki\.local\bin\uv.exe` |
| 引数の追加 | `run python -m jvstable.cli realtime --once --log-file logs/realtime-once.log` |
| 開始（オプション） | `C:\Users\aoki\Dropbox\Projects\jvstable` |

#### 設定タブ

| 項目 | 設定 |
|------|------|
| タスクを停止するまでの時間 | 20分 |
| 要求時に実行する | チェック |

### 3.5 GUI での登録手順（JVStable-Night）

1. `taskschd.msc` を開く（または「タスク スケジューラ」で検索）
2. 「タスクの作成」を選択（「基本タスクの作成」ではなく）
3. 以下の設定を行う

#### 全般タブ

| 項目 | 設定 |
|------|------|
| 名前 | `JVStable-Night` |
| セキュリティオプション | 「ユーザーがログオンしているかどうかにかかわらず実行する」 |
| 最上位の特権で実行する | チェック |

#### トリガータブ

| 項目 | 設定 |
|------|------|
| 開始 | 毎日 |
| 開始時刻 | 20:25:00 |

#### 操作タブ

| 項目 | 設定 |
|------|------|
| プログラム/スクリプト | `C:\Users\aoki\.local\bin\uv.exe` |
| 引数の追加 | `run python -m jvstable.cli load-data --log-file logs/night.log` |
| 開始（オプション） | `C:\Users\aoki\Dropbox\Projects\jvstable` |

#### 設定タブ

| 項目 | 設定 |
|------|------|
| タスクを停止するまでの時間 | 1時間 |
| 要求時に実行する | チェック |

### 3.6 GUI での登録手順（JVStable-Audit）

1. `taskschd.msc` を開く（または「タスク スケジューラ」で検索）
2. 「タスクの作成」を選択（「基本タスクの作成」ではなく）
3. 以下の設定を行う

#### 全般タブ

| 項目 | 設定 |
|------|------|
| 名前 | `JVStable-Audit` |
| セキュリティオプション | 「ユーザーがログオンしているかどうかにかかわらず実行する」 |
| 最上位の特権で実行する | チェック |

#### トリガータブ

| 項目 | 設定 |
|------|------|
| 開始 | 毎日 |
| 開始時刻 | 21:00:00 |

#### 操作タブ

| 項目 | 設定 |
|------|------|
| プログラム/スクリプト | `C:\Windows\System32\cmd.exe` |
| 引数の追加 | `/c "C:\Users\aoki\.local\bin\uv.exe" run python -m jvstable.cli check-integrity --log-file logs/audit.log && "C:\Users\aoki\.local\bin\uv.exe" run python -m jvstable.cli check-stubs --log-file logs/audit.log` |
| 開始（オプション） | `C:\Users\aoki\Dropbox\Projects\jvstable` |

**注意**: `check-integrity` と `check-stubs` を `&&` で連結しているため、`cmd.exe` 経由で実行する。`check-integrity` が不整合を検出して終了コード 1 を返した場合、`check-stubs` はスキップされる。

#### 設定タブ

| 項目 | 設定 |
|------|------|
| タスクを停止するまでの時間 | 10分 |
| 要求時に実行する | チェック |

### 3.7 PowerShell での登録

```powershell
# realtime タスク（毎日 8:00、異常終了時は5分間隔で最大3回再試行）
$action = New-ScheduledTaskAction `
    -Execute "C:\Users\aoki\.local\bin\uv.exe" `
    -Argument "run python -m jvstable.cli realtime" `
    -WorkingDirectory "C:\Users\aoki\Dropbox\Projects\jvstable"

$trigger = New-ScheduledTaskTrigger -Daily -At 8:00AM

$settings = New-ScheduledTaskSettingsSet `
    -ExecutionTimeLimit (New-TimeSpan -Hours 12) `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 5)

# S4U（Service for User）ログオンタイプ: パスワード保存不要・ウィンドウ非表示
$principal = New-ScheduledTaskPrincipal `
    -UserId $env:USERNAME `
    -LogonType S4U `
    -RunLevel Highest

Register-ScheduledTask `
    -TaskName "JVStable-Realtime" `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Principal $principal

# morning タスク（毎日 9:00）
$action = New-ScheduledTaskAction `
    -Execute "C:\Users\aoki\.local\bin\uv.exe" `
    -Argument "run python -m jvstable.cli load-data --log-file logs/morning.log" `
    -WorkingDirectory "C:\Users\aoki\Dropbox\Projects\jvstable"

$trigger = New-ScheduledTaskTrigger -Daily -At 9:00AM

$settings = New-ScheduledTaskSettingsSet `
    -ExecutionTimeLimit (New-TimeSpan -Hours 1) `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries

$principal = New-ScheduledTaskPrincipal `
    -UserId $env:USERNAME `
    -LogonType S4U `
    -RunLevel Highest

Register-ScheduledTask `
    -TaskName "JVStable-Morning" `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Principal $principal

# realtime-once タスク（毎日 20:00、load-data の前に速報データを一括回収）
$action = New-ScheduledTaskAction `
    -Execute "C:\Users\aoki\.local\bin\uv.exe" `
    -Argument "run python -m jvstable.cli realtime --once --log-file logs/realtime-once.log" `
    -WorkingDirectory "C:\Users\aoki\Dropbox\Projects\jvstable"

$trigger = New-ScheduledTaskTrigger -Daily -At 8:00PM

$settings = New-ScheduledTaskSettingsSet `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 20) `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries

$principal = New-ScheduledTaskPrincipal `
    -UserId $env:USERNAME `
    -LogonType S4U `
    -RunLevel Highest

Register-ScheduledTask `
    -TaskName "JVStable-RealtimeOnce" `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Principal $principal

# night タスク（毎日 20:25）
$action = New-ScheduledTaskAction `
    -Execute "C:\Users\aoki\.local\bin\uv.exe" `
    -Argument "run python -m jvstable.cli load-data --log-file logs/night.log" `
    -WorkingDirectory "C:\Users\aoki\Dropbox\Projects\jvstable"

$trigger = New-ScheduledTaskTrigger -Daily -At 8:25PM

$settings = New-ScheduledTaskSettingsSet `
    -ExecutionTimeLimit (New-TimeSpan -Hours 1) `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries

$principal = New-ScheduledTaskPrincipal `
    -UserId $env:USERNAME `
    -LogonType S4U `
    -RunLevel Highest

Register-ScheduledTask `
    -TaskName "JVStable-Night" `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Principal $principal

# audit タスク（毎日 21:00）
$action = New-ScheduledTaskAction `
    -Execute "C:\Windows\System32\cmd.exe" `
    -Argument '/c "C:\Users\aoki\.local\bin\uv.exe" run python -m jvstable.cli check-integrity --log-file logs/audit.log && "C:\Users\aoki\.local\bin\uv.exe" run python -m jvstable.cli check-stubs --log-file logs/audit.log' `
    -WorkingDirectory "C:\Users\aoki\Dropbox\Projects\jvstable"

$trigger = New-ScheduledTaskTrigger -Daily -At 9:00PM

$settings = New-ScheduledTaskSettingsSet `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 10) `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries

$principal = New-ScheduledTaskPrincipal `
    -UserId $env:USERNAME `
    -LogonType S4U `
    -RunLevel Highest

Register-ScheduledTask `
    -TaskName "JVStable-Audit" `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Principal $principal
```

**ウィンドウ非表示の仕組み**: `LogonType S4U`（Service for User）を指定すると、タスクは「ユーザーがログオンしているかどうかにかかわらず実行する」モードで登録される。この場合、コンソールウィンドウは**表示されない**。`S4U` はパスワードの保存も不要であり、セキュリティ上も推奨される方式である。ただし、ネットワークリソースへのアクセスが必要な場合は `Password` ログオンタイプを使用する。

**注意**: GUI で登録する場合は、「全般」タブで「ユーザーがログオンしているかどうかにかかわらず実行する」を選択すれば同等の動作となる（3.2節〜3.4節参照）。

### 3.8 タスク管理コマンド

```powershell
# タスク一覧
schtasks /query /tn "JVStable-*" /fo table

# 手動実行
schtasks /run /tn "JVStable-Realtime"

# 無効化・有効化
schtasks /change /tn "JVStable-Realtime" /disable
schtasks /change /tn "JVStable-Realtime" /enable

# 削除
schtasks /delete /tn "JVStable-Realtime" /f
```

---

## 4. リアルタイム取得のスケジューリング詳細

### 4.1 設計思想

リアルタイム取得（`realtime` コマンド）は、**1日1回の起動 + プロセス内ポーリング**で実現する。レースごとにタスクを登録する必要はない。

| 項目 | 値 |
|------|-----|
| タスクスケジューラ登録数 | **1件**（毎日8:00） |
| プロセス起動回数 | 1回/日 |
| プロセス稼働時間 | 約9時間（8:00〜17:00、確定値取得含む） |
| 内部ポーリング回数 | 約100回/日 |
| ポーリング間隔 | 5分 |

### 4.2 アルゴリズム：固定間隔ポーリング + 時間窓判定

```
タスクスケジューラ
└── JVStable-Realtime（毎日8:00、1件のみ）
    └── realtime プロセス起動
        └── プロセス内ループ（5分ごと）
            ├── 全レースの発走時刻をチェック
            ├── 条件を満たすレースのみ取得
            └── 全レース完了後 → プロセス終了
```

#### 時間窓による取得判定

各ポーリング時に、全レースに対して以下の判定を行う。

```python
def should_fetch(race_start_time: datetime, now: datetime) -> str | None:
    """取得すべきタイミングか判定する."""
    minutes_until_start = (race_start_time - now).total_seconds() / 60
    
    if 55 <= minutes_until_start < 65:
        return "first"    # 1回目（発走60分前±5分）
    if 25 <= minutes_until_start < 35:
        return "second"   # 2回目（発走30分前±5分）
    if -45 <= minutes_until_start < -35:
        return "result"   # 確定値（発走後35〜45分）
    return None
```

#### 取得タイミング

| タイミング | 時間窓 | 取得内容 | 用途 |
|-----------|--------|---------|------|
| 1回目（first） | 発走55〜65分前 | オッズ、票数、レース情報、マイニング予想 | 基準値（異常検知用） |
| 2回目（second） | 発走25〜35分前 | 上記 + 馬体重 | 予測用、異常検知の比較値 |
| 確定値（result） | 発走後35〜45分 | レース情報（着順・タイム・払戻）、確定オッズ、票数、馬体重 | 確定値の記録 |

### 4.3 動作イメージ（3場開催の例）

```
時刻       処理内容
───────────────────────────────────────────────────
8:00       起動、DBから当日36レース取得
           ┌─────────────────────────────────────┐
           │ レース一覧（例）                     │
           │ 東京1R: 10:00 発走                  │
           │ 中山1R: 10:05 発走                  │
           │ 阪神1R: 10:10 発走                  │
           │ ...                                 │
           │ 東京12R: 16:25 発走                 │
           └─────────────────────────────────────┘

8:10       ポーリング → 全レース「発走65分以上前」→ 対象なし

9:00       ポーリング
           東京1R: 60分前 → ★1回目取得（55〜65分前）
           中山1R: 65分前 → ★1回目取得（境界）
           阪神1R: 70分前 → 対象外

9:05       ポーリング
           東京1R: 55分前 → 対象外（1回目済み）
           中山1R: 60分前 → 対象外（1回目済み）
           阪神1R: 65分前 → ★1回目取得（境界）

9:25       ポーリング
           東京1R: 35分前 → ★2回目取得（25〜35分前）
           中山1R: 30分前 → ★2回目取得
           阪神1R: 35分前 → ★2回目取得（境界）

...（以下繰り返し）...

16:55      東京12R: 発走後35分 → ★確定値取得
...

17:00      全レース確定値取得完了 → プロセス終了
```

### 4.4 複数レース同時取得（競合）への対応

3場開催では発走時刻が5〜10分間隔でずれるため、同じポーリングで複数レースが取得対象になる。

```python
for race in races:
    timing = should_fetch(race.start_time, datetime.now())
    if timing:
        fetch_and_save(race, timing)  # 1レース5〜15秒
```

**順次処理**で対応する。

| 項目 | 値 |
|------|-----|
| 同時対象の最大レース数 | 6〜8レース |
| 処理時間（最悪ケース） | 8レース × 15秒 = 2分 |
| ポーリング間隔 | 5分 |

→ 余裕があり、問題にならない。

### 4.5 発走時刻変更への対応

- 発走時刻はDBから毎ポーリング時に取得
- 速報データ（0B14: 発走時刻変更）でDBが更新されれば、次のポーリングで反映
- 時間窓（±5分）があるため、多少のずれは吸収可能

### 4.6 非開催日の動作

```python
def has_races_today(conn, target_date: date) -> bool:
    """当日にレースがあるか判定する."""
    result = conn.execute(text("""
        SELECT COUNT(*) FROM races WHERE race_date = :race_date
    """), {"race_date": target_date})
    return result.scalar() > 0
```

- 起動時にDBの `races` テーブルを確認
- 当日レースがなければ即終了（数秒）
- 毎日起動しても問題なし（祝日開催・年末年始にも自動対応）

---

## 5. 朝取得（morning）の詳細

### 5.1 概要

`load-data` コマンドで蓄積系データ（マイニング予測・調教データ等）を取り込む。realtime が 8:00 に起動しリアルタイム速報の取得を開始した後、9:00 に前日夜〜当日朝に JRA-VAN から提供された蓄積データを補完する。

| 項目 | 内容 |
|------|------|
| 実行時刻 | 9:00（realtime 起動後） |
| 所要時間 | 数分 |
| 冪等性 | あり（UPSERT） |
| ログ | `logs/morning.log` |

### 5.2 主な取得データ

| レコード種別 | 内容 | 提供タイミング |
|------------|------|--------------|
| DM | マイニング予測 | 前日夜〜当日朝に提供 |
| TM | 調教データ | 前日〜当日に提供 |
| SE | 出走表（枠順確定・馬体重等） | 木曜〜レース当日 |
| RA | レース詳細（天候・馬場等） | 木曜〜レース当日 |

### 5.3 realtime との競合防止

UPSERT の `COALESCE` 保護により、morning（load-data）の実行時に realtime で取得済みのリアルタイムデータ（オッズ、馬体重、騎手変更、出走取消等）を NULL や古いデータで上書きすることはない。

### 5.4 開催日判定

**判定不要**。毎日実行しても問題ない。

- 開催日: 蓄積データが取り込まれる
- 非開催日: 取得対象なし → 数秒で終了

---

## 6. 夜間一括取得（realtime-once）の詳細

### 6.1 概要

`realtime --once` コマンドで当日全レースの速報データを一括取得する。日中のポーリング（JVStable-Realtime）がタイミングウィンドウの制約で取得漏れしたデータを、`load-data`（蓄積系）では補完できないリアルタイム専用データとともに回収する。

| 項目 | 内容 |
|------|------|
| 実行時刻 | 20:00（load-data の25分前） |
| 所要時間 | 数分（全レース × 8〜10 dataspec） |
| 冪等性 | あり（UPSERT） |
| ログ | `logs/realtime-once.log` |

### 6.2 load-data では取得できないデータ

以下のデータはリアルタイム API（JVRTOpen）専用であり、蓄積系（JVOpen）では取得できない。`realtime --once` で回収する。

| データ | 保存先 | 備考 |
|--------|--------|------|
| 時系列オッズ履歴 | `odds_win_history`（150+件/レース） | 0B41 由来 |
| オッズ異常検知特徴量 | `race_entries.odds_anomaly` | 時系列から算出 |
| 変更イベントログ | `race_events` | 天候・騎手変更・出走取消等 |
| スナップショット | `race_entry_snapshots` | post_race タイミング |
| 変更前の値 | `_before` カラム各種 | 0B14（JC/WE 等）由来 |

### 6.3 load-data との順序関係

`realtime --once`（20:00）→ `load-data`（20:25）の順で実行する。`load-data` は蓄積系の確定データで `races` / `race_entries` を上書きするが、`COALESCE` 保護により `realtime --once` が書き込んだ `odds_anomaly` や `_before` カラムを NULL に戻すことはない。

### 6.4 開催日判定

**判定不要**。毎日実行しても問題ない。非開催日は対象レースがなく数秒で終了する。

---

## 7. 日次更新（night）の詳細

### 7.1 概要

`load-data` コマンドで当日の確定データを取り込む。

| 項目 | 内容 |
|------|------|
| 実行時刻 | 20:25（最終レース終了後） |
| 所要時間 | 数分〜10分 |
| 冪等性 | あり（UPSERT） |

### 7.2 開催日判定

**判定不要**。毎日実行しても問題ない。

- 開催日: データが取り込まれる
- 非開催日: 取得対象なし → 数秒で終了

---

## 8. ログとモニタリング

### 8.1 ログファイル

| アプリ | ログファイル |
|--------|-------------|
| admin-ui | `logs/admin-ui-out.log`, `logs/admin-ui-error.log` |
| realtime | `logs/realtime.log`（アプリ内）、標準出力はタスク履歴 |
| morning | `logs/morning.log` |
| realtime-once | `logs/realtime-once.log` |
| night | `logs/night.log` |
| audit | `logs/audit.log` |

### 8.2 タスク履歴の確認

タスクスケジューラの「履歴」タブで実行結果を確認できる。履歴が表示されない場合：

```powershell
# タスク履歴を有効化
wevtutil set-log Microsoft-Windows-TaskScheduler/Operational /enabled:true
```

### 8.3 サービス状態の確認

```powershell
# NSSMサービスの状態
nssm status jvstable-admin-ui

# Windowsサービス管理画面
services.msc
```

---

## 9. トラブルシューティング

### 9.1 タスクが実行されない

1. **タスクスケジューラサービスの確認**

   ```powershell
   Get-Service -Name Schedule | Select-Object Status
   ```

2. **タスクの状態確認**

   ```powershell
   schtasks /query /tn "JVStable-Realtime" /v /fo list
   ```

3. **手動実行で動作確認**

   ```powershell
   schtasks /run /tn "JVStable-Realtime"
   ```

### 9.2 サービスが起動しない / SERVICE_PAUSED になる

1. **エラーログの確認**

   ```powershell
   Get-Content "C:\Users\aoki\Dropbox\Projects\jvstable\logs\admin-ui-error.log" -Tail 20
   ```

2. **NSSMログの確認**

   ```powershell
   nssm status jvstable-admin-ui
   ```

3. **イベントログの確認**

   ```powershell
   Get-EventLog -LogName Application -Source nssm -Newest 10
   ```

4. **手動実行で動作確認**

   ```powershell
   cd C:\Users\aoki\Dropbox\Projects\jvstable
   uv run python -m jvstable.admin_ui.app
   ```

5. **SERVICE_PAUSED 状態の場合**

   サービスが短時間で繰り返しクラッシュすると、NSSM がスロットリング（再起動遅延）を行い `SERVICE_PAUSED` 状態になる。以下の手順で復旧する：

   ```powershell
   # 管理者権限で実行
   nssm stop jvstable-admin-ui
   nssm remove jvstable-admin-ui confirm

   # 再登録（2.2 節参照）
   nssm install jvstable-admin-ui "C:\Users\aoki\Dropbox\Projects\jvstable\.venv\Scripts\python.exe"
   nssm set jvstable-admin-ui AppParameters "-m jvstable.admin_ui.app"
   nssm set jvstable-admin-ui AppDirectory "C:\Users\aoki\Dropbox\Projects\jvstable"
   nssm set jvstable-admin-ui AppStdout "C:\Users\aoki\Dropbox\Projects\jvstable\logs\admin-ui-out.log"
   nssm set jvstable-admin-ui AppStderr "C:\Users\aoki\Dropbox\Projects\jvstable\logs\admin-ui-error.log"
   nssm set jvstable-admin-ui Start SERVICE_AUTO_START
   nssm start jvstable-admin-ui
   ```

6. **`.venv` が壊れている場合**

   エラーログに `ModuleNotFoundError` や `Querying Python failed` が出る場合、仮想環境を再作成する：

   ```powershell
   cd C:\Users\aoki\Dropbox\Projects\jvstable
   Remove-Item -Recurse -Force .venv
   uv sync --link-mode=copy  # Dropbox 環境ではハードリンク問題を回避
   ```

### 9.3 realtimeが途中で停止する

1. **ログファイルの確認**

   ```powershell
   Get-Content logs/realtime.log -Tail 50
   ```

2. **タスクの実行時間制限を確認**（デフォルト3日→12時間に設定推奨）

3. **JV-Link接続エラーの場合**: JV-Linkサービスの再起動

4. **クラッシュ時の自動再試行**: タスクスケジューラの設定で「異常終了時に 5 分間隔で最大 3 回再試行」が有効になっている。タスク履歴で再試行の記録を確認できる。3 回の再試行後も復旧しない場合は、手動で原因を調査する必要がある

   ```powershell
   # タスク履歴の確認
   Get-WinEvent -LogName 'Microsoft-Windows-TaskScheduler/Operational' |
       Where-Object { $_.Message -like '*JVStable-Realtime*' } |
       Select-Object -First 20 | Format-Table TimeCreated, Message -Wrap
   ```

---

## 10. PM2からの移行手順

既存のPM2環境から移行する場合の手順。

### 10.1 PM2の停止・削除

```powershell
# 全プロセス停止
pm2 stop all

# プロセス削除
pm2 delete all

# スタートアップ解除
pm2-startup uninstall

# （オプション）PM2アンインストール
npm uninstall -g pm2 pm2-windows-startup
```

### 10.2 新方式の設定

1. NSSMのインストール（2.1節）
2. admin-uiサービスの登録（2.2節）
3. タスクスケジューラへのタスク登録（3.2節または3.3節）

### 10.3 ecosystem.config.js の扱い

`ecosystem.config.js` は不要になる。削除するか、参考用に残しておく。

---

## 11. 完全アンインストール手順

自動化をすべて解除し、元の手動実行に戻す手順を示す。管理者権限の PowerShell で実行する。

### 11.1 一括アンインストールスクリプト

`installer/uninstall.ps1` を管理者権限の PowerShell で実行する。

```powershell
.\installer\uninstall.ps1
```

対話形式でサービス・タスク・NSSM の削除を行う。詳細は [installer/README.md](../../../installer/README.md) を参照。

### 11.2 個別削除（手動）

一括スクリプトを使わず個別に削除する場合の手順：

```powershell
# --- NSSM サービスの削除 ---
nssm stop jvstable-admin-ui
nssm remove jvstable-admin-ui confirm

# --- タスクスケジューラのタスク削除 ---
schtasks /delete /tn "JVStable-Realtime" /f
schtasks /delete /tn "JVStable-Morning" /f
schtasks /delete /tn "JVStable-RealtimeOnce" /f
schtasks /delete /tn "JVStable-Night" /f
schtasks /delete /tn "JVStable-Audit" /f

# --- NSSM 自体のアンインストール（オプション） ---
scoop uninstall nssm
```

### 11.3 削除されるもの・残るもの

| 項目 | 削除される | 残る |
|------|-----------|------|
| Windows サービス（jvstable-admin-ui） | ○ | - |
| タスクスケジューラ登録（JVStable-*） | ○ | - |
| NSSM 本体 | △（オプション） | - |
| ログファイル（`logs/` 配下） | - | ○ |
| アプリケーション本体（`src/`、`.venv/`） | - | ○ |
| データベース（PostgreSQL） | - | ○ |
| `.env`、`pyproject.toml` 等の設定 | - | ○ |

**ログファイル**は自動削除しない。不要であれば手動で削除する：

```powershell
Remove-Item logs/admin-ui-out.log, logs/admin-ui-error.log, logs/realtime.log, logs/morning.log, logs/realtime-once.log, logs/night.log, logs/audit.log -ErrorAction SilentlyContinue
```

### 11.4 アンインストール後の動作確認

```powershell
# サービスが存在しないことを確認
nssm status jvstable-admin-ui
# → "Can't open service!" と表示されれば OK

# タスクが存在しないことを確認
schtasks /query /tn "JVStable-Realtime" 2>&1
schtasks /query /tn "JVStable-Night" 2>&1
# → "エラー: 指定されたファイルが見つかりません" と表示されれば OK

# 手動実行で正常動作を確認
cd C:\Users\aoki\Dropbox\Projects\jvstable
uv run python -m jvstable.admin_ui.app
```

---

## 12. 関連ドキュメント

- 管理 UI: [05-admin-ui.md](../extension/05-admin-ui.md)
- リアルタイム速報コマンド設計: [10-realtime-command.md](../spec/10-realtime-command.md)
- 運用シナリオ（初回構築・日次・障害時）: [03-scenarios.md](03-scenarios.md)
- コマンド一覧: [02-commands.md](02-commands.md)
- DevOps・監視・ログ: [06-devops.md](06-devops.md)

