#Requires -RunAsAdministrator
<#
.SYNOPSIS
    JVStable 自動化のインストール
.DESCRIPTION
    以下を一括でセットアップする:
    1. NSSM のインストール（Scoop 経由）
    2. admin-ui の Windows サービス登録（NSSM）
    3. タスクスケジューラへのタスク登録（realtime / night）
    すべてバックグラウンド実行（ウィンドウ非表示）となる。
.NOTES
    管理者権限の PowerShell で実行すること。
    詳細: docs/app/operations/07-startup-automation.md
#>

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

# ─────────────────────────────────────────────
# 設定値
# ─────────────────────────────────────────────

# プロジェクトルート: このスクリプトの親ディレクトリ
$ProjectRoot = (Resolve-Path "$PSScriptRoot\..").Path

$ServiceName   = "jvstable-admin-ui"
$TaskRealtime  = "JVStable-Realtime"
$TaskNight     = "JVStable-Night"

$VenvPython    = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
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
    $result = nssm status $Name 2>&1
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

Write-Step "1/4" "NSSM のインストール確認..."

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

Write-Step "2/4" "admin-ui サービスの登録..."

$doInstallService = $true
if (Test-NssmServiceExists $ServiceName) {
    Write-Warn "$ServiceName は既に登録されている"
    $answer = Read-Host "  再登録するか？ (y/N)"
    if ($answer -eq "y") {
        Write-Host "  既存サービスを削除中..."
        nssm stop $ServiceName 2>$null
        nssm remove $ServiceName confirm
    } else {
        Write-Skip "サービス登録をスキップした"
        $doInstallService = $false
    }
}

if ($doInstallService) {
    nssm install $ServiceName $VenvPython
    nssm set $ServiceName AppParameters "-m jvstable.admin_ui.app"
    nssm set $ServiceName AppDirectory $ProjectRoot
    nssm set $ServiceName AppStdout (Join-Path $LogDir "admin-ui-out.log")
    nssm set $ServiceName AppStderr (Join-Path $LogDir "admin-ui-error.log")
    nssm set $ServiceName AppEnvironmentExtra "PYTHONIOENCODING=utf-8"
    nssm set $ServiceName Start SERVICE_AUTO_START
    nssm set $ServiceName AppThrottle 5000

    nssm start $ServiceName
    Write-Ok "$ServiceName サービスを登録・開始した"
}

# ─────────────────────────────────────────────
# Step 3: タスクスケジューラ - JVStable-Realtime
# ─────────────────────────────────────────────

Write-Step "3/4" "タスク登録: $TaskRealtime （毎日 8:00）..."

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
        -Argument "run python -m jvstable.cli realtime" `
        -WorkingDirectory $ProjectRoot

    $trigger = New-ScheduledTaskTrigger -Daily -At 8:00AM

    $settings = New-ScheduledTaskSettingsSet `
        -ExecutionTimeLimit (New-TimeSpan -Hours 12) `
        -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries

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

    Write-Ok "$TaskRealtime を登録した（毎日 8:00、ウィンドウ非表示）"
}

# ─────────────────────────────────────────────
# Step 4: タスクスケジューラ - JVStable-Night
# ─────────────────────────────────────────────

Write-Step "4/4" "タスク登録: $TaskNight （毎日 20:25）..."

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
        -Argument "run python -m jvstable.cli load-data --log-file logs/night.log" `
        -WorkingDirectory $ProjectRoot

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
        -TaskName $TaskNight `
        -Action $action `
        -Trigger $trigger `
        -Settings $settings `
        -Principal $principal | Out-Null

    Write-Ok "$TaskNight を登録した（毎日 20:25、ウィンドウ非表示）"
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
Write-Host "  realtime : $LogDir\realtime.log" -ForegroundColor White
Write-Host "  night    : $LogDir\night.log" -ForegroundColor White
