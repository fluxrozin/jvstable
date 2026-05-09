#Requires -RunAsAdministrator
<#
.SYNOPSIS
    JVStable 自動化のインストール
.DESCRIPTION
    以下を一括でセットアップする:
    1. NSSM のインストール（Scoop 経由）
    2. admin-ui の Windows サービス登録（NSSM）
    3. タスクスケジューラへのタスク登録（realtime / morning / realtime-once / realtime-once-next / night / audit）
    すべてバックグラウンド実行（ウィンドウ非表示）となる。
.NOTES
    管理者権限の PowerShell で実行すること。
    詳細: docs/operations/automation.md
#>

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

# ─────────────────────────────────────────────
# 設定値
# ─────────────────────────────────────────────

# プロジェクトルート: このスクリプトの親ディレクトリ
$ProjectRoot = (Resolve-Path "$PSScriptRoot\..").Path

$ServiceName   = "jvstable-admin-ui"
$TaskRealtime      = "JVStable-Realtime"
$TaskMorning       = "JVStable-Morning"
$TaskRealtimeOnce  = "JVStable-RealtimeOnce"
$TaskRealtimeOnceNext = "JVStable-RealtimeOnceNextDay"
$TaskNight         = "JVStable-Night"
$TaskAudit         = "JVStable-Audit"

$VenvPython    = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$VenvJvstable  = Join-Path $ProjectRoot ".venv\Scripts\jvstable.exe"
$UvExe         = Join-Path $env:USERPROFILE ".local\bin\uv.exe"
$LogDir        = Join-Path $ProjectRoot "logs"

# ─────────────────────────────────────────────
# ユーティリティ関数
# ─────────────────────────────────────────────

function Write-Step {
    param([string]$Step, [string]$Message)
    Write-Host "`n[$Step] $Message" -ForegroundColor Yellow
}

function Write-Ok {
    param([string]$Message)
    Write-Host "  $Message" -ForegroundColor Green
}

function Write-Skip {
    param([string]$Message)
    Write-Host "  $Message" -ForegroundColor Gray
}

function Write-Warn {
    param([string]$Message)
    Write-Host "  $Message" -ForegroundColor Magenta
}

function Test-NssmServiceExists {
    param([string]$Name)
    $result = [string](nssm status $Name 2>&1)
    return ($result -notmatch "Can't open service")
}

# ─────────────────────────────────────────────
# 前提条件チェック
# ─────────────────────────────────────────────

Write-Host "============================================" -ForegroundColor Cyan
Write-Host " JVStable 自動化インストーラー" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "プロジェクト: $ProjectRoot"
Write-Host "ユーザー:     $env:USERNAME"

# .venv の存在確認
if (-not (Test-Path $VenvPython)) {
    Write-Host "`n[ERROR] .venv が見つからない: $VenvPython" -ForegroundColor Red
    Write-Host "  先に 'uv sync --link-mode=copy' を実行して .venv を作成すること。" -ForegroundColor Red
    exit 1
}

# uv の存在確認
if (-not (Test-Path $UvExe)) {
    Write-Host "`n[ERROR] uv が見つからない: $UvExe" -ForegroundColor Red
    Write-Host "  先に uv をインストールすること: https://docs.astral.sh/uv/" -ForegroundColor Red
    exit 1
}

# logs ディレクトリ作成
if (-not (Test-Path $LogDir)) {
    New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
    Write-Host "logs ディレクトリを作成した: $LogDir"
}

# ─────────────────────────────────────────────
# Step 1: NSSM のインストール
# ─────────────────────────────────────────────

Write-Step "1/8" "NSSM のインストール確認..."

$nssmCmd = Get-Command nssm -ErrorAction SilentlyContinue
if ($nssmCmd) {
    Write-Skip "NSSM は既にインストール済み: $($nssmCmd.Source)"
} else {
    $scoopCmd = Get-Command scoop -ErrorAction SilentlyContinue
    if (-not $scoopCmd) {
        Write-Host "  [ERROR] scoop が見つからない。手動で NSSM をインストールすること。" -ForegroundColor Red
        Write-Host "  Scoop: https://scoop.sh/" -ForegroundColor Red
        Write-Host "  NSSM:  https://nssm.cc/download" -ForegroundColor Red
        exit 1
    }
    Write-Host "  Scoop 経由で NSSM をインストール中..."
    scoop install nssm
    Write-Ok "NSSM をインストールした"
}

# ─────────────────────────────────────────────
# Step 2: admin-ui サービス登録（NSSM）
# ─────────────────────────────────────────────

Write-Step "2/8" "admin-ui サービスの登録..."

$doInstallService = $true
if (Test-NssmServiceExists $ServiceName) {
    Write-Warn "$ServiceName は既に登録されている"
    $answer = Read-Host "  再登録するか？ (y/N)"
    if ($answer -eq "y") {
        Write-Host "  既存サービスを削除中..."
        nssm stop $ServiceName 2>&1 | Out-Null
        nssm remove $ServiceName confirm 2>&1 | Out-Null
    } else {
        Write-Skip "サービス登録をスキップした"
        $doInstallService = $false
    }
}

if ($doInstallService) {
    nssm install $ServiceName $VenvJvstable 2>&1 | Out-Null
    nssm set $ServiceName AppParameters "admin-ui" 2>&1 | Out-Null
    nssm set $ServiceName AppDirectory $ProjectRoot 2>&1 | Out-Null
    nssm set $ServiceName AppStdout (Join-Path $LogDir "admin-ui-out.log") 2>&1 | Out-Null
    nssm set $ServiceName AppStderr (Join-Path $LogDir "admin-ui-error.log") 2>&1 | Out-Null
    nssm set $ServiceName AppEnvironmentExtra "PYTHONIOENCODING=utf-8" 2>&1 | Out-Null
    nssm set $ServiceName Start SERVICE_AUTO_START 2>&1 | Out-Null
    nssm set $ServiceName AppThrottle 5000 2>&1 | Out-Null

    nssm start $ServiceName 2>&1 | Out-Null
    Write-Ok "$ServiceName サービスを登録・開始した"
}

# ─────────────────────────────────────────────
# Step 3: タスクスケジューラ - JVStable-Morning
# ─────────────────────────────────────────────

Write-Step "3/8" "タスク登録: $TaskMorning （毎日 7:00）..."

$doRegisterMorning = $true
$existingTask = Get-ScheduledTask -TaskName $TaskMorning -ErrorAction SilentlyContinue
if ($existingTask) {
    Write-Warn "$TaskMorning は既に登録されている"
    $answer = Read-Host "  再登録するか？ (y/N)"
    if ($answer -eq "y") {
        Unregister-ScheduledTask -TaskName $TaskMorning -Confirm:$false
        Write-Host "  既存タスクを削除した"
    } else {
        Write-Skip "タスク登録をスキップした"
        $doRegisterMorning = $false
    }
}

if ($doRegisterMorning) {
    $action = New-ScheduledTaskAction `
        -Execute $UvExe `
        -Argument "run jvstable load-data --log-file logs/morning.log" `
        -WorkingDirectory $ProjectRoot

    $trigger = New-ScheduledTaskTrigger -Daily -At 7:00AM

    $settings = New-ScheduledTaskSettingsSet `
        -ExecutionTimeLimit (New-TimeSpan -Hours 1) `
        -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries

    $principal = New-ScheduledTaskPrincipal `
        -UserId $env:USERNAME `
        -LogonType S4U `
        -RunLevel Highest

    Register-ScheduledTask `
        -TaskName $TaskMorning `
        -Action $action `
        -Trigger $trigger `
        -Settings $settings `
        -Principal $principal | Out-Null

    Write-Ok "$TaskMorning を登録した（毎日 7:00、ウィンドウ非表示）"
}

# ─────────────────────────────────────────────
# Step 4: タスクスケジューラ - JVStable-Realtime
# ─────────────────────────────────────────────

Write-Step "4/8" "タスク登録: $TaskRealtime （毎日 8:00）..."

$doRegisterRealtime = $true
$existingTask = Get-ScheduledTask -TaskName $TaskRealtime -ErrorAction SilentlyContinue
if ($existingTask) {
    Write-Warn "$TaskRealtime は既に登録されている"
    $answer = Read-Host "  再登録するか？ (y/N)"
    if ($answer -eq "y") {
        Unregister-ScheduledTask -TaskName $TaskRealtime -Confirm:$false
        Write-Host "  既存タスクを削除した"
    } else {
        Write-Skip "タスク登録をスキップした"
        $doRegisterRealtime = $false
    }
}

if ($doRegisterRealtime) {
    $action = New-ScheduledTaskAction `
        -Execute $UvExe `
        -Argument "run jvstable realtime" `
        -WorkingDirectory $ProjectRoot

    $trigger = New-ScheduledTaskTrigger -Daily -At 8:00AM

    $settings = New-ScheduledTaskSettingsSet `
        -ExecutionTimeLimit (New-TimeSpan -Hours 12) `
        -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries `
        -RestartCount 3 `
        -RestartInterval (New-TimeSpan -Minutes 5)

    # S4U: パスワード保存不要・ウィンドウ非表示
    $principal = New-ScheduledTaskPrincipal `
        -UserId $env:USERNAME `
        -LogonType S4U `
        -RunLevel Highest

    Register-ScheduledTask `
        -TaskName $TaskRealtime `
        -Action $action `
        -Trigger $trigger `
        -Settings $settings `
        -Principal $principal | Out-Null

    Write-Ok "$TaskRealtime を登録した（毎日 8:00、ウィンドウ非表示、異常終了時は5分間隔で最大3回再試行）"
}

# ─────────────────────────────────────────────
# Step 5: タスクスケジューラ - JVStable-RealtimeOnceNextDay（18:00・翌日）
# ─────────────────────────────────────────────

Write-Step "5/8" "タスク登録: $TaskRealtimeOnceNext （毎日 18:00、翌日対象）..."

# タスク実行時に翌日を算出する（インストール時点では固定しない）
$rtNextDayCmd = "`$d = (Get-Date).Date.AddDays(1).ToString('yyyy-MM-dd'); & '$UvExe' run jvstable realtime --once --target-date `$d --log-file logs/real-time-once-next.log"
$rtNextDayArgs = "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -Command ""$rtNextDayCmd"""

$doRegisterRealtimeOnceNext = $true
$existingTask = Get-ScheduledTask -TaskName $TaskRealtimeOnceNext -ErrorAction SilentlyContinue
if ($existingTask) {
    Write-Warn "$TaskRealtimeOnceNext は既に登録されている"
    $answer = Read-Host "  再登録するか？ (y/N)"
    if ($answer -eq "y") {
        Unregister-ScheduledTask -TaskName $TaskRealtimeOnceNext -Confirm:$false
        Write-Host "  既存タスクを削除した"
    } else {
        Write-Skip "タスク登録をスキップした"
        $doRegisterRealtimeOnceNext = $false
    }
}

if ($doRegisterRealtimeOnceNext) {
    $action = New-ScheduledTaskAction `
        -Execute "powershell.exe" `
        -Argument $rtNextDayArgs `
        -WorkingDirectory $ProjectRoot

    $trigger = New-ScheduledTaskTrigger -Daily -At 6:00PM

    $settings = New-ScheduledTaskSettingsSet `
        -ExecutionTimeLimit (New-TimeSpan -Minutes 20) `
        -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries

    $principal = New-ScheduledTaskPrincipal `
        -UserId $env:USERNAME `
        -LogonType S4U `
        -RunLevel Highest

    Register-ScheduledTask `
        -TaskName $TaskRealtimeOnceNext `
        -Action $action `
        -Trigger $trigger `
        -Settings $settings `
        -Principal $principal | Out-Null

    Write-Ok "$TaskRealtimeOnceNext を登録した（毎日 18:00、翌日の race_date を対象、ウィンドウ非表示）"
}

# ─────────────────────────────────────────────
# Step 6: タスクスケジューラ - JVStable-RealtimeOnce（20:00・当日）
# ─────────────────────────────────────────────

Write-Step "6/8" "タスク登録: $TaskRealtimeOnce （毎日 20:00）..."

$doRegisterRealtimeOnce = $true
$existingTask = Get-ScheduledTask -TaskName $TaskRealtimeOnce -ErrorAction SilentlyContinue
if ($existingTask) {
    Write-Warn "$TaskRealtimeOnce は既に登録されている"
    $answer = Read-Host "  再登録するか？ (y/N)"
    if ($answer -eq "y") {
        Unregister-ScheduledTask -TaskName $TaskRealtimeOnce -Confirm:$false
        Write-Host "  既存タスクを削除した"
    } else {
        Write-Skip "タスク登録をスキップした"
        $doRegisterRealtimeOnce = $false
    }
}

if ($doRegisterRealtimeOnce) {
    $action = New-ScheduledTaskAction `
        -Execute $UvExe `
        -Argument "run jvstable realtime --once --log-file logs/real-time-once.log" `
        -WorkingDirectory $ProjectRoot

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
        -TaskName $TaskRealtimeOnce `
        -Action $action `
        -Trigger $trigger `
        -Settings $settings `
        -Principal $principal | Out-Null

    Write-Ok "$TaskRealtimeOnce を登録した（毎日 20:00、ウィンドウ非表示）"
}

# ─────────────────────────────────────────────
# Step 7: タスクスケジューラ - JVStable-Night
# ─────────────────────────────────────────────

Write-Step "7/8" "タスク登録: $TaskNight （毎日 20:30）..."

$doRegisterNight = $true
$existingTask = Get-ScheduledTask -TaskName $TaskNight -ErrorAction SilentlyContinue
if ($existingTask) {
    Write-Warn "$TaskNight は既に登録されている"
    $answer = Read-Host "  再登録するか？ (y/N)"
    if ($answer -eq "y") {
        Unregister-ScheduledTask -TaskName $TaskNight -Confirm:$false
        Write-Host "  既存タスクを削除した"
    } else {
        Write-Skip "タスク登録をスキップした"
        $doRegisterNight = $false
    }
}

if ($doRegisterNight) {
    $action = New-ScheduledTaskAction `
        -Execute $UvExe `
        -Argument "run jvstable load-data --log-file logs/night.log" `
        -WorkingDirectory $ProjectRoot

    $trigger = New-ScheduledTaskTrigger -Daily -At 8:30PM

    $settings = New-ScheduledTaskSettingsSet `
        -ExecutionTimeLimit (New-TimeSpan -Hours 1) `
        -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries

    $principal = New-ScheduledTaskPrincipal `
        -UserId $env:USERNAME `
        -LogonType S4U `
        -RunLevel Highest

    Register-ScheduledTask `
        -TaskName $TaskNight `
        -Action $action `
        -Trigger $trigger `
        -Settings $settings `
        -Principal $principal | Out-Null

    Write-Ok "$TaskNight を登録した（毎日 20:30、ウィンドウ非表示）"
}

# ─────────────────────────────────────────────
# Step 7: タスクスケジューラ - JVStable-Audit
# ─────────────────────────────────────────────

Write-Step "8/8" "タスク登録: $TaskAudit （毎日 21:30）..."

$doRegisterAudit = $true
$existingTask = Get-ScheduledTask -TaskName $TaskAudit -ErrorAction SilentlyContinue
if ($existingTask) {
    Write-Warn "$TaskAudit は既に登録されている"
    $answer = Read-Host "  再登録するか？ (y/N)"
    if ($answer -eq "y") {
        Unregister-ScheduledTask -TaskName $TaskAudit -Confirm:$false
        Write-Host "  既存タスクを削除した"
    } else {
        Write-Skip "タスク登録をスキップした"
        $doRegisterAudit = $false
    }
}

if ($doRegisterAudit) {
    # check-integrity && check-stubs を連結実行（check-integrity 失敗時は check-stubs をスキップ）
    # prune-error-logs は常に実行（& で連結）し、古い error_logs を定期削除する
    $AuditLog = Join-Path $ProjectRoot "logs\audit.log"
    $auditCmd = "`"$UvExe`" run jvstable check-integrity --log-file `"$AuditLog`" && `"$UvExe`" run jvstable check-stubs --log-file `"$AuditLog`" & `"$UvExe`" run jvstable prune-error-logs --log-file `"$AuditLog`""

    $action = New-ScheduledTaskAction `
        -Execute "cmd.exe" `
        -Argument "/d /c `"$auditCmd`"" `
        -WorkingDirectory $ProjectRoot

    $trigger = New-ScheduledTaskTrigger -Daily -At 9:30PM

    $settings = New-ScheduledTaskSettingsSet `
        -ExecutionTimeLimit (New-TimeSpan -Minutes 10) `
        -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries

    $principal = New-ScheduledTaskPrincipal `
        -UserId $env:USERNAME `
        -LogonType S4U `
        -RunLevel Highest

    Register-ScheduledTask `
        -TaskName $TaskAudit `
        -Action $action `
        -Trigger $trigger `
        -Settings $settings `
        -Principal $principal | Out-Null

    Write-Ok "$TaskAudit を登録した（毎日 21:30、ウィンドウ非表示）"
}

# ─────────────────────────────────────────────
# タスク履歴の有効化
# ─────────────────────────────────────────────

wevtutil set-log Microsoft-Windows-TaskScheduler/Operational /enabled:true 2>$null

# ─────────────────────────────────────────────
# 完了
# ─────────────────────────────────────────────

Write-Host ""
Write-Host "============================================" -ForegroundColor Cyan
Write-Host " インストール完了" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "状態確認:       .\installer\status.ps1" -ForegroundColor White
Write-Host "アンインストール: .\installer\uninstall.ps1" -ForegroundColor White
Write-Host ""
Write-Host "ログファイル:" -ForegroundColor White
Write-Host "  admin-ui : $LogDir\admin-ui-out.log" -ForegroundColor White
Write-Host "  realtime : $LogDir\real-time.log" -ForegroundColor White
Write-Host "  morning  : $LogDir\morning.log" -ForegroundColor White
Write-Host "  rt-once  : $LogDir\real-time-once.log" -ForegroundColor White
Write-Host "  rt-once-next: $LogDir\real-time-once-next.log" -ForegroundColor White
Write-Host "  night    : $LogDir\night.log" -ForegroundColor White
Write-Host "  audit    : $LogDir\audit.log" -ForegroundColor White
