#Requires -RunAsAdministrator
<#
.SYNOPSIS
    JVStable 自動化のインストール
.DESCRIPTION
    以下を一括でセットアップする:
    1. NSSM のインストール（Scoop 経由）
    2. admin-ui の Windows サービス登録（NSSM）
    3. タスクスケジューラへのタスク登録（docs/operations/automation.md §1.1 推奨運用と同一）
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

$ProjectRoot = (Resolve-Path "$PSScriptRoot\..").Path

$ServiceName            = "jvstable-admin-ui"
$TaskRealtime           = "JVStable-Realtime"
$TaskMorning            = "JVStable-Morning"
$TaskRealtimeOnce       = "JVStable-RealtimeOnce"
$TaskRealtimeOncePrev   = "JVStable-RealtimeOncePrevDay"
$TaskRealtimeOnceNext   = "JVStable-RealtimeOnceNextDay"
$TaskNight              = "JVStable-Night"
$TaskAudit              = "JVStable-Audit"

$VenvPython   = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$VenvJvstable = Join-Path $ProjectRoot ".venv\Scripts\jvstable.exe"
$UvExe        = Join-Path $env:USERPROFILE ".local\bin\uv.exe"
$LogDir       = Join-Path $ProjectRoot "logs"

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

function Get-MonthLogFileExpr {
    param([Parameter(Mandatory)][string]$Stem)
    return "logs/${Stem}-month`$((Get-Date).Month.ToString('00')).log"
}

function New-ScheduledPowerShellHiddenArgs {
    param([Parameter(Mandatory)][string]$Command)
    return "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -Command ""$Command"""
}

function New-JVStableDailyTrigger {
    param([Parameter(Mandatory)][string]$At24)
    $dt = [datetime]::ParseExact($At24, "HH:mm", [Globalization.CultureInfo]::InvariantCulture)
    return New-ScheduledTaskTrigger -Daily -At $dt
}

function Get-JVStableScheduledTaskPrincipal {
    return New-ScheduledTaskPrincipal `
        -UserId $env:USERNAME `
        -LogonType S4U `
        -RunLevel Highest
}

function Register-JVStableScheduledTask {
    param(
        [Parameter(Mandatory)][string]$TaskName,
        [Parameter(Mandatory)][string]$Description,
        [Parameter(Mandatory)][string]$Command,
        [Parameter(Mandatory)][string[]]$DailyAt,
        [Parameter(Mandatory)][TimeSpan]$ExecutionTimeLimit,
        [int]$RestartCount = 0,
        [TimeSpan]$RestartInterval = (New-TimeSpan -Minutes 5)
    )

    $existingTask = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if ($existingTask) {
        Write-Warn "$TaskName は既に登録されている"
        $answer = Read-Host "  再登録するか？ (y/N)"
        if ($answer -ne "y") {
            Write-Skip "タスク登録をスキップした"
            return $false
        }
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        Write-Host "  既存タスクを削除した"
    }

    $action = New-ScheduledTaskAction `
        -Execute "powershell.exe" `
        -Argument (New-ScheduledPowerShellHiddenArgs -Command $Command) `
        -WorkingDirectory $ProjectRoot

    $triggers = foreach ($at in $DailyAt) {
        New-JVStableDailyTrigger -At24 $at
    }

    $settingsParams = @{
        ExecutionTimeLimit       = $ExecutionTimeLimit
        AllowStartIfOnBatteries  = $true
        DontStopIfGoingOnBatteries = $true
    }
    if ($RestartCount -gt 0) {
        $settingsParams["RestartCount"] = $RestartCount
        $settingsParams["RestartInterval"] = $RestartInterval
    }
    $settings = New-ScheduledTaskSettingsSet @settingsParams

    Register-ScheduledTask `
        -TaskName $TaskName `
        -Action $action `
        -Trigger $triggers `
        -Settings $settings `
        -Principal (Get-JVStableScheduledTaskPrincipal) | Out-Null

    $timesLabel = ($DailyAt -join ", ")
    Write-Ok "$TaskName を登録した（毎日 $timesLabel — $Description）"
    return $true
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

if (-not (Test-Path $VenvPython)) {
    Write-Host "`n[ERROR] .venv が見つからない: $VenvPython" -ForegroundColor Red
    Write-Host "  先に 'uv sync --link-mode=copy' を実行して .venv を作成すること。" -ForegroundColor Red
    exit 1
}

if (-not (Test-Path $UvExe)) {
    Write-Host "`n[ERROR] uv が見つからない: $UvExe" -ForegroundColor Red
    Write-Host "  先に uv をインストールすること: https://docs.astral.sh/uv/" -ForegroundColor Red
    exit 1
}

if (-not (Test-Path $LogDir)) {
    New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
    Write-Host "logs ディレクトリを作成した: $LogDir"
}

# ─────────────────────────────────────────────
# Step 1: NSSM のインストール
# ─────────────────────────────────────────────

Write-Step "1/9" "NSSM のインストール確認..."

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

Write-Step "2/9" "admin-ui サービスの登録..."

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

# タスク用コマンド（月次ログ）
$rtOnceLog = Get-MonthLogFileExpr -Stem "realtime-once"
$rtPrevDayCmd = "`$d = (Get-Date).Date.AddDays(-1).ToString('yyyy-MM-dd'); & '$UvExe' run jvstable realtime --once --target-date `$d --log-file $rtOnceLog"
$rtOnceCmd = "& '$UvExe' run jvstable realtime --once --log-file $rtOnceLog"
$rtNextDayCmd = "`$d = (Get-Date).Date.AddDays(1).ToString('yyyy-MM-dd'); & '$UvExe' run jvstable realtime --once --target-date `$d --log-file $rtOnceLog"
$morningLog = Get-MonthLogFileExpr -Stem "load-data"
$morningCmd = "& '$UvExe' run jvstable load-data --log-file $morningLog"
$realtimeLog = Get-MonthLogFileExpr -Stem "realtime"
$realtimeCmd = "& '$UvExe' run jvstable realtime --poll-end-time 16:45 --log-file $realtimeLog"
$nightCmd = "& '$UvExe' run jvstable load-data --log-file $morningLog"
$integrityLog = Get-MonthLogFileExpr -Stem "check-integrity"
$stubsLog = Get-MonthLogFileExpr -Stem "check-stubs"
$auditCmd = @"
& '$UvExe' run jvstable check-integrity --log-file $integrityLog
if (`$LASTEXITCODE -eq 0) { & '$UvExe' run jvstable check-stubs --log-file $stubsLog }
& '$UvExe' run jvstable prune-error-logs --log-file $integrityLog
"@.Trim()

# ─────────────────────────────────────────────
# Step 3–9: タスクスケジューラ（推奨運用 §1.1 と同一）
# ─────────────────────────────────────────────

Write-Step "3/9" "タスク登録: $TaskRealtimeOncePrev （毎日 1:00、前日対象）..."
Register-JVStableScheduledTask `
    -TaskName $TaskRealtimeOncePrev `
    -Description "前日 race_date で realtime --once、ウィンドウ非表示" `
    -Command $rtPrevDayCmd `
    -DailyAt @("01:00") `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 20) | Out-Null

Write-Step "4/9" "タスク登録: $TaskRealtimeOnce （毎日 3:00 / 19:30、当日）..."
Register-JVStableScheduledTask `
    -TaskName $TaskRealtimeOnce `
    -Description "当日 realtime --once、ウィンドウ非表示" `
    -Command $rtOnceCmd `
    -DailyAt @("03:00", "19:30") `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 20) | Out-Null

Write-Step "5/9" "タスク登録: $TaskMorning （毎日 7:00）..."
Register-JVStableScheduledTask `
    -TaskName $TaskMorning `
    -Description "load-data、ウィンドウ非表示" `
    -Command $morningCmd `
    -DailyAt @("07:00") `
    -ExecutionTimeLimit (New-TimeSpan -Hours 1) | Out-Null

Write-Step "6/9" "タスク登録: $TaskRealtime （毎日 8:00、16:45 JST でポーリング終了）..."
Register-JVStableScheduledTask `
    -TaskName $TaskRealtime `
    -Description "realtime --poll-end-time 16:45、異常終了時は5分間隔で最大3回再試行" `
    -Command $realtimeCmd `
    -DailyAt @("08:00") `
    -ExecutionTimeLimit (New-TimeSpan -Hours 8 -Minutes 45) `
    -RestartCount 3 | Out-Null

Write-Step "7/9" "タスク登録: $TaskRealtimeOnceNext （毎日 17:00 / 20:00 / 23:20、翌日対象）..."
Register-JVStableScheduledTask `
    -TaskName $TaskRealtimeOnceNext `
    -Description "翌日 race_date で realtime --once、ウィンドウ非表示" `
    -Command $rtNextDayCmd `
    -DailyAt @("17:00", "20:00", "23:20") `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 20) | Out-Null

Write-Step "8/9" "タスク登録: $TaskNight （毎日 20:30）..."
Register-JVStableScheduledTask `
    -TaskName $TaskNight `
    -Description "load-data（確定データ）、ウィンドウ非表示" `
    -Command $nightCmd `
    -DailyAt @("20:30") `
    -ExecutionTimeLimit (New-TimeSpan -Hours 1) | Out-Null

Write-Step "9/9" "タスク登録: $TaskAudit （毎日 21:30）..."
Register-JVStableScheduledTask `
    -TaskName $TaskAudit `
    -Description "integrity → stubs → prune-error-logs、ウィンドウ非表示" `
    -Command $auditCmd `
    -DailyAt @("21:30") `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 10) | Out-Null

wevtutil set-log Microsoft-Windows-TaskScheduler/Operational /enabled:true 2>$null

# ─────────────────────────────────────────────
# 完了
# ─────────────────────────────────────────────

Write-Host ""
Write-Host "============================================" -ForegroundColor Cyan
Write-Host " インストール完了" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "状態確認:         .\installer\status.ps1" -ForegroundColor White
Write-Host "アンインストール: .\installer\uninstall.ps1" -ForegroundColor White
Write-Host ""
Write-Host "登録スケジュールは docs/operations/automation.md §1.1 と同一である。" -ForegroundColor White
Write-Host "NAS（scrape / extract / analyze / embed）は DSM で別途設定すること。" -ForegroundColor White
Write-Host ""
Write-Host "ログファイル（実行月で logs/*-month{MM}.log に出力）:" -ForegroundColor White
Write-Host "  admin-ui        : $LogDir\admin-ui-out.log" -ForegroundColor White
Write-Host "  realtime        : $LogDir\realtime-month{MM}.log" -ForegroundColor White
Write-Host "  load-data       : $LogDir\load-data-month{MM}.log （Morning / Night）" -ForegroundColor White
Write-Host "  realtime-once   : $LogDir\realtime-once-month{MM}.log （Once / OncePrev / OnceNextDay）" -ForegroundColor White
Write-Host "  check-integrity : $LogDir\check-integrity-month{MM}.log" -ForegroundColor White
Write-Host "  check-stubs     : $LogDir\check-stubs-month{MM}.log" -ForegroundColor White
